"""Real PDF streams exercise extraction, reconstruction anchors and page matching."""

from copy import deepcopy
from hashlib import sha256

import pytest

from paperstudio.ingest import pdf
from paperstudio.ingest import pdf_locator as loc


@pytest.fixture
def fitz():
    backend = pdf._pymupdf()
    if backend is None:
        pytest.skip("Requires the optional PDF renderer")
    return backend


def _paper(fitz, *pages):
    with fitz.open() as document:
        for lines in pages:
            page = document.new_page(width=600, height=800)
            for i, line in enumerate(lines):
                text, size = line if isinstance(line, tuple) else (line, 11)
                page.insert_text((50, 45 + 36*i), text, fontsize=size)
        return document.tobytes()


@pytest.mark.parametrize("text_only", [False, True])
def test_pdf_structure_and_anchors(fitz, tmp_path, monkeypatch, text_only):
    data = _paper(fitz, [
        "Abstract", "We study clocks in orbit.", "1 Introduction", "The clock is stable.",
        "1.1 Error bounds", "Figure 1 | Rate against time.", "Table II: Orbital increments.",
        "y = x + 2   (4)", "a + b = c", "Results", "Figure 1 shows the fitted curve.",
        "We set n = 10 in every run.", "References", "[1] J. Smith. Orbital mechanics.",
    ], ["[2] A. Chen. Clocks.", "Appendix A: Proofs", "A.1 Details", "The proof follows."])
    path = tmp_path / "orbit.pdf"
    path.write_bytes(data)
    if text_only:
        monkeypatch.setattr(pdf, "_pymupdf", lambda: None)
    result = pdf.ingest_pdf(path)
    nodes = result.nodes
    assert nodes[0].type == "abstract" and "We study clocks" in nodes[0].text
    assert [(n.title, n.metadata["level"]) for n in nodes if n.type == "section"] == [
        ("Introduction", 2), ("Error bounds", 3), ("Results", 2),
        ("References", 2), ("Appendix A: Proofs", 2), ("Details", 3),
    ]
    assert [(n.type, n.metadata["caption"]) for n in nodes if "caption" in n.metadata] == [
        ("figure", "Rate against time."), ("table", "Orbital increments."),
    ]
    assert [n.metadata.get("number") for n in nodes if n.type == "equation"] == ["4", None]
    section, sub = [n for n in nodes if n.type == "section"][:2]
    assert sub.parent_id == section.id
    assert next(n for n in nodes if n.type == "figure").parent_id == sub.id
    assert next(n for n in nodes if "Figure 1 shows" in n.text).type == "paragraph"
    assert next(n for n in nodes if "We set n = 10" in n.text).type == "paragraph"
    assert [n.metadata["boundary"] for n in nodes if "boundary" in n.metadata] == [
        "references", "appendix",
    ]
    assert next(n for n in nodes if "[2]" in n.text).metadata["in_references"]
    assert nodes[-1].metadata["in_appendix"] and "in_references" not in nodes[-1].metadata
    assert result.objects[result.files[0].id] == data
    for node in nodes:
        anchor = node.anchor
        raw = result.objects[anchor.source_file_id]
        assert raw[anchor.byte_start:anchor.byte_end] == node.text.encode()
        assert raw.decode()[anchor.char_start:anchor.char_end] == node.text
        assert anchor.original_span_sha256 == sha256(node.text.encode()).hexdigest()
        assert bool(anchor.pdf_rects) == (not text_only)


def test_font_heading_and_mixed_block(fitz, tmp_path):
    path = tmp_path / "multiline.pdf"
    path.write_bytes(_paper(fitz, [
        ("Orbital Clock Drift", 16),
        "Abstract: We study drift.\n1 Setup\nThe clock runs at a constant speed.",
        "Fig. 2. A comparison\nof four clocks.", "The rate decreases as the distance increases.",
    ]))
    nodes = pdf.ingest_pdf(path).nodes
    assert [node.type for node in nodes] == [
        "section", "abstract", "section", "paragraph", "figure", "paragraph",
    ]
    assert nodes[4].metadata["caption"] == "A comparison\nof four clocks."
    assert [len(n.anchor.pdf_rects) for n in nodes] == [1, 1, 1, 1, 2, 1]


def test_detached_tags_follow_equations_instead_of_a_false_column(fitz, tmp_path):
    path = tmp_path / "display.pdf"
    with fitz.open() as document:
        page = document.new_page()
        for i, equation in enumerate(("x = y", "q = z")):
            page.insert_text((105, 100+i*50), equation)
            page.insert_text((500, 100+i*50), f"({i+1})")
        page.insert_text((55, 240), "The next paragraph.")
        path.write_bytes(document.tobytes())
    nodes = pdf.ingest_pdf(path).nodes
    assert [node.text for node in nodes] == ["x = y\n(1)", "q = z\n(2)", "The next paragraph."]
    assert [node.metadata.get("number") for node in nodes] == ["1", "2", None]
    assert len(nodes[0].anchor.pdf_rects) == len(nodes[1].anchor.pdf_rects) == 2


