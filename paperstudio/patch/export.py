"""Byte-preserving export and standalone recovery of a manuscript snapshot."""

from __future__ import annotations

import difflib
import json
import ntpath
import os
import posixpath
import re
import shutil
import stat
import subprocess
import tempfile
import unicodedata
import zipfile
from collections.abc import Iterable
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath
from typing import TYPE_CHECKING, BinaryIO, Literal
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel, ConfigDict, Field

from paperstudio.models import ExportResult, PatchOp, ProjectState, ValidationReport
from .engine import apply_patches, is_comparison

if TYPE_CHECKING:
    from paperstudio.ingest._tex_scope import ScopeResult
    from paperstudio.patch import PatchResult


_DIFF = "changes.diff"
_REVERSE = "reverse.json"
_MANUSCRIPT_EXTENSIONS = {".tex", ".ltx", ".md", ".markdown", ".txt"}
# TeX can read text helpers and data files with \input regardless of suffix.
# The publication scanner consumes this same list for byline checks.
PUBLIC_TEXT_EXTENSIONS = _MANUSCRIPT_EXTENSIONS | {
    ".bib", ".bst", ".bbl", ".bbx", ".cbx", ".lbx", ".sty", ".cls", ".clo", ".def",
    ".cfg", ".inc", ".pdf_tex", ".tikz", ".pgf", ".eps", ".svg", ".csv", ".tsv", ".dat",
}
_PUBLIC_EXTENSIONS = PUBLIC_TEXT_EXTENSIONS | {
    ".png", ".jpg", ".jpeg", ".tiff", ".tif", ".pdf", ".gif", ".webp",
}


def anonymous_source_suffix(path: str | Path) -> str:
    """Classify member names identically during selection and recursive scanning."""
    return Path(unicodedata.normalize("NFKC", str(path)).casefold()).suffix


def anonymous_source_allowed(path: str) -> bool:
    """Allow manuscript inputs only. Generated publication files have separate rules."""
    name = unicodedata.normalize("NFKC", path).casefold()
    parts = name.split("/")
    if any(not part or part.startswith(".") or part.endswith((".", " ", ".paperproject"))
           or part in {"comparison", "original_manuscript", "private_audit", "artifacts", "snapshots"}
           or any(c in '<>:"\\|?*' or ord(c) < 32 for c in part) or _reserved(part)
           for part in parts):
        return False
    return anonymous_source_suffix(parts[-1]) in _PUBLIC_EXTENSIONS


def _check_anonymous_payload(data: bytes) -> None:
    """Reject disguised containers and generated reports even with an allowed suffix."""
    from paperstudio.release.anonymity import ExportLeak

    prefix = data[:4096].replace(b"\0", b"").lstrip(b"\xef\xbb\xbf\xff\xfe \t\n\r").lower()
    if (prefix.startswith((b"<!doctype html", b"<html", b"diff --git ", b"--- a/"))
            or prefix.startswith(b"{") and re.search(rb'"reverse_ops"\s*:', data.replace(b"\0", b""))
            or data.startswith((b"\x1f\x8b", b"PK\x03\x04")) or zipfile.is_zipfile(BytesIO(data))):
        raise ExportLeak("Anonymous export contains a disallowed source type", reason="UNSAFE_MEMBER")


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
    version: Literal[1, 2]
    files: list[_File]
    snapshot_sha256: str
    selected_ids: list[str]
    reverse_ops: list[PatchOp]
    directories: list[str] = Field(default_factory=list)


def _snapshot_hash(files: list[_File]) -> str:
    # Per-file checks alone cannot detect a dropped unedited asset or a rename.
    index = sorted((f.id, f.path, f.original_sha256) for f in files)
    return sha256(json.dumps(index, separators=(",", ":")).encode()).hexdigest()


def _paths(files: list[_File]) -> dict[str, Path]:
    return validated_source_paths((file.id, file.path) for file in files)


