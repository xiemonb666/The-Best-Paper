import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from threading import Barrier

import pytest

from paperstudio.models import (
    Claim,
    Dependency,
    Project,
    ProjectState,
    Proposal,
    SourceFile,
)
from paperstudio.storage import ProjectStore, VersionConflict

DATA = "标题 🚀\r\n正文\n".encode() + b"\x00\xff"
DIGEST = sha256(DATA).hexdigest()


@pytest.fixture
def store(tmp_path: Path) -> ProjectStore:
    return ProjectStore(tmp_path / "论文 #1.paperproject")


def new_state(store: ProjectStore) -> ProjectState:
    return ProjectState(
        project=Project(
            project_dir=str(store.project_dir),
            name="论文",
            entrypoint="稿件.md",
            format="markdown",
        ),
        files=[SourceFile(path=path, sha256=DIGEST, size_bytes=len(DATA)) for path in ("稿件.md", "副本.md")],
    )


def create(store: ProjectStore) -> ProjectState:
    state = new_state(store)
    return store.create(state, {source.id: DATA for source in state.files})


def test_immutable_sources_deduplicate_and_verify(store: ProjectStore):
    with pytest.raises(FileNotFoundError):
        store.load()
    assert not store.project_dir.exists()
    state = new_state(store)
    with pytest.raises(ValueError, match="IDs"):
        store.create(state, {})
    with pytest.raises(ValueError, match="SHA-256"):
        store.create(state, {source.id: DATA[::-1] for source in state.files})
    state = create(store)
    assert store.load() == state
    assert store.read_object(DIGEST) == DATA
    obj = store.project_dir / "objects" / "sha256" / DIGEST
    assert list(obj.parent.iterdir()) == [obj]
    with pytest.raises(FileExistsError):
        create(store)
    with pytest.raises(ValueError, match="Invalid"):
        store.read_object("../../project.sqlite3")
    state.files.pop()
    with pytest.raises(ValueError, match="immutable"):
        store.save(state, expected_version=0, action="reset")
    assert len(store.load().files) == 2
    obj.write_bytes(b"corrupted externally")
    with pytest.raises(ValueError, match="SHA-256"):
        store.read_object(DIGEST)


def test_restart_branch_and_audit(store: ProjectStore):
    state = create(store)
    assert store.undo(expected_version=0) == state
    assert store.history() == []
    state.warnings = ["initial review"]
    state.claims = [Claim(id="c1", text="Observed an improvement on this dataset.")]
    state.proposals = [
        Proposal(id="p1", title="state the conditions", status="accept", claim_ids=["c1"]),
        Proposal(id="p2", title="define metric", status="reject"),
    ]
    state.dependencies = [
        Dependency(source_proposal_id="p1", target_proposal_id="p2", kind="requires_definition")
    ]
    original = state.model_copy(deep=True)
    state = store.save(state, action="regenerate", expected_version=0)
    assert state.can_undo and not state.can_redo
    state.warnings = []
    state.bib_keys = ["new"]
    state.proposals.clear()
    state.claims.clear()
    state.dependencies.clear()
    state = store.save(state, action="restore", expected_version=1)
    store = ProjectStore(store.project_dir)
    previous = store.undo(expected_version=2)
    assert previous.warnings == ["initial review"] and previous.bib_keys == []
    assert previous.claims == original.claims
    assert previous.proposals == original.proposals
    assert previous.dependencies == original.dependencies
    assert previous.can_undo and previous.can_redo
    store = ProjectStore(store.project_dir)
    assert store.load() == previous
    assert store.undo(expected_version=3).warnings == []
    assert not store.load().can_undo
    assert store.redo(expected_version=4).warnings == ["initial review"]
    restored = store.redo(expected_version=5)
    assert restored.bib_keys == ["new"]
    assert restored.proposals == restored.claims == restored.dependencies == []
    branch = store.undo(expected_version=6)
    branch.warnings.append("branch")
    branch.proposals[0].status = "custom"
    branch = store.save(branch, action="custom", proposal_id="p1", expected_version=7)
    assert not branch.can_redo
    assert ProjectStore(store.project_dir).redo(expected_version=8) == branch
    history = store.history()
    assert [event.version for event in history] == list(range(1, 9))
    assert [event.action for event in history] == [
        "regenerate",
        "restore",
        "undo",
        "undo",
        "redo",
        "redo",
        "undo",
        "custom",
    ]
    assert history[-1].proposal_id == "p1"
    assert history[1].after_revision_id == history[5].after_revision_id
    assert history[-1].after_revision_id != history[1].after_revision_id
    assert all(a.after_revision_id == b.before_revision_id for a, b in zip(history, history[1:]))
    with closing(sqlite3.connect(store.db_path)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT count(*) FROM revisions").fetchone()[0] == 4
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM decision_events")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE decision_events SET action = 'other'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("INSERT OR REPLACE INTO decision_events SELECT * FROM decision_events")


def test_undo_across_interpreter_restart(store: ProjectStore):
    state = create(store)
    state.warnings = ["after editing"]
    store.save(state, action="regenerate", expected_version=0)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; from paperstudio.storage import ProjectStore; "
            "ProjectStore(sys.argv[1]).undo(expected_version=1)",
            str(store.project_dir),
        ],
        check=True,
        timeout=30,
        cwd=Path(__file__).resolve().parents[1],
    )
    assert store.load().warnings == []
    assert store.redo(expected_version=2).warnings == ["after editing"]


