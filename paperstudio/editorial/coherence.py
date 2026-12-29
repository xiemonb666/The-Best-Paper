"""Whole-Manuscript Contextual Coherence Engine (Charter, Cross-Wave Ledger & Post-Merge Stitcher).

Prevents isolated "patch-by-patch" fragmentation by ensuring EVERY edit — curiosity hooks,
terminology/analogies, anti-defense voice cleanup, anti-repetition, formula lead-ins, and
visual references — stays continuously threaded across the ENTIRE merged manuscript from
Abstract to Conclusion.
"""

from __future__ import annotations

import re
from typing import Any

from paperstudio.editorial.best_paper_audit import (
    _BRIDGE_CUE_RE,
    _TENSION_RE,
    measure_manuscript_full_profile,
)
from paperstudio.editorial.diagnostics import (
    EMPTY_SUPERLATIVE_RE,
    HEDGE_RE,
    _heading,
    count_words,
    split_sentences,
)
from paperstudio.models import Dependency, MergedView, Proposal, StructuralNode

_BACKREF_RE = re.compile(
    r"\b(?:as\s+(?:discussed|noted|mentioned|explained|shown|seen)\s+(?:above|earlier|before|in\s+the\s+introduction|in\s+section\s+1)|"
    r"recall\s+from\s+(?:above|earlier|the\s+introduction)|as\s+we\s+(?:already|previously)\s+(?:saw|noted|mentioned))\b",
    re.I,
)
_STOP = set(
    "a an the of in on and or as for at by to from with is are has have been be was were that this these "
    "those we our it its can may which when each than then also using use not do both into such".split()
)

THREAD_MAP = {
    "curiosity_tension": ("curiosity_arc", "好奇心与悬念主线"),
    "memory_anchor": ("curiosity_arc", "好奇心与悬念主线"),
    "formula_clarity": ("formula_terminology", "公式主次与核心记号统一"),
    "figure_visual": ("visual_narrative", "配图与正文叙事同步"),
    "over_defense": ("voice_anti_defense", "去防御性与克制声线一致"),
    "repetition_bloat": ("flow_anti_repetition", "跨节去重与前后衔接"),
    "prose_clarity": ("flow_anti_repetition", "跨节去重与前后衔接"),
    "citation_rigor": ("scientific_rigor", "主张边界与文献严谨闭合"),
    "keep_strength": ("preserved_anchors", "保留原文佳段"),
}