def validated_source_paths(entries: Iterable[tuple[str, str]], *,
                           directories: Iterable[str] = ()) -> dict[str, Path]:
    """Check both POSIX and Windows semantics, even when restoring on POSIX."""
    paths: dict[str, Path] = {}
    names = {_DIFF, _REVERSE, "export_manifest.json"}
    folders: dict[str, str] = {}

    def check(name: str, *, directory: bool = False) -> Path:
        parts = name.split("/")
        if any(
            part in ("", ".", "..") or part.endswith((" ", "."))
            or any(c in '<>:"\\|?*' or ord(c) < 32 for c in part)
            or _reserved(part)
            for part in parts
        ):
            raise ValueError(f"Unsafe source path: {name!r}")
        # WindowsPath equality folds case. Compare the original component
        # spellings so a pair of distinct POSIX directories cannot collapse.
        for end in range(1, len(parts) + int(directory)):
            parent = "/".join(parts[:end])
            if folders.setdefault(parent.casefold(), parent) != parent:
                raise ValueError(f"AMBIGUOUS_PATH: conflicting directory spelling: {parent!r}")
        return Path(*parts)

    for fid, name in entries:
        path = check(name)
        key = name.casefold()
        if not fid or fid in paths or key in names:
            raise ValueError(f"Duplicate source ID or reserved path: {name!r}")
        paths[fid] = path
        names.add(key)
    for directory in directories:
        check(directory, directory=True)
    if not paths or not names.isdisjoint(folders):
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


def _write_pdf(path: Path, data: bytes) -> None:
    """Replace an existing preview only once the new PDF is fully written."""
    _check_links(path.absolute())
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    staged = Path(stream.name)
    try:
        with stream:
            stream.write(data)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _pdf_path(entry: Path, paths: Iterable[Path]) -> Path:
    # Reserve a separate directory, including on case-insensitive filesystems.
    roots = {path.parts[0].casefold() for path in paths}
    folder = "compiled"
    suffix = 1
    while folder in roots:
        suffix += 1
        folder = f"compiled-{suffix}"
    return Path(folder) / entry.with_suffix(".pdf").name


def _publish(tree: Path, target: Path) -> None:
    """Publish the entire verified tree in one rename, including for empty targets."""
    _destination(target)
    # POSIX can atomically replace an empty directory. Windows cannot, so
    # remove *only* an empty directory and reinstate it on a failed rename.
    # In either case a concurrent writer that added a file prevents replacement.
    removed = False
    if target.exists():
        mode = stat.S_IMODE(target.stat().st_mode)
        if os.name == "nt":
            target.rmdir()
            removed = True
        else:
            tree.chmod(mode)
    try:
        tree.rename(target)
    except BaseException:
        if removed and not target.exists():
            target.mkdir(mode=mode, exist_ok=True)
        raise


def _read(path: Path) -> bytes:
    _check_links(path)
    if not path.is_file():
        raise ValueError(f"Expected an exported file: {path}")
    return path.read_bytes()


def _recover(tree: Path, manifest: _Manifest | None = None) -> tuple[dict[str, Path], dict[str, bytes], dict[str, bytes]]:
    from paperstudio.patch import apply_reverse

    manifest = manifest or _Manifest.model_validate_json(_read(tree / _REVERSE))
    paths = validated_source_paths(((f.id, f.path) for f in manifest.files),
                                   directories=manifest.directories)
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
    has_inventory = (source / "EXPORT_MANIFEST.json").exists()
    if has_inventory:
        from paperstudio.release.package import verify_export_tree
        receipt = verify_export_tree(source)
        if receipt["export_mode"] != "private_audit":
            raise ValueError("Anonymous exports cannot be restored. Use a private_audit export.")
    manifest = _Manifest.model_validate_json(_read(source / _REVERSE))
    if manifest.version == 2 and not has_inventory:
        raise ValueError("Missing export file inventory")
    paths, _, originals = _recover(source, manifest)
    target = _destination(output_dir)
    # Move the staging directory itself. No cleanup operation remains after
    # successful publication that could turn a committed restore into a failure.
    tree = Path(tempfile.mkdtemp(dir=target.parent, prefix=".restore-"))
    try:
        for directory in manifest.directories:
            (tree / directory).mkdir(parents=True, exist_ok=True)
        for key, path in paths.items():
            _write(tree / path, originals[key])
            if _read(tree / path) != originals[key]:
                raise OSError(f"Restored file verification failed: {path}")
        _publish(tree, target)
    except BaseException:
        shutil.rmtree(tree)
        raise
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


