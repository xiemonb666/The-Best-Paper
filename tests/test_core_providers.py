"""Synthetic data only. No network access, CLI agents or account credentials."""

import asyncio
import base64
import json
import sqlite3
import threading
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from paperstudio.providers import (
    AnthropicProvider, Budget, BudgetExceeded, CodexCLIProvider, ConsentRequired,
    GeminiProvider, OfflineProvider, OllamaProvider, OpenAICompatProvider,
    ProviderError, ProviderGateway, Reply, RunCancelled,
)
from paperstudio.providers import codex


class Result(BaseModel):
    count: int


class OtherResult(BaseModel):
    count: int
    flag: bool = False


REQUEST = dict(task="check", prompt="Synthetic manuscript ☃", schema=Result)
ANSWER = '{"count":2}'


@pytest.fixture(autouse=True)
def no_real_requests(monkeypatch):
    async def blocked(*args, **kwargs):
        pytest.fail("unexpected external call")
    monkeypatch.setattr(httpx.AsyncClient, "send", blocked)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", blocked)


def test_offline_strict_validation_and_isolation(tmp_path):
    gateway = ProviderGateway(tmp_path, budget=Budget(max_requests=0, max_cost_usd=0))
    offline = OfflineProvider()
    assert gateway.run(offline, **{**REQUEST, "prompt": ANSWER}) == Result(count=2)
    for bad in ['{"count":"2"}', '{"count":2, "extra":1}', "secret prompt", '{"count":9,"count":2}']:
        with pytest.raises(ProviderError, match="invalid_output"):
            gateway.run(offline, **{**REQUEST, "prompt": bad})
    assert all("secret" not in r.model_dump_json() for r in gateway.runs())
    assert [r.status for r in gateway.runs()] == ["success"] + ["failed"] * 4
    assert not (tmp_path / "project.sqlite3").exists()


def test_consent_revocation_and_cache_survive_restart(tmp_path, monkeypatch):
    calls = []

    async def generate(self, prompt, schema, timeout):
        calls.append(prompt)
        return Reply(ANSWER, 22, 8)

    monkeypatch.setattr(OpenAICompatProvider, "_generate", generate)
    provider = OpenAICompatProvider("m", input_usd_per_million=1, output_usd_per_million=2)
    gateway = ProviderGateway(tmp_path)
    with pytest.raises(ConsentRequired):
        gateway.run(provider, **REQUEST)
    with pytest.raises(TypeError):
        gateway.set_consent(provider, "false")
    consent = gateway.set_consent(provider, True)
    for other in (OpenAICompatProvider("x"), OpenAICompatProvider("m", base_url="https://example.org"),
                  AnthropicProvider("m")):
        with pytest.raises(ConsentRequired):
            gateway.run(other, **REQUEST)
    assert calls == []
    assert gateway.run(provider, **REQUEST) == Result(count=2)
    gateway = ProviderGateway(tmp_path)
    assert gateway.run(provider, **REQUEST) == Result(count=2)
    assert len(calls) == 1
    a, b = gateway.runs()
    assert a.consent == b.consent == consent.id
    assert a.usage["cost_usd"] == pytest.approx(38e-6)
    assert b.status == "cached" and b.usage["cost_usd"] == 0
    for change in (dict(task="other"), dict(prompt_version="2"), dict(schema=OtherResult),
                   dict(prompt="changed")):
        gateway.run(provider, **{**REQUEST, **change})
    assert len(calls) == 5
    gateway.set_consent(provider, False)
    gateway = ProviderGateway(tmp_path)
    with pytest.raises(ConsentRequired):
        gateway.run(provider, **REQUEST)
    assert [c.granted for c in gateway.consents()] == [True, False]
    assert len(calls) == 5
    assert REQUEST["prompt"] not in str(gateway.runs())
    with sqlite3.connect(gateway.path) as db:
        db.execute("UPDATE cache SET result=?", ('{"count":"2"}',))
    gateway.set_consent(provider, True)
    with pytest.raises(ProviderError, match="invalid_output"):
        gateway.run(provider, **REQUEST)


