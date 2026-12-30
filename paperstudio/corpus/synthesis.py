"""Evidence-linked editorial principles (v7.1 — bilingual + canonical v7 dimensions)."""

from __future__ import annotations

from typing import Any

from .store import ExemplarCorpus, get_default_corpus

# Canonical v7 dimensions + legacy aliases mapped to exemplar bottleneck tags
ISSUE_TAGS: dict[str, list[str]] = {
    "curiosity_tension": ["missing_expectation_gap", "paradox_motivation", "flat_opening", "competing_explanations"],
    "macro_architecture": ["missing_expectation_gap", "paradox_motivation", "competing_explanations", "concept_reduction"],
    "formula_math": ["unmotivated_equation", "unmotivated_definition", "proof_intuition_sketch",
                     "notation_alignment", "equation_decomposition"],
    "formula_clarity": ["unmotivated_equation", "unmotivated_definition", "proof_intuition_sketch",
                        "notation_alignment", "equation_decomposition"],
    "visual_figure": ["visual_hierarchy", "figure_caption_self_contained", "figure_before_formalism",
                      "clear_pipeline_diagram", "table_exposes_blind_spot", "diagnostic_synthetic_task"],
    "figure_visual": ["visual_hierarchy", "figure_caption_self_contained", "figure_before_formalism",
                      "clear_pipeline_diagram", "table_exposes_blind_spot", "diagnostic_synthetic_task"],
    "memory_anchor": ["memorability_anchor", "counterexample_design", "concrete_example_opening"],
    "anti_defense": ["defensive_hedging", "honest_rate_and_scope", "exemplary_limitations"],
    "over_defense": ["defensive_hedging", "honest_rate_and_scope", "exemplary_limitations"],
    "coherence_flow": ["concept_reduction", "simplification_over_heavy_machinery", "unifying_lens",
                       "unify_prior_methods", "explicit_regime_enumeration"],
    "repetition_bloat": ["concept_reduction", "simplification_over_heavy_machinery", "unifying_lens"],
    "clarity_expression": ["jargon_pileup", "terminology_disambiguation", "unify_prior_methods",
                           "explicit_regime_enumeration"],
    "prose_clarity": ["jargon_pileup", "terminology_disambiguation", "unify_prior_methods",
                      "explicit_regime_enumeration"],
    "citation_bib": ["honest_prior_history", "honest_baseline_comparison", "honest_negative_result"],
    "scientific_rigor": ["honest_prior_history", "honest_baseline_comparison", "honest_negative_result",
                         "proxy_vs_real_metric", "component_ablation_discipline"],
    "citation_rigor": ["honest_prior_history", "honest_baseline_comparison", "honest_negative_result",
                       "proxy_vs_real_metric", "component_ablation_discipline"],
    "keep_strength": ["quiet_theoretical_clarity", "falsifiable_hypothesis", "converging_evidence_lines",
                      "equation_diff_against_baseline", "isolating_missing_variable"],
}

_CANONICAL_SYNTHESIS_DIMS = (
    "curiosity_tension",
    "macro_architecture",
    "formula_math",
    "visual_figure",
    "anti_defense",
    "coherence_flow",
    "clarity_expression",
    "scientific_rigor",
    "keep_strength",
)

# Editorial interpretations (English-first + Chinese UI labels), separate from observed counts.
_PRINCIPLES: dict[str, tuple[str, str, str, str]] = {
    "curiosity_tension": (
        "Juxtapose a justified expectation with the verified observation or obstruction that overturns it.",
        "When no genuine paradox exists, state the concrete unresolved barrier directly.",
        "把一个可检验的预期与改变它的观察并列。",
        "没有相反证据时，直接提出未解的问题。",
    ),
    "macro_architecture": (
        "Organize sections as an elimination ladder from minimal generating principle to decisive evidence.",
        "Never reorder theorems or proofs in a way that breaks forward dependency chains.",
        "把章节组织成从最小生成原语到决定性证据的排除阶梯。",
        "重排章节时绝不可破坏前向定义与定理依赖链。",
    ),
    "formula_math": (
        "State what quantity is controlled before the formula, unpack the dominant term, and check a limiting case.",
        "A special case never substitutes for the general theorem; keep quantifiers and domains intact.",
        "先提出比较量，再拆解主导项，用特例检查。",
        "特例不能替代一般证明，保留量词和适用域。",
    ),
    "visual_figure": (
        "Present matched-scale comparisons at first need and write self-contained captions covering visual encodings.",
        "Schematics are not measurements; keep sibling experimental figures at symmetric caption depth.",
        "在首次比较处展示同尺度的对照，让图注说明观察方法。",
        "示意图不能充当测量，同组兄弟图表须保持对称信息深度。",
    ),
    "anti_defense": (
        "Replace posture disclaimers with concrete validity conditions placed directly next to each claim.",
        "Never strip genuine epistemic priority qualifiers ('to the best of our knowledge') or negative results.",
        "用紧邻主张的成立条件替换泛泛自评。",
        "不能删去优先性限定、负结果、必要假设或外推限制。",
    ),
    "coherence_flow": (
        "Define each shared mechanism once and propagate uniform voice and terminology across sections.",
        "Preserve short reminder pointers across distant sections when needed to restore premises.",
        "集中定义共同机制，后文只展开新变量并保持全稿声线统一。",
        "隔节回顾若能恢复必要前提，应保留短提示。",
    ),
    "clarity_expression": (
        "Group related work along challenged assumptions and bind every symbol to one unambiguous referent.",
        "Never merge results measured under incompatible tasks, budgets, or assumptions.",
        "按共同问题和分歧轴组织方法，每个术语标明对象。",
        "不要把不同任务或假设下的结论合并。",
    ),
    "scientific_rigor": (
        "Attach citations, baselines, units, denominators, and uncertainty directly to every quantitative claim.",
        "Proxy metrics cannot substantiate deployment gains; flag internal contradictions rather than polishing them.",
        "把来源、对照、单位和分母贴近所支持的判断。",
        "代理指标不能直接支撑真实部署收益；发现原稿矛盾必须如实标出。",
    ),
    "keep_strength": (
        "Preserve crisp author prose, worked examples, and sharp comparisons that already let peers verify the mechanism.",
        "Even concise passages require checking that stated assumptions match tables and theorems.",
        "保留能让读者独立检验关键变化的对照或推理。",
        "表达简洁仍需核对证据与假设。",
    ),
}

