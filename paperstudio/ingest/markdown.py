"""Line-oriented Markdown blocks with spans into the original UTF-8 stream."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

from paperstudio.models import IngestResult

from .common import Manuscript

_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*)|$)")
_SETEXT = re.compile(r" {0,3}(=+|-+)[ \t]*$")
_FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)$")
_LIST = re.compile(r" {0,3}(?:[-+*]|\d{1,9}[.)])[ \t]+")
_FOOTNOTE = re.compile(r" {0,3}\[\^([^\]]+)\]:")
_LINK = re.compile(r'(!?)\[([^\]]*)\]\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()]*\))+))'
                   r'''(?:\s+["'][^"']*["'])?\s*\)''')
_MATH = re.compile(r" {0,3}(\$\$|\\\[)")


def _image(line: str) -> re.Match | None:
    """Only a standalone image is a block. Inline links stay with their prose."""
    line = line.strip()
    return _LINK.fullmatch(line) if line.startswith("![") else None


def _separator(line: str) -> bool:
    cells = line.strip().strip("|").split("|")
    return "|" in line and all(re.fullmatch(r":?-+:?", cell.strip()) for cell in cells)


def _bibliographies(doc: Manuscript, path: Path, lines: list[str]) -> None:
    """Collect literal Pandoc .bib paths without evaluating arbitrary YAML."""
    for i, line in enumerate(lines):
        if not (match := re.match(r"^bibliography\s*:\s*(.*)$", line)):
            continue
        raw = match[1].strip()
        if raw.startswith("[") and raw.endswith("]"):
            names = raw[1:-1].split(",")
        elif raw:
            names = [raw]
        else:
            names = []
            for item in lines[i + 1:]:
                if not (entry := re.match(r"^\s*-\s+(.+)$", item)):
                    break
                names.append(entry[1])
        for value in names:
            name = value.strip().strip("'\"")
            if not name.lower().endswith(".bib"):
                continue
            target = doc.resolve(path, name)
            if target:
                doc.add_file(target)
            else:
                doc.result.warnings.append(f"{path.name}: unavailable local bibliography {name!r}")


def ingest_markdown(path: str | Path) -> IngestResult:
    path = Path(path).resolve(strict=True)
    doc = Manuscript(path, "markdown")
    file, source, occurrence = doc.occurrence(path)
    # Explicit CR/LF scanning keeps Unicode separators inside their original lines.
    matches = list(re.finditer(r"[^\r\n]*(?:\r\n?|\n|$)", source.text))
    lines = [m.group().rstrip("\r\n") for m in matches]
    lines[0] = lines[0].removeprefix("\ufeff")
    n = len(lines) - 1  # re.finditer always yields a final empty match

    def table(i: int) -> bool:
        return i + 1 < n and "|" in lines[i] and _separator(lines[i + 1])

    def interrupts(i: int) -> bool:
        line = lines[i]
        return (not line.strip() or table(i) or _image(line) is not None or any(p.match(line) for p in
                (_FENCE, _HEADING, _FOOTNOTE, _LIST, _MATH))
                or (i + 1 < n and bool(_SETEXT.fullmatch(lines[i + 1]))))

    i = 0
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        first = i
        i += 1
        kind, title, label, level, read_only = "paragraph", None, None, None, False
        metadata = {}
        if first == 0 and line.rstrip() == "---" and (stop := next(
            (j for j in range(i, n) if lines[j].rstrip() in {"---", "..."}), None
        )) is not None:
            kind, i, read_only = "other", stop + 1, True
            metadata["kind"] = "front_matter"
            _bibliographies(doc, path, lines[1:stop])
        elif match := _FENCE.match(line):
            kind, read_only = "code", True
            fence = match[1]
            metadata["language"] = match[2].strip().partition(" ")[0]
            close = re.compile(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}[ \t]*$")
            while i < n and not close.fullmatch(lines[i]):
                i += 1
            if i < n:
                i += 1
            else:
                doc.result.warnings.append(f"{file.path}:{first + 1}: unclosed code fence")
        elif match := _HEADING.match(line):
            kind, level = "heading", len(match[1])
            title = re.sub(r"[ \t]+#+[ \t]*$", "", match[2] or "").strip()
        elif match := _MATH.match(line):
            kind = "equation"
            close = "$$" if match[1] == "$$" else r"\]"
            if close not in line[match.end():]:
                while i < n and close not in lines[i]:
                    i += 1
                if i < n:
                    i += 1
                else:
                    read_only = True
                    doc.result.warnings.append(f"{file.path}:{first + 1}: unclosed display math")
        elif match := _image(line):
            kind = "figure"
            metadata["caption"] = match[2]
        elif match := _FOOTNOTE.match(line):
            label, metadata["kind"] = match[1], "footnote"
            while i < n and lines[i].startswith(("    ", "\t")):
                i += 1
        elif _LIST.match(line):
            kind = "list"
            while i < n and lines[i].strip() and (_LIST.match(lines[i]) or
                                                  lines[i].startswith(("  ", "\t"))):
                i += 1
        elif table(first):
            kind = "table"
            i += 1
            while i < n and "|" in lines[i] and lines[i].strip():
                i += 1
        elif i < n and (match := _SETEXT.fullmatch(lines[i])):
            kind, title, level = "heading", line.strip(), 1 if match[1][0] == "=" else 2
            i += 1
        else:
            while i < n and not interrupts(i):
                i += 1
        start = matches[first].start() + int(first == 0 and source.text.startswith("\ufeff"))
        end = matches[i - 1].start() + len(matches[i - 1].group().rstrip("\r\n"))
        if level:
            metadata["level"] = level
        if kind not in {"code", "equation", "other"}:
            for link in _LINK.finditer(source.text, start, end):
                url = link[3] or link[4]
                metadata.setdefault("links", []).append(url)
                if link[1] and not url.startswith("//"):
                    try:
                        parsed = urlsplit(url)
                    except ValueError:
                        continue
                    if not parsed.scheme:
                        image = doc.resolve(path, unquote(parsed.path))
                        if image and image.suffix.lower() in {
                            ".jpg", ".jpeg", ".svg", ".gif", ".png", ".webp", ".pdf"
                        }:
                            doc.add_file(image)
        doc.emit(file, occurrence, kind, start, end, level=level, title=title,
                 label=label, read_only=read_only, metadata=metadata)
    return doc.result
