"""Exercise the real CLI subprocess boundary with an isolated local Python child."""

import asyncio
import os
import sys

import httpx
import pytest
from pydantic import BaseModel

from paperstudio.providers import (
    AnthropicProvider, CodexCLIProvider, ConsentRequired, GeminiProvider, OllamaProvider,
    OpenAICompatProvider, ProviderError, ProviderGateway,
)
from paperstudio.providers import codex


class Verdict(BaseModel):
    score: int


REQUEST = dict(task="judge", prompt="Unpublished line α\nMore private text", schema=Verdict)


def _child(monkeypatch, script):
    # Substitute only the executable. Use real pipes, environment, exit codes,
    # temporary schema files, timeout handling and SQLite ledger.
    monkeypatch.setattr(codex, "_launcher", lambda _: (sys.executable, "-I", "-B", "-c", script))


def test_real_stderr_bounded_sanitized_and_never_persisted(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_API_KEY", "local-credential-123")
    monkeypatch.setenv("HTTPS_PROXY", "http://user:secret-host@proxy.invalid:8080")
    _child(monkeypatch, r"""
import os, sys
sys.stderr.buffer.write(b'start-of-transcript' + b'x' * 2_000_000 + b'\n')
sys.stderr.buffer.write(sys.stdin.buffer.read() + b'\n')
sys.stderr.buffer.write(os.environ['CODEX_API_KEY'].encode() + b'\n')
sys.stderr.buffer.write(os.environ['HTTPS_PROXY'].encode() + b'\n')
sys.stderr.buffer.write(b'Authorization: Bearer access-123\napi_key="secret-456"\n')
sys.stderr.buffer.write(b'sk-private987\tpassword: secret-abc\n')
sys.stderr.buffer.write(b'\xff\x1b[31mERROR: model unavailable\x1b[0m\n')
sys.exit(7)
""")
    gateway = ProviderGateway(tmp_path)
    provider = CodexCLIProvider("example", trust_env=True)
    gateway.set_consent(provider, True)
    with pytest.raises(ProviderError, match="codex_failed.*model unavailable") as failure:
        gateway.run(provider, **REQUEST)
    error = failure.value
    assert error.code == "codex_failed" and 0 < len(error.stderr) <= 768
    assert error.stderr.isprintable()
    for secret in ("start-of-transcript", "Unpublished", "private text", "local-credential",
                   "secret-host", "access-123", "secret-456", "sk-private", "secret-abc"):
        assert secret not in str(error)
    assert [run.error for run in gateway.runs()] == ["codex_failed"]
    assert "model unavailable" not in str(gateway.runs())
    assert all(b"local-credential" not in file.read_bytes() for file in tmp_path.glob("provider.sqlite3*"))


def test_cli_diagnostic_redacts_inline_secrets_and_escaped_echoes():
    stderr = (
        b'ERROR: access denied Authorization: Bearer sensitive-1\n'
        b'ERROR: invalid {"access_token": "sensitive-2", "api_key": "sensitive-3"}\n'
        b'ERROR: proxy http://name:sensitive-4@proxy.invalid/ disconnected\n'
        b'ERROR: sk-sensitive-5 CODEX_API_KEY=sensitive-6\n'
        b'ERROR: Unpublished line \\u03b1\\nMore private text\n'
        b'ERROR: sensitive-7 password=sensitive-8'
    )
    message = codex._diagnostic(stderr, REQUEST["prompt"], {"CODEX_API_KEY": "sensitive-7"})
    assert "sensitive" not in message and "Unpublished" not in message
    assert "access denied" in message and "disconnected" in message
    assert codex._diagnostic(b"model unavailable", "a", {}) == "model unavailable"


def test_cli_native_npm_bin_layout(tmp_path, monkeypatch):
    shim = tmp_path / "codex.cmd"
    native = tmp_path / "node_modules/@openai/codex-win32-x64/vendor/x86_64-pc-windows-msvc/bin/codex.exe"
    native.parent.mkdir(parents=True)
    native.touch()
    monkeypatch.setenv("PROCESSOR_ARCHITECTURE", "AMD64")
    monkeypatch.setattr(codex.shutil, "which", lambda _: str(shim))
    assert CodexCLIProvider("requested-model")._command == (str(native),)


def test_real_judge_flags_environment_consent_and_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:8080")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unrelated")
    _child(monkeypatch, r"""
import json, os, sys
args = sys.argv[1:]
assert args[0] == 'exec' and args[-1] == '-'
assert args[args.index('--sandbox') + 1] == 'read-only'
assert args[args.index('--model') + 1] == 'requested-model'
assert '--ignore-user-config' in args and 'ANTHROPIC_API_KEY' not in os.environ
assert '--web-search' not in args
overrides = [args[i+1] for i, arg in enumerate(args) if arg == '-c']
assert 'approval_policy="never"' in overrides
assert 'Unpublished' not in str(args)
assert sys.stdin.buffer.read().decode('utf-8').startswith('Unpublished')
score = 0
if 'web_search="disabled"' in overrides:
    assert 'features.shell_tool=false' in overrides and 'skills.include_instructions=false' in overrides
    score += 1
if 'HTTPS_PROXY' in os.environ:
    assert os.environ['HTTPS_PROXY'] == 'http://proxy.invalid:8080'
    assert os.environ['NO_PROXY'] == '127.0.0.1'
    score += 2
sys.stderr.write('informational output' * 50000)
print(json.dumps({'score': score}))
""")
    gateway = ProviderGateway(tmp_path)
    for score in range(4):
        provider = CodexCLIProvider("requested-model", disable_web_search=bool(score & 1),
                                    trust_env=bool(score & 2))
        with pytest.raises(ConsentRequired):
            gateway.run(provider, **REQUEST)
        gateway.set_consent(provider, True)
        assert gateway.run(provider, **REQUEST).score == score
        assert gateway.run(provider, **REQUEST).score == score
    assert [run.status for run in gateway.runs()] == ["success", "cached"] * 4


