"""A conservative lexical pass. Opaque TeX and Markdown regions are never expanded."""

from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from heapq import merge


def _blank(match: re.Match) -> str:
    return re.sub(r"[^\r\n]", " ", match.group())


_VERBATIM = (
    r"\\verb\*?(?P<sep>[^\sA-Za-z])[^\r\n]*?(?P=sep)"
    r"|\\begin\s*\{(?P<env>[vV]erbatim\*?|lstlisting|minted|comment)\}[\s\S]*?"
    r"\\end\s*\{(?P=env)\}"
)
_TEX_OPAQUE = re.compile(r"\\\\|\\%|%[^\r\n]*|" + _VERBATIM)
_MD_TEX_OPAQUE = re.compile(r"\\\\|" + _VERBATIM)
_FENCE = re.compile(r" {0,3}(\x60{3,}|~{3,})(.*)")
_INLINE_CODE = re.compile(r"(?<!\x60)(\x60+)(?!\x60)[\s\S]*?(?<!\x60)\1(?!\x60)")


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
        lines[i] = re.sub(r"[^\r\n]", " ", line)
    text = re.sub(r"<!--[\s\S]*?-->", _blank, "".join(lines))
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
    r"|\\[()[\]]|\\.|[{}]|\$\$?"
)
_CITE_CMD = (
    r"(?i:(?:auto|par|paren|text|foot|footfull|full|smart|super|side|short|long|online|no)?"
    r"cite(?:[pt]|al[pt]|author|year(?:par)?|title|num|page|s|pnum|yearnp|np|url|date)?)"
)
_LINK = re.compile(
    r"\\(?P<op>label|(?:[eEcCpCvV]?[rR]ef|eqref|autoref|pageref|nameref|crefrange|Cref|"
    rf"vref|Vref)|{_CITE_CMD}|bibitem)\*?"
    r"(?:\s*\[[^\]]*\])*\s*\{(?P<keys>[^{}\\]*)\}"
)
_BRACKET = re.compile(r"(?<!\\)\[([^\[\]\n]*@[^\[\]\n]*)\](?!\(|:)")
_MD_KEY = re.compile(r"(?<![\w.\\])@([\w:.+-]+)")


def _links(text: str, markdown: bool):
    """Walk masked prose in source order, preserving offsets for editorial edits."""
    def tex():
        for match in _LINK.finditer(text):
            yield match.start(), match.end(), match["op"].lower(), [
                key.strip() for key in match["keys"].split(",") if key.strip()
            ]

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
    for match in re.finditer(r"(?m)^ {0,3}#{1,6}[ \t]+(.+)$", text):
        title = match[1].strip().rstrip("#").strip()
        explicit = re.search(r"\{#([^}]+)\}$", title)
        if explicit:
            key = explicit[1]
        else:
            base = key = re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-")
            suffix = 0
            while key in syntax.labels:
                suffix += 1
                key = f"{base}-{suffix}"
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
    closing = None
    math_start = 0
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
        elif token in ("{", "}"):
            if markdown and not closing:
                continue
            braces += 1 if token == "{" else -1
            if braces < 0:
                result.issues["brace_balance"] += 1
                braces = 0
            continue
        elif token not in (r"\(", r"\)", r"\[", r"\]", "$", "$$"):
            continue
        if env:
            token = match["cmd"] + ":" + env
        if closing:
            if token == closing:
                result.math.append(text[math_start:match.start()])
                result.math_spans.append((math_start, match.start()))
                closing = None
            else:
                result.issues["math_delimiter_balance"] += 1
        elif token in (r"\)", r"\]") or token.startswith("end:"):
            result.issues["math_delimiter_balance"] += 1
        elif markdown and token == "$" and (
            text[match.end():match.end()+1].isspace()
            or re.match(r"\d[\d,.]*(?:\s|$)", text[match.end():])
            and "$" not in text[match.end():].split("\n", 1)[0]
        ):
            continue
        else:
            closing = ("end:" + env if env else {r"\(": r"\)", r"\[": r"\]"}.get(token, token))
            math_start = match.end()
    if braces:
        result.issues["brace_balance"] += braces
    if environments:
        result.issues["environment_balance"] += len(environments)
    if closing:
        result.issues["math_delimiter_balance"] += 1
    return result


def without_links(text: str) -> str:
    return _BRACKET.sub(lambda m: _blank(m) if _MD_KEY.search(m[1]) else m[0], _LINK.sub(_blank, text))
