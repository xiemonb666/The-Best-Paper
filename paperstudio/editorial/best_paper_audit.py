"""Deterministic Best-Paper Benchmark Audit, Visual Layout Profiler & Sentence Pull-Through X-Ray (v7.1).

v7.1 upgrades:
- Zero EN-mode Chinese leakage: emits complete English (`*_en`) AND Chinese (`*_zh`) labels,
  units, diagnoses, actions, drop-off rescue hints, layout moves, and sentence X-ray fields.
- Re-extracts figure captions from live `n.text` (`_extract_caption_from_tex`) before falling back
  to `n.metadata["caption"]` so revised caption upgrades register cleanly in Before-vs-After profiles.
- Uses standard `statistics.median` for AST captions and wires `pdf_vis["numbered_equations_pdf"]`.
- Uses read-only cached benchmark reference (`get_empirical_benchmarks_readonly`) to avoid per-call 1.36MB `deepcopy`.
- Guards 0-word missing Introduction from scoring `"strong"`, fixes `build_sentence_pull_xray`
  outer loop break & `count_question_sentences`, and removes arbitrary `max(10.0, q25)` floor.
"""

from __future__ import annotations

import math
import re
import statistics
from pathlib import Path
from typing import Any

from paperstudio.editorial.diagnostics import (
    EMPTY_SUPERLATIVE_RE,
    HEDGE_RE,
    MECHANICAL_TRANSITION_RE,
    _first_body_index,
    _heading,
    _introduction,
    _is_preamble_node,
    _is_run_in_heading,
    _sentence_spans,
    count_words,
    split_sentences,
)
from paperstudio.editorial.pdf_metrics import (
    EPISTEMIC_TENSION_RE,
    EQ_PRE_MOTIVATION_RE,
    REF_SECTION_RE,
    SUBSTANTIVE_BRIDGE_RE,
    count_question_sentences,
    detect_min_body_heading_level,
    is_top_level_heading,
    measure_pdf_visuals,
)
from paperstudio.models import StructuralNode

_REF_SECTION_RE = REF_SECTION_RE
_INTRO_RE = re.compile(r"^(?:introduction\b|intro\b|引言|绪论|前言)", re.I)

_TENSION_RE = EPISTEMIC_TENSION_RE
_CORE_IDEA_RE = re.compile(
    r"\b(?:we (?:propose|present|introduce|use|develop|design|consider|construct|study|derive|formulate|explore|investigate)|"
    r"key (?:idea|insight)|our (?:approach|method|model|framework|algorithm)|this (?:paper|work)|instead of|in this (?:paper|work)|we call)\b"
    r"|本文提出|我们提出|核心思路|关键洞察|直觉上",
    re.I,
)
_CONTRIB_RE = re.compile(
    r"\b(?:contributions?|outperform\w*|achiev\w*|our results|we (?:also )?(?:show|prove|find|establish|demonstrate|evaluate|obtain|report)|"
    r"state.of.the.art|experiments? (?:show|demonstrate)|improv(?:es|ements?))\b"
    r"|主要贡献|核心结果|主定理|实验表明",
    re.I,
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
    r"\\[a-zA-Z]*cite\w*\*?(?:\[[^\]]*\])*\{[^{}]+\}|\[\d+|(?:19|20)\d\d[a-z]?\b|\bet al\.|"
    r"\b(?:prior|previous|recent|existing|earlier) (?:work|studies|methods|approaches)",
    re.I,
)
_CAPTION_TAKEAWAY_RE = re.compile(
    r"\b(?:shows?|illustrates?|demonstrates?|reveals?|compares?|key|notice|observe|why|suffices|fails?)\b",
    re.I,
)
_VAGUE_QUANT_GUARD_RE = re.compile(r"\d|%|O\(|\\Omega|\\Theta")
_CAPTION_CMD_RE = re.compile(r"\\caption(?:\[[^\]]*\])?\s*\{")
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")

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


def _extract_caption_from_tex(node: StructuralNode) -> str:
    """Always read live caption from `node.text` first so revised figure captions aren't hidden by stale metadata."""
    cleaned = _TEX_COMMENT_RE.sub("", node.text)
    m = _CAPTION_CMD_RE.search(cleaned)
    if m:
        idx = m.end()
        depth = 1
        out: list[str] = []
        while idx < len(cleaned) and depth > 0:
            ch = cleaned[idx]
            if ch == "\\" and idx + 1 < len(cleaned):
                out.append(cleaned[idx : idx + 2])
                idx += 2
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            out.append(ch)
            idx += 1
        parsed = "".join(out).strip()
        if parsed:
            return parsed
    return (node.metadata.get("caption") or "").strip()


