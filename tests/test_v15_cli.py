"""CLI regressions use only locally generated manuscripts and isolated stores."""

import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import pytest
from typer.testing import CliRunner

import paperstudio.cli as cli
from paperstudio.models import PatchOp, Proposal
from paperstudio.release.package import verify_export_tree
from paperstudio.service import PaperStudioService


def invoke(*args, code=0):
    result = CliRunner().invoke(cli.app, [str(x) for x in args], color=False)
    assert result.exit_code == code, (result.output, result.exception)
    if code:
        assert isinstance(result.exception, SystemExit), result.exception
    return result.output


@pytest.fixture
def manuscript(tmp_path):
    source = tmp_path / "main.tex"
    source.write_bytes(b"\\documentclass{article}\n\\begin{document}\n\\input{body}\n\\end{document}\n")
    (tmp_path / "body.tex").write_bytes(
        b"In order to compare the methods, we fix the premise.\n\n"
        b"In order to measure the effect, we record the difference.\n"
    )
    directory = source.with_suffix(".paperproject")
    service = PaperStudioService()
    project = service.open_project(source, directory)
    return service, project.id, directory


def test_studio_rechecks_bytes_before_reusing_a_sibling_project(manuscript, tmp_path, monkeypatch):
    service, pid, directory = manuscript
    source = tmp_path / "main.tex"
    body = tmp_path / "body.tex"
    initial = body.read_bytes()
    launches = []
    monkeypatch.setattr(cli.uvicorn, "run", lambda *args, **kwargs: launches.append(True))
    monkeypatch.setattr("paperstudio.patch.export.detect_tex_compilers", lambda: {})
    invoke("studio", source, "--no-browser")
    body.write_bytes(initial.replace(b"premise", b"example"))
    assert "paperstudio sync" in invoke("studio", source, "--no-browser", code=1)
    body.write_bytes(initial)
    source.write_bytes(source.read_bytes().replace(b"article", b"minimal"))
    assert "NEW_DIR" in invoke("studio", source, "--no-browser", code=1)
    invoke("studio", directory, "--no-browser")
    assert len(launches) == 2
    assert any("premise" in n.text for n in service.get_state(pid).nodes)


@pytest.mark.parametrize("kind", ["review", "diagnosis"])
@pytest.mark.parametrize("mode", ["anonymous", "private_audit"])
def test_bundle_forwards_privacy_choice(manuscript, tmp_path, kind, mode):
    service, pid, directory = manuscript
    target = tmp_path / "bundle.zip"
    args = ["bundle", directory, target, "--kind", kind, "--lang", "en", "--mode", "accepted"]
    invoke(*args, "--export-mode", "unknown", code=2)
    assert not target.exists()
    invoke(*args, *([] if mode == "anonymous" else ["--export-mode", mode]))
    with ZipFile(target) as archive:
        manifest = json.loads(archive.read("EXPORT_MANIFEST.json"))
        assert manifest["export_mode"] == mode
        assert {name: sha256(archive.read(name)).hexdigest() for name in archive.namelist()
                if not name.endswith("/") and name != "EXPORT_MANIFEST.json"} == manifest["files"]
        payload = json.loads(archive.read("review_data.json" if kind == "review" else "01_APPROVAL_PLAN.json"))
        assert payload["export_mode"] == mode
        assert payload["analysis_binding"] == service.get_state(pid).analysis_binding
        if kind == "review":
            assert payload["bundle_mode"] == "accepted"
        if mode == "anonymous":
            assert str(directory) not in json.dumps(payload).replace("\\\\", "\\")


