"""Source coordinates and project-local source collection shared by text parsers."""

from __future__ import annotations

import os
import re
import stat
from array import array
from bisect import bisect_right
from collections.abc import Iterable
from hashlib import sha256
from pathlib import Path, PureWindowsPath

from paperstudio.models import Anchor, IngestResult, SourceFile, StructuralNode


class SourceMap:
    """Map Python offsets without universal-newline conversion or BOM stripping."""

    def __init__(self, data: bytes):
        self.data = data
        self.sha256 = sha256(data).hexdigest()
        self.text = data.decode("utf-8")
        self._lines = [0, *(m.end() for m in re.finditer(r"\r\n?|\n", self.text))]
        if self.text.isascii():
            # All three coordinate systems coincide, including the EOF boundary.
            self._bytes = self._utf16 = range(len(self.text) + 1)
            return
        self._bytes = array("Q", [0])
        self._utf16 = array("Q", [0])
        for char in self.text:
            self._bytes.append(self._bytes[-1] + len(char.encode("utf-8")))
            self._utf16.append(self._utf16[-1] + 1 + (ord(char) > 0xFFFF))

    def anchor(
        self, source_file_id: str, start: int, end: int, *,
        occurrence_id: str = "", node_id: str | None = None,
    ) -> Anchor:
        """Use half-open offsets and 1-based, inclusive first/last touched lines."""
        if not 0 <= start <= end <= len(self.text):
            raise ValueError(f"Invalid source span [{start}, {end})")
        first, last = self._bytes[start], self._bytes[end]
        return Anchor(
            source_file_id=source_file_id, source_sha256=self.sha256,
            byte_start=first, byte_end=last, char_start=start, char_end=end,
            utf16_start=self._utf16[start], utf16_end=self._utf16[end],
            line_start=bisect_right(self._lines, start),
            line_end=bisect_right(self._lines, max(start, end - 1)),
            occurrence_id=occurrence_id, node_id=node_id,
            original_span_sha256=sha256(self.data[first:last]).hexdigest(),
            left_context=self.text[max(0, start - 48):start],
            right_context=self.text[end:end + 48],
        )


_MEDIA = {
    ".tex": "application/x-tex", ".bib": "application/x-bibtex",
    ".md": "text/markdown", ".markdown": "text/markdown", ".txt": "text/plain",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".svg": "image/svg+xml", ".pdf": "application/pdf", ".eps": "application/postscript",
    ".gif": "image/gif", ".webp": "image/webp", ".csv": "text/csv",
}
_TEX_SUPPORT = {".bst", ".sty", ".cls", ".bbl", ".py", ".r", ".jl", ".m", ".gp", ".gnuplot"}
_SUPPORT_DIR = re.compile(
    r"(?:fig(?:ure)?s?|charts?|plots?|scripts?|graphics|assets|styles?|packages?|code)"
    r"(?:[_ .-]?v?\d+)?", re.I,
)
_ASSETS = _TEX_SUPPORT | {".bib", ".clo", ".bbx", ".cbx",
           ".png", ".jpg", ".jpeg", ".svg", ".pdf", ".eps", ".gif", ".webp",
           ".tikz", ".pgf", ".csv", ".dat", ".tsv", ".tex", ".ltx", ".md", ".markdown"}


def bib_keys(data: bytes) -> list[str]:
    # Delay the verifier import until needed. Its guard dependencies also use SourceMap.
    from paperstudio.citation.verifier import _parse_bib

    text = data.decode("utf-8-sig", errors="replace")
    return [key for _, key, _ in _parse_bib(text, "bibliography", [])]


def _unsafe_tex_path(name: str) -> bool:
    # Check the raw reference before joining or normalizing away a traversal.
    return ("\0" in name or ":" in name or name.startswith(("/", "\\\\"))
            or ".." in PureWindowsPath(name).parts)


class _TexPaths:
    """Check literal spellings against directory entries, even on Windows."""

    def __init__(self, root: Path, result: IngestResult | None = None):
        self.root = root
        self.result = result
        self._dirs: dict[str, dict[str, list[str]]] = {}

    def _record(self, status: str, reason: str, ref: str, **facts: str) -> None:
        if self.result is None:
            return
        issues = self.result.metadata.setdefault("tex_path_issues", [])
        issue = dict(status=status, reason=reason, at=ref, facts=facts)
        if issue not in issues:
            issues.append(issue)

    def _matches(self, candidate: str) -> list[Path]:
        parents = [self.root]
        parts = candidate.split("/")
        for index, part in enumerate(parts):
            if (not part or part.startswith(".") or part.casefold().endswith(".paperproject")
                    or any(c in part for c in "\\:\0")):
                return []
            matches = []
            for parent in parents:
                # Windows Path hashing folds case, including in case-sensitive directories.
                key = str(parent)
                if key not in self._dirs:
                    children: dict[str, list[str]] = {}
                    for child in parent.iterdir():
                        children.setdefault(child.name.casefold(), []).append(child.name)
                    self._dirs[key] = children
                for name in self._dirs[key].get(part.casefold(), ()):
                    path = parent / name
                    info = path.lstat()
                    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                        continue
                    wanted = stat.S_ISREG if index == len(parts) - 1 else stat.S_ISDIR
                    if wanted(info.st_mode):  # lstat also excludes POSIX symlinks.
                        matches.append(path)
            if not matches:
                return []
            parents = matches
        return parents

    def find(self, ref: str, candidates: Iterable[str], *, required: bool = False) -> Path | None:
        if _unsafe_tex_path(ref):
            self._record("BLOCK", "UNSAFE_PATH", ref)
            return None
        near = []
        probed = False
        for candidate in candidates:
            probed = True
            try:
                matches = self._matches(candidate)
            except OSError:
                continue
            for path in matches:
                if path.relative_to(self.root).as_posix() == candidate:
                    return path
            near = near or matches
        if len(near) > 1:
            self._record("BLOCK", "AMBIGUOUS_PATH", ref)
        elif near:
            actual = near[0].relative_to(self.root).as_posix()
            self._record("HOLD", "CASE_MISMATCH", ref, unique_candidate=actual)
        elif required and probed:
            self._record("HOLD", "MISSING_TARGET", ref)
        return None


