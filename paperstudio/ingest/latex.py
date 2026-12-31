"""Conservative LaTeX block parser with a separate static measurement pass."""

from __future__ import annotations

import re
from bisect import bisect_left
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
_ENV.update(dict.fromkeys(["wrapfigure", "SCfigure", "sidewaysfigure"], "figure"))
_METADATA_WRAPPERS = {"minipage", "center", "tcolorbox", "subequations"}
_DRAWING = re.compile(r"\\(?:begin\s*\{(?:tikzpicture|pgfpicture|axis|groupplot)\*?\}|tikz\b)")
_CONDITIONALS = set((
    "if ifcat ifnum ifdim ifodd ifvmode ifhmode ifmmode ifinner ifvoid ifhbox ifvbox "
    "ifx ifeof iftrue iffalse ifcase ifdefined ifcsname iffontchar ifincsname"
).split())
_BRANCH = re.compile(r"\\\\|\\(if[A-Za-z@]*|fi|else|newif)(?![A-Za-z@])")
_OPERAND = re.compile(r"(?:\s|%[^\r\n]*)*(?:\\[A-Za-z@]+|\\.|.)")
_CLASS = re.compile(r"\\documentclass(?![A-Za-z@])")
_DOCUMENT = re.compile(r"\\begin\s*\{document\}")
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
_STRUCTURE = {"input", "include", "includeonly", "begin", "end"} | _SECTIONS.keys() | _ASSETS.keys()
_INCLUDE = re.compile(r"\\(?:input|include)(?![a-zA-Z@])")
_DRAWING_EXTENSIONS = {".tikz", ".pgf"}
_INCLUDE_EXTENSIONS = {"", ".tex", ".ltx"} | _DRAWING_EXTENSIONS
_BARE_INPUT = re.compile(r"[ \t]*([^\\{}\s%]+)")
_NEW_IF = re.compile(r"\s*\\(if[A-Za-z@]+)")
_NONSPACE = re.compile(r"\S")
_PROSE_AFTER = re.compile(r"[ \t]*(?![ \t\r\n%]|\\(?:begin|end|section|input|include)\b).")
_REF = re.compile(r"\\(label|(?:eq|auto|page|c|C|name|v)?ref|[a-zA-Z]*cite[a-zA-Z]*|caption"
                  r"|includegraphics)\*?(?![a-zA-Z@])")
_TOKEN = re.compile(r"\\\((?:[^\\]|\\(?!\)))*\\\)|"
                    r"\$(?!\$)(?:[^$\\\r\n]|\\.|(?>\r\n?|\n)(?![ \t]*[\r\n]))+\$"
                    r"|\\([a-zA-Z@]+\*?|.)|%[^\r\n]*|\$\$|(?>\r\n|\r|\n)[ \t]*(?:\r\n|\r|\n)")
_OPAQUE = re.compile(r"\\\\|\\%|\\verb\*?([^a-zA-Z\s]).*?\1|%[^\r\n]*")


class _LatexProject(Manuscript):
    def __init__(self, path: Path):
        super().__init__(path, "latex")
        self.graphics_dirs: list[str] = []
        self.expansions = 0
        self.finished = False
        self.include_only: set[str] | None = None
        self.in_appendix = False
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


def _conditional_bounds(text: str, pos: int, cmd: str, conditionals: set[str]):
    """Find the outer else/fi, skipping control sequences used as operands."""
    depth = 1
    otherwise = None
    while True:
        if cmd in {"ifdefined", "newif"} and (operand := _OPERAND.match(text, pos)):
            pos = operand.end()
        nested = _BRANCH.search(text, pos)
        if not nested:
            return None
        cmd, pos = nested[1], nested.end()
        if cmd == "fi":
            depth -= 1
            if not depth:
                return otherwise, nested
        elif cmd == "else" and depth == 1:
            otherwise = nested
        elif cmd in conditionals:
            depth += 1


def _tikz_end(text: str, pos: int) -> int:
    """A short TikZ picture may be a group or a single semicolon-terminated path."""
    while options := _group(text, pos, "["):
        pos = options[1]
    if group := _group(text, pos):
        return group[1]
    while pos < len(text):
        if text[pos] == ";":
            return pos + 1
        if text[pos] == "\\":
            if text.startswith((r"\end{", r"\caption{"), pos):
                return pos
            pos += 2
        elif text[pos] == "{" and (group := _group(text, pos)):
            pos = group[1]
        else:
            pos += 1
    return len(text)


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
            warning = f"{path.name}: unavailable local asset {name!r}"
            if warning not in doc.result.warnings:
                doc.result.warnings.append(warning)