@pytest.mark.parametrize("mode", ["anonymous", "private_audit"])
def test_export_does_not_append_or_overwrite_checked_files(manuscript, tmp_path, mode):
    _, _, directory = manuscript
    target = tmp_path / "release"
    report = target / "paperstudio_report.html"
    invoke("export", directory, target, "--export-mode", "public", code=2)
    assert not target.exists()
    flags = [] if mode == "anonymous" else ["--export-mode", mode]
    payload = json.loads(invoke("export", directory, target, *flags, "--json"))
    assert payload["export_mode"] == mode
    manifest = verify_export_tree(target)
    assert manifest["export_mode"] == mode
    if mode == "anonymous":
        assert not payload.get("html_report") and not report.exists()
        assert report.name not in manifest["files"]
    else:
        assert Path(payload["html_report"]) == report
        assert manifest["files"][report.name] == sha256(report.read_bytes()).hexdigest()
    report.write_bytes(b"untracked report")
    with pytest.raises(ValueError, match="mismatch"):
        verify_export_tree(target)


def test_v11_audit_ignores_unbound_pdf_even_at_the_expected_path(manuscript):
    _, _, directory = manuscript
    cached = directory / "artifacts" / "pdf" / "revised.pdf"
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(b"stale placeholder")
    snapshot = json.loads(invoke("v11-audit", directory, "--json"))
    assert snapshot["page_budget"] is None and snapshot["pdf_origin"] == "unavailable"
    assert snapshot["candidate_hash"] and snapshot["project_revision_id"]
    assert "accepted PDF" in invoke("v11-audit", directory, "--pdf", cached, code=1)


def test_cli_group_version_fence_and_rollback(manuscript):
    service, pid, directory = manuscript
    nodes = [n for n in service.get_state(pid).nodes if n.text.startswith("In order to ")]
    assert len(nodes) == 2
    before = service.add_proposals(pid, [
        Proposal(id=f"P{i}", suggested_ops=[
            PatchOp(op="replace", anchor=node.anchor, new_text=node.text.replace("In order to ", "To ")),
        ]) for i, node in enumerate(nodes)
    ])
    version = before.project.version
    args = ["accept-group", directory]
    invoke(*args, "--ids", "P0,,P1", code=2)
    invoke(*args, "P0", "P0", code=2)
    invoke(*args, "P0", "unknown", "--expected-version", version, "--json", code=1)
    assert service.get_state(pid).project.version == version
    changed = json.loads(invoke(*args, "P0", "P1", "--expected-version", version, "--json"))
    assert changed["version"] == version + 1
    assert [p.status for p in service.get_state(pid).proposals] == ["accept", "accept"]
    conflict = invoke("rollback", directory, "--expected-version", version, "--json", code=1)
    assert "conflict" in json.loads(conflict)["error"].lower()
    rolled = json.loads(invoke("rollback", directory, "--expected-version", version + 1, "--json"))
    current = service.get_state(pid)
    assert rolled["version"] == current.project.version == version + 2
    assert rolled["analysis_binding"] == current.analysis_binding
    assert rolled["invalidation"] == current.invalidation
    assert not any(p.status == "accept" for p in current.proposals)


def test_cli_metrics_modes_bind_to_the_service_snapshot(manuscript):
    service, pid, directory = manuscript
    invoke("metrics", directory, "--mode", "combined", code=2)
    for mode in ("preview", "accepted"):
        data = json.loads(invoke("metrics", directory, "--mode", mode, "--json"))
        assert data["mode"] == mode
        expected = service.project_metrics(pid, mode=mode)
        for side in ("original", "revised"):
            assert data[side]["analysis_binding"] == expected[side]["analysis_binding"]
            assert data[side]["regions"] == expected[side]["regions"]


def test_doctor_probes_real_feature_availability(monkeypatch):
    payload = json.loads(invoke("doctor", "--json"))
    assert payload["v13_knowledge_tables"]["ready"]
    audit = payload["v14_corpus_reaudit"]
    assert audit["ready"] and len(audit["reaudit_sha256"]) == 64
    assert audit["unique_sha256_count"] == sum(audit["cohort_counts"].values())
    checks = payload["v15_revision_and_export"]["checks"]
    assert checks["tex_prose_excludes_math"] and checks["snapshot_reader"]
    monkeypatch.setattr("paperstudio.ingest.tex_metrics.count_tex_prose_words", lambda text: 99)
    assert not cli._recent_health()["v15_revision_and_export"]["ready"]


