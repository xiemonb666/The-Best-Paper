"""Line-oriented Markdown blocks with spans into the original UTF-8 stream."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import unquote, urlsplit

from paperstudio.models import IngestResult

from .common import Manuscript

_HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]+(.*)|$)")
_SETEXT = re.compile(r" {0,3}(=+|-+)[ \t]*$")
_QUOTE = re.compile(r"(?: {0,3}>[ \t]?)*+")
_FENCE = re.compile(_QUOTE.pattern + r" {0,3}(`{3,}|~{3,})(.*)$")
_INDENT = re.compile(r"(?: {4}| {0,3}\t)")
_LIST = re.compile(r" {0,3}(?:[-+*]|\d{1,9}[.)])[ \t]+")
_FOOTNOTE = re.compile(r" {0,3}\[\^([^\]]+)\]:")
_LINK = re.compile(r'(!?)\[([^\]\r\n]*)\](?:\(\s*(?:<([^>]+)>|((?:[^()\s]|\([^()]*\))+))'
                   r'''(?:\s+["'][^"']*["'])?\s*\)|\[([^\]\r\n]*)\])''')
_DEFINITION = re.compile(r' {0,3}\[([^\]^][^\]]*)\]:[ \t]*(?:<([^>]+)>|(\S+))'
                         r'''(?:[ \t]+["'(].*["')])?[ \t]*$''')
_MATH = re.compile(r" {0,3}(\$\$|\\\[)")
_COMMENT_OR_LITERAL = re.compile(r"\\.|(?<!\x60)(\x60+)(?!\x60).*?(?<!\x60)\1(?!\x60)|<!--")


def _fence_end(lines: list[str], first: int, fence: str) -> tuple[int, bool]:
    depth = _QUOTE.match(lines[first])[0].count(">")
    close = re.compile(r" {0,3}" + fence[0] + "{" + str(len(fence)) + r",}[ \t]*$")
    i = first + 1
    while i < len(lines):
        prefix = _QUOTE.match(lines[i])[0] if depth else ""
        if prefix.count(">") < depth:
            break
        if prefix.count(">") == depth and close.fullmatch(lines[i], len(prefix)):
            return i + 1, True
        i += 1
    return i, False


def markdown_without_comments(text: str) -> str:
    """Hide HTML comments before recognizing headings, fences or prose.

    Pad at the end of each line so a leading comment cannot turn a heading
    into indented code. All original line starts and block spans stay valid.
    """
    if "<!--" not in text:
        return text
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    parts = re.split(r"(\r\n?|\n)", text[len(bom):])
    lines = parts[::2]
    i = 0
    if lines[0].rstrip() == "---":
        i = next((j + 1 for j in range(1, len(lines)) if lines[j].rstrip() in {"---", "..."}), 0)
    inside = False
    continuation = False
    while i < len(lines):
        line = lines[i]
        if not inside:
            # Indented list and footnote continuations are prose, unlike code samples.
            continuation = bool(_LIST.match(line) or _FOOTNOTE.match(line) or
                                (continuation and line.startswith(("  ", "\t")) and line.strip()))
            if match := _FENCE.match(line):
                i, _ = _fence_end(lines, i, match[1])
                continue
            if "<!--" not in line or (_INDENT.match(line) and not continuation):
                i += 1
                continue
        pos = 0
        visible = []
        while True:
            if not inside:
                opener = next((m for m in _COMMENT_OR_LITERAL.finditer(line, pos) if m[0] == "<!--"), None)
                if opener is None:
                    visible.append(line[pos:])
                    break
                visible.append(line[pos:opener.start()])
                pos = opener.end()
                inside = True
            end = line.find("-->", pos)
            if end < 0:
                break
            inside = False
            pos = end + 3
        lines[i] = "".join(visible).ljust(len(line))
        i += 1
    parts[::2] = lines
    return bom + "".join(parts)


def _image(line: str) -> re.Match | None:
    """Only a standalone image is a block. Inline links stay with their prose."""
    line = line.strip()
    return _LINK.fullmatch(line) if line.startswith("![") else None


def _separator(line: str) -> bool:
    cells = line.strip().strip("|").split("|")
    return "|" in line and all(re.fullmatch(r":?-+:?", cell.strip()) for cell in cells)


def _ref_key(label: str) -> str:
    return " ".join(label.casefold().split())


def _collect_links(doc: Manuscript, path: Path, definitions: dict[str, str], visible: str):
    # References may precede their definitions. Ignore example definitions in code.
    for node in doc.result.nodes:
        if node.type in {"code", "equation", "other"}:
            continue
        for link in _LINK.finditer(visible, node.anchor.char_start, node.anchor.char_end):
            url = link[3] or link[4] or definitions.get(_ref_key(link[5] or link[2]))
            if not url:
                continue
            node.metadata.setdefault("links", []).append(url)
            if not link[1] or url.startswith("//"):
                continue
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


class MarkdownBlock(NamedTuple):
    kind: str
    start: int
    end: int
    title: str | None
    level: int | None
    label: str | None
    read_only: bool
    metadata: dict[str, Any]
    warning: str | None


def iter_markdown_blocks(text: str) -> Iterator[MarkdownBlock]:
    """Scan source spans without opening files, including for accepted-text audits."""
    yield from _visible_blocks(markdown_without_comments(text))


def _visible_blocks(text: str) -> Iterator[MarkdownBlock]:
    # Explicit CR/LF scanning keeps Unicode separators inside their original lines.
    matches = list(re.finditer(r"[^\r\n]*(?:\r\n?|\n|$)", text))
    matches.pop()  # re.finditer always yields a final empty match.
    lines = [m.group().rstrip("\r\n") for m in matches]
    if not lines:
        return
    lines[0] = lines[0].removeprefix("\ufeff")
    n = len(lines)

    def table(i: int) -> bool:
        return i + 1 < n and "|" in lines[i] and _separator(lines[i + 1])

    def interrupts(i: int) -> bool:
        line = lines[i]
        return (not line.strip() or table(i) or _image(line) is not None or any(p.match(line) for p in
                (_FENCE, _INDENT, _HEADING, _FOOTNOTE, _LIST, _MATH, _DEFINITION))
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
        warning = None
        metadata = {}
        if first == 0 and line.rstrip() == "---" and (stop := next(
            (j for j in range(i, n) if lines[j].rstrip() in {"---", "..."}), None
        )) is not None:
            kind, i, read_only = "other", stop + 1, True
            metadata["kind"] = "front_matter"
        elif _INDENT.match(line):
            kind, read_only = "code", True
            while i < n and (_INDENT.match(lines[i]) or not lines[i].strip()):
                i += 1
            while i > first + 1 and not lines[i - 1].strip():
                i -= 1
        elif match := _FENCE.match(line):
            kind, read_only = "code", True
            metadata["language"] = match[2].strip().partition(" ")[0]
            i, closed = _fence_end(lines, first, match[1])
            if not closed:
                warning = f"{first + 1}: unclosed code fence"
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
                    warning = f"{first + 1}: unclosed display math"
        elif match := _image(line):
            kind = "figure"
            metadata["caption"] = match[2]
            if match[5] is not None:
                read_only = True
                metadata["reference"] = match[5] or match[2]
        elif _DEFINITION.fullmatch(line):
            kind, read_only = "other", True
            metadata["kind"] = "link_definition"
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
            while i < n and "|" in lines[i] and not any(
                pattern.match(lines[i]) for pattern in (_HEADING, _FENCE, _INDENT)
            ) and not (i + 1 < n and _SETEXT.fullmatch(lines[i + 1])):
                i += 1
        elif i < n and (match := _SETEXT.fullmatch(lines[i])):
            kind, title, level = "heading", line.strip(), 1 if match[1][0] == "=" else 2
            i += 1
        else:
            while i < n and not interrupts(i):
                i += 1
        start = matches[first].start() + int(first == 0 and text.startswith("\ufeff"))
        end = matches[i - 1].start() + len(matches[i - 1].group().rstrip("\r\n"))
        if level:
            metadata["level"] = level
        yield MarkdownBlock(kind, start, end, title, level, label, read_only, metadata, warning)


def ingest_markdown(path: str | Path) -> IngestResult:
    path = Path(path).resolve(strict=True)
    doc = Manuscript(path, "markdown")
    file, source, occurrence = doc.occurrence(path)
    definitions = {}
    visible = markdown_without_comments(source.text)
    for block in _visible_blocks(visible):
        if block.warning:
            doc.result.warnings.append(f"{file.path}:{block.warning}")
        if block.metadata.get("kind") == "front_matter":
            lines = re.split(r"\r\n?|\n", source.text[block.start:block.end])
            _bibliographies(doc, path, lines[1:-1])
        elif block.metadata.get("kind") == "link_definition":
            match = _DEFINITION.fullmatch(visible[block.start:block.end])
            definitions.setdefault(_ref_key(match[1]), match[2] or match[3])
        doc.emit(file, occurrence, block.kind, block.start, block.end, level=block.level,
                 title=block.title, label=block.label, read_only=block.read_only, metadata=block.metadata)
    _collect_links(doc, path, definitions, visible)
    return doc.result
