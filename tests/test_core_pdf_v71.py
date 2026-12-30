"""Regression tests for PDF structure and scientific match confidence."""

from io import BytesIO

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from paperstudio.ingest import pdf
from paperstudio.ingest import pdf_locator as loc


def _paper(*pages):
    writer = PdfWriter()
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
    })
    for lines in pages:
        page = writer.add_blank_page(width=600, height=800)
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        })
        stream = DecodedStreamObject()
        stream.set_data(b"".join(
            f"BT /F1 12 Tf 40 {760 - 32*i} Td ({line}) Tj ET\n".encode("cp1252")
            for i, line in enumerate(lines)
        ))
        page.replace_contents(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_pypdf_captions_and_heading_depth(tmp_path, monkeypatch):
    monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    path = tmp_path / "plain.pdf"
    path.write_bytes(_paper([
        "Abstract reasoning is useful.", "I Find no evidence for this",
        "4 Results", "4.3 Ablations", "4.3.1 Error analysis",
        "Figure 1: Test scores.", "The experiment was repeated.",
        "Table 2: Ablations.", "Performance varied by dataset.", "4.4 Limitations",
    ]))
    nodes = pdf.ingest_pdf(path).nodes
    assert [n.type for n in nodes] == [
        "paragraph", "paragraph", "section", "section", "section",
        "figure", "paragraph", "table", "paragraph", "section",
    ]
    assert [(n.section_number, n.metadata["level"]) for n in nodes if n.type == "section"] == [
        ("4", 2), ("4.3", 3), ("4.3.1", 4), ("4.4", 3),
    ]
    assert nodes[4].parent_id == nodes[3].id
    assert nodes[5].parent_id == nodes[4].id
    assert nodes[9].parent_id == nodes[2].id
    assert nodes[5].metadata["caption"] == "Test scores."
    assert nodes[7].metadata["caption"] == "Ablations."


def test_tag_buckets_preserve_duplicate_labels_and_unpaired_tags():
    lines = []
    for i in range(200):
        y = 20 * i + 4
        lines.extend([
            pdf._Line(i, "a = b", (100, y - 10, 150, y), 10),
            pdf._Line(i, "(1)", (450, y - 8, 465, y + 2), 10),
        ])
    lines.append(pdf._Line(201, "(2)", (450, 4200, 465, 4210), 10))
    assert pdf._pair_tags(lines[::-1], 600) == lines


def test_plain_blocks_keep_wrapping_and_blank_lines():
    caption, first, second = pdf._plain_blocks(
        "Figure 1. An estimate\nof the error.\nThe experiment\nwas repeated\n\nwith a new seed."
    )
    assert caption.metadata["caption"] == "An estimate\nof the error."
    assert first.text == "The experiment\nwas repeated"
    assert second.text == "with a new seed."


renderer = pytest.mark.skipif(pdf._pymupdf() is None, reason="optional renderer")


@renderer
def test_page_hint_survives_consecutive_misses():
    data = _paper(["Same title"], ["Unique second marker", "Same title"])
    results = loc.locate_many_on_pdf(data, [
        ("Unique second marker", ""), ("", ""), ("Not in the paper", ""), ("Same title", ""),
    ])
    assert [match[0] for match in results] == [2, None, None, 2]
    assert loc.locate_text_on_pdf(data, "Same title").confidence_tier == "unmatched"


@renderer
@pytest.mark.parametrize(
    ("printed", "source", "tier"),
    [
        ("x2", "$x^2$", "approximate"),
        ("x2", "$x_2$", "approximate"),
        ("x²", "$x^{2}$", "exact"),
        ("x²", "$x_2$", "approximate"),
        ("x_2", "$x_2$", "exact"),
        ("x_2", "$x^2$", "approximate"),
        ("The measured change was -5%.", r"The measured change was +5\%.", "approximate"),
        ("The measured change was -5%.", r"The measured change was -5\%.", "exact"),
        ("The model satisfies x > y throughout.", "The model satisfies x < y throughout.", "approximate"),
    ],
)
def test_verify_operators_and_scripts(printed, source, tier):
    match = loc.locate_text_on_pdf(_paper([printed]), source)
    assert match[0] == 1 and match[1] and match.confidence_tier == tier


@renderer
def test_correct_sign_beats_nearest_page_hint():
    assert loc.locate_text_on_pdf(_paper(["-5%"]), "+5%").confidence_tier != "exact"
    query = "The measured change was +5%."
    data = _paper(["The measured change was -5%."], [query])
    match = loc.locate_text_on_pdf(data, query, preferred_page=1)
    assert match[0] == 2 and match.confidence_tier == "exact"
