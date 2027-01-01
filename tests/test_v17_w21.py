"""Revision-bound Web Studio API and private/public report contracts."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from paperstudio.editorial.pipeline import AnalysisOutcome, NarrativeDiagnosis, PaperAnalysisPipeline
from paperstudio.models import Proposal
from paperstudio.server.app import (
    create_app,
    render_diagnosis_plan_markdown,
    render_review_markdown,
    render_standalone_html_report,
)
from paperstudio.service import PaperStudioService


@pytest.fixture()
def studio(tmp_path):
    source = tmp_path / "study.md"
    source.write_bytes(b"This first observation is clear.\n\nThe other observation is stable.\n")
    service = PaperStudioService()
    pid = service.open_project(source, project_dir=tmp_path / "project").id
    with TestClient(create_app(service, workspace_root=tmp_path / "work")) as client:
        yield client, service, pid, f"/api/projects/{pid}"


def test_review_shows_each_source_offset_and_reader_evidence():
    proposal = {
        "id": "move", "kind": "move", "title": "Update <title>",
        "reader_misconception": "confusing scope", "reader_takeaway_after": "clearer boundary",
        "tradeoff_cost": "longer introduction", "evidence_paths": ["table.csv", "diagram.pdf"],
        "source_anchors": [
            {"node_id": "left", "source_file_id": "a", "char_start": 6, "char_end": 11, "line_start": 4},
            {"node_id": "right", "source_file_id": "b", "char_start": 13, "char_end": 18, "line_start": 8},
            {"node_id": "right", "source_file_id": "b", "char_start": 18, "char_end": 18, "line_start": 9},
        ],
    }
    state = {
        "project": {"name": "Study", "format": "latex", "entrypoint": "main.tex", "version": 3},
        "files": [{"id": "a", "path": "intro.tex"}, {"id": "b", "path": "results.tex"}],
        "proposals": [proposal],
    }
    merged = {"blocks": [
        {"node_id": "left", "original_text": "XfirstY", "anchor": {"char_start": 5}},
        {"node_id": "right", "original_text": "ZotherQ", "anchor": {"char_start": 12}},
    ]}
    md = render_review_markdown(state, merged, None, {})
    report = render_standalone_html_report(state, merged, lang="en")
    for body in (md, report):
        for token in ("first", "other", "intro.tex", "results.tex", "L4", "L8", "L9", "confusing scope",
                      "clearer boundary", "longer introduction", "table.csv", "diagram.pdf"):
            assert token in body
        assert "XfirstY" not in body and "ZotherQ" not in body
    assert "Update &lt;title&gt;" in report


@pytest.mark.parametrize("mode,provider", [("offline", "ollama"), ("single_harness_two_session", "offline"),
                                           ("dual_harness_two_model", "ollama")])
def test_diagnosis_does_not_invent_model_sessions(mode, provider):
    state = {"project": {"name": "Study", "format": "markdown", "entrypoint": "main.md"}, "model_runs": []}
    plan = {"collaboration_mode": mode, "executive_summary_zh": "Ready", "peer_review_summary_zh": "Stale"}
    text = render_diagnosis_plan_markdown(state, {"provider": provider}, plan)
    assert "双独立会话" not in text and "双模型协作" not in text and "Stale" not in text


@pytest.mark.parametrize("route", ["report.html", "review-brief.md", "review-bundle.zip", "diagnosis-bundle.zip"])
def test_chinese_download_aliases(studio, route):
    client, _, _, base = studio
    bodies = []
    for lang in ("zh", "zh-CN"):
        result = client.get(f"{base}/{route}", params={"lang": lang})
        assert result.status_code == 200, result.text[:200]
        if route.endswith(".zip"):
            with ZipFile(BytesIO(result.content)) as archive:
                bodies.append([archive.read(name) for name in archive.namelist() if name.endswith(".md")])
        else:
            bodies.append(result.content)
    assert bodies[0] and bodies[0] == bodies[1]
    assert client.get(f"{base}/{route}?lang=oops").status_code == 422


def test_private_rationale_never_leaks_into_anonymous_reports(studio):
    client, svc, pid, base = studio
    node = svc.get_state(pid).nodes[0]
    saved = svc.add_proposals(pid, [Proposal(
        id="replace", source_anchors=[node.anchor], actual_replacement_text="This first finding is clear.",
        tradeoff_cost="Confidential audit note",
    )])
    for route in ("report.html", "review-brief.md"):
        for mode in ("anonymous", "private_audit"):
            result = client.get(f"{base}/{route}?mode=preview&export_mode={mode}")
            assert result.status_code == 200, result.text[:200]
            assert "This first finding is clear." in result.text
            for fragment in ("This first observation is clear.", "Confidential audit note", *saved.proposals[0].evidence_paths):
                assert (fragment in result.text) is (mode == "private_audit")


def test_page_bytes_match_url_even_after_alias_replacement_and_conditional_get(studio, tmp_path):
    pytest.importorskip("fitz")
    client, svc, pid, base = studio

    def attach(width):
        path = tmp_path / f"page-{width}.pdf"
        writer = PdfWriter()
        writer.add_blank_page(width=width, height=160)
        writer.write(path)
        svc.attach_pdf(pid, path)
        response = client.get(base + "/state")
        assert response.status_code == 200, response.text[:200]
        return response.json()["pdf_renders"]["before"][0]

    page = attach(100)
    result = client.get(page["url"])
    assert result.status_code == 200
    assert page["render_sha256"] == sha256(result.content).hexdigest()
    assert page["render_sha256"] in page["url"]
    headers = {"If-None-Match": result.headers["etag"]}
    assert client.get(page["url"], headers=headers).status_code == 304
    assert client.get(page["url"] + "&sha=stale", headers=headers).status_code == 409
    current = attach(110)
    assert current["url"] != page["url"]
    assert client.get(page["url"], headers=headers).status_code in {409, 410}
    state = svc.get_state(pid)
    root = Path(state.project.project_dir) / "artifacts"
    for folder in (root / "render", root / "by-sha256" / state.companion_pdf_sha256):
        (folder / current["filename"]).write_bytes(b"incorrect bytes")
    assert client.get(current["url"]).status_code == 409


def test_research_checks_explicit_consent_and_strict_budgets(studio, monkeypatch):
    client, svc, pid, base = studio
    calls = []

    def fake(project_id, **kwargs):
        calls.append((project_id, kwargs))
        return {"run_id": "test", "execution_source": "live_model_call"}

    monkeypatch.setattr(svc, "run_research", fake)
    options = {"mode": "live", "provider": "ollama", "model": "test"}
    url = base + "/research/runs"
    assert client.post(url, json=options).status_code == 403
    for invalid in ({"consent_granted": "true"}, {"max_tokens": True}, {"max_requests": -1},
                    {"project_id": "different"}, {"api_key": "x"}, {"base_url": "invalid"}):
        assert client.post(url, json={**options, **invalid}).status_code == 422
    assert not calls
    result = client.post(url, json={**options, "consent_granted": True, "max_tokens": 0})
    assert result.status_code == 200 and result.json()["execution_source"] == "live_model_call"
    (called_pid, payload), = calls
    assert called_pid == pid and payload["max_tokens"] == 0 and payload["consent_granted"] is True


def test_offline_run_roundtrips_and_trace_is_bound_to_that_run(studio):
    client, svc, pid, base = studio
    assert client.get(base + "/research/runs/latest").status_code == 404
    version = svc.get_state(pid).project.version
    assert client.post(base + "/research/runs", json={"expected_version": version + 1}).status_code == 409
    result = client.post(base + "/research/runs", json={"mode": "offline", "expected_version": version})
    assert result.status_code == 200, result.text[:300]
    body = result.json()
    assert body["execution_source"] == body["science_track"]["execution_source"] == "offline_rules_only"
    assert body["expression_track"]["execution_source"] == "offline_rules_only"
    for key in ("latest", body["run_id"]):
        assert client.get(f"{base}/research/runs/{key}").json() == body
    trace = client.get(base + "/trace", params={"run_id": body["run_id"]}).json()
    assert trace["verified"] and trace["run_id"] == body["run_id"]
    assert [item["station"] for item in trace["stations"]] == [
        "ingest", "request", "response", "selection", "storage", "preview", "export",
    ]


def test_rejected_pool_and_revival_use_versioned_service(studio, monkeypatch):
    client, svc, pid, base = studio
    tree = {"project_id": pid, "version": 3, "rejected_pool": [{"candidate_id": "excluded"}]}
    monkeypatch.setattr(svc, "get_candidate_tree", lambda project_id: tree)
    for url in ("/candidate-tree", "/candidate-tree/rejected"):
        assert client.get(base + url).json() == tree

    def revive(project_id, candidate_id, *, expected_version):
        assert (project_id, candidate_id, expected_version) == (pid, "excluded", 3)
        return {**tree, "revived_candidate": {"status": "pending"}}

    monkeypatch.setattr(svc, "revive_candidate", revive)
    result = client.post(base + "/candidate-tree/excluded/revive", json={"expected_version": 3})
    assert result.json()["revived_candidate"]["status"] == "pending"


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("status", ["incomplete_truncated", "partial"])
def test_terminal_status_and_units_are_identical_across_api_and_sse(studio, monkeypatch, stream, status):
    client, _, _, base = studio

    def simulate(self, service, project_id, config, on_progress=None):
        assert config.peer_provider == "none" and config.peer_model == "" and config.harness_count == 1
        if on_progress:
            on_progress(status, "early callback", 99)
            on_progress("done", "finished", 100)
        return AnalysisOutcome(
            project_id=project_id, provider="ollama", model="test", provider_tier="test", metrics={},
            narrative=NarrativeDiagnosis(), claims_count=0, proposals_count=0, dependencies_count=0,
            validation_status="PASS", execution_status=status, execution_source="partial_incomplete",
            submitted_units=["a", "b"], evaluated_units=["a"], uncovered_units=["b"],
            finish_reason="length" if status == "incomplete_truncated" else None,
        )

    monkeypatch.setattr(PaperAnalysisPipeline, "run", simulate)
    result = client.post(base + ("/analyze/stream" if stream else "/analyze"), json={
        "provider": "ollama", "peer_provider": "anthropic", "peer_model": "unapproved", "harnesses": 1,
    })
    assert result.status_code == 200, result.text[:300]
    if stream:
        terminal, = [json.loads(line.removeprefix("data: ")) for line in result.iter_lines() if line]
        assert terminal["event"] == status
        body = terminal["outcome"]
    else:
        body = result.json()
    assert body["execution_status"] == status and body["execution_source"] == "partial_incomplete"
    assert body["submitted_units"] == ["a", "b"]
    assert body["evaluated_units"] == ["a"] and body["uncovered_units"] == ["b"]


def test_group_rollback_and_reset_are_version_checked(studio):
    client, svc, pid, base = studio
    left, right = svc.get_state(pid).nodes
    svc.add_proposals(pid, [
        Proposal(id="a", source_anchors=[left.anchor], actual_replacement_text="This first finding is clear."),
        Proposal(id="b", source_anchors=[right.anchor], actual_replacement_text="The other finding is stable."),
    ])
    state = svc.accept_group(pid, ["a", "b"])
    version = state.project.version
    for route, args in (("/rollback-group", {"proposal_ids": ["a"]}), ("/proposals/a/reset", {})):
        response = client.post(base + route, json={**args, "expected_version": version - 1})
        assert response.status_code == 409
    assert client.post(base + "/rollback-group", json={"proposal_ids": ["a", "a"]}).status_code == 422
    result = client.post(base + "/rollback-group", json={"proposal_ids": ["a"], "expected_version": version})
    assert result.status_code == 200, result.text[:300]
    assert [p["status"] for p in result.json()["proposals"]] == ["pending", "accept"]


def test_binary_rollback_preview_hashes_both_revisions(studio, tmp_path):
    client, svc, _, _ = studio
    initial = b"\x89PNG\r\n\x1a\n\x01\x00\xff"
    changed = initial + b"\x80\x00"
    (tmp_path / "diagram.png").write_bytes(initial)
    path = tmp_path / "study.tex"
    path.write_bytes(b"\\documentclass{article}\n\\begin{document}\n"
                     b"Result.\\includegraphics{diagram}\n\\end{document}")
    pid = svc.open_project(path, project_dir=tmp_path / "binary").id
    base = f"/api/projects/{pid}"
    response = client.post(base + "/sync-source", files={"file": ("diagram.png", changed, "image/png")})
    assert response.status_code == 200, response.text[:300]
    version = svc.get_state(pid).project.version
    preview = client.get(base + "/rollback-preview").json()
    assert preview["project_version"] == version
    assert next(row for row in preview["files"] if row["path"] == "diagram.png") == {
        "path": "diagram.png", "is_binary": True,
        "original_sha256": sha256(initial).hexdigest(), "current_sha256": sha256(changed).hexdigest(),
    }
    assert svc.get_state(pid).project.version == version
