"""End-to-end checks of service decision, provenance and publication boundaries."""

from hashlib import sha256
import json
from pathlib import Path

import pytest

from _valid_pdf import make_valid_pdf
from paperstudio import service
from paperstudio.editorial.pipeline import AnalysisOutcome
from paperstudio.models import Dependency, PatchOp, Proposal
from paperstudio.patch import PatchError
from paperstudio.service import PaperStudioService, select_safe_pass_proposals
from paperstudio.storage import ProjectStore, VersionConflict


@pytest.fixture
def paper(tmp_path):
    source = tmp_path / "paper.md"
    source.write_text("The first curve is red.\n\nThe second curve is blue.", encoding="utf-8")
    svc = PaperStudioService()
    pid = svc.open_project(source).id
    return svc, pid, svc.get_state(pid)


def _proposal(node, pid):
    return Proposal(id=pid, suggested_ops=[PatchOp(
        op="replace", anchor=node.anchor, new_text=node.text.replace("The ", "This "),
        op_id=f"op-{pid}", rationale_id=f"why-{pid}", claim_ids=["source-claim"],
    )])


@pytest.mark.parametrize("flag", [{"verdict": "UNSUPPORTED_DRIFT"}, {"recommendation": "revert_recommended"}])
@pytest.mark.parametrize("projection", ["narrative", "pipeline_trace"])
def test_stage_six_veto_cannot_be_outvoted(paper, flag, projection):
    svc, pid, initial = paper
    state = svc.add_proposals(pid, [_proposal(initial.nodes[0], "a")])
    path = Path(state.project.project_dir) / "artifacts/analysis/latest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    row = dict(flag, proposal_id="a")
    data = {"narrative": {"semantic_audit": {"items": [row]}}} if projection == "narrative" else {
        "pipeline_trace": {"semantic_audit_by_proposal": {"a": row}},
    }
    path.write_text(json.dumps(data), encoding="utf-8")
    # Isolate the veto even when the caller has a separate passing guard and score.
    detached = state.model_copy(deep=True)
    detached.proposals[0].guard_status = "PASS"
    detached.proposals[0].guard_checks = []
    detached.proposals[0].change_class = "EQUIVALENT"
    assert select_safe_pass_proposals(detached, scores={"a": True}) == (
        {}, [{"proposal_id": "a", "reason": "stage6_semantic_veto"}],
    )
    with pytest.raises(PatchError, match="stage6_semantic_veto"):
        svc.batch_decide_proposals(pid, {"a": "accept"}, actor="auto_pass")
    assert svc.get_state(pid) == state


def test_custom_identity_group_rollback_and_undo(paper):
    svc, pid, initial = paper
    state = svc.add_proposals(pid, [_proposal(n, k) for n, k in zip(initial.nodes, "ab")], [
        Dependency(source_proposal_id="b", target_proposal_id="a", kind="requires_definition"),
    ])
    edited = svc.edit_proposal(pid, "a", "The initial curve is red.", expected_version=state.project.version)
    parent = edited.proposals[0].suggested_ops[0]
    custom = edited.proposals[0].custom_ops[0]
    assert (custom.op_id, custom.rationale_id, custom.claim_ids) == (parent.op_id, parent.rationale_id, parent.claim_ids)
    accepted = svc.decide_proposal(pid, "b", "accept")
    with pytest.raises(VersionConflict):
        svc.rollback_group(pid, ["a"], expected_version=edited.project.version)
    with pytest.raises(KeyError):
        svc.rollback_group(pid, ["a", "missing"])
    assert svc.get_state(pid) == accepted
    reverted = svc.rollback_group(pid, ["a"], expected_version=accepted.project.version)
    assert [p.status for p in reverted.proposals] == ["pending", "pending"]
    assert not reverted.proposals[0].custom_ops
    assert svc.history(pid)[-1].proposal_ids == ["a", "b"]
    assert [p.status for p in svc.undo(pid).proposals] == ["custom", "accept"]


def test_automatic_decisions_cannot_bypass_guard(paper):
    svc, pid, initial = paper
    proposal = _proposal(initial.nodes[0], "p")
    proposal.suggested_ops[0].new_text = "The first curve improves accuracy by 99%."
    current = svc.add_proposals(pid, [proposal])
    assert current.proposals[0].guard_status != "PASS"
    for actor in ("auto_pass", "mcp"):
        with pytest.raises(PatchError, match="guard_not_pass"):
            svc.batch_decide_proposals(pid, {"p": "accept"}, actor=actor)
    assert svc.get_state(pid) == current


