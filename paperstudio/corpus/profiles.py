"""Multi-dimensional editorial profiles across paper types, domains, and venues.

Combines universal reading-experience principles with specialized guidance by
contribution type, AI/scientific domain, and target venue—without forcing papers
into a single story template.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

DATA_DIR = Path(__file__).resolve().parent / "data"

EDITORIAL_PROFILES: dict[str, Any] = {
    "common": [
        "先让普通领域读者看到一个他能亲自判断的具体动作或事实；试把方法名、缩写和夸赞词全部删掉，句子是否依然指向真实科学问题？",
        "如果沿用常规思路，读者有根据期待什么？哪一处观测、构造、反例或等式要求他修正判断？若本身是安静清晰的证明或简化，不要硬造戏剧冲突。",
        "读者能自己走完的最短推理是哪一步？把必要条件与符号放在这一步之前。摘要直接给答案和核心条件，正文留给为什么、代价和边界。",
        "揭晓答案后给出失效条件或边界。读完几天后，读者在午饭时能用三句话复述什么？回到实验室改动哪个条件，就能得到一个可能失败的新问题？",
    ],
    "types": {
        "theory": {
            "label": "理论论文 (Theory)",
            "entry": "保留两个能手算的世界或最接近的已知界。先让最强旧结论算一次，指出它遗漏的区分量；若主贡献是证明，让最自然的证明走到精确失效行。",
            "turn": "明确究竟是量词顺序、资源、信息结构、几何还是假设让结论翻转；用最小特例兑现正式定理，并配一段 5–10 行的证明直觉素描。",
            "figure": "先比较一行对齐公式和一张图。仅当相图、可行域或难例结构在视觉上更清晰时才画图；纯代数清晰时允许无图。",
            "guard": "严格区分存在性与算法构造、上界与必要条件、渐近阶与有限样本常数、逐分布与一致界；量词顺序 ∀/∃ 绝不翻转。",
            "default_bottlenecks": [
                "quiet_theoretical_clarity",
                "unmotivated_equation",
                "proof_intuition_sketch",
                "counterexample_design",
            ],
        },
        "architecture": {
            "label": "创新架构 (Architecture)",
            "entry": "在读者熟悉的现有结构中追踪一条真实输入、特征或梯度路径，指出具体瓶颈或默认前提，再展示改动或删除部件后的新路径。",
            "turn": "用同符号公式对照或单张路径图只突出改变的那 1–2 个算子，并说明这处改动解除了什么约束、保留了什么不变性或付出了什么代价。",
            "figure": "首图呈现最关键的失败现象或极简结构差异；若声称更快/更省显存，必须同框报告 FLOPs、内存 IO、真实延迟与等预算对照。",
            "guard": "严格区分表达能力与可优化性、理论 FLOPs 与真实硬件耗时；若同时改了多处模块与训练配方，不得把整套系统收益全归给单一模块。",
            "default_bottlenecks": [
                "equation_diff_against_baseline",
                "proxy_vs_real_metric",
                "scale_trumps_bias_reversal",
                "diagnostic_synthetic_task",
            ],
        },
        "mechanism": {
            "label": "创新机制 / 原理解析 (Mechanism)",
            "entry": "写出两个竞争性解释都能拟合的现象，或让读者在最小更新步/最小合成任务上看到旧机制的第一处失效。",
            "turn": "先验证干预确实改变了目标因素，再比较两个解释预测分叉的方向；若为数学新机制（如重参数化/变量代换），先停在卡住的项再展示消去或简化的一步。",
            "figure": "成对面板：左看干预或机制触发是否生效，右看下游行为或理论预测是否按预期分叉；示意图与实测曲线严格分标。",
            "guard": "类比只搬运结构对应并显式写明失效点；相关不等于因果；保留反例、替代解释和未证猜想。",
            "default_bottlenecks": [
                "algebraic_cancellation_twist",
                "bottleneck_to_substitution",
                "piecewise_objective_intuition",
                "honest_negative_result",
            ],
        },
        "algorithm": {
            "label": "新算法 / 优化 (Algorithm)",
            "entry": "让读者亲手执行一次熟悉算法的单步更新，精准标出哪一步多付了计算、丢失了信息、引入了偏差或破坏了稳定性。",
            "turn": "展示最小改动后的单步更新与可手算首步伪代码，说明新增状态/内存/通信开销，并在等预算下检验收益是否兑现。",
            "figure": "并排伪代码差异或单步目标函数分段剖面图；若公式和伪代码已足够自明，不强行画框图。",
            "guard": "统一停止准则、步数/样本/算力预算；分别核算理论迭代次数与真实墙钟时间；明确区分近似重排与精确等价。",
            "default_bottlenecks": [
                "piecewise_objective_intuition",
                "algorithm_before_after",
                "skeptical_objection_preemption",
            ],
        },
        "empirical": {
            "label": "实证规律 / 缩放与消融 (Empirical)",
            "entry": "把两种常见经验或既有规律放到同一受控协议下，定位差异究竟来自区间、切片、超参耦合还是基准口径。",
            "turn": "用多种独立估计或系统消融交叉验证关键变量，并主动定位前人结论与本文结论分叉的具体实验机制。",
            "figure": "横轴优先采用可比资源（参数量、FLOPs、训练 tokens、采样步数），先给全区间与不确定度，再给局部机制切片。",
            "guard": "保留负结果、分母、随机种子、重复次数与评测协议；绝不把有限基准上的经验规律夸大为普适定理。",
            "default_bottlenecks": [
                "challenging_prior_law",
                "component_ablation_discipline",
                "converging_evidence_lines",
                "honest_negative_result",
            ],
        },
        "systems": {
            "label": "AI 系统 / 硬件感知 (Systems)",
            "label_en": "AI Systems & Hardware-Aware Algorithms",
            "entry": "从真实硬件瓶颈（带宽、片上缓存、通信、批大小=1 延迟）切入，指出理论代理指标为何与真实端到端耗时背离。",
            "entry_en": "Enter from the physical hardware bottleneck (memory bandwidth, SRAM/HBM, communication, batch-1 latency) and show why theoretical FLOPs diverge from wall-clock time.",
            "turn": "把硬件层次参数与算法访存/调度步骤放到同一视图中，证明或实测系统改进来自消除真正瓶颈而非牺牲精度或隐藏预处理。",
            "turn_en": "Place hardware hierarchy parameters alongside memory-access/scheduling steps, demonstrating that wall-clock gains come from eliminating the true bottleneck without hiding preprocessing or degrading accuracy.",
            "figure": "硬件存储层次/带宽数据 + 端到端耗时拆解同图对照，标明硬件型号、精度、批大小、序列长度与基线实现版本。",
            "figure_en": "Pair hardware hierarchy/bandwidth diagrams with end-to-end latency breakdowns specifying GPU model, precision, batch size, sequence length, and baseline kernel version.",
            "guard": "区分核函数加速与端到端训练加速、FLOPs 减少与真实耗时下降、吞吐与尾延迟；明确标出加速失效的区间。",
            "guard_en": "Distinguish kernel speedup from end-to-end training speedup, FLOP reduction from wall-clock gain, and throughput from tail latency; explicitly state regimes where speedup vanishes.",
            "default_bottlenecks": [
                "proxy_vs_real_metric",
                "systems_hardware_grounding",
                "paradox_motivation",
                "skeptical_objection_preemption",
            ],
        },
        "nature_science_ai4s": {
            "label": "AI for Science / 自然科学与物理建模 (AI4S)",
            "label_en": "AI for Science & Scientific Modeling",
            "entry": "先用清晰无行话语言锚定具体物理/生物/化学对象、守恒量与观测尺度，再交代现有数值或学习方法在哪个尺度/机制上失效。",
            "entry_en": "Anchor the exact physical, biological, or chemical system, conservation laws, and measurement scale before identifying where prior numerical or ML methods break down.",
            "turn": "将物理对称性、算子结构或先验约束精确绑定到模型自由度，用受控基准与机理探针证明收益来自物理结构而非参数堆叠。",
            "turn_en": "Bind physical symmetries, operator structure, or domain constraints directly to model degrees of freedom, and isolate structural gains from parameter count via controlled benchmarks and mechanism probes.",
            "figure": "并列呈现物理场/谱/误差演化与定量指标，明确网格分辨率、参数量、边界条件、不确定度与失效工况。",
            "figure_en": "Pair physical field/spectral visualizations with quantitative error curves, explicitly stating grid resolution, parameter counts, boundary conditions, uncertainty, and failure regimes.",
            "guard": "严格区分同网格多分辨率评估与零样本跨网格迁移、仿真误差与真实湿实验/观测验证、渐近参数阶与实际运行耗时。",
            "guard_en": "Strictly distinguish same-grid multi-resolution comparisons from zero-shot cross-grid transfer, simulation accuracy from experimental validation, and asymptotic parameter scaling from runtime.",
            "default_bottlenecks": [
                "proxy_vs_real_metric",
                "figure_caption_self_contained",
                "component_ablation_discipline",
                "honest_negative_result",
            ],
        },
    },
    "domains": {
        "general": {
            "label": "通用 AI / 机器学习",
            "focus": "选取目标读者最熟悉的具体对象作为入口，不强行套用其他领域的比喻或故事套路。",
        },
        "optimization": {
            "label": "优化与学习理论",
            "focus": "固定目标函数、信息集、步长与梯度/查询预算；显式区分凸/非凸、光滑/非光滑、期望/高概率与渐近/有限步结论。",
        },
        "statistics": {
            "label": "统计学习与因果推断",
            "focus": "明晰总体量、样本量、估计对象、可识别性条件、误差度量与分布假设；区分边际保证与条件保证。",
        },
        "vision": {
            "label": "计算机视觉",
            "focus": "对齐输入分辨率、预训练数据规模、数据增强与算力预算；避免只挑好看个例，诚实报告小数据与大数据区间差异。",
        },
        "generative": {
            "label": "生成模型（扩散 / 流匹配 / VAE / GAN）",
            "focus": "区分训练目标、采样调用次数 (NFE)、似然 (NLL/bpd) 与感知质量 (FID)；明确指出理想连续分析与有限步离散采样之间的距离。",
        },
        "language": {
            "label": "大语言模型与自然语言处理",
            "focus": "区分训练并行与自回归推理串行、序列长度/KV 缓存开销、预训练规模与微调/对齐协议；核查数据污染与评测分母。",
        },
        "rl": {
            "label": "强化学习与序列决策",
            "focus": "明确交互协议、可观测历史、在线/离线样本成本、回报方差、随机种子数与超参敏感性；区分理论单调改进与经验表现。",
        },
        "multimodal": {
            "label": "多模态学习",
            "focus": "核查各模态的真实边际贡献与单模态捷径、图文对齐的数据规模与清洗来源、零样本提示模板敏感性与社会偏差边界。",
        },
        "ai_for_science": {
            "label": "AI for Science / 几何与物理建模",
            "focus": "讲清物理/化学对象、对称性与守恒量（如 E(n) vs SE(3) 手性差异）、仿真精度与真实实验测量之间的外推边界。",
        },
        "systems": {
            "label": "MLSys / 硬件感知算法",
            "focus": "固定硬件型号、数值精度、批大小与强基线内核；分别报告算力、访存、显存峰值、端到端吞吐与尾延迟。",
        },
    },
    "venues": {
        "GENERAL": "从科学贡献本身和目标读者的认知顺序出发组织结构，投稿前单独核对当届官方征稿与格式规范。",
        "ICML": "优先呈现一个会因新结果而改变的机器学习判断或实证洞见，提供公平基线、清晰限制与可复核推导。",
        "COLT": "先精准交代最强已知结论与数学缺口，严格标明量词、参数域、对数因子与开放问题；切忌虚构理论包装。",
        "NeurIPS": "让相邻 AI 领域的读者也能在首页通过极简例子或直觉冲突进入问题，随后用严谨定理或受控实验兑现，并认真撰写 Limitations。",
        "ICLR": "聚焦表征、优化动力学或学习机制，用有区分力的干预、反例或系统消融把竞争性解释拆开。",
        "ALT": "清晰刻画交互协议、信息先后顺序与学习界，严禁把离线保证混入在线协议。",
        "AISTATS": "固定生成模型、统计风险、可识别性与不确定度量化，明确有限样本与渐近条件。",
        "UAI": "分清可观测与不可观测变量、相关与因果识别条件以及决策代价。",
        "CVPR": "视觉定性对比必须同输入/同尺度且与定量指标互验，清晰说明训练数据、算力与失败样本。",
        "ACL": "从具体语言/推理现象建立受控对照，核查语言覆盖、标注偏差、提示敏感性与错误分析。",
        "JMLR": "适合完整深度的长文展开：给清晰阅读路线图，让每个关键定义尽快导出可手算推论或证明素描。",
        "TMLR": "强调科学正确性、可复现性与清晰边界，不以夸大 SOTA 为导向，诚实报告负结果与适用范围。",
        "Nature_Science": "首段用无行话科学语言点明广泛科学难题与突破边界，主文突出核心发现与可复核图证，细节严格下沉至 Methods。",
    },
}


_VENUE_ALIASES = {
    "NIPS": "NEURIPS",
    "NEURIPS": "NEURIPS",
    "NATURE": "NATURE_SCIENCE",
    "SCIENCE": "NATURE_SCIENCE",
    "NATURE_SCIENCE": "NATURE_SCIENCE",
}


def get_editorial_brief(
    paper_type: str = "theory",
    domain: str = "general",
    venue: str = "GENERAL",
) -> dict[str, Any]:
    """Compose a 4-layer editorial brief without forcing a single template."""
    ptype = paper_type.lower().strip()
    dom = domain.lower().strip()
    ven_raw = venue.strip()
    ven_upper = ven_raw.upper()
    ven_key = _VENUE_ALIASES.get(ven_upper, ven_upper)

    type_info = EDITORIAL_PROFILES["types"].get(ptype)
    if type_info is None:
        if ptype in ("ai_for_science", "ai4s", "nature", "science", "nature_science"):
            ptype = "nature_science_ai4s"
            type_info = EDITORIAL_PROFILES["types"]["nature_science_ai4s"]
            type_fallback = False
        elif ptype == "architecture_mechanism":
            ptype = "architecture"
            type_info = EDITORIAL_PROFILES["types"]["architecture"]
            type_fallback = False
        elif ptype == "llm_rl_empirical":
            ptype = "empirical"
            type_info = EDITORIAL_PROFILES["types"]["empirical"]
            type_fallback = False
        else:
            ptype = "theory"
            type_info = EDITORIAL_PROFILES["types"]["theory"]
            type_fallback = True
    else:
        type_fallback = False

    dom_info = EDITORIAL_PROFILES["domains"].get(dom)
    if dom_info is None:
        dom = "general"
        dom_info = EDITORIAL_PROFILES["domains"]["general"]
        domain_fallback = True
    else:
        domain_fallback = False

    venue_map = {k.upper(): v for k, v in EDITORIAL_PROFILES["venues"].items()}
    venue_fallback = ven_key not in venue_map
    venue_note = venue_map.get(ven_key, EDITORIAL_PROFILES["venues"]["GENERAL"])

    # Load legacy v3 venue markdown guide path if available
    legacy_venue_file = DATA_DIR / "legacy_v3" / f"{ven_key.lower()}.md"
    legacy_guide = (
        legacy_venue_file.read_text(encoding="utf-8")
        if legacy_venue_file.is_file()
        else None
    )

    return {
        "paper_type": ptype,
        "paper_type_label": type_info["label"],
        "domain": dom,
        "domain_label": dom_info["label"],
        "venue": ven_raw or "GENERAL",
        "fallbacks": {
            "type": type_fallback,
            "domain": domain_fallback,
            "venue": venue_fallback,
        },
        "common_principles": EDITORIAL_PROFILES["common"],
        "type_guidance": {
            k: v for k, v in type_info.items() if k not in ("label", "default_bottlenecks")
        },
        "default_bottlenecks": type_info["default_bottlenecks"],
        "domain_focus": dom_info["focus"],
        "venue_guidance": venue_note,
        "legacy_venue_guide": legacy_guide,
        "caution": "编辑建议与精选范例用于启发科学表达，不能替代当届官方投稿规则，也不构成录用预测。",
    }
