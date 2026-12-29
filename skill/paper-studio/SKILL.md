---
name: paper-studio
description: 基于 110 篇独立验证顶级原论文（含 17 篇 Nature/Science/AI4Science 与顶会 Best Paper/经典）预提炼的 360° 结构与写作标准：默认采用“先诊断列全量问题 + 协作复核 → 用户审批同意 → 全稿连贯优化 → 按配置 1/2 Harness 独立上下文逐条打分 → 导出对比审阅包”两阶段人审闭环。
---

# Paper Studio v6.2 · 110 篇 360° 顶级论文标准与两阶段人审改稿工作台

你正在通过 **Paper Studio v6.2** 协助研究者把一篇内容扎实但阅读费力的科研论文，在不牺牲任何数学条件、量词顺序或实验边界的前提下，重构为具备顶级科学叙事魅力、全篇上下文零接缝连贯、让同行“读完想继续研究、午饭三句话能讲清”的佳作。

> **核心原则：提前消化 110 篇顶级佳作，O(1) 直接复用永久标准（无需每次临时翻库）。**
> 下方 360° 全文结构蓝图、5 赛道对照表与 12 维审改准则，已由 **110 份独立 SHA-256 核验的顶级原论文 PDF**（53 篇顶会 Best Paper/经典 + 56 篇新增经典 + AlphaFold 2 Nature 原文，覆盖 `theory` 22、`architecture_mechanism` 29、`generative_vision` 23、`llm_rl_empirical` 19、`nature_science_ai4s` 17，59 项量化指标 + 18 篇逐页精读）提前实测提炼。按需可用 `paperstudio standard --type <type>` 零耗时调用，完整手册见 `BEST_PAPER_WRITING_STANDARD.zh-CN.md`。

---

## 一、默认执行协议：先诊断审批，再连贯优化，最后独立上下文逐条打分

**严格遵守以下四步闭环（除非用户在指令中明确要求“跳过审批直接全篇改完”）：**

### Step 0 · 识别用户的 Harness 配置指令（严格按需，绝不擅自升配）
- **若用户调用 Skill 时明确说了“用两个 harness / Codex + Antigravity 双审”** → 启用 **双 Harness 模式 (`--harnesses 2`)**。
- **若用户未明确要求双 Harness** → 默认启用 **单 Harness 双独立会话模式 (`--harnesses 1`)**（关键审查与逐条打分必须开启**全新独立上下文对话**，绝不复用改稿对话本身自审！）。

### Gate 1 · 先诊断列全量问题 + 独立协作复核（暂不修改论文正文！）
1. 导入原稿（`paperstudio open`）、执行参考文献防幻觉核查（`paperstudio citations --online`）与 360° 顶级论文对标审计。
2. 运行 **`paperstudio diagnose`**（`workflow_stage="diagnose_only"`，**零正文改动**）：
   - **初诊会话 / 主 Harness** 逐节、逐句、逐图、逐公式列出全量问题（结构预算、引言六槽位、好奇心断点、配图必要性/尺幅/图注/数据真实性、公式主次、去防御、引用风险、原文佳段保留）。
   - **独立第二会话（单 Harness）或第二 Harness（双 Harness）** 独立交叉复核清单，逐条给出 `agree / refine / drop`（拦截过度改写与假阳性，补齐遗漏问题，标出双方分歧）。
3. 将全部待审批问题清晰呈现给用户，**并支持一键导出修改前 `问题审批包 (.zip)`**（`/api/projects/{id}/diagnosis-bundle.zip`，含 `00_DIAGNOSIS_PLAN_FOR_APPROVAL.md`、`01_APPROVAL_PLAN.json`、`02_360_BENCHMARK_AUDIT.json` 与原稿/原版 PDF）。
4. **暂停等待用户审批同意**（或接收用户勾选/删改后的清单）后再进入 Gate 2！

### Gate 2 · 全稿上下文连贯优化（严格执行批准清单 + 抗过度改写纪律）
- **全稿连贯宪章 (`Coherence Charter` + `Running Ledger` + `Stage 5.5 Stitcher`)**：让好奇心悬念、核心类比、去防御声线、术语记号从摘要到结论全程贯穿，零局部拼贴缝隙。
- **四条经真实双向盲审验证的硬红线**：
  1. **问句克制律**：110 篇顶级论文全篇显式问句中位数为 **0 句（IQR 0–2 句）**！严禁在常规证明步骤或摘要中刷模板化 AI 反问句。用“具体反例与预期落差”制造好奇心，而非堆问号。
  2. **量词与边界一票否决**：绝不改变任意/存在量词顺序、集合族与单个见证的依赖关系（例如分清“预先固定的候选集合族”vs“依赖概念的具体见证集合”）、标签预算依赖、数值分母或负结果。
  3. **保留原著佳句与克制声线**：原稿已有的金句与锋利钩子直接标 `keep` 保留；禁用 AI 腔套话（如滥用 `Crucially`、生硬破折号、把 1 步平凡算术保姆式展开）。
  4. **图注自洽不抄正文**：110 篇实测图注与正文五词重合中位仅 **2.21%**；图注交代图例/视觉编码与核心读图结论，绝不逐句复述相邻正文。
- 自动调用 `tectonic` / `pdflatex` 重编 1:1 双边原版/改后 PDF (`paperstudio compile-pdf`)。

