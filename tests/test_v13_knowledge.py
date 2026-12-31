"""Synthetic data exercise the v13 contracts without asserting any real reader effect."""

import json

import pytest
from pydantic import ValidationError

from paperstudio.corpus import load_knowledge_table, load_knowledge_tables
from paperstudio.corpus.benchmarks import format_360_benchmark_prompt_block, format_v9_three_layer_prompt_en
from paperstudio.corpus.knowledge import DescriptiveStyleStat, ReaderTestedIntervention
from paperstudio.evaluation import (
    AestheticPreference,
    HeldOutEvalRecord,
    HumanReaderEvidence,
    HumanResponseRecord,
    MechanicalCheckSummary,
    ScientificFidelityEvidence,
    aggregate_human_responses,
    evaluate_four_channel_board,
)
from paperstudio.release import EvidenceManifest, GateEvidence, ReleaseEvaluator


STAT = {
    "id": "stat",
    "source": "synthetic columns",
    "metric": "median question count",
    "unit": "questions",
    "cohort": "mock",
    "value": 0,
    "total_n": 6,
    "applicable_n": 4,
    "measurable_n": 2,
    "missing_breakdown": {"STRUCTURALLY_NA": 2, "EXTRACTION_FAILED": 1, "EVIDENCE_CONFLICT": 1},
}
READER = {
    "id": "test",
    "source": "synthetic blinded study",
    "intervention": "define symbol at first use",
    "reader_group": "test group",
    "readers_n": 3,
    "status": "HUMAN_VERIFIED",
    "outcome": "NO_NET_GAIN",
    "evidence": "test response ledger",
}


def _write(directory, name, rows):
    (directory / f"{name}.json").write_text(
        json.dumps({"table": name, "schema_version": "13.0", "rows": rows}), encoding="utf-8"
    )


def test_four_knowledge_files_are_independent_and_empty_is_explicit(tmp_path):
    _write(tmp_path, "official_venue_rules", [{
        "id": "venue", "source": "test policy", "venue": "Example", "year": 2026,
        "rule": "Include appendix", "locator": "§2", "details": {"track": "test"},
    }])
    _write(tmp_path, "mechanism_hypotheses", [{
        "id": "mechanism", "source": "test paper", "locator": "p. 1",
        "hypothesis": "A diagram aids transfer", "counterexample": "ambiguous axes",
        "failure_mode": "misread scale", "deletion_test": "remove diagram",
    }])
    _write(tmp_path, "descriptive_style_stats", [STAT])
    assert load_knowledge_table("descriptive_style_stats", tmp_path).rows[0].value == 0
    with pytest.raises(FileNotFoundError, match="reader_tested_interventions"):
        load_knowledge_tables(tmp_path)
    _write(tmp_path, "reader_tested_interventions", [])
    tables = load_knowledge_tables(tmp_path)
    assert tables.reader_tested_interventions.human_status == "HUMAN_UNVERIFIED"
    assert tables.descriptive_style_stats.rows[0].coverage == 0.5
    assert tables.official_venue_rules.rows[0].locator == "§2"
    assert tables.mechanism_hypotheses.rows[0].deletion_test == "remove diagram"
    _write(tmp_path, "reader_tested_interventions", [READER])
    assert load_knowledge_tables(tmp_path).reader_tested_interventions.rows[0].outcome == "NO_NET_GAIN"


def test_verified_absence_resolves_a_case_without_inventing_an_offset():
    row = {**STAT, "measurable_n": 1, "details": {"verified_absent_n": 1}}
    observation = DescriptiveStyleStat.model_validate(row)
    assert observation.coverage == 0.25
    assert observation.resolved_n == 2
    for invalid in (True, -1, 0, 2, 1.0, "1"):
        with pytest.raises(ValueError):
            DescriptiveStyleStat.model_validate({**row, "details": {"verified_absent_n": invalid}})


