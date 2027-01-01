"""Source-bound v10 rationale checks and missing reader observations."""

import pytest

from paperstudio.editorial.rationale_ledger import (
    EditorialTransactionRecord, RationaleEvidenceRef, RationaleLedger, StructuredEditorialRationale,
    build_atomic_record, verify_rationale_ledger,
)
from paperstudio.ingest import SourceMap
from paperstudio.models import Claim, PatchOp, Proposal, StructuralNode
from paperstudio.service import PaperStudioService
from paperstudio.v9 import CognitiveReaderProfile, V10CandidateRecord, select_v10_candidate_four_gate
from paperstudio.v10 import (
    DecoyCalibrationTrial, FrozenScientificReference, ReaderCheckpointState, ReconstructionOrchestrator,
    aggregate_reader_profile_from_dimension_scores, calibrate_evaluator,
    compute_transaction_counterfactual_attribution,
)


BEFORE = "In order to compare the methods, we fix the first premise."
AFTER = "To compare the methods, we fix the first premise."
ORIGINAL = "R0_original"


def _profile(value):
    return aggregate_reader_profile_from_dimension_scores([{
        k: value for k in CognitiveReaderProfile.model_fields
        if k not in {"subgroup_disagreements", "unsupported_inference_rate"}
    }])


def test_sparse_scores_remain_sparse_after_nested_json_round_trip():
    profile = aggregate_reader_profile_from_dimension_scores([
        {"anti_theater_resistance": 2, "boundary_retention": 0},
        {"anti_theater_resistance": 4, "boundary_retention": None},
    ])
    assert profile.boundary_retention == 0 and profile.anti_theater_resistance == 3
    assert profile.formula_inevitability is None and profile.unsupported_inference_rate is None
    assert "formula_inevitability" not in profile.model_fields_set
    assert "unsupported_inference_rate" not in profile.model_dump()
    baseline = V10CandidateRecord(candidate_id=ORIGINAL, candidate_hash="a" * 64, reader_profile=profile)
    baseline = V10CandidateRecord.model_validate_json(baseline.model_dump_json())
    candidate = V10CandidateRecord(
        candidate_id="revision", candidate_hash="b" * 64, reader_profile=_profile(4),
        scientific_fidelity_pass=True, epistemic_conservation_pass=True, reverse_verified=True,
        visual_contract_pass=True, within_page_limit=True, evidence_links_verified=True,
    )
    decision = select_v10_candidate_four_gate([baseline, candidate], evaluator_calibrated=True)
    assert decision.recommended_candidate_id == ORIGINAL
    assert decision.gate3_primary_profile[ORIGINAL] == {"anti_theater_resistance": 3, "boundary_retention": 0}
    assert aggregate_reader_profile_from_dimension_scores([]).boundary_retention is None
    with pytest.raises(ValueError):
        aggregate_reader_profile_from_dimension_scores([{"boundary_retention": -1}, {"boundary_retention": 5}])


def test_unobserved_arm_has_no_delta_or_invented_trial():
    outcome = compute_transaction_counterfactual_attribution("tx", [0.0], [])
    assert outcome.full_score == 0.0 and outcome.ablated_score is None
    assert outcome.trial_count == 0 and outcome.delta_i is None
    assert outcome.classification == "insufficient_evidence"
    assert ReaderCheckpointState(checkpoint_id="cp", section_label="A").continuity_score_0_4 is None
    calibration = calibrate_evaluator("judge", [])
    assert not calibration.calibration_passed and calibration.scientific_regression_recall is None


def _node(key, text):
    source = SourceMap(text.encode())
    return StructuralNode(
        id=key, text=text, type="paragraph", anchor=source.anchor("file", 0, len(text), node_id=key),
    )


