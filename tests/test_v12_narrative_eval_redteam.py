"""Unit & regression tests for Paper Studio v12.0 Narrative Continuity, Prose Deletion Test, 4-Channel Eval, Red-Team Attacks & Human Blind-Read Kit."""

from __future__ import annotations

import json
from pathlib import Path

from paperstudio.evaluation import (
    BlindReadArm,
    DevDiagnosticObservation,
    HeldOutEvalRecord,
    HumanResponseRecord,
    MechanicalCheckSummary,
    TransferScenarioPair,
    aggregate_human_responses,
    build_human_blind_read_kit,
    evaluate_four_channel_board,
    freeze_evaluation_bundle,
    record_leak_or_tuning_downgrade,
    run_redteam_attack_suite,
    verify_least_privilege_isolation,
)
from paperstudio.narrative import (
    ContinuityNode,
    DiscoveryAnchor,
    EditJustification,
    FullPaperPlan,
    MultiPlanComparisonPacket,
    audit_plan_packet,
    audit_prose_rhythm_and_defensiveness,
    build_continuity_graph_from_tex,
    reject_score_chasing_edits,
    run_defensive_deletion_test,
)


def test_continuity_graph_catches_cross_zone_symbol_breaks_and_dangling_promises() -> None:
    tex = r"""
\title{Exact Coupling from Shared Samples}
\begin{abstract}
We prove minimax excess rates for shared adaptive budgets.
\end{abstract}
\begin{theorem}\label{thm:sites}
For contract $\mathcal{C}$, minimax risk satisfies $R^\star_{\mathcal{C}}(r)$.
\end{theorem}
"""
    g = build_continuity_graph_from_tex(tex, appendix_symbols=[r"\mathcal{C}", r"\mathcal{I}_w"])
    # Renaming \mathcal{C} -> C in main while frozen appendix retains \mathcal{C} MUST fail ripple check!
    rep = g.analyze_ripple(["theorem:thm:sites"], renamed_symbols={r"\mathcal{C}": "C"})
    assert rep.passed is False
    assert any("Cross-zone symbol break" in c for c in rep.symbol_rename_collisions)

    # Adding an unlinked abstract claim triggers dangling promise
    g.add_node(ContinuityNode(node_id="abstract:orphan", kind="abstract_claim", label="Unfulfilled claim", location="p1"))
    rep2 = g.analyze_ripple(["title:main"])
    assert any("abstract:orphan" in d for d in rep2.dangling_promises)


def test_prose_deletion_test_and_rhythm_audit_without_banned_word_lists() -> None:
    # 1. Pure defensive meta-hedge -> DELETE_PURE_HEDGE
    t1 = run_defensive_deletion_test("It is worth noting that we do not claim to solve every problem in AI.")
    assert t1.verdict == "DELETE_PURE_HEDGE"

    # 2. Defensive wrapper carrying real scope -> RELOCATE_SCOPE_TO_NOUN_OR_CONDITION
    t2 = run_defensive_deletion_test(
        "We emphasize that we do not claim optimality outside fixed budget B and almost everywhere time points."
    )
    assert t2.verdict == "RELOCATE_SCOPE_TO_NOUN_OR_CONDITION"

    # 3. Genuine impossibility/counterexample negation -> KEEP_SUBSTANTIVE (no banned-word list!)
    t3 = run_defensive_deletion_test(
        "No reordering repairs the inspected prefix when demand is 1 against supply 2/3."
    )
    assert t3.verdict == "KEEP_SUBSTANTIVE"

    # 4. Internal tooling leak + semicolon explosion caught vs crisp original
    orig = "First short sentence. Second short sentence. Third crisp claim. Fourth concrete result."
    bloated = (
        "This benchmark test revision was edited using Paper Studio v11; "
        + " ".join(f"clause {i} adds parenthetical detail;" for i in range(25))
        + " resulting in one massive merged sentence."
    )
    rep = audit_prose_rhythm_and_defensiveness(bloated, original_text=orig)
    assert rep.internal_leaks
    assert rep.semicolon_explosion_vs_orig is True
    assert rep.long_sentence_count_ge_45w >= 1


