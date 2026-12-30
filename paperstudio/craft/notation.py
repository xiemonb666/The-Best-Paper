"""Global NotationRegistry across Main Body, Appendices, Equations, and Figures (v11.0)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Literal

from pydantic import Field

from paperstudio.craft.appendix_arch import _reference_targets
from paperstudio.models import Schema

# The assignment can fall on either side of the closing math delimiter.
_SYMBOL = (
    r"(?:[A-Za-zΑ-Ωα-ω]|\\(?:mathcal|mathbb|mathbf|mathsf|mathrm)\s*(?:\{[A-Za-z]\}|[A-Za-z])|\\[A-Za-z]+)"
    r"(?:_(?:\{[A-Za-z0-9,]+\}|[A-Za-z0-9]+))?"
)
_GREEK_TEX = dict(zip(
    "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΥΦΨΩ",
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau "
    "upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega".split(),
    strict=True,
))
_ASSIGN = r"(?::?=(?!=)|\\(?:coloneqq|triangleq|equiv)\b)"
_DEF_PATTERN = re.compile(
    r"(?:(?P<cue>\b(?:let|where|define|denote\s+by|set|write))\s+)?"
    rf"(?<![\\$])\$\s*(?P<symbol>{_SYMBOL})\s*"
    rf"(?:{_ASSIGN}\s*(?P<inside>[^$\n]{{1,256}})\$"
    rf"|\$\s*(?:{_ASSIGN}|(?P<verb>be|denotes?|is|represents?)\b)\s*(?P<outside>[^.,;\n]{{1,95}}))",
    re.I,
)
_PLAIN_DEF_PATTERN = re.compile(
    r"\b(?:let|where|define|denote\s+by|set|write)\s+"
    r"(?P<symbol>[A-Za-zΑ-Ωα-ω](?:_[A-Za-z0-9]+)?)\b\s*"
    r"(?:be\b|denotes?\b|is\b|represents?\b|:=|=)\s*(?P<outside>[^.,;\n]{1,95})",
    re.I,
)
_DISPLAY_EQ_RE = re.compile(r"\\begin\s*\{(equation|align|gather|multline)\}([\s\S]*?)\\end\s*\{\1\}")
_LABEL_RE = re.compile(r"\\label\s*\{([^{}]+)\}")
_MATH_STOPWORDS = frozenset({
    "a", "an", "the", "of", "in", "to", "for", "with", "on", "at", "by", "from", "be", "is", "are", "and", "or",
})


class NotationDefinition(Schema):
    symbol: str
    meaning: str
    zone: Literal["main", "appendix"]
    location_offset: int
    meaning_keywords: list[str] = Field(default_factory=list)


class NotationConflict(Schema):
    symbol: str
    severity: Literal["BLOCK", "WARN"]
    code: str
    first_definition: NotationDefinition
    conflicting_definition: NotationDefinition
    message: str


class EquationNumberingFinding(Schema):
    label: str | None
    zone: Literal["main", "appendix"]
    referenced: bool
    is_core_theorem_equation: bool
    note: str


class NotationRegistryReport(Schema):
    status: Literal["PASS", "WARN", "FAIL"]
    definitions: list[NotationDefinition] = Field(default_factory=list)
    unique_symbols: list[str] = Field(default_factory=list)
    conflicts: list[NotationConflict] = Field(default_factory=list)
    numbered_equations_total: int = 0
    unreferenced_numbered_equations: int = 0
    equation_findings: list[EquationNumberingFinding] = Field(default_factory=list)


def _meaning_tokens(text: str) -> set[str]:
    text = re.sub(r"\\(?:text|mathrm|mathbf|mathcal|mathbb|left|right|operatorname)\b", " ", text)
    return {
        w.lower()
        for w in re.findall(r"\\[A-Za-z]+|[A-Za-z]{4,}", text)
        if w.lower() not in _MATH_STOPWORDS
    }


def build_notation_registry(tex_source: str, *, appendix_text: str | None = None) -> NotationRegistryReport:
    """Scan main body + appendices to detect cross-zone symbol overloading and equation-numbering hygiene."""
    clean = re.sub(r"(?<!\\)%[^\n]*", "", tex_source)
    app_m = re.search(
        r"\\appendix(?![a-zA-Z@])|\\begin\s*\{appendices\}|\\section\*?\s*\{\s*Append(?:ix|ices)\b", clean
    )
    app_pos = app_m.start() if app_m else len(clean)
    if appendix_text:
        clean += "\n" + re.sub(r"(?<!\\)%[^\n]*", "", appendix_text)

    definitions: list[NotationDefinition] = []
    by_symbol: dict[str, list[NotationDefinition]] = defaultdict(list)

    matches = list(_DEF_PATTERN.finditer(clean))
    matches.extend(_PLAIN_DEF_PATTERN.finditer(clean))
    for m in sorted(matches, key=lambda match: match.start()):
        if m.re is _DEF_PATTERN and m["verb"] and not m["cue"]:
            continue
        sym = m["symbol"]
        sym = re.sub(r"^\\(mathcal|mathbb|mathbf|mathsf|mathrm)\s*([A-Za-z])(?=_|$)", r"\\\1{\2}", sym)
        sym = re.sub(r"_\{([A-Za-z0-9])\}$", r"_\1", sym)
        if sym[0] in _GREEK_TEX:  # PDF-extracted λ and LaTeX \lambda refer to the same symbol.
            sym = "\\" + _GREEK_TEX[sym[0]] + sym[1:]
        meaning = re.sub(r"\s+", " ", m["outside"] or m["inside"]).strip()
        if not meaning:
            continue
        zone: Literal["main", "appendix"] = "appendix" if m.start() >= app_pos else "main"
        kws = sorted(_meaning_tokens(meaning))
        defn = NotationDefinition(
            symbol=sym,
            meaning=meaning,
            zone=zone,
            location_offset=m.start(),
            meaning_keywords=kws,
        )
        definitions.append(defn)
        by_symbol[sym].append(defn)

    conflicts: list[NotationConflict] = []
    for sym, defs in sorted(by_symbol.items()):
        if len(defs) < 2:
            continue
        meaningful = [d for d in defs if d.meaning_keywords]
        if len(meaningful) < 2:
            continue
        first = meaningful[0]
        first_kw = set(first.meaning_keywords)
        for other in meaningful[1:]:
            other_kw = set(other.meaning_keywords)
            jaccard = len(first_kw & other_kw) / max(len(first_kw | other_kw), 1)
            # Flag overloading when two explicit definitions share zero semantic overlap
            if jaccard == 0.0:
                cross_zone = first.zone != other.zone
                conflicts.append(
                    NotationConflict(
                        symbol=sym,
                        severity="BLOCK" if cross_zone else "WARN",
                        code="CROSS_ZONE_SYMBOL_OVERLOADING" if cross_zone else "INTRA_ZONE_SYMBOL_OVERLOADING",
                        first_definition=first,
                        conflicting_definition=other,
                        message=(
                            f"Symbol '${sym}$' overloaded: defined as '{first.meaning}' ({first.zone}) "
                            f"and later redefined as '{other.meaning}' ({other.zone})."
                        ),
                    )
                )

    # Require an identical descriptive phrase and a unique main-body symbol.
    # A change of font can also originate in PDF extraction, so only warn.
    descriptions: dict[str, dict[str, NotationDefinition]] = defaultdict(dict)
    for defn in definitions:
        if len(defn.meaning_keywords) < 2:
            continue
        phrase = re.sub(r"\\(?:text|mathrm)\{([^{}]+)\}", r"\1", defn.meaning).strip(" $").casefold()
        phrase = re.sub(r"^(?:a|an|the)\s+", "", phrase)
        if defn.zone == "main":
            descriptions[phrase][defn.symbol] = defn
        elif len(descriptions.get(phrase, {})) == 1 and defn.symbol not in descriptions[phrase]:
            main = next(iter(descriptions[phrase].values()))
            conflicts.append(NotationConflict(
                symbol=main.symbol, severity="WARN", code="CROSS_ZONE_SYMBOL_CHANGE",
                first_definition=main, conflicting_definition=defn,
                message=f"Check whether '{phrase}' changes notation from {main.symbol} to {defn.symbol} in the appendix.",
            ))

    # Smart equation numbering hygiene: advise on unreferenced numbered equations while protecting core theorems
    all_refs = _reference_targets(clean)
    eq_findings: list[EquationNumberingFinding] = []
    unreferenced_count = 0
    numbered_total = 0
    for em in _DISPLAY_EQ_RE.finditer(clean):
        body = em.group(2)
        if "\\nonumber" in body or "\\notag" in body:
            continue
        numbered_total += 1
        labels = [key.strip() for key in _LABEL_RE.findall(body)]
        lbl = labels[0] if labels else None
        referenced = bool(all_refs.intersection(labels))
        zone_eq: Literal["main", "appendix"] = "appendix" if em.start() >= app_pos else "main"
        context_before = clean[max(0, em.start() - 220) : em.start()]
        is_core = bool(re.search(r"\\begin\s*\{(?:theorem|proposition|corollary|definition)", context_before, re.I))
        if not referenced:
            unreferenced_count += 1
            eq_findings.append(
                EquationNumberingFinding(
                    label=lbl,
                    zone=zone_eq,
                    referenced=False,
                    is_core_theorem_equation=is_core,
                    note=(
                        "Core theorem/definition equation (keep numbered for external citation/retrieval)."
                        if is_core
                        else "Numbered display equation is never referenced; consider using equation*/align* unless needed for external retrieval."
                    ),
                )
            )

    if any(c.severity == "BLOCK" for c in conflicts):
        status: Literal["PASS", "WARN", "FAIL"] = "FAIL"
    elif conflicts:
        status = "WARN"
    else:
        status = "PASS"

    return NotationRegistryReport(
        status=status,
        definitions=definitions,
        unique_symbols=sorted(by_symbol.keys()),
        conflicts=conflicts,
        numbered_equations_total=numbered_total,
        unreferenced_numbered_equations=unreferenced_count,
        equation_findings=eq_findings,
    )
