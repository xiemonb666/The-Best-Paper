"""An active candidate tree and its proposal batch must survive or fail together."""

import os
from pathlib import Path

import pytest

from paperstudio.editorial.pipeline import PaperAnalysisPipeline
from paperstudio.patch.engine import PatchError, validate_payload
from paperstudio.service import PaperStudioService
from tests import test_v17_w12 as transport


@pytest.fixture
def paper(tmp_path):
    source = tmp_path / "paper.md"
    source.write_text("# Method\n\nThe first premise holds.\n\nThe second premise holds.", encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "project")
    pid = project.id
    first, second = [n for n in service.get_state(pid).nodes if n.type == "paragraph"]
    pipeline = PaperAnalysisPipeline()

    def submit(label, *, invalid=False):
        def edit(node, hint, text, severity):
            return dict(node_id=node.id, target_quote=node.text, revised_text=text, kind="replace",
                        id_hint=f"{label}-{hint}", severity=severity)

        # Both spans win ranking. The actual patch validator rejects only the second winner.
        return pipeline.ingest_native_proposals(service, pid, {"proposals": [
            edit(first, "winner", "The first premise applies.", "high"),
            edit(first, "alternative", "The first premise is valid.", "low"),
            edit(second, "last", "Please rewrite this sentence." if invalid else "The second premise applies.", "high"),
        ]})

    return service, pid, submit, Path(project.project_dir) / "artifacts" / "analysis" / "candidate_tree"


def _published(root):
    # Unranked audit snapshots may outlive a rejected submission.
    return {path.name: path.read_bytes() for path in root.glob("*.json") if not path.name.endswith(".before.json")}


def test_patch_rejection_on_an_unopened_tree_leaves_no_winners(paper):
    service, pid, submit, root = paper
    before = service.get_state(pid)
    with pytest.raises(PatchError, match="editorial_instruction"):
        submit("failed", invalid=True)
    assert service.get_state(pid).project.version == before.project.version
    assert service.get_state(pid).proposals == []
    tree = service.get_candidate_tree(pid)
    assert tree["status"] == "empty"
    assert not tree["selected_candidate_ids"] and not tree["rejected_pool"]
    assert not _published(root)


def test_replacement_stays_private_during_patch_validation(paper, monkeypatch):
    service, pid, submit, root = paper
    submit("original")
    published = _published(root)
    seen = []

    def observe(proposal, ops):
        seen.append(_published(root))
        return validate_payload(proposal, ops)

    monkeypatch.setattr("paperstudio.service.validate_payload", observe)
    saved = submit("replacement")
    assert seen and all(snapshot == published for snapshot in seen)
    tree = service.get_candidate_tree(pid)
    assert len(saved.proposals) == 2
    assert set(tree["selected_candidate_ids"]) == {p.id for p in saved.proposals}
    assert _published(root)["latest.json"] != published["latest.json"]


def test_patch_rejection_preserves_the_committed_tree_and_revivable_parent(paper):
    service, pid, submit, root = paper
    # Learn the first span's stable alternative ID from a valid batch. The retry
    # changes only the other span, so this ID must stay out of the active pool.
    submit("retry")
    retry_id = next(r["candidate_id"] for r in service.get_candidate_tree(pid)["rejected_pool"]
                    if r["id_hint"] == "retry-alternative")
    saved = submit("original")
    tree = service.get_candidate_tree(pid)
    assert set(tree["selected_candidate_ids"]) == {p.id for p in saved.proposals}
    parent = next(r for r in tree["rejected_pool"] if r["id_hint"] == "original-alternative")
    published = _published(root)
    assert published["latest.json"] == published[tree["tree_id"] + ".json"]

    with pytest.raises(PatchError, match="editorial_instruction"):
        submit("retry", invalid=True)

    service.close_project(pid)
    service.load_project(saved.project.project_dir)
    reopened = service.get_state(pid)
    assert reopened.project.version == saved.project.version
    assert reopened.proposals == saved.proposals
    assert service.get_candidate_tree(pid) == tree
    assert _published(root) == published
    with pytest.raises(KeyError):
        service.revive_candidate(pid, retry_id, expected_version=saved.project.version)
    child = service.revive_candidate(pid, parent["candidate_id"], expected_version=saved.project.version)
    assert child["revived_candidate"]["parent_candidate_id"] == parent["candidate_id"]
    assert child["revived_candidate"]["status"] == "pending"


