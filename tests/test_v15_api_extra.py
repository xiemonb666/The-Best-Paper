"""API regressions for source identity, read-only reviews and persisted evidence."""

from __future__ import annotations

import json
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from typer.testing import CliRunner

from paperstudio.cli import app as cli_app
from paperstudio.editorial.pipeline import AnalysisOutcome
from paperstudio.manuscript.binding import bind_state
from paperstudio.models import PatchOp, Proposal
from paperstudio.research.expression_track import load_persisted_evidence_freezes
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService


def _tex(body="We estimate the average depth of the sample."):
    return ("\\documentclass{article}\n\\begin{document}\n\\section{Introduction}\n"
            + body + "\n\\end{document}\n").encode()


def _pdf(width=120):
    buf = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=width, height=100)
    writer.write(buf)
    return buf.getvalue()


@pytest.fixture
def service():
    return PaperStudioService()


@pytest.fixture
def client(tmp_path, service):
    with TestClient(create_app(service, workspace_root=tmp_path / "work")) as http:
        yield http


def _open(client, source, **extra):
    res = client.post("/api/projects/open", json={"path": str(source), **extra})
    assert res.status_code == 200, res.text
    return res.json()["project"]


@pytest.fixture
def paper(tmp_path, client):
    src = tmp_path / "main.tex"
    src.write_bytes(_tex())
    project = _open(client, src)
    return f"/api/projects/{project['id']}", Path(project["project_dir"])


def test_offline_analysis_round_trip_rejects_wrong_tree_or_revision(client, paper, service):
    base, directory = paper
    pid = base.rsplit("/", 1)[1]
    response = client.post(base + "/analyze", json={"provider": "offline", "model": "offline"})
    assert response.status_code == 200, response.text
    state = service.get_state(pid)
    latest = directory / "artifacts/analysis/latest.json"
    result = json.loads(latest.read_bytes())
    assert result == response.json()
    assert result["project_id"] == pid
    assert result["project_revision_id"] == state.project_revision_id
    assert result["analysis_binding"] == bind_state(state)
    accepted = client.get(base + "/state").json()["analysis"]
    assert accepted["narrative"] == result["narrative"]
    assert accepted["analysis_binding"] == result["analysis_binding"]
    assert accepted["project_id"] == pid
    assert accepted["project_revision_id"] == state.project_revision_id
    for key, value in (
        ("analysis_binding", {**result["analysis_binding"], "manuscript_sha256": "0" * 64}),
        ("project_revision_id", "previous-revision"),
        ("project_id", "another-project"),
        ("project_revision_id", None),
        ("project_id", None),
    ):
        changed = result.copy()
        if value is None:
            del changed[key]
        else:
            changed[key] = value
        latest.write_text(json.dumps(changed), encoding="utf-8")
        invalid_bytes = latest.read_bytes()
        assert client.get(base + "/state").json()["analysis"] is None, (key, value)
        assert latest.read_bytes() == invalid_bytes


def test_binding_refuses_concurrent_source_or_analysis_replacement(paper, service):
    base, directory = paper
    pid = base.rsplit("/", 1)[1]
    binding = bind_state(service.get_state(pid))
    outcome = AnalysisOutcome(
        project_id=pid, provider="offline", model="offline", provider_tier="offline",
        metrics={}, narrative={}, claims_count=0, proposals_count=0, dependencies_count=0,
        validation_status="PASS",
    )
    latest = directory / "artifacts/analysis/latest.json"
    with pytest.raises(ValueError, match="different project"):
        service.bind_analysis_result(pid, binding, outcome.model_copy(update={"project_id": "other"}))
    assert not latest.exists()
    published = service.bind_analysis_result(pid, binding, outcome)
    assert json.loads(latest.read_bytes()) == published
    winner = latest.read_bytes()
    with pytest.raises(ValueError, match="replaced"):
        service.bind_analysis_result(pid, binding, outcome.model_copy(update={"warnings": ["Older run"]}))
    assert latest.read_bytes() == winner
    service.sync_external_source(pid, {"main.tex": _tex("A new source revision.")})
    before = _artifacts(directory)
    with pytest.raises(ValueError, match="inputs changed"):
        service.bind_analysis_result(pid, binding, outcome)
    assert _artifacts(directory) == before