def test_budget_is_per_attempt_and_fail_closed(tmp_path, monkeypatch):
    gateway = ProviderGateway(tmp_path, budget=Budget(max_cost_usd=0.001))
    p = OpenAICompatProvider("m")
    gateway.set_consent(p, True)
    with pytest.raises(BudgetExceeded, match="price_unknown"):
        gateway.run(p, **REQUEST)
    p = OpenAICompatProvider("m", input_usd_per_million=1, output_usd_per_million=1)
    with pytest.raises(BudgetExceeded, match="cost_limit"):
        gateway.run(p, **REQUEST)
    gateway = ProviderGateway(tmp_path, budget=Budget(max_tokens=1))
    with pytest.raises(BudgetExceeded, match="token_limit"):
        gateway.run(p, **REQUEST)
    cli = CodexCLIProvider("m")
    gateway.set_consent(cli, True)
    with pytest.raises(BudgetExceeded, match="cli_usage_unbounded"):
        gateway.run(cli, **REQUEST)
    assert not gateway.runs()

    async def fail(*args):
        raise httpx.ConnectError("secret")

    monkeypatch.setattr(OpenAICompatProvider, "_generate", fail)
    gateway = ProviderGateway(tmp_path, budget=Budget(max_requests=1))
    with pytest.raises(BudgetExceeded, match="request_limit"):
        gateway.run(p, **REQUEST, retries=1)
    assert len(gateway.runs()) == 1
    assert gateway.runs()[0].usage["estimated"] == 1


def test_concurrent_reservations_and_cancel(tmp_path, monkeypatch):
    started = asyncio.Event()
    stopped = threading.Event()
    cancel = threading.Event()

    async def sleep(*args):
        started.set()
        try:
            await asyncio.sleep(30)
        finally:
            stopped.set()

    monkeypatch.setattr(OpenAICompatProvider, "_generate", sleep)
    gateway = ProviderGateway(tmp_path, budget=Budget(max_requests=1))
    provider = OpenAICompatProvider("m")
    gateway.set_consent(provider, True)

    async def check():
        first = asyncio.create_task(gateway.run_async(provider, **REQUEST, cancel=cancel))
        await asyncio.wait_for(started.wait(), timeout=1)
        other = ProviderGateway(tmp_path, budget=Budget(max_requests=1))
        with pytest.raises(BudgetExceeded):
            await other.run_async(provider, **REQUEST)
        cancel.set()
        with pytest.raises(RunCancelled):
            await first
        assert stopped.is_set()
        with pytest.raises(RunCancelled):
            await gateway.run_async(provider, **REQUEST, cancel=cancel)

    asyncio.run(check())
    assert [r.status for r in gateway.runs()] == ["cancelled"]
    with pytest.raises(ProviderError, match="timeout"):
        ProviderGateway(tmp_path).run(provider, **REQUEST, timeout=0.03)
    assert gateway.runs()[-1].error == "timeout"


@pytest.mark.parametrize("provider,suffix,key_header,body", [
    (OpenAICompatProvider("m", api_key="key"), "/v1/chat/completions", "authorization",
     {"choices": [{"finish_reason": "stop", "message": {"content": ANSWER}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}),
    (OpenAICompatProvider("m", api_key="key", base_url="https://api.deepseek.com"),
     "/chat/completions", "authorization",
     {"choices": [{"finish_reason": "stop", "message": {"content": ANSWER}}], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}),
    (AnthropicProvider("m", api_key="key"), "/v1/messages", "x-api-key",
     {"stop_reason": "end_turn", "content": [{"type": "text", "text": ANSWER}], "usage": {"input_tokens": 3, "output_tokens": 2}}),
    (GeminiProvider("m", api_key="key"), "/v1beta/models/m:generateContent", "x-goog-api-key",
     {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": ANSWER}]}}],
      "usageMetadata": {"promptTokenCount": 3, "candidatesTokenCount": 1, "thoughtsTokenCount": 1}}),
])
def test_http_wiring_and_retries(tmp_path, monkeypatch, provider, suffix, key_header, body):
    requests = []

    async def send(client, request, **kwargs):
        requests.append(request)
        assert not client.trust_env and not client.follow_redirects
        return httpx.Response(429 if len(requests) == 1 else 200, json=body)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    gateway = ProviderGateway(tmp_path)
    gateway.set_consent(provider, True)
    assert gateway.run(provider, retries=1, **REQUEST) == Result(count=2)
    assert len(requests) == 2
    request = requests[-1]
    assert request.url.path == suffix and request.headers[key_header].endswith("key")
    assert not request.url.query and "api_key=" not in repr(provider)
    assert "count" in request.content.decode()
    if request.url.host == "api.deepseek.com":
        assert json.loads(request.content)["response_format"] == {"type": "json_object"}
    assert gateway.runs()[-1].usage["total_tokens"] == 5
    payload = json.loads(request.content)
    if provider.name == "gemini":
        assert payload["contents"][0]["parts"] == [{"text": REQUEST["prompt"]}]
    else:
        assert isinstance(payload["messages"][0]["content"], str)

    image = tmp_path / "private.jpg"
    image.write_bytes(b"\xff\xd8\xffprivate-figure")
    encoded = base64.b64encode(image.read_bytes()).decode()
    assert gateway.run(provider, images=[image], **REQUEST) == Result(count=2)
    payload = json.loads(requests[-1].content)
    if provider.name == "gemini":
        assert payload["contents"][0]["parts"][1] == {"inlineData": {"mimeType": "image/jpeg", "data": encoded}}
    else:
        text, block = payload["messages"][0]["content"]
        assert REQUEST["prompt"] in text["text"]
        if provider.name == "anthropic":
            assert block == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": encoded}}
        else:
            assert block == {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + encoded}}


def test_ollama_images_only_after_preflight(tmp_path, monkeypatch):
    image = tmp_path / "plot.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\nplot")
    calls = []

    async def send(client, request, **kwargs):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={"model_info": {"local": True}} if len(calls) == 1 else {"done": True, "done_reason": "stop", "response": ANSWER})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    provider = OllamaProvider("local")
    gateway = ProviderGateway(tmp_path)
    gateway.set_consent(provider, True)
    assert gateway.run(provider, images=[str(image)], **REQUEST) == Result(count=2)
    assert calls[0] == {"model": "local"}
    assert calls[1]["images"] == [base64.b64encode(image.read_bytes()).decode()]


