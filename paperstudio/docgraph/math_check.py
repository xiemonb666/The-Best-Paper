"""Shared math and caption measurements. Structural checks do not prove equivalence."""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

EQUATION_DEFINITIONS = {
    "display_env": "Display environments or grouped PDF display candidates, including numbered displays.",
    "numbered_display": "Visible display tags or numbered TeX rows. An align can have several tags.",
    "derivation_lines": "Nonempty display rows, excluding tag-only rows and TeX source wrapping.",
    "inline_math": "Delimited expressions or identifiable math runs within prose, including captions.",
    "figure_math": "Math runs in graphics and figure labels, excluding plain numeric ticks, arrows and captions.",
}

_PREFIX = re.compile(
    r"^\s*(?:fig(?:ure)?|tab(?:le)?|algorithm)\.?\s*(?:[A-Z]?\d+(?:\.\d+)*[a-z]?|[IVXLCDM]+)"
    r"(?=\s|[.:|–—-]|$)\s*[.:|–—-]?\s*", re.I,
)
_INLINE = re.compile(r"(?<!\\)\$(?!\$)(?:[^$\\]|\\.)+?\$|\\\(.*?\\\)", re.S)
_DISPLAY = re.compile(
    r"\\begin\s*\{(?P<env>(?:equation|align(?:at)?|flalign|gather|multline|displaymath|eqnarray)\*?)\}"
    r"(?P<content>.*?)\\end\s*\{(?P=env)\}|\\\[(.*?)\\\]|(?<!\\)\$\$(.*?)\$\$", re.S,
)
_REF = re.compile(
    r"\\(?:label|(?:eq|auto|page|c|C|name|v)?ref|[a-zA-Z]*cite[a-zA-Z]*)\*?"
    r"(?:\s*\[[^]]*\])*\s*\{[^{}]*\}"
)
_TAG = re.compile(r"(?<!\S)\(([A-Z]?(?:\.\s*)?\d+(?:\.\d+)*[a-z]?)\)\s*$")
_MATH_FONT = re.compile(r"(?:^|\+)(?:CM(?:MI|SY|EX|B?SY)|MS[AB]M|LM(?:Math|MI|SY)|EU[FR])|math|symbol", re.I)
_ROMAN_FONT = re.compile(r"(?:^|\+)CMR\d+", re.I)
_MARKS = r"=<>≤≥≈≠∈∝±∑∫∏∞√→⇔∀∃∣^_²³₀-₉⁰-⁹"
_SIGNAL = re.compile(rf"[{_MARKS}]|(?<=\w)\s*[+*/−]\s*(?=\w)")
_STRUCTURAL = re.compile(
    r"[|∣$]|\\(?:[dt]?frac|mid|forall|exists|in|leq?|geq?|neq|to|sqrt|sum|int|iint|"
    r"overline|bar|hat|widehat|underline|tilde|vec)\b"
    r"|(?<=\w)\s*-\s*(?=\w)|[\[(]\s*[-+.\w∞]+\s*,\s*[-+.\w∞]+\s*[\])]"
)
_TICK = re.compile(r"(?:[−+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:/\d+|%)?|[←↑→↓↔⇒⇔√]+)")
_OPERAND = r"(?:[A-Za-zα-ωΑ-Ω][A-Za-zα-ωΑ-Ω0-9]{0,2}|\d+(?:\.\d+)?)"
_PLAIN = re.compile(
    rf"(?<!\w){_OPERAND}(?:\s*[{_MARKS}+*/−]\s*(?:√\s*)?{_OPERAND})+(?!\w)"
    r"|√\s*(?:\([^()]*\)|\w+)|\b(?:min|max|log|exp|sin|cos)\s*(?:\{[^}]*\}|\([^()]*\))"
    r"|\b\w*[₀-₉²³⁰-⁹α-ωΑ-Ω]\w*\b"
)
_WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿĀ-ž]+(?:[-'’][A-Za-zÀ-ÖØ-öø-ÿĀ-ž]+)*|[\u3400-\u9fff]")


def _font_runs(spans: list[dict]) -> tuple[str, int]:
    """Read prose and count math runs from a line-ordered span stream."""
    # Computer Modern Roman also sets ordinary body copy in many TeX documents.
    roman_prose = any(
        _ROMAN_FONT.search(s.get("font", "")) and re.search(r"[A-Za-z]{4,}", s.get("text", ""))
        for s in spans
    )
    previous = None
    in_math = False
    prose = []
    runs = 0
    for span in spans:
        value = span.get("text", "")
        font = span.get("font", "")
        origin = span.get("origin")
        if origin and previous and origin[0] <= previous[0] and abs(origin[1] - previous[1]) > 1:
            prose.append(" ")
        previous = origin or previous
        math = _MATH_FONT.search(font) or (not roman_prose and _ROMAN_FONT.search(font))
        if math:
            prose.append(" ")
            if value.strip() and not in_math:
                runs += 1
                in_math = True
        else:
            prose.append(value)
            if value.strip():
                in_math = False
    return "".join(prose), runs


def math_run_count(spans: Iterable[dict]) -> int:
    """Count contiguous math-font runs before dropping PDF geometry."""
    return _font_runs(list(spans))[1]


def caption_metrics(text: str, *, spans: Iterable[dict] | None = None) -> dict[str, int]:
    """Count caption contents after removing the label. Keep whitespace-separated math tokens."""
    content = _PREFIX.sub("", text, count=1)
    prose = content
    if spans:
        stream = list(spans)
        # Never replace a live edit with stale glyph metadata.
        represented = _PREFIX.sub("", "".join(s.get("text", "") for s in stream), count=1)
        if "".join(represented.split()) == "".join(content.split()):
            prose = _PREFIX.sub("", _font_runs(stream)[0], count=1)
    prose = _INLINE.sub(" ", _DISPLAY.sub(" ", _REF.sub(" ", prose)))
    prose = _PLAIN.sub(" ", prose)
    prose = re.sub(r"\\[A-Za-z@]+\*?|\[[\d,\s–-]+\]", " ", prose)
    prose = re.sub(r"(?<=[A-Za-z])-\s*\n\s*(?=[a-z])", "", prose)
    return {"pdf_tokens": len(content.split()), "literal_alpha_words": len(_WORD.findall(prose))}


def _measure_display(counts: dict, match: re.Match) -> None:
    env = match["env"] or ""
    body = match["content"] or match[3] or match[4] or ""
    body = re.sub(r"(?<!\\)%[^\n]*|\\label\s*\{[^}]*\}", "", body)
    rows = [s for s in re.split(r"\\\\\*?(?:\s*\[[^]]*\])?", body) if s.strip()]
    counts["display_env"] += 1
    counts["derivation_lines"] += len(rows)
    auto = env and not env.endswith("*") and env != "displaymath"
    numbered = sum(
        bool(re.search(r"\\tag\*?\s*\{", row) or (auto and not re.search(r"\\(?:nonumber|notag)\b", row)))
        for row in rows
    )
    counts["numbered_display"] += min(1, numbered) if env.startswith(("equation", "multline")) else numbered


def _get(obj: Any, field: str, default=None):
    return obj.get(field, default) if isinstance(obj, Mapping) else getattr(obj, field, default)


def equation_counts(objects: Iterable[Any]) -> dict[str, int]:
    """Count graph objects or manuscript nodes within the caller's selected scope."""
    counts = dict.fromkeys(EQUATION_DEFINITIONS, 0)
    displays = set()
    for item in objects:
        metadata = _get(item, "metadata") or {}
        role = metadata.get("docgraph_role") or _get(item, "role") or _get(item, "type")
        if role in {"code", "comment", "header", "footer", "author", "bibliography", "reference", "table_cell"}:
            continue
        text = _get(item, "raw_text") or _get(item, "text") or ""
        runs = metadata.get("math_run_count") or math_run_count(metadata.get("spans") or [])
        if role in {"figure_label", "figure_math", "figure", "panel", "graphic"}:
            # A TeX float may contain both graphic labels and a prose caption.
            caption = metadata.get("caption") or ""
            graphic = text.replace(caption, "") if caption else text
            count = len(_INLINE.findall(_DISPLAY.sub(" ", graphic))) + len(_DISPLAY.findall(graphic))
            if not count and role != "figure" and (role == "figure_math" or not _TICK.fullmatch(graphic.strip())):
                count = runs or int(role == "figure_math" or bool(_SIGNAL.search(graphic)))
            counts["figure_math"] += count
            if caption:
                counts["inline_math"] += len(_INLINE.findall(caption)) or runs or len(_PLAIN.findall(caption))
            continue
        matches = list(_DISPLAY.finditer(text))
        for match in matches:
            _measure_display(counts, match)
        if matches:
            text = _DISPLAY.sub(" ", text)
            runs = 0
        elif role in {"equation", "display_env", "numbered_display", "derivation_line", "derivation_lines"}:
            display_id = metadata.get("display_id")
            if not display_id or display_id not in displays:
                counts["display_env"] += 1
            if display_id:
                displays.add(display_id)
            rows = [line.strip() for line in text.splitlines() if line.strip()]
            tags = sum(bool(_TAG.search(line)) for line in rows)
            counts["numbered_display"] += tags or int(bool(metadata.get("number") or role == "numbered_display"))
            baselines = metadata.get("derivation_lines")
            counts["derivation_lines"] += (
                baselines if isinstance(baselines, int) and baselines > 0 else sum(not _TAG.fullmatch(row) for row in rows)
            )
            continue
        if role in {"inline_math", "body", "paragraph", "caption", "abstract", "theorem", "proof", "list",
                    "lemma", "proposition", "corollary", "definition", "assumption"}:
            inline = len(_INLINE.findall(text)) or runs or len(_PLAIN.findall(text))
            counts["inline_math"] += inline or int(role == "inline_math")
    return counts


_RAW = re.compile(r"\\(?:[A-Za-z@]+|.)|\s+|[A-Za-z]+|\d+|.", re.S)
_SCRIPTS = {"^": "exponent", "_": "subscript"}
_ALIASES = {
    r"\sqrt": "√", r"\frac": "frac", r"\tfrac": "frac", r"\dfrac": "frac",
    r"\le": "≤", r"\ge": "≥", r"\leq": "≤", r"\geq": "≥", r"\neq": "≠",
    r"\mid": "|", r"\forall": "∀", r"\exists": "∃", r"\in": "∈", r"\to": "→",
    r"\cdot": "·", r"\times": "×", r"\infty": "∞", r"\sum": "∑", r"\int": "∫", "−": "-",
    r"\bar": r"\overline", r"\widehat": r"\hat",
}
_ACCENTS = {r"\overline": "overline", r"\hat": "hat", r"\underline": "underline",
            r"\tilde": "tilde", r"\vec": "vector"}
_SKIP = {r"\left", r"\right", r"\,", r"\!", r"\;", r"\:", r"\quad", r"\qquad",
         r"\displaystyle", r"\(", r"\)", r"\[", r"\]", "$", "~"}


def _lex(text: str) -> list[str]:
    text = _PREFIX.sub("", _REF.sub("", text))
    text = re.sub(r"\\(?:begin|end)\s*\{[^{}]*\}", "", text)
    text = re.sub(r"\\(min|max|log|exp|sin|cos|lim|inf|sup)\b", r"\1", text)
    tokens: list[str] = []
    script = ""
    for match in re.finditer(r"\\(?:[A-Za-z@]+|.)|\S", text):
        raw = match[0]
        decomposition = unicodedata.decomposition(raw) if len(raw) == 1 else ""
        mark = "^" if decomposition.startswith("<super>") else "_" if decomposition.startswith("<sub>") else ""
        if script != mark:
            if script:
                tokens.append("}")
            if mark:
                tokens.extend((mark, "{"))
            script = mark
        if raw not in _SKIP:
            tokens.append(_ALIASES.get(raw, unicodedata.normalize("NFKC", raw)))
    if script:
        tokens.append("}")
    return tokens


class _Formula:
    """A bounded parser for formula attachments. Preserve unsupported operators as atoms."""

    def __init__(self, text: str):
        self.tokens = _lex(text)
        self.pos = 0
        self.errors: set[str] = set()
        self.structure = {"sequence": self._sequence("", 0)}

    def _atom(self, depth: int):
        if depth >= 64:
            self.errors.add("nesting_limit")
            self.pos = len(self.tokens)
            return None
        if self.pos >= len(self.tokens) or self.tokens[self.pos] == "}":
            self.errors.add("missing_operand")
            return None
        token = self.tokens[self.pos]
        self.pos += 1
        if token == "{":
            return self._group("}", depth + 1)
        if token == "√":
            radical = {}
            if self.tokens[self.pos:self.pos + 1] == ["["]:
                self.pos += 1
                radical["index"] = self._sequence("]", depth + 1)
            if self.tokens[self.pos:self.pos + 1] == ["("]:
                self.pos += 1
                radical["radical"] = self._group(")", depth + 1)
            else:
                radical["radical"] = self._atom(depth + 1)
            return radical
        if token == "frac":
            return {"numerator": self._atom(depth + 1), "denominator": self._atom(depth + 1)}
        if token in _ACCENTS:
            return {_ACCENTS[token]: self._atom(depth + 1)}
        return token

    def _group(self, stop: str, depth: int):
        group = self._sequence(stop, depth)
        if not group:
            self.errors.add("missing_operand")
        return group[0] if len(group) == 1 else {"group": group}

    def _sequence(self, stop: str, depth: int) -> list:
        result = []
        while self.pos < len(self.tokens):
            token = self.tokens[self.pos]
            if token == stop:
                self.pos += 1
                return result
            if stop == ")" and token == "(" and depth < 64:
                self.pos += 1
                result.append(self._group(")", depth + 1))
                continue
            if token == "}":
                self.errors.add("unbalanced_group")
                self.pos += 1
                continue
            if token in _SCRIPTS:
                self.pos += 1
                name = _SCRIPTS[token]
                if not result:
                    self.errors.add("missing_script_base")
                    result.append(None)
                if not isinstance(result[-1], dict) or "base" not in result[-1]:
                    result[-1] = {"base": result[-1]}
                if name in result[-1]:
                    self.errors.add("duplicate_" + name)
                result[-1][name] = self._atom(depth + 1)
            else:
                result.append(self._atom(depth))
        if stop:
            self.errors.add("unbalanced_group")
        return result


def _bindings(tree: dict) -> dict[str, list]:
    """Record attachment points and scopes, canonicalizing x_i^2 and x^2_i."""
    found = {k: [] for k in ("radical", "subscript", "exponent", "denominator", *_ACCENTS.values())}
    position = 0

    def visit(node):
        nonlocal position
        if isinstance(node, list):
            for child in node:
                visit(child)
        elif isinstance(node, dict):
            for key in ("sequence", "group", "index", "radical", "numerator", "denominator",
                        "base", "subscript", "exponent", *_ACCENTS.values()):
                if key in node:
                    if key in found:
                        found[key].append((position, node.get("base"), node[key]))
                    visit(node[key])
        else:
            position += 1

    visit(tree)
    return found


def _span_scripts(spans: Iterable[dict]) -> list[dict]:
    """Find small adjacent glyphs offset from the preceding baseline in PDF points."""
    previous = None
    found = []
    for idx, span in enumerate(spans):
        value = span.get("text", "").strip()
        if not value:
            continue
        if previous and span.get("origin") and previous.get("origin") and previous.get("bbox"):
            x, y = span["origin"]
            size = previous.get("size", 0)
            rise = previous["origin"][1] - y
            gap = x - previous["bbox"][2]
            if (0 < span.get("size", 0) <= 0.87 * size and -0.3 * size <= gap <= 0.3 * size
                    and 0.07 * size < abs(rise) < 0.9 * size):
                found.append({"kind": "exponent" if rise > 0 else "subscript",
                              "base": previous["text"].strip()[-1], "value": value, "span_index": idx})
        previous = span
    return found


def _printed_tokens(tokens: list[str]) -> str:
    """Project scripts to plain glyphs solely to detect loss of their baseline."""
    return "".join(t for t in tokens if t not in {"^", "_", "{", "}", r"\{", r"\}"})


def _relations(text):
    for match in _RAW.finditer(text):
        symbol = _ALIASES.get(match[0], match[0])
        if symbol in {"=", "<", ">", "≤", "≥", "≠", "≈", "∈", "∉", "∼", "≡", "≍"}:
            yield dict(symbol=symbol, text=match[0], span=list(match.span()))


def check_math_integrity(
    raw_text: str, observed_text: str | None = None, *, spans: Iterable[dict] | None = None,
) -> dict[str, Any]:
    """Compare a reference with a second reading, without silently repairing either one.

    A single reading only supplies structural evidence. Mark unresolved script
    flattening explicitly when a PDF lacks independent baseline information.
    """
    raw = _Formula(raw_text)
    scripts = _span_scripts(spans or [])
    result = {
        "raw_tokens": _RAW.findall(raw_text), "structure": raw.structure,
        "span_scripts": scripts, "compared": observed_text is not None,
    }
    errors = raw.errors.copy()
    unresolved = []
    if observed_text is not None:
        # An expanded equation reference changes the character offset of all
        # subsequent symbols. Only consume a reference after a matching word.
        comparison = observed_text
        for ref in re.finditer(r"\b(\w+)[~\s]+\\eqref\s*\{[^}]*\}", raw_text):
            comparison = re.sub(rf"(?<=\b{re.escape(ref[1])})\s*\([A-Z]?\d+(?:\.\d+)*[a-z]?\)",
                                "", comparison, count=1)
        other = _Formula(comparison)
        result["observed_tokens"] = _RAW.findall(observed_text)
        errors.update(other.errors)
        left, right = _bindings(raw.structure), _bindings(other.structure)
        printed, observed = _printed_tokens(raw.tokens), _printed_tokens(other.tokens)
        flattened = printed == observed
        same_script_order = printed.replace("√", "") == observed.replace("√", "")
        for name, bindings in left.items():
            if bindings == right[name]:
                continue
            if (name in _SCRIPTS.values() and same_script_order
                    and not any(right[key] for key in _SCRIPTS.values())):
                # Plain extraction often loses the vertical coordinate entirely.
                unresolved.append(name + "_baseline_unverified")
                continue
            if name == "radical" and flattened and [v[2] for v in bindings] == [v[2] for v in right[name]]:
                continue
            errors.add(name + "_order_drift")
        compact = "".join(observed_text.split())
        reference = "".join(raw_text.split())
        for script in scripts:
            pair = script["base"] + script["value"]
            if reference.count(pair) > compact.count(pair):
                errors.add(script["kind"] + "_order_drift")
        has_math = scripts or any(_SIGNAL.search(t) or _STRUCTURAL.search(t) for t in (raw_text, observed_text))
        if raw.structure != other.structure and has_math and not errors and not unresolved:
            if Counter(raw.tokens) == Counter(other.tokens):
                errors.add("token_order_drift")
            else:
                errors.add("math_token_mismatch")
        if "math_token_mismatch" in errors:
            # Compare in reading order only when the relation slots correspond.
            # Keep each original spelling and its character range for inspection.
            expected, actual = list(_relations(raw_text)), list(_relations(observed_text))
            if len(expected) == len(actual):
                changes = [dict(reference=a, observed=b) for a, b in zip(expected, actual)
                           if a["symbol"] != b["symbol"]]
                if changes:
                    errors.add("relation_mismatch")
                    result["relation_changes"] = changes
    result["conflicts"] = sorted(errors)
    result["unverified"] = unresolved
    result["status"] = (
        "EXTRACTION_FAILED" if not raw_text.strip() or observed_text is not None and not observed_text.strip()
        else "EVIDENCE_CONFLICT" if errors else "EXTRACTION_FAILED" if unresolved else "MEASURED"
    )
    return result
