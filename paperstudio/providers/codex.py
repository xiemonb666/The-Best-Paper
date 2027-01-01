"""Non-interactive Codex CLI adapter. No manuscript is passed on the command line."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import tempfile
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path

from .base import (COMPLETE_STOPS, IMAGE_MIME, ModelProvider, ProviderError, Reply,
                   finish_code, model_id, output_digest, token_counts, unique_object)


_PROXY_VARS = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}
_CERT_VARS = {"SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
              "NODE_EXTRA_CA_CERTS", "CODEX_CA_CERTIFICATE"}
_STDERR_CAP = 16 * 1024
# Optional process safety override. Successful structured output is uncapped.
_STDOUT_CAP: int | None = None
_CLEANUP_TIMEOUT = 1.0
_DIAGNOSTIC_CAP = 768
# Use TOML overrides supported by codex exec 0.174.0. Keep the temporary
# working directory and the supplied evidence independent of local tooling.
_CLOSED_BOOK_ARGS = (
    "-c", 'web_search="disabled"',
    "-c", "features.shell_tool=false",
    "-c", "features.shell_snapshot=false",
    "-c", "features.hooks=false",
    "-c", "features.multi_agent=false",
    "-c", "features.plugins=false",
    "-c", "features.apps=false",
    "-c", "features.memories=false",
    "-c", "skills.include_instructions=false",
    "-c", "skills.bundled.enabled=false",
    "-c", "project_doc_max_bytes=0",
    "-c", "mcp_servers={}",
)


def _environment(*, trust_env: bool = False) -> dict[str, str]:
    """Do not give the external agent the host application's unrelated secrets."""
    allowed = {
        "PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "WINDIR", "TEMP", "TMP", "TMPDIR",
        "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "LANG", "LC_ALL", "CODEX_HOME", "CODEX_API_KEY",
    }
    if trust_env:
        allowed.update(_PROXY_VARS | _CERT_VARS)
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


_TRUNCATION = re.compile(
    rb"""(?ix)
    \b(?:(?:(?:output|response|completion)[_ -])?truncated(?:[_ -]length)?|truncation|context[_ -]length[_ -]exceeded|
         (?:model[_ -])?context[_ -]window[_ -]exceeded)\b
    |(?:finish[_ -]?reason|done[_ -]?reason|stop[_ -]?reason|incomplete[_ -]?reason|reason)
      ["']?\s*[:=]\s*["']?(?:length|max[_ -](?:output[_ -]|completion[_ -]|new[_ -])?tokens|token[_ -]limit)\b
    |(?:max(?:imum)?[_ -](?:output[_ -]|completion[_ -]|new[_ -])?tokens?|(?:output|token)[_ -]limit)
      (?:[_ -]limit)?(?:[_ -](?:was|has[_ -]been))?[_ -](?:reached|exceeded|hit)
    |(?:hit|reached|exceeded)[_ -](?:the[_ -])?(?:max(?:imum)?[_ -](?:output[_ -])?tokens?|token[_ -]limit)
    """
)


def _truncation(stderr: bytes) -> bool:
    plain = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", stderr)
    plain = re.sub(rb"""(?i)\b(?:output[_ -])?truncated["']?\s*[:=]\s*(?:false|0)\b""", b"", plain)
    return _TRUNCATION.search(plain) is not None


async def _stderr_tail(stream: asyncio.StreamReader) -> bytes:
    """Drain even very verbose CLI transcripts without buffering them in full."""
    tail = bytearray()
    truncated = False
    while chunk := await stream.read(_STDERR_CAP):
        if not truncated:
            truncated = _truncation(bytes(tail[-512:]) + chunk)
        tail.extend(chunk)
        del tail[:-_STDERR_CAP]
    if truncated:
        # Preserve the signal even if verbose logging evicted the original
        # line. No diagnostic from this failure is forwarded to the caller.
        return b"TRUNCATED_LENGTH"
    return bytes(tail)


async def _stdout(stream: asyncio.StreamReader) -> bytes:
    output = bytearray()
    while chunk := await stream.read(64 * 1024):
        if _STDOUT_CAP is not None and len(output) + len(chunk) > _STDOUT_CAP:
            raise ProviderError("invalid_output")
        output.extend(chunk)
    return bytes(output)


async def _kill_process_tree(proc: asyncio.subprocess.Process):
    # npm and PowerShell launchers can leave the agent holding both pipes open.
    if os.name == "nt" and getattr(proc, "pid", None):
        helper = None
        try:
            async with asyncio.timeout(_CLEANUP_TIMEOUT):
                taskkill = Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"
                helper = await asyncio.create_subprocess_exec(
                    str(taskkill), "/PID", str(proc.pid), "/T", "/F",
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
                    creationflags=0x08000000,  # CREATE_NO_WINDOW
                )
                await helper.wait()
        except (OSError, KeyError, TimeoutError):
            if helper is not None and helper.returncode is None:
                with suppress(OSError):
                    helper.kill()
    if proc.returncode is None:
        with suppress(OSError):
            proc.kill()


