"""Byte-preserving export and standalone recovery of a manuscript snapshot."""

from __future__ import annotations

import difflib
import json
import ntpath
import os
import re
import shutil
import stat
import subprocess
import tempfile
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from paperstudio.models import ExportResult, PatchOp, ProjectState, ValidationReport

if TYPE_CHECKING:
    from paperstudio.patch import PatchResult


_DIFF = "changes.diff"
_REVERSE = "reverse.json"


def _reserved(name: str) -> bool:
    if hasattr(ntpath, "isreserved"):  # Python 3.13+
        return ntpath.isreserved(name)
    return PureWindowsPath(name).is_reserved()


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    path: str
    original_sha256: str
    merged_sha256: str


class _Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1]
    files: list[_File]
    snapshot_sha256: str
    selected_ids: list[str]
    reverse_ops: list[PatchOp]


def _snapshot_hash(files: list[_File]) -> str:
    # Per-file checks alone cannot detect a dropped unedited asset or a rename.
    index = sorted((f.id, f.path, f.original_sha256) for f in files)
    return sha256(json.dumps(index, separators=(",", ":")).encode()).hexdigest()


def _paths(files: list[_File]) -> dict[str, Path]:
    """Check both POSIX and Windows semantics, even when restoring on POSIX."""
    paths: dict[str, Path] = {}
    names = {_DIFF, _REVERSE}
    for file in files:
        parts = file.path.split("/")
        if any(
            part in ("", ".", "..") or part.endswith((" ", "."))
            or any(c in '<>:"\\|?*' or ord(c) < 32 for c in part)
            or _reserved(part)
            for part in parts
        ):
            raise ValueError(f"Unsafe source path: {file.path!r}")
        key = file.path.casefold()
        if not file.id or file.id in paths or key in names:
            raise ValueError(f"Duplicate source ID or reserved path: {file.path!r}")
        paths[file.id] = Path(*parts)
        names.add(key)
    if not paths or any(
        parent.as_posix().casefold() in names
        for path in paths.values() for parent in path.parents
    ):
        raise ValueError("Empty or conflicting source tree")
    return paths


def _check_links(path: Path) -> None:
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"Refusing linked path: {item}")


