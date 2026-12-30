<div align="center">

# The Best Paper

### *把内容扎实但公式密集、表达僵硬的科研稿件，重构为同行愿意主动读下去、几天后仍记得住的顶级论文。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v7.1.0-0f172a?style=flat-square" alt="Version v7.1.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Schema%202.1-110%20经典%20%2B%2043%20洁净对照-7c3aed?style=flat-square" alt="110 Classics + 43 Clean Controls">
  <img src="https://img.shields.io/badge/Tests-981%20Passing-16a34a?style=flat-square" alt="965 Backend + 16 Frontend Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-零遥测本地优先-0f172a?style=flat-square" alt="Local-First">
</p>

[English](./README.md) · **简体中文** · [7 条深层法则与实证标准 (EN)](./BEST_PAPER_WRITING_STANDARD.md) · [写作标准 (中文)](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [架构设计](./docs/ARCHITECTURE.md) · [中文使用手册](./docs/USER_GUIDE.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> ResNet 用这一个反直觉的科学悖论，让读者瞬间停下来思考、形成预测，并渴望看到下一条公式。
>
> **The Best Paper**（*Paper Studio v7.1*）是一个本地优先、完全开源的科研论文诊断、认知升维重构与 **1:1 双边 PDF 可视化审阅工作台**。项目内置 **7 条深层认知建构法则**、**Schema 2.1（110 篇经典 vs. 43 篇洁净普通 arXiv 对照组，Cliff's Delta + Mann–Whitney U + Holm–Bonferroni）实证标准**、**确定性科学主张守卫 + Stage 1.5 全文内部自相矛盾检测器**、**Gate 1–4 人工审批闭环（含 Gate 3 硬拦截导出门禁）**、**原生宿主免额外 API Key 模式**，以及**三轨制严格隔离的双模型双向盲审评测体系**。

<p align="center">
  <img src="./docs/assets/studio-dual-pdf-zh.png" alt="Paper Studio v7.1 中文界面 1:1 双边 PDF 可视化审阅工作台" width="96%" />
  <br />
  <sub><b>1:1 原版 vs. 改后双边 PDF 精读工作台（支持中/英一键切换 · 纸张 / 暖纸 / 暗色三套护眼主题）：</b>Tectonic 实编 1:1 双 PDF 同步浏览、克制高对比度的左侧色条标注（可选细外框 / 变字色 / 纯净模式）、不遮挡底端锚定悬浮卡片（内嵌红→绿词级差异、Gate 3 独立打分、科学守卫状态与一键复制 Agent 精修指令）。</sub>
</p>

<p align="center">
  <img src="./docs/assets/studio-dark-1280.png" alt="Paper Studio v7.1 1280x800 暗色护眼主题与精读诊断抽屉" width="96%" />
  <br />
  <sub><b>1280×800 暗色护眼模式与精读抽屉：</b>单行顶栏零溢出、高对比度暗色控件、双边 PDF 同步对齐，以及完整的改写理由、好奇心钩子与 Gate 3 独立保真核验。</sub>
</p>

---

## 为什么普通 AI 润色反而会毁掉好论文？（以及 v7.1 如何系统解决）

| 通用 AI 润色的典型灾难 | **The Best Paper (v7.1)** 的工程解法 |
|---|---|
| **只换形容词、堆砌假问句** — 注入几十个廉价反问句，却提炼不出真正让同行停下来思考的科学矛盾 | **7 条深层认知建构法则**（`SCIENTIFIC_CRAFT_CODEX`）+ 显式 **论文认知模型**（`PaperEpistemicModel`：核心问题、信念更新张力轨迹、竞争解释排除、精确基线退化、符号账本、图表角色、90 秒扫读闭环）+ 可调 `architectural_lift` / `surgical_polish` 优化强度。 |
| **静默科学漂移与引用幻觉** — 悄悄改写量词顺序、漏掉假设条件、删掉关键数字、篡改章节号、夹带 `%` 注释或捏造参考文献 | **确定性科学主张守卫**（语法 / LaTeX / 交叉引用 / 原子修改包硬拦截 + 从句级指标绑定、`number_removed`、`numbered_reference_change`、`latex_comment_inserted`、`toy_example` 检测）+ **Stage 1.5 全文内部自相矛盾检测**（主动发现原稿固有的 $p$ 值 / 参数量矛盾）+ **防幻觉引用核查**（CrossRef / OpenAlex / arXiv）+ **Gate 3 硬否决门禁**（任何 `factual_pass=False` 修改在 `batch-decide --accept-pass` 与 `export` 中被代码硬拦截）。 |
| **局部补丁割裂全文** — 改第 3 段删掉第 4 段先行词、扩写图 4 却把图 5–6 留在 13 词短注，或相邻两段语域割裂 | **原子协同修改包**（`bundle_id` + `co_required` 双向依赖闭包）、**全稿连贯性宪章 + 跨节账本**、**Stage 5.5 合并后缝合器**与确定性接缝检查（`dangling_anaphora`、`sibling_figure_caption_asymmetry`、`adjacent_register_seam`、`caption_body_duplication`），并明确区分 `edit_introduced` 与 `pre_existing`。 |
| **黑盒覆盖手改、自改自评** — 直接覆写作者手改文本，还在同一上下文里自己给自己打高分 | **Gate 1–4 闭环**：Gate 1 先列全量问题供人工审批（`paperstudio approve --skip ...` 在 Gate 2 由代码强制执行跳过区间保护）→ Gate 2 全文协同升维 + 实编双边 PDF → Gate 3 在**全新隔离上下文**逐条独立打分（支持单/双 Harness 配置）→ Gate 4 严禁普通 `accept` 静默覆盖 `custom` 手改，经过 `export-preflight` 核验后无损导出 `.tex` / `.diff` / 逆向补丁 / `review-bundle.zip`。 |

---

## 7 条深层认知建构法则与 Schema 2.1 对照组实证统计

真正让 *ResNet*、*Attention Is All You Need*、*GAN*、*AlphaFold 2*、*FlashAttention*、*GraphCast*、*LoRA*、*DPO*、*GPT-3* 令人过目不忘的，不是表层词频配额，而是底层认知建构方式：

<p align="center">
  <img src="./docs/assets/studio-360-standard.png" alt="Paper Studio v7.1 — 7 条深层认知建构法则" width="96%" />
  <br />
  <sub><b>第一性原理全文拉升引擎：</b>承诺与证据守恒律、认知信念更新弧（严禁伪冲突）、竞争解释逐级排除阶梯、概念压缩与精确基线退化、渐进披露与 90 秒扫读闭环、图表不可替代认知角色与非冗余图注、克制学术声线与诚实失效边界。</sub>
</p>

### Schema 2.1 对照组实证检验：110 篇经典论文 vs. 43 篇洁净普通 arXiv 对照组

我们用**同一套统一解析引擎**（`paperstudio/editorial/pdf_metrics.py`：精确 `statistics.median`、缩写安全分句器、大小写敏感图注与罗马数字解析、严格同源裁切正文）测量了 **5 大纯净赛道 110 篇经 SHA-256 核验的顶级原论文**及 **43 篇洁净普通 arXiv 对照论文**（已剔除 2 篇跨学科异常对照样本），并在全部 14 项指标上计算非参数效应量 **Cliff's Delta ($\delta$)**、95% Bootstrap 置信区间、双侧 **Mann–Whitney U ($p_{\text{raw}}$)** 以及 **Holm–Bonferroni 多重检验校正 $p_{\text{adj}}$**：

| 研究赛道 | 篇数 N | 正文页数中位数 | 引言词数 (IQR) | 图 1 位于 1–2 页比例 | 显式问句中位数 |
|---|---:|---:|---:|---:|---:|
| **全部核验经典 (`overall`)** | **110** | `11.0` | `449.0–798.5` | `45.5%` | `0` |
| **自然科学与 AI4Science (`nature_science_ai4s`)** | **11** | `15.0` | `445.0–713.0` | `27.3%` | `0` |
| **理论与基础 (`theory`)** | **23** | `14.0` | `481.5–906.0` | `17.4%` | `1` |
| **架构与机制 (`architecture_mechanism`)** | **29** | `10.0` | `458.0–872.0` | `48.3%` | `0` |
| **生成与视觉 (`generative_vision`)** | **23** | `10.0` | `435.0–751.5` | `78.3%` | `0` |
| **LLM / RL / 实证 (`llm_rl_empirical`)** | **24** | `10.0` | `534.0–763.8` | `45.8%` | `0` |

> **诚实的统计审计结论（Schema 2.1 · 110 篇经典 vs. 43 篇洁净对照）：**
> - **全部 14 项表层指标在 Holm–Bonferroni 多重检验校正后均未达到统计显著（0/14 显著，$p_{\text{adj}} \ge 0.2095$）。** 我们坦诚公开这一阴性结果：表层统计指标仅能作为**描述性安全先验**，绝不能当作僵化写作配额——真正决定论文上限的是上方 **7 条深层认知建构法则**。
> - **探索性方向趋势（$|\delta| \ge 0.147$，未校正）：** 更低的转折套词堆砌（`1.46` vs `2.06` 次/千词，$\delta = -0.254$，95% CI `[-0.441, -0.055]`，$p_{\text{raw}}=0.015$，$p_{\text{adj}}=0.210$）、更凝练的引言占比（`10.39%` vs `13.54%`，$\delta = -0.234$，95% CI `[-0.434, -0.015]`，$p_{\text{raw}}=0.027$，$p_{\text{adj}}=0.355$）、更高的摘要定量结果比例（`29.9%` vs `14.6%`，$\delta = +0.153$，$p_{\text{raw}}=0.061$）、更高的句长节奏波动 CV（`0.583` vs `0.565`，$\delta = +0.198$）、更饱满的高分位图注（中位数 `40.0` vs `40.0`，$\delta = +0.192$）、引言首处张力落点相对靠后（`24.51%` vs `17.65%`，$\delta = +0.210$）、理论论文上尾略多的显式问句（中位 `0` vs `0`，$\delta = +0.149$，正值表示经典上尾略高而非更低）以及短句爆发占比（`19.30%` vs `17.09%`，$\delta = +0.148$）。
> - **仅为常规基线先验（$|\delta| < 0.147$）：** `fig1_page`（$\delta = +0.015$）、`fig1_area_pct`（$\delta = +0.049$）、`defensive_phrase_per_1k_words`（$\delta = -0.079$）、`main_body_figures`（$\delta = +0.084$）、`max_visual_drought_pages`（$\delta = +0.096$）与 `long_sentence_pct`（$\delta = +0.136$）。
> - **170 篇范例库透明分层：** `53` 篇人工精读双验核心经典（`curated_v4` / `dual_verified`）+ `57` 篇 SHA-256 原文核验扩展经典（`curated_v7_batch` / `sha_identity_verified`，共同构成 110 篇实证基准）+ `60` 篇历史归档记录（`legacy_v3_unreviewed`，含 15 篇阅读案例 + 45 篇获奖索引）。

<p align="center">
  <img src="./docs/assets/studio-cliffs-delta.png" alt="Schema 2.1 — 110 篇经典 vs 43 篇洁净普通对照 Cliff's Delta、95% CI 与 Holm-Bonferroni 校正表" width="96%" />
  <br />
  <sub><b>Schema 2.1 统计透明看板：</b>完整展示经典与对照组实测值、Cliff's Delta（95% 置信区间）、双侧 Mann–Whitney <code>p_raw</code> 与 Holm–Bonferroni <code>p_adj</code>，绝不把未通过多重检验校正的表层指标包装成铁律。</sub>
</p>

---

## 3 篇全新未见跨领域真实 arXiv 论文端到端实测（v7.0 基线 → v7.1 硬加固）

我们在 **3 篇与 110 篇标准库零重叠的 2024–2025 arXiv 真实 LaTeX 论文**（覆盖纯理论、架构创新、AI for Science / PDE）上完整跑通了多文件导入、CrossRef/OpenAlex/arXiv 在线引用反查、Gate 1 `--skip` 代码级保护、Gate 2 升维与 Tectonic 1:1 双 PDF 实编、无损 `export --compile`、外部源码 `sync`、隔离 Gate 3 逐条打分，以及 **36 份严格隔离的双模型双向盲审（2 模型家族 × 3 对抗角色 × 正反序隔离上下文）**：

| 全新未见 arXiv 论文（零重叠） | 领域 / 规模 | 双边 Tectonic PDF 与 v7.0 定位命中* | 原始偏好统计 *(12 评，0/18 翻转)* | 严格一票否决后 *(Track 1 绝对严谨)* | 好奇心 Δ | 记忆点 Δ | 引言节奏 Δ | 公式图表 Δ | 连贯性 Δ | 克制声线 Δ | 科学保真 Δ *(100% 诚实)* |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| **`arXiv:2510.21945`** *Generalization Bounds for Rank-Sparse Neural Networks* | 理论 (64 页, 12 文件) | `64 → 63 页` · `10/11` 命中 | **9 改后 / 3 平 / 0 原稿** | **5 改后 / 0 平 / 7 双方否决** | **`+1.73`** | **`+1.79`** | **`+1.59`** | **`+1.19`** | **`+1.35`** | **`+0.90`** | **`-0.12`** |
| **`arXiv:2410.11842`** *MoH: Multi-Head Attention as Mixture-of-Head Attention* | 架构 (24 页, 9 图) | `24 → 23 页` · `19/19` 命中 | **11 改后 / 1 平 / 0 原稿** | **6 改后 / 0 平 / 6 双方否决** | **`+1.69`** | **`+1.66`** | **`+1.80`** | **`+1.87`** | **`+1.50`** | **`+2.55`** | **`+1.16`** |
| **`arXiv:2507.23428`** *Merging Memory and Space: A State Space Neural Operator* | AI for Science (38 页, 11 图) | `38 → 39 页` · `12/12` 命中 | **9 改后 / 2 平 / 1 原稿** | **2 改后 / 1 原稿 / 9 双方否决** | **`+1.66`** | **`+1.72`** | **`+1.33`** | **`+1.31`** | **`+0.73`** | **`+1.16`** | **`-0.14`** |
| **3 篇跨领域未见论文合计** | **36 评 / 18 对** | **41/42 总命中 (`11` 精确 / `30` 近似)** | **29 改后 / 6 平 / 1 原稿 (0/18 翻转)** | **13 改后 / 1 原稿 / 22 双方否决** *(Codex: 18/18 双方否决)* | **`+1.69`** | **`+1.72`** | **`+1.57`** | **`+1.46`** | **`+1.19`** | **`+1.54`** | **`+0.30` 均值** *(+1.16 / -0.12 / -0.14)* |

<sub>*v7.0 实测 41/42 定位中含 11/42 精确匹配与 30/42 近似回退；v7.1 已升级 `pdf_locator.py` 全文归一化锚定与数学符号/下标规范化，并在界面显式标识 `exact` / `approximate` / `unmatched`。</sub>

<p align="center">
  <img src="./docs/assets/studio-blind-eval-v71.png" alt="Paper Studio v7.1 三轨制双向盲审看板（完整披露双方否决与科学保真负向波动）" width="96%" />
  <br />
  <sub><b>v7.1 三轨制双向盲审看板（全新未见论文 <code>arXiv:2507.23428</code>）：</b>完整分开汇报 Track 1 绝对科学严谨度（原稿固有瑕疵触发的 <code>NEITHER</code> 双方否决）、Track 2 改稿增量保真度与 7 维均值变化，清晰标红 -0.14 科学保真退化及具体瑕疵来源。</sub>
</p>

> **v7.1 针对实测暴露问题的硬核修复（已在 `U1b` 与 `U3` 实测通过）：**
> - **为何 Track 1 出现 `22/36 NEITHER`（Codex 18/18 双方否决）：** 3 篇已发表 arXiv 原稿自身均存在固有瑕疵（`U1b` 证明草图 `rank(M_1) <= tau`、`U2` 路由器 `+1M` 参数却写“零新增参数”、`U3` 的 `p = 2.2 × 10^-15` 却总结为 `p < 10^-15` 及欧氏范数误写 `"squared norm"` 等），导致零容忍盲审将原稿与改稿双双否决。**v7.1 的三轨盲审 (`blind_lab.py` v2)** 在保留严格 Track 1 绝对否决的同时，新增 **Track 2 改稿增量保真度**以剥离原稿固有笔误与改稿新引入失真。
> - **零失真流入门禁（`select_safe_pass_proposals` + `get_export_preflight`）：** 在 `U1b`（6 条 Gate 3 失真）与 `U3`（9 条 Gate 3 失真）上，v7.1 批量采纳与导出前检查已**100% 阻断全部 Gate 3 未通过修改**（`can_export=False`，0 条失真修改流入采纳集）。
> - **确定性前置与合并后检测在 `U3` 真实命中：** **Stage 1.5** 确定性抓出 `U3` 内部统计自相矛盾（`p = 2.2 × 10^-15` vs `p < 10^-15`）；**Coherence v7.1** 自动标出 2 处 `sibling_figure_caption_asymmetry`（图 4 扩至 67 词而图 5–6 仍为 13 词）与 `dangling_anaphora`；**Guard v7.1** 拦下 `numbered_reference_change`（`Section 4 → Section 3`）、`number_removed`、`metric_relation_drift` 与 `%` 注释注入。
> - *证据通道声明：* 模型盲审严格标记为 `model_simulation`，绝不替代真人 48–72 小时延迟记忆实测（支持通过 `paperstudio blind probe` 独立开展）。

---

## 系统架构：Gate 1–4 人工审批闭环与免 Key 原生宿主模式

```mermaid
flowchart LR
    A["原始论文\n(.tex / .zip / .md / .pdf)"] --> B["Gate 1: 认知诊断\n7 条法则 + PaperEpistemicModel\n+ Stage 1.5 矛盾检测 & 引用反查"]
    B --> C{"Gate 1 人工审批\nWeb 清单 / CLI --skip\n(代码强制保护跳过区间)"}
    C -->|批准方案| D["Gate 2: 全文协同升维\n原子包 + Stage 5.5 缝合器\n+ 确定性主张守卫\n+ 1:1 Tectonic 双边 PDF"]
    D --> E["Gate 3: 隔离逐条打分\n全新上下文（单 / 双 Harness）\n科学保真硬拦截 + 四维评分"]
    E --> F["Gate 4: 可视化审阅与导出\n签核与导出前检\n无损 .tex + .diff + reverse.json\n+ review-bundle.zip + 外部同步"]
```

- **原生宿主免 Key 模式：** 已在 Antigravity、Codex 或 Claude Code 中工作？直接用 `paperstudio packet <proj> --stage diagnose|optimize|score --out packet.json` 导出包含精确 LaTeX 章节号的确定性数据包，由当前宿主 Agent 直读原稿与原图完成分析，再通过 `ingest-plan` → `approve` → `ingest-proposals` → `ingest-scores` 无缝回灌。
- **直连模型模式：** 支持纯离线确定性引擎（`--provider offline`）、本地 Ollama（`--provider ollama`）、本地 Codex CLI（`--provider codex_cli`）及 OpenAI 兼容 / Anthropic / Gemini 接口（均含隐私声明、按提供商隔离的密钥槽位与预算上限）。

---

## 30 秒零门槛快速体验（无需任何 API Key）

### 1. 安装与环境自检

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 基础安装（含完整 CLI、双语 Web 工作台、离线确定性诊断、无损 LaTeX/MD 回写器）
# 同时支持常规 wheel 安装（pip install .）与开发模式（pip install -e .）
pip install .

# 可选扩展：启用 1:1 PDF 渲染与 PyMuPDF 视觉布局指标（AGPL-3.0 可选依赖）
pip install ".[pdf]"

# 检查本机 Python、PyMuPDF、LaTeX 编译器（tectonic/pdflatex/latexmk）、Schema 2.1 标准与前端包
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

# 4. Gate 2：运行离线分析并安全批量采纳通过守卫的有效修改
paperstudio analyze ./mini.paperproject --provider offline
paperstudio batch-decide ./mini.paperproject --accept-pass

# 5. 启动双语可视化 Web 工作台（支持 EN / 中文 与 纸张 / 暖纸 / 暗色主题）
paperstudio studio ./mini.paperproject

# 6. 无损回写导出 .tex + changes.diff + reverse.json + 离线 HTML 报告并验证编译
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
paperstudio batch-decide ./my_paper.paperproject --accept-pass
paperstudio bundle ./my_paper.paperproject --kind review --out ./review_bundle.zip
paperstudio studio ./my_paper.paperproject
```

---

## 项目目录与工程质量

- **核心引擎（`paperstudio/`）：** `models.py`（v7.1 认知模型 / 原子包 / 签核结构）、`resources.py`（源码与非编辑 wheel 双形态资源定位）、`ingest/`（多文件 LaTeX/MD/PDF 与归一化句级坐标定位）、`guard/`（确定性科学守卫 + 从句级指标绑定 + 整稿与语法守卫）、`citation/`（CrossRef/OpenAlex/arXiv 防幻觉核查）、`patch/`（字节级无损回写、Tectonic/LaTeX 编译与逆向还原）、`storage/`（SQLite WAL 事务撤销/重做 + 外部源码 `sync`）、`editorial/`（7 阶段流水线 + Stage 1.5 矛盾检测、统一 `pdf_metrics.py`、v7.1 全稿连贯审计、Schema 2.1 实证对标）、`corpus/`（170 篇分层范例库 + Schema 2.1 标准）、`eval/`（11 项盲读实验 + 三轨双向盲审）、`server/`（安全加固 FastAPI 离线服务，含 ZIP 路径穿越/符号链接拦截与 `signoff-preflight`）、`cli.py`（30 条经自动化测试校验的子命令）。
- **双语 Web 工作台（`frontend/`）：** React + TypeScript + Vitest（`16/16` 单测）+ 本地打包 KaTeX / Inter / JetBrains Mono（零外链 CDN），EN/中文一键切换（英文界面零中文残留）、纸张 / 暖纸 / 暗色 WCAG 对比度主题、滚动虚拟化 1:1 双边 PDF 画布、不遮挡底端锚定悬浮差异卡、括号平衡 `MathText`、BibTeX 重音解码、弹窗焦点陷阱、Gate 1 审批清单、签核与导出前检及三轨盲审哑铃图。
- **Agent Skill（`skill/paper-studio/SKILL.md`）：** 英文优先标准规范，全部 CLI 命令经自动化测试与 Typer 注册表核对（`paperstudio package-skill` 在源码与独立 wheel 环境下均可一键打出含 SHA-256 清单的自包含 ZIP）。
- **实测验证：** `965` 项后端 pytest + `16` 项前端 Vitest（共 `981` 项自动化测试全部通过），`ruff check` 0 告警，独立非编辑态 `.whl` 洁净环境安装与仓库外 CLI 全链路验证通过，`1280×800` / `1440×900` 双语三主题真机浏览器多视口测试 0 控制台报错、0 网络失败。

## 开源许可与致谢

本项目基于 [MIT License](./LICENSE) 开源。实证标准库仅保存公开论文元数据、来源链接与 SHA-256 哈希，仓库中**绝不**分发任何第三方受版权保护 PDF。可选的 PyMuPDF 渲染支持（`pip install ".[pdf]"`）采用独立的 AGPL-3.0 协议，仅在用户主动启用时安装。
