"""Geometry-only checks. No external PDFs, answer keys or OCR services."""

import json
from itertools import permutations

import pytest

from paperstudio.docgraph.visual_panels import read_panels

pytest.importorskip("cv2")
pytest.importorskip("numpy")
try:
    import pymupdf as fitz
except ImportError:
    fitz = pytest.importorskip("fitz")


def _draw(page, targets, *, start=(37, 52), span=135, pitch=31, curve=False):
    x, y = start
    # Reverse both the stream order and the writing direction.
    for row in reversed(range(len(targets))):
        a = (x, y + pitch * row)
        b = (x + span, y + pitch * targets[row])
        if curve:
            page.draw_bezier(
                b, (x + span * 0.7, b[1]), (x + span * 0.25, a[1]), a, width=1.2
            )
        else:
            page.draw_line(b, a, width=1.2)
        page.draw_circle(b, 3, fill=(0, 0, 0))


def _raster_page(doc, source):
    pix = source.get_pixmap(matrix=fitz.Matrix(2, 2))
    page = doc.new_page(width=source.rect.width, height=source.rect.height)
    page.insert_image(page.rect, pixmap=pix)
    assert not page.get_drawings() and not page.get_text()
    return page


@pytest.mark.parametrize("curve", [False, True])
@pytest.mark.parametrize("scan", [False, True])
def test_read_crossings_by_tangent_without_ocr(curve, scan):
    for targets in permutations(range(3)):
        with fitz.open() as doc:
            page = doc.new_page(width=250, height=185)
            _draw(page, targets, curve=curve)
            if scan:
                page = _raster_page(doc, page)
            (panel,) = read_panels(page)
            assert not panel["conflict"]
            assert len(panel["edges"]) == len(targets)
            assert bool(panel["vector_evidence"]) is not scan
            assert all(e["trace"] and e["ink_pixels"] for e in panel["pixel_evidence"])
            assert len(panel["pixel_edges"]) == len(targets)
            for row, (a, b) in enumerate(panel["pixel_edges"]):
                assert a == pytest.approx([37, 52 + row * 31], abs=1)
                assert b == pytest.approx([172, 52 + targets[row] * 31], abs=1)
            json.dumps(panel, allow_nan=False)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_panel_order_and_unrotated_coordinates(rotation):
    with fitz.open() as doc:
        page = doc.new_page(width=510, height=390)
        page.draw_line((20, 15), (490, 15))
        _draw(page, [2, 1, 0], start=(303, 41), span=154, curve=True)
        _draw(page, [0, 1], start=(58, 48), span=104)
        _draw(page, [1, 0], start=(45, 288), span=151)
        page.set_rotation(rotation)
        panels = read_panels(page)
        assert [p["bbox"][:2] for p in panels] == [[58, 48], [303, 41], [45, 288]]
        assert all(
            p["edges"] == p["vector_edges"] and not p["conflict"] for p in panels
        )
        assert len(panels[1]["vector_evidence"][0]["control_polygon"]) == 4


def test_hidden_vector_paths_cannot_override_visible_assignment():
    with fitz.open() as doc, fitz.open() as replacement:
        page = doc.new_page(width=235, height=160)
        _draw(page, [0, 1, 2])
        overlay = replacement.new_page(width=235, height=160)
        _draw(overlay, [2, 1, 0])
        page.insert_image(
            page.rect, pixmap=overlay.get_pixmap(matrix=fitz.Matrix(2, 2))
        )
        (panel,) = read_panels(page)
        assert panel["conflict"] and not panel["edges"]
        assert panel["vector_edges"][0][1][1] == 52
        assert panel["pixel_edges"][0][1][1] == pytest.approx(114, abs=1)


def test_plain_rules_and_body_are_not_assignments():
    with fitz.open() as doc:
        page = doc.new_page(width=320, height=250)
        for y in [33, 97, 141]:
            page.draw_line((12, y), (291, y))
        page.insert_text((24, 75), "Rules enclose this paragraph.")
        assert read_panels(page) == []


@pytest.mark.parametrize("scan", [False, True])
def test_hollow_nodes_located_at_circle_centres(scan):
    with fitz.open() as doc:
        page = doc.new_page(width=360, height=230)
        for y in [49, 130]:
            page.draw_line((60, y), (280, y), width=1.5)
            for x in (60, 280):
                page.draw_circle((x, y), 4, fill=(1, 1, 1))
        if scan:
            page = _raster_page(doc, page)
        (panel,) = read_panels(page)
        assert not panel["conflict"]
        assert panel["bbox"] == pytest.approx([60, 49, 280, 130], abs=0.5)
        assert all(len(e["markers"]) == 2 for e in panel["pixel_evidence"])