def _latexmk_safe_path(path: Path, *, is_file: bool = True) -> bool:
    # latexmk interpolates names into commands internally. Keep batch files,
    # Perl modules, prior build metadata and RC files out of its search path.
    extensions = {
        ".tex", ".ltx", ".sty", ".cls", ".clo", ".bst", ".bib", ".bbl", ".bbx",
        ".cbx", ".png", ".jpg", ".jpeg", ".pdf", ".eps", ".svg", ".gif", ".webp",
        ".tikz", ".pgf", ".csv", ".dat", ".tsv", ".txt", ".md", ".markdown",
    }
    return ((not is_file or path.suffix.lower() in extensions)
            and all(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part) for part in path.parts))


def _latexmk_safe(cwd: Path, entrypoint: Path) -> bool:
    return (entrypoint.suffix.lower() == ".tex" and (cwd / entrypoint).is_file()
            and all(_latexmk_safe_path(path.relative_to(cwd), is_file=path.is_file())
                    for path in cwd.rglob("*")))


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


def _executable(name: str) -> str | None:
    """Reject implicit Windows batch wrappers and project-relative commands."""
    suffix = ".exe" if os.name == "nt" else ""
    engine = shutil.which(name + suffix)
    if not engine and suffix:
        # A newly installed MiKTeX may not yet be in the parent process's
        # PATH. shutil.which can also miss quoted entries with spaces.
        path = os.environ.get("PATH", "")
        directories = _search_path(path) if '"' in path else []
        if name in {"pdflatex", "pdftex", "latexmk", "bibtex", "biber"}:
            roots = [Path.home() / "AppData/Local/Programs"]
            if local := os.environ.get("LOCALAPPDATA"):
                roots.append(Path(local) / "Programs")
            roots.extend(Path(os.environ[key]) for key in ("ProgramFiles", "ProgramFiles(x86)")
                         if os.environ.get(key))
            directories.extend(str(root / "MiKTeX/miktex/bin" / architecture)
                               for root in dict.fromkeys(roots) if root.is_absolute()
                               for architecture in ("x64", ""))
        for directory in directories:
            candidate = Path(directory) / (name + suffix)
            if candidate.is_file() and os.access(candidate, os.X_OK):
                engine = str(candidate)
                break
    if not engine and name == "tectonic":
        local = Path.home() / ".local" / "bin" / (name + suffix)
        if local.is_file() and os.access(local, os.X_OK):
            engine = str(local)
    if engine and (not Path(engine).is_absolute() or Path(engine).name.lower() != name + suffix):
        raise ValueError(f"Refusing an unsafe {name} path or wrapper.")
    return engine


def detect_tex_compilers() -> dict[str, str]:
    """Return the same safe compiler paths used by the actual build, in fallback order."""
    found = {}
    for name in ("tectonic", "pdflatex", "latexmk"):
        try:
            executable = _executable(name)
        except ValueError:
            continue
        if executable:
            found[name] = executable
    return found


def _search_path(value: str) -> list[str]:
    paths = (item.strip().strip('"') for item in value.split(os.pathsep))
    return [item for item in paths if Path(item).is_absolute()]


_UNRESOLVED = re.compile(
    rb"undefined (?:references?|citations?)\b|(?:citation|reference)\b[^\r\n]{0,512}\bundefined"
    rb"|rerun to get cross-references right|please \(re\)run (?:biber|bibtex)"
    rb"|I didn't find a database entry for|^No file [^\r\n]{1,255}\.bbl\.",
    re.I | re.M,
)


def _reference_warning(log: BinaryIO) -> str:
    """Scan the whole log, including warnings preceding a long diagnostic tail."""
    overlap = b""
    while chunk := log.read(65536):
        data = overlap + chunk
        if match := _UNRESOLVED.search(data):
            return match[0].decode("utf-8", "replace")
        overlap = data[-1024:]
    return ""


