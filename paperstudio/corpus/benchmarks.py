"""Offline editorial standards. Loading needs only the packaged JSON, never PDFs."""

from __future__ import annotations

import json
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
from typing import Any

Record = dict[str, Any]
ALIASES = {
    "nature_science_ai4s": (
        "ai_for_science",
        "nature",
        "science",
        "nature_science",
        "ai4science",
        "ai4s",
        "自然科学",
    ),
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
    "nature_science_ai4s": "先说明科学对象和判断标准。若方法后置，结果段仍应交代对照、样本和评价单位。区分模拟、观测与独立验证。",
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


_CRAFT_RULES: list[dict[str, str]] = [
    {
        "id": "C01_title",
        "name_zh": "1. 标题精准命名与承诺边界",
        "rule_zh": "把核心机制/对象放进标题并准确限定适用场景。绝不用空泛大词透支正文无法证明的普适性（参考 ResNet / Attention / FlashAttention）。",
    },
    {
        "id": "C02_abstract",
        "name_zh": "2. 摘要四拍紧致结构",
        "rule_zh": "摘要交代任务与代价、反差、机制与证据、适用条件。四拍可以合句，避免反复宣告同一结果。",
    },
    {
        "id": "C03_intro_slots",
        "name_zh": "3. 引言六槽位与黄金冲突落点",
        "rule_zh": "用足以形成预期的背景引出反差，先定义再使用记号。",
    },
    {
        "id": "C04_curiosity_restraint",
        "name_zh": "4. 全文好奇心牵引与问句克制",
        "rule_zh": "用意外观察或反例推动下一节。保留能改变读者判断的原有问题，勿按配额增删问句。",
    },
    {
        "id": "C05_mental_anchors",
        "name_zh": "5. 心智类比、最小反例与失效边界",
        "rule_zh": "用 1 个可手算的最小反例（如 3 区间多数投票、9 点环编码）或精准类比（如 GAN 假钞与警察）让读者午饭时三句话能复述，并显式标明类比止步之处。",
    },
    {
        "id": "C06_formula_hierarchy",
        "name_zh": "6. 公式视觉主次与先动机后特例",
        "rule_zh": "避免双层拥挤指数与过载变体（如用 K=⌈2^{cd}⌉, M=2^K 拆清层次）。关键定理/核心式前一句交代要控制的量，式后点明主导项或量词先后顺序（如明确集合在取并界前已预先固定）。简单一步算术绝不多余展开。",
    },
    {
        "id": "C07_figure_visual",
        "name_zh": "7. 配图必要性、落点尺幅与非重复自洽图注",
        "rule_zh": "图注交代线型、比较对象和可见结论。把原因留给正文，复核连续重复的短语是否必要。",
    },
    {
        "id": "C08_diction_rhythm",
        "name_zh": "8. 动词精确与长短句交替呼吸",
        "rule_zh": "长句锁定不可拆分的条件，短句落下关键转折。避免为了节奏拆散量词或否定范围。",
    },
    {
        "id": "C09_anti_defense",
        "name_zh": "9. 去防御与去 AI 腔的克制学术声线",
        "rule_zh": "删去空泛自夸（novel/SOTA）与姿态免责套话（it is worth noting / we make no claim），用紧贴主张的硬条件替代。严禁引入助教说教腔与过度解释。",
    },
    {
        "id": "C10_coherence_zero_seams",
        "name_zh": "10. 全文上下文零接缝贯穿（合并后校验）",
        "rule_zh": "任何局部改写必须检查整篇合并稿：1) 先行词与后句指代不断裂（如 such a concept）。2) 术语/符号严格先定义后使用。3) 跨节声线统一（不把引言改成问答腔却把相关工作留成专著腔）。4) 节首尾自然承接。",
    },
    {
        "id": "C11_related_work_axis",
        "name_zh": "11. 相关工作按分歧主轴归类",
        "rule_zh": "拒绝逐篇报菜名流水账，按核心假设、比较轴和未解缺口分组对照，指出本研究精确切入的分歧点。",
    },
    {
        "id": "C12_honest_limits",
        "name_zh": "12. 诚实呈现负结果、边界与收束回望",
        "rule_zh": "如 ResNet 呈现 1202 层过拟合退化、理论论文明示有限类 vs 可数类量词次序。主证明/实验结束后用 2–3 句精炼回望核心机制为何破解开篇难题，不拖泥带水。",
    },
]


def get_structural_blueprint(group: str = "overall") -> Record:
    """Per-track section budgets, placements and observed sequences."""
    return deepcopy(_data()["structural_laws"][map_paper_type_to_group(group)])


def get_360_craft_laws(group: str = "overall") -> Record:
    """Event percentages are means. Distributions retain their effective n."""
    return deepcopy(_data()["craft_laws"][map_paper_type_to_group(group)])


def format_360_benchmark_prompt_block(group: str = "overall") -> str:
    key = map_paper_type_to_group(group)
    data = _data()
    g = data["groups"][key]
    s = data["structural_laws"][key]
    c = data["craft_laws"][key]
    rw = s["related_work_placement"]

    def med(k):
        return _number(g["metrics"][k]["median"])

    return (
        f"360° 写作参照｜{g['label_zh']} n={g['n']}。以下为篇级中位数或事件比例，不能当作达标线。\n"
        f"正文 {med('main_body_pages')} 页，{med('section_count_main')} 节，首个核心节相对页次 {med('first_core_contribution_page_frac')}。"
        f"引言、独立相关工作、方法与理论、实验与结果、讨论与结论各占 {' / '.join(_number(m['median']) + '%' for m in s['section_budget_pct'].values())}。"
        f"相关工作第二节 {rw['early']:.1f}%，中置 {rw['mid']:.1f}%，后置 {rw['late']:.1f}%，引言内嵌线索 {rw['integrated_inline']:.1f}%。\n"
        f"摘要 {med('abstract_words')} 词、{med('abstract_sentences')} 句，定量线索 {c['abstract_has_quant_result_pct']:.1f}%。"
        f"显式问句 {med('explicit_questions_main')} 句。用证据推动转折。"
        f"前两页首图 {c['intro_has_teaser_fig_pct']:.1f}%，图注五词重合 {med('caption_body_overlap_pct')}%。"
        f"式前动机 {med('equation_pre_motivation_pct')}%，式后释义 {med('equation_post_unpacking_pct')}%。"
        f"局限信号 {s['explicit_limitations_pct']:.1f}%。{CALIBRATION[key]}"
    )


def _enrich_codex(data: Record) -> list[Record]:
    rules = deepcopy(_CRAFT_RULES)
    m = data["metrics"]

    def v(key, stat="median"):
        return f"{m[key][stat]:.1f}".removesuffix(".0")

    observed = {
        2: f"摘要中位 {v('abstract_sentences')} 句、{v('abstract_words')} 词，定量信号 {v('abstract_has_quant_result_pct', 'mean')}%。",
        3: f"引言中位 {v('intro_total_words')} 词，首次张力信号中位在引言的 {v('first_tension_intro_pct')}%。",
        4: f"{data['corpus']['n']} 篇正文显式问句中位 {v('explicit_questions_main')} 句，中间一半 {v('explicit_questions_main', 'q25')}–{v('explicit_questions_main', 'q75')} 句。",
        5: f"举例或类比词法信号覆盖 {v('concrete_example_or_analogy_rate_pct', 'mean')}%。",
        6: f"编号式后释义信号率中位 {v('equation_post_unpacking_pct')}%。",
        7: f"首图占页宽中位 {v('fig1_width_pct')}%，图注中位 {v('caption_words_median')} 词，五词重合率中位 {v('caption_body_overlap_pct')}%。",
        8: f"短句、长句占比中位分别为 {v('short_punch_sentence_pct')}%、{v('long_sentence_pct')}%。",
        9: f"防御套语中位每千词 {v('defensive_phrase_per_1k_words')} 次。",
        10: f"节首衔接信号率中位 {v('section_bridge_rate_pct')}%。",
        11: f"独立相关工作占正文的中位比例为 {v('related_work_share_pct')}%。",
        12: f"局限信号覆盖 {v('explicit_limitations_pct', 'mean')}%。",
    }
    for j, sentence in observed.items():
        rules[j - 1]["rule_zh"] = sentence + rules[j - 1]["rule_zh"]
    return rules


CRAFT_CODEX_12D = _enrich_codex(_data())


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
            "scope_zh": "核验过来源与版本的精选论文。区间为篇级第 25 至 75 百分位。仅用作复读线索，不能预测录用或替代科学论证。",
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
        "craft_codex_12d": _enrich_codex(data),
        "structural_laws": data["structural_laws"][key],
        "craft_laws": data["craft_laws"][key],
        "deep_craft_profiles": {
            i: p
            for i, p in data["deep_craft_profiles"].items()
            if key == "overall" or p["group"] == key
        },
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
    return f"""论文审改标准｜{g["label_zh"]} n={g["n"]}，来自 {data["groups"]["overall"]["n"]} 篇核验过来源与版本的精选论文。区间为篇级中间 50%，缺测不补零。优先保证科学含义和证据可追溯。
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


def _handbook_360(data: Record) -> list[str]:
    groups = data["groups"]
    structures = data["structural_laws"]
    keys = [*ALIASES, "overall"]
    overall = groups["overall"]
    metrics = overall["metrics"]

    def value(key, metric, stat="median"):
        return _number(groups[key]["metrics"][metric][stat])

    def table(title, columns):
        rows = [
            "",
            f"### {title}",
            "",
            "| 分组 | " + " | ".join(label for label, *_ in columns) + " |",
            "|---|" + "---:|" * len(columns),
        ]
        for key in keys:
            cells = [value(key, *args) for _, *args in columns]
            rows.append(f"| {groups[key]['label_zh']} | " + " | ".join(cells) + " |")
        return rows

    out = [
        "",
        "## 五组全文结构蓝图",
        "",
        "按研究问题找参照，再看该组如何把问题推进到证据。表内连续量为逐篇中位数，是否出现某特征按有效篇数计算比例。每篇权重相同。核心页位为核心章节在正文中的相对页次，0.25 表示约四分之一处。",
        "",
        "| 研究组 | 篇数 | 正文页 | 正文词 | 顶级节 | 核心页位 | 附录页 | 附录占全篇 % | 有附录 % |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key in keys:
        vals = [
            value(key, k)
            for k in (
                "main_body_pages",
                "main_body_words",
                "section_count_main",
                "first_core_contribution_page_frac",
                "appendix_pages",
                "appendix_ratio_pct",
            )
        ]
        out.append(
            f"| {groups[key]['label_zh']} `{key}` | {groups[key]['n']} | "
            + " | ".join(vals)
            + f" | {structures[key]['has_appendix_pct']:.2f} |"
        )
    out += table(
        "正文字数预算（%）",
        [
            (label, k)
            for label, k in zip(
                ("引言", "独立相关工作", "方法与理论", "实验与结果", "讨论与结论"),
                structures["overall"]["section_budget_pct"],
                strict=True,
            )
        ],
    )
    out += [
        "",
        "同一节兼有多项功能时按主导功能归类。五列各自取中位数，不要求相加等于 100%。先检查差得最远的一列。若方法写得长，试着标出每个定义在后文第一次改变判断的位置。找不到用途的定义才是压缩候选。",
        "",
        "### Related Work 放在哪里",
        "",
        "| 研究组 | 第二节 % | 中置 % | 后置 % | 引言内嵌线索 % | 未检出或仅方法中 % |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for key in keys:
        rw = structures[key]["related_work_placement"]
        out.append(
            "| "
            + groups[key]["label_zh"]
            + " | "
            + " | ".join(
                f"{rw[k]:.2f}"
                for k in ("early", "mid", "late", "integrated_inline", "none_methods")
            )
            + " |"
        )
    out += [
        "",
        "前置适合先划清比较对象，如 ControlNet。后置适合先让读者看懂结果，再重新评价相邻方案，如 GPT-3。中置保留方法之后、实验之前等其他独立位置。无独立节时，按引言引文或前作词表区分内嵌线索与未检出。最后一列不证明没有引用。",
        "",
        "### 五条可复用路径",
        "",
        "- **理论**　用最小反例引出假设，定义评价量，陈述主定理，再解释条件为何必要，最后分解证明。C34 的有效秩只有联系到风险时才有意义。",
        "- **架构与机制**　先在相同输入上标出旧路径的代价，画出只改变一处的机制，再用复杂度表和消融验证。M02 把串行步数和路径长度分列。",
        "- **生成与视觉**　先展示要比较的失真或控制效果，再定义表示、监督和采样协议。C12 用一条光线贯穿表示与渲染。保留相同尺度下的失败例。",
        "- **语言模型与强化学习**　先锁定样本、提示与评测协议，按能区分竞争解释的任务组织结果。C21 另设污染分析，解释哪些结果仍然可信。",
        "- **自然科学与 AI4Science**　给出科学问题、观测尺度与评价单位，用总体和关键案例交叉验证。方法后置时，结果仍须就地给出分母、基线和误差定义。",
        "",
        "### Nature / Science 与机器学习会议的结构比较",
        "",
    ]
    nature = structures["nature_science_ai4s"]
    vision = structures["generative_vision"]
    out += [
        f"自然科学关联组中，N16 与 N23 采用引言 → 结果 → 讨论 → 方法，合计 {nature['structure_archetypes']['nature_narrative_results_discussion_methods']:.2f}%。同组 GraphCast 在结果前写验证方法。AlphaFold 2 的 Nature 原文先报 CASP14 和 PDB 表现，随后解释网络，文后 Methods 再给细节。生成与视觉组采用引言 → 相关工作 → 方法 → 实验 → 结论的占 {vision['structure_archetypes']['intro_related_method_exp_conc']:.2f}%。前者让科学读者先判断现象，后者让方法读者先核查差异。两组含不同版本和研究任务，不宜将差异归因于期刊或会议。",
        "",
        "### 各组常见顺序",
        "",
        "把预备、证明和理论结果合入方法，相邻同类节合并。下列为每组前三种及篇数，全部频数可由快照的 `structural_laws` 与逐篇 `section_sequence` 核查。",
        "",
    ]
    names = dict(
        intro="引言", related="相关", method="方法", exp="实验", conc="讨论或结论"
    )

    def seq(name):
        if name.startswith("nature_"):
            return "引言 → 结果 → 讨论 → 方法"
        if name.startswith("theory_"):
            return "引言 → 预备 → 主定理 → 证明等"
        return " → ".join(
            names[x] for x in name.removesuffix("_no_separate_rw").split("_")
        )

    for key in keys:
        order = sorted(
            structures[key]["structure_archetypes"].items(), key=lambda pair: -pair[1]
        )
        out.append(
            f"- **{groups[key]['label_zh']}**　"
            + "。".join(
                f"{seq(k)}（{round(p * groups[key]['n'] / 100)} 篇，{p:.2f}%）"
                for k, p in order[:3]
            )
            + "。"
        )
    out += [
        "",
        "## 从摘要到证据",
        "",
        "摘要可按四拍复读。第一拍给出任务与旧法代价，第二拍说清哪一观察改变了预期，第三拍把机制和最强证据连起来，第四拍限定适用条件。四拍可共用一句。若删掉转折词后反差仍成立，通常无须再加一句设问。",
        "",
        f"可划定摘要的共 {metrics['abstract_words']['n']} 篇。下表中的定量和转折是词法线索。四拍是编辑建议，本次没有把每个摘要判为四拍齐全。",
    ]
    out += table(
        "摘要与引言",
        [
            ("摘要词", "abstract_words"),
            ("句数", "abstract_sentences"),
            ("定量 %", "abstract_has_quant_result_pct", "mean"),
            ("转折 %", "abstract_has_contrast_turn_pct", "mean"),
            ("前两页首图 %", "intro_has_teaser_fig_pct", "mean"),
            ("贡献列表 %", "intro_has_contribution_bullets_pct", "mean"),
            ("导览 %", "intro_has_roadmap_pct", "mean"),
        ],
    )
    out += table(
        "图表与图注",
        [
            ("图", "main_body_figures"),
            ("表", "main_body_tables"),
            ("图注词", "caption_words_median"),
            ("多面板 %", "multipanel_figure_pct"),
            ("解读信号 %", "caption_takeaway_rate_pct"),
            ("五词重合 %", "caption_body_overlap_pct"),
        ],
    )
    out += [
        "",
        f"图注先说明对象与读图方式，再指出有条件的差异。正文解释为什么以及还有什么替代解释。在有足够图注文本的 {metrics['caption_body_overlap_pct']['n']} 篇中，五词重合中位数为 {value('overall', 'caption_body_overlap_pct')}%。逐处复读长重复，保留不可替换的术语、单位和条件。",
    ]
    out += table(
        "公式和算法",
        [
            ("定理类", "theorem_env_count_main"),
            ("编号算法 %", "has_algorithm_box_pct", "mean"),
            ("编号式 / 千词", "equations_per_1k_words"),
            ("式前动机 %", "equation_pre_motivation_pct"),
            ("式后释义 %", "equation_post_unpacking_pct"),
        ],
    )
    out += [
        "",
        f"式前与式后比例来自有编号公式的 {metrics['equation_post_unpacking_pct']['n']} 篇。先说本式控制哪个量，式后用一个特例或量纲解释主导项。连续变形可以共享动机。出现 where 只能说明有释义线索，仍须检查符号和推论。",
    ]
    out += table(
        "好奇心与判断边界",
        [
            ("问句", "explicit_questions_main"),
            ("张力 / 千词", "tension_per_1k_words"),
            ("节首衔接 %", "section_bridge_rate_pct"),
            ("举例类比 %", "concrete_example_or_analogy_rate_pct", "mean"),
            ("悖论谜题 %", "paradox_or_puzzle_rate_pct", "mean"),
            ("局限 %", "explicit_limitations_pct", "mean"),
        ],
    )
    out += [
        "",
        f"显式问句中间一半为 {_band(overall, 'explicit_questions_main')}。读者能否预判下一步要检验什么，比问号数量更有用。若两个段首都在提问，先尝试让前段末尾给出一个尚不能排除的解释。",
    ]
    out += table(
        "段落与措辞（除段长外均为次 / 千词）",
        [
            ("段长词数", "para_words_median"),
            ("审慎", "hedging_per_1k_words"),
            ("防御", "defensive_phrase_per_1k_words"),
            ("宣传", "hype_claim_per_1k_words"),
            ("主动 we", "active_we_per_1k_words"),
            ("被动", "passive_voice_per_1k_words"),
        ],
    )
    out += [
        "",
        "**反防御写法**　把泛泛的免责句改成能检验的范围。例如只在固定时限比较过的模型，应把时限写到胜率旁。保留证据需要的可能性措辞，删去不改变命题的姿态词。",
        "",
        "## 逐篇精读",
        "",
        "页码指缓存 PDF 的物理页。锚点供回查，结构解释与改稿建议来自精读。",
    ]
    for i, p in data["deep_craft_profiles"].items():
        ref = "、".join(f"第 {a['page']} 页" for a in p["anchors"])
        label = i + " "
        out += [
            "",
            f"**{label}[{p['name']}]({p['source_url']})**（{ref}）　{p['structure_zh']}{p['craft_zh']}",
        ]
    out += ["", "## 十二维审改准则", ""]
    for rule in _enrich_codex(data):
        out.append(f"- **{rule['name_zh']}**　{rule['rule_zh']}")
    return out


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
        f"# {g['n']} 篇论文的 360° 结构与写作手册",
        "",
        f"原库 53 篇，新增清单 57 条中有 56 篇独立论文，再补入本地馆藏的 AlphaFold 2 期刊原文 N24，共 {g['n']} 份 SHA-256 各异的 PDF。N21 与 E50 相同，只保留 E50。N01 首页为 AlphaFold-Multimer。每篇只进入一个组。",
        "",
        "这份标准比较写作选择。自然科学组包含预印本和技术报告，按实际文稿阅读。AlphaZero 只用于核查共享算法与分游戏实验的区别，不能将其标题承诺直接移植到其他研究。",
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
    lines += _handbook_360(data)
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
        if (
            k
            in {
                "has_appendix_pct",
                "explicit_limitations_pct",
                "has_algorithm_box_pct",
                "concrete_example_or_analogy_rate_pct",
                "paradox_or_puzzle_rate_pct",
            }
            or "_has_" in k
        ):
            continue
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
