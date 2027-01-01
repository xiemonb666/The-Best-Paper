"""HTTP regressions using synthetic envelopes and no network traffic."""

import json
import sqlite3
from dataclasses import replace

import httpx
import pytest
from pydantic import BaseModel

from paperstudio.providers import (
    AnthropicProvider, GeminiProvider, OllamaProvider, OpenAICompatProvider,
    ProviderError, ProviderGateway,
)


class Finding(BaseModel):
    value: int


REQUEST = {"task": "read", "prompt": "sample", "schema": Finding}
ANSWER = '{"value":7}'
OPENAI = OpenAICompatProvider("model", api_key="fake")
ANTHROPIC = AnthropicProvider("model", api_key="fake")
GEMINI = GeminiProvider("model", api_key="fake")
OLLAMA = OllamaProvider("model")


@pytest.fixture
def exchange(monkeypatch):
    replies = []
    bodies = []

    async def send(client, request, **kwargs):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"model_info": {"local": True}})
        bodies.append(json.loads(request.content))
        return replies.pop(0)

    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    return replies, bodies


@pytest.mark.parametrize("provider,body", [
    (OPENAI, {"choices": [{"finish_reason": "length", "message": {"content": ANSWER}}],
              "usage": {"prompt_tokens": 17, "completion_tokens": 6}}),
    (ANTHROPIC, {"stop_reason": "max_tokens", "content": [{"type": "text", "text": ANSWER}],
                 "usage": {"input_tokens": 17, "output_tokens": 6}}),
    (GEMINI, {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": ANSWER}]}}],
              "usageMetadata": {"promptTokenCount": 17, "candidatesTokenCount": 4, "thoughtsTokenCount": 2}}),
    (OLLAMA, {"done": True, "done_reason": "length", "response": ANSWER,
              "prompt_eval_count": 17, "eval_count": 6}),
])
def test_truncation_despite_valid_json_is_metered_and_never_cached(tmp_path, exchange, provider, body):
    replies, bodies = exchange
    replies.extend(httpx.Response(200, json=body) for _ in range(2))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    for _ in range(2):
        with pytest.raises(ProviderError, match="^TRUNCATED_LENGTH$"):
            ledger.run(provider, retries=2, **REQUEST)
    assert len(bodies) == 2
    for run in ledger.runs():
        assert (run.status, run.error) == ("failed", "TRUNCATED_LENGTH")
        assert run.usage["metered_tokens"] == 23 and not run.usage["usage_unknown"]
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT COUNT(*) FROM cache").fetchone() == (0,)


@pytest.mark.parametrize("reason,usage,expected,inputs,outputs", [
    ("length", {"prompt_tokens": 2, "completion_tokens": "broken"}, "TRUNCATED_LENGTH", 2, None),
    ("stop", {"prompt_tokens": 3, "completion_tokens": 0}, "invalid_response", 3, 0),
    ("stop", {"completion_tokens": 31}, "invalid_response", None, 31),
    ("stop", {}, "invalid_response", None, None),
    ("stop", {"prompt_tokens": False, "completion_tokens": 5}, "invalid_response", None, 5),
])
def test_null_content_preserves_known_counts(tmp_path, exchange, reason, usage, expected, inputs, outputs):
    replies, _ = exchange
    replies.append(httpx.Response(200, json={
        "choices": [{"finish_reason": reason, "message": {"content": None}}], "usage": usage,
    }))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(OPENAI, True)
    with pytest.raises(ProviderError) as error:
        ledger.run(OPENAI, **REQUEST)
    assert error.value.code == expected
    assert (error.value.input_tokens, error.value.output_tokens) == (inputs, outputs)
    run, = ledger.runs()
    assert (run.usage["input_tokens"], run.usage["output_tokens"]) == (inputs, outputs)
    assert run.usage["reserved_tokens"] > 0
    if inputs is None or outputs is None:
        assert run.usage["metered_tokens"] is None and run.usage["usage_unknown"]
    else:
        assert run.usage["metered_tokens"] == inputs + outputs and not run.usage["usage_unknown"]


@pytest.mark.parametrize("provider,body,group,key", [
    (OPENAI, {"choices": [{"finish_reason": "stop", "stop_reason": None, "message": {"content": ANSWER}}]}, None,
     "max_completion_tokens"),
    (replace(OPENAI, base_url="https://other.invalid"),
     {"choices": [{"finish_reason": "stop", "message": {"content": ANSWER}}]}, None, "max_tokens"),
    (ANTHROPIC, {"stop_reason": "end_turn", "content": [{"type": "text", "text": ANSWER}]}, None, "max_tokens"),
    (GEMINI, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ANSWER}]}}]},
     "generationConfig", "maxOutputTokens"),
    (OLLAMA, {"done": True, "done_reason": "stop", "response": ANSWER}, "options", "num_predict"),
])
def test_only_explicit_limits_go_on_wire(tmp_path, exchange, provider, body, group, key):
    replies, bodies = exchange
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    assert provider.max_output_tokens is None
    for cap in (None, 87321):
        replies.append(httpx.Response(200, json=body))
        assert ledger.run(replace(provider, max_output_tokens=cap), **REQUEST).value == 7
        config = bodies[-1].get(group, {}) if group else bodies[-1]
        if cap is None:
            assert key not in config
        else:
            assert config[key] == cap


