"""Whole-Manuscript Contextual Coherence Engine (v7.1 — Real PEM Wiring, Sibling-Figure & Adjacent-Register Seams).

Prevents isolated "patch-by-patch" fragmentation by ensuring EVERY edit — curiosity arcs,
terminology/analogies, anti-defense voice cleanup, anti-repetition, formula lead-ins,
sibling figure captions, and visual references — stays continuously threaded across the
ENTIRE merged manuscript.

v7.1 upgrades:
- Fixes `build_coherence_charter` to read real `PaperEpistemicModel` fields (`core_question`,
  `central_claim`, `competing_hypotheses`, `baseline_reductions`, `tension_steps`, `figure_roles`,
  `skim_stack`) instead of nonexistent legacy keys.
- Replaces O(P^2) repetition scan with shared O(P) 4-gram inverted index.
- Wires previously dead `vague_superlatives` into `adjacent_register_seam` detection (catches
  de-hyped revised paragraphs sitting next to untouched hype neighbors!).
- Adds `sibling_figure_caption_asymmetry` detection (catches expanding Fig 4 to 67 words while
  leaving twin Figs 5-6 as 13-word stubs!).
- Fixes `dangling_anaphora` same-section guard & safe stemmer (`loss` stays `loss`, not `lo`)
  and separates `edit_introduced` vs `pre_existing` seams cleanly!
- Strips `%` comments in `_extract_caption_braced` and accepts precomputed profiles to avoid
  3-5x redundant PyMuPDF/AST work.
"""

from __future__ import annotations

import re
from typing import Any

from paperstudio.editorial.best_paper_audit import (
    _load_benchmarks_safe,
    measure_manuscript_full_profile,
)
from paperstudio.editorial.diagnostics import (
    EMPTY_SUPERLATIVE_RE,
    HEDGE_RE,
    _heading,
    count_words,
    find_cross_paragraph_repetitions,
    split_sentences,
)
from paperstudio.editorial.pdf_metrics import (
    EPISTEMIC_TENSION_RE,
    REF_SECTION_RE,
    SUBSTANTIVE_BRIDGE_RE,
    detect_min_body_heading_level,
    is_top_level_heading,
)
from paperstudio.models import Dependency, MergedView, Proposal, StructuralNode

_BACKREF_RE = re.compile(
    r"\b(?:as\s+(?:discussed|noted|mentioned|explained|shown|seen)\s+(?:above|earlier|before|in\s+the\s+introduction|in\s+section\s+1)|"
    r"recall\s+from\s+(?:above|earlier|the\s+introduction)|as\s+we\s+(?:already|previously)\s+(?:saw|noted|mentioned))\b",
    re.I,
)
_ANAPHORA_RE = re.compile(
    r"\b(?:this|these|such\s+an?|such)\s+([a-z][a-z\-]{3,})\b",
    re.I,
)
_CAPTION_CMD_RE = re.compile(r"\\caption(?:\[[^\]]*\])?\s*\{")
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_WORD_ALPHA_RE = re.compile(r"[a-zA-Z]+")

_ANAPHORA_GENERIC = {
    "section", "paper", "work", "study", "result", "results", "method", "approach", "problem",
    "question", "observation", "setting", "case", "cases", "point", "analysis", "experiment",
    "experiments", "figure", "table", "theorem", "lemma", "proof", "equation", "bound", "bounds",
    "behavior", "effect", "gap", "issue", "regime", "phenomenon", "fact", "way",
}

# Canonical language-neutral dimension -> narrative thread mapping (supports both v7 & legacy keys)
THREAD_MAP: dict[str, tuple[str, str, str]] = {
    "curiosity_tension": ("curiosity_arc", "Curiosity & Epistemic Arc", "好奇心与认知张力主线"),
    "memory_anchor": ("curiosity_arc", "Curiosity & Epistemic Arc", "好奇心与认知张力主线"),
    "macro_architecture": ("macro_architecture", "Macro Narrative Architecture", "宏观结构与论点重排"),
    "formula_math": ("formula_terminology", "Notation & Formula Hierarchy", "公式主次与核心记号统一"),
    "formula_clarity": ("formula_terminology", "Notation & Formula Hierarchy", "公式主次与核心记号统一"),
    "visual_figure": ("visual_narrative", "Figures & Visual Storytelling", "配图与正文叙事同步"),
    "figure_visual": ("visual_narrative", "Figures & Visual Storytelling", "配图与正文叙事同步"),
    "anti_defense": ("voice_anti_defense", "Restrained Voice & Anti-Defense", "去防御性与克制声线一致"),
    "over_defense": ("voice_anti_defense", "Restrained Voice & Anti-Defense", "去防御性与克制声线一致"),
    "coherence_flow": ("flow_anti_repetition", "Cross-Section Flow & Compression", "跨节去重与前后衔接"),
    "clarity_expression": ("flow_anti_repetition", "Cross-Section Flow & Compression", "跨节去重与前后衔接"),
    "repetition_bloat": ("flow_anti_repetition", "Cross-Section Flow & Compression", "跨节去重与前后衔接"),
    "prose_clarity": ("flow_anti_repetition", "Cross-Section Flow & Compression", "跨节去重与前后衔接"),
    "citation_bib": ("scientific_rigor", "Scientific Rigor & Attribution", "主张边界与文献严谨闭合"),
    "scientific_rigor": ("scientific_rigor", "Scientific Rigor & Attribution", "主张边界与文献严谨闭合"),
    "citation_rigor": ("scientific_rigor", "Scientific Rigor & Attribution", "主张边界与文献严谨闭合"),
    "keep_strength": ("preserved_anchors", "Preserved Strong Passages", "保留原文佳段"),
}