def test_v12_reports_optional_dependencies_without_traceback(tmp_path, monkeypatch):
    from paperstudio.ingest.optional_pdf import OptionalPDFError, PDF_INSTALL_HINT

    def unavailable():
        raise OptionalPDFError(PDF_INSTALL_HINT)

    pdf = tmp_path / "fake.pdf"
    pdf.write_bytes(b"%PDF-")
    monkeypatch.setattr("paperstudio.ingest.optional_pdf.require_pymupdf", unavailable)
    output = invoke("v12-forensics", pdf, code=1)
    assert "paperstudio[pdf]" in output and "Traceback" not in output

    def other_missing_import():
        raise ImportError("synthetic missing extension")

    monkeypatch.setattr("paperstudio.ingest.optional_pdf.require_pymupdf", other_missing_import)
    assert "synthetic missing extension" in invoke("v12-forensics", pdf, code=1)


def test_decoy_manifest_is_portable(manuscript, tmp_path):
    _, _, directory = manuscript
    destination = tmp_path / "portable"
    assert "26" in invoke("v10-decoys", "--help")
    manifest = json.loads(invoke("v10-decoys", directory, "--out", destination, "--json"))
    assert manifest == json.loads((destination / "manifest.json").read_bytes())
    assert manifest["out_dir"] == "." and manifest["count"] == len(manifest["decoys"]) >= 26
    assert all((destination / item["file"]).is_file() for item in manifest["decoys"])
    assert str(tmp_path) not in str(manifest) and tmp_path.as_posix() not in str(manifest)


def test_studio_with_detected_compiler_runs_preview_before_serving(manuscript, monkeypatch):
    _, pid, directory = manuscript
    calls = []
    monkeypatch.setattr("paperstudio.patch.export.detect_tex_compilers", lambda: {"pdflatex": "example"})
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: calls.append("serve"))

    def compile_preview(self, project_id, *, mode):
        calls.append((project_id, mode))
        return self.get_state(project_id), "compiled", ""

    monkeypatch.setattr(PaperStudioService, "compile_preview_pdf", compile_preview)
    invoke("studio", directory, "--no-browser")
    assert calls == [(pid, "preview"), "serve"]


def test_v11_audit_retains_accepted_multifile_sources(manuscript, tmp_path, monkeypatch):
    import paperstudio.venue as venue

    service, pid, directory = manuscript
    node = next(n for n in service.get_state(pid).nodes if n.text.startswith("In order to compare"))
    revised = node.text.replace("In order to ", "To ")
    service.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text=revised),
    ])])
    audit = venue.audit_pdf_typography
    seen = []

    def capture(**kwargs):
        seen.append(kwargs["source_texts"])
        return audit(**kwargs)

    monkeypatch.setattr(venue, "audit_pdf_typography", capture)
    invoke("v11-audit", directory, "--no-save-snapshot")
    assert seen == [{
        "main.tex": (tmp_path / "main.tex").read_text(encoding="utf-8"),
        "body.tex": (tmp_path / "body.tex").read_text(encoding="utf-8").replace(node.text, revised),
    }]


def test_companion_discovery_uses_only_the_actual_entrypoint(tmp_path):
    root = tmp_path / "source"
    (root / "figures").mkdir(parents=True)
    entry = root / "main.tex"
    entry.write_bytes(b"\\documentclass{article}\n\\begin{document}\nText.\n\\end{document}\n")
    for path in (tmp_path / "main.pdf", root / "figures" / "main.pdf", root / "different.pdf"):
        path.write_bytes(b"unrelated")
    assert cli._discover_companion(root) is None
    assert cli._discover_companion(entry) is None
    actual = root / "main.pdf"
    actual.write_bytes(b"candidate")
    assert cli._discover_companion(root) == actual
    assert cli._discover_companion(entry) == actual
    entry.write_bytes(b"\\documentclass{article}\n\\begin{document}\n\\includegraphics{main.pdf}\n\\end{document}\n")
    assert cli._discover_companion(entry) is None