def test_sync_requires_a_unique_known_filename_or_an_explicit_target(tmp_path, client, service):
    entry = tmp_path / "survey.tex"
    entry.write_bytes(_tex("\\input{a/body}\n\\input{b/body}\n\\input{a/proof}"))
    for path in ("a/body.tex", "b/body.tex", "a/proof.tex"):
        target = tmp_path / path
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(b"The original statement.\n")
    project = _open(client, entry)
    pid = project["id"]
    url = f"/api/projects/{pid}/sync-source"
    original = service.get_state(pid)
    replacement = b"A revised statement.\n"
    for name in ("unrelated.tex", "body.tex"):
        res = client.post(url, files={"file": (name, replacement)})
        assert res.status_code == 400 and "relative_path" in res.text
        assert service.get_state(pid).project_revision_id == original.project_revision_id
    res = client.post(url, files={"file": ("proof.tex", replacement)})
    assert res.status_code == 200 and res.json()["synced_path"] == "a/proof.tex"
    res = client.post(url, files={"file": ("renamed.tex", replacement)}, data={"relative_path": "b/body.tex"})
    assert res.status_code == 200 and res.json()["synced_path"] == "b/body.tex"
    digests = {f.path: f.sha256 for f in service.get_state(pid).files}
    assert digests["b/body.tex"] == digests["a/proof.tex"] == sha256(replacement).hexdigest()
    assert digests["a/body.tex"] != digests["b/body.tex"]
    assert digests["survey.tex"] == sha256(entry.read_bytes()).hexdigest()


@pytest.mark.parametrize("location", ["../paper.pdf", "unrelated.pdf", "figures/paper.pdf", "paper.pdf"])
def test_local_pdf_discovery_requires_a_same_stem_sibling(tmp_path, client, location):
    folder = tmp_path / "source"
    folder.mkdir()
    entry = folder / "paper.tex"
    entry.write_bytes(_tex())
    pdf = folder / location
    pdf.parent.mkdir(exist_ok=True)
    pdf.write_bytes(_pdf())
    project = _open(client, entry)
    body = client.get(f"/api/projects/{project['id']}/state").json()
    expected = sha256(pdf.read_bytes()).hexdigest() if location == "paper.pdf" else None
    assert body["state"]["companion_pdf_sha256"] == body["pdf_digests"]["before"] == expected


def test_stem_match_inside_figure_directory_requires_explicit_attachment(tmp_path, client):
    directory = tmp_path / "Figures"
    directory.mkdir()
    src = directory / "plot.tex"
    src.write_bytes(_tex())
    pdf = src.with_suffix(".pdf")
    pdf.write_bytes(_pdf())
    project = _open(client, src)
    assert client.get(f"/api/projects/{project['id']}/state").json()["pdf_digests"]["before"] is None
    explicit = _open(client, src, project_dir=str(tmp_path / "explicit.paperproject"), companion_pdf=str(pdf))
    body = client.get(f"/api/projects/{explicit['id']}/state").json()
    assert body["pdf_digests"]["before"] == sha256(pdf.read_bytes()).hexdigest()


@pytest.mark.parametrize("asset", ["main.pdf", "figures/main.pdf"])
def test_zip_graphics_are_never_manuscript_pdfs(client, asset):
    archive = BytesIO()
    with ZipFile(archive, "w") as zf:
        zf.writestr("doc/main.tex", _tex(r"\input{section}"))
        zf.writestr("doc/section.tex", "\\includegraphics{" + asset[:-4] + "}\n")
        zf.writestr("doc/" + asset, _pdf())
    res = client.post("/api/projects/upload", files={"file": ("manuscript.zip", archive.getvalue())})
    assert res.status_code == 200, res.text
    pid = res.json()["project"]["id"]
    body = client.get(f"/api/projects/{pid}/state").json()
    assert asset in {f["path"] for f in body["state"]["files"]}
    assert body["state"]["companion_pdf_sha256"] is None
    assert body["pdf_digests"]["before"] is None


def test_zip_discovers_entry_pdf_even_among_unrelated_files(client):
    archive = BytesIO()
    primary = _pdf()
    with ZipFile(archive, "w") as zf:
        zf.writestr("doc/main.tex", _tex())
        zf.writestr("doc/main.pdf", primary)
        zf.writestr("doc/figures/plot.pdf", _pdf(130))
    res = client.post("/api/projects/upload", files={"file": ("archive.zip", archive.getvalue())})
    assert res.status_code == 200, res.text
    pid = res.json()["project"]["id"]
    body = client.get(f"/api/projects/{pid}/state").json()
    assert body["pdf_digests"]["before"] == sha256(primary).hexdigest()


