"""Regression tests for v9 proposition, figure and reconstruction contracts."""

from __future__ import annotations

import subprocess
from io import BytesIO
from itertools import permutations
from pathlib import Path
from typing import Any, get_args
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from paperstudio.v9.claim_graph import (
    EPISTEMIC_STRENGTH_RANK,
    AtomicClaim,
    ClaimGraph,
    DebtPayoffLink,
    EpistemicStatus,
    ProofObligation,
    SemanticGenomeSnapshot,
    audit_claim_graph,
    check_epistemic_conservation,
)
from paperstudio.v9.reconstruction import (
    AblationVersionResult,
    CandidateMetrics,
    StructuralCandidate,
    rank_v9_candidates_constrained,
    score_four_version_ablation,
)
from paperstudio.v9.visual_spec import (
    BoundaryAssertion,
    MathVisualSpec,
    safe_eval_math_assertion,
    verify_visual_spec,
)


def claim(cid: str = "c1", status: EpistemicStatus = "definition", **kwargs: Any) -> AtomicClaim:
    return AtomicClaim(claim_id=cid, epistemic_status=status, proposition="P(x)", **kwargs)


def graph(*claims: AtomicClaim, **kwargs: Any) -> ClaimGraph:
    fields = dict(
        manuscript_id="study", track="theory", core_research_question="When does P hold?",
        core_mental_primitive="distance", primitive_topology="SINGLE",
        epistemic_hook_type="PARADOX", claims=list(claims),
    )
    return ClaimGraph(**(fields | kwargs))


def test_valid_diamond_dependencies_are_not_cycles() -> None:
    report = audit_claim_graph(graph(
        claim("result", "proved_theorem", depends_on=["a", "b"], evidence_refs=["proof"],
              assumptions=["finite domain"]),
        claim("a", depends_on=["root"]), claim("b", depends_on=["root"]), claim("root"),
    ))
    assert report.passed and not report.advisory_findings
    assert report.metrics["claim_count"] == 4


@pytest.mark.parametrize("edges", [{"a": ["a"]}, {"a": ["b"], "b": ["c"], "c": ["a"]}])
def test_dependency_cycles_report_witness(edges: dict[str, list[str]]) -> None:
    report = audit_claim_graph(graph(*(claim(k, depends_on=v) for k, v in edges.items())))
    assert not report.passed
    issue, = report.blocking_findings
    assert issue.code == "cyclic_dependency" and issue.claim_id in edges
    assert " -> " in issue.message


def test_dangling_and_duplicate_claim_ids_block_together() -> None:
    report = audit_claim_graph(graph(claim(depends_on=["absent"]), claim()))
    assert not report.passed
    assert {x.code for x in report.blocking_findings} == {"duplicate_claim_id", "dangling_dependency"}
    assert any("absent" in x.message for x in report.blocking_findings)


def test_deep_dependency_chain_does_not_require_recursive_traversal() -> None:
    claims = [claim(str(i), depends_on=[str(i + 1)]) for i in range(1500)]
    assert audit_claim_graph(graph(*claims, claim("1500"))).passed
    assert not audit_claim_graph(graph(*claims, claim("1500", depends_on=["0"]))).passed


def test_theorem_missing_evidence_blocks_and_empty_assumptions_warn() -> None:
    report = audit_claim_graph(graph(claim(status="proved_theorem", evidence_refs=[" \n"])))
    assert not report.passed
    assert report.blocking_findings[0].code == "missing_theorem_evidence"
    assert report.advisory_findings[0].code == "missing_theorem_assumptions"
    supported = audit_claim_graph(graph(claim(status="proved_theorem", evidence_refs=["proof"])))
    assert supported.passed and len(supported.advisory_findings) == 1


def debt(did: str, kind: str, payoff: int | None) -> DebtPayoffLink:
    return DebtPayoffLink(
        debt_id=did, question_or_tension="Why?", opened_at_section="Intro", opened_at_para=2,
        payoff_at_section="Theory", payoff_at_para=payoff, payoff_kind=kind,
    )


def test_latency_excludes_unresolved_and_absent_payoffs() -> None:
    report = audit_claim_graph(graph(debt_payoff_links=[
        debt("a", "toy_proof", 2), debt("b", "theorem", 7),
        debt("c", "unresolved", 100), debt("d", "worked_example", None),
        debt("e", "explicit_open_problem", None), debt("f", "toy_proof", 1),
    ]))
    assert not report.passed
    assert {x.debt_id for x in report.blocking_findings} == {"c", "d", "f"}
    assert report.metrics["mean_debt_payoff_latency_paras"] == 2.5
    assert report.metrics["max_debt_payoff_latency_paras"] == 5


