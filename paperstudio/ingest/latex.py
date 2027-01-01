"""Conservative LaTeX block parser with a separate static measurement pass."""

from __future__ import annotations

import re
from bisect import bisect_left
from pathlib import Path

from paperstudio.models import IngestResult

from .common import Manuscript, _unsafe_tex_path

_SECTIONS = {"part": 0, "chapter": 1, "section": 2, "subsection": 3,
             "subsubsection": 4, "paragraph": 5, "subparagraph": 6}
_ENV = {kind: kind for kind in (
    "abstract theorem lemma proposition corollary definition assumption proof "
    "figure table algorithm equation"
).split()}
_ENV.update(dict.fromkeys("align gather multline alignat flalign displaymath eqnarray".split(),
                           "equation"))
_ENV.update(dict.fromkeys(["enumerate", "itemize", "description"], "list"))
_ENV.update(dict.fromkeys((
    "verbatim Verbatim SaveVerbatim BVerbatim LVerbatim VerbatimOut alltt lstlisting minted filecontents"
).split(), "code"))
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
_TITLES = ("icmltitle", "title")
_RUNNING_TITLES = ("icmltitlerunning", "titlerunning", "runningtitle", "shorttitle")
_TITLE_COMMANDS = {*_TITLES, *_RUNNING_TITLES}
_COLUMN_COMMANDS = _TITLE_COMMANDS | {"input", "include"}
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
_DOCUMENT_COMMANDS = {"NewDocumentCommand", "RenewDocumentCommand", "DeclareDocumentCommand",
                      "ProvideDocumentCommand"}
