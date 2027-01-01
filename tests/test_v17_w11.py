"""Completion status must come from the transport, even for schema-valid text."""

import asyncio
import hashlib
import json
import sys
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import BaseModel

from paperstudio.providers import (
    AnthropicProvider, CodexCLIProvider, GeminiProvider, OllamaProvider, OpenAICompatProvider,
    ProviderError, ProviderGateway, Reply,
)
from paperstudio.providers import codex, gateway, http


class Answer(BaseModel):
    value: int


REQUEST = dict(task="review", schema=Answer, prompt="private input")
TEXT = ' { "value": 7 }\n'
HASH = hashlib.sha256(TEXT.encode()).hexdigest()
API = OpenAICompatProvider("requested", api_key="irrelevant")


@pytest.fixture(autouse=True)
def isolated_transport(monkeypatch):
    def blocked(request):
        pytest.fail("unexpected network call")

    def client(base_url, timeout, **kwargs):
        return httpx.AsyncClient(base_url=base_url, timeout=timeout, transport=httpx.MockTransport(blocked))

    monkeypatch.setattr(http, "_client", client)


def chat(**extra):
    return {"model": "vendor/returned", "usage": {"prompt_tokens": 9, "completion_tokens": 4},
            "choices": [{"message": {"content": TEXT}, **extra}]}


def ledger_for(tmp_path, provider=API):
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    return ledger


@pytest.mark.parametrize("status,body,code", [
    (206, chat(finish_reason="stop"), "invalid_response"),
    (206, chat(finish_reason="length"), "TRUNCATED_LENGTH"),
    (200, chat(), "invalid_response"),
    (200, dict(chat(), finish_reason="stop"), "invalid_response"),
    (200, chat(finish_reason="stop", stop_reason="end_turn"), "invalid_response"),
    (200, chat(finish_reason="stop", native_finish_reason="length"), "TRUNCATED_LENGTH"),
    (200, chat(finish_reason="stop", message={"content": TEXT, "finish_reason": "length"}), "TRUNCATED_LENGTH"),
    (200, dict(chat(finish_reason="stop"), status="failed",
               incomplete_details={"reason": "max_output_tokens"}), "TRUNCATED_LENGTH"),
    (200, dict(chat(), choices=chat(finish_reason="stop")["choices"] + chat()["choices"]), "invalid_response"),
])
def test_rejected_envelopes_retain_meter_and_hash(tmp_path, monkeypatch, status, body, code):
    send = AsyncMock(return_value=httpx.Response(status, json=body))
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    ledger = ledger_for(tmp_path)
    with pytest.raises(ProviderError, match=f"^{code}$") as exc:
        ledger.run(API, **REQUEST)
    run, = ledger.events()
    assert run.status == "failed" and run.error == code
    assert run.returned_model == exc.value.returned_model == "vendor/returned"
    assert run.output_sha256 == exc.value.output_sha256 == HASH
    assert run.usage["metered_tokens"] == exc.value.total_tokens == 13
    if code == "TRUNCATED_LENGTH":
        assert run.finish_reason == exc.value.finish_reason == "length"
    with ledger._db() as db:
        assert not db.execute("SELECT key FROM cache").fetchall()