def test_explicit_open_problem_is_allowed_without_fabricating_latency() -> None:
    report = audit_claim_graph(graph(debt_payoff_links=[debt("q", "explicit_open_problem", None)]))
    assert report.passed and report.metrics["mean_debt_payoff_latency_paras"] is None


@pytest.mark.parametrize(("essential", "main", "passed"), [(True, False, False), (True, True, True),
                                                           (False, False, True)])
def test_author_verification_cannot_waive_main_body_proof(
    essential: bool, main: bool, passed: bool,
) -> None:
    proof = ProofObligation(
        obligation_id="p", target_claim_id="c1", indispensable_for_main_body=essential,
        summary="Show P", in_main_body=main, appendix_tag="A", verified_by_author=True,
    )
    report = audit_claim_graph(graph(claim(), proof_obligations=[proof]))
    assert report.passed is passed
    if not passed:
        assert report.blocking_findings[0].obligation_id == "p"


@pytest.mark.parametrize("bridge", ["INTUITION_BRIDGE", "FIRST_PAYOFF", ""])
def test_empirical_intro_laws_are_advisory(bridge: str) -> None:
    report = audit_claim_graph(graph(
        intro_move_chain=["PRIMITIVE_SWAP", bridge], epistemic_hook_type="INCREMENTAL_GAP_FILL",
        primitive_topology="MULTI_MODULE_PIPELINE",
    ))
    codes = {x.code for x in report.advisory_findings}
    assert report.passed and {"multi_module_pipeline", "incremental_gap_fill"} <= codes
    assert ("missing_intro_payoff" in codes) == (not bridge)


def test_genome_scores_have_closed_scale_and_missing_values() -> None:
    fields = dict(
        epistemic_hook_type="PARADOX", primitive_topology="SINGLE", core_mental_primitive="P",
        intro_move_chain=[], contrast_mechanism="test", figure1_semantic_role="PARADOX_PROOF",
    )
    snapshot = SemanticGenomeSnapshot(**fields, primitive_radiation_score=0,
                                      semantic_escalation_discipline=5)
    assert snapshot.prediction_error_strength is None
    for score in [-0.01, 5.01, float("nan")]:
        with pytest.raises(ValidationError):
            SemanticGenomeSnapshot(**fields, prediction_error_strength=score)


def test_all_status_pairs_follow_strict_epistemic_order() -> None:
    statuses = get_args(EpistemicStatus)
    assert set(EPISTEMIC_STRENGTH_RANK) == set(statuses)
    assert len(set(EPISTEMIC_STRENGTH_RANK.values())) == len(statuses)
    for old, new in permutations(statuses, 2):
        report = check_epistemic_conservation(graph(claim(status=old)), graph(claim(status=new)))
        assert report.passed == (EPISTEMIC_STRENGTH_RANK[new] < EPISTEMIC_STRENGTH_RANK[old])


@pytest.mark.parametrize("old", ["mechanistic_hypothesis", "empirical_observation"])
def test_no_escalation_to_theorem_even_with_new_evidence(old: EpistemicStatus) -> None:
    report = check_epistemic_conservation(
        graph(claim(status=old)), graph(claim(status="proved_theorem", evidence_refs=["proof"])),
    )
    assert not report.passed and report.blocking_findings[0].code == "epistemic_escalation"


def test_conservation_checks_each_qualification_by_id() -> None:
    old = graph(claim(assumptions=["iid", "n > 0"], limitations=["small n"]), claim("b"))
    new = graph(claim("b", assumptions=["iid"]), claim(assumptions=["n > 0"]))
    report = check_epistemic_conservation(old, new)
    assert not report.passed
    assert {x.code for x in report.blocking_findings} == {"dropped_assumptions", "dropped_limitations"}
    assert all(x.claim_id == "c1" for x in report.blocking_findings)
    assert check_epistemic_conservation(old, graph(*reversed(old.claims))).passed


def test_lost_results_and_ambiguous_replacement_block_conservation() -> None:
    old = graph(claim("t", "proved_theorem"), claim("o", "empirical_observation"), claim("q"))
    report = check_epistemic_conservation(old, graph(claim("x"), claim("x")))
    assert not report.passed
    assert {x.claim_id for x in report.blocking_findings} == {"t", "o", "x"}


