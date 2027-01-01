"""Revision and transaction boundaries for the active candidate tree."""

import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, nullcontext
from pathlib import Path

import pytest

from paperstudio.editorial.candidate_tree import ProposalBatch, revive_as_pending_child
from paperstudio.editorial.pipeline import PaperAnalysisPipeline, _Approval, _NativeEdit
from paperstudio.service import PaperStudioService
from tests import test_v17_w12 as transport
from tests.test_wave3_tree import _published


@pytest.fixture
def paper(tmp_path):
    service, project, nodes = transport.manuscript(tmp_path)
    pipeline = PaperAnalysisPipeline()

    def submit(label, *, winner=None):
        return pipeline.ingest_native_proposals(service, project.id, {"proposals": [
            transport.edit(nodes[0], winner or label, "A clear premise.", severity="high"),
            transport.edit(nodes[0], f"{label}-other", "Alternative wording.", severity="low"),
        ]})

    return service, project.id, submit


def _reopen(state):
    service = PaperStudioService()
    service.load_project(state.project.project_dir)
    return service


def _root(state):
    return Path(state.project.project_dir) / "artifacts" / "analysis" / "candidate_tree"


def _loser(tree, hint):
    return next(r["candidate_id"] for r in tree["rejected_pool"] if r["id_hint"] == hint)


def _assert_tree(service, state, expected):
    tree = service.get_candidate_tree(state.project.id)
    assert tree["version"] == state.project.version
    assert tree["project_revision_id"] == state.project_revision_id
    assert tree["status"] == "selected"
    assert tree["tree_id"] == expected["tree_id"]
    assert tree["candidates"] == expected["candidates"]
    assert set(tree["selected_candidate_ids"]) == {p.id for p in state.proposals}
    assert json.loads((_root(state) / "latest.json").read_bytes())["tree_id"] == tree["tree_id"]


@pytest.mark.parametrize("same_winner", [False, True])
def test_undo_restores_exact_batch_even_when_only_rejected_options_changed(paper, same_winner):
    service, pid, submit = paper
    first = submit("A")
    tree_a = service.get_candidate_tree(pid)
    second = submit("B", winner="A" if same_winner else "B")
    tree_b = service.get_candidate_tree(pid)
    assert (tree_a["selected_candidate_ids"] == tree_b["selected_candidate_ids"]) == same_winner
    loser_b = _loser(tree_b, "B-other")

    restored = service.undo(pid, expected_version=second.project.version)
    assert restored.project_revision_id == first.project_revision_id
    assert restored.proposals == first.proposals
    _assert_tree(service, restored, tree_a)
    reopened = _reopen(restored)
    _assert_tree(reopened, restored, tree_a)
    with pytest.raises((KeyError, ValueError)):
        reopened.revive_candidate(pid, loser_b, expected_version=restored.project.version)
    with pytest.raises((KeyError, ValueError)):
        revive_as_pending_child(second, loser_b)
    redone = reopened.redo(pid)
    assert redone.project_revision_id == second.project_revision_id
    _assert_tree(reopened, redone, tree_b)


@pytest.mark.parametrize("reset", ["same-source-rollback", "clear", "regenerate-same-winners"])
def test_replacing_batch_clears_tree_and_blocks_revival_across_reopen(paper, reset):
    service, pid, submit = paper
    saved = submit("A")
    tree = service.get_candidate_tree(pid)
    loser = _loser(tree, "A-other")
    reviewed = service.decide_proposal(pid, saved.proposals[0].id, "reject")
    _assert_tree(service, reviewed, tree)

    if reset == "same-source-rollback":
        cleared = service.rollback_project(pid)
    elif reset == "clear":
        cleared = service.add_proposals(pid, [], replace=True)
    else:
        cleared = service.regenerate(pid, saved.proposals)
    assert bool(cleared.proposals) == (reset == "regenerate-same-winners")
    assert [(f.path, f.sha256) for f in cleared.files] == [(f.path, f.sha256) for f in saved.files]
    latest = _root(cleared) / "latest.json"
    assert not latest.exists() or json.loads(latest.read_bytes())["status"] == "empty"

    def check_empty(reader):
        empty = reader.get_candidate_tree(pid)
        assert empty["version"] == cleared.project.version
        assert empty["project_revision_id"] == cleared.project_revision_id
        assert empty["status"] == "empty"
        assert not (empty["selected_candidate_ids"] or empty["rejected_pool"] or empty["candidates"])
        with pytest.raises((KeyError, ValueError)):
            reader.revive_candidate(pid, loser, expected_version=cleared.project.version)

    check_empty(service)
    check_empty(_reopen(cleared))
    restored = service.undo(pid)
    _assert_tree(service, restored, tree)
    redone = service.redo(pid)
    assert _reopen(redone).get_candidate_tree(pid)["status"] == "empty"
    assert not latest.exists() or json.loads(latest.read_bytes())["status"] == "empty"