def _destination(output_dir: str | Path) -> Path:
    path = Path(output_dir).absolute()
    _check_links(path)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise FileExistsError(f"Output must be a new or empty directory: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def _publish(tree: Path, target: Path) -> None:
    """Publish a verified sibling tree. Never replace an existing file."""
    _destination(target)
    if not target.exists():
        tree.rename(target)
        return
    # Preserve the ownership and permissions of an existing empty directory.
    # The reverse manifest is published last so incomplete copies cannot restore.
    for source in sorted(tree.rglob("*"), key=lambda path: path == tree / _REVERSE):
        if source.is_file():
            destination = target / source.relative_to(tree)
            data = source.read_bytes()
            _write(destination, data)
            if _read(destination) != data:
                raise OSError(f"Output verification failed: {destination}")


def _read(path: Path) -> bytes:
    _check_links(path)
    if not path.is_file():
        raise ValueError(f"Expected an exported file: {path}")
    return path.read_bytes()


def _recover(tree: Path) -> tuple[dict[str, Path], dict[str, bytes], dict[str, bytes]]:
    from paperstudio.patch import apply_reverse

    manifest = _Manifest.model_validate_json(_read(tree / _REVERSE))
    paths = _paths(manifest.files)
    if _snapshot_hash(manifest.files) != manifest.snapshot_sha256:
        raise ValueError("Original file inventory SHA-256 mismatch")
    merged = {key: _read(tree / path) for key, path in paths.items()}
    for file in manifest.files:
        if sha256(merged[file.id]).hexdigest() != file.merged_sha256:
            raise ValueError(f"Exported SHA-256 mismatch: {file.path}")
    originals = apply_reverse(merged.copy(), manifest.reverse_ops)
    if originals.keys() != paths.keys():
        raise ValueError("Reverse patch changed the file set")
    for file in manifest.files:
        if sha256(originals[file.id]).hexdigest() != file.original_sha256:
            raise ValueError(f"Original SHA-256 mismatch: {file.path}")
    return paths, merged, originals


def restore_export(export_dir: str | Path, output_dir: str | Path) -> dict[str, bytes]:
    """Replay reverse.json without a database. Check all hashes before publishing."""
    source = Path(export_dir).absolute()
    paths, _, originals = _recover(source)
    target = _destination(output_dir)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        tree = Path(tmp) / "original"
        for key, path in paths.items():
            _write(tree / path, originals[key])
            if _read(tree / path) != originals[key]:
                raise OSError(f"Restored file verification failed: {path}")
        _publish(tree, target)
    return originals


def _diff(name: str, before: bytes, after: bytes) -> bytes:
    if before == after:
        return b""
    path = name.encode("utf-8")
    lines = difflib.diff_bytes(
        difflib.unified_diff, BytesIO(before).readlines(), BytesIO(after).readlines(),
        fromfile=b"a/" + path, tofile=b"b/" + path,
    )
    # difflib omits the marker required for final lines without a newline.
    return b"".join(
        line if line.endswith(b"\n") else line + b"\n\\ No newline at end of file\n"
        for line in lines
    )


def _latexmk_safe(cwd: Path, entrypoint: Path) -> bool:
    # latexmk interpolates names into commands internally. Keep batch files,
    # Perl modules, prior build metadata and RC files out of its search path.
    extensions = {
        ".tex", ".ltx", ".sty", ".cls", ".clo", ".bst", ".bib", ".bbl", ".bbx",
        ".cbx", ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg", ".gif", ".webp",
        ".tikz", ".pgf", ".csv", ".dat", ".tsv", ".txt", ".md", ".markdown",
    }
    if entrypoint.suffix.lower() != ".tex" or not (cwd / entrypoint).is_file():
        return False
    for path in cwd.rglob("*"):
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", path.name):
            return False
        if path.is_file() and path.suffix.lower() not in extensions:
            return False
    return True


def compile_latex_to_pdf(
    files: dict[str, bytes], paths: dict[str, Path], entrypoint: Path, out_pdf: Path, *,
    allow_network_bundle: bool = False,
) -> tuple[str, str]:
    """Build from verified relative paths, never in the source or export tree."""
    checked = _paths([_File(id=key, path=path.as_posix(), original_sha256="", merged_sha256="")
                      for key, path in paths.items()])
    if files.keys() != checked.keys() or entrypoint not in checked.values():
        raise ValueError("Missing entrypoint or mismatched source inventory")
    _check_links(out_pdf.absolute())
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp)
        for key, path in checked.items():
            _write(tree / path, files[key])
        return _compile(tree, entrypoint, out_pdf=out_pdf, allow_network_bundle=allow_network_bundle)


