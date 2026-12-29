"""Non-interactive Codex CLI adapter. No manuscript is passed on the command line."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .base import IMAGE_MIME, ModelProvider, ProviderError, Reply


def _environment() -> dict[str, str]:
    """Do not give the external agent the host application's unrelated secrets."""
    allowed = {
        "PATH", "PATHEXT", "SYSTEMROOT", "COMSPEC", "WINDIR", "TEMP", "TMP", "TMPDIR",
        "APPDATA", "LOCALAPPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "HOME",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "LANG", "LC_ALL", "CODEX_HOME", "CODEX_API_KEY",
    }
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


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
                native = root / "vendor" / f"{target}-pc-windows-msvc" / "codex" / "codex.exe"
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
    executable: str = "codex"
    _command: tuple[str, ...] = field(init=False, repr=False)
    name = "codex_cli"
    tier = "EXTERNAL_CLI"
    disclosure = ("Runs an external Codex agent and sends text, optional images and schema to its model. "
                  "Consumes account quota. Read-only execution does not prevent file reads.")

    def __post_init__(self):
        super().__post_init__()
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
            proc = await asyncio.create_subprocess_exec(
                *self._command, "exec", "--sandbox", "read-only", "--ephemeral",
                "--skip-git-repo-check", "--ignore-user-config", "--model", self.model,
                *image_args, "--output-schema", path.name, "-", cwd=directory, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, env=_environment(),
            )
            try:
                output, _ = await proc.communicate(prompt.encode("utf-8"))
            finally:
                if proc.returncode is None:
                    try:
                        proc.kill()
                    except ProcessLookupError:
                        pass
                    await proc.wait()
            if proc.returncode:
                raise ProviderError("codex_failed")
            return Reply(output.decode("utf-8"))