async def _communicate(proc: asyncio.subprocess.Process, data: bytes) -> tuple[bytes, bytes]:
    async def feed():
        try:
            proc.stdin.write(data)
            await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass  # An early CLI exit may still have useful diagnostics.
        finally:
            proc.stdin.close()

    # Keep draining both pipes during cancellation. Waiting for a killed child
    # with paused stream readers can otherwise deadlock on a full pipe.
    jobs = []
    try:
        if getattr(proc, "stderr", None) is None:
            output, stderr = await proc.communicate(data)
            if _STDOUT_CAP is not None and len(output) > _STDOUT_CAP:
                raise ProviderError("invalid_output")
            return output, stderr
        jobs = [asyncio.create_task(work) for work in (_stdout(proc.stdout), _stderr_tail(proc.stderr), feed())]
        done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_EXCEPTION)
        for task in done:
            task.result()
        await proc.wait()
        return jobs[0].result(), jobs[1].result()
    finally:
        if jobs and jobs[0].done() and not jobs[0].cancelled() and jobs[0].exception() is not None:
            # An output-limit failure stopped the stdout reader. Resume draining
            # buffered bytes so asyncio can deliver EOF and close the transport.
            jobs.append(asyncio.create_task(_stderr_tail(proc.stdout)))
        if proc.returncode is None:
            await _kill_process_tree(proc)
            jobs.append(asyncio.create_task(proc.wait()))
        if jobs:
            _, remaining = await asyncio.wait(jobs, timeout=_CLEANUP_TIMEOUT)
            for task in remaining:
                task.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)


def _diagnostic(stderr: bytes, prompt: str, env: dict[str, str]) -> str:
    """Remove CLI prompt echoes, terminal markup, credentials and proxy URLs."""
    text = stderr[-_STDERR_CAP:].decode("utf-8", errors="replace")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    escaped = json.dumps(prompt, ensure_ascii=True)[1:-1] if len(prompt) <= _STDERR_CAP else None
    if escaped is None or len(escaped) > _STDERR_CAP:
        # The transcript may contain an arbitrary clipped or escaped substring
        # of the manuscript. Only publish known, fixed diagnostic phrases.
        phrases = ("model unavailable", "invalid value for web_search", "authentication failed",
                   "access denied", "rate limit", "quota exceeded", "connection refused", "timed out",
                   "certificate verify failed", "permission denied", "invalid api key")
        lower = text.lower()
        return next((phrase for phrase in phrases if phrase in lower), "")
    if len(prompt) >= 4:
        for echo in (prompt, json.dumps(prompt, ensure_ascii=False)[1:-1], escaped):
            text = text.replace(echo, "[redacted]")
    for key, value in env.items():
        if value and key.upper() in _PROXY_VARS | _CERT_VARS | {"CODEX_API_KEY", "HOME", "USERPROFILE"}:
            text = text.replace(value, "[redacted]")
    # CLI transcripts may echo multiline input with different line endings.
    lines = [line.strip() for line in text.splitlines() if line.strip() and line.strip().lstrip("> ") not in prompt]
    # Prefer CLI errors over any surrounding agent transcript.
    errors = [line for line in lines if re.search(r"(?i)\b(?:error|fatal|failed)\b", line)]
    text = " ".join(errors or lines)
    text = re.sub(r"(?i)\b(?:https?|socks5h?)://\S+", "[redacted]", text)
    text = re.sub(r"(?i)\b(?:bearer|basic)\s+\S+|\bsk-[\w-]+", "[redacted]", text)
    text = re.sub(
        r"""(?ix)\b(?:[\w-]{0,64}(?:api[_-]?key|token|password|secret)|authorization|cookie)
            ["']?\s*[:=]\s*(?:"[^"]*"|'[^']*'|[^\s,;]+)""", "[redacted]", text,
    )
    return "".join(char for char in text if char.isprintable())[-_DIAGNOSTIC_CAP:]


def _bind_identifiers(envelope: dict, active: dict[str, str]) -> bool:
    """Every supplied thread/turn ID must agree, including IDs nested in an item."""
    for name in ("thread", "turn"):
        nested = envelope.get(name)
        values = [envelope[key] for key in (f"{name}_id", f"{name}Id") if key in envelope]
        if isinstance(nested, dict) and "id" in nested:
            values.append(nested["id"])
        if "id" in envelope and envelope.get("type") in (f"{name}.started", f"{name}.completed"):
            values.append(envelope["id"])
        for value in values:
            if not isinstance(value, str) or not value.strip() or active.setdefault(name, value) != value:
                return False
    return True


