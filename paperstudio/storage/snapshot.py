"""Byte-preserving baselines independent of the mutable revision history.

An explicit source directory is a bundle. When one TeX file is selected,
retain its dependencies and manuscript support files without copying neighboring
projects. Never write to the import location. The service restores a verified
baseline as a new revision.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
from tempfile import TemporaryDirectory
from typing import Any

from paperstudio.ingest.pdf_locator import render_pdf_pages
from paperstudio.models import IngestResult, PdfPageInfo, ProjectState, SourceFile
from paperstudio.patch.export import _check_links, validated_source_paths
from . import _publication
from .store import ProjectStore


_SKIP_DIRS = {"node_modules", "__pycache__", "venv"}
_BUILD_FILES = {"makefile", "gnumakefile", "latexmkrc", ".latexmkrc"}
_SUPPORT_EXTENSIONS = {
    ".bib", ".bst", ".bbl", ".sty", ".cls", ".clo", ".bbx", ".cbx", ".lbx",
    ".def", ".cfg", ".dtx", ".ins", ".tikz", ".pgf", ".asy", ".mp", ".lua",
    ".py", ".r", ".jl", ".m", ".ipynb", ".sh", ".ps1", ".bat", ".cmd", ".pl",
    ".gnuplot", ".gp", ".eps", ".pdf_tex",
}
_SUPPORT_DIR = re.compile(
    r"(?:fig(?:ure)?s?|images?|graphics?|artwork|assets?|charts?|plots?|drawings?|"
    r"tables?|data|scripts?|tools?|code|texmf|styles?|fonts?|packages?|bibliography|"
    r"bib|refs|sections?|chapters?|appendices|appendix|supplement(?:ary)?|sources?|src)"
    r"(?:[_ .-]?v?\d+)?$", re.I,
)
_FIGURE_NAME = re.compile(r"(?:fig(?:ure)?|chart|diagram|plot|panel|graph)[-_. \d]", re.I)
_FIGURE_EXTENSIONS = {".pdf", ".png", ".svg", ".jpeg", ".jpg", ".webp", ".gif", ".tiff", ".tif"}
_PRIVATE_EXTENSIONS = {".doc", ".docx", ".odt", ".eml", ".msg", ".pfx", ".p12", ".pem", ".key", ".kdbx"}


def _parents(names: Iterable[str]) -> list[str]:
    return sorted({str(d) for name in names for d in PurePosixPath(name).parents if d.parts})


def _portable_inventory(names: Iterable[str]) -> dict[str, str]:
    """An exportable tree cannot contain two spellings of a file or directory."""
    physical = {}
    for name in names:
        path = PurePosixPath(name)
        for item in (path, *path.parents):
            if not item.parts:
                continue
            spelling = item.as_posix()
            key = spelling.casefold()
            if key in physical and physical[key] != spelling:
                raise ValueError(f"BLOCK / AMBIGUOUS_PATH: {physical[key]!r}, {spelling!r}")
            physical[key] = spelling
    return physical


def _inventory(root: Path, *, project: Path | None = None, single: bool = False,
               dependencies: set[str] | None = None) -> tuple[list[str], list[str]]:
    """Get relative names. For verification (project=None) skip nothing."""
    directories, files = [], []
    # Retain spelling variants for validation below. Path equality and is_file()
    # alone cannot distinguish a case-only rename on Windows.
    dependencies = {name.casefold() for name in dependencies or ()}

    def visit(folder: Path, *, support: bool = False) -> None:
        for path in sorted(folder.iterdir()):
            name = path.name.casefold()
            relative = path.relative_to(root).as_posix()
            dependency = relative.casefold() in dependencies
            info = path.lstat()
            if project is not None:
                if (path == project or name.endswith(".paperproject")
                        or name.startswith(".") and name not in _BUILD_FILES
                        or name in _SKIP_DIRS or name in {"thumbs.db", "desktop.ini"}):
                    continue
                if single and not dependency:
                    if path.suffix.casefold() in _PRIVATE_EXTENSIONS:
                        continue
                    if folder != root and not support and not _SUPPORT_DIR.fullmatch(name):
                        continue
                if single and folder == root and not dependency:
                    if stat.S_ISDIR(info.st_mode):
                        if not _SUPPORT_DIR.fullmatch(name):
                            continue
                    elif (name not in _BUILD_FILES and path.suffix.casefold() not in _SUPPORT_EXTENSIONS
                          and not (_FIGURE_NAME.match(name) and path.suffix.casefold() in _FIGURE_EXTENSIONS)):
                        continue
            if stat.S_ISLNK(info.st_mode) or (
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                raise ValueError(f"Linked path in source tree: {relative}")
            if stat.S_ISDIR(info.st_mode):
                if project is not None and (
                    (path / "project.sqlite3").exists() or (path / ".git").exists()
                    or single and (path / "main.tex").is_file() and not dependency
                ):
                    continue
                directories.append(relative)
                visit(path, support=support or bool(_SUPPORT_DIR.fullmatch(name)))
            elif stat.S_ISREG(info.st_mode):
                files.append(relative)
            else:
                raise ValueError(f"Expected a regular source file: {relative}")

    visit(root)
    return sorted(directories), sorted(files)


def complete_bundle(bundle: IngestResult, source: Path, project_dir: Path) -> list[str]:
    """Add non-editable TeX support files to an ingest result, preserving raw bytes."""
    if bundle.format != "latex":
        return _parents(f.path for f in bundle.files)
    held = set()
    for issue in bundle.metadata.get("tex_path_issues", []):
        message = f"{issue['status']} / {issue['reason']}: {issue['at']!r}"
        if issue["status"] == "BLOCK":
            raise ValueError(message)
        if candidate := issue["facts"].get("unique_candidate"):
            message += f" (on disk: {candidate!r})"
            if issue["status"] == "HOLD" and issue["reason"] == "CASE_MISMATCH":
                validated_source_paths([(candidate, candidate)])
                held.add(candidate)
        if message not in bundle.warnings:
            bundle.warnings.append(message)
    source, project = Path(source).absolute(), Path(project_dir).absolute()
    _check_links(source)
    single = source.is_file()
    root = source.parent if single else source
    known = {f.path: f for f in bundle.files}
    # The parser correctly declined to interpret these files. Keep the exact
    # on-disk spelling and bytes without admitting unrelated neighboring files.
    dependencies = set(known) | held
    dependencies.update(_parents(dependencies))
    _portable_inventory(sorted(dependencies))
    validated_source_paths((f.id, f.path) for f in bundle.files)
    directories, names = _inventory(root, project=project, single=single, dependencies=dependencies)
    physical = _portable_inventory((*directories, *names))
    if missing_held := held.difference(names):
        raise ValueError(f"Source changed during import (CASE_MISMATCH): {sorted(missing_held)!r}")
    missing = known.keys() - set(names)
    if missing:
        # Directory ingest can already have swept read-only assets from a
        # neighboring project. Never put those in the permanent source set.
        for name in missing:
            source_file = known[name]
            if candidate := physical.get(name.casefold()):
                raise ValueError(f"Source changed during import (CASE_MISMATCH): {name!r}, {candidate!r}")
            _check_links(root / name)
            if not (root / name).is_file():
                raise ValueError(f"Source changed during import: {name}")
            if single or source_file.occurrence_ids or not source_file.read_only:
                raise ValueError(f"Source file outside the selected bundle: {name}")
            bundle.files.remove(source_file)
            del bundle.objects[source_file.id]
        if any(name.lower().endswith(".bib") for name in missing):
            from paperstudio.ingest.common import bib_keys

            bundle.bib_keys = list(dict.fromkeys(
                key for item in bundle.files if item.path.lower().endswith(".bib")
                for key in bib_keys(bundle.objects[item.id])
            ))
    validated_source_paths((name, name) for name in names)
    for name in names:
        path = root / name
        _check_links(path)
        data = path.read_bytes()
        if name in known:
            if data != bundle.objects[known[name].id]:
                raise ValueError(f"Source changed during import: {name}")
            continue
        item = SourceFile(path=name, size_bytes=len(data), sha256=sha256(data).hexdigest(),
                          encoding=None, media_type="application/octet-stream", read_only=True)
        bundle.files.append(item)
        bundle.objects[item.id] = data
    return directories


def by_path(state: ProjectState, merged: Mapping[str, bytes]) -> dict[str, bytes]:
    """Validate an exact file-ID inventory and return portable relative paths."""
    paths = validated_source_paths((f.id, f.path) for f in state.files)
    if paths.keys() != merged.keys() or not all(isinstance(data, bytes) for data in merged.values()):
        raise ValueError("Snapshot requires one byte string for every source file ID")
    if state.project.entrypoint not in {f.path for f in state.files}:
        raise ValueError("Snapshot is missing the manuscript entrypoint")
    return {path.as_posix(): merged[fid] for fid, path in paths.items()}


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def revised_snapshot(state: ProjectState, merged: Mapping[str, bytes]) -> dict[str, Any]:
    """Describe exactly the bytes reviewed, without re-reading the import path."""
    _portable_inventory([*state.source_directories, *(item.path for item in state.files)])
    data = by_path(state, merged)
    directories = set(state.source_directories) | set(_parents(data))
    directories.update(_parents(directories))
    names = {name.casefold() for name in data}
    for directory in directories:
        validated_source_paths([(directory, directory)])
        if directory.casefold() in names:
            raise ValueError(f"Conflicting snapshot directory: {directory}")
        names.add(directory.casefold())
    tree = {
        "directories": sorted(directories),
        "files": [{"path": name, "size_bytes": len(content), "sha256": sha256(content).hexdigest()}
                  for name, content in sorted(data.items())],
    }
    return {"version": 1, "project_id": state.project.id, "format": state.project.format,
            "entrypoint": state.project.entrypoint, **tree,
            "tree_sha256": sha256(_canonical(tree)).hexdigest()}


def _write(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def capture_original(state: ProjectState, objects: Mapping[str, bytes], *,
                     directories: list[str] | None = None) -> dict[str, Any]:
    """Publish a new, verified original once. An existing baseline is never updated."""
    if directories is not None:
        state.source_directories = list(directories)
    root = Path(state.project.project_dir).absolute() / "snapshots"
    target = root / "original"
    _check_links(target)
    if target.exists():
        raise FileExistsError("The original snapshot already exists")
    manifest = revised_snapshot(state, objects)
    layout = {}
    for side, digest in layout_digests(state).items():
        images = {}
        for page in state.pdf_pages:
            if page.side != side:
                continue
            image = root.parent / "artifacts" / "render" / f"{side}_p{page.page:03d}.png"
            _check_links(image)
            if image.is_file():
                digest_png = sha256(image.read_bytes()).hexdigest()
                if page.render_sha256 and page.render_sha256 != digest_png:
                    raise ValueError("Rendered page changed during import")
                images[image.name] = page.render_sha256 = digest_png
        if images:
            layout[side] = {"pdf_sha256": digest, "images": images}
    if layout:
        state.ingest_metadata["import_layout"] = layout
    state_data = state.model_dump(mode="json", exclude={"author_signoffs"})
    state_data["project"]["project_dir"] = ""  # Keep the project movable.
    encoded = _canonical(state_data)
    manifest["state_sha256"] = sha256(encoded).hexdigest()
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as tmp:
        stage = Path(tmp) / "original"
        tree = stage / "source"
        tree.mkdir(parents=True)
        for directory in manifest["directories"]:
            (tree / directory).mkdir()
        for name, data in by_path(state, objects).items():
            _write(tree / name, data)
        _write(stage / "state.json", encoded)
        _write(stage / "manifest.json", _canonical(manifest))
        _read(stage)
        stage.rename(target)
    return manifest


def _read(root: Path) -> tuple[dict[str, Any], ProjectState, dict[str, bytes]]:
    """Reconstruct the receipt from actual bytes. Manifest paths are never followed."""
    tree = root / "source"
    for path in (tree, root / "manifest.json", root / "state.json"):
        _check_links(path)
    encoded = (root / "state.json").read_bytes()
    state = ProjectState.model_validate_json(encoded)
    directories, names = _inventory(tree)
    if names != sorted(f.path for f in state.files):
        raise ValueError("Original snapshot file inventory mismatch")
    paths = validated_source_paths((f.id, f.path) for f in state.files)
    objects = {}
    for item in state.files:
        path = tree / paths[item.id]
        _check_links(path)
        data = path.read_bytes()
        if len(data) != item.size_bytes or sha256(data).hexdigest() != item.sha256:
            raise ValueError(f"Original snapshot SHA-256 mismatch: {item.path}")
        objects[item.id] = data
    expected = revised_snapshot(state, objects)
    expected["state_sha256"] = sha256(encoded).hexdigest()
    if directories != expected["directories"] or (root / "manifest.json").read_bytes() != _canonical(expected):
        raise ValueError("Original snapshot manifest, layout or SHA-256 mismatch")
    return expected, state, objects


def _verified(project_dir: str | Path) -> tuple[dict[str, Any], ProjectState, dict[str, bytes]]:
    project = Path(project_dir).absolute()
    manifest, state, objects = _read(project / "snapshots" / "original")
    state.project.project_dir = str(project)
    db = project / "project.sqlite3"
    _check_links(db)
    if db.exists():
        # A self-consistent replacement tree + receipt must still agree with the
        # independent import revision. Ignore live bookkeeping and evidence.
        original = ProjectStore(project).original_state()
        live_fields = {
            "project_revision_id": True, "can_undo": True, "can_redo": True, "evidence_pointers": True,
            "project": {"version", "updated_at", "project_dir"},
        }
        if original.model_dump(exclude=live_fields) != state.model_dump(exclude=live_fields):
            raise ValueError("Original snapshot differs from the import revision")
    return manifest, state, objects


def read_original_bundle(project_dir: str | Path) -> tuple[ProjectState, dict[str, bytes]]:
    """Return a fully verified baseline for a single optimistic store transaction."""
    _, state, objects = _verified(project_dir)
    return state, objects


def read_original_state(project_dir: str | Path) -> ProjectState:
    return read_original_bundle(project_dir)[0]


def read_original(project_dir: str | Path) -> tuple[dict[str, Any], dict[str, bytes]]:
    """Return the verified manifest and all original files indexed by relative path."""
    manifest, state, objects = _verified(project_dir)
    return manifest, by_path(state, objects)


def layout_digests(state: ProjectState) -> dict[str, str]:
    """Resolve both sides of a native, comparison or compiled PDF layout."""
    digests = {}
    if state.project.format in {"pdf", "pdf_compare"}:
        for item in state.files:
            if item.media_type == "application/pdf":
                side = "after" if item.path.startswith("comparison/") else "before"
                digests[side] = item.sha256
    if state.companion_pdf_sha256:
        digests["before"] = state.companion_pdf_sha256
    if state.revised_pdf_sha256:
        digests["after"] = state.revised_pdf_sha256
    return digests


def _page_hash(store: ProjectStore, state: ProjectState, page: PdfPageInfo, digest: str) -> str:
    name = f"{page.side}_p{page.page:03d}.png"
    record = state.ingest_metadata.get("import_layout", {}).get(page.side, {})
    pinned = record.get("images", {}).get(name, "") if record.get("pdf_sha256") == digest else ""
    if pinned and page.render_sha256 and pinned != page.render_sha256:
        raise ValueError("Conflicting rendered page digests")
    key = digest, name, page.width, page.height
    return pinned or page.render_sha256 or store._render_hashes.get(key, "")


def layout_page_valid(store: ProjectStore, state: ProjectState, image: Path, side: str) -> bool:
    """Check an alias or staged PNG against an independently established digest."""
    digest = layout_digests(state).get(side)
    if not digest:
        return False
    page = next((p for p in state.pdf_pages if p.side == side
                 and image.name == f"{side}_p{p.page:03d}.png"), None)
    if page is None:
        return False
    _check_links(image)
    expected = _page_hash(store, state, page, digest)
    return bool(expected and image.is_file() and image.stat().st_size
                and sha256(image.read_bytes()).hexdigest() == expected)


def prewarm_layout(store: ProjectStore, state: ProjectState) -> dict[str, str]:
    """Rebuild missing content-addressed renders outside the database writer lock.

    These cache entries can be created safely even if a concurrent edit wins.
    Only the service's version-checked publish step updates the visible aliases.
    """
    digests = layout_digests(state)
    for side, digest in digests.items():
        data = store.read_object(digest)
        folder = store.project_dir / "artifacts" / "by-sha256" / digest
        pdf = folder / ("original.pdf" if side == "before" else "revised.pdf")
        numbered = {page.page: page for page in state.pdf_pages if page.side == side}
        images = {number: folder / f"{side}_p{number:03d}.png" for number in numbered}
        for target in (pdf, *images.values()):
            _check_links(target)
        folder.mkdir(parents=True, exist_ok=True)
        expected = {n: _page_hash(store, state, page, digest) for n, page in numbered.items()}
        missing = [n for n, path in images.items() if not expected[n] or not path.is_file()
                   or not path.stat().st_size or sha256(path.read_bytes()).hexdigest() != expected[n]]
        replace_pdf = not pdf.is_file() or sha256(pdf.read_bytes()).hexdigest() != digest
        if not (missing or replace_pdf):
            continue
        with TemporaryDirectory(dir=folder) as tmp:
            stage = Path(tmp)
            if missing:
                rendered = {p.page: p for p in render_pdf_pages(data, stage, side=side)}
                for number in missing:
                    page, actual = numbered[number], rendered.get(number)
                    image = stage / images[number].name
                    if (actual is None or (page.width, page.height) != (actual.width, actual.height)
                            or not image.is_file() or not image.stat().st_size):
                        raise ValueError(f"Cannot reproduce original {side} layout at page {number}")
                    actual_hash = sha256(image.read_bytes()).hexdigest()
                    if expected[number] and actual_hash != expected[number]:
                        raise ValueError(f"Cannot reproduce original {side} layout at page {number}")
                    if not expected[number]:
                        store._render_hashes[digest, image.name, page.width, page.height] = actual_hash
                        page.render_sha256 = actual_hash
            if replace_pdf:
                _write(stage / pdf.name, data)
                (stage / pdf.name).replace(pdf)
            for number in missing:
                target = images[number]
                (stage / target.name).replace(target)
    return digests


@contextmanager
def layout_transition(store: ProjectStore, previous: ProjectState,
                      target: ProjectState) -> Iterator[Callable[[], None]]:
    """Hold backups through the outer SQLite commit, including late failures.

    Call the yielded function inside the version-checked publish callback,
    before changing any aliases. A rejected stale writer never arms recovery.
    Only paths derived from the two revisions' typed side and page numbers
    participate. Cached PDFs, unrelated files and the original source stay put.
    """
    if previous.project.id != target.project.id:
        raise ValueError("Cannot switch layouts between projects")
    root = store.project_dir / "artifacts"
    relative = set()
    for state in (previous, target):
        if state.companion_pdf_sha256:
            relative.add(Path("pdf/original.pdf"))
        if state.revised_pdf_sha256:
            relative.add(Path("pdf/revised.pdf"))
        for page in state.pdf_pages:
            if page.side not in {"before", "after"} or not isinstance(page.page, int) or page.page < 1:
                raise ValueError("Invalid layout page")
            relative.add(Path("render") / f"{page.side}_p{page.page:03d}.png")

    armed = False

    def protect() -> None:
        nonlocal armed
        if armed or not relative:
            return
        stage = store._publication_stage()
        aliases = {}
        for name in sorted(relative):
            active, backup = root / name, stage / "aliases" / name
            _check_links(active)
            digest = None
            if active.exists():
                if not active.is_file():
                    raise ValueError(f"Expected a regular layout alias: {name}")
                backup.parent.mkdir(parents=True, exist_ok=True)
                data = active.read_bytes()
                _write(backup, data)
                digest = sha256(data).hexdigest()
            aliases[name.as_posix()] = digest
        _publication.arm(stage, kind="layout", aliases=aliases)
        armed = True

    yield protect


def _rollback_layout(project: Path, stage: Path, record: dict) -> None:
    """Restore without consuming the backups, so recovery itself is restartable."""
    aliases = record["aliases"]
    for name, digest in aliases.items():
        if not re.fullmatch(r"pdf/(?:original|revised)\.pdf|render/(?:before|after)_p[0-9]{3,}\.png", name):
            raise ValueError("Invalid layout recovery path")
        active, backup = project / "artifacts" / name, stage / "aliases" / name
        _check_links(active)
        _check_links(backup)
        if digest is None:
            active.unlink(missing_ok=True)
            continue
        data = backup.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError("Layout recovery backup digest mismatch")
        active.parent.mkdir(parents=True, exist_ok=True)
        restored = stage / "restored"
        restored.unlink(missing_ok=True)
        _write(restored, data)
        restored.replace(active)