def test_anthropic_required_limit_is_actionable_without_automatic_resend(tmp_path, exchange):
    replies, bodies = exchange
    replies.append(httpx.Response(400, json={"error": {"message": "max_tokens: field required"}}))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(ANTHROPIC, True)
    with pytest.raises(ProviderError, match="^output_limit_required$"):
        ledger.run(ANTHROPIC, retries=2, **REQUEST)
    assert len(bodies) == 1


@pytest.mark.parametrize("extra,expected", [
    ({"status": "incomplete", "error": None, "incomplete_details": {"reason": "max_output_tokens"}},
     "TRUNCATED_LENGTH"),
    ({"stop_reason": "model_context_window_exceeded"}, "TRUNCATED_LENGTH"),
    ({"done": False}, "invalid_response"),
    ({"finish_reason": "content_filter"}, "invalid_response"),
    ({"finish_reason": None}, "invalid_response"),
])
def test_nonterminal_envelopes_fail_closed(tmp_path, exchange, extra, expected):
    replies, _ = exchange
    replies.append(httpx.Response(200, json={"choices": [{"message": {"content": ANSWER}}], **extra}))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(OPENAI, True)
    with pytest.raises(ProviderError) as error:
        ledger.run(OPENAI, **REQUEST)
    assert error.value.code == expected


@pytest.mark.parametrize("root,choice,message", [
    ({"status": "failed"}, {}, {}),
    ({"status": "cancelled"}, {}, {}),
    ({"success": False}, {}, {}),
    ({"error": {"message": "sensitive"}}, {}, {}),
    ({}, {"status": "queued"}, {}),
    ({}, {"error": {"code": "sensitive"}}, {}),
    ({}, {"stop_reason": "refusal"}, {}),
    ({}, {}, {"refusal": "sensitive"}),
    ({}, {}, {"status": "incomplete"}),
])
def test_failed_or_refused_json_keeps_metering_but_never_caches(tmp_path, exchange, root, choice, message):
    replies, _ = exchange
    replies.append(httpx.Response(200, json={
        **root,
        "choices": [{"finish_reason": "stop", **choice, "message": {"content": ANSWER, **message}}],
        "usage": {"prompt_tokens": 9, "completion_tokens": 4},
    }))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(OPENAI, True)
    with pytest.raises(ProviderError, match="^invalid_response$"):
        ledger.run(OPENAI, **REQUEST)
    run, = ledger.runs()
    assert (run.status, run.error, run.usage["metered_tokens"]) == ("failed", "invalid_response", 13)
    assert "sensitive" not in run.model_dump_json()
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("SELECT COUNT(*) FROM cache").fetchone() == (0,)


@pytest.mark.parametrize("provider,body", [
    (ANTHROPIC, {"stop_reason": "end_turn", "content": [
        {"type": "text", "text": ANSWER}, {"type": "refusal", "refusal": "sensitive"}]}),
    (GEMINI, {"promptFeedback": {"blockReason": "SAFETY"},
              "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ANSWER}]}}]}),
    (OLLAMA, {"done": True, "status": "failed", "response": ANSWER}),
])
def test_failed_envelope_overrides_complete_text(tmp_path, exchange, provider, body):
    replies, _ = exchange
    replies.append(httpx.Response(200, json=body))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    with pytest.raises(ProviderError, match="^invalid_response$"):
        ledger.run(provider, **REQUEST)


def test_explicit_success_and_null_refusal_are_valid(tmp_path, exchange):
    replies, _ = exchange
    replies.append(httpx.Response(200, json={
        "status": "completed", "error": None,
        "choices": [{"finish_reason": "stop", "message": {"content": ANSWER, "refusal": None}}],
    }))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(OPENAI, True)
    assert ledger.run(OPENAI, **REQUEST).value == 7


@pytest.mark.parametrize("provider,body", [
    (OPENAI, {"choices": [{"message": {"content": None}}], "usage": {"total_tokens": 42}}),
    (GEMINI, {"candidates": [{"finishReason": "SAFETY"}], "usageMetadata": {"totalTokenCount": 42}}),
])
def test_failed_output_with_aggregate_only_does_not_invent_split(tmp_path, exchange, provider, body):
    replies, _ = exchange
    replies.append(httpx.Response(200, json=body))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    with pytest.raises(ProviderError, match="^invalid_response$") as error:
        ledger.run(provider, **REQUEST)
    assert error.value.total_tokens == 42
    usage = ledger.runs()[0].usage
    assert usage["metered_tokens"] == 42 and not usage["usage_unknown"]
    assert usage["input_tokens"] is usage["output_tokens"] is usage["cost_usd"] is None


@pytest.mark.parametrize("reason,code", [("stop", "invalid_response"), ("length", "TRUNCATED_LENGTH")])
def test_inconsistent_metering_never_certifies_output(tmp_path, exchange, reason, code):
    replies, _ = exchange
    replies.append(httpx.Response(200, json={
        "choices": [{"finish_reason": reason, "message": {"content": ANSWER}}],
        "usage": {"prompt_tokens": 8, "completion_tokens": 5, "total_tokens": 3},
    }))
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(OPENAI, True)
    with pytest.raises(ProviderError) as error:
        ledger.run(OPENAI, **REQUEST)
    assert error.value.code == code
    assert ledger.runs()[0].usage["metered_tokens"] == 13
