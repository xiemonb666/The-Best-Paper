"""HTTP contract for reading budgets, terminal analysis events and research provenance."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from paperstudio.editorial.pipeline import AnalysisOutcome, NarrativeDiagnosis, PaperAnalysisPipeline
from paperstudio.providers import ProviderError
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService


@pytest.fixture
def studio(tmp_path):
    draft = tmp_path / "study.md"
    draft.write_text("# Replication\n\nOur numbers do not match. TODO: rerun the experiment.\n", encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(draft, project_dir=tmp_path / "project")
    with TestClient(create_app(service, workspace_root=tmp_path / "workspace")) as client:
        yield client, f"/api/projects/{project.id}", service.get_state(project.id)


def _events(response):
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line.removeprefix("data: ")) for line in response.iter_lines() if line]


def test_real_stop_gate_rest_stream_and_saved_artifact_agree(studio):
    client, base, state = studio
    result = client.post(base + "/analyze", json={"provider": "offline"})
    assert result.status_code == 200, result.text
    assert result.json()["execution_status"] == "halted_stop_gate"
    assert result.json()["proposals_count"] == 0
    latest = Path(state.project.project_dir) / "artifacts/analysis/latest.json"
    assert json.loads(latest.read_bytes()) == result.json()

    events = _events(client.post(base + "/analyze/stream", json={}))
    assert [e["event"] for e in events if e["event"] != "progress"] == ["halted_stop_gate"]
    assert not any(e.get("stage") in {"done", "complete"} for e in events)
    assert events[-1]["outcome"] == json.loads(latest.read_bytes())
    assert events[-1]["outcome"]["execution_status"] == "halted_stop_gate"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize(
    "options, expected_limit, status",
    [
        ({}, None, "halted_stop_gate"),
        ({"max_requests": None}, None, "complete"),
        ({"max_requests": 0}, 0, "halted_budget"),
        ({"provider": "ollama", "max_requests": 117}, 117, "complete"),
    ],
)
def test_limits_and_terminal_events_follow_actual_outcome(
    studio, monkeypatch, stream, options, expected_limit, status,
):
    client, base, _ = studio
    configs = []

    def simulate(self, service, project_id, config, on_progress=None):
        configs.append(config)
        if on_progress:
            on_progress("intake", "Reading", 10)
            on_progress("done", "Premature pipeline callback", 100)
            on_progress("complete", "Premature pipeline callback", 100)
        # Exercise an explicit runtime status even if the older schema omits it on serialization.
        return AnalysisOutcome(
            project_id=project_id, provider=config.provider, model="test", provider_tier="test",
            metrics={}, narrative=NarrativeDiagnosis(), claims_count=0, proposals_count=0,
            dependencies_count=0, validation_status="PASS",
        ).model_copy(update={"execution_status": status})

    monkeypatch.setattr(PaperAnalysisPipeline, "run", simulate)
    response = client.post(
        base + ("/analyze/stream" if stream else "/analyze"),
        json={"peer_provider": "anthropic", "peer_model": "peer", **options},
    )
    assert response.status_code == 200, response.text
    config, = configs
    assert config.max_requests == expected_limit
    assert "max_requests" in config.model_fields_set
    if config.provider == "offline":
        assert (config.peer_provider, config.peer_model, config.review_harness_mode) == ("none", "", "single_harness")
    else:
        assert config.peer_provider == "anthropic"
    if stream:
        progress, terminal = _events(response)
        assert progress["event"] == "progress" and progress["stage"] == "intake"
        assert terminal["event"] == status
        assert terminal["outcome"]["execution_status"] == status
    else:
        assert response.json()["execution_status"] == status


def test_research_analysis_audits_supplied_ledger_against_project(studio):
    client, base, _ = studio
    route = base + "/research-analysis"
    result = client.get(route)
    assert result.status_code == 200, result.text
    assert result.json()["execution_source"] == "deterministic_offline_rules"
    assert result.json()["five_pass_audit"]["passed"] is False

    ledger = {"manuscript_sha256": result.json()["manuscript_sha256"]}
    audited = client.post(route, json=ledger)
    assert audited.status_code == 200, audited.text
    audit = audited.json()["five_pass_audit"]
    assert audit["passed"] is False
    assert audit["issues"]
    assert audit.get("reason") not in {"MISSING_LEDGER", "STALE_MANUSCRIPT"}
    assert audit["route_count"] == 0
    stale = client.post(route, json={"manuscript_sha256": "0" * 64}).json()["five_pass_audit"]
    assert stale["passed"] is False
    assert stale["reason"] == "STALE_MANUSCRIPT"
    assert client.post(route, json={"pass1_claims": "invalid"}).status_code == 422
    assert client.post(route, json=[]).status_code == 422


def test_truncated_provider_output_has_a_machine_readable_failure(studio, monkeypatch):
    client, base, _ = studio

    def truncate(self, service, project_id, config, on_progress=None):
        if on_progress:
            on_progress("done", "Premature pipeline callback", 100)
        raise ProviderError("TRUNCATED_LENGTH")

    monkeypatch.setattr(PaperAnalysisPipeline, "run", truncate)
    response = client.post(base + "/analyze", json={})
    assert response.status_code == 502
    assert response.json()["detail"]["provider_code"] == "TRUNCATED_LENGTH"
    event, = _events(client.post(base + "/analyze/stream", json={}))
    assert event == {"event": "error", **response.json()["detail"]}


def test_invalid_budget_is_rejected_before_analysis(studio, monkeypatch):
    client, base, _ = studio
    monkeypatch.setattr(PaperAnalysisPipeline, "run", lambda *a, **kw: pytest.fail("unexpected dispatch"))
    for cap in [-1, True, 1.5]:
        assert client.post(base + "/analyze", json={"max_requests": cap}).status_code == 422