def test_codex_images_private_content_cache_and_cleanup(tmp_path, monkeypatch):
    monkeypatch.setattr(codex.shutil, "which", lambda _: str(tmp_path / "codex.exe"))
    provider = CodexCLIProvider("test")
    gateway = ProviderGateway(tmp_path)
    image = tmp_path / "sensitive & %NAME%.PNG"
    other = tmp_path / "other.jpeg"
    ignored = tmp_path / "unrelated.txt"
    image.write_bytes(b"\x89PNG\r\n\x1a\nprivate-figure-A")
    other.write_bytes(b"\xff\xd8\xffsecond-image")
    ignored.write_bytes(b"not for upload")
    inputs = [str(image), ignored, tmp_path / "missing.jpg", other]
    with pytest.raises(ConsentRequired):
        gateway.run(provider, images=inputs, **REQUEST)
    gateway.set_consent(provider, True)
    directories = []

    class Process:
        returncode = 0

        async def communicate(self, data):
            return ANSWER.encode(), b""

    async def fake_exec(*args, **kwargs):
        directory = Path(kwargs["cwd"])
        directories.append(directory)
        assert "shell" not in kwargs and image.name not in str(args)
        files = [args[i + 1] for i, arg in enumerate(args) if arg == "--image"]
        assert files == ["img_0.png", "img_1.jpeg"]
        assert [(directory / name).read_bytes() for name in files] == [image.read_bytes(), other.read_bytes()]
        return Process()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    gateway.run(provider, images=inputs, **REQUEST)
    asyncio.run(gateway.run_async(provider, images=inputs, **REQUEST))
    image.write_bytes(b"\x89PNG\r\n\x1a\nprivate-figure-B")
    gateway.run(provider, images=inputs, **REQUEST)
    assert len(directories) == 2 and not any(path.exists() for path in directories)
    first, cached, changed = gateway.runs()
    assert cached.status == "cached"
    assert first.input_sha256 == cached.input_sha256 != changed.input_sha256
    with sqlite3.connect(gateway.path) as db:
        logs = "".join(row[0] for row in db.execute("SELECT data FROM runs"))
    assert "private-figure" not in logs and image.name not in logs
    assert base64.b64encode(image.read_bytes()).decode() not in logs