def visual(**kwargs: Any) -> MathVisualSpec:
    fields = dict(
        figure_id="fig2", claim_ids=["c1"], question_answered="Is the gap strictly positive?",
        semantic_role="PARADOX_PROOF", visual_kind="curve", source_data_or_formula="gap = d**2",
    )
    return MathVisualSpec(**(fields | kwargs))


def test_fig2_d_zero_counterexample_preserves_exact_parameters() -> None:
    # Constructed split illustrating the v9 Fig. 2 boundary conditions. Treating
    # s-d as the entire first piece makes the remainder negative for w_i < s-d.
    cases = [
        BoundaryAssertion(
            case_id=str(d), description="Both pieces must be nonnegative",
            params={"s": 5, "d": d, "w_i": 3}, expression="0 <= s-d <= w_i and w_i-(s-d) >= 0",
        )
        for d in (2, 0, 5)
    ]
    report = verify_visual_spec(visual(
        question_answered="Can the weight be split into two nonnegative pieces?",
        source_data_or_formula="s-d, w_i-(s-d)", boundary_assertions=cases,
    ))
    assert not report.passed
    failed, = report.failed_assertions
    assert failed.params == {"s": 5, "d": 0, "w_i": 3}
    assert failed.actual is False and failed.expected is True
    assert [x.params["d"] for x in report.passed_assertions] == [2, 5]


@pytest.mark.parametrize("d", [0, 1, 2, 3, 5])
def test_clamped_split_preserves_weight_across_boundaries(d: int) -> None:
    assert safe_eval_math_assertion(
        "0 <= min(w_i, s-d) <= w_i and 0 <= max(0, w_i-(s-d)) <= w_i "
        "and min(w_i, s-d) + max(0, w_i-(s-d)) == w_i",
        {"s": 5, "d": d, "w_i": 3},
    )


def test_false_expectation_does_not_mask_undefined_boundary() -> None:
    cases = [
        BoundaryAssertion(case_id=expr, description="boundary", params={"d": 0}, expression=expr,
                          expected=False) for expr in ("1 / d > 0", "d > 0", "sqrt(-1) == d")
    ]
    report = verify_visual_spec(visual(boundary_assertions=cases))
    assert not report.passed and len(report.failed_assertions) == 2
    assert all(x.error and x.actual is None for x in report.failed_assertions)
    assert report.passed_assertions[0].actual is False


@pytest.mark.parametrize("expression", [
    "__import__('os')", "open('bad')", "d.__class__", "math.sqrt(d)", "[d][0] == 0",
    "(lambda: 1)()", "any(x for x in [1])", "d == 0 or __import__('os')", "d == missing",
    "(x := d) == 0", "True or (2 << 1000)", "1e999 > 0", "9 ** 9 ** 9 > 0",
    "(-1)**0.5 == 0", "'x' * 10", "1 + 2", "1+" * 100 + "1 == 101", "d = 1",
])
def test_assertion_whitelist_and_resource_limits(expression: str) -> None:
    with pytest.raises(ValueError):
        safe_eval_math_assertion(expression, {"d": 0})


def test_safe_math_chaining_and_short_circuit() -> None:
    assert safe_eval_math_assertion("d == 0 or 1 / d > 0", {"d": 0})
    assert safe_eval_math_assertion("not (d < 0) and 0 < abs(-d) <= sqrt(9)", {"d": 3})
    assert safe_eval_math_assertion("isclose(sin(pi/2), 1) and max(1,2) == 2", {})
    assert not safe_eval_math_assertion("d != 0 and 1 / d > 0", {"d": 0})


@pytest.mark.parametrize("bad", [True, float("inf"), 1 << 4097], ids=["bool", "inf", "huge-int"])
def test_non_numeric_or_unbounded_parameters_rejected(bad: Any) -> None:
    with pytest.raises(ValueError):
        safe_eval_math_assertion("x == 0", {"x": bad})


def test_decorative_pipeline_veto_precedes_compilation() -> None:
    with patch("paperstudio.v9.visual_spec.shutil.which") as which:
        report = verify_visual_spec(visual(
            semantic_role="DECORATIVE_PIPELINE_BOXES",
            tikz_source=r"\begin{tikzpicture}\end{tikzpicture}",
        ), compile_tikz=True)
    assert not report.passed and report.decorative_rejected
    which.assert_not_called()


