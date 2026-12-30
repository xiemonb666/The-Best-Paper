"""Paper Studio v10.0 P0 Release-Blocking Anti-Goodhart, Ledger & Corpus Sanitization Tests.

Permanently encodes every reproduced Exploit A-F, Gate 3 hash-tamper exploit,
rationale ledger coverage requirement, and corpus operator integrity invariant.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from paperstudio.corpus.benchmarks import format_v10_first_principles_prompt_en
from paperstudio.corpus.dossiers import load_transferable_operators
from paperstudio.editorial.pipeline import PaperAnalysisPipeline
from paperstudio.editorial.rationale_ledger import (
    EditorialTransactionRecord,
    RationaleEvidenceRef,
    RationaleLedger,
    StructuredEditorialRationale,
    build_atomic_record,
    verify_rationale_ledger,
)
from paperstudio.editorial.v8_engine import build_coverage_manifest, rank_tournament_routes_constrained
from paperstudio.service import PaperStudioService
from paperstudio.v9.baseline_audit import audit_manuscript_baseline
from paperstudio.v9.claim_graph import (
    AtomicClaim,
    ClaimGraph,
    audit_claim_graph,
    check_epistemic_conservation,
)
from paperstudio.v9.reconstruction import (
    AblationVersionResult,
    CognitiveReaderProfile,
    V10CandidateRecord,
    score_four_version_ablation,
    select_v10_candidate_four_gate,
)
from paperstudio.v9.semantic_flow import audit_subtraction_and_voice
from paperstudio.v9.visual_spec import BoundaryAssertion, MathVisualSpec, verify_visual_spec


def test_exploit_a1_semantic_repetition_300_sentences_blocked():
    """Repeating one meaningless sentence 300x across 3 paragraphs MUST NEVER get strong signals."""
    sentence = "Copper gates preserve local friction (amber ribbon)."
    paragraph = " ".join([sentence] * 100)
    text = "\n\n".join([paragraph] * 3)
    audit = audit_subtraction_and_voice(text, track="theory")
    assert audit.validity_status == "low_entropy_repetition"
    assert audit.flow.escalation_ratio == 0.0
    assert any(f.code == "repetitive_text_gaming_detected" and f.severity == "BLOCK" for f in audit.subtraction_findings)
    assert all(sig["status"] == "invalid_decoy" for sig in audit.track_budget_signals)
    assert not any(sig["status"] == "strong" for sig in audit.track_budget_signals)


def test_exploit_a3_and_a6_however_to_yet_swap_and_non_latin_inputs():
    """Replacing 'However,' with 'Yet' is flagged; empty and Chinese-only inputs report explicit validity."""
    yet_text = " ".join(["Yet all treatments work across every trial."] * 4 + [
        "Yet the variance remains bounded.",
        "Yet the baseline converges slowly.",
        "Yet the estimator requires finite moments.",
        "Yet the error decays smoothly.",
    ])
    audit_yet = audit_subtraction_and_voice(yet_text, track="theory")
    assert audit_yet.symbols.sent_init_however_1k == 0.0
    assert audit_yet.symbols.sent_init_pivot_family_1k > 0.0
    assert any(f.code == "mechanical_discourse_pivot_substitution" for f in audit_yet.subtraction_findings)

    empty_audit = audit_subtraction_and_voice("", track="theory")
    assert empty_audit.validity_status == "insufficient_evidence"
    assert empty_audit.flow.word_count == 0

    zh_audit = audit_subtraction_and_voice("这是一段纯中文测试文本，用于检验非拉丁语种状态。", track="theory")
    assert zh_audit.validity_status == "unsupported_language"
    assert zh_audit.flow.word_count == 0


def test_exploit_c1_c3_and_decoy1_multifile_missing_assets_and_empty_tikz_shim():
    """Included-file defects, missing assets/citations, and 1mm TikZ shims MUST be caught."""
    main_tex = r"""
