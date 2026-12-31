"""Synthetic layout mutations use identical text painted in different places."""
from dataclasses import replace
import json

import pytest

from paperstudio.docgraph.math_ink import InkGlyph, InkRule, MathInk
from paperstudio.docgraph.spatial_math import reconstruct_math, reconstruct_page


def glyph(c, x, y=100, size=10, width=5, font="Italic"):
    return InkGlyph(c, (x, y - .8 * size, x + width, y + .2 * size), (x, y), font, size)


def rule(x, right, y, kind):
    return InkRule((x, y - .15, right, y + .15), kind)


def test_nested_fraction_swaps_numerator_denominator_and_keeps_outside_term():
    strokes = [rule(10, 30, 97, "fraction"), rule(15, 25, 86, "fraction")]
    first = [glyph("a", 17, 83, 7), glyph("b", 17, 92, 7), glyph("c", 17, 105),
             glyph("+", 32), glyph("z", 39)]
    second = [glyph("a", 17, 92, 7), glyph("b", 17, 83, 7), *first[2:]]
    assert reconstruct_math(first, strokes) == r"\frac{\frac{a}{b}}{c}+z"
    assert reconstruct_math(reversed(second), reversed(strokes)) == r"\frac{\frac{b}{a}}{c}+z"
    third = [glyph("a", 17, 104, 7), glyph("b", 17, 113, 7), glyph("c", 17, 93)]
    assert reconstruct_math(third, [strokes[0], rule(15, 25, 107, "fraction")]) == r"\frac{c}{\frac{a}{b}}"


@pytest.mark.parametrize("end,expected", [
    (21, r"W_{\overline{H_{s}}(\hat{v}_{a})}"),
    (40, r"W_{\overline{H_{s}(\hat{v}_{a})}}"),
])
def test_overline_width_changes_scope_inside_subscript(end, expected):
    run = [glyph("W", 5), glyph("H", 10, 104, 7), glyph("s", 15, 105, 5),
           glyph("(", 21, 104, 7), glyph("ˆ", 26.3, 104, 7), glyph("v", 26, 104, 7),
           glyph("a", 31, 105, 5), glyph(")", 36, 104, 7)]
    assert reconstruct_math(reversed(run), [rule(10, end, 97, "overline")]) == expected


@pytest.mark.parametrize("upper,lower", [("4", "9"), ("9", "4")])
def test_adjacent_integrals_do_not_share_limits(upper, lower):
    run = [glyph("∫", 2), glyph("∫", 16), glyph(upper, 10, 90, 7),
           glyph(lower, 7, 109, 7), glyph("ℂ", 21, 109, 7), glyph("g", 28)]
    assert reconstruct_math(run) == rf"\int_{{{lower}}}^{{{upper}}}\int_{{\mathbb{{C}}}}g"


@pytest.mark.parametrize("relation", [">", "<"])
def test_centered_sum_lower_relation_and_exponent_on_parenthesis(relation):
    run = [glyph("∑", 10, 100, width=13), glyph("n", 14, 88, 7),
           glyph("a", 9, 112, 7), glyph(relation, 14, 112, 7), glyph("b", 19, 112, 7),
           glyph("(", 24), glyph("h", 29), glyph("r", 34, 102, 7), glyph(")", 39),
           glyph("3", 44, 96, 7), glyph("k", 49)]
    assert reconstruct_math(run) == rf"\sum_{{a{relation}b}}^{{n}}(h_{{r}})^{{3}}k"


@pytest.mark.parametrize("scale", [.6, 1, 2.75])
def test_script_and_operator_order_are_scale_independent(scale):
    run = [glyph("d", 11), glyph("m", 16, 102.2, 7), glyph("′", 21, 99.3, 5),
           glyph("+", 27), glyph("c", 33), glyph("m", 38, 96, 7)]
    scaled = [replace(g, origin=tuple(a * scale for a in g.origin), size=g.size * scale,
                      bbox=tuple(a * scale for a in g.bbox)) for g in run]
    assert reconstruct_math(reversed(scaled)) == r"d_{m^{\prime}}+c^{m}"


def test_radical_uses_its_roof_and_stays_in_the_denominator():
    run = [glyph("B", 15, 93), glyph("√", 2, 98, font="CMSY10"),
           glyph("r", 7, 106), glyph("+", 12, 106), glyph("s", 17, 106)]
    strokes = [rule(7, 22, 98, "radical"), rule(1, 24, 97, "fraction")]
    assert reconstruct_math(run, strokes) == r"\frac{B}{\sqrt{r+s}}"