def test_outer_rollback_restores_active_tree_and_removes_uncommitted_archive(paper):
    service, pid, submit, root = paper
    saved = submit("original")
    tree = service.get_candidate_tree(pid)
    published = _published(root)
    with pytest.raises(RuntimeError, match="abort outer transaction"):
        with service._store(pid).atomic():
            replacement = submit("replacement")
            assert replacement.project.version > saved.project.version
            assert {p.id for p in replacement.proposals}.isdisjoint(tree["selected_candidate_ids"])
            raise RuntimeError("abort outer transaction")

    assert service.get_state(pid).project.version == saved.project.version
    assert service.get_state(pid).proposals == saved.proposals
    assert service.get_candidate_tree(pid) == tree
    assert _published(root) == published


def test_failed_latest_swap_rolls_back_proposals_and_new_archive(paper, monkeypatch):
    service, pid, submit, root = paper
    saved = submit("original")
    published = _published(root)
    replace = os.replace
    failed = False

    def fail_once(source, target, *args, **kwargs):
        nonlocal failed
        if not failed and Path(target) == root / "latest.json":
            failed = True
            raise OSError("candidate tree swap failed")
        return replace(source, target, *args, **kwargs)

    monkeypatch.setattr(os, "replace", fail_once)
    with pytest.raises(OSError, match="candidate tree swap failed"):
        submit("replacement")
    assert service.get_state(pid).project.version == saved.project.version
    assert service.get_state(pid).proposals == saved.proposals
    assert _published(root) == published


def test_rejected_multiwave_batch_never_publishes_the_prompt_prefix(tmp_path, monkeypatch):
    service, project, nodes = transport.manuscript(tmp_path, 46)
    transport.scripted(monkeypatch, nodes, edits=[
        transport.edit(nodes[0], "W1-good", "A clear opening."),
        transport.edit(nodes[-1], "W2-invalid", "Please rewrite this sentence."),
    ])
    observed = []

    def observe(stage, *_):
        if stage == "stage5_wave_b":
            observed.append(service.get_candidate_tree(project.id)["status"])

    with pytest.raises(PatchError, match="editorial_instruction"):
        PaperAnalysisPipeline().run(service, project.id, transport.config(run_semantic_audit=False),
                                    on_progress=observe)
    assert observed == ["empty"]
    assert not service.get_state(project.id).proposals
    assert service.get_candidate_tree(project.id)["status"] == "empty"


def test_rejected_stitch_keeps_the_committed_stage5_choices(tmp_path, monkeypatch):
    service, project, nodes = transport.manuscript(tmp_path)
    monkeypatch.setattr("paperstudio.editorial.pipeline.audit_merged_manuscript_coherence",
                        lambda *a, **kw: {"summary_zh": "Review", "seams": [{"node_id": nodes[-1].id}]})
    transport.scripted(monkeypatch, nodes, edits=[
        transport.edit(nodes[0], "chosen", "A clear opening.", severity="high"),
        transport.edit(nodes[0], "other", "Alternative wording.", severity="low"),
    ], stitch=lambda prompt: [transport.edit(nodes[-1], "invalid", "Please rewrite this sentence.")])
    with pytest.raises(PatchError, match="editorial_instruction"):
        PaperAnalysisPipeline().run(service, project.id, transport.config(run_semantic_audit=False))
    saved, = service.get_state(project.id).proposals
    tree = service.get_candidate_tree(project.id)
    assert tree["stage"] == "stage5"
    assert tree["selected_candidate_ids"] == [saved.id]
    assert {row["id_hint"] for row in tree["candidates"] if row["origin"] == "submitted"} == {"chosen", "other"}
