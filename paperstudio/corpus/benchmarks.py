"""Offline editorial standards. Loading needs only the packaged JSON, never PDFs."""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
from typing import Any

Record = dict[str, Any]
ALIASES = {
    "theory": (
        "math",
        "statistics",
        "probability",
        "information_theory",
        "theoretical",
        "理论",
    ),
    "architecture_mechanism": (
        "architecture",
        "mechanism",
        "systems",
        "system",
        "架构",
        "机制",
    ),
    "generative_vision": (
        "generative",
        "vision",
        "cv",
        "multimodal",
        "diffusion",
        "生成",
        "视觉",
    ),
    "llm_rl_empirical": (
        "empirical",
        "algorithm",
        "llm",
        "rl",
        "nlp",
        "reinforcement_learning",
        "实证",
    ),
}
SLOTS = {
    "context_setup": "背景",
    "curiosity_tension": "冲突",
    "core_idea_mechanism": "机制",
    "contributions_results": "结果",
    "roadmap_org": "导览",
    "inline_related_work": "相关工作",
}
CALIBRATION = {
    "overall": "按主要疑问选同类稿。先看读者在哪一步失去判断依据，再查对应分布。混合型稿件逐节选择最相关的检查。",
    "theory": "先给最小反例，指出哪个量词或假设挡住自然猜想。定理后说明移除该条件的后果。若一行反例更精确，可省图。",
    "architecture_mechanism": "画清基线与新机制共享的路径，只突出改变的操作。注明张量形状、复杂度和资源约束，用等预算消融隔离机制。",
    "generative_vision": "先固定输入、采样预算与显示尺度，再并排对照。图注说明样本选择，补一个失败例，并用总体指标核查视觉印象。",
    "llm_rl_empirical": "把竞争解释写成可区分的预测。对齐数据、训练和推理预算，报告重复试验的波动，检查结论是否依赖评分器或任务选择。",
}
PLAYBOOK = {
    "abstract": "摘要先交代任务、旧办法的具体代价与发现。写出最有区分力的证据和适用条件，让读者知道何处仍需解释。",
    "introduction": "引言先给合理预期，再给使它失效的观察，最后提出可回答的问题。陌生术语推迟到它能解释这项落差时。",
    "problem_example": "问题或算例只改变一个条件。先让读者预测两种方案各会怎样，再展示分歧。把例子中的量逐一接到正式记号。",
    "method_theorem": "方法或定理开头接回分歧，交代为什么需要这一步。先写要控制的量，再给核心式或命题，紧接一句可检验的推论。",
    "proof_experiments": "证明或实验逐项排除竞争解释。每节开头两句说清上一步已知什么、仍缺哪项判断。节末指出证据排除了什么、还有什么未决。",
    "limits": "结尾回到最初预测，分别写出已支持、仅推测和失效的条件。提供能推翻解释的反例或后续测试，证据已充分就停止铺悬念。",
}
INTRO_KEYS = (
    "intro_total_words",
    "intro_share_pct",
    "intro_paragraph_count",
    "intro_avg_para_words",
    "first_tension_word_offset",
    "first_tension_intro_pct",
    "first_visual_ref_word_offset",
)
VISUAL_KEYS = (
    "fig1_page",
    "fig1_width_pct",
    "fig1_area_pct",
    "avg_fig_area_pct",
    "main_body_figures",
    "main_body_tables",
    "words_per_figure",
    "pages_per_figure",
    "max_visual_drought_pages",
    "caption_words_median",
)
RHYTHM_KEYS = (
    "equation_count_main",
    "equation_pre_motivation_pct",
    "short_punch_sentence_pct",
    "long_sentence_pct",
    "sentence_length_cv",
)
PULL_KEYS = (
    "section_bridge_rate_pct",
    "tension_per_1k_words",
    "explicit_questions_main",
)