@pytest.mark.parametrize("compare", [False, True])
def test_pdf_sources_retain_primary_digest_across_reopen(tmp_path, client, compare):
    primary = tmp_path / "paper.pdf"
    primary.write_bytes(_pdf())
    secondary = tmp_path / "other.pdf"
    secondary.write_bytes(_pdf(150))
    kwargs = {"compare_path": str(secondary)} if compare else {}
    project = _open(client, primary, **kwargs)
    assert _open(client, primary, **kwargs)["id"] == project["id"]
    body = client.get(f"/api/projects/{project['id']}/state").json()
    assert body["pdf_digests"]["before"] == sha256(primary.read_bytes()).hexdigest()


def test_reopen_preserves_synced_revision_after_server_restart(tmp_path, paper, client):
    base, directory = paper
    res = client.post(base + "/sync-source", files={"file": ("main.tex", _tex("The revised estimate."))})
    assert res.status_code == 200, res.text
    synced = res.json()["state"]
    with TestClient(create_app(workspace_root=tmp_path / "second")) as fresh:
        project = _open(fresh, tmp_path / "main.tex", project_dir=str(directory))
        assert project["id"] == synced["project"]["id"]
        assert fresh.get(base + "/state").json()["state"]["project_revision_id"] == synced["project_revision_id"]


def _artifacts(directory):
    return {f.relative_to(directory): (f.stat().st_mtime_ns, f.read_bytes())
            for f in (directory / "artifacts").rglob("*") if f.is_file()}


def test_get_never_compiles_or_publishes_even_if_reviewed_pdf_is_missing(client, paper):
    base, directory = paper
    cert = directory / "artifacts/v8/release_certificate.json"
    cert.parent.mkdir(parents=True, exist_ok=True)
    cert.write_text(json.dumps({"candidate_hash": "a" * 64, "evidence_digests": {"rendered_pdf": "b" * 64}}))
    stale = directory / "artifacts/pdf/original.pdf"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_bytes(_pdf())
    before = _artifacts(directory)
    with patch("paperstudio.v8.materialize.compile_latex_to_pdf") as compiler, \
            patch("paperstudio.v8.materialize._record_render") as publish:
        for endpoint in ("/state", "/v10/assessment", "/v10/assessment?compile_pdf=true&mode=preview"):
            res = client.get(base + endpoint)
            assert res.status_code == 200, res.text
            if endpoint == "/state":
                assert res.json()["pdf_digests"]["before"] is None
            assessment = res.json()["v10_assessment"] if endpoint == "/state" else res.json()
            assert assessment["mode"] == ("preview" if "preview" in endpoint else "accepted")
            assert not any(r["code"] == "assessment_failed" for r in assessment["blocking_reasons"]), assessment
            compiler.assert_not_called()
            publish.assert_not_called()
            assert _artifacts(directory) == before


def test_lazy_read_cannot_restore_missing_aliases_or_surface_cross_revision_evidence(client, paper, service, tmp_path):
    base, directory = paper
    pid = base.rsplit("/", 1)[-1]
    pdf = tmp_path / "layout.pdf"
    pdf.write_bytes(_pdf())
    svc_state = service.attach_pdf(pid, pdf)
    root = directory / "artifacts"
    (root / "pdf/original.pdf").unlink()
    for name, data in (
        ("v8/tournament.json", {"project_id": "another", "routes": []}),
        ("v8/discovery_workbench.json", {"manuscript_sha256": "a" * 64}),
        ("v8/release_certificate.json", {"project_revision_id": svc_state.project_revision_id,
                                         "candidate_hash": "a" * 64, "export_kind": "verified"}),
        ("v10/rationale_ledger.json", {"revision_id": "previous", "candidate_hash": "b" * 64}),
        ("v10/calibration.json", {"calibration_passed": True}),
    ):
        file = root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps(data), encoding="utf-8")
    before = _artifacts(directory)
    for endpoint in ("/v10/assessment", "/state"):
        service.close_project(pid)
        response = client.get(base + endpoint)
        assert response.status_code == 200, response.text
        if endpoint == "/state":
            assert all(response.json()[k] is None for k in (
                "v8_tournament", "v8_discovery_workbench", "v8_release_certificate",
                "v10_rationale_ledger", "v10_calibration",
            ))
        assert _artifacts(directory) == before
    assert client.get(base + "/v10/ledger").json()["exists"] is False
    assert client.post(base + "/v8/tournament/select", json={"route_id": "r"}).status_code == 409


