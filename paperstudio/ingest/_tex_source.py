"""Bounded non-executing traversal of the active TeX stream in source order."""

from __future__ import annotations

import posixpath
import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from . import latex
from .common import _TexPaths, _unsafe_tex_path

_OPAQUE = re.compile(
    r"\\\\|\\%|\\verb\*?([^a-zA-Z\s]).*?\1|%[^\r\n]*|"
    r"\\begin\s*\{(comment|verbatim\*?|Verbatim|lstlisting|minted|filecontents\*?)\}"
)
_LEX = re.compile(r"\\([A-Za-z@]+|.)|\$\$|[{}$]|[^\\{}$\r\n]+", re.S)
_NAME = re.compile(r"\s*(?:\{\s*\\([A-Za-z@]+)\s*\}|\\([A-Za-z@]+))")
_PATH_COMMAND = re.compile(r"\\([A-Za-z@]+)\s*")
_PARAM = re.compile(r"#([1-9])")
_INT_TEST = re.compile(r"\s*([+-]?\d{1,12})\s*([<=>])\s*([+-]?\d{1,12})(?!\d)")
_DYNAMIC = set((
    "catcode csname endcsname expandafter futurelet let directlua write openout read openin "
    "scantokens loop repeat foreach AtBeginDocument AtEndDocument newcommandx "
    "NewDocumentCommand RenewDocumentCommand NewDocumentEnvironment DeclareDocumentCommand "
    "IfFileExists InputIfFileExists IfPackageLoadedTF ifthenelse ifdef ifstrempty unless "
    "import subimport includefrom subincludefrom subfile"
).split())


@dataclass
class _Macro:
    body: str
    arity: int
    default: str | None
    defined: dict

    def substitute(self, text, pos, budget):
        args = []
        if self.default is not None:
            value, pos = latex._group(text, pos, "[") or (self.default, pos)
            args.append(value)
        while len(args) < self.arity:
            if arg := latex._group(text, pos):
                value, pos = arg
            elif operand := latex._OPERAND.match(text, pos):
                value, pos = operand[0].strip(), operand.end()
            else:
                raise ValueError("missing_macro_argument")
            args.append(value)
        cost = len(self.body)
        for i in _PARAM.finditer(self.body):
            cost += len(args[int(i[1]) - 1])
            if cost > budget:
                raise ValueError("expansion_limit")
        return _PARAM.sub(lambda m: args[int(m[1]) - 1], self.body), pos


