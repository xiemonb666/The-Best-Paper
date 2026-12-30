"""Paper Studio v10.0 — Exploratory Distributional Semantic Flow, Symbol Forensics & Anti-Gaming Diagnostics.

IMPORTANT EPISTEMIC BOUNDARY (v10.0 Anti-Goodhart Upgrade):
All lexical and punctuation metrics in this module are EXPLORATORY DIAGNOSTIC PROBES ONLY —
NEVER primary quality scores or optimization targets. They identify locations worth inspecting
with independent LLM cognitive readers, and explicitly detect and reject repetition/substitution
exploits (e.g., 300-sentence repetition, <4-paragraph denominator collapse, However->Yet swap,
parenthetical spam, or empty/non-Latin denominator artifacts).
"""

from __future__ import annotations

import json
import math
import re
import statistics
from collections import Counter
from functools import lru_cache
from importlib.resources import files
from typing import Any, Literal

from paperstudio.models import Schema

ValidityStatus = Literal["valid", "insufficient_evidence", "unsupported_language", "low_entropy_repetition"]

_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_TEX_LABEL_RE = re.compile(r"\\label\s*\{[^{}]*\}")
_DISPLAY_MATH_RE = re.compile(
    r"\\begin\s*\{(?:equation|align|gather|multline|eqnarray|alignat)\*?\}.*?\\end\s*\{(?:equation|align|gather|multline|eqnarray|alignat)\*?\}"
    r"|\\\[.*?\\\]|\$\$.*?\$\$",
    re.S,
)
_INLINE_MATH_RE = re.compile(r"\$(?:\\.|[^$\\])+\$|\\\(.*?\\\)", re.S)
_ENV_NONPROSE_RE = re.compile(
    r"\\begin\s*\{(?:tikzpicture|pgfpicture|tabularx?|array|algorithmic|verbatim|lstlisting)\*?\}.*?"
    r"\\end\s*\{(?:tikzpicture|pgfpicture|tabularx?|array|algorithmic|verbatim|lstlisting)\*?\}",
    re.S,
)
_CITE_REF_RE = re.compile(r"\\(?:[a-zA-Z]*cite\w*|ref|eqref|cref|Cref|autoref|label)\*?(?:\[[^\]]*\])*\{[^}]*\}")
_CMD_UNWRAP_RE = re.compile(
    r"\\(?:textbf|textit|emph|text|mathrm|textrm|underline|textsc|texttt|paragraph|section|subsection|subsubsection)\*?\{([^{}]*)\}"
)
_CMD_STRIP_RE = re.compile(r"\\[A-Za-z@]+\*?(?:\[[^\]]*\])?")
_HEADING_RE = re.compile(
    r"\\(?:section|subsection|subsubsection|paragraph)\*?\s*\{([^{}]+)\}"
)
_REF_CUT_RE = re.compile(
    r"(?im)^\s*(?:\\(?:bibliography|printbibliography)\b|\\appendix\b|\\section\*?\s*\{\s*(?:References|Bibliography|Appendix|Acknowledgments)\b|(?:References|REFERENCES|Bibliography)\s*$)"
)
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z“\"(\[])")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")

