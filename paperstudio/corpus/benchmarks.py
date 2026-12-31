"""Offline editorial standards & English-First Scientific Craft Codex (v7.0).

Loading needs only the packaged JSON, never PDFs.
All core writing laws, craft rules, and LLM prompt constitutions are authored natively
in crisp academic English (English-first) to avoid translationese when elevating English
research papers for international venues. Chinese UI labels (`*_zh`) are provided strictly
for bilingual Web Studio display and never pollute English editorial prompts.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from copy import deepcopy
from functools import lru_cache
from importlib.resources import files
from typing import Any

Record = dict[str, Any]

ALIASES: dict[str, tuple[str, ...]] = {
    "nature_science_ai4s": (
        "ai_for_science",
        "ai4science",
        "ai4s",
        "nature",
        "science",
        "nature_science",
        "biology",
        "chemistry",
        "physics",
        "medicine",
        "materials",
        "weather",
        "climate",
        "protein",
        "genomics",
        "scientific_discovery",
        "自然科学",
    ),
    "theory": (
        "math",
        "mathematics",
        "statistics",
        "probability",
        "information_theory",
        "theoretical",
        "learning_theory",
        "optimization_theory",
        "理论",
    ),
    "architecture_mechanism": (
        "architecture",
        "mechanism",
        "systems",
        "system",
        "hardware",
        "efficiency",
        "attention",
        "backbone",
        "架构",
        "机制",
    ),
    "generative_vision": (
        "generative",
        "vision",
        "cv",
        "computer_vision",
        "multimodal",
        "diffusion",
        "flow_matching",
        "image",
        "video",
        "3d",
        "生成",
        "视觉",
    ),
    "llm_rl_empirical": (
        "empirical",
        "algorithm",
        "llm",
        "language",
        "rl",
        "nlp",
        "reasoning",
        "alignment",
        "reinforcement_learning",
        "实证",
    ),
}

SLOTS_EN = {
    "context_setup": "Context & Setup",
    "curiosity_tension": "Epistemic Tension",
    "core_idea_mechanism": "Core Idea & Mechanism",
    "contributions_results": "Contributions & Results",
    "roadmap_org": "Paper Roadmap",
    "inline_related_work": "Inline Related Work",
}

SLOTS = {
    "context_setup": "背景",
    "curiosity_tension": "冲突",
    "core_idea_mechanism": "机制",
    "contributions_results": "结果",
    "roadmap_org": "导览",
    "inline_related_work": "相关工作",
}

# ---------------------------------------------------------------------------
# English-First Discipline Calibration & Narrative Playbook (v7.0)
# ---------------------------------------------------------------------------

CALIBRATION_EN = {
    "nature_science_ai4s": (
        "Lead with the scientific object, measurement scale, and verification standard. "
        "When Methods follow Discussion, Results must still state controls, denominators, sample sizes, "
        "and units inline. Separate simulation, observation, and independent wet-lab or held-out validation."
    ),
    "overall": (
        "Select reference priors by primary research question AND publication format (8-10p conference vs "
        "4-6p journal vs long theory paper). Diagnose where a domain reader loses predictive footing first; "
        "treat empirical medians as sanity priors, never mechanical quotas."
    ),
    "theory": (
        "Expose the minimal obstruction or counterexample showing which quantifier or assumption blocks the "
        "naive conjecture. Immediately after each main theorem, explain which boundary breaks if a key "
        "hypothesis is relaxed. Omit decorative figures whenever a clean construction or compact table is sharper."
    ),
    "architecture_mechanism": (
        "Trace the exact path shared by the baseline and the proposed mechanism, highlighting only the single "
        "changed operation. Anchor every claim in exact complexity, tensor shapes, or hardware/memory bottlenecks, "
        "and isolate the mechanism via budget-matched ablations."
    ),
    "generative_vision": (
        "Fix inputs, sampling budgets, and visual scales before side-by-side comparisons. State sample-selection "
        "criteria in captions, show at least one honest failure mode at the same scale, and cross-check visual "
        "impressions against aggregate quantitative metrics."
    ),
    "llm_rl_empirical": (
        "Translate competing explanations into distinguishable empirical predictions. Match data, training, and "
        "inference budgets across baselines, report variance across seeds/runs, and test whether gains depend "
        "on evaluator artifacts, contamination, or task selection."
    ),
}

CALIBRATION = {
    "nature_science_ai4s": "先说明科学对象和判断标准。若方法后置，结果段仍应交代对照、样本和评价单位。区分模拟、观测与独立验证。",
    "overall": "按主要疑问与发表体裁选同类参照。先看读者在哪一步失去判断依据，再把统计先验当复查线索而非硬指标。",
    "theory": "先给最小障碍或反例，指出哪个量词或假设挡住自然猜想。定理后说明移除该条件的后果。若一行构造更精确，可省图。",
    "architecture_mechanism": "画清基线与新机制共享的路径，只突出改变的操作。注明张量形状、复杂度和资源约束，用等预算消融隔离机制。",
    "generative_vision": "先固定输入、采样预算与显示尺度，再并排对照。图注说明样本选择，补一个失败例，并用总体指标核查视觉印象。",
    "llm_rl_empirical": "把竞争解释写成可区分的预测。对齐数据、训练和推理预算，报告重复试验波动，检查结论是否依赖评分器或任务选择。",
}

PLAYBOOK_EN = {
    "abstract": (
        "State the task, the concrete cost or bottleneck of prior approaches, the surprising observation or "
        "core mechanism, the strongest verifiable evidence, and the exact scope conditions."
    ),
    "introduction": (
        "Establish a reasonable reader expectation, confront it with a verified anomaly or obstruction, and "
        "pose a sharp answerable question. Defer unfamiliar jargon until it directly resolves that gap."
    ),
    "problem_example": (
        "Construct a minimal worked example or counterexample that isolates one changing condition. Let the "
        "reader predict what fails before revealing the mechanism, then bind every informal object cleanly to formal notation."
    ),
    "method_theorem": (
        "Open by connecting back to the unresolved obstruction. State what quantity is being controlled before "
        "presenting the core equation or theorem, then immediately unpack the dominant term or limiting reduction."
    ),
    "proof_experiments": (
        "Eliminate competing explanations one step at a time. Open each section by naming what is already "
        "established and which alternative hypothesis remains open; close by stating what the evidence ruled out."
    ),
    "limits": (
        "Return to the opening question and cleanly separate what is proven, what is empirically supported, "
        "and where the mechanism breaks. Stop building suspense once the evidence settles the question."
    ),
}

PLAYBOOK = {
    "abstract": "摘要交代任务、旧办法的具体代价与发现，写出最有区分力的证据和适用条件，让读者知道何处仍需解释。",
    "introduction": "引言先给合理预期，再给使它失效的观察，最后提出可回答的问题。陌生术语推迟到它能解释这项落差时。",
    "problem_example": "问题或算例只改变一个条件。先让读者预测两种方案各会怎样，再展示分歧。把例子中的量逐一接到正式记号。",
    "method_theorem": "方法或定理开头接回分歧，交代为什么需要这一步。先写要控制的量，再给核心式或命题，紧接一句可检验的推论。",
    "proof_experiments": "证明或实验逐项排除竞争解释。每节开头说清上一步已知什么、仍缺哪项判断。节末指出证据排除了什么、还有什么未决。",
    "limits": "结尾回到最初预测，分别写出已支持、仅推测和失效的条件。提供能推翻解释的反例或后续测试，证据已充分就停止铺悬念。",
}

# ---------------------------------------------------------------------------
# v7.0 English-First Scientific Craft Codex: 7 Deep Epistemic Construction Laws
# (ZERO holdout leakage! Grounded purely in public classics: ResNet, Attention,
#  GAN, AlphaFold 2, FlashAttention, DPO, LoRA, ControlNet, Score SDE, Double Descent.)
# ---------------------------------------------------------------------------

SCIENTIFIC_CRAFT_CODEX: list[dict[str, Any]] = [
    {
        "id": "L01_promise_evidence_conservation",
        "rank": 1,
        "title_en": "1. Promise–Evidence Conservation",
        "title_zh": "1. 承诺与证据守恒律",
        "rule_en": (
            "Every claim made in the Title, Abstract, Introduction, and Conclusion must map (one-to-one or "
            "many-to-many) onto proven theorems, controlled experiments, or diagnostic ablations. Never round "
            "table figures without explicit approximation markers (~), never generalize a subset metric across "
            "untested benchmarks, and never hardcode literal section numbers (use \\ref{...})."
        ),
        "rule_zh": "标题、摘要、引言与结论里的每一项承诺，都必须与正文定理、受控实验或诊断消融完整闭环（支持多对多证据支撑）。严禁无标注四舍五入表内数值、严禁把单一数据集指标泛化至未测基准、严禁硬编码节号（必须用 \\ref{...}）。",
        "classic_anchors": ["Attention Is All You Need", "FlashAttention", "AlphaFold 2"],
    },
    {
        "id": "L02_epistemic_belief_update",
        "rank": 2,
        "title_en": "2. Epistemic Belief-Update Arc (Never Fake Conflict)",
        "title_zh": "2. 信念更新弧（绝不制造假冲突）",
        "rule_en": (
            "Pull the reader forward by staging a genuine update in belief: state what a strong domain researcher "
            "reasonably expects, present the concrete empirical anomaly or mathematical obstruction that breaks it, "
            "and deliver the resolution cleanly. When using a structural analogy (as GAN introduces the counterfeiter/police "
            "roles), distinguish clearly between the intuition set by the analogy and the extra structure established only by "
            "the formal objective and analysis. If a paper solves a clear open engineering or theoretical barrier without "
            "a paradox, state the exact bottleneck directly—never inject rhetorical question spam or artificial drama."
        ),
        "rule_zh": "用真实的认知更新牵引读者：先交代同行合理的旧预期，再亮出击穿它的实证异常或数学障碍，最后揭晓解法。使用结构类比（如 GAN 用假钞团伙与警察建立对抗角色）时，必须明确区分“类比提供的直觉”与“数学目标/分析才给出的额外结论”。若研究本身无悖论则直指真实硬障碍，严禁堆砌设问或编造假悬念。",
        "classic_anchors": ["ResNet (deeper training error paradox)", "GAN (role-setting analogy + formal minimax)", "Grokking"],
    },
    {
        "id": "L03_elimination_ladder",
        "rank": 3,
        "title_en": "3. Competing-Explanation Discrimination Ladder",
        "title_zh": "3. 竞争解释逐级区分阶梯",
        "rule_en": (
            "Structure sections and experiments to discriminate among plausible competing explanations while preserving "
            "honest uncertainty where mechanisms remain open. In ResNet, higher training error rules out overfitting as the "
            "explanation, and the authors argue normalized initialization makes vanishing gradients unlikely before "
            "proposing an optimization-difficulty hypothesis and constructive residual reformulation—without claiming a "
            "uniquely proven causal mechanism. Every section handoff should name which explanation was weakened or ruled "
            "out under stated conditions, and which uncertainty remains open."
        ),
        "rule_zh": "把章节与实验组织成逐层区分替代解释的阶梯，并在机理未完全定论时保持诚实边界（如 ResNet 用更高训练误差排除过拟合，论证归一化使梯度消失不太可能作为主因，随后提出优化困难假说与残差重参数化——并未宣称唯一锁定因果机理）。每节衔接点明在何种条件下削弱或排除了哪种解释、还剩什么未决。",
        "classic_anchors": ["ResNet", "Double Descent", "Lottery Ticket Hypothesis"],
    },
    {
        "id": "L04_conceptual_compression_exact_reduction",
        "rank": 4,
        "title_en": "4. Conceptual Compression & Exact Baseline Reduction",
        "title_zh": "4. 概念压缩与精确基线退化",
        "rule_en": (
            "Collapse redundant notation, overlapping definitions, and auxiliary modules until the minimal "
            "generating principle stands alone. Whenever possible, show the exact limiting case where the new "
            "mechanism reduces strictly to the baseline (identity shortcut F=0, LoRA B=0, ControlNet zero-conv, "
            "FlashAttention exact equivalence, DPO closed-form substitution), then ask what changes when that one "
            "degree of freedom is released. Note that comparative tradeoff tables (such as Attention's Table 1 in §4) "
            "can also follow the mechanism's clear definition (§3.2.1 Eq. 1) rather than preceding it."
        ),
        "rule_zh": "合并冗余记号与重复定义，露出最小核心原语；优先展示新机制在哪个特例下严格退化为基线（恒等映射 F=0、LoRA B=0、零卷积、FlashAttention 精确等价、DPO 变量代换），再问松开这一个自由度会带来什么。比较性权衡表（如 Attention 第 4 节 Table 1）也可放在清晰交代核心机制（第 3.2.1 节公式 1）之后，不必强求单一顺序。",
        "classic_anchors": ["Attention (§3.2.1 Eq. 1 → §4 Table 1)", "DPO", "LoRA", "ControlNet", "Score SDE"],
    },
    {
        "id": "L05_progressive_disclosure_skim_stack",
        "rank": 5,
        "title_en": "5. Progressive Disclosure & 90-Second Skim-Stack",
        "title_zh": "5. 渐进披露与 90 秒略读栈",
        "rule_en": (
            "Ensure the 90-second skim path — Title -> Abstract -> Figure 1 & Caption -> Main Comparison Table -> "
            "Section Headings -> Conclusion — stands alone as a coherent, falsifiable scientific argument. Keep "
            "main-body cognitive load lean by introducing each symbol only when needed, pairing formal equations "
            "with a crisp pre-motivation and post-limit check, and moving routine lemmas or exhaustive grids to appendices."
        ),
        "rule_zh": "确保“标题→摘要→图 1 与图注→主表→各节标题→结论”在 90 秒略读下独立构成完整论证。按认知负荷精简主文：符号随用随定义、核心式前动机后特例，将常规引理与冗长网格下沉附录。",
        "classic_anchors": ["Attention Is All You Need", "FlashAttention", "AlphaFold 2"],
    },
    {
        "id": "L06_epistemic_figure_roles",
        "rank": 6,
        "title_en": "6. Epistemic Figure Roles & Non-Redundant Captions",
        "title_zh": "6. 配图认识论角色与非重复自包含图注",
        "rule_en": (
            "Every figure or table must earn its page space by playing an irreplaceable epistemic role: phenomenon "
            "paradox, baseline-vs-mechanism diff, unified mental model, decisive ablation, or honest failure boundary. "
            "Write self-contained captions that specify visual encodings, comparison conditions, and the visible "
            "conditional takeaway—while keeping sibling figures in the same experimental family at symmetric depth "
            "and leaving mechanistic explanation to body prose so readers never read the same sentence twice."
        ),
        "rule_zh": "每张图表都必须承担不可替代的认识论角色（现象悖论 / 基线差分 / 统一心智图 / 决定性消融 / 失败边界）。图注自包含地交代视觉元素、对照条件与可见结论，同组兄弟图表保持对称信息深度，把原理解释留给正文避免逐句重复。",
        "classic_anchors": ["ResNet Fig 1", "Attention Fig 1 & Table 1", "NeRF Fig 2", "AlphaFold 2 Fig 1 & 4"],
    },
    {
        "id": "L07_restrained_subtractive_voice",
        "rank": 7,
        "title_en": "7. Restrained Author Voice, Subtractive Discipline & Honest Boundaries",
        "title_zh": "7. 克制声线、减法纪律与诚实边界",
        "rule_en": (
            "Prefer surgical subtraction over additive padding: cut posture disclaimers ('it is worth noting', "
            "'we make no claim'), chronological Related Work laundry lists (reorganize along challenged assumptions), "
            "and cross-section repetition. NEVER strip genuine epistemic priority or scope qualifiers ('to the best of "
            "our knowledge', 'does not necessarily imply') without independent verification; keep uniform author voice "
            "across adjacent paragraphs and sections, and report negative results and failure boundaries plainly."
        ),
        "rule_zh": "以做减法为先：删除空转防御套话、把报菜名式 Related Work 按分歧主轴重组、清除跨节重复；严禁在无独立证据时删除“据我们所知”等优先性/作用域限定，保持相邻段落与全稿声线统一，并诚实呈现负结果与失效边界。",
        "classic_anchors": ["ResNet (1202-layer degradation)", "GPT-3 (contamination & limitation analysis)", "CLIP"],
    },
]

# ---------------------------------------------------------------------------
# v8.0 Composable Scientific Reasoning Operations (Anti-Template Primitives)
# Selected by LLM according to manuscript evidence & diagnosed reader obstacles.
# Quiet Clarity (`direct_explanation`) is ALWAYS a valid feasible baseline.
# ---------------------------------------------------------------------------

COMPOSABLE_REASONING_OPERATORS: list[dict[str, Any]] = [
    {
        "operator_id": "OP01_constructive_baseline",
        "name": "Constructive Baseline",
        "purpose_en": "Show what a simpler construction can already represent or achieve before exposing where optimization or practice falls short.",
        "purpose_zh": "先展示更简单的构造在理论上本应达到什么能力，再呈现实践中的偏离。",
        "evidence_required": "Valid constructive argument or documented baseline under matched conditions.",
        "forbidden_inferences": ["Existence of a representation implies optimizer accessibility.", "Observed gap proves a single unique causal mechanism."],
    },
    {
        "operator_id": "OP02_diagnostic_contrast",
        "name": "Diagnostic Contrast",
        "purpose_en": "Reveal a decisive difference hidden by an aggregate average (e.g., training vs. test error, per-token entropy, memory IO vs. FLOPs).",
        "purpose_zh": "揭开被宏观均值掩盖的关键区分量（如训练误差 vs 测试误差、访存 IO vs 计算量）。",
        "evidence_required": "Comparable measurements under aligned conditions with explicit denominators and scope.",
        "forbidden_inferences": ["Subset contrast generalizes universally without testing across regimes."],
    },
    {
        "operator_id": "OP03_alternative_discrimination",
        "name": "Alternative Discrimination",
        "purpose_en": "Separate two plausible competing explanations with a test or observation whose predictions diverge.",
        "purpose_zh": "用预测方向分叉的观测或消融实验区分两种同样合理的竞争解释。",
        "evidence_required": "Explicit competing explanations and an observation that weakens or rules out one under stated conditions.",
        "forbidden_inferences": ["Weakening one alternative proves the remaining hypothesis is uniquely true."],
    },
    {
        "operator_id": "OP04_failure_localization",
        "name": "Failure Localization",
        "purpose_en": "Pinpoint the exact step in a proof, algorithm, or assumption where standard reasoning breaks down.",
        "purpose_zh": "精准定位经典证明、算法更新步或前提假设中的具体失效行。",
        "evidence_required": "Traceable failing step or verified minimal counterexample.",
        "forbidden_inferences": ["Failure of one proof technique implies impossibility of the theorem."],
    },
    {
        "operator_id": "OP05_exact_reduction",
        "name": "Exact Baseline Reduction",
        "purpose_en": "Show the exact parameter/limit substitution under which the proposed formulation recovers an established baseline, then expose the freed degree of freedom.",
        "purpose_zh": "交代新公式在何种精确特例下退化为熟悉基线，再说明放开这一个自由度改变了什么。",
        "evidence_required": "Mathematically verified substitution with all boundary conditions preserved.",
        "forbidden_inferences": ["Generalizing a baseline implies strict superiority in all regimes."],
    },
    {
        "operator_id": "OP06_constraint_exposure",
        "name": "Constraint Exposure",
        "purpose_en": "Expose the binding computational, statistical, or physical constraint that makes a design choice meaningful.",
        "purpose_zh": "揭示真正卡脖子的计算、统计或物理约束，让设计抉择显得水到渠成。",
        "evidence_required": "Identified constraint with quantitative or complexity backing.",
        "forbidden_inferences": ["Asymptotic complexity advantage guarantees real-world wall-clock speedup."],
    },
    {
        "operator_id": "OP07_representation_change",
        "name": "Representation Change",
        "purpose_en": "Reframe an intractable or opaque objective into an equivalent or better-conditioned parameterization whose structure is transparent.",
        "purpose_zh": "将难以理解或优化的目标转化为等价或更透明的表示/重参数化。",
        "evidence_required": "Verified mathematical relationship with explicit equivalence vs. approximation distinction.",
        "forbidden_inferences": ["Treating an approximation or surrogate objective as exact equivalence."],
    },
    {
        "operator_id": "OP08_worked_instance",
        "name": "Worked Mini-Instance",
        "purpose_en": "Let the reader mentally compute one minimal, concrete example (distinct from empirical evidence) right before a key formula so every symbol becomes self-evident.",
        "purpose_zh": "在核心公式前给一个读者可心算的极小算例（与实证结果严格区分），让公式成为自然答案。",
        "evidence_required": "Verified toy calculation explicitly labeled as an illustrative example, never empirical proof.",
        "forbidden_inferences": ["Using a toy example to claim empirical generality or hide real failure cases."],
    },
    {
        "operator_id": "OP09_boundary_disclosure",
        "name": "Boundary & Failure Disclosure",
        "purpose_en": "State cleanly where the theorem, analogy, or empirical advantage ceases to hold and what remains unresolved.",
        "purpose_zh": "坦诚交代定理前提、结构类比与实验收益的失效边界及未解问题。",
        "evidence_required": "Actual assumptions, limitations, or negative results from the manuscript.",
        "forbidden_inferences": ["Hiding scope conditions to make claims sound broader."],
    },
    {
        "operator_id": "OP10_direct_explanation",
        "name": "Direct Quiet Clarity (Baseline Floor)",
        "purpose_en": "State the strongest supported contribution cleanly and economically without manufactured suspense—always eligible to win when the original or a quiet phrasing is best.",
        "purpose_zh": "以最凝练平实的语言直陈最扎实的科学贡献，不强行制造戏剧性——原文已优时果断保留原文。",
        "evidence_required": "Existing supported claim.",
        "forbidden_inferences": ["Injecting rhetorical questions or dramatic tension where none exists."],
    },
]


def format_composable_operators_prompt() -> str:
    """Format the 10 v8.0 composable scientific reasoning operations for LLM-led planning."""
    lines = [
        "=== COMPOSABLE SCIENTIFIC REASONING OPERATIONS (v8.0 — LLM-LED, ANTI-TEMPLATE) ===",
        "Combine ONLY the operations justified by the manuscript's actual evidence. Never force a single template.",
        "Original phrasing (`OP10_direct_explanation` / `keep`) is ALWAYS eligible to win when already clear.",
    ]
    for op in COMPOSABLE_REASONING_OPERATORS:
        lines.append(
            f"- [{op['operator_id']}] {op['name']}: {op['purpose_en']} "
            f"(Requires: {op['evidence_required']} | Forbidden: {'; '.join(op['forbidden_inferences'])})"
        )
    return "\n".join(lines)

# Clean, H1-free, bilingual 12-dimension checklist kept for backward UI compatibility
_CRAFT_RULES_CLEAN: list[dict[str, str]] = [
    {
        "id": "C01_title",
        "name_en": "1. Precise Title & Promise Boundary",
        "name_zh": "1. 标题精准命名与承诺边界",
        "rule_en": "Name the core mechanism or scientific object directly and bound its scope accurately. Avoid grand claims the body cannot verify.",
        "rule_zh": "把核心机制/对象放进标题并准确限定适用场景，绝不用空泛大词透支正文无法证明的普适性（参考 ResNet / Attention / FlashAttention）。",
    },
    {
        "id": "C02_abstract",
        "name_en": "2. Compact 4-Beat Abstract",
        "name_zh": "2. 摘要四拍紧致结构",
        "rule_en": "Cover task + prior cost, epistemic turn, mechanism + verifiable evidence, and scope conditions without repeating the same claim.",
        "rule_zh": "摘要交代任务与代价、反差、机制与证据、适用条件；四拍可自然合句，避免反复宣告同一结果。",
    },
    {
        "id": "C03_intro_slots",
        "name_en": "3. Introduction Arc & Early Tension",
        "name_zh": "3. 引言功能配比与早期冲突落点",
        "rule_en": "Provide just enough shared setup to create an expectation, then surface the verified gap early; introduce notation only when needed.",
        "rule_zh": "用足以形成预期的背景引出反差，尽早抛出核心落差，记号严格先定义后使用。",
    },
    {
        "id": "C04_curiosity_restraint",
        "name_en": "4. Evidence-Driven Pull & Question Restraint",
        "name_zh": "4. 证据驱动牵引与问句克制",
        "rule_en": "Drive section transitions with unresolved empirical or mathematical obstructions; never add rhetorical questions to hit a quota.",
        "rule_zh": "用尚未解决的观测或构造障碍推动下一节，保留真正改变读者判断的问题，严禁按配额堆砌问号。",
    },
    {
        "id": "C05_mental_anchors",
        "name_en": "5. Worked Minimal Example, Analogy & Failure Edge",
        "name_zh": "5. 最小可手算实例、类比与失效边界",
        "rule_en": "Use one minimal worked example or crisp analogy (e.g., GAN counterfeiter vs police) so a colleague can retell the core idea in three sentences—and state where the analogy stops.",
        "rule_zh": "用 1 个可手算的最小反例/实例或精准类比（如 GAN 假钞与警察）让同行午饭时三句话能复述，并显式标明类比止步之处。",
    },
    {
        "id": "C06_formula_hierarchy",
        "name_en": "6. Formula Visual Hierarchy & Exact Reduction",
        "name_zh": "6. 公式视觉主次、先动机后特例与精确退化",
        "rule_en": "Unpack overloaded nested notation cleanly; state what quantity a key equation controls before displaying it, and unpack the dominant term or limiting baseline case right after.",
        "rule_zh": "拆清过度嵌套的符号层次；关键定理或核心式前一句交代要控制的量，式后点明主导项或基线退化特例，简单一步算术不多余展开。",
    },
    {
        "id": "C07_figure_visual",
        "name_en": "7. Epistemic Figure Role & Non-Redundant Caption",
        "name_zh": "7. 配图认识论角色与非重复自包含图注",
        "rule_en": "Every figure must isolate a paradox, mechanism diff, mental model, or decisive ablation; captions state encodings and visible conditional takeaways without copying adjacent prose.",
        "rule_zh": "每幅图须承担不可替代的论证角色；图注交代线型、对照条件与可见结论，把原理解释留给正文，避免与正文逐句重复。",
    },
    {
        "id": "C08_diction_rhythm",
        "name_en": "8. Concrete Verbs & Sentence Rhythm",
        "name_zh": "8. 动词精确与长短句交替呼吸",
        "rule_en": "Use longer sentences to keep inseparable conditions intact and crisp short sentences to land key turns; never split quantifier or negation scope for rhythm.",
        "rule_zh": "长句锁定不可拆分的条件，短句落下关键转折，绝不为了节奏拆散量词或否定作用域。",
    },
    {
        "id": "C09_anti_defense",
        "name_en": "9. Anti-Defense & Restrained Scholarly Voice",
        "name_zh": "9. 去防御与去 AI 腔的克制学术声线",
        "rule_en": "Cut posture disclaimers ('it is worth noting', 'we make no claim') and empty hype; attach hard validity conditions directly to claims and avoid tutorial-style over-explaining.",
        "rule_zh": "删去空泛自夸与姿态免责套话，用紧贴主张的硬条件替代；严禁引入助教说教腔与过度解释。",
    },
    {
        "id": "C10_coherence_zero_seams",
        "name_en": "10. Whole-Manuscript Zero-Seam Continuity",
        "name_zh": "10. 全文上下文零接缝贯穿（合并后校验）",
        "rule_en": "Verify every rewrite on the full merged manuscript: intact cross-paragraph anaphora, define-before-use notation, uniform author voice across sections, and substantive section handoffs.",
        "rule_zh": "任何局部改写必须在合并全稿上复核：跨段指代不断裂、术语符号先定义后使用、全稿声线统一、节间实质承接。",
    },
    {
        "id": "C11_related_work_axis",
        "name_en": "11. Related Work Organized by Challenged Assumptions",
        "name_zh": "11. 相关工作按分歧主轴归类",
        "rule_en": "Replace chronological citation lists with 2-3 conceptual axes organized by shared assumptions, tradeoffs, and the exact gap this paper resolves.",
        "rule_zh": "拒绝逐篇报菜名流水账，按核心假设、比较轴和未解缺口分组对照，指出本研究精确切入的分歧点。",
    },
    {
        "id": "C12_honest_limits",
        "name_en": "12. Honest Negative Results, Failure Edges & Tight Closing",
        "name_zh": "12. 诚实呈现负结果、失效边界与精炼收束",
        "rule_en": "Report degradation regimes, assumptions, and negative results plainly (e.g., ResNet 1202-layer overfitting, GPT-3 contamination); close in 2-3 crisp sentences tying back to the opening question.",
        "rule_zh": "如实呈现退化区间、核心前提与负结果（如 ResNet 1202 层过拟合、GPT-3 污染分析）；结尾用 2–3 句精炼回望开篇核心难题，不拖泥带水。",
    },
]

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
    if result.get("schema_version") not in ("1.0", "2.0", "2.1", "2.2"):
        raise ValueError(f"Unsupported benchmark schema: {result.get('schema_version')}")
    return result


def get_empirical_benchmarks_readonly() -> Record:
    """Fast read-only cached reference for internal non-mutating consumers (avoids 1.36MB deepcopy)."""
    return _data()


@lru_cache(maxsize=1)
def _live_v14_reaudit() -> Record:
    path = files(__package__).joinpath("data", "corpus_v13_full_reaudit.json")
    raw = path.read_bytes()
    data = json.loads(raw)
    data["_source_sha256"] = hashlib.sha256(raw).hexdigest()
    return data


def _live_style_lookup(group: str = "overall", *, knowledge_tables: Any | None = None) -> tuple[dict[str, dict[str, Any]], str, str]:
    """Read live descriptive_style_stats.json (single source of truth across CLI, Web, prompts & exports)."""
    from paperstudio.corpus.knowledge import load_knowledge_tables

    tables = knowledge_tables if knowledge_tables is not None else load_knowledge_tables()
    raw_bytes = json.dumps(tables.descriptive_style_stats.model_dump(mode="json"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    source_sha = hashlib.sha256(raw_bytes).hexdigest()
    cohort = "classics_134" if group == "overall" else f"classics_track:{group}"
    by_metric: dict[str, dict[str, Any]] = {}
    for row in tables.descriptive_style_stats.rows:
        if row.cohort == cohort:
            by_metric[row.metric] = {
                "value": row.value,
                "measurable_n": row.measurable_n,
                "total_n": row.total_n,
                "applicable_n": row.applicable_n,
                "details": row.details,
            }
    if not by_metric and cohort != "classics_134":
        for row in tables.descriptive_style_stats.rows:
            if row.cohort == "classics_134":
                by_metric[row.metric] = {
                    "value": row.value,
                    "measurable_n": row.measurable_n,
                    "total_n": row.total_n,
                    "applicable_n": row.applicable_n,
                    "details": row.details,
                }
    ver = f"v14.0-live-{tables.descriptive_style_stats.schema_version}"
    return by_metric, ver, source_sha


def clear_benchmark_cache() -> None:
    global CRAFT_CODEX_12D
    _data.cache_clear()
    _live_v14_reaudit.cache_clear()
    CRAFT_CODEX_12D = _enrich_codex(_data())


def load_empirical_benchmarks() -> Record:
    """Return an independent copy, so UI annotations cannot mutate the standard."""
    return deepcopy(_data())


def map_paper_type_to_group(paper_type: str, domain: str = "", *, thm_ratio: float | None = None) -> str:
    """Map (paper_type, domain) to one of the 5 tracks + overall.

    When a paper's primary domain is `ai_for_science` (`nature_science_ai4s`), domain
    affinity takes precedence over accidental `theory` routing unless the manuscript is
    predominantly theorem-proof driven (`thm_ratio >= 0.08` or explicit `theory` with
    non-AI4S domain).
    """
    pt = (paper_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    dom = (domain or "").strip().lower().replace("-", "_").replace(" ", "_")

    # Explicit AI4S domain takes precedence over generic/accidental theory/empirical tags
    if dom and (dom == "nature_science_ai4s" or dom in ALIASES["nature_science_ai4s"]):
        if pt != "theory" or (thm_ratio is not None and thm_ratio < 0.08):
            return "nature_science_ai4s"

    # Direct exact group key wins next
    if pt in ALIASES:
        return pt
    if dom in ALIASES:
        return dom

    # Domain priority for AI4Science and Generative/Vision when paper_type is generic
    if dom:
        for priority_group in ("nature_science_ai4s", "generative_vision"):
            if dom in ALIASES[priority_group]:
                if priority_group == "generative_vision" and pt in ("architecture", "systems"):
                    continue
                return priority_group

    for candidate in (pt, dom):
        if not candidate:
            continue
        for g, names in ALIASES.items():
            if candidate == g or candidate in names:
                return g
    return "overall"


def get_corpus_version_binding(group: str = "overall", domain: str = "") -> dict[str, Any]:
    """Return single-source-of-truth corpus version, SHA-256, cohort, and denominator metadata."""
    key = map_paper_type_to_group(group, domain)
    live_map, src_tag, src_sha = _live_style_lookup(key)
    cohort = "classics_134" if key == "overall" else f"classics_track:{key}"
    intro_row = live_map.get("intro_total_words") or {}
    return {
        "corpus_version": src_tag,
        "corpus_sha256": src_sha,
        "cohort": cohort,
        "group": key,
        "intro_words_median_live": intro_row.get("value"),
        "intro_words_measurable_n": intro_row.get("measurable_n"),
        "intro_words_applicable_n": intro_row.get("applicable_n"),
        "intro_words_total_n": intro_row.get("total_n"),
        "denominator_definition": (
            f"measurable_n / applicable_n in descriptive_style_stats.json ({cohort}); "
            "live geometry+TOC quantiles supersede archived v12 JSON values on overlapping metrics."
        ),
    }


def _apply_live_metric_overlay(metrics_dict: Record, group_key: str) -> Record:
    """Overlay live descriptive_style_stats.json onto overlapping archived metric keys so 657.5 vs 680 never drifts."""
    merged = deepcopy(metrics_dict)
    live_blocks = _live_v14_metric_blocks_for_group(group_key)
    overlay_map = {
        "abstract_words": "abstract_words",
        "intro_total_words": "intro_total_words",
        "intro_paragraph_count": "intro_paragraph_count",
        "intro_avg_para_words": "intro_avg_para_words",
        "first_visual_ref_word_offset": "first_visual_ref_word_offset",
        "caption_words_median": "caption_alpha_words_median",
        "equation_count_main": "equation_count_main",
    }
    for dst_key, live_key in overlay_map.items():
        if dst_key in merged and isinstance(merged[dst_key], dict) and live_key in live_blocks:
            merged[dst_key] = _overlay_live_v14_metric(merged[dst_key], live_blocks[live_key])
    return merged


def get_benchmark_group(paper_type: str = "overall", domain: str = "") -> Record:
    key = map_paper_type_to_group(paper_type, domain)
    grp = deepcopy(_data()["groups"][key])
    if isinstance(grp.get("metrics"), dict):
        grp["metrics"] = _apply_live_metric_overlay(grp["metrics"], key)
    grp["corpus_binding"] = get_corpus_version_binding(key)
    return grp


get_benchmark_for_paper_type = get_benchmark_group


def get_empirical_core_laws() -> list[Record]:
    """Return live-reconciled empirical core laws (zero 657.50 vs 680.00 split)."""
    return _live_v14_core_laws(_data().get("core_laws", []))


def get_archived_empirical_core_laws() -> list[Record]:
    """Return raw archived schema_version 2.2 core laws explicitly tagged as archival."""
    laws = deepcopy(_data().get("core_laws", []))
    for law in laws:
        law.setdefault("source", "archived_snapshot_v2.2")
    return laws


def get_scientific_craft_codex() -> list[Record]:
    """Return the v7.0 English-first 7 Epistemic Construction Laws (with ZH UI labels)."""
    return deepcopy(SCIENTIFIC_CRAFT_CODEX)


def get_structural_blueprint(group: str = "overall", domain: str = "") -> Record:
    return deepcopy(_data()["structural_laws"][map_paper_type_to_group(group, domain)])


def _live_v14_metric_blocks_for_group(group_key: str = "overall") -> dict[str, dict[str, Any]]:
    """Pull live quantile dicts for a specific cohort from descriptive_style_stats.json (single source of truth)."""
    try:
        from paperstudio.corpus.knowledge import load_knowledge_tables

        tables = load_knowledge_tables()
        target_cohort = "classics_134" if group_key == "overall" else f"classics_track:{group_key}"
        out: dict[str, dict[str, Any]] = {}
        for row in tables.descriptive_style_stats.rows:
            if row.cohort != target_cohort or row.value is None:
                continue
            det = row.details or {}
            block: dict[str, Any] = {
                "n": int(row.measurable_n),
                "applicable_n": int(row.applicable_n),
                "total_n": int(row.total_n),
                "cohort": target_cohort,
                "median": float(det.get("median", row.value)),
                "source": "v15_live_descriptive_style_stats",
            }
            for src_k, dst_k in (("p10", "q10"), ("p25", "q25"), ("p75", "q75"), ("p90", "q90"), ("iqr", "iqr"), ("mean", "mean")):
                if det.get(src_k) is not None:
                    block[dst_k] = float(det[src_k])
            out[row.metric] = block
        return out
    except Exception:
        return {}


def _live_v14_metric_blocks() -> dict[str, dict[str, Any]]:
    """Pull full live classics_134 quantile dicts from descriptive_style_stats.json (single source of truth)."""
    return _live_v14_metric_blocks_for_group("overall")


def _overlay_live_v14_metric(existing: Record, live_block: dict[str, Any]) -> Record:
    merged = deepcopy(existing)
    for k in ("n", "applicable_n", "total_n", "cohort", "q10", "q25", "median", "q75", "q90", "iqr", "mean", "source"):
        if k in live_block:
            merged[k] = live_block[k]
    return merged


def get_360_craft_laws(group: str = "overall", domain: str = "") -> Record:
    key = map_paper_type_to_group(group, domain)
    craft = deepcopy(_data()["craft_laws"][key])
    live = _live_v14_metric_blocks_for_group(key)
    mapping = {
        "abstract_words": "abstract_words",
        "intro_total_words": "intro_total_words",
        "intro_paragraph_count": "intro_paragraph_count",
        "intro_avg_para_words": "intro_avg_para_words",
        "caption_words_median": "caption_alpha_words_median",
    }
    for dst_key, live_key in mapping.items():
        if dst_key in craft and isinstance(craft[dst_key], dict) and live_key in live:
            craft[dst_key] = _overlay_live_v14_metric(craft[dst_key], live[live_key])
    craft["corpus_binding"] = get_corpus_version_binding(key)
    return craft


def _number(x: float | None, lang: str = "en") -> str:
    if x is None:
        return "N/A" if lang == "en" else "缺测"
    return f"{x:.2f}".rstrip("0").rstrip(".")


def _band(g: Record, k: str, lang: str = "en") -> str:
    m = g["metrics"].get(k)
    if not m or not m.get("n"):
        return "N/A" if lang == "en" else "缺测"
    unit = "" if lang == "en" and any("\u4e00" <= ch <= "\u9fff" for ch in str(m.get("unit", ""))) else m.get("unit", "")
    return f"{_number(m['q25'], lang)}–{_number(m['q75'], lang)}{unit}"


def _curve(g: Record, lang: str = "en") -> str:
    return " / ".join(
        _number(a["median_tension_per_1k"], lang) for a in g.get("act_tension_curve", [])
    )


def _slots(g: Record, lang: str = "zh") -> str:
    labels = SLOTS_EN if lang == "en" else SLOTS
    sep = ", " if lang == "en" else "、"
    return sep.join(
        f"{name} {_number(g['intro_slots_pct'].get(k), lang)}%" for k, name in labels.items()
    )


def format_360_benchmark_prompt_block(
    group: str = "overall",
    domain: str = "",
    lang: str = "en",
    *,
    source_mode: str = "v14_live",
    knowledge_tables: Any | None = None,
) -> str:
    """Concise structural prior block for LLM prompts (Single Source of Truth from live v14 tables by default!)."""
    key = map_paper_type_to_group(group, domain)
    data = _data()
    g = data["groups"][key]
    s = data["structural_laws"][key]
    c = data["craft_laws"][key]
    rw = s["related_work_placement"]

    use_live = source_mode != "legacy_v12"
    live_map: dict[str, dict[str, Any]] = {}
    src_tag = "LEGACY_V12_ARCHIVE"
    src_sha_short = "legacy"
    live_quant_pct: float | None = None
    if use_live:
        try:
            live_map, src_tag, full_sha = _live_style_lookup(key, knowledge_tables=knowledge_tables)
            src_sha_short = full_sha[:12]
            reaudit = _live_v14_reaudit()
            q_cell = (
                reaudit.get("grid_2x2_extractor_x_classifier", {})
                .get("metric_abstract_quant_or_rate_pct", {})
                .get("new_extractor__new_classifier", {})
                .get("classics_134", {})
            )
            if isinstance(q_cell.get("rate_pct"), (int, float)):
                live_quant_pct = float(q_cell["rate_pct"])
        except Exception:
            use_live = False

    def med(k: str) -> str:
        if use_live and k in live_map and live_map[k]["value"] is not None:
            return _number(float(live_map[k]["value"]), lang=lang)
        return _number(g["metrics"].get(k, {}).get("median"), lang=lang)

    abs_n = live_map["abstract_words"]["measurable_n"] if (use_live and "abstract_words" in live_map) else g["n"]
    intro_n = live_map["intro_paragraph_count"]["measurable_n"] if (use_live and "intro_paragraph_count" in live_map) else g["n"]
    quant_pct = live_quant_pct if (use_live and live_quant_pct is not None) else float(c["abstract_has_quant_result_pct"])

    if lang != "en":
        return (
            f"360° 结构参照｜{g['label_zh']} n={g['n']}（数据源 `{src_tag}` sha256=`{src_sha_short}`；仅作描述性先验，绝非硬达标线或段落配额）。\n"
            f"正文 {med('main_body_pages')} 页，{med('section_count_main')} 节；"
            f"引言/相关工作/方法理论/实验结果/讨论结论占比中位数："
            f"{' / '.join(_number(m['median'], 'zh') + '%' for m in s['section_budget_pct'].values())}。\n"
            f"摘要中位 {med('abstract_words')} 词（可测 n={abs_n}）、{med('abstract_sentences')} 句；"
            f"引言中位 {med('intro_total_words')} 词 / {med('intro_paragraph_count')} 段（可测 n={intro_n}）；"
            f"图注中位 {med('caption_alpha_words_median')} 实词；显式问句中位 {med('explicit_questions_main')} 句。\n"
            f"{CALIBRATION[key]}"
        )

    budgets = " / ".join(
        f"{_number(m['median'], 'en')}%" for m in s["section_budget_pct"].values()
    )
    return (
        f"EMPIRICAL STRUCTURAL PRIOR ({key}, n={g['n']} verified classics; source={src_tag} sha256={src_sha_short}; "
        f"descriptive priors ONLY, NEVER mechanical quotas — a venue average paragraph count NEVER dictates author paragraph count):\n"
        f"- Typical main body: {med('main_body_pages')} pages, {med('section_count_main')} top-level sections, "
        f"first core contribution at {med('first_core_contribution_page_frac')} relative page depth.\n"
        f"- Section word-budget medians (Intro / Related Work / Method-Theory / Experiments / Discussion): {budgets}.\n"
        f"- Related Work placement: early {rw['early']:.1f}%, mid {rw['mid']:.1f}%, late {rw['late']:.1f}%, inline {rw['integrated_inline']:.1f}%.\n"
        f"- Abstract median: {med('abstract_words')} words (n={abs_n}, {med('abstract_sentences')} sentences); quantitative/rate signal {quant_pct:.1f}%.\n"
        f"- Intro median: {med('intro_total_words')} words, {med('intro_paragraph_count')} paragraphs (n={intro_n}); "
        f"caption alpha-word median: {med('caption_alpha_words_median')}; sentence-length median: {med('sentence_len_median')} words.\n"
        f"- Explicit questions median: {med('explicit_questions_main')} (use real obstructions, NOT question spam). "
        f"Teaser Fig 1 in pages 1-2: {c['intro_has_teaser_fig_pct']:.1f}%; caption-body 5-gram overlap median: {med('caption_body_overlap_pct')}%.\n"
        f"- Discipline calibration: {CALIBRATION_EN[key]}\n"
        "Legacy control comparisons are withheld because the sampled months differ across groups."
    )


def format_scientific_codex_prompt_en(
    paper_type: str = "overall",
    domain: str = "",
    *,
    source_mode: str = "v14_live",
    knowledge_tables: Any | None = None,
) -> str:
    """Pure English-first editorial constitution combining the 7 Deep Epistemic Laws + live v14 structural priors."""
    key = map_paper_type_to_group(paper_type, domain)
    laws_block = "\n".join(
        f"- {law['title_en']}: {law['rule_en']}"
        for law in SCIENTIFIC_CRAFT_CODEX
    )
    prior_block = format_360_benchmark_prompt_block(
        key,
        domain=domain,
        lang="en",
        source_mode=source_mode,
        knowledge_tables=knowledge_tables,
    )
    return (
        "SCIENTIFIC CRAFT CODEX (v14.0 — 7 Deep Epistemic Construction Laws):\n"
        f"{laws_block}\n\n"
        f"{prior_block}\n\n"
        "HARD SCIENTIFIC INVARIANTS (ZERO TOLERANCE):\n"
        "- Never flip quantifiers, delete assumptions/scope conditions, swap train/test splits, alter complexity orders, "
        "swap entity/citation attribution, invert comparison directions, or invent unmeasured numbers.\n"
        "- Prefer subtractive clarity and architectural lift over cosmetic sentence padding."
    )


def _live_v14_classics_medians() -> dict[str, tuple[float | None, int | None]]:
    """Pull live classics_134 descriptive medians & measurable_n from descriptive_style_stats.json (single source of truth)."""
    try:
        from paperstudio.corpus.knowledge import load_knowledge_tables

        tables = load_knowledge_tables()
        out: dict[str, tuple[float | None, int | None]] = {}
        for row in tables.descriptive_style_stats.rows:
            if row.cohort == "classics_134":
                out[row.metric] = (row.value, row.measurable_n)
        return out
    except Exception:
        return {}


def _enrich_codex(data: Record) -> list[Record]:
    rules = deepcopy(_CRAFT_RULES_CLEAN)
    m = data["metrics"]
    live = _live_v14_classics_medians()

    def v(key: str, stat: str = "median") -> str:
        if stat == "median" and key in live and live[key][0] is not None:
            val = float(live[key][0])
            return f"{val:.1f}".removesuffix(".0")
        val = m.get(key, {}).get(stat)
        if val is None:
            return "—"
        return f"{val:.1f}".removesuffix(".0")

    abs_n = live["abstract_words"][1] if ("abstract_words" in live and live["abstract_words"][1] is not None) else data["corpus"]["n"]
    intro_n = live["intro_total_words"][1] if ("intro_total_words" in live and live["intro_total_words"][1] is not None) else data["corpus"]["n"]
    cap_key = "caption_alpha_words_median" if "caption_alpha_words_median" in live else "caption_words_median"

    observed_en = {
        2: f"[Observed n={abs_n} (v14 live): median {v('abstract_sentences')} sentences, {v('abstract_words')} words] ",
        3: f"[Observed n={intro_n} (v14 live): median {v('intro_total_words')} intro words, {v('intro_paragraph_count')} paras, first tension around {v('first_tension_intro_pct')}%] ",
        4: f"[Observed: median {v('explicit_questions_main')} explicit questions, IQR {v('explicit_questions_main', 'q25')}–{v('explicit_questions_main', 'q75')}] ",
        7: f"[Observed (v14 live): median caption {v(cap_key)} alpha words, 5-gram overlap {v('caption_body_overlap_pct')}%] ",
        9: f"[Observed: median defensive disclaimers {v('defensive_phrase_per_1k_words')}/1k words] ",
    }
    observed_zh = {
        2: f"（观测 n={abs_n}，v14 实时：摘要中位 {v('abstract_sentences')} 句、{v('abstract_words')} 词）",
        3: f"（观测 n={intro_n}，v14 实时：引言中位 {v('intro_total_words')} 词 / {v('intro_paragraph_count')} 段，首次张力约在 {v('first_tension_intro_pct')}%）",
        4: f"（观测：{data['corpus']['n']} 篇正文显式问句中位 {v('explicit_questions_main')} 句，IQR {v('explicit_questions_main', 'q25')}–{v('explicit_questions_main', 'q75')} 句）",
        7: f"（观测 v14 实时：图注中位 {v(cap_key)} 实词，五词重合率中位 {v('caption_body_overlap_pct')}%）",
        9: f"（观测：防御套语中位每千词 {v('defensive_phrase_per_1k_words')} 次）",
    }
    for j, prefix in observed_en.items():
        rules[j - 1]["rule_en"] = prefix + rules[j - 1]["rule_en"]
    for j, prefix in observed_zh.items():
        rules[j - 1]["rule_zh"] = prefix + rules[j - 1]["rule_zh"]
    return rules


CRAFT_CODEX_12D = _enrich_codex(_data())


def compute_stratified_metrics(
    current: dict[str, dict[str, list[Any]]],
    *,
    archive: dict[str, Any] | None = None,
    views: list[str] | None = None,
    source_name: str = "current",
    cohort_order: list[str] | None = None,
    metric_order: list[str] | None = None,
) -> dict[str, Any]:
    """Pure, single-source stratified metric calculator (v16).

    - Ignores any stale `archive` snapshot completely; computes strictly from `current`.
    - Numeric `0` / `0.0` is measurable and included in the median.
    - `None` is applicable but non-measurable (excluded from median, counted in `applicable` & `total`).
    - `"NA"` is structurally non-applicable (excluded from `applicable`, `measurable`, and median; counted in `total`).
    - Guarantees identical values across `summary`, `by_discipline`, and `prompt` views with zero cache drift.
    - Deterministic ordering: accepts optional `cohort_order` / `metric_order`; when omitted,
      orders cohorts by descending sample count then name, and preserves discovered metric order.
    """
    _ = archive  # Explicitly unused: stale archived numbers must never contaminate live views.
    if not isinstance(current, dict) or not current:
        raise ValueError("current cohort data must be a non-empty mapping")

    if cohort_order:
        cohort_names = [c for c in cohort_order if c in current]
        cohort_names.extend(c for c in current if c not in cohort_names)
    else:
        cohort_names = sorted(
            current.keys(),
            key=lambda c: (-max((len(v) for v in current[c].values() if isinstance(v, list)), default=0), c),
        )
    discovered_fields: list[str] = []
    for cohort_data in current.values():
        if not isinstance(cohort_data, dict):
            raise ValueError("Each cohort entry must be a dict of metric -> values")
        for field in cohort_data:
            if field not in discovered_fields:
                discovered_fields.append(field)
    if metric_order:
        field_names = [f for f in metric_order if f in discovered_fields]
        field_names.extend(f for f in discovered_fields if f not in field_names)
    else:
        field_names = discovered_fields

    def _summarize(cohort_label: str, field: str, raw_rows: list[Any]) -> dict[str, Any]:
        applicable: list[Any] = []
        usable: list[int | float] = []
        for item in raw_rows:
            if isinstance(item, str) and item.strip().upper() == "NA":
                continue
            applicable.append(item)
            if item is None:
                continue
            if isinstance(item, bool) or not isinstance(item, (int, float)):
                raise ValueError(f"Unsupported metric value {item!r} in {cohort_label}.{field}")
            usable.append(item)
        med: int | float | None = statistics.median(usable) if usable else None
        return {
            "cohort": cohort_label,
            "metric": field,
            "median": med,
            "measurable": len(usable),
            "applicable": len(applicable),
            "total": len(raw_rows),
            "source": source_name,
        }

    summary_rows: list[dict[str, Any]] = []
    for field in field_names:
        combined: list[Any] = []
        for cname in cohort_names:
            combined.extend(current[cname].get(field, []))
        summary_rows.append(_summarize("all", field, combined))

    discipline_rows: list[dict[str, Any]] = []
    for cname in cohort_names:
        for field in field_names:
            discipline_rows.append(_summarize(cname, field, list(current[cname].get(field, []))))

    all_rows = [*summary_rows, *discipline_rows]
    requested = list(views) if views is not None else ["summary", "by_discipline", "prompt"]
    view_map = {
        "summary": summary_rows,
        "by_discipline": discipline_rows,
        "prompt": all_rows,
    }
    return {v: deepcopy(view_map[v]) for v in requested if v in view_map}


def _live_v14_core_laws(raw_laws: list[Record]) -> list[Record]:
    """Reconcile ALL core_laws headline stats AND paper_type_variations with live descriptive_style_stats."""
    import re

    laws = deepcopy(raw_laws)
    overall_live = _live_v14_metric_blocks_for_group("overall")
    track_live = {
        k: _live_v14_metric_blocks_for_group(k)
        for k in ("nature_science_ai4s", "theory", "architecture_mechanism", "generative_vision", "llm_rl_empirical")
    }

    def _fmt_n(blk: dict[str, Any]) -> str:
        n_m = int(blk["n"])
        n_a = int(blk.get("applicable_n", n_m))
        n_t = int(blk.get("total_n", n_a))
        return f"n={n_m} 可测 / {n_a} 适用 / {n_t} 总样本，v16 实时"

    for law in laws:
        lid = str(law.get("id") or "")
        law["source"] = "v15_live_descriptive_style_stats"
        law["cohort"] = "classics_134"
        ptv = law.get("paper_type_variations")
        if lid == "BP03":
            iw = overall_live.get("intro_total_words")
            if iw and iw.get("median") is not None:
                med_str = f"{float(iw['median']):.2f}"
                hs = str(law.get("headline_stat") or "")
                hs = re.sub(
                    r"完整引言\s*[0-9.]+\s*词（n=\d+[^）]*）",
                    f"完整引言 {med_str} 词（{_fmt_n(iw)}）",
                    hs,
                )
                law["headline_stat"] = hs
                law["reconciled_metric"] = {
                    "metric": "intro_total_words",
                    "median": float(iw["median"]),
                    "measurable_n": int(iw["n"]),
                    "applicable_n": int(iw.get("applicable_n", iw["n"])),
                    "total_n": int(iw.get("total_n", 134)),
                    "cohort": "classics_134",
                    "source": "v15_live_descriptive_style_stats",
                }
                hs_en = str(law.get("headline_stat_en") or "")
                if hs_en:
                    law["headline_stat_en"] = re.sub(
                        r"657\.50?",
                        med_str,
                        hs_en,
                    ).replace("n=134", f"n={int(iw['n'])} measurable / {int(iw.get('applicable_n', iw['n']))} applicable / {int(iw.get('total_n', 134))} total")
            if isinstance(ptv, dict):
                for tk, tblocks in track_live.items():
                    tiw = tblocks.get("intro_total_words")
                    if tk in ptv and tiw and tiw.get("median") is not None:
                        t_med = f"{float(tiw['median']):.2f}".rstrip("0").rstrip(".")
                        ptv[tk] = re.sub(
                            r"完整引言\s*[0-9.]+\s*词（n=\d+[^）]*）",
                            f"完整引言 {t_med} 词（{_fmt_n(tiw)}）",
                            str(ptv[tk]),
                        )
        elif lid == "BP02":
            tn = overall_live.get("tension_per_1k_new_clf")
            if tn and tn.get("median") is not None:
                med_str = f"{float(tn['median']):.2f}"
                law["headline_stat"] = re.sub(
                    r"张力标记密度\s*[0-9.]+\s*次/千词（n=\d+[^）]*）",
                    f"张力标记密度 {med_str} 次/千词（{_fmt_n(tn)}）",
                    str(law.get("headline_stat") or ""),
                )
            if isinstance(ptv, dict):
                for tk, tblocks in track_live.items():
                    ttn = tblocks.get("tension_per_1k_new_clf")
                    if tk in ptv and ttn and ttn.get("median") is not None:
                        t_med = f"{float(ttn['median']):.2f}"
                        ptv[tk] = re.sub(
                            r"张力标记密度\s*[0-9.]+\s*次/千词（n=\d+[^）]*）",
                            f"张力标记密度 {t_med} 次/千词（{_fmt_n(ttn)}）",
                            str(ptv[tk]),
                        )
        elif lid == "BP06":
            eqm = overall_live.get("equation_pre_motivation_pct")
            shp = overall_live.get("short_punch_pct")
            hs = str(law.get("headline_stat") or "")
            if eqm and eqm.get("median") is not None:
                hs = re.sub(
                    r"公式前动机信号率\s*[0-9.]+\s*%（n=\d+[^）]*）",
                    f"公式前动机信号率 {float(eqm['median']):.2f} %（{_fmt_n(eqm)}）",
                    hs,
                )
            if shp and shp.get("median") is not None:
                hs = re.sub(
                    r"短句占比\s*[0-9.]+\s*%（n=\d+[^）]*）",
                    f"短句占比 {float(shp['median']):.2f} %（{_fmt_n(shp)}）",
                    hs,
                )
            law["headline_stat"] = hs
            if isinstance(ptv, dict):
                for tk, tblocks in track_live.items():
                    if tk not in ptv:
                        continue
                    s_val = str(ptv[tk])
                    teqm = tblocks.get("equation_pre_motivation_pct")
                    tshp = tblocks.get("short_punch_pct")
                    if teqm and teqm.get("median") is not None:
                        s_val = re.sub(
                            r"公式前动机信号率\s*[0-9.]+\s*%（n=\d+[^）]*）",
                            f"公式前动机信号率 {float(teqm['median']):.2f} %（{_fmt_n(teqm)}）",
                            s_val,
                        )
                    if tshp and tshp.get("median") is not None:
                        s_val = re.sub(
                            r"短句占比\s*[0-9.]+\s*%（n=\d+[^）]*）",
                            f"短句占比 {float(tshp['median']):.2f} %（{_fmt_n(tshp)}）",
                            s_val,
                        )
                    ptv[tk] = s_val
    return laws


def _cliffs_effect_label(delta: float) -> str:
    ad = abs(delta)
    if ad < 0.147:
        return "negligible"
    if ad < 0.33:
        return "small"
    if ad < 0.474:
        return "medium"
    return "large"


def _live_v14_discriminative_power(raw_dp: Record) -> Record:
    """Reconcile overlapping discriminative_power rows with live v14 Holm-corrected re-audit (zero alias drift)."""
    dp = deepcopy(raw_dp)
    try:
        from paperstudio.corpus.knowledge import load_knowledge_tables

        tables = load_knowledge_tables()
        means_by_cohort: dict[tuple[str, str], float] = {}
        for r in tables.descriptive_style_stats.rows:
            mv = (r.details or {}).get("mean")
            if isinstance(mv, (int, float)):
                means_by_cohort[(r.cohort, r.metric)] = float(mv)

        reaudit = _live_v14_reaudit()
        hc = reaudit.get("holm_comparison_classics_vs_new_unconfounded_controls") or {}
        by_metric = {r.get("metric"): r for r in (hc.get("rows") or []) if isinstance(r, dict)}
        mapping = {
            "caption_words_median": ("caption_alpha_words_median", "caption_alpha_words_median", "Self-contained figure caption alpha-word depth (v14 live geometry+TOC)", "自包含图注实词深度（v14 实时几何+目录重审）"),
            "tension_per_1k_words": ("tension_per_1k_new_clf", "tension_per_1k_new_clf", "Epistemic contrast signal density (v14 live classifier)", "认识论张力信号密度（v14 实时分类器）"),
            "short_punch_sentence_pct": ("short_punch_pct", "short_punch_pct", "Short punchy sentence share (v14 live)", "短句占比（v14 实时）"),
        }
        for dp_key, (ra_key, dss_key, label_en, label_zh) in mapping.items():
            row = by_metric.get(ra_key)
            if dp_key in dp and isinstance(dp[dp_key], dict) and row:
                delta = -float(row.get("rank_biserial_r", 0.0))
                p_raw = float(row.get("p_raw", 1.0))
                p_holm = float(row.get("p_holm", 1.0))
                sig = bool(row.get("significant_at_0_05"))
                c_med = float(row["classics_median"])
                o_med = float(row["controls_v13_median"])
                c_mean = means_by_cohort.get(("classics_134", dss_key), c_med)
                o_mean = means_by_cohort.get(("controls_v13_unconfounded", dss_key), o_med)
                dp[dp_key].update({
                    "classic_n": int(row["classics_n"]),
                    "control_n": int(row["controls_v13_n"]),
                    "classic_median": c_med,
                    "classics_median": c_med,
                    "control_median": o_med,
                    "controls_median": o_med,
                    "classic_mean": round(c_mean, 4),
                    "control_mean": round(o_mean, 4),
                    "cliffs_delta": round(delta, 4),
                    "cliffs_delta_ci95": None,
                    "effect_size": _cliffs_effect_label(delta),
                    "p_raw": p_raw,
                    "p_adjusted": p_holm,
                    "source": "v14_live_holm_reaudit",
                    "interpretation_en": f"{label_en} — {'distinguishable (descriptive, NOT causal quota)' if sig else 'no significant difference after Holm adjustment'} (p_holm={p_holm:.4f})",
                    "interpretation_zh": f"{label_zh} — {'观测可区分（描述性先验，非因果配额）' if sig else 'Holm 校正后无显著差异'}（p_holm={p_holm:.4f}）",
                })
        fisher = hc.get("abstract_has_quant_or_rate_fisher")
        if "abstract_has_quant_result_pct" in dp and isinstance(dp["abstract_has_quant_result_pct"], dict) and isinstance(fisher, dict):
            c_pos, c_n = int(fisher["classics_pos"]), int(fisher["classics_n"])
            o_pos, o_n = int(fisher["controls_v13_pos"]), int(fisher["controls_v13_n"])
            c_rate = round(100.0 * c_pos / max(1, c_n), 1)
            o_rate = round(100.0 * o_pos / max(1, o_n), 1)
            delta = round((c_rate - o_rate) / 100.0, 4)
            p_raw = float(fisher["p_raw_fisher"])
            dp["abstract_has_quant_result_pct"].update({
                "classic_n": c_n,
                "control_n": o_n,
                "classic_positive_count": c_pos,
                "control_positive_count": o_pos,
                "classic_rate_pct": c_rate,
                "control_rate_pct": o_rate,
                "classic_mean": round(100.0 * c_pos / max(1, c_n), 4),
                "control_mean": round(100.0 * o_pos / max(1, o_n), 4),
                "cliffs_delta": delta,
                "cliffs_delta_ci95": None,
                "effect_size": _cliffs_effect_label(delta),
                "p_raw": p_raw,
                "p_adjusted": min(1.0, p_raw),
                "source": "v14_live_holm_reaudit",
                "interpretation_en": f"Quantitative/rate signal in parsed abstracts (v14 live) — Fisher p={p_raw:.4f} (descriptive prior only)",
                "interpretation_zh": f"摘要定量/速率信号占比（v14 实时）— Fisher p={p_raw:.4f}（仅描述性先验）",
            })
    except Exception:
        pass
    return dp


def _standard(data: Record, paper_type: str, domain: str = "") -> Record:
    key = map_paper_type_to_group(paper_type, domain)
    groups = data["groups"]
    g = groups[key]
    m = _apply_live_metric_overlay(g["metrics"], key)

    def subset(keys: tuple[str, ...]) -> Record:
        return {k: deepcopy(m[k]) for k in keys if k in m}

    return {
        "sample_summary": {
            "total_pdfs_measured": data["provenance"]["total_pdfs_measured"],
            "control_pdfs_measured": data.get("control_group", {}).get("n", 0),
            "discipline_breakdown": {k: groups[k]["n"] for k in ALIASES if k in groups},
            "group": key,
            "label_zh": g["label_zh"],
            "label_en": g.get("label_en", key.replace("_", " ").title()),
            "n": g["n"],
            "scope_en": (
                "Primary-source verified classics stratified by research question and publication format. "
                "Interquartile ranges are descriptive priors—never acceptance predictors or rigid quotas."
            ),
            "scope_zh": "核验过来源与版本的精选论文（按研究问题与体裁分层）。区间仅作结构先验与复查线索，绝非录用预测或硬性配额。",
        },
        "curiosity_pull_playbook": {
            **PLAYBOOK,
            "en": PLAYBOOK_EN,
            **subset(PULL_KEYS),
            "act_tension_curve": g["act_tension_curve"],
        },
        "intro_architecture_standard": {
            **subset(INTRO_KEYS),
            "intro_slots_pct": g["intro_slots_pct"],
            "action_en": "Allocate words by primary sentence function; surface the real obstruction early and move redundant related work to its own axis-based section.",
            "action_zh": "按每句主要功能计词，尽早抛出真实障碍，把冗余相关工作移至按分歧主轴组织的独立章节。",
        },
        "visual_layout_standard": {
            **subset(VISUAL_KEYS),
            "rates": g["rates"],
            "action_en": "Compare single-column vs double-column figure geometry honestly; captions explain visual encodings and conditional takeaways without copying adjacent body prose.",
            "action_zh": "按单双栏版式分别对照图幅；图注写清视觉编码、对照条件与可见结论，纯理论可用极简反例代图。",
        },
        "formula_and_sentence_standard": {
            **subset(RHYTHM_KEYS),
            "action_en": "Motivate key definitions/equations with the quantity being controlled, unpack the dominant term or limiting reduction right after, and never break quantifier scope for rhythm.",
            "action_zh": "核心定义/公式前说明要控制的量，式后点明主导项或基线退化特例，绝不为了节奏拆散量词与否定范围。",
        },
        "core_laws": _live_v14_core_laws(data.get("core_laws", [])),
        "scientific_craft_codex": deepcopy(SCIENTIFIC_CRAFT_CODEX),
        "craft_codex_12d": _enrich_codex(data),
        "structural_laws": data["structural_laws"][key],
        "craft_laws": get_360_craft_laws(key),
        "format_strata": data.get("format_strata", {}),
        "layout_column_strata": data.get("layout_column_strata", {}),
        "control_group": data.get("control_group", {}),
        "discriminative_power": _live_v14_discriminative_power(data.get("discriminative_power", {})),
        "deep_craft_profiles": {
            i: p
            for i, p in data.get("deep_craft_profiles", {}).items()
            if key == "overall" or p.get("group") == key
        },
        "discipline_calibration": {
            "group": key,
            "guidance_en": CALIBRATION_EN[key],
            "guidance_zh": CALIBRATION[key],
            "body": subset(("main_body_words", "main_body_pages")),
        },
    }


def get_reusable_writing_standard(paper_type: str = "overall", domain: str = "") -> Record:
    """Self-contained playbook with metric distributions and group-specific advice."""
    return deepcopy(_standard(_data(), paper_type, domain))


def format_benchmark_prompt_brief(paper_type: str = "overall", domain: str = "", lang: str = "en") -> str:
    g = get_benchmark_group(paper_type, domain)
    if lang != "en":
        return (
            f"{g['label_zh']}参考样本 n={g['n']}。中间 50% 完整引言 {_band(g, 'intro_total_words', 'zh')}，"
            f"占正文 {_band(g, 'intro_share_pct', 'zh')}。首次冲突约在引言 {_band(g, 'first_tension_intro_pct', 'zh')}。"
            f"首图在前两页比例 {g['rates']['pct_fig1_page1_or_2']:.1f}%（仅作复查先验）。"
        )
    return (
        f"Reference prior ({g.get('label_en', g['label_zh'])}, n={g['n']}): "
        f"intro IQR {_band(g, 'intro_total_words', 'en')} words ({_band(g, 'intro_share_pct', 'en')}% of body), "
        f"first tension around {_band(g, 'first_tension_intro_pct', 'en')}% of intro, "
        f"Fig 1 in pages 1-2: {g['rates']['pct_fig1_page1_or_2']:.1f}% (descriptive prior only)."
    )


def format_reusable_standard_prompt(
    paper_type: str = "overall",
    domain: str = "",
    lang: str = "en",
    *,
    source_mode: str = "v14_live",
    knowledge_tables: Any | None = None,
) -> str:
    """Prompt-sized constitution from live v14 tables (single source of truth; legacy_v12 opt-in only)."""
    if lang == "en":
        return format_scientific_codex_prompt_en(
            paper_type,
            domain=domain,
            source_mode=source_mode,
            knowledge_tables=knowledge_tables,
        )
    # Chinese portable constitution (kept for Chinese UI copy button when user explicitly chooses ZH)
    key = map_paper_type_to_group(paper_type, domain)
    data = _data()
    g = data["groups"][key]
    stages = "\n".join(f"{j}. {t}" for j, t in enumerate(PLAYBOOK.values(), 1))
    laws = "\n".join(f"- {law['title_zh']}：{law['rule_zh']}" for law in SCIENTIFIC_CRAFT_CODEX)
    return (
        f"论文升维审改宪章（v7.0）｜参照组 {g['label_zh']}（n={g['n']}，总库 {data['groups']['overall']['n']} 篇精选经典）。\n"
        "所有统计区间仅作结构先验，绝非机械达标线；科学事实与证据可追溯高于一切表达修饰。\n\n"
        f"【七条深层认识论构建法则】\n{laws}\n\n"
        f"【全文推进六拍】\n{stages}\n\n"
        f"【本方向校准】{CALIBRATION[key]}\n"
        "【硬不变量】绝不篡改数值、比较方向、训练/测试划分、复杂度阶、引用归属、量词顺序或前提条件；证据不足时诚实指出缺口。"
    )


def render_handbook_en(data: Record) -> str:
    """Generate the clean international English Scientific Writing Standard handbook (Schema 2.1)."""
    groups = data["groups"]
    g = groups["overall"]
    prov = data["provenance"]
    ctrl = data.get("control_group") or {}
    schema_v = data.get("schema_version", "2.1")
    ver_label = "v15.0" if schema_v >= "2.2" else "v7.1"
    binding = get_corpus_version_binding()
    rebuild_cmd = "python scripts/rebuild_corpus_v14.py" if schema_v >= "2.2" else "python scripts/build_empirical_standard_v7.py"
    lines = [
        f"# The Best Paper — Scientific Writing & Structural Standard ({ver_label} · Schema {schema_v} · N={g['n']} Verified Classics)",
        "",
        f"Distilled from **{g['n']} SHA-256 verified primary-source papers** across five research tracks"
        + (f" and benchmarked against **{ctrl['n']} frozen legacy controls + 50 unconfounded cross-month arXiv controls** (227 PDFs total) with single-source-of-truth live geometry+TOC reconciliation (`corpus_version={binding['corpus_version']}`, `corpus_sha256={binding['corpus_sha256'][:12]}`, cohort `{binding['cohort']}`, reconciled `intro_total_words` `n={binding.get('intro_words_measurable_n', 'n/a')}`)." if ctrl.get("n") else "."),
        "",
        "> **Methodological principle**: Quantitative distributions below are *descriptive structural priors*, never rigid acceptance quotas or acceptance predictors. High-leverage paper elevation comes from the **7 Deep Epistemic Construction Laws**, not lexical gaming.",
        "",
        "## 1. Seven Deep Epistemic Construction Laws",
        "",
    ]
    for law in SCIENTIFIC_CRAFT_CODEX:
        anchors = ", ".join(law["classic_anchors"])
        lines.extend([
            f"### {law['title_en']}",
            "",
            law["rule_en"],
            f"- *Primary-source anchors*: {anchors}.",
            "",
        ])

    lines.extend([
        "## 2. Empirical Structural Priors by Research Track",
        "",
        "| Track | N | Body Pages (Med) | Intro Words (IQR) | Fig 1 in Pages 1–2 | Explicit Questions (Med) |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for key in [*ALIASES, "overall"]:
        if key not in groups:
            continue
        row = get_benchmark_group(key)
        lbl = row.get("label_en") or key.replace("_", " ").title()
        lines.append(
            f"| {lbl} (`{key}`) | {row['n']} | {_number(row['metrics']['main_body_pages']['median'], 'en')} | "
            f"{_band(row, 'intro_total_words', 'en')} | {row['rates']['pct_fig1_page1_or_2']:.1f}% | "
            f"{_number(row['metrics']['explicit_questions_main']['median'], 'en')} |"
        )

    dp = _live_v14_discriminative_power(data.get("discriminative_power") or {})
    if dp:
        lines.extend([
            "",
            "## 3. Classics vs. Ordinary Control Group (Discriminative Power)",
            "",
            f"Measured with the **exact same unified parser** (`paperstudio.editorial.pdf_metrics` + v14 live geometry/TOC reconciliation on overlapping metrics) across {g['n']} verified classics and ordinary arXiv controls (two-sided Mann–Whitney U + Holm–Bonferroni correction):",
            "",
        ])
        if ctrl.get("confounders_note_en"):
            lines.extend([f"> {ctrl['confounders_note_en']}", ""])
        lines.extend([
            "| Metric | Classics (Med / Rate) | Controls (Med / Rate) | Cliff's δ (95% CI) | p_raw / p_adj | Interpretation |",
            "|---|---:|---:|---:|---:|---|",
        ])
        for k, stat in dp.items():
            if not isinstance(stat, dict):
                continue
            if stat.get("is_binary_rate") and stat.get("classic_rate_pct") is not None:
                c_disp = f"{stat['classic_rate_pct']:.1f}% ({stat.get('classic_positive_count', 0)}/{stat.get('classic_n', 0)})"
                o_disp = f"{stat['control_rate_pct']:.1f}% ({stat.get('control_positive_count', 0)}/{stat.get('control_n', 0)})"
            else:
                c_disp = _number(stat.get("classic_median"), "en")
                o_disp = _number(stat.get("control_median"), "en")
            ci = stat.get("cliffs_delta_ci95")
            delta_disp = f"{stat.get('cliffs_delta', 0.0):+.3f}" + (f" [{ci[0]:+.2f}, {ci[1]:+.2f}]" if isinstance(ci, list) and len(ci) == 2 else "")
            p_raw = stat.get("p_raw")
            p_adj = stat.get("p_adjusted")
            p_disp = f"{p_raw:.4f} / {p_adj:.4f}" if p_raw is not None and p_adj is not None else "—"
            lines.append(
                f"| `{k}` | {c_disp} | {o_disp} | {delta_disp} | {p_disp} | {stat.get('interpretation_en', '')} |"
            )

    fstrata = data.get("format_strata") or {}
    nat_stratum = fstrata.get("nature_science_journal") or {}
    if nat_stratum.get("note_en"):
        lines.extend(["", f"> **Format stratum note**: {nat_stratum['note_en']}"])

    if schema_v >= "2.2":
        lines.extend([
            "",
            "## 4. Ten Composable Scientific Reasoning Operations (Anti-Template Primitives)",
            "",
            "Use ONLY the operations justified by the manuscript's verified evidence. `OP10_direct_explanation` (Original / Quiet Clarity) is ALWAYS eligible to win.",
            "",
        ])
        for op in COMPOSABLE_REASONING_OPERATORS:
            lines.append(f"- **`{op['operator_id']}` ({op['name']})**: {op['purpose_en']}")

    lines.extend([
        "",
        f"## {'5' if schema_v >= '2.2' else '4'}. Reproducibility & Provenance",
        "",
        f"- Schema version: `{schema_v}` · Corpus binding: `{binding['corpus_version']}` (`{binding['corpus_sha256'][:12]}`, cohort `{binding['cohort']}`) · PyMuPDF `{prov.get('pymupdf_version', '')}`",
        "- Unified runtime & corpus parser: `paperstudio/editorial/pdf_metrics.py` + `paperstudio/corpus/data/descriptive_style_stats.json` (single source of truth across CLI, Web API, handbooks, and wheel)",
        f"- Rebuild cleanly from any checkout: `{rebuild_cmd}`",
        "",
    ])
    return "\n".join(lines)


def render_handbook(data: Record) -> str:
    """Generate the clean Chinese edition from the exact same Schema 2.1 snapshot."""
    groups = data["groups"]
    g = groups["overall"]
    prov = data["provenance"]
    ctrl = data.get("control_group") or {}
    schema_v = data.get("schema_version", "2.1")
    ver_label = "v15.0" if schema_v >= "2.2" else "v7.1"
    binding = get_corpus_version_binding()
    rebuild_cmd = "python scripts/rebuild_corpus_v14.py" if schema_v >= "2.2" else "python scripts/measure_best_paper_laws.py"
    lines = [
        f"# The Best Paper · 顶级科研论文写作与结构标准手册（{ver_label} · Schema {schema_v} · N={g['n']} 精选经典）",
        "",
        f"本手册基于 **{g['n']} 篇经 SHA-256 与原文核验的跨领域经典/顶会佳作**"
        + (f"，并与 **{ctrl['n']} 篇冻结旧对照 + 50 篇跨月跨赛道无污染 arXiv 对照组**（共 227 篇 PDF）按同一几何+目录单一真相源统一口径重算（`corpus_version={binding['corpus_version']}`，`corpus_sha256={binding['corpus_sha256'][:12]}`，队列 `{binding['cohort']}`，可测引言分母 `n={binding.get('intro_words_measurable_n', 'n/a')}`），确保 CLI、Web、手册与安装包 100% 一致。" if ctrl.get("n") else "提炼而成。"),
        "",
        "> **方法论底线**：所有统计区间仅为*结构先验与复读线索*，绝非硬性达标线、因果律或录用预测器。真正把论文“拉高一个维度”的核心是下面七条深层认识论构建法则，而非堆砌问号或转折词。",
        "",
        "## 一、七条深层认识论构建法则（Scientific Craft Codex）",
        "",
    ]
    for law in SCIENTIFIC_CRAFT_CODEX:
        anchors = " / ".join(law["classic_anchors"])
        lines.extend([
            f"### {law['title_zh']}",
            "",
            law["rule_zh"],
            f"- **经典锚点**：{anchors}",
            "",
        ])

    lines.extend([
        "## 二、五赛道实证结构先验（按研究问题与体裁参照）",
        "",
        "| 研究赛道 | 篇数 | 正文页（中位） | 引言词数（IQR） | 首图在前两页 | 显式问句（中位） |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for key in [*ALIASES, "overall"]:
        if key not in groups:
            continue
        row = get_benchmark_group(key)
        lines.append(
            f"| {row['label_zh']} (`{key}`) | {row['n']} | {_number(row['metrics']['main_body_pages']['median'], 'zh')} | "
            f"{_band(row, 'intro_total_words', 'zh')} | {row['rates']['pct_fig1_page1_or_2']:.1f}% | "
            f"{_number(row['metrics']['explicit_questions_main']['median'], 'zh')} |"
        )

    lines.extend(["", "### 各赛道写作校准", ""])
    for key in ALIASES:
        if key in groups:
            lines.append(f"- **{groups[key]['label_zh']}**：{CALIBRATION[key]}")

    dp = _live_v14_discriminative_power(data.get("discriminative_power") or {})
    if dp:
        lines.extend([
            "",
            "## 三、经典 vs. 普通论文对照组区分力检验",
            "",
        ])
        if ctrl.get("confounders_note_zh"):
            lines.extend([f"> {ctrl['confounders_note_zh']}", ""])
        lines.extend([
            "| 指标 | 经典（中位/占比） | 对照组（中位/占比） | Cliff's δ (95% CI) | p_raw / p_adj | 结论 |",
            "|---|---:|---:|---:|---:|---|",
        ])
        for k, stat in dp.items():
            if not isinstance(stat, dict):
                continue
            if stat.get("is_binary_rate") and stat.get("classic_rate_pct") is not None:
                c_disp = f"{stat['classic_rate_pct']:.1f}% ({stat.get('classic_positive_count', 0)}/{stat.get('classic_n', 0)})"
                o_disp = f"{stat['control_rate_pct']:.1f}% ({stat.get('control_positive_count', 0)}/{stat.get('control_n', 0)})"
            else:
                c_disp = _number(stat.get("classic_median"), "zh")
                o_disp = _number(stat.get("control_median"), "zh")
            ci = stat.get("cliffs_delta_ci95")
            delta_disp = f"{stat.get('cliffs_delta', 0.0):+.3f}" + (f" [{ci[0]:+.2f}, {ci[1]:+.2f}]" if isinstance(ci, list) and len(ci) == 2 else "")
            p_raw = stat.get("p_raw")
            p_adj = stat.get("p_adjusted")
            p_disp = f"{p_raw:.4f} / {p_adj:.4f}" if p_raw is not None and p_adj is not None else "—"
            lines.append(
                f"| `{k}` | {c_disp} | {o_disp} | {delta_disp} | {p_disp} | {stat.get('interpretation_zh', stat.get('interpretation_en', ''))} |"
            )

    fstrata = data.get("format_strata") or {}
    nat_stratum = fstrata.get("nature_science_journal") or {}
    if nat_stratum.get("note_zh"):
        lines.extend(["", f"> **体裁分层说明**：{nat_stratum['note_zh']}"])

    lines.extend([
        "",
        "## 四、十二维精细复核清单",
        "",
    ])
    for rule in _enrich_codex(data):
        lines.append(f"- **{rule['name_zh']}**：{rule['rule_zh']}")

    if schema_v >= "2.2":
        lines.extend([
            "",
            "## 五、十个可组合科学推理原语（Anti-Template 算子库）",
            "",
            "仅按稿件真实证据与读者障碍组合选用，绝不强套固定模板；`OP10_direct_explanation`（原文直陈清晰）始终有资格胜出：",
            "",
        ])
        for op in COMPOSABLE_REASONING_OPERATORS:
            lines.append(f"- **`{op['operator_id']}`（{op['name']}）**：{op['purpose_zh']}")

    lines.extend([
        "",
        f"## {'六' if schema_v >= '2.2' else '五'}、测量口径与复现",
        "",
        f"- 语料版本绑定：`{binding['corpus_version']}`（`{binding['corpus_sha256'][:12]}`，队列 `{binding['cohort']}`）· PyMuPDF `{prov.get('pymupdf_version', '')}`",
        "- 统一测量引擎：`paperstudio/editorial/pdf_metrics.py` + `paperstudio/corpus/data/descriptive_style_stats.json`（CLI、Web API、手册与 wheel 共用同一套真相源，零口径分裂）",
        f"- 任意干净仓库运行 `{rebuild_cmd}` 即可复现完整数据与手册。",
        "",
    ])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# v9.0 — 179-Paper (134 Classics vs 45 Controls) Three-Layer Semantic & Symbol Laws
# ---------------------------------------------------------------------------


def get_v9_three_layer_standard(paper_type: str = "overall") -> dict[str, Any]:
    """Return the 179-paper 3-layer (Semantic Genome x Distributional Flow x 42-Symbol) standard."""
    from paperstudio.v9.semantic_flow import load_v9_three_layer_laws

    laws = load_v9_three_layer_laws()
    canonical = map_paper_type_to_group(paper_type)
    profile = laws["five_track_profiles"].get(canonical)
    macro = laws["five_track_macro_quantiles"].get(canonical)
    return {
        "schema_version": laws["schema_version"],
        "counts": laws["counts"],
        "track": canonical,
        "track_profile": profile,
        "track_macro_quantiles": macro,
        "layer1_semantic_laws": laws["layer1_semantic_genome_laws"],
        "layer2_distributional_flow_laws": laws["layer2_distributional_semantic_flow_laws"],
        "layer3_symbol_laws_42": laws["layer3_symbol_and_rhythm_laws_42"],
        "cross_layer_correlations": laws["cross_layer_correlations"],
        "artifact_calibrations": laws["artifact_calibrations"],
    }


def format_v9_three_layer_prompt_en(paper_type: str = "overall") -> str:
    """Concise English-first 179-paper 3-Layer Exploratory Diagnostic Reference (reconciled with JSON!)."""
    std = get_v9_three_layer_standard(paper_type)
    trk = std["track"]
    lines = [
        f"=== PAPER STUDIO · 179-PAPER THREE-LAYER SCIENTIFIC WRITING REFERENCE (track={trk}) ===",
        f"Archived v9 sample of {std['counts']['classics']} classics and {std['counts']['controls']} arXiv controls. "
        "Field-level coverage is unverified. Sampling confounds limit interpretation of group differences.",
        "EPISTEMIC RULE: Treat all corpus distributions as EXPLORATORY DIAGNOSTICS, never hard quotas or templates.",
        "Corpus Diversity Fact: 134 classics span 98 distinct exact intro move sequences (max frequency 9/134) and",
        "60 distinct hook x topology x figure-role combinations; only 5/134 combine PARADOX_CONTRADICTION + PARADOX_PROOF Fig 1.",
        "",
        "LAYER 1 — SEMANTIC GENOME OBSERVATIONS (134 Classics vs 45 Controls, exact JSON figures):",
        "  1. Hook distribution: UNIFYING_REDUCTION (32), GRAND_BOTTLENECK_BREAKTHROUGH (29), IMPOSSIBILITY_OR_BARRIER_BREAK (24),",
        "     HIDDEN_MECHANISM_DETECTIVE (18), PARADOX_CONTRADICTION (15), SCALING_OR_EMERGENCE_ANOMALY (12), INCREMENTAL_GAP_FILL (4 = 3.0% vs 53.3% controls).",
        "  2. Topology: 95/134 single-primitive + 20/134 dual-axis (85.8% combined); 11 multi-module pipelines & 8 diagnostic suites are also valid.",
        "  3. Early payoff vs premature closure: FIRST_PAYOFF separates strongly (79.1% vs 31.1%), whereas closes_debt_by_page2 does NOT (79.1% vs 86.7%, p=0.368).",
        "     After PRIMITIVE_SWAP, 98/125 (78.4%) transitions deliver an immediate INTUITION_BRIDGE (43) or FIRST_PAYOFF (55).",
        "  4. Zero Decorative Pipeline Boxes (0.0% in 134 classics vs 20.0% controls); 26/134 classics have no early figure.",
        "  5. Ordinal means (JSON): primitive_radiation 4.679 vs 2.956 (delta=0.824); prediction_error_strength 4.381 vs 2.089 (delta=0.875).",
        "",
        "LAYER 2 — DISTRIBUTIONAL SEMANTIC FLOW (Exploratory Diagnostics — NEVER primary quality scores!):",
        "  - Q1->Q4 lexical persistence: 32.39% classics vs 27.72% controls (delta=+0.458, q<1e-4).",
        "  - Escalation ratio: 1.4395 overall (1.3945 LLM/RL median) vs 1.3690 controls (delta=+0.269, q=0.0345).",
        "  - True continuity is INFERENTIAL (same scientific object gaining new deductive/experimental roles), NOT lexical repetition.",
        "",
        "LAYER 3 — MICRO-SYMBOL DIAGNOSTICS (13 features at q<0.01; 18 features at q<0.05 across tracks):",
        "  - Literal Page-1 question marks have ZERO separation (median 0 vs 0, delta=0.013, q=0.9259): measure reader-generated questions instead.",
        "  - Check whether evaluative adverbs have evidence and whether parentheses obscure theorem conditions.",
    ]
    prof = std.get("track_profile")
    macro = std.get("track_macro_quantiles")
    if prof and macro:
        iw = macro["intro_total_words"]
        fg = macro["main_body_figures"]
        tb = macro["main_body_tables"]
        lines.extend([
            "",
            f"TRACK-SPECIFIC PROFILE ({prof['label_en']} · n={macro['n']} classics):",
            f"  - Advisory Intro Words [p25/p50/p75]: {iw['p25']}/{iw['p50']}/{iw['p75']} | Figs: {fg['p25']}/{fg['p50']}/{fg['p75']} | Tables: {tb['p25']}/{tb['p50']}/{tb['p75']}",
            f"  - Dominant Topology: {prof['dominant_topology']}",
            f"  - Dominant Fig 1 Role: {prof['dominant_fig1_role']} (Fig 1 p50 page={macro['fig1_page']['p50']}, in_intro={macro['fig1_in_intro_pct']}%)",
            f"  - Related Work Placement: {prof['recommended_rw_placement']}",
            "  - Track Red Lines:",
            *[f"    * {rl}" for rl in prof["red_lines_en"]],
        ])
    return "\n".join(lines)


def format_v10_first_principles_prompt_en(paper_type: str = "overall") -> str:
    """Paper Studio v10.0 First-Principles Scientific Exposition Constitution (Anti-Goodhart & Executable Mental Models)."""
    base_ref = format_v9_three_layer_prompt_en(paper_type)
    v10_lines = [
        "",
        "=== PAPER STUDIO v10.0 · FIRST-PRINCIPLES EXECUTABLE MENTAL MODEL CONSTITUTION ===",
        "1. CORE TARGET — EXECUTABLE MENTAL MODEL:",
        "   Give the reader a compact operational model with which they can independently anticipate a failure,",
        "   derive a consequence, predict an experiment, or feel that a pivotal formula answers the exact question",
        "   they just formed. Every passage must earn its space by either (a) updating justified belief I(H; X_t | X_{<t})",
        "   or (b) reducing the cognitive cost of correctly applying previously established knowledge.",
        "",
        "2. 12 SCIENTIFICALLY ELIGIBLE ROUTES (NEVER force one template; 'Controlled Incremental Discovery' is first-class!):",
        "   (1) Constructive paradox (feasible baseline vs worse observed outcome),",
        "   (2) Executable adversarial game (distinct opposing objectives + update + equilibrium),",
        "   (3) Structural deletion & replacement (removed component -> explicit conservation obligations),",
        "   (4) Physical bottleneck inversion (proxy cost diverges from measured bottleneck),",
        "   (5) Exact mathematical reduction (explicit invariant/cancellation under stated assumptions),",
        "   (6) Constructive reparameterization (change of variables exposes tractable structure),",
        "   (7) Phenomenon discovery (reproducible trajectory/regime; keep observation separate from unproven cause),",
        "   (8) Mechanism discrimination (competing hypotheses make opposing predictions under intervention),",
        "   (9) Representation of structural constraint (explicit geometric/algebraic requirement),",
        "   (10) Measurement & abstraction (unifying countable abstraction),",
        "   (11) System-level capability demonstration (rigorously scoped benchmark capability),",
        "   (12) Controlled incremental discovery (clean axis isolation WITHOUT fabricated drama or false consensus).",
        "",
        "3. ANALOGY DEFAULT-OFF GATE (7 FALSIFIABLE TESTS — if ANY test fails, use precise literal exposition!):",
        "   (a) Role correspondence (every actor/variable maps cleanly without conflation),",
        "   (b) Transition execution (predicts a concrete state update),",
        "   (c) Counterfactual transfer (perturbing a prior/objective predicts the matching technical shift),",
        "   (d) Failure prediction (a real failure mode derives from the mapped mechanism),",
        "   (e) Equilibrium/invariant conditions stated explicitly,",
        "   (f) Boundary disclosure (explicitly state where the analogy stops applying),",
        "   (g) Wins blind ablation against equally clear literal exposition.",
        "",
        "4. WHOLE-PAPER INFERENTIAL CONTINUITY & FORMULA INEVITABILITY:",
        "   - Do NOT front-load Page 1 and abandon §3-§5 into unmotivated proof teleprompting or magic constants.",
        "   - Before every pivotal equation or theorem, state the exact mathematical requirement it resolves so",
        "     readers expect its dominant dependencies before seeing the symbols.",
        "   - Every substantive edit MUST carry an auditable rationale (observed problem, reader misconception,",
        "     global upstream/downstream dependencies, preserved scientific invariants, and falsifiable reader test).",
    ]
    return base_ref + "\n" + "\n".join(v10_lines)