def _load_benchmarks_safe() -> dict[str, Any] | None:
    """Load pre-distilled empirical Best-Paper benchmarks (read-only cached, zero deepcopy)."""
    try:
        from paperstudio.corpus.benchmarks import get_empirical_benchmarks_readonly

        return get_empirical_benchmarks_readonly()
    except Exception:
        pass
    p = Path(__file__).resolve().parent.parent / "corpus" / "data" / "best_paper_empirical_laws.json"
    if p.is_file():
        import json

        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


def map_paper_type_to_group(paper_type: str, domain: str = "", *, thm_ratio: float | None = None) -> str:
    from paperstudio.corpus.benchmarks import map_paper_type_to_group as _bm_map

    return _bm_map(paper_type, domain, thm_ratio=thm_ratio)


def _main_body_nodes(nodes: list[StructuralNode]) -> list[StructuralNode]:
    """Extract main-body nodes before References / Appendix."""
    first = _first_body_index(nodes)
    out: list[StructuralNode] = []
    for i, n in enumerate(nodes):
        if _is_preamble_node(n, i, first):
            continue
        if n.type in ("comment", "code"):
            continue
        if n.type in ("section", "heading") and not _is_run_in_heading(n) and _REF_SECTION_RE.match(_heading(n)):
            break
        out.append(n)
    return out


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


def _classify_intro_sentence_slot(sent: str) -> str:
    """Classify one Introduction sentence into 1 of 6 mutually exclusive functional slots."""
    if _ROADMAP_RE.search(sent):
        return "roadmap_org"
    if _TENSION_RE.search(sent):
        return "curiosity_tension"
    if _CONTRIB_RE.search(sent):
        return "contributions_results"
    if _CORE_IDEA_RE.search(sent):
        return "core_idea_mechanism"
    if _INLINE_RELATED_RE.search(sent):
        return "inline_related_work"
    return "context_setup"


def _measure_pdf_visuals(pdf_path: Path | None) -> dict[str, Any]:
    """Delegate to the single canonical PDF measurement engine."""
    return measure_pdf_visuals(pdf_path)