def _safe_singular_stem(noun: str) -> str:
    """Safe plural stripping without mangling `loss -> lo`, `analysis -> analysi`, `bias -> bia`."""
    w = noun.lower()
    if len(w) <= 4 or w.endswith(("ss", "is", "us", "as", "os")):
        return w
    if w.endswith("ies") and len(w) > 5:
        return w[:-3] + "y"
    if w.endswith("s"):
        return w[:-1]
    return w


def _extract_caption_braced(text: str) -> str:
    """Extract \\caption[short]{long} safely even with nested LaTeX braces, stripping % comments."""
    cleaned = _TEX_COMMENT_RE.sub("", text)
    m = _CAPTION_CMD_RE.search(cleaned)
    if not m:
        return ""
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
    return "".join(out).strip()


def build_coherence_charter(
    nodes: list[StructuralNode],
    narrative: dict[str, Any] | None = None,
    best_paper_audit: dict[str, Any] | None = None,
    epistemic_model: Any | None = None,
) -> dict[str, Any]:
    """Construct a whole-manuscript English-first editorial charter grounded in real PEM fields."""
    nar = narrative or {}
    raw_em = epistemic_model if epistemic_model is not None else nar.get("epistemic_model")
    if hasattr(raw_em, "model_dump"):
        em: dict[str, Any] = raw_em.model_dump()
    elif isinstance(raw_em, dict):
        em = raw_em
    else:
        em = {}
    top_lvl = detect_min_body_heading_level(nodes)

    sec_titles: list[str] = []
    for n in nodes:
        if is_top_level_heading(n, top_lvl):
            t = _heading(n)
            if not t:
                continue
            if REF_SECTION_RE.match(t):
                break
            sec_titles.append(t)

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
        "empty superlatives without baselines or numbers",
    ]
    layout_directives = [
        str(mv.get("title_en") or mv.get("title_zh") or "")
        for mv in (best_paper_audit or {}).get("layout_visual_blueprint", [])[:4]
        if isinstance(mv, dict)
    ]

    central_q = str(em.get("core_question") or nar.get("core_scientific_question") or "")
    central_claim = str(em.get("central_claim") or "")
    notation_terms = [
        str(item.get("symbol") or "")
        for item in (em.get("notation") or [])
        if isinstance(item, dict) and item.get("symbol")
    ][:12]
    figure_roles = [
        {"node_id": str(fr.get("node_id", "")), "role": str(fr.get("epistemic_role", ""))}
        for fr in (em.get("figure_roles") or [])
        if isinstance(fr, dict)
    ][:10]

    return {
        "central_question_thread": central_q,
        "central_claim": central_claim,
        "minimal_generating_principle": central_claim,
        "signature_mental_anchor": str(nar.get("signature_analogy_or_paradox") or ""),
        "lunch_retell_backbone": list(nar.get("lunch_retell_three_sentences") or []),
        "section_sequence": sec_titles[:16],
        "top_heading_level": top_lvl,
        "section_handoff_contracts": handoffs,
        "notation_contracts": notation_terms,
        "figure_role_contracts": figure_roles,
        "competing_hypotheses": list(em.get("competing_hypotheses") or [])[:6],
        "baseline_reductions": list(em.get("baseline_reductions") or [])[:4],
        "dropoff_danger_zones": list(nar.get("dropoff_danger_zones") or [])[:6],
        "reviewer_objection_radar": list(nar.get("reviewer_objection_radar") or [])[:6],
        "voice_and_anti_defense_rules": [
            "Maintain uniform scholarly voice across adjacent paragraphs and sections: never de-hype one paragraph while leaving its immediate neighbor packed with unsubstantiated superlatives.",
            "NEVER strip epistemic priority qualifiers ('to the best of our knowledge', 'does not necessarily imply') without independent verification.",
            "Keep sibling figures in the same experimental family at symmetric caption depth.",
            "Define each core concept, analogy, and notation once at first need; reuse exact terms downstream without re-explaining.",
            "Whenever earlier prose is trimmed or moved, verify no downstream back-reference ('as discussed above') or anaphora ('this formulation') is orphaned.",
        ],
        "banned_filler_patterns": banned_hedges,
        "layout_directives": layout_directives,
    }