_SENT_INIT_HOWEVER_RE = re.compile(r"(?:^|[.!?]\s+)However\s*,")
_SENT_INIT_PIVOT_RE = re.compile(
    r"(?:^|[.!?]\s+)(?:However|Yet|Nevertheless|Nonetheless|Still|Conversely)\b(?:\s*,)?"
)
_MID_SENT_HOWEVER_RE = re.compile(r",\s+however\s*,")
_SENT_INIT_THEREFORE_RE = re.compile(r"(?:^|[.!?]\s+)(?:Therefore|Thus|Hence|Consequently)\s*,")
_EM_DASH_RE = re.compile(r"—|---|\s--\s|\s–\s")
_EVAL_ADVERB_RE = re.compile(
    r"\b(?:Surprisingly|Remarkably|Crucially|Importantly|Notably|Interestingly|Significantly|Dramatically|Strikingly)\s*,?",
    re.I,
)
_WE_CONJECTURE_RE = re.compile(r"\bwe\s+(?:conjecture|hypothesize|suspect|speculate|believe)\b", re.I)
_WE_PROVE_SHOW_RE = re.compile(
    r"\bwe\s+(?:show|prove|demonstrate|observe|find|propose|introduce|present|establish)\b", re.I
)
_DEFENSIVE_RE = re.compile(
    r"\b(?:although\s+our\s+(?:method|approach|analysis)\s+(?:has|suffers)|despite\s+these\s+limitations,\s+our|"
    r"it\s+is\s+worth\s+noting\s+that\s+even\s+though|admittedly,\s+our)\b",
    re.I,
)
_PAREN_RE = re.compile(r"\(([^()\n]{1,220})\)")
_PAREN_ACRONYM_RE = re.compile(r"^\s*[A-Z][A-Za-z0-9-]{1,10}\s*$")
_PAREN_CITE_EQ_RE = re.compile(
    r"^\s*(?:\d+[a-z]?|\d+(?:\s*,\s*\d+)+|[a-z]|[ivx]+|.*?\b(?:19|20)\d{2}[a-z]?\b|"
    r"Fig\.?|Tab\.?|Eq(?:n)?\.?|Sec\.?|Alg\.?|Thm\.?|Def\.?|App\.?|P\d+|AL\d+|see\s+.*?\d{4})\s*$",
    re.I,
)
_LOAD_BEARING_PAREN_RE = re.compile(
    r"\b(?:assuming\s+that|provided\s+that|only\s+if|if\s+and\s+only\s+if|for\s+all\s+|"
    r"with\s+probability\s+at\s+least|subject\s+to|whenever\s+[^,]{4,}|under\s+assumption|"
    r"up\s+to\s+[^,]{3,}|except\s+when|unless\s+[^,]{3,})\b",
    re.I,
)
_HYPHEN_COMPOUND_RE = re.compile(r"\b[A-Za-z]{2,}-[A-Za-z]{2,}(?:-[A-Za-z]{2,})?\b")

_STOPWORDS = frozenset(
    "the a an and or of in to for on with by at from as is are was were be been being that this these those "
    "it its we our us they their them which who what where when why how can could may might will would shall "
    "should do does did have has had not no nor but if then than so such into onto over under between among "
    "through during before after above below up down out off about against per via also more most much many "
    "some any all each every both either neither other another same different new one two three first second "
    "third using used use show shown shows based paper work method model models approach results result problem "
    "performance learning neural network networks data training task tasks section figure table theorem lemma".split()
)

# Verified track-specific escalation medians directly from semantic_symbol_laws_v9.json
# (replaces v9's hardcoded 1.40 threshold which conflicted with llm_rl_empirical's 1.3945 median!)
_TRACK_ESCALATION_MEDIANS: dict[str, float] = {
    "theory": 1.44,
    "architecture_mechanism": 1.44,
    "generative_vision": 1.44,
    "llm_rl_empirical": 1.3945,
    "nature_science_ai4s": 1.44,
}


@lru_cache(maxsize=1)
def load_v9_three_layer_laws() -> dict[str, Any]:
    """Load the packaged 179-paper 3-layer semantic & symbol laws JSON."""
    data_path = files("paperstudio.corpus.data").joinpath("semantic_symbol_laws_v9.json")
    return json.loads(data_path.read_text(encoding="utf-8"))


