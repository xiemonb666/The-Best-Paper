<div align="center">

# The Best Paper

### *把内容扎实但公式密集、表达僵硬的科研稿件，重构为同行愿意主动读下去、几天后仍记得住的顶级论文。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v8.0.0-0f172a?style=flat-square" alt="Version v8.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Schema%202.2-134%20经典%20%2B%2043%20洁净对照-7c3aed?style=flat-square" alt="134 Verified Classics + 43 Clean Controls">
  <img src="https://img.shields.io/badge/Tests-1088%20Passing-16a34a?style=flat-square" alt="1070 Backend + 18 Frontend Tests Passing">
  <img src="https://img.shields.io/badge/Local--First-零遥测本地优先-0f172a?style=flat-square" alt="Local-First">
</p>

[English](./README.md) · **简体中文** · [7 条深层法则与 Schema 2.2 标准 (EN)](./BEST_PAPER_WRITING_STANDARD.md) · [写作标准 (中文)](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [架构设计](./docs/ARCHITECTURE.md) · [中文使用手册](./docs/USER_GUIDE.zh-CN.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> ResNet 用这一个反直觉的科学悖论，让读者瞬间停下来思考、形成预测，并渴望看到下一条公式。
>
> **The Best Paper**（*Paper Studio v8.0*）是一个本地优先、完全开源的 **大模型主导、程序辅助（LLM-Led, Program-Assisted）** 科研论文全稿升维编译器与 **1:1 双边 PDF 可视化审阅工作台**。v8.0 彻底解除人为 Token / 图像 / 建议条数上限，融合 **全稿深度科学考古**、**多路线全稿架构竞技场（原稿顺序始终有权胜出）**、**10 个可组合科学推理算子（`OP01–OP10`）**、**134 篇经典论文双模型四遍独立精读档案与 612 条匿名障碍索引写作算子（Schema 2.2）**、**隔离式作者科学共创台（`PROPOSED_NOT_MEASURED`）**，以及 **P0/P1 可逆结构编译器 + 实体化重解析 + 双向主张审计 + 物理隔离双向盲审实验室**。

<p align="center">
  <img src="./docs/assets/studio-v8-dark-1280-zh.png" alt="Paper Studio v8.0 中文暗色主题全稿架构竞技场、独立科学共创台与多对多溯源 (1280x800)" width="96%" />
  <br />
  <sub><b>Paper Studio v8.0 全稿架构竞技场与溯源控制台（中文 · 暗色护眼主题 · 1280×800）：</b>直观对比多条全稿架构路线（含 <code>R0_original</code> 原稿对照与被保真门禁硬淘汰的高风险路线），审阅约 180 词一次性试读样稿、<code>PROPOSED_NOT_MEASURED</code> 独立科学共创提案、多对多跨页溯源跳转与 <code>H_C</code> 加密指纹签章。</sub>
</p>

<p align="center">
  <img src="./docs/assets/studio-v8-dual-pdf-u4.png" alt="Paper Studio v8.0 1:1 双边 PDF 可视化工作台实测 2026 年 3 月全新未见论文 arXiv:2603.20987" width="96%" />
  <br />
  <sub><b>1:1 原版 vs. 改后双边 PDF 精读工作台（2026 年 3 月全新未见论文 <code>arXiv:2603.20987</code>，39 页实编）：</b>Tectonic 实编 1:1 双边 PDF 同步对齐、左侧克制高对比色条批注、多模态 Gate 3 隔离打分（<code>9.3/10</code>，含渲染图直接视觉核验）、红→绿行内语义对比与一键复制 Agent 精修指令。</sub>
</p>

<p align="center">
  <img src="./docs/assets/studio-v8-tournament-en.png" alt="Paper Studio v8.0 English Paper Theme Tournament Panel at 1440x900" width="96%" />
  <br />
  <sub><b>1440×900 英文纸张精读主题：</b>无缝中/英切换（英文界面零中文残留），完整展示全稿架构路线评分、一次性原型预览与 7 条深层认知建构法则。</sub>
</p>

---

## v8.0 范式升级：大模型主导科学判断 × 程序辅助确定性验证

普通 AI 润色有四大顽疾：只换形容词不升维、静默扭曲科学事实、局部修补割裂上下文、在同一上下文里自改自评。**Paper Studio v8.0** 将“最高上限的科学叙事判断（不省 Token、由大模型全量深读主导）”与“绝不妥协的数学与结构守卫（由确定性程序严格校验）”清晰解耦：

| 通用 AI 润色的典型灾难 | **The Best Paper (v8.0)** 的工程解法 |
|---|---|
| **表面换词与模板克隆** — 堆砌廉价反问句，或把所有论文都硬套成同一个“ResNet 悖论模板” | **Stage 1 全稿深度科学考古**（默认无截断、逐公式/逐证明/逐渲染原图全量深读）+ **Stage 2 多路线架构竞技场**（同时生成 3–4 条差异化全稿路线与一次性试读样稿，**`R0_original` 原稿顺序永远有权获胜**，任何存在科学失真风险的路线在排序前先被硬淘汰）+ **10 个可组合推理算子（`OP01–OP10`）** + 来自 134 篇经典的 **612 条去名化障碍索引算子**（起草阶段自动抹除经典论文标题与作者名，杜绝生硬模仿）。 |
| **静默科学漂移与未经核验的改写** — 悄悄改写量词顺序、漏掉假设条件、删改数字、篡改章节号或捏造引用 | **确定性科学主张守卫 + Stage 1.5 全文内部自相矛盾检测** + **防幻觉引用核查**（CrossRef / OpenAlex / arXiv）+ **P0 可逆结构编译器 (`ExpositionPlan`)** + **P1 实体化改后源码重解析**（真实落盘编译改后稿件，生成 `BlockAlignmentEdge` 多对多溯源、运行双向主张审计并计算 **7 分量候选指纹 $H_C$**）+ **诚实区分 `verified` 与 `draft` 导出**（未通过严格形式认证的 `verified` 导出直接硬阻断，绝不伪造认证）。 |
| **编造实验与跨段接缝断裂** — 捏造论文没跑过的消融实验，或改第 3 段却弄断第 4 段先行词与兄弟图注 | **物理隔离的作者科学共创台**（`discovery_workbench.json`）：主动提出可证伪后续假说与诊断图分镜，严格标注 **`PROPOSED_NOT_MEASURED`** 且在代码层禁止自动写入正文。配合 **原子协同修改包**、**Stage 5.5 缝合器** 与确定性接缝检查。 |
| **自改自评与盲审泄露** — 在同一会话里给自己打高分，或在盲测中泄露路径/版本线索 | **Gate 1–4 闭环** + **多模态隔离 Gate 3 逐条核验**（新会话直读渲染图 PNG 与差异；`factual_pass=False` 硬拦截）+ **物理隔离气隙双向盲审实验室**（`blind_lab.py` 为每次评测创建洁净临时隔离目录，附自动化泄露扫描与正反序双模型消偏）。 |

---

## 134 篇顶级经典四遍独立精读库与 Schema 2.2 对照实证标准

我们将经 SHA-256 原文核验的顶级范例库从 110 篇扩展至 **134 篇**（覆盖 1948–2026 年共 **3,864 页原版 PDF**，新增 24 篇 2025–2026 ICLR/NeurIPS/ICML 最佳/杰出论文与 *Nature*/*Science* AI4S 里程碑，其中包括 **6 篇正式发表的 *Nature* 开放获取原版 PDF**：*AlphaFold 2*、*AlphaFold 3*、*AlphaGeometry*、*FunSearch*、*GenCast* 与 *GNoME*）。

全部 **134 篇经典论文** 均完成了 **独立四遍双模型精读**：
- **Pass A（Antigravity 精读）** + **Pass B（Blind Codex 零先验独立盲读）** + **Pass C/D 确定性交叉裁决**（`134/134` 双模型核验、`134/134` 原文页码逐字核验引文、`134` 份五层深度工艺档案 `deep_craft_dossiers_v8.json`、**`612`** 条匿名障碍索引可迁移算子 `transferable_operators_v8.json`，以及记录多版本差异的 `work_editions.json`）。
- **194 篇完整范例库透明分层：** `134` 篇 `dual_verified` 双模型四遍精读经典（`curated_v4`）+ `15` 篇历史阅读档案（`legacy_v3_reading`）+ `45` 篇历史理论索引（`legacy_v3_award`）。

### Schema 2.2 统一口径对照实证：134 篇经典 vs. 43 篇洁净普通 arXiv 对照组

用同一套统一解析引擎（`paperstudio/editorial/pdf_metrics.py`）测量 134 篇核验经典与 43 篇洁净普通 arXiv 对照论文（计算 Cliff's Delta $\delta$、95% Bootstrap CI、双侧 Mann–Whitney U $p_{\text{raw}}$ 与 Holm–Bonferroni $p_{\text{adj}}$）：

| 研究赛道 | 篇数 N | 正文页数中位数 | 引言词数 (IQR) | 图 1 位于 1–2 页比例 | 显式问句中位数 |
|---|---:|---:|---:|---:|---:|
| **全部核验经典 (`overall`)** | **134** | `11` | `481.5–852.75` | `49.3%` | `0` |
| **自然科学与 AI4Science (`nature_science_ai4s`)** | **20** *(含 6 篇 Nature PDF)* | `14.5` | `470.75–1007.5` | `50.0%` | `0` |
| **理论与基础 (`theory`)** | **30** | `11.5` | `507.25–910` | `20.0%` | `1` |
| **架构与机制 (`architecture_mechanism`)** | **30** | `10` | `463.5–874.25` | `50.0%` | `0` |
| **生成与视觉 (`generative_vision`)** | **24** | `10` | `436.5–786.5` | `75.0%` | `0` |
| **LLM / RL / 实证 (`llm_rl_empirical`)** | **30** | `11` | `561.25–784.75` | `56.7%` | `1` |

> **诚实的统计审计结论（Schema 2.2 · 134 篇经典 vs. 43 篇洁净对照）：**
> - **全部 14 项表层指标在 Holm–Bonferroni 多重检验校正后均未达到统计显著（0/14 显著，$p_{\text{adj}} \ge 0.2499$）。** 我们坦诚公开这一实证结论：表层统计指标仅作**描述性先验参考**，绝不作为自动触发改写的硬配额。真正决定论文魅力上限的是 **7 条深层认知建构法则** 与 **10 个可组合推理算子（`OP01–OP10`）**。
> - **未校正探索性趋势（$p_{\text{raw}} < 0.05$）：** 更少的转折套词堆砌（`1.56` vs `2.06` 次/千词，$\delta = -0.241$，$p_{\text{raw}}=0.0179$，$p_{\text{adj}}=0.2499$）、更饱满的自包含图注（`40.5` vs `40` 词，$\delta = +0.206$，$p_{\text{raw}}=0.0478$，$p_{\text{adj}}=0.5741$）以及理论/实证赛道上尾略多的显式问句（中位 `0` vs `0`，$\delta = +0.192$，$p_{\text{raw}}=0.0368$，$p_{\text{adj}}=0.4784$）。
> - **真实多篇 Nature 正式刊物分层就绪：** `format_strata["nature_science_journal"]` 从 `n=1` 升至 **`n=6`**（`case_study_only=False`），正式形成独立期刊版式基线。

---

## 全新未见真实论文端到端验收（零语料重叠）

### 1. v8.0 实测：2026 年 3 月全新未见 arXiv 论文 `U4`（`arXiv:2603.20987`）

我们在从未参与设计与标准库构建的 2026 年 3 月全新 arXiv LaTeX 论文 **`arXiv:2603.20987`**（*Interpreting the Synchronization Gap: The Hidden Mechanism Inside Diffusion Transformers*，397 节点、21 文件、8,644 词、39 页 Tectonic PDF、JHEP 导言区 `\abstract{...}`）上完整走通 v8.0 全流程：

- **Stage 1 考古真实捕获已发表原稿固有科学漏洞：** 摘要第 2 句与 §2.5 Prediction 4 宣称同步间隙“完全坍塌”，但 §4.1/§5 实测图像输出仍保留持续 $\Delta\tau \approx 39\text{--}41$ 步滞后；Prediction 3 在 $\gamma_{s,\ell}$ 未测量的情况下过度宣称“幅值”；第 319 行存在截断残句；开篇 170 词泛泛可解释性铺垫夹杂不准确线性回归因果断言；原稿多余 LaTeX 逗号（`H_{\ell},_0`、`V_{\ell,0},`）作为非侵入 `scientific_gap` 诚实报告。
- **Stage 2 架构竞技场与独立共创台：** 对比 4 条完整路线（`R1_two_level_paradox_lift` 约束最优推荐 `9.16/10`，组合 `OP02+OP03+OP05+OP09`；`R2_inverse_rg_frame` `8.02/10`；`R0_original` `7.23/10`；`R3_aggressive_unified_overclaim` 因保真风险被直接淘汰），并生成 2 份 `PROPOSED_NOT_MEASURED` 独立共创实验提案（`DISC-01`、`DISC-02`）。
- **多模态隔离 Gate 3 逐条核验：** **`11/11` `scientific_fidelity_pass=True`**、**`10/10` 实质修改均获 `strong_upgrade`**、均值 **`9.06 / 10`**（区间 `8.7–9.4`），并对渲染后的 `before_p005.png` 图 1 进行了直接视觉核验。
- **物理隔离气隙双模型双向盲审**（`leakage_warnings: []`，Codex 正序 + Codex 反序 + Antigravity 正序 + Antigravity 反序）：

| 盲审维度（2026 年 3 月全新未见 `U4` · 4 组气隙隔离试验） | 原稿均值 | v8.0 改后均值 | 净提升 (Δ) | 位置偏置 | 事实保真 |
|---|---:|---:|---:|---:|---:|
| **双向盲审偏好（Codex + Antigravity · 正反序）** | 0 / 4 | **4 / 4** | **100% 全票胜出** | **`0%`** | **`4 / 4` PASS** |
| **科学理解清晰度** | `5.75` | **`8.50`** | **`+2.75`** | — | — |
| **认知好奇心牵引力** | `5.00` | **`8.50`** | **`+3.50`** | — | — |
| **公式动机与直觉建立** | `6.00` | **`9.00`** | **`+3.00`** | — | — |
| **边界诚实度与范围精确性** | `4.25` | **`8.50`** | **`+4.25`** | — | — |
| **午饭三句话复述记忆点** | `5.50` | **`8.75`** | **`+3.25`** | — | — |

- **P1 实体化重解析与无损还原：** `H_C = bdb4b1b16362254f`、`reverse_ok = True`、39 页 Tectonic 1:1 双边 PDF（`10/10` 修改跨度双边精准定位）、`restore_export` 原稿逐字节还原与导入原文件 SHA-256 精确一致（`cf84acfd09eb38db`）。
- **诚实工程披露：**
  1. 确定性双向 `claim_audit` 对自然语言重写采取保守策略（无法纯符号形式证明时标记为 `UNVERIFIABLE`）。因此 `export_kind="auto"` 会坦诚导出带 `UNVERIFIED_DRAFT_WARNING.txt` 的 `draft` 包，而 `export_kind="verified"` 在未取得正式形式认证时强制阻断（绝不伪造通过）。
  2. 所有模型盲审均严格标记为 `model_simulation`，绝不替代真人 48–72 小时延迟记忆实测（支持通过 `paperstudio blind probe` 开展）。

### 2. 历史跨领域基线（v7.0 → v7.1 于 3 篇跨领域未见 arXiv 论文）

前期已在 `arXiv:2510.21945`（纯理论，64 页）、`arXiv:2410.11842`（架构创新，24 页）与 `arXiv:2507.23428`（AI4Science，38 页）完成 36 份双模型双向盲审（原始偏好 `29 改后 / 6 平 / 1 原稿`、`0/18` 翻转、好奇心 `+1.69`、记忆点 `+1.72`、公式图表 `+1.46`），并据此推动了 v8.0 可逆结构编译器、实体化重解析与气隙隔离盲审台的全面落地。

---

## 系统架构：v8.0 大模型主导编译器与程序确定性治理

```mermaid
flowchart LR
    A["原始论文\n(.tex / .zip / .md / .pdf)"] --> B["Stage 1: 全稿深度考古\n全量公式、证明、原图\n+ Stage 1.5 矛盾检测 & 引用反查"]
    B --> C["Stage 2: 全稿架构竞技场\n3-4 条路线（含 R0_original）\n+ 一次性原型 + 隔离科学共创台"]
    C -->|作者选定路线| D["Stage 3: P0 可逆结构编译器\nOP01-OP10 + 612 匿名算子\n+ 原子协同包 + Stage 5.5 缝合"]
    D --> E["Stage 4: P1 实体化重解析\n实编改后源码与 1:1 双 PDF\n7 分量指纹 H_C + 双向主张审计"]
    E --> F["Stage 5: 多模态 Gate 3 与气隙盲审\n独立新会话直读原图 + 差异\n+ 诚实区分 verified / draft 导出"]
```

- **原生宿主免额外 API Key 模式：** 已在 Antigravity、Codex 或 Claude Code 中工作？用 `paperstudio packet <proj> --stage diagnose|optimize|score --out packet.json` 导出已注入 v8.0 推理算子与匿名经典策略的数据包，由当前宿主 Agent 直读原稿与原图完成深度分析，再通过 `ingest-plan` → `approve` → `ingest-proposals` → `ingest-scores` → `v8-materialize` 无缝回灌。
- **直连模型模式：** 支持纯离线确定性引擎（`--provider offline`）、本地 Ollama（`--provider ollama`）、本地 Codex CLI（`--provider codex_cli`）及 OpenAI 兼容 / Anthropic / Gemini 接口（均含隐私声明与按提供商隔离的密钥槽位）。

---

## 30 秒零门槛快速体验（无需任何 API Key）

### 1. 安装与环境自检

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 基础安装（含完整 CLI、双语 Web 工作台、v8.0 结构编译器、无损 LaTeX/MD 回写器）
# 同时经独立 wheel 安装（pip install .）与开发模式（pip install -e .）验证
pip install .

# 可选扩展：启用 1:1 PDF 渲染与 PyMuPDF 视觉布局指标（AGPL-3.0 可选依赖）
pip install ".[pdf]"

# 检查本机 Python、PyMuPDF、LaTeX 编译器（tectonic/pdflatex/latexmk）、Schema 2.2 标准与前端包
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

# 4. Gate 2 & P1 实体化重解析：运行离线分析、采纳安全修改并计算 H_C 实体化状态
paperstudio analyze ./mini.paperproject --provider offline
paperstudio batch-decide ./mini.paperproject --accept-pass
paperstudio v8-materialize ./mini.paperproject --mode accepted

# 5. 启动双语可视化 Web 工作台（支持 EN / 中文 与 纸张 / 暖纸 / 暗色主题）
paperstudio studio ./mini.paperproject

# 6. 无损回写导出 .tex + changes.diff + reverse.json + 离线 HTML 报告（支持 auto / verified / draft）
paperstudio export ./mini.paperproject ./mini_export --export-kind auto --compile
```

### 3. 原生宿主免额外 API Key 深度改稿（Antigravity / Codex / Claude Code）

```bash
paperstudio open ./my_paper/main.tex --project ./my_paper.paperproject
paperstudio citations ./my_paper.paperproject --online
paperstudio packet ./my_paper.paperproject --stage diagnose --out ./gate1_packet.json
# -> 宿主 Agent 完成 Stage 1 深度考古、多路线架构竞技场与独立科学共创提案
paperstudio ingest-plan ./my_paper.paperproject ./gate1_plan.json
paperstudio approve ./my_paper.paperproject --skip ISS-12
paperstudio packet ./my_paper.paperproject --stage optimize --out ./gate2_packet.json
# -> 宿主 Agent 按作者授权路线全稿升维（被跳过的区间由代码强制保护）
paperstudio ingest-proposals ./my_paper.paperproject ./gate2_proposals.json
paperstudio v8-materialize ./my_paper.paperproject --mode preview --compile
paperstudio packet ./my_paper.paperproject --stage score --out ./gate3_packet.json
# -> 新开隔离上下文（或对端 Harness）直读渲染图与差异盲评每条修改 -> gate3_scores.json
paperstudio ingest-scores ./my_paper.paperproject ./gate3_scores.json
paperstudio batch-decide ./my_paper.paperproject --accept-pass
paperstudio v8-materialize ./my_paper.paperproject --mode accepted --compile
paperstudio bundle ./my_paper.paperproject --kind review --out ./review_bundle.zip
paperstudio studio ./my_paper.paperproject
```

---

## 项目目录与工程质量

- **核心引擎（`paperstudio/`）：**
  - **`v8/`**：`fingerprint.py`（7 分量候选指纹 $H_C$）、`compiler.py`（可逆结构 AST 编译器 `ExpositionPlan`，支持跨节重排/合并/拆分与字节级无损还原）、`materialize.py`（P1 改后源码实体化重解析、双向主张审计、`BlockAlignmentEdge` 溯源与 `ReleaseCertificate`）、`convergence.py`（多 Harness 收敛协调器）。
  - **`corpus/`**：**194 篇精选范例库**（`134` 篇双模型四遍精读经典 + `15` 篇历史阅读 + `45` 篇历史理论）、`work_editions.json`（134 作品版本注册表）、`deep_craft_dossiers_v8.json`（134 份五层深度工艺档案）、`transferable_operators_v8.json`（**612** 条去名化障碍索引算子）与 Schema `2.2` `best_paper_empirical_laws.json`（`134` 经典 vs. `43` 洁净对照、含 `6` 篇正式 *Nature* PDF）。
  - **`ingest/`、`guard/`、`citation/`、`patch/`、`storage/`、`editorial/`、`eval/`、`server/`、`cli.py`（31 条子命令）：** 支持 JHEP 导言区 `\abstract{...}` 与多文件 LaTeX/MD/PDF 解析、确定性主张守卫 + Stage 1.5 矛盾检测、CrossRef/OpenAlex/arXiv 引用核查、字节级无损回写与 Tectonic/LaTeX 编译、SQLite WAL 事务撤销栈、物理隔离气隙盲审实验室、安全加固 FastAPI 服务与 wheel 兼容资源加载器。
- **双语 Web 工作台（`frontend/`）：** React + TypeScript + Vitest（`18/18` 单测）+ 本地打包 KaTeX / Inter / JetBrains Mono（零外链 CDN），EN/中文一键切换、纸张 / 暖纸 / 暗色 WCAG 主题、`V8TournamentPanel`（多路线竞技场 + 一次性原型 + `PROPOSED_NOT_MEASURED` 科学共创 + 多对多双边页码跳转溯源 + 发布签章）、滚动虚拟化 1:1 双边 PDF 画布与三轨盲审看板。
- **Agent Skill（`skill/paper-studio/SKILL.md`）：** v8.0 英文优先标准规范，全部 CLI 命令经自动化测试与 Typer 注册表核对（`paperstudio package-skill` 在源码与独立 wheel 下均可打出含 SHA-256 清单的自包含 ZIP）。
- **实测验证：** `1,070` 项后端 pytest（含 **14/14 项 v8.0 反事实认证测试**）+ `18` 项前端 Vitest（共 `1,088` 项自动化测试全部通过），`ruff check` 0 告警，独立非编辑态 `.whl` 洁净环境安装与仓库外 CLI 全链路验证通过，`1440×900` EN 纸张与 `1280×800` 中文暗色真机浏览器多视口测试 0 控制台报错、0 网络失败。

## 开源许可与致谢

本项目基于 [MIT License](./LICENSE) 开源。实证标准库仅保存公开论文元数据、来源链接与 SHA-256 哈希，仓库中**绝不**分发任何第三方受版权保护 PDF。可选的 PyMuPDF 渲染支持（`pip install ".[pdf]"`)采用独立的 AGPL-3.0 协议，仅在用户主动启用时安装。