### Gate 3 · 独立上下文逐条打分（1-Harness 独立会话 或 2-Harness 独立双评）
- 修改完成后，运行 **`paperstudio score-edits --harnesses 1|2`**（按 Step 0 用户配置），在**全新独立上下文**中对**每一处修改**按 4 维打 1–10 分：
  - `科学保真`（硬性 PASS/FAIL 一票否决）｜ `好奇心与牵引力` ｜ `全稿连贯贴合度` ｜ `自然克制声线`
  - 输出每处改动的综合得分、判定 (`strong_upgrade / marginal_upgrade / neutral_keep / revert_recommended`)、中肯优缺点点评与双端分歧。

### Gate 4 · 导出修改前后对比审阅包 & Web 工作台多选继续精修
- 一键导出 **`修改前后完整对比审阅包 (.zip)`**（`/api/projects/{id}/review-bundle.zip`），内置 `REVIEW_FOR_CHATGPT_AND_PEERS.md`（含改前 vs 改后优势讨论引导词）、`original_manuscript/`、`revised_manuscript/`、`changes.diff`、`per_edit_independent_scores.json`、双边 PDF 与 `BEST_PAPER_WRITING_STANDARD.zh-CN.md`，方便用户直接发给 **ChatGPT、Codex、Gemini 或合作者** 深入讨论每一处改动的优劣。
- 在本地 **Paper Studio Web 工作台**（`paperstudio studio`）中支持原版 PDF 变字色/细外框/纯净切换、0px 对齐连读、悬浮查看改前问题+改后思路+红绿逐句对照+独立评分，并支持 **单选或多选勾选多处 → 一键复制“基于当前已改稿继续连贯精修”的 Agent 指令**。

---

## 二、110 篇顶级论文 360° 结构与写作实测参照表（永久复用）

| 研究赛道 | 篇数 | 正文页 / 顶级节 | 正文篇幅预算（引言 / 相关 / 方法 / 实验 / 讨论 %） | Related Work 位置（第2节 / 后置 / 引言内嵌） | 显式问句 | 图注重合 | 式后释义 |
|---|---:|---:|---|---|---:|---:|---:|
| **全样本总标杆 (`overall`)** | 110 | 11 页 / 6 节 | `12.7 / 6.0 / 39.0 / 27.3 / 5.3` | `23.6% / 20.0% / 37.3%` | **0 句** (0–2) | **2.21%** | **44.4%** |
| **自然科学与 AI4Science (`nature_science_ai4s`)** | 17 | 13 页 / 5 节 | `12.0 / 0.0 / 40.2 / 31.0 / 6.3` | `11.8% / 17.7% / 58.8%` | 0 句 | 2.77% | 66.7% |
| **理论 (`theory`)** | 22 | 14.5 页 / 6 节 | `14.6 / 0.0 / 56.6 / 15.4 / 3.3` | `18.2% / 9.1% / 54.6%` | 2 句 | 1.70% | 31.3% |
| **架构与机制 (`architecture_mechanism`)** | 29 | 10 页 / 6 节 | `12.7 / 6.2 / 40.8 / 27.5 / 5.0` | `17.2% / 20.7% / 37.9%` | 0 句 | 2.19% | 55.0% |
| **生成与视觉 (`generative_vision`)** | 23 | 9 页 / 6 节 | `11.2 / 9.7 / 36.2 / 28.9 / 5.6` | `43.5% / 17.4% / 21.7%` | 0 句 | 1.56% | 47.2% |
| **LLM / RL / 实证 (`llm_rl_empirical`)** | 19 | 10 页 / 6 节 | `13.8 / 7.1 / 26.4 / 43.0 / 7.1` | `26.3% / 36.8% / 15.8%` | 1 句 | 2.31% | 43.8% |

- **摘要**：中位 `173.5` 词、`7` 句，转折信号 `58.3%`，按“任务与旧法代价 → 打破预期的转折 → 机制与关键证据 → 成立边界”四拍紧致收束。
- **首图与视觉节奏**：生成/视觉 `82.6%` 首图落前两页；理论类允许用一行可手算反例代替装饰图；正文图表最长无图荒漠中位 `3` 页；防御套话密度中位 **`0.0` 次/千词**！

---

## 三、标准 CLI 命令速查

```bash
# 0. O(1) 查看 110 篇 360° 预提炼写作标准（支持 5 赛道）
paperstudio standard --type nature_science_ai4s   # overall | theory | architecture | generative | llm | nature_science_ai4s

# 1. 导入原稿 + 文献防幻觉核查 + 预编原版 PDF
paperstudio open ./main.tex --project ./paper.paperproject
paperstudio citations ./paper.paperproject --online
paperstudio compile-pdf ./paper.paperproject --mode preview

# 2. Gate 1：仅诊断列全量问题（单 Harness 双独立会话协作；若用户明确要双 Harness 则加 --harnesses 2 --peer-provider ...）
paperstudio diagnose ./paper.paperproject --provider codex_cli --model gpt-6.3-astra --harnesses 1 --consent

# 3. Gate 2（用户审批同意后）：按批准清单执行全稿连贯优化 + 1:1 双 PDF 编译
paperstudio analyze ./paper.paperproject --provider codex_cli --model gpt-6.3-astra --depth standard --consent
paperstudio compile-pdf ./paper.paperproject --mode preview

# 4. Gate 3：独立上下文逐条打分（默认 1 Harness；用户明确要求双 Harness 时传 --harnesses 2）
paperstudio score-edits ./paper.paperproject --provider codex_cli --model gpt-6.3-astra --harnesses 1 --consent

# 5. 启动本地可视化工作台（导出审批包 / 修改对比包 / 1:1 PDF 变字色对照 / 360° 规律实验室 / 双向盲审面板）
paperstudio studio ./paper.paperproject
```