def test_offline_run_reopens_and_anonymous_export_has_no_review_files(paper, tmp_path):
    svc, pid, initial = paper
    result = svc.run_research(pid, mode="offline")
    fresh = PaperStudioService()
    fresh.load_project(initial.project.project_dir)
    assert fresh.get_research(pid, result["run_id"]) == result
    assert fresh.get_trace(pid)["execution_source"] == "offline_rules_only"
    output = tmp_path / "anonymous"
    exported = fresh.export_project(pid, output, include_report=True, export_kind="draft")
    assert exported.success and exported.diff_path is None and exported.reverse_path is None
    assert {p.name for p in output.iterdir()} == {
        "paper.md", "release_manifest.json", "EXPORT_MANIFEST.json", "UNVERIFIED_DRAFT_WARNING.txt",
    }
    assert fresh.get_trace(pid)["stations"][-1]["status"] == "recorded"


@pytest.mark.parametrize("existing", [True, False])
def test_failed_import_is_retryable_after_database_creation(tmp_path, monkeypatch, existing):
    source, project = tmp_path / "paper.md", tmp_path / "work"
    source.write_bytes(b"Cold weather arrived.")
    if existing:
        project.mkdir()
    create = ProjectStore.create

    def fail(*args):
        create(*args)
        raise OSError("late import failure")

    svc = PaperStudioService()
    with monkeypatch.context() as m:
        m.setattr(ProjectStore, "create", fail)
        with pytest.raises(OSError, match="late import"):
            svc.open_project(source, project)
    assert project.exists() == existing
    assert not existing or not list(project.iterdir())
    assert not list(tmp_path.glob(".paperstudio-*"))
    opened = svc.open_project(source, project)
    assert svc.get_state(opened.id).project.project_dir == str(project.resolve())


def test_restore_verifies_png_and_refuses_superseded_layout(paper, tmp_path, monkeypatch):
    pytest.importorskip("fitz")
    svc, pid, _ = paper
    companion = tmp_path / "companion.pdf"
    companion.write_bytes(make_valid_pdf("The first curve is red."))
    state = svc.attach_pdf(pid, companion)
    project = Path(state.project.project_dir)
    alias = project / "artifacts/render/before_p001.png"
    image = alias.read_bytes()
    assert state.pdf_pages[0].render_sha256 == sha256(image).hexdigest()
    alias.write_bytes(b"tampered")
    PaperStudioService().load_project(project)
    assert alias.read_bytes() == image
    alias.write_bytes(b"invalid")
    prewarm = service.prewarm_layout

    def concurrent_update(store, previous):
        prewarm(store, previous)
        companion.write_bytes(make_valid_pdf("A new manuscript."))
        svc.attach_pdf(pid, companion)

    monkeypatch.setattr(service, "prewarm_layout", concurrent_update)
    with pytest.raises(VersionConflict):
        PaperStudioService().load_project(project)
    assert sha256(alias.read_bytes()).hexdigest() == svc.get_state(pid).pdf_pages[0].render_sha256
    assert alias.read_bytes() != image


def test_analysis_preview_and_offline_provenance(paper):
    svc, pid, state = paper
    outcome = AnalysisOutcome(project_id=pid, provider="offline", model="offline", provider_tier="offline",
                              metrics={}, narrative={}, proposals_count=0, claims_count=0, dependencies_count=0,
                              validation_status="PASS", pipeline_trace={"execution_status": "incomplete_truncated"})
    bound = svc.bind_analysis_result(pid, state.analysis_binding, outcome)
    assert bound["execution_status"] == "incomplete_truncated"
    svc.get_merged_view(pid, mode="preview")
    trace = svc.get_trace(pid, outcome.run_id)
    assert trace["verified"] and trace["status"] == "incomplete_truncated"
    assert trace["stations"][5]["status"] == "recorded"
    result = svc.research_analysis(pid)
    assert result["execution_source"] == "offline_rules_only"
    assert all(result[k]["execution_source"] == "offline_rules_only" for k in ("science_track", "expression_track"))
