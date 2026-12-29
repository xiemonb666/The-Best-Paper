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
_STDERR_CAP = 16 * 1024
_DIAGNOSTIC_CAP = 768


def _environment(*, trust_env: bool = False) -> dict[str, str]:
    """Do not give the external agent the host application's unrelated secrets."""
    allowed = {
        "PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "WINDIR", "TEMP", "TMP", "TMPDIR",
        "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "LANG", "LC_ALL", "CODEX_HOME", "CODEX_API_KEY",
    }
    if trust_env:
        allowed.update(_PROXY_VARS)
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


async def _stderr_tail(stream: asyncio.StreamReader) -> bytes:
    """Drain even very verbose CLI transcripts without buffering them in full."""
    tail = bytearray()
    while chunk := await stream.read(_STDERR_CAP):
        tail.extend(chunk)
        del tail[:-_STDERR_CAP]
    return bytes(tail)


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
    io = None
    try:
        if getattr(proc, "stderr", None) is None:
            return await proc.communicate(data)
        io = asyncio.gather(proc.stdout.read(), _stderr_tail(proc.stderr), feed())
        output, stderr, _ = await asyncio.shield(io)
        await proc.wait()
        return output, stderr
    finally:
        if proc.returncode is None:
            with suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
        if io is not None and not io.done():
            await io


def _diagnostic(stderr: bytes, prompt: str, env: dict[str, str]) -> str:
    """Remove CLI prompt echoes, terminal markup, credentials and proxy URLs."""
    text = stderr[-_STDERR_CAP:].decode("utf-8", errors="replace")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    if 4 <= len(prompt) <= _STDERR_CAP:
        for echo in (prompt, json.dumps(prompt, ensure_ascii=False)[1:-1],
                     json.dumps(prompt, ensure_ascii=True)[1:-1]):
            text = text.replace(echo, "[redacted]")
    for key, value in env.items():
        if value and key.upper() in _PROXY_VARS | {"CODEX_API_KEY", "HOME", "USERPROFILE"}:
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
            return Reply(output.decode("utf-8"))
