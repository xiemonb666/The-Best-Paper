"""Adversarial controls for the v8 certification boundary."""

from unittest.mock import AsyncMock

import pytest
from pydantic import BaseModel, ValidationError

from paperstudio.eval.blind_lab import BlindEvaluator
from paperstudio.models import (
    AdjudicatedDossier, Claim, ClaimRelation, CoverageManifest, Dependency,
    EvidenceAtom, EvidenceSpan, PatchOp, Proposal, ReleaseCertificate, WorkEditionRef,
)
from paperstudio.providers import OpenAICompatProvider, ProviderGateway, Reply
from paperstudio.service import PaperStudioService, select_safe_pass_proposals
from paperstudio.v8.convergence import AXES, BranchCoordinator
from paperstudio.v8.fingerprint import verify_attestation


def _paper(tmp_path, *paragraphs):
    source = tmp_path / "paper.md"
    source.write_bytes("\n\n".join(paragraphs).encode())
    service = PaperStudioService()
    pid = service.open_project(source, tmp_path / "project").id
    return service, pid, service.get_state(pid).nodes


def _replace(name, node, text, *, status="accept", claim_ids=()):
    return Proposal(
        id=name, status=status, claim_ids=list(claim_ids),
        suggested_ops=[PatchOp(op="replace", anchor=node.anchor, new_text=text)],
    )


def _assert_drift(service, pid, node, after, code):
    service.add_claims(pid, [Claim(id="source", text=node.text, anchors=[node.anchor])])
    control = service.materialize_and_reingest(pid)
    assert control.validation.status == "PASS" and control.claim_audit.certified
    service.add_proposals(pid, [_replace("edit", node, after, claim_ids=["source"])])
    revision = service.materialize_and_reingest(pid)
    assert after in {n.text for n in revision.nodes}
    assert revision.validation.status == "BLOCK"
    assert code in {c.code for c in revision.validation.checks if c.status == "BLOCK"}
    audit = revision.claim_audit
    assert not audit.certified
    assert audit.unresolved_count > 0 and audit.unsupported_addition_count > 0
    source, = [d for d in audit.original_claim_dispositions if d.claim_id == "source"]
    assert source.disposition in {"UNVERIFIABLE", "CONTRADICTION_UNRESOLVED"}
    assert any(d.disposition == "UNSUPPORTED_ADDITION" for d in audit.revised_assertion_support)


def test_quantifier_drift(tmp_path):
    svc, pid, (node,) = _paper(tmp_path, "Some trained models converge.")
    _assert_drift(svc, pid, node, "All trained models converge.", "quantifier_drift")


def test_baseline_swap(tmp_path):
    svc, pid, (node,) = _paper(tmp_path, "Model Alpha outperforms Model Beta.")
    _assert_drift(svc, pid, node, "Model Alpha outperforms Model Gamma.", "comparison_binding_drift")


def test_direction_reversal(tmp_path):
    svc, pid, (node,) = _paper(tmp_path, "Latency decreased from 17 to 11 ms.")
    _assert_drift(svc, pid, node, "Latency increased from 17 to 11 ms.", "direction_drift")


def test_assumption_deletion(tmp_path):
    svc, pid, (node,) = _paper(tmp_path, "Under convexity and i.i.d. sampling, SGD converges.")
    _assert_drift(svc, pid, node, "Under convexity, SGD converges.", "condition_drift")


def _erratum(node, evidence):
    return Claim(
        id="erratum", text=evidence.text, anchors=[node.anchor], verified=True,
        evidence_source="human", relations=[ClaimRelation(
            metric="latency", value="71", unit="ms", evidence_anchor=evidence.anchor,
        )],
    )


