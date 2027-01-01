"""Descriptive manuscript profiles and sentence-level editorial evidence."""

from __future__ import annotations

import hashlib
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from typing import Any

from paperstudio.citation import measure_citation_layers
from paperstudio.docgraph.math_check import (
    EQUATION_DEFINITIONS,
    caption_metrics,
    check_math_integrity,
)
from paperstudio.editorial.diagnostics import (
    EMPTY_SUPERLATIVE_RE,
    HEDGE_RE,
    MECHANICAL_TRANSITION_RE,
    _body_measurement,
    _formula_leads,
    _fragment_reason,
    _heading,
    _intro_evidence,
    _intro_paragraph_count,
    _introduction,
    _main_body_nodes,
    _is_run_in_heading,
    _marker_offsets,
    _reading_spans,
    _tex_measurement,
    _word_counter,
    split_sentences,
)
from paperstudio.editorial.pdf_metrics import (
    EPISTEMIC_TENSION_RE,
    EQ_PRE_MOTIVATION_RE,
    SUBSTANTIVE_BRIDGE_RE,
    count_question_sentences,
    detect_min_body_heading_level,
    is_top_level_heading,
    measure_pdf_visuals,
)
from paperstudio.editorial.reading_units import live_caption
from paperstudio.models import StructuralNode

_TENSION_RE = EPISTEMIC_TENSION_RE
_CORE_IDEA_RE = re.compile(
    r"\b(?:we (?:propose|present|introduce|use|develop|design|consider|construct|study|derive|formulate|explore|investigate)|"
    r"key (?:idea|insight)|our (?:approach|method|model|framework|algorithm)|this (?:paper|work)|instead of|in this (?:paper|work)|we call)\b"
    r"|\b(?:sampler|algorithm|procedure|policy|estimator|classifier|predictor|model|method|rule|batch)"
    r"\b(?:\s+(?:in|from|with|using)\s+[^.!?]{1,48}?)?(?:\s+(?:can|then|also|first))?\s+"
    r"(?:uses?|draws?|buys?|allocates?|selects?|reuses?|locates?|replays?|maps?|"
    r"computes?|estimates?|updates?|assigns?|returns?|chooses?|samples?|predicts?|triggers?|controls?)\b"
    r"|本文提出|我们提出|核心思路|关键洞察|直觉上",
    re.I,
)
_CONTRIB_RE = re.compile(
    r"\b(?:contributions?|outperform\w*|achiev\w*|our results|we (?:also )?(?:show|prove|find|establish|demonstrate|evaluate|obtain|report)|"
    r"state.of.the.art|experiments? (?:show|demonstrate)|improv(?:es|ements?))\b"
    r"|\b(?:gain|benefit|reduction|error|risk|cost|accuracy|performance|rate|loss|bound|minimum|maximum)s?\b"
    r"[^.!?]{0,35}\b(?:exceeds?|falls?|rises?|drops?|decreases?|increases?|scales?|reaches?|improves?)\b"
    r"|\b(?:averages?|peaks? at|achieves?|saves?|reduces?|cuts?|outperforms?)\s+(?:by\s+)?(?:over\s+)?\d"
    r"|主要贡献|核心结果|主定理|实验表明",
    re.I,
)
_CONDITION_RE = re.compile(
    r"\b(?:if|when|whenever|under|assuming|provided that|subject to|conditional on|at (?:most|least|every)|"
    r"for (?:all|each|every|any|fixed)|with(?:out)? (?:a |the )?(?:fixed|known|no|bounded))\b|"
    r"若|当.+时|条件下|假设|至多|至少", re.I,
)
_ROADMAP_RE = re.compile(
    r"\b(?:organization of|organized as|rest of (?:the|this)|remainder of|in section \d|"
    r"section \d+ (?:presents|introduces|describes|provides|discusses)|we (?:then|finally) (?:review|discuss|turn))\b"
    r"|本文结构|第\s*\d+\s*节(?:介绍|给出|证明|讨论)",
    re.I,
)
_VISUAL_REF_RE = re.compile(
    r"\b(?:fig(?:ure)?s?\.?|tables?)\s*\d+|\\(?:[cC]|auto)?ref\*?\s*\{(?:fig|tab|alg)[^}]*\}|图\s*\d+|表\s*\d+",
    re.I,
)
_BRIDGE_CUE_RE = SUBSTANTIVE_BRIDGE_RE
_EQ_MOTIVATION_RE = EQ_PRE_MOTIVATION_RE
_INLINE_RELATED_RE = re.compile(
    r"\\[a-zA-Z]*cite\w*\*?(?:\[[^\]]*\])*\{[^{}]+\}|\[[1-9]\d*(?:[,\s–-]+\d+)*\]|"
    r"\b[A-Za-z]+(?:,\s*|\s+\()(?:19|20)\d\d[a-z]?\b|\bet al\.|"
    r"\b(?:prior|previous|recent|existing|earlier) (?:work|studies|methods|approaches)",
    re.I,
)
_CAPTION_TAKEAWAY_RE = re.compile(
    r"\b(?:shows?|illustrates?|demonstrates?|reveals?|compares?|key|notice|observe|why|suffices|fails?)\b",
    re.I,
)
_VAGUE_QUANT_GUARD_RE = re.compile(r"\d|%|O\(|\\Omega|\\Theta")
_VALUE = r"(?<![A-Za-z_\d])[-+−]?(?:\d+(?:[.,]\d+)*|\.\d+)"
_PAIR = re.compile(
    rf"{_VALUE}[^.!?。！？]{{0,42}}?(?:\b(?:vs\.?|versus|against|compared (?:with|to)|"
    rf"rather than|instead of|down from|up from|than|baseline|ours|control)\b\.?|[→↘↗]|\\(?:to|rightarrow)|"
    rf"相比|对比|降至|升至|降到|提高到|而非)[^.!?。！？]{{0,38}}?{_VALUE}", re.I,
)
_QUANT_RESULT = re.compile(
    rf"{_VALUE}\s*(?:\\?%|×|x\b|\\times|[- ]fold\b|pp\b|(?:percentage\s+)?points?\b|个百分点|倍)"
    rf"|\b(?:accuracy|precision|recall|auc|f1|mse|mae|rmse|bleu|mAP|perplexity|latency|"
    rf"throughput|error|loss|cost|speedup|gain|savings?|improvement|reduction)\b.{{0,32}}?{_VALUE}"
    rf"|(?:优于|降低|缩短|提高|减少|提升|下降|准确率|误差|加速).{{0,18}}?{_VALUE}", re.I,
)
_RESULT_CUE = re.compile(
    r"\b(?:gain|savings?|speedup|improvements?|faster|slower|higher|lower|better|worse|"
    r"fewer|less|more|achiev\w+|reach\w*|drop\w*|cut\w*|save\w*|reduc\w+|"
    r"improv\w+|increase\w*|decreas\w+|outperform\w*|beats?|rose|fell|halv\w+)\b"
    r"|优于|降低|缩短|提高|减少|提升|下降|准确率|误差|加速", re.I,
)
_METRIC = re.compile(
    r"\b(?:accuracy|precision|recall|auc|f1|mse|mae|rmse|bleu|mAP|perplexity|latency|"
    r"throughput|error|loss|cost)\b", re.I,
)
_FROM_TO = re.compile(rf"{_VALUE}\s*(?:\\?%|[a-z]{{1,4}})?\s+to\s+{_VALUE}", re.I)
_MATCHED_VALUES = re.compile(
    rf"{_VALUE}\s*(\\?%|ms|seconds?|trials?|labels?|samples?|points?|iterations?)"
    rf"(?![a-z]).{{1,50}}?{_VALUE}\s*\1(?![a-z])", re.I,
)
_CONFIGURATION = re.compile(
    r"\b(?:epochs?|layers?|seeds?|heads?|clusters?|iterations?|folds?|batches|samples?|"
    r"tokens?|steps?|datasets?|examples?|years?|classes|parameters?|trials?)\b", re.I,
)
_AUTHOR_CUE = re.compile(r"\b(?:we|ours?|this (?:paper|work|study))\b|我们|本文|本研究", re.I)
_PRIOR_CUE = re.compile(
    r"\b(?:prior|previous|earlier|past|existing|published) (?:work|studies|methods?|results?|reports?)"
    r"|\bet al\.|\b(?:others|they) (?:reported|found|obtained|achieved)|已有研究|以往研究|前人", re.I,
)
_HYPOTHETICAL = re.compile(
    r"\b(?:hypothesi[sz]\w*|hypothetical\w*|conjectur\w*|speculat\w*|expect\w*|"
    r"might|could|would|may|aim to|hope to|target(?:ing)?|projected|forecast\w*|suppose)\b"
    r"|预计|猜想|或许|可能|假设能", re.I,
)

_PROSE_TYPES = {
    "paragraph", "abstract", "list", "theorem", "lemma", "proposition",
    "corollary", "definition", "assumption", "proof",
}

SLOT_LABELS_ZH = {
    "context_setup": "背景与问题域建立",
    "curiosity_tension": "核心悬念与反直觉冲突",
    "core_idea_mechanism": "破局思路与心智机制",
    "contributions_results": "主要贡献与结果摘要",
    "roadmap_org": "章节结构导览",
    "inline_related_work": "引言内嵌相关工作",
}
SLOT_LABELS_EN = {
    "context_setup": "Context & Setup",
    "curiosity_tension": "Epistemic Tension & Puzzle",
    "core_idea_mechanism": "Core Idea & Mechanism",
    "contributions_results": "Contributions & Results",
    "roadmap_org": "Paper Roadmap",
    "inline_related_work": "Inline Related Work",
}