@pytest.mark.parametrize("provider,body,terminal,reason", [
    (AnthropicProvider("a", api_key="fake"),
     {"content": [{"type": "text", "text": TEXT}], "model": "a1",
      "usage": {"input_tokens": 2, "cache_read_input_tokens": 8, "output_tokens": 3}},
     {"stop_reason": "end_turn"}, "end_turn"),
    (GeminiProvider("g", api_key="fake"),
     {"modelVersion": "g1", "candidates": [{"content": {"parts": [{"text": TEXT}]}}],
      "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 4, "thoughtsTokenCount": 2}},
     {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": TEXT}]}}]}, "stop"),
    (OllamaProvider("o"),
     {"model": "o1", "response": TEXT, "done": True, "prompt_eval_count": 6, "eval_count": 7},
     {"done_reason": "stop"}, "stop"),
])
def test_only_native_terminal_signal_can_certify(provider, body, terminal, reason, tmp_path, monkeypatch):
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    queue = [body, body | terminal]

    async def send(client, request, **kwargs):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"model_info": {"local": True}})
        return httpx.Response(200, json=queue.pop(0))

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    ledger = ledger_for(tmp_path, provider)
    with pytest.raises(ProviderError, match="invalid_response"):
        ledger.run(provider, **REQUEST)
    assert ledger.run(provider, **REQUEST) == Answer(value=7)
    failed, success = ledger.runs()
    assert failed.usage["metered_tokens"] == success.usage["metered_tokens"] == 13
    assert success.returned_model == provider.model + "1" and success.finish_reason == reason


def test_v1_cache_migration_source_link_and_detection_of_valid_substitution(tmp_path, monkeypatch):
    send = AsyncMock(return_value=httpx.Response(200, json=chat(finish_reason="stop")))
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    ledger = ledger_for(tmp_path)
    old_key = gateway._sha(json.dumps([
        "complete-v1", gateway._scope(API), gateway._sha(REQUEST["prompt"]), REQUEST["task"],
        API.model, "1", gateway._schema(Answer), API.max_output_tokens, API.response_format,
    ], sort_keys=True))
    with ledger._db(write=True) as db:
        db.execute("DROP TABLE cache_sources")
        db.execute("INSERT INTO cache VALUES(?,?)", (old_key, '{"value":9}'))
    for _ in range(3):
        ledger = ProviderGateway(tmp_path)
        assert ledger.run(API, **REQUEST) == Answer(value=7)
        assert len(ledger.invocation_runs) == 1
    original, first, second = ledger.events()
    assert original.cache_source_run_id is None
    assert original.output_sha256 == HASH
    for hit in (first, second):
        assert hit.status == "cached" and hit.cache_source_run_id == original.id
        assert (hit.finish_reason, hit.returned_model, hit.output_sha256) == ("stop", "vendor/returned", HASH)
        assert hit.usage["metered_tokens"] == hit.usage["total_tokens"] == 0
    with ledger._db(write=True) as db:
        db.execute("UPDATE cache SET result=?", ('{"value": 8}',))
    with pytest.raises(ProviderError, match="invalid_output"):
        ledger.run(API, **REQUEST)
    rejected = ledger.events()[-1]
    assert rejected.status == "rejected_before_dispatch" and rejected.usage["total_tokens"] == 0
    send.assert_awaited_once()


@pytest.mark.parametrize("reason", [None, "", "unrecognized", "length"])
def test_gateway_rejects_nonterminal_adapter_reply(tmp_path, monkeypatch, reason):
    reply = Reply(TEXT, 7, 6, finish_reason=reason, returned_model="actual")
    monkeypatch.setattr(OpenAICompatProvider, "_generate", AsyncMock(return_value=reply))
    ledger = ledger_for(tmp_path)
    with pytest.raises(ProviderError, match="TRUNCATED_LENGTH" if reason == "length" else "invalid_response"):
        ledger.run(API, **REQUEST)
    run, = ledger.events()
    assert (run.returned_model, run.output_sha256, run.usage["metered_tokens"]) == ("actual", HASH, 13)


def test_adapter_contradictory_counts_fail_even_with_valid_completion(tmp_path, monkeypatch):
    reply = Reply(TEXT, 7, 6, total_tokens=1, finish_reason="stop")
    monkeypatch.setattr(OpenAICompatProvider, "_generate", AsyncMock(return_value=reply))
    ledger = ledger_for(tmp_path)
    with pytest.raises(ProviderError, match="invalid_response"):
        ledger.run(API, **REQUEST)
    run, = ledger.events()
    assert run.status == "failed" and run.usage["metered_tokens"] == 13


def cli_events(*, reason="stop"):
    return [
        {"type": "thread.started", "thread_id": "example"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": TEXT}},
        {"type": "turn.completed", "model": "actual", "finish_reason": reason,
         "usage": {"input_tokens": 9, "cached_input_tokens": 3, "output_tokens": 4}},
    ]


def stream(events):
    return ("\n".join(json.dumps(event) for event in events) + "\n").encode()


@pytest.mark.parametrize("events,code", [
    (cli_events()[:-1], "invalid_response"),
    (cli_events() + [{"type": "turn.failed"}], "invalid_response"),
    (cli_events(reason="max_output_tokens"), "TRUNCATED_LENGTH"),
    (cli_events() + [{"type": "error", "message": "output truncated"}], "TRUNCATED_LENGTH"),
])
def test_cli_jsonl_requires_one_successful_terminal_event(events, code):
    with pytest.raises(ProviderError, match=code):
        codex._cli_reply(stream(events), b"", 0, "", {})


def test_cli_conflicting_terminal_fields_and_explicit_negative_truncation_flag():
    events = cli_events()
    events[-1]["stop_reason"] = "end_turn"
    with pytest.raises(ProviderError, match="invalid_response"):
        codex._cli_reply(stream(events), b"", 0, "", {})
    reply = codex._cli_reply(stream(cli_events()), b'{"truncated":false}', 0, "", {})
    assert reply.finish_reason == "turn.completed"


@pytest.mark.parametrize("marker", [
    b'{"finish_reason":"length"}', b"WARNING: Output was truncated",
    b"maximum output token limit reached", b"finishReason = MAX_TOKENS",
])
def test_legacy_cli_stderr_overrides_even_valid_stdout(marker):
    with pytest.raises(ProviderError, match="TRUNCATED_LENGTH"):
        codex._cli_reply(TEXT.encode(), marker, 0, "", {})


def test_cli_stream_marker_survives_chunk_boundary_and_tail_eviction():
    async def read():
        reader = asyncio.StreamReader()
        reader.feed_data(b"x" * (codex._STDERR_CAP - 7) + b' finish_reason="length"\n')
        reader.feed_data(b"x" * (codex._STDERR_CAP * 4))
        reader.feed_eof()
        return await codex._stderr_tail(reader)

    stderr = asyncio.run(read())
    assert len(stderr) <= codex._STDERR_CAP
    with pytest.raises(ProviderError, match="TRUNCATED_LENGTH"):
        codex._cli_reply(stream(cli_events()), stderr, 0, "", {})


@pytest.mark.parametrize("truncated", [True, False])
def test_cli_subprocess_success_and_stderr_truncation_are_both_metered(tmp_path, monkeypatch, truncated):
    script = f"""
import sys
assert "--json" in sys.argv
sys.stdin.buffer.read()
if {truncated}:
    sys.stderr.buffer.write(b'finish_reason=length\\n' + b'x' * 65536)
sys.stdout.buffer.write({stream(cli_events())!r})
"""
    monkeypatch.setattr(codex, "_launcher", lambda _: (sys.executable, "-I", "-B", "-c", script))
    cli = CodexCLIProvider("requested")
    ledger = ledger_for(tmp_path, cli)
    if truncated:
        with pytest.raises(ProviderError, match="TRUNCATED_LENGTH"):
            ledger.run(cli, **REQUEST)
        run, = ledger.runs()
        assert (run.status, run.finish_reason) == ("failed", "length")
        with ledger._db() as db:
            assert not db.execute("SELECT key FROM cache").fetchall()
    else:
        assert ledger.run(cli, **REQUEST) == Answer(value=7)
        run, = ledger.runs()
        assert (run.status, run.finish_reason) == ("success", "turn.completed")
    assert (run.usage["metered_tokens"], run.returned_model, run.output_sha256) == (13, "actual", HASH)


def test_configured_cli_uses_the_same_completion_check(tmp_path, monkeypatch):
    from paperstudio.editorial.pipeline import AnalysisConfig, build_provider_from_config

    script = """
import sys
assert "--json" in sys.argv and "--model" not in sys.argv
sys.stdin.buffer.read()
sys.stderr.write("WARNING: output truncated by token limit")
print('{"value":7}')
"""
    monkeypatch.setattr(codex, "_launcher", lambda _: (sys.executable, "-I", "-B", "-c", script))
    provider = build_provider_from_config(AnalysisConfig(provider="codex_cli"))
    ledger = ledger_for(tmp_path, provider)
    with pytest.raises(ProviderError, match="TRUNCATED_LENGTH"):
        ledger.run(provider, **REQUEST)
    run, = ledger.runs()
    assert run.finish_reason == "length" and run.returned_model is None