def test_analyze_and_sync_never_relabel_previous_measurements(manuscript, tmp_path, monkeypatch):
    service, pid, directory = manuscript
    initial = service.get_state(pid)
    report = json.loads(invoke("analyze", directory, "--provider", "offline", "--json"))
    assert report["analysis_binding"] == initial.analysis_binding
    assert report["analysis_binding"]["manuscript_sha256"]

    def raced(self, svc, project_id, config, on_progress):
        svc.sync_external_source(project_id, {"body.tex": b"A newly measured effect.\n"})
        return None  # Must reject changed inputs before serializing the old outcome.

    monkeypatch.setattr(cli.PaperAnalysisPipeline, "run", raced)
    assert "inputs changed" in invoke("diagnose", directory, "--json", code=1)
    changed = service.get_state(pid)
    assert changed.analysis_binding != initial.analysis_binding
    synced = json.loads(invoke(
        "sync", directory, tmp_path / "body.tex", "--expected-version", changed.project.version, "--json",
    ))
    assert synced["analysis_binding"] == initial.analysis_binding
    assert synced["project_revision_id"] != initial.project_revision_id


def test_companion_replaced_in_place_is_reassessed(tmp_path, monkeypatch):
    from pypdf import PdfWriter

    source = tmp_path / "proof.md"
    source.write_bytes(b"# A local example\n\nA modest observation.\n")
    companion = source.with_suffix(".pdf")

    def replace_blank(width):
        writer = PdfWriter()
        writer.add_blank_page(width=width, height=180)
        with companion.open("wb") as handle:
            writer.write(handle)
        return sha256(companion.read_bytes()).hexdigest()

    first = replace_blank(123)
    opened = json.loads(invoke("open", source, "--json"))
    assert opened["companion_assessment"]["pdf_sha256"] == first
    assert not opened["companion_assessment"]["causal_attribution"]
    other = replace_blank(456)
    monkeypatch.setattr("paperstudio.patch.export.detect_tex_compilers", lambda: {})
    monkeypatch.setattr(cli.uvicorn, "run", lambda *a, **k: None)
    invoke("studio", source, "--no-browser")
    service = PaperStudioService()
    pid = service.load_project(source.with_suffix(".paperproject")).id
    assert service.get_state(pid).companion_pdf_sha256 == other != first


@pytest.mark.parametrize("mode,stale,expected", [
    ("preview", False, "unavailable"),
    ("accepted", True, "unavailable"),
    ("accepted", False, "accepted"),
])
def test_v11_uses_only_a_current_accepted_pdf(manuscript, tmp_path, monkeypatch, mode, stale, expected):
    from pypdf import PdfWriter

    service, pid, directory = manuscript
    writer = PdfWriter()
    writer.add_blank_page(width=520, height=820)
    pdf = tmp_path / "synthetic.pdf"
    with pdf.open("wb") as stream:
        writer.write(stream)
    raw = pdf.read_bytes()
    digest = sha256(raw).hexdigest()
    service._store(pid)._put_object(digest, raw)
    original = PaperStudioService.review_snapshot

    def snapshot(self, project_id, **kwargs):
        state, view, revision = original(self, project_id, **kwargs)
        state.revised_pdf_sha256 = digest
        state.rendered_compile_mode = mode
        state.revised_pdf_stale = stale
        return state, view, revision

    monkeypatch.setattr(PaperStudioService, "review_snapshot", snapshot)
    if expected == "accepted":
        from paperstudio.ingest.optional_pdf import OptionalPDFError, require_pymupdf

        try:
            require_pymupdf()
        except OptionalPDFError:
            assert "paperstudio[pdf]" in invoke("v11-audit", directory, code=1)
            return
    result = json.loads(invoke("v11-audit", directory, "--json", "--no-save-snapshot"))
    assert result["pdf_origin"] == expected
    assert result["pdf_sha256"] == (digest if expected == "accepted" else None)