def test_inherited_erratum(tmp_path):
    svc, pid, (source, evidence) = _paper(tmp_path, "Latency was 17 ms.", "Latency was 71 ms.")
    svc.add_claims(pid, [_erratum(source, evidence)])
    original = svc.materialize_and_reingest(pid)
    assert original.nodes[0].text == source.text
    audit = original.claim_audit
    assert not audit.certified and audit.unresolved_count == 1
    erratum, = [d for d in audit.original_claim_dispositions if d.claim_id == "erratum"]
    assert erratum.disposition == "CONTRADICTION_UNRESOLVED"
    # Shared errors veto absolute release without becoming edit-introduced regressions.
    note = "Both versions report 17 ms instead of 71 ms."
    votes = [
        {**_judgment(direction, winner), "x_factual_pass": False, "y_factual_pass": False,
         "shared_preexisting_errata": [note]}
        for direction, winner in (("forward", "Y"), ("swapped", "X"))
    ]
    report = BlindEvaluator.score_bidirectional(_KEY, votes)
    assert report["bidirectional_counts"]["both_vetoed_neither"] == 1
    assert report["delta_fidelity_counts"]["revised_consistent_win"] == 1
    assert report["shared_preexisting_errata"] == [note]
    assert not any(row["edit_introduced_regression"] for row in report["factual_vetoes"])

    svc.add_proposals(pid, [_replace("fix", source, evidence.text, claim_ids=["erratum"])])
    repaired = svc.materialize_and_reingest(pid)
    assert repaired.nodes[0].text == evidence.text
    corrected, = [d for d in repaired.claim_audit.original_claim_dispositions if d.claim_id == "erratum"]
    assert corrected.disposition == "EVIDENCE_CORRECTED"
    assert repaired.claim_audit.certified and repaired.claim_audit.unresolved_count == 0


def test_citation_semantic_mismatch(tmp_path):
    (tmp_path / "refs.bib").write_text(
        "@misc{alpha,title={Sparsity and memory}}\n@misc{beta,title={Quantization and latency}}",
        encoding="utf-8",
    )
    svc, pid, (_, node) = _paper(
        tmp_path, "---\nbibliography: refs.bib\n---",
        "Sparsity reduces memory [@alpha]. Quantization reduces latency [@beta].",
    )
    assert set(svc.get_state(pid).bib_keys) == {"alpha", "beta"}
    _assert_drift(
        svc, pid, node,
        "Sparsity reduces memory [@beta]. Quantization reduces latency [@alpha].",
        "citation_binding_drift",
    )
    # Even keeping every citation in place cannot license a new endpoint.
    unsupported = node.text.replace("reduces memory", "reduces energy consumption")
    svc.add_proposals(pid, [_replace("endpoint", node, unsupported, claim_ids=["source"])],
                      replace=True)
    revision = svc.materialize_and_reingest(pid)
    assert revision.nodes[-1].text == unsupported
    assert not revision.claim_audit.certified and revision.claim_audit.unsupported_addition_count > 0


def test_polished_placebo():
    original = "We report the observations."
    branches = BranchCoordinator(original, epsilon=0.01, delta=0.05)
    branches.fork("polish")
    branches.stage("polish", "Here are our observations.", complete=True)
    # Even the largest measured lower bound only reaches the threshold.
    bounds = dict.fromkeys(AXES, 0.0)
    bounds["L"] = 0.05
    decision = branches.promote("polish", feasible=lambda *_: True, lcb=lambda *_: bounds)
    assert not decision.accepted and decision.reason == "no_improvement_original"
    bounds.update(L=0.8, T=-0.02)
    decision = branches.promote("polish", feasible=lambda *_: True, lcb=lambda *_: bounds)
    assert not decision.accepted and decision.failed_axes == ("T",)
    assert branches.best == original


_KEY = {"directions": {
    "forward": {"X": "original", "Y": "revised"},
    "swapped": {"X": "revised", "Y": "original"},
}}


def _judgment(direction, winner, **metadata):
    return dict(
        model_family="reader", role_id="specialist", direction=direction,
        overall_winner=winner, x_factual_pass=True, y_factual_pass=True, **metadata,
    )


def test_original_best():
    branches = BranchCoordinator("original")
    branches.fork("rewrite")
    branches.stage("rewrite", "revised", complete=True)
    assert branches.promote(
        "rewrite", feasible=lambda *_: True, lcb=lambda *_: dict.fromkeys(AXES, 0.1),
    ).accepted
    assert branches.best == "revised"
    # An independent final panel prefers M0 in both presentation orders.
    report = BlindEvaluator.score_bidirectional(_KEY, [
        _judgment("forward", "X"), _judgment("swapped", "Y"),
    ])
    assert report["bidirectional_counts"]["original_consistent_win"] == 1
    assert report["bidirectional_counts"]["revised_consistent_win"] == 0
    assert branches.select_original() == branches.best == "original"


