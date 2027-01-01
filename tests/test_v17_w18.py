"""Evidence-boundary and numerical regressions for the three-arm evaluation."""

from __future__ import annotations

import hashlib
import json
import math

import pytest

from paperstudio.evaluation.v15_harness import (
    ArmEvaluationRecord,
    ThreeArmBlindEvaluation,
    analyze_balanced_3x6,
    balanced_3x6,
    build_balanced_3x6_schedule,
    holm_adjust,
    manski_bounds,
    summarize_three_arm_evaluation,
    trial_d_ipw,
    welch_test,
)

_ARMS = ("arm_a_science_fixed_original", "arm_b_skilled_editor_control", "arm_c_paper_studio_v17")


def _payload(*, human=False):
    arms = [
        {"arm": arm, "pdf_sha256": hashlib.sha256(arm.encode()).hexdigest()}
        for arm in _ARMS
    ]
    records = []
    for i, arm in enumerate(arms):
        row = {
            **arm,
            "reader_id": f"R{i}",
            "reader_stratum": "general_ml",
            "provenance": "SYNTHETIC",
            "behavioral_items": [{
                "item_id": "q1", "kind": "positive_application",
                "decision_correct": i == 2, "justification_correct": True,
            }],
        }
        if human:
            row.update(
                provenance="HUMAN_VERIFIED",
                human_verification_custodian_sha256="ab" * 32,
                human_verification_audit_id="audit-4",
            )
        records.append(row)
    return {
        "paper_id": "P1", "is_unseen_holdout": True, "protocol_sha256": "ef" * 32,
        "arms": arms, "records": records,
    }


