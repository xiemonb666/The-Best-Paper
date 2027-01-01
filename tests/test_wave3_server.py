"""Offline readiness, non-destructive project resumes and compiler diagnostics."""

from hashlib import sha256
from pathlib import Path
from subprocess import CompletedProcess

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from paperstudio.manuscript.binding import bind_tree
from paperstudio.patch import export
from paperstudio.server import app as server
from paperstudio.service import PaperStudioService


def test_health_checks_referenced_entry_not_just_index_or_other_assets(tmp_path, monkeypatch):
    static = tmp_path / "static"
    assets = static / "assets"
    assets.mkdir(parents=True)
    (assets / "stale.js").write_bytes(b"void 0")
    (static / "index.html").write_text(
        '<script type="module" crossorigin src="/assets/index-42.js?v=2#module"></script>', encoding="utf-8"
    )
    monkeypatch.setattr(server, "STATIC_DIR", static)
    with TestClient(server.create_app(workspace_root=tmp_path / "work")) as client:
        assert client.get("/api/health").json()["environment"]["offline_frontend_ready"] is False
        assert "Frontend bundle" in client.get("/").json()["note"]
    entry = assets / "index-42.js"
    entry.write_bytes(b"export default 42")
    with TestClient(server.create_app(workspace_root=tmp_path / "work")) as client:
        assert client.get("/api/health").json()["environment"]["offline_frontend_ready"] is True
        assert client.get("/assets/index-42.js?v=2").content == entry.read_bytes()
        entry.unlink()
        assert client.get("/api/health").json()["environment"]["offline_frontend_ready"] is False


@pytest.mark.parametrize(("markup", "ready"), [
    ("<SCRIPT src='./assets/main.js' TYPE='module'></SCRIPT>", True),
    ("<script defer src=assets/main.js></script>", True),
    ('<!-- <script src="assets/main.js"></script> -->', False),
    ('<script>console.log("assets/main.js")</script>', False),
    ('<script src="assets/main.js"></script><script src="assets/absent.js"></script>', False),
    ('<script src="https://cdn.invalid/assets/main.js"></script>', False),
    ('<script src="../outside.js"></script>', False),
    ('<script src="/%2e%2e/outside.js"></script>', False),
    ('<script src="assets/directory.js"></script>', False),
])
def test_frontend_requires_real_local_scripts(tmp_path, monkeypatch, markup, ready):
    static = tmp_path / "static"
    (static / "assets/directory.js").mkdir(parents=True)
    (static / "assets/main.js").write_bytes(b"void 0")
    (tmp_path / "outside.js").write_bytes(b"void 0")
    monkeypatch.setattr(server, "STATIC_DIR", static)
    assert not server._offline_frontend_ready()
    (static / "index.html").write_text(markup, encoding="utf-8")
    assert server._offline_frontend_ready() is ready


@pytest.fixture
def studio(tmp_path):
    service = PaperStudioService()
    with TestClient(server.create_app(service, workspace_root=tmp_path / "work")) as client:
        yield service, client


def _open(client, path, **kwargs):
    response = client.post("/api/projects/open", json={"path": str(path), **kwargs})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("explicit_directory", [True, False])
def test_open_warns_only_for_different_bytes_and_never_replaces_saved_work(tmp_path, studio, explicit_directory):
    service, client = studio
    source = tmp_path / "paper.md"
    original = b"Stored draft.\r\n"
    incoming = b"Different draft.\n"
    source.write_bytes(original)
    opened = _open(client, source)
    project = opened["project"]
    assert opened["resumed_existing_project"] is False
    assert "warning" not in opened
    before = service.get_state(project["id"])
    same = _open(client, source)
    assert same["resumed_existing_project"] is True and "warning" not in same

    kwargs = {}
    if explicit_directory:
        source = tmp_path / "another" / source.name
        source.parent.mkdir()
        kwargs["project_dir"] = project["project_dir"]
    source.write_bytes(incoming)
    result = _open(client, source, **kwargs)
    assert result["project"] == project and result["resumed_existing_project"] is True
    assert result["existing_source_sha256"] == sha256(original).hexdigest()
    assert result["incoming_source_sha256"] == sha256(incoming).hexdigest()
    assert "not imported" in result["warning"] and result["warning"] in result["warnings"]
    assert source.read_bytes() == incoming
    assert service.get_state(project["id"]) == before
    resumed = _open(client, project["project_dir"])
    assert resumed["resumed_existing_project"] is True and "warning" not in resumed
    assert resumed["warnings"] == before.warnings
    other = tmp_path / "different.md"
    other.write_bytes(original)
    conflict = client.post("/api/projects/open", json={"path": str(other), "project_dir": project["project_dir"]})
    assert conflict.status_code == 400 and "different entrypoint" in conflict.json()["detail"]