@pytest.mark.parametrize("abort", [False, True], ids=["commit", "abort"])
@pytest.mark.parametrize("write", ["initial", "replace", "revive"])
def test_independent_reader_sees_only_committed_tree(paper, write, abort):
    service, pid, submit = paper
    first = service.get_state(pid) if write == "initial" else submit("A")
    old = service.get_candidate_tree(pid)
    reader = _reopen(first)
    root = _root(first)
    published = _published(root)

    # Store handles on one thread share a transaction. A worker forces a
    # separate SQLite snapshot while the enclosing writer is still open.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pytest.raises(RuntimeError, match="abort tree write") if abort else nullcontext():
            with service._store(pid).atomic():
                if write == "revive":
                    service.revive_candidate(pid, _loser(old, "A-other"))
                else:
                    submit("B")
                staged = service.get_candidate_tree(pid)
                assert staged["candidates"] != old["candidates"]
                assert _published(root) == published
                assert pool.submit(reader.get_candidate_tree, pid).result(timeout=10) == old
                assert pool.submit(lambda: _reopen(first).get_candidate_tree(pid)).result(timeout=10) == old
                if abort:
                    raise RuntimeError("abort tree write")

    expected = old if abort else staged
    assert reader.get_candidate_tree(pid) == expected
    reopened = _reopen(first)
    assert reopened.get_candidate_tree(pid) == expected
    assert {p.id for p in reopened.get_state(pid).proposals} == set(expected["selected_candidate_ids"])
    if abort:
        assert _published(root) == published
    else:
        current = _published(root)
        assert current != published
        assert current["latest.json"] == current[expected["tree_id"] + ".json"]


def test_nested_abort_preserves_outer_batch_without_publishing_inner_archive(paper):
    service, pid, submit = paper
    store = service._store(pid)
    with store.atomic():
        saved = submit("outer")
        outer = service.get_candidate_tree(pid)
        with pytest.raises(RuntimeError, match="discard savepoint"):
            with store.atomic():
                submit("inner")
                assert service.get_candidate_tree(pid)["tree_id"] != outer["tree_id"]
                raise RuntimeError("discard savepoint")
        assert service.get_candidate_tree(pid) == outer
    reopened = _reopen(saved)
    assert reopened.get_state(pid).project_revision_id == saved.project_revision_id
    _assert_tree(reopened, saved, outer)
    assert set(_published(_root(saved))) == {"latest.json", outer["tree_id"] + ".json"}


def test_reopen_repairs_interrupted_json_export_from_committed_batch(paper, monkeypatch):
    service, pid, submit = paper
    first = submit("A")
    root = _root(first)
    original = _published(root)
    replace = os.replace

    def deny_archive(source, target, *args, **kwargs):
        path = Path(target)
        if path.parent == root and path.name != "latest.json" and not path.name.endswith(".before.json"):
            raise PermissionError("archive temporarily locked")
        return replace(source, target, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "replace", deny_archive)
        saved = submit("B")
        assert _published(root) == original
        committed = service.get_candidate_tree(pid)
        assert committed["selected_candidate_ids"] == [saved.proposals[0].id]
        assert _loser(committed, "B-other")

    _assert_tree(_reopen(saved), saved, committed)
    repaired = _published(root)
    assert repaired["latest.json"] == repaired[committed["tree_id"] + ".json"]


def test_replayed_json_alias_cannot_reactivate_an_old_loser(paper):
    service, pid, submit = paper
    saved = submit("A")
    latest = _root(saved) / "latest.json"
    old_bytes = latest.read_bytes()
    loser_a = _loser(service.get_candidate_tree(pid), "A-other")
    second = submit("B", winner="A")
    current = service.get_candidate_tree(pid)
    latest.write_bytes(old_bytes)

    reopened = _reopen(second)
    assert reopened.get_candidate_tree(pid) == current
    with pytest.raises((KeyError, ValueError)):
        reopened.revive_candidate(pid, loser_a)
    loser_b = _loser(current, "B-other")
    result = reopened.revive_candidate(pid, loser_b)
    assert result["revived_candidate"]["parent_candidate_id"] == loser_b


