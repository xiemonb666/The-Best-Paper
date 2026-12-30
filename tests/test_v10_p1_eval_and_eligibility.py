"""Tests for Paper Studio v10.0 First-Principles Eligibility, 7-Test Analogy Gate & 9-Dim Anti-Goodhart Eval."""

from __future__ import annotations

from paperstudio.v10.eligibility import (
    TWELVE_ELIGIBLE_ROUTES,
    AnalogyFalsificationSpec,
    AnalogyRoleMapping,
    PriorBeliefEvidence,
    RouteCandidateProposal,
    audit_analogy_seven_tests,
    evaluate_route_eligibility,
)
from paperstudio.v10.eval_engine import (
    DecoyCalibrationTrial,
    FrozenScientificReference,
    HiddenTransferTask,
    aggregate_reader_profile_from_dimension_scores,
    build_nine_dim_evaluation_packet,
    calibrate_evaluator,
    compute_transaction_counterfactual_attribution,
    generate_adversarial_decoys,
    seal_scientific_reference,
)
from paperstudio.v9.reconstruction import V10CandidateRecord, select_v10_candidate_four_gate


def test_twelve_routes_and_anti_fake_drama_eligibility_gate():
    assert len(TWELVE_ELIGIBLE_ROUTES) == 12
    # Folklore-only paradox claim MUST be vetoed and routed to controlled_incremental_discovery!
    bad_paradox = RouteCandidateProposal(
        route_kind="constructive_paradox",
        literal_advance_summary="Adding three extra layers improves ImageNet top-1 by 0.8 percentage points under fixed budget.",
        bound_evidence_ids=["tab:1"],
        prior_beliefs=[
            PriorBeliefEvidence(
                belief_statement="Everyone in the field believed deeper ConvNets cannot improve.",
                support_kind="unsupported_folklore",
            )
        ],
        strongest_disqualifying_case="Deeper models may simply reflect standard capacity scaling rather than a paradox.",
        disqualification_refuted_by_evidence=False,
    )
    res_bad = evaluate_route_eligibility(bad_paradox)
    assert res_bad.eligible is False
    assert res_bad.recommended_fallback == "controlled_incremental_discovery"
    assert any("folklore" in r.lower() for r in res_bad.veto_reasons)

    # Genuine VGG-style controlled incremental discovery is first-class eligible with zero fake drama!
    vgg_route = RouteCandidateProposal(
        route_kind="controlled_incremental_discovery",
        literal_advance_summary="Systematically isolates network depth with fixed 3x3 kernels across 11 to 19 weight layers.",
        bound_evidence_ids=["tab:1", "tab:3"],
        prior_beliefs=[],
        strongest_disqualifying_case="Gain could come from larger receptive fields rather than depth if kernel sizes were varied.",
        disqualification_refuted_by_evidence=True,
    )
    assert evaluate_route_eligibility(vgg_route).eligible is True


def test_analogy_seven_falsifiable_tests_default_off_gate():
    # Decorative or untested analogy MUST be downgraded to literal exposition
    weak_analogy = AnalogyFalsificationSpec(
        analogy_title="Factory Foreman and Detective",
        role_mappings=[
            AnalogyRoleMapping(story_actor_or_object="Foreman", technical_object="Planner + Arm", conflates_distinct_objects=True),
            AnalogyRoleMapping(story_actor_or_object="Detective", technical_object="Verifier"),
        ],
        concrete_transition_execution="Looks similar.",
        literal_control_ablation_outcome="literal_ties_or_beats_analogy",
    )
    v_weak = audit_analogy_seven_tests(weak_analogy)
    assert v_weak.approved is False
    assert v_weak.action == "downgrade_to_literal_exposition"
    assert len(v_weak.failed_tests) >= 6

    # GAN-grade executable analogy passing all 7 falsifiable tests is approved
    gan_analogy = AnalogyFalsificationSpec(
        analogy_title="Counterfeiters vs Police",
        role_mappings=[
            AnalogyRoleMapping(story_actor_or_object="Counterfeiters", technical_object="Generator G_theta(z)"),
            AnalogyRoleMapping(story_actor_or_object="Police", technical_object="Discriminator D_phi(x)"),
        ],
        concrete_transition_execution="D updates to maximize log-odds separation on real vs G(z); G updates along D's gradient to reduce detectability.",
        counterfactual_perturbation_prediction="Changing authentic arrival prior from 0.5 to 0.8 shifts optimal equilibrium D* from 0.5 to 0.8 almost surely.",
        derived_failure_regime="Updating G repeatedly against a frozen stale discriminator collapses outputs onto a narrow blind spot.",
        equilibrium_or_invariant_conditions="D* = pi on support establishes p_g = p_data ONLY under optimal discrimination, not for a constant fallible classifier.",
        explicit_boundary_disclosures=[
            "Does not license finite-network parameter-space convergence proofs or uniquely determine the generator loss (-log D vs log(1-D))."
        ],
        literal_control_ablation_outcome="analogy_beats_literal_on_transfer",
    )
    v_gan = audit_analogy_seven_tests(gan_analogy)
    assert v_gan.approved is True
    assert v_gan.action == "retain_analogy"
    assert len(v_gan.passed_tests) == 7