def compile_log_tail(log: str, limit: int) -> str:
    """Keep diagnostic line starts, allowing one short overlap at the cutoff."""
    if len(log) <= limit:
        return log
    cut = len(log) - limit
    start = log.rfind("\n", 0, cut) + 1
    if cut - start <= 256:
        return log[start:]
    # Avoid returning an arbitrarily large line. Prefer subsequent complete
    # lines, or show the beginning of an oversized final diagnostic.
    end = log.find("\n", cut)
    if end >= 0 and log[end + 1:].strip():
        return log[end + 1:]
    return log[start:start + limit - 1] + "…"


def _compile(tree: Path, entrypoint: Path, *, out_pdf: Path | None = None,
             allow_network_bundle: bool = False, allow_latexmk: bool = True) -> tuple[str, str]:
    """Opt-in verification for trusted manuscripts only. This is not an OS sandbox."""
    attempts = []
    status = "compiler_unavailable"
    for name in ("tectonic", "pdflatex", "latexmk"):
        try:
            engine = _executable(name)
        except ValueError as exc:
            attempts.append(str(exc))
            continue
        if not engine:
            continue
        if name == "latexmk" and not allow_latexmk:
            attempts.append("Unsafe or unsupported input name for latexmk.")
            status = "failed"
            continue
        status, log = _compile_with(
            tree, entrypoint, name, engine, out_pdf, allow_network_bundle,
        )
        attempts.append(f"{name} ({status})\n{compile_log_tail(log, 8000)}")
        if status == "compiled":
            break
    return status, "\n".join(attempts) or "No local Tectonic, pdflatex or latexmk found."


