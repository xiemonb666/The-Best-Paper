"""PDF reconstruction and editorial measurements must agree on the evidence."""

from __future__ import annotations

import pytest

from paperstudio.editorial.pdf_metrics import measure_pdf_visuals
from paperstudio.ingest.pdf import _plain_blocks, ingest_pdf


def _write_page(path, rows):
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        for x, y, size, text in rows:
            page.insert_text((x, y), text, fontsize=size)
        doc.save(path)
    return path


def test_text_only_caption_survives_blank_line_without_absorbing_body():
    caption, body = _plain_blocks(
        "Figure 8: Error after truncation\n\n"
        "for each distribution.\n\nWe fix the sampling budget."
    )
    assert caption.metadata["caption"].split() == "Error after truncation for each distribution.".split()
    assert body.text == "We fix the sampling budget."


@pytest.mark.parametrize("reverse", [False, True])
def test_captions_match_across_ingestion_metrics_and_stream_order(tmp_path, reverse):
    rows = [
        (60, 85, 14, "1 Allocation"),
        (60, 122, 11, "We compare the reported costs across several policies."),
        (60, 230, 9, "Figure 7. Error falls after increasing"),
        (60, 243, 9, "the budget for each independent run."),
        (60, 280, 11, "The next experiment has a different protocol."),
        (60, 350, 9, "Table II: Costs by sampling strategy."),
        (60, 407, 14, "2 Calibration"),
        (60, 455, 11, "Figure 7 shows the complete comparison."),
    ]
    path = _write_page(tmp_path / "results.pdf", reversed(rows) if reverse else rows)
    result = ingest_pdf(path)
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    fig, = (n for n in result.nodes if n.type == "figure")
    table, = (n for n in result.nodes if n.type == "table")
    detail, = metrics["per_figure_details"]
    table_detail, = metrics["per_table_details"]
    expected = "Error falls after increasing the budget for each independent run."
    assert " ".join(fig.metadata["caption"].split()) == expected
    assert len(fig.anchor.pdf_rects) == 2
    assert metrics["main_body_headings_pdf"] == ["Allocation", "Calibration"]
    assert detail["pdf_tokens"] == detail["literal_alpha_words"] == len(expected.split())
    assert metrics["caption_counts"]["pdf_tokens"]["total"] == detail["pdf_tokens"]
    for node, measurement in ((fig, detail), (table, table_detail)):
        assert measurement["caption_object_id"] == node.metadata["docgraph_object_id"]
        assert measurement["page"] == node.anchor.pdf_page
        for key in ("caption", "pdf_tokens", "literal_alpha_words", "math_conflicts"):
            assert measurement[key] == node.metadata[key]
        raw = result.objects[node.anchor.source_file_id]
        assert raw[node.anchor.byte_start:node.anchor.byte_end].decode() == node.text
    assert "different protocol" in metrics["cropped_pages_text"][0]


def test_pdf_categories_and_caption_scope_stop_at_references(tmp_path):
    rows = [
        (60, 85, 14, "1 Error bound"),
        (60, 124, 11, "We set x = 3 in every run."),
        (110, 170, 11, "y = x + 1"),
        (520, 170, 11, "(5)"),
        (60, 207, 11, "The limit holds uniformly."),
        (60, 251, 14, "References"),
        (60, 290, 11, "[1] Smith, Measuring processes."),
        (60, 340, 11, "Figure 1: An example in the attached supplement."),
        (110, 390, 11, "z = w + 1   (9)"),
    ]
    path = _write_page(tmp_path / "bounds.pdf", rows)
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    assert metrics["main_body_figures_pdf"] == 0
    assert "Smith" not in metrics["cropped_pages_text"][0]
    assert metrics["main_body_headings_pdf"] == ["Error bound"]
    assert metrics["numbered_equations_pdf"] == 1
    assert metrics["equation_counts"] == {
        "display_env": 1, "numbered_display": 1, "derivation_lines": 1,
        "inline_math": 1, "figure_math": 0,
    }
    assert metrics["equation_counts"].keys() == metrics["equation_definitions"].keys()
    display, = metrics["display_candidates"]
    assert display["number"] == "5"
    assert display["anchor"]["href"].startswith("#page=1&")
    assert display["anchor"]["bbox"][2] >= 520