@pytest.mark.parametrize("invalid", [
    {"claim_ids": []}, {"claim_ids": [" "]}, {"question_answered": "\n"},
    {"source_data_or_formula": " "},
])
def test_visual_requires_claim_question_and_source(invalid: dict[str, Any]) -> None:
    report = verify_visual_spec(visual(**invalid))
    assert not report.passed and report.warnings


@pytest.mark.parametrize("source", [
    "{}", r"\begin{tikzpicture}{\end{tikzpicture}", r"\begin{tikzpicture}}\end{tikzpicture}",
    r"\end{tikzpicture}\begin{tikzpicture}", r"%\begin{tikzpicture}\end{tikzpicture}",
    r"\begin{tikzpicture}{\end{tikzpicture}}",
])
def test_tikz_structure_is_checked_without_a_compiler(source: str) -> None:
    report = verify_visual_spec(visual(tikz_source=source))
    assert not report.passed and not report.tikz_syntax_ok


TIKZ = "\\begin{tikzpicture}\n\\node {\\{x\\}}; % }\n\\end{tikzpicture}"


def test_optional_tikz_compiler_absence_is_explicit() -> None:
    with patch("paperstudio.v9.visual_spec.shutil.which", return_value=None):
        report = verify_visual_spec(visual(tikz_source=TIKZ), compile_tikz=True)
    assert report.tikz_syntax_ok and report.compile_status == "unavailable"
    assert "pdflatex" in report.compile_log
    assert not verify_visual_spec(visual(svg_source="<svg/>")).passed
    assert verify_visual_spec(visual(svg_source='<svg><path d="M0 0 L10 10"/></svg>')).passed


@pytest.mark.parametrize("mode", ["compiled", "error", "missing_pdf", "timeout"])
def test_tikz_compiler_isolated_wrapper_and_output(mode: str) -> None:
    target = MagicMock(spec=Path)
    with (
        patch("paperstudio.v9.visual_spec.shutil.which", return_value="pdflatex"),
        patch("paperstudio.v9.visual_spec.TemporaryDirectory") as tmp,
        patch("paperstudio.v9.visual_spec.Path") as path,
        patch("paperstudio.v9.visual_spec.subprocess.run") as run,
        patch("paperstudio.v9.visual_spec.shutil.copyfile") as copy,
    ):
        work = path.return_value
        files = {name: MagicMock(spec=Path) for name in ("figure.tex", "output.txt", "figure.pdf")}
        work.__truediv__.side_effect = files.__getitem__
        files["output.txt"].open.return_value = BytesIO(b"compiler output")
        files["figure.pdf"].is_file.return_value = mode != "missing_pdf"
        if mode == "timeout":
            run.side_effect = subprocess.TimeoutExpired("pdflatex", 30)
        run.return_value.returncode = int(mode == "error")
        report = verify_visual_spec(visual(tikz_source=TIKZ), compile_tikz=True, out_pdf_path=target)

    wrapper = files["figure.tex"].write_text.call_args.args[0]
    assert r"\documentclass[tikz]{standalone}" in wrapper and TIKZ in wrapper
    assert "-no-shell-escape" in run.call_args.args[0]
    assert run.call_args.kwargs["cwd"] is work and run.call_args.kwargs["timeout"] > 0
    assert not run.call_args.kwargs.get("shell")
    tmp.return_value.__exit__.assert_called_once()
    if mode == "compiled":
        assert report.passed and report.compile_status == "compiled"
        assert report.compile_log == "compiler output"
        copy.assert_called_once_with(files["figure.pdf"], target)
    else:
        assert not report.passed and report.compile_status == "failed" and report.compile_log
        copy.assert_not_called()


GATES = {
    "incremental_fidelity_pass": True, "epistemic_conservation_pass": True,
    "reverse_verified": True, "visual_boundary_pass": True, "within_page_limit": True,
}


def candidate(cid: str, **metrics: Any) -> StructuralCandidate:
    return StructuralCandidate(candidate_id=cid, metrics=CandidateMetrics(**metrics), **GATES)


@pytest.mark.parametrize("gate", GATES)
def test_each_incremental_gate_vetoes_a_higher_score(gate: str) -> None:
    original = candidate("R0_original")
    revision = candidate("R1", comprehension=10).model_copy(update={gate: False})
    decision = rank_v9_candidates_constrained([revision, original])
    assert decision.recommended_candidate_id == "R0_original"
    assert decision.eliminated_candidates == {"R1": [gate]} and "R1" not in decision.scores