def _wrapper_content(doc: _LatexProject, block: str):
    """Exclude literal examples, declarations and inactive branches inside opaque wrappers."""
    pos = start = 0
    skip_else = {}
    while token := _TOKEN.search(block, pos):
        pos = token.end()
        cmd = (token[1] or "").rstrip("*")
        if cmd in _MACROS:
            pos = _macro_end(block, pos, cmd)
        elif cmd == "endinput":
            pos = len(block)
        elif cmd == "begin" and (arg := _group(block, pos)) and (
            arg[0] == "comment" or _ENV.get(arg[0].rstrip("*")) == "code"
        ):
            close = re.compile(r"\\end\s*\{" + re.escape(arg[0]) + r"\}").search(block, arg[1])
            pos = close.end() if close else len(block)
        elif cmd in doc.conditionals:
            bounds = _conditional_bounds(block, pos, cmd, doc.conditionals)
            if bounds:
                other, close = bounds
                if cmd == "iftrue":
                    if other:
                        skip_else[other.start()] = close.end()
                elif cmd == "iffalse" and other:
                    pos = other.end()
                else:
                    pos = close.end()
            else:
                pos = _unclosed_end(block, pos, cmd)
        elif cmd == "else" and token.start() in skip_else:
            pos = skip_else.pop(token.start())
        else:
            continue
        yield block[start:token.start()]
        start = pos
    yield block[start:]


def _metadata(doc: _LatexProject, path: Path, block: str, metadata: dict):
    if metadata.get("environment", "").rstrip("*") in _METADATA_WRAPPERS | {
        "wrapfigure", "SCfigure", "sidewaysfigure", "figure", "table",
    }:
        block = " ".join(_wrapper_content(doc, block))
    for match in _REF.finditer(block):
        arg = _argument(block, match.end())
        if not arg:
            continue
        cmd, value = match[1], arg[0]
        if cmd == "caption":
            metadata["caption"] = value
        elif cmd == "includegraphics":
            metadata.setdefault("includegraphics", []).append(value)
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
    name = name.strip().strip('"')
    suffix = Path(name.strip()).suffix.lower()
    if "\\" in name or suffix not in _INCLUDE_EXTENSIONS:
        return None
    return doc.resolve(path, name, ("",) if suffix else (".tex", ""))


def _static_inputs(doc: _LatexProject, text: str):
    """Find literal dependencies even inside environments kept as a single node."""
    conditionals = doc.conditionals.copy()
    include_only = doc.include_only
    pos = 0
    skip_else = {}
    while token := _TOKEN.search(text, pos):
        pos = token.end()
        cmd = (token[1] or "").rstrip("*")
        if cmd == "endinput":
            return
        if cmd in {"input", "include", "includeonly"}:
            if arg := _structure_arg(text, pos, cmd):
                name, pos = arg
                if cmd == "includeonly":
                    include_only = _include_set(name)
                elif cmd == "input" or _included(name, include_only):
                    yield name
        elif cmd in _MACROS:
            pos = _macro_end(text, pos, cmd)
        elif cmd == "newif" and (switch := _NEW_IF.match(text, pos)):
            conditionals.add(switch[1])
            pos = switch.end()
        elif cmd in conditionals:
            bounds = _conditional_bounds(text, pos, cmd, conditionals)
            if not bounds:
                pos = _unclosed_end(text, pos, cmd)
                continue
            otherwise, close = bounds
            if cmd == "iftrue":
                if otherwise:
                    skip_else[otherwise.start()] = close.end()
            elif cmd == "iffalse" and otherwise:
                pos = otherwise.end()
            else:
                pos = close.end()
        elif cmd == "else" and token.start() in skip_else:
            pos = skip_else.pop(token.start())
        elif cmd == "end" and (arg := _argument(text, pos)):
            if arg[0] == "document":
                return
            pos = arg[1]
        elif cmd == "begin" and (arg := _argument(text, pos)):
            name, pos = arg
            if _ENV.get(name.rstrip("*")) == "code" or name == "comment":
                close = re.compile(r"\\end\s*\{" + re.escape(name) + r"\}").search(text, pos)
                pos = close.end() if close else len(text)
        elif cmd.isalpha():
            # Arguments of opaque macros are not unconditional includes.
            pos = _args_end(text, pos)