_TYPES: dict[str, tuple[str, str]] = {
    "theory": (
        "Pinpoint the proof obstruction, exact inequality, and tight boundary regime where hypotheses fail.",
        "指出证明瓶颈、关键不等式及使其紧致的边界情形。",
    ),
    "architecture": (
        "Trace baseline vs. modified data paths side by side and isolate contributions with matched-budget ablations.",
        "并排标出基线和新组件的数据路径，用消融区分贡献。",
    ),
    "mechanism": (
        "List competing explanations and pair them with discriminating interventions and diverging predictions.",
        "列出竞争解释，并给出可区分它们的干预和预测。",
    ),
    "algorithm": (
        "Contrast before/after update steps, preserved invariants, and wall-clock/memory overhead.",
        "对照更新前后的步骤、保持量和计算代价。",
    ),
    "empirical": (
        "Report sample denominators, random seeds, uncertainty intervals, and counterexamples explicitly.",
        "明确样本单位、随机种子、误差范围与反例。",
    ),
    "systems": (
        "Map hardware bottlenecks directly to end-to-end latency/throughput under identical GPU and batch settings.",
        "把瓶颈指标与同硬件、同负载下的端到端测量对应起来。",
    ),
    "nature_science_ai4s": (
        "Anchor physical symmetries, scales, and conservation laws; distinguish same-grid accuracy from zero-shot transfer.",
        "锚定物理对称性、尺度与守恒量；区分同网格精度与跨网格零样本迁移。",
    ),
}


def synthesize_corpus_principles(corpus: ExemplarCorpus | None = None, *, lang: str = "en") -> dict[str, Any]:
    active_corpus = corpus if corpus is not None else get_default_corpus()
    records = sorted(
        (e for e in active_corpus.list_all() if e.tier == "curated_v4" and e.status == "dual_verified"),
        key=lambda e: e.id,
    )
    tag_index: dict[str, list[Any]] = {}
    type_index: dict[str, list[str]] = {}
    for rec in records:
        for t in rec.bottleneck_tags:
            tag_index.setdefault(t, []).append(rec)
        for pt in rec.paper_types:
            type_index.setdefault(pt, []).append(rec.id)

    dimensions: dict[str, Any] = {}
    for name in _CANONICAL_SYNTHESIS_DIMS:
        tags = ISSUE_TAGS[name]
        seen_ids: set[str] = set()
        matches = []
        for t in tags:
            for rec in tag_index.get(t, ()):
                if rec.id not in seen_ids:
                    seen_ids.add(rec.id)
                    matches.append(rec)
        matches.sort(key=lambda e: e.id)
        law_en, bound_en, law_zh, bound_zh = _PRINCIPLES[name]
        dimensions[name] = {
            "count": len(matches),
            "exemplar_ids": [e.id for e in matches],
            "transferable_law": (law_en if lang == "en" else law_zh) if matches else "",
            "failure_boundary": (bound_en if lang == "en" else bound_zh) if matches else "",
            "transferable_law_en": law_en if matches else "",
            "failure_boundary_en": bound_en if matches else "",
            "transferable_law_zh": law_zh if matches else "",
            "failure_boundary_zh": bound_zh if matches else "",
            "examples": [
                {"id": e.id, "transferable_move": e.transferable_move, "when_it_fails": e.when_it_fails}
                for e in matches[:2]
            ],
        }
    types: dict[str, Any] = {}
    for name, (guide_en, guide_zh) in _TYPES.items():
        ids = type_index.get(name, [])
        types[name] = {
            "count": len(ids),
            "exemplar_ids": ids,
            "adaptation": (guide_en if lang == "en" else guide_zh) if ids else "",
            "adaptation_en": guide_en if ids else "",
            "adaptation_zh": guide_zh if ids else "",
        }
    return {"total_exemplars": len(records), "dimensions": dimensions, "paper_type_adaptations": types}
