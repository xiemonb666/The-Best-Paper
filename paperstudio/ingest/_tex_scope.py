"""Non-executing TeX stream with original source and expansion provenance."""

from __future__ import annotations

import posixpath
import re
from bisect import bisect_right
from collections import Counter, deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .common import _TexPaths, _unsafe_tex_path

_OPAQUE = re.compile(
    r"\\\\|\\%|%[^\r\n]*(?:\r\n?|\n)?|"
    r"\\(?:verb|Verb)\*?([^a-zA-Z@\s]).*?\1|"
    r"\\begin\s*\{\s*((?:comment|verbatim|(?:Save|B|L)?Verbatim|VerbatimOut|alltt|"
    r"lstlisting|minted|filecontents)\*?)\s*\}|"
    r"\\(?:[BL]?VerbatimInput|inputminted)(?![A-Za-z@])\*?"
)
_TOKEN = re.compile(
    r"\\(?:[a-zA-Z@]+|.)|##|#[1-9]|\s+|[a-zA-Z@]+|[0-9]+|"
    r"[^\\#\s{}\[\]*+<=>;a-zA-Z@0-9-]+|.", re.S
)
_NEW = set((
    "newcommand renewcommand providecommand DeclareRobustCommand newenvironment "
    "renewenvironment newtheorem DeclareMathOperator NewDocumentCommand RenewDocumentCommand "
    "DeclareDocumentCommand ProvideDocumentCommand def gdef edef xdef"
).split())
_DYNAMIC = set((
    "catcode csname endcsname expandafter futurelet let directlua write openout read openin "
    "scantokens loop repeat foreach AtBeginDocument AtEndDocument newcommandx "
    "NewDocumentEnvironment IfFileExists InputIfFileExists IfPackageLoadedTF "
    "ifthenelse ifdef ifstrempty unless import subimport includefrom subincludefrom"
).split())
_CONTENT = set((
    "footnote footnotetext emph textbf textit texttt textrm textsc textsf textsl textup "
    "textnormal text underline mbox makebox hbox vbox fbox parbox colorbox textcolor "
    "resizebox scalebox rotatebox raisebox reflectbox framebox adjustbox subfigure subfloat "
    "caption subcaption captionof section subsection subsubsection chapter part paragraph "
    "subparagraph title author thanks abstract href tikz node item ensuremath centering "
    "noindent begin end begingroup endgroup bgroup egroup label ref eqref cite bibliography "
    "usepackage documentclass addbibresource bibliographystyle"
).split())
_GRAPHICS = (".pdf", ".png", ".jpg", ".jpeg", ".eps", ".svg", ".webp", ".gif")
_DRAWINGS = {".tikz", ".pgf"}
_INPUTS = {"", ".tex", ".ltx", ".bbl"} | _DRAWINGS
_DATA = {".csv", ".dat", ".tsv", ".txt", ".table", ".data"}
_RESOURCES = {
    "bibliography": (".bib",),
    "addbibresource": (".bib",),
    "bibliographystyle": (".bst",),
    "lstinputlisting": (".py", ".cpp", ".c", ".h", ".m", ".r", ".jl", ".txt", ".java",
                        ".rs", ".js", ".ts", ".sh", ".go", ".csv", ".sql", ".tex"),
}
_SPACE = re.compile(r"[^\r\n]+")
_BUILTINS = _CONTENT | _NEW | _DYNAMIC | {
    "input", "include", "includeonly", "graphicspath", "includegraphics", "includepdf",
    "addplot", "pgfplotstableread", "newif", "ifnum", "ifdefined", "else", "fi", "endinput",
}


def _option_end(text, pos):
    stack = ["]" if text[pos] == "[" else "}"]
    pos += 1
    while stack and pos < len(text):
        c = text[pos]
        pos += 1
        if c == "\\":
            pos += 1
        elif c == "%":
            pos = re.compile(r"[^\r\n]*").match(text, pos).end()
        elif c == "{":
            stack.append("}")
        elif c == "[" and stack[-1] == "]":
            stack.append("]")
        elif c == stack[-1]:
            stack.pop()
    return min(pos, len(text))