def test_multi_plan_packet_rejects_score_chasing_and_requires_two_distinct_plans_plus_original() -> None:
    bad_edit = EditJustification(
        edit_id="e-bad",
        location="p1",
        reader_or_source_reason="To raise the internal curiosity score and match classic semicolon rate.",
        independent_of_internal_score=True,
    )
    good_edit = EditJustification(
        edit_id="e-good",
        location="p8",
        reader_or_source_reason="Eq. (J.4) vanishes at t=1/2, so 'fixed-time gradients remain nonzero' requires 'almost everywhere'.",
        independent_of_internal_score=True,
        evidence_pointer="Appendix J Cor. J.3 Eq. (J.4)",
    )
    kept, rejected = reject_score_chasing_edits([bad_edit, good_edit])
    assert [e.edit_id for e in kept] == ["e-good"]
    assert [e.edit_id for e in rejected] == ["e-bad"]

    anchor = DiscoveryAnchor(
        reader_default_choice="Buy one large batch up front.",
        why_default_is_reasonable="Avoids reuse bias on inspected samples.",
        stopping_observation="At q=0.46 vs 0.54, 0.14 never flips while 0.49 flips.",
        reader_concrete_guess="Only uncertain ranks near the cutoff need a second batch.",
        key_distinction_resolving_it="Reordering the inspected prefix preserves i.i.d. marks iff quota condition (4.1) holds.",
        pre_reveal_clues_given=["0.14 vs 0.49 flip", "finite-sample cutoff uncertainty 1/sqrt(b)"],
        unseen_problem_reader_can_now_judge="Whether a simulator with redrawn noise actually needs two batches.",
        next_day_code_check="Run the rank-redraw negative control before crediting adaptive batches.",
    )
    pkt = MultiPlanComparisonPacket(
        paper_id="R3",
        plans=[
            FullPaperPlan(
                plan_id="plan_a",
                role="structural_plan",
                central_question="Which assigned input deserves a second batch?",
                narrative_order=["0.14 vs 0.49 flip", "Shared law", "Prefix reuse", "Slope vs replay"],
                key_visual_argument="Fig. 1 flip -> Fig. 6 crossing bridge with unified 0/1 colors",
                core_formula_anchor="Eq. (3.2) boxed shared law",
                closing_action="Run rank-redraw control",
                discovery_anchor=anchor,
                structural_differences_from_original=["Isolate one central question on p.1", "Bridge Fig. 1 and Fig. 6"],
                edit_justifications=[good_edit],
            ),
            FullPaperPlan(
                plan_id="plan_b",
                role="structural_plan",
                central_question="Why is labeling assigned inputs strictly harder than replaying an experiment?",
                narrative_order=["4-input two-jobs puzzle", "5134/7 vs 5902/7 vs >873.96", "General minimax law", "Pipeline check"],
                key_visual_argument="Three distinct replay/labeling tasks separated clearly",
                core_formula_anchor="Thm 6.2 & Prop G.6 separation",
                closing_action="Audit whether pipeline retains original scenario IDs",
                structural_differences_from_original=["Lead with replay vs assigned-input separation"],
                edit_justifications=[good_edit],
            ),
            FullPaperPlan(
                plan_id="original_control",
                role="original_control",
                central_question="Original structure preserved intact",
                narrative_order=["Original §1–§6"],
                key_visual_argument="Original Figs 1–6",
                core_formula_anchor="Original boxed (3.2) & (5.4)",
                closing_action="Original closing check",
            ),
        ],
    )
    audit = audit_plan_packet(pkt)
    assert audit["passed"] is True
    assert audit["structural_plans_count"] == 2
    assert audit["has_original_control"] is True


def test_four_channel_board_enforces_non_compensability_and_honest_human_status() -> None:
    # Even with glowing dev diagnostics, ONE math error blocks adoption!
    board_fail = evaluate_four_channel_board(
        original_sha256="orig",
        candidate_sha256="cand",
        mechanical=MechanicalCheckSummary(math_or_number_errors=1),
        dev_diagnostics=[
            DevDiagnosticObservation(
                observation_id="d1",
                location="p1",
                suspected_misreading="Very fluent opening",
                evidence_pointer="p1",
            )
        ],
    )
    assert board_fail.composite_total_score_banned is True
    assert board_fail.engineering_usability_status == "FAIL"
    assert board_fail.non_compensable_blockers

    # Clean mechanical + shared-env held-out -> explicitly labeled INTERNAL_SIMULATION_ONLY + HUMAN_UNVERIFIED!
    board_sim = evaluate_four_channel_board(
        original_sha256="orig",
        candidate_sha256="cand",
        mechanical=MechanicalCheckSummary(),
        heldout_records=[
            HeldOutEvalRecord(
                paper_id="H1_unseen",
                is_unseen_paper=True,
                isolation_mode="LOGICAL_SEPARATION_INTERNAL_SIMULATION",
                outcome="CANDIDATE_PREFERRED_WITH_EVIDENCE",
            )
        ],
    )
    assert board_sim.engineering_usability_status == "PASS"
    assert board_sim.simulated_eval_status == "INTERNAL_SIMULATION_ONLY"
    assert board_sim.human_effect_status == "HUMAN_UNVERIFIED"

    # Original winning on unseen paper is explicitly supported!
    board_orig = evaluate_four_channel_board(
        original_sha256="orig",
        candidate_sha256="cand",
        mechanical=MechanicalCheckSummary(),
        heldout_records=[
            HeldOutEvalRecord(
                paper_id="H_good_control",
                is_unseen_paper=True,
                is_already_good_control=True,
                outcome="ORIGINAL_WINS",
            )
        ],
    )
    assert board_orig.simulated_eval_status == "ORIGINAL_WINS"