def measure_manuscript_full_profile(
    nodes: list[StructuralNode],
    pdf_path: Path | None = None,
) -> dict[str, Any]:
    """Measure the manuscript's full structural, Intro-slot, visual-layout, curiosity, and sentence-rhythm profile."""
    body = _main_body_nodes(nodes)
    prose_nodes = [n for n in body if n.type in _PROSE_TYPES]
    main_body_words = sum(count_words(n.text) for n in prose_nodes)

    intro_heading, intro_nodes = _introduction(body)
    intro_words = sum(count_words(n.text) for n in intro_nodes)
    intro_para_count = sum(1 for n in intro_nodes if n.type == "paragraph")
    intro_avg_para = round(intro_words / max(1, intro_para_count), 1) if intro_para_count else 0.0
    intro_share_pct = round(100.0 * intro_words / max(1, main_body_words), 2)

    slot_words: dict[str, int] = {k: 0 for k in SLOT_LABELS_ZH}
    first_tension_word_offset: int | None = None
    first_visual_ref_word_offset: int | None = None
    running_intro_words = 0

    for n in intro_nodes:
        for _, _, sent in _sentence_spans(n.text):
            sw = count_words(sent)
            if sw <= 0:
                continue
            if first_tension_word_offset is None and _TENSION_RE.search(sent):
                first_tension_word_offset = running_intro_words
            if first_visual_ref_word_offset is None and _VISUAL_REF_RE.search(sent):
                first_visual_ref_word_offset = running_intro_words
            slot = _classify_intro_sentence_slot(sent)
            slot_words[slot] += sw
            running_intro_words += sw

    slot_total = max(1, sum(slot_words.values()))
    intro_slots_pct = {
        k: round(100.0 * v / slot_total, 1) if intro_words > 0 else 0.0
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
    ast_caps = [_extract_caption_from_tex(n) for n in ast_figs]
    ast_cap_wcs = [count_words(c) for c in ast_caps if c]
    ast_cap_median = float(statistics.median(ast_cap_wcs)) if ast_cap_wcs else None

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
    current_sec = "Abstract / Opening"

    for n in body:
        if n.type in ("section", "heading"):
            if not _is_run_in_heading(n):
                current_sec = _heading(n) or current_sec
            continue
        if n.type not in _PROSE_TYPES:
            continue
        for _, _, sent in _sentence_spans(n.text):
            sw = count_words(sent)
            if sw <= 0:
                continue
            sentence_lens.append(sw)
            act_idx = min(4, int(5 * word_cursor / max(1, main_body_words)))
            act_words[act_idx] += sw
            if current_sec not in act_sections[act_idx]:
                act_sections[act_idx].append(current_sec)
            t_hits = len(_TENSION_RE.findall(sent))
            q_hits = count_question_sentences(sent)
            tension_total += t_hits
            explicit_questions += q_hits
            act_tensions[act_idx] += t_hits
            act_questions[act_idx] += q_hits
            word_cursor += sw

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
            "sections": act_sections[i][:3],
        })

    pdf_vis = _measure_pdf_visuals(pdf_path)
    if pdf_vis.get("pdf_measured"):
        main_pages = int(pdf_vis["main_body_pages"])
        fig_count = max(len(ast_figs), int(pdf_vis["main_body_figures_pdf"]))
        tab_count = max(len(ast_tabs), int(pdf_vis["main_body_tables_pdf"]))
        eq_count = max(len(ast_eqs), int(pdf_vis.get("numbered_equations_pdf") or 0))
        fig1_page = pdf_vis["fig1_page"]
        fig1_area_pct = pdf_vis["fig1_area_pct"]
        fig1_width_pct = pdf_vis["fig1_width_pct"]
        avg_fig_area_pct = pdf_vis["avg_fig_area_pct"]
        cap_median = pdf_vis["caption_words_median_pdf"] if pdf_vis["caption_words_median_pdf"] is not None else ast_cap_median
        max_drought = pdf_vis["max_visual_drought_pages"]
        drought_spans = pdf_vis["visual_drought_spans"]
        per_fig_details = pdf_vis["per_figure_details"]
        page_source = "pdf"
    else:
        main_pages = max(1, round(main_body_words / 540))
        fig_count = len(ast_figs)
        tab_count = len(ast_tabs)
        eq_count = len(ast_eqs)
        fig1_page = None
        fig1_area_pct = None
        fig1_width_pct = None
        avg_fig_area_pct = None
        cap_median = ast_cap_median
        max_drought = None
        drought_spans = []
        per_fig_details = [
            {
                "figure_num": idx + 1,
                "page": None,
                "area_pct": None,
                "width_pct": None,
                "caption_words": count_words(cap),
                "caption_preview": cap[:140],
            }
            for idx, cap in enumerate(ast_caps)
        ]
        page_source = "ast_estimated"

    fig1_in_intro = bool(
        first_visual_ref_word_offset is not None
        or (fig1_page is not None and fig1_page <= 2)
    )
    words_per_figure = round(main_body_words / fig_count, 1) if fig_count > 0 else None
    pages_per_figure = round(main_pages / fig_count, 2) if fig_count > 0 else None

    return {
        "evidence_source": "computed",
        "measurement_source": page_source,
        "metrics": {
            "main_body_words": main_body_words,
            "main_body_pages": main_pages,
            "intro_total_words": intro_words,
            "intro_share_pct": intro_share_pct,
            "intro_paragraph_count": intro_para_count,
            "intro_avg_para_words": intro_avg_para,
            "first_tension_word_offset": first_tension_word_offset,
            "first_tension_intro_pct": first_tension_intro_pct,
            "first_visual_ref_word_offset": first_visual_ref_word_offset,
            "main_body_figures": fig_count,
            "main_body_tables": tab_count,
            "words_per_figure": words_per_figure,
            "pages_per_figure": pages_per_figure,
            "fig1_page": fig1_page,
            "fig1_in_intro": fig1_in_intro,
            "fig1_area_pct": fig1_area_pct,
            "fig1_width_pct": fig1_width_pct,
            "avg_fig_area_pct": avg_fig_area_pct,
            "caption_words_median": cap_median,
            "max_visual_drought_pages": max_drought,
            "tension_per_1k_words": tension_per_1k,
            "explicit_questions_main": explicit_questions,
            "section_bridge_rate_pct": section_bridge_rate_pct,
            "equation_count_main": eq_count,
            "equation_pre_motivation_pct": eq_pre_mot_pct,
            "short_punch_sentence_pct": short_punch_pct,
            "long_sentence_pct": long_sent_pct,
            "sentence_length_cv": sent_cv,
        },
        "intro_slots_pct": intro_slots_pct,
        "intro_slots_words": slot_words,
        "intro_found": intro_heading is not None,
        "act_tension_curve": act_curve,
        "visual_drought_spans": drought_spans,
        "per_figure_details": per_fig_details,
    }