def _compile(tree: Path, entrypoint: Path, *, out_pdf: Path | None = None,
             allow_network_bundle: bool = False) -> tuple[str, str]:
    """Opt-in verification for trusted manuscripts only. This is not an OS sandbox."""
    # Avoid implicit Windows batch wrappers and latexmk's project-supplied Perl.
    suffix = ".exe" if os.name == "nt" else ""
    for name in ("tectonic", "pdflatex", "latexmk"):
        engine = shutil.which(name + suffix)
        if not engine and name == "tectonic":
            local = Path.home() / ".local" / "bin" / (name + suffix)
            if local.is_file() and os.access(local, os.X_OK):
                engine = str(local)
        if engine:
            if not Path(engine).is_absolute() or Path(engine).name.lower() != name + suffix:
                return "compiler_unavailable", "Refusing an unsafe compiler path or wrapper."
            break
    else:
        return "compiler_unavailable", "No local Tectonic, pdflatex or latexmk found."
    env = {key: os.environ[key] for key in (
        "PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT",
        "WINDIR", "TEMP", "TMP", "LANG", "XDG_CACHE_HOME",
    ) if key in os.environ}
    env.update(openin_any="p", openout_any="p", shell_escape="f", MKTEXPK="0",
               MKTEXTFM="0", MKTEXFMT="0", TECTONIC_UNTRUSTED_MODE="1")
    try:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
            cwd = Path(tmp) / "src"
            shutil.copytree(tree, cwd, ignore=shutil.ignore_patterns(_DIFF, _REVERSE))
            out = cwd / "paperstudio-build" if name == "latexmk" else Path(tmp) / "build"
            out.mkdir()
            if name == "tectonic":
                flags = ["--untrusted", "--outdir", str(out)]
                if not allow_network_bundle:
                    flags.insert(0, "--only-cached")
                # XeTeX lacks the pdfTeX primitive. Strip standalone assignments
                # only in the disposable copy, preserving the original line count.
                for source in cwd.rglob("*.tex"):
                    raw = source.read_bytes()
                    cleaned = re.sub(rb"(?m)^([ \t]*)\\pdfoutput[ \t]*=[ \t]*1[ \t]*(?=%|\r?$)",
                                     rb"\1% stripped for xetex/tectonic", raw)
                    if cleaned != raw:
                        source.write_bytes(cleaned)
            elif name == "latexmk":
                if not _latexmk_safe(cwd, entrypoint):
                    return "failed", "Unsafe or unsupported input name for latexmk."
                # Only fixed code and flags enter latexmk's Perl configuration.
                # An attempted index build fails locally without invoking makeindex.
                policy = (
                    "sub paperstudio_refuse { return 1; } "
                    "$makeindex = 'internal paperstudio_refuse %S'; "
                    "$allow_switch = 0; $allow_subdir_creation = 0; @cus_dep_list = ();"
                )
                env["PATH"] = os.pathsep.join(
                    p for p in env.get("PATH", "").split(os.pathsep) if Path(p).is_absolute()
                )
                env["NoDefaultCurrentDirectoryInExePath"] = "1"
                # The pdfLaTeX alias can be absent even with pdfTeX installed.
                pdftex = shutil.which("pdftex" + suffix)
                if pdftex and (not Path(pdftex).is_absolute()
                               or Path(pdftex).name.lower() != "pdftex" + suffix):
                    return "compiler_unavailable", "Refusing an unsafe pdfTeX wrapper."
                backend = (f"pdftex{suffix} -fmt=pdflatex -progname=pdflatex" if pdftex
                           else f"pdflatex{suffix}")
                if suffix or "miktex" in (pdftex or engine).lower():
                    backend += " --disable-installer"
                flags = [
                    "-norc", "-pdf", "-bibtex-", "-use-make-", "-e", policy,
                    f"-pdflatex={backend} %O -no-shell-escape "
                    "-no-parse-first-line -halt-on-error -interaction=nonstopmode %S",
                    f"-outdir={out.name}",
                ]
            else:
                version = subprocess.run(
                    [engine, "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                    cwd=cwd, env=env, timeout=5, check=True, shell=False,
                )
                if b"miktex" in version.stdout.lower():
                    flags = ["--disable-installer", "--disable-write18", "--dont-parse-first-line"]
                else:
                    flags = ["-no-shell-escape", "-no-parse-first-line"]
                flags += ["-halt-on-error", "-interaction=nonstopmode", f"-output-directory={out}"]
            run = subprocess.run(
                [engine, *flags, "./" + entrypoint.as_posix()], stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, cwd=cwd, env=env, timeout=60, shell=False,
            )
            log.seek(max(0, log.tell() - 16384))
            tail = log.read().decode("utf-8", "replace")
            pdf = out / entrypoint.with_suffix(".pdf").name
            if run.returncode or not pdf.is_file() or not pdf.stat().st_size:
                return "failed", tail or "Compiler produced no PDF."
            if out_pdf is not None:
                data = _read(pdf)
                if not data.startswith(b"%PDF-"):
                    return "failed", "Compiler output is not a PDF."
                out_pdf.parent.mkdir(parents=True, exist_ok=True)
                out_pdf.write_bytes(data)
            return "compiled", tail
    except subprocess.TimeoutExpired:
        return "timeout", "Local TeX compilation timed out."
    except (OSError, subprocess.CalledProcessError) as exc:
        return "failed", str(exc)


def _combine(first: ValidationReport, second: ValidationReport) -> ValidationReport:
    checks = first.checks + [check for check in second.checks if check not in first.checks]
    statuses = {first.status, second.status, *(check.status for check in checks)}
    status = next(s for s in ("BLOCK", "WARN", "PASS") if s in statuses)
    change = first.change_class
    if change == "EQUIVALENT" or second.change_class == "UNSUPPORTED_DRIFT":
        change = second.change_class
    return first.model_copy(update={"status": status, "checks": checks, "change_class": change})


def export_files(
    state: ProjectState, originals: dict[str, bytes], result: PatchResult,
    output_dir: str | Path, *, validation: ValidationReport, compile_tex: bool = False,
) -> ExportResult:
    """Export the exact validated merge. Enable TeX only for trusted input."""
    from paperstudio.guard import validate_structure

    if validation.status == "BLOCK" or any(c.status == "BLOCK" for c in validation.checks):
        return ExportResult(success=False, output_dir=str(output_dir),
                            validation=validation.model_copy(update={"status": "BLOCK"}))
    decided = {p.id for p in state.proposals if p.status in ("accept", "custom")}
    if not result.selected_ids <= decided:
        raise ValueError("Cannot export undecided or rejected proposals")
    merged = result.merged
    if originals.keys() != merged.keys() or originals.keys() != {f.id for f in state.files}:
        raise ValueError("Source, merged and metadata file sets must match")
    files = []
    for file in state.files:
        before, after = originals[file.id], merged[file.id]
        if len(before) != file.size_bytes or sha256(before).hexdigest() != file.sha256:
            raise ValueError(f"Stale original: {file.path}")
        if (file.read_only or file.encoding is None) and before != after:
            raise ValueError(f"Read-only file changed: {file.path}")
        files.append(_File(id=file.id, path=file.path, original_sha256=file.sha256,
                           merged_sha256=sha256(after).hexdigest()))
    paths = _paths(files)
    manifest = _Manifest(version=1, files=files, snapshot_sha256=_snapshot_hash(files),
                         selected_ids=sorted(result.selected_ids), reverse_ops=result.reverse_ops)
    target = _destination(output_dir)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        tree = Path(tmp) / "export"
        for key, path in paths.items():
            _write(tree / path, merged[key])
        _write(tree / _DIFF, b"".join(
            _diff(f.path, originals[f.id], merged[f.id]) for f in files
        ))
        _write(tree / _REVERSE, manifest.model_dump_json(indent=2).encode("utf-8"))
        saved_paths, saved, recovered = _recover(tree)
        if saved_paths != paths or saved != merged or recovered != originals:
            raise ValueError("Export failed byte-exact round-trip verification")
        report = _combine(validation, validate_structure(state, originals, saved))
        if report.status == "BLOCK":
            return ExportResult(success=False, output_dir=str(target), validation=report)
        status, log = "not_requested", ""
        warnings = list(result.warnings)
        if compile_tex:
            if state.project.format != "latex":
                status = "not_applicable"
            else:
                entry = Path(state.project.entrypoint)
                if entry not in paths.values():
                    raise ValueError("LaTeX entrypoint missing from exported files")
                status, log = _compile(tree, entry)
                if status != "compiled":
                    warnings.append(f"TeX verification: {status}")
        _publish(tree, target)
    return ExportResult(
        success=True, output_dir=str(target), diff_path=str(target / _DIFF),
        reverse_path=str(target / _REVERSE), validation=report, compiler_status=status,
        compiler_log=log, files=[f.path for f in files], warnings=warnings,
    )