def _compile_with(tree: Path, entrypoint: Path, name: str, engine: str,
                  out_pdf: Path | None, allow_network_bundle: bool) -> tuple[str, str]:
    # Each attempt gets a pristine tree, including the original pdfTeX directives.
    suffix = ".exe" if os.name == "nt" else ""
    env = {key: os.environ[key] for key in (
        "PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT",
        "WINDIR", "TEMP", "TMP", "LANG", "XDG_CACHE_HOME",
    ) if key in os.environ}
    env.update(openin_any="p", openout_any="p", shell_escape="f", MKTEXPK="0",
               MKTEXTFM="0", MKTEXFMT="0", TECTONIC_UNTRUSTED_MODE="1",
               SOURCE_DATE_EPOCH="1700000000", FORCE_SOURCE_DATE="1")
    try:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryFile() as log:
            cwd = Path(tmp) / "src"
            shutil.copytree(tree, cwd, ignore=shutil.ignore_patterns(_DIFF, _REVERSE))
            # A job named dir/paper.tex will still ask for paper.bbl. Make a
            # shipped bibliography beside the entrypoint visible from cwd.
            shipped = cwd / entrypoint.with_suffix(".bbl")
            root_bbl = cwd / shipped.name
            if shipped.is_file() and shipped != root_bbl:
                shutil.copyfile(shipped, root_bbl)
            out = cwd / "paperstudio-build" if name == "latexmk" else Path(tmp) / "build"
            out.mkdir()
            if name == "tectonic":
                flags = ["--untrusted", "--keep-logs", "--outdir", str(out)]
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
                env["NoDefaultCurrentDirectoryInExePath"] = "1"
                # The pdfLaTeX alias can be absent even with pdfTeX installed.
                pdftex = _executable("pdftex")
                paths = [str(Path(pdftex or engine).parent), *_search_path(env.get("PATH", ""))]
                env["PATH"] = os.pathsep.join(dict.fromkeys(paths))
                backend = (f"pdftex{suffix} -fmt=pdflatex -progname=pdflatex" if pdftex
                           else f"pdflatex{suffix}")
                if "miktex" in (pdftex or engine).lower():
                    backend += " --disable-installer --disable-write18 --dont-parse-first-line"
                else:
                    backend += " -no-shell-escape -no-parse-first-line"
                flags = [
                    "-norc", "-pdf", "-bibtex-", "-use-make-", "-e", policy,
                    f"-pdflatex={backend} %O -halt-on-error -interaction=nonstopmode %S",
                    f"-outdir={out.name}",
                ]
            else:
                version = subprocess.run(
                    [engine, "--version"], stdin=subprocess.DEVNULL, capture_output=True,
                    cwd=cwd, env=env, timeout=5, check=True, shell=False,
                )
                banner = (version.stdout or b"") + (version.stderr or b"")
                miktex = b"miktex" in banner.lower() or "miktex" in engine.lower()
                if miktex:
                    flags = ["--disable-installer", "--disable-write18", "--dont-parse-first-line"]
                else:
                    flags = ["-no-shell-escape", "-no-parse-first-line"]
                flags += ["-halt-on-error", "-interaction=nonstopmode", f"-output-directory={out}"]

            def run(argv: list[str], workdir: Path, environ: dict[str, str]) -> tuple[int, str]:
                log.seek(0)
                log.truncate()
                result = subprocess.run(
                    argv, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    cwd=workdir, env=environ, timeout=60, shell=False,
                )
                size = log.tell()
                log.seek(max(0, size - 16385))
                if size > 16384:
                    log.readline()  # Discard a partial UTF-8 line, including its newline.
                    if log.tell() == size:
                        log.seek(0)  # A single very long line still has a useful start.
                return result.returncode, log.read(16384).decode("utf-8", "replace")

            pdf = out / entrypoint.with_suffix(".pdf").name
            tex_log = pdf.with_suffix(".log")
            for index in range(3 if name == "pdflatex" else 1):
                # A successful exit alone must not publish a prior pass's PDF.
                pdf.unlink(missing_ok=True)
                tex_log.unlink(missing_ok=True)
                code, tail = run([engine, *flags, "./" + entrypoint.as_posix()], cwd, env)
                if code:
                    return "failed", tail or f"{name} exited with status {code}."
                if name == "pdflatex" and index == 0:
                    aux = pdf.with_suffix(".aux")
                    bcf = pdf.with_suffix(".bcf")
                    if not bcf.is_file() and not (
                        aux.is_file() and re.search(rb"(?m)^\s*\\bibdata\{", _read(aux))
                    ):
                        continue
                    # Camera-ready submissions can ship a finished .bbl without a database.
                    if root_bbl.is_file() and _read(root_bbl).strip() and not any(cwd.rglob("*.bib")):
                        continue
                    tool = "Biber" if bcf.is_file() else "BibTeX"
                    program = _executable(tool.lower())
                    if not program:
                        return "failed", f"{tool} is required by the manuscript but unavailable."
                    # Run beside the generated .aux, with source-relative styles/databases
                    # and the distribution's default search paths (trailing separator).
                    roots = dict.fromkeys((cwd, cwd / entrypoint.parent))
                    inputs = os.pathsep.join(map(str, roots)) + os.pathsep
                    if tool == "Biber":
                        if re.search(rb"<(?:bcf:)?datasource\b[^>]*>\s*(?:https?|ftp)://",
                                     _read(bcf), re.I):
                            return "failed", "Remote Biber data sources are not supported."
                        args = ["--noconf", "./" + bcf.name]
                    else:
                        args = ["--disable-installer"] if miktex else []
                        args.append("./" + aux.name)
                    code, tail = run([program, *args], out,
                                     dict(env, BIBINPUTS=inputs, BSTINPUTS=inputs))
                    log.seek(0)
                    warning = _reference_warning(log)
                    bbl = pdf.with_suffix(".bbl")
                    if code or warning or not bbl.is_file() or not _read(bbl).strip():
                        return "failed", f"{tool} failed: {warning or tail or 'no bibliography'}"
            # A clean retained log cannot clear a final console-only warning.
            log.seek(0)
            warning = _reference_warning(log)
            for path in (tex_log, pdf.with_suffix(".blg")):
                if path.is_file():
                    _check_links(path)
                    with path.open("rb") as stream:
                        warning = warning or _reference_warning(stream)
            if warning:
                return "failed", f"Unresolved LaTeX references: {warning}"
            if not pdf.is_file():
                return "failed", tail or "Compiler produced no PDF."
            data = _read(pdf)
            if not data.startswith(b"%PDF-"):
                return "failed", "Compiler output is not a PDF."
            if out_pdf is not None:
                _write_pdf(out_pdf, data)
            return "compiled", tail
    except subprocess.TimeoutExpired:
        return "timeout", "Local TeX compilation timed out."
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        return "failed", str(exc)