def _include_set(name):
    return {item.strip().strip('"').removesuffix(".tex") for item in name.split(",")}


def _included(name, include_only):
    return include_only is None or name.strip().strip('"').removesuffix(".tex") in include_only


def _add_dependency(doc: _LatexProject, path: Path, ancestors: tuple[Path, ...]) -> None:
    """Count uses in opaque blocks, including transitive uses, without emitting prose."""
    if path in ancestors or len(ancestors) >= 64:
        return
    doc.expansions += 1
    if doc.expansions > 4096:
        raise ValueError("LaTeX include expansion exceeds 4096 file occurrences")
    dependency = doc.add_file(path)
    doc.record_occurrence(dependency)
    # Read-only inputs still participate in reference and symbol checks.
    try:
        text = doc.result.objects[dependency.id].decode("utf-8")
    except UnicodeDecodeError:
        return
    dependency.encoding = "utf-8"
    _collect_inputs(doc, path, _OPAQUE.sub(_mask, text), ancestors + (path,))


def _collect_inputs(doc: _LatexProject, path: Path, text: str, ancestors: tuple[Path, ...]):
    if _INCLUDE.search(text):
        for name in _static_inputs(doc, text):
            if target := _include_target(doc, path, name):
                _add_dependency(doc, target, ancestors)