def build_sentence_pull_xray(nodes: list[StructuralNode], max_sentences: int = 240) -> dict[str, Any]:
    """Audit every sentence in Abstract, Introduction, section openings, figure captions, and high-friction spans."""
    body = _main_body_nodes(nodes)
    _, intro_nodes = _introduction(body)
    intro_ids = {n.id for n in intro_nodes}

    bridge_node_ids = {n.id for n in _section_openers(body)}

    entries: list[dict[str, Any]] = []
    cur_section = "Abstract"
    sent_counter = 0

    for idx, n in enumerate(body):
        if len(entries) >= max_sentences:
            break
        if n.type in ("section", "heading"):
            if not _is_run_in_heading(n):
                cur_section = _heading(n) or cur_section
            continue

        if n.type == "figure":
            cap = _extract_caption_from_tex(n)
            if cap:
                wc = count_words(cap)
                has_takeaway = bool(_TENSION_RE.search(cap) or _CAPTION_TAKEAWAY_RE.search(cap))
                pull = 1 if (wc >= 22 and has_takeaway) else (-1 if wc < 14 else 0)
                sent_counter += 1
                entries.append({
                    "id": f"S{sent_counter:03d}",
                    "node_id": n.id,
                    "section_title": cur_section,
                    "section_bucket": "figure_caption",
                    "char_start": 0,
                    "char_end": len(cap),
                    "text": cap,
                    "word_count": wc,
                    "role": "visual_anchor",
                    "role_label_en": "Self-Contained Caption Anchor",
                    "role_label_zh": "图注自包含锚点",
                    "pull_score": pull,
                    "reader_effect_en": (
                        "Self-contained caption names the visual takeaway cleanly."
                        if pull > 0
                        else ("Caption is skeletal (<14 words); skimming readers cannot tell what it proves." if pull < 0 else "Describes the graphic but could sharpen the visible conditional takeaway.")
                    ),
                    "reader_effect_zh": (
                        "图注完整且点出观察结论，读者只看图和图注即可抓住核心机制。"
                        if pull > 0
                        else ("图注偏短（<14 词），读者脱离正文无法理解该图证明了什么。" if pull < 0 else "图注说明了画面内容，但可进一步点出读者最应注意的对比或反直觉点。")
                    ),
                    "rewrite_direction_en": (
                        ""
                        if pull > 0
                        else "Specify visual encodings, fixed comparison conditions, and the visible conditional takeaway (35-75 words, matching sibling figures)."
                    ),
                    "rewrite_direction_zh": (
                        ""
                        if pull > 0
                        else "按“视觉元素含义 → 读者第一眼应看哪组对比 → 这一对比揭示什么机制”补充至 35–75 词自包含图注。"
                    ),
                    "evidence_source": "computed",
                })
            continue

        if n.type not in ("abstract", "paragraph", "theorem", "lemma", "proposition", "definition"):
            continue

        is_abs = n.type == "abstract"
        is_intro = n.id in intro_ids
        is_bridge = n.id in bridge_node_ids and not is_intro
        bucket = "abstract" if is_abs else ("introduction" if is_intro else ("body_bridge" if is_bridge else "body_friction"))

        spans = _sentence_spans(n.text)
        # Skip intervening non-prose control/comment nodes when checking whether an equation follows
        next_is_eq = False
        for j in range(idx + 1, min(len(body), idx + 4)):
            if body[j].type == "equation":
                next_is_eq = True
                break
            if body[j].type in _PROSE_TYPES or body[j].type in ("section", "heading"):
                break

        for si, (cs, ce, sent) in enumerate(spans):
            if len(entries) >= max_sentences:
                break
            wc = count_words(sent)
            if wc <= 0:
                continue

            has_tension = bool(_TENSION_RE.search(sent))
            has_q = count_question_sentences(sent) > 0
            has_hedge = bool(HEDGE_RE.search(sent))
            has_vague = bool(EMPTY_SUPERLATIVE_RE.search(sent)) and not _VAGUE_QUANT_GUARD_RE.search(sent)
            has_mech = bool(MECHANICAL_TRANSITION_RE.search(sent))
            has_visual = bool(_VISUAL_REF_RE.search(sent))
            has_idea = bool(_CORE_IDEA_RE.search(sent))
            has_contrib = bool(_CONTRIB_RE.search(sent))
            has_roadmap = bool(_ROADMAP_RE.search(sent))
            is_formula_lead = next_is_eq and si == len(spans) - 1

            role = "context_setup"
            pull = 0
            effect_en = "Routine setup or background; steady pacing."
            effect_zh = "正常背景/信息交代，推进平稳。"
            action_en = ""
            action_zh = ""

            if has_hedge or has_vague:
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
            elif is_formula_lead:
                role = "formula_lead"
                if _EQ_MOTIVATION_RE.search(sent):
                    pull = 1
                    effect_en = "Motivates the controlled quantity before displaying the equation."
                    effect_zh = "在紧随其后的公式前交代了比较目标或直觉问题，让读者带着问题读公式。"
                else:
                    pull = -1
                    effect_en = "Introduces the equation with generic boilerplate without clarifying what tradeoff it resolves."
                    effect_zh = "仅以惯例语引出下方公式，未说明该公式究竟回答了什么具体问题。"
                    action_en = "Add a brief lead-in stating which two quantities or tradeoff the equation quantifies."
                    action_zh = "补一句式前发问：明确下一条公式要量化哪两个量的权衡或回答哪个关键疑问。"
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
                if is_intro and si == 0 and len(entries) < 4 and not has_tension:
                    effect_en = "Flat background opening; if tension arrives past 250 words, readers lose momentum."
                    effect_zh = "引言开篇平铺背景；若连续超过 2–3 句仍未引出反直觉冲突或具体难题，读者注意力会迅速下降。"
                    action_en = "Trim broad throat-clearing and surface the concrete obstruction within the first 150-250 words."
                    action_zh = "压缩泛泛背景铺垫，尽早在前 150–250 词内抛出真正改变直觉的冲突或悬念。"

            should_include = (
                is_abs
                or is_intro
                or (is_bridge and si < 2)
                or pull == -1
                or (pull == 1 and has_q)
            )
            if not should_include:
                continue

            sent_counter += 1
            entries.append({
                "id": f"S{sent_counter:03d}",
                "node_id": n.id,
                "section_title": cur_section,
                "section_bucket": bucket,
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

    pos = sum(1 for e in entries if e["pull_score"] > 0)
    neu = sum(1 for e in entries if e["pull_score"] == 0)
    neg = sum(1 for e in entries if e["pull_score"] < 0)
    intro_entries = [e for e in entries if e["section_bucket"] == "introduction"]
    intro_drag = sum(1 for e in intro_entries if e["pull_score"] < 0)
    intro_pull = sum(1 for e in intro_entries if e["pull_score"] > 0)

    return {
        "evidence_source": "computed",
        "summary": {
            "total_sentences_audited": len(entries),
            "pull_positive": pos,
            "pull_neutral": neu,
            "pull_drag": neg,
            "pull_ratio_pct": round(100.0 * pos / max(1, len(entries)), 1),
            "drag_ratio_pct": round(100.0 * neg / max(1, len(entries)), 1),
            "intro_sentences_audited": len(intro_entries),
            "intro_pull_count": intro_pull,
            "intro_drag_count": intro_drag,
        },
        "sentences": entries,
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


def audit_against_best_paper_standard(
    nodes: list[StructuralNode],
    paper_type: str = "overall",
    pdf_path: Path | None = None,
    benchmarks_data: dict[str, Any] | None = None,
    revised_nodes: list[StructuralNode] | None = None,
    revised_pdf_path: Path | None = None,
    domain: str = "",
) -> dict[str, Any]:
    """Run complete deterministic Best-Paper Standard audit with full EN + ZH localization."""
    profile = measure_manuscript_full_profile(nodes, pdf_path=pdf_path)
    revised_profile = (
        measure_manuscript_full_profile(revised_nodes, pdf_path=revised_pdf_path)
        if revised_nodes is not None
        else None
    )
    xray = build_sentence_pull_xray(revised_nodes if revised_nodes is not None else nodes)
    bm = benchmarks_data or _load_benchmarks_safe()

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
        ("caption_words_median", "Median Caption Length", "图注中位字数（自包含度）", "visual", " words", "词", "balanced"),
        ("max_visual_drought_pages", "Max Consecutive Text-Only Pages", "最长连续无图表页数", "visual", " pp", "页", "lower_is_sharper"),
        ("short_punch_sentence_pct", "Short Punchy Sentences (<=12w)", "短句爆发占比（≤12 词）", "rhythm", "%", "%", "balanced"),
        ("long_sentence_pct", "Very Long Sentences (>=35w)", "超长句占比（≥35 词）", "rhythm", "%", "%", "lower_is_sharper"),
        ("sentence_length_cv", "Sentence-Length Burstiness (CV)", "长短句交替节奏变异度 (CV)", "rhythm", "", "", "balanced"),
    ]

    comparisons: list[dict[str, Any]] = []
    for key, label_en, label_zh, cat, unit_en, unit_zh, polarity in metric_specs:
        stat = target_metrics.get(key) or (overall_group.get("metrics") or {}).get(key)
        uval = um.get(key)
        status = _eval_band(uval, stat, polarity=polarity, metric_key=key)
        med = _round_opt(stat.get("median"), 2) if stat else None
        q25 = _round_opt(stat.get("q25"), 2) if stat else None
        q75 = _round_opt(stat.get("q75"), 2) if stat else None
        diag_zh = ""
        diag_en = ""
        action_zh = ""
        action_en = ""

        if status == "strong" and uval is not None and med is not None:
            diag_en = f"Measured {_fmt(uval, 2)}{unit_en}, sharper than track IQR (median {_fmt(med, 2)}{unit_en}); no adjustment needed."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，优于同类型佳作核心区间（中位数 {_fmt(med, 2)}{unit_zh}），无需刻意回调。"
        elif status == "in_band" and uval is not None and med is not None:
            diag_en = f"Measured {_fmt(uval, 2)}{unit_en}, within track IQR [{_fmt(q25, 2)}, {_fmt(q75, 2)}]{unit_en} (median {_fmt(med, 2)}{unit_en})."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，落在同类型顶会佳作核心区间 [{_fmt(q25, 2)}, {_fmt(q75, 2)}]{unit_zh}（中位数 {_fmt(med, 2)}{unit_zh}）。"
        elif status == "above_band" and uval is not None and med is not None:
            diag_en = f"Measured {_fmt(uval, 2)}{unit_en}, above track Q75 {_fmt(q75, 2)}{unit_en} (median {_fmt(med, 2)}{unit_en})."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，高于同类型佳作上四分位 {_fmt(q75, 2)}{unit_zh}（中位数 {_fmt(med, 2)}{unit_zh}）。"
            if key in ("intro_total_words", "intro_share_pct"):
                action_en = f"Trim redundant setup and inline related work toward {_fmt(q25, 1)}-{_fmt(q75, 1)}{unit_en} so the main idea arrives earlier."
                action_zh = f"建议精简引言冗余与内嵌相关工作，向 {_fmt(q25, 1)}–{_fmt(q75, 1)}{unit_zh} 区间收敛，避免正文核心推迟。"
            elif key in ("first_tension_word_offset", "first_tension_intro_pct"):
                action_en = f"Surface the core obstruction or anomaly earlier (within {_fmt(q75, 1)}{unit_en})."
                action_zh = f"核心悬念出现偏晚；建议将反直觉冲突或核心难题前移至前 {_fmt(q75, 1)}{unit_zh} 内，让读者开篇即被钩住。"
            elif key == "fig1_page":
                action_en = f"Figure 1 lands late (track median p.{_fmt(med, 1)}); consider pulling a teaser schematic or paradox plot onto pp. 1-2."
                action_zh = f"图 1 落点偏晚；同类型佳作中位数在第 {_fmt(med, 1)} 页，建议将核心直觉图/反例图前置到第 1–2 页。"
            elif key == "words_per_figure":
                action_en = "High text-to-figure ratio; consider adding a compact schematic or comparison table at dense mechanism sections."
                action_zh = "图文比偏高（文字偏密）；建议在关键机制或长证明处增补直觉示意图或结构对照表。"
            elif key == "max_visual_drought_pages":
                action_en = f"{_fmt(uval, 0)} consecutive pages without visuals; insert a summary table, roadmap, or intuition figure."
                action_zh = f"连续 {_fmt(uval, 0)} 页无图表视觉锚点，阅读易疲劳；建议在长文字区间补充概念框图、实例图或总结表。"
            elif key == "long_sentence_pct":
                action_en = "Many >=35-word sentences; split key turning points into crisp short sentences while keeping scope intact."
                action_zh = "超长句偏多；建议在转折与结论处拆分出 ≤12 词短句，恢复长短交替呼吸感。"
            else:
                action_en = "Check whether the higher value serves real scientific needs; trim only if it creates reading friction."
                action_zh = "核查偏高是否源于论文真实科学需求；若无必要，可向核心区间微调。"
        elif status == "below_band" and uval is not None and med is not None:
            diag_en = f"Measured {_fmt(uval, 2)}{unit_en}, below track Q25 {_fmt(q25, 2)}{unit_en} (median {_fmt(med, 2)}{unit_en})."
            diag_zh = f"当前 {_fmt(uval, 2)}{unit_zh}，低于同类型佳作下四分位 {_fmt(q25, 2)}{unit_zh}（中位数 {_fmt(med, 2)}{unit_zh}）。"
            if key in ("tension_per_1k_words", "section_bridge_rate_pct", "equation_pre_motivation_pct"):
                action_en = "Reader pull is low; state the open obstruction at section openings and key formulas before deriving."
                action_zh = "全文好奇心牵引力偏弱；建议在各节开头与关键公式前先抛出具体问题/预期冲突，再揭晓推导或结论。"
            elif key in ("main_body_figures", "fig1_area_pct", "fig1_width_pct"):
                action_en = f"Visual anchors are sparse/compact vs track IQR [{_fmt(q25, 1)}, {_fmt(q75, 1)}]{unit_en}; check if key mechanisms benefit from clearer visuals."
                action_zh = f"视觉锚点偏少或篇幅偏小（对标区间 [{_fmt(q25, 1)}, {_fmt(q75, 1)}]{unit_zh}）；建议扩充关键机制图的信息密度与版面权重。"
            elif key == "caption_words_median":
                action_en = f"Captions are terse (median {_fmt(uval, 1)} vs {_fmt(med, 1)} words); add encodings and conditional takeaways."
                action_zh = f"图注偏简略（中位 {_fmt(uval, 1)} 词 vs 佳作 {_fmt(med, 1)} 词）；建议改为自包含图注，点出读者第一眼应看的关键对比。"
            elif key in ("short_punch_sentence_pct", "sentence_length_cv"):
                action_en = "Sentence rhythm is uniform; land key turns with concise short sentences."
                action_zh = "句长过于均匀平直；建议在核心反差与“恍然大悟”时刻插入短促有力的主句。"
            else:
                action_en = "Keep if appropriate for a concise theory style; otherwise verify no needed intuition is missing."
                action_zh = "若符合本方向精炼传统可保留；否则评估是否遗漏必要铺垫或视觉直觉。"
        else:
            diag_en = "Metric not detected in this draft or reference stratum (e.g., no attached PDF or numbered figures)."
            diag_zh = "当前文稿或参考样本中该指标未检出（例如未附 PDF 或正文无编号配图）。"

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
            "user_value": _round_opt(uval, 2) if isinstance(uval, float) else uval,
            "revised_value": _round_opt(rval, 2) if isinstance(rval, float) else rval,
            "revised_status": rstatus,
            "target_q10": _round_opt(stat.get("q10"), 2) if stat else None,
            "target_q25": q25,
            "target_median": med,
            "target_q75": q75,
            "target_q90": _round_opt(stat.get("q90"), 2) if stat else None,
            "status": status,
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
        if t_q25 is not None:
            is_dropoff = (eval_val < float(t_q25) * 0.85) or (eval_val <= 0.1 and u_act["words"] > 200)
        else:
            is_dropoff = eval_val < 1.2 and u_act["words"] > 200
        if is_dropoff:
            secs_str = " / ".join(u_act["sections"]) or "body prose"
            dropoff_acts.append({
                "act": u_act["act"],
                "label_en": u_act["label_en"],
                "label_zh": u_act["label_zh"],
                "sections": u_act["sections"],
                "user_tension_per_1k": eval_val,
                "target_median": t_med,
                "rescue_hint_en": (
                    f"{u_act['label_en']} ({secs_str}) has low epistemic tension ({_fmt(eval_val, 2)}/1k words"
                    + (f" vs track median {_fmt(t_med, 2)}" if t_med is not None else "")
                    + "). Open the section by naming the remaining obstruction or competing hypothesis before diving into formal details."
                ),
                "rescue_hint_zh": (
                    f"{u_act['label_zh']}（涉及 {' / '.join(u_act['sections']) or '正文段'}）悬念与认知张力偏低（{_fmt(eval_val, 2)} 次/千词"
                    + (f" vs 同类佳作中位 {_fmt(t_med, 2)}" if t_med is not None else "")
                    + "），读者极易在此段产生阅读疲劳。建议在节首植入一个未解疑问或反例检验，再展开正式推导。"
                ),
            })
        act_comparison.append({
            **u_act,
            "tension_per_1k": u_val,
            "revised_tension_per_1k": r_val,
            "target_median_tension_per_1k": t_med,
            "target_q25": t_q25,
            "target_q75": t_q75,
            "is_dropoff_risk": is_dropoff,
        })

    layout_blueprint: list[dict[str, Any]] = []
    matched_lbl_en = matched_group.get("label_en") or group_key.replace("_", " ").title()
    matched_lbl_zh = matched_group.get("label_zh", group_key)
    intro_stat = target_metrics.get("intro_total_words") or {}
    if intro_wc > 0 and intro_stat.get("q75") and intro_wc > float(intro_stat["q75"]):
        cut_words = max(100, round(intro_wc - float(intro_stat["median"])))
        rel_pct = profile["intro_slots_pct"].get("inline_related_work", 0.0)
        res_pct = profile["intro_slots_pct"].get("contributions_results", 0.0)
        q25_i, q75_i, med_i = int(intro_stat["q25"]), int(intro_stat["q75"]), int(intro_stat["median"])
        layout_blueprint.append({
            "kind": "intro_rebudget",
            "priority": "high",
            "title_en": f"Rebalance Introduction word budget ({intro_wc}w -> target IQR {q25_i}-{q75_i}w)",
            "title_zh": f"重构引言字数预算（当前 {intro_wc} 词 → 建议 {q25_i}–{q75_i} 词）",
            "current_en": f"Intro takes {_fmt(um['intro_share_pct'], 1)}% of body ({um['intro_paragraph_count']} paras, avg {_fmt(um['intro_avg_para_words'], 1)}w); inline related work {_fmt(rel_pct, 1)}%, results {_fmt(res_pct, 1)}%.",
            "current_zh": f"引言占正文 {_fmt(um['intro_share_pct'], 1)}%（共 {um['intro_paragraph_count']} 段，均段 {_fmt(um['intro_avg_para_words'], 1)} 词）；内嵌相关工作占比 {_fmt(rel_pct, 1)}%、结果摘要占比 {_fmt(res_pct, 1)}%。",
            "target_en": f"Against {matched_lbl_en} (median {med_i}w), trim ~{cut_words} words by moving inline related work and repeated results into dedicated sections.",
            "target_zh": f"对标 {matched_lbl_zh}（中位 {med_i} 词、占正文 {_fmt((target_metrics.get('intro_share_pct') or {}).get('median'), 1)}%），建议精简约 {cut_words} 词：将重复的结果展开与文献罗列移至独立 Related Work / Results 节，把核心悬念锁定在引言前 25%。",
            "agent_action_en": f"Tighten Introduction toward {q25_i}-{q75_i} words: surface the real obstruction within the first 200 words and move redundant background without dropping any validity assumptions.",
            "agent_action_zh": f"请按 Best Paper 引言六槽位标准重排引言：将总字数控制在 {q25_i}–{q75_i} 词，把最尖锐的反直觉问题前移至前 200 词内，移出冗余相关工作与重复结果段，严禁删掉任何假设条件或定量边界。",
        })

    f1_page = um.get("fig1_page")
    f1_area = um.get("fig1_area_pct")
    f1_width = um.get("fig1_width_pct")
    f1_area_stat = target_metrics.get("fig1_area_pct") or {}
    f1_w_stat = target_metrics.get("fig1_width_pct") or {}
    pct_p12 = target_rates.get("pct_fig1_page1_or_2")
    if um["main_body_figures"] == 0:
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
            "agent_action_zh": "评估是否能在引言或第 2 页增补一幅直觉对比图/最小反例构造图（占页宽 55–80%、配 35–65 词自包含图注），直观对比“直觉预期 vs 真实机制”，禁止编造未测量数据。",
        })
    elif (f1_page is not None and f1_page >= 3) or (f1_area is not None and f1_area_stat.get("q25") and f1_area < float(f1_area_stat["q25"])):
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

    if profile["visual_drought_spans"]:
        span_en = ", ".join(f"pp. {a}-{b}" for a, b in profile["visual_drought_spans"][:3])
        span_zh = "、".join(f"第 {a}–{b} 页" for a, b in profile["visual_drought_spans"][:3])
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

    if um.get("first_tension_word_offset") is None or (
        (target_metrics.get("first_tension_word_offset") or {}).get("q75")
        and um["first_tension_word_offset"] > float(target_metrics["first_tension_word_offset"]["q75"])
    ):
        t_med = (target_metrics.get("first_tension_word_offset") or {}).get("median", 93)
        layout_blueprint.append({
            "kind": "pull_hook_forward",
            "priority": "high",
            "title_en": f"Pull opening epistemic tension forward (word {um.get('first_tension_word_offset') or 'none'} -> track median ~{int(round(float(t_med)))}w)",
            "title_zh": f"核心好奇心钩子前移（当前第 {um.get('first_tension_word_offset') or '未检出'} 词 → 建议前 {int(round(float(t_med)))} 词内）",
            "current_en": f"First tension marker appears at intro word {um.get('first_tension_word_offset') or '—'} ({_fmt(um.get('first_tension_intro_pct'), 1)}% into intro).",
            "current_zh": f"引言中首个明确的反直觉转折/悬念出现在约第 {um.get('first_tension_word_offset') or '—'} 词（引言进度 {_fmt(um.get('first_tension_intro_pct'), 1)}%）。",
            "target_en": f"Matched classics surface the first concrete obstruction around word {int(round(float(t_med)))}. Juxtapose prior expectation against the verified anomaly in paragraphs 1-2.",
            "target_zh": f"同类型 Best Paper 中位数在第 {int(round(float(t_med)))} 词即点燃第一个认知冲突。把“直觉为何以为应该成立 → 现实/定理为何打破它”提前到开篇第一、二段。",
            "agent_action_en": "Tighten the opening 2 paragraphs to place the justified expectation beside the concrete anomaly/bottleneck within the first ~150 words.",
            "agent_action_zh": "重写引言前两段：砍掉泛泛宏观铺垫，在第 1–2 段（前 150 词内）直接并置“合乎直觉的旧预期”与“本文揭示的反常现象/核心难题”，并用一个可检验的问题牵引全文。",
        })

    eq_stat = target_metrics.get("equation_pre_motivation_pct") or {}
    eq_floor = float(eq_stat.get("q25")) if eq_stat.get("q25") is not None else 0.0
    if (
        um.get("equation_count_main", 0) >= 4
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
        "profile": profile,
        "revised_profile": revised_profile,
        "metric_comparisons": comparisons,
        "intro_slot_comparison": intro_slot_comparison,
        "act_tension_comparison": act_comparison,
        "dropoff_acts": dropoff_acts,
        "layout_visual_blueprint": layout_blueprint,
        "sentence_xray": xray,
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
