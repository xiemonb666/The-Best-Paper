"""Evidence-linked editorial principles. Counts describe overlapping tag groups."""

from __future__ import annotations

from typing import Any

from .store import ExemplarCorpus

ISSUE_TAGS = {
    "curiosity_tension": ["missing_expectation_gap", "paradox_motivation", "flat_opening", "competing_explanations"],
    "formula_clarity": ["unmotivated_equation", "unmotivated_definition", "proof_intuition_sketch",
                        "notation_alignment", "equation_decomposition"],
    "figure_visual": ["visual_hierarchy", "figure_caption_self_contained", "figure_before_formalism",
                      "clear_pipeline_diagram", "table_exposes_blind_spot", "diagnostic_synthetic_task"],
    "memory_anchor": ["memorability_anchor", "counterexample_design", "concrete_example_opening"],
    "over_defense": ["defensive_hedging", "honest_rate_and_scope", "exemplary_limitations"],
    "repetition_bloat": ["concept_reduction", "simplification_over_heavy_machinery", "unifying_lens"],
    "prose_clarity": ["jargon_pileup", "terminology_disambiguation", "unify_prior_methods", "explicit_regime_enumeration"],
    "citation_rigor": ["honest_prior_history", "honest_baseline_comparison", "honest_negative_result",
                       "proxy_vs_real_metric", "component_ablation_discipline"],
    "keep_strength": ["quiet_theoretical_clarity", "falsifiable_hypothesis", "converging_evidence_lines",
                      "equation_diff_against_baseline", "isolating_missing_variable"],
}

# Editorial interpretations, kept separate from observed examples and counts.
_PRINCIPLES = {
    "curiosity_tension": ("把一个可检验的预期与改变它的观察并列。", "没有相反证据时，直接提出未解的问题。"),
    "formula_clarity": ("先提出比较量，再拆解主导项，用特例检查。", "特例不能替代一般证明，保留量词和适用域。"),
    "figure_visual": ("在首次比较处展示同尺度的对照，让图注说明观察方法。", "示意图不能充当测量，异尺度比较要明确标出。"),
    "memory_anchor": ("用最小实例让读者复现机制的关键一步。", "说明类比失效的条件，避免把它当作因果证据。"),
    "over_defense": ("用紧邻主张的成立条件替换泛泛自评。", "不能删去负结果、必要假设或外推限制。"),
    "repetition_bloat": ("集中定义共同机制，后文只展开新变量。", "隔节回顾若能恢复必要前提，应保留短提示。"),
    "prose_clarity": ("按共同问题和分歧轴组织方法，每个术语标明对象。", "不要把不同任务或假设下的结论合并。"),
    "citation_rigor": ("把来源、对照、单位和分母贴近所支持的判断。", "代理指标不能直接支撑真实部署收益。"),
    "keep_strength": ("保留能让读者独立检验关键变化的对照或推理。", "表达简洁仍需核对证据与假设。"),
}

_TYPES = {
    "theory": "指出证明瓶颈、关键不等式及使其紧致的边界情形。",
    "architecture": "并排标出基线和新组件的数据路径，用消融区分贡献。",
    "mechanism": "列出竞争解释，并给出可区分它们的干预和预测。",
    "algorithm": "对照更新前后的步骤、保持量和计算代价。",
    "empirical": "明确样本单位、随机种子、误差范围与反例。",
    "systems": "把瓶颈指标与同硬件、同负载下的端到端测量对应起来。",
}


def synthesize_corpus_principles(corpus: ExemplarCorpus | None = None) -> dict[str, Any]:
    records = sorted((e for e in (corpus or ExemplarCorpus()).list_all()
                      if e.tier == "curated_v4" and e.status == "dual_verified"), key=lambda e: e.id)
    dimensions = {}
    for name, tags in ISSUE_TAGS.items():
        matches = [e for e in records if set(tags).intersection(e.bottleneck_tags)]
        law, boundary = _PRINCIPLES[name]
        dimensions[name] = {
            "count": len(matches), "exemplar_ids": [e.id for e in matches],
            "transferable_law": law if matches else "", "failure_boundary": boundary if matches else "",
            "examples": [{"id": e.id, "transferable_move": e.transferable_move, "when_it_fails": e.when_it_fails}
                         for e in matches[:2]],
        }
    types = {}
    for name, guidance in _TYPES.items():
        ids = [e.id for e in records if name in e.paper_types]
        types[name] = {"count": len(ids), "exemplar_ids": ids, "adaptation": guidance if ids else ""}
    return {"total_exemplars": len(records), "dimensions": dimensions, "paper_type_adaptations": types}