def test_resuming_a_synced_revision_compares_current_saved_bytes(tmp_path, studio):
    service, client = studio
    path = tmp_path / "main.tex"
    original = b"\\documentclass{article}\n\\begin{document}Original.\\end{document}"
    synced = original.replace(b"Original", b"Revised")
    path.write_bytes(original)
    pid = _open(client, path)["project"]["id"]
    response = client.post(f"/api/projects/{pid}/sync-source", files={"file": ("main.tex", synced)})
    assert response.status_code == 200, response.text
    before = service.get_state(pid)
    resumed = _open(client, path)
    assert resumed["existing_source_sha256"] == sha256(synced).hexdigest()
    assert resumed["incoming_source_sha256"] == sha256(original).hexdigest()
    assert service.get_state(pid) == before


def test_resuming_directory_detects_changed_chapter_with_unchanged_main(tmp_path, studio):
    _, client = studio
    folder = tmp_path / "draft"
    folder.mkdir()
    main = b"\\documentclass{article}\n\\begin{document}\\input{chapter}\\end{document}"
    (folder / "main.tex").write_bytes(main)
    chapter = folder / "chapter.tex"
    chapter.write_bytes(b"First.")
    _open(client, folder)
    (folder / "unrelated.tex").write_bytes(b"An unrelated paper.")
    assert "warning" not in _open(client, folder)
    chapter.write_bytes(b"Second.")
    result = _open(client, folder)
    for key, text in [("existing_source_sha256", b"First."), ("incoming_source_sha256", b"Second.")]:
        assert result[key] == bind_tree({"main.tex": main, "chapter.tex": text})["manuscript_sha256"]


def test_pdf_resume_uses_original_pdf_bytes_not_reconstruction_or_comparison(tmp_path, studio):
    _, client = studio
    primary = tmp_path / "paper.pdf"
    other = tmp_path / "other.pdf"
    for path, width in [(primary, 120), (other, 240)]:
        writer = PdfWriter()
        writer.add_blank_page(width=width, height=100)
        writer.write(path)
    first = _open(client, primary, compare_path=str(other))
    old = sha256(primary.read_bytes()).hexdigest()
    assert "warning" not in _open(client, primary)
    primary.write_bytes(other.read_bytes())
    resumed = _open(client, primary)
    assert resumed["existing_source_sha256"] == old
    assert resumed["incoming_source_sha256"] == sha256(other.read_bytes()).hexdigest()
    assert resumed["warnings"] == [*first["warnings"], resumed["warning"]]


def _diagnostic(limit):
    return "No such file or directory: missing.sty\n".ljust(limit + 1, ".")


def test_compile_endpoint_keeps_the_first_character_at_the_log_cutoff(tmp_path, studio, monkeypatch):
    service, client = studio
    source = tmp_path / "paper.md"
    source.write_bytes(b"An observation.\n")
    pid = _open(client, source)["project"]["id"]
    log = "Compiler preamble\n" + _diagnostic(2000)
    monkeypatch.setattr(service, "compile_preview_pdf", lambda *a, **kw: (service.get_state(pid), "failed", log))
    result = client.post(f"/api/projects/{pid}/compile-pdf")
    assert result.status_code == 200
    assert result.json()["log"].startswith("No such file")


def test_compiler_preserves_diagnostic_line_start_and_bounds_long_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(export, "_executable", lambda name: "engine" if name == "tectonic" else None)
    (tmp_path / "main.tex").write_bytes(b"\\documentclass{article}")

    def fail(argv, **kwargs):
        # Force both the binary console capture and the per-engine log to be shortened.
        kwargs["stdout"].write(("文" * 9000 + "\n" + _diagnostic(8000)).encode())
        return CompletedProcess(argv, 1)

    monkeypatch.setattr(export.subprocess, "run", fail)
    status, tail = export._compile(tmp_path, Path("main.tex"))
    assert status == "failed" and tail.startswith("tectonic (failed)\nNo such file")
    assert export.compile_log_tail("No such file", 2000) == "No such file"
    assert export.compile_log_tail("x" * 5000 + "\nNo such file", 2000) == "No such file"
    long_line = export.compile_log_tail("No such file " + "x" * 5000, 2000)
    assert long_line.startswith("No such file") and len(long_line) <= 2000
