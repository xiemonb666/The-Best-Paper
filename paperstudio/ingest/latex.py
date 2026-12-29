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
_ENV.update(dict.fromkeys("remark example claim fact observation conjecture".split(), "theorem"))
_DRAWING = re.compile(r"\\(?:begin\s*\{(?:tikzpicture|pgfpicture|axis|groupplot)\*?\}|tikz\b)")
_CONDITIONALS = set((
    "if ifcat ifnum ifdim ifodd ifvmode ifhmode ifmmode ifinner ifvoid ifhbox ifvbox "
    "ifx ifeof iftrue iffalse ifcase ifdefined ifcsname iffontchar ifincsname"
).split())
_BRANCH = re.compile(r"\\\\|\\(if[A-Za-z@]*|fi)(?![A-Za-z@])")
_REGISTERS = set((
    "looseness clubpenalty widowpenalty displaywidowpenalty brokenpenalty interlinepenalty "
    "pdfoutput tolerance pretolerance linepenalty hyphenpenalty exhyphenpenalty binoppenalty "
    "relpenalty predisplaypenalty postdisplaypenalty floatingpenalty doublehyphendemerits "
    "finalhyphendemerits adjdemerits badness hbadness vbadness hfuzz vfuzz emergencystretch "
    "parindent parskip baselineskip lineskip hsize vsize textwidth textheight overfullrule "
    "pdfminorversion pdfcompresslevel pdfobjcompresslevel maxdeadcycles"
).split())
_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_UNIT = r"[ \t]*(?:true[ \t]*)?(?:pt|pc|in|bp|cm|mm|dd|cc|sp|em|ex|mu|fil{1,3})\b"
_VALUE = re.compile(
    rf"[ \t]*(?:=[ \t]*)?{_NUMBER}(?:{_UNIT})?"
    rf"(?:[ \t]*(?:plus|minus)[ \t]*{_NUMBER}{_UNIT}){{0,2}}(?:[ \t]*\\relax\b)?"
)
_INDEXED = re.compile(r"[ \t]*\d+")
_EXPLICIT = re.compile(r"[ \t]*=")
_INLINE = set((
    "label ref autoref eqref cref Cref pageref vref nameref textbf textit emph texttt text "
    "textsc textsf textcolor url href footnote noindent LaTeX TeX caption quad qquad ldots "
    "dots xspace ie eg etal iff ifthenelse ifdef ifstrempty"
).split())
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
_DRAWING_EXTENSIONS = {".tikz", ".pgf"}
_INCLUDE_EXTENSIONS = {"", ".tex", ".ltx"} | _DRAWING_EXTENSIONS
_BARE_INPUT = re.compile(r"[ \t]*([^\\{}\s%]+)")
_NEW_IF = re.compile(r"\s*\\(if[A-Za-z@]+)")
_NONSPACE = re.compile(r"\S")
_PROSE_AFTER = re.compile(r"[ \t]*(?![ \t\r\n%]|\\(?:begin|end|section|input|include)\b).")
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
        self.conditionals = _CONDITIONALS.copy()
        self.inline = _INLINE.copy()
        self.environments = _ENV.copy()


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


def _args_end(text: str, pos: int) -> int:
    while arg := _group(text, pos, "[") or _group(text, pos):
        pos = arg[1]
    return pos


def _assignment_end(text: str, pos: int, cmd: str) -> int | None:
    if cmd in {"count", "dimen", "skip", "muskip"} and (index := _INDEXED.match(text, pos)):
        pos = index.end()
    elif cmd not in _REGISTERS and not _EXPLICIT.match(text, pos):
        return None
    value = _VALUE.match(text, pos)
    return value.end() if value else None


def _conditional_end(text: str, pos: int, conditionals: set[str]) -> int | None:
    """Only primitives and declared switches nest. Argument-taking macros don't."""
    depth = 1
    for nested in _BRANCH.finditer(text, pos):
        if nested[1] == "fi":
            depth -= 1
            if not depth:
                return nested.end()
        elif nested[1] in conditionals:
            depth += 1
    return None