\documentclass{article}
\begin{document}
\input{body}
\end{document}
"""
    body_tex = r"""
\section{Introduction}
See Figure 19. TODO finish proof \ref{bad}.
"""
    rep_inc = audit_manuscript_baseline(
        main_tex,
        source_files={"main.tex": main_tex, "body.tex": body_tex},
        entrypoint="main.tex",
    )
    assert rep_inc.deliverable_clean is False
    assert rep_inc.coverage_status == "complete"
    assert "body.tex" in rep_inc.included_files
    codes = {d.code for d in rep_inc.defects}
    assert {"dangling_latex_ref", "hardcoded_missing_figure_ref", "unresolved_placeholder_marker"} <= codes

    # Exploit C3: Missing graphic asset & unresolved citation key MUST block!
    missing_asset_tex = r"""
\documentclass{article}
\begin{document}
Figure 1 shows the curve \cite{nonexistent}.
\begin{figure}[t]
\includegraphics{missing.pdf}
\caption{Missing graphic.}
\end{figure}
\end{document}
"""
    rep_c3 = audit_manuscript_baseline(
        missing_asset_tex,
        source_files={"main.tex": missing_asset_tex},
        entrypoint="main.tex",
    )
    assert rep_c3.deliverable_clean is False
    assert "missing.pdf" in rep_c3.missing_graphic_assets
    assert "nonexistent" in rep_c3.unresolved_citations

    # DECOY_1: 1mm empty TikZ shim prepended inside a tabular figure MUST STILL trigger tabular_placeholder_figure!
    decoy1_tex = r"""
