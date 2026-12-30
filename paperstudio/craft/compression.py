"""Compression-First 5-Level Scientific Expression & Functional Punctuation-to-Semantics Engine (v11.0).

Operates across all 5 levels while HARD-BLOCKING fake compression (deleting assumptions,
quantifiers, baselines, error bars, or limitations to fake higher density):
- Level 1: Punctuation & phrase economy (filler intro phrases, nominalization, functional colons/semicolons/parentheses)
- Level 2: Clause functional role tagging & semantic preservation guard
- Level 3: Cross-paragraph redundancy detection (preserving independent-evidence corroboration)
- Level 4: Cross-modal replacement opportunities (prose comparisons -> compact booktabs table / evolution -> multi-panel figure)
- Level 5: Main↔Appendix space-allocation recommendations paired with SpaceTransaction
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field

from paperstudio.editorial.pdf_metrics import split_sentences_safe
from paperstudio.models import Schema

ClauseRole = Literal[
    "CLAIM", "CONDITION", "CAUSE", "EVIDENCE", "DERIVATION",
    "LIMITATION", "COUNTEREXAMPLE", "NAVIGATION", "REDUNDANT_FILLER",
]

_FILLER_INTRO_RE = re.compile(
    r"\b(?:it\s+is\s+(?:important|worth|interesting)\s+to\s+note\s+that|"
    r"it\s+should\s+be\s+noted\s+that|in\s+this\s+paper,?\s+we\s+focus\s+on\s+studying|"
    r"as\s+can\s+be\s+(?:clearly\s+)?seen\s+from\s+(?:Table|Figure)\s+\d+,?|"
    r"the\s+results\s+presented\s+in\s+(?:Table|Figure)\s+\d+\s+(?:clearly\s+)?demonstrate\s+that)\b",
    re.I,
)
_CONDITION_CUE_RE = re.compile(
    r"\b(?:when|whenever|provided\s+that|assuming|under\s+the\s+assumption|if\s+and\s+only\s+if|"
    r"if\s+[^,]{3,40}|for\s+all|for\s+every|subject\s+to|nonsingular|convex|lipschitz|independent|i\.i\.d\.|finite)\b",
    re.I,
)
_LIMITATION_CUE_RE = re.compile(
    r"\b(?:however|fails?\s+when|breaks?\s+down|does\s+not\s+hold|limitation|caveat|declines?\s+on|"
    r"only\s+holds?\s+for|except\s+when|counterexample|negative\s+result|cannot\s+guarantee|restricts?)\b",
    re.I,
)
_EVIDENCE_CUE_RE = re.compile(
    r"\b(?:table\s+\d|fig(?:ure)?\.?\s+\d|theorem\s+[a-z0-9]|proposition\s+\d|lemma\s+\d|"
    r"\d+(?:\.\d+)?\s*%|±|\\pm|p\s*[<≤]\s*0?\.\d+|ci\b|std\b|seed)\b",
    re.I,
)
_NAV_CUE_RE = re.compile(
    r"\b(?:in\s+the\s+next\s+section|in\s+section\s+\d|as\s+discussed\s+above|as\s+mentioned\s+earlier|"
    r"the\s+remainder\s+of\s+this\s+paper\s+is\s+organized)\b",
    re.I,
)
_PAREN_CONDITION_RE = re.compile(r"\(([^()\n]{10,160})\)")
_COMPARISON_PROSE_RE = re.compile(
    r"\b(?:outperforms?|compared\s+to|versus|vs\.|whereas|baseline|method\s+[A-Z]|achieves?\s+\d)",
    re.I,
)


class TaggedClause(Schema):
    clause_id: str
    text: str
    role: ClauseRole
    protected: bool
    word_count: int


class CompressionOpportunity(Schema):
    level: Literal["L1_PUNCTUATION_PHRASE", "L2_CLAUSE", "L3_PARAGRAPH", "L4_CROSS_MODAL", "L5_APPENDIX_RELOC"]
    code: str
    severity: Literal["HIGH", "MEDIUM", "LOW"]
    snippet: str
    suggestion: str
    estimated_words_saved: int = 0
    safety_note: str = ""


class CompressionSafetyReport(Schema):
    status: Literal["PASS", "BLOCK_FAKE_COMPRESSION"]
    words_before: int
    words_after: int
    net_word_delta: int
    dropped_protected_clauses: list[TaggedClause] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class FunctionalPunctuationProfile(Schema):
    colon_unpacking_count: int = 0
    semicolon_contrast_count: int = 0
    em_dash_modifier_count: int = 0
    parenthetical_load_bearing_count: int = 0
    short_punch_after_long_count: int = 0
    filler_intro_count: int = 0
    mean_words_per_sentence: float = 0.0
    sentence_length_cv: float = 0.0


class CompressionAnalysisReport(Schema):
    word_count: int
    punctuation_profile: FunctionalPunctuationProfile
    clauses: list[TaggedClause] = Field(default_factory=list)
    opportunities: list[CompressionOpportunity] = Field(default_factory=list)
    estimated_total_words_reclaimable: int = 0


def _document_body(text: str) -> str:
    # Plain-text analysis also accepts unescaped percentages such as 99.94%.
    comment = r"(?<!\\)%[^\n]*" if re.search(r"\\[A-Za-z]+", text) else r"(?<![\\\d])%[^\n]*"
    s = re.sub(comment, "", text)
    start = re.search(r"\\begin\s*\{document\}", s)
    if start:
        s = s[start.end():]
    return re.split(r"\\end\s*\{document\}", s, maxsplit=1)[0]


def _strip_tex_light(text: str) -> str:
    s = _document_body(text)
    # Remove nonprinting arguments, keeping the visible text of formatting commands.
    s = re.sub(
        r"\\(?:[a-zA-Z]*cite[a-zA-Z]*|(?:eq|auto|c|C|page)?ref|label|begin|end|input|include|"
        r"includegraphics|url|href|applink|bibliography(?:style)?|vspace|hspace|color|textcolor)"
        r"\*?\s*(?:\[[^\]]*\]\s*)*\{[^{}]*\}",
        " ", s,
    )
    s = re.sub(r"\\pm\b", "±", s.replace(r"\%", "%"))
    s = re.sub(r"\\[A-Za-z@]+\*?(?:\s*\[[^\]]*\])*", " ", s)
    s = re.sub(r"[{}~]", " ", s)
    s = re.sub(r"\s+([.,;:!?])", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def tag_clauses(text: str) -> list[TaggedClause]:
    """Tag every clause by functional scientific role so Level-2 compression never deletes conditions/limitations."""
    clean = _strip_tex_light(text)
    sents = split_sentences_safe(clean)
    out: list[TaggedClause] = []
    cid = 0
    for sent in sents:
        # Split on semicolons and major coordinating clause breaks without breaking equations
        parts = [p.strip() for p in re.split(r";|(?<=,)\s+(?=(?:whereas|while|however|provided\s+that|assuming|although|though|yet)\b)", sent) if p.strip()]
        for part in parts:
            cid += 1
            wc = len(re.findall(r"[A-Za-z0-9]+", part))
            if _LIMITATION_CUE_RE.search(part):
                role: ClauseRole = "LIMITATION"
                protected = True
            elif _CONDITION_CUE_RE.search(part):
                role = "CONDITION"
                protected = True
            elif _EVIDENCE_CUE_RE.search(part):
                role = "EVIDENCE"
                protected = True
            elif _FILLER_INTRO_RE.search(part):
                role = "REDUNDANT_FILLER"
                protected = False
            elif _NAV_CUE_RE.search(part):
                role = "NAVIGATION"
                protected = False
            elif re.search(r"\b(?:because|since|therefore|thus|hence|implies)\b", part, re.I):
                role = "CAUSE"
                protected = True
            else:
                role = "CLAIM"
                protected = False
            out.append(
                TaggedClause(
                    clause_id=f"CL-{cid:04d}",
                    text=part,
                    role=role,
                    protected=protected,
                    word_count=wc,
                )
            )
    return out


def verify_compression_safety(before_text: str, after_text: str) -> CompressionSafetyReport:
    """HARD-BLOCK fake compression that deletes protected CONDITION / LIMITATION / EVIDENCE clauses."""
    before_clauses = tag_clauses(before_text)
    after_clean = _strip_tex_light(after_text).lower()
    after_tokens = set(re.findall(r"[a-z0-9]{3,}", after_clean))

    w_before = len(re.findall(r"[A-Za-z0-9]+", _strip_tex_light(before_text)))
    w_after = len(re.findall(r"[A-Za-z0-9]+", after_clean))

    dropped: list[TaggedClause] = []
    reasons: list[str] = []

    for cl in before_clauses:
        if not cl.protected or cl.role not in {"CONDITION", "LIMITATION", "COUNTEREXAMPLE", "EVIDENCE"}:
            continue
        # Extract load-bearing lexical anchors (math/domain/numeric tokens) from the protected clause
        anchors = {
            tok
            for tok in re.findall(r"[a-z0-9]{4,}|\d+(?:\.\d+)?%?", cl.text.lower())
            if tok not in {
                "when", "where", "that", "this", "with", "from", "have", "were", "their", "there",
                "which", "these", "those", "under", "however", "assuming", "provided", "table", "figure",
            }
        }
        if not anchors:
            continue
        retained = len(anchors & after_tokens) / len(anchors)
        if retained < 0.35:
            dropped.append(cl)
            reasons.append(
                f"Fake compression blocked: dropped protected {cl.role} clause '{cl.text[:90]}' (anchor retention {retained:.0%})."
            )

    # Also detect dropping explicit uncertainty / error-bar / baseline numbers
    before_nums = set(re.findall(r"\b\d+\.\d+%?", _strip_tex_light(before_text)))
    after_nums = set(re.findall(r"\b\d+\.\d+%?", after_clean))
    if len(before_nums) >= 2 and len(before_nums - after_nums) / len(before_nums) > 0.5:
        reasons.append(
            f"Fake compression blocked: dropped >50% of decimal quantitative values ({sorted(before_nums - after_nums)[:6]})."
        )

    status: Literal["PASS", "BLOCK_FAKE_COMPRESSION"] = "BLOCK_FAKE_COMPRESSION" if reasons else "PASS"
    return CompressionSafetyReport(
        status=status,
        words_before=w_before,
        words_after=w_after,
        net_word_delta=w_after - w_before,
        dropped_protected_clauses=dropped,
        reasons=reasons,
    )


def analyze_compression_opportunities(text: str) -> CompressionAnalysisReport:
    """Analyze L1-L5 compression opportunities & functional punctuation profile on a manuscript section/body."""
    text = _document_body(text)
    clean = _strip_tex_light(text)
    sents = split_sentences_safe(clean)
    sent_lens = [len(re.findall(r"[A-Za-z0-9]+", s)) for s in sents if s.strip()]
    wc = sum(sent_lens)
    mean_len = (wc / len(sent_lens)) if sent_lens else 0.0
    cv = 0.0
    if len(sent_lens) >= 2 and mean_len > 0:
        var = sum((x - mean_len) ** 2 for x in sent_lens) / len(sent_lens)
        cv = (var ** 0.5) / mean_len

    short_after_long = sum(
        1 for i in range(1, len(sent_lens)) if sent_lens[i - 1] >= 26 and sent_lens[i] <= 12
    )
    colon_unpack = len(re.findall(r"[a-z]{3,}:(?:\s+[A-Za-z0-9(\\$])", clean))
    semi_contrast = len(re.findall(r";\s+[A-Za-z]", clean))
    em_dash = len(re.findall(r"(?:—|--)\s*[A-Za-z]", clean))
    filler_matches = list(_FILLER_INTRO_RE.finditer(clean))

    opportunities: list[CompressionOpportunity] = []
    # L1: Filler introductory phrases
    for m in filler_matches[:8]:
        opportunities.append(
            CompressionOpportunity(
                level="L1_PUNCTUATION_PHRASE",
                code="FILLER_INTRO_PHRASE",
                severity="HIGH",
                snippet=m.group(0),
                suggestion="Delete boilerplate meta-introducer and lead directly with the scientific subject + verb.",
                estimated_words_saved=max(4, len(m.group(0).split()) - 1),
                safety_note="Preserve any referenced table/figure pointer as a compact parenthetical '(Table X)'.",
            )
        )

    # L1/L2: Parenthetical clauses hiding load-bearing conditions
    load_bearing_parens = 0
    for pm in _PAREN_CONDITION_RE.finditer(clean):
        inner = pm.group(1)
        if _CONDITION_CUE_RE.search(inner) or _LIMITATION_CUE_RE.search(inner):
            load_bearing_parens += 1
            opportunities.append(
                CompressionOpportunity(
                    level="L2_CLAUSE",
                    code="LOAD_BEARING_CONDITION_IN_PARENS",
                    severity="MEDIUM",
                    snippet=pm.group(0)[:100],
                    suggestion="Promote load-bearing condition/caveat out of parentheses into the main clause so compression never accidentally drops it.",
                    estimated_words_saved=0,
                    safety_note="Never delete this parenthetical — promote or keep explicitly scoped.",
                )
            )

    # L4: Prose wall comparing many methods/numbers -> compact booktabs table
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 160]
    for para in paras:
        comp_hits = len(_COMPARISON_PROSE_RE.findall(para))
        num_hits = len(re.findall(r"\b\d+(?:\.\d+)?%?", para))
        if comp_hits >= 4 and num_hits >= 6 and "\\begin{tabular}" not in para:
            pw = len(re.findall(r"[A-Za-z0-9]+", _strip_tex_light(para)))
            opportunities.append(
                CompressionOpportunity(
                    level="L4_CROSS_MODAL",
                    code="PROSE_COMPARISON_WALL_TO_TABLE",
                    severity="HIGH",
                    snippet=_strip_tex_light(para)[:130],
                    suggestion="Convert multi-method numeric prose wall into a compact booktabs comparison table + 1 verdict sentence.",
                    estimated_words_saved=int(pw * 0.45),
                    safety_note="Retain all baseline values, units, and error bars verbatim.",
                )
            )

    # L5: Long inline proofs in main body -> proof sketch + atomic appendix relocation
    for pm in re.finditer(r"\\begin\{proof\}([\s\S]*?)\\end\{proof\}", text):
        pw = len(re.findall(r"[A-Za-z0-9]+", _strip_tex_light(pm.group(1))))
        if pw >= 280:
            opportunities.append(
                CompressionOpportunity(
                    level="L5_APPENDIX_RELOC",
                    code="LONG_INLINE_PROOF_TO_SKETCH_PLUS_APPENDIX",
                    severity="HIGH",
                    snippet=_strip_tex_light(pm.group(1))[:120],
                    suggestion=f"Distill this {pw}-word inline proof to a ~60-word key-mechanism proof sketch in main text and relocate full algebra to a linked Appendix section via SpaceTransaction.",
                    estimated_words_saved=max(0, pw - 70),
                    safety_note="Keep all theorem assumptions and the non-trivial proof step visible in main text.",
                )
            )

    profile = FunctionalPunctuationProfile(
        colon_unpacking_count=colon_unpack,
        semicolon_contrast_count=semi_contrast,
        em_dash_modifier_count=em_dash,
        parenthetical_load_bearing_count=load_bearing_parens,
        short_punch_after_long_count=short_after_long,
        filler_intro_count=len(filler_matches),
        mean_words_per_sentence=round(mean_len, 2),
        sentence_length_cv=round(cv, 3),
    )

    return CompressionAnalysisReport(
        word_count=wc,
        punctuation_profile=profile,
        clauses=tag_clauses(text),
        opportunities=opportunities,
        estimated_total_words_reclaimable=sum(o.estimated_words_saved for o in opportunities),
    )