class Manuscript:
    """Keep physical sources unique while recording each use in reading order."""

    def __init__(self, path: Path, format: str):
        self.root = path.parent.resolve()
        self.result = IngestResult(format=format, entrypoint=path.name, files=[], nodes=[],
                                   objects={}, warnings=[], bib_keys=[])
        self.tex_paths = _TexPaths(self.root, self.result)
        self.files: dict[Path, SourceFile] = {}
        self.maps: dict[str, SourceMap] = {}
        self.headings: dict[int, str] = {}

    def resolve(self, source: Path, name: str, extensions=("",)) -> Path | None:
        # Never dereference absolute, network, device, hidden or out-of-tree paths.
        name = name.strip()
        if self.result.format == "latex":
            bases = dict.fromkeys((self.root, source.parent))
            return self.tex_paths.find(name, (
                (base.relative_to(self.root) / (name + ext)).as_posix()
                for base in bases if base.is_relative_to(self.root) for ext in extensions
            ))
        if not name or PureWindowsPath(name).anchor or ":" in name or "\0" in name:
            return None
        for base in dict.fromkeys((self.root, source.parent)):
            for ext in extensions:
                candidate = Path(os.path.normpath(base / (name + ext)))
                try:
                    relative = candidate.relative_to(self.root)
                    if any(part.startswith(".") or part.endswith(".paperproject")
                           for part in relative.parts):
                        continue
                    if candidate.resolve().is_relative_to(self.root) and candidate.is_file():
                        return candidate
                except (OSError, ValueError, RuntimeError):
                    continue
        return None

    def add_file(self, path: Path, *, editable: bool = False) -> SourceFile:
        if not path.is_absolute():
            path = path.resolve()
        if path in self.files:
            file = self.files[path]
            if editable:
                # An earlier use may have appeared inside an opaque environment.
                file.read_only = False
                file.encoding = "utf-8"
            return file
        data = path.read_bytes()
        ext = path.suffix.lower()
        encoding = "utf-8" if editable or ext == ".bib" else None
        if encoding and not editable:
            try:
                data.decode(encoding)
            except UnicodeDecodeError:
                encoding = None
        file = SourceFile(
            path=path.relative_to(self.root).as_posix(), sha256=sha256(data).hexdigest(),
            size_bytes=len(data), encoding=encoding, read_only=not editable,
            media_type=_MEDIA.get(ext, "application/octet-stream"),
        )
        self.files[path] = file
        self.result.files.append(file)
        self.result.objects[file.id] = data
        if ext == ".bib":
            self.result.bib_keys = list(dict.fromkeys([*self.result.bib_keys, *bib_keys(data)]))
        return file

    @staticmethod
    def record_occurrence(file: SourceFile) -> str:
        occurrence = f"{file.id}:{len(file.occurrence_ids) + 1}"
        file.occurrence_ids.append(occurrence)
        return occurrence

    def occurrence(self, path: Path, *, number: int | None = None) -> tuple[SourceFile, SourceMap, str]:
        file = self.add_file(path, editable=True)
        if file.id not in self.maps:
            self.maps[file.id] = SourceMap(self.result.objects[file.id])
        # TeX pre-registers all executed uses, including those inside non-editable
        # arguments. A structural visit must bind the corresponding ordinal.
        occurrence = self.record_occurrence(file) if number is None else file.occurrence_ids[number - 1]
        return file, self.maps[file.id], occurrence

    def emit(self, file: SourceFile, occurrence: str, kind: str, start: int, end: int,
             *, level: int | None = None, **attributes) -> StructuralNode:
        if level is not None:
            self.headings = {n: key for n, key in self.headings.items() if n < level}
        source = self.maps[file.id]
        node = StructuralNode(
            type=kind, text=source.text[start:end], order_index=len(self.result.nodes),
            parent_id=self.headings.get(max(self.headings, default=-1)),
            anchor=source.anchor(file.id, start, end, occurrence_id=occurrence),
            **attributes,
        )
        node.anchor.node_id = node.id
        self.result.nodes.append(node)
        if level is not None:
            self.headings[level] = node.id
        return node

    def collect_assets(self, *, tex_support_only=False):
        """A single TeX entry collects support files, never adjacent manuscript drafts."""
        extensions = _TEX_SUPPORT if tex_support_only else _ASSETS

        def include_folder(path):
            name = path.name.casefold()
            if (name.startswith(".") or name.endswith(".paperproject")
                    or name in {"node_modules", "venv", "__pycache__"}):
                return False
            if tex_support_only and path.parent == self.root and not _SUPPORT_DIR.fullmatch(name):
                return False
            if path.is_symlink() or not path.resolve().is_relative_to(self.root):
                return False
            return not tex_support_only or not any(
                (path / marker).exists() for marker in ("main.tex", ".git", "project.sqlite3")
            )

        for folder, dirs, names in os.walk(self.root):
            dirs[:] = sorted(d for d in dirs if include_folder(Path(folder) / d))
            for name in sorted(names):
                path = Path(folder) / name
                if path.suffix.lower() in extensions and path not in self.files:
                    safe = self.resolve(self.root, path.relative_to(self.root).as_posix())
                    if safe:
                        self.add_file(safe)