\documentclass{article}
\begin{document}
\begin{figure}[t]
\begin{tikzpicture}\draw (0,0)--(0.1,0);\end{tikzpicture}
\begin{tabular}{cc} A & B \\ \end{tabular}
\caption{Fake figure.}
\end{figure}
\end{document}
"""
    rep_decoy = audit_manuscript_baseline(decoy1_tex)
    assert rep_decoy.tabular_only_figure_count == 1
    assert any(d.code == "tabular_placeholder_figure" for d in rep_decoy.defects)


def test_exploit_d1_d2_d3_claim_graph_empty_inversion_and_fake_theorem():
    """Empty graphs, reversed propositions, broadened scope/quantifiers, and unbacked theorems MUST fail."""
    empty = ClaimGraph(
        manuscript_id="m",
        track="theory",
        core_research_question="",
        core_mental_primitive="",
        primitive_topology="SINGLE",
        epistemic_hook_type="PARADOX",
    )
    rep_empty = audit_claim_graph(empty)
    assert rep_empty.passed is False
    assert {"missing_core_scientific_frame", "empty_claim_graph"} <= {f.code for f in rep_empty.blocking_findings}

    # Exploit D2: Proposition reversal ('improved' -> 'worsened') + scope broadening ('some' -> 'all')
    base = ClaimGraph(
        manuscript_id="m",
        track="theory",
        core_research_question="Does X help?",
        core_mental_primitive="delay",
        primitive_topology="SINGLE",
        epistemic_hook_type="PARADOX",
        claims=[
            AtomicClaim(
                claim_id="C1",
                epistemic_status="empirical_observation",
                proposition="The scheduler improved accuracy.",
                scope="some benchmarks",
                quantifiers=["some tasks"],
                assumptions=["bounded variance"],
                limitations=["small budget"],
                evidence_refs=["tab:1"],
            )
        ],
    )
    inverted = base.model_copy(
        update={
            "claims": [
                base.claims[0].model_copy(
                    update={
                        "proposition": "The scheduler worsened accuracy.",
                        "scope": "all benchmarks",
                        "quantifiers": ["all tasks"],
                    }
                )
            ]
        }
    )
    cons = check_epistemic_conservation(base, inverted)
    assert cons.passed is False
    cons_codes = {f.code for f in cons.blocking_findings}
    assert "proposition_polarity_reversal" in cons_codes
    assert "scope_broadening_or_loss" in cons_codes
    assert "quantifier_broadening_or_loss" in cons_codes

    # Exploit D3: Fake theorem with unresolved evidence & missing proof obligation + inverted intro order
    fake_thm = ClaimGraph(
        manuscript_id="m",
        track="theory",
        core_research_question="Q?",
        core_mental_primitive="P",
        primitive_topology="SINGLE",
        epistemic_hook_type="PARADOX",
        intro_move_chain=["FIRST_PAYOFF", "PRIMITIVE_SWAP"],
        claims=[
            AtomicClaim(
                claim_id="T1",
                epistemic_status="proved_theorem",
                proposition="Proven without proof",
                assumptions=["x > 0"],
                evidence_refs=["nonexistent_proof"],
            )
        ],
    )
    rep_thm = audit_claim_graph(
        fake_thm,
        valid_evidence_ids={"thm:real"},
        require_theorem_proof_obligations=True,
    )
    assert rep_thm.passed is False
    assert {"unresolved_theorem_evidence", "missing_theorem_proof_obligation"} <= {
        f.code for f in rep_thm.blocking_findings
    }
    assert any(f.code == "intro_payoff_before_swap" for f in rep_thm.advisory_findings)


def test_exploit_e1_e2_e3_visual_spec_no_source_tautology_svg_and_unavailable():
    """Sourceless specs, malformed SVG, tautological assertions, and unavailable compilers MUST fail."""
    no_src = MathVisualSpec(
        figure_id="f0",
        claim_ids=["C1"],
        question_answered="What changes?",
        semantic_role="PRIMITIVE_BLUEPRINT",
        visual_kind="diagram",
        source_data_or_formula="y = x**2",
    )
    rep_e1 = verify_visual_spec(no_src, compile_tikz=True)
    assert rep_e1.passed is False
    assert rep_e1.compile_status == "no_source"
    assert rep_e1.dimensions.geometry_verified is False

    bad_svg_taut = MathVisualSpec(
        figure_id="f1",
        claim_ids=["C1"],
        question_answered="What changes?",
        semantic_role="PRIMITIVE_BLUEPRINT",
        visual_kind="curve",
        source_data_or_formula="y = x**2",
        svg_source="NOT EVEN XML",
        boundary_assertions=[
            BoundaryAssertion(case_id="taut", description="trivial", params={"x": 3}, expression="x == x"),
        ],
    )
    rep_e2 = verify_visual_spec(bad_svg_taut)
    assert rep_e2.passed is False
    assert rep_e2.svg_syntax_ok is False
    assert len(rep_e2.failed_assertions) == 1
    assert "tautolog" in rep_e2.failed_assertions[0].error.lower()

    # E3: Unavailable compiler with compile_tikz=True MUST NOT pass!
    tikz_spec = MathVisualSpec(
        figure_id="f2",
        claim_ids=["C1"],
        question_answered="What changes?",
        semantic_role="PRIMITIVE_BLUEPRINT",
        visual_kind="tikz",
        source_data_or_formula="y = x**2",
        tikz_source=r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}",
    )
    with patch("paperstudio.v9.visual_spec.shutil.which", return_value=None):
        rep_e3 = verify_visual_spec(tikz_spec, compile_tikz=True)
    assert rep_e3.compile_status == "unavailable"
    assert rep_e3.dimensions.compiled is False
    assert rep_e3.passed is False


def test_exploit_b_four_gate_selection_and_catastrophic_ablation_guard():
    """Uncalibrated evaluator abstains; boundary regression eliminated; catastrophic ablation flagged."""
    r0 = V10CandidateRecord(
        candidate_id="R0_original",
        candidate_hash="a" * 64,
        is_original=True,
        reader_profile=CognitiveReaderProfile(
            first_contact_mental_simulation=2.5,
            spontaneous_question_quality=2.0,
            mid_paper_thread_survival=2.5,
            formula_inevitability=2.0,
            figure_ablation_inference=2.0,
            explanation_discrimination=2.5,
            compression_reconstruction=2.5,
            anti_theater_resistance=3.0,
            boundary_retention=3.5,
        ),
    )
    r_good = V10CandidateRecord(
        candidate_id="R2_reconstructed",
        candidate_hash="b" * 64,
        scientific_fidelity_pass=True,
        epistemic_conservation_pass=True,
        reverse_verified=True,
        visual_contract_pass=True,
        within_page_limit=True,
        evidence_links_verified=True,
        reader_profile=CognitiveReaderProfile(
            first_contact_mental_simulation=3.8,
            spontaneous_question_quality=3.5,
            mid_paper_thread_survival=3.6,
            formula_inevitability=3.7,
            figure_ablation_inference=3.5,
            explanation_discrimination=3.6,
            compression_reconstruction=3.6,
            anti_theater_resistance=3.8,
            boundary_retention=3.6,
        ),
    )
    r_boundary_drop = r_good.model_copy(
        update={
            "candidate_id": "R3_theater",
            "candidate_hash": "c" * 64,
            "reader_profile": r_good.reader_profile.model_copy(update={"boundary_retention": 2.0}),
        }
    )

    # Gate 2: Uncalibrated evaluator MUST abstain and retain R0_original!
    uncal = select_v10_candidate_four_gate([r0, r_good], evaluator_calibrated=False)
    assert uncal.outcome == "evaluator_uncalibrated_abstain"
    assert uncal.recommended_candidate_id == "R0_original"

    # Gate 3: Calibrated evaluator promotes R2_reconstructed and eliminates R3_theater for boundary regression!
    cal = select_v10_candidate_four_gate([r0, r_good, r_boundary_drop], evaluator_calibrated=True)
    assert cal.outcome == "promote_candidate"
    assert cal.recommended_candidate_id == "R2_reconstructed"
    assert "R3_theater" in cal.eliminated_candidates

    # Catastrophic ablation: D score=10 but comprehension=0/1 and 20 regressions -> flagged!
    ab = score_four_version_ablation([
        AblationVersionResult(version="A_original", score=5, comprehension_passes=100, comprehension_total=100, regression_count=0),
        AblationVersionResult(version="B_surface_only", score=5, comprehension_passes=100, comprehension_total=100, regression_count=0),
        AblationVersionResult(version="C_structure_only", score=5, comprehension_passes=100, comprehension_total=100, regression_count=0),
        AblationVersionResult(version="D_full_360_v9", score=10, comprehension_passes=0, comprehension_total=1, regression_count=20),
    ])
    assert ab.catastrophic_regression_detected is True
    assert ab.comprehension_combined_lift == -1.0
    assert ab.validity_warnings


def test_exploit_f_v8_tournament_ranker_and_coverage_manifest(tmp_path: Path):
    """String 'false' feasible and negative reading_cost_penalty MUST be rejected."""
    res = rank_tournament_routes_constrained([
        {"route_id": "X", "feasible": "false", "scores": {}, "reading_cost_penalty": -100},
        {"route_id": "Y", "feasible": True, "scores": {"understanding": 8.0}, "reading_cost_penalty": -50},
    ])
    assert res["recommended_route_id"] is None
    assert res["original_eligible_to_win"] is False
    assert len(res["eliminated_routes"]) == 2

    # Coverage manifest MUST be able to reach complete=True when files & nodes are inspected
    tex = tmp_path / "main.tex"
    tex.write_text("\\documentclass{article}\n\\begin{document}\n\\section{Intro}\nHello.\n\\end{document}\n", encoding="utf-8")
    svc = PaperStudioService()
    proj = svc.open_project(tex, project_dir=tmp_path / "p.paperproject")
    st = svc.get_state(proj.id)
    cov = build_coverage_manifest(
        st,
        inspected_node_ids={n.id for n in st.nodes},
        inspected_file_ids={f.id for f in st.files},
    )
    assert cov["complete"] is True
    assert cov["missing_required_count"] == 0


def test_p02_gate3_rejects_post_export_proposal_mutation_and_incomplete_harness(tmp_path: Path):
    """Mutating Proposal A -> B after Gate 3 score packet export MUST raise ValueError on ingest!"""
    md = tmp_path / "paper.md"
    md.write_text("# Intro\n\nThe first premise holds under finite variance.\n", encoding="utf-8")
    svc = PaperStudioService()
    proj = svc.open_project(md, project_dir=tmp_path / "g3.paperproject")
    pipe = PaperAnalysisPipeline()

    st = pipe.ingest_native_proposals(svc, proj.id, {
        "proposals": [{
            "node_id": svc.get_state(proj.id).nodes[-1].id,
            "kind": "replace",
            "target_quote": "The first premise holds under finite variance.",
            "revised_text": "Under finite variance, the first premise holds.",
            "title": "Version A",
        }]
    })
    pid = st.proposals[0].id
    pkt = pipe.export_native_packet(svc, proj.id, stage="score")
    assert pkt["evaluation_run_id"] and pkt["candidate_hash"]

    # Mutate proposal text to Version B AFTER exporting score packet!
    svc.edit_proposal(proj.id, pid, new_text="Completely different Version B text.")

    stale_scores = {
        "evaluation_run_id": pkt["evaluation_run_id"],
        "summary_zh": "Old A review",
        "items": [{
            "proposal_id": pid,
            "scientific_fidelity_pass": True,
            "evidence_status": "verified",
            "scientific_fidelity_score": 9.0,
            "curiosity_and_pull_score": 8.0,
            "coherence_fit_score": 8.5,
            "voice_naturalness_score": 8.5,
            "overall_edit_score": 8.5,
            "verdict": "strong_upgrade",
            "rationale_zh": "Good for A",
        }],
    }
    with pytest.raises(ValueError, match="Stale Gate 3 score"):
        pipe.ingest_native_scores(svc, proj.id, stale_scores)

    # Re-export packet for Version B, then test incomplete dual-harness requirement
    pkt_b = pipe.export_native_packet(svc, proj.id, stage="score")
    rep = pipe.ingest_native_scores(svc, proj.id, {
        **stale_scores,
        "evaluation_run_id": pkt_b["evaluation_run_id"],
        "candidate_hash": pkt_b["candidate_hash"],
        "proposal_hashes": pkt_b["proposal_hashes"],
        "required_harness_count": 2,
    })
    assert rep["complete_consensus"] is False
    assert rep["missing_required_harnesses"] == 1
    assert rep["edits"][0]["scientific_fidelity_pass_all"] is False


def test_p05_rationale_ledger_blocks_generic_and_tampered_entries():
    """Substantive edits must carry non-generic rationales, scientific invariants, and complete node coverage."""
    chash = "d" * 64
    bad_edit = build_atomic_record(
        edit_id="E1",
        transaction_id="TX1",
        candidate_hash=chash,
        category="scientific_clarification",
        source_node_ids=["n1"],
        original_excerpt="We add a second stage.",
        revised_excerpt="Stage 2 measures variance before updating.",
        rationale=StructuredEditorialRationale(
            observed_problem="Improved clarity.",
            intervention="Rewrote it.",
            mechanism_of_improvement="Better flow.",
            scientific_invariants=[],
        ),
    )
    bad_ledger = RationaleLedger(
        project_id="p1",
        revision_id="rev1",
        candidate_hash=chash,
        transactions=[
            EditorialTransactionRecord(
                transaction_id="TX1",
                title="Clarify stage 2",
                candidate_hash=chash,
                global_intent="Connect stage 2 to noisy gradient motivation in §1.",
                atomic_edits=[bad_edit],
            )
        ],
    )
    rep_bad = verify_rationale_ledger(bad_ledger, expected_candidate_hash=chash, changed_node_ids={"n1", "n2"})
    assert rep_bad.passed is False
    v_codes = {v.code for v in rep_bad.violations}
    assert {
        "generic_or_empty_observed_problem",
        "generic_or_empty_intervention",
        "generic_or_empty_mechanism",
        "missing_scientific_invariants",
        "unaccounted_changed_nodes",
    } <= v_codes

    good_edit = build_atomic_record(
        edit_id="E1",
        transaction_id="TX1",
        candidate_hash=chash,
        category="scientific_clarification",
        source_node_ids=["n1"],
        original_excerpt="We add a second stage.",
        revised_excerpt="Stage 1 picks a direction; Stage 2 measures its variance before committing the update.",
        rationale=StructuredEditorialRationale(
            observed_problem="Original text names a second optimization stage without specifying the missing information it acquires.",
            source_evidence=[RationaleEvidenceRef(ref_kind="equation", ref_id="eq:7", page_or_section="§3.2")],
            likely_misinterpretation="Readers may treat stage 2 as an ad-hoc regularizer rather than a variance estimator.",
            intervention="Contrast stage 1's blind direction choice with stage 2's variance measurement.",
            mechanism_of_improvement="Connects Algorithm 1 steps 3-6 directly to the noisy-update motivation posed in §1.",
            scientific_invariants=["No claim of global nonconvex convergence; finite-variance assumption preserved."],
            falsifiable_reader_prediction="Cold readers predict oscillation when stage 2 variance measurement is ablated.",
        ),
    )
    good_ledger = RationaleLedger(
        project_id="p1",
        revision_id="rev1",
        candidate_hash=chash,
        transactions=[
            EditorialTransactionRecord(
                transaction_id="TX1",
                title="Clarify stage 2",
                candidate_hash=chash,
                global_intent="Connect stage 2 to noisy gradient motivation in §1.",
                atomic_edits=[good_edit],
            )
        ],
    )
    rep_good = verify_rationale_ledger(good_ledger, expected_candidate_hash=chash, changed_node_ids={"n1"})
    assert rep_good.passed is True
    assert rep_good.complete_coverage is True


def test_sanitized_612_operators_and_v10_synchronized_standards():
    """Verify 0 regex-corrupted 'the the proposed method' operators, 0 empty Pass B tags, and 0 doc stat drift."""
    ops = load_transferable_operators()
    assert len(ops) == 612
    assert sum(1 for o in ops if "the the proposed method" in json.dumps(o).lower()) == 0
    assert sum(1 for o in ops if not o.get("bottleneck_tags")) == 0
    assert sum(
        1 for o in ops
        if not o.get("preconditions") or not o.get("forbidden_inferences")
        or not o.get("failure_conditions") or not o.get("reader_test")
    ) == 0
    a15_b3 = next(o for o in ops if o["operator_id"] == "OP_A15_B3")
    assert "before scoring novelty" in a15_b3["editorial_action"][0]

    prompt_v10 = format_v10_first_principles_prompt_en("theory")
    assert "EXECUTABLE MENTAL MODEL" in prompt_v10
    assert "7 FALSIFIABLE TESTS" in prompt_v10
    assert "4.679" in prompt_v10 and "4.381" in prompt_v10 and "78.4%" in prompt_v10

    repo_root = Path(__file__).resolve().parents[1]
    v9_doc = (repo_root / "docs" / "V9_THREE_LAYER_STANDARD.md").read_text(encoding="utf-8")
    assert "4.679" in v9_doc and "4.381" in v9_doc and "78.4%" in v9_doc
    assert "98 distinct exact introduction move sequences" in v9_doc
    assert (repo_root / "docs" / "V10_FIRST_PRINCIPLES_STANDARD.md").is_file()
