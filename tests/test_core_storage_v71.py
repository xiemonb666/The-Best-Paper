"""Regression checks for short write transactions and immutable source objects."""

import errno
import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from unittest.mock import patch

import pytest

from paperstudio.models import Project, ProjectState, SourceFile
from paperstudio.storage import ProjectStore, VersionConflict


def _bundle(store, raw=b"initial", state=None):
    if state is None:
        state = ProjectState(project=Project(
            name="Paper", project_dir=str(store.project_dir), format="markdown", entrypoint="main.md",
        ))
    source = SourceFile(path="main.md", size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    return state.model_copy(update={"files": [source]}), {source.id: raw}


def test_save_validates_one_full_revision_and_returns_an_independent_snapshot(tmp_path):
    store = ProjectStore(tmp_path / "paper")
    initial = store.create(*_bundle(store))
    state = store.sync_sources(*_bundle(store, b"edited", initial), expected_version=0)
    state.warnings.append("reviewed")
    state.project.project_dir = "somewhere else"
    state.can_redo = True
    with patch.object(ProjectState, "model_validate_json", wraps=ProjectState.model_validate_json) as parse:
        saved = store.save(state, action="review", expected_version=1)
        assert parse.call_count == 1
    assert saved == store.load()
    assert saved.can_undo and not saved.can_redo
    assert saved.project.project_dir == str(store.project_dir)
    state.warnings.clear()
    state.files[0].occurrence_ids.append("forged")
    assert saved.warnings == ["reviewed"] and not saved.files[0].occurrence_ids
    saved.files[0].occurrence_ids.append("forged")
    with pytest.raises(ValueError, match="immutable"):
        store.save(saved, action="review", expected_version=2)
    assert not store.load().files[0].occurrence_ids


def test_stage_and_fsync_before_sqlite_writer_lock_and_recheck_version(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "paper")
    fsync = os.fsync
    calls = []

    def probe(fd):
        calls.append(store.db_path.exists())
        if store.db_path.exists():
            with closing(sqlite3.connect(store.db_path, timeout=0)) as db:
                db.execute("BEGIN IMMEDIATE")
                db.rollback()
            if len(calls) == 3:
                # Simulate a competing writer that wins while staging is in progress.
                store.save(store.load(), action="review", expected_version=1)
        fsync(fd)

    monkeypatch.setattr(os, "fsync", probe)
    initial = store.create(*_bundle(store))
    synced = store.sync_sources(*_bundle(store, b"edited", initial), expected_version=0)
    with pytest.raises(VersionConflict):
        store.sync_sources(*_bundle(store, b"lost", synced), expected_version=1)
    assert calls == [False, True, True]
    assert store.load().project.version == 2
    assert {path.name for path in store.objects.iterdir()} == {
        initial.files[0].sha256, synced.files[0].sha256,
    }


@pytest.mark.parametrize("error", [
    OSError(errno.ENOTSUP, "links unavailable"),
    OSError(errno.EXDEV, "cross-device link"),
    PermissionError(errno.EPERM, "links forbidden"),
    NotImplementedError(),
])
def test_unsupported_hard_links_publish_complete_staged_copies(tmp_path, monkeypatch, error):
    store = ProjectStore(tmp_path / "paper")
    attempts = []

    def unavailable(staged, target):
        assert not target.exists()
        attempts.append(staged.read_bytes())
        raise error

    monkeypatch.setattr(os, "link", unavailable, raising=False)
    state = store.create(*_bundle(store))
    updated = store.sync_sources(*_bundle(store, b"updated", state), expected_version=0)
    pdf_digest = sha256(b"PDF").hexdigest()
    store._put_object(pdf_digest, b"PDF")
    assert attempts == [b"initial", b"updated", b"PDF"]
    assert store.read_object(pdf_digest) == b"PDF"
    assert store.read_object(updated.files[0].sha256) == b"updated"
    assert store.read_object(state.files[0].sha256) == b"initial"
    assert len(list(store.objects.iterdir())) == 3


def test_failed_publication_cleans_staging_and_preserves_head(tmp_path, monkeypatch):
    store = ProjectStore(tmp_path / "paper")
    initial = store.create(*_bundle(store))

    def io_error(*args):
        raise OSError(errno.EIO, "disk error")

    monkeypatch.setattr(os, "link", io_error, raising=False)
    with pytest.raises(OSError, match="disk error"):
        store.sync_sources(*_bundle(store, b"changed", initial), expected_version=0)
    assert store.load() == initial and not store.history()
    assert [path.name for path in store.objects.iterdir()] == [initial.files[0].sha256]