def test_failed_event_rolls_back_revision_and_redo_branch(store: ProjectStore):
    state = create(store)
    state.warnings = ["original branch"]
    store.save(state, action="accept", expected_version=0)
    before = store.undo(expected_version=1)
    history = store.history()
    with closing(sqlite3.connect(store.db_path)) as db:
        db.execute(
            """CREATE TRIGGER fail_event BEFORE INSERT ON decision_events
               WHEN NEW.action = 'reject' BEGIN SELECT RAISE(ABORT, 'test failure'); END"""
        )
    with pytest.raises(sqlite3.IntegrityError, match="test failure"):
        store.save(before, action="reject", expected_version=2)
    assert store.load() == before
    assert store.history() == history
    assert store.redo(expected_version=2).warnings == ["original branch"]


def test_only_one_competing_edit_commits(store: ProjectStore):
    initial = create(store)
    barrier = Barrier(2)

    def edit(action: str):
        client = ProjectStore(store.project_dir)
        state = client.load()
        state.warnings = [action]
        barrier.wait(timeout=10)
        try:
            return client.save(state, action=action, expected_version=0)
        except VersionConflict as conflict:
            assert (conflict.expected, conflict.actual) == (0, 1)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ["accept", "reject"]))
    assert results.count(None) == 1
    assert store.load() in results
    assert [event.action for event in store.history()] == store.load().warnings
    with pytest.raises(VersionConflict):
        store.save(initial, action="reset", expected_version=1)
    with pytest.raises(VersionConflict):
        store.undo(expected_version=0)
    with pytest.raises(VersionConflict):
        store.redo(expected_version=0)
    assert store.load().project.version == 1

@pytest.mark.parametrize(("version", "affected"), [
    ((3, 51, 0), True), ((3, 51, 2), True), ((3, 51, 3), False),
    ((3, 44, 6), False), ((3, 50, 7), False), ((3, 52, 0), False),
])
def test_checkpoint_policy_for_short_lived_connections(store, monkeypatch, version, affected):
    from paperstudio.providers import ProviderGateway

    monkeypatch.setattr(sqlite3, "sqlite_version_info", version)
    saved = create(store)
    gateway = ProviderGateway(store.project_dir)
    with store._transaction() as db, gateway._db() as ledger:
        for connection in (db, ledger):
            assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            checkpoint = connection.execute("PRAGMA wal_autocheckpoint").fetchone()[0]
            assert (checkpoint == 0) == affected
    assert store.load().project.id == saved.project.id