@pytest.mark.parametrize("transition", ["decision", "undo"])
def test_upgrade_recovers_legacy_batch_and_pending_child_from_review_history(paper, transition):
    service, pid, submit = paper
    first = submit("A")
    root = _root(first)
    loser = _loser(service.get_candidate_tree(pid), "A-other")
    child = service.revive_candidate(pid, loser)["revived_candidate"]
    tree_a = service.get_candidate_tree(pid)
    legacy = [(root / "latest.json").read_bytes()]
    if transition == "decision":
        current = service.decide_proposal(pid, first.proposals[0].id, "reject")
    else:
        submit("B", winner="A")
        loser_b = _loser(service.get_candidate_tree(pid), "B-other")
        legacy.append((root / "latest.json").read_bytes())
        current = service.undo(pid)

    # 17.0.1 retained the last published JSON even after navigating away.
    # Preserve its original decision history and discard only the new index.
    with closing(sqlite3.connect(Path(first.project.project_dir) / "project.sqlite3")) as db, db:
        db.executescript("DROP TABLE revision_candidates; DROP TABLE candidate_batches;")
    for raw in legacy:
        payload = json.loads(raw)
        payload.pop("project_revision_id", None)
        data = json.dumps(payload).encode()
        (root / (payload["tree_id"] + ".json")).write_bytes(data)
        (root / "latest.json").write_bytes(data)

    reopened = _reopen(current)
    assert reopened.get_candidate_tree(pid)["candidates"] == tree_a["candidates"]
    if transition == "undo":
        with pytest.raises((KeyError, ValueError)):
            reopened.revive_candidate(pid, loser_b)
    assert reopened.revive_candidate(pid, loser)["revived_candidate"] == child
    _assert_tree(_reopen(current), current, tree_a)


def test_adding_standalone_ranking_keeps_its_own_losers_when_winners_match(tmp_path):
    service, project, nodes = transport.manuscript(tmp_path)
    state = service.get_state(project.id)
    pipeline = PaperAnalysisPipeline()

    def rank(hint):
        edits = [
            transport.edit(nodes[0], "winner", "A clear premise.", severity="high"),
            transport.edit(nodes[0], hint, "Alternative wording.", severity="low"),
        ]
        return pipeline._build_proposals(
            service, state, [(1, _NativeEdit.model_validate(e)) for e in edits],
            _Approval(state, None, None, []), [], "general", "general", {},
        )

    first, edges, _ = rank("first")
    second, _, _ = rank("second")
    assert first[0].id == second[0].id
    assert service.get_candidate_tree(project.id)["status"] == "empty"
    saved = service.add_proposals(project.id, first, edges)
    active = _reopen(saved).get_candidate_tree(project.id)
    assert {r["id_hint"] for r in active["rejected_pool"] if r["origin"] == "submitted"} == {"first"}


def test_stitch_keeps_revival_acknowledged_after_ranking(tmp_path, monkeypatch):
    service, project, nodes = transport.manuscript(tmp_path)
    pid = project.id
    reviewer = _reopen(service.get_state(pid))
    monkeypatch.setattr("paperstudio.editorial.pipeline.audit_merged_manuscript_coherence",
                        lambda *a, **kw: {"summary_zh": "Review", "seams": [{"node_id": nodes[-1].id}]})
    transport.scripted(monkeypatch, nodes, edits=[
        transport.edit(nodes[0], "winner", "A clear premise.", severity="high"),
        transport.edit(nodes[0], "other", "Alternative wording.", severity="low"),
    ], stitch=lambda prompt: [transport.edit(nodes[-1], "stitch", "A clear conclusion.")])

    commit = ProposalBatch.commit
    acknowledged = []

    def after_ranking(batch, writer, state, proposals, dependencies=()):
        if batch.tree and batch.tree["stage"] == "stitch":
            loser = _loser(reviewer.get_candidate_tree(pid), "other")
            # The writer cannot start committing until a separate handle
            # has returned a successful acknowledgement for this child.
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(reviewer.revive_candidate, pid, loser,
                                     expected_version=state.project.version).result(timeout=10)
            acknowledged.append(result["revived_candidate"])
        return commit(batch, writer, state, proposals, dependencies)

    monkeypatch.setattr(ProposalBatch, "commit", after_ranking)
    PaperAnalysisPipeline().run(service, pid, transport.config(run_semantic_audit=False))
    child, = acknowledged
    assert child["status"] == "pending" and child["proposal_id"] is None

    def check(reader, stage):
        tree = reader.get_candidate_tree(pid)
        assert tree["stage"] == stage
        assert len(tree["selected_candidate_ids"]) == (2 if stage == "stitch" else 1)
        assert set(tree["selected_candidate_ids"]) == {p.id for p in reader.get_state(pid).proposals}
        children = [r for r in tree["candidates"] if r["parent_candidate_id"] == child["parent_candidate_id"]]
        assert children == [child]
        parent = next(r for r in tree["rejected_pool"] if r["id_hint"] == "other")
        assert not parent["revive_as_pending_child"]

    check(service, "stitch")
    reopened = _reopen(service.get_state(pid))
    check(reopened, "stitch")
    reopened.undo(pid)
    check(reopened, "stage5")
    reopened.redo(pid)
    check(reopened, "stitch")