def build_coherence_charter(
    nodes: list[StructuralNode],
    narrative: dict[str, Any] | None = None,
    best_paper_audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Construct a whole-manuscript editorial charter shared identically across every Stage 5 wave."""
    nar = narrative or {}
    sec_titles = [
        _heading(n)
        for n in nodes
        if n.type in ("section", "heading") and n.metadata.get("level", 1) <= 1 and _heading(n)
    ]

    handoffs: list[dict[str, str]] = []
    for b in nar.get("curiosity_pull_blueprint") or []:
        if isinstance(b, dict):
            handoffs.append({
                "section": str(b.get("section_name", "")),
                "question_planted": str(b.get("curiosity_question_planted", "")),
                "payoff": str(b.get("payoff_moment", "")),
                "cliffhanger_to_next": str(b.get("cliffhanger_to_next", "")),
            })

    banned_hedges = [
        "it is worth noting that",
        "it should be noted that",
        "we make no claim",
        "we do not claim",
        "beyond the scope of this paper",
        "novel / SOTA / dramatically (without baseline & numbers)",
    ]
    layout_directives = [
        mv.get("title_zh", "")
        for mv in (best_paper_audit or {}).get("layout_visual_blueprint", [])[:4]
        if isinstance(mv, dict)
    ]

    return {
        "central_question_thread": str(nar.get("core_scientific_question") or ""),
        "signature_mental_anchor": str(nar.get("signature_analogy_or_paradox") or ""),
        "lunch_retell_backbone": list(nar.get("lunch_retell_three_sentences") or []),
        "section_sequence": sec_titles[:12],
        "section_handoff_contracts": handoffs,
        "voice_and_anti_defense_rules": [
            "全篇声线保持一致：绝不在引言删掉防御性免责词后，却在方法/证明/结论段保留同类套话。",
            "每个核心概念、类比和符号只在首次出现时自然阐释，后文精准沿用同一称谓与记号，不反复从头解释。",
            "任何节末提出的问题/张力必须在下一节开头自然承接，严禁跨节断档或悬念落空。",
            "若引言精简或移除了历史/背景细节，后文严禁残留指向已删内容的孤立回指（如 'as discussed above'）。",
        ],
        "banned_filler_patterns": banned_hedges,
        "layout_directives": layout_directives,
    }


class RunningCoherenceLedger:
    """Propagates concrete contextual edits across Stage 5 waves so Wave k+1 continues Wave 1..k seamlessly."""

    def __init__(self, charter: dict[str, Any]) -> None:
        self.charter = charter
        self.active_curiosity_promises: list[str] = []
        self.terminology_and_framing_shifts: list[dict[str, str]] = []
        self.trimmed_or_relocated: list[dict[str, str]] = []
        self.anti_defense_cleanups: list[str] = []
        self.proposals_by_thread: dict[str, list[dict[str, str]]] = {}

    def record(
        self,
        *,
        id_hint: str,
        node_id: str,
        section_title: str,
        kind: str,
        issue_dimension: str,
        title: str,
        what_changed: str,
        charm_hook: str,
        dependency_term: str,
        takeaway_after: str,
    ) -> None:
        thread_key, _ = THREAD_MAP.get(issue_dimension, ("flow_anti_repetition", "跨节连贯"))
        entry = {
            "id_hint": id_hint,
            "node_id": node_id,
            "section": section_title,
            "kind": kind,
            "title": title,
            "change": what_changed[:180],
        }
        self.proposals_by_thread.setdefault(thread_key, []).append(entry)

        if issue_dimension in ("curiosity_tension", "memory_anchor") and (charm_hook or takeaway_after):
            self.active_curiosity_promises.append(
                f"[{id_hint} @ {section_title or 'Opening'}] {charm_hook or takeaway_after}"[:180]
            )
        if dependency_term or issue_dimension in ("formula_clarity", "memory_anchor"):
            self.terminology_and_framing_shifts.append({
                "id_hint": id_hint,
                "section": section_title,
                "term": dependency_term or title[:60],
                "summary": what_changed[:140],
            })
        if kind in ("delete", "move") or issue_dimension == "repetition_bloat":
            self.trimmed_or_relocated.append({
                "id_hint": id_hint,
                "section": section_title,
                "kind": kind,
                "summary": what_changed[:140],
            })
        if issue_dimension == "over_defense":
            self.anti_defense_cleanups.append(f"[{id_hint} @ {section_title}] {what_changed[:120]}")

    def to_prompt_dict(self) -> dict[str, Any]:
        return {
            "charter": self.charter,
            "active_curiosity_promises_to_pay_off": self.active_curiosity_promises[-10:],
            "terminology_and_framing_shifts_to_keep_consistent": self.terminology_and_framing_shifts[-12:],
            "trimmed_or_relocated_passages_do_not_orphan_backrefs": self.trimmed_or_relocated[-10:],
            "anti_defense_voice_cleanups_keep_uniform": self.anti_defense_cleanups[-8:],
            "thread_counts_so_far": {k: len(v) for k, v in self.proposals_by_thread.items()},
        }


def _reconstruct_nodes_from_merged(
    original_nodes: list[StructuralNode],
    merged_view: MergedView,
) -> list[StructuralNode]:
    """Build a StructuralNode list representing the FULL merged revised manuscript."""
    by_id = {b.node_id: b.text for b in merged_view.blocks}
    out: list[StructuralNode] = []
    for n in original_nodes:
        new_text = by_id.get(n.id, n.text)
        out.append(n.model_copy(update={"text": new_text}))
    return out


def _section_stats(nodes: list[StructuralNode]) -> list[dict[str, Any]]:
    """Compute per-section hedge, superlative, repetition, and opening bridge diagnostics."""
    sections: list[dict[str, Any]] = []
    cur: dict[str, Any] = {
        "title": "Abstract / Opening",
        "node_ids": [],
        "words": 0,
        "hedges": 0,
        "vague_superlatives": 0,
        "first_prose": "",
        "last_prose": "",
        "has_opening_bridge": False,
        "has_closing_tension": False,
    }
    for n in nodes:
        if n.type in ("comment", "code"):
            continue
        if n.type in ("section", "heading") and n.metadata.get("level", 1) <= 1:
            if cur["node_ids"]:
                sections.append(cur)
            t = _heading(n) or n.text.strip()[:60]
            if re.match(r"^(?:references|bibliography|appendix|appendices|参考文献|附录)\b", t, re.I):
                cur = {"title": "", "node_ids": [], "words": 0, "hedges": 0, "vague_superlatives": 0, "first_prose": "", "last_prose": "", "has_opening_bridge": False, "has_closing_tension": False}
                break
            cur = {
                "title": t,
                "node_ids": [],
                "words": 0,
                "hedges": 0,
                "vague_superlatives": 0,
                "first_prose": "",
                "last_prose": "",
                "has_opening_bridge": False,
                "has_closing_tension": False,
            }
            continue
        if n.type in ("abstract", "paragraph", "theorem", "lemma", "proposition", "definition"):
            txt = n.text.strip()
            if not txt:
                continue
            cur["node_ids"].append(n.id)
            cur["words"] += count_words(txt)
            cur["hedges"] += len(HEDGE_RE.findall(txt))
            cur["vague_superlatives"] += len(EMPTY_SUPERLATIVE_RE.findall(txt))
            if not cur["first_prose"]:
                cur["first_prose"] = txt
                first_two = " ".join(split_sentences(txt)[:2])
                cur["has_opening_bridge"] = bool(_BRIDGE_CUE_RE.search(first_two) or _TENSION_RE.search(first_two))
            cur["last_prose"] = txt
            last_two = " ".join(split_sentences(txt)[-2:])
            cur["has_closing_tension"] = bool(_TENSION_RE.search(last_two) or _BRIDGE_CUE_RE.search(last_two))
    if cur["node_ids"]:
        sections.append(cur)
    return sections


def _count_cross_para_repetitions(nodes: list[StructuralNode]) -> int:
    """Count high-overlap cross-paragraph repetition pairs across the manuscript."""
    prev: list[tuple[int, set[tuple[str, ...]], set[str]]] = []
    reps = 0
    for n in nodes:
        if n.type not in ("paragraph", "abstract"):
            continue
        words = re.findall(r"[a-zA-Z]+|[\u4e00-\u9fff]", n.text.lower())
        if len(words) < 25:
            continue
        grams = set(zip(words, words[1:], words[2:], words[3:]))
        content = set(words) - _STOP
        for old_len, old_grams, old_content in prev:
            ov = len(grams & old_grams) / max(1, min(len(grams), len(old_grams)))
            inter = len(content & old_content)
            jac = inter / max(1, len(content) + len(old_content) - inter)
            if ov >= 0.30 or (min(old_len, len(words)) >= 30 and jac >= 0.42):
                reps += 1
                break
        prev.append((len(words), grams, content))
    return reps


def audit_merged_manuscript_coherence(
    original_nodes: list[StructuralNode],
    merged_view: MergedView,
    proposals: list[Proposal],
    dependencies: list[Dependency],
    charter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically audit whole-manuscript contextual coherence AFTER merging all proposals."""
    merged_nodes = _reconstruct_nodes_from_merged(original_nodes, merged_view)

    before_prof = measure_manuscript_full_profile(original_nodes, pdf_path=None)
    after_prof = measure_manuscript_full_profile(merged_nodes, pdf_path=None)

    before_secs = _section_stats(original_nodes)
    after_secs = _section_stats(merged_nodes)

    before_hedges = sum(s["hedges"] for s in before_secs)
    after_hedges = sum(s["hedges"] for s in after_secs)
    before_reps = _count_cross_para_repetitions(original_nodes)
    after_reps = _count_cross_para_repetitions(merged_nodes)

    seams: list[dict[str, Any]] = []

    # 1. Anti-defense uniformity across sections
    if after_secs:
        early_hedges = sum(s["hedges"] for s in after_secs[:2])
        for sec in after_secs[2:]:
            if sec["hedges"] >= 2 and early_hedges == 0:
                seams.append({
                    "seam_type": "voice_split",
                    "severity": "medium",
                    "section_title": sec["title"],
                    "node_id": sec["node_ids"][0] if sec["node_ids"] else "",
                    "description_zh": f"引言已去防御化（0 处防御套话），但《{sec['title']}》仍残留 {sec['hedges']} 处防御性免责套话，全稿声线前后不一致。",
                    "fix_hint_zh": "同步清理该节的空转防御套话，仅将真正决定定理/实验边界的硬条件紧贴主张保留。",
                })

    # 2. Cross-section curiosity handoff continuity (Sec k -> Sec k+1)
    cold_transitions = 0
    for idx in range(1, len(after_secs)):
        prev_sec = after_secs[idx - 1]
        cur_sec = after_secs[idx]
        if not prev_sec["has_closing_tension"] and not cur_sec["has_opening_bridge"]:
            cold_transitions += 1
            seams.append({
                "seam_type": "cold_section_handoff",
                "severity": "high" if idx <= 3 else "medium",
                "section_title": f"{prev_sec['title']} → {cur_sec['title']}",
                "node_id": cur_sec["node_ids"][0] if cur_sec["node_ids"] else "",
                "description_zh": f"《{prev_sec['title']}》末尾未留牵引问题，且《{cur_sec['title']}》开头直接冷启动，上下文阅读惯性在此处断裂。",
                "fix_hint_zh": f"在《{cur_sec['title']}》首段前两句接回上一节遗留的具体障碍或未解疑问，再展开本节核心推进。",
            })

    # 3. Orphaned back-references after deletions/heavy trims
    deleted_or_shrunk_early = False
    early_node_ids = {nid for s in before_secs[:2] for nid in s["node_ids"]}
    for p in proposals:
        if p.kind in ("delete", "move") and any(a.node_id in early_node_ids for a in p.source_anchors):
            deleted_or_shrunk_early = True
            break
    if before_prof["metrics"]["intro_total_words"] - after_prof["metrics"]["intro_total_words"] >= 150:
        deleted_or_shrunk_early = True

    if deleted_or_shrunk_early:
        for n in merged_nodes:
            if n.id in early_node_ids or n.type not in ("paragraph", "proof", "theorem"):
                continue
            m = _BACKREF_RE.search(n.text)
            if m:
                seams.append({
                    "seam_type": "potential_orphan_backref",
                    "severity": "medium",
                    "section_title": n.title or "",
                    "node_id": n.id,
                    "description_zh": f"前文引言已做大幅精简或删改，但后文仍出现回指短语“{m.group(0)}”，请核对所指内容是否仍在前文。",
                    "fix_hint_zh": "核实该回指对应的前提是否已被移位或合并；若已移位，改为精准节号引用或直接重申关键条件。",
                })

    # 4. Residual cross-paragraph repetition after merge
    if after_reps > 0 and after_reps >= before_reps:
        seams.append({
            "seam_type": "residual_repetition",
            "severity": "low" if after_reps <= 2 else "medium",
            "section_title": "跨节正文",
            "node_id": "",
            "description_zh": f"合并全部修改后全稿仍检测到 {after_reps} 对跨段高重合重复（原稿 {before_reps} 对），说明部分局部优化尚未跨节去重。",
            "fix_hint_zh": "在全文通读缝合轮中，把后文重复前文的前提压缩为 1 句承接提示，只展开新增变量或条件。",
        })

    # 4b. Anti-AI-Question-Flood check (53 Best Papers have median 1 explicit '?', IQR 0-3!)
    q_before = int(before_prof["metrics"].get("explicit_questions_main") or 0)
    q_after = int(after_prof["metrics"].get("explicit_questions_main") or 0)
    if q_after - q_before >= 6 and q_after >= 10:
        seams.append({
            "seam_type": "question_flood_ai_tone",
            "severity": "high",
            "section_title": "全稿学术声线",
            "node_id": "",
            "description_zh": f"改后全稿显式问句从 {q_before} 激增至 {q_after}（53 篇顶会佳作中位数仅 1 句、IQR 0–3 句），高频自问自答易引发 AI 助教腔与审美疲劳。",
            "fix_hint_zh": "砍掉常规推导、简单算术和摘要中的模板化设问，仅在真正引发认知反转的 2–5 个核心节点保留精准提问。",
        })

    # 4c. Figure caption verbatim duplication against immediately adjacent body paragraph
    for idx_n, mn in enumerate(merged_nodes):
        if mn.type != "figure":
            continue
        cap_m = re.search(r"\\caption\{([^{}]+(?:\{[^{}]*\}[^{}]*)*)\}", mn.text, re.S)
        cap_txt = (cap_m.group(1) if cap_m else (mn.metadata.get("caption") or "")).strip()
        cap_words = re.findall(r"[a-zA-Z]+", cap_txt.lower())
        if len(cap_words) < 18:
            continue
        cap_grams = set(zip(cap_words, cap_words[1:], cap_words[2:], cap_words[3:]))
        for nb_idx in (idx_n - 1, idx_n + 1):
            if 0 <= nb_idx < len(merged_nodes) and merged_nodes[nb_idx].type == "paragraph":
                nb_words = re.findall(r"[a-zA-Z]+", merged_nodes[nb_idx].text.lower())
                if len(nb_words) >= 20:
                    nb_grams = set(zip(nb_words, nb_words[1:], nb_words[2:], nb_words[3:]))
                    ov = len(cap_grams & nb_grams) / max(1, min(len(cap_grams), len(nb_grams)))
                    if ov >= 0.28:
                        seams.append({
                            "seam_type": "caption_body_duplication",
                            "severity": "medium",
                            "section_title": mn.title or "配图图注",
                            "node_id": mn.id,
                            "description_zh": f"配图图注与紧邻正文段落的连续四词重合率达 {ov:.0%}，读者会连续读到两遍相同解释。",
                            "fix_hint_zh": "图注聚焦视觉图例（元素含义、颜色/线型、核心对比结论），不要逐句复述紧随其后的正文段落。",
                        })
                        break

    # 4d. Dangling "such a <noun>" anaphora check across modified paragraphs
    such_re = re.compile(r"\bsuch\s+an?\s+([a-z]{4,})\b", re.I)
    for idx_n in range(1, len(merged_nodes)):
        cur_n = merged_nodes[idx_n]
        prev_n = merged_nodes[idx_n - 1]
        if cur_n.type != "paragraph" or prev_n.type != "paragraph":
            continue
        sm = such_re.search(cur_n.text[:160])
        if sm:
            noun = sm.group(1).lower()
            if noun not in prev_n.text.lower() and noun in original_nodes[idx_n - 1].text.lower():
                seams.append({
                    "seam_type": "dangling_anaphora",
                    "severity": "high",
                    "section_title": cur_n.title or "跨段衔接",
                    "node_id": cur_n.id,
                    "description_zh": f"上段改写删去了先行词 “{noun}”，但本段开头仍保留回指 “{sm.group(0)}”，造成明显指代断裂。",
                    "fix_hint_zh": f"在上段末句保留先行词 “{noun}”，或同步改写本段开头以承接上段新表述。",
                })

    # 5. Thread coverage across sections (did edits span the whole paper cohesively?)
    node_sec_map: dict[str, str] = {}
    cur_t = "Abstract / Opening"
    for n in original_nodes:
        if n.type in ("section", "heading") and n.metadata.get("level", 1) <= 1:
            cur_t = _heading(n) or cur_t
        node_sec_map[n.id] = cur_t

    thread_buckets: dict[str, dict[str, Any]] = {}
    for p in proposals:
        tkey, tlabel = THREAD_MAP.get(p.issue_dimension, ("flow_anti_repetition", "跨节去重与前后衔接"))
        b = thread_buckets.setdefault(
            tkey,
            {"thread_id": tkey, "label_zh": tlabel, "proposal_count": 0, "sections": [], "proposal_ids": []},
        )
        b["proposal_count"] += 1
        b["proposal_ids"].append(p.id)
        for a in p.source_anchors:
            st = node_sec_map.get(a.node_id or "", p.section_title or "")
            if st and st not in b["sections"]:
                b["sections"].append(st)

    threads = sorted(thread_buckets.values(), key=lambda x: -x["proposal_count"])
    total_body_secs = max(1, len(after_secs))
    multi_sec_threads = sum(1 for t in threads if len(t["sections"]) >= 2 and t["thread_id"] != "preserved_anchors")

    # Transparent weighted coherence score (0..100)
    penalty = 0
    for s in seams:
        penalty += 14 if s["severity"] == "high" else (8 if s["severity"] == "medium" else 4)
    score = max(30, min(100, 100 - penalty))
    verdict = "coherent" if score >= 84 and not any(s["severity"] == "high" for s in seams) else (
        "minor_seams" if score >= 62 else "fragmented"
    )

    bm = before_prof["metrics"]
    am = after_prof["metrics"]
    comparison = {
        "intro_words_before": bm["intro_total_words"],
        "intro_words_after": am["intro_total_words"],
        "first_tension_offset_before": bm["first_tension_word_offset"],
        "first_tension_offset_after": am["first_tension_word_offset"],
        "tension_per_1k_before": bm["tension_per_1k_words"],
        "tension_per_1k_after": am["tension_per_1k_words"],
        "section_bridge_rate_before": bm["section_bridge_rate_pct"],
        "section_bridge_rate_after": am["section_bridge_rate_pct"],
        "hedges_before": before_hedges,
        "hedges_after": after_hedges,
        "repetition_pairs_before": before_reps,
        "repetition_pairs_after": after_reps,
        "long_sentence_pct_before": bm["long_sentence_pct"],
        "long_sentence_pct_after": am["long_sentence_pct"],
        "act_curve_before": [a["tension_per_1k"] for a in before_prof["act_tension_curve"]],
        "act_curve_after": [a["tension_per_1k"] for a in after_prof["act_tension_curve"]],
        "dependency_edges_count": len(dependencies),
        "sections_count": total_body_secs,
        "multi_section_threads": multi_sec_threads,
    }

    summary = (
        f"合并全稿连贯性评分 {score}/100（状态：{verdict}）："
        f"{multi_sec_threads} 条优化主线跨 ≥2 个章节联动，建立 {len(dependencies)} 条显式跨段依赖，"
        f"检出 {len(seams)} 处待缝合上下文接缝（其中冷启动跨节 {cold_transitions} 处）；"
        f"防御套话 {before_hedges}→{after_hedges}，跨段重复 {before_reps}→{after_reps}，"
        f"全文悬念密度 {bm['tension_per_1k_words']}→{am['tension_per_1k_words']} 次/千词。"
    )

    return {
        "evidence_source": "computed",
        "coherence_verdict": verdict,
        "coherence_score_pct": score,
        "summary_zh": summary,
        "before_vs_after_continuity": comparison,
        "threads": threads,
        "seams": seams,
        "charter": charter or {},
        "ai_thread_audits": [],
        "stitch_proposals_added": 0,
    }
