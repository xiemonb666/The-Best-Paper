"""Provider regressions with synthetic transport responses and local child processes."""

import asyncio
import os
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import BaseModel

from paperstudio.providers import (
    AnthropicProvider, Budget, BudgetExceeded, CodexCLIProvider, GeminiProvider, OllamaProvider,
    OpenAICompatProvider, ProviderError, ProviderGateway, Reply, RunCancelled,
)
from paperstudio.providers import codex, gateway, http


class Score(BaseModel):
    score: int


REQUEST = dict(task="judge", prompt="private", schema=Score)
ANSWER = '{"score":5}'


def test_legacy_unpriced_cli_does_not_block_priced_api(tmp_path, monkeypatch):
    ledger = ProviderGateway(tmp_path)
    cli = CodexCLIProvider("cli")
    api = OpenAICompatProvider("api", input_usd_per_million=1, output_usd_per_million=2)
    monkeypatch.setattr(CodexCLIProvider, "_generate", AsyncMock(return_value=Reply(ANSWER)))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", AsyncMock(return_value=Reply(ANSWER, 11, 3)))
    for provider in (cli, api):
        ledger.set_consent(provider, True)
    ledger.run(cli, **REQUEST)
    with ledger._db(write=True) as db:
        assert db.isolation_level is None
        db.execute("DROP TRIGGER runs_insert")
        db.execute("DROP TRIGGER runs_update")
        db.execute("DROP TABLE usage_totals")
    restarted = ProviderGateway(tmp_path, budget=Budget(max_requests=2, max_cost_usd=1))
    assert restarted.run(api, **REQUEST).score == 5
    assert restarted.run(api, **REQUEST).score == 5
    with pytest.raises(BudgetExceeded, match="request_limit"):
        restarted.run(api, **{**REQUEST, "prompt": "different"})
    with restarted._db() as db:
        requests, tokens, cost, unknown = db.execute(
            "SELECT requests,tokens,cost,unpriced_api FROM usage_totals"
        ).fetchone()
        assert requests == 2 and unknown == 0 and cost == pytest.approx(17e-6)
        assert tokens == sum(row.usage["total_tokens"] for row in restarted.runs())
    ledger.run(OpenAICompatProvider("api"), **{**REQUEST, "task": "unpriced"})
    with pytest.raises(BudgetExceeded, match="price_unknown"):
        ProviderGateway(tmp_path, budget=Budget(max_cost_usd=1)).run(api, **{**REQUEST, "task": "new"})


def test_cache_separates_generation_settings(tmp_path, monkeypatch):
    generate = AsyncMock(return_value=Reply(ANSWER))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", generate)
    ledger = ProviderGateway(tmp_path)
    api = OpenAICompatProvider("api", response_format="json_object")
    ledger.set_consent(api, True)
    for provider in (api, replace(api, max_output_tokens=10), replace(api, response_format="json_schema"), api):
        assert ledger.run(provider, **REQUEST).score == 5
    assert generate.await_count == 3


def test_parse_once_rejects_duplicate_and_nonfinite_and_supports_json_dates(monkeypatch):
    class Dated(BaseModel):
        issued: date

    assert gateway._parse(Dated, '{"issued":"2025-01-02"}').issued == date(2025, 1, 2)
    monkeypatch.setattr(Score, "model_validate_json", lambda *a, **k: pytest.fail("second JSON parse"))
    assert gateway._parse(Score, ANSWER).score == 5
    for text in ('{"score":5,"score":0}', '{"score":1e999}', '{"score":NaN}', '{"score":true}'):
        with pytest.raises(ProviderError, match="invalid_output"):
            gateway._parse(Score, text)


@pytest.mark.parametrize("provider,payload", [
    (OpenAICompatProvider("api", api_key="fake"), b"not json"),
    (OpenAICompatProvider("api", api_key="fake"), b'{"choices":[]}'),
    (OpenAICompatProvider("api", api_key="fake"), b'{"choices":[{"message":{"content":null}}]}'),
    (AnthropicProvider("api", api_key="fake"), b'{"content":[{}]}'),
    (AnthropicProvider("api", api_key="fake"), b'{"content":[{"type":"thinking"}]}'),
    (GeminiProvider("api", api_key="fake"), b'{"candidates":[{"content":{"parts":[null]}}]}'),
    (GeminiProvider("api", api_key="fake"), b'{"usageMetadata":{"candidatesTokenCount":"x"}}'),
    (OllamaProvider("local"), b'{"response":false}'),
])
def test_malformed_http_envelopes_are_invalid_response(tmp_path, monkeypatch, provider, payload):
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")

    async def send(client, request, **kwargs):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"model_info": {"local": True}})
        return httpx.Response(200, content=payload)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    ledger = ProviderGateway(tmp_path)
    ledger.set_consent(provider, True)
    with pytest.raises(ProviderError, match="^invalid_response$"):
        ledger.run(provider, **REQUEST)
    assert ledger.runs()[0].error == "invalid_response"


