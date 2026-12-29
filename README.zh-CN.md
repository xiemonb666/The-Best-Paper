<div align="center">

# The Best Paper

### *把内容扎实但公式密集、表达僵硬的科研稿件，重构为同行愿意主动读下去、几天后仍记得住的顶级论文。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v7.0.0-0f172a?style=flat-square" alt="Version v7.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/实证写作标准-110%20经典%20%2B%2045%20对照-7c3aed?style=flat-square" alt="110 Classics + 45 Controls">
  <img src="https://img.shields.io/badge/Tests-725%20Passing-16a34a?style=flat-square" alt="725 Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-零遥测本地优先-0f172a?style=flat-square" alt="Local-First">
</p>

[English](./README.md) · **简体中文** · [7 条深层法则与实证标准 (EN)](./BEST_PAPER_WRITING_STANDARD.md) · [写作标准 (中文)](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> ResNet 用这一个反直觉的科学悖论，让读者瞬间停下来思考、形成预测，并渴望看到下一条公式。
>
> **The Best Paper**（*Paper Studio v7.0*）是一个本地优先、完全开源的科研论文诊断、认知升维重构与 **1:1 双边 PDF 可视化审阅工作台**。项目内置 **7 条深层认知建构法则**、**110 篇经典 vs. 45 篇普通 arXiv 对照组实证标准（Cliff's Delta）**、**确定性科学主张守卫**、**Gate 1–4 人工审批闭环**、**原生宿主免额外 API Key 模式**，以及**严格隔离的双模型双向盲审评测体系**。

<p align="center">
  <img src="./docs/assets/studio-dual-pdf.png" alt="Paper Studio v7.0 1:1 双边 PDF 可视化审阅工作台" width="96%" />
  <br />
  <sub><b>1:1 原版 vs. 改后双边 PDF 精读工作台（支持中/英一键切换 · 纸张 / 暖纸 / 暗色三套护眼主题）：</b>Tectonic 实编 1:1 双 PDF 同步浏览、克制高对比度的左侧色条标注（可选外框 / 轻染 / 洁净模式）、可钉住悬浮审阅卡片（内嵌红→绿语义句级对比、Gate 3 独立打分、科学守卫状态与一键复制 Agent 精修指令）。</sub>
</p>

---

## 为什么普通 AI 润色反而会毁掉好论文？（以及 v7.0 如何系统解决）

| 通用 AI 润色的典型灾难 | **The Best Paper (v7.0)** 的工程解法 |
|---|---|
| **只换形容词、堆砌假问句** — 注入几十个廉价反问句，却提炼不出真正让同行停下来思考的科学矛盾 | **7 条深层认知建构法则**（`SCIENTIFIC_CRAFT_CODEX`）+ 显式 **论文认知模型**（`PaperEpistemicModel`：核心问题、信念更新张力轨迹、符号账本、主张-证据链、图表角色、90 秒扫读闭环）+ 可调 `architectural_lift` / `surgical_polish` 优化强度。 |
| **静默科学漂移与引用幻觉** — 悄悄改写量词顺序、漏掉假设条件、改错数值分母或捏造参考文献 | **确定性科学主张守卫**（语法 / LaTeX / 交叉引用 / 原子修改包硬拦截绝不可绕过 + 启发式科学告警需作者显式签核）+ **防幻觉引用核查**（CrossRef / OpenAlex / arXiv 反查）+ **科学保真一票否决**。 |
| **局部补丁割裂全文** — 改第 3 段删掉了第 4 段的指代先行词，或全文声线前后分裂 | **原子协同修改包**（`bundle_id` + `co_required` 依赖约束）、**全稿连贯性宪章 + 跨节账本**、**Stage 5.5 合并后缝合器**与确定性接缝检查。 |
| **黑盒直接改稿、自改自评** — 未经确认就动整篇 `.tex`，还在同一上下文里自己给自己打高分 | **Gate 1–4 闭环**：Gate 1 先列全量问题供人工审批（`paperstudio approve --skip ...` 在 Gate 2 由代码强制执行跳过区间保护！）→ Gate 2 全文协同升维 + 实编双边 PDF → Gate 3 在**全新隔离上下文**逐条独立打分（支持单/双 Harness 配置）→ Gate 4 无损导出 `.tex` / `.diff` / 逆向补丁 / `review-bundle.zip` 供外部讨论。 |

---

## 7 条深层认知建构法则（告别表层词频调参）

真正让 *ResNet*、*Attention Is All You Need*、*GAN*、*AlphaFold 2*、*FlashAttention*、*GraphCast*、*LoRA*、*DPO*、*GPT-3* 令人过目不忘的，不是字数配额，而是底层认知建构方式：

<p align="center">
  <img src="./docs/assets/studio-360-standard.png" alt="Paper Studio v7.0 — 7 条深层认知建构法则" width="96%" />
  <br />
  <sub><b>第一性原理全文拉升引擎：</b>承诺与证据守恒律、认知信念更新弧（严禁伪冲突）、竞争解释逐级排除阶梯、概念压缩与精确基线退化、渐进披露与 90 秒扫读闭环、图表不可替代认知角色与非冗余图注、克制学术声线与诚实失效边界。</sub>
</p>

### 对照组实证统计：110 篇经典论文 vs. 45 篇普通 arXiv 对照组（Cliff's Delta）

我们用**同一套统一解析引擎**（`paperstudio/editorial/pdf_metrics.py`）测量了 **5 大纯净赛道 110 篇经 SHA-256 核验的顶级原论文**（范例库总计索引 **170 篇**）以及 **45 篇普通 arXiv 对照论文**，用非参数效应量 **Cliff's Delta ($\delta$)** 诚实区分“真正拉开经典与普通论文差距的信号”与“仅为常规学术基线”的指标：

| 研究赛道 | 篇数 N | 正文页数中位数 | 引言词数 (IQR) | 图 1 位于 1–2 页比例 | 显式问句中位数 |
|---|---:|---:|---:|---:|---:|
| **全部核验经典 (`overall`)** | **110** | 11 | `528–985.5` | 46.4% | **0** |
| **自然科学与 AI4Science (`nature_science_ai4s`)** | **11** | 14 | `519–938.5` | 27.3% | 0 |
| **理论与基础 (`theory`)** | **23** | 14 | `718–1427` | 17.4% | 2 |
| **架构与机制 (`architecture_mechanism`)** | **29** | 10 | `442–815` | 48.3% | 0 |
| **生成与视觉 (`generative_vision`)** | **23** | 9 | `455.5–883.5` | 82.6% | 0 |
| **LLM / RL / 实证 (`llm_rl_empirical`)** | **24** | 10 | `527.3–887.3` | 45.8% | 1 |

> **对照组检验的诚实结论（110 篇经典 vs. 45 篇普通 arXiv 对照）：**
> - **具有真实区分度（$|\delta| \ge 0.147$）：** 自包含图注深度（`43` vs `40` 词，$\delta = +0.243$）、更凝练的引言占比（`10.31%` vs `12.99%`，$\delta = -0.244$）、更低的转折/张力套词堆砌（`1.46` vs `2.06` 次/千词，$\delta = -0.239$）、摘要定量证据（$\delta = +0.196$）、显式问句克制（$\delta = +0.193$）、短句爆发占比（$\delta = +0.158$）及句长节奏波动 CV（$\delta = +0.149$）。
> - **仅为常规基线参考（$|\delta| < 0.147$，标注为 `Sanity Prior Only`）：** 图 1 页码（$\delta = -0.010$）、每千词防御短语（$\delta = -0.028$）、最长无图页数（$\delta = +0.052$）、图 1 面积占比（$\delta = +0.064$）与正文图数（$\delta = +0.075$）。绝不把无区分度的表层计数器当成硬性写作配额。

<p align="center">
  <img src="./docs/assets/studio-cliffs-delta.png" alt="110 篇经典 vs 45 篇普通 arXiv 对照组 Cliff's Delta 统计检验表" width="96%" />
  <br />
  <sub><b>对照组统计透明化：</b>左侧为瑞士风格四分位区间对比条，下方明确标注每项指标在 110 篇经典 vs. 45 篇普通对照中的 Cliff's Delta 与区分度判定（<code>Discriminative</code> vs. <code>Sanity Prior Only</code>）。</sub>
</p>

---

## 3 篇全新未见过跨领域真实 arXiv 论文端到端实测（100% 诚实披露）

为彻底杜绝挑选样本或训练集泄露，我们在 **3 篇全新、此前从未见过、与 110 篇标准库零重叠的 2024–2025 arXiv 真实 LaTeX 论文**（分别覆盖**纯理论、神经网络架构、AI for Science / PDE**）上完整跑通了 v7.0 全链路：多文件导入 → CrossRef/OpenAlex/arXiv 在线引用反查 → Gate 1 诊断与 `--skip` 跳过保护实测 → Gate 2 全文升维与科学守卫 → Tectonic 1:1 双边 PDF 实编与句级定位 → 无损 `export --compile` → 外部源码 `sync` 与撤销/重做 → 跨 Harness 隔离 Gate 3 逐条打分 → **36 份严格隔离的双模型双向盲审（2 个独立模型家族 × 3 类对抗角色 [`Area Chair` / `苛刻审稿人 #2` / `跨领域读者`] × 正序 `X=原稿/Y=改后` 与反序 `X=改后/Y=原稿` 完全隔离上下文）**：

| 全新未见 arXiv 论文（与标准库零重叠） | 领域 / 规模 | 双边 Tectonic PDF 与定位命中 | 原始偏好统计 *(12 评，0/18 位置翻转)* | 好奇心牵引 Δ | 记忆点复述 Δ | 引言节奏 Δ | 公式图表 Δ | 全文连贯 Δ | 克制声线 Δ | 科学保真 Δ *(100% 诚实)* |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`arXiv:2510.21945`** *Generalization Bounds for Rank-Sparse Neural Networks* | 理论 (64 页, 12 文件) | `64 → 63 页` · `10/11` 命中 | **9 改后 / 3 平 / 0 原稿** *(0 翻转)* | **`+1.73`** (`5.71→7.44`) | **`+1.79`** (`5.82→7.61`) | **`+1.59`** (`5.33→6.92`) | **`+1.19`** (`4.93→6.12`) | **`+1.35`** (`5.78→7.13`) | **`+0.90`** (`5.73→6.63`) | **`-0.12`** (`5.82→5.70`) |
| **`arXiv:2410.11842`** *MoH: Multi-Head Attention as Mixture-of-Head Attention* | 架构 (24 页, 9 图) | `24 → 23 页` · `19/19` 命中 | **11 改后 / 1 平 / 0 原稿** *(0 翻转)* | **`+1.69`** (`6.08→7.77`) | **`+1.66`** (`6.35→8.01`) | **`+1.80`** (`5.84→7.64`) | **`+1.87`** (`6.17→8.04`) | **`+1.50`** (`6.13→7.63`) | **`+2.55`** (`4.78→7.33`) | **`+1.16`** (`5.61→6.77`) |
| **`arXiv:2507.23428`** *Merging Memory and Space: A State Space Neural Operator* | AI for Science (38 页, 11 图) | `38 → 39 页` · `12/12` 命中 | **9 改后 / 2 平 / 1 原稿** *(0 翻转)* | **`+1.66`** (`6.21→7.87`) | **`+1.72`** (`6.20→7.92`) | **`+1.33`** (`6.28→7.61`) | **`+1.31`** (`6.03→7.34`) | **`+0.73`** (`6.15→6.88`) | **`+1.16`** (`4.91→6.07`) | **`-0.14`** (`5.33→5.19`) |
| **3 篇跨领域未见论文合计** | **36 次盲评 / 18 组双序** | **3/3 实编与无损导出通过** | **29 改后 / 6 平 / 1 原稿 (0/18 翻转)** | **`+1.69`** | **`+1.72`** | **`+1.57`** | **`+1.46`** | **`+1.19`** | **`+1.54`** | **`+0.30` 均值** *(+1.16 / -0.12 / -0.14)* |

<p align="center">
  <img src="./docs/assets/studio-blind-eval.png" alt="Paper Studio v7.0 双向盲审哑铃图（未见架构论文 MoH）" width="96%" />
  <br />
  <sub><b>双向盲审实测看板（全新未见架构论文 <code>arXiv:2410.11842</code>）：</b>0 次位置翻转，全部 7 个维度一致性提升 +1.16 至 +2.55（含表格对齐带来的科学保真 +1.16），并完整透明披露科学保真一票否决记录。</sub>
</p>

> **为什么我们坚持原样公开每一处负向波动与一票否决（`U1b -0.12`、`U3 -0.14`）：**
> - **当主张-表格校准严谨执行时（`U2` *MoH*）：** 跨 Harness 隔离 Gate 3 全部 **19/19 通过**（均分 `8.30/10`，`0` 科学失真），盲审科学保真度反而上升 **`+1.16`**（修正了原文 4 处强于表格数据的过头宣称）。
> - **当首轮改写出现细微措辞过强时（`U1b` 与 `U3`）：** 隔离 Gate 3 与科学保真一票否决**当场抓出了具体问题**——例如 `U1b` 贡献第 2 条省略了定理 3 的 $L^3$ 附加项、`U3` 图 2 图注误将第 4 节写作 `"Section 3"` 并将 `"subsumes"` 拔高为 `"strictly subsumes"`——让作者在采纳前即可精准拦下！
> - **更暴露出 10+ 处已发表原稿本身自带的真实科学瑕疵（以 `scientific_gap` / 盲审否决显式告警）：** `U1b` 证明草图中的 `rank(M_1) <= tau` 笔误、`U2` 路由器 `+1M` 参数与“零参数增加”的矛盾，以及 `U3` 中 `p = 2.2 × 10^-15` 却写成 `p < 10^-15`、欧氏范数误写 `"squared norm"`、残留作者批注宏 `\sam{...}`、无标题表 1、图例泄露代码变量名 `memory_0..3`、Burgers 空间/时间分辨率自相矛盾。
> - *证据通道声明：* 模型盲审严格标记为 `model_simulation`，绝不替代真人 48–72 小时延迟记忆实测（可通过 `paperstudio blind probe` 独立开展）。

---

## 30 秒零门槛快速体验（无需任何 API Key）

### 1. 安装与环境自检

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 基础安装（含完整 CLI、双语 Web 工作台、离线确定性诊断、无损 LaTeX/MD 回写器）
pip install -e .

# 可选扩展：启用 1:1 PDF 渲染与 PyMuPDF 视觉布局指标（AGPL-3.0 可选依赖）
pip install -e ".[pdf]"

# 检查本机 Python、PyMuPDF、LaTeX 编译器（tectonic/pdflatex/latexmk）、范例库与前端包
paperstudio doctor
```

### 2. 用内置完整示例论文 30 秒跑通闭环（`examples/mini_residual_study`）

```bash
# 1. 导入内置示例论文（不可变保存原始字节与 SHA-256）
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject

# 2. Gate 1：离线确定性诊断（零外网调用、零正文改动）
paperstudio diagnose ./mini.paperproject --provider offline

# 3. 导出 Gate 1 审批包，并批准问题清单（支持 --skip 跳过指定问题）
paperstudio bundle ./mini.paperproject --kind diagnosis --out ./mini_diagnosis.zip
paperstudio approve ./mini.paperproject --all

# 4. 启动双语可视化 Web 工作台（支持 EN / 中文 与 纸张 / 暖纸 / 暗色主题）
paperstudio studio ./mini.paperproject

# 5. 无损回写导出 .tex + changes.diff + reverse.json + 离线 HTML 报告并验证编译
paperstudio export ./mini.paperproject ./mini_export --compile
```

### 3. 原生宿主免额外 API Key 深度改稿（Antigravity / Codex / Claude Code）

```bash
paperstudio open ./my_paper/main.tex --project ./my_paper.paperproject
paperstudio citations ./my_paper.paperproject --online
paperstudio packet ./my_paper.paperproject --stage diagnose --out ./gate1_packet.json
# -> 当前宿主 Agent 直接阅读数据包与原图，输出 gate1_plan.json
paperstudio ingest-plan ./my_paper.paperproject ./gate1_plan.json
paperstudio approve ./my_paper.paperproject --skip ISS-12
paperstudio packet ./my_paper.paperproject --stage optimize --out ./gate2_packet.json
# -> 宿主 Agent 输出 gate2_proposals.json（被跳过的区间由代码强制禁止触碰）
paperstudio ingest-proposals ./my_paper.paperproject ./gate2_proposals.json
paperstudio compile-pdf ./my_paper.paperproject --mode preview
paperstudio packet ./my_paper.paperproject --stage score --out ./gate3_packet.json
# -> 新开隔离上下文（或对端 Harness）盲评每一条修改 -> gate3_scores.json
paperstudio ingest-scores ./my_paper.paperproject ./gate3_scores.json
paperstudio bundle ./my_paper.paperproject --kind review --out ./review_bundle.zip
paperstudio studio ./my_paper.paperproject
```

---

## 开源许可与致谢

本项目基于 [MIT License](./LICENSE) 开源。实证标准库仅保存公开论文元数据、来源链接与 SHA-256 哈希，仓库中**绝不**分发任何第三方受版权保护 PDF。可选的 PyMuPDF 渲染支持（`pip install -e ".[pdf]"`）采用独立的 AGPL-3.0 协议，仅在用户主动启用时安装。
