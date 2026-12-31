"""Read native display math from glyph positions and painted rules.

Coordinates are unrotated PDF points, increasing downwards. The tree describes
visible layout, not algebraic equivalence. Each leaf refers to its paint index.
A stroke can scope an entire subexpression including its scripts, so resolve
rules before attaching scripts to a parent.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re
from statistics import median
import unicodedata

from .math_ink import InkGlyph, extract_math_ink


_OPERATORS = {"∫": "integral", "∮": "contour_integral", "∑": "sum", "∏": "product",
              "⋃": "union", "⋂": "intersection"}
_ACCENTS = {"ˆ": "hat", "^": "hat", "¯": "bar", "˙": "dot", "˜": "tilde",
            "¨": "ddot", "ˇ": "check", "˘": "breve"}
_COMMANDS = dict(zip(
    "∫∮∑∏⋃⋂∞≤≥≠≈∼∈∉⊂⊆⊃⊇∪∩∅∀∃→↦⇒⇔±∓×÷·⋅∗∂∇ℓ′…⋯√",
    "int oint sum prod bigcup bigcap infty leq geq neq approx sim in notin subset subseteq "
    "supset supseteq cup cap emptyset forall exists to mapsto Rightarrow Leftrightarrow pm "
    "mp times div cdot cdot ast partial nabla ell prime ldots cdots sqrt".split(), strict=True,
))
_COMMANDS.update(zip(
    "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΥΦΨΩϕϵϑϖϱς",
    "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma "
    "tau upsilon varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega "
    "phi epsilon vartheta varpi varrho varsigma".split(), strict=True,
))
_COMMANDS.update({"∝": "propto", "≍": "asymp", "≪": "ll", "≫": "gg", "≲": "lesssim",
                  "≳": "gtrsim", "⊗": "otimes", "⊕": "oplus", "⋆": "star", "∥": "Vert",
                  "↔": "leftrightarrow", "⌊": "lfloor", "⌋": "rfloor", "⌈": "lceil",
                  "⌉": "rceil", "⟨": "langle", "⟩": "rangle", "\\": "backslash"})
_FUNCTIONS = {"min", "max", "lim", "sup", "inf", "log", "ln", "sin", "cos", "tan", "exp", "det"}
_CENTERED = {"∑", "∏", "⋃", "⋂", "lim", "max", "min", "inf", "sup"}
_TAG = re.compile(r"\(([A-Z]?(?:\.)?\d+(?:\.\d+)*[a-z]?)\)$")
_MATH_FONT = re.compile(r"CM(?:MI|SY|EX|BSY)|MS[AB]M|Math|Symbol|LM(?:MI|SY)", re.I)
_ROMAN = re.compile(r"CMR\d*|LMRoman|Times|Roman|Helvetica", re.I)


def _latex(text: str) -> str:
    if text in _COMMANDS:
        return "\\" + _COMMANDS[text]
    if len(text) == 1:
        name = unicodedata.name(text, "")
        for style, macro in (("DOUBLE-STRUCK", "mathbb"), ("SCRIPT", "mathcal"), ("FRAKTUR", "mathfrak")):
            if style in name and "CAPITAL" in name:
                return "\\" + macro + "{" + unicodedata.normalize("NFKC", text) + "}"
        if text in "{}%&#_$":
            return "\\" + text
    return "-" if text == "−" else text


def _box(items):
    return [min(p.bbox[0] for p in items), min(p.bbox[1] for p in items),
            max(p.bbox[2] for p in items), max(p.bbox[3] for p in items)]


@dataclass
class _Part:
    text: str
    latex: str
    y: float
    em: float
    tree: dict
    font: str = ""

    @property
    def bbox(self):
        return self.tree["bbox"]

    @property
    def x0(self):
        return self.bbox[0]

    @property
    def x1(self):
        return self.bbox[2]

    @property
    def x(self):
        return (self.x0 + self.x1) / 2


def _glyph(g: InkGlyph) -> _Part:
    y = g.baseline
    # CMEX display operators use a top origin. Use an axis estimate for
    # grouping only, preserving the observed baseline in the leaf.
    if g.text == "√" and g.font.startswith(("CMEX", "CMSY")):
        y += .81 * g.size
    elif "CMEX" in g.font.upper():
        inline = g.glyph_name.endswith("text") or g.code in range(80, 88)
        if g.text in ("∫", "∮"):
            y += (.805 if inline else 1.36) * g.size
        elif g.text in _OPERATORS:
            y += (.75 if inline else .95) * g.size
        elif g.text in "()[]{}":
            # TeX extension delimiters occur in four design sizes.
            size = next((i for i, suffix in enumerate(("big", "Big", "bigg", "Bigg"))
                         if g.glyph_name.endswith(suffix)), 0)
            y += (.81 + .3 * size) * g.size
    tree = dict(kind="symbol", value=g.text, glyph=g.index, bbox=list(g.bbox),
                baseline=g.baseline, size=g.size, font=g.font)
    if g.raw_text and g.raw_text != g.text:
        tree.update(raw_text=g.raw_text, gid=g.gid, glyph_name=g.glyph_name, code=g.code)
    return _Part(g.text, _latex(g.text), y, g.size, tree, g.font)


def _node(kind, parts, latex, anchor, *, text="", **fields):
    return _Part(text, latex, anchor.y, anchor.em, dict(kind=kind, bbox=_box(parts), **fields))


def _sequence(parts, anchor):
    out = []
    previous = None
    for p in parts:
        if previous:
            gap = (p.x0 - previous.x1) / anchor.em
            if gap >= 1:
                out.append(r"\quad ")
            elif gap > .13 and (previous.text.isalpha() or previous.tree["kind"] == "fraction") and p.text.isalpha():
                out.append(r"\,")
            elif re.search(r"\\[a-zA-Z]+$", previous.latex) and re.match(r"[a-zA-Z]", p.latex):
                out.append(" ")
        out.append(p.latex)
        previous = p
    return _node("sequence", parts, "".join(out), anchor, children=[p.tree for p in parts])


def _words(parts, script):
    """Combine upright operator names without merging adjacent italic variables."""
    groups = []
    for p in sorted(parts, key=lambda p: p.x0):
        prev = groups[-1][-1] if groups else None
        if (prev and _ROMAN.search(p.font) and p.font == prev.font and p.text.isascii()
                and p.text.isalpha() and prev.text.isascii() and prev.text.isalpha()
                and abs(p.y - prev.y) < .06 * p.em and p.x0 - prev.x1 < .12 * p.em):
            groups[-1].append(p)
        else:
            groups.append([p])
    for group in groups:
        if len(group) == 1:
            yield group[0]
            continue
        word = "".join(p.text for p in group)
        if len(word) == 2 and not script and not group[0].font.startswith("CMR") and word not in _FUNCTIONS:
            yield from group
            continue
        macro = r"\mathrm" if script else r"\operatorname"
        latex = "\\" + word if word in _FUNCTIONS else macro + "{" + word + "}"
        yield _node("word", group, latex, group[0], text=word, value=word, children=[p.tree for p in group])


def _accents(parts, reasons):
    for accent in [p for p in parts if p.text in _ACCENTS]:
        targets = [p for p in parts if p.text not in _ACCENTS and p.x0 < accent.x1 and p.x1 > accent.x0
                   and -.15 * p.em <= p.y - accent.y <= .8 * p.em]
        if not targets:
            reasons.add("unbound_accent")
            continue
        target = min(targets, key=lambda p: abs(p.x - accent.x) + abs(p.em - accent.em))
        kind = _ACCENTS[accent.text]
        parts.remove(accent)
        parts[parts.index(target)] = _node(
            kind, [accent, target], "\\" + kind + "{" + target.latex + "}", target,
            accent=accent.tree, body=target.tree,
        )


def _rules(parts, rules, reasons, depth):
    # Split the outer stroke along the math axis before recursing into
    # either operand. Nested rules may share an x interval with the parent.
    pending = sorted(rules, key=lambda r: r.x1 - r.x0, reverse=True)
    while pending:
        r = pending.pop(0)
        inside = [p for p in parts if r.x0 <= p.x <= r.x1]
        if not inside:
            reasons.add("unbound_rule")
            continue
        above = [p for p in inside if p.y - .25 * p.em < r.y]
        below = [p for p in inside if p not in above]
        nested = [s for s in pending if r.x0 <= (s.x0 + s.x1) / 2 <= r.x1]
        is_fraction = r.kind == "fraction" or (r.kind == "other" and bool(above and below))
        if not below or (is_fraction and not above):
            reasons.add("missing_rule_operand")
            continue
        if not is_fraction:
            inside = below
            nested = [s for s in nested if s.y > r.y]
        pending = [s for s in pending if s not in nested]
        parts = [p for p in parts if p not in inside]
        bottom = _parse(below, [s for s in nested if s.y >= r.y], reasons, depth + 1)
        if is_fraction:
            top = _parse(above, [s for s in nested if s.y < r.y], reasons, depth + 1)
            item = _node("fraction", [top, bottom, r], rf"\frac{{{top.latex}}}{{{bottom.latex}}}",
                         bottom, rule=r.index, numerator=top.tree, denominator=bottom.tree)
            item.em = max(top.em, bottom.em)
            item.y = r.y + .25 * item.em
        else:
            radical = next((p for p in parts if p.text == "√" and abs(p.x1 - r.x0) <= .3 * p.em), None)
            if radical:
                parts.remove(radical)
                item = _node("radical", [radical, bottom, r], rf"\sqrt{{{bottom.latex}}}", bottom,
                             rule=r.index, sign=radical.tree, body=bottom.tree)
            else:
                if r.kind == "radical":
                    reasons.add("missing_radical_sign")
                item = _node("overline", [bottom, r], rf"\overline{{{bottom.latex}}}", bottom,
                             rule=r.index, body=bottom.tree)
        parts.append(item)
    return parts


def _attach(parts, anchor, reasons, depth):
    em = anchor.em
    bases, scripts = [], []
    for p in parts:
        offset = abs(p.y - anchor.y) / em
        aligned = (offset <= .045 or (p.em >= .88 * em and (offset < .13 or p.text in _OPERATORS))
                   or (p.tree["kind"] == "fraction" and offset < .16))
        if not aligned and p.em >= .88 * em and offset > .5:
            reasons.add("ambiguous_baseline")
        (bases if aligned else scripts).append(p)
    bases = list(_words(bases, depth))
    attachments = defaultdict(list)
    for p in scripts:
        centered = [i for i, b in enumerate(bases) if b.text in _CENTERED
                    and abs(p.y - b.y) > .45 * em and b.x0 - .65 * em < p.x < b.x1 + .65 * em]
        if centered:
            i = min(centered, key=lambda j: abs(bases[j].x - p.x))
        else:
            i = next((j for j in reversed(range(len(bases))) if bases[j].x0 < p.x), -1)
        if i < 0:
            reasons.add("unbound_script")
        attachments[i].append(p)
    out = attachments[-1].copy()
    brackets = []
    for i, base in enumerate(bases):
        if base.text in ("(", "[", "{"):
            brackets.append(len(out))
        elif base.text in (")", "]", "}"):
            if brackets:
                start = brackets.pop()
                opening, body = out[start], out[start + 1:]
                del out[start:]
                inner = _sequence(body, base) if body else None
                base = _node("delimited", [opening, *body, base],
                             opening.latex + (inner.latex if inner else "") + base.latex, base,
                             left=opening.tree, right=base.tree, body=inner.tree if inner else None)
            else:
                reasons.add("unbalanced_delimiter")
        group = attachments[i]
        op = _OPERATORS.get(base.text)
        if not group and not op:
            out.append(base)
            continue
        fields, latex = {}, base.latex
        # A superscript on a subscript can rise just past the main baseline.
        # Assign smaller glyphs to the nearest first-level script first.
        largest = max((p.em for p in group), default=0)
        first = [p for p in group if p.em >= .88 * largest]
        sides = defaultdict(list)
        for p in group:
            parent = p if p in first else min(first, key=lambda q: abs(q.x - p.x) + abs(q.y - p.y))
            sides[parent.y >= anchor.y].append(p)
        for lower, prefix in ((True, "_"), (False, "^")):
            sub = sides[lower]
            if not sub:
                continue
            child = _parse(sub, [], reasons, depth + 1)
            key = ("lower" if lower else "upper") if op else ("subscript" if lower else "exponent")
            fields[key] = child.tree
            latex += prefix + "{" + child.latex + "}"
        out.append(_node(op or "script", [base, *group], latex, base, base=base.tree, **fields))
    if brackets:
        reasons.add("unbalanced_delimiter")
    return _sequence(out, anchor)


def _parse(parts, rules, reasons, depth=0):
    if depth >= 32:
        reasons.add("nesting_limit")
        return _sequence(sorted(parts, key=lambda p: p.x0), parts[0])
    parts = _rules(parts, rules, reasons, depth)
    if any(p.text == "√" for p in parts):
        reasons.add("missing_radical_rule")
    _accents(parts, reasons)
    parts.sort(key=lambda p: (p.x0, p.y))
    em = max(p.em for p in parts)
    # Prefer a well-supported large baseline independently of paint order.
    main = [p for p in parts if p.em >= .88 * em]
    anchor = max(main, key=lambda b: sum(abs(p.y - b.y) <= .08 * em for p in main))
    return _attach(parts, anchor, reasons, depth)


def _definitions(tree, reasons):
    """Index explicit definitions without copying glyphs or evaluating 0/0.

    Spans address children of the root sequence. A comma inside a delimited
    argument or under a summation sign belongs to its own subtree.
    """
    nodes = tree["children"]
    tokens = [p.get("value") if p["kind"] == "symbol" else None for p in nodes]
    start = 0
    for end in range(len(nodes) + 1):
        if end < len(nodes) and tokens[end] not in (",", ";"):
            continue
        stop = end - int(end > start and tokens[end - 1] == ".")
        marks = [(i, i + (1 if tokens[i] == "≔" else 2)) for i in range(start, stop)
                 if tokens[i] == "≔" or tokens[i:i+2] == [":", "="]]
        if marks:
            left, right = marks[0]
            if len(marks) != 1 or left == start or right >= stop:
                reasons.add("incomplete_or_ambiguous_definition")
            else:
                fraction = left == start + 1 and nodes[start]["kind"] == "fraction"
                quotient = fraction or "/" in tokens[start:left]
                yield dict(kind="quotient_convention" if quotient else "definition",
                           lhs=[start, left], operator=[left, right], rhs=[right, stop])
        start = end + 1


def _read(glyphs, rules, tag=(), number=None):
    parts = [_glyph(g) for g in glyphs if g.text.strip() and g.size > 0]
    if not parts:
        return None
    reasons = set()
    if any("\ufffd" in p.text or any(unicodedata.category(c) in {"Cc", "Co"} for c in p.text) for p in parts):
        reasons.add("undecoded_glyph")
    if any("\u239b" <= p.text <= "\u23ad" for p in parts):
        reasons.add("multipart_delimiter")
    expr = _parse(parts, rules, reasons)
    definitions = list(_definitions(expr.tree, reasons))
    if definitions:
        expr.tree["definitions"] = definitions
    evidence = dict(source="native_glyph_geometry", baseline=expr.y, font_size=expr.em,
                    glyph_indices=sorted(g.index for g in glyphs),
                    rules=[dict(index=r.index, bbox=list(r.bbox), kind=r.kind) for r in rules])
    if tag:
        evidence.update(tag_bbox=_box(tag), tag_glyph_indices=[g.index for g in tag])
    return dict(latex=expr.latex, bbox=expr.bbox, tree=expr.tree, number=number,
                evidence=evidence, review_reasons=sorted(reasons))


def reconstruct_math(glyphs, rules=()) -> str:
    """Read one isolated expression. For whole pages use reconstruct_page."""
    result = _read(list(glyphs), list(rules))
    return result["latex"] if result else ""


def _rows(glyphs, rules, em):
    # Feed the bar's inferred axis into grouping as well. This bridges the
    # gap left by a wide fraction and can locate a stand-alone fraction.
    seeds = [_glyph(g) for g in glyphs if g.size >= .88 * em]
    seeds.extend(_Part("\ufffc", "", r.y + .25 * em, em, dict(kind="axis", bbox=list(r.bbox)))
                 for r in rules if r.kind == "fraction")
    rows = []
    for p in sorted(seeds, key=lambda p: p.y):
        if not rows or p.y - rows[-1][0].y > .07 * em:
            rows.append([])
        rows[-1].append(p)
    for row in rows:
        yield sorted(row, key=lambda p: p.x0)


def _groups(row, em):
    """Split columns first, then associate a detached tag with the row to its left."""
    segments = []
    for p in row:
        if not segments or p.x0 - segments[-1][-1].x1 > 4 * em:
            segments.append([])
        segments[-1].append(p)
    groups = []
    for segment in segments:
        match = _TAG.search("".join(p.text for p in segment))
        k = match.start() if match else -1
        if match and k == 0 and groups and not groups[-1][1]:
            groups[-1] = (groups[-1][0], segment, match[1])
        elif match and 0 < k < len(segment) and segment[k].x0 - segment[k - 1].x1 > .8 * em:
            groups.append((segment[:k], segment[k:], match[1]))
        else:
            groups.append((segment, [], None))
    return groups


def _display_seed(group, rules, y, em):
    # Exclude prose with embedded math. TeX uses Roman for both operator
    # names and ordinary words, so permit isolated names.
    prose = "".join(" " if _MATH_FONT.search(p.font) or re.match(r"CMR\d", p.font) else p.text for p in group)
    if re.search(r"[A-Za-z]{4,}", prose):
        return False
    # Stand-alone arithmetic expressions do not need a relation sign.
    # Restrict operands to symbols and numbers to exclude hyphenated prose.
    atom = r"(?:[^\W\d_]|\d+(?:\.\d+)?)"
    if re.fullmatch(rf"{atom}(?:[+−*/×÷-]{atom})+", "".join(p.text for p in group)):
        return True
    for p in group:
        if p.text not in _OPERATORS and p.text not in "=<>≤≥≈≠∼∈→≍" and p.tree["kind"] != "axis":
            continue
        # An operator inside a fraction is not a second display seed.
        if not any(r.kind == "fraction" and r.x0 < p.x < r.x1
                   and .18 * em < abs(y - r.y - .25 * em) < 1.3 * em for r in rules):
            return True
    return any(r.kind == "overline" and .2 * em < y - r.y < 1.1 * em
               and group[0].x0 <= r.x1 and group[-1].x1 + .2 * em >= r.x0 for r in rules)


def _displays(glyphs, rules):
    """Locate display rows independently of the PDF text stream order."""
    if not glyphs:
        return
    page_em = median(g.size for g in glyphs)
    by_id = {g.index: g for g in glyphs}
    for row in _rows(glyphs, rules, page_em):
        y = median(p.y for p in row)
        for group, labels, number in _groups(row, page_em):
            em = max(page_em, median(p.em for p in group))
            if not _display_seed(group, rules, y, em):
                continue
            tag = [by_id[p.tree["glyph"]] for p in labels]
            left, right = group[0].x0, group[-1].x1
            local = [r for r in rules if abs(r.y - y) < 1.7 * em
                     and r.x0 < right + em and r.x1 > left - em]
            left = min([left] + [r.x0 for r in local])
            right = max([right] + [r.x1 for r in local])
            selected = []
            large = [p for p in _words(group, False) if p.text in _OPERATORS or p.text in _CENTERED]
            nearby = [g for g in glyphs if abs(g.baseline - y) <= 1.65 * em and g not in tag
                      and left - .75 * em < (g.x0 + g.x1) / 2 < right + 1.7 * em]
            for g in nearby:
                dy = abs(g.baseline - y)
                # A pair straddling a missing bar is still evidence. Keep
                # both glyphs and let the parser flag their ambiguous axes.
                stacked = .6 * em <= dy <= em and any(
                    h.x0 < g.x1 and h.x1 > g.x0 and abs(h.baseline + g.baseline - 2 * y) < .18 * em
                    for h in nearby
                )
                if (dy < .6 * em or (dy < .82 * em and g.size < .88 * em)
                        or stacked or g.text in _OPERATORS or "CMEX" in g.font
                        or (g.text == "√" and any(abs(r.x0 - g.x1) < .2 * em for r in local))
                        or (g.size < .88 * em and any(p.x0 - em < g.x0 < p.x1 + 4 * em for p in large))
                        or any(r.x0 <= (g.x0 + g.x1) / 2 <= r.x1 for r in local)):
                    selected.append(g)
            if selected:
                yield _read(selected, local, tag, number)


def reconstruct_page(page) -> list[dict]:
    """Find displays and return LaTeX, a geometric tree, provenance and review flags."""
    ink = extract_math_ink(page)
    glyphs = [g for g in ink.glyphs if g.text.strip() and g.size > 0]
    rules = [r for r in ink.rules if r.kind in ("overline", "fraction", "radical")]
    rows = list(_displays(glyphs, rules))
    # A relation inside a limit can itself seed a row on a sparse page.
    # Only suppress duplicates with no distinct glyph evidence of their own.
    claims = [set(row["evidence"]["glyph_indices"]) for row in rows]
    return [row for i, row in enumerate(rows)
            if not any(claims[i] < other or (j < i and claims[i] == other)
                       for j, other in enumerate(claims))]
