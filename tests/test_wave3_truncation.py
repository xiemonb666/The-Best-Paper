"""Exercise terminal transport signals through the gateway and persisted receipts."""

import json
from hashlib import sha256
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from paperstudio.editorial.pipeline import AnalysisOutcome
from paperstudio.editorial.pipeline_v17 import AnalysisProgress
from paperstudio.providers import CodexCLIProvider, OllamaProvider, ProviderError, Reply, codex, http
from paperstudio.service import PaperStudioService
from paperstudio.trace import payload_digest, record_trace, verify_trace


@pytest.fixture
def project(tmp_path):
    source = tmp_path / "source.md"
    source.write_text("# Study\n\nMeasurements are independent.\n", encoding="utf-8")
    service = PaperStudioService()
    return service, service.open_project(source)


def _check_trace(trace):
    assert verify_trace(trace)
    assert trace["status"] == "incomplete_truncated"
    assert trace["execution_source"] == "partial_incomplete"
    for index in (2, 4):  # Response and storage must agree.
        assert trace["stations"][index]["payload"]["truncation_occurred"] is True


@pytest.mark.parametrize("provider,body", [
    ("openai_compat", {"choices": [{"finish_reason": "stop", "message": {"content": "{}", "truncated": True}}],
                       "usage": {"prompt_tokens": 6, "completion_tokens": 3}}),
    ("anthropic", {"stop_reason": "end_turn", "content": [{"type": "text", "text": "{}", "truncated": True}],
                   "usage": {"input_tokens": 6, "output_tokens": 3}}),
    ("gemini", {"candidates": [{"finishReason": "STOP", "truncated": True, "content": {"parts": [{"text": "{}"}]}}],
                "usageMetadata": {"promptTokenCount": 6, "candidatesTokenCount": 3}}),
    ("ollama", {"done": True, "done_reason": "stop", "truncated": True, "response": "{}",
                "prompt_eval_count": 6, "eval_count": 3}),
    ("codex_cli", None),
])
def test_explicit_truncation_reaches_research_receipts(project, monkeypatch, provider, body):
    service, paper = project
    for key in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.setenv(key, "test")
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")

    async def send(client, request, **kwargs):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"model_info": {"local": True}})
        return httpx.Response(200, json=body)

    async def cli(self, prompt, *args, **kwargs):
        events = [
            {"type": "thread.started", "thread_id": "thread"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}},
            {"type": "turn.completed", "truncated": True, "usage": {"input_tokens": 6, "output_tokens": 3}},
        ]
        return codex._cli_reply("\n".join(map(json.dumps, events)).encode(), b"", 0, prompt, {})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setattr(CodexCLIProvider, "_generate", cli)
    result = service.run_research(paper.id, mode="live", provider=provider, model="reader",
                                  consent_granted=True, max_requests=1)
    assert service.get_research(paper.id, result["run_id"]) == result
    for receipt in (result, result["science_track"], result["expression_track"], result["roles"]["domain_peer"]):
        assert receipt["truncation_occurred"] is True and receipt["status"] == "incomplete_truncated"
        assert receipt["execution_source"] == "partial_incomplete"
        assert receipt["uncovered_units"] and not receipt["evaluated_units"]
    assert all(not r["truncation_occurred"] for k, r in result["roles"].items() if k != "domain_peer")
    run = result["model_runs"][0]
    assert (run["status"], run["error"], run["finish_reason"]) == ("failed", "TRUNCATED_LENGTH", "length")
    assert run["output_sha256"] == sha256(b"{}").hexdigest()
    assert result["usage"]["metered_tokens"] == 9
    _check_trace(service.get_trace(paper.id, result["run_id"]))


def test_truncation_error_with_http_failure_is_metered_and_not_retried(project, monkeypatch):
    service, paper = project
    send = AsyncMock(return_value=httpx.Response(503, json={
        "error": {"code": "TRUNCATED_LENGTH"}, "usage": {"prompt_tokens": 6, "completion_tokens": 3},
    }))
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    provider = http.OpenAICompatProvider("reader", api_key="test")
    gateway = service.provider_gateway(paper.id)
    gateway.set_consent(provider, True)
    with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$") as exc:
        gateway.run(provider, task="review", prompt="read", schema=AnalysisOutcome, retries=2)
    assert exc.value.total_tokens == 9
    send.assert_awaited_once()

    send.return_value = httpx.Response(400, json={"error": {"code": "context_length_exceeded"}})
    with pytest.raises(ProviderError, match="^request_rejected$"):
        gateway.run(provider, task="review", prompt="input too long", schema=AnalysisOutcome)
    assert gateway.events()[-1].finish_reason is None


@pytest.mark.parametrize("metadata", [
    {"error": "TRUNCATED_LENGTH"}, {"status": "TRUNCATED_LENGTH"},
    {"incomplete_details": {"truncated": True}}, {"usage": {"truncated": True}},
])
def test_explicit_provider_error_overrides_stop(metadata):
    data = {**metadata, "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]}
    with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$"):
        http._metered(data, False, "chat", {}, "prompt_tokens", "completion_tokens")


def test_generated_truncation_fields_are_not_transport_metadata():
    text = '{"truncated":true,"error":"TRUNCATED_LENGTH"}'
    data = {"truncated": False, "choices": [{"finish_reason": "stop", "message": {"content": text}}]}
    assert http._metered(data, False, "chat", {}, "prompt_tokens", "completion_tokens").text == text


def test_execution_receipts_reconcile_handled_and_legacy_failures(project, monkeypatch):
    service, paper = project
    provider = OllamaProvider("reader")
    gateway = service.provider_gateway(paper.id)
    gateway.set_consent(provider, True)
    monkeypatch.setattr(OllamaProvider, "_generate", AsyncMock(return_value=Reply("{}", finish_reason="TRUNCATED_LENGTH")))
    with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$"):
        gateway.run(provider, task="review", prompt="read", schema=AnalysisOutcome)

    outcome = AnalysisOutcome(
        project_id=paper.id, provider=provider.name, model=provider.model, provider_tier=provider.tier, metrics={},
        narrative={}, claims_count=0, proposals_count=0, dependencies_count=0, validation_status="PASS",
        pipeline_trace={"truncation_occurred": False}, model_run_ids=[gateway.events()[0].id],
    )
    legacy = outcome.model_copy(deep=True)
    AnalysisProgress([]).apply(outcome, gateway)
    assert outcome.truncation_occurred and outcome.truncated_stages == ["review"]
    assert outcome.pipeline_trace["truncation_occurred"] is True
    state = service.get_state(paper.id)
    bound = service.bind_analysis_result(paper.id, state.analysis_binding, legacy)
    for receipt in (bound, bound["pipeline_trace"]):
        assert receipt["truncation_occurred"] is True and receipt["execution_status"] == "incomplete_truncated"
        assert receipt["finish_reason"] == "length" and receipt["execution_source"] == "partial_incomplete"
    assert json.loads((Path(paper.project_dir) / "artifacts/analysis/latest.json").read_bytes()) == bound
    _check_trace(service.get_trace(paper.id, legacy.run_id))

    stale = {"truncation_occurred": False, "execution_status": "complete"}
    trace = record_trace(paper.project_dir, state, run_id="legacy", kind="analysis", model_runs=gateway.events(),
                         execution_source="live_model_call", response=stale, storage=stale)
    _check_trace(trace)
    assert trace["stations"][4]["payload"]["artifact_sha256"] == payload_digest(stale)
