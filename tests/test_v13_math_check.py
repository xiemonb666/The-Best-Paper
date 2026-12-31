import pytest

from paperstudio.docgraph.math_check import (
    EQUATION_DEFINITIONS, caption_metrics, check_math_integrity, equation_counts, math_run_count,
)


@pytest.mark.parametrize("source,observed,issue", [
    ("The rate is n/ √ B for B>0", "The rate is √ n/ B for B>0", "radical_order_drift"),
    (r"\sqrt{x+y}", r"\sqrt{x}+y", "radical_order_drift"),
    ("√(x+y)", "√(x)+y", "radical_order_drift"),
    (r"a^{2}+b", r"a+b^{2}", "exponent_order_drift"),
    ("a₂ + b", "a + b₂", "subscript_order_drift"),
    (r"\frac{x}{y}", r"\frac{y}{x}", "denominator_order_drift"),
    (r"\frac{2}{5}", r"\frac{3}{5}", "math_token_mismatch"),
    (r"P(A\mid B)", "P(A,B)", "math_token_mismatch"),
    ("a ≤ b", "a < b", "math_token_mismatch"),
    ("∀x ∃y", "∃y ∀x", "token_order_drift"),
])
def test_scope_and_order_mutations(source, observed, issue):
    check = check_math_integrity(source, observed)
    assert "".join(check["raw_tokens"]) == source
    assert "".join(check["observed_tokens"]) == observed
    assert check["status"] == "EVIDENCE_CONFLICT"
    assert issue in check["conflicts"]


@pytest.mark.parametrize("source,observed", [
    (r"$\sqrt{z}$", "√\n\n z"),
    (r"\sqrt{x+y}", "√(x+y)"),
    (r"x^2_i", "xᵢ²"),
    ("a_i^2", "a^{2}_{i}"),
    (r"\frac{a}{b}", r"\tfrac a b"),
    (r"p \leq 2", "p ≤ 2"),
])
def test_equivalent_typography(source, observed):
    check = check_math_integrity(source, observed)
    assert check["conflicts"] == []
    assert check["structure"] == check_math_integrity(observed)["structure"]


def test_missing_and_ambiguous_evidence():
    assert check_math_integrity("  ")["status"] == "EXTRACTION_FAILED"
    assert check_math_integrity("√x", "")["status"] == "EXTRACTION_FAILED"
    assert "missing_operand" in check_math_integrity("√")["conflicts"]
    assert not check_math_integrity("2x")["compared"]
    assert check_math_integrity("a^2", "a2")["unverified"] == ["exponent_baseline_unverified"]
    assert "nesting_limit" in check_math_integrity("{" * 3000)["conflicts"]


def test_printed_reference_and_lost_baseline_do_not_imply_movement():
    source = r"From~\eqref{eq:rate}, the cost is $k_j/\sqrt{x}$."
    observed = "From (7.1), the cost is kj/ √ x."
    normal = check_math_integrity(source, observed)
    assert not normal["conflicts"]
    assert normal["unverified"] == ["subscript_baseline_unverified"]
    shifted = check_math_integrity(source, observed.replace("kj/ √", "√ kj/"))
    assert shifted["conflicts"] == ["radical_order_drift"]


def test_pdf_math_runs_survive_geometry_projection():
    spans = [
        {"font": "Times", "text": "Terms "}, {"font": "CMMI10", "text": "a"},
        {"font": "CMR7", "text": "2"}, {"font": "Times", "text": " and "},
        {"font": "CMMI10", "text": "b"},
    ]
    paragraph = {"role": "body", "raw_text": "Terms a2 and b"}
    native = {**paragraph, "metadata": {"spans": spans}}
    projected = {**paragraph, "metadata": {"math_run_count": math_run_count(spans)}}
    assert equation_counts([native]) == equation_counts([projected])
    assert equation_counts([native])["inline_math"] == 2


@pytest.mark.parametrize("baseline,kind", [(8, "exponent"), (12, "subscript")])
def test_pdf_scripts_with_baseline_offsets(baseline, kind):
    spans = [
        {"text": "x", "size": 10, "origin": (1, 10), "bbox": (1, 2, 8, 12)},
        {"text": "2", "size": 7, "origin": (8, baseline), "bbox": (8, 2, 11, 12)},
    ]
    check = check_math_integrity("x2", "2x", spans=spans)
    assert check["span_scripts"][0]["kind"] == kind
    assert kind + "_order_drift" in check["conflicts"]


def test_caption_measures_immune_to_blank_lines_and_stale_spans():
    parts = [
        {"font": "Times", "text": "Figure 7. The fitted "},
        {"font": "CMMI9", "text": "ab"},
        {"font": "Times", "text": " works for all samples."},
    ]
    text = "Figure 7. The fitted\n\n ab works for all samples."
    assert caption_metrics(text, spans=parts) == {"pdf_tokens": 7, "literal_alpha_words": 6}
    assert caption_metrics("Two words", spans=parts)["literal_alpha_words"] == 2
    assert caption_metrics(r"See \ref{fig:raw} for $x+y$ and \(\sqrt{2}\).")["literal_alpha_words"] == 3
    assert caption_metrics("Fig. IV: A well-known out-\ncome.")["literal_alpha_words"] == 3


def test_source_display_units_and_roles_are_not_interchangeable():
    objects = [
        {"type": "paragraph", "text": r"Use $p$ and \(q\)."},
        {"type": "equation", "text": "\\begin{align}a &=\n b\\\\ c &= d\\notag\\end{align}"},
        {"type": "equation", "text": r"\[x+y\]"},
        {"type": "equation", "text": r"\begin{equation*}1=1\tag{A}\end{equation*}"},
        {"type": "figure", "text": r"\node {$h$}; \caption{An example $q$.}",
         "metadata": {"caption": "An example $q$."}},
        {"type": "code", "text": r"\[z\]"},
    ]
    counts = equation_counts(objects)
    assert counts.keys() == EQUATION_DEFINITIONS.keys()
    assert counts == dict(display_env=3, numbered_display=2, derivation_lines=4, inline_math=3, figure_math=1)


def test_pdf_units_respect_object_role_and_detached_tags():
    objects = [
        {"role": "equation", "raw_text": "a = b\n = c\n(2.3)", "metadata": {"number": "2.3"}},
        {"type": "equation", "text": "x = y", "metadata": {"docgraph_role": "figure_label"}},
        {"role": "body", "raw_text": "Set x ≤ 2 here."},
        {"role": "footer", "raw_text": "x ≤ 2"},
    ]
    assert equation_counts(objects) == dict(
        display_env=1, numbered_display=1, derivation_lines=2, inline_math=1, figure_math=1,
    )


def test_graph_baselines_override_physical_fragments_and_ticks_are_not_formulas():
    objects = [
        {"role": "equation", "raw_text": "L = 1 /\n√\nx", "metadata": {"derivation_lines": 1}},
        *({"role": "figure_label", "raw_text": mark, "metadata": {"math_run_count": 1}}
          for mark in ["1", "1/2", "→", "x = 3"]),
    ]
    assert equation_counts(objects) == dict(
        display_env=1, numbered_display=0, derivation_lines=1, inline_math=0, figure_math=1,
    )
    assert not check_math_integrity("Panels show results", "results Panels show")["conflicts"]