def test_dry_run_and_both_clear_routes_preserve_or_remove_freezes(client, paper):
    base, directory = paper
    url = base + "/research-propagation"
    iv = client.get(base + "/research-analysis").json()["expression_track"]["interventions"][0]
    assert not iv["frozen_by_upstream_conflict"]
    payload = {"changed_evidence_ids": [iv["evidence_source_ids"][0]]}
    before = _artifacts(directory)
    dry = client.post(url, json={**payload, "dry_run": True})
    assert dry.status_code == 200, dry.text
    assert dry.json()["dry_run"] and not dry.json()["persisted"]
    assert iv["intervention_id"] in dry.json()["impact"]["frozen_intervention_ids"]
    assert _artifacts(directory) == before
    for suffix, command in (("", {"clear": True}), ("/clear", None)):
        live = client.post(url, json=payload)
        assert live.status_code == 200 and load_persisted_evidence_freezes(str(directory))
        frozen = _artifacts(directory)
        preview = (client.post(url + "/clear?dry_run=true") if suffix
                   else client.post(url, json={"clear": True, "dry_run": True}))
        assert preview.status_code == 200 and _artifacts(directory) == frozen
        assert not preview.json()["impact"]["frozen_intervention_ids"]
        cleared = client.post(url + suffix, json=command)
        assert cleared.status_code == 200 and not load_persisted_evidence_freezes(str(directory))
        assert cleared.json()["clear"] and cleared.json()["persisted"]


def test_preflight_and_report_honor_requested_scope(client, paper, service):
    base, _ = paper
    preflight = base + "/export-preflight"
    assert client.get(preflight, params={"export_kind": "draft"}).json()["can_export"]
    assert not client.get(preflight, params={"export_kind": "verified"}).json()["can_export"]
    assert client.get(preflight, params={"export_kind": "typo"}).status_code == 422
    with patch.object(service, "review_snapshot", wraps=service.review_snapshot) as review:
        for mode in ("preview", "accepted"):
            res = client.get(base + "/report.html", params={"mode": mode})
            assert res.status_code == 200 and "text/html" in res.headers["content-type"]
            assert review.call_args.args[1] == mode
    assert client.get(base + "/report.html?mode=typo").status_code == 422


def test_ledger_is_bound_to_project_revision_and_candidate_and_readable_by_cli(client, paper, service):
    base, directory = paper
    pid = base.rsplit("/", 1)[1]
    state = service.get_state(pid)
    ledger = {"project_id": pid, "revision_id": state.project_revision_id, "transactions": [],
              "candidate_hash": service.assess_candidate(pid).candidate_hash}
    url = base + "/v10/ledger"
    res = client.put(url, json=ledger)
    assert res.status_code == 200 and res.json()["verification"]["passed"], res.text
    cli = CliRunner().invoke(cli_app, ["ledger", str(directory), "--verify", "--json"])
    assert cli.exit_code == 0, cli.output
    assert json.loads(cli.output) == res.json()["verification"]
    assert "v10/rationale_ledger.json" in service.get_state(pid).evidence_pointers
    before = _artifacts(directory)
    for key, value in (("project_id", "wrong"), ("revision_id", "old"), ("candidate_hash", "0" * 64)):
        res = client.put(url, json={**ledger, key: value})
        assert res.status_code == 422, res.text
        assert _artifacts(directory) == before


def test_ledger_cannot_omit_an_accepted_change_even_with_matching_hashes(client, paper, service):
    base, directory = paper
    pid = base.rsplit("/", 1)[1]
    node = next(n for n in service.get_state(pid).nodes if n.text.startswith("We estimate"))
    state = service.add_proposals(pid, [Proposal(
        id="P1", status="accept", suggested_ops=[
            PatchOp(op="replace", anchor=node.anchor, new_text="We estimate the sample's average depth.")
        ],
    )])
    ledger = {"project_id": pid, "revision_id": state.project_revision_id, "transactions": [],
              "candidate_hash": service.assess_candidate(pid).candidate_hash}
    res = client.put(base + "/v10/ledger", json=ledger)
    assert res.status_code == 422 and "unaccounted_changed_nodes" in res.text
    assert not (directory / "artifacts/v10/rationale_ledger.json").exists()


def test_knowledge_aliases_expose_same_tables(client):
    legacy = client.get("/api/v13/knowledge-tables").json()
    current = client.get("/api/v14/knowledge-tables").json()
    assert current["schema_version"] == "14.0"
    for key in ("descriptive_style_stats", "mechanism_hypotheses", "reader_tested_interventions"):
        assert legacy[key] == current[key]


def test_environment_uses_same_miktex_discovery_as_export(client, tmp_path):
    detected = {"pdflatex": str(tmp_path / "MiKTeX/miktex/bin/x64/pdflatex.exe")}
    with patch("paperstudio.patch.export.detect_tex_compilers", return_value=detected):
        assert client.get("/api/health").json()["environment"]["tex_compilers"] == detected
