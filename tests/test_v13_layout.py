"""Regression tests use only generated streams unless a hash-verified PDF is provided."""

from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path

import pytest

from paperstudio.docgraph import extract_document
from paperstudio.docgraph.math_check import equation_counts

pdf = pytest.importorskip("pymupdf")


def _draw_page(doc, rows, *, reverse=False, width=612, height=792):
    page = doc.new_page(width=width, height=height)
    for x, y, label, size in (reversed(rows) if reverse else rows):
        page.insert_text((x, y), label, fontsize=size)
    return page


@pytest.mark.parametrize("reverse", [True, False])
@pytest.mark.parametrize("offset", [0, 4])
def test_two_column_reading_order_survives_spanning_blocks_and_rounding(reverse, offset):
    # The right edge of the short single-column prose below the float sits
    # almost on the start of the second column. It must not become the gutter.
    with pdf.open() as doc:
        rows = [
            (40, 72, "Independent measurements in a randomized experiment", 17),
            (310 + offset, 120, "2 Procedure", 13),
            (40, 120, "1 Choice", 13),
            (310 + offset, 140, "The control is sampled using a", 11),
            (40, 140, "We allocate a row to every trial.", 11),
            (310 + offset, 160, "separate randomization procedure.", 11),
            (40, 160, "Every row receives equal weight.", 11),
            (40, 245, "Figure 3. Errors near the cutoff.", 9),
            (40, 260, "The shaded areas show failures under three independent treatments.", 9),
            (40, 311, "3 Discussion", 13),
            (40, 345, "We present conclusions about these paired experiments.", 11),
        ]
        _draw_page(doc, rows, reverse=reverse)
        data = doc.tobytes()
    graph = extract_document(data)
    assert [o.metadata["title"] for o in graph.objects if o.role == "heading"] == [
        "Choice", "Procedure", "Discussion",
    ]
    bodies = [o for o in graph.objects if o.role == "body"]
    assert [o.column for o in bodies[:4]] == [1, 1, 2, 2]
    assert "Every row" in bodies[1].raw_text and "control" in bodies[2].raw_text
    assert graph.identity.artifact_sha256 == sha256(data).hexdigest()
    assert graph.pages[0]["pypdf"]["status"] == "MEASURED"
    assert any(b["columns"] == 2 for b in graph.pages[0]["bands"])
    assert 0 < graph.pages[0]["ink_coverage"] < 1
    caption, = (o for o in graph.objects if o.role == "caption")
    assert caption.column == 0 and "independent treatments." in caption.normalized_text
    assert len(caption.metadata["rects"]) == 2
    assert len({o.object_id for o in graph.objects}) == len(graph.objects)
    assert graph.resolve(caption.object_id).bbox == caption.bbox


def test_cross_page_geometry_rejects_margins_and_preserves_discard_evidence():
    with pdf.open() as doc:
        for number, text in enumerate(("Is the second sample neces-", "sary in every experiment?"), 1):
            _draw_page(doc, [
                (55, 35, "Sampling and repeated trials", 9),
                (20, 150, "032", 8),
                (320 if number == 1 else 55, 709 if number == 1 else 79, text, 11),
                (55, 750, "See Figure 8 and Eq. (4) for details.", 8),
                (300, 773, str(number), 8),
            ], reverse=True)
        graph = extract_document(doc.tobytes())
    assert graph.metadata["body_text"] == "Is the second sample necessary in every experiment?"
    join, = graph.joined_words
    assert join["word"] == "necessary"
    assert join["from_fragment"] == "neces-" and join["to_fragment"] == "sary"
    assert join["from_word_bbox"][0] > join["from_bbox"][0]
    assert [graph.resolve(join[k]).page for k in ("from_id", "to_id")] == [1, 2]
    assert all(o.role in {"page_number", "header", "footer", "line_number"} for o in graph.discards)
    assert sum("figure" in d.flags and d.quarantine for d in graph.discards) == 2
    assert [o.raw_text for o in graph.objects] == ["Is the second sample neces-", "sary in every experiment?"]


def test_repeated_caption_does_not_merge_or_absorb_a_new_paragraph():
    with pdf.open() as doc:
        _draw_page(doc, [
            (45, 90, "1 Methods", 13),
            (45, 125, "First see Figure 5 for an estimate.", 11),
            (45, 252, "Figure 5. The interval is narrow.", 9),
            (45, 276, "Replicates vary across partitions.", 9),
            (45, 314, "A new paragraph gives an independent proof.", 11),
            (45, 405, "Figure 6. The interval is narrow.", 9),
            (45, 429, "Replicates vary across partitions.", 9),
        ], reverse=True)
        graph = extract_document(doc.tobytes())
    first, second = [o for o in graph.objects if o.role == "caption"]
    assert first.metadata["caption"] == second.metadata["caption"]
    assert "Replicates" in first.raw_text and "new paragraph" not in first.raw_text
    assert first.object_id != second.object_id
    assert first.first_ref_id and first.first_ref_id in first.back_ref_ids
    assert not second.first_ref_id
    assert graph.resolve(first.first_ref_id).bbox[1] < first.bbox[1]


