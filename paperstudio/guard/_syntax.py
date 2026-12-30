"""A conservative lexical pass. Opaque TeX and Markdown regions are never expanded."""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from heapq import merge


_NON_NEWLINE = re.compile(r"[^\r\n]")


def _blank(match: re.Match) -> str:
    value = match.group()
    if "\r" not in value and "\n" not in value:
        return " " * len(value)
    return _NON_NEWLINE.sub(" ", value)


_VERBATIM = (
    r"\\verb\*?(?P<sep>[^\sA-Za-z])[^\r\n]*?(?P=sep)"
    r"|\\begin\s*\{(?P<env>[vV]erbatim\*?|lstlisting|minted|comment)\}[\s\S]*?"
    r"\\end\s*\{(?P=env)\}"
)
# Mask only the target of \href. The following display text is ordinary prose.
_TARGET = (
    r"\\(?:url|path|href)\b(?:\s*\[[^\]]*\])?\s*"
    r"\{(?:[^{}\\\r\n]|\\[^\r\n]|\{[^{}\r\n]*\})*\}"
)
_TEX_OPAQUE = re.compile(r"\\\\|\\%|%[^\r\n]*|" + _VERBATIM + "|" + _TARGET)
_MD_TEX_OPAQUE = re.compile(r"\\\\|" + _VERBATIM + "|" + _TARGET)
_FENCE = re.compile(r" {0,3}(\x60{3,}|~{3,})(.*)")
_INLINE_CODE = re.compile(r"(?<!\x60)(\x60+)(?!\x60)[\s\S]*?(?<!\x60)\1(?!\x60)")
_HTML_COMMENT = re.compile(r"<!--[\s\S]*?-->")


def latex_comments(text: str) -> Iterator[str]:
    """Yield raw TeX comment bodies, ignoring escaped and opaque percent signs."""
    for match in _TEX_OPAQUE.finditer(text):
        if text[match.start()] == "%":
            yield text[match.start() + 1:match.end()]


def visible(text: str, markdown: bool) -> tuple[str, bool]:
    """Mask non-prose without changing character offsets. Return any unclosed fence."""
    if not markdown:
        return _TEX_OPAQUE.sub(lambda m: m[0] if m[0] == r"\%" else _blank(m), text), False
    lines = text.splitlines(keepends=True)
    fence = ""
    for i, line in enumerate(lines):
        match = _FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence) and not match[2].strip():
                fence = ""
        elif match:
            fence = match[1]
        else:
            continue
        lines[i] = _NON_NEWLINE.sub(" ", line)
    text = _HTML_COMMENT.sub(_blank, "".join(lines))
    return _MD_TEX_OPAQUE.sub(_blank, _INLINE_CODE.sub(_blank, text)), bool(fence)


_INCLUDE = re.compile(r"\\(?:input|include)\b\s*(?:\{([^{}\\]+)\}|([^\\{}\s%]+))")


def expand_latex_inputs(entry: str, files: dict[str, str], issues: Counter) -> str:
    """Expand a checked, masked source inventory in manuscript order."""
    # Expand only static names found in the provided in-memory project. The
    # compiler's search path and files on the local filesystem are never read.
    occurrences = 0
    expanded_size = 0

    def expand(path: str, chain: tuple[str, ...]) -> str:
        nonlocal occurrences, expanded_size
        if path in chain:
            issues["include_cycle", path] += 1
            return ""
        occurrences += 1
        expanded_size += len(files[path])
        if len(chain) > 100 or occurrences > 10000 or expanded_size > 32_000_000:
            issues["scan_limit", entry] = 1
            return ""

        def include(match):
            name = (match[1] or match[2]).strip()
            extensions = ("",) if posixpath.splitext(name)[1] else (".tex", "")
            for base in ("", posixpath.dirname(path)):
                for ext in extensions:
                    key = posixpath.normpath(posixpath.join(base, name + ext))
                    if key in files:
                        return "\n" + expand(key, chain + (path,)) + "\n"
            issues["missing_include", name] += 1
            return ""

        return _INCLUDE.sub(include, files[path])

    return expand(entry, ())


