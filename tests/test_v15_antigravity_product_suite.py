"""Paper Studio v15 — Product, Research, Primary Classic Deep Reads, Visuals & 3-Arm Eval Suite.

Strictly uses original synthetic or legally public test fixtures (ZERO private paths or private paper strings).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from paperstudio.corpus import (
    ExemplarCorpus,
    load_primary_deep_reads,
    summarize_primary_deep_reads,
)
from paperstudio.corpus.benchmarks import (
    format_360_benchmark_prompt_block,
    get_360_craft_laws,
    get_benchmark_group,
    get_corpus_version_binding,
    get_reusable_writing_standard,
)
from paperstudio.evaluation import (
    ArmEvaluationRecord,
    ArmProvenanceReceipt,
    BehavioralTaskItemResult,
    PerDimensionScore,
    ThreeArmBlindEvaluation,
    build_balanced_block_schedule,
    summarize_three_arm_evaluation,
)
from paperstudio.research import (
    CommitmentPayoffCheck,
    DeliveredArtifactCheck,
    FivePassReconstructionLedger,
    NarrativeRouteCandidate,
    ObjectionResolution,
    RefutableScientificClaim,
    audit_five_pass_ledger,
    build_research_bundle,
    clear_persisted_evidence_freezes,
)
from paperstudio.research.expression_track import save_persisted_evidence_freeze
from paperstudio.service import PaperStudioService
from paperstudio.visuals import (
    FigureArgumentContract,
    VisualDataLineage,
    VisualSpecV11,
    audit_figure_geometry_v15,
    check_palette_accessibility,
    verify_visual_v11,
)


def test_v15_single_source_corpus_binding_eliminates_split_truth() -> None:
    """Verify get_benchmark_group, get_360_craft_laws, and _standard agree 100% with live descriptive_style_stats."""
    binding = get_corpus_version_binding("overall")
    assert binding["intro_words_median_live"] == 680.0
    assert binding["intro_words_measurable_n"] == 117
    assert binding["corpus_sha256"]

    grp = get_benchmark_group("overall")
    craft = get_360_craft_laws("overall")
    std = get_reusable_writing_standard("overall")
    prompt_block = format_360_benchmark_prompt_block("overall", lang="en")

    assert grp["metrics"]["intro_total_words"]["median"] == 680.0
    assert craft["intro_total_words"]["median"] == 680.0
    assert std["intro_architecture_standard"]["intro_total_words"]["median"] == 680.0
    assert "680 words" in prompt_block
    assert grp["corpus_binding"]["corpus_sha256"] == binding["corpus_sha256"]


def test_v15_primary_deep_reads_four_tests_and_deep_read_status_separation() -> None:
    """Verify §4 primary-source 4-test records & ExemplarCorpus deep_read_status separation."""
    reg = load_primary_deep_reads()
    summary = summarize_primary_deep_reads()
    assert len(reg.records) == 8
    assert summary["total_deep_read_4tests"] == 3
    assert summary["landmarks_n"] == 3
    assert summary["confounder_matched_controls_n"] == 0
    assert {"M03_GAN", "M01_ResNet", "M02_Transformer"} == set(summary["paper_ids"])
    assert len(summary["unverified_paper_ids"]) == 5
    assert "SS2010_JMLR" in summary["unverified_paper_ids"]
    assert "REFUTED_BY_COUNTEREXAMPLE" in summary["perturbation_verdicts"]
    assert "PROOF_BREAKS_CONCLUSION_OPEN" in summary["perturbation_verdicts"]
    for rec in reg.records:
        expected = "PRIMARY_PAGE_VERIFIED_4TESTS" if rec.pdf_sha256 else "COLLECTED_STATS_ONLY"
        assert rec.deep_read_status == expected
        assert rec.explicitly_stated_limits and rec.derived_by_us_critiques and rec.editorial_transplant_hazards

    corpus = ExemplarCorpus()
    st = corpus.stats()
    assert "by_deep_read_status" in st
    assert sum(st["by_deep_read_status"].values()) == st["total"]


def test_v15_science_stop_gate_does_not_self_defeat_on_preamble_or_comments(tmp_path: Path) -> None:
    """Regression for uncontaminated defect #14: preamble \\newtheorem & commented %\\begin{proof} must NOT disable stop-gate."""
    svc = PaperStudioService()
    unproved = tmp_path / "unproved.tex"
    unproved.write_text(
        "\\documentclass{article}\n"
        "\\newtheorem{theorem}{Theorem}\n"
        "\\begin{document}\n"
        "\\section{Introduction}\n"
        "We prove Theorem 1 achieves state-of-the-art accuracy on every dataset.\n"
        "% \\begin{proof} omitted comment \\end{proof}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    proj = svc.open_project(unproved, project_dir=tmp_path / "unproved.paperproject")
    bundle = build_research_bundle(svc.get_state(proj.id))
    assert bundle.science_track.sufficiency_gate.status == "STOP_EVIDENCE_GAP"
    assert bundle.science_track.sufficiency_gate.should_halt_polishing is True

    # Also verify end_node never lands on \end{document} and clear_persisted_evidence_freezes unblocks cleanly
    end_cp = next(cp for cp in bundle.expression_track.forward_checkpoints if cp.stage == "ending")
    assert "\\end{document}" not in end_cp.inferable_now

    save_persisted_evidence_freeze(
        str(tmp_path / "unproved.paperproject"),
        trigger_table="descriptive_style_stats",
        changed_evidence_ids=["DSS-classics_134-intro_total_words"],
    )
    cleared = clear_persisted_evidence_freezes(str(tmp_path / "unproved.paperproject"))
    assert cleared == []


def test_v15_five_pass_reconstruction_ledger_rejects_splicing_and_enforces_keep_original() -> None:
    """Verify §5 five-pass ledger enforces >=3 distinct routes, keep_original, no Frankenstein splice, and Pass 5 hard caps."""
    with pytest.raises(ValueError, match="splice"):
        NarrativeRouteCandidate(
            route_id="bad_splice",
            kind="structural_reordering",
            pitch_30s="Spliced pitch",
            keeper_figure_or_table="Fig. 1",
            driving_reader_question="Why?",
            most_dangerous_misread="Confusion",
            abort_conditions=["Misread increases"],
            spliced_from_multiple_routes=True,
        )

    ledger = FivePassReconstructionLedger(
        manuscript_sha256="abc123",
        pass1_claims=[
            RefutableScientificClaim(
                claim_id="C1",
                scientific_object="Adaptive cache eviction policy",
                conditions_and_quantifiers=["Stationary Zipfian request stream", "Fixed cache capacity M"],
                evidence_pointer="Sec. 3 Theorem 1 & Table 2",
                direction="improves",
                magnitude_or_rate="O(log M) miss reduction",
            )
        ],
        pass2_routes=[
            NarrativeRouteCandidate(
                route_id="R0_keep",
                kind="keep_original",
                pitch_30s="Keep author's original proof-first structure with factual repairs only.",
                keeper_figure_or_table="Table 1",
                driving_reader_question="Does adaptive eviction beat LRU under Zipfian skew?",
                most_dangerous_misread="Dense opening delays operational decision.",
                abort_conditions=["Unacceptable Page-1 comprehension lag"],
            ),
            NarrativeRouteCandidate(
                route_id="R1_restrained",
                kind="restrained_edit",
                pitch_30s="State LRU failure mode on p.1 then introduce two-tier cache bound cleanly.",
                keeper_figure_or_table="Fig. 1 miss-rate curve",
                driving_reader_question="When does a second frequency tier beat a larger flat LRU cache?",
                most_dangerous_misread="Assuming gain holds on uniform random streams.",
                abort_conditions=["Uniform-stream caveat dropped"],
            ),
            NarrativeRouteCandidate(
                route_id="R2_structural",
                kind="structural_reordering",
                pitch_30s="Lead with concrete two-workload trace showing opposite eviction choices before proving the threshold.",
                keeper_figure_or_table="Fig. 1 dual-trace diagram",
                driving_reader_question="Which request patterns justify reserving capacity for frequency sketches?",
                most_dangerous_misread="Implying lower wall-clock latency without memory-overhead check.",
                abort_conditions=["Readers infer latency speedup on uniform workloads"],
            ),
        ],
        pass3_objection_steps=[
            ObjectionResolution(
                page_or_section="Sec. 2",
                reader_stop_question="Does the frequency sketch overhead outweigh hit-rate gains on uniform streams?",
                required_next_evidence="Table 2 reports uniform-stream degradation explicitly and bounds the crossover at alpha=1.2.",
            )
        ],
        pass4_commitments=[
            CommitmentPayoffCheck(
                promise_text="Adaptive eviction beats flat LRU under Zipfian skew > 1.2",
                promise_source="abstract",
                resolved_locator="Theorem 1 (p. 4) & Table 2 (p. 7)",
                resolved=True,
            )
        ],
        pass5_delivery=DeliveredArtifactCheck(
            venue="ICML",
            year=2027,
            official_policy_url="https://icml.cc/Conferences/2027/AuthorInstructions",
            verified_date="2026-12-31",
            main_body_pages=8,
            main_body_hard_limit=8,
            total_pages=16,
            passed=True,
        ),
        selected_route_id="R1_restrained",
    )
    res = audit_five_pass_ledger(ledger)
    assert res["passed"] is True
    assert res["keep_original_eligible"] is True
    assert res["route_count"] == 3


def test_v15_visual_engine_hard_blocks_diffusion_and_audits_geometry(tmp_path: Path) -> None:
    """Verify §6 hard ban on diffusion/AI-generated figures, FigureArgumentContract, CVD check, and PDF collision audit."""
    spec_ai = VisualSpecV11(
        figure_id="fig_ai_forbidden",
        claim_ids=["C1"],
        question_answered="Compare two regimes.",
        grammar_archetype="regime_map",
        backend="svg",
        svg_source='<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="10" height="10"/></svg>',
        lineage=VisualDataLineage(
            evidence_type="CONCEPTUAL",
            source_description="Synthetic schematic",
            explicitly_marked_conceptual=True,
            ai_generated_media=True,
            ai_editorial_permission_documented=True,
        ),
        argument_contract=FigureArgumentContract(
            before_reader_judgment="Reader expects linear scaling.",
            after_reader_judgment="Reader sees phase boundary at alpha=1.2.",
        ),
    )
    rep = verify_visual_v11(spec_ai, venue_forbids_unapproved_ai_images=False)
    assert rep.status == "FAIL"
    assert any("prohibits diffusion" in b for b in rep.blocking_reasons)

    ratio, warns = check_palette_accessibility(["#192D36", "#006A79", "#A63D12"])
    assert ratio == 1.0
    assert warns == []

    # Verify missing PDF handled cleanly without crash
    geo = audit_figure_geometry_v15(tmp_path / "does_not_exist.pdf")
    assert geo.passed is False


def test_v15_three_arm_eval_harness_and_balanced_schedule(tmp_path: Path) -> None:
    """Verify §8 3-arm A/B/C harness bans fake 48h recall, separates 8 dims without averaging, and flags C < B."""
    with pytest.raises(ValueError, match="48-hour"):
        ArmEvaluationRecord(
            arm="arm_c_paper_studio_v15",
            pdf_sha256="ccc",
            reader_stratum="general_ml",
            provenance="INTERNAL_SIMULATION_ONLY",
            delayed_recall_48h_measured=True,
        )

    ev = ThreeArmBlindEvaluation(
        paper_id="SYN-UNSEEN-01",
        is_unseen_holdout=True,
        protocol_sha256="proto123",
        arms=[
            ArmProvenanceReceipt(arm="arm_a_science_fixed_original", pdf_sha256="aaa"),
            ArmProvenanceReceipt(arm="arm_b_skilled_editor_control", pdf_sha256="bbb"),
            ArmProvenanceReceipt(arm="arm_c_paper_studio_v15", pdf_sha256="ccc", uses_paper_studio_v15=True),
        ],
        records=[
            ArmEvaluationRecord(
                arm="arm_a_science_fixed_original",
                pdf_sha256="aaa",
                reader_id="reader-aaa",
                reader_stratum="general_ml",
                provenance="INTERNAL_SIMULATION_ONLY",
                behavioral_items=[
                    BehavioralTaskItemResult(item_id="q1", kind="positive_application", decision_correct=True, justification_correct=True),
                    BehavioralTaskItemResult(item_id="q2", kind="broken_condition_near_miss", decision_correct=False, justification_correct=False, confident_wrong_attribution=True),
                    BehavioralTaskItemResult(item_id="q3", kind="missing_info_abstain", decision_correct=True, justification_correct=True),
                ],
                dimension_scores=[PerDimensionScore(dimension="human_readability", score_0_to_10=7.5, target_threshold=9.5)],
            ),
            ArmEvaluationRecord(
                arm="arm_b_skilled_editor_control",
                pdf_sha256="bbb",
                reader_id="reader-bbb",
                reader_stratum="general_ml",
                provenance="INTERNAL_SIMULATION_ONLY",
                behavioral_items=[
                    BehavioralTaskItemResult(item_id="q1", kind="positive_application", decision_correct=True, justification_correct=True),
                    BehavioralTaskItemResult(item_id="q2", kind="broken_condition_near_miss", decision_correct=True, justification_correct=True),
                    BehavioralTaskItemResult(item_id="q3", kind="missing_info_abstain", decision_correct=True, justification_correct=True),
                ],
                dimension_scores=[PerDimensionScore(dimension="human_readability", score_0_to_10=8.8, target_threshold=9.5)],
            ),
            ArmEvaluationRecord(
                arm="arm_c_paper_studio_v15",
                pdf_sha256="ccc",
                reader_id="reader-ccc",
                reader_stratum="general_ml",
                provenance="INTERNAL_SIMULATION_ONLY",
                behavioral_items=[
                    BehavioralTaskItemResult(item_id="q1", kind="positive_application", decision_correct=True, justification_correct=True),
                    BehavioralTaskItemResult(item_id="q2", kind="broken_condition_near_miss", decision_correct=True, justification_correct=True),
                    BehavioralTaskItemResult(item_id="q3", kind="missing_info_abstain", decision_correct=True, justification_correct=True),
                ],
                dimension_scores=[PerDimensionScore(dimension="human_readability", score_0_to_10=9.5, target_threshold=9.5)],
            ),
        ],
    )
    summary = summarize_three_arm_evaluation(ev)
    assert summary["valid_structure"] is True
    assert summary["composite_total_score_banned"] is True
    assert summary["by_arm"]["arm_c_paper_studio_v15"]["decision_and_justification_accuracy"] == 1.0
    assert summary["by_arm"]["arm_c_paper_studio_v15"]["per_dimension_separate"]["human_readability"]["meets_target"] is True
    assert summary["by_arm"]["arm_c_paper_studio_v15"]["delayed_recall_48h_status"] == "HUMAN_UNVERIFIED"

    sched = build_balanced_block_schedule(blocks=2, out_dir=tmp_path / "blind_sched")
    assert sched["status"] == "DESIGN_ONLY"
    assert sched["human_status"] == "HUMAN_UNVERIFIED"
    assert sched["observations"] == 0
    assert sched["assignments"] == 54
    assert (tmp_path / "blind_sched" / "KEEP_PRIVATE.csv").is_file()