def test_math_fragments_are_one_display_while_inline_equation_stays_in_prose():
    with pdf.open() as doc:
        _draw_page(doc, [
            (52, 90, "1 Results", 15),
            (52, 125, "Suppose x = 42,", 11),
            (52, 139, "and the error is small.", 11),
            (80, 208, "x = y +", 11),
            (140, 208, "z", 11),
            (475, 208, "(1.2)", 11),
            (52, 259, "The measured bound follows.", 11),
        ], reverse=True)
        graph = extract_document(doc.tobytes())
    equation, = [o for o in graph.objects if o.role == "equation"]
    assert equation.metadata["number"] == "1.2"
    assert "z" in equation.normalized_text
    assert "Suppose" in graph.metadata["body_text"]
    counts = equation_counts(graph.objects)
    assert counts["display_env"] == counts["numbered_display"] == counts["derivation_lines"] == 1


def test_visible_graphics_without_glyphs_are_unmeasured_and_blank_pages_are_verified():
    with pdf.open() as doc:
        page = doc.new_page()
        page.draw_rect((100, 100, 160, 160), fill=(0, 0, 0))
        doc.new_page()
        graph = extract_document(doc.tobytes())
    observation, blank = graph.pages
    assert observation["drawing_count"] == 1
    assert observation["ink_outside_line_boxes"] > 0
    assert blank["ink_coverage"] == 0
    assert graph.measurements["page_lines"].missing_breakdown == {"EXTRACTION_FAILED": 1}
    assert graph.measurements["page_lines"].measurable_n == 1
    assert graph.measurements["page_lines"].total_n == 2
    assert [a.page for a in graph.measurements["page_lines"].anchors] == [1, 2]
    assert any("without extractable text" in reason for reason in graph.diagnostics)


def test_duplicate_text_layers_keep_repeated_words_at_distinct_coordinates(monkeypatch):
    from paperstudio.docgraph import scanned_ocr

    def fake_ocr(page):
        source = page.get_text("dict")["blocks"][0]["lines"][0]
        return {"status": "measured", "backend": "test", "regions": [{"bbox": (0, 0, 250, 250)}],
                "lines": [{"text": "Repeat this result.", "bbox": source["bbox"], "words": []},
                          {"text": "Full image finding.", "bbox": (50, 240, 140, 252), "words": []}]}

    monkeypatch.setattr(scanned_ocr, "scan_page", fake_ocr)
    with pdf.open() as doc:
        _draw_page(doc, [(50, 95, "Repeat this result.", 11), (50, 160, "Repeat this result.", 11)])
        graph = extract_document(doc.tobytes())
    assert graph.route == "mixed"
    assert [o.metadata["source"] for o in graph.objects] == ["native", "native", "ocr"]
    duplicate, = graph.discards
    assert duplicate.reason == "duplicate_layer" and duplicate.metadata["source"] == "ocr"
    assert "Full image finding." in graph.metadata["body_text"]


def test_independent_reader_disagreement_preserves_both_observations(monkeypatch):
    from pypdf import PageObject

    monkeypatch.setattr(PageObject, "extract_text", lambda self: "ZZZ")
    with pdf.open() as doc:
        _draw_page(doc, [(50, 115, "We estimate the result.", 11)])
        graph = extract_document(doc.tobytes())
    assert graph.pages[0]["pypdf"]["status"] == "EVIDENCE_CONFLICT"
    assert graph.pages[0]["pypdf"]["text"] == "ZZZ"
    assert graph.objects[0].raw_text == "We estimate the result."
    assert any("EVIDENCE_CONFLICT" in message for message in graph.diagnostics)


@pytest.mark.skipif(not os.getenv("PAPERSTUDIO_HOGSGAARD_PDF"), reason="optional original ICML PDF")
def test_hogsgaard_cross_page_word_and_intro_order():
    data = Path(os.environ["PAPERSTUDIO_HOGSGAARD_PDF"]).read_bytes()
    assert sha256(data).hexdigest() == "38ab3a1e7f2e1981329cf7a2493cfec214c14155f5658274ac4eff583c8ad9fa"
    graph = extract_document(data)
    join, = [j for j in graph.joined_words if j["from_page"] == 1]
    assert (join["word"], join["to_page"]) == ("necessary", 2)
    assert graph.metadata["body_text"].startswith("The algorithm AdaBoost")
    assert "Is this necessary for optimal weak-to-strong learning?" in graph.metadata["body_text"]
    assert graph.metadata["column_joins"][0]["word"] == "multiple"


def test_scanned_caption_does_not_cross_a_narrow_gutter():
    from paperstudio.docgraph.layout import _Line, _caption_groups, _block_for

    lines = [
        _Line(i, value, box, 10, source="ocr") for i, (value, box) in enumerate([
            ("Figure 7. A test of sensitivity", (45, 150, 270, 160)),
            ("to registration errors in small panels.", (45, 162, 270, 172)),
            ("which explains the remaining bias", (286, 157, 495, 167)),
            ("in this sample.", (286, 169, 393, 179)),
        ])
    ]
    groups, _ = _caption_groups(lines, 11, [])
    caption, = groups.values()
    assert caption.lines == lines[:2]
    fragment = _Line(5, "D Rn. The measurements are", (144, 261, 270, 272), 11, source="ocr")
    assert _block_for(fragment, 10, {}, False, 600, 2, None).kind == "paragraph"