@lru_cache(maxsize=1)
def _data() -> Record:
    path = files(__package__).joinpath("data", "best_paper_empirical_laws.json")
    result = json.loads(path.read_bytes())
    if result["schema_version"] != "1.0":
        raise ValueError("Unsupported benchmark schema")
    return result


def load_empirical_benchmarks() -> Record:
    """Return an independent copy, so UI annotations cannot mutate the standard."""
    return deepcopy(_data())


def map_paper_type_to_group(paper_type: str) -> str:
    key = (paper_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    return next(
        (g for g, names in ALIASES.items() if key == g or key in names), "overall"
    )


def get_benchmark_group(paper_type: str = "overall") -> Record:
    return deepcopy(_data()["groups"][map_paper_type_to_group(paper_type)])


get_benchmark_for_paper_type = get_benchmark_group


def get_empirical_core_laws() -> list[Record]:
    return deepcopy(_data()["core_laws"])


def _standard(data: Record, paper_type: str) -> Record:
    key = map_paper_type_to_group(paper_type)
    groups = data["groups"]
    g = groups[key]
    m = g["metrics"]

    def subset(keys: tuple[str, ...]) -> Record:
        return {k: m[k] for k in keys}

    return {
        "sample_summary": {
            "total_pdfs_measured": data["provenance"]["total_pdfs_measured"],
            "discipline_breakdown": {k: groups[k]["n"] for k in ALIASES},
            "group": key,
            "label_zh": g["label_zh"],
            "n": g["n"],
            "scope_zh": "双重核验的经典与获奖论文。区间为篇级第 25 至 75 百分位。仅用作复读线索，不能预测录用或替代科学论证。",
        },
        "curiosity_pull_playbook": {
            **PLAYBOOK,
            **subset(PULL_KEYS),
            "act_tension_curve": g["act_tension_curve"],
        },
        "intro_architecture_standard": {
            **subset(INTRO_KEYS),
            "intro_slots_pct": g["intro_slots_pct"],
            "action_zh": "按每句主要功能计词。首次冲突从引言首词按零计数。相关工作只留下能改变读者预期的比较。",
        },
        "visual_layout_standard": {
            **subset(VISUAL_KEYS),
            "rates": g["rates"],
            "action_zh": "首图比例分母为全组。最长无图表页数超过同类上四分位时检查回读成本。图注写对象、对照、读法和结论。纯理论能用命题或反例讲清时可省图。",
        },
        "formula_and_sentence_standard": {
            **subset(RHYTHM_KEYS),
            "action_zh": "编号公式前 250 个正文字符查动机。短句≤12词，长句≥35词。保留量词、否定与条件范围。",
        },
        "core_laws": data["core_laws"],
        "discipline_calibration": {
            "group": key,
            "guidance_zh": CALIBRATION[key],
            "body": subset(("main_body_words", "main_body_pages")),
        },
    }


def get_reusable_writing_standard(paper_type: str = "overall") -> Record:
    """Self-contained playbook with metric distributions and group-specific advice."""
    return deepcopy(_standard(_data(), paper_type))


def _number(x: float | None) -> str:
    return "缺测" if x is None else f"{x:.2f}".rstrip("0").rstrip(".")


def _band(g: Record, k: str) -> str:
    m = g["metrics"][k]
    return f"{_number(m['q25'])}–{_number(m['q75'])}{m['unit']}" if m["n"] else "缺测"


def _curve(g: Record) -> str:
    return " / ".join(
        _number(a["median_tension_per_1k"]) for a in g["act_tension_curve"]
    )


def _slots(g: Record) -> str:
    return "、".join(
        f"{name} {_number(g['intro_slots_pct'][k])}%" for k, name in SLOTS.items()
    )


def format_benchmark_prompt_brief(paper_type: str = "overall") -> str:
    g = get_benchmark_group(paper_type)
    return (
        f"{g['label_zh']}参考样本 n={g['n']}。中间 50% 的完整引言为 {_band(g, 'intro_total_words')}，"
        f"占正文 {_band(g, 'intro_share_pct')}。首次冲突在引言的 {_band(g, 'first_tension_intro_pct')}。"
        f"各段每千词张力标记中位数为 {_curve(g)}。首图在前两页的比例为 {g['rates']['pct_fig1_page1_or_2']:.2f}%。仅作复读提示。"
    )


def _prompt(data: Record, paper_type: str) -> str:
    key = map_paper_type_to_group(paper_type)
    g = data["groups"][key]
    r = g["rates"]
    m = g["metrics"]

    def b(k: str) -> str:
        return _band(g, k)

    stages = "\n".join(f"{j}. {t}" for j, t in enumerate(PLAYBOOK.values(), 1))
    return f"""论文审改标准｜{g["label_zh"]} n={g["n"]}，来自 {data["groups"]["overall"]["n"]} 篇双重核验的经典与获奖论文。区间为篇级中间 50%，缺测不补零。优先保证科学含义和证据可追溯。
先沿着同一个可检验的问题通读全文，再逐句检查。
{stages}
按正文词数五等分，每千词问题或转折标记的组内中位数依次为 {_curve(g)}。全篇密度 {b("tension_per_1k_words")}，节首衔接率 {b("section_bridge_rate_pct")}。遇到低谷，检查读者能否说出下一步为何必要。禁止靠添加问号、however 或空泛预告凑数。
完整引言 {b("intro_total_words")}，占正文 {b("intro_share_pct")}，首次冲突从零起算约 {b("first_tension_word_offset")}，即引言的 {b("first_tension_intro_pct")}（有效 n={m["first_tension_word_offset"]["n"]}）。按主要功能分句计词，六项归一化中位数为{_slots(g)}。合并功能重复的句子，保留必要定义。中文稿优先对照比例。
首图页码中位数 {_number(m["fig1_page"]["median"])}，全组首页 {r["pct_fig1_page1"]:.2f}%，前两页 {r["pct_fig1_page1_or_2"]:.2f}%，与引言同页或被其引用 {r["pct_fig1_in_intro"]:.2f}%。可测首图占页宽 {b("fig1_width_pct")}、页面积 {b("fig1_area_pct")}。每图 {b("words_per_figure")}，最长连续无图表 {b("max_visual_drought_pages")}。图注 {b("caption_words_median")}，独立写清对象、对照、读法和有条件的结论。纯理论可用反例代图。
编号公式前 250 字符的动机信号率 {b("equation_pre_motivation_pct")}。≤12 词短句占 {b("short_punch_sentence_pct")}，≥35 词长句占 {b("long_sentence_pct")}，句长变异系数 {b("sentence_length_cv")}。用短句落结论，条件不可拆散。
{CALIBRATION[key]}
输出时逐项给出原文位置、读者卡点、最小修改与核验办法。区分观测和解释。不得改变数值、比较方向、引用归属、量词及适用条件。缺证据就指出缺口，避免把样本频率当评分线。"""


def format_reusable_standard_prompt(paper_type: str = "overall") -> str:
    """Prompt-sized constitution, without per-paper lookups or model calls."""
    return _prompt(_data(), paper_type)


def render_handbook(data: Record) -> str:
    """Generate the portable Chinese edition from the same snapshot as the API."""
    groups = data["groups"]
    g = groups["overall"]
    prov = data["provenance"]
    labels = [
        "摘要",
        "引言",
        "问题与最小算例",
        "方法与定理",
        "证明与实验",
        "边界与收束",
    ]
    lines = [
        "# 好论文写作与审改手册",
        "",
        f"基于 {g['n']} 篇双重核验的经典与获奖论文。另有 {len(prov['excluded_non_curated_ids'])} 篇未通过同一策展标准，已排除。每篇只进入一个学科组。",
        "",
        "**先做一次盲读。** 遮住方法名，写下读者此刻相信什么、哪条观察动摇它、接下来哪项检验可以改变判断。回答不出来时，先修复这个断点。",
        "",
        "## 一条问题线贯穿全文",
        "",
    ]
    for label, t in zip(labels, PLAYBOOK.values(), strict=True):
        lines.append(f"- **{label}**　{t}")
    lines += [
        "",
        "可直接套用的节间衔接句形如下。",
        "",
        "> 上一节在〔条件〕下得到〔结果〕。但〔另一解释〕也能产生该结果。固定〔混杂因素〕后，两种解释对〔可观察量〕的预测不同，因此本节检验〔预测〕。",
        "",
        "只填入稿件已有的证据。若尚无区分性实验，将它列为待验证问题。",
        "",
        "## 按研究问题选择参照",
        "",
        "下表区间为篇级第 25 至 75 百分位。首图比例按全组计算，五段按词数均分，数值为各段每千词张力标记的中位数。实际章节与五段不必一一对应。",
        "",
        "| 组别 | 篇数 | 完整引言 | 首次冲突相对位置 | 首图在前两页 | 五段密度 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for row in groups.values():
        lines.append(
            f"| {row['label_zh']} | {row['n']} | {_band(row, 'intro_total_words')} | {_band(row, 'first_tension_intro_pct')} | {row['rates']['pct_fig1_page1_or_2']:.2f}% | {_curve(row)} |"
        )
    lines.append("")
    for key in ALIASES:
        lines.append(f"- **{groups[key]['label_zh']}**　{CALIBRATION[key]}")
    lines += ["", "## 六条写作规律", ""]
    for j, law in enumerate(data["core_laws"], 1):
        example = "。".join(
            f"{p['id']}《{p['title']}》{p['metric_fact_zh']}"
            for p in law["exemplar_proofs"][:2]
        )
        lines.extend(
            [
                f"### {j}. {law['title_zh']}",
                "",
                law["mechanism_zh"],
                "",
                f"- **样本观察**　{law['headline_stat']}。",
                f"- **实例**　{example}。",
                f"- **例外**　{law['when_to_break_law_zh']}",
                "",
            ]
        )
    lines += [
        "## 逐项复核表",
        "",
        f"完整引言按句子主要功能分配词数。全样本的六项参考份额为{_slots(g)}。份额受分类顺序影响，四舍五入后总和可能略有偏差。",
        "",
        "首图按图注实际页码计。"
        + "，".join(
            f"{label} {g['rates'][k]:.2f}%"
            for k, label in (
                ("pct_fig1_page1", "首页"),
                ("pct_fig1_page1_or_2", "前两页"),
                ("pct_fig1_in_intro", "与引言同页或被引用"),
            )
        )
        + "。",
        "",
        "| 项目 | 有效篇数 | 中位数 | 中间 50% |",
        "|---|---:|---:|---:|",
    ]
    for k, m in g["metrics"].items():
        lines.append(
            f"| {m['label_zh']} | {m['n']} | {_number(m['median'])} | {_band(g, k)} |"
        )
    lines += [
        "",
        "## 一次审改如何交付",
        "",
        "逐项记录「原文位置 → 读者此时能判断什么 → 还缺什么 → 最小修改 → 如何复核」。先修主问题和证据，再调段落和图表，最后检查每句话。保留解释得通的偏离，并写明原因。",
        "",
        "## 测量口径与边界",
        "",
        data["method"]["summary_zh"],
        "",
    ]
    lines.extend("- " + s for s in data["method"]["caveats_zh"])
    lines += [
        "",
        f"测量时间 {prov['measured_at']}，PyMuPDF {prov['pymupdf_version']}。逐篇数值、版本和 SHA-256 见 paperstudio/corpus/data/best_paper_empirical_laws.json。运行 python scripts/measure_best_paper_laws.py 可从对应缓存重建本手册。",
        "",
    ]
    return "\n".join(lines)