def _opaque_ranges(text):
    pos = 0
    while match := _OPAQUE.search(text, pos):
        start, pos = match.span()
        if match[0] in {r"\\", r"\%"}:
            continue
        unclosed = None
        if name := match[2]:
            close = re.compile(r"\\end\s*\{\s*" + re.escape(name) + r"\s*\}").search(text, pos)
            if not close:
                unclosed = name
            pos = close.end() if close else len(text)
        elif not match[1] and not match[0].startswith("%"):
            groups = 2 if "inputminted" in match[0] else 1
            while groups:
                pos = re.compile(r"(?:\s|%[^\r\n]*)*").match(text, pos).end()
                if pos == len(text) or text[pos] not in "[{":
                    break
                groups -= int(text[pos] == "{")
                pos = _option_end(text, pos)
        yield start, pos, unclosed


def _masked(text, hidden):
    parts, pos = [], 0
    for start, end in hidden:
        if end > pos:
            parts.append(text[pos:start])
            parts.append(_SPACE.sub(lambda m: " " * len(m[0]), text[max(start, pos):end]))
            pos = end
    return "".join(parts) + text[pos:]


def mask_opaque(text: str) -> str:
    """Mask literal code, verbatim inputs (including labels) and comments."""
    return _masked(text, ((i, j) for i, j, _ in _opaque_ranges(text)))


@dataclass(frozen=True, slots=True)
class SourceSpan:
    """One physical invocation, with 1-based line and visit and half-open character offsets."""

    file: str
    occurrence: int
    char_start: int
    char_end: int
    line: int


@dataclass(frozen=True, slots=True)
class Event(SourceSpan):
    text: str
    parents: tuple[SourceSpan, ...]
    definitions: tuple[SourceSpan, ...]
    macro: str | None


@dataclass(frozen=True, slots=True)
class Dependency(SourceSpan):
    command: str
    name: str
    path: str | None
    parents: tuple[SourceSpan, ...]
    definitions: tuple[SourceSpan, ...]
    target_occurrence: int | None = None


@dataclass
class ScopeResult:
    """Expanded reading events and per-occurrence, offset-preserving raw source views."""

    events: list[Event] = field(default_factory=list)
    occurrences: Counter[str] = field(default_factory=Counter)
    includes: list[Dependency] = field(default_factory=list)
    assets: list[Dependency] = field(default_factory=list)
    resources: list[Dependency] = field(default_factory=list)
    issues: list[dict] = field(default_factory=list)
    visible: dict[tuple[str, int], str] = field(default_factory=dict)
    inactive: dict[tuple[str, int], list[tuple[int, int]]] = field(default_factory=dict)
    theorems: set[str] = field(default_factory=set)

    @property
    def projection(self) -> str:
        return "".join(event.text for event in self.events)

    def dependencies_for(self, file: str, start: int, end: int,
                         occurrence: int | None = None) -> list[Dependency]:
        """Include files loaded transitively through a drawing at its caller's span."""
        return [dep for dep in self.assets if any(
            span.file == file and (occurrence is None or span.occurrence == occurrence)
            and start < span.char_end and span.char_start < end
            for span in (dep, *dep.parents)
        )]

    def assets_for(self, file: str, start: int, end: int,
                   occurrence: int | None = None) -> set[str]:
        return {dep.path for dep in self.dependencies_for(file, start, end, occurrence) if dep.path}


@dataclass(frozen=True, slots=True)
class _Token:
    value: str
    start: int
    end: int
    definitions: tuple[SourceSpan, ...] = ()
    macro: str | None = None


def _lex(text, hidden=()):
    pos = int(text.startswith("\ufeff"))
    for start, end in [*hidden, (len(text), len(text))]:
        for m in _TOKEN.finditer(text, pos, start):
            yield _Token(m[0], m.start(), m.end())
        pos = end


def _join(tokens):
    return "".join(t.value for t in tokens)


