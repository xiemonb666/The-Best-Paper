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
\title{A Slot Bound for Greedy Graph Scheduling}
\begin{abstract}
We bound the number of slots needed for unit jobs with pairwise conflicts.
\end{abstract}
\begin{theorem}\label{thm:sites}
For a finite simple conflict graph $\mathcal{C}$, the greedy scheduler uses at most $\Delta(\mathcal{C})+1$ slots.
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
        "We emphasize that we do not claim an upper bound for jobs of arbitrary duration."
    )
    assert t2.verdict == "RELOCATE_SCOPE_TO_NOUN_OR_CONDITION"

    # 3. Genuine impossibility/counterexample negation -> KEEP_SUBSTANTIVE (no banned-word list!)
    t3 = run_defensive_deletion_test(
        "No reordering can schedule three pairwise conflicting jobs in two slots."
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
        reader_or_source_reason="A star can use two slots. Replace the equality with an upper bound.",
        independent_of_internal_score=True,
        evidence_pointer="Lemma 2 and the star in Figure 2",
    )
    kept, rejected = reject_score_chasing_edits([bad_edit, good_edit])
    assert [e.edit_id for e in kept] == ["e-good"]
    assert [e.edit_id for e in rejected] == ["e-bad"]

    anchor = DiscoveryAnchor(
        reader_default_choice="Treat the degree bound as a prediction of the schedule length.",
        why_default_is_reasonable="A clique uses all of the slots allowed by the bound.",
        stopping_observation="A star and a clique can have equal maximum degree and different schedules.",
        reader_concrete_guess="The neighbors of the late job might share their slot.",
        key_distinction_resolving_it="Only distinct slots on earlier neighbors are forbidden.",
        pre_reveal_clues_given=["Draw a five-leaf star", "Schedule all leaves first"],
        unseen_problem_reader_can_now_judge="Does a high degree alone force many slots?",
        next_day_code_check="Count distinct forbidden slots instead of all earlier neighbors.",
    )
    pkt = MultiPlanComparisonPacket(
        paper_id="synthetic-schedule",
        plans=[
            FullPaperPlan(
                plan_id="plan_a",
                role="structural_plan",
                central_question="Which slots can the last job use?",
                narrative_order=["Star", "Clique", "Blocked slots", "Upper bound"],
                key_visual_argument="Color equally scheduled leaves with the same shade.",
                core_formula_anchor="Distinct occupied slots are bounded by degree.",
                closing_action="Compute the set of forbidden slots.",
                discovery_anchor=anchor,
                structural_differences_from_original=["Lead with a star", "Juxtapose the clique"],
                edit_justifications=[good_edit],
            ),
            FullPaperPlan(
                plan_id="plan_b",
                role="structural_plan",
                central_question="Can reversing the job order change the schedule length?",
                narrative_order=["Path graph", "Two orders", "Three slots versus two", "Greedy proof"],
                key_visual_argument="Show the same four vertices under two different schedules.",
                core_formula_anchor="A proper two-coloring of a path is optimal when it has an edge.",
                closing_action="Test a new ordering on a longer path.",
                structural_differences_from_original=["Start with the order dependence of the greedy rule"],
                edit_justifications=[good_edit],
            ),
            FullPaperPlan(
                plan_id="original_control",
                role="original_control",
                central_question="Original structure preserved intact",
                narrative_order=["Original §1–§6"],
                key_visual_argument="Original Figs 1–6",
                core_formula_anchor="Original degree bound",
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
        paper_id="schedule-study",
        arms=[
            BlindReadArm(arm_label="original", artifact_path="orig.pdf", artifact_sha256="aaa"),
            BlindReadArm(arm_label="plan_a", artifact_path="plan_a.pdf", artifact_sha256="bbb"),
        ],
        transfer_scenarios=[
            TransferScenarioPair(
                scenario_id="T1_pos",
                expected_direction="action_positive",
                prompt="Can all leaves of a star share a slot when no two leaves conflict?",
                grading_rubric_for_host_only="Yes, the leaves form an independent set.",
            ),
            TransferScenarioPair(
                scenario_id="T2_neg",
                expected_direction="action_negative",
                prompt="Can the three jobs in a triangle be scheduled in two slots?",
                grading_rubric_for_host_only="No, every pair of jobs conflicts.",
            ),
            TransferScenarioPair(
                scenario_id="T3_abstain",
                expected_direction="abstain_insufficient_evidence",
                prompt="Will the greedy order also reduce the energy used by the processors?",
                grading_rubric_for_host_only="Insufficient evidence. The objective counts time slots.",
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