class SourceWalker:
    """Includes and macro calls share the caller's parser state and source provenance."""

    def __init__(self, root: Path, files: dict[str, bytes] | None, manuscript=None):
        self.root = root.resolve() if files is None else root
        self.files = files
        self.manuscript = manuscript
        self._disk = manuscript.tex_paths if manuscript is not None else _TexPaths(self.root)
        self.issues: list[dict] = []
        self.finished = False
        self.occurrences = Counter()
        self.entry_dir = ""
        self.include_only = None
        self.remaining = 8 * 1024 * 1024
        self.visits = 0
        self.invocations = 0
        self.macro_depth = 0
        self.steps = 0
        self.bindings = {"iftrue": True, "iffalse": False}
        self.scopes: list[dict] = []
        self.conditionals = latex._CONDITIONALS.copy()
        self.theorems = set()

    def issue(self, at, code, detail):
        if len(self.issues) < 256:
            self.issues.append({**at, "code": code, "detail": detail})

    def _bind(self, name, value, *, globally=False):
        if globally:
            for scope in self.scopes:
                scope.pop(name, None)
        elif self.scopes:
            self.scopes[-1].setdefault(name, self.bindings.get(name))
        self.bindings[name] = value

    def literal_path(self, name):
        """Resolve short, argument-free aliases without executing filename tokens."""
        for _ in range(16):
            match = _PATH_COMMAND.search(name)
            if not match:
                break
            macro = self.bindings.get(match[1])
            if not isinstance(macro, _Macro) or macro.arity or len(name) + len(macro.body) > 4096:
                break
            name = name[:match.start()] + macro.body + name[match.end():]
        return name.strip().strip('"')

    def _pop_scope(self, at):
        if not self.scopes:
            self.issue(at, "unmatched_group", "Unexpected closing group")
            return
        for name, value in self.scopes.pop().items():
            if value is None:
                self.bindings.pop(name, None)
            else:
                self.bindings[name] = value

    def _candidates(self, name: str, parent: str):
        if (not name or _unsafe_tex_path(name) or PureWindowsPath(name).anchor
                or any(c in name for c in "\\#{}")
                or posixpath.splitext(name)[1].lower() not in {"", ".tex", ".ltx", ".bbl"}):
            return
        suffixes = ("",) if posixpath.splitext(name)[1] else (".tex", "")
        for base in dict.fromkeys((self.entry_dir if parent else "", posixpath.dirname(parent), "")):
            for suffix in suffixes:
                path = posixpath.normpath(posixpath.join(base, name + suffix))
                if any(part.startswith(".") or part.endswith(".paperproject")
                       for part in path.split("/")):
                    continue
                yield path

    def _read(self, name: str, parent: str):
        paths = self._candidates(name, parent)
        if self.files is not None:
            # The snapshot is authoritative, even if a missing file exists locally.
            return next(((path, self.files[path]) for path in paths if path in self.files), None)
        source = self._disk.find(name, paths, required=True)
        if source is None:
            return None
        if source.stat().st_size > self.remaining:
            raise ValueError("expansion_limit")
        path = source.relative_to(self.root).as_posix()
        if self.manuscript is not None:
            # Retain inputs reached only through resolved macros in the same bundle.
            file = self.manuscript.add_file(source)
            return path, self.manuscript.result.objects[file.id]
        return path, source.read_bytes()

    def visit(self, name, chain=(), caller=None):
        if not chain:
            # Accept a relative Windows entrypoint. Backslashes inside actual
            # TeX arguments remain control sequences, never filesystem separators.
            name = name.replace("\\", "/")
            self.entry_dir = posixpath.dirname(name)
        at = caller or dict(file=name, line=1, page=None, char_start=0, occurrence=1)
        if (len(chain) >= 64 or self.macro_depth + len(chain) > 96
                or self.visits >= 4096 or self.remaining <= 0):
            self.issue(at, "expansion_limit", "File depth, occurrence or size limit reached")
            return
        try:
            source = self._read(name, chain[-1] if chain else "")
            if not source:
                self.issue(at, "unresolved_input", f"Unavailable, unsafe or dynamic input {name!r}")
                return
            path, data = source
            if path in chain:
                self.issue(at, "include_cycle", f"Recursive input {path!r}")
                return
            self.remaining -= len(data)
            if self.remaining < 0:
                self.issue(at, "expansion_limit", "Source byte budget exhausted")
                return
            raw = data.decode("utf-8")
        except (OSError, ValueError, RuntimeError) as exc:
            self.issue(at, "unreadable_input", f"{type(exc).__name__} reading {name!r}")
            return
        self.visits += 1
        self.occurrences[path] += 1
        occurrence = self.occurrences[path]
        lines = [0, *(m.end() for m in re.finditer(r"\r\n?|\n", raw))]

        def locate(pos):
            return dict(file=path, line=bisect_right(lines, pos), page=None,
                        char_start=pos, occurrence=occurrence)

        # Preserve offsets, including in code examples containing percent signs.
        parts, pos = [], 0
        while token := _OPAQUE.search(raw, pos):
            start, end = token.span()
            parts.append(raw[pos:start])
            if env := token[2]:
                close = re.compile(r"\\end\s*\{" + re.escape(env) + r"\}").search(raw, end)
                end = close.end() if close else len(raw)
                if not close:
                    self.issue(locate(start), "unclosed_environment", env)
            masked = env or token[1] or token[0].startswith("%")
            parts.append(re.sub(r"[^\r\n]", " ", raw[start:end]) if masked else token[0])
            pos = end
        text = "".join(parts) + raw[pos:]
        self.scan(text, locate, (*chain, path), ())

    def _define(self, cmd, text, pos, at):
        end = latex._macro_end(text, pos, cmd)
        if cmd == "newtheorem":
            if env := latex._group(text, pos):
                self.theorems.add(env[0])
            return end
        if cmd == "DeclareMathOperator":
            return end
        environment = cmd.endswith("environment")
        if environment and (arg := latex._group(text, pos)):
            name, pos = "begin:" + arg[0], arg[1]
        elif not environment and (match := _NAME.match(text, pos)):
            name, pos = match[1] or match[2], match.end()
        else:
            self.issue(at, "unsupported_definition", cmd)
            return end
        if cmd == "providecommand" and name in self.bindings:
            return end
        arity, default = 0, None
        if cmd in {"def", "gdef", "edef", "xdef"}:
            brace = text.find("{", pos)
            params = text[pos:brace].strip()
            arity = len(params) // 2
            if (cmd in {"edef", "xdef"} or arity > 9
                    or params != "".join(f"#{i+1}" for i in range(arity))):
                self.issue(at, "unsupported_definition", name)
                return end
            pos = brace
        elif option := latex._group(text, pos, "["):
            if not re.fullmatch(r"[0-9]", option[0]):
                self.issue(at, "invalid_macro_arity", name)
                return end
            arity, pos = int(option[0]), option[1]
            if arity and (opt := latex._group(text, pos, "[")):
                default, pos = opt
        for key in ([name, "end:" + name[6:]] if environment else [name]):
            body = latex._group(text, pos)
            if (not body or "#" in _PARAM.sub("", body[0])
                    or any(int(i) > arity for i in _PARAM.findall(body[0]))):
                self.issue(at, "unsupported_definition", name)
                return end
            value, pos = body
            self._bind(key, _Macro(value, arity, default, at), globally=cmd == "gdef")
            arity, default = 0, None
        return end

    def _invoke(self, name, text, pos, at, chain, calls):
        macro = self.bindings[name]
        self.invocations += 1
        if self.macro_depth >= 32 or self.invocations > 16384 or self.remaining <= 0:
            self.issue(at, "expansion_limit", name)
            return latex._args_end(text, pos)
        try:
            expanded, pos = macro.substitute(text, pos, self.remaining)
        except ValueError as exc:
            self.issue(at, str(exc), name)
            return latex._args_end(text, pos)
        if name in calls:
            self.issue(at, "recursive_macro", name)
            return pos
        self.remaining -= len(expanded)
        origin = {**at, "macro": name, "defined_in": macro.defined["file"],
                  "definition_line": macro.defined["line"]}
        self.macro_depth += 1
        self.scan(expanded, lambda _: origin, chain, (*calls, name))
        self.macro_depth -= 1
        return pos

    def _condition(self, cmd, text, pos, at, skip_else, expected_fi):
        if len(skip_else) + len(expected_fi) >= 128:
            self.issue(at, "expansion_limit", "Conditional nesting limit reached")
            return len(text)
        bounds = latex._conditional_bounds(text, pos, cmd, self.conditionals)
        if not bounds:
            self.issue(at, "unclosed_conditional", cmd)
            return len(text)
        other, close = bounds
        active = self.bindings.get(cmd)
        if cmd == "ifdefined" and (operand := latex._OPERAND.match(text, pos)):
            name = operand[0].strip().removeprefix("\\")
            active = True if name in self.bindings else None
            pos = operand.end()
        if cmd == "ifnum" and (test := _INT_TEST.match(text, pos)):
            a, b = int(test[1]), int(test[3])
            active = {"<": a < b, "=": a == b, ">": a > b}[test[2]]
            pos = test.end()
        if active is True:
            if other:
                skip_else[other.start()] = close.end()
            else:
                expected_fi.add(close.start())
            return pos
        if active is False:
            if other:
                expected_fi.add(close.start())
            return other.end() if other else close.end()
        self.issue(at, "unresolved_conditional", cmd)
        return close.end()

    def scan(self, text, locate, chain, calls):
        pos = int(text.startswith("\ufeff"))
        skip_else = {}
        expected_fi = set()
        while not self.finished and (token := _LEX.search(text, pos)):
            pos = token.end()
            cmd = token[1] or ""
            at = locate(token.start())
            # Bound the number of state transitions independently of source size.
            self.steps += 1
            if self.steps > 300_000 or len(self.scopes) > 512:
                self.issue(at, "expansion_limit", "Token or grouping limit reached")
                self.finished = True
                return
            if cmd in latex._MACROS:
                pos = self._define(cmd, text, pos + int(text.startswith("*", pos)), at)
            elif cmd == "newif" and (switch := latex._NEW_IF.match(text, pos)):
                self.conditionals.add(switch[1])
                self._bind(switch[1], False)
                pos = switch.end()
            elif (cmd.endswith(("true", "false")) and (s := re.fullmatch(r"(.+?)(true|false)", cmd))
                  and "if" + s[1] in self.bindings):
                self._bind("if" + s[1], s[2] == "true")
            elif cmd in _DYNAMIC:
                self.issue(at, "dynamic_control", cmd)
                pos = latex._args_end(text, pos)
            elif cmd in self.conditionals or (cmd.startswith("if") and cmd != "iff"
                                              and cmd not in self.bindings):
                pos = self._condition(cmd, text, pos, at, skip_else, expected_fi)
            elif cmd in {"else", "fi"}:
                if token.start() in skip_else:
                    pos = skip_else.pop(token.start())
                elif token.start() in expected_fi:
                    expected_fi.remove(token.start())
                else:
                    self.issue(at, "unmatched_conditional", cmd)
            elif cmd == "endinput":
                return
            elif cmd in {"input", "include", "includeonly"}:
                if not (arg := latex._structure_arg(text, pos, cmd)):
                    self.issue(at, "dynamic_input", cmd)
                    continue
                name, pos = self.literal_path(arg[0]), arg[1]
                if cmd == "includeonly":
                    self.include_only = latex._include_set(name)
                    if "\\" in name:
                        self.issue(at, "dynamic_input", cmd)
                elif cmd != "include" or latex._included(name, self.include_only):
                    self.visit(name, chain, at)
            elif cmd != "EndOfMain" and isinstance(self.bindings.get(cmd), _Macro):
                pos = self._invoke(cmd, text, pos, at, chain, calls)
            else:
                if token[0] == "{" or cmd in {"begingroup", "begin"}:
                    self.scopes.append({})
                if cmd in {"begin", "end"} and (arg := latex._group(text, pos)):
                    name = cmd + ":" + arg[0]
                    if name in self.bindings:
                        pos = self._invoke(name, text, arg[1], at, chain, calls)
                        if cmd == "end":
                            self._pop_scope(at)
                        continue
                pos = self.consume(cmd, token[0], text, pos, at)
                if token[0] == "}" or cmd in {"endgroup", "end"}:
                    self._pop_scope(at)

    def consume(self, cmd, literal, text, pos, at):
        """Consume a token and return the cursor after any literal arguments."""
        raise NotImplementedError