_MATH_ENVS = {
    "equation", "align", "alignat", "flalign", "gather", "multline", "displaymath",
    "math", "eqnarray",
}
_TOKENS = re.compile(
    r"\\(?P<cmd>begin|end)\s*\{(?P<env>[A-Za-z@*]+)\}"
    r"|\\(?P<text>text(?:normal|rm|up|it|bf|md|sl|sf|tt|sc)?|mbox|hbox)\s*\{"
    r"|\\[()[\]]|\\.|[{}]|\$\$?"
)
_MD_AMOUNT = re.compile(r"\d[\d,.]*(?:\s|$)")
_DOLLAR_ON_LINE = re.compile(r"[^$\n]*\$")
_CITE_CMD = (
    r"(?i:(?:auto|par|paren|text|foot|footfull|full|smart|super|side|short|long|online|no)?"
    r"cite(?:[pt]|al[pt]|author|year(?:par)?|title|num|page|s|pnum|yearnp|np|url|date)?)"
)
_STRUCTURAL_COMMAND = re.compile(
    rf"\\(?:{_CITE_CMD}|begin|end|documentclass|usepackage|input|include|includeonly|"
    r"part|chapter|(?:sub)*section|(?:sub)?paragraph|appendix|title|author|date|maketitle|"
    r"label|[eEcCpCvV]?[rR]ef|eqref|autoref|pageref|nameref|[Cc]refrange|"
    r"bibitem|bibliography|bibliographystyle|addbibresource|printbibliography|"
    r"text(?:normal|rm|up|it|bf|md|sl|sf|tt|sc)?|emph|underline|bfseries|itshape|"
    r"caption|subcaption|centering|includegraphics|item|toprule|midrule|bottomrule|"
    r"cmidrule|hline|cline|multicolumn|multirow|footnote|url|href|path|"
    r"small|large|Large|tiny|normalsize|noindent|par|newline|newpage|clearpage|"
    r"vspace|hspace|newcommand|renewcommand|providecommand|DeclareMathOperator|def)"
)


def is_structural_command(term: str) -> bool:
    """Exclude formatting and document syntax, while retaining user-defined math macros."""
    return term.startswith("\\") and _STRUCTURAL_COMMAND.fullmatch(term) is not None


_LINK = re.compile(
    r"\\(?P<op>label|(?:[eEcCpCvV]?[rR]ef|eqref|autoref|pageref|nameref|[Cc]refrange|Cref|"
    rf"vref|Vref)|{_CITE_CMD}|bibitem)\*?"
    r"(?:\s*\[[^\]]*\])*\s*\{(?P<keys>[^{}\\]*)\}"
)
_NEXT_KEYS = re.compile(r"(?:\s*\[[^\]]*\])*\s*\{([^{}\\]*)\}")
_BRACKET = re.compile(r"(?<!\\)\[([^\[\]\n]*@[^\[\]\n]*)\](?!\(|:)")
_MD_KEY = re.compile(r"(?<![\w.\\])@([\w:.+-]+)")
_HEADING = re.compile(r"(?m)^ {0,3}#{1,6}[ \t]+(.+)$")
_HEADING_ID = re.compile(r"\{#([^}]+)\}$")
_NON_SLUG = re.compile(r"[^\w -]")


def _links(text: str, markdown: bool):
    """Walk masked prose in source order, preserving offsets for editorial edits."""
    def tex():
        for match in _LINK.finditer(text):
            op, end = match["op"].lower(), match.end()
            keys = [key.strip() for key in match["keys"].split(",") if key.strip()]
            if op == "crefrange" or op.endswith("cites"):
                while group := _NEXT_KEYS.match(text, end):
                    keys.extend(key.strip() for key in group[1].split(",") if key.strip())
                    end = group.end()
                    if op == "crefrange":
                        break
            yield match.start(), end, op, keys

    def brackets():
        for match in _BRACKET.finditer(text):
            keys = [k.rstrip(".") for k in _MD_KEY.findall(match[1]) if k.rstrip(".")]
            if keys:
                yield match.start(), match.end(), "cite", keys

    yield from merge(tex(), brackets()) if markdown else tex()


def citation_links(text: str, *, latex: bool = True) -> Iterator[tuple[int, int, str, list[str]]]:
    """Return body citations and inline bibliography definitions from raw source."""
    masked, _ = visible(text, markdown=not latex)
    for start, end, op, keys in _links(masked, not latex):
        if op == "bibitem" or ("cite" in op and op != "nocite"):
            if keys:
                yield start, end, op, keys


def citation_spans(text: str, *, latex: bool = True) -> Iterator[tuple[int, int, list[str]]]:
    """Yield only body citations, never bibliography definitions or inclusion directives."""
    for start, end, op, keys in citation_links(text, latex=latex):
        if op != "bibitem":
            yield start, end, keys