def test_human_status_and_audit_metadata_are_checked(tmp_path):
    name = "reader_tested_interventions"
    data = dict(table=name, schema_version="13.0", rows=[], honesty_policy="Real data only.")
    for status in ("HUMAN_UNVERIFIED", "HUMAN_VERIFIED"):
        (tmp_path / f"{name}.json").write_text(json.dumps(dict(data, status=status)), encoding="utf-8")
        if status == "HUMAN_UNVERIFIED":
            assert load_knowledge_table(name, tmp_path).human_status == status
        else:
            with pytest.raises(ValueError, match="contradicts"):
                load_knowledge_table(name, tmp_path)


def test_wrong_table_unknown_fields_duplicate_keys_and_duplicate_ids_fail_closed(tmp_path):
    name = "descriptive_style_stats"
    path = tmp_path / f"{name}.json"
    for rows in ([STAT, STAT], [READER], [{**STAT, "rule": "Make it longer"}]):
        _write(tmp_path, name, rows)
        with pytest.raises(ValueError, match=name):
            load_knowledge_table(name, tmp_path)
    for invalid in (
        '{"table":"official_venue_rules","schema_version":"13.0","rows":[]}',
        '{"table":"descriptive_style_stats","schema_version":"12.0","rows":[]}',
        '{"table":"descriptive_style_stats","schema_version":"13.0","rows":[{}],"rows":[]}',
        "not JSON",
    ):
        path.write_text(invalid, encoding="utf-8")
        with pytest.raises(ValueError, match=name):
            load_knowledge_table(name, tmp_path)
    with pytest.raises(ValueError, match="Unknown knowledge table"):
        load_knowledge_table("../descriptive_style_stats", tmp_path)


def test_legacy_prompt_does_not_claim_full_coverage_or_select_control_effects():
    prompt = format_360_benchmark_prompt_block()
    assert "control comparisons are withheld" in prompt and "Cliff's d=" not in prompt
    archive = format_v9_three_layer_prompt_en()
    assert "coverage is unverified" in archive and "0 missing" not in archive


@pytest.mark.parametrize("change", [
    {"total_n": 5}, {"applicable_n": 5}, {"measurable_n": 4}, {"measurable_n": -1},
    {"measurable_n": True}, {"value": float("nan")}, {"value": False},
    {"missing_breakdown": {"VERIFIED_ABSENT": 4}},
    {"missing_breakdown": {"STRUCTURALLY_NA": 2, "EXTRACTION_FAILED": -1, "EVIDENCE_CONFLICT": 3}},
])
def test_style_counts_are_reconciled_without_imputation(change):
    with pytest.raises(ValidationError):
        DescriptiveStyleStat.model_validate({**STAT, **change})


def test_no_measurement_cannot_be_turned_into_a_zero():
    row = {**STAT, "total_n": 4, "applicable_n": 2, "measurable_n": 0}
    with pytest.raises(ValidationError, match="value=null"):
        DescriptiveStyleStat.model_validate(row)
    assert DescriptiveStyleStat.model_validate({**row, "value": None}).value is None
    excluded = DescriptiveStyleStat.model_validate({
        **row, "value": None, "applicable_n": 0, "missing_breakdown": {"STRUCTURALLY_NA": 4}
    })
    assert excluded.coverage is None


@pytest.mark.parametrize("change", [
    {"readers_n": 0}, {"readers_n": True}, {"status": "INTERNAL_SIMULATION_ONLY"},
    {"status": "HUMAN_UNVERIFIED"}, {"evidence": " "}, {"outcome": "PASS"},
])
def test_intervention_requires_human_evidence(change):
    with pytest.raises(ValidationError):
        ReaderTestedIntervention.model_validate({**READER, **change})


def _board(**kwargs):
    return evaluate_four_channel_board(
        original_sha256="a" * 64, candidate_sha256="b" * 64,
        mechanical=kwargs.pop("mechanical", MechanicalCheckSummary()), **kwargs,
    )