def _parse(doc: _LatexProject, path: Path, ancestors: tuple[Path, ...] = (),
           container_id: str | None = None):
    from ._visibility import mask_inactive_tex

    if path in ancestors or len(ancestors) >= 64:
        doc.result.warnings.append(f"Cyclic or excessively deep include: {path.name}")
        return
    # Depth alone does not bound repeated includes in a branching acyclic graph.
    doc.expansions += 1
    if doc.expansions > 4096:
        raise ValueError("LaTeX include expansion exceeds 4096 file occurrences")
    file, source, occurrence = doc.occurrence(path)
    text = _OPAQUE.sub(_mask, source.text)
    inactive: list[tuple[int, int]] = []
    visible = mask_inactive_tex(source.text, inactive=inactive)
    containers = []
    comments: list[tuple[int, int]] = []

    def emit(start, end, kind, *, read_only=False, title=None, level=None, **metadata):
        environment = metadata.get("environment", "").rstrip("*")
        reading = visible[start:end]
        if kind == "comment" or environment == "comment":
            kind, read_only = "comment", True
            reading = ""
        if reading != source.text[start:end]:
            metadata["visible_text"] = reading
        if kind not in {"comment", "code", "other"} or environment in _METADATA_WRAPPERS:
            _metadata(doc, path, reading, metadata)
        if level is not None:
            metadata["level"] = level
        if kind in {"title", "running_title"}:
            metadata.setdefault("zone", "frontmatter")
        elif doc.in_appendix:
            metadata.setdefault("zone", "appendix")
        else:
            metadata.setdefault("zone", "main")
        node = doc.emit(file, occurrence, kind, start, end, read_only=read_only,
                        title=title, level=level, metadata=metadata,
                        label=next(iter(metadata.get("labels", [])), None))
        if containers or container_id:
            node.parent_id = containers[-1][1] if containers else container_id
        return node

    def paragraph(start, end):
        # Trailing comments have no continuation. Keep their exact, protected
        # spans separate so they never turn the preceding prose read-only.
        trailing = len(comments)
        while trailing and not _NONSPACE.search(text, comments[trailing - 1][1], end):
            trailing -= 1
            end = comments[trailing][0]
        while start < end and text[start].isspace():
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if end > start:
            # A comment embedded in a sentence belongs to its source span.
            # Protect that span from whole-node rewrites that would drop it.
            emit(start, end, "paragraph", read_only=visible[start:end] != source.text[start:end])
        for left, right in comments[trailing:]:
            emit(left, right, "comment", read_only=True)
        comments.clear()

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
            if _NONSPACE.search(text, pending, start):
                # Preserve a single paragraph across inline or consecutive
                # comment lines. A real blank line is still a paragraph break.
                comments.append((start, pos))
                continue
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
            # The active-source pass collects images at resolved macro call sites.
            pos = _macro_end(text, pos, cmd)
        elif cmd == "newif":
            # The control sequence is an argument, not an opening conditional.
            declaration = _NEW_IF.match(text, pos)
            if declaration:
                doc.conditionals.add(declaration[1])
                pos = declaration.end()
                info["macro"] = cmd
        elif cmd in doc.conditionals:
            # Keep the conditional opaque. Only literal boolean branches have known uses.
            bounds = _conditional_bounds(text, pos, cmd, doc.conditionals)
            if bounds is None:
                pos = _unclosed_end(text, pos, cmd)
                doc.result.warnings.append(f"{file.path}: unclosed conditional \\{cmd}")
            else:
                otherwise, close = bounds
                if cmd == "iftrue":
                    stop = otherwise.start() if otherwise else close.start()
                    _collect_inputs(doc, path, text[pos:stop], ancestors + (path,))
                elif cmd == "iffalse" and otherwise:
                    _collect_inputs(doc, path, text[otherwise.end():close.start()], ancestors + (path,))
                pos = close.end()
            info["conditional"] = cmd
            info["read_only_reason"] = "Review the active conditional branch in the TeX source."
            if cmd in {"iftrue", "iffalse"}:
                # Keep disabled sides out of raw body-node scans even if
                # they occur inside the active branch of an outer test.
                lo = bisect_left(inactive, (start,))
                hi = bisect_left(inactive, (pos,))
                if lo < hi:
                    paragraph(pending, start)
                    for left, right in inactive[lo:hi]:
                        if start < left:
                            emit(start, left, "other", read_only=True, **info)
                        start = min(right, pos)
                        emit(left, start, "comment", read_only=True, **info)
                    if start < pos:
                        emit(start, pos, "other", read_only=True, **info)
                    pending = pos
                    continue
        elif cmd in _STRUCTURE:
            arg = _structure_arg(text, pos, cmd)
            if not arg:
                doc.result.warnings.append(f"{file.path}: dynamic or malformed {cmd}")
                pos = min((i for i in (text.find("\n", pos), text.find("\r", pos)) if i >= 0),
                          default=len(text))
            else:
                name, pos = arg
                if cmd == "includeonly":
                    doc.include_only = _include_set(name)
                    info["command"] = cmd
                elif cmd == "include" and not _included(name, doc.include_only):
                    info.update(include=name, kind_detail="inactive_include")
                elif cmd in {"input", "include"}:
                    info["include"] = name
                    include = _include_target(doc, path, name)
                    if not include:
                        doc.result.warnings.append(f"{file.path}: unresolved or dynamic include {name!r}")
                    elif include.suffix.lower() in _DRAWING_EXTENSIONS:
                        _add_dependency(doc, include, ancestors + (path,))
                        include = None
                elif cmd in _ASSETS:
                    _asset(doc, path, cmd, name)
                elif cmd in _SECTIONS:
                    title, level, kind, readonly = name, _SECTIONS[cmd], "section", False
                    if cmd in {"paragraph", "subparagraph"}:
                        # Preserve editable heading spans and parentage for run-in titles.
                        info["run_in"] = True
                    if label := re.compile(r"\s*\\label\s*\{[^{}]*\}").match(text, pos):
                        pos = label.end()
                elif cmd == "begin" and name == "appendices":
                    # Treat \begin{appendices} as a transparent zone transition rather than an opaque block.
                    doc.in_appendix = True
                    info["environment"] = name
                    info["zone_transition"] = "appendix"
                    info["zone"] = "appendix"
                elif cmd == "begin" and containers and name in {"center", "flushleft", "flushright"}:
                    # A layout wrapper inside a split float must not hide its caption.
                    info["environment"] = name
                elif cmd == "begin" and name != "document":
                    info["environment"] = name
                    kind = doc.environments.get(name.rstrip("*"), "other")
                    readonly = kind in {"other", "code"}
                    depth = 1
                    pairs = re.compile(r"\\(begin|end)\s*\{" + re.escape(name) + r"\}")
                    scan = source.text if kind == "code" or name == "comment" else visible
                    for close in pairs.finditer(scan, pos):
                        depth += 1 if close[1] == "begin" else -1
                        if not depth:
                            break
                    if depth:
                        readonly, pos = True, len(text)
                        doc.result.warnings.append(f"{file.path}: unclosed environment {name}")
                    elif not readonly and (_INCLUDE.search(visible, pos, close.start()) or
                                           (kind in {"figure", "table"} and
                                            _DRAWING.search(visible, pos, close.start()))):
                        # Keep include order and non-overlapping spans even for tables
                        # and other environments split across physical files.
                        open_container, readonly = close.start(), True
                        _metadata(doc, path, visible[pos:close.start()], info)
                        if kind in {"figure", "table"} and (placement := _group(text, pos, "[")):
                            pos = placement[1]
                    else:
                        pos = close.end()
                    if readonly and open_container is None and kind != "code" and name != "comment":
                        _collect_inputs(doc, path, text[start:pos], ancestors + (path,))
                else:
                    info["command"] = cmd
                    if cmd == "end" and name == "document":
                        doc.finished = True
        elif cmd == "tikz":
            info["command"] = cmd
            pos = _tikz_end(text, pos)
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
        elif cmd == "abstract" and (arg := _argument(text, pos)):
            # JHEP / physics / journal classes often declare \abstract{...} before \begin{document}.
            pos = arg[1]
            kind, readonly = "abstract", False
            info["command"] = cmd
        elif cmd in {"title", "icmltitle"}:
            opt = _group(text, pos, "[")
            arg_pos = opt[1] if opt else pos
            arg = _group(text, arg_pos)
            if arg:
                pos = arg[1]
                kind, readonly = "title", False
                title = arg[0].strip()
                info["command"] = cmd
                info["title_arg"] = arg[0]
                if opt:
                    info["short_title_arg"] = opt[0]
            else:
                info["command"] = cmd
        elif cmd in {"icmltitlerunning", "titlerunning", "runningtitle", "shorttitle"}:
            arg = _argument(text, pos)
            if arg:
                pos = arg[1]
                kind, readonly = "running_title", False
                title = arg[0].strip()
                info["command"] = cmd
                info["running_title_arg"] = arg[0]
            else:
                info["command"] = cmd
        elif cmd in {"endinput", "EndOfMain"}:
            info["command"] = cmd
        elif cmd == "appendix":
            doc.in_appendix = True
            info["command"] = cmd
            info["zone_transition"] = "appendix"
            info["zone"] = "appendix"
        elif cmd in {"maketitle", "tableofcontents", "printbibliography",
                     "author", "date", "thanks", "graphicspath", "hypersetup"}:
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
        if doc.finished or cmd == "endinput":
            if _NONSPACE.search(text, pending):
                emit(pending, len(text), "other", read_only=True, kind_detail="after_document")
            return
    paragraph(pending, len(text))


