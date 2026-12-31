"""Synthetic manuscript revisions and working files for the service and storage hooks."""

from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import stat
from types import SimpleNamespace

import pytest

from paperstudio.models import Project, ProjectState, SourceFile
from paperstudio.research.expression_track import (
    load_persisted_evidence_freezes, save_persisted_evidence_freeze,
)
from paperstudio.service import PaperStudioService
from paperstudio.storage import ProjectStore, VersionConflict
from paperstudio.storage.sidecars import sidecar_transition


def _write(root, files):
    for name, raw in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def _files(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_service_sync_restores_both_revisions_across_restart(tmp_path):
    project = tmp_path / "paper"
    root = project / "artifacts"
    entry = tmp_path / "main.md"
    entry.write_bytes(b"Snow fell across three fields.\r\n")
    svc = PaperStudioService()
    pid = svc.open_project(entry, project).id
    initial = svc.get_state(pid)
    stable = {
        "unrelated/notes.txt": b"notes",
        "v10/revisions/archived-id/ledgers/ref.json": b"registered",
        "v11/notes.txt": b"unrelated",
    }
    originals = {
        "analysis/latest.json": b'{"readability": 3}',
        "analysis/diagnosis_plan.json": b'{"approved": true}',
        "analysis/per_edit_scores.json": b'{"edits": []}',
        "analysis/score_packet_manifest.json": b"{}",
        "citation_audit.json": b'{"audit": 1}',
        "citations/audit.json": b'{"legacy": true}',
        "v11/v11_snapshot.json": b'{"snapshot": 1}',
        "v8/tournament.json": b'{"score": 7}',
        "v8/workbench/evidence.json": b"[]",
        "v10/rationale_ledger.json": b"{}",
        "v10/decoys/1/answer.bin": bytes(range(256)),
        "blind/reports/bidirectional_report.json": b'{"report": 1}',
    }
    _write(root, originals | stable)
    freezes = save_persisted_evidence_freeze(
        str(project), trigger_table="observation", changed_evidence_ids=["snow-1"],
    )
    originals["v14/frozen_evidence.json"] = (root / "v14/frozen_evidence.json").read_bytes()
    assert svc.sync_external_source(pid, {entry.name: entry.read_bytes()}) == initial
    assert _files(root) == originals | stable
    changed = svc.sync_external_source(pid, {entry.name: b"Snow fell across six fields.\n"})
    assert _files(root) == stable
    assert not load_persisted_evidence_freezes(str(project))
    fresh = {"analysis/latest.json": b'{"readability": 4}', "v8/workbench": b"new",
             "blind/comparison.json": b'{"report": 2}'}
    _write(root, fresh)
    with pytest.raises(VersionConflict):
        svc.sync_external_source(pid, {entry.name: b"obsolete"}, expected_version=initial.project.version)
    assert _files(root) == fresh | stable
    svc.close_project(pid)
    svc = PaperStudioService()
    assert svc.load_project(project).id == pid
    restored = svc.undo(pid)
    assert restored.project_revision_id == initial.project_revision_id
    assert not restored.evidence_pointers
    assert _files(root) == originals | stable
    assert load_persisted_evidence_freezes(str(project)) == freezes
    assert svc.redo(pid).project_revision_id == changed.project_revision_id
    assert _files(root) == fresh | stable
    assert not load_persisted_evidence_freezes(str(project))
    rolled_back = svc.rollback_project(pid)
    assert rolled_back.files == initial.files and _files(root) == stable
    assert svc.undo(pid).project_revision_id == changed.project_revision_id
    assert _files(root) == fresh | stable
    assert svc.redo(pid).project_revision_id == rolled_back.project_revision_id
    assert _files(root) == stable


@pytest.fixture
def store(tmp_path):
    db = ProjectStore(tmp_path / "paper")
    raw = b"Three fields."
    file = SourceFile(path="paper.md", sha256=sha256(raw).hexdigest(), size_bytes=len(raw))
    project = Project(name="Snow", project_dir=str(db.project_dir), entrypoint=file.path, format="markdown")
    db.create(ProjectState(project=project, files=[file]), {file.id: raw})
    return db


def _reset(store, *, fail=False):
    previous = store.load()
    baseline = store.original_state()
    objects = {f.id: store.read_object(f.sha256) for f in baseline.files}
    with sidecar_transition(store, previous, action="rollback_project") as publish:
        result = store.sync_sources(baseline, objects, action="rollback_project",
                                    expected_version=previous.project.version, before_commit=publish)
        if fail:
            assert not _files(store.project_dir / "artifacts")
            raise RuntimeError("cancel transaction")
        return result


def _navigate(store, action="undo"):
    previous = store.load()
    with sidecar_transition(store, previous, action=action) as publish:
        return getattr(store, action)(expected_version=previous.project.version, before_commit=publish)


def test_identical_source_rollback_still_crosses_boundary_and_preserves_new_results(store):
    root = store.project_dir / "artifacts"
    original = {"v8/notes.bin": b"\x00\xff", "v10/example.json": b"old"}
    _write(root, original)
    previous = store.load()
    with pytest.raises(RuntimeError, match="cancel transaction"):
        _reset(store, fail=True)
    assert store.load() == previous and not store.history()
    assert _files(root) == original
    reset = _reset(store)
    assert reset.files == previous.files and not _files(root)
    _write(root, {"v8/notes.bin": b"new"})
    assert _navigate(store).project_revision_id == previous.project_revision_id
    assert _files(root) == original
    assert _navigate(store, "redo").project_revision_id == reset.project_revision_id
    assert _files(root) == {"v8/notes.bin": b"new"}
    store.save(store.load(), action="ordinary-edit", expected_version=store.load().project.version)
    _write(root, {"v8/notes.bin": b"ordinary"})
    _navigate(store)
    assert _files(root) == {"v8/notes.bin": b"ordinary"}


def test_sqlite_commit_failure_reverts_both_sides_of_the_swap(store):
    root = store.project_dir / "artifacts"
    before = {"v8/review.json": b"old", "v10/decoys/sample": b"old example"}
    after = {"v8/review.json": b"new", "analysis/latest.json": b"new notes"}
    _write(root, before)
    current = _reset(store)
    _write(root, after)
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
        with sidecar_transition(store, current, action="undo") as publish:
            store.undo(expected_version=current.project.version, before_commit=publish)
            assert _files(root) == before
            # Fail only at the real outermost commit, after every hook returned.
            with store._transaction(write=True) as db:
                db.execute("PRAGMA defer_foreign_keys = ON")
                db.execute("INSERT INTO revision_sidecars VALUES ('missing-revision', 'invalid')")
    assert store.load() == current and len(store.history()) == 1
    assert _files(root) == after
    _navigate(store)
    assert _files(root) == before


def test_concurrent_sidecar_replacement_is_preserved(store, monkeypatch):
    root = store.project_dir / "artifacts"
    _write(root, {"analysis/latest.json": b"earlier"})
    put = store._put_object

    def concurrent_write(digest, data):
        put(digest, data)
        if data == b"earlier":
            _write(root, {"analysis/latest.json": b"concurrent"})

    monkeypatch.setattr(store, "_put_object", concurrent_write)
    with pytest.raises(ValueError, match="Sidecars changed"):
        _reset(store)
    assert not store.history()
    assert _files(root) == {"analysis/latest.json": b"concurrent"}


@pytest.mark.parametrize("tamper", ["object", "wrong_revision", "traversal", "other_artifact"])
def test_bad_snapshot_never_publishes_or_advances_history(store, tamper):
    root = store.project_dir / "artifacts"
    _write(root, {"blind/report.json": b"first"})
    before = store.load()
    current = _reset(store)
    fresh = {"analysis/latest.json": b"second", "manual.txt": b"leave alone"}
    _write(root, fresh)
    with store._transaction(write=True) as db:
        row = db.execute("SELECT manifest_sha256 FROM revision_sidecars WHERE revision_id = ?",
                         (before.project_revision_id,)).fetchone()
        manifest = json.loads(store.read_object(row[0]))
        digest = manifest["files"]["blind/report.json"]
        if tamper == "object":
            store._object_path(digest).write_bytes(b"corrupt")
        else:
            if tamper == "wrong_revision":
                manifest["project_revision_id"] = current.project_revision_id
            else:
                name = "blind/../../outside" if tamper == "traversal" else "manual.txt"
                manifest["files"][name] = digest
            raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
            digest = sha256(raw).hexdigest()
            store._put_object(digest, raw)
            db.execute("UPDATE revision_sidecars SET manifest_sha256 = ? WHERE revision_id = ?",
                       (digest, before.project_revision_id))
    with pytest.raises(ValueError):
        _navigate(store)
    assert store.load() == current and len(store.history()) == 1
    assert _files(root) == fresh and not (store.project_dir / "outside").exists()


def test_linked_working_directory_never_reads_or_moves_the_target(store):
    root = store.project_dir / "artifacts"
    _write(root, {"v8/report.json": b"retain"})
    external = store.project_dir.parent / "outside"
    _write(external, {"old.json": b"unrelated"})
    try:
        (root / "v8/link").symlink_to(external, target_is_directory=True)
    except (NotImplementedError, OSError):
        pytest.skip("Directory symlinks unavailable")
    with pytest.raises(ValueError, match="linked path"):
        _reset(store)
    assert _files(external) == {"old.json": b"unrelated"}
    assert (root / "v8/report.json").read_bytes() == b"retain"
    assert not store.history()


def test_reparse_points_are_refused_without_symlink_privileges(store, monkeypatch):
    root = store.project_dir / "artifacts"
    _write(root, {"v10/decoys/items.json": b"do not read"})
    original = Path.lstat

    def reparse_point(path):
        if path == root / "v10/decoys":
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(path)

    monkeypatch.setattr(Path, "lstat", reparse_point)
    with pytest.raises(ValueError, match="linked path"):
        _reset(store)
    assert not store.history()
    assert not store._object_path(sha256(b"do not read").hexdigest()).exists()