def test_cross_page_match_rotated_geometry_and_legacy_unpacking(fitz):
    with fitz.open() as document:
        first = document.new_page(width=600, height=800)
        first.insert_text((40, 70), "Earlier material.")
        first.insert_text((75, 745), "We measured the orbital drift")
        second = document.new_page(width=400, height=700)
        second.insert_text((55, 65), "using four clocks at altitude.")
        second.insert_text((60, 670), "Later material.")
        second.set_rotation(90)
        data = document.tobytes()
    match = loc.locate_text_on_pdf(data, "We measured the orbital drift using four clocks at altitude.")
    page, rects, confidence = match
    assert (page, confidence, match.confidence_tier) == (1, "exact", "exact")
    assert rects == match.page_rects[1] and len(rects) == 1
    assert rects[0][1] > .9
    assert list(match.page_rects) == [1, 2]
    second, = match.page_rects[2]
    assert second[0] < 1-65/700 < second[2] and second[1] < 55/400 < second[3]
    assert deepcopy(match).page_rects == match.page_rects


def test_cross_page_fuzzy_and_nonadjacent_pages(fitz):
    query = "Measuring orbital drift with stable clocks requires careful calibration before launch"
    data = _paper(fitz, ["Measuring orbital drift with stable", "17"],
                  ["Clocks", "requires careful calibration before launch"])
    match = loc.locate_text_on_pdf(data, query)
    assert match[2] == "sentence_span" and match.confidence_tier == "approximate"
    assert list(match.page_rects) == [1, 2]
    assert len(match.page_rects[1]) == 1  # Do not annotate the page number.
    nonadjacent = _paper(fitz, ["Measuring orbital drift"], [], ["with stable clocks"])
    missing = loc.locate_text_on_pdf(nonadjacent, "Measuring orbital drift with stable clocks")
    assert missing == (None, [], "unmatched")
    assert missing.confidence_tier == "unmatched" and not missing.page_rects


def test_short_math_and_phrase_precision(fitz):
    data = _paper(fitz, ["x > y", "x = 12", "Orbital drift", "particlefilter"],
                  ["x<y", "xi = 3", "z <= 9", "U / V"])
    for query, page in [(r"$x > y$", 1), (r"\(x < y\)", 2), (r"$x_i = 3$", 2),
                        (r"$z \leq 9$", 2), (r"$\frac{U}{V}$", 2), ("Orbital drift", 1)]:
        match = loc.locate_text_on_pdf(data, query)
        assert (match[0], match.confidence_tier) == (page, "exact")
    assert loc.locate_text_on_pdf(data, "$x = 1$").confidence_tier == "unmatched"
    assert loc.locate_text_on_pdf(data, "$x = y$").confidence_tier == "unmatched"
    assert loc.locate_text_on_pdf(data, "x - y").confidence_tier == "unmatched"
    assert loc.locate_text_on_pdf(data, "particle filter").confidence_tier == "approximate"
    assert loc.locate_text_on_pdf(data, "Orbital drfit").confidence_tier == "approximate"


def test_page_preference_disambiguates_only_near_ties(fitz):
    data = _paper(fitz, ["Repeated title", "Unique context."],
                  ["Unique second marker", "Repeated title"])
    assert loc.locate_text_on_pdf(data, "Repeated title", preferred_page=2)[0] == 2
    assert loc.locate_text_on_pdf(data, "Repeated title", preferred_page=2,
                                  context_text="Unique context.")[0] == 1
    first, repeated = loc.locate_many_on_pdf(data, [
        ("Unique second marker", ""), ("Repeated title", ""),
    ])
    assert first[0] == repeated[0] == 2
    assert loc.locate_text_on_pdf(data, "Repeated title").confidence_tier == "unmatched"
    same_page = _paper(fitz, ["Repeated title", "Repeated title"])
    assert loc.locate_text_on_pdf(same_page, "Repeated title", preferred_page=1)[0] is None
    repeated_prose = "A repeated paragraph about our clocks."
    first = loc.locate_text_on_pdf(_paper(fitz, [repeated_prose], [repeated_prose]), repeated_prose)
    assert first[0] == 1
    with pytest.raises(ValueError):
        loc.locate_many_on_pdf(data, [("Repeated title", "")], preferred_pages=[])


def test_reading_order_threshold_inclusive(fitz):
    # One extra word reduces the score by .25/(n+1), inside the tolerance at n=16.
    for n, expected in [(16, 2), (15, 1)]:
        words = [f"word{i}" for i in range(n)]
        query = " ".join(words)
        alternative = " ".join([*words[:6], "extra", *words[6:]])
        data = _paper(fitz, [(query, 8)], [(alternative, 8)])
        assert loc.locate_text_on_pdf(data, query, preferred_page=2)[0] == expected


def test_tikz_and_pgf_cleanup_preserves_visible_caption():
    text = (
        r"\begin{figure}[ht]\centering\begin{tikzpicture}[x=1cm]"
        r"\draw[gray!70] (0,0) -- (2,1);\node[anchor=east]{hidden label};\end{tikzpicture}"
        r"\pgfplotsset{foo/.style={scale=2}}\begin{axis}[width=4cm]\addplot {x^2};\end{axis}"
        r"\caption[Short]{\textcolor{blue}{Visible} \href{https://example.org}{caption}.}"
        r"\label{fig:private}\end{figure}"
    )
    assert loc.strip_latex_for_pdf_match(text) == "Visible caption."
    inline = r"\usetikzlibrary{arrows}\tikz[scale=2]{\draw (1,1) -- (2,2);} End."
    assert loc.strip_latex_for_pdf_match(inline) == "End."
    assert loc.strip_latex_for_pdf_match(r"$\alpha \neq \beta$") == "α ≠ β"
    assert loc.confidence_tier(None) == "unmatched"