@pytest.fixture
def venue_client(manuscript, tmp_path):
    from fastapi.testclient import TestClient
    from paperstudio.server.app import create_app

    service, pid, directory = manuscript
    with TestClient(create_app(service=service, workspace_root=tmp_path / "workspace")) as client:
        yield client, f"/api/projects/{pid}", directory / "artifacts" / "v11" / "v11_snapshot.json"


def test_v11_api_matches_cli_and_validates_persistence(venue_client, manuscript):
    client, base, path = venue_client
    service, pid, directory = manuscript
    automatic = client.post(base + "/v11-audit")
    assert automatic.status_code == 200, automatic.text
    data = automatic.json()
    assert data["settings"] == {"venue": "ICML", "year": 2026, "phase": "initial", "track": "theory"}
    assert data["analysis_binding"] == service.get_state(pid).analysis_binding
    assert data["project_revision_id"] and data["candidate_hash"]
    assert data == json.loads(path.read_bytes())
    assert client.get(base + "/state").json()["v11_snapshot"] == data
    assert json.loads(invoke("v11-audit", directory, "--json", "--no-save-snapshot")) == data
    override = client.post(base + "/v11-audit", json={
        "venue": "NeurIPS", "year": 2025, "phase": "rebuttal", "track": "generative_vision", "save_snapshot": False,
    })
    assert override.status_code == 200, override.text
    assert override.json()["settings"]["track"] == "generative_vision"
    assert override.json()["candidate_hash"] == data["candidate_hash"]
    assert json.loads(path.read_bytes()) == data


def test_v11_api_disallows_external_files_and_invalid_options(venue_client):
    client, base, path = venue_client
    for request in ({"pdf_path": "outside.pdf"}, {"pdf": "outside.pdf"}, {"phase": "made_up"},
                    {"venue": "  "}, {"year": -1}, {"save_snapshot": "invalid"}):
        assert client.post(base + "/v11-audit", json=request).status_code == 422
    assert client.post("/api/projects/not-a-project/v11-audit", json={}).status_code == 404
    assert not path.exists()


def test_v11_api_refuses_stale_corrupt_and_modified_snapshots(venue_client, manuscript):
    from paperstudio.manuscript.venue_audit import _snapshot_digest

    client, base, path = venue_client
    service, pid, _ = manuscript
    original = client.post(base + "/v11-audit", json={}).json()
    path.write_bytes(b"partial json")
    assert client.get(base + "/state").json()["v11_snapshot"] is None
    path.write_text(json.dumps({**original, "compliance": {"status": "PASS"}}), encoding="utf-8")
    assert client.get(base + "/state").json()["v11_snapshot"] is None
    for spoof in ({"project_revision_id": "other"}, {"analysis_binding": {}}, {"candidate_hash": "0" * 64}):
        modified = {**original, **spoof}
        modified["snapshot_sha256"] = _snapshot_digest(modified)
        path.write_text(json.dumps(modified), encoding="utf-8")
        assert client.get(base + "/state").json()["v11_snapshot"] is None
    path.write_text(json.dumps(original), encoding="utf-8")
    node = next(n for n in service.get_state(pid).nodes if n.text.startswith("In order to compare"))
    service.add_proposals(pid, [Proposal(id="new", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text=node.text.replace("In order to ", "To ")),
    ])])
    assert client.get(base + "/state").json()["v11_snapshot"] is None
    new = client.post(base + "/v11-audit").json()
    assert new["candidate_hash"] != original["candidate_hash"]
    assert client.get(base + "/state").json()["v11_snapshot"] == new


def test_v11_api_never_publishes_an_outdated_inflight_audit(venue_client, manuscript, monkeypatch):
    import paperstudio.venue as venue

    client, base, path = venue_client
    service, pid, _ = manuscript
    audit = venue.audit_pdf_typography

    def update_source(**kwargs):
        service.sync_external_source(pid, {"body.tex": b"Another premise applies.\n"})
        return audit(**kwargs)

    monkeypatch.setattr(venue, "audit_pdf_typography", update_source)
    response = client.post(base + "/v11-audit")
    assert response.status_code == 409, response.text
    assert not path.exists()
