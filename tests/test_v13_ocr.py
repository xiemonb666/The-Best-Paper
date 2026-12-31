"""Independent raster fixtures. These tests never need the external lab."""

import json

import pytest

from paperstudio.docgraph import scanned_ocr as ocr

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
pdf = pytest.importorskip("pymupdf")


def sample():
    src = pdf.open()
    p = src.new_page(width=350, height=150)
    for y, txt in [
        (38, "An example of preserved words."),
        (80, "Motion through a random field."),
        (115, "Local geometry matters."),
    ]:
        p.insert_text((20, y), txt, fontsize=16)
    pix = p.get_pixmap(matrix=pdf.Matrix(3, 3), colorspace=pdf.csGRAY)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)


def page(image, rotation=0, native=False):
    d = pdf.open()
    p = d.new_page(width=620, height=540)
    h, w = image.shape
    p.insert_image(
        pdf.Rect(45, 60, 45 + w / 3, 60 + h / 3),
        stream=cv2.imencode(".png", image)[1].tobytes(),
    )
    if native:
        p.insert_text(
            (65, 98), "An example of preserved words.", fontsize=16, render_mode=3
        )
    p.set_rotation(rotation)
    return d


def test_native_skips_engine_and_preserves_page(monkeypatch):
    d = pdf.open()
    p = d.new_page()
    p.insert_text((72, 130), "Typeset content")
    monkeypatch.setattr(ocr, "_engine", lambda: pytest.fail("unnecessary OCR"))
    r = ocr.scan_page(p)
    assert (r["status"], r["lines"], r["regions"]) == ("native_only", [], [])
    assert p.get_text().strip() == "Typeset content"


def test_offline_failure_is_explicit(monkeypatch):
    doc = page(sample())
    monkeypatch.setattr(ocr, "_engine", lambda: (None, None))
    r = ocr.scan_page(doc[0])
    assert r["backend"] is None and r["status"] == "unavailable"
    assert not r["lines"] and r["regions"][0]["reason"]

    monkeypatch.setattr(ocr, "_engine", lambda: ("tesseract", "unused"))

    def fail(*args):
        raise RuntimeError("recognizer failed")

    monkeypatch.setattr(ocr, "_ocr", fail)
    r = ocr.scan_page(doc[0])
    assert r["status"] == "failed"
    assert r["regions"][0]["reason"] == "recognizer failed"


def test_mixed_searchable_scan_mask_and_inverse(monkeypatch):
    doc = page(sample(), rotation=90, native=True)
    p = doc[0]
    before = p.get_text()

    def fake(images, engine, language):
        # A rotated PDF with the same glyphs present as hidden searchable text.
        # Only ink for the other two lines may reach the backend.
        assert np.all(images[0][:165, :] == 255)
        assert images[0][180:260, :].min() < 80
        return [[{"words": [{"text": "Motion", "bbox": [60, 205, 205, 245]}]}], []]

    monkeypatch.setattr(ocr, "_engine", lambda: ("test", None))
    monkeypatch.setattr(ocr, "_ocr", fake)
    r = ocr.scan_page(p)
    assert r["mixed"] and p.get_text() == before
    region = r["regions"][0]
    assert region["masked_native_words"] == len(before.split())
    assert r["page_rotation"] == 90
    assert r["lines"][0]["text"] == "Motion"
    assert r["lines"][0]["bbox"] == pytest.approx([65, 128.33, 113.33, 141.67], abs=0.5)
    assert np.allclose(np.array(region["ocr_to_pdf"]) @ region["pdf_to_ocr"], np.eye(3))
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("angle", [3.5, -4.2, 90, 180, 270])
def test_orientation_and_deskew(angle):
    rotated, transform = ocr._rotated(sample(), angle)
    axis, skew, detected = ocr._orientation(rotated)
    assert detected and (angle + axis + skew + 0.3) % 180 < 0.6
    assert np.allclose(np.linalg.inv(transform) @ transform, np.eye(3))


def test_edge_shadows_and_two_page_raster():
    a = sample()
    spread = np.hstack((a, a))
    spread[:, :18] = 42
    assert ocr._clean_edges(spread)[2] == 18
    assert (spread[:, :18] == 255).all()
    parts = list(ocr._spread(spread, np.eye(3), {}))
    assert len(parts) == 2
    assert parts[1][2]["bbox"][0] == a.shape[1]
    assert ocr._box(parts[1][1], parts[1][2]["bbox"]) == [0, 0, a.shape[1], a.shape[0]]
    spread[:, a.shape[1]] = 0
    assert len(list(ocr._spread(spread, np.eye(3), {}))) == 1


def test_tesseract_tsv_is_grouped_by_block_and_line(monkeypatch):
    tsv = "level\tblock_num\tpar_num\tline_num\tleft\ttop\twidth\theight\ttext\n"
    tsv += "5\t1\t1\t1\t20\t24\t76\t38\tFirst\n5\t2\t1\t1\t550\t24\t95\t38\tSecond\n"
    monkeypatch.setattr(ocr, "_engine", lambda: ("tesseract", "unused"))
    monkeypatch.setattr(ocr, "_run", lambda args, data: tsv)
    (lines,) = ocr.recognize_images([sample()])
    assert [line["text"] for line in lines] == ["First", "Second"]
    assert lines[1]["bbox"] == [550, 24, 645, 62]


@pytest.mark.skipif(not ocr._engine()[0], reason="requires a local OCR engine")
def test_real_offline_ocr_with_inverted_scan():
    doc = page(np.rot90(sample(), 2))
    result = ocr.scan_page(doc[0])
    if result["status"] == "unavailable":
        pytest.skip(result["regions"][0]["reason"])
    assert result["status"] == "measured", result["regions"]
    assert result["regions"][0]["orientation_deg"] == 180
    assert "geometry" in " ".join(row["text"] for row in result["lines"]).casefold()


@pytest.mark.parametrize("agree", [True, False])
def test_numbered_heading_retry_preserves_original_and_requires_agreement(monkeypatch, agree):
    def row(token):
        return {"words": [{"text": word, "bbox": [x, 5, x + 15, 19]}
                          for x, word in enumerate(("8.3.", token, "Findings"), 1)]}
    damaged = row('"rnal')
    region = {}
    monkeypatch.setattr(ocr, "_ocr", lambda *args: [[row("Final")], [row("Final" if agree else "Trial")]])
    ocr._retry_damaged_headings(np.ones((40, 120), np.uint8), [damaged], region, None, "en-US")
    record, = region["local_rechecks"]
    assert record["original"][1]["text"] == '"rnal'
    assert record["accepted"] is agree
    assert damaged["words"][1]["text"] == ("Final" if agree else '"rnal')