@pytest.mark.parametrize("outcome", ["ORIGINAL_WINS", "PARTIAL_WIN", "UNCERTAIN", "NO_NET_GAIN"])
def test_distinct_outcomes_survive_without_a_combined_reward(outcome):
    board = _board(
        heldout_records=[HeldOutEvalRecord(
            paper_id="test", is_unseen_paper=True, isolation_mode="PHYSICAL_AIRGAP", outcome=outcome
        )],
        human_reader=HumanReaderEvidence(
            enrolled_human_readers=1, outcome=outcome,
            by_reader_role={"peer": {"transfer_accuracy": 0.0}},
        ),
    )
    assert board.simulated_eval_status == board.axes.reader_outcomes == outcome
    assert board.axes.engineering_correctness == "PASS"
    assert board.axes.scientific_fidelity == "UNVERIFIED"
    assert board.axes.aesthetic_preference == []
    assert board.composite_total_score_banned
    assert "total_score" not in board.model_dump()


def test_preference_cannot_offset_a_factual_error_or_count_as_reader_evidence():
    preference = AestheticPreference(
        source="model", outcome="CANDIDATE_PREFERRED_WITH_EVIDENCE", evidence_pointer="test review"
    )
    board = _board(
        aesthetic_preferences=[preference],
        scientific=ScientificFidelityEvidence(checked_claims=1, evidence_pointer="claim 1",
                                              violations=["Changed quantifier"]),
        human_reader=HumanReaderEvidence(
            enrolled_human_readers=1, status_label="HUMAN_VERIFIED", outcome=preference.outcome,
            by_reader_role={"peer": {"participants": 1}}, delayed_recall_notes=[" "],
        ),
    )
    assert board.axes.aesthetic_preference == [preference]
    assert board.axes.reader_outcomes == board.human_effect_status == "HUMAN_UNVERIFIED"
    assert board.axes.engineering_correctness == "PASS"
    assert board.axes.scientific_fidelity == "FAIL"
    assert board.non_compensable_blockers and "DO NOT ADOPT" in board.recommendation
    blocked = _board(mechanical=MechanicalCheckSummary(missing_pages=1),
                     scientific=ScientificFidelityEvidence(checked_claims=1, evidence_pointer="test"))
    assert blocked.axes.engineering_correctness == "FAIL"
    assert blocked.axes.scientific_fidelity == "PASS"


def test_mixed_outcomes_cannot_be_upgraded_to_a_full_win_by_majority():
    records = [
        HeldOutEvalRecord(paper_id=str(i), is_unseen_paper=True, isolation_mode="PHYSICAL_AIRGAP",
                          verbatim_evidence=["test"], outcome=outcome)
        for i, outcome in enumerate(["CANDIDATE_PREFERRED_WITH_EVIDENCE"] * 2 + ["ORIGINAL_WINS"])
    ]
    assert _board(heldout_records=records).simulated_eval_status == "PARTIAL_WIN"


def test_preference_only_ballot_cannot_verify_comprehension():
    response = HumanResponseRecord(
        participant_id="fixture", reader_role="general_ml", protocol_arm="natural_pause",
        blind_code="X", preference_pair_winner_code="Y",
    )
    result = aggregate_human_responses(
        [response], {"X": {"arm_label": "original"}, "Y": {"arm_label": "new"}}
    )
    assert result["preference_votes"] == {"new": 1}
    assert result["status"] == "HUMAN_UNVERIFIED"
    assert result["by_arm"]["original"]["transfer_accuracy"] is None


@pytest.mark.parametrize("measurement", [
    "calibrated_improvement", "total_score", "reward", "classic_similarity", "gan_percentage",
])
def test_scalar_cannot_pass_a_release_gate_or_rescue_a_blocked_artifact(measurement):
    digest = "a" * 64
    item = GateEvidence(gate_id="G12", artifact_sha256=digest, status="PASS",
                        measurements={measurement: 100}, provenance="test assessor")
    manifest = EvidenceManifest(target_artifact_sha256=digest, source_snapshot_sha256="b" * 64,
                                gates={"G12": item})
    result = ReleaseEvaluator().evaluate_digest(manifest, digest)
    assert result.gate_statuses["G12"] == "UNKNOWN"
    assert result.delivery_identity == "EDITORIAL_DRAFT"
    assert not result.optimization_verified
