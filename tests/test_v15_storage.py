"""Synthetic projects exercising real SQLite locks, history and migrations."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from threading import Barrier

import pytest

from paperstudio.models import IngestResult, Project, ProjectState, SourceFile
from paperstudio.storage import ProjectStore, VersionConflict


def _bundle(root, raw):
    file = SourceFile(path="paper.md", sha256=sha256(raw).hexdigest(), size_bytes=len(raw))
    project = Project(name="Paper", project_dir=str(root), entrypoint=file.path, format="markdown")
    return ProjectState(project=project, files=[file]), {file.id: raw}


def _create(root, raw=b"synthetic"):
    store = ProjectStore(root)
    store.create(*_bundle(root, raw))
    return store


def test_concurrent_full_edits_keep_every_change(tmp_path):
    store = _create(tmp_path / "paper")
    start = Barrier(4)

    def edit(worker):
        client = ProjectStore(store.project_dir)
        start.wait(timeout=10)
        for index in range(4):
            with client.atomic() as state:
                action = f"review-{worker}-{index}"
                state.warnings.append(action)
                saved = store.save(state, action=action, expected_version=state.project.version)
                assert client.load() == saved

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(edit, range(4)))
    state = ProjectStore(store.project_dir).load()
    assert state.project.version == len(set(state.warnings)) == 16
    assert state.warnings == [event.action for event in store.history()]
    with store._transaction() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA busy_timeout").fetchone()[0] == 15_000
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert list(db.execute("PRAGMA foreign_key_check")) == []


def test_concurrent_creation_has_one_winner(tmp_path):
    start = Barrier(4)
    root = tmp_path / "paper"

    def create(index):
        start.wait(timeout=10)
        raw = f"synthetic {index}".encode()
        try:
            _create(root, raw)
        except FileExistsError:
            return None
        return raw

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(create, range(4)))
    winner, = [raw for raw in outcomes if raw is not None]
    store = ProjectStore(root)
    assert store.read_object(store.load().files[0].sha256) == winner
    assert len(list(store.objects.iterdir())) == 1


def test_atomic_scope_rolls_back_history_and_preserves_independent_paths(tmp_path):
    left = _create(tmp_path / "left/paper.paperproject", b"left")
    right = _create(tmp_path / "right/paper.paperproject", b"right")
    before = left.load()
    with pytest.raises(RuntimeError, match="cancel"):
        with left.atomic() as state:
            left.save(state, action="review", expected_version=0)
            with right.atomic() as other:
                right.save(other, action="independent", expected_version=0)
            assert left.undo(expected_version=1).can_redo
            assert left.redo(expected_version=2).project.version == 3
            assert len(left.history()) == 3
            with ThreadPoolExecutor(max_workers=1) as pool:
                assert pool.submit(left.load).result(timeout=10) == before
            raise RuntimeError("cancel")
    assert left.load() == before and left.history() == []
    assert [event.action for event in right.history()] == ["independent"]
    assert right.read_object(right.load().files[0].sha256) == b"right"


def test_nested_failures_do_not_commit_partial_edits(tmp_path):
    store = _create(tmp_path)

    def fail(_):
        raise OSError("failed publication")

    with store.atomic() as initial:
        with pytest.raises(OSError):
            store.save(initial, action="aborted", expected_version=0, before_commit=fail)
        assert store.load() == initial
        with pytest.raises(VersionConflict):
            with store.atomic() as nested:
                store.save(nested, action="discard", expected_version=0)
                store.undo(expected_version=0)
        assert not store.history()
        saved = store.save(initial, action="keep", expected_version=0)
    assert store.load() == saved
    assert [event.action for event in store.history()] == ["keep"]


def test_version_cannot_relabel_an_old_revision(tmp_path):
    store = _create(tmp_path)
    old = store.load()
    current = store.save(old, action="next", expected_version=0)
    old.project.version = current.project.version
    with pytest.raises(ValueError, match="different project revision"):
        store.save(old, action="stale", expected_version=1)
    assert store.load() == current


@pytest.mark.parametrize("version", [0, 13, 14])
def test_old_revision_json_survives_upgrade_and_rollback(tmp_path, version):
    store = _create(tmp_path)
    head = store.load()
    legacy = json.dumps({
        "project": head.project.model_dump(mode="json"),
        "warnings": ["legacy"],
        "author_signoffs": 17,
        "proposals": [
            {"id": "a", "title": "approved", "status": "accept", "approval_status": "author_approved"},
            {"id": "b", "title": "suggested", "status": "accept"},
        ],
    })
    with closing(sqlite3.connect(store.db_path)) as db, db:
        assert db.execute("PRAGMA journal_mode = DELETE").fetchone()[0] == "delete"
        db.execute(f"PRAGMA user_version = {version}")
        db.execute("UPDATE revisions SET state_json = ?", (legacy,))
    old = store.load()
    assert old.files == head.files and old.author_signoffs == 1 and old.signoffs_top == 0
    assert old.ingest_metadata == {}
    assert [p.author_decision for p in old.proposals] == ["accepted", "pending"]
    assert all(p.verification_status == "MISSING" for p in old.proposals)
    assert old.warnings == ["legacy"]
    with pytest.raises(VersionConflict):
        store.save(old, expected_version=7, action="conflict")
    with closing(sqlite3.connect(store.db_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == version
    saved = store.save(old, expected_version=0, action="review")
    assert ProjectStore(tmp_path).load() == saved
    assert store.undo(expected_version=1).project_revision_id == old.project_revision_id
    assert store.redo(expected_version=2).project_revision_id == saved.project_revision_id
    with closing(sqlite3.connect(store.db_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 15
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("SELECT state_json FROM revisions WHERE id = ?",
                          (old.project_revision_id,)).fetchone()[0] == legacy


def test_future_schema_is_never_downgraded(tmp_path):
    store = _create(tmp_path)
    initial = store.load()
    with closing(sqlite3.connect(store.db_path)) as db:
        db.execute("PRAGMA user_version = 99")
    with pytest.raises(ValueError, match="schema version 99"):
        store.save(initial, action="edit", expected_version=0)
    assert store.load() == initial and not store.history()
    with closing(sqlite3.connect(store.db_path)) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 99


def test_original_snapshot_verification_and_atomic_rollback(tmp_path):
    store = _create(tmp_path / "paper", b"import")
    first = store.load()
    incoming, objects = _bundle(store.project_dir, b"sync")
    incoming.project = first.project
    updated = store.sync_sources(incoming, objects, expected_version=0)
    original = ProjectStore(store.project_dir).original_state()
    assert original.files == first.files and original.project_revision_id == first.project_revision_id
    assert original.project.project_dir == str(store.project_dir)
    assert original.project.version == updated.project.version == 1
    assert store.load() == updated
    raw = {source.id: store.read_object(source.sha256) for source in original.files}

    def fail(saved):
        assert saved.files == first.files
        raise OSError("failed publication")

    with pytest.raises(OSError, match="failed publication"):
        store.sync_sources(original, raw, action="rollback_project", expected_version=1, before_commit=fail)
    assert store.load() == updated and len(store.history()) == 1
    reverted = store.sync_sources(original, raw, action="rollback_project", expected_version=1)
    assert reverted.files == first.files and reverted.project_revision_id != first.project_revision_id
    assert [event.action for event in store.history()] == ["sync_external_source", "rollback_project"]
    assert store.undo(expected_version=2).files == updated.files
    assert store.redo(expected_version=3).files == first.files


@pytest.mark.parametrize("fault", ["missing", "corrupt", "size", "identity"])
def test_original_snapshot_rejects_corruption(tmp_path, fault):
    store = _create(tmp_path)
    first = store.load()
    path = store.objects / first.files[0].sha256
    if fault == "missing":
        path.unlink()
    elif fault == "corrupt":
        path.write_bytes(b"corrupted")
    else:
        with closing(sqlite3.connect(store.db_path)) as db, db:
            if fault == "size":
                db.execute("UPDATE source_files SET metadata = json_set(metadata, '$.size_bytes', 99)")
            else:
                db.execute("UPDATE revisions SET state_json = json_set(state_json, '$.project.id', 'foreign')")
    with pytest.raises(FileNotFoundError if fault == "missing" else ValueError):
        store.original_state()
    assert store.history() == []


def test_ingest_metadata_round_trips_per_revision(tmp_path):
    store = ProjectStore(tmp_path)
    state, objects = _bundle(tmp_path, b"first")
    bundle = IngestResult(
        format=state.project.format, entrypoint=state.project.entrypoint, files=state.files,
        objects=objects, nodes=[], metadata={"pages": [{"index": 1, "confidence": 0.75}], "ocr": False},
    )
    state.ingest_metadata = bundle.metadata
    created = store.create(state, bundle.objects)
    bundle.metadata.clear()
    assert ProjectStore(tmp_path).load().ingest_metadata == created.ingest_metadata
    assert created.ingest_metadata["pages"][0]["confidence"] == 0.75
    updated, new_objects = _bundle(tmp_path, b"second")
    updated.project = created.project
    updated.ingest_metadata = {"pages": [], "ocr": True}
    synced = store.sync_sources(updated, new_objects, expected_version=0)
    assert store.original_state().ingest_metadata == created.ingest_metadata
    assert store.undo(expected_version=1).ingest_metadata == created.ingest_metadata
    assert ProjectStore(tmp_path).redo(expected_version=2).ingest_metadata == synced.ingest_metadata


def test_peek_navigates_active_timeline_without_moving_cursor(tmp_path):
    store = _create(tmp_path)
    first = store.load()
    assert store.peek(redo=False) is None and store.peek(redo=True) is None
    source = first.files[0]
    pointers = {"analysis/reference.json": source.sha256}
    first = store.bind_evidence(project_revision_id=first.project_revision_id,
                                pointers=pointers, expected_version=0)
    other, objects = _bundle(tmp_path, b"new source")
    other.project = first.project
    synced = store.sync_sources(other, objects, expected_version=0)
    tip = store.save(synced, action="edit", expected_version=1)
    middle = store.undo(expected_version=2)
    before = {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.iterdir() if p.is_file()}
    previous = store.peek(redo=False)
    following = ProjectStore(tmp_path).peek(redo=True)
    assert previous.project.version == following.project.version == middle.project.version == 3
    assert previous.project_revision_id == first.project_revision_id
    assert previous.files == first.files and previous.evidence_pointers == pointers
    assert not previous.can_undo and previous.can_redo
    assert following.project_revision_id == tip.project_revision_id
    assert following.files == synced.files and following.evidence_pointers == {}
    assert following.can_undo and not following.can_redo
    assert store.load() == middle
    assert {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in tmp_path.iterdir() if p.is_file()} == before
    assert len(store.history()) == 3
    branch = store.save(middle, action="branch", expected_version=3)
    assert store.peek(redo=True) is None
    assert store.peek(redo=False).project_revision_id == middle.project_revision_id
    with pytest.raises(VersionConflict):
        store.redo(expected_version=following.project.version)
    assert store.load() == branch


def test_peek_isolated_from_uncommitted_cursor_changes(tmp_path):
    store = _create(tmp_path)
    first = store.load()
    edited = store.save(first, action="edit", expected_version=0)
    with store.atomic():
        store.undo(expected_version=1)
        assert store.peek(redo=False) is None
        assert store.peek(redo=True).project_revision_id == edited.project_revision_id
        with ThreadPoolExecutor(max_workers=1) as pool:
            before = pool.submit(store.peek, redo=False).result(timeout=10)
            assert before.project_revision_id == first.project_revision_id
            assert before.project.version == 1
    assert store.peek(redo=True).project.version == 2