def test_large_operator_does_not_swallow_smaller_aligned_integrand():
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_font(fontname="F_sym", fontbuffer=pdf.Font("symb").buffer)
        page.insert_text((150, 130), "∫", fontname="F_sym", fontsize=19)
        page.insert_text((157, 117), "8", fontname="tiro", fontsize=8)
        page.insert_text((156, 136), "4", fontname="tiro", fontsize=8)
        page.insert_text((165, 130), "q dq", fontname="tiro", fontsize=15)
        row, = reconstruct_page(page)
    assert row["latex"] == r"\int_{4}^{8}q\,dq"
    integral = row["tree"]["children"][0]
    assert integral["kind"] == "integral"
    assert integral["lower"]["children"][0]["value"] == "4"
    assert integral["upper"]["children"][0]["value"] == "8"
    assert not row["review_reasons"]


def test_page_evidence_keeps_rule_tag_and_convention_separate_from_prose():
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((35, 60), "A sentence with u = v in the middle.")
        page.insert_text((90, 105), "m =", fontsize=10)
        page.insert_text((114, 98), "a", fontsize=10)
        page.insert_text((114, 112), "d", fontsize=10)
        page.draw_line((112, 102.5), (122, 102.5), width=.3)
        page.insert_text((124, 105), ",    2/0 := 7.", fontsize=10)
        page.insert_text((334, 105), "(D.6)", fontsize=10)
        row, = reconstruct_page(page)
    assert row["number"] == "D.6"
    assert row["latex"] == r"m=\frac{a}{d},\quad 2/0:=7."
    assert row["bbox"][2] < row["evidence"]["tag_bbox"][0]
    assert row["evidence"]["rules"][0]["kind"] == "fraction"
    assert row["review_reasons"] == []
    assert json.loads(json.dumps(row)) == row
    fraction = row["tree"]["children"][2]
    assert fraction["kind"] == "fraction"
    assert fraction["numerator"]["children"][0]["value"] == "a"
    assert fraction["denominator"]["children"][0]["value"] == "d"


def test_two_unrelated_fractions_on_same_axis_have_separate_provenance():
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page()
        for x, a, b, tag in [(275, "7", "3", "(B.2)"), (45, "3", "7", "(A.8)")]:
            page.insert_text((x, 85), b, fontsize=10)
            page.draw_line((x - 1, 75.5), (x + 7, 75.5), width=.3)
            page.insert_text((x, 71), a, fontsize=10)
            page.insert_text((x + 105, 78), tag, fontsize=10)
        left, right = reconstruct_page(page)
    assert [(r["number"], r["latex"]) for r in (left, right)] == [
        ("A.8", r"\frac{3}{7}"), ("B.2", r"\frac{7}{3}"),
    ]
    assert set(left["evidence"]["glyph_indices"]).isdisjoint(right["evidence"]["glyph_indices"])


def test_unresolved_glyph_and_missing_denominator_remain_reviewable(monkeypatch):
    run = [glyph("v", 5), glyph("=", 13), glyph("�", 24, 93)]
    ink = MathInk(tuple(replace(g, index=i) for i, g in enumerate(run)), (rule(22, 31, 97.5, "fraction"),))
    monkeypatch.setattr("paperstudio.docgraph.spatial_math.extract_math_ink", lambda page: ink)
    row, = reconstruct_page(None)
    assert row["review_reasons"] == ["ambiguous_baseline", "missing_rule_operand", "undecoded_glyph"]
    assert "�" in row["latex"] and r"\frac" not in row["latex"]
    assert row["evidence"]["glyph_indices"] == [0, 1, 2]
    assert reconstruct_math([]) == ""


def test_limit_relation_is_not_a_second_display_on_sparse_page(monkeypatch):
    run = [glyph("∑", 10, 100, width=13), glyph("u", 9, 112, 7),
           glyph(">", 14, 112, 7), glyph("v", 19, 112, 7)]
    ink = MathInk(tuple(replace(g, index=i) for i, g in enumerate(run)), ())
    monkeypatch.setattr("paperstudio.docgraph.spatial_math.extract_math_ink", lambda page: ink)
    row, = reconstruct_page(None)
    assert row["latex"] == r"\sum_{u>v}"
    assert row["review_reasons"] == []


def test_uncertain_stack_without_a_fraction_stroke_is_not_certified():
    pdf = pytest.importorskip("pymupdf")
    with pdf.open() as doc:
        page = doc.new_page()
        page.insert_text((70, 110), "u =", fontsize=10)
        page.insert_text((89, 103), "k", fontsize=10)
        page.insert_text((89, 117), "n", fontsize=10)
        row, = reconstruct_page(page)
    assert "ambiguous_baseline" in row["review_reasons"]
    assert r"\frac" not in row["latex"]