ROLE_LABELS_ZH = {
    "prior_result": "既有研究结果",
    "conjecture": "待验证的预期",
    "curiosity_hook": "悬念 / 反直觉钩子",
    "context_setup": "背景铺垫",
    "core_idea": "核心破局思路",
    "claim_result": "核心主张 / 结果",
    "formula_lead": "公式 / 定理引导",
    "visual_anchor": "配图 / 实例锚点",
    "transition_bridge": "承上启下过渡",
    "over_defense": "过度防御 / 空泛自评",
    "repetition_bloat": "冗长 / 机械衔接",
    "dense_drag": "超长高密度拖慢",
    "roadmap": "章节导览",
}
ROLE_LABELS_EN = {
    "prior_result": "Prior Result",
    "conjecture": "Hypothesis or Projection",
    "curiosity_hook": "Curiosity / Paradox Hook",
    "context_setup": "Context Setup",
    "core_idea": "Core Mechanism",
    "claim_result": "Core Claim / Result",
    "formula_lead": "Formula / Theorem Lead-In",
    "visual_anchor": "Visual / Caption Anchor",
    "transition_bridge": "Section Bridge",
    "over_defense": "Posture Hedge / Hype",
    "repetition_bloat": "Mechanical Transition",
    "dense_drag": "Dense Long Sentence",
    "roadmap": "Section Roadmap",
}

ACT_LABELS_ZH = [
    "第一幕 · 开篇与悬念建立 (0–20%)",
    "第二幕 · 问题抽象与直觉锚定 (20–40%)",
    "第三幕 · 核心机制与主定理 (40–60%)",
    "第四幕 · 证明展开与实验检验 (60–80%)",
    "第五幕 · 边界讨论与收束展望 (80–100%)",
]
ACT_LABELS_EN = [
    "Act 1 · Opening & Tension (0–20%)",
    "Act 2 · Abstraction & Intuition (20–40%)",
    "Act 3 · Core Mechanism & Main Result (40–60%)",
    "Act 4 · Proofs & Experiments (60–80%)",
    "Act 5 · Limits & Closing (80–100%)",
]


def _caption_details(node: StructuralNode) -> dict[str, Any]:
    caption = live_caption(node)
    counts = caption_metrics(caption)
    meta = node.metadata
    # Preserve font-run evidence only if the live caption still matches the same glyphs.
    previous = str(meta.get("caption") or "")
    same = "".join(caption.split()) == "".join(previous.split())
    if same and meta.get("literal_alpha_words") is not None:
        counts["literal_alpha_words"] = meta["literal_alpha_words"]
    conflicts = list(meta.get("math_conflicts") or []) if same else []
    # Check a changed reconstruction for a displaced radical or script without
    # confusing ordinary wording edits with an extraction mismatch.
    permuted = not same and Counter("".join(previous.split())) == Counter("".join(caption.split()))
    conflicts.extend(check_math_integrity(previous, caption)["conflicts"] if permuted
                     else check_math_integrity(caption)["conflicts"])
    return {
        "node_id": node.id, "page": node.anchor.pdf_page, "caption": caption,
        "caption_words": counts["literal_alpha_words"], "caption_preview": caption[:140],
        "math_conflicts": list(dict.fromkeys(conflicts)), **counts,
    }


_CORPUS_DIR = Path(__file__).resolve().parents[1] / "corpus" / "data"
_STYLE_METRICS = {
    "caption_alpha_words_median": "caption_words_median",
    "short_punch_pct": "short_punch_sentence_pct",
    "tension_per_1k_new_clf": "tension_per_1k_words",
}


def benchmark_binding() -> dict[str, str]:
    """Identify the actual data inputs and the report's measurement contract."""
    digest = hashlib.sha256()
    for name in ("descriptive_style_stats.json", "best_paper_empirical_laws.json", "corpus_v13_full_reaudit.json"):
        path = _CORPUS_DIR / name
        digest.update(name.encode())
        if path.is_file():
            # Git may check out the bundled JSON with CRLF on Windows.
            digest.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
        else:
            digest.update(b"missing")
    return {
        "corpus_version": "paperstudio-descriptive-v15-sha256:" + digest.hexdigest(),
        "denominator_definition": "main_body_prose_excluding_abstract_floats_math_references_appendix_v15",
        "template_version": "editorial-audit-v15",
        "algorithm_version": "regional-measurement-v15.1",
    }


def get_audit_benchmarks() -> dict[str, Any]:
    """Join by cohort and metric. Never combine a live median with archival quantiles."""
    from paperstudio.corpus.benchmarks import _live_v14_discriminative_power

    data = json.loads((_CORPUS_DIR / "best_paper_empirical_laws.json").read_bytes())
    style = json.loads((_CORPUS_DIR / "descriptive_style_stats.json").read_bytes())
    for group_id, group in data["groups"].items():
        cohort = "classics_134" if group_id == "overall" else f"classics_track:{group_id}"
        metrics = group["metrics"]
        for block in metrics.values():
            block.update(source="legacy_archive", cohort=cohort, total_n=group["n"])
        craft = data["craft_laws"][group_id]
        for row in style["rows"]:
            if row["cohort"] != cohort:
                continue
            metric = row["metric"]
            key = _STYLE_METRICS.get(metric, metric)
            details = row["details"]
            block = {
                "source": "descriptive_style_stats", "cohort": cohort, "metric": metric,
                "n": row["measurable_n"], "applicable_n": row["applicable_n"], "total_n": row["total_n"],
                "median": row["value"], "unit": row["unit"],
                **{f"q{p}": details.get(f"p{p}") for p in (10, 25, 75, 90)},
            }
            metrics[key] = block
            craft[key] = block
            craft["valid_n"][key] = block["n"]
    # These archived headlines embed pre-re-audit figures in prose. Regenerate
    # each affected headline and its track variants from the same lookup.
    headline_labels = {
        "tension_per_1k_words": "每千词张力信号", "intro_total_words": "完整引言词数",
        "equation_pre_motivation_pct": "公式前动机说明占比（%）",
        "short_punch_sentence_pct": "短句占比（%）",
    }
    for law in data["core_laws"]:
        keys = {"BP02": ("tension_per_1k_words",), "BP03": ("intro_total_words",),
                "BP06": ("equation_pre_motivation_pct", "short_punch_sentence_pct")}.get(law["id"])
        if not keys:
            continue
        headlines = {}
        for group_id, group in data["groups"].items():
            headlines[group_id] = " · ".join(
                f"{headline_labels[key]}中位数 {stat['median']:g} (n={stat['n']})"
                for key in keys if (stat := group["metrics"][key]).get("median") is not None
            )
        law["headline_stat"] = headlines.pop("overall")
        law["paper_type_variations"] = headlines
    data["discriminative_power"] = _live_v14_discriminative_power(data["discriminative_power"])
    return data


def _load_benchmarks_safe() -> dict[str, Any] | None:
    try:
        return get_audit_benchmarks()
    except (ImportError, OSError, ValueError, KeyError, TypeError):
        # Missing evidence must not silently switch back to historical medians.
        return None


def map_paper_type_to_group(paper_type: str, domain: str = "", *, thm_ratio: float | None = None) -> str:
    from paperstudio.corpus.benchmarks import map_paper_type_to_group as _bm_map

    return _bm_map(paper_type, domain, thm_ratio=thm_ratio)


def _section_openers(body: list[StructuralNode]) -> list[StructuralNode]:
    """Only direct prose openings of top-level sections can bridge two sections."""
    top_level = detect_min_body_heading_level(body)
    openers = []
    seen_first = False
    for idx, node in enumerate(body):
        if not is_top_level_heading(node, top_level) or _is_run_in_heading(node):
            continue
        if not seen_first:
            seen_first = True
            continue
        for following in body[idx + 1 : idx + 6]:
            if following.type in ("section", "heading"):
                break
            if following.type in ("paragraph", "list", "theorem", "definition"):
                openers.append(following)
                break
    return openers


def _result_evidence(sent: str) -> dict[str, Any]:
    """Report lexical evidence without treating a cited or projected value as our observation."""
    clean = re.sub(r"\\(?:\w*cite\w*|label|\w*ref)\*?(?:\[[^]]*\])*\{[^{}]*\}|\[\d+\]", " ", sent)
    clean = " ".join(clean.replace("$", "").split())
    result_cue = bool(_RESULT_CUE.search(clean) or _METRIC.search(clean))
    comparison = bool(_PAIR.search(clean) or (result_cue and _FROM_TO.search(clean))
                      or (_MATCHED_VALUES.search(clean) and re.search(
                          r"\b(?:requires?|needs?|costs?|takes?|baseline|ours|control)\b", clean, re.I)))
    if (comparison and not result_cue and _CONFIGURATION.search(clean)
            and re.search(r"\b(?:train\w*|compare\w*|test\w*|uses?|used|configure\w*|vary|varied)\b", clean, re.I)):
        comparison = False
    quantified = bool(_QUANT_RESULT.search(clean))
    # A training split or a year on its own supplies no result evidence.
    numeric = comparison or (quantified and result_cue)
    if not numeric and not _CONTRIB_RE.search(sent):
        return {}
    if _HYPOTHETICAL.search(clean) or sent.endswith(("?", "？")):
        attribution = "conjecture"
    elif _AUTHOR_CUE.search(clean):
        attribution = "own_result"
    elif _PRIOR_CUE.search(sent) or _INLINE_RELATED_RE.search(sent):
        attribution = "prior_result"
    else:
        attribution = "unattributed_result"
    return {"result_attribution": attribution, "numeric_comparison": comparison,
            "quantitative_result_cue": numeric, "attribution_basis": "lexical_cues_only"}


def _intro_roles(sent: str, *, marker: bool, evidence: dict[str, Any] | None = None) -> list[str]:
    """Retain overlapping functions, with conditions separate from the six budget slots."""
    evidence = _result_evidence(sent) if evidence is None else evidence
    attribution = evidence.get("result_attribution")
    roles = [
        key for key, hit in (
            ("curiosity_tension", marker or attribution == "conjecture"),
            ("core_idea_mechanism", _CORE_IDEA_RE.search(sent)),
            ("contributions_results", attribution in ("own_result", "unattributed_result")),
            ("roadmap_org", _ROADMAP_RE.search(sent)),
            ("inline_related_work", attribution == "prior_result" or _INLINE_RELATED_RE.search(sent)),
        ) if hit
    ] or ["context_setup"]
    if attribution:
        roles.append(attribution)
    if evidence.get("numeric_comparison"):
        roles.append("numeric_comparison")
    if _CONDITION_RE.search(sent):
        roles.append("conditions")
    return roles


def _measure_pdf_visuals(pdf_path: Path | None) -> dict[str, Any]:
    """Delegate to the single canonical PDF measurement engine."""
    return measure_pdf_visuals(pdf_path)