def _combine(first: ValidationReport, second: ValidationReport) -> ValidationReport:
    checks = first.checks + [check for check in second.checks if check not in first.checks]
    statuses = {first.status, second.status, *(check.status for check in checks)}
    status = next(s for s in ("BLOCK", "WARN", "PASS") if s in statuses)
    change = first.change_class
    if change == "EQUIVALENT" or second.change_class == "UNSUPPORTED_DRIFT":
        change = second.change_class
    return first.model_copy(update={"status": status, "checks": checks, "change_class": change})


_TEX_HELPER = re.compile(r"\\(usepackage|RequirePackage|documentclass|LoadClass)(?:WithOptions)?(?![A-Za-z@])")


def _anonymous_tex_scope(entry: str, sources: dict[str, bytes]) -> tuple[ScopeResult, set[str]]:
    """Follow active inputs in the sealed compilation snapshot, including nonstandard suffixes."""
    from paperstudio.ingest._tex_scope import analyze_tex
    from paperstudio.ingest.latex import _group

    folded = {path.casefold(): path for path in sources}
    entry_dir = posixpath.dirname(entry)
    consumed = set()

    def lookup(name: str, parent: str) -> tuple[str, bytes] | None:
        # Resolve only existing snapshot keys. Never consult a host path.
        bases = dict.fromkeys((entry_dir if parent else "", posixpath.dirname(parent), ""))
        suffixes = ("",) if posixpath.splitext(name)[1] else (".tex", "", ".ltx")
        for base in bases:
            for suffix in suffixes:
                candidate = posixpath.normpath(posixpath.join(base, name + suffix))
                if path := folded.get(candidate.casefold()):
                    consumed.add(path)
                    return path, sources[path]
        return None

    scope = analyze_tex(entry, sources, input_lookup=lookup)
    # Package and class bodies are outside the manuscript projection but
    # their own active \input calls can contribute to a reviewed rendering.
    pending = [(entry, scope.projection)]
    seen = set()
    while pending:
        parent, text = pending.pop()
        for cmd in _TEX_HELPER.finditer(text):
            option = _group(text, cmd.end(), "[")
            group = _group(text, option[1] if option else cmd.end())
            if not group:
                continue
            suffix = ".sty" if "package" in cmd[1].lower() else ".cls"
            for name in group[0].split(","):
                target = lookup(name.strip() + suffix, parent)
                if target and target[0] not in seen:
                    seen.add(target[0])
                    helper = analyze_tex(target[0], sources, input_lookup=lookup)
                    pending.append((target[0], helper.projection))
    return scope, consumed


