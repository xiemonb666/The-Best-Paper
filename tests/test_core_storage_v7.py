"""Source synchronization keeps prior manifests, bytes, and decisions recoverable."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from threading import Barrier

import pytest

from paperstudio.models import Project, ProjectState, SourceFile
from paperstudio.storage import ProjectStore, VersionConflict


def _bundle(state, data):
    """Reuse the entrypoint ID across edits while allowing added and removed files."""
    state = state.model_copy(deep=True)
    state.files = [
        SourceFile(id=f"id-{path}", path=path, size_bytes=len(raw), sha256=sha256(raw).hexdigest())
        for path, raw in data.items()
    ]
    return state, {source.id: data[source.path] for source in state.files}


@pytest.fixture
def store(tmp_path):
    store = ProjectStore(tmp_path / "manuscript.paperproject")
    state = ProjectState(project=Project(
        name="Paper", project_dir=str(store.project_dir), format="latex", entrypoint="main.tex"
    ))
    store.create(*_bundle(state, {"main.tex": b"Original", "old.tex": b"Old section"}))
    return store


def test_sync_reopen_save_undo_redo_and_branch(store):
    initial = store.load()
    incoming, objects = _bundle(initial, {"part.tex": b"New section", "main.tex": b"Updated"})
    incoming.warnings = ["re-ingested"]
    incoming.files[0].occurrence_ids = ["one", "two"]
    synced = store.sync_sources(incoming, objects, expected_version=0)
    assert synced.project.id == initial.project.id
    assert synced.project.version == 1 and incoming.project.version == 0
    assert synced.files == incoming.files
    assert synced.can_undo and not synced.can_redo
    store = ProjectStore(store.project_dir)
    assert store.load() == synced
    for source in synced.files:
        assert store.read_object(source.sha256) == objects[source.id]
    assert store.read_object(initial.files[0].sha256) == b"Original"

    # Neither a forged action name nor an old (initial) manifest enables replacement.
    forged = synced.model_copy(update={"files": initial.files})
    with pytest.raises(ValueError, match="immutable"):
        store.save(forged, action="sync_external_source", expected_version=1)
    synced.warnings.append("review")
    saved = store.save(synced, action="review", expected_version=1)
    assert saved.files == incoming.files
    assert store.undo(expected_version=2).warnings == ["re-ingested"]
    original = store.undo(expected_version=3)
    assert original.files == initial.files and original.warnings == []
    assert not original.can_undo and original.can_redo
    assert ProjectStore(store.project_dir).redo(expected_version=4).files == incoming.files
    assert store.redo(expected_version=5).warnings == saved.warnings
    previous = store.undo(expected_version=6)
    replacement, objects = _bundle(previous, {"main.tex": b"Third"})
    branch = store.sync_sources(replacement, objects, expected_version=7)
    assert not branch.can_redo and branch.files == replacement.files
    assert store.redo(expected_version=8) == branch
    events = store.history()
    assert [event.action for event in events] == [
        "sync_external_source", "review", "undo", "undo", "redo", "redo", "undo",
        "sync_external_source",
    ]
    assert [event.version for event in events] == list(range(1, 9))
    assert events[0].after_revision_id == events[4].after_revision_id
    # Branching truncates the redo timeline only. Its old revision still has its manifest.
    with closing(sqlite3.connect(store.db_path)) as db:
        payload, = db.execute(
            "SELECT state_json FROM revisions WHERE id = ?", (events[1].after_revision_id,)
        ).fetchone()
        assert ProjectState.model_validate_json(payload).files == incoming.files
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert store.undo(expected_version=8).files == incoming.files


def test_sync_from_v6_database_preserves_all_legacy_revisions(store):
    original = store.load()
    reviewed = original.model_copy(update={"warnings": ["legacy review"]})
    store.save(reviewed, action="review", expected_version=0)
    # v6 uses this same schema and leaves files out of every revision's JSON.
    with closing(sqlite3.connect(store.db_path)) as db, db:
        for revision, payload in db.execute("SELECT id, state_json FROM revisions").fetchall():
            data = json.loads(payload)
            for field in ("files", "revised_pdf_stale", "rendered_proposal_ids", "rendered_compile_mode"):
                data.pop(field, None)
            db.execute("UPDATE revisions SET state_json = ? WHERE id = ?", (json.dumps(data), revision))
        legacy = db.execute("SELECT id, state_json FROM revisions").fetchall()

    store = ProjectStore(store.project_dir)
    head = store.load()
    assert head.files == original.files and head.warnings == reviewed.warnings
    new, objects = _bundle(head, {"main.tex": b"External changes"})
    edited = store.sync_sources(new, objects, expected_version=1)
    assert edited.files == new.files
    assert store.undo(expected_version=2).files == original.files
    assert store.undo(expected_version=3).warnings == []
    restored = store.redo(expected_version=4)
    assert restored.files == original.files and restored.warnings == reviewed.warnings
    assert store.redo(expected_version=5).files == new.files
    with closing(sqlite3.connect(store.db_path)) as db:
        assert set(legacy) <= set(db.execute("SELECT id, state_json FROM revisions"))


@pytest.mark.parametrize("invalid", [
    "missing", "extra", "wrong_digest", "wrong_size", "duplicate_id", "duplicate_path",
    "foreign_project", "empty", "non_bytes", "paths_as_keys", "no_objects",
])
def test_invalid_sync_publishes_nothing(store, invalid):
    original = store.load()
    new, objects = _bundle(original, {"main.tex": b"Edited", "other.tex": b"Other"})
    if invalid == "missing":
        del objects["id-other.tex"]
    elif invalid == "extra":
        objects["unused"] = b"unused"
    elif invalid == "wrong_digest":
        objects["id-other.tex"] = b"other"
    elif invalid == "wrong_size":
        new.files[1].size_bytes += 1
    elif invalid == "duplicate_id":
        new.files[1].id = new.files[0].id
    elif invalid == "duplicate_path":
        new.files[1].path = new.files[0].path
    elif invalid == "foreign_project":
        new.project.id = "another-project"
    elif invalid == "empty":
        new.files.clear()
        objects.clear()
    elif invalid == "non_bytes":
        objects["id-other.tex"] = "Other"
    elif invalid == "paths_as_keys":
        objects = {source.path: objects[source.id] for source in new.files}
    elif invalid == "no_objects":
        new, objects = original, None
    with pytest.raises(ValueError):
        store.sync_sources(new, objects, expected_version=0)
    assert store.load() == original and not store.history()
    assert {path.name for path in store.objects.iterdir()} == {f.sha256 for f in original.files}


def test_sync_rollback_preserves_redo_and_reuses_staged_objects(store):
    original = store.load()
    first = store.sync_sources(*_bundle(original, {"main.tex": b"First"}), expected_version=0)
    head = store.undo(expected_version=1)
    before = store.history()
    new, objects = _bundle(head, {"main.tex": b"Second"})
    with closing(sqlite3.connect(store.db_path)) as db:
        db.execute(
            """CREATE TRIGGER fail_event BEFORE INSERT ON decision_events
               WHEN NEW.action = 'sync_external_source'
               BEGIN SELECT RAISE(ABORT, 'event failed'); END"""
        )
        with pytest.raises(sqlite3.IntegrityError, match="event failed"):
            store.sync_sources(new, objects, expected_version=2)
        assert store.load() == head and store.history() == before
        db.execute("DROP TRIGGER fail_event")
    assert store.redo(expected_version=2).files == first.files
    state = store.undo(expected_version=3)
    retried = store.sync_sources(*_bundle(state, {"main.tex": b"Second"}), expected_version=4)
    assert retried.files == new.files
    assert store.read_object(first.files[0].sha256) == b"First"


def test_sync_deduplicates_and_rechecks_existing_objects(store):
    data = {"main.tex": b"Updated", "duplicate.tex": b"Updated"}
    synced = store.sync_sources(*_bundle(store.load(), data), expected_version=0)
    assert len(list(store.objects.iterdir())) == 3  # Two originals, one new object.
    original = store.undo(expected_version=1)
    path = store.objects / synced.files[0].sha256
    path.write_bytes(b"Corrupt")
    with pytest.raises(ValueError, match="SHA-256"):
        store.sync_sources(*_bundle(original, data), expected_version=2)
    assert store.load() == original and original.can_redo
    assert path.read_bytes() == b"Corrupt"


def test_concurrent_sync_checks_expected_and_state_versions(store):
    initial = store.load()
    barrier = Barrier(2)

    def sync(raw):
        client = ProjectStore(store.project_dir)
        state, objects = _bundle(client.load(), {"main.tex": raw})
        barrier.wait(timeout=10)
        try:
            return client.sync_sources(state, objects, expected_version=0)
        except VersionConflict as exc:
            assert (exc.expected, exc.actual) == (0, 1)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sync, [b"First", b"Second"]))
    assert results.count(None) == 1 and store.load() in results
    with pytest.raises(VersionConflict):
        store.sync_sources(*_bundle(initial, {"main.tex": b"Stale"}), expected_version=1)
    assert len(store.history()) == 1
    assert len(list(store.objects.iterdir())) == 3