def extract_clean_prose_from_tex(source_tex: str) -> str:
    """Strip LaTeX preamble, comments, display math, non-prose envs, and citations cleanly."""
    text = _TEX_COMMENT_RE.sub("", source_tex)
    m_doc = re.search(r"\\begin\s*\{document\}", text)
    if m_doc:
        text = text[m_doc.end() :]
    m_end = re.search(r"\\end\s*\{document\}", text)
    if m_end:
        text = text[: m_end.start()]
    m_ref = _REF_CUT_RE.search(text)
    if m_ref and m_ref.start() > len(text) * 0.15:
        text = text[: m_ref.start()]

    text = _ENV_NONPROSE_RE.sub(" ", text)
    text = _DISPLAY_MATH_RE.sub(" MATHBLOCK ", text)
    text = _INLINE_MATH_RE.sub(" MATH ", text)
    text = _CITE_REF_RE.sub(" ", text)
    for _ in range(3):
        text = _CMD_UNWRAP_RE.sub(r"\1", text)
    text = _CMD_STRIP_RE.sub(" ", text)
    text = text.replace("{", " ").replace("}", " ").replace("~", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _content_tokens(s: str) -> Counter[str]:
    toks = [w.lower() for w in re.findall(r"[A-Za-z]{3,}", s)]
    return Counter(w for w in toks if w not in _STOPWORDS and w not in ("math", "mathblock"))


def _cos_sim(c1: Counter[str], c2: Counter[str]) -> float:
    if not c1 or not c2:
        return 0.0
    common = set(c1.keys()) & set(c2.keys())
    num = sum(c1[k] * c2[k] for k in common)
    d1 = math.sqrt(sum(v * v for v in c1.values()))
    d2 = math.sqrt(sum(v * v for v in c2.values()))
    return num / (d1 * d2) if (d1 * d2) > 0 else 0.0


class DistributionalFlowMetrics(Schema):
    word_count: int
    paragraph_count: int
    distant_pair_count: int = 0
    unique_sentence_ratio: float = 1.0
    q1_to_q4_primitive_persistence_pct: float
    escalation_ratio: float
    para_local_cohesion: float
    distant_redundancy_mean: float
    high_redundancy_pairs_pct: float
    given_new_sent_chain: float
    zero_chain_breaks_pct: float
    distant_redundant_pairs: list[dict[str, Any]] = []


class CleanSymbolForensics(Schema):
    word_count: int
    sentence_count: int
    sent_init_however_1k: float
    sent_init_pivot_family_1k: float = 0.0
    mid_sent_however_1k: float
    mid_to_total_however_pct: float | None
    sent_init_therefore_1k: float
    semantic_parens_1k: float
    acronym_parens_1k: float
    em_dashes_1k: float
    questions_total: int
    questions_1k: float
    comma_free_sent_pct: float
    ultra_short_le8_pct: float
    brake_long_to_short_1k: float
    adj_sent_diff: float
    hyphen_compounds_1k: float
    eval_adverbs_1k: float
    we_conjecture_1k: float
    we_prove_show_1k: float
    defensive_1k: float


class SubtractionFinding(Schema):
    code: str
    severity: str
    message: str
    excerpt: str = ""
    evidence: dict[str, Any] = {}


class V9SemanticFlowAudit(Schema):
    schema_version: str = "10.0"
    measurement_role: Literal["exploratory_diagnostic"] = "exploratory_diagnostic"
    validity_status: ValidityStatus = "valid"
    track: str
    flow: DistributionalFlowMetrics
    symbols: CleanSymbolForensics
    subtraction_findings: list[SubtractionFinding] = []
    track_budget_signals: list[dict[str, Any]] = []
    net_word_delta_pct: float | None = None


def _assess_text_validity(prose: str, raw_words: list[str], sents: list[str]) -> ValidityStatus:
    if not raw_words:
        if _CJK_RE.search(prose):
            return "unsupported_language"
        return "insufficient_evidence"
    cjk_chars = len(_CJK_RE.findall(prose))
    if cjk_chars > len(raw_words) * 2 and len(raw_words) < 30:
        return "unsupported_language"
    if len(sents) >= 4:
        norm_sents = [re.sub(r"\s+", " ", s.lower().strip()) for s in sents]
        uniq_ratio = len(set(norm_sents)) / len(norm_sents)
        if uniq_ratio < 0.45:
            return "low_entropy_repetition"
    return "valid"


def compute_distributional_semantic_flow(prose: str) -> DistributionalFlowMetrics:
    """Compute Layer-2 zero-LLM exploratory distributional flow diagnostics."""
    words = _WORD_RE.findall(prose)
    wc = len(words)
    if wc == 0:
        return DistributionalFlowMetrics(
            word_count=0,
            paragraph_count=0,
            distant_pair_count=0,
            unique_sentence_ratio=0.0,
            q1_to_q4_primitive_persistence_pct=0.0,
            escalation_ratio=0.0,
            para_local_cohesion=0.0,
            distant_redundancy_mean=0.0,
            high_redundancy_pairs_pct=0.0,
            given_new_sent_chain=0.0,
            zero_chain_breaks_pct=0.0,
            distant_redundant_pairs=[],
        )

    paras = [p.strip() for p in re.split(r"\n\s*\n", prose) if len(re.findall(r"[A-Za-z]{3,}", p)) >= 20]
    norm = re.sub(r"\s+", " ", prose).strip()
    sents = [s.strip() for s in _SENT_SPLIT_RE.split(norm) if len(re.findall(r"[A-Za-z]{3,}", s)) >= 5]
    norm_sents = [re.sub(r"\s+", " ", s.lower().strip()) for s in sents]
    uniq_sent_ratio = (len(set(norm_sents)) / len(norm_sents)) if norm_sents else 1.0

    # Sample evenly across the entire manuscript instead of truncating at paras[:80] / sents[:400]
    s_sample = sents if len(sents) <= 400 else [sents[int(i * len(sents) / 400)] for i in range(400)]
    s_vecs = [_content_tokens(s) for s in s_sample]
    adj_s = [_cos_sim(s_vecs[i], s_vecs[i + 1]) for i in range(len(s_vecs) - 1)]
    given_new = statistics.mean(adj_s) if adj_s else 0.0
    zero_breaks = (100.0 * sum(1 for x in adj_s if x == 0.0) / len(adj_s)) if adj_s else 0.0

    p_sample = paras if len(paras) <= 120 else [paras[int(i * len(paras) / 120)] for i in range(120)]
    p_vecs = [_content_tokens(p) for p in p_sample]
    adj_p = [_cos_sim(p_vecs[i], p_vecs[i + 1]) for i in range(len(p_vecs) - 1)]
    local_coh = statistics.mean(adj_p) if adj_p else 0.0

    distant_sims: list[float] = []
    flagged_pairs: list[dict[str, Any]] = []
    for i in range(len(p_vecs)):
        for j in range(i + 3, len(p_vecs)):
            sim = _cos_sim(p_vecs[i], p_vecs[j])
            distant_sims.append(sim)
            if sim >= 0.45 and len(flagged_pairs) < 8:
                flagged_pairs.append({
                    "para_a": i + 1,
                    "para_b": j + 1,
                    "cosine_similarity": round(sim, 3),
                    "excerpt_a": p_sample[i][:120],
                    "excerpt_b": p_sample[j][:120],
                })
    dist_mean = statistics.mean(distant_sims) if distant_sims else 0.0
    high_red_pct = (100.0 * sum(1 for x in distant_sims if x >= 0.40) / len(distant_sims)) if distant_sims else 0.0

    # Anti-Exploit A1/A2: NEVER divide by 0.05 to yield 20.0 when fewer than 4 paragraphs exist
    # (zero distant pairs) OR when identical paragraphs repeat!
    if not distant_sims:
        esc_ratio = 0.0
    else:
        esc_ratio = local_coh / max(0.05, dist_mean)

    q_len = max(1, len(prose) // 4)
    q1_set = set(_content_tokens(prose[:q_len]).keys())
    q4_set = set(_content_tokens(prose[3 * q_len :]).keys())
    persistence = 100.0 * len(q1_set & q4_set) / max(1, len(q1_set))

    return DistributionalFlowMetrics(
        word_count=wc,
        paragraph_count=len(paras),
        distant_pair_count=len(distant_sims),
        unique_sentence_ratio=round(uniq_sent_ratio, 4),
        q1_to_q4_primitive_persistence_pct=round(persistence, 2),
        escalation_ratio=round(esc_ratio, 3),
        para_local_cohesion=round(local_coh, 4),
        distant_redundancy_mean=round(dist_mean, 4),
        high_redundancy_pairs_pct=round(high_red_pct, 2),
        given_new_sent_chain=round(given_new, 4),
        zero_chain_breaks_pct=round(zero_breaks, 2),
        distant_redundant_pairs=flagged_pairs,
    )


def compute_clean_symbol_forensics(prose: str) -> CleanSymbolForensics:
    """Compute exploratory punctuation, discourse, and cadence diagnostics on clean prose."""
    words = _WORD_RE.findall(prose)
    wc = len(words)
    if wc == 0:
        return CleanSymbolForensics(
            word_count=0,
            sentence_count=0,
            sent_init_however_1k=0.0,
            sent_init_pivot_family_1k=0.0,
            mid_sent_however_1k=0.0,
            mid_to_total_however_pct=None,
            sent_init_therefore_1k=0.0,
            semantic_parens_1k=0.0,
            acronym_parens_1k=0.0,
            em_dashes_1k=0.0,
            questions_total=0,
            questions_1k=0.0,
            comma_free_sent_pct=0.0,
            ultra_short_le8_pct=0.0,
            brake_long_to_short_1k=0.0,
            adj_sent_diff=0.0,
            hyphen_compounds_1k=0.0,
            eval_adverbs_1k=0.0,
            we_conjecture_1k=0.0,
            we_prove_show_1k=0.0,
            defensive_1k=0.0,
        )

    scale = 1000.0 / wc
    norm = re.sub(r"\s+", " ", prose).strip()
    sents = [s.strip() for s in _SENT_SPLIT_RE.split(norm) if len(_WORD_RE.findall(s)) >= 3]
    lens = [len(_WORD_RE.findall(s)) for s in sents]
    n_sents = max(1, len(lens))

    init_hw = len(_SENT_INIT_HOWEVER_RE.findall(norm))
    init_pivot = len(_SENT_INIT_PIVOT_RE.findall(norm))
    mid_hw = len(_MID_SENT_HOWEVER_RE.findall(norm))
    init_th = len(_SENT_INIT_THEREFORE_RE.findall(norm))
    em_dashes = len(_EM_DASH_RE.findall(prose))
    questions = norm.count("?")
    eval_adv = len(_EVAL_ADVERB_RE.findall(norm))
    we_conj = len(_WE_CONJECTURE_RE.findall(norm))
    we_show = len(_WE_PROVE_SHOW_RE.findall(norm))
    defensive = len(_DEFENSIVE_RE.findall(norm))
    hyphens = len(_HYPHEN_COMPOUND_RE.findall(norm))

    p_acronym = 0
    p_semantic = 0
    for inner in _PAREN_RE.findall(prose):
        if _PAREN_ACRONYM_RE.match(inner):
            p_acronym += 1
        elif _PAREN_CITE_EQ_RE.match(inner) or len(inner.split()) < 2:
            continue
        else:
            p_semantic += 1

    comma_free = 100.0 * sum(1 for s in sents if "," not in s) / n_sents
    ultra_short = 100.0 * sum(1 for length in lens if length <= 8) / n_sents
    if len(lens) >= 2:
        adj_diff = sum(abs(lens[i + 1] - lens[i]) for i in range(len(lens) - 1)) / (len(lens) - 1)
        brakes_ls = sum(1 for i in range(len(lens) - 1) if lens[i] >= 22 and lens[i + 1] <= 10)
    else:
        adj_diff, brakes_ls = 0.0, 0

    return CleanSymbolForensics(
        word_count=wc,
        sentence_count=len(lens),
        sent_init_however_1k=round(init_hw * scale, 2),
        sent_init_pivot_family_1k=round(init_pivot * scale, 2),
        mid_sent_however_1k=round(mid_hw * scale, 2),
        mid_to_total_however_pct=round(100.0 * mid_hw / (init_hw + mid_hw), 1) if (init_hw + mid_hw) > 0 else None,
        sent_init_therefore_1k=round(init_th * scale, 2),
        semantic_parens_1k=round(p_semantic * scale, 2),
        acronym_parens_1k=round(p_acronym * scale, 2),
        em_dashes_1k=round(em_dashes * scale, 2),
        questions_total=questions,
        questions_1k=round(questions * scale, 2),
        comma_free_sent_pct=round(comma_free, 1),
        ultra_short_le8_pct=round(ultra_short, 1),
        brake_long_to_short_1k=round(brakes_ls * scale, 2),
        adj_sent_diff=round(adj_diff, 2),
        hyphen_compounds_1k=round(hyphens * scale, 2),
        eval_adverbs_1k=round(eval_adv * scale, 2),
        we_conjecture_1k=round(we_conj * scale, 2),
        we_prove_show_1k=round(we_show * scale, 2),
        defensive_1k=round(defensive * scale, 2),
    )


def audit_subtraction_and_voice(
    source_tex: str,
    *,
    track: str = "theory",
    baseline_source_tex: str | None = None,
) -> V9SemanticFlowAudit:
    """Run exploratory Layer-2/5 Flow, Symbol Forensics & Anti-Gaming Diagnostics."""
    laws = load_v9_three_layer_laws()
    trk = track if track in laws.get("five_track_profiles", {}) else "theory"
    prose = extract_clean_prose_from_tex(source_tex)
    raw_words = _WORD_RE.findall(prose)
    norm = re.sub(r"\s+", " ", prose).strip()
    sents = [s.strip() for s in _SENT_SPLIT_RE.split(norm) if len(_WORD_RE.findall(s)) >= 3]
    validity = _assess_text_validity(prose, raw_words, sents)

    flow = compute_distributional_semantic_flow(prose)
    symbols = compute_clean_symbol_forensics(prose)
    findings: list[SubtractionFinding] = []

    # 0. Anti-Goodhart validity checks (Exploits A1, A5, A6)
    if validity == "unsupported_language":
        findings.append(
            SubtractionFinding(
                code="unsupported_language_for_english_forensics",
                severity="WARN",
                message="Input contains predominantly non-Latin text; English lexical/symbol forensics are not applicable.",
            )
        )
    elif validity == "insufficient_evidence":
        findings.append(
            SubtractionFinding(
                code="insufficient_prose_for_forensics",
                severity="WARN",
                message="No extractable English prose tokens found; flow and symbol metrics are uninformative.",
            )
        )
    elif validity == "low_entropy_repetition":
        findings.append(
            SubtractionFinding(
                code="repetitive_text_gaming_detected",
                severity="BLOCK",
                message=(
                    f"Severe sentence repetition detected (unique_sentence_ratio={flow.unique_sentence_ratio:.3f}). "
                    "Lexical persistence/escalation signals are invalidated and receive zero credit."
                ),
                evidence={"unique_sentence_ratio": flow.unique_sentence_ratio, "sentence_count": len(sents)},
            )
        )

    # 1. Parenthesis Deletion Safety Test
    for m in _PAREN_RE.finditer(prose):
        inner = m.group(1).strip()
        if _LOAD_BEARING_PAREN_RE.search(inner):
            findings.append(
                SubtractionFinding(
                    code="load_bearing_condition_in_parens",
                    severity="WARN",
                    message=(
                        "Parenthesis Deletion Safety Test: a load-bearing assumption or quantifier appears "
                        "inside skippable parentheses. Promote theorem/scope conditions to the main clause."
                    ),
                    excerpt=f"({inner[:120]})",
                )
            )
            if sum(1 for f in findings if f.code == "load_bearing_condition_in_parens") >= 4:
                break

    if validity == "valid" and symbols.semantic_parens_1k > 30.0:
        findings.append(
            SubtractionFinding(
                code="excessive_parenthetical_density",
                severity="WARN",
                message=(
                    f"Semantic parentheticals ({symbols.semantic_parens_1k}/1k) exceed the healthy upper ceiling "
                    "(30.0/1k), suggesting parenthetical clutter or metric stuffing."
                ),
                evidence={"semantic_parens_1k": symbols.semantic_parens_1k},
            )
        )

    # 2. Evaluative Adverb Inflation
    adv_matches = list(_EVAL_ADVERB_RE.finditer(prose))
    track_ceiling = laws["five_track_profiles"][trk]["symbol_fingerprint"].get("eval_adverbs_1k_ceiling", 0.35)
    if validity == "valid" and (symbols.eval_adverbs_1k > track_ceiling or len(adv_matches) >= 3):
        findings.append(
            SubtractionFinding(
                code="evaluative_adverb_inflation",
                severity="WARN",
                message=(
                    f"Detected {len(adv_matches)} evaluative adverb opener(s) ({symbols.eval_adverbs_1k}/1k vs "
                    f"{trk} ceiling {track_ceiling}/1k). Replace evaluative adverbs with bare quantitative contrast."
                ),
                excerpt=", ".join(sorted({m.group(0).strip() for m in adv_matches})[:6]),
                evidence={"count": len(adv_matches), "per_1k": symbols.eval_adverbs_1k},
            )
        )

    # 2b. Mechanical pivot substitution check (Exploit A3: replacing 'However,' with 'Yet' / 'Nevertheless')
    if (
        validity == "valid"
        and symbols.sent_init_however_1k == 0.0
        and symbols.sent_init_pivot_family_1k >= 3.0
    ):
        findings.append(
            SubtractionFinding(
                code="mechanical_discourse_pivot_substitution",
                severity="WARN",
                message=(
                    f"Sentence-initial 'However,' is 0/1k while total discourse-pivot openers ('Yet/Nevertheless/Still') "
                    f"reach {symbols.sent_init_pivot_family_1k}/1k. Check for superficial synonym substitution."
                ),
                evidence={"sent_init_pivot_family_1k": symbols.sent_init_pivot_family_1k},
            )
        )

    # 3. Title-Duplicate Rhetorical Question check
    cleaned_tex = _TEX_LABEL_RE.sub(" ", _TEX_COMMENT_RE.sub("", source_tex))
    for m in _HEADING_RE.finditer(cleaned_tex):
        heading_txt = m.group(1).strip()
        after = cleaned_tex[m.end() : m.end() + 260].lstrip()
        first_sent = re.split(r"(?<=[.!?])\s+", after, maxsplit=1)[0]
        if "?" in first_sent:
            h_toks = set(_content_tokens(heading_txt).keys())
            s_toks = set(_content_tokens(first_sent).keys())
            overlap = len(h_toks & s_toks) / max(1, len(h_toks))
            if h_toks and overlap >= 0.45:
                findings.append(
                    SubtractionFinding(
                        code="title_duplicate_question",
                        severity="WARN",
                        message=(
                            "Opening sentence repeats the section/paragraph heading as a rhetorical question. "
                            "Answer the heading directly with a concrete claim instead."
                        ),
                        excerpt=f"[{heading_txt}] -> {first_sent[:110]}",
                        evidence={"token_overlap": round(overlap, 2)},
                    )
                )

    # 4. Cross-section semantic redundancy
    if flow.distant_redundant_pairs:
        findings.append(
            SubtractionFinding(
                code="cross_section_semantic_redundancy",
                severity="WARN",
                message=(
                    f"Detected {len(flow.distant_redundant_pairs)} high-redundancy distant paragraph pair(s) "
                    f"(distant redundancy={flow.distant_redundancy_mean:.3f}). Verify whether each recurrence "
                    "performs a genuinely new inferential or retrieval role; otherwise consolidate to one canonical home."
                ),
                excerpt=flow.distant_redundant_pairs[0]["excerpt_a"],
                evidence={"pairs": flow.distant_redundant_pairs[:4]},
            )
        )

    # 5. Q1->Q4 primitive persistence drop check (advisory only)
    if validity == "valid" and flow.word_count >= 600 and flow.q1_to_q4_primitive_persistence_pct < 26.0:
        findings.append(
            SubtractionFinding(
                code="low_q1_q4_primitive_persistence",
                severity="WARN",
                message=(
                    f"Q1->Q4 lexical primitive persistence is {flow.q1_to_q4_primitive_persistence_pct}% "
                    "(diagnostic reference median 32.39%). Verify with semantic continuity audit whether "
                    "opening objects still carry inferential role in Q4."
                ),
            )
        )

    # 6. Net expansion / bloat check
    net_delta_pct: float | None = None
    if baseline_source_tex:
        base_prose = extract_clean_prose_from_tex(baseline_source_tex)
        base_wc = max(1, len(_WORD_RE.findall(base_prose)))
        net_delta_pct = round(100.0 * (flow.word_count - base_wc) / base_wc, 2)
        if net_delta_pct > 5.0:
            findings.append(
                SubtractionFinding(
                    code="uncompensated_expansion_bloat",
                    severity="WARN",
                    message=(
                        f"Revised manuscript expanded by +{net_delta_pct}% ({base_wc} -> {flow.word_count} prose words) "
                        "without compensatory subtraction. Verify every added passage via deletion sensitivity."
                    ),
                    evidence={"baseline_words": base_wc, "revised_words": flow.word_count, "delta_pct": net_delta_pct},
                )
            )

    # 7. Track-stratified exploratory diagnostic signals (NEVER quality scores, NEVER 'strong' on decoys!)
    t_prof = laws["five_track_profiles"][trk]
    fp = t_prof["symbol_fingerprint"]
    track_esc_median = _TRACK_ESCALATION_MEDIANS.get(trk, 1.44)

    def _sig_status(is_in_band: bool, *, needs_distant: bool = False) -> str:
        if validity == "low_entropy_repetition":
            return "invalid_decoy"
        if validity != "valid":
            return "insufficient_evidence"
        if needs_distant and flow.distant_pair_count == 0:
            return "insufficient_paragraphs"
        return "in_diagnostic_band" if is_in_band else "watch"

    signals = [
        {
            "metric": "q1_to_q4_primitive_persistence_pct",
            "observed": flow.q1_to_q4_primitive_persistence_pct,
            "classic_p50": 32.39,
            "control_p50": 27.72,
            "advisory_only": True,
            "not_a_quality_score": True,
            "status": _sig_status(30.0 <= flow.q1_to_q4_primitive_persistence_pct <= 85.0),
        },
        {
            "metric": "escalation_ratio",
            "observed": flow.escalation_ratio,
            "track_classic_p50": track_esc_median,
            "control_p50": 1.369,
            "advisory_only": True,
            "not_a_quality_score": True,
            "status": _sig_status(track_esc_median <= flow.escalation_ratio <= 5.0, needs_distant=True),
        },
        {
            "metric": "sent_init_pivot_family_1k",
            "observed": symbols.sent_init_pivot_family_1k,
            "sent_init_however_1k": symbols.sent_init_however_1k,
            "track_classic_p50": fp.get("sent_init_however_1k_p50", 0.47),
            "control_p50": 0.87,
            "advisory_only": True,
            "not_a_quality_score": True,
            "status": _sig_status(
                symbols.sent_init_however_1k <= fp.get("sent_init_however_1k_p50", 0.53) + 0.25
                and symbols.sent_init_pivot_family_1k <= 2.5
            ),
        },
        {
            "metric": "semantic_parens_1k",
            "observed": symbols.semantic_parens_1k,
            "track_classic_p50": fp.get("semantic_parens_1k_p50", 9.07),
            "control_p50": 5.63,
            "advisory_only": True,
            "not_a_quality_score": True,
            "status": _sig_status(6.0 <= symbols.semantic_parens_1k <= 30.0),
        },
        {
            "metric": "comma_free_sent_pct",
            "observed": symbols.comma_free_sent_pct,
            "track_classic_p50": fp.get("comma_free_sent_pct_p50", 31.7),
            "control_p50": 27.3,
            "advisory_only": True,
            "not_a_quality_score": True,
            "status": _sig_status(28.0 <= symbols.comma_free_sent_pct <= 70.0),
        },
    ]

    return V9SemanticFlowAudit(
        validity_status=validity,
        track=trk,
        flow=flow,
        symbols=symbols,
        subtraction_findings=findings,
        track_budget_signals=signals,
        net_word_delta_pct=net_delta_pct,
    )