def _anonymous_paths(state: ProjectState, paths: dict[str, Path], *,
                     sources: dict[str, bytes] | None = None) -> dict[str, Path]:
    """Do not release unrelated drafts or notes collected by a directory snapshot."""
    from paperstudio.release.anonymity import ExportLeak

    active = {node.anchor.source_file_id for node in state.nodes}
    active.update(f.id for f in state.files if f.occurrence_ids)
    entry = state.project.entrypoint
    referenced = {entry}
    consumed = set()
    # Referenced PDF figures must be distinguished from a previous rendering
    # of the entire manuscript. A single-source tree needs no second TeX walk.
    need_references = any(
        p.as_posix() != entry and anonymous_source_suffix(p) in _MANUSCRIPT_EXTENSIONS | {".pdf"}
        for p in paths.values()
    )
    if sources and len(sources) > 1 and state.project.format == "latex":
        scope, consumed = _anonymous_tex_scope(entry, sources)
        # An accepted edit can remove a previously active include. In that
        # case the old occurrence IDs no longer authorize its publication.
        active.clear()
        referenced.update(scope.occurrences)
        referenced.update(asset.path for asset in scope.assets if asset.path)
    elif sources and need_references and state.project.format == "markdown":
        for node in state.nodes:
            for link in node.metadata.get("links", []):
                if not isinstance(link, str) or link.encode() not in sources.get(entry, b""):
                    continue
                try:
                    url = urlsplit(link)
                except ValueError:
                    continue
                if not url.scheme and not url.netloc:
                    referenced.add((Path(entry).parent / unquote(url.path)).as_posix())
    allowed = {
        key: path for key, path in paths.items()
        if anonymous_source_allowed(path.as_posix())
        and (path.as_posix() in referenced
             or anonymous_source_suffix(path) != ".pdf"
             and (anonymous_source_suffix(path) not in _MANUSCRIPT_EXTENSIONS or key in active))
    }
    if not any(path.as_posix() == state.project.entrypoint for path in allowed.values()):
        raise ExportLeak("Anonymous export requires a public manuscript entrypoint", reason="UNSAFE_MEMBER")
    if sources and consumed:
        from paperstudio.release.anonymity import scan_export_bytes

        # The reviewed PDF may already have been rendered from the full
        # snapshot. Removing a helper cannot undo its effect on that PDF.
        staged_text = {p.as_posix() for p in allowed.values() if anonymous_source_suffix(p) in PUBLIC_TEXT_EXTENSIONS}
        for path in sorted(consumed - staged_text):
            scan_export_bytes(sources[path], name="input.tex", project_dir=state.project.project_dir, publication=True)
    return allowed


def _verify_anonymous_members(tree: Path, expected: set[Path]) -> None:
    """Only known source members, an optional rendered PDF and the receipt may leave staging."""
    from paperstudio.release.anonymity import ExportLeak

    members = {p.as_posix() for p in expected}
    members.update(d.as_posix() for p in expected for d in p.parents if d.parts)
    if {p.relative_to(tree).as_posix() for p in tree.rglob("*")} != members:
        raise ExportLeak("Unexpected anonymous export inventory", reason="UNSAFE_MEMBER")