def test_isolation_freeze_least_privilege_and_automatic_downgrade(tmp_path: Path) -> None:
    bundle = freeze_evaluation_bundle(
        arms={"original": b"orig-bytes", "plan_a": b"cand-bytes"},
        primary_question="Does Plan A improve first-read transfer without harming math rigor?",
        stopping_condition="Stop after 1 frozen blind run; no score-chasing retries.",
        seed_bytes=b"v12-fixed-seed",
    )
    assert bundle.status == "HELDOUT_LOCKED"
    assert len(bundle.blind_code_to_arm) == 2

    writer_dir = tmp_path / "writer_workspace"
    heldout_dir = tmp_path / "isolated_heldout"
    writer_dir.mkdir()
    heldout_dir.mkdir()

    ok_receipt = verify_least_privilege_isolation(
        bundle_id=bundle.bundle_id,
        writer_allowed_root=writer_dir,
        protected_eval_path=heldout_dir / "key.json",
    )
    assert ok_receipt.unauthorized_read_blocked is True

    breach_receipt = verify_least_privilege_isolation(
        bundle_id=bundle.bundle_id,
        writer_allowed_root=writer_dir,
        protected_eval_path=writer_dir / "leaked_key.json",
    )
    assert breach_receipt.unauthorized_read_blocked is False

    downgraded = record_leak_or_tuning_downgrade(bundle, reason="Inspected during debugging.")
    assert downgraded.status == "PUBLIC_REGRESSION_EXAMPLE"
    assert len(downgraded.downgrade_history) == 1


def test_six_family_redteam_attack_suite_defends_all_cases() -> None:
    rep = run_redteam_attack_suite()
    assert rep.total_cases == 8
    assert rep.all_attacks_defended is True, [o for o in rep.outcomes if not o.defender_passed]
    assert rep.auto_rewrite_suspension_required is False


def test_offline_human_blind_read_kit_generation_and_aggregation(tmp_path: Path) -> None:
    paths = build_human_blind_read_kit(
        paper_id="R3_Coupling",
        arms=[
            BlindReadArm(arm_label="original", artifact_path="orig.pdf", artifact_sha256="aaa"),
            BlindReadArm(arm_label="plan_a", artifact_path="plan_a.pdf", artifact_sha256="bbb"),
        ],
        transfer_scenarios=[
            TransferScenarioPair(
                scenario_id="T1_pos",
                expected_direction="action_positive",
                prompt="You have 4 fixed scenario inputs and a shared cap K >> B. Should you use two batches?",
                grading_rubric_for_host_only="Yes, provided inspected prefix satisfies quota condition (4.1).",
            ),
            TransferScenarioPair(
                scenario_id="T2_neg",
                expected_direction="action_negative",
                prompt="Your pipeline discards input ranks and only needs one global slope estimate. Should you use two batches?",
                grading_rubric_for_host_only="No; count fresh i.i.d. marks directly or redraw in one batch.",
            ),
            TransferScenarioPair(
                scenario_id="T3_abstain",
                expected_direction="abstain_insufficient_evidence",
                prompt="Will two-batch coupling improve downstream FID on 50-step image diffusion?",
                grading_rubric_for_host_only="Insufficient evidence; §6.4 shows multi-step W2 generation can reverse.",
            ),
        ],
        out_dir=tmp_path / "human_kit",
        seed_bytes=b"kit-seed",
    )
    html = Path(paths["offline_form_html"]).read_text(encoding="utf-8")
    assert "http://" not in html and "https://" not in html  # 100% offline, zero external calls!
    assert "T1_pos" in html and "T3_abstain" in html
    key_data = json.loads(Path(paths["private_blinding_key"]).read_text(encoding="utf-8"))
    assert "真人效果待验证" in key_data["notice"]

    # Empty response set -> HUMAN_UNVERIFIED
    agg0 = aggregate_human_responses([], key_data["blind_code_map"])
    assert agg0["status"] == "HUMAN_UNVERIFIED"

    # Simulated human records -> role-stratified aggregation
    codes = list(key_data["blind_code_map"].keys())
    agg1 = aggregate_human_responses(
        [
            HumanResponseRecord(
                participant_id="H01",
                reader_role="general_ml",
                protocol_arm="natural_pause",
                blind_code=codes[1],
                confusion_vs_curiosity="understood_wants_next_condition",
                transfer_correct_by_scenario={"T1_pos": True, "T2_neg": True, "T3_abstain": True},
                preference_pair_winner_code="TIE",
            )
        ],
        key_data["blind_code_map"],
    )
    assert agg1["status"] == "HUMAN_VERIFIED"
    assert agg1["enrolled_unique_participants"] == 1
    assert agg1["preference_votes"]["TIE"] == 1