def measure_manuscript_full_profile(
    nodes: list[StructuralNode],
    pdf_path: Path | None = None,
    *,
    tex_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Measure the manuscript's full structural, Intro-slot, visual-layout, curiosity, and sentence-rhythm profile."""
    tex_metrics = _tex_measurement(nodes, tex_metrics)
    word_counter = _word_counter(tex_metrics)
    body = _main_body_nodes(nodes)
    prose_nodes = [n for n in body if n.type in _PROSE_TYPES and n.type != "abstract"]
    by_node = _reading_spans(prose_nodes)
    prose_words = sum(word_counter(s["text"]) for spans in by_node.values() for s in spans)
    intro_heading, intro_nodes = _introduction(body)
    intro_rows = _intro_evidence(intro_nodes, word_counter=word_counter)
    measured = _body_measurement(body, tex_metrics, prose_words, intro_heading, intro_rows)
    main_body_words = measured["main_body_words"]
    intro_words = measured["intro_total_words"]
    offsets = _marker_offsets(intro_rows)
    intro_para_count = _intro_paragraph_count(intro_nodes, intro_rows)
    intro_avg_para = round(intro_words / intro_para_count, 1) if intro_para_count else 0.0
    intro_share_pct = measured["intro_share_pct"]
    first_tension_word_offset = offsets["profile_marker_offset"]
    first_visual_ref_word_offset = None
    slot_words = dict.fromkeys(SLOT_LABELS_ZH, 0)
    for row in intro_rows:
        if first_visual_ref_word_offset is None and _VISUAL_REF_RE.search(row["text"]):
            first_visual_ref_word_offset = row["word_offset"]
        evidence = _result_evidence(row["text"])
        row.update(evidence)
        row["roles"] = _intro_roles(row["text"], marker=row["question"] or row["contrast"], evidence=evidence)
        slots = [role for role in row["roles"] if role in slot_words]
        # Divide a sentence's word budget over its labels without double counting.
        share, remainder = divmod(row["word_count"], len(slots))
        for i, role in enumerate(slots):
            slot_words[role] += share + int(i < remainder)
    intro_slots_pct = {
        k: round(100.0 * v / intro_words, 1) if intro_words else 0.0
        for k, v in slot_words.items()
    }
    first_tension_intro_pct = (
        round(100.0 * first_tension_word_offset / max(1, intro_words), 1)
        if first_tension_word_offset is not None and intro_words > 0
        else None
    )

    ast_figs = [n for n in body if n.type == "figure"]
    ast_tabs = [n for n in body if n.type == "table"]
    ast_eqs = [n for n in body if n.type == "equation"]

    eq_motivated = 0
    for idx, n in enumerate(body):
        if n.type != "equation":
            continue
        prev_txt = ""
        for j in range(idx - 1, max(-1, idx - 5), -1):
            if body[j].type in _PROSE_TYPES:
                prev_txt = body[j].text[-280:]
                break
            if body[j].type in ("section", "heading"):
                break
        if _EQ_MOTIVATION_RE.search(prev_txt) or _TENSION_RE.search(prev_txt):
            eq_motivated += 1
    eq_pre_mot_pct = round(100.0 * eq_motivated / len(ast_eqs), 1) if ast_eqs else None

    openers = _section_openers(body)
    sec_bridges_checked = len(openers)
    sec_bridges_hit = 0
    for opener in openers:
        first_two = " ".join(split_sentences(opener.text)[:2])
        if _BRIDGE_CUE_RE.search(first_two) or _TENSION_RE.search(first_two):
            sec_bridges_hit += 1
    section_bridge_rate_pct = (
        round(100.0 * sec_bridges_hit / sec_bridges_checked, 1) if sec_bridges_checked else None
    )

    sentence_lens: list[int] = []
    tension_total = 0
    explicit_questions = 0
    word_cursor = 0
    act_words = [0, 0, 0, 0, 0]
    act_tensions = [0, 0, 0, 0, 0]
    act_questions = [0, 0, 0, 0, 0]
    act_sections: list[list[str]] = [[], [], [], [], []]
    leads = _formula_leads(body)

    for n in body:
        if n.type in ("section", "heading"):
            if not _is_run_in_heading(n):
                current_sec = _heading(n)
                # A parent section can lead directly into its first subsection.
                group = act_sections[min(4, int(5 * word_cursor / max(1, main_body_words)))]
                if current_sec:
                    group.append(current_sec)
            continue
        if n.id not in by_node:
            continue
        spans = by_node[n.id]
        for i, span in enumerate(spans):
            sent = span["text"]
            sw = word_counter(sent)
            act_idx = min(4, int(5 * word_cursor / max(1, main_body_words)))
            act_words[act_idx] += sw
            word_cursor += sw
            if _fragment_reason(sent) or (n.id in leads and i == len(spans) - 1):
                continue
            sentence_lens.append(sw)
            t_hits = len(_TENSION_RE.findall(sent))
            q_hits = count_question_sentences(sent)
            tension_total += t_hits
            explicit_questions += q_hits
            act_tensions[act_idx] += t_hits
            act_questions[act_idx] += q_hits

    n_sents = max(1, len(sentence_lens))
    short_punch_pct = round(100.0 * sum(1 for x in sentence_lens if x <= 12) / n_sents, 1)
    long_sent_pct = round(100.0 * sum(1 for x in sentence_lens if x >= 35) / n_sents, 1)
    mean_s = sum(sentence_lens) / n_sents
    std_s = math.sqrt(sum((x - mean_s) ** 2 for x in sentence_lens) / n_sents) if len(sentence_lens) >= 2 else 0.0
    sent_cv = round(std_s / mean_s, 3) if mean_s > 0 else 0.0
    tension_per_1k = round(1000.0 * tension_total / max(1, main_body_words), 2)

    act_curve = []
    for i in range(5):
        aw = max(1, act_words[i])
        act_curve.append({
            "act": i + 1,
            "label_en": ACT_LABELS_EN[i],
            "label_zh": ACT_LABELS_ZH[i],
            "words": act_words[i],
            "tension_per_1k": round(1000.0 * act_tensions[i] / aw, 2),
            "question_count": act_questions[i],
            "sections": act_sections[i],
        })

    pdf_vis = _measure_pdf_visuals(pdf_path)
    if pdf_vis.get("pdf_measured"):
        main_pages = int(pdf_vis["main_body_pages"])
        fig_count = int(pdf_vis["main_body_figures_pdf"])
        tab_count = int(pdf_vis["main_body_tables_pdf"])

        fig1_page = pdf_vis["fig1_page"]
        fig1_area_pct = pdf_vis["fig1_area_pct"]
        fig1_width_pct = pdf_vis["fig1_width_pct"]
        avg_fig_area_pct = pdf_vis["avg_fig_area_pct"]
        max_drought = pdf_vis["max_visual_drought_pages"]
        drought_spans = pdf_vis["visual_drought_spans"]
        per_fig_details = pdf_vis["per_figure_details"]
        per_table_details = pdf_vis.get("per_table_details", [])
        page_source = "pdf"
    else:
        main_pages = max(1, round(main_body_words / 540))
        fig_count = len(ast_figs)
        tab_count = len(ast_tabs)
        fig1_page = None
        fig1_area_pct = None
        fig1_width_pct = None
        avg_fig_area_pct = None
        max_drought = None
        drought_spans = []
        per_fig_details = [
            {"figure_num": idx + 1, "area_pct": None, "width_pct": None, **_caption_details(n)}
            for idx, n in enumerate(ast_figs)
        ]
        per_table_details = [{"table_num": i, **_caption_details(n)} for i, n in enumerate(ast_tabs, 1)]
        page_source = "ast_estimated"

    literal_counts = [c["literal_alpha_words"] for c in per_fig_details if c.get("caption")]
    token_counts = [c["pdf_tokens"] for c in per_fig_details if c.get("caption")]
    cap_median = statistics.median(literal_counts) if literal_counts else None
    ast_counts = measured["equation_counts"]
    pdf_counts = pdf_vis.get("equation_counts")
    source_displays = any(n.type == "equation" and not n.metadata.get("lossy") for n in body)
    counts = ast_counts if tex_metrics or source_displays or not pdf_counts else pdf_counts
    if counts["display_env"] != len(ast_eqs):
        # A display-line count cannot supply a display-environment denominator.
        eq_pre_mot_pct = None
    # A source mention (which may refer to a table) cannot locate a float.
    fig1_in_intro = pdf_vis.get("fig1_in_intro")
    fig1_evidence = next((row for row in per_fig_details
                          if row["figure_num"] == 1 and fig1_page is not None), None)
    words_per_figure = round(main_body_words / fig_count, 1) if fig_count > 0 else None
    pages_per_figure = round(main_pages / fig_count, 2) if fig_count > 0 else None

    return {
        "evidence_source": "computed",
        "measurement_source": page_source,
        "measurement_scope": measured["measurement_scope"],
        "tex_metrics": tex_metrics,
        "pdf_sha256": pdf_vis.get("pdf_sha256"),
        "pdf_status": pdf_vis.get("pdf_status"),
        "pdf_boundary": pdf_vis.get("main_body_boundary"),
        "pdf_exclusions": pdf_vis.get("excluded_object_ids", []),
        "source_float_counts": {"figures": len(ast_figs), "tables": len(ast_tabs)},
        "figure_placement": {
            "status": "MEASURED" if fig1_evidence else "UNVERIFIED",
            "pdf_sha256": pdf_vis.get("pdf_sha256"), "page": fig1_page,
            "caption_object_id": (fig1_evidence or {}).get("caption_object_id"),
            "caption_bbox_pt": (fig1_evidence or {}).get("caption_bbox_pt"),
            "basis": "Numbered caption in the supplied PDF, pages are one-based." if fig1_evidence else None,
        },
        "metrics": {
            "section_count_main": measured["section_count_main"],
            "main_body_words": main_body_words,
            "main_body_pages": main_pages,
            "intro_total_words": intro_words,
            "intro_share_pct": intro_share_pct,
            "intro_paragraph_count": intro_para_count,
            "intro_avg_para_words": intro_avg_para,
            **offsets,
            "first_tension_intro_pct": first_tension_intro_pct,
            "first_visual_ref_word_offset": first_visual_ref_word_offset,
            "main_body_figures": fig_count,
            "main_body_tables": tab_count,
            "words_per_figure": words_per_figure,
            "pages_per_figure": pages_per_figure,
            "fig1_page": fig1_page,
            "fig1_in_intro": fig1_in_intro,
            "fig1_on_first_two_pages": fig1_page in (1, 2) if fig1_page is not None else None,
            "fig1_area_pct": fig1_area_pct,
            "fig1_width_pct": fig1_width_pct,
            "avg_fig_area_pct": avg_fig_area_pct,
            "caption_words_median": cap_median,
            "caption_literal_alpha_words_median": cap_median,
            "caption_pdf_tokens_median": statistics.median(token_counts) if token_counts else None,
            "max_visual_drought_pages": max_drought,
            "tension_per_1k_words": tension_per_1k,
            "explicit_questions_main": explicit_questions,
            "section_bridge_rate_pct": section_bridge_rate_pct,
            "equation_count_main": counts["display_env"],
            "equations_per_1k_words": round(1000 * counts["display_env"] / main_body_words, 2) if main_body_words else None,
            "sentence_count": len(sentence_lens),
            "equation_pre_motivation_pct": eq_pre_mot_pct,
            "short_punch_sentence_pct": short_punch_pct,
            "long_sentence_pct": long_sent_pct,
            "sentence_length_cv": sent_cv,
        },
        "citation_layers": measure_citation_layers(nodes=nodes, pdf_path=pdf_path),
        "equation_counts": counts,
        "equation_definitions": {
            **EQUATION_DEFINITIONS,
            **({"inline_math": "Inline expressions in active main-body TeX, excluding captions and floats."}
               if tex_metrics else {}),
        },
        "equation_count_source": "tex_metrics" if tex_metrics else ("pdf" if counts is pdf_counts else "structural_nodes"),
        "display_candidates": pdf_vis.get("display_candidates", []) if counts is pdf_counts else [
            {"node_id": n.id, "anchor": n.anchor.model_dump(mode="json"),
             "math_conflicts": n.metadata.get("math_conflicts", [])}
            for n in ast_eqs
        ],
        "caption_count_definitions": {
            "pdf_tokens": "Whitespace-separated caption tokens, excluding the figure label.",
            "literal_alpha_words": "Natural words after removing math and cross-references.",
        },
        "intro_sentence_roles": intro_rows,
        "intro_marker_definition": "Zero-based sentence start, counting words, Han characters and numeric literals. Earliest question or contrast cue.",
        "intro_slot_words_measured": sum(slot_words.values()),
        "intro_slot_coverage": "COMPLETE" if sum(slot_words.values()) == intro_words else "REVIEW_REQUIRED",
        "intro_slot_allocation": "Split word counts evenly across matching slots, assigning any remainder in listed order.",
        "intro_slots_pct": intro_slots_pct,
        "intro_slots_words": slot_words,
        "intro_found": intro_heading is not None,
        "act_tension_curve": act_curve,
        "visual_drought_spans": drought_spans,
        "per_figure_details": per_fig_details,
        "per_table_details": per_table_details,
    }


def build_sentence_pull_xray(nodes: list[StructuralNode], max_sentences: int = 240, *,
                             tex_metrics: dict[str, Any] | None = None) -> dict[str, Any]:
    """Audit every sentence in Abstract, Introduction, section openings, figure captions, and high-friction spans."""
    word_counter = _word_counter(_tex_measurement(nodes, tex_metrics))
    body = _main_body_nodes(nodes)
    _, intro_nodes = _introduction(body)
    intro_ids = {n.id for n in intro_nodes}
    intro_rows = _intro_evidence(intro_nodes, word_counter=word_counter)
    intro_by_span = {(row["node_id"], row["char_start"]): row for row in intro_rows}
    leads = _formula_leads(body)
    by_node = _reading_spans(body)
    excluded: Counter[str] = Counter()
    exclusions = []

    bridge_node_ids = {n.id for n in _section_openers(body)}

    entries: list[dict[str, Any]] = []
    cur_section = "Abstract"
    sent_counter = 0

    for n in body:
        if len(entries) >= max_sentences:
            break
        if n.type in ("section", "heading"):
            if not _is_run_in_heading(n):
                cur_section = _heading(n) or cur_section
            continue

        if n.type == "figure":
            evidence = _caption_details(n)
            cap = evidence["caption"]
            if cap:
                start = n.text.find(cap)
                sent_counter += 1
                entries.append({
                    "id": f"S{sent_counter:03d}", **evidence,
                    "section_title": cur_section, "section_bucket": "figure_caption",
                    "unit": "caption", "char_start": start if start >= 0 else None,
                    "char_end": start + len(cap) if start >= 0 else None,
                    "text": cap, "word_count": evidence["literal_alpha_words"],
                    "role": "visual_anchor", "roles": ["visual_anchor"],
                    "role_label_en": "Figure Caption", "role_label_zh": "图注",
                    "pull_score": 0, "takeaway_cue": bool(_CAPTION_TAKEAWAY_RE.search(cap)),
                    "reader_effect_en": "Check the visible comparison against the caption and its conditions.",
                    "reader_effect_zh": "请对照原图核查图注所述比较与适用条件。",
                    "rewrite_direction_en": "", "rewrite_direction_zh": "",
                    "evidence_source": "computed",
                })
            continue

        if n.type not in _PROSE_TYPES:
            continue

        is_abs = n.type == "abstract"
        is_intro = n.id in intro_ids
        is_bridge = n.id in bridge_node_ids and not is_intro
        bucket = "abstract" if is_abs else ("introduction" if is_intro else ("body_bridge" if is_bridge else "body_friction"))

        spans = by_node[n.id]
        next_is_eq = n.id in leads

        for si, span in enumerate(spans):
            cs, ce, sent = span["char_start"], span["char_end"], span["text"]
            if len(entries) >= max_sentences:
                break
            is_formula_lead = next_is_eq and si == len(spans) - 1
            evidence = _result_evidence(sent)
            reason = _fragment_reason(sent)
            if reason in {"short_fragment", "label_or_fragment"} and evidence.get("quantitative_result_cue"):
                reason = None
            if reason or is_formula_lead:
                reason = reason or "formula_lead"
                excluded[reason] += 1
                exclusions.append({"node_id": n.id, "char_start": cs, "char_end": ce, "reason": reason})
                if reason != "formula_lead":
                    continue
            wc = word_counter(sent)
            intro_row = intro_by_span.get((n.id, cs))
            has_tension = bool(_TENSION_RE.search(sent))
            has_q = sent.endswith(("?", "？"))
            has_hedge = bool(HEDGE_RE.search(sent))
            has_vague = bool(EMPTY_SUPERLATIVE_RE.search(sent)) and not _VAGUE_QUANT_GUARD_RE.search(sent)
            has_mech = bool(MECHANICAL_TRANSITION_RE.search(sent))
            has_visual = bool(_VISUAL_REF_RE.search(sent))
            has_idea = bool(_CORE_IDEA_RE.search(sent))
            attribution = evidence.get("result_attribution")
            has_contrib = attribution in {"own_result", "unattributed_result"}
            has_roadmap = bool(_ROADMAP_RE.search(sent))

            role = "context_setup"
            pull = 0
            effect_en = "Routine setup or background; steady pacing."
            effect_zh = "正常背景/信息交代，推进平稳。"
            action_en = ""
            action_zh = ""

            if is_formula_lead:
                # Preserve auditable formula contexts without treating them as prose.
                role = "formula_lead"
                pull = int(bool(_EQ_MOTIVATION_RE.search(sent)))
                effect_en = "Context for the following display, excluded from prose totals."
                effect_zh = "后续陈列式的引导语，单独记录，不计入正文句统计。"
            elif has_hedge or has_vague:
                role = "over_defense"
                pull = -1
                effect_en = "Contains posture disclaimers or ungrounded superlatives, diluting credibility and momentum."
                effect_zh = "出现防御性免责词或无具体基准的空泛形容词，削弱科学可信度并打断好奇心。"
                action_en = "Remove posture filler and attach true validity conditions or explicit baselines directly to the claim."
                action_zh = "删除姿态性修饰，把真正决定成立范围的条件或可比较的基线直接贴在主张旁。"
            elif wc >= 42:
                role = "dense_drag"
                pull = -1
                effect_en = f"Single sentence spans {wc} words with nested clauses, straining working memory."
                effect_zh = f"单句长达 {wc} 词，多重从句堆叠，工作记忆负担重，容易引发读者跳读或流失。"
                action_en = "Split into a crisp landing sentence (<=15 words) paired with the formal condition without breaking scope."
                action_zh = "拆分为“一短一长”两句：先用 ≤15 词短句抛出核心判断或悬念，再补形式化条件。"
            elif has_mech and not has_tension:
                role = "repetition_bloat"
                pull = -1
                effect_en = "Relies on a mechanical filler transition (Moreover/Furthermore) instead of causal progression."
                effect_zh = "用机械连接词（Moreover/Furthermore/Additionally）拼接段落，未体现因果推进或转折。"
                action_en = "Replace the filler connector by naming which open obstruction or piece of evidence advances the argument."
                action_zh = "删去机械过渡词，改为点明“承接上句的哪个未解疑问”或“哪组证据改变了判断”。"
            elif (has_tension and (is_abs or is_intro or is_bridge or wc <= 34)) or (has_q and (is_abs or is_intro) and wc <= 28):
                role = "curiosity_hook"
                pull = 1
                effect_en = (
                    "Poses a sharp, verifiable question creating an immediate expectation gap."
                    if has_q
                    else "Creates genuine epistemic tension contrasting expectation against reality."
                )
                effect_zh = (
                    "在关键开篇处提出可检验问题并建立预期落差，牵引读者继续阅读。"
                    if has_q
                    else "建立预期与现实之间的张力/转折，激发读者追问“为什么会这样？”。"
                )
            elif has_visual:
                role = "visual_anchor"
                pull = 1
                effect_en = "Anchors abstract exposition to a concrete figure, table, or example."
                effect_zh = "把抽象叙述锚定到图表/具体实例上，显著降低理解门槛并增强记忆点。"
            elif has_roadmap:
                role = "roadmap"
                pull = 0
                effect_en = "Section roadmap; keep concise or weave into the logical problem->mechanism->proof arc."
                effect_zh = "章节结构导览；若过长或与小标题重复会拖慢节奏，建议保持精炼或融入叙事逻辑链。"
                action_en = "Compress to 1-2 sentences if section headings are already self-explanatory."
                action_zh = "若全文结构已直观，可压缩为 1–2 句按“问题→破局→证明”串联的路线图。"
            elif attribution in {"prior_result", "conjecture"}:
                role = attribution
                effect_en = ("Attributes a result to prior work." if role == "prior_result"
                             else "Describes a hypothesis or projection that still needs evidence.")
                effect_zh = "引用既有研究结果。" if role == "prior_result" else "表达尚待验证的假设或预期。"
            elif has_idea:
                role = "core_idea"
                pull = 1
                effect_en = "Delivers the core generating idea or mechanism answering the opening tension."
                effect_zh = "给出核心破局思路或直觉机制，承接前文悬念并让读者看清解法方向。"
            elif has_contrib:
                role = "claim_result"
                pull = 1 if wc <= 32 else 0
                effect_en = "States a key contribution or result; most effective right after the expectation gap."
                effect_zh = "呈现核心结论或贡献；若尚未在读者心中建立冲突/动机，容易显得像平铺清单。"
                action_en = "" if pull == 1 else "Contrast the result directly against prior expectations and state its exact scope."
                action_zh = "" if pull == 1 else "把结论与前文预期做显式对照，突出“超预期之处”与精确适用边界。"
            elif is_bridge and si == 0:
                role = "transition_bridge"
                if _BRIDGE_CUE_RE.search(sent):
                    pull = 1
                    effect_en = "Opens the section by substantively picking up the prior section's open thread."
                    effect_zh = "章节开篇自然承接前文留下的问题，保持全文阅读惯性。"
                else:
                    pull = -1
                    effect_en = "Cold-starts a new section without naming which obstruction from the previous section it resolves."
                    effect_zh = "新章节直接冷启动，未承接上一节留下的悬念或动机，读者容易产生“为什么要读这一节”的割裂感。"
                    action_en = "Open by connecting directly to the remaining obstruction or hypothesis left open by the prior section."
                    action_zh = "在节首第一句先点出上一节尚未解决的具体障碍，再说明本节如何正面攻克。"
            else:
                role = "context_setup"
                pull = 0

            should_include = (
                is_abs
                or is_intro
                or (is_bridge and si < 2)
                or pull == -1
                or (pull == 1 and has_q)
                or is_formula_lead
            )
            if not should_include:
                continue

            roles = [role]
            for name, matches in (
                ("curiosity_hook", has_tension or has_q),
                ("core_idea", has_idea), ("claim_result", has_contrib),
                ("conditions", _CONDITION_RE.search(sent)), ("roadmap", has_roadmap),
                ("visual_anchor", has_visual), ("inline_related_work", attribution == "prior_result" or _INLINE_RELATED_RE.search(sent)),
                (attribution, attribution), ("numeric_comparison", evidence.get("numeric_comparison")),
            ):
                if matches and name not in roles:
                    roles.append(name)
            sent_counter += 1
            entries.append({
                "id": f"S{sent_counter:03d}",
                "node_id": n.id,
                "section_title": cur_section,
                "section_bucket": bucket,
                "unit": "formula_lead" if is_formula_lead else "prose",
                **evidence,
                "roles": roles,
                "intro_word_offset": intro_row["word_offset"] if intro_row else None,
                "question": has_q, "contrast": has_tension,
                **({"source_spans": span["source_spans"], "join_basis": span["join_basis"]}
                   if "source_spans" in span else {}),
                "char_start": cs,
                "char_end": ce,
                "text": sent,
                "word_count": wc,
                "role": role,
                "role_label_en": ROLE_LABELS_EN.get(role, role),
                "role_label_zh": ROLE_LABELS_ZH.get(role, role),
                "pull_score": pull,
                "reader_effect_en": effect_en,
                "reader_effect_zh": effect_zh,
                "rewrite_direction_en": action_en,
                "rewrite_direction_zh": action_zh,
                "evidence_source": "computed",
            })

    prose = [e for e in entries if e["unit"] == "prose"]
    pos = sum(1 for e in prose if e["pull_score"] > 0)
    neu = sum(1 for e in prose if e["pull_score"] == 0)
    neg = sum(1 for e in prose if e["pull_score"] < 0)
    intro_entries = [e for e in prose if e["section_bucket"] == "introduction"]
    intro_drag = sum(1 for e in intro_entries if e["pull_score"] < 0)
    intro_pull = sum(1 for e in intro_entries if e["pull_score"] > 0)

    return {
        "evidence_source": "computed",
        "summary": {
            "total_sentences_audited": len(prose),
            "excluded": dict(excluded),
            "captions_audited": sum(e["unit"] == "caption" for e in entries),
            "scope": "Selected prose spans only. No measured reader outcomes.",
            "selection_limit": max_sentences, "limit_reached": len(entries) >= max_sentences,
            **_marker_offsets(intro_rows),
            "pull_positive": pos,
            "pull_neutral": neu,
            "pull_drag": neg,
            "pull_ratio_pct": round(100.0 * pos / max(1, len(prose)), 1),
            "drag_ratio_pct": round(100.0 * neg / max(1, len(prose)), 1),
            "intro_sentences_audited": len(intro_entries),
            "intro_pull_count": intro_pull,
            "intro_drag_count": intro_drag,
        },
        "sentences": entries,
        "exclusions": exclusions,
    }


def _fmt(v: Any, digits: int = 1) -> str:
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(f - round(f)) < 1e-6:
        return str(int(round(f)))
    return f"{f:.{digits}f}".rstrip("0").rstrip(".")


def _measurement_en(value: Any, unit: str) -> str:
    number = _fmt(value, 2)
    if number == "1" and unit in {" sections", " displays"}:
        unit = unit.removesuffix("s")
    return number + unit


def _round_opt(v: Any, digits: int = 2) -> float | None:
    if v is None:
        return None
    try:
        return round(float(v), digits)
    except (TypeError, ValueError):
        return None


def _eval_band(
    val: float | int | None,
    stat: dict[str, Any] | None,
    polarity: str = "balanced",
    *,
    metric_key: str = "",
) -> str:
    """Polarity-aware band evaluation (v7.1 — guards missing 0-word Introduction from scoring 'strong')."""
    if val is None or not stat or stat.get("q25") is None or stat.get("q75") is None:
        return "missing"
    v = float(val)
    if metric_key in ("intro_total_words", "intro_share_pct") and v <= 0.0:
        return "missing"
    q25 = float(stat["q25"])
    q75 = float(stat["q75"])
    if polarity in ("lower_is_sharper", "higher_means_bloated", "lower_is_visual"):
        if v < q25:
            return "strong"
        if v > q75:
            return "above_band"
        return "in_band"
    if polarity == "higher_is_engaging":
        if v > q75:
            return "strong"
        if v < q25:
            return "below_band"
        return "in_band"
    if v < q25:
        return "below_band"
    if v > q75:
        return "above_band"
    return "in_band"


def _check_opening_consistency(
    profile: dict[str, Any], xray: dict[str, Any], version: str,
) -> list[dict[str, Any]]:
    """Reconcile only evidence for the version shown in the X-ray."""
    metrics = profile["metrics"]
    offsets = _marker_offsets(profile["intro_sentence_roles"])
    observed = offsets["profile_marker_offset"]
    reported = metrics.get("first_tension_word_offset")
    xray_offset = xray["summary"].get("profile_marker_offset")
    conflict = (
        reported != observed or metrics.get("profile_marker_offset") != observed
        or xray_offset != observed
    )
    if conflict:
        # Keep the prior readings in the diagnostic; an omitted aggregate must
        # never erase an observed sentence. Do not borrow another version's cue.
        if observed is not None:
            metrics.update(offsets)
            xray["summary"].update(offsets)
            metrics["first_tension_intro_pct"] = round(100 * observed / max(1, metrics["intro_total_words"]), 1)
    if conflict or observed is not None:
        return [{
            "code": "INTRO_MARKER_CONFLICT" if conflict else "INTRO_MARKER_PRESENT",
            "status": "EVIDENCE_CONFLICT" if conflict else "MEASURED",
            "version": version, "sentence_marker_offset": observed,
            "profile_marker_offset": metrics.get("profile_marker_offset"),
            "prior_profile_offset": reported, "prior_xray_offset": xray_offset,
            "suppressed_recommendation": "pull_hook_forward",
            "reason": "Marker readings disagree." if conflict else "An opening cue was already recorded.",
        }]
    return []


def audit_against_best_paper_standard(
    nodes: list[StructuralNode],
    paper_type: str = "overall",
    pdf_path: Path | None = None,
    benchmarks_data: dict[str, Any] | None = None,
    revised_nodes: list[StructuralNode] | None = None,
    revised_pdf_path: Path | None = None,
    domain: str = "",
    *,
    tex_metrics: dict[str, Any] | None = None,
    revised_tex_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run complete deterministic Best-Paper Standard audit with full EN + ZH localization."""
    profile = measure_manuscript_full_profile(nodes, pdf_path=pdf_path, tex_metrics=tex_metrics)
    original_text_for_revised_pdf = revised_nodes is None and revised_pdf_path is not None
    if original_text_for_revised_pdf:
        revised_nodes = nodes
        revised_tex_metrics = revised_tex_metrics or profile["tex_metrics"]
    revised_profile = (
        measure_manuscript_full_profile(revised_nodes, pdf_path=revised_pdf_path, tex_metrics=revised_tex_metrics)
        if revised_nodes is not None
        else None
    )
    active_profile = revised_profile if revised_profile is not None else profile
    if original_text_for_revised_pdf:
        active_profile["measurement_scope"]["text_basis"] = "original_nodes_no_revised_text_supplied"
    xray = build_sentence_pull_xray(revised_nodes if revised_nodes is not None else nodes,
                                    tex_metrics=active_profile["tex_metrics"])
    version = "revised" if revised_profile is not None else "original"
    xray["version"] = version
    consistency_diagnostics = _check_opening_consistency(active_profile, xray, version)
    bm = benchmarks_data if benchmarks_data is not None else _load_benchmarks_safe()
    binding = benchmark_binding()
    if benchmarks_data is not None:
        raw = json.dumps(benchmarks_data, sort_keys=True, ensure_ascii=False).encode()
        binding["corpus_version"] = "supplied-sha256:" + hashlib.sha256(raw).hexdigest()

    group_key = map_paper_type_to_group(paper_type, domain=domain)
    groups = (bm or {}).get("groups", {})
    matched_group = groups.get(group_key) or groups.get("overall") or {}
    overall_group = groups.get("overall") or {}
    target_metrics = matched_group.get("metrics") or {}
    target_rates = matched_group.get("rates") or {}
    target_slots = matched_group.get("intro_slots_pct") or {}
    target_curve = matched_group.get("act_tension_curve") or []

    um = profile["metrics"]
    rm = revised_profile["metrics"] if revised_profile else None

    # (key, label_en, label_zh, category, unit_en, unit_zh, polarity)
    metric_specs: list[tuple[str, str, str, str, str, str, str]] = [
        ("main_body_words", "Main-Body Prose", "正文词数", "structure", " words", "词", "balanced"),
        ("section_count_main", "Main-Body Sections", "正文节数", "structure", " sections", "节", "balanced"),
        ("equation_count_main", "Main-Body Displays", "正文陈列式环境", "structure", " displays", "个", "balanced"),
        ("intro_total_words", "Introduction Word Count", "引言总字数", "intro", " words", "词", "higher_means_bloated"),
        ("intro_share_pct", "Introduction Share of Body", "引言占正文比例", "intro", "%", "%", "higher_means_bloated"),
        ("first_tension_word_offset", "First Tension Word Offset", "首个好奇心冲突落点", "curiosity", "w", "词", "lower_is_sharper"),
        ("first_tension_intro_pct", "First Tension Position in Intro", "首个悬念在引言内位置", "curiosity", "%", "%", "lower_is_sharper"),
        ("tension_per_1k_words", "Tension Markers / 1k Words", "全文悬念/转折密度", "curiosity", "/1k w", "次/千词", "higher_is_engaging"),
        ("section_bridge_rate_pct", "Substantive Section Bridge Rate", "跨节承上启下钩子率", "curiosity", "%", "%", "higher_is_engaging"),
        ("equation_pre_motivation_pct", "Equation Pre-Motivation Rate", "公式式前先问后答率", "curiosity", "%", "%", "higher_is_engaging"),
        ("main_body_figures", "Main-Body Figures", "正文配图总数", "visual", " figs", "幅", "balanced"),
        ("fig1_page", "Figure 1 Placement Page", "核心首图（图 1）落点页", "visual", "p", "页", "lower_is_sharper"),
        ("fig1_area_pct", "Figure 1 Area Share", "图 1 占页面面积比例", "visual", "%", "%", "balanced"),
        ("fig1_width_pct", "Figure 1 Width Share", "图 1 占页宽比例", "visual", "%", "%", "balanced"),
        ("words_per_figure", "Body Words per Figure", "平均每幅图对应正文字数", "visual", " w/fig", "词/图", "lower_is_visual"),
        ("caption_words_median", "Median Caption Length", "图注中位词数", "visual", " words", "词", "balanced"),
        ("max_visual_drought_pages", "Max Consecutive Text-Only Pages", "最长连续无图表页数", "visual", " pp", "页", "lower_is_sharper"),
        ("short_punch_sentence_pct", "Short Punchy Sentences (<=12w)", "短句爆发占比（≤12 词）", "rhythm", "%", "%", "balanced"),
        ("long_sentence_pct", "Very Long Sentences (>=35w)", "超长句占比（≥35 词）", "rhythm", "%", "%", "lower_is_sharper"),
        ("sentence_length_cv", "Sentence-Length Burstiness (CV)", "长短句交替节奏变异度 (CV)", "rhythm", "", "", "balanced"),
    ]

    comparisons: list[dict[str, Any]] = []
    for key, label_en, label_zh, cat, unit_en, unit_zh, polarity in metric_specs:
        stat = target_metrics.get(key) or (overall_group.get("metrics") or {}).get(key)
        original = um.get(key)
        uval = active_profile["metrics"].get(key)
        status = _eval_band(uval, stat, polarity=polarity, metric_key=key)
        basis = (stat or {}).get("source", "supplied" if benchmarks_data is not None else "unavailable")
        noncomparable = (basis == "legacy_archive" and key in {
            "main_body_words", "intro_share_pct", "words_per_figure", "first_tension_word_offset",
            "first_tension_intro_pct",
        }) or (basis == "descriptive_style_stats" and key in {
            "equation_count_main", "equation_pre_motivation_pct", "tension_per_1k_words",
        })
        med = _round_opt(stat.get("median"), 2) if stat else None
        q25 = _round_opt(stat.get("q25"), 2) if stat else None
        q75 = _round_opt(stat.get("q75"), 2) if stat else None
        diag_zh = ""
        diag_en = ""
        action_zh = ""
        action_en = ""

        if status == "strong" and uval is not None and med is not None:
            diag_en = f"Measured {_measurement_en(uval, unit_en)}, sharper than track IQR (median {_measurement_en(med, unit_en)}); no adjustment needed."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，优于同类型佳作核心区间（中位数 {_fmt(med, 2)}{unit_zh}），无需刻意回调。"
        elif status == "in_band" and uval is not None and med is not None:
            diag_en = f"Measured {_measurement_en(uval, unit_en)}, within track IQR [{_fmt(q25, 2)}, {_fmt(q75, 2)}]{unit_en} (median {_measurement_en(med, unit_en)})."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，落在同类型顶会佳作核心区间 [{_fmt(q25, 2)}, {_fmt(q75, 2)}]{unit_zh}（中位数 {_fmt(med, 2)}{unit_zh}）。"
        elif status == "above_band" and uval is not None and med is not None:
            diag_en = f"Measured {_measurement_en(uval, unit_en)}, above track Q75 {_measurement_en(q75, unit_en)} (median {_measurement_en(med, unit_en)})."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，高于同类型佳作上四分位 {_fmt(q75, 2)}{unit_zh}（中位数 {_fmt(med, 2)}{unit_zh}）。"
            if key in ("intro_total_words", "intro_share_pct"):
                action_en = f"Trim redundant setup and inline related work toward {_fmt(q25, 1)}-{_fmt(q75, 1)}{unit_en} so the main idea arrives earlier."
                action_zh = f"建议精简引言冗余与内嵌相关工作，向 {_fmt(q25, 1)}–{_fmt(q75, 1)}{unit_zh} 区间收敛，避免正文核心推迟。"
            elif key in ("first_tension_word_offset", "first_tension_intro_pct", "caption_words_median"):
                pass  # Position and length are descriptive observations.
            elif key == "fig1_page":
                action_en = f"Figure 1 lands late (track median p.{_fmt(med, 1)}); consider pulling a teaser schematic or paradox plot onto pp. 1-2."
                action_zh = f"图 1 落点偏晚；同类型佳作中位数在第 {_fmt(med, 1)} 页，建议将核心直觉图/反例图前置到第 1–2 页。"
            elif key == "words_per_figure":
                action_en = "High text-to-figure ratio; consider adding a compact schematic or comparison table at dense mechanism sections."
                action_zh = "图文比偏高（文字偏密）；建议在关键机制或长证明处增补直觉示意图或结构对照表。"
            elif key == "max_visual_drought_pages":
                action_en = f"{_fmt(uval, 0)} consecutive pages without visuals; insert a summary table, roadmap, or intuition figure."
                action_zh = f"连续 {_fmt(uval, 0)} 页没有图表，可核查是否需要实例图或总结表。"
            elif key == "long_sentence_pct":
                action_en = "Many >=35-word sentences; split key turning points into crisp short sentences while keeping scope intact."
                action_zh = "超长句偏多；建议在转折与结论处拆分出 ≤12 词短句，恢复长短交替呼吸感。"
            else:
                action_en = "Check whether the higher value serves real scientific needs; trim only if it creates reading friction."
                action_zh = "核查偏高是否源于论文真实科学需求；若无必要，可向核心区间微调。"
        elif status == "below_band" and uval is not None and med is not None:
            diag_en = f"Measured {_measurement_en(uval, unit_en)}, below track Q25 {_measurement_en(q25, unit_en)} (median {_measurement_en(med, unit_en)})."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，低于同类型佳作下四分位 {_fmt(q25, 2)}{unit_zh}（中位数 {_fmt(med, 2)}{unit_zh}）。"
            if key in ("tension_per_1k_words", "section_bridge_rate_pct", "equation_pre_motivation_pct", "caption_words_median"):
                pass  # No inference about a reader or a need for additional text.
            elif key in ("main_body_figures", "fig1_area_pct", "fig1_width_pct"):
                action_en = f"Visual anchors are sparse/compact vs track IQR [{_fmt(q25, 1)}, {_fmt(q75, 1)}]{unit_en}; check if key mechanisms benefit from clearer visuals."
                action_zh = f"视觉锚点偏少或篇幅偏小（对标区间 [{_fmt(q25, 1)}, {_fmt(q75, 1)}]{unit_zh}）；建议扩充关键机制图的信息密度与版面权重。"
            elif key in ("short_punch_sentence_pct", "sentence_length_cv"):
                action_en = "Sentence rhythm is uniform; land key turns with concise short sentences."
                action_zh = "句长过于均匀平直；建议在核心反差与“恍然大悟”时刻插入短促有力的主句。"
            else:
                action_en = "Keep if appropriate for a concise theory style; otherwise verify no needed intuition is missing."
                action_zh = "若符合本方向精炼传统可保留；否则评估是否遗漏必要铺垫或视觉直觉。"
        else:
            diag_en = "Metric not detected in this draft or reference stratum (e.g., no attached PDF or numbered figures)."
            diag_zh = "当前文稿或参考样本中该指标未检出（例如未附 PDF 或正文无编号配图）。"

        if noncomparable:
            diag_en = "The reference uses a different denominator, classifier or display unit. Descriptive context only."
            diag_zh = "参照数据的分母、分类器或公式计量单位不同，仅作描述性参考。"
            action_en = action_zh = ""
        if key == "fig1_page" and (uval is None or uval <= 2):
            action_en = action_zh = ""
        rval = rm.get(key) if rm else None
        rstatus = _eval_band(rval, stat, polarity=polarity, metric_key=key) if rm else None
        comparisons.append({
            "key": key,
            "label_en": label_en,
            "label_zh": label_zh,
            "category": cat,
            "unit": unit_zh,
            "unit_en": unit_en,
            "unit_zh": unit_zh,
            "polarity": polarity,
            "user_value": _round_opt(original, 2) if isinstance(original, float) else original,
            "diagnosis_version": version,
            "target_n": (stat or {}).get("n"), "target_total_n": (stat or {}).get("total_n"),
            "target_applicable_n": (stat or {}).get("applicable_n"),
            "target_source": basis, "target_cohort": (stat or {}).get("cohort"),
            "target_metric": (stat or {}).get("metric", key),
            "comparison_status": "NONCOMPARABLE" if noncomparable else ("MISSING" if status == "missing" else "DESCRIPTIVE"),
            "revised_value": _round_opt(rval, 2) if isinstance(rval, float) else rval,
            "revised_status": "missing" if noncomparable and rm else rstatus,
            "target_q10": _round_opt(stat.get("q10"), 2) if stat else None,
            "target_q25": q25,
            "target_median": med,
            "target_q75": q75,
            "target_q90": _round_opt(stat.get("q90"), 2) if stat else None,
            "original_status": "missing" if noncomparable else _eval_band(original, stat, polarity=polarity, metric_key=key),
            "status": "missing" if noncomparable else status,
            "diagnosis_en": diag_en,
            "diagnosis_zh": diag_zh,
            "action_en": action_en,
            "action_zh": action_zh,
        })

    intro_slot_comparison = []
    intro_wc = max(0, int(um.get("intro_total_words") or 0))
    target_intro_med = (target_metrics.get("intro_total_words") or {}).get("median") or intro_wc
    for slot_key, slot_label_zh in SLOT_LABELS_ZH.items():
        u_pct = profile["intro_slots_pct"].get(slot_key, 0.0)
        u_w = profile["intro_slots_words"].get(slot_key, 0)
        r_pct = revised_profile["intro_slots_pct"].get(slot_key, 0.0) if revised_profile else None
        r_w = revised_profile["intro_slots_words"].get(slot_key, 0) if revised_profile else None
        t_pct = float(target_slots.get(slot_key, 0.0)) if target_slots else 0.0
        target_w = round(float(target_intro_med) * t_pct / 100.0) if target_intro_med else 0
        active_pct = r_pct if r_pct is not None else u_pct
        intro_slot_comparison.append({
            "slot": slot_key,
            "label_en": SLOT_LABELS_EN.get(slot_key, slot_key),
            "label_zh": slot_label_zh,
            "user_pct": u_pct,
            "user_words": u_w,
            "revised_pct": r_pct,
            "revised_words": r_w,
            "target_pct": round(t_pct, 1),
            "target_words_at_median": target_w,
            "original_delta_pct": round(u_pct - t_pct, 1),
            "delta_pct": round(active_pct - t_pct, 1),
        })

    act_comparison = []
    dropoff_acts = []
    rev_acts = revised_profile["act_tension_curve"] if revised_profile else []
    for i, u_act in enumerate(profile["act_tension_curve"]):
        t_act = target_curve[i] if i < len(target_curve) else {}
        t_med = _round_opt(t_act.get("median_tension_per_1k"), 2)
        t_q25 = _round_opt(t_act.get("q25"), 2)
        t_q75 = _round_opt(t_act.get("q75"), 2)
        u_val = round(float(u_act["tension_per_1k"]), 2)
        r_val = round(float(rev_acts[i]["tension_per_1k"]), 2) if i < len(rev_acts) else None
        eval_val = r_val if r_val is not None else u_val
        observed = rev_acts[i] if i < len(rev_acts) else u_act
        below_reference = bool(observed["words"] and t_q25 is not None and eval_val < t_q25)
        act_comparison.append({
            **u_act,
            "tension_per_1k": u_val,
            "revised_tension_per_1k": r_val,
            "target_median_tension_per_1k": t_med,
            "target_q25": t_q25,
            "target_q75": t_q75,
            "below_reference_band": below_reference,
            "is_dropoff_risk": None, "reader_outcome_status": "HUMAN_UNVERIFIED",
        })

    um = active_profile["metrics"]
    intro_wc = int(um.get("intro_total_words") or 0)
    placement = active_profile["figure_placement"]
    layout_blueprint: list[dict[str, Any]] = []
    matched_lbl_en = matched_group.get("label_en") or group_key.replace("_", " ").title()
    matched_lbl_zh = matched_group.get("label_zh", group_key)
    intro_stat = target_metrics.get("intro_total_words") or {}
    if intro_wc > 0 and intro_stat.get("q75") and intro_wc > float(intro_stat["q75"]):
        cut_words = max(100, round(intro_wc - float(intro_stat["median"])))
        rel_pct = active_profile["intro_slots_pct"].get("inline_related_work", 0.0)
        res_pct = active_profile["intro_slots_pct"].get("contributions_results", 0.0)
        q25_i, q75_i, med_i = int(intro_stat["q25"]), int(intro_stat["q75"]), int(intro_stat["median"])
        layout_blueprint.append({
            "kind": "intro_rebudget",
            "priority": "high",
            "title_en": f"Rebalance Introduction word budget ({intro_wc}w -> target IQR {q25_i}-{q75_i}w)",
            "title_zh": f"重构引言字数预算（当前 {intro_wc} 词 → 建议 {q25_i}–{q75_i} 词）",
            "current_en": f"Intro takes {_fmt(um['intro_share_pct'], 1)}% of body ({um['intro_paragraph_count']} paras, avg {_fmt(um['intro_avg_para_words'], 1)}w); inline related work {_fmt(rel_pct, 1)}%, results {_fmt(res_pct, 1)}%.",
            "current_zh": f"引言占正文 {_fmt(um['intro_share_pct'], 1)}%（共 {um['intro_paragraph_count']} 段，均段 {_fmt(um['intro_avg_para_words'], 1)} 词）；内嵌相关工作占比 {_fmt(rel_pct, 1)}%、结果摘要占比 {_fmt(res_pct, 1)}%。",
            "target_en": f"Against {matched_lbl_en} (median {med_i}w), trim ~{cut_words} words by moving inline related work and repeated results into dedicated sections.",
            "target_zh": f"对标 {matched_lbl_zh}（中位 {med_i} 词、占正文 {_fmt((target_metrics.get('intro_share_pct') or {}).get('median'), 1)}%），建议精简约 {cut_words} 词：将重复的结果展开与文献罗列移至独立 Related Work / Results 节。",
            "agent_action_en": f"Tighten Introduction toward {q25_i}-{q75_i} words: check for redundant background without dropping any validity assumptions.",
            "agent_action_zh": f"请按 Best Paper 引言六槽位标准重排引言：将总字数控制在 {q25_i}–{q75_i} 词，移出冗余相关工作与重复结果段，严禁删掉任何假设条件或定量边界。",
        })

    f1_page = um.get("fig1_page")
    f1_area = um.get("fig1_area_pct")
    f1_width = um.get("fig1_width_pct")
    f1_area_stat = target_metrics.get("fig1_area_pct") or {}
    f1_w_stat = target_metrics.get("fig1_width_pct") or {}
    pct_p12 = target_rates.get("pct_fig1_page1_or_2")
    if (active_profile["pdf_status"] == "MEASURED" and not active_profile["pdf_exclusions"]
            and not active_profile["source_float_counts"]["figures"] and um["main_body_figures"] == 0):
        layout_blueprint.append({
            "kind": "add_hero_figure",
            "priority": "high" if group_key != "theory" else "medium",
            "title_en": "Add a visual anchor (pp. 1-2 mechanism schematic or minimal counterexample)",
            "title_zh": "正文缺少视觉锚点：建议在第 1–2 页增补 1 幅核心机制/直觉反例图",
            "current_en": f"Main body has {um['main_body_words']} words, 0 figures, {um['main_body_tables']} tables.",
            "current_zh": f"当前正文共 {um['main_body_words']} 词、0 幅配图（{um['main_body_tables']} 张表）。",
            "target_en": f"Track {matched_lbl_en} median is {_fmt((target_metrics.get('main_body_figures') or {}).get('median'), 1)} figures. Skip decorative figures in pure theory unless a diagram sharpens geometric or counterexample intuition.",
            "target_zh": (
                f"对标 {matched_lbl_zh}：配图中位数 {_fmt((target_metrics.get('main_body_figures') or {}).get('median'), 1)} 幅"
                + (f"，{_fmt(pct_p12, 1)}% 将图 1 放在前 2 页" if pct_p12 is not None else "")
                + "。纯理论论文不必强凑装饰图，但若存在几何直觉、关键反例或构造路径，一幅清晰示意图能大幅提升跨领域记忆点。"
            ),
            "agent_action_en": "Evaluate adding a crisp minimal counterexample or mechanism diff diagram on pp. 1-2 with a self-contained caption (never fabricate data).",
            "agent_action_zh": "评估是否能在引言或第 2 页增补一幅直觉对比图/最小反例构造图，并核查图与图注能否支撑预期判断，直观对比“直觉预期 vs 真实机制”，禁止编造未测量数据。",
        })
    elif placement["status"] == "MEASURED" and f1_page >= 3:
        layout_blueprint.append({
            "kind": "reposition_resize_fig1",
            "priority": "high",
            "title_en": f"Optimize Figure 1 placement & scale (p.{f1_page or '—'} · area {_fmt(f1_area, 1)}% · width {_fmt(f1_width, 1)}%)",
            "title_zh": f"优化核心图 1 的落点与版面尺度（当前第 {f1_page or '—'} 页 · 面积 {_fmt(f1_area, 1)}% · 宽 {_fmt(f1_width, 1)}%）",
            "current_en": f"Figure 1 sits on p.{f1_page or '—'} ({_fmt(f1_area, 1)}% page area, {_fmt(f1_width, 1)}% width; median caption {_fmt(um.get('caption_words_median'), 0)} words).",
            "current_zh": f"图 1 出现在第 {f1_page or '—'} 页，视觉面积占页面 {_fmt(f1_area, 1)}%、占页宽 {_fmt(f1_width, 1)}%，图注中位 {_fmt(um.get('caption_words_median'), 0)} 词。",
            "target_en": f"In {matched_lbl_en}, {_fmt(pct_p12, 1)}% place Fig 1 on pp. 1-2 (area IQR [{_fmt(f1_area_stat.get('q25'), 1)}%, {_fmt(f1_area_stat.get('q75'), 1)}%]). Pull Fig 1 closer to the opening puzzle with a self-contained caption.",
            "target_zh": (
                f"同类型 Best Paper 中 {_fmt(pct_p12, 1)}% 将图 1 置于前 2 页，图 1 面积核心区间 [{_fmt(f1_area_stat.get('q25'), 1)}%, {_fmt(f1_area_stat.get('q75'), 1)}%]、"
                f"宽度中位数 {_fmt(f1_w_stat.get('median'), 1)}%。建议将图 1 提前至首次提出核心直觉/反例处，适度扩大关键对比元素并配自包含图注。"
            ),
            "agent_action_en": "Move Figure 1 closer to the opening intuition, verify clear legibility, and ensure its caption specifies visual encodings and conditional takeaways.",
            "agent_action_zh": "将图 1（核心反例或机制图）前移至首次核心动机处，调整 LaTeX/TikZ 尺度使其视觉层次清晰，并在图注中明确写清视觉元素与可见对比结论。",
        })

    elif (placement["status"] == "MEASURED" and f1_area is not None
          and f1_area_stat.get("q25") and f1_area < float(f1_area_stat["q25"])):
        layout_blueprint.append({
            "kind": "review_fig1_scale", "priority": "medium",
            "title_en": "Check Figure 1 legibility", "title_zh": "核对图 1 的可读性",
            "current_en": f"Figure 1 is on p.{f1_page} and occupies {_fmt(f1_area, 1)}% of the page.",
            "current_zh": f"图 1 位于第 {f1_page} 页，面积占该页 {_fmt(f1_area, 1)}%。",
            "target_en": "Inspect the labels at print size.", "target_zh": "以实际印刷尺寸核查标签。",
            "agent_action_en": "Check contrast and label size before changing scale.",
            "agent_action_zh": "调整尺寸前先核对对比度和标签字号。",
        })

    if active_profile["visual_drought_spans"] and not active_profile["pdf_exclusions"]:
        span_en = ", ".join(f"pp. {a}-{b}" for a, b in active_profile["visual_drought_spans"][:3])
        span_zh = "、".join(f"第 {a}–{b} 页" for a, b in active_profile["visual_drought_spans"][:3])
        layout_blueprint.append({
            "kind": "break_visual_drought",
            "priority": "medium",
            "title_en": f"Break text-only visual drought ({span_en}, max {um['max_visual_drought_pages']} consecutive pages)",
            "title_zh": f"打破长段无图表视觉荒漠（{span_zh}，最长连续 {um['max_visual_drought_pages']} 页无图表）",
            "current_en": f"{um['max_visual_drought_pages']} consecutive text/formula pages without any figure or table (track median {_fmt((target_metrics.get('max_visual_drought_pages') or {}).get('median'), 1)} pp).",
            "current_zh": f"正文出现连续 {um['max_visual_drought_pages']} 页无配图/表格的纯文字与公式墙（同类型佳作中位最长 {_fmt((target_metrics.get('max_visual_drought_pages') or {}).get('median'), 1)} 页）。",
            "target_en": "Add a compact notation/proof-roadmap table or step-by-step diagram to anchor working memory across long derivations.",
            "target_zh": "建议在长证明或方法推导中段插入 1 张“关键符号/引理路线图表格”或“分步构造示意小图”，给读者提供视觉停靠点与全局地图。",
            "agent_action_en": f"Insert a compact roadmap or comparison table in {span_en} summarizing key symbols, assumptions, or mechanisms.",
            "agent_action_zh": f"在 {span_zh} 的纯推导区增补一张紧凑的“证明路线/符号对照/机制对比”表格或结构示意图，帮助读者俯瞰推理主干。",
        })

    # Question placement alone cannot establish that a passage needs a rewrite.
    # Any disagreement is exposed in consistency_diagnostics, never sent as an edit.
    eq_stat = target_metrics.get("equation_pre_motivation_pct") or {}
    eq_floor = float(eq_stat.get("q25")) if eq_stat.get("q25") is not None else 0.0
    if (
        eq_stat.get("source") != "descriptive_style_stats"
        and um.get("equation_count_main", 0) >= 4
        and eq_floor > 0.0
        and um.get("equation_pre_motivation_pct") is not None
        and um["equation_pre_motivation_pct"] < eq_floor
    ):
        layout_blueprint.append({
            "kind": "equation_leadin_upgrade",
            "priority": "medium",
            "title_en": f"Add pre-equation motivation on key formulas (currently {um['equation_pre_motivation_pct']}% vs track Q25 {_fmt(eq_floor, 1)}%)",
            "title_zh": f"强化关键公式的式前动机引导（当前 {um['equation_pre_motivation_pct']}%，低于同类下四分位 {_fmt(eq_floor, 1)}%）",
            "current_en": f"Only {um['equation_pre_motivation_pct']}% of {um['equation_count_main']} equations state their target quantity beforehand.",
            "current_zh": f"正文 {um['equation_count_main']} 条关键公式中，仅 {um['equation_pre_motivation_pct']}% 在式前交代了它要控制的量或比较目标。",
            "target_en": "Motivate core definitions and main theorems in 1 crisp sentence before display and unpack the limiting reduction right after; skip routine algebra.",
            "target_zh": "仅对核心定义/主公式补 1 句式前动机与式后特例检验，routine 一步代数变形无需强行展开。",
            "agent_action_en": "Add concise pre-motivation and post-limit checks around core theorem/mechanism equations while preserving every symbol verbatim.",
            "agent_action_zh": "检查核心定义与主定理公式：在真正需要直觉的关键式前交代它要控制的量，在式后点明主导项或基线退化特例，保持数学符号与条件 100% 不变。",
        })

    for item in layout_blueprint:
        item["version"] = version
        if item["kind"] in {"add_hero_figure", "reposition_resize_fig1", "review_fig1_scale", "break_visual_drought"}:
            item["pdf_sha256"] = active_profile["pdf_sha256"]
            item["figure_placement"] = placement

    structural_laws_group = ((bm or {}).get("structural_laws") or {}).get(group_key) or {}
    craft_laws_group = ((bm or {}).get("craft_laws") or {}).get(group_key) or {}
    all_groups_structural: list[dict[str, Any]] = []
    if bm and isinstance(bm.get("groups"), dict) and isinstance(bm.get("structural_laws"), dict):
        for g_id in ("overall", "nature_science_ai4s", "theory", "architecture_mechanism", "generative_vision", "llm_rl_empirical"):
            g_obj = bm["groups"].get(g_id)
            s_obj = bm["structural_laws"].get(g_id)
            c_obj = (bm.get("craft_laws") or {}).get(g_id) or {}
            if not g_obj or not s_obj:
                continue
            gm = g_obj.get("metrics") or {}
            sb = s_obj.get("section_budget_pct") or {}
            rw = s_obj.get("related_work_placement") or {}
            all_groups_structural.append({
                "group_id": g_id,
                "label_en": g_obj.get("label_en") or g_id.replace("_", " ").title(),
                "label_zh": g_obj.get("label_zh", g_id),
                "n": g_obj.get("n", 0),
                "main_pages_med": (gm.get("main_body_pages") or {}).get("median"),
                "sections_med": (gm.get("section_count_main") or {}).get("median"),
                "intro_pct": (sb.get("intro_share_pct") or {}).get("median"),
                "related_pct": (sb.get("related_work_share_pct") or {}).get("median"),
                "method_pct": (sb.get("method_theory_share_pct") or {}).get("median"),
                "exp_pct": (sb.get("experiments_results_share_pct") or {}).get("median"),
                "disc_pct": (sb.get("discussion_conclusion_share_pct") or {}).get("median"),
                "rw_early_pct": rw.get("early"),
                "rw_late_pct": rw.get("late"),
                "rw_inline_pct": rw.get("integrated_inline"),
                "explicit_q_med": (gm.get("explicit_questions_main") or {}).get("median"),
                "caption_overlap_med": (gm.get("caption_body_overlap_pct") or {}).get("median"),
                "eq_unpack_med": (gm.get("equation_post_unpacking_pct") or {}).get("median"),
                "limitations_pct": s_obj.get("explicit_limitations_pct"),
                "abstract_words_med": (gm.get("abstract_words") or {}).get("median"),
                "fig1_p12_pct": c_obj.get("intro_has_teaser_fig_pct"),
            })
    craft_codex_12d: list[dict[str, Any]] = []
    scientific_craft_codex: list[dict[str, Any]] = []
    try:
        from paperstudio.corpus.benchmarks import CRAFT_CODEX_12D, SCIENTIFIC_CRAFT_CODEX

        craft_codex_12d = list(CRAFT_CODEX_12D)
        scientific_craft_codex = list(SCIENTIFIC_CRAFT_CODEX)
    except Exception:
        craft_codex_12d = []
        scientific_craft_codex = []

    return {
        "evidence_source": "computed",
        "matched_group": group_key,
        "matched_group_label_zh": matched_lbl_zh,
        "matched_group_label_en": matched_lbl_en,
        "benchmark_sample_n": matched_group.get("n", 0),
        "overall_sample_n": overall_group.get("n", 0),
        "benchmark_available": bool(bm),
        "benchmark_binding": binding,
        "layout_version": version,
        "figure_placement": placement,
        "profile": profile,
        "revised_profile": revised_profile,
        "metric_comparisons": comparisons,
        "intro_slot_comparison": intro_slot_comparison,
        "act_tension_comparison": act_comparison,
        "dropoff_acts": dropoff_acts,
        "layout_visual_blueprint": layout_blueprint,
        "sentence_xray": xray,
        "consistency_diagnostics": consistency_diagnostics,
        "core_laws": (bm or {}).get("core_laws", []),
        "benchmark_rates": target_rates,
        "structural_laws": structural_laws_group,
        "craft_laws": craft_laws_group,
        "all_groups_structural_summary": all_groups_structural,
        "scientific_craft_codex": scientific_craft_codex,
        "craft_codex_12d": craft_codex_12d,
        "control_group": (bm or {}).get("control_group", {}),
        "discriminative_power": (bm or {}).get("discriminative_power", {}),
        "format_strata": (bm or {}).get("format_strata", {}),
        "layout_column_strata": (bm or {}).get("layout_column_strata", {}),
    }
