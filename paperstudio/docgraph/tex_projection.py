"""Bounded projections for static source alignment. Never run TeX or alter PDF glyphs."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from paperstudio.ingest import latex
from paperstudio.ingest.pdf_locator import _SYMBOLS

_CONTROL = re.compile(r"\\([A-Za-z@]+|.)", re.S)
_DEFINITION = re.compile(r"\s*(?:\{\s*\\([A-Za-z@]+|.)\s*\}|\\([A-Za-z@]+|.))")
_PARAM = re.compile(r"#([1-9])")
# The printing subset cannot introduce control flow, new definitions, project
# dependencies, register assignments or file/system I/O.
_EFFECT = re.compile(
    r"\\(?:if[A-Za-z@]*|else|fi|input|include|includegraphics|begin|end|endinput|"
    r"csname|expandafter|catcode|let|write|open\w+|read|directlua|special|pdf\w+|"
    r"(?:[egx]?def|new\w+|renew\w+|providecommand))\b"
)


@dataclass(frozen=True)
class _Macro:
    body: str
    arity: int
    default: str | None
    index: int


class StaticMacros:
    """Recognise literal command definitions and expand a bounded, pure subset."""

    def __init__(self):
        self.commands: dict[str, _Macro] = {}
        self.definitions: list[dict] = []

    def define(self, text, pos, end, cmd, location):
        defined = _DEFINITION.match(text, pos)
        if not defined or cmd.endswith("environment") or cmd == "newtheorem":
            return
        name = defined[1] or defined[2]
        if cmd == "providecommand" and name in self.commands:
            return
        self.commands.pop(name, None)
        pos = defined.end()
        arity, default = 0, None
        if cmd in {"def", "gdef", "edef", "xdef"}:
            brace = text.find("{", pos)
            params = text[pos:brace].strip()
            arity = len(params) // 2
            if arity > 9 or params != "".join(f"#{i + 1}" for i in range(arity)):
                return
            if cmd in {"edef", "xdef"}:  # expansion at definition time is not modelled
                return
            pos = brace
        elif count := latex._group(text, pos, "["):
            if not re.fullmatch(r"[0-9]", count[0]):
                return
            arity, pos = int(count[0]), count[1]
            if arity and (option := latex._group(text, pos, "[")):
                default, pos = option
        body = latex._group(text, pos)
        if not body or body[1] != end:
            return
        value = body[0]
        if _EFFECT.search(value) or "#" in _PARAM.sub("", value):
            return
        if any(int(i) > arity for i in _PARAM.findall(value)):
            return
        index = len(self.definitions)
        self.definitions.append(dict(name=name, arity=arity, **location))
        self.commands[name] = _Macro(value, arity, default, index)

    def arguments(self, text, pos, name):
        macro = self.commands[name]
        args = []
        if macro.default is not None:
            option = latex._group(text, pos, "[")
            if option:
                args.append(option[0])
                pos = option[1]
            else:
                args.append(macro.default)
        for _ in range(len(args), macro.arity):
            if group := latex._group(text, pos):
                value, pos = group
            elif operand := latex._OPERAND.match(text, pos):
                value, pos = operand[0].strip(), operand.end()
            else:
                raise ValueError("missing_macro_argument")
            args.append(value)
        return args, pos

    def expand(self, raw: str) -> tuple[str, list[int], list[str]]:
        used = set()
        remaining = 131072
        calls = 0

        def visit(text, chain):
            nonlocal remaining, calls
            result, pos = [], 0
            while match := _CONTROL.search(text, pos):
                name = match[1]
                result.append(text[pos:match.start()])
                pos = match.end()
                macro = self.commands.get(name)
                if not macro:
                    result.append(match[0])
                    continue
                calls += 1
                if len(chain) >= 24 or calls > 1024:
                    raise ValueError("recursive_or_excessive_macro")
                used.add(macro.index)
                args, pos = self.arguments(text, pos, name)
                remaining -= len(macro.body) + sum(len(args[int(i)-1]) for i in _PARAM.findall(macro.body))
                if remaining < 0:
                    raise ValueError("macro_expansion_limit")
                body = _PARAM.sub(lambda m: args[int(m[1]) - 1], macro.body)
                call = (name, body)
                if call in chain:
                    raise ValueError("recursive_or_excessive_macro")
                result.append(visit(body, chain + (call,)))
            return "".join(result) + text[pos:]

        try:
            return visit(raw, ()), sorted(used), []
        except ValueError as exc:
            return raw, sorted(used), [str(exc)]


# Generated labels match only at literal source call sites. Never remove an
# arbitrary number, bracketed interval or citation from the PDF.
REF, CITE, TAG = "\ue000", "\ue001", "\ue002"
_LABEL = r"(?:[A-Z](?:\.\d+)*|\d+(?:\.\d+)*)"
_PRINTED = {REF: _LABEL, CITE: r"\[\d+(?:[,–-]\d+)*\]", TAG: _LABEL + r"\.?"}
_SYMBOL = {
    **_SYMBOLS, "S": "§", "ell": "ℓ", "mid": "|", "vert": "|", "Vert": "∥", "|": "∥",
    "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "langle": "⟨", "rangle": "⟩",
    "varphi": "φ", "phi": "ϕ", "epsilon": "ϵ", "varepsilon": "ε", "vartheta": "ϑ",
    "sim": "∼", "otimes": "⊗", "oplus": "⊕", "subset": "⊂", "subseteq": "⊆",
    "supset": "⊃", "supseteq": "⊇", "cup": "∪", "cap": "∩", "bigcup": "⋃",
    "setminus": "∖", "notin": "∉", "forall": "∀", "exists": "∃", "equiv": "≡",
    "wedge": "∧", "vee": "∨", "asymp": "≍", "Rightarrow": "⇒", "Leftrightarrow": "⇔",
    "rightarrow": "→", "leftarrow": "←", "mapsto": "↦", "downarrow": "↓", "uparrow": "↑",
    "perp": "⊥", "top": "⊤", "gg": "≫", "ll": "≪", "mp": "∓", "star": "⋆",
    "ldots": "…", "dots": "…", "cdots": "⋯", "iint": "∬", "prime": "′",
    "{": "\ue003", "}": "\ue004", "%": "%", "#": "#", "&": "\ue005", "_": "\ue006", "$": "\ue007",
}
_SYMBOL.update({s: s for s in (
    "max min Pr inf sup lim liminf limsup arg tan cos sin sinh tanh arctan arcsin det dim "
    "exp log ln gcd mod TeX LaTeX"
).split()})
_STYLE = set((
    "mathbb rm mathcal mathsf mathfrak mathscr operatorname mathrm mathit mathbf mathnormal "
    "boldsymbol text textup textit texttt textsf textbf textsc emph mbox noindent ensuremath "
    "big Big bigg Bigg bigl bigr Bigl Bigr left right quad qquad xspace displaystyle "
    "textstyle scriptstyle scriptscriptstyle nobreak allowbreak relax phantomsection par "
    "onecolumn twocolumn clearpage appendix centering protect limits nolimits nonumber notag "
    "small footnotesize normalsize bfseries itshape"
).split()) | set("() ,!:;/\\")
_ESCAPED = str.maketrans("\ue003\ue004\ue005\ue006\ue007", "{}&_$")
_TRANSLATE = str.maketrans({"−": "-", "‐": "-", "‑": "-", "’": "'", "‘": "'", "′": "'",
                            "∗": "*", "⋅": "·", "µ": "μ", "∆": "Δ", "\xad": None,
                            "\u200b": None, **{chr(i): None for i in range(0xfe00, 0xfe10)}})
_WRAPPED = re.compile(r"(?<=[^\W\d_])[-‐][ \t]*\r?\n\s*(?=[^\W\d_])")
_UNICODE_SCRIPT = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱ]+|[₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₒₓₔₕₖₗₘₙₚₛₜᵢⱼᵣᵤᵥ]+")


def _unicode_script(match):
    mark = "^" if unicodedata.decomposition(match[0][0]).startswith("<super>") else "_"
    return mark + "{" + unicodedata.normalize("NFKC", match[0]) + "}"


def _clean(text):
    text = _UNICODE_SCRIPT.sub(_unicode_script, text)
    return "".join(unicodedata.normalize("NFKC", c) if "\ufb00" <= c <= "\ufb06" else c
                   for c in text).translate(_TRANSLATE)


def _scripts(text, *, tex, depth=0):
    """Canonicalize x^2 and x^{2}. Braces that actually print are retained."""
    if depth > 32:
        raise ValueError("script_nesting_limit")
    output = []
    pos = 0
    while pos < len(text):
        char = text[pos]
        pos += 1
        if char in "^_" and pos < len(text):
            if group := latex._group(text, pos):
                content, pos = group
                content = _scripts(content, tex=tex, depth=depth+1)
            else:
                content = text[pos]
                pos += 1
            output.append(char + "{" + content + "}")
        elif not tex or char not in "{}":
            output.append(char)
    return "".join(output)


@dataclass(frozen=True)
class Reading:
    text: str
    uncertain: tuple[str, ...] = ()
    operations: tuple[str, ...] = ()

    @property
    def key(self):
        return re.sub(r"[\s^_{}\ue000-\ue002\ue008]", "", self.text).casefold()


def tex_reading(text, keys, kind="") -> Reading:
    uncertain, operations = set(), set()

    def ref(m):
        if "cite" in m[1]:
            operations.add("citation_slot")
            return CITE
        if "ref" in m[1]:
            operations.add("reference_slot")
            return "(" + REF + ")" if m[1] == "eqref" else REF
        return ""

    def command(m):
        cmd = m[1]
        if cmd in _SYMBOL:
            return _SYMBOL[cmd]
        if cmd in _STYLE:
            return " "
        uncertain.add("unsupported_command:" + cmd)
        return ""

    text = keys.sub(ref, text)
    if kind == "proof" and not text.lstrip().startswith("["):
        text = "Proof." + text
        operations.add("environment_title")
    elif kind in {"theorem", "lemma", "corollary", "definition", "proposition", "remark", "example"}:
        text = re.sub(r"^\s*\[([^\]]+)\]", r"(\1). ", text)
        text = kind.title() + TAG + text
        operations.add("environment_number")
    text = re.sub(r"\\(?:begin|end)\{(?:aligned|gathered|split)\}", "", text)
    text = re.sub(r"\\(?:typeout|hspace|vspace|color|href|textcolor)\*?\s*\{[^{}]*\}", "", text)
    if re.search(r"\\sqrt\s*\{[^{}]{2,}\}", text):
        uncertain.add("radical_scope_unverified")
    text = _CONTROL.sub(command, text).replace("$", "").replace("~", " ").replace("&", "")
    text = _clean(text.replace("---", "—").replace("--", "–"))
    try:
        text = _scripts("".join(text.split()), tex=True)
    except ValueError as exc:
        uncertain.add(str(exc))
    return Reading(text.translate(_ESCAPED), tuple(sorted(uncertain)), tuple(sorted(operations)))


_ACCENT = re.compile(r"\\(overline|bar|hat|widehat)(?![A-Za-z@])")


def accent_reading(text, keys):
    """Keep accent kind and exact operand scope for comparison with vector ink."""
    for _ in range(64):
        match = _ACCENT.search(text)
        if not match:
            return tex_reading(text, keys)
        if group := latex._group(text, match.end()):
            body, end = group
        elif operand := latex._OPERAND.match(text, match.end()):
            body, end = operand[0], operand.end()
        else:
            break
        text = text[:match.start()] + "⟦" + match[1] + ":" + body + "⟧" + text[end:]
    return Reading("", ("ambiguous_accent_scope",))


def _with_baselines(raw, spans):
    """Recover script runs only when the span stream covers the observed glyphs.

    Offset jumps must be local, smaller than a line step, and accompanied by a
    font-size reduction. Keep an open stack for nested scripts, so returning to
    an outer baseline does not silently change the grouping of a formula.
    """
    if not spans or "".join("".join(s.get("text", "").split()) for s in spans) != "".join(raw.split()):
        return raw

    def script(base, child):
        if not base or not base.get("bbox") or not base.get("origin") or not child.get("origin"):
            return None
        size = base.get("size", 0)
        rise = base["origin"][1] - child["origin"][1]
        gap = child["origin"][0] - base["bbox"][2]
        if (0 < child.get("size", 0) <= 0.87 * size and -0.3 * size <= gap <= 0.3 * size
                and 0.07 * size < abs(rise) < 0.9 * size):
            return "^" if rise > 0 else "_"
        return None

    runs, stack, previous = [], [], None
    offset = 0
    for span in spans:
        value = "".join(span.get("text", "").split())
        if not value:
            continue
        # With a synthetic leading space the PDF engine may inherit the last
        # script's origin. Restore the adjacent base only for a matching size
        # and an identical y-coordinate, without modifying the recorded span.
        if (stack and span["text"][0].isspace() and span.get("origin")
                and previous.get("origin") and span["origin"][1] == previous["origin"][1]):
            parent = stack[-1][3]
            if abs(span.get("size", 0) - parent["size"]) < 0.05 * parent["size"]:
                span = {**span, "origin": (span["origin"][0], parent["origin"][1])}
        mark = script(previous, span)
        base = previous
        while not mark and stack:
            _, _, old_mark, old_base, first = stack[-1]
            size = first["size"]
            if (span.get("origin") and previous.get("bbox")
                    and abs(first["origin"][1] - span["origin"][1]) < 0.04 * size
                    and abs(first["size"] - span.get("size", 0)) < 0.1 * size
                    and abs(span["origin"][0] - previous["bbox"][2]) < 0.3 * size):
                break
            stack.pop()
            # Stacked sub/superscript glyphs can start at the same x position.
            other = script(old_base, span)
            if other and other != old_mark:
                base, mark = old_base, other
        if mark and not _UNICODE_SCRIPT.search(value) and len(stack) < 16:
            runs.append([offset, None, mark, base, span])
            stack.append(runs[-1])
        offset += len(value)
        for run in stack:
            run[1] = offset
        previous = span
    if not runs:
        return raw
    indices = [i for i, c in enumerate(raw) if not c.isspace()]
    markers = {}
    for start, end, mark, *_ in runs:
        markers.setdefault(indices[start], []).append(mark + "{")
        markers.setdefault(indices[end-1]+1, []).append("}")
    parts = []
    pos = 0
    for index, chars in sorted(markers.items()):
        parts.extend([raw[pos:index], *chars])
        pos = index
    return "".join(parts) + raw[pos:]


def pdf_reading(raw, printed, spans=()) -> Reading:
    operations = set()
    restored = _with_baselines(raw, spans)
    if restored != raw:
        operations.add("span_baselines")
    if _UNICODE_SCRIPT.search(raw):
        operations.add("unicode_scripts")
    if re.search("[\ufb00-\ufb06]", raw):
        operations.add("ligatures")
    if _WRAPPED.search(raw):
        operations.add("line_hyphen")
    # Resolve each discretionary hyphen against the actual source below.
    text = "".join(_clean(_WRAPPED.sub("\ue008", printed(restored))).split())
    try:
        return Reading(_scripts(text, tex=False), operations=tuple(sorted(operations)))
    except ValueError as exc:
        return Reading(text, (str(exc),))


def compare_forms(source, observed):
    """Resolve generated slots at their source positions before structural checks."""
    def typography(value):
        value = value.replace("...", "…").replace("···", "⋯").replace("\u0338=", "≠").replace("=\u0338", "≠")
        # A printed prime is raised. Some PDF engines expose it in the same
        # elevated glyph run as the following power.
        value = re.sub(r"\^\{('+)([^{}]+)\}", r"\1^{\2}", value)
        return re.sub(r"\^\{('+)\}", r"\1", value)

    left, right = typography(source), typography(observed)
    if "\ue008" in right:
        parts = []
        for segment in right.split("\ue008"):
            if parts:
                pair = parts[-1][-10:] + "-" + segment[:10]
                parts.append("-" if pair in left else "")
            parts.append(segment)
        right = "".join(parts)
    if any(slot in left for slot in _PRINTED):
        # Greedy wildcards permit unrelated numbers to disappear and can backtrack
        # exponentially. Require literal separators and atomic label runs.
        pattern = "".join("(?>" + _PRINTED[c] + ")" if c in _PRINTED else re.escape(c)
                          for c in left)
        if re.fullmatch(pattern, right):
            right = left
        elif len(left) < 4096:
            # An unrelated edit must remain visible even next to a generated
            # label. Resolve only slots with a unique literal neighbourhood.
            for match in re.finditer(f"[{REF}{CITE}{TAG}]", left):
                start, end = match.span()
                before = left[max(0, start-5):start]
                after = left[end:end+5]
                if len(before) + len(after) < 5:
                    continue
                slot = re.compile(re.escape(before) + "(" + _PRINTED[match[0]] + ")" + re.escape(after))
                found = list(slot.finditer(right))
                if len(found) == 1:
                    a, b = found[0].span(1)
                    right = right[:a] + match[0] + right[b:]
    return left, right