def test_bibliography_only_page_is_not_main_body(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    path = tmp_path / "bibliography.pdf"
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((60, 90), "1. Results")
        page.insert_text((60, 125), "The effect is positive in every trial.")
        page = doc.new_page()
        page.insert_text((60, 90), "References")
        page.insert_text((60, 125), "[1] Chen, Measuring uncertainty.")
        doc.save(path)
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    assert metrics["total_pdf_pages"] == 2
    assert metrics["main_body_pages"] == len(metrics["cropped_pages_text"]) == 1


def test_right_column_references_do_not_cut_off_lower_left_figure(tmp_path):
    path = _write_page(tmp_path / "columns.pdf", [
        (55, 80, 14, "1 Methods"),
        (325, 80, 11, "The confidence interval is small."),
        (55, 118, 11, "The data identify two possible effects."),
        (325, 118, 14, "References"),
        (55, 163, 11, "Each experiment uses fresh observations."),
        (325, 163, 11, "[1] Jones, Inference and error."),
        (55, 218, 9, "Figure 2. Effect by treatment group."),
        (325, 218, 11, "[2] Wang, Scalable methods."),
    ])
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    assert [row["figure_num"] for row in metrics["per_figure_details"]] == [2]
    page, = metrics["cropped_pages_text"]
    assert "treatment group" in page and "Wang" not in page


def test_cross_page_word_keeps_both_source_anchors(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    path = tmp_path / "tail.pdf"
    with fitz.open() as doc:
        for number, text in enumerate(("The decision is irrever-", "sible once the trial starts."), 1):
            page = doc.new_page(width=600, height=800)
            page.insert_text((105, 28), "Protocol for repeated sampling", fontsize=8)
            page.insert_text((60, 684 if number == 1 else 89), text, fontsize=11)
            page.insert_text((298, 778), str(number), fontsize=9)
        doc.save(path)
    result = ingest_pdf(path)
    first, last = result.nodes
    assert first.text.endswith("irrever-") and last.text.startswith("sible")
    join, = first.metadata["joined_words"]
    assert join == last.metadata["joined_words"][0]
    assert join["from_id"] == first.metadata["docgraph_object_id"]
    assert join["to_id"] == last.metadata["docgraph_object_id"]
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    assert metrics["joined_words"][0]["word"] == "irreversible"
    assert metrics["cropped_pages_text"] == ["The decision is irreversible", "once the trial starts."]
    assert metrics["page_line_coverage"]["measurable_n"] == 2


def test_bold_authors_plot_labels_and_formula_are_not_headings(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    path = tmp_path / "chart.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=600, height=800)
        page.insert_text((180, 70), "Ablating the Reference Model", fontsize=18)
        page.insert_text((240, 103), "Anonymous Authors1", fontsize=12, fontname="hebo")
        page.insert_text((60, 152), "1. Evaluation", fontsize=14, fontname="hebo")
        page.insert_text((60, 186), "We estimate the average cost of five protocols.")
        page.draw_rect((80, 223, 302, 318))
        for index, text in enumerate(("Upper Bound", "0", "+ O(1),", "Mean cost per trial")):
            page.insert_text((100, 245 + 20 * index), text, fontsize=12, fontname="hebo")
        page.insert_text((60, 337), "Figure 3. Cost by protocol.", fontsize=9)
        page.insert_text((60, 385), "2. Discussion", fontsize=14, fontname="hebo")
        doc.save(path)
    headings = [n.title for n in ingest_pdf(path).nodes if n.type == "section"]
    assert headings == ["Evaluation", "Discussion"]
    assert measure_pdf_visuals(path)["main_body_headings_pdf"] == headings
