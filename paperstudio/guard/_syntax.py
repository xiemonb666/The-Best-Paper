"""A conservative lexical pass. Opaque TeX and Markdown regions are never expanded."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field


def _blank(match: re.Match) -> str:
    return re.sub(r"[^\r\n]", " ", match.group())


_TEX_OPAQUE = re.compile(
    r"\\\\|\\%|%[^\r\n]*|\\verb\*?(?P<sep>[^\sA-Za-z]).*?(?P=sep)"
    r"|\\begin\{(?P<env>[vV]erbatim\*?|lstlisting|minted|comment)\}[\s\S]*?"
    r"\\end\{(?P=env)\}"
)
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
    return _INLINE_CODE.sub(_blank, text), bool(fence)


_MATH_ENVS = {
    "equation", "align", "alignat", "flalign", "gather", "multline", "displaymath",
    "math", "eqnarray",
}
_TOKENS = re.compile(
    r"\\(?P<cmd>begin|end)\s*\{(?P<env>[A-Za-z@*]+)\}"
    r"|\\[()[\]]|\\.|[{}]|\$\$?"
)
_LINK = re.compile(
    r"\\(?P<op>label|(?:[eEcCpCvV]?[rR]ef|eqref|autoref|pageref|nameref|crefrange|Cref|"
    r"vref|Vref)|(?:[A-Za-z]*[cC]ite[A-Za-z]*)|bibitem)\*?"
    r"(?:\s*\[[^\]]*\]){0,2}\s*\{(?P<keys>[^{}\\]*)\}"
)


@dataclass
class Syntax:
    issues: Counter[str] = field(default_factory=Counter)
    math: list[str] = field(default_factory=list)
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
    for bracket in re.findall(r"\[([^\[\]\n]*@[^\[\]\n]*)\](?!\()", text):
        for key in re.findall(r"(?<![\w.])@([\w:.+-]+)", bracket):
            syntax.cites[key.rstrip(".")] += 1


def scan(text: str, markdown: bool = False) -> Syntax:
    """Inspect already-masked prose, including environments spanning input files."""
    result = Syntax()
    for match in _LINK.finditer(text):
        op = match["op"].lower()
        for key in map(str.strip, match["keys"].split(",")):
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
    return _LINK.sub(_blank, text)