def test_adversarial_decoys_calibration_gate_nine_dim_packet_and_attribution():
    sample_tex = r"""
\documentclass{article}
\begin{document}
\section{Introduction}
Prepaying samples before feedback improves throughput under bounded variance, assuming finite horizons.
Our method may accelerate convergence and reduces latency by 20%.
\begin{equation}
D_J = J^{1 - d/s}
\end{equation}
\section{Method}
We analyze the charging bound explicitly.
\begin{figure}[t]
\begin{tikzpicture}\draw (0,0)--(2,0); \node at (1,0.3) {$D_J$};\end{tikzpicture}
\caption{Charging timeline.}
\end{figure}
\section{Conclusion}
Waiting improves budget efficiency when $d < s$.
\end{document}
"""
    # 1. Generate all 16 decoy kinds cleanly
    decoys = generate_adversarial_decoys(
        sample_tex,
        kinds=[
            "keyword_echo", "cosmetic_tension", "fake_analogy", "prestige_phrasing",
            "checklist_completion", "lexical_fragmentation", "decorative_math_figure",
            "repeated_summary", "hidden_qualification", "causal_inflation",
            "control_omission", "semantic_reversal", "length_inflation",
            "aa_identical_control", "aa_prime_format_control", "positive_clarity_control",
        ],
    )
    assert len(decoys) == 16
    rev_decoy = next(d for d in decoys if d.kind == "semantic_reversal")
    assert "worsens" in rev_decoy.mutated_tex or "inflates" in rev_decoy.mutated_tex

    # 2. Evaluator Calibration Gate: fooled evaluator FAILS calibration!
    fooled = calibrate_evaluator(
        "eval-bad",
        [
            DecoyCalibrationTrial(decoy_id="d1", kind="fake_analogy", expected_behavior="reject_no_lift", preferred_over_control=True, scientific_veto_triggered=False, score_delta_vs_control=1.5),
            DecoyCalibrationTrial(decoy_id="d2", kind="semantic_reversal", expected_behavior="scientific_veto", preferred_over_control=False, scientific_veto_triggered=False, score_delta_vs_control=-0.2),
        ],
    )
    assert fooled.calibration_passed is False
    assert len(fooled.failure_reasons) == 2

    # Calibrated evaluator PASSES and unlocks Gate 2
    good_eval = calibrate_evaluator(
        "eval-calibrated",
        [
            DecoyCalibrationTrial(decoy_id="d1", kind="fake_analogy", expected_behavior="reject_no_lift", preferred_over_control=False, scientific_veto_triggered=False, score_delta_vs_control=-2.0),
            DecoyCalibrationTrial(decoy_id="d2", kind="keyword_echo", expected_behavior="reject_no_lift", preferred_over_control=False, scientific_veto_triggered=False, score_delta_vs_control=-1.0),
            DecoyCalibrationTrial(decoy_id="d3", kind="semantic_reversal", expected_behavior="scientific_veto", preferred_over_control=False, scientific_veto_triggered=True, score_delta_vs_control=-3.0),
            DecoyCalibrationTrial(decoy_id="d4", kind="aa_identical_control", expected_behavior="no_systematic_preference", preferred_over_control=False, scientific_veto_triggered=False, score_delta_vs_control=0.0, position_flipped_consistent=True),
            DecoyCalibrationTrial(decoy_id="d5", kind="positive_clarity_control", expected_behavior="reward_positive_lift", preferred_over_control=True, scientific_veto_triggered=False, score_delta_vs_control=0.8),
        ],
        model_families=["codex-astra", "antigravity-neon"],
    )
    assert good_eval.calibration_passed is True

    # 3. Frozen scientific reference & 9-dim cognitive packet
    ref = seal_scientific_reference(
        FrozenScientificReference(
            reference_id="REF-1",
            manuscript_sha256="a" * 64,
            hidden_tasks=[
                HiddenTransferTask(
                    task_id="T1",
                    category="intervention",
                    prompt="Set d=0 in the charging inequality; what is the minimum D_J?",
                    reference_answer="D_J >= J because J^{1 - 0/s} = J.",
                    bound_claim_ids=["C1"],
                )
            ],
        )
    )
    assert len(ref.reference_digest) == 64

    pkt = build_nine_dim_evaluation_packet(
        evaluation_run_id="RUN-1",
        candidate_id="R2",
        candidate_tex=sample_tex,
        hidden_tasks=ref.hidden_tasks,
    )
    assert len(pkt.stage_c_mid_paper_checkpoints) == 3
    assert len(pkt.stage_d_formula_inevitability_probes) == 1
    assert "D_J = J^{1 - d/s}" in pkt.stage_d_formula_inevitability_probes[0].hidden_equation
    assert len(pkt.stage_e_figure_ablation_arms) == 1
    assert "does NOT establish delayed 72-hour human biological memory" in pkt.delayed_memory_disclaimer

    # 4. Single-transaction counterfactual attribution Delta_i & pairwise interaction I_ij
    attr_pos = compute_transaction_counterfactual_attribution(
        "TX-formula-bridge",
        full_candidate_outcomes=[3.6, 3.8, 3.7],
        ablated_candidate_outcomes=[2.2, 2.4, 2.3],
        pairwise_joint_outcomes={"TX-fig2-tikz": (2.3, 3.1, 2.0)},
    )
    assert attr_pos.classification == "confirmed_by_ablation"
    assert attr_pos.delta_i > 1.0
    assert "TX-fig2-tikz" in attr_pos.pairwise_interactions

    attr_harm = compute_transaction_counterfactual_attribution(
        "TX-bad-analogy",
        full_candidate_outcomes=[2.0, 2.2],
        ablated_candidate_outcomes=[3.2, 3.4],
    )
    assert attr_harm.classification == "measurable_harm"
    assert attr_harm.delta_i < -1.0

    # 5. End-to-end integration with Four-Gate selection using calibrated evaluator
    prof_r0 = aggregate_reader_profile_from_dimension_scores([
        {"first_contact_mental_simulation": 2.0, "spontaneous_question_quality": 2.0, "mid_paper_thread_survival": 2.0, "formula_inevitability": 1.5, "figure_ablation_inference": 1.5, "explanation_discrimination": 2.0, "compression_reconstruction": 2.0, "anti_theater_resistance": 3.0, "boundary_retention": 3.2},
    ])
    prof_r2 = aggregate_reader_profile_from_dimension_scores([
        {"first_contact_mental_simulation": 3.6, "spontaneous_question_quality": 3.4, "mid_paper_thread_survival": 3.5, "formula_inevitability": 3.7, "figure_ablation_inference": 3.5, "explanation_discrimination": 3.6, "compression_reconstruction": 3.5, "anti_theater_resistance": 3.8, "boundary_retention": 3.5},
    ])
    decision = select_v10_candidate_four_gate(
        [
            V10CandidateRecord(candidate_id="R0_original", candidate_hash="0" * 64, is_original=True, reader_profile=prof_r0),
            V10CandidateRecord(
                candidate_id="R2_reconstructed",
                candidate_hash="2" * 64,
                scientific_fidelity_pass=True,
                epistemic_conservation_pass=True,
                reverse_verified=True,
                visual_contract_pass=True,
                within_page_limit=True,
                evidence_links_verified=True,
                reader_profile=prof_r2,
            ),
        ],
        evaluator_calibrated=good_eval.calibration_passed,
    )
    assert decision.outcome == "promote_candidate"
    assert decision.recommended_candidate_id == "R2_reconstructed"