class _Stream:
    """Push replacement tokens ahead of input without re-lexing control words."""

    def __init__(self, tokens):
        self.source = iter(tokens)
        self.pending = deque()
        self.end = 0

    def peek(self):
        if not self.pending:
            token = next(self.source, None)
            if token is None:
                return ""
            self.pending.append(token)
        return self.pending[0].value

    def take(self):
        if not self.peek():
            raise ValueError("missing_argument")
        item = self.pending.popleft()
        self.end = item.end
        return item

    def spaces(self):
        while self.peek().isspace():
            self.take()

    def accept(self, value):
        if self.peek() == value:
            self.take()
            return True
        return False

    def group(self, opening="{"):
        self.spaces()
        if not self.accept(opening):
            return None
        stack = ["}" if opening == "{" else "]"]
        items = []
        while stack:
            item = self.take()
            if item.value == "{":
                stack.append("}")
            elif item.value == "[" and stack[-1] == "]":
                stack.append("]")
            elif item.value == stack[-1]:
                stack.pop()
                if not stack:
                    break
            items.append(item)
        return items

    def argument(self):
        if (items := self.group()) is None:
            raise ValueError("missing_argument")
        return items

    def single(self):
        """An unbraced mandatory argument consumes one token even in a text run."""
        self.spaces()
        item = self.take()
        if len(item.value) == 1 or item.value.startswith("\\"):
            return item
        mid = item.start + 1 if not item.definitions else item.end
        self.pending.appendleft(_Token(item.value[1:], mid, item.end, item.definitions, item.macro))
        self.end = mid
        return _Token(item.value[0], item.start, mid, item.definitions, item.macro)

    def options(self):
        values = []
        while (arg := self.group("[")) is not None:
            values.append("[" + _join(arg) + "]")
        return "".join(values)


@dataclass(slots=True)
class _Macro:
    defined: SourceSpan
    parameters: list
    body: list[_Token]


def _parameters(spec):
    stream = _Stream(spec)
    params = []
    while stream.peek():
        stream.spaces()
        if not stream.peek():
            break
        kind = stream.single().value
        if kind in {"+", "!"}:
            continue
        if kind not in {"m", "o", "O", "s"} or len(params) >= 9:
            raise ValueError("unsupported_definition")
        params.append((kind, stream.argument() if kind == "O" else []))
    return params


@dataclass(slots=True)
class _Frame:
    file: str
    occurrence: int
    parents: tuple[SourceSpan, ...]
    lines: list[int]
    hidden: list[tuple[int, int]]
    inactive: list[tuple[int, int]]
    last_fi: int

    def span(self, token, end=None):
        return SourceSpan(self.file, self.occurrence, token.start, end or token.end,
                          bisect_right(self.lines, token.start))

    def hide(self, token, end, *, branch=False):
        if token.definitions:
            return
        for intervals in (self.hidden, self.inactive) if branch else (self.hidden,):
            if intervals and intervals[-1][1] == token.start:
                intervals[-1] = (intervals[-1][0], end)
            else:
                intervals.append((token.start, end))


def analyze_tex(
    entrypoint: str, files: Mapping[str, bytes | str] | None = None, *,
    root: Path | None = None, manuscript=None,
    input_lookup: Callable[[str, str], tuple[str, bytes] | None] | None = None,
) -> ScopeResult:
    """Read one entrypoint in execution order, without interpreting arbitrary TeX.

    A supplied snapshot is authoritative. An explicit input_lookup (used by portable
    bundle validation) owns path validation and sees raw references, even unsafe ones.
    Unsupported control flow and exhausted expansion budgets produce located issues.
    """
    entry = str(entrypoint).replace("\\", "/")
    root = Path(root or (manuscript.root if manuscript is not None else "."))
    engine = _Scope(entry, files, root if files is not None else root.resolve(),
                    manuscript, input_lookup)
    at = SourceSpan(entry, 1, 0, 0, 1)
    try:
        resolved = engine.resolve(entry, "", source=True)
        if resolved:
            engine.visit(resolved, at)
        else:
            engine.issue(at, "unresolved_input", entry)
    except (OSError, RuntimeError, ValueError) as exc:
        engine.issue(at, "unreadable_input", type(exc).__name__)
    for _, _, start in engine.branches:
        engine.issue(start, "unclosed_conditional", "Missing fi")
    if engine.scopes:
        engine.issue(at, "incomplete_source", "Unclosed groups")
    return engine.result