def test_ollama_gives_actionable_hint_without_network(tmp_path, monkeypatch):
    monkeypatch.delenv("OLLAMA_NO_CLOUD", raising=False)
    ledger = ProviderGateway(tmp_path)
    provider = OllamaProvider("local")
    ledger.set_consent(provider, True)
    with pytest.raises(ProviderError, match="OLLAMA_NO_CLOUD=1"):
        ledger.run(provider, **REQUEST)
    assert ledger.runs()[0].error == "ollama_cloud_not_disabled"


def test_bounded_retry_after(tmp_path, monkeypatch):
    future = datetime.now(timezone.utc) + timedelta(seconds=10)
    assert 0 < http._retry_after(format_datetime(future, usegmt=True)) <= 10
    for invalid in ("NaN", "inf", "-2", "never"):
        assert http._retry_after(invalid) is None
    assert http._retry_after("5000") == 30
    responses = [httpx.Response(429, headers={"Retry-After": "3"}),
                 httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": ANSWER}}]})]
    monkeypatch.setattr(httpx.AsyncClient, "send", AsyncMock(side_effect=responses))
    sleep = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep)
    ledger = ProviderGateway(tmp_path)
    api = OpenAICompatProvider("api", api_key="fake")
    ledger.set_consent(api, True)
    assert ledger.run(api, retries=1, **REQUEST).score == 5
    sleep.assert_awaited_once_with(3)
    assert [run.status for run in ledger.runs()] == ["failed", "success"]


def test_async_cancellation_interrupts_retry_after(tmp_path, monkeypatch):
    cancel = asyncio.Event()
    calls = 0

    async def send(*args, **kwargs):
        nonlocal calls
        calls += 1
        asyncio.get_running_loop().call_later(0.01, cancel.set)
        return httpx.Response(503, headers={"Retry-After": "30"})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    ledger = ProviderGateway(tmp_path)
    api = OpenAICompatProvider("api", api_key="fake")
    ledger.set_consent(api, True)
    with pytest.raises(RunCancelled):
        asyncio.run(asyncio.wait_for(ledger.run_async(api, cancel=cancel, retries=1, **REQUEST), timeout=2))
    assert calls == 1


def test_cli_tls_opt_in_and_long_partial_echo(monkeypatch):
    for key in codex._CERT_VARS:
        monkeypatch.setenv(key, "personal-path.crt")
        assert key not in codex._environment()
        assert codex._environment(trust_env=True)[key] == "personal-path.crt"
    prompt = "x" * 25_000 + "unpublished sentence" + "y" * 25_000
    stderr = b"ERROR: user text: unpublished sentence...\nERROR: model unavailable"
    result = codex._diagnostic(stderr, prompt, {})
    assert "unpublished" not in result and "model unavailable" in result
    assert "unpublished" not in codex._diagnostic(stderr, "文" * 6000 + "unpublished sentence", {})


def test_cli_oversized_output_stops_real_child(tmp_path, monkeypatch):
    script = "import sys,time; sys.stdout.buffer.write(b'x'*1000000); sys.stdout.flush(); time.sleep(15)"
    monkeypatch.setattr(codex, "_launcher", lambda _: (sys.executable, "-I", "-B", "-c", script))
    monkeypatch.setattr(codex, "_STDOUT_CAP", 1024)
    ledger = ProviderGateway(tmp_path)
    provider = CodexCLIProvider("test")
    ledger.set_consent(provider, True)
    with pytest.raises(ProviderError, match="^invalid_output$"):
        ledger.run(provider, timeout=4, **REQUEST)


def test_bounded_cleanup_when_process_wait_hangs(monkeypatch):
    class Process:
        returncode = None

        async def communicate(self, data):
            await asyncio.Event().wait()

        def kill(self):
            self.returncode = -1

        async def wait(self):
            await asyncio.Event().wait()

    monkeypatch.setattr(codex, "_CLEANUP_TIMEOUT", 0.02)
    proc = Process()

    async def check():
        task = asyncio.create_task(codex._communicate(proc, b""))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1)

    asyncio.run(check())
    assert proc.returncode == -1


@pytest.mark.skipif(os.name != "nt", reason="Windows taskkill")
def test_windows_terminates_process_tree(monkeypatch):
    class Process:
        pid = 1234
        returncode = None

        def kill(self):
            self.returncode = -1

    helper = AsyncMock()
    launch = AsyncMock(return_value=helper)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    asyncio.run(codex._kill_process_tree(Process()))
    assert launch.await_args.args[1:] == ("/PID", "1234", "/T", "/F")
    helper.wait.assert_awaited_once()