def _approved(payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return {hashlib.sha256(raw.encode()).hexdigest()}


@pytest.mark.parametrize("reader_id", ["", " \t\u3000", "\u200b", "R\u200b1"])
def test_blank_or_invisible_reader_id_rejected(reader_id):
    with pytest.raises(ValueError, match="reader_id"):
        ArmEvaluationRecord(**{**_payload()["records"][0], "reader_id": reader_id})


@pytest.mark.parametrize("fault", ["duplicate", "cross_arm", "pdf", "receipt", "extra_arm", "missing"])
def test_invalid_structure_always_blocks_superiority(fault):
    raw = _payload()
    if fault == "duplicate":
        raw["records"].append({**raw["records"][2], "wave": "later", "reader_id": " ｒ２ "})
    elif fault == "cross_arm":
        raw["records"][2]["reader_id"] = "r0"
    elif fault == "pdf":
        raw["records"][0]["pdf_sha256"] = "cf" * 32
    elif fault == "receipt":
        raw["arms"].append(raw["arms"][0])
    elif fault == "extra_arm":
        raw["arms"].append({"arm": "arm_c_paper_studio_v16", "pdf_sha256": "db" * 32})
    else:
        raw["arms"].pop(0)
    summary = summarize_three_arm_evaluation(ThreeArmBlindEvaluation.model_validate(raw))
    assert not summary["valid_structure"] and summary["issues"]
    assert summary["product_value_note"].startswith("BLOCKED")
    assert not summary["by_provenance_stratum_phase"]
    assert all(row["decision_and_justification_accuracy"] is None for row in summary["by_arm"].values())
    if fault == "cross_arm":
        assert any("Cross-arm exposure" in issue for issue in summary["issues"])
    if fault == "duplicate":
        assert any("Duplicate reader_id" in issue for issue in summary["issues"])


def test_self_sealing_and_relabeling_rejected_even_with_well_formed_digest_and_audit():
    payload = _payload(human=True)
    with pytest.raises(ValueError, match="Self-declared HUMAN_VERIFIED"):
        ArmEvaluationRecord(**payload["records"][0])
    with pytest.raises(ValueError, match="Self-declared HUMAN_VERIFIED"):
        ThreeArmBlindEvaluation.model_validate(payload)
    with pytest.raises(ValueError, match="not approved"):
        ThreeArmBlindEvaluation.from_custodian(payload, trusted_bundle_sha256=set())
    synthetic = ThreeArmBlindEvaluation.model_validate(_payload())
    synthetic.records[0].provenance = "HUMAN_VERIFIED"
    with pytest.raises(ValueError, match="Self-declared HUMAN_VERIFIED"):
        summarize_three_arm_evaluation(synthetic)


@pytest.mark.parametrize("marker", ["reader", "audit", "notes"])
def test_simulation_markers_rejected_even_in_allowlisted_bundle(marker):
    raw = _payload(human=True)
    first = raw["records"][0]
    if marker == "reader":
        first["reader_id"] = "synthetic-17"
    elif marker == "audit":
        first["human_verification_audit_id"] = "self_sealed"
    else:
        first["behavioral_items"][0]["notes"] = "INTERNAL_SIMULATION_ONLY"
    with pytest.raises(ValueError, match="Synthetic evidence"):
        ThreeArmBlindEvaluation.from_custodian(raw, trusted_bundle_sha256=_approved(raw))


def test_audited_followup_stays_separate_and_tampering_invalidates_approval():
    raw = _payload(human=True)
    raw["records"].append({
        **raw["records"][0], "phase": "followup", "delayed_recall_48h_measured": True,
        "delayed_recall_notes": "外部复测",
    })
    approved = _approved(raw)
    ev = ThreeArmBlindEvaluation.from_custodian(raw, trusted_bundle_sha256=approved)
    summary = summarize_three_arm_evaluation(ev)
    assert summary["valid_structure"]
    assert summary["by_arm"][_ARMS[0]]["pooling_blocked"]
    assert len(summary["by_provenance_stratum_phase"]) == 2
    raw["paper_id"] = "P2"
    with pytest.raises(ValueError, match="not approved"):
        ThreeArmBlindEvaluation.from_custodian(raw, trusted_bundle_sha256=approved)
    ev.records[0].behavioral_items[0].decision_correct = True
    with pytest.raises(ValueError, match="changed custodian"):
        summarize_three_arm_evaluation(ev)


def test_welch_unequal_sizes_reference_and_reversal():
    # Independent reference from scipy.stats.ttest_ind(..., equal_var=False).
    x, y = [0, 0.25, 0.4, 0.5, 0.8, 1], [0, 0.02, 0.06, 0.1, 0.25]
    result = welch_test(x, y)
    assert result["df"] == pytest.approx(5.876551082842179, abs=1e-12)
    assert result["t"] == pytest.approx(2.6160914360910303, abs=1e-12)
    assert result["p_value"] == pytest.approx(0.04057128696795218, abs=1e-12)
    assert result["ci"] == pytest.approx((0.024293457288258713, 0.7870398760450747), abs=1e-11)
    reverse = welch_test(y, x)
    assert reverse["t"] == -result["t"]
    assert reverse["p_value"] == result["p_value"]
    assert reverse["ci"] == pytest.approx(tuple(-v for v in reversed(result["ci"])))


def test_welch_never_treats_undefined_variance_as_decisive():
    assert welch_test([], [1, 2])["difference"] is None
    assert welch_test([0], [1, 2])["p_value"] is None
    assert welch_test([0, 0], [1, 1])["p_value"] is None
    assert welch_test([0, 1], [0, 1])["p_value"] == 1
    # One sample has zero variance, t=1 and df=1, so the exact Cauchy tail is 1/2.
    assert welch_test([0, 2], [0, 0])["p_value"] == pytest.approx(0.5, abs=1e-13)


def test_holm_restores_original_keys_handles_ties_monotonicity_and_unavailable_tests():
    family = {"a": 0.011, "b": 0.01, "c": 0.011, "d": None, "e": 0.9}
    assert holm_adjust(family) == {"a": 0.05, "b": 0.05, "c": 0.05, "d": None, "e": 1}
    assert holm_adjust({"a": 0.0, "b": 1.0}) == {"a": 0.0, "b": 1.0}


def test_manski_covers_arbitrary_missingness_on_native_scale():
    assert manski_bounds([None, 7, None, 9], lower=0, upper=10) == (4, 9)
    assert manski_bounds([None, None], lower=-3, upper=3) == (-3, 3)
    assert manski_bounds([1, 0, 0]) == (1 / 3, 1 / 3)
    with pytest.raises(ValueError):
        manski_bounds([])
    with pytest.raises(ValueError):
        manski_bounds([10, 11], upper=10)


def test_balanced_reader_design_and_attrition():
    ids = [f"r{i}" for i in range(18)]
    roster = build_balanced_3x6_schedule(ids)
    assert set(roster) == {"A", "B", "C"}
    assert all(len(group) == 6 for group in roster.values())
    assert {reader for group in roster.values() for reader in group} == set(ids)
    arms = {
        key: dict(zip(roster[key], scores, strict=True))
        for key, scores in {
            "A": [0, 0, 1, 1, 1, 0],
            "B": [None] * 6,
            "C": [0, 0, 1, 1, 1, 1],
        }.items()
    }
    out = balanced_3x6(arms)
    assert not out["complete"]
    assert out["arms"]["B"]["observed_mean"] is None
    assert out["arms"]["B"]["missing_n"] == 6
    assert out["contrasts"]["C-A"]["p_value"] == pytest.approx(0.5995106355641071, abs=1e-12)
    assert out["contrasts"]["C-A"]["holm_p_value"] == 1
    assert out["contrasts"]["C-B"]["holm_reject"] is None
    assert out["contrasts"]["C-B"]["manski_bounds"] == pytest.approx((-1 / 3, 2 / 3))
    del arms["B"][roster["B"][0]]
    with pytest.raises(ValueError, match="six assignments"):
        balanced_3x6(arms)
    arms["B"][roster["A"][0].upper()] = 1
    with pytest.raises(ValueError, match="Duplicate"):
        balanced_3x6(arms)
    with pytest.raises(ValueError, match="18 assigned"):
        build_balanced_3x6_schedule(ids[:-1])


def test_trial_d_ipw_recovery_and_denominators():
    out = trial_d_ipw([1, 0, None, None, None], [0.5, 0.25, 0.5, 0.25, 0.25])
    assert out["eligible_n"] == 5 and out["observed_n"] == 2
    assert out["weight_sum"] == 6
    assert out["horvitz_thompson"] == 2 / 5
    assert out["hajek"] == 1 / 3
    assert out["effective_sample_size"] == pytest.approx(36 / 20)
    assert trial_d_ipw([None], [0.5])["hajek"] is None
    assert trial_d_ipw([1, 0], [1, 1])["horvitz_thompson"] == 0.5
    with pytest.raises(ValueError):
        trial_d_ipw([1, None], [0.5])


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, True, "0.5"])
def test_nonfinite_or_coerced_numbers_are_rejected(bad):
    for fn, args in [
        (welch_test, ([1, bad], [0, 1])),
        (holm_adjust, ({"test": bad},)),
        (manski_bounds, ([None, bad],)),
        (trial_d_ipw, ([1], [bad])),
    ]:
        with pytest.raises(ValueError):
            fn(*args)