def _unclosed_end(text: str, pos: int, cmd: str) -> int:
    # Some packages use \ifx as an ordinary macro. Recover its arguments locally,
    # but do not expose the contents of a genuinely unclosed \iffalse etc.
    return _args_end(text, pos) if cmd == "ifx" else len(text)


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
            return pos if command == "newtheorem" and name else len(text)
        pos = body[1]
    if command == "newtheorem" and (counter := _group(text, pos, "[")):
        pos = counter[1]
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


def _structure_arg(text: str, pos: int, cmd: str) -> tuple[str, int] | None:
    if arg := _argument(text, pos):
        return arg
    if cmd == "input" and (bare := _BARE_INPUT.match(text, pos)):
        return bare[1], bare.end()
    return None


def _include_target(doc: _LatexProject, path: Path, name: str) -> Path | None:
    suffix = Path(name.strip()).suffix.lower()
    if "\\" in name or suffix not in _INCLUDE_EXTENSIONS:
        return None
    return doc.resolve(path, name, ("",) if suffix else (".tex", ""))


def _static_inputs(doc: _LatexProject, text: str):
    """Find literal dependencies even inside environments kept as a single node."""
    conditionals = doc.conditionals.copy()
    pos = 0
    while token := _TOKEN.search(text, pos):
        pos = token.end()
        cmd = (token[1] or "").rstrip("*")
        if cmd in {"input", "include"}:
            if arg := _structure_arg(text, pos, cmd):
                name, pos = arg
                yield name
        elif cmd in _MACROS:
            pos = _macro_end(text, pos, cmd)
        elif cmd == "newif" and (switch := _NEW_IF.match(text, pos)):
            conditionals.add(switch[1])
            pos = switch.end()
        elif cmd in conditionals:
            pos = _conditional_end(text, pos, conditionals) or _unclosed_end(text, pos, cmd)
        elif cmd == "begin" and (arg := _argument(text, pos)):
            name, pos = arg
            if _ENV.get(name.rstrip("*")) == "code" or name == "comment":
                close = re.compile(r"\\end\s*\{" + re.escape(name) + r"\}").search(text, pos)
                pos = close.end() if close else len(text)
        elif cmd.isalpha():
            # Arguments of opaque macros are not unconditional includes.
            pos = _args_end(text, pos)


def _add_dependency(doc: _LatexProject, path: Path) -> None:
    dependency = doc.add_file(path)
    # Read-only inputs still participate in reference and symbol checks.
    try:
        doc.result.objects[dependency.id].decode("utf-8")
    except UnicodeDecodeError:
        return
    dependency.encoding = "utf-8"


