"""Natural English rhythm preservation and Deletion Test for defensive prose (v12.0 §5.3).

Core rules (§5.3):
- NO banned-word lists (negations can carry impossibility theorems and vital counterexamples!).
- Apply a concrete Deletion Test to suspected defensive hedges: if deleting a sentence/clause leaves
  facts, scope, evidence strength, attribution, reader action, and mandatory disclosure unchanged,
  recommend deletion; if deleting causes misreading, relocate the essential condition into the exact
  noun, theorem assumption, comparison scope, or figure caption.
- Flag internal review-note/benchmark leakage and prose-rhythm collapse (e.g. merging crisp sentences
  into 55+ word parenthetical monsters or semicolon explosions).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

_INTERNAL_LEAK_RE = re.compile(
    r"\b(?:Paper\s*Studio|benchmark\s+test\s+revision|Antigravity\s+and\s+Codex|"
    r"reviewer\s+[#]?\d+\s+asked|internal\s+(?:audit|revision|draft|benchmark)|blind\s+evaluation\s+pass|"
    r"re-?typeset\s+using\s+Paper\s*Studio|preserv(?:ed|ing)\s+without\s+modification)\b",
    re.I,
)
_DEFENSIVE_META_RE = re.compile(
    r"(?:^|\.\s+)(?:It\s+is\s+(?:worth\s+noting|worth\s+to\s+note|important\s+to\s+note)\s+that|"
    r"We\s+(?:emphasize|stress|note|clarify)\s+that\s+we\s+do\s+not\s+claim|"
    r"To\s+avoid\s+(?:any\s+)?misunderstanding|"
    r"Of\s+course,\s+this\s+does\s+not\s+mean|"
    r"One\s+might\s+(?:object|worry|wonder)\s+that)\b",
    re.I,
)
_GRANDEUR_EMPTY_RE = re.compile(
    r"\b(?:paradigm\s+shift|revolutionary|groundbreaking|game-?changing|unprecedented\s+breakthrough|"
    r"remarkably\s+surprising|shockingly)\b",
    re.I,
)
_SUBSTANTIVE_SCOPE_RE = re.compile(
    r"(?:\b(?:a\.e\.|a\.s\.|i\.i\.d\.)(?!\w)|\b(?:almost\s+everywhere|under\s+(?:assumption|condition|contract)|"
    r"interval|peak|mean\s+cost|without\s+replacement|revers(?:es?|al)|cannot|impossible|"
    r"lower\s+bound|upper\s+bound|fails?\s+when|only\s+when|iff|if\s+and\s+only\s+if)\b)",
    re.I,
)


class DefensiveDeletionTest(Schema):
    sentence: str
    location: str = ""
    facts_unchanged: bool
    scope_unchanged: bool
    evidence_unchanged: bool
    attribution_unchanged: bool
    reader_action_unchanged: bool
    disclosure_unchanged: bool
    verdict: Literal["DELETE_PURE_HEDGE", "RELOCATE_SCOPE_TO_NOUN_OR_CONDITION", "KEEP_SUBSTANTIVE"]
    guidance: str


class ProseRhythmReport(Schema):
    schema_version: str = "12.0"
    sentence_count: int
    mean_words: float
    short_sentence_ratio: float
    long_sentence_count_ge_45w: int
    semicolon_count: int
    semicolon_explosion_vs_orig: bool = False
    rhythm_collapsed_vs_orig: bool = False
    internal_leaks: list[str] = Field(default_factory=list)
    grandeur_cliches: list[str] = Field(default_factory=list)
    overlong_sentences: list[tuple[int, str]] = Field(default_factory=list)
    deletion_tests: list[DefensiveDeletionTest] = Field(default_factory=list)


def _split_prose_sentences(text: str) -> list[str]:
    clean = re.sub(r"\\(?:begin|end)\{(?:equation|align|table|figure|algorithm)\*?\}[\s\S]*?\\end\{(?:equation|align|table|figure|algorithm)\*?\}", " ", text)
    clean = re.sub(r"\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]", " ", clean)
    clean = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?(?:\{[^}]*\})?", " ", clean)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return []
    # Protect common abbreviations (e.g., i.i.d., a.e., a.s., Fig., Sec., Prop., Thm., Eq., vs., et al.)
    protected = re.sub(
        r"\b(e\.g|i\.e|i\.i\.d|a\.e|a\.s|Fig|Figs|Sec|Prop|Thm|Cor|Lem|Alg|Eq|Eqs|vs|cf|approx|et\s+al)\.",
        r"\1<DOT>",
        clean,
    )
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9(\"])", protected)
    return [p.replace("<DOT>", ".").strip() for p in parts if len(p.strip()) >= 8]


def run_defensive_deletion_test(sentence: str, *, location: str = "") -> DefensiveDeletionTest:
    """Apply §5.3 Deletion Test without banned-word lists."""
    s = sentence.strip()
    has_internal_leak = bool(_INTERNAL_LEAK_RE.search(s))
    has_meta_hedge = bool(_DEFENSIVE_META_RE.search(s))
    carries_scope = bool(_SUBSTANTIVE_SCOPE_RE.search(s))

    if has_internal_leak:
        return DefensiveDeletionTest(
            sentence=s,
            location=location,
            facts_unchanged=True,
            scope_unchanged=True,
            evidence_unchanged=True,
            attribution_unchanged=True,
            reader_action_unchanged=True,
            disclosure_unchanged=True,
            verdict="DELETE_PURE_HEDGE",
            guidance="Remove internal review/benchmark commentary from the manuscript submission path immediately.",
        )
    if has_meta_hedge and not carries_scope:
        return DefensiveDeletionTest(
            sentence=s,
            location=location,
            facts_unchanged=True,
            scope_unchanged=True,
            evidence_unchanged=True,
            attribution_unchanged=True,
            reader_action_unchanged=True,
            disclosure_unchanged=True,
            verdict="DELETE_PURE_HEDGE",
            guidance="Deletion leaves facts, scope, evidence, attribution, and reader action unchanged — delete pure defensive meta-commentary.",
        )
    if has_meta_hedge and carries_scope:
        return DefensiveDeletionTest(
            sentence=s,
            location=location,
            facts_unchanged=True,
            scope_unchanged=False,
            evidence_unchanged=False,
            attribution_unchanged=True,
            reader_action_unchanged=False,
            disclosure_unchanged=True,
            verdict="RELOCATE_SCOPE_TO_NOUN_OR_CONDITION",
            guidance="Remove the defensive wrapper ('We emphasize that we do not claim...'), and place the substantive scope/condition directly on the noun, theorem assumption, or comparison set.",
        )
    return DefensiveDeletionTest(
        sentence=s,
        location=location,
        facts_unchanged=False,
        scope_unchanged=not carries_scope,
        evidence_unchanged=False,
        attribution_unchanged=False,
        reader_action_unchanged=False,
        disclosure_unchanged=False,
        verdict="KEEP_SUBSTANTIVE",
        guidance="Carries substantive scientific claim, condition, impossibility, or counterexample — keep intact.",
    )


def audit_prose_rhythm_and_defensiveness(
    candidate_text: str,
    *,
    original_text: str | None = None,
) -> ProseRhythmReport:
    """Audit natural English rhythm, semicolon explosion, overlong merged sentences, internal leaks, and defensive hedges."""
    sents = _split_prose_sentences(candidate_text)
    word_counts = [len(re.findall(r"[A-Za-z0-9'-]+", s)) for s in sents]
    mean_w = round(sum(word_counts) / max(1, len(word_counts)), 2)
    short_ratio = round(sum(1 for w in word_counts if w <= 14) / max(1, len(word_counts)), 3)
    overlong = [(w, s[:160]) for w, s in zip(word_counts, sents) if w >= 45]
    semi_n = candidate_text.count(";")

    semi_explosion = False
    rhythm_collapsed = False
    if original_text:
        orig_sents = _split_prose_sentences(original_text)
        orig_wc = [len(re.findall(r"[A-Za-z0-9'-]+", s)) for s in orig_sents]
        orig_semi = original_text.count(";")
        orig_short = sum(1 for w in orig_wc if w <= 14) / max(1, len(orig_wc))
        if semi_n >= max(20, orig_semi * 3 + 6):
            semi_explosion = True
        if (orig_short - short_ratio) >= 0.18 and len(overlong) >= 3:
            rhythm_collapsed = True

    leaks = [m.group(0) for m in _INTERNAL_LEAK_RE.finditer(candidate_text)]
    cliches = [m.group(0) for m in _GRANDEUR_EMPTY_RE.finditer(candidate_text)]
    del_tests: list[DefensiveDeletionTest] = []
    for idx, s in enumerate(sents, 1):
        if _INTERNAL_LEAK_RE.search(s) or _DEFENSIVE_META_RE.search(s):
            del_tests.append(run_defensive_deletion_test(s, location=f"sentence#{idx}"))

    return ProseRhythmReport(
        sentence_count=len(sents),
        mean_words=mean_w,
        short_sentence_ratio=short_ratio,
        long_sentence_count_ge_45w=len(overlong),
        semicolon_count=semi_n,
        semicolon_explosion_vs_orig=semi_explosion,
        rhythm_collapsed_vs_orig=rhythm_collapsed,
        internal_leaks=leaks,
        grandeur_cliches=cliches,
        overlong_sentences=overlong[:12],
        deletion_tests=del_tests,
    )