def test_no_key_or_error_leaks(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sensitive")
    custom = OpenAICompatProvider("m", base_url="https://other.invalid/v1")
    gateway = ProviderGateway(tmp_path)
    gateway.set_consent(custom, True)
    with pytest.raises(ProviderError, match="missing_api_key"):
        gateway.run(custom, **REQUEST)
    with pytest.raises(ValueError):
        OpenAICompatProvider("m", base_url="https://sensitive@example.net")
    with pytest.raises(ValueError):
        OpenAICompatProvider("m", base_url="http://example.net")
    provider = OpenAICompatProvider("m")
    gateway.set_consent(provider, True)

    async def send(client, request, **kwargs):
        assert request.headers["authorization"] == "Bearer sensitive"
        return httpx.Response(302, headers={"Location": "https://other.invalid"}, text="sensitive")

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with pytest.raises(ProviderError, match="request_rejected"):
        gateway.run(provider, **REQUEST)

    async def sensitive(*args):
        raise ProviderError("sensitive")

    monkeypatch.setattr(OpenAICompatProvider, "_generate", sensitive)
    with pytest.raises(ProviderError, match="provider_failed"):
        gateway.run(provider, **REQUEST)
    assert "sensitive" not in str(gateway.runs()) + str(gateway.consents())


def test_ollama_preflight_does_not_send_text_to_remote_alias(tmp_path, monkeypatch):
    for url in ("https://example.org", "http://localhost.evil", "http://127.0.0.1/api"):
        with pytest.raises(ValueError):
            OllamaProvider("m", base_url=url)
    with pytest.raises(ValueError):
        OllamaProvider("m:cloud")
    provider = OllamaProvider("m", base_url="http://localhost:11434")
    gateway = ProviderGateway(tmp_path)
    gateway.set_consent(provider, True)
    monkeypatch.delenv("OLLAMA_NO_CLOUD", raising=False)
    with pytest.raises(ProviderError, match="ollama_cloud_not_disabled"):
        gateway.run(provider, **REQUEST)
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    requests = []
    metadata = {"model_info": {"format": "gguf"}, "remote_host": "example.org"}

    async def send(client, request, **kwargs):
        requests.append(request)
        assert request.url.host == "127.0.0.1"
        return httpx.Response(200, json=metadata if request.url.path == "/api/show" else {"done": True, "done_reason": "stop", "response": ANSWER})

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    with pytest.raises(ProviderError, match="local_model_unverified"):
        gateway.run(provider, **REQUEST)
    assert len(requests) == 1 and json.loads(requests[0].content) == {"model": "m"}
    metadata.pop("remote_host")
    assert gateway.run(provider, **REQUEST) == Result(count=2)
    assert requests[-1].url.path == "/api/generate"


@pytest.mark.parametrize("suffix", [".cmd", ".ps1"])
def test_codex_windows_shims_and_private_stdin(tmp_path, monkeypatch, suffix):
    shim = tmp_path / "local npm" / ("codex" + suffix)
    shim.parent.mkdir()
    shim.touch()
    binaries = {"codex" + suffix: str(shim), "powershell": "powershell.exe"}
    monkeypatch.setattr(codex.shutil, "which", binaries.get)
    provider = CodexCLIProvider("example-model")
    assert provider.endpoint == str(shim)
    assert ("-File" in provider._command) == (suffix == ".ps1")
    gateway = ProviderGateway(tmp_path)
    with pytest.raises(ConsentRequired, match="quota"):
        gateway.run(provider, **REQUEST)
    gateway.set_consent(provider, True)
    invocations = []

    class Process:
        returncode = 0

        async def communicate(self, data):
            assert data == REQUEST["prompt"].encode("utf-8")
            return ANSWER.encode(), b""

    async def fake_exec(*args, **kwargs):
        invocations.append((args, kwargs))
        path = Path(kwargs["cwd"]) / args[-2]
        assert json.loads(path.read_text())["additionalProperties"] is False
        return Process()

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sensitive")
    assert gateway.run(provider, **REQUEST) == Result(count=2)
    args, kwargs = invocations[0]
    assert args[-3:] == ("--output-schema", "schema.json", "-")
    assert args[args.index("exec"):args.index("exec") + 5] == (
        "exec", "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check")
    assert "shell" not in kwargs and REQUEST["prompt"] not in str(args)
    assert "ANTHROPIC_API_KEY" not in kwargs["env"]
    assert not Path(kwargs["cwd"]).exists()
    entry = shim.parent / "node_modules/@openai/codex/bin/codex.js"
    entry.parent.mkdir(parents=True)
    entry.touch()
    binaries["node"] = "node.exe"
    assert CodexCLIProvider("m")._command == ("node.exe", str(entry))
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    native = entry.parent.parent / "vendor/x86_64-pc-windows-msvc/codex/codex.exe"
    native.parent.mkdir(parents=True)
    native.touch()
    assert CodexCLIProvider("m")._command == (str(native),)
    with pytest.raises(ValueError):
        CodexCLIProvider("m & echo unsafe")


def test_cli_missing_or_timed_out_never_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setattr(codex.shutil, "which", lambda _: None)
    gateway = ProviderGateway(tmp_path)
    provider = CodexCLIProvider("m")
    gateway.set_consent(provider, True)
    with pytest.raises(ProviderError, match="codex_unavailable"):
        gateway.run(provider, **REQUEST)

    shim = tmp_path / "npm" / "codex.cmd"
    shim.parent.mkdir()
    shim.touch()
    provider = CodexCLIProvider("m")
    assert provider.endpoint == str(shim)
    with pytest.raises(ConsentRequired):
        gateway.run(provider, **REQUEST)
    gateway.set_consent(provider, True)

    class Process:
        returncode = None

        async def communicate(self, data):
            await asyncio.sleep(10)

        def kill(self):
            self.returncode = -1

        async def wait(self):
            return self.returncode

    proc = Process()

    async def fake_exec(*args, **kwargs):
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_exec)
    with pytest.raises(ProviderError, match="timeout"):
        gateway.run(provider, **REQUEST, timeout=0.05)
    assert proc.returncode == -1
    assert [r.error for r in gateway.runs()] == ["codex_unavailable", "timeout"]