def test_unverified_revision_cannot_win_by_default() -> None:
    revision = StructuralCandidate(candidate_id="R1", metrics=CandidateMetrics(comprehension=10))
    decision = rank_v9_candidates_constrained([revision])
    assert decision.recommended_candidate_id is None
    assert set(decision.eliminated_candidates["R1"]) == set(GATES)


def test_deliverability_gate_preserves_original_and_its_blockers() -> None:
    original = StructuralCandidate(
        candidate_id="R0_original", metrics=CandidateMetrics(baseline_blocking_defects_remaining=3),
    )
    revision = candidate("R1", baseline_blocking_defects_remaining=1, comprehension=10)
    clean = candidate("R2", baseline_defects_fixed=3)
    assert rank_v9_candidates_constrained([original, revision, clean]).recommended_candidate_id == "R1"
    strict = rank_v9_candidates_constrained([revision, original, clean],
                                            require_zero_baseline_blockers=True)
    assert strict.ranked_candidate_ids == ["R2", "R0_original"]
    assert strict.baseline_blockers_remaining["R0_original"] == 3
    assert strict.eliminated_candidates == {"R1": ["baseline_blocking_defects_remaining"]}
    fallback = rank_v9_candidates_constrained([revision, original], require_zero_baseline_blockers=True)
    assert fallback.recommended_candidate_id == "R0_original"


def test_ties_favor_original_then_stable_id_in_every_input_order() -> None:
    routes = [candidate(cid) for cid in ("R0_original", "B", "A")]
    for order in permutations(routes):
        result = rank_v9_candidates_constrained(list(order))
        assert result.ranked_candidate_ids == ["R0_original", "A", "B"]


def test_bloat_thresholds_and_auditable_score_breakdown() -> None:
    metrics = dict(comprehension=8, curiosity_pull=6, author_voice=9, escalation_ratio=1.5,
                   q1_to_q4_primitive_persistence_pct=35, baseline_defects_fixed=1)
    result = rank_v9_candidates_constrained([
        candidate("R0_original", **metrics),
        candidate("R1", **metrics, net_word_delta_pct=8, high_redundancy_pairs_pct=18),
        candidate("R2", **metrics, net_word_delta_pct=10, high_redundancy_pairs_pct=21),
    ])
    assert result.scores["R0_original"] == result.scores["R1"] > result.scores["R2"]
    parts = result.score_breakdown["R2"]
    assert parts["word_growth_penalty"] < 0 and parts["redundancy_penalty"] < 0
    assert sum(parts.values()) == pytest.approx(result.scores["R2"])
    assert all(v > 0 for k, v in parts.items() if not k.endswith("_penalty"))


def test_duplicate_candidate_ids_cannot_overwrite_original() -> None:
    with pytest.raises(ValueError, match="Duplicate"):
        rank_v9_candidates_constrained([candidate("R0_original"), candidate("R0_original")])


def ablation_cells() -> list[AblationVersionResult]:
    return [
        AblationVersionResult(version=version, score=score, comprehension_passes=n,
                              comprehension_total=4, regression_count=4-n)
        for n, (version, score) in enumerate([
            ("A_original", 40), ("B_surface_only", 45), ("C_structure_only", 60), ("D_full_360_v9", 72),
        ], start=1)
    ]


def test_ablation_isolated_gains_and_interaction_are_order_independent() -> None:
    report = score_four_version_ablation(list(reversed(ablation_cells())))
    assert (report.surface_lift, report.structure_lift, report.synergy_lift) == (5, 20, 7)
    assert report.combined_lift == 32
    assert report.comprehension_pass_rates == {
        "A_original": 0.25, "B_surface_only": 0.5, "C_structure_only": 0.75, "D_full_360_v9": 1,
    }
    assert report.regression_counts["C_structure_only"] == 1 and report.total_regressions == 6


def test_ablation_retains_negative_interaction() -> None:
    versions = ablation_cells()
    versions[-1].score = 58
    assert score_four_version_ablation(versions).synergy_lift == -7


def test_ablation_requires_exactly_one_of_each_version() -> None:
    versions = ablation_cells()
    for bad in (versions[1:], versions + versions[:1], versions[:3] + versions[:1]):
        with pytest.raises(ValueError, match="exactly one"):
            score_four_version_ablation(bad)


@pytest.mark.parametrize(("passes", "total"), [(1, 0), (-1, 1), (3, 2)])
def test_invalid_comprehension_counts_fail(passes: int, total: int) -> None:
    with pytest.raises(ValidationError):
        AblationVersionResult(version="A_original", score=1, comprehension_passes=passes,
                              comprehension_total=total)
