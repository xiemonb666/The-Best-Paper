"""Provider state reads must never run the writer bootstrap or mutate artifacts."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from paperstudio.models import ModelRun, Project, ProjectState, ProviderConsent
from paperstudio.providers import ProviderGateway
from paperstudio.storage import ProjectStore


def _rows():
    consent = ProviderConsent(provider="synthetic", tier="LOCAL_OFFLINE", model="test", granted=True)
    run = ModelRun(provider=consent.provider, tier=consent.tier, model=consent.model,
                   task="review", input_sha256="a" * 64, prompt_version="1", consent=consent.id)
    return consent, run


def _insert(db, consent, run):
    db.execute("INSERT INTO consent(scope, data) VALUES (?, ?)", ("x", consent.model_dump_json()))
    db.execute("INSERT INTO runs VALUES(?, ?, 0, 0, 0)", (run.id, run.model_dump_json()))


def _files(folder):
    return {p.name: (p.stat().st_mtime_ns, p.read_bytes()) for p in folder.iterdir() if p.is_file()}


def test_read_only_no_ledger_or_parent_creation(tmp_path):
    missing = tmp_path / "no such project"
    assert ProviderGateway.read_ledger(missing) == ([], [])
    assert not missing.exists()


@pytest.mark.parametrize("legacy", [False, True])
def test_read_only_ledger_no_bootstrap_or_artifacts(tmp_path, legacy, monkeypatch):
    root = tmp_path / "paper #2"
    root.mkdir()
    path = root / "provider.sqlite3"
    if not legacy:
        ProviderGateway(root)
    consent, run = _rows()
    with closing(sqlite3.connect(path)) as db, db:
        if legacy:
            db.executescript("""
                CREATE TABLE consent(seq INTEGER PRIMARY KEY, scope TEXT, data TEXT);
                CREATE TABLE runs(id TEXT PRIMARY KEY, data TEXT, requests INTEGER, tokens INTEGER, cost REAL);
            """)
        _insert(db, consent, run)
    before = _files(root)
    statements = []
    connect = sqlite3.connect

    def readonly(address, **kwargs):
        assert "mode=ro" in address and kwargs.get("uri")
        db = connect(address, **kwargs)
        db.set_trace_callback(statements.append)
        return db

    monkeypatch.setattr(sqlite3, "connect", readonly)
    assert ProviderGateway.read_ledger(root) == ([consent], [run])
    assert _files(root) == before
    assert statements and all(sql.startswith(("PRAGMA query_only", "BEGIN", "SELECT")) for sql in statements)
    assert not any("IMMEDIATE" in sql or "CHECKPOINT" in sql for sql in statements)


def test_reader_sees_committed_wal_rows_but_not_uncommitted_changes(tmp_path):
    gateway = ProviderGateway(tmp_path)
    consent, run = _rows()
    with closing(sqlite3.connect(gateway.path, isolation_level=None)) as writer:
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute("BEGIN IMMEDIATE")
        _insert(writer, consent, run)
        writer.commit()
        writer.execute("BEGIN IMMEDIATE")
        _insert(writer, *_rows())
        assert Path(f"{gateway.path}-wal").stat().st_size > 0
        before = gateway.path.read_bytes()
        assert ProviderGateway.read_ledger(tmp_path) == ([consent], [run])
        assert gateway.consents() == [consent] and gateway.runs() == [run]
        assert writer.in_transaction and gateway.path.read_bytes() == before
        writer.commit()
    consents, runs = ProviderGateway.read_ledger(tmp_path)
    assert len(consents) == len(runs) == 2


def test_both_lists_read_at_one_commit(tmp_path, monkeypatch):
    gateway = ProviderGateway(tmp_path)
    consent, run = _rows()
    original = ProviderGateway._consents
    with closing(sqlite3.connect(gateway.path, isolation_level=None)) as writer:
        writer.execute("BEGIN IMMEDIATE")
        _insert(writer, consent, run)
        writer.commit()
        writer.execute("BEGIN IMMEDIATE")
        _insert(writer, *_rows())

        def read_then_commit(db):
            result = original(db)
            writer.commit()
            return result

        monkeypatch.setattr(ProviderGateway, "_consents", staticmethod(read_then_commit))
        assert ProviderGateway.read_ledger(tmp_path) == ([consent], [run])
    assert len(gateway.runs()) == 2


def test_idle_reader_retries_when_writer_appears(tmp_path, monkeypatch):
    gateway = ProviderGateway(tmp_path)
    consent, run = _rows()
    original = ProviderGateway._consents
    with closing(sqlite3.connect(gateway.path, isolation_level=None)) as writer:
        def read_then_write(db):
            result = original(db)
            if not result:
                writer.execute("BEGIN IMMEDIATE")
                _insert(writer, consent, run)
                writer.commit()
            return result

        monkeypatch.setattr(ProviderGateway, "_consents", staticmethod(read_then_write))
        assert ProviderGateway.read_ledger(tmp_path) == ([consent], [run])


def test_project_load_has_no_idle_filesystem_effects_and_reads_live_wal(tmp_path):
    store = ProjectStore(tmp_path)
    initial = store.create(ProjectState(project=Project(
        name="Review", project_dir=str(tmp_path), entrypoint="paper.md", format="markdown",
    )), {})
    before = _files(tmp_path)
    assert store.load() == initial and _files(tmp_path) == before
    with closing(sqlite3.connect(store.db_path, isolation_level=None)) as writer:
        writer.execute("PRAGMA wal_autocheckpoint = 0")
        writer.execute("UPDATE project SET version = 9")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE project SET version = 10")
        assert store.load().project.version == 9
        writer.rollback()


def test_state_api_reads_without_bootstrapping_ledger_or_waiting_for_writer(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from paperstudio.server.app import create_app
    from paperstudio.service import PaperStudioService

    source = tmp_path / "sample.md"
    source.write_bytes(b"# Example\n\nA synthetic paragraph.\n")
    service = PaperStudioService()
    project = service.open_project(source)
    root = Path(project.project_dir)
    gateway = ProviderGateway(root)
    consent, run = _rows()
    with closing(sqlite3.connect(gateway.path)) as db, db:
        _insert(db, consent, run)

    def no_init(*args, **kwargs):
        pytest.fail("state read attempted to initialize a provider ledger")

    monkeypatch.setattr(ProviderGateway, "__init__", no_init)
    app = create_app(service=service, workspace_root=tmp_path / "registry")
    with TestClient(app) as client:
        before = _files(root)
        response = client.get(f"/api/projects/{project.id}/state")
        assert response.status_code == 200, response.text
        assert _files(root) == before
        with closing(sqlite3.connect(gateway.path, isolation_level=None)) as writer:
            writer.execute("BEGIN IMMEDIATE")
            _insert(writer, *_rows())
            response = client.get(f"/api/projects/{project.id}/state")
            assert response.status_code == 200, response.text
            state = response.json()["state"]
            assert [entry["id"] for entry in state["consents"]] == [consent.id]
            assert [entry["id"] for entry in state["model_runs"]] == [run.id]
            assert writer.in_transaction