class RunningCoherenceLedger:
    """Propagates actual revised English prose and contextual state across optimization waves."""

    def __init__(self, charter: dict[str, Any]) -> None:
        self.charter = charter
        self.active_curiosity_promises: list[str] = []
        self.terminology_and_framing_shifts: list[dict[str, str]] = []
        self.trimmed_or_relocated: list[dict[str, str]] = []
        self.anti_defense_cleanups: list[str] = []
        self.revised_prose_excerpts: list[dict[str, str]] = []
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
        revised_excerpt: str = "",
    ) -> None:
        tinfo = THREAD_MAP.get(issue_dimension, ("flow_anti_repetition", "Cross-Section Flow", "跨节连贯"))
        thread_key = tinfo[0]
        entry = {
            "id_hint": id_hint,
            "node_id": node_id,
            "section": section_title,
            "kind": kind,
            "title": title,
            "change": what_changed[:220],
        }
        self.proposals_by_thread.setdefault(thread_key, []).append(entry)

        if revised_excerpt.strip():
            self.revised_prose_excerpts.append({
                "id_hint": id_hint,
                "section": section_title,
                "excerpt": revised_excerpt.strip()[:600],
            })
        if issue_dimension in ("curiosity_tension", "memory_anchor", "macro_architecture") and (charm_hook or takeaway_after):
            self.active_curiosity_promises.append(
                f"[{id_hint} @ {section_title or 'Opening'}] {charm_hook or takeaway_after}"[:320]
            )
        if dependency_term or issue_dimension in ("formula_math", "formula_clarity", "memory_anchor"):
            self.terminology_and_framing_shifts.append({
                "id_hint": id_hint,
                "section": section_title,
                "term": dependency_term or title[:80],
                "summary": what_changed[:260],
            })
        if kind in ("delete", "move", "merge") or issue_dimension in ("repetition_bloat", "coherence_flow"):
            self.trimmed_or_relocated.append({
                "id_hint": id_hint,
                "section": section_title,
                "kind": kind,
                "summary": what_changed[:260],
            })
        if issue_dimension in ("anti_defense", "over_defense"):
            self.anti_defense_cleanups.append(f"[{id_hint} @ {section_title}] {what_changed[:200]}")

    def to_prompt_dict(self) -> dict[str, Any]:
        # v10.0: Preserve FULL global commitments (no 8x360 truncation amnesia on 45-page papers!)
        return {
            "charter": self.charter,
            "recent_actual_revised_prose": self.revised_prose_excerpts[-24:],
            "active_curiosity_promises_to_pay_off": list(self.active_curiosity_promises),
            "terminology_and_framing_shifts_to_keep_consistent": list(self.terminology_and_framing_shifts),
            "trimmed_or_relocated_passages_do_not_orphan_backrefs": list(self.trimmed_or_relocated),
            "anti_defense_voice_cleanups_keep_uniform": list(self.anti_defense_cleanups),
            "thread_counts_so_far": {k: len(v) for k, v in self.proposals_by_thread.items()},
        }


def _reconstruct_nodes_from_merged(
    original_nodes: list[StructuralNode],
    merged_view: MergedView,
) -> list[StructuralNode]:
    """Build a StructuralNode list representing the FULL merged revised manuscript (refreshing caption metadata!)."""
    by_id = {b.node_id: b.text for b in merged_view.blocks}
    out: list[StructuralNode] = []
    for n in original_nodes:
        new_text = by_id.get(n.id, n.text)
        if new_text != n.text and n.type in ("figure", "table"):
            new_cap = _extract_caption_braced(new_text)
            meta = dict(n.metadata)
            if new_cap:
                meta["caption"] = new_cap
            out.append(n.model_copy(update={"text": new_text, "metadata": meta}))
        else:
            out.append(n.model_copy(update={"text": new_text}))
    return out


def _section_stats(nodes: list[StructuralNode]) -> list[dict[str, Any]]:
    """Compute per-section hedge, superlative, and substantive bridge diagnostics using dynamic top heading level."""
    top_lvl = detect_min_body_heading_level(nodes)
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
        if is_top_level_heading(n, top_lvl):
            if cur["node_ids"]:
                sections.append(cur)
            t = _heading(n) or n.text.strip()[:60]
            if REF_SECTION_RE.match(t):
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
        if n.type in ("abstract", "paragraph", "list", "theorem", "lemma", "proposition", "definition"):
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
                cur["has_opening_bridge"] = bool(
                    SUBSTANTIVE_BRIDGE_RE.search(first_two) or EPISTEMIC_TENSION_RE.search(first_two)
                )
            cur["last_prose"] = txt
            last_two = " ".join(split_sentences(txt)[-2:])
            cur["has_closing_tension"] = bool(
                EPISTEMIC_TENSION_RE.search(last_two) or SUBSTANTIVE_BRIDGE_RE.search(last_two)
            )
    if cur["node_ids"]:
        sections.append(cur)
    return sections