def export_files(
    state: ProjectState, originals: dict[str, bytes], result: PatchResult,
    output_dir: str | Path, *, validation: ValidationReport, compile_tex: bool = False,
    export_mode: Literal["anonymous", "private_audit"] = "anonymous", finalize: bool = True,
) -> ExportResult:
    """Export the exact validated merge. Enable TeX only for trusted input."""
    from paperstudio.guard import validate_structure
    from paperstudio.manuscript.binding import bind_tree
    from paperstudio.release.anonymity import scan_export_tree, validate_export_mode
    from paperstudio.release.package import EXPORT_MANIFEST, finalize_export_tree
    from paperstudio.storage.snapshot import revised_snapshot

    validate_export_mode(export_mode)
    if validation.status == "BLOCK" or any(c.status == "BLOCK" for c in validation.checks):
        return ExportResult(success=False, output_dir=str(output_dir), export_mode=export_mode,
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
        if (file.read_only or file.encoding is None or is_comparison(file.path)) and before != after:
            raise ValueError(f"Read-only file changed: {file.path}")
        files.append(_File(id=file.id, path=file.path, original_sha256=file.sha256,
                           merged_sha256=sha256(after).hexdigest()))
    paths = _paths(files)
    # A caller can retain a valid inverse while changing the proposal, or
    # supply an unrelated PatchResult. Reproduce the approved bytes here.
    from paperstudio.service import _patch_state
    replay = apply_patches(_patch_state(state, "accepted"), originals, shared_policy="all_occurrences",
                           compute_reverse=False)
    if (replay.merged != merged or replay.selected_ids != result.selected_ids
            or replay.edits != result.edits):
        raise ValueError("Export differs from the accepted patch snapshot")
    changed_files, effective_edits = result.change_counts(originals)
    directories = revised_snapshot(state, merged)["directories"]
    private = export_mode == "private_audit"
    published = paths if private else _anonymous_paths(
        state, paths, sources={file.path: merged[file.id] for file in files},
    )
    if not private:
        from paperstudio.patch import apply_reverse

        # Check the inverse without ever serializing deleted text into the
        # anonymous staging tree, even when another caller will finalize it.
        if apply_reverse(merged, result.reverse_ops) != originals:
            raise ValueError("Original SHA-256 mismatch after reverse verification")
        if any(merged[key] != originals[key] for key in paths.keys() - published.keys()):
            raise ValueError("Anonymous export would omit accepted edits")
        for key in published:
            _check_anonymous_payload(merged[key])
    target = _destination(output_dir)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        tree = Path(tmp) / "export"
        if private:
            for directory in directories:
                (tree / directory).mkdir(parents=True, exist_ok=True)
        for key, path in published.items():
            _write(tree / path, merged[key])
        if private:
            manifest = _Manifest(version=2, files=files, snapshot_sha256=_snapshot_hash(files),
                                 selected_ids=sorted(result.selected_ids), reverse_ops=result.reverse_ops,
                                 directories=directories)
            _write(tree / _DIFF, b"".join(
                _diff(f.path, originals[f.id], merged[f.id]) for f in files
            ))
            _write(tree / _REVERSE, manifest.model_dump_json(indent=2).encode("utf-8"))
            saved_paths, saved, recovered = _recover(tree)
            if saved_paths != paths or saved != merged or recovered != originals:
                raise ValueError("Export failed byte-exact round-trip verification")
        report = _combine(validation, validate_structure(state, originals, merged))
        if report.status == "BLOCK":
            return ExportResult(success=False, output_dir=str(target), validation=report, export_mode=export_mode)
        status, log = "not_requested", ""
        pdf_path = pdf_hash = None
        warnings = list(result.warnings)
        expected = set(published.values())
        if len(published) < len(paths):
            warnings.append(f"Anonymous export omitted {len(paths) - len(published)} non-public files.")
        if compile_tex:
            if state.project.format != "latex":
                status = "not_applicable"
            else:
                entry = Path(state.project.entrypoint)
                if entry not in paths.values():
                    raise ValueError("LaTeX entrypoint missing from exported files")
                if not private:
                    # Reject identifying inputs before TeX renders them. The
                    # final publication scan will also inspect the generated PDF.
                    scan_export_tree(tree, project_dir=state.project.project_dir)
                pdf_rel = _pdf_path(entry, paths.values())
                # Filtering a launch script, RC file or previous build state
                # must not make an unsafe latexmk project eligible to run.
                options = {}
                if any(not _latexmk_safe_path(paths[key]) for key in paths.keys() - published.keys()):
                    options["allow_latexmk"] = False
                status, log = _compile(tree, entry, out_pdf=tree / pdf_rel, **options)
                if status == "compiled":
                    pdf_path = str(target / pdf_rel)
                    pdf_hash = sha256(_read(tree / pdf_rel)).hexdigest()
                    expected.add(pdf_rel)
                else:
                    warnings.append(f"TeX verification: {status}")
        if finalize:
            finalize_export_tree(tree, export_mode=export_mode, project_dir=state.project.project_dir)
            expected.add(Path(EXPORT_MANIFEST))
        elif not private:
            scan_export_tree(tree, project_dir=state.project.project_dir)
        if not private:
            _verify_anonymous_members(tree, expected)
            if any(_read(tree / path) != merged[key] for key, path in published.items()):
                raise ValueError("Anonymous export differs from the accepted patch snapshot")
        _publish(tree, target)
    return ExportResult(
        success=True, output_dir=str(target), export_mode=export_mode,
        diff_path=str(target / _DIFF) if private else None,
        reverse_path=str(target / _REVERSE) if private else None,
        analysis_binding=bind_tree({path.as_posix(): merged[key] for key, path in published.items()}),
        validation=report, compiler_status=status, compiler_log=log if private else "",
        files=[path.as_posix() for path in published.values()], warnings=warnings,
        compiled_pdf_path=pdf_path, compiled_pdf_sha256=pdf_hash,
        changed_file_count=changed_files, effective_edit_count=effective_edits,
    )