@dataclass
class Syntax:
    issues: Counter[str] = field(default_factory=Counter)
    math: list[str] = field(default_factory=list)
    math_spans: list[tuple[int, int]] = field(default_factory=list)
    labels: Counter[str] = field(default_factory=Counter)
    refs: Counter[str] = field(default_factory=Counter)
    cites: Counter[str] = field(default_factory=Counter)
    bibitems: set[str] = field(default_factory=set)


def _markdown_links(text: str, syntax: Syntax) -> None:
    next_suffix = {}
    for match in _HEADING.finditer(text):
        title = match[1].strip().rstrip("#").strip()
        explicit = _HEADING_ID.search(title)
        if explicit:
            key = explicit[1]
        else:
            base = key = _NON_SLUG.sub("", title.lower()).replace(" ", "-")
            suffix = next_suffix.get(base, 1)
            while key in syntax.labels:
                key = f"{base}-{suffix}"
                suffix += 1
            next_suffix[base] = suffix
        syntax.labels[key] += 1
    for key in re.findall(r"(?m)^ {0,3}\[([^\]\n]+)\]:", text):
        syntax.labels["md:" + key.casefold()] += 1
    for key in re.findall(r"\]\(\s*#([^)\s]+)", text):
        syntax.refs[key] += 1
    for key in re.findall(r"\[(\^[^\]\n]+)\](?!:)|(?<=\])\[([^\]\n]+)\]", text):
        syntax.refs["md:" + (key[0] or key[1]).casefold()] += 1


def scan(text: str, markdown: bool = False) -> Syntax:
    """Inspect already-masked prose, including environments spanning input files."""
    result = Syntax()
    for _, _, op, keys in _links(text, markdown):
        for key in keys:
            if op == "label":
                result.labels[key] += 1
            elif op == "bibitem":
                result.bibitems.add(key)
            elif "cite" in op:
                if not (op == "nocite" and key == "*"):
                    result.cites[key] += 1
            else:
                result.refs[key] += 1
    if markdown:
        _markdown_links(text, result)

    environments = []
    braces = 0
    # A math frame stores its closing token and content offset. A text frame
    # stores its closing brace and depth. Emit only disjoint outer math spans.
    frames: list[tuple[str, int]] = []
    for match in _TOKENS.finditer(text):
        token, env = match[0], match["env"]
        if env:
            if match["cmd"] == "begin":
                environments.append(env)
            elif environments and environments[-1] == env:
                environments.pop()
            else:
                result.issues["environment_balance"] += 1
            if env.rstrip("*") not in _MATH_ENVS:
                continue
        elif token in ("{", "}") or match["text"]:
            if markdown and not frames:
                continue
            if token == "}":
                if frames and frames[-1] == ("}", braces):
                    frames.pop()
                braces -= 1
            else:
                braces += 1
                if match["text"] and frames and frames[-1][0] != "}":
                    frames.append(("}", braces))
            if braces < 0:
                result.issues["brace_balance"] += 1
                braces = 0
            continue
        elif token not in (r"\(", r"\)", r"\[", r"\]", "$", "$$"):
            continue
        if env:
            token = match["cmd"] + ":" + env
        if frames and frames[-1][0] != "}":
            if token == frames[-1][0]:
                _, math_start = frames.pop()
                if not frames:
                    result.math.append(text[math_start:match.start()])
                    result.math_spans.append((math_start, match.start()))
            else:
                result.issues["math_delimiter_balance"] += 1
        elif token in (r"\)", r"\]") or token.startswith("end:"):
            result.issues["math_delimiter_balance"] += 1
        elif markdown and token == "$" and (
            match.end() < len(text) and text[match.end()].isspace()
            or _MD_AMOUNT.match(text, match.end()) and not _DOLLAR_ON_LINE.match(text, match.end())
        ):
            continue
        else:
            closing = "end:" + env if env else {r"\(": r"\)", r"\[": r"\]"}.get(token, token)
            frames.append((closing, match.end()))
    if braces:
        result.issues["brace_balance"] += braces
    if environments:
        result.issues["environment_balance"] += len(environments)
    if frames:
        result.issues["math_delimiter_balance"] += 1
    return result


def without_links(text: str) -> str:
    if "\\" not in text and "@" not in text:
        return text
    parts = []
    end = 0
    for start, stop, _, _ in _links(text, markdown=True):
        if start >= end:
            parts.append(text[end:start])
        parts.append(_NON_NEWLINE.sub(" ", text[max(start, end):stop]))
        end = max(end, stop)
    if not end:
        return text
    parts.append(text[end:])
    return "".join(parts)