def _count_cross_para_repetitions(nodes: list[StructuralNode]) -> int:
    """Count high-overlap cross-paragraph repetition pairs using shared O(P) inverted index."""
    return len(find_cross_paragraph_repetitions(nodes, stop_at_refs=True))


def audit_merged_manuscript_coherence(
    original_nodes: list[StructuralNode],
    merged_view: MergedView,
    proposals: list[Proposal],
    dependencies: list[Dependency],
    charter: dict[str, Any] | None = None,
    *,
    before_profile: dict[str, Any] | None = None,
    after_profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deterministically audit whole-manuscript contextual coherence AFTER merging all proposals."""
    merged_nodes = _reconstruct_nodes_from_merged(original_nodes, merged_view)

    before_prof = before_profile if before_profile is not None else measure_manuscript_full_profile(original_nodes, pdf_path=None)
    after_prof = after_profile if after_profile is not None else measure_manuscript_full_profile(merged_nodes, pdf_path=None)

    before_secs = _section_stats(original_nodes)
    after_secs = _section_stats(merged_nodes)

    top_lvl = detect_min_body_heading_level(original_nodes)
    node_sec_map: dict[str, str] = {}
    cur_t = "Abstract / Opening"
    for n in original_nodes:
        if is_top_level_heading(n, top_lvl):
            cur_t = _heading(n) or cur_t
        node_sec_map[n.id] = cur_t

    before_hedges = sum(s["hedges"] for s in before_secs)
    after_hedges = sum(s["hedges"] for s in after_secs)
    before_reps = _count_cross_para_repetitions(original_nodes)
    after_reps = _count_cross_para_repetitions(merged_nodes)

    seams: list[dict[str, Any]] = []

    # 1. Anti-defense & superlative voice uniformity across sections
    if len(after_secs) >= 3:
        early_hedges = sum(s["hedges"] for s in after_secs[:2])
        early_sup = sum(s["vague_superlatives"] for s in after_secs[:2])
        for sec in after_secs[2:]:
            if sec["hedges"] >= 2 and sec["hedges"] >= early_hedges + 2:
                seams.append({
                    "seam_type": "voice_split",
                    "origin": "edit_introduced" if before_hedges > after_hedges else "pre_existing",
                    "severity": "medium",
                    "section_title": sec["title"],
                    "node_id": sec["node_ids"][0] if sec["node_ids"] else "",
                    "description_en": f"Opening has {early_hedges} defensive disclaimers, but '{sec['title']}' retains {sec['hedges']} posture hedges, splitting author voice.",
                    "description_zh": f"引言仅 {early_hedges} 处防御套话，但《{sec['title']}》仍残留 {sec['hedges']} 处防御性免责套话，全稿声线前后不一致。",
                    "fix_hint_en": "Remove posture disclaimers in this section while keeping true validity conditions attached directly to claims.",
                    "fix_hint_zh": "同步清理该节的空转防御套话，仅将真正决定定理/实验边界的硬条件紧贴主张保留。",
                })
            if sec["vague_superlatives"] >= 2 and early_sup == 0 and before_hedges + sum(s["vague_superlatives"] for s in before_secs) > after_hedges + sum(s["vague_superlatives"] for s in after_secs):
                seams.append({
                    "seam_type": "adjacent_register_seam",
                    "origin": "edit_introduced",
                    "severity": "medium",
                    "section_title": sec["title"],
                    "node_id": sec["node_ids"][0] if sec["node_ids"] else "",
                    "description_en": f"Earlier sections were de-hyped, while '{sec['title']}' retains {sec['vague_superlatives']} unqualified superlatives, creating an audible register seam.",
                    "description_zh": f"前文已去夸张润色，但《{sec['title']}》仍保留 {sec['vague_superlatives']} 处无基线夸张词，形成明显的局部文风断层。",
                    "fix_hint_en": "Tone down unsubstantiated superlatives in untouched neighbors so adjacent prose shares one calm scholarly register.",
                    "fix_hint_zh": "同步收敛相邻未改段落中的无基线大词，保持全稿统一克制的学术声线。",
                })

    # 1b. Paragraph-level adjacent register seam (edited de-hyped paragraph right next to untouched hype neighbor!)
    prose_indices = [
        i for i, mn in enumerate(merged_nodes) if mn.type in ("paragraph", "abstract", "list")
    ]
    for pos_p, cur_i in enumerate(prose_indices):
        cur_m = merged_nodes[cur_i]
        cur_o = original_nodes[cur_i]
        if cur_m.text == cur_o.text:
            continue
        cur_hype_removed = (
            len(EMPTY_SUPERLATIVE_RE.findall(cur_o.text)) + len(HEDGE_RE.findall(cur_o.text))
        ) > (len(EMPTY_SUPERLATIVE_RE.findall(cur_m.text)) + len(HEDGE_RE.findall(cur_m.text)))
        if not cur_hype_removed:
            continue
        cur_sec = node_sec_map.get(cur_m.id, "")
        for delta_p in (-1, 1):
            nb_pos = pos_p + delta_p
            if not (0 <= nb_pos < len(prose_indices)):
                continue
            nb_i = prose_indices[nb_pos]
            nb_m = merged_nodes[nb_i]
            nb_o = original_nodes[nb_i]
            if nb_m.text != nb_o.text or node_sec_map.get(nb_m.id, "") != cur_sec:
                continue
            nb_hype = len(EMPTY_SUPERLATIVE_RE.findall(nb_m.text))
            if nb_hype >= 1:
                seams.append({
                    "seam_type": "adjacent_register_seam",
                    "origin": "edit_introduced",
                    "severity": "medium",
                    "section_title": cur_sec,
                    "node_id": nb_m.id,
                    "description_en": f"Edited paragraph was de-hyped, leaving immediate untouched neighbor in '{cur_sec}' with {nb_hype} hype superlative(s).",
                    "description_zh": f"相邻段落已完成去夸张改写，但《{cur_sec}》紧邻的未改段落仍残留 {nb_hype} 处夸张词，读者能听出明显改写接缝。",
                    "fix_hint_en": "Apply matching restraint to the adjacent paragraph (or keep edits consistent within the subsection).",
                    "fix_hint_zh": "同步收敛紧邻未改段的夸张措辞，消除改与未改段落间的声线割裂。",
                })
                break

    # 2. Cross-section substantive handoff continuity (Sec k -> Sec k+1)
    cold_transitions = 0
    for idx in range(1, len(after_secs)):
        prev_sec = after_secs[idx - 1]
        cur_sec = after_secs[idx]
        if prev_sec["title"] == "Abstract / Opening":
            continue
        if not prev_sec["has_closing_tension"] and not cur_sec["has_opening_bridge"]:
            cold_transitions += 1
            seams.append({
                "seam_type": "cold_section_handoff",
                "origin": "pre_existing",
                "severity": "high" if idx <= 3 else "medium",
                "section_title": f"{prev_sec['title']} → {cur_sec['title']}",
                "node_id": cur_sec["node_ids"][0] if cur_sec["node_ids"] else "",
                "description_en": f"'{prev_sec['title']}' closes without an unresolved obstruction and '{cur_sec['title']}' cold-starts without a substantive bridge.",
                "description_zh": f"《{prev_sec['title']}》末尾未留牵引障碍，且《{cur_sec['title']}》开头直接冷启动，跨节逻辑承接存在断点。",
                "fix_hint_en": f"Open '{cur_sec['title']}' by stating which open obstruction or competing hypothesis from '{prev_sec['title']}' it resolves.",
                "fix_hint_zh": f"在《{cur_sec['title']}》首段前两句接回上一节遗留的具体障碍或竞争解释，再展开本节推进。",
            })

    # 3. Orphaned back-references after deletions/heavy trims
    deleted_or_shrunk_early = False
    early_node_ids = {nid for s in before_secs[:2] for nid in s["node_ids"]}
    for p in proposals:
        if p.kind in ("delete", "move", "merge") and any(a.node_id in early_node_ids for a in p.source_anchors):
            deleted_or_shrunk_early = True
            break
    if before_prof["metrics"]["intro_total_words"] - after_prof["metrics"]["intro_total_words"] >= 150:
        deleted_or_shrunk_early = True

    if deleted_or_shrunk_early and len(before_secs) >= 2:
        for n in merged_nodes:
            if n.id in early_node_ids or n.type not in ("paragraph", "proof", "theorem"):
                continue
            m = _BACKREF_RE.search(n.text)
            if m:
                seams.append({
                    "seam_type": "potential_orphan_backref",
                    "origin": "edit_introduced",
                    "severity": "medium",
                    "section_title": node_sec_map.get(n.id, n.title or ""),
                    "node_id": n.id,
                    "description_en": f"Early sections were trimmed/moved, yet downstream prose retains back-reference '{m.group(0)}'. Verify the referent still exists.",
                    "description_zh": f"前文引言已做大幅精简或删改，但后文仍出现回指短语“{m.group(0)}”，请核对所指内容是否仍在前文。",
                    "fix_hint_en": "Replace ambiguous 'above' back-references with exact \\ref{...} pointers or restate the condition concisely.",
                    "fix_hint_zh": "核实该回指对应的前提是否已被移位或合并；若已移位，改为精准 \\ref{...} 引用或直接重申关键条件。",
                })

    # 4. Residual cross-paragraph repetition after merge
    if after_reps > 0 and after_reps >= before_reps:
        seams.append({
            "seam_type": "residual_repetition",
            "origin": "pre_existing",
            "severity": "low" if after_reps <= 2 else "medium",
            "section_title": "Cross-section prose",
            "node_id": "",
            "description_en": f"{after_reps} high-overlap cross-paragraph repetition pair(s) remain after merging edits (original: {before_reps}).",
            "description_zh": f"合并全部修改后全稿仍检测到 {after_reps} 对跨段高重合重复（原稿 {before_reps} 对）。",
            "fix_hint_en": "Compress repeated setup into a single forward pointer and keep only newly introduced conditions or results.",
            "fix_hint_zh": "把后文重复前文的前提压缩为 1 句承接提示，只展开新增变量或条件。",
        })

    # 4b. Anti-AI-Question-Flood check
    bm = _load_benchmarks_safe() or {}
    corpus_n = int((bm.get("corpus") or {}).get("n") or 110)
    q_stat = (((bm.get("groups") or {}).get("overall") or {}).get("metrics") or {}).get("explicit_questions_main") or {}
    q_med = q_stat.get("median", 0)
    q_q25 = q_stat.get("q25", 0)
    q_q75 = q_stat.get("q75", 2)
    q_before = int(before_prof["metrics"].get("explicit_questions_main") or 0)
    q_after = int(after_prof["metrics"].get("explicit_questions_main") or 0)
    if q_after - q_before >= 5 and q_after >= max(8, int(float(q_q75 or 2) * 3)):
        seams.append({
            "seam_type": "question_flood_ai_tone",
            "origin": "edit_introduced",
            "severity": "high",
            "section_title": "Whole-paper voice",
            "node_id": "",
            "description_en": (
                f"Explicit interrogative sentences jumped from {q_before} to {q_after} "
                f"(verified {corpus_n}-paper median {q_med}, IQR {q_q25}–{q_q75}), risking an AI-tutor FAQ tone."
            ),
            "description_zh": (
                f"改后全稿显式问句从 {q_before} 激增至 {q_after}（{corpus_n} 篇经典中位数仅 {q_med} 句、IQR {q_q25}–{q_q75} 句），"
                "高频自问自答易引发 AI 助教腔与审美疲劳。"
            ),
            "fix_hint_en": "Remove templated rhetorical questions from routine derivations; keep explicit questions only at 1-3 genuine epistemic turning points.",
            "fix_hint_zh": "砍掉常规推导和摘要中的模板化设问，仅在真正引发认知反转的 1–3 个核心节点保留精准提问。",
        })

    # 4c. Figure caption duplication + sibling-figure caption symmetry check (v7.1!)
    figs_by_section: dict[str, list[tuple[StructuralNode, int, bool]]] = {}
    for idx_n, mn in enumerate(merged_nodes):
        if mn.type != "figure":
            continue
        cap_txt = _extract_caption_braced(mn.text) or (mn.metadata.get("caption") or "").strip()
        cap_words = _WORD_ALPHA_RE.findall(cap_txt.lower())
        cap_wc = len(cap_words)
        was_edited = mn.text != original_nodes[idx_n].text
        figs_by_section.setdefault(node_sec_map.get(mn.id, ""), []).append((mn, cap_wc, was_edited))

        if cap_wc < 18:
            continue
        cap_grams = set(zip(cap_words, cap_words[1:], cap_words[2:], cap_words[3:]))
        for step in (-1, 1):
            j = idx_n + step
            while 0 <= j < len(merged_nodes) and merged_nodes[j].type in ("comment", "other"):
                j += step
            if 0 <= j < len(merged_nodes) and merged_nodes[j].type == "paragraph":
                nb_words = _WORD_ALPHA_RE.findall(merged_nodes[j].text.lower())
                if len(nb_words) >= 20:
                    nb_grams = set(zip(nb_words, nb_words[1:], nb_words[2:], nb_words[3:]))
                    ov = len(cap_grams & nb_grams) / max(1, min(len(cap_grams), len(nb_grams)))
                    if ov >= 0.28:
                        seams.append({
                            "seam_type": "caption_body_duplication",
                            "origin": "edit_introduced" if (was_edited or merged_nodes[j].text != original_nodes[j].text) else "pre_existing",
                            "severity": "medium",
                            "section_title": node_sec_map.get(mn.id, mn.title or "Figure caption"),
                            "node_id": mn.id,
                            "description_en": f"Figure caption shares {ov:.0%} 4-gram overlap with adjacent body paragraph.",
                            "description_zh": f"配图图注与紧邻正文段落的连续四词重合率达 {ov:.0%}，读者会连续读到两遍相同解释。",
                            "fix_hint_en": "Keep visual encodings and visible conditional takeaway in the caption; move mechanistic explanation to the body.",
                            "fix_hint_zh": "图注聚焦视觉图例与可见对比结论，把原理解释留给正文段落。",
                        })
                        break

    # Detect sibling-figure caption asymmetry (e.g., Fig 4 expanded to 67 words while Figs 5-6 left at 13 words!)
    for sec_title, sec_figs in figs_by_section.items():
        if len(sec_figs) < 2:
            continue
        edited_long = [item for item in sec_figs if item[2] and item[1] >= 40]
        untouched_stub = [item for item in sec_figs if not item[2] and 0 < item[1] <= 20]
        if edited_long and untouched_stub:
            max_wc = max(item[1] for item in edited_long)
            for stub_node, stub_wc, _ in untouched_stub:
                if max_wc >= stub_wc * 2.5:
                    seams.append({
                        "seam_type": "sibling_figure_caption_asymmetry",
                        "origin": "edit_introduced",
                        "severity": "high",
                        "section_title": sec_title or "Figure group",
                        "node_id": stub_node.id,
                        "description_en": (
                            f"Sibling figure caption in '{sec_title}' remained a {stub_wc}-word stub while a "
                            f"peer figure in the same section was expanded to {max_wc} words."
                        ),
                        "description_zh": (
                            f"《{sec_title}》同组配图中已有图注扩写至 {max_wc} 词，但兄弟图注（{stub_node.label or stub_node.id[:8]}）仍停留在 {stub_wc} 词短句，视觉叙事严重不对称。"
                        ),
                        "fix_hint_en": "Bring all sibling figures in this experimental family to symmetric caption depth (encodings, fixed settings, and conditional takeaway).",
                        "fix_hint_zh": "将同系列兄弟图注统一补齐至对称深度（视觉编码、固定条件与可见条件结论），或共享主说明精炼长度。",
                    })

    # 4d. General cross-paragraph anaphora continuity check (same-section only + safe stemmer!)
    for pos_p in range(1, len(prose_indices)):
        cur_i = prose_indices[pos_p]
        prev_i = prose_indices[pos_p - 1]
        cur_n = merged_nodes[cur_i]
        prev_n = merged_nodes[prev_i]
        prev_orig = original_nodes[prev_i]
        if prev_n.text == prev_orig.text:
            continue
        if node_sec_map.get(cur_n.id, "") != node_sec_map.get(prev_n.id, ""):
            continue  # Never flag anaphora across different top-level sections
        prev_new_l = prev_n.text.lower()
        prev_orig_l = prev_orig.text.lower()
        for am in _ANAPHORA_RE.finditer(cur_n.text[:220]):
            noun = am.group(1).lower()
            if noun in _ANAPHORA_GENERIC:
                continue
            stem = _safe_singular_stem(noun)
            if stem not in prev_new_l and stem in prev_orig_l:
                seams.append({
                    "seam_type": "dangling_anaphora",
                    "origin": "edit_introduced",
                    "severity": "high",
                    "section_title": node_sec_map.get(cur_n.id, cur_n.title or "Cross-paragraph handoff"),
                    "node_id": cur_n.id,
                    "description_en": f"Edited prior paragraph removed referent '{noun}', but this paragraph opens with '{am.group(0)}'.",
                    "description_zh": f"上段改写删去了先行词 “{noun}”，但本段开头仍保留回指 “{am.group(0)}”，造成明显指代断裂。",
                    "fix_hint_en": f"Restore referent '{noun}' in the preceding paragraph's closing sentence or update '{am.group(0)}' here.",
                    "fix_hint_zh": f"在上段末句保留先行词 “{noun}”，或同步改写本段开头以承接上段新表述。",
                })
                break

    # 5. Thread coverage across sections
    thread_buckets: dict[str, dict[str, Any]] = {}
    for p in proposals:
        tkey, tlabel_en, tlabel_zh = THREAD_MAP.get(
            p.issue_dimension, ("flow_anti_repetition", "Cross-Section Flow", "跨节去重与前后衔接")
        )
        b = thread_buckets.setdefault(
            tkey,
            {
                "thread_id": tkey,
                "label_en": tlabel_en,
                "label_zh": tlabel_zh,
                "proposal_count": 0,
                "sections": [],
                "proposal_ids": [],
            },
        )
        b["proposal_count"] += 1
        b["proposal_ids"].append(p.id)
        for a in p.source_anchors:
            st = node_sec_map.get(a.node_id or "", p.section_title or "")
            if st and st not in b["sections"]:
                b["sections"].append(st)

    threads = sorted(thread_buckets.values(), key=lambda x: -x["proposal_count"])
    total_body_secs = len(after_secs)
    multi_sec_threads = sum(1 for t in threads if len(t["sections"]) >= 2 and t["thread_id"] != "preserved_anchors")

    seams_high = sum(1 for s in seams if s["severity"] == "high")
    seams_medium = sum(1 for s in seams if s["severity"] == "medium")
    seams_low = sum(1 for s in seams if s["severity"] == "low")
    edit_seams = [s for s in seams if s.get("origin") == "edit_introduced"]
    edit_high = sum(1 for s in edit_seams if s["severity"] == "high")

    if total_body_secs <= 1 and not seams:
        verdict = "unstructured_single_section"
        heuristic_index = None
    elif edit_high >= 1 or seams_high >= 2 or (seams_high >= 1 and seams_medium >= 3):
        verdict = "needs_stitching"
        heuristic_index = max(30, 100 - 14 * seams_high - 8 * seams_medium - 4 * seams_low)
    elif seams_high > 0 or seams_medium > 0:
        verdict = "minor_seams"
        heuristic_index = max(30, 100 - 14 * seams_high - 8 * seams_medium - 4 * seams_low)
    else:
        verdict = "coherent"
        heuristic_index = max(30, 100 - 4 * seams_low)

    bm_m = before_prof["metrics"]
    am_m = after_prof["metrics"]
    comparison = {
        "intro_words_before": bm_m["intro_total_words"],
        "intro_words_after": am_m["intro_total_words"],
        "first_tension_offset_before": bm_m["first_tension_word_offset"],
        "first_tension_offset_after": am_m["first_tension_word_offset"],
        "tension_per_1k_before": bm_m["tension_per_1k_words"],
        "tension_per_1k_after": am_m["tension_per_1k_words"],
        "section_bridge_rate_before": bm_m["section_bridge_rate_pct"],
        "section_bridge_rate_after": am_m["section_bridge_rate_pct"],
        "hedges_before": before_hedges,
        "hedges_after": after_hedges,
        "repetition_pairs_before": before_reps,
        "repetition_pairs_after": after_reps,
        "long_sentence_pct_before": bm_m["long_sentence_pct"],
        "long_sentence_pct_after": am_m["long_sentence_pct"],
        "act_curve_before": [a["tension_per_1k"] for a in before_prof["act_tension_curve"]],
        "act_curve_after": [a["tension_per_1k"] for a in after_prof["act_tension_curve"]],
        "dependency_edges_count": len(dependencies),
        "sections_count": total_body_secs,
        "multi_section_threads": multi_sec_threads,
    }

    if verdict == "unstructured_single_section":
        summary_en = (
            "Fewer than 2 top-level sections were detected; cross-section handoff checks could not run "
            "(no heuristic continuity score emitted)."
        )
        summary_zh = "未检出 2 个及以上正文顶级章节，无法执行跨节衔接检查（不输出虚假连贯分）。"
    else:
        summary_en = (
            f"Merged continuity audit ({verdict}): {total_body_secs} main-body sections, "
            f"{multi_sec_threads} cross-section edit threads, {len(dependencies)} dependency edges, "
            f"{len(seams)} seams ({len(edit_seams)} edit-introduced, {len(seams) - len(edit_seams)} pre-existing; "
            f"{seams_high} high / {seams_medium} medium / {seams_low} low; {cold_transitions} cold handoffs). "
            f"Posture fillers {before_hedges}->{after_hedges}, repetition pairs {before_reps}->{after_reps}."
        )
        summary_zh = (
            f"合并全稿连贯性核查（{verdict}）：识别 {total_body_secs} 个正文主节，{multi_sec_threads} 条跨节优化主线，"
            f"{len(dependencies)} 条显式依赖，检出 {len(seams)} 处接缝（改写引入 {len(edit_seams)} / 原稿已有 {len(seams) - len(edit_seams)}；"
            f"高 {seams_high} / 中 {seams_medium} / 低 {seams_low}；冷启动跨节 {cold_transitions} 处）；"
            f"防御套话 {before_hedges}→{after_hedges}，跨段重复 {before_reps}→{after_reps}。"
        )

    return {
        "evidence_source": "computed",
        "coherence_verdict": verdict,
        "coherence_score_pct": heuristic_index,
        "seam_counts": {
            "high": seams_high,
            "medium": seams_medium,
            "low": seams_low,
            "total": len(seams),
            "edit_introduced": len(edit_seams),
            "pre_existing": len(seams) - len(edit_seams),
        },
        "summary_en": summary_en,
        "summary_zh": summary_zh,
        "before_vs_after_continuity": comparison,
        "threads": threads,
        "seams": seams,
        "charter": charter or {},
        "ai_thread_audits": [],
        "stitch_proposals_added": 0,
    }
