<div align="center">

# The Best Paper

### *把内容扎实、公式密集、读起来费力的科研论文，打磨成同行愿意一口气读完、几天后依然记得住的顶级佳作。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/实证写作标准-110%20篇独立核验顶级论文-7c3aed?style=flat-square" alt="110 篇实测标准">
  <img src="https://img.shields.io/badge/双模型双向盲审-16%2F16%20全胜通过-059669?style=flat-square" alt="16/16 双模型盲审">
  <img src="https://img.shields.io/badge/自动化测试-432%20Passed-16a34a?style=flat-square" alt="432 Passed">
  <img src="https://img.shields.io/badge/本地优先-零遥测-0f172a?style=flat-square" alt="Local-First">
</p>

[English](./README.md) · **简体中文** · [110 篇 360° 完整写作手册](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **ResNet 论文问了一个让所有人瞬间停下来思考的问题：更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> 顶级论文的魅力，是在关键公式出现之前，读者心里就已经自然冒出了那个问题。
>
> **The Best Paper**（内置核心引擎 *Paper Studio*）是一个开源、本地优先的科研论文诊断、重构与 1:1 双边 PDF 交互审阅工作台。它从 **110 篇真实顶级原论文 PDF**（含 *ResNet*、*Attention*、*GAN*、*AlphaFold 2*、*GraphCast*、*GPT-3*、*ControlNet*、*VAR*、*Flow Matching* 及 **17 篇 Nature / Science / AI4Science** 经典）中预提炼出 **360° 全文结构与多维写作标准**，并内置 **确定性科学主张守卫**、**两阶段先审批再改稿闭环**、**全稿上下文连贯缝合器** 与 **单/双 Harness 独立上下文逐条打分**。

<p align="center">
  <img src="./docs/assets/studio-dual-pdf.png" alt="Paper Studio 1:1 双边彩色字色 PDF 精读工作台" width="96%" />
  <br />
  <sub><b>1:1 双边原版/改后彩色字色 PDF 工作台：</b>左栏 9 色字色直标问题区间、右栏翠绿标出改后提升，0px 对齐连续滚动、逐句红绿对照、独立上下文逐条评分、多选合并精修指令与一键导出审批包/对比包。</sub>
</p>

---

## 为什么普通 AI 润色反而会毁掉好论文？

把一篇硬核论文直接丢给通用大模型“帮我润色”，最常出现四大灾难：

| 通用 AI 润色的典型病灶 | **The Best Paper** 的工程解法 |
|---|---|
| **AI 助教腔与反问句刷屏**——在一步平凡推导前强行塞 20–30 个设问句，把作者原本锋利的金句磨成平庸教科书 | 基于 **110 篇顶级论文实测**：全篇正文显式问句中位数仅为 **`0` 句（IQR `0–2`）**。内置确定性 `question_flood_ai_tone` 拦截器与原著佳句保护规则。 |
| **悄悄篡改数学与科学事实**——调换全称/存在量词顺序、漏掉假设条件、颠倒对比方向或编造引用文献 | **确定性科学主张守卫** + **CrossRef/OpenAlex/arXiv 防幻觉文献反查** + **科学保真一票否决（Factual-Error-First Veto）**。 |
| **局部拼贴、上下文断层**——改前段删掉了后段 `such a concept` 的先行词，或把引言改成问答腔却把相关工作留成专著腔 | **全稿上下文连贯引擎**（`Coherence Charter` + 跨波次 `Running Ledger` + `Stage 5.5` 合并后全稿缝合 + 指代断裂/图注抄正文/冷启动跨节确定性审计）。 |
| **黑盒乱改、无法把关**——不打招呼直接大改整篇 `.tex`，审稿人和合作者无从讨论每处改动的利弊 | **两阶段人审闭环**：Gate 1 先列全量问题（经双独立会话或双 Harness 交叉复核）并导出审批包 → **你审批同意** → Gate 2 全稿连贯优化 → Gate 3 独立上下文逐条打分 → Gate 4 导出修改前后完整对比包发给 ChatGPT / Codex / Gemini 讨论。 |

---

## 110 篇顶级论文 360° 预提炼永久标准（O(1) 离线直接复用）

项目已提前对 **110 份独立 SHA-256 核验的顶级原论文 PDF** 完成 360° 实测（覆盖 **5 大研究赛道**、**59 项量化指标**、**18 篇逐页精读**与**十二维审改准则 `CRAFT_CODEX_12D`**），固化在包内随时零耗时复用，拒绝千篇一律模板化：

| 研究赛道 | 篇数 | 正文页 / 一级节（中位） | 正文篇幅预算（引言 / 相关 / 方法 / 实验 / 讨论 %） | Related Work 位置（第2节 / 后置 / 引言内嵌） | 显式问句 | 图注五词重合 | 式后释义 |
|---|---:|---:|---|---|---:|---:|---:|
| **全样本总标杆 (`overall`)** | **110** | 11 页 / 6 节 | `12.7 / 6.0 / 39.0 / 27.3 / 5.3` | `23.6% / 20.0% / 37.3%` | **0 句** (0–2) | **2.21%** | **44.4%** |
| **自然科学与 AI4Science** | **17** | 13 页 / 5 节 | `12.0 / 0.0 / 40.2 / 31.0 / 6.3` | `11.8% / 17.7% / 58.8%` | 0 句 | 2.77% | 66.7% |
| **理论 (`theory`)** | **22** | 14.5 页 / 6 节 | `14.6 / 0.0 / 56.6 / 15.4 / 3.3` | `18.2% / 9.1% / 54.6%` | 2 句 | 1.70% | 31.3% |
| **架构与机制 (`architecture_mechanism`)** | **29** | 10 页 / 6 节 | `12.7 / 6.2 / 40.8 / 27.5 / 5.0` | `17.2% / 20.7% / 37.9%` | 0 句 | 2.19% | 55.0% |
| **生成与视觉 (`generative_vision`)** | **23** | 9 页 / 6 节 | `11.2 / 9.7 / 36.2 / 28.9 / 5.6` | `43.5% / 17.4% / 21.7%` | 0 句 | 1.56% | 47.2% |
| **LLM / RL / 实证 (`llm_rl_empirical`)** | **19** | 10 页 / 6 节 | `13.8 / 7.1 / 26.4 / 43.0 / 7.1` | `26.3% / 36.8% / 15.8%` | 1 句 | 2.31% | 43.8% |

<p align="center">
  <img src="./docs/assets/studio-360-standard.png" alt="110 篇顶级论文 360° 全文结构解剖与十二维审改准则" width="96%" />
  <br />
  <sub><b>科学魅力与 360° 规律实验室：</b>实时对照当前稿件（原稿 → 改后）与匹配赛道的引言六槽位预算、五幕张力曲线、合并全稿连贯性体检、5 赛道 360° 宏观结构对照表与 <code>CODEX 12D</code> 准则。</sub>
</p>

---

## 核心工作流：先审批再优化，按配置启用单/双 Harness 独立评审

```mermaid
flowchart LR
    A["导入原始论文\n(.tex / .md / .pdf)"] --> B["Gate 1：仅诊断列全量问题\n（正文零改动）"]
    B --> B2["独立交叉复核\n单 Harness：新开第二独立会话\n双 Harness：双模型对抗复核"]
    B2 --> C{"作者审批拍板\n对话内审批 或 导出\n问题审批包 (.zip)"}
    C -->|批准清单| D["Gate 2：全稿连贯优化\n连贯宪章 + Stage 5.5 缝合\n+ Tectonic 1:1 双边 PDF"]
    D --> E["Gate 3：独立上下文逐条打分\n（按指令配置 1 或 2 Harness）\n科学保真一票否决 + 4 维 1-10 分"]
    E --> F["Gate 4：可视化精读与导出\n修改对比包 (.zip) 给 ChatGPT/Codex/Gemini 讨论\n+ 多选勾选一键复制继续精修指令"]
```

- **严格按需选择单/双 Harness**：默认不升配——未要求双 Harness 时自动启用**单 Harness 双独立上下文会话**（初诊与复核/打分完全隔离）；仅在你调用时主动指定双 Harness（如 `--harnesses 2` 或指令要求 Codex + Antigravity 双审）时才启动双模型独立评判。

---

## 实证验收：三轮双模型 4 角色双向盲审全透明记录

在真实 **COLT 2026 理论论文**（*Proper Sample Compression Requires Exponential Size*）上，我们执行了三轮严格全隔离、正反换位（消除位置偏差）的双模型多角色双向盲审（`领域主席 AC`、`跨领域同行读者`、`严苛审稿人 #2`、`科学写作主编` × **Codex Astra 6.3** 与 **Antigravity Gemini Neon** × 正/反双序 = **每轮 16 份独立评审**，强制执行科学保真一票否决）：

| 盲审轮次 | 真实暴露的问题与迭代依据 | Codex Astra 6.3（4 对 / 8 评） | Antigravity Gemini Neon（4 对 / 8 评） | 科学保真通过 | 双向一致改后胜出 |
|---|---|---:|---:|---:|---:|
| **Round 1**（旧 v5.0） | 诚实暴露过度改写：插入近 30 处机械 FAQ 反问、削平原著金句 | 改后 4 / 原稿 4（2 对翻转） | 改后 1 / 原稿 7（1 对翻转） | 16 / 16 | 1 / 8 对 |
| **Round 2**（v6.2 初版） | 清零 FAQ 刷屏（问句 5→5）；**Astra 6.3 科学保真一票否决 + 逐条打分器精准抓出 2 处新增句的量词瑕疵**及图 2 虚线碰撞 | 0 / 8（一票否决成功拦截！） | 改后 5 / 原稿 3 | 7 / 16 | 0 / 8 对 |
| **Round 3**（v6.2 终版） | 修复 2 处量词与图 2 虚线间距，零 AI 腔，全稿连贯 `96/100` | **改后 8 / 原稿 0（4/4 对全胜）** | **改后 8 / 原稿 0（4/4 对全胜）** | **16 / 16 (100%)** | **8 / 8 对 (100% 全胜)** |

- **Round-3 七维度净提升（16 份独立评审均值，1–10 分）**：公式与图表清晰度 **`+1.13`**（8.08→9.21）、午饭三句话记忆点 **`+0.64`**（8.53→9.17）、全稿连贯性 **`+0.63`**（8.51→9.14）、好奇心牵引力 **`+0.53`**（8.52→9.05）、科学保真度 **`+0.22`**（9.32→9.54）、引言节奏 **`+0.18`**（8.51→8.69）。

<p align="center">
  <img src="./docs/assets/studio-blind-eval.png" alt="Astra 6.3 × Neon 16/16 双模型多角色双向盲审实测仪表盘" width="96%" />
  <br />
  <sub><b>双模型多角色双向盲审面板：</b>正反双序消偏差、事实否决计数、七维度直观对照条与残余瑕疵诚实披露。</sub>
</p>

---

## 30 秒快速上手

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 1. 安装核心包（MIT 许可，内置离线 React + KaTeX 工作台）
pip install -e .
# 可选：启用高清原版 PDF 渲染与句级框定位（PyMuPDF，AGPL-3.0）
pip install -e ".[pdf]"

# 2. 环境体检 & O(1) 查看 110 篇 360° 预提炼标准
paperstudio doctor
paperstudio standard --type nature_science_ai4s

# 3. 两阶段审批 + 改稿 + 独立打分 + 可视化工作台
paperstudio open ./my_paper/main.tex --project ./my_paper.paperproject
paperstudio citations ./my_paper.paperproject --online
paperstudio diagnose ./my_paper.paperproject --provider codex_cli --model gpt-6.3-astra --harnesses 1 --consent
# （审阅并同意清单后）
paperstudio analyze ./my_paper.paperproject --provider codex_cli --model gpt-6.3-astra --depth standard --consent
paperstudio compile-pdf ./my_paper.paperproject --mode preview
paperstudio score-edits ./my_paper.paperproject --provider codex_cli --model gpt-6.3-astra --harnesses 1 --consent
paperstudio studio ./my_paper.paperproject
```

- **作为 Agent Skill 使用**：直接安装 [`skill/paper-studio/SKILL.md`](./skill/paper-studio/SKILL.md) 或运行 `paperstudio package-skill ./dist/paper-studio-skill.zip` 打包自包含 Skill。
- **开源许可与边界说明**：本项目主体采用 [**MIT License**](./LICENSE)；可选 `[pdf]` 扩展依赖 **PyMuPDF (AGPL-3.0)**，不安装仍可完整使用核心 CLI、无损源码解析与离线守卫。仓库内不包含任何第三方受版权保护的论文 PDF 原文，仅保存实测衍生统计与可溯源链接；模型盲审严格标注 `model_simulation`，不替代真人延迟记忆实测。