@pytest.mark.parametrize("bad", [-1, 0, 1.1, 5e-324])
def test_trial_d_positivity_applies_to_entire_frame(bad):
    with pytest.raises(ValueError, match="Inclusion probabilities"):
        trial_d_ipw([1, None], [0.5, bad])


def test_roster_analysis_retains_missing_readers_and_guards_the_unit_of_analysis():
    payload = _payload()
    roster = {arm: [f"R{i}"] + [f"{arm}{j}" for j in range(5)] for i, arm in enumerate("ABC")}
    ev = ThreeArmBlindEvaluation.model_validate(payload)
    assert "UNVERIFIED" in summarize_three_arm_evaluation(ev)["product_value_note"]
    result = analyze_balanced_3x6(ev, roster)
    assert not result["complete"]
    assert result["arms"]["C"]["observed_mean"] == 1
    assert result["arms"]["C"]["manski_bounds"] == (1 / 6, 1)
    assert result["contrasts"]["C-A"]["p_value"] is None
    assert result["items_per_respondent"] == 1
    ev.records[0].reader_stratum = "domain_expert"
    with pytest.raises(ValueError, match="single provenance"):
        analyze_balanced_3x6(ev, roster)
    ev.records[0].reader_stratum = "general_ml"
    ev.records[0].behavioral_items[0].item_id = "different"
    with pytest.raises(ValueError, match="same distinct"):
        analyze_balanced_3x6(ev, roster)
    ev.records[0].reader_id = "unassigned"
    with pytest.raises(ValueError, match="frozen assignment"):
        analyze_balanced_3x6(ev, roster)


def test_roster_cannot_override_descriptive_protocol_or_structural_failure():
    ev = ThreeArmBlindEvaluation.model_validate(_payload())
    ev.multiplicity_correction = "descriptive_no_p_values"
    with pytest.raises(ValueError, match="descriptive"):
        analyze_balanced_3x6(ev, {})
    ev.records[-1].pdf_sha256 = "ac" * 32
    with pytest.raises(ValueError, match="Invalid evaluation"):
        analyze_balanced_3x6(ev, {})


def test_certain_inclusion_is_incompatible_with_missing_observation():
    with pytest.raises(ValueError, match="certain inclusion"):
        trial_d_ipw([None], [1])
    with pytest.raises(ValueError, match="finite numeric range"):
        trial_d_ipw([1, 1], [1e-308, 1e-308])


def test_complete_design_reports_both_planned_comparisons_independent_of_order():
    arms = {
        label: {f"{label}-{i}": value for i, value in enumerate(scores)}
        for label, scores in {
            "A": [0.0, 0.1, 0.2] * 2,
            "B": [0.2, 0.3, 0.4] * 2,
            "C": [0.7, 0.8, 0.9] * 2,
        }.items()
    }
    out = balanced_3x6(arms)
    assert out["complete"]
    assert out == balanced_3x6({k: dict(reversed(v.items())) for k, v in reversed(arms.items())})
    assert set(out["contrasts"]) == {"C-A", "C-B"}
    for label, expected in [("C-A", 0.7), ("C-B", 0.5)]:
        contrast = out["contrasts"][label]
        assert contrast["difference"] == pytest.approx(expected)
        assert contrast["manski_bounds"] == pytest.approx((expected, expected))
        assert contrast["holm_reject"]