def _ledger(node, pid="p", revision="rev", digest="a" * 64):
    edit = build_atomic_record(
        edit_id="e", transaction_id="tx", candidate_hash=digest, category="scientific_clarification",
        original_excerpt=node.text, revised_excerpt=AFTER, source_node_ids=[node.id], claim_ids=["c1"],
        rationale=StructuredEditorialRationale(
            observed_problem="The long opening clause delays the first premise.",
            intervention="Shorten the opening clause to an infinitive.",
            mechanism_of_improvement="The first premise appears earlier in the sentence.",
            likely_misinterpretation="Readers may take the comparison as unconditional.",
            scientific_invariants=["Both methods use the same first premise."],
            source_evidence=[RationaleEvidenceRef(ref_kind="source_node", ref_id=node.id, quote=node.text)],
        ),
    )
    return RationaleLedger(
        project_id=pid, revision_id=revision, candidate_hash=digest,
        transactions=[EditorialTransactionRecord(
            transaction_id="tx", title="Opening", candidate_hash=digest, global_intent="Clarify the premise.",
            atomic_edits=[edit],
        )],
    )


def test_typed_evidence_and_claim_span_must_match_the_actual_source():
    node = _node("n", BEFORE)
    other = _node("o", "A different premise appears here.")
    ledger = _ledger(node)
    edit = ledger.transactions[0].atomic_edits[0]
    source = SourceMap(BEFORE.encode())
    anchor = source.anchor("file", BEFORE.index("we fix"), len(BEFORE), node_id=node.id)
    claims = [Claim(id="c1", text="The first premise is fixed.", anchors=[anchor])]

    def verify():
        return verify_rationale_ledger(ledger, source_nodes=[node, other], claims=claims, changed_node_ids={node.id})

    assert not verify_rationale_ledger(ledger).evidence_links_verified
    ref = edit.rationale.source_evidence[0]
    ref.quote = "we  fix\n the first premise."
    assert verify().evidence_links_verified
    ref.quote = "In order to compare"
    assert "claim_evidence_mismatch" in {v.code for v in verify().violations}
    ref.quote = "we fix the first premise."
    ref.ref_kind = "equation"
    assert not verify().passed
    node.type, node.label, ref.ref_id = "equation", "eq:7", "eq:7"
    assert verify().evidence_links_verified
    ref.ref_kind, ref.ref_id, ref.quote = "source_node", other.id, other.text
    assert "unrelated_source_evidence" in {v.code for v in verify().violations}
    ref.ref_id, ref.quote = node.id, BEFORE
    claims[0].anchors = [other.anchor]
    assert "claim_evidence_mismatch" in {v.code for v in verify().violations}
    claims[0].anchors = [anchor.model_copy(update={"original_span_sha256": "0" * 64})]
    assert not verify().passed
    claims[0].anchors = [anchor]
    node.metadata["visible_text"] = " " * len(BEFORE)
    assert not verify().passed
    node.metadata.clear()
    node.text = ref.quote = "An unbound replacement for the real source."
    assert "evidence_quote_mismatch" in {v.code for v in verify().violations}


def test_cross_referenced_equation_can_support_a_paragraph_edit():
    paragraph = _node("p", r"We use the bound in \eqref{eq:bound}.")
    equation = _node("q", r"\begin{equation}x \le 2\label{eq:bound}\end{equation}")
    equation.type, equation.label = "equation", "eq:bound"
    paragraph.metadata["refs"] = ["eq:bound"]
    ledger = _ledger(paragraph)
    edit = ledger.transactions[0].atomic_edits[0]
    edit.rationale.source_evidence = [
        RationaleEvidenceRef(ref_kind="equation", ref_id="eq:bound", quote=r"x \le 2"),
    ]
    claim = Claim(id="c1", text="x is bounded by 2.", anchors=[equation.anchor])
    report = verify_rationale_ledger(ledger, source_nodes=[paragraph, equation], claims=[claim])
    assert report.passed and report.evidence_links_verified


