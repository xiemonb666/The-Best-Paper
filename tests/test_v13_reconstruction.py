"""Reader trade-offs cannot be resolved by a weighted total or a style proxy."""

from itertools import permutations

import pytest

from paperstudio.v9.reconstruction import (
    CandidateMetrics,
    CognitiveReaderProfile,
    StructuralCandidate,
    V10CandidateRecord,
    rank_v9_candidates_constrained,
    select_v10_candidate_four_gate,
)


ORIGINAL = "R0_original"


def _v9(cid, **updates):
    measures = {"comprehension": 5, "curiosity_pull": 5, "author_voice": 5, **updates}
    return StructuralCandidate(
        candidate_id=cid, metrics=CandidateMetrics(**measures), incremental_fidelity_pass=True,
        epistemic_conservation_pass=True, reverse_verified=True, visual_boundary_pass=True,
        within_page_limit=True,
    )


def test_v9_proxies_and_voice_alone_cannot_win_or_hide_a_reader_regression():
    decision = rank_v9_candidates_constrained([
        _v9(ORIGINAL),
        _v9("voice", author_voice=10),
        _v9("proxy", baseline_defects_fixed=99, escalation_ratio=100,
            q1_to_q4_primitive_persistence_pct=100),
        _v9("trade-off", comprehension=10, curiosity_pull=4.9, author_voice=10),
    ])
    assert decision.recommended_candidate_id == ORIGINAL
    assert decision.reader_profiles["trade-off"]["curiosity_pull"] == 4.9


def test_v9_legacy_alert_counts_cannot_rank_or_veto_reader_outcomes():
    result = rank_v9_candidates_constrained([
        _v9(ORIGINAL), _v9("better", comprehension=6, net_word_delta_pct=90, high_redundancy_pairs_pct=60),
    ])
    assert result.scores["better"] < result.scores[ORIGINAL]
    assert result.recommended_candidate_id == "better"


def test_v9_reader_tradeoffs_are_inconclusive_even_without_original():
    contenders = [_v9("a", comprehension=9), _v9("b", curiosity_pull=8)]
    assert rank_v9_candidates_constrained(contenders).recommended_candidate_id is None
    assert rank_v9_candidates_constrained([_v9(ORIGINAL), *contenders]).recommended_candidate_id == ORIGINAL


def _v10(cid, *, word_delta=0, **updates):
    profile = {
        name: 2.5 for name in CognitiveReaderProfile.model_fields
        if name not in {"unsupported_inference_rate", "subgroup_disagreements"}
    }
    return V10CandidateRecord(
        candidate_id=cid, candidate_hash=f"hash-{cid}", is_original=cid == ORIGINAL,
        scientific_fidelity_pass=True, epistemic_conservation_pass=True,
        reverse_verified=True, visual_contract_pass=True, within_page_limit=True,
        evidence_links_verified=True, net_word_delta_pct=word_delta,
        reader_profile=CognitiveReaderProfile(**{**profile, "unsupported_inference_rate": 0.1, **updates}),
    )


@pytest.mark.parametrize("change", [
    {"boundary_retention": 2.49},
    {"mid_paper_thread_survival": 2.4},
    {"unsupported_inference_rate": 0.10001},
    {"subgroup_disagreements": ["opposite subgroup effects"]},
])
def test_v10_large_gains_do_not_cancel_other_losses_or_disputes(change):
    candidate = _v10("risk", first_contact_mental_simulation=4, formula_inevitability=4, **change)
    result = select_v10_candidate_four_gate([candidate, _v10(ORIGINAL)], evaluator_calibrated=True)
    assert result.recommended_candidate_id == ORIGINAL
    assert result.outcome == "inconclusive_retain_original"
    assert "net_cognitive_index" not in result.gate3_primary_profile["risk"]
    assert result.gate3_primary_profile["risk"]["formula_inevitability"] == 4


def test_v10_missing_scores_cannot_be_treated_as_zeros_in_baseline():
    baseline = _v10(ORIGINAL)
    baseline.reader_profile = CognitiveReaderProfile(anti_theater_resistance=2)
    decision = select_v10_candidate_four_gate([baseline, _v10("new")], evaluator_calibrated=True)
    assert decision.recommended_candidate_id == ORIGINAL
    assert "boundary_retention" not in decision.gate3_primary_profile[ORIGINAL]


def test_v10_parsimony_breaks_only_exact_ties_and_never_resolves_tradeoffs():
    x = _v10("x", word_delta=10, formula_inevitability=3.8)
    y = _v10("y", word_delta=-5, first_contact_mental_simulation=3)
    for order in permutations([x, y, _v10(ORIGINAL)]):
        result = select_v10_candidate_four_gate(list(order), evaluator_calibrated=True)
        assert result.outcome == "inconclusive_retain_original"
        assert result.recommended_candidate_id == ORIGINAL
    tie = _v10("tie", formula_inevitability=3.8)
    result = select_v10_candidate_four_gate([x, tie, _v10(ORIGINAL)], evaluator_calibrated=True)
    assert result.recommended_candidate_id == "tie"
    stronger = _v10("stronger", word_delta=50, formula_inevitability=3.801)
    result = select_v10_candidate_four_gate([tie, stronger, _v10(ORIGINAL)], evaluator_calibrated=True)
    assert result.recommended_candidate_id == "stronger"


def test_v10_per_dimension_lift_and_invalid_tolerance():
    baseline = _v10(ORIGINAL)
    slightly = _v10("short", first_contact_mental_simulation=2.749)
    result = select_v10_candidate_four_gate([baseline, slightly], evaluator_calibrated=True)
    assert result.recommended_candidate_id == ORIGINAL
    with pytest.raises(ValueError, match="tolerances"):
        select_v10_candidate_four_gate([baseline, slightly], evaluator_calibrated=True,
                                       min_credible_lift=float("nan"))