def project_tex(text: str) -> str:
    return analyze_tex("fragment.tex", {"fragment.tex": text}).projection


def active_tex(text: str) -> str:
    result = analyze_tex("fragment.tex", {"fragment.tex": text})
    if ("fragment.tex", 1) in result.visible:
        return result.visible["fragment.tex", 1]
    return _masked(text, [(0, len(text))])


class _Scope:
    def __init__(self, entry, files, root, manuscript, input_lookup):
        self.result = ScopeResult()
        self.entry_dir = posixpath.dirname(entry)
        self.files = files
        self.root = root
        self.manuscript = manuscript
        self.lookup = input_lookup
        self.disk = manuscript.tex_paths if manuscript is not None else _TexPaths(root)
        self.bindings = {"iftrue": True, "iffalse": False}
        self.scopes = []
        self.branches = []
        self.include_only = None
        self.finished = False
        self.remaining = 8 * 1024 * 1024
        self.visits = self.steps = self.expansions = 0

    def issue(self, at, code, detail):
        self.result.issues.append(dict(
            file=at.file, occurrence=at.occurrence, char_start=at.char_start,
            line=at.line, page=None, code=code, detail=detail,
        ))

    def bind(self, name, value, globally=False):
        if globally:
            for scope in self.scopes:
                scope.pop(name, None)
        elif self.scopes:
            self.scopes[-1].setdefault(name, self.bindings.get(name))
        self.bindings[name] = value

    def pop(self, at):
        if not self.scopes:
            self.issue(at, "unmatched_group", "Unexpected closing group")
            return
        for key, value in self.scopes.pop().items():
            if value is None:
                self.bindings.pop(key, None)
            else:
                self.bindings[key] = value

    def candidates(self, name, parent, suffixes, dirs):
        bases = dict.fromkeys((self.entry_dir if parent else "", posixpath.dirname(parent), ""))
        for directory in ("", *dirs):
            if _unsafe_tex_path(directory) or "\\" in directory:
                continue
            for base in bases:
                for suffix in suffixes:
                    path = posixpath.normpath(posixpath.join(base, directory, name + suffix))
                    if all(not p.startswith(".") and not p.casefold().endswith(".paperproject")
                           for p in path.split("/")):
                        yield path

    def resolve(self, name, parent, *, source=False, graphics=False, dirs=(), resource=None):
        if source and self.lookup is not None:
            return self.lookup(name, parent)
        ext = posixpath.splitext(name)[1].lower()
        if (not name or _unsafe_tex_path(name) or any(c in name for c in "\\#{}")
                or len(name) > 4096):
            return None
        if resource:
            allowed = _RESOURCES[resource]
            if ext and ext not in allowed:
                return None
            suffixes = ("",) if ext else allowed
        elif source:
            if ext not in _INPUTS:
                return None
            suffixes = ("",) if ext else (".tex", "", ".ltx")
        elif graphics:
            if ext and ext not in _GRAPHICS and ext not in _DRAWINGS:
                return None
            suffixes = ("",) if ext else _GRAPHICS
        else:
            if ext not in _DATA:
                return None
            suffixes = ("",)
        paths = self.candidates(name, parent, suffixes, dirs)
        if self.files is not None:
            return next(((p, self.files[p]) for p in paths if p in self.files), None)
        path = self.disk.find(name, paths, required=not resource)
        if path is None:
            return None
        if source and path.stat().st_size > self.remaining:
            raise ValueError("expansion_limit")
        if self.manuscript is not None:
            file = self.manuscript.add_file(path)
            data = self.manuscript.result.objects[file.id]
        else:
            data = path.read_bytes() if source else b""
        return path.relative_to(self.root).as_posix(), data

    def visit(self, resolved, at, parents=()):
        path, data = resolved
        if any(parent.file == path for parent in parents):
            self.issue(at, "include_cycle", path)
            return
        self.visits += 1
        if self.lookup is None or path in self.result.occurrences:
            self.remaining -= len(data)
        if len(parents) >= 64 or self.visits > 4096 or self.remaining < 0:
            self.issue(at, "expansion_limit", "Source size or include depth exceeded")
            self.finished = True
            return
        try:
            text = data if isinstance(data, str) else data.decode("utf-8")
        except UnicodeDecodeError:
            self.issue(at, "unreadable_input", path)
            return
        self.result.occurrences[path] += 1
        occurrence = self.result.occurrences[path]
        frame = _Frame(path, occurrence, parents,
                       [0, *(m.end() for m in re.finditer(r"\r\n?|\n", text))], [], [],
                       text.rfind(r"\fi"))
        opaque = []
        for i, j, error in _opaque_ranges(text):
            opaque.append((i, j))
            if error:
                self.issue(frame.span(_Token("", i, j)), "unclosed_environment", error)
        stream = _Stream(_lex(text, opaque))
        self.scan(frame, stream)
        if stream.end < len(text):
            frame.hidden.append((stream.end, len(text)))
        self.result.visible[path, occurrence] = _masked(text, sorted(opaque + frame.hidden))
        self.result.inactive[path, occurrence] = frame.inactive

    def define(self, cmd, token, stream, frame):
        stream.accept("*")
        stream.spaces()
        name = (_join(stream.argument()).strip() if stream.peek() == "{"
                else stream.take().value).removeprefix("\\")
        if cmd == "newtheorem":
            stream.options()
            stream.argument()
            stream.group("[")
            self.result.theorems.add(name)
            return
        env = cmd.endswith("environment")
        params = []
        if cmd in {"def", "gdef", "edef", "xdef"}:
            values = []
            while stream.peek() and stream.peek() != "{":
                values.append(stream.take().value)
            spec = "".join(values).strip()
            params = [("m", [])] * (len(spec) // 2)
            if (len(params) > 9 or spec != "".join(f"#{i+1}" for i in range(len(params)))
                    or cmd in {"edef", "xdef"}):
                stream.argument()
                raise ValueError("unsupported_definition")
        elif cmd.endswith("DocumentCommand"):
            spec = stream.argument()
            try:
                params = _parameters(spec)
            except ValueError:
                stream.argument()
                raise
        elif (arity := stream.group("[")) is not None:
            value = _join(arity).strip()
            if not re.fullmatch("[0-9]", value):
                stream.options()
                stream.argument()
                raise ValueError("invalid_macro_arity")
            params = [("m", [])] * int(value)
            if params and (option := stream.group("[")) is not None:
                params[0] = ("O", option)
        body = stream.argument()
        closing = stream.argument() if env else None
        if cmd == "DeclareMathOperator":
            return
        if (cmd in {"providecommand", "ProvideDocumentCommand"}
                and (name in self.bindings or name in _BUILTINS)):
            return
        defined = frame.span(token, stream.end)
        self.bind("begin:" + name if env else name, _Macro(defined, params, body), cmd == "gdef")
        if env:
            self.bind("end:" + name, _Macro(defined, [], closing))

    def expand(self, token, name, stream):
        macro = self.bindings[name]
        self.expansions += 1
        if self.expansions > 16384 or len(token.definitions) >= 32:
            raise ValueError("expansion_limit")
        args = {}
        for index, (kind, default) in enumerate(macro.parameters, 1):
            if kind == "m":
                arg = stream.group()
                if arg is None:
                    arg = [stream.single()]
            elif kind == "s":
                arg = [stream.take()] if stream.peek() == "*" else []
            else:
                arg = stream.group("[")
                if arg is None:
                    arg = default
            args[f"#{index}"] = arg
        if macro.defined in token.definitions:
            raise ValueError("recursive_macro")
        defs = (*token.definitions, macro.defined)
        expanded = []
        for part in macro.body:
            if part.value.startswith("#") and part.value not in args and part.value != "##":
                raise ValueError("invalid_macro_parameter")
            for item in args.get(part.value, (part,)):
                self.remaining -= len(item.value)
                if self.remaining < 0:
                    raise ValueError("expansion_limit")
                value = "#" if item.value == "##" else item.value
                expanded.append(_Token(value, token.start, stream.end, defs, name))
        stream.pending.extendleft(reversed(expanded))
        return macro.defined

    def literal(self, items):
        stream = _Stream(items)
        parts, definitions = [], []
        while stream.peek():
            item = stream.take()
            name = item.value.removeprefix("\\")
            if item.value.startswith("\\") and isinstance(self.bindings.get(name), _Macro):
                if re.fullmatch(r"[a-zA-Z@]+", name):
                    stream.spaces()
                definitions.append(self.expand(item, name, stream))
            else:
                parts.append(item.value)
        return "".join(parts).strip().strip('"'), tuple(dict.fromkeys(definitions))

    def emit(self, frame, token, end, value):
        at = frame.span(token, end)
        events = self.result.events
        if (events and re.fullmatch(r"\\[A-Za-z@]+", events[-1].text)
                and re.match(r"[A-Za-z@]", value)):
            value = " " + value
        events.append(Event(at.file, at.occurrence, at.char_start, at.char_end, at.line,
                            value, frame.parents, token.definitions, token.macro))

    def include(self, cmd, token, frame, stream):
        items = stream.group()
        if items is None:
            items = []
            while (stream.peek() and not stream.peek().isspace()
                   and stream.peek() not in {"{", "}"} and not stream.peek().startswith("\\")):
                items.append(stream.take())
        name, defs = self.literal(items)
        at = frame.span(token, stream.end)
        if cmd == "includeonly":
            self.include_only = {x.strip().removesuffix(".tex") for x in name.split(",")}
            return
        if (cmd == "include" and self.include_only is not None
                and name.removesuffix(".tex") not in self.include_only):
            frame.hide(token, stream.end)
            return
        resolved = self.resolve(name, frame.file, source=True)
        path = resolved[0] if resolved else None
        parents = (*frame.parents, at)
        visit = (self.result.occurrences[path] + 1 if path and
                 all(p.file != path for p in parents) else None)
        dep = Dependency(at.file, at.occurrence, at.char_start, at.char_end, at.line,
                         cmd, name, path, frame.parents, token.definitions + defs, visit)
        self.result.includes.append(dep)
        if posixpath.splitext(path or name)[1].lower() in _DRAWINGS:
            self.result.assets.append(dep)
        if resolved:
            self.visit(resolved, at, parents)
        else:
            self.issue(at, "unresolved_input", name)

    def resource(self, cmd, token, frame, stream):
        """Record local references separately from required visual evidence.

        A bibliography style can be provided by the installed TeX distribution.
        Consumers decide whether such a resource must exist in the sealed tree.
        """
        options = stream.options()
        names, defs = self.literal(stream.argument())
        at = frame.span(token, stream.end)
        for name in names.split(",") if cmd == "bibliography" else [names]:
            name = name.strip().strip('"')
            resolved = self.resolve(name, frame.file, resource=cmd)
            self.result.resources.append(Dependency(
                at.file, at.occurrence, at.char_start, at.char_end, at.line, cmd, name,
                resolved[0] if resolved else None, frame.parents, token.definitions + defs,
            ))
        if cmd == "lstinputlisting":
            options = ""  # A literal listing's frame label cannot supply a section.
        self.emit(frame, token, stream.end, token.value + options + "{" + names + "}")

    def asset(self, cmd, token, frame, stream):
        graphics = cmd in {"includegraphics", "includepdf"}
        prefix = token.value
        if cmd == "addplot":
            if stream.accept("3"):
                prefix += "3"
            stream.spaces()
            if stream.accept("+"):
                prefix += "+"
            prefix += stream.options()
            if not stream.accept("table"):
                self.emit(frame, token, stream.end, prefix + " ")
                return
            prefix += " table"
        elif stream.accept("*"):
            prefix += "*"
        prefix += stream.options()
        items = stream.group()
        if items is None:
            if cmd != "addplot" or not stream.peek().startswith("\\"):
                raise ValueError("missing_argument")
            items = [stream.take()]
        name, defs = self.literal(items)
        dirs = ()
        if graphics and (search := self.bindings.get(":graphicspath")):
            value, extra = self.literal(search)
            dirs = re.findall(r"\{([^{}]+)\}", value)
            defs += extra
        at = frame.span(token, stream.end)
        self.emit(frame, token, stream.end, prefix + "{" + name + "}")
        table = self.bindings.get(":table:" + name)
        if not graphics and isinstance(table, Dependency):
            name, path = table.name, table.path
            defs += (*table.definitions, table)
        elif not graphics and ("\n" in name or "\\\\" in name) and not name.endswith(tuple(_DATA)):
            return  # PGFPlots also takes literal rows as an argument.
        else:
            resolved = self.resolve(name, frame.file, graphics=graphics, dirs=dirs)
            path = resolved[0] if resolved else None
        dep = Dependency(at.file, at.occurrence, at.char_start, at.char_end, at.line,
                         cmd, name, path, frame.parents, token.definitions + defs)
        self.result.assets.append(dep)
        if not path:
            self.issue(at, "unresolved_asset", name)
        if cmd == "pgfplotstableread":
            stream.spaces()
            if stream.peek().startswith("\\"):
                output = stream.take()
                self.bind(":table:" + output.value, dep)
                self.emit(frame, output, output.end, output.value)

    def number(self, stream):
        stream.spaces()
        sign = -1 if stream.accept("-") else 1
        if sign == 1:
            stream.accept("+")
        stream.spaces()
        while stream.peek().startswith("\\") and isinstance(
                self.bindings.get(stream.peek()[1:]), _Macro):
            item = stream.take()
            self.expand(item, item.value[1:], stream)
            stream.spaces()
        if not re.fullmatch("[0-9]{1,18}", stream.peek()):
            raise ValueError("unresolved_conditional")
        return sign * int(stream.take().value)

    def condition(self, cmd, token, frame, stream, active):
        at = frame.span(token)
        truth = self.bindings.get(cmd)
        if cmd == "ifdefined":
            name = stream.single().value.removeprefix("\\")
            truth = name in self.bindings or name in _BUILTINS
        elif cmd == "ifnum" and active:
            try:
                a = self.number(stream)
                op = stream.single().value
                b = self.number(stream)
                truth = {"<": a < b, "=": a == b, ">": a > b}.get(op)
            except ValueError:
                truth = None
        if active and truth is None:
            self.issue(at, "unresolved_conditional", cmd)
        self.branches.append((active and truth is True, active and truth is False, at))
        frame.hide(token, stream.end, branch=True)

    def scan(self, frame, stream):
        while not self.finished and stream.peek():
            token = stream.take()
            at = frame.span(token)
            self.steps += 1
            if self.steps > 600_000 or len(self.scopes) > 512 or len(self.branches) > 128:
                self.issue(at, "expansion_limit", "Token or grouping limit reached")
                self.finished = True
                return
            cmd = token.value[1:] if token.value.startswith("\\") else ""
            active = not self.branches or self.branches[-1][0]
            try:
                if cmd in {"else", "fi"}:
                    if self.branches:
                        _, other, opening = self.branches.pop()
                        if cmd == "else":
                            self.branches.append((other, False, opening))
                    else:
                        self.issue(at, "unmatched_conditional", cmd)
                    frame.hide(token, stream.end, branch=True)
                elif cmd == "newif":
                    switch = stream.single().value.removeprefix("\\")
                    if active:
                        self.bind(switch, False)
                    frame.hide(token, stream.end, branch=not active)
                elif (cmd.startswith("if") and cmd != "iff" and cmd not in _DYNAMIC
                      and not isinstance(self.bindings.get(cmd), _Macro)):
                    if cmd == "ifx" and token.start > frame.last_fi and not token.definitions:
                        self.issue(at, "unresolved_conditional", cmd)
                        for _ in range(2):
                            if stream.group() is None and stream.peek().startswith("\\"):
                                stream.take()
                        frame.hide(token, stream.end)
                        continue
                    self.condition(cmd, token, frame, stream, active)
                elif not active:
                    frame.hide(token, stream.end, branch=True)
                elif cmd in _NEW:
                    self.define(cmd, token, stream, frame)
                    frame.hide(token, stream.end)
                elif (cmd.endswith(("true", "false")) and (m := re.fullmatch(r"(.+?)(true|false)", cmd))
                      and "if" + m[1] in self.bindings):
                    self.bind("if" + m[1], m[2] == "true")
                    frame.hide(token, stream.end)
                elif cmd == "endinput":
                    frame.hide(token, stream.end)
                    return
                elif cmd in {"input", "include", "subfile", "includeonly"}:
                    self.include(cmd, token, frame, stream)
                elif cmd != "EndOfMain" and isinstance(self.bindings.get(cmd), _Macro):
                    self.expand(token, cmd, stream)
                elif cmd == "graphicspath":
                    dirs = stream.argument()
                    self.bind(":graphicspath", dirs)
                    self.emit(frame, token, stream.end, token.value + "{" + _join(dirs) + "}")
                elif cmd in {"includegraphics", "includepdf", "addplot", "pgfplotstableread"}:
                    self.asset(cmd, token, frame, stream)
                elif cmd in _RESOURCES:
                    self.resource(cmd, token, frame, stream)
                elif cmd in {"begin", "end"}:
                    name = _join(stream.argument()).strip()
                    key = cmd + ":" + name
                    if cmd == "begin":
                        self.scopes.append({})
                    if key in self.bindings:
                        if cmd == "end":
                            stream.pending.appendleft(_Token("\x00:end", token.start, stream.end,
                                                            token.definitions, token.macro))
                        self.expand(token, key, stream)
                    else:
                        self.emit(frame, token, stream.end, token.value + "{" + name + "}")
                        if cmd == "end":
                            # A source fragment can have a document terminator
                            # without a matching preamble. It still ends input.
                            if self.scopes or name != "document":
                                self.pop(at)
                            if name == "document":
                                self.finished = True

                elif token.value == "\x00:end":
                    self.pop(at)
                elif cmd in _DYNAMIC:
                    self.issue(at, "dynamic_control", cmd)
                    while stream.group("[") is not None or stream.group() is not None:
                        pass
                    if cmd not in {"ifthenelse", "ifdef", "ifstrempty"}:
                        frame.hide(token, stream.end)
                elif cmd.isalpha() and cmd not in _CONTENT and stream.peek() in {"{", "["}:
                    # Unknown wrappers may store their arguments without running them.
                    value = token.value
                    while stream.peek() in {"{", "["}:
                        opening = stream.peek()
                        body = _join(stream.group(opening))
                        if re.search(r"\\(?:input|include|section|subsection|chapter|begin|end)\b", body):
                            body = ""
                        value += opening + body + ("}" if opening == "{" else "]")
                    self.emit(frame, token, stream.end, value)
                else:
                    if token.value == "{" or cmd in {"begingroup", "bgroup"}:
                        self.scopes.append({})
                    elif token.value == "}" or cmd in {"endgroup", "egroup"}:
                        self.pop(at)
                    self.emit(frame, token, stream.end, token.value)
            except ValueError as exc:
                self.issue(at, str(exc), cmd)
                frame.hide(token, stream.end, branch=not active)
                if str(exc) == "expansion_limit":
                    self.finished = True
            except OSError as exc:
                self.issue(at, "unreadable_input", type(exc).__name__)