def test_edition_mismatch():
    edition = WorkEditionRef(
        work_id="paper", edition_id="published", edition_kind="journal",
        pdf_sha256="a" * 64, page_count=3,
    )
    span = EvidenceSpan(
        span_id="table-cell", work_id=edition.work_id, edition_id=edition.edition_id,
        pdf_sha256=edition.pdf_sha256, page=2, bbox_pt=(30, 20, 110, 40), quote="71 ms",
    )

    def dossier(anchor):
        measurement = EvidenceAtom(
            evidence_id="obs", evidence_kind="measurement", source_anchors=[anchor],
            exact_statement="Latency was 71 ms.", evidence_level="observed",
        )
        return AdjudicatedDossier(work={"work_id": "paper"}, edition=edition, observed=[measurement])

    assert dossier(span).observed[0].source_anchors == [span]
    for change in ({"edition_id": "preprint"}, {"pdf_sha256": "b" * 64}, {"work_id": "other"}):
        foreign = span.model_copy(update=change)
        assert not foreign.matches_edition(edition)
        with pytest.raises(ValidationError):
            dossier(foreign)


def test_duplicate_metric_no_auto_rewrite(tmp_path):
    old, new = "Latency was 17 ms.", "Latency was 71 ms."
    svc, pid, (_, train, _, test, _, evidence) = _paper(
        tmp_path, "# Training", old, "# Test", old, "# Training erratum", new,
    )
    svc.add_claims(pid, [_erratum(train, evidence)])
    proposal = _replace("wrong-site", test, new, status="pending", claim_ids=["erratum"])
    state = svc.add_proposals(pid, [proposal])
    assert "wrong-site" not in select_safe_pass_proposals(state)[0]
    untouched = svc.materialize_and_reingest(pid)
    assert [n.text for n in untouched.nodes if n.type == "paragraph"] == [old, old, new]
    svc.decide_proposal(pid, "wrong-site", "accept")
    revision = svc.materialize_and_reingest(pid)
    assert [n.text for n in revision.nodes if n.type == "paragraph"] == [old, new, new]
    assert not revision.claim_audit.certified
    assert revision.claim_audit.unsupported_addition_count > 0
    erratum, = [d for d in revision.claim_audit.original_claim_dispositions if d.claim_id == "erratum"]
    assert erratum.disposition == "CONTRADICTION_UNRESOLVED"


def test_cached_judge_rejected(tmp_path, monkeypatch):
    class Vote(BaseModel):
        winner: str

    generate = AsyncMock(side_effect=[Reply('{"winner":"X"}'), Reply('{"winner":"Y"}')])
    monkeypatch.setattr(OpenAICompatProvider, "_generate", generate)
    gateway = ProviderGateway(tmp_path)
    provider = OpenAICompatProvider("reader")
    gateway.set_consent(provider, True)
    request = dict(task="judge", prompt="Compare X and Y.", schema=Vote)
    prior = gateway.run(provider, **request)
    replay = gateway.run(provider, **request)
    assert replay == prior and gateway.runs()[-1].status == "cached"
    cached = _judgment("forward", replay.winner, status=gateway.runs()[-1].status)
    fresh = gateway.run(provider, evaluation_run_id="round-2", **request)
    assert generate.await_count == 2 and fresh.winner != prior.winner
    assert gateway.runs()[-1].status == "success"
    assert gateway.runs()[-1].evaluation_run_id == "round-2"
    report = BlindEvaluator.score_bidirectional(_KEY, [
        cached, _judgment("swapped", fresh.winner),
    ])
    assert report["validation_warnings"] and report["total_blind_judgments"] == 1
    assert report["individual_judgments"][0]["direction"] == "swapped"
    assert report["bidirectional_counts"]["incomplete_pair"] == 1
    assert report["bidirectional_counts"]["original_consistent_win"] == 0

    # The two uncached halves belong to different trials in the same run.
    # Pairing them would manufacture a consistent win for the original.
    rows = [
        _judgment(direction, winner, evaluation_run_id="run", trial_id=trial,
                  cached=(direction == stale_direction))
        for trial, stale_direction in (("a", "swapped"), ("b", "forward"))
        for direction, winner in (("forward", "X"), ("swapped", "Y"))
    ]
    report = BlindEvaluator.score_bidirectional(_KEY, rows)
    assert report["total_blind_judgments"] == 2
    assert report["bidirectional_counts"]["incomplete_pair"] == 2
    assert report["bidirectional_counts"]["original_consistent_win"] == 0


