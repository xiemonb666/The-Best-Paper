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

from .base import IMAGE_MIME, ModelProvider, ProviderError, Reply


_PROXY_VARS = {"HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"}
_CERT_VARS = {"SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE",
              "NODE_EXTRA_CA_CERTS", "CODEX_CA_CERTIFICATE"}
_STDERR_CAP = 16 * 1024
# Optional process safety override. Successful structured output is uncapped.
_STDOUT_CAP: int | None = None
_CLEANUP_TIMEOUT = 1.0
_DIAGNOSTIC_CAP = 768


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


async def _stderr_tail(stream: asyncio.StreamReader) -> bytes:
    """Drain even very verbose CLI transcripts without buffering them in full."""
    tail = bytearray()
    while chunk := await stream.read(_STDERR_CAP):
        tail.extend(chunk)
        del tail[:-_STDERR_CAP]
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
        phrases = ("model unavailable", "unexpected argument --web-search", "authentication failed",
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

    A CLI lacking --web-search fails the request instead of retrying with search enabled.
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
            search_args = ("--web-search", "disabled") if self.disable_web_search else ()
            payload = prompt.encode("utf-8")
            proc = await asyncio.create_subprocess_exec(
                *self._command, "exec", "--sandbox", "read-only", "--ephemeral",
                "--skip-git-repo-check", "--ignore-user-config", *search_args, "--model", self.model,
                *image_args, "--output-schema", path.name, "-", cwd=directory, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env,
            )
            output, stderr = await _communicate(proc, payload)
            if proc.returncode:
                raise ProviderError("codex_failed", stderr=_diagnostic(stderr or b"", prompt, env))
            try:
                return Reply(output.decode("utf-8"))
            except UnicodeDecodeError:
                raise ProviderError("invalid_output") from None