def test_real_child_rejects_search_config_without_retrying_unrestricted(tmp_path, monkeypatch):
    _child(monkeypatch, f"""
import sys
with open({str(tmp_path / "invocations")!r}, "a") as log:
    log.write("called\\n")
if 'web_search="disabled"' in sys.argv:
    sys.exit('invalid value for web_search')
print('{{"score": 5}}')
""")
    gateway = ProviderGateway(tmp_path)
    provider = CodexCLIProvider("judge", disable_web_search=True)
    gateway.set_consent(provider, True)
    with pytest.raises(ProviderError, match="invalid value for web_search"):
        gateway.run(provider, retries=2, **REQUEST)
    assert len(gateway.runs()) == 1
    assert (tmp_path / "invocations").read_text().splitlines() == ["called"]


def test_real_child_timeout_with_full_pipes(tmp_path, monkeypatch):
    _child(monkeypatch, """
import sys, time
sys.stderr.buffer.write(b'x' * 2_000_000)
time.sleep(30)
""")
    gateway = ProviderGateway(tmp_path)
    provider = CodexCLIProvider("judge")
    gateway.set_consent(provider, True)
    with pytest.raises(ProviderError, match="timeout"):
        gateway.run(provider, **{**REQUEST, "prompt": "x" * 1_000_000}, timeout=0.5)
    assert [run.error for run in gateway.runs()] == ["timeout"]


@pytest.mark.parametrize("provider_cls", [OpenAICompatProvider, AnthropicProvider, GeminiProvider])
def test_api_proxy_opt_in_and_loopback_exclusion(monkeypatch, provider_cls):
    for key in list(os.environ):
        if key.upper() in codex._PROXY_VARS | {"SSL_CERT_DIR", "SSL_CERT_FILE"}:
            monkeypatch.delenv(key)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:8080")
    observed = []

    async def inspect_request(client, request, **kwargs):
        observed.append((client.trust_env, client.follow_redirects))
        return httpx.Response(403, text="private rejection")

    monkeypatch.setattr(httpx.AsyncClient, "send", inspect_request)
    for options in ({}, {"trust_env": True}, {"trust_env": True, "base_url": "http://localhost:9000"}):
        provider = provider_cls("model", api_key="test", **options)
        with pytest.raises(ProviderError, match="^request_rejected$"):
            asyncio.run(provider._generate("test", {}, 1))
    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    with pytest.raises(ProviderError, match="^request_rejected$"):
        asyncio.run(OllamaProvider("local")._generate("test", {}, 1))
    assert observed == [(False, False), (True, False), (False, False), (False, False)]


@pytest.mark.parametrize("option", ["trust_env", "disable_web_search"])
def test_network_policy_rejects_truthy_strings(option):
    with pytest.raises(ValueError):
        CodexCLIProvider("judge", **{option: "false"})
    if option == "trust_env":
        with pytest.raises(ValueError):
            OpenAICompatProvider("judge", trust_env="false")