_MACROS = _DOCUMENT_COMMANDS | {"newcommand", "renewcommand", "providecommand", "DeclareRobustCommand",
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
        self.finished = False
        self.in_appendix = False
        self.conditionals = _CONDITIONALS.copy()
        self.inline = _INLINE.copy()
        self.environments = _ENV.copy()

    def resolve_scope(self):
        """Register source uses in execution order before making editable anchors."""
        from ._tex_scope import analyze_tex

        self.scope = analyze_tex(self.result.entrypoint, root=self.root, manuscript=self)
        self.inputs = {(d.file, d.occurrence, d.char_start): d for d in self.scope.includes}
        for dep in (*self.scope.includes, *self.scope.assets):
            if not dep.path and _unsafe_tex_path(dep.name):
                # Even references rejected before a disk lookup must block a
                # snapshot with the same portable-path diagnostic.
                self.tex_paths.find(dep.name, ())
        for path, count in self.scope.occurrences.items():
            file = self.add_file(self.root / path)
            file.encoding = "utf-8"
            for _ in range(count):
                self.record_occurrence(file)
        for asset in self.scope.assets:
            if asset.path is None and asset.command not in {"input", "include"}:
                warning = f"{asset.file}: unavailable local asset {asset.name!r}"
                if warning not in self.result.warnings:
                    self.result.warnings.append(warning)
        for issue in self.scope.issues:
            if issue["code"] == "expansion_limit":
                # A partial include inventory cannot safely establish editability.
                raise ValueError(f"LaTeX expansion limit: {issue['detail']}")
        if not self.scope.occurrences.get(self.result.entrypoint):
            raise ValueError("Unable to resolve the LaTeX entrypoint")


def _mask(match: re.Match) -> str:
    """Hide comment bodies and inline verbatim commands without moving any offsets."""
    token = match[0]
    if token.startswith("%"):
        return "%" + " " * (len(token) - 1)
    if token.startswith("\\verb"):
        return "v" * len(token)
    return token


def _group(text: str, pos: int, opening="{", *, nested_options=False) -> tuple[str, int] | None:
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
        elif nested_options and ch == "[" and stack[-1] == "]":
            stack.append("]")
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


def _title_args(text: str, pos: int) -> tuple[str, str | None, int] | None:
    short = _group(text, pos, "[")
    main = _group(text, short[1] if short else pos)
    if main:
        return main[0], short[0] if short else None, main[1]
    return None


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
    if command in _DOCUMENT_COMMANDS and (signature := _group(text, pos)):
        pos = signature[1]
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


def _metadata(block: str, metadata: dict):
    """Extract only from the occurrence-specific visible source."""
    for match in _REF.finditer(block):
        arg = _argument(block, match.end())
        if not arg:
            continue
        cmd, value = match[1], arg[0]
        if cmd == "caption":
            metadata["caption"] = value
        elif cmd == "includegraphics":
            metadata.setdefault("includegraphics", []).append(value)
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


def _parse(doc: _LatexProject, path: Path, number: int = 1, container_id: str | None = None,
           *, in_columns: bool = False):
    """Build physical blocks without trying to execute TeX a second time."""
    file, source, occurrence = doc.occurrence(path, number=number)
    text = _OPAQUE.sub(_mask, source.text)
    key = (file.path, number)
    visible = doc.scope.visible[key]
    inactive = doc.scope.inactive.get(key, ())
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
            _metadata(reading, metadata)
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
    columns_end = len(text) if in_columns else 0
    while pos < len(text):
        if pos < columns_end:
            # Only expose title commands and executed inputs inside the layout
            # argument. Keep brackets, authors and affiliations in protected spans.
            token = next((t for t in _TOKEN.finditer(visible, pos, columns_end)
                          if t[1] in _COLUMN_COMMANDS), None)
            stop = token.start() if token else columns_end
            if pending < stop:
                emit(pending, stop, "other", read_only=True, command="twocolumn", zone="frontmatter")
            pending = stop
            if token is None:
                pos = stop
                continue
        elif not (token := _TOKEN.search(text, pos)):
            break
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
            elif cmd in _DOCUMENT_COMMANDS | {"newcommand", "renewcommand", "providecommand",
                                               "DeclareRobustCommand"}:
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
            # Only slice the raw conditional here. The shared scope has already
            # selected the branch and followed every executed include.
            bounds = _conditional_bounds(text, pos, cmd, doc.conditionals)
            if bounds is None:
                pos = _unclosed_end(text, pos, cmd)
                doc.result.warnings.append(f"{file.path}: unclosed conditional \\{cmd}")
            else:
                pos = bounds[1].end()
            info["conditional"] = cmd
            info["read_only_reason"] = "Review the active conditional branch in the TeX source."
            if cmd in {"iftrue", "iffalse", "ifnum"}:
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
                    info["command"] = cmd
                elif cmd in {"input", "include"}:
                    info["include"] = name
                    dep = doc.inputs.get((file.path, number, start))
                    if dep is None:
                        info["kind_detail"] = "inactive_include"
                    elif (dep.path, dep.target_occurrence) not in doc.scope.visible:
                        doc.result.warnings.append(
                            f"{file.path}: unresolved or cyclic include {dep.name!r}"
                        )
                    elif Path(dep.path).suffix.lower() not in _DRAWING_EXTENSIONS:
                        include = dep
                elif cmd in _ASSETS:
                    # Graphic dependencies use the graphics path and bindings
                    # captured at the call, including calls made by macros.
                    if cmd not in {"includegraphics", "includepdf"} and visible[start:pos].strip():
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
                    info["environment"] = name
                    info["zone_transition"] = "appendix"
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
                        _metadata(visible[pos:close.start()], info)
                        if kind in {"figure", "table"} and (placement := _group(text, pos, "[")):
                            pos = placement[1]
                    else:
                        pos = close.end()
                else:
                    info["command"] = cmd
                    if cmd == "end" and name == "document":
                        doc.finished = True
        elif cmd in {"VerbatimInput", "BVerbatimInput", "LVerbatimInput"}:
            kind = "code"
            pos = (_argument(text, pos) or ("", pos))[1]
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
        elif cmd == "twocolumn" and (columns := _group(visible, pos, "[", nested_options=True)):
            paragraph(pending, start)
            pending, columns_end = start, columns[1]
            continue
        elif cmd in _TITLE_COMMANDS:
            info["command"] = cmd
            if args := _title_args(visible, pos):
                value, short, pos = args
                kind = "title" if cmd in _TITLES else "running_title"
                readonly = visible[start:pos] != source.text[start:pos]
                title = value.strip()
                info[f"{kind}_arg"] = value
                if short is not None and kind == "title":
                    info["short_title_arg"] = short
        elif cmd in {"endinput", "EndOfMain"}:
            info["command"] = cmd
        elif cmd == "appendix":
            info["command"] = cmd
            info["zone_transition"] = "appendix"
        elif cmd in {"maketitle", "tableofcontents", "printbibliography",
                     "author", "date", "thanks", "graphicspath", "hypersetup"}:
            if arg := _argument(text, pos):
                pos = arg[1]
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
        # Flush preceding prose in its original zone before emitting the transition.
        if info.get("zone_transition") == "appendix":
            doc.in_appendix = True
        node = emit(start, pos, kind, read_only=readonly, title=title, level=level, **info)
        if open_container is not None:
            containers.append((open_container, node.id))
        elif containers and start == containers[-1][0]:
            containers.pop()
        pending = pos
        if include:
            _parse(doc, doc.root / include.path, include.target_occurrence,
                   containers[-1][1] if containers else container_id, in_columns=start < columns_end)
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
    from ._tex_scope import analyze_tex

    ranked = {}
    included = set()
    for candidate in candidates:
        raw = candidate.read_text(encoding="utf-8", errors="replace")
        # Inspect each candidate in isolation while choosing a project root.
        scope = analyze_tex(candidate.name, {candidate.name: raw})
        text = scope.visible.get((candidate.name, 1), "")
        ranked[candidate] = bool(_CLASS.search(text)) + bool(_DOCUMENT.search(text))
        project = _LatexProject(candidate)
        for dep in scope.includes:
            target = _include_target(project, candidate, dep.name)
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
    doc.resolve_scope()
    _parse(doc, path)
    doc.collect_assets(tex_support_only=not directory)
    attach_tex_metrics(doc)
    return doc.result