def _cli_reply(output: bytes, stderr: bytes, returncode: int, prompt: str, env: dict[str, str],
               *, closed_book: bool = False) -> Reply:
    """Read a single Codex turn. A failed or unfinished event stream is never raw JSON."""
    stderr = stderr or b""
    truncated = _truncation(stderr)
    invalid = False
    completed = False
    active: dict[str, str] = {}
    thread_seen = turn_seen = crossed_turn = False
    reasons = set()
    model = text = None
    usage = {}
    try:
        raw = output.decode("utf-8")
    except UnicodeDecodeError:
        raw = ""
        invalid = True
    # A compatible launcher may emit only the final structured object on
    # success. Preserve that protocol without treating an event as a result.
    try:
        single = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        single = None
    kind = single.get("type") if isinstance(single, dict) else None
    legacy = isinstance(single, dict) and not (
        isinstance(kind, str) and (kind == "error" or kind.startswith(("thread.", "turn.", "item.", "response.")))
    )
    if legacy:
        text = raw
        truncated |= single.get("truncated") is True or any(
            single.get(key) == "TRUNCATED_LENGTH" for key in ("code", "error", "type", "status", "finish_reason")
        )
    else:
        for line in raw.split("\n"):
            if not line.strip():
                continue
            try:
                event = json.loads(line, object_pairs_hook=unique_object)
            except (ValueError, RecursionError):
                invalid = True
                continue
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                invalid = True
                continue
            kind = event["type"]
            if completed or kind in {"error", "turn.failed", "response.failed", "response.incomplete"}:
                invalid = True
            # Native exec may omit turn IDs. Starts still delimit turns, even
            # when an unfinished turn or its successor has no identifier.
            if kind == "thread.started":
                crossed_turn |= thread_seen or turn_seen
                thread_seen = True
            if kind == "turn.started":
                crossed_turn |= turn_seen
            if kind.startswith(("turn.", "item.", "response.")):
                turn_seen = True
            item = event.get("item")
            if closed_book and kind.startswith("item.") and (
                not isinstance(item, dict) or item.get("type") not in ("agent_message", "reasoning", "todo_list")
            ):
                invalid = True
            if kind == "item.completed" and isinstance(item, dict) and item.get("type") == "agent_message":
                text = item.get("text")
                if not isinstance(text, str) or not text.strip():
                    invalid = True
            if kind in {"turn.completed", "turn.failed"}:
                completed = kind == "turn.completed"
                usage = event.get("usage", {})
                if event.get("status", "completed") != "completed" or event.get("error") is not None:
                    invalid = True
            envelopes = [event]
            for obj in envelopes:
                for key in ("item", "thread", "turn", "response", "error", "incomplete_details", "usage"):
                    if isinstance(obj.get(key), dict):
                        envelopes.append(obj[key])
                crossed_turn |= not _bind_identifiers(obj, active)
                model = model_id(obj.get("model")) or model
                truncated |= obj.get("truncated") is True
                if obj.get("incomplete_details") is not None or obj.get("truncated"):
                    invalid = True
                for key in ("finish_reason", "finishReason", "stop_reason", "done_reason", "native_finish_reason"):
                    if key in obj:
                        reason = finish_code(obj[key])
                        truncated |= reason == "length"
                        reasons.add(reason)
                        invalid |= reason not in COMPLETE_STOPS
                if any(finish_code(obj.get(key)) == "length" for key in ("code", "reason", "type", "error", "status")):
                    truncated = True
                if kind in {"turn.failed", "error", "response.failed", "response.incomplete"}:
                    truncated |= _truncation(str(obj.get("message", "")).encode("utf-8", "replace"))
            if crossed_turn:
                invalid = True
                text = None

    inputs, outputs, total, invalid_usage = token_counts(usage)
    invalid |= invalid_usage or len(reasons) > 1
    if truncated or returncode or invalid or not (legacy or completed) or not text:
        code = "TRUNCATED_LENGTH" if truncated else ("codex_failed" if returncode else "invalid_response")
        raise ProviderError(code, stderr=_diagnostic(stderr, prompt, env) if code == "codex_failed" else "",
                            input_tokens=inputs, output_tokens=outputs, total_tokens=total,
                            returned_model=model, output_sha256=output_digest(text))
    return Reply(text, inputs, outputs, total, "cli_exit_0" if legacy else "turn.completed", model)


