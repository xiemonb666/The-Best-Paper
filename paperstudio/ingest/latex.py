"""Conservative LaTeX block parser. It never executes or expands TeX."""

from __future__ import annotations

import re
from pathlib import Path

from paperstudio.models import IngestResult

from .common import Manuscript

_SECTIONS = {"part": 0, "chapter": 1, "section": 2, "subsection": 3,
             "subsubsection": 4, "paragraph": 5, "subparagraph": 6}
_ENV = {kind: kind for kind in (
    "abstract theorem lemma proposition corollary definition assumption proof "
    "figure table algorithm equation"
).split()}
_ENV.update(dict.fromkeys("align gather multline alignat flalign displaymath eqnarray".split(),
                           "equation"))
_ENV.update(dict.fromkeys(["enumerate", "itemize", "description"], "list"))
_ENV.update(dict.fromkeys(["verbatim", "Verbatim", "lstlisting", "minted"], "code"))
_MACROS = {"newcommand", "renewcommand", "providecommand", "DeclareRobustCommand",
           "newenvironment", "renewenvironment", "newtheorem", "DeclareMathOperator",
           "def", "edef", "gdef", "xdef"}
_ASSETS = {
    "includegraphics": (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg"),
    "bibliography": (".bib",), "addbibresource": (".bib",),
    "bibliographystyle": (".bst",), "usepackage": (".sty",),
    "documentclass": (".cls",), "lstinputlisting": (".py", ".cpp", ".c", ".m", ".r", ".jl"),
    "includepdf": (".pdf",),
}
_STRUCTURE = {"input", "include", "begin", "end"} | _SECTIONS.keys() | _ASSETS.keys()
_INCLUDE = re.compile(r"\\(?:input|include)(?![a-zA-Z@])")
_REF = re.compile(r"\\(label|(?:eq|auto|page|c|C|name|v)?ref|[a-zA-Z]*cite[a-zA-Z]*|caption"
                  r"|includegraphics)\*?(?![a-zA-Z@])")
_TOKEN = re.compile(r"\\\((?:[^\\]|\\(?!\)))*\\\)|\$(?!\$)(?:[^$\\]|\\.)+\$"
                    r"|\\([a-zA-Z@]+\*?|.)|%[^\r\n]*|\$\$|(?>\r\n|\r|\n)[ \t]*(?:\r\n|\r|\n)")
_OPAQUE = re.compile(r"\\\\|\\%|\\verb\*?([^a-zA-Z\s]).*?\1|%[^\r\n]*")


class _LatexProject(Manuscript):
    def __init__(self, path: Path):
        super().__init__(path, "latex")
        self.graphics_dirs: list[str] = []
        self.expansions = 0


def _mask(match: re.Match) -> str:
    """Hide comment bodies and inline verbatim commands without moving any offsets."""
    token = match[0]
    if token.startswith("%"):
        return "%" + " " * (len(token) - 1)
    if token.startswith("\\verb"):
        return "v" * len(token)
    return token


def _group(text: str, pos: int, opening="{") -> tuple[str, int] | None:
    """Read a balanced argument, including nested groups and escaped delimiters."""
    while pos < len(text) and text[pos].isspace():
        pos += 1
    if not text.startswith(opening, pos):
        return None
    start = pos + 1
    stack = ["}" if opening == "{" else "]"]
    pos += 1
    while pos < len(text):
        ch = text[pos]
        if ch == "\\":
            pos += 2
            continue
        if ch == "{":
            stack.append("}")
        elif ch == stack[-1]:
            stack.pop()
            if not stack:
                return text[start:pos], pos + 1
        pos += 1
    return None


def _argument(text: str, pos: int) -> tuple[str, int] | None:
    while optional := _group(text, pos, "["):
        pos = optional[1]
    return _group(text, pos)


def _macro_end(text: str, pos: int, command: str) -> int:
    if command in {"def", "gdef", "edef", "xdef"}:
        brace = text.find("{", pos)
        group = _group(text, brace) if brace >= 0 else None
        return group[1] if group else len(text)
    name = _group(text, pos)
    if name:
        pos = name[1]
    elif bare := re.compile(r"\s*\\[A-Za-z@]+").match(text, pos):
        pos = bare.end()
    for _ in range(2 if command.endswith("environment") else 1):
        body = _argument(text, pos)
        if not body:
            return len(text)
        pos = body[1]
    return pos


def _asset(doc: _LatexProject, path: Path, command: str, raw: str):
    extensions = _ASSETS[command]
    for name in raw.split(","):
        name = name.strip()
        if not name or "\\" in name:
            continue
        suffixes = ("",) if Path(name).suffix.lower() in extensions else extensions
        target = doc.resolve(path, name, suffixes)
        if command == "includegraphics" and not target:
            for directory in doc.graphics_dirs:
                target = doc.resolve(path, f"{directory}/{name}", suffixes)
                if target:
                    break
        if target:
            doc.add_file(target)
        elif command in {"bibliography", "addbibresource", "includegraphics"}:
            doc.result.warnings.append(f"{path.name}: unavailable local asset {name!r}")


def _metadata(doc: _LatexProject, path: Path, block: str, metadata: dict):
    for match in _REF.finditer(block):
        arg = _argument(block, match.end())
        if not arg:
            continue
        cmd, value = match[1], arg[0]
        if cmd == "caption":
            metadata["caption"] = value
        elif cmd == "includegraphics":
            _asset(doc, path, cmd, value)
        else:
            key = "labels" if cmd == "label" else "cites" if "cite" in cmd else "refs"
            metadata.setdefault(key, []).extend(k.strip() for k in value.split(",") if k.strip())


def _parse(doc: _LatexProject, path: Path, ancestors: tuple[Path, ...] = (),
           container_id: str | None = None):
    if path in ancestors or len(ancestors) >= 64:
        doc.result.warnings.append(f"Cyclic or excessively deep include: {path.name}")
        return
    # Depth alone does not bound repeated includes in a branching acyclic graph.
    doc.expansions += 1
    if doc.expansions > 4096:
        raise ValueError("LaTeX include expansion exceeds 4096 file occurrences")
    file, source, occurrence = doc.occurrence(path)
    text = _OPAQUE.sub(_mask, source.text)
    containers = []

    def emit(start, end, kind, *, read_only=False, title=None, level=None, **metadata):
        if kind not in {"comment", "code", "other"}:
            _metadata(doc, path, text[start:end], metadata)
        if level is not None:
            metadata["level"] = level
        node = doc.emit(file, occurrence, kind, start, end, read_only=read_only,
                        title=title, level=level, metadata=metadata,
                        label=next(iter(metadata.get("labels", [])), None))
        if containers or container_id:
            node.parent_id = containers[-1][1] if containers else container_id
        return node

    def paragraph(start, end):
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end > start:
            emit(start, end, "paragraph")

    pos = pending = int(text.startswith("\ufeff"))
    while token := _TOKEN.search(text, pos):
        start, pos = token.span()
        cmd = (token[1] or "").rstrip("*")
        if token[0].isspace() or cmd == "par":
            paragraph(pending, start)
            pending = pos
            continue
        kind, title, level, readonly = "other", None, None, True
        info = {}
        include = None
        open_container = None
        if token[0].startswith("%"):
            kind = "comment"
        elif token[0] == "$$" or cmd == "[":
            kind = "equation"
            delimiter = "$$" if not cmd else r"\]"
            close = text.find(delimiter, pos)
            readonly = close < 0
            pos = len(text) if readonly else close + len(delimiter)
            if readonly:
                doc.result.warnings.append(f"{file.path}: unclosed display math")
        elif cmd in _MACROS:
            info["macro"] = cmd
            pos = _macro_end(text, pos, cmd)
        elif cmd == "newif":
            # The control sequence is an argument, not an opening conditional.
            declaration = re.compile(r"\s*\\if[A-Za-z@]+").match(text, pos)
            if declaration:
                pos = declaration.end()
                info["macro"] = cmd
        elif cmd.startswith("if"):
            # Do not follow includes or execute either branch of TeX conditionals.
            depth = 1
            for nested in re.finditer(r"\\(if[A-Za-z@]*|fi)\b", text[pos:]):
                depth += -1 if nested[1] == "fi" else 1
                if not depth:
                    pos += nested.end()
                    break
            else:
                pos = len(text)
                doc.result.warnings.append(f"{file.path}: unclosed conditional \\{cmd}")
            info["conditional"] = cmd
            info["read_only_reason"] = "Review the active conditional branch in the TeX source."
        elif cmd in _STRUCTURE:
            arg = _argument(text, pos)
            if not arg and cmd == "input" and (bare := re.compile(r"[ \t]*([^\\{}\s%]+)").match(text, pos)):
                arg = (bare[1], bare.end())
            if not arg:
                doc.result.warnings.append(f"{file.path}: dynamic or malformed {cmd}")
                pos = min((i for i in (text.find("\n", pos), text.find("\r", pos)) if i >= 0),
                          default=len(text))
            else:
                name, pos = arg
                if cmd in {"input", "include"}:
                    info["include"] = name
                    if "\\" not in name and Path(name).suffix.lower() in {"", ".tex", ".ltx"}:
                        include = doc.resolve(path, name, ("",) if Path(name).suffix else (".tex", ""))
                    if not include:
                        doc.result.warnings.append(f"{file.path}: unresolved or dynamic include {name!r}")
                elif cmd in _ASSETS:
                    _asset(doc, path, cmd, name)
                elif cmd in _SECTIONS:
                    title, level, kind, readonly = name, _SECTIONS[cmd], "section", False
                    if label := re.compile(r"\s*\\label\s*\{[^{}]*\}").match(text, pos):
                        pos = label.end()
                elif cmd == "begin" and name != "document":
                    info["environment"] = name
                    kind = _ENV.get(name.rstrip("*"), "other")
                    readonly = kind in {"other", "code"}
                    depth = 1
                    pairs = re.compile(r"\\(begin|end)\s*\{" + re.escape(name) + r"\}")
                    for close in pairs.finditer(text, pos):
                        depth += 1 if close[1] == "begin" else -1
                        if not depth:
                            break
                    if depth:
                        readonly, pos = True, len(text)
                        doc.result.warnings.append(f"{file.path}: unclosed environment {name}")
                    elif not readonly and _INCLUDE.search(text, pos, close.start()):
                        # Keep include order and non-overlapping spans even for tables
                        # and other environments split across physical files.
                        open_container, readonly = close.start(), True
                        _metadata(doc, path, text[pos:close.start()], info)
                    else:
                        pos = close.end()
                else:
                    info["command"] = cmd
        elif cmd in {"maketitle", "tableofcontents", "appendix", "printbibliography",
                     "title", "author", "date", "thanks", "graphicspath", "hypersetup"}:
            if arg := _argument(text, pos):
                pos = arg[1]
                if cmd == "graphicspath":
                    doc.graphics_dirs = re.findall(r"\{([^{}\\]+)\}", arg[0])
            info["command"] = cmd
        elif cmd.isalpha() and cmd not in {
            "label", "ref", "autoref", "eqref", "cref", "Cref", "pageref", "vref", "nameref",
            "textbf", "textit", "emph", "texttt", "text", "url", "href", "footnote",
            "noindent", "LaTeX", "TeX", "caption", "quad", "qquad", "ldots", "dots",
        } and "cite" not in cmd:
            info["command"] = cmd
            while arg := _argument(text, pos):
                pos = arg[1]
        else:
            continue
        paragraph(pending, start)
        node = emit(start, pos, kind, read_only=readonly, title=title, level=level, **info)
        if open_container is not None:
            containers.append((open_container, node.id))
        elif containers and start == containers[-1][0]:
            containers.pop()
        pending = pos
        if include:
            _parse(doc, include, ancestors + (path,), containers[-1][1] if containers else container_id)
    paragraph(pending, len(text))


def ingest_latex(path: str | Path) -> IngestResult:
    path = Path(path).resolve(strict=True)
    directory = path.is_dir()
    if directory:
        candidates = list(path.glob("*.tex"))
        if (path / "main.tex").is_file():
            path = path / "main.tex"
        elif len(candidates) == 1:
            path = candidates[0]
        else:
            raise ValueError("Select a .tex entrypoint or provide a directory with main.tex")
        if not path.resolve().is_relative_to(path.parent):
            raise ValueError("LaTeX entrypoint outside project directory")
    doc = _LatexProject(path)
    _parse(doc, path)
    if directory:
        doc.collect_assets()
    return doc.result