def _collect_inputs(doc: _LatexProject):
    # Collect after parsing so a regular, editable occurrence always takes priority
    # over the same file referenced inside a read-only block.
    queue = [path for path in doc.files if path.suffix.lower() in _INCLUDE_EXTENSIONS]
    for path in queue:
        file = doc.files[path]
        raw = doc.result.objects[file.id]
        if b"\\input" not in raw and b"\\include" not in raw:
            continue
        text = _OPAQUE.sub(_mask, raw.decode("utf-8", errors="replace"))
        for name in _static_inputs(doc, text):
            target = _include_target(doc, path, name)
            if target and target not in doc.files:
                if len(queue) >= 4096:
                    raise ValueError("LaTeX include graph exceeds 4096 source files")
                _add_dependency(doc, target)
                queue.append(target)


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
            if cmd == "newtheorem" and (env := _group(text, pos)):
                doc.environments.setdefault(env[0].rstrip("*"), "theorem")
            elif cmd in {"newcommand", "renewcommand", "providecommand", "DeclareRobustCommand"}:
                if macro := re.compile(r"\s*\{?\s*\\([A-Za-z@]+)").match(text, pos):
                    doc.inline.add(macro[1])
            pos = _macro_end(text, pos, cmd)
        elif cmd == "newif":
            # The control sequence is an argument, not an opening conditional.
            declaration = _NEW_IF.match(text, pos)
            if declaration:
                doc.conditionals.add(declaration[1])
                pos = declaration.end()
                info["macro"] = cmd
        elif cmd in doc.conditionals:
            # Do not follow includes or execute either branch of TeX conditionals.
            end = _conditional_end(text, pos, doc.conditionals)
            if end is None:
                end = _unclosed_end(text, pos, cmd)
                doc.result.warnings.append(f"{file.path}: unclosed conditional \\{cmd}")
            pos = end
            info["conditional"] = cmd
            info["read_only_reason"] = "Review the active conditional branch in the TeX source."
        elif cmd in _STRUCTURE:
            arg = _structure_arg(text, pos, cmd)
            if not arg:
                doc.result.warnings.append(f"{file.path}: dynamic or malformed {cmd}")
                pos = min((i for i in (text.find("\n", pos), text.find("\r", pos)) if i >= 0),
                          default=len(text))
            else:
                name, pos = arg
                if cmd in {"input", "include"}:
                    info["include"] = name
                    include = _include_target(doc, path, name)
                    if not include:
                        doc.result.warnings.append(f"{file.path}: unresolved or dynamic include {name!r}")
                    elif include.suffix.lower() in _DRAWING_EXTENSIONS:
                        _add_dependency(doc, include)
                        include = None
                elif cmd in _ASSETS:
                    _asset(doc, path, cmd, name)
                elif cmd in _SECTIONS:
                    title, level, kind, readonly = name, _SECTIONS[cmd], "section", False
                    if label := re.compile(r"\s*\\label\s*\{[^{}]*\}").match(text, pos):
                        pos = label.end()
                elif cmd == "begin" and containers and name in {"center", "flushleft", "flushright"}:
                    # A layout wrapper inside a split float must not hide its caption.
                    info["environment"] = name
                elif cmd == "begin" and name != "document":
                    info["environment"] = name
                    kind = doc.environments.get(name.rstrip("*"), "other")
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
                    elif not readonly and (_INCLUDE.search(text, pos, close.start()) or
                                           (kind == "figure" and _DRAWING.search(text, pos, close.start()))):
                        # Keep include order and non-overlapping spans even for tables
                        # and other environments split across physical files.
                        open_container, readonly = close.start(), True
                        _metadata(doc, path, text[pos:close.start()], info)
                        if kind in {"figure", "table"} and (placement := _group(text, pos, "[")):
                            pos = placement[1]
                    else:
                        pos = close.end()
                else:
                    info["command"] = cmd
        elif cmd.isalpha() and (end := _assignment_end(text, pos, cmd)):
            pos = end
            info["command"] = cmd
        elif cmd in {"allowdisplaybreaks", "centering", "raggedright", "raggedleft"}:
            if option := _group(text, pos, "["):
                pos = option[1]
            info["command"] = cmd
        elif containers and cmd in {"caption", "label"} and (arg := _argument(text, pos)):
            pos = arg[1]
            if cmd == "caption":
                kind, readonly = "paragraph", False
            else:
                info["command"] = cmd
        elif cmd in {"maketitle", "tableofcontents", "appendix", "printbibliography",
                     "title", "author", "date", "thanks", "graphicspath", "hypersetup"}:
            if arg := _argument(text, pos):
                pos = arg[1]
                if cmd == "graphicspath":
                    doc.graphics_dirs = re.findall(r"\{([^{}\\]+)\}", arg[0])
            info["command"] = cmd
        elif cmd.isalpha():
            end = _args_end(text, pos)
            # Unknown inline commands are part of the sentence. Keep standalone
            # controls and opaque wrappers around \input outside editable spans.
            protected = _INCLUDE.search(text, pos, end) or _DRAWING.search(text, start, end)
            if not protected and (
                cmd in doc.inline or "cite" in cmd or _NONSPACE.search(text, pending, start)
                or _PROSE_AFTER.match(text, end)
            ):
                pos = end
                continue
            info["command"] = cmd
            pos = end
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
    _collect_inputs(doc)
    if directory:
        doc.collect_assets()
    return doc.result