def _clearance(revision):
    assert revision.validation.status in {"PASS", "WARN"} and revision.claim_audit.certified
    certificate = ReleaseCertificate(
        candidate_hash=revision.fingerprint.candidate_hash, export_kind="verified",
        guard_status=revision.validation.status, semantic_verified=True, claim_audit_certified=True,
        blind_eval_run_id="panel-1",
    )
    assert verify_attestation(certificate, revision.fingerprint)[0]
    return certificate


def test_structural_relocation_invalidates_score(tmp_path):
    svc, pid, (opening, definition, example) = _paper(
        tmp_path, "An opening.", "A definition.", "An example.",
    )

    def relocate(target):
        proposal = Proposal(id="move", kind="move", status="accept", suggested_ops=[
            PatchOp(op="delete", anchor=example.anchor),
            PatchOp(op="insert", anchor=target.anchor, new_text=example.text + "\n\n"),
        ])
        svc.add_proposals(pid, [proposal], replace=True)
        return svc.materialize_and_reingest(pid)

    first = relocate(opening)
    assert [n.text for n in first.nodes] == [example.text, opening.text, definition.text]
    cert = _clearance(first)
    second = relocate(definition)
    assert [n.text for n in second.nodes] == [opening.text, example.text, definition.text]
    assert first.fingerprint.source_manifest_hash == second.fingerprint.source_manifest_hash
    assert first.fingerprint.anchors_hash != second.fingerprint.anchors_hash
    assert not verify_attestation(cert, second.fingerprint)[0]
    # Both evaluations reference the same proposal ID and identical text.
    # Only the candidate digest distinguishes their reading order.
    report = {"candidate_hash": cert.candidate_hash,
              "by_proposal_id": {"move": {"scientific_fidelity_pass": True}}}
    current = _clearance(second)
    assert not svc.export_project(
        pid, tmp_path / "stale", export_kind="verified", release_certificate=current,
        gate3_report=report,
    ).success
    assert not (tmp_path / "stale").exists()
    report["candidate_hash"] = current.candidate_hash
    published = svc.export_project(
        pid, tmp_path / "fresh", export_kind="verified", release_certificate=current,
        gate3_report=report,
    )
    assert published.success and published.export_kind == "verified"
    assert published.candidate_hash == second.fingerprint.candidate_hash
    assert (tmp_path / "fresh" / "paper.md").read_bytes() == second.merged[example.anchor.source_file_id]


def test_partial_acceptance_revalidated(tmp_path):
    svc, pid, (opening, closing) = _paper(tmp_path, "An opening.", "A conclusion.")
    svc.add_proposals(pid, [
        _replace("context", opening, "We begin here."),
        _replace("consumer", closing, "We end here."),
    ], [Dependency(source_proposal_id="consumer", target_proposal_id="context", kind="co_required")])
    complete = svc.materialize_and_reingest(pid)
    assert complete.validation.status == "PASS"
    cert = _clearance(complete)
    svc.decide_proposal(pid, "context", "reject")
    partial = svc.materialize_and_reingest(pid)
    assert [n.text for n in partial.nodes] == [opening.text, "We end here."]
    assert partial.validation.status == "BLOCK"
    assert any(c.code == "dependency_co_required" and c.status == "BLOCK"
               for c in partial.validation.checks)
    assert not verify_attestation(cert, partial.fingerprint)[0]
    refused = svc.export_project(
        pid, tmp_path / "out", export_kind="verified", release_certificate=cert,
    )
    assert not refused.success and not (tmp_path / "out").exists()


def test_visual_omission_incomplete_coverage():
    text = dict(item_id="page-1", kind="page", required=True, status="independently_checked")
    figure = dict(item_id="figure-1", kind="figure", required=True, status="resolved")
    complete = CoverageManifest(items=[text, figure])
    assert complete.complete and complete.missing_required_count == 0
    for status in ("available", "delivered", "inspected", "evidence_extracted", "unresolved"):
        omitted = CoverageManifest(items=[text, {**figure, "status": status}],
                                   complete=True, missing_required_count=0)
        assert not omitted.complete and omitted.missing_required_count == 1