def _launcher(executable: str) -> tuple[str, ...]:
    """Prefer the native binary or npm's JS entry point over shell shims."""
    path = shutil.which(executable)
    if not path and executable == "codex":
        path = shutil.which("codex.cmd") or shutil.which("codex.ps1")
        if not path and os.getenv("APPDATA"):
            npm = Path(os.environ["APPDATA"]) / "npm"
            # Python 3.11 on Windows can skip .ps1 if absent from PATHEXT.
            path = next((str(p) for p in (npm / "codex.cmd", npm / "codex.ps1") if os.path.isfile(p)), None)
    elif not path and Path(executable).suffix.lower() == ".ps1" and os.path.isfile(executable):
        path = executable
    if not path:
        return ()
    shim = Path(path).absolute()
    suffix = shim.suffix.lower()
    if suffix in (".cmd", ".ps1"):
        package = shim.parent / "node_modules" / "@openai" / "codex"
        # Prefer the bundled native executable, so cancellation stops the
        # actual agent instead of just a JavaScript parent process.
        arch = {"AMD64": ("x64", "x86_64"), "ARM64": ("arm64", "aarch64")}.get(
            os.getenv("PROCESSOR_ARCHITECTURE", "").upper()
        )
        if arch:
            npm_arch, target = arch
            dependency = f"codex-win32-{npm_arch}"
            for root in (package, package / "node_modules" / "@openai" / dependency,
                         package.parent / dependency):
                vendor = root / "vendor" / f"{target}-pc-windows-msvc"
                for folder in ("bin", "codex"):
                    native = vendor / folder / "codex.exe"
                    if os.path.isfile(native):
                        return (str(native),)
        entry = package / "bin" / "codex.js"
        node = shutil.which(str(shim.parent / "node.exe")) or shutil.which("node")
        if node and os.path.isfile(entry):
            return node, str(entry)
        if suffix == ".ps1":
            powershell = shutil.which("pwsh") or shutil.which("powershell")
            if not powershell:
                return ()
            return powershell, "-NoProfile", "-NonInteractive", "-File", str(shim)
        # Windows may pass a .cmd file to cmd.exe internally. All remaining
        # arguments are fixed literals or a validated, shell-safe model ID.
        if any(char in str(shim) for char in '&|^%!<>"\r\n'):
            return ()
    return (str(shim),)


@dataclass(frozen=True)
class CodexCLIProvider(ModelProvider):
    """Disable built-in search for closed-book judging. Model inference is still external.

    A rejected configuration fails the request without an unrestricted retry.
    """

    executable: str = "codex"
    trust_env: bool = field(default=False, kw_only=True)
    disable_web_search: bool = field(default=False, kw_only=True)
    _command: tuple[str, ...] = field(init=False, repr=False)
    name = "codex_cli"
    tier = "EXTERNAL_CLI"
    disclosure = ("Runs an external Codex agent and sends text, optional images and schema to its model. "
                  "Consumes account quota. Read-only execution does not prevent file reads.")

    def __post_init__(self):
        super().__post_init__()
        if type(self.trust_env) is not bool or type(self.disable_web_search) is not bool:
            raise ValueError("network options must be booleans")
        object.__setattr__(self, "_command", _launcher(self.executable))

    @property
    def endpoint(self) -> str:
        return self._command[-1] if self._command else self.executable

    def _model_args(self) -> tuple[str, ...]:
        return "--ignore-user-config", "--model", self.model

    async def _generate(self, prompt: str, schema: dict, timeout: float, *,
                        images: tuple[Path, ...] = ()) -> Reply:
        if not self._command:
            raise ProviderError("codex_unavailable")
        with tempfile.TemporaryDirectory(prefix="paperstudio-") as directory:
            path = Path(directory) / "schema.json"
            path.write_text(json.dumps(schema), encoding="utf-8")
            image_args = []
            for index, image in enumerate(images):
                suffix = image.suffix.lower()
                if suffix not in IMAGE_MIME or not image.is_file():
                    continue
                target = Path(directory) / f"img_{index}{suffix}"
                shutil.copyfile(image, target)
                image_args.extend(("--image", target.name))
            env = _environment(trust_env=self.trust_env)
            search_args = _CLOSED_BOOK_ARGS if self.disable_web_search else ()
            payload = prompt.encode("utf-8")
            proc = await asyncio.create_subprocess_exec(
                *self._command, "exec", "--sandbox", "read-only", "--ephemeral",
                "--skip-git-repo-check", "--json", "-c", 'approval_policy="never"', *search_args, *self._model_args(),
                *image_args, "--output-schema", path.name, "-", cwd=directory, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env,
            )
            output, stderr = await _communicate(proc, payload)
            return _cli_reply(output, stderr, proc.returncode, prompt, env, closed_book=self.disable_web_search)