def _entrypoint(directory: Path) -> Path:
    candidates = [p for p in directory.iterdir() if p.suffix.lower() in {".tex", ".ltx"}
                  and not p.name.startswith(".") and p.is_file()
                  and p.resolve().is_relative_to(directory)]
    # A case-insensitive filesystem accepts main.tex for MAIN.tex. Keep the
    # on-disk spelling so the sealed bundle also opens on case-sensitive hosts.
    for candidate in candidates:
        if candidate.name == "main.tex":
            return candidate
    mains = [p for p in candidates if p.name.casefold() == "main.tex"]
    if len(mains) == 1:
        return mains[0]
    if len(candidates) == 1:
        return candidates[0]
    ranked = {}
    included = set()
    for candidate in candidates:
        text = _OPAQUE.sub(_mask, candidate.read_text(encoding="utf-8", errors="replace"))
        ranked[candidate] = bool(_CLASS.search(text)) + bool(_DOCUMENT.search(text))
        if _INCLUDE.search(text):
            project = _LatexProject(candidate)
            for name in _static_inputs(project, text):
                target = _include_target(project, candidate, name)
                if target and target != candidate:
                    included.add(target)
    if ranked:
        # The preamble and the document body may live in separate files.
        roots = ranked.keys() - included or ranked.keys()
        top = max(ranked[p] for p in roots)
        winners = [p for p in roots if ranked[p] == top]
        if len(winners) == 1:
            return winners[0]
    raise ValueError("Select a .tex entrypoint or provide a directory with main.tex")


def ingest_latex(path: str | Path) -> IngestResult:
    from .tex_metrics import attach_tex_metrics

    path = Path(path).resolve(strict=True)
    directory = path.is_dir()
    if directory:
        path = _entrypoint(path)
        if not path.resolve().is_relative_to(path.parent):
            raise ValueError("LaTeX entrypoint outside project directory")
    doc = _LatexProject(path)
    _parse(doc, path)
    doc.collect_assets(tex_support_only=not directory)
    attach_tex_metrics(doc)
    return doc.result
