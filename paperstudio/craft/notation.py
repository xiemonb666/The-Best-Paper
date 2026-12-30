"""Global NotationRegistry across Main Body, Appendices, Equations, and Figures (v11.0)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

# Captures common LaTeX symbol definitions: "let $X$ denote ...", "where $\lambda$ is ...", "define $H := ..."
_DEF_PATTERN = re.compile(
    r"\b(?:let|where|define|denote\s+by|set|write)\s+\$([A-Za-z](?:_\{?[A-Za-z0-9,]+\}?)?|\\[A-Za-z]+(?:_\{?[A-Za-z0-9,]+\}?)?)\$"
    r"\s+(?:be|denotes?|is|represents?|=|:=)\s+([^.,;\n]{3,95})",
    re.I,
)
_DISPLAY_EQ_RE = re.compile(r"\\begin\s*\{(equation|align|gather|multline)\}([\s\S]*?)\\end\s*\{\1\}")
_LABEL_RE = re.compile(r"\\label\s*\{([^{}]+)\}")
_REF_RE = re.compile(r"\\(?:eq|auto|c|C)?ref\*?\s*\{([^{}]+)\}")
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
    return {
        w.lower()
        for w in re.findall(r"[A-Za-z]{4,}", text)
        if w.lower() not in _MATH_STOPWORDS
    }


def build_notation_registry(tex_source: str) -> NotationRegistryReport:
    """Scan main body + appendices to detect cross-zone symbol overloading and equation-numbering hygiene."""
    clean = re.sub(r"(?<!\\)%[^\n]*", "", tex_source)
    app_m = re.search(r"\\appendix(?![a-zA-Z@])|\\begin\s*\{appendices\}", clean)
    app_pos = app_m.start() if app_m else len(clean)

    definitions: list[NotationDefinition] = []
    by_symbol: dict[str, list[NotationDefinition]] = defaultdict(list)

    for m in _DEF_PATTERN.finditer(clean):
        sym = m.group(1).strip()
        meaning = re.sub(r"\s+", " ", m.group(2)).strip()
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
        first = defs[0]
        first_kw = set(first.meaning_keywords)
        if not first_kw:
            continue
        for other in defs[1:]:
            other_kw = set(other.meaning_keywords)
            if not other_kw:
                continue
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

    # Smart equation numbering hygiene: advise on unreferenced numbered equations while protecting core theorems
    all_refs = set(_REF_RE.findall(clean))
    eq_findings: list[EquationNumberingFinding] = []
    unreferenced_count = 0
    numbered_total = 0
    for em in _DISPLAY_EQ_RE.finditer(clean):
        body = em.group(2)
        if "\\nonumber" in body or "\\notag" in body:
            continue
        numbered_total += 1
        lbl_m = _LABEL_RE.search(body)
        lbl = lbl_m.group(1) if lbl_m else None
        referenced = bool(lbl and lbl in all_refs)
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