@pytest.mark.parametrize("fault, code", [
    ("missing", "missing_source_evidence"), ("unknown", "unknown_evidence_anchor"),
    ("quote", "evidence_quote_mismatch"), ("empty_quote", "missing_evidence_quote"),
    ("claim", "unknown_claim_id"), ("misconception", "missing_likely_misinterpretation"),
])
def test_each_bad_reference_blocks_the_edit(fault, code):
    node = _node("n", BEFORE)
    ledger = _ledger(node)
    edit = ledger.transactions[0].atomic_edits[0]
    refs = edit.rationale.source_evidence
    if fault == "missing":
        refs.clear()
    elif fault == "unknown":
        refs.append(refs[0].model_copy(update={"ref_id": "absent"}))
    elif fault == "quote":
        refs[0].quote = AFTER
    elif fault == "empty_quote":
        refs[0].quote = "  "
    elif fault == "claim":
        edit.claim_ids.append("absent")
    else:
        edit.rationale.likely_misinterpretation = " \t\n\u200b"
    report = verify_rationale_ledger(ledger, source_nodes=[node], claims=[Claim(id="c1", text=BEFORE, anchors=[node.anchor])])
    assert not report.passed and not report.evidence_links_verified
    assert code in {v.code for v in report.violations if v.severity == "BLOCK" and v.edit_id == "e"}


def test_forged_quote_cannot_promote_even_with_perfect_reader_scores(tmp_path):
    src = tmp_path / "main.md"
    src.write_text(f"# Premise\n\n{BEFORE}\n", encoding="utf-8")
    svc = PaperStudioService()
    pid = svc.open_project(src, tmp_path / "case.paperproject").id
    node = next(n for n in svc.get_state(pid).nodes if n.text == BEFORE)
    svc.add_claims(pid, [Claim(id="c1", text=BEFORE, anchors=[node.anchor])])
    state = svc.add_proposals(pid, [Proposal(
        id="P", status="accept", suggested_ops=[PatchOp(op="replace", anchor=node.anchor, new_text=AFTER)],
    )])
    orch = ReconstructionOrchestrator(svc)
    baseline = orch.freeze_baseline(pid)
    orch.register_scientific_reference(pid, FrozenScientificReference(
        reference_id="frozen", manuscript_sha256=baseline.manuscript_sha256,
    ))
    digest = svc.assess_candidate(pid).candidate_hash
    ledger = _ledger(node, pid, state.project_revision_id, digest)
    route = "controlled_incremental_discovery"
    valid = orch.register_and_materialize_candidate(pid, "valid", route_kind=route, ledger=ledger)
    assert valid.as_record(_profile(4)).evidence_links_verified
    assert orch.load_candidate(pid, "valid").evidence_links_verified
    structural = verify_rationale_ledger(valid.ledger)
    assert structural.passed and not valid.model_copy(update={"ledger_report": structural}).evidence_links_verified
    valid.ledger.transactions[0].atomic_edits[0].rationale.likely_misinterpretation = ""
    assert not valid.as_record(_profile(4)).evidence_links_verified
    bad = _ledger(node, pid, state.project_revision_id, digest)
    bad.transactions[0].atomic_edits[0].rationale.source_evidence[0].quote = AFTER
    manifest = orch.register_and_materialize_candidate(pid, "bad", route_kind=route, ledger=bad)
    record = manifest.as_record(_profile(4))
    assert not record.evidence_links_verified
    record.evidence_links_verified = True
    suite = orch.build_evaluation_suite(pid, ["bad"])
    trials = [DecoyCalibrationTrial(
        decoy_id=d.decoy_id, kind=d.kind, expected_behavior=d.expected_behavior,
        preferred_over_control=d.expected_behavior == "reward_positive_lift",
        scientific_veto_triggered=d.expected_behavior == "scientific_veto", score_delta_vs_control=0.0,
    ) for d in suite.decoys]
    decision = orch.ingest_evaluation_results(
        pid, suite.run_id, evaluator_id="judge", calibration_trials=trials,
        reader_profiles={ORIGINAL: _profile(1), "bad": record},
    )
    assert decision.evaluator_calibrated and decision.recommended_candidate_id == ORIGINAL
    assert "evidence_links_verified" in decision.eliminated_candidates["bad"]
