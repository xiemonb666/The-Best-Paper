<div align="center">

# The Best Paper

### *把内容扎实但公式密集、表达僵硬的科研稿件，重构为同行愿意主动读下去、几天后仍记得住的顶级论文。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v9.0.0-0f172a?style=flat-square" alt="Version v9.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/三层实证库-134%20经典%20%2B%2045%20对照%20(179篇)-7c3aed?style=flat-square" alt="179篇三层实证库">
  <img src="https://img.shields.io/badge/Tests-1177%20Passing-16a34a?style=flat-square" alt="1159 后端 + 18 前端测试全通过">
  <img src="https://img.shields.io/badge/Local--First-零遥测本地优先-0f172a?style=flat-square" alt="Local-First">
</p>

[English](./README.md) · **简体中文** · [v9.0 三层实证标准 (中文)](./docs/V9_THREE_LAYER_STANDARD.zh-CN.md) · [v9.0 Three-Layer Standard (EN)](./docs/V9_THREE_LAYER_STANDARD.md) · [Schema 2.2 快照手册](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [架构设计](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> ResNet 用这一个反直觉的科学悖论，让读者瞬间停下来思考、形成预测，并渴望看到下一条公式。
>
> **The Best Paper**（*Paper Studio v9.0*）将科研论文优化从“局部句子润色（Tier 3）”彻底升维为**命题级 360° 全稿结构、数学可视化、主文证明与克制声线重构引擎（Tier 4–5）**，并集成 **1:1 双边 PDF 同步审阅工作台**。v9.0 基于 **179 篇全量 PDF（134 篇 SHA-256 核验经典 + 45 篇普通 arXiv 对照，0 缺失）的三层正交实证研究**，在代码层完整落地 **Layer 0 全稿可交付审计**、**Layer 1 命题依赖图与认识论守恒（`ClaimGraph`）**、**Layer 2 双门禁结构竞技场与四版本消融**、**Layer 3 数学驱动矢量图契约（受限 AST 边界验证 + 真实 `tectonic`/`pdflatex` TikZ 编译）** 以及 **Layer 4–5 分布语义流、纯散文符号法医与强制减法编辑**。

<p align="center">
  <img src="./docs/assets/studio-v8-dark-1280-zh.png" alt="Paper Studio 双语暗色护眼工作台 (1280x800)" width="96%" />
  <br />
  <sub><b>双语可视化工作台（EN / 中文 · 纸张 / 暖纸 / 暗色主题）：</b>集成全新 <b>v9.0 三层语义与减法审计面板</b>（整稿硬错对比、Q1→Q4 原语贯穿度、语义递进比、零评价副词核查）、多路线全稿架构竞技场与 1:1 同步双边 PDF 画布。</sub>
</p>

<p align="center">
  <img src="./docs/assets/studio-v8-dual-pdf-u4.png" alt="Paper Studio 1:1 双边 PDF 同步精读工作台" width="96%" />
  <br />
  <sub><b>1:1 原版 vs. 改后双边 PDF 精读工作台：</b>Tectonic 实编 1:1 双边 PDF 同步滚动对齐、矢量 TikZ 数学图直观对照、左侧克制高对比色条批注与一键复制 Agent 精修指令。</sub>
</p>

---

## v9.0 核心突破：攻克 Tier 3 局部润色天花板，迈入 Tier 4–5 命题级 360° 重构

我们在真实 ICML 论文上对 v8.0 做的严苛盲审复盘暴露了“局部润色”的根本局限：即使局部解释变好，原稿里固有的表格假图、图示数学边界错误、缺失图号、几十个不透明附录标签以及净字数膨胀依然纹丝不动。**Paper Studio v9.0** 通过五层确定性程序守卫 + 大模型主导重构（`paperstudio/v9/`）逐一击穿这些瓶颈：

| 局部润色的顽疾（Tier 3 天花板） | **Paper Studio v9.0** 的工程解法 |
|---|---|
| **原稿硬伤躲在“0 改写退化”背后** — 缺失 `Figure 4/5`、表格文字假图与 40+ 附录标签悬崖原样遗留 | **Layer 0 全稿可交付审计（`baseline_audit.py`）**：将“增量保真”与“全稿可交付洁净度”解耦，硬阻断悬空 `\ref`、硬编码缺失图号（同时精准放行显式 `Appendix~Figure~N`）、版面压缩黑魔法与附录标签悬崖，并标出所有伪表格假图。 |
| **隐性认识论升格与主文证明断崖** — 措辞变华丽却悄悄把假说写成定理，或跳过关键证明过渡 | **Layer 1 & 4 命题依赖图与认识论守恒（`claim_graph.py`）**：校验证明 DAG 无环、叙事债务兑现距离、关键证明步必须留在主文，严格阻断认识论强度偷渡升级与假设/局限丢失。 |
| **装饰性流水线框图与图示数学边界错误** — `d=0` 槽位溢出等图示错误躲过纯文本检查 | **Layer 3 数学驱动矢量图契约（`visual_spec.py`）**：一票否决 `DECORATIVE_PIPELINE_BOXES`（134 篇经典中为 **`0.0%`** vs 对照组 `20.0%`），通过白名单受限 AST 求值器验证 `d=0`、`d=s` 等极端边界断言，并调用本机 `pdflatex` / `tectonic` 编译真实矢量 PDF。 |
| **无补偿膨胀、评价副词与跨节复读** — 净增 `+8.6%` 字数、塞入 `Surprisingly/Remarkably` 与 4 遍重复结论 | **Layer 2 & 5 分布语义流、符号法医与强制减法（`semantic_flow.py`）**：零模型测算 `Q1→Q4` 原语贯穿度与递进比；LaTeX 感知符号法医精准区分句首 `However,` 与 ResNet/Attention 句中 `, however,`；执行括号删除测试、评价副词/标题复读问句核查与净字数膨胀告警。 |
| **宏观结构方案停留在口头计划** — 缺乏硬门禁下的真实候选竞争与消融归因 | **Layer 2 双门禁结构竞技场（`reconstruction.py`）**：在保真、守恒、可逆、视觉边界、页限五道硬门禁下让多条宏观结构候选与原稿 `R0_original` 公平竞争，并提供四版本消融归因（`A_original / B_surface_only / C_structure_only / D_full_360_v9`）。 |

---

## 179 篇全量三层实证研究（134 经典 vs. 45 普通对照 · 0 缺失）

完整打包于 `paperstudio/corpus/data/semantic_symbol_laws_v9.json`，可通过 `paperstudio standard --v9 --type <track>` 与 `GET /api/v9/laws` 零延迟调用：

1. **Layer 1 · 深层语义基因层（全部 6 项均在 $q < 10^{-10}$ 显著分离）：**
   - 核心原语辐射力 `4.43` vs `2.69`（$\delta=+0.873$）、直觉先于形式化 `4.32` vs `2.71`（$\delta=+0.840$）、图文互补 `4.25` vs `2.78`（$\delta=+0.785$）、认知预测误差 `4.14` vs `2.53`（$\delta=+0.779$）、语义递进 `4.29` vs `2.91`（$\delta=+0.761$）、认识论诚实 `4.21` vs `3.04`（$\delta=+0.684$）。
   - **零装饰性流程图**（`0.0%` vs `20.0%`）、**单一统一原语**（`85.8%` vs `46.7%` 多模块拼接）、**零增量填缝开篇**（`0.0%` vs `42.2%`）、**`PRIMITIVE_SWAP → INTUITION_BRIDGE / FIRST_PAYOFF` 转移率 `89.6%`**。
2. **Layer 2 · 零模型分布语义流（跨五赛道普适定律）：**
   - **`Q1 → Q4` 核心原语持续度**：**`32.39%`** vs **`27.72%`**（$\delta=+0.458$，$q<10^{-4}$，五赛道一致性 Kruskal–Wallis $p_{\text{KW}}=0.9976$）。
   - **语义递进比（局部连贯 / 远距冗余）**：**`1.440`** vs **`1.369`**（$\delta=+0.269$，$q=0.0345$）。
3. **Layer 3 · 42 维符号与五赛道分层规律（7 项 BH-FDR 普适定律 + 18 项 Kruskal–Wallis $q<0.01$ 赛道差异）：**
   - 更低句首 `However,`（`0.49` vs `0.87`/千词，$\delta=-0.418$）、更高语义旁注括号 `()`（`9.07` vs `5.63`/千词，$\delta=+0.359$）、长破折号 `—`（`0.54` vs `0.18`/千词，$\delta=+0.300$）、高价值问句 `?`、显式猜想声线、$\le 8$ 词超短句与无逗号陈述句；五赛道按证据体裁精准分层，绝不千篇一律。

---

## 真实端到端三方盲审验收（原稿 vs. v8.0 vs. v9.1 360°）

我们在真实未见 45 页 ICML 理论投稿（*The Sample Cost of Synchronization in Top-Quantile Arm Identification*）上执行了完整 **v9.0 五次结构手术**，并经历了两轮严苛对抗盲审（首轮盲审 Codex 揪出 12 处局部数学/边界精度细节并全部修复），最终在 **4 路物理气隙隔离、位置完全对调的双模型盲审（Codex Astra 6.3 Ultra ×2 + Antigravity Neon ×2，零泄露、0% 位置偏置）** 中实现 **4/4 全票 #1 胜出**：

| 三方气隙盲审指标（4 路双模型正反序 · 原稿 vs. v8.0 vs. v9.1 360°） | 原稿 (Orig) | v8.0 (局部润色) | **v9.1 360° (五次结构手术)** | 较原稿净提升 |
|---|---:|---:|---:|---:|
| **盲审综合排名第 1（Codex ×2 + Antigravity ×2）** | 0 / 4 | 0 / 4 | **4 / 4（全票胜出）** | **100% 一致** |
| **整稿事实否决（Whole-Manuscript Veto）** | 0 / 4 | 0 / 4 | **0 / 4（零否决）** | — |
| **5 项闭卷主文理解与推导任务通过率** | `4 / 20` (`20%`) | `4 / 20` (`20%`) | **`20 / 20` (`100% PASS`)** | **`+80 pp`** |
| **5 项闭卷理解任务均分（0–10）** | `4.73` | `5.04` | **`9.14`** *(Codex `9.05`, AGY `9.22`)* | **`+4.41`** |
| **ICML 综合评分（1–10）** | `5.13` | `4.90` | **`7.40`** *(Codex `6.35`, AGY `8.45`)* | **`+2.27`** |
| **重构层级判定（Tier 1–5）** | `2.65` | `2.60` | **`4.35`** *(Codex `4.15`, AGY `4.55`)* | **`+1.70`** |
| **科学保真与主文证明可核验性（0–10）** | `5.15` | `5.23` | **`7.95`** | **`+2.80`** |
| **好奇心与阅读牵引力（0–10）** | `5.23` | `5.45` | **`8.73`** | **`+3.50`** |
| **核心原语记忆点与三句话复述（0–10）** | `5.28` | `5.38` | **`8.90`** | **`+3.62`** |
| **视觉图表与宏观结构清晰度（0–10）** | `3.78` | `3.35` | **`8.55`** | **`+4.77`** |
| **作者声线克制与零 AI 腔（0–10）** | `8.05` | `4.88` *(明显退步)* | **`8.30`** *(反超原稿)* | **`+0.25`** *(较 v8 +3.42)* |

- **确定性 Layer 0–5 实测变化**：基线硬错 `2 BLOCK, 1 WARN → 0 BLOCK, 0 WARN (deliverable_clean=True)`；表格假图 `3 → 0`（替换为两张实编矢量 TikZ 数学图并彻底修复原 Fig. 2 `d=0` 槽位溢出 bug）；不透明附录标签 `40 → 5`；新增 §3.2 四阶段算法表与 `Proposition 1` 消融命题；补全主文两处证明过渡（$t > l^* \Rightarrow n_{t-1} \le n_{l^*} \le z$ 与 $Z_i = \min(P_i/H_0, z_{i+1}) \Rightarrow z_{i+1+r} \ge 4^r z$）；净字数仅 `+0.23%`（彻底消除 v8.0 `+8.57%` 膨胀，评价副词 `0.0/1k`）。
- **诚实披露**：全部自动化盲审均严格标注为 `model_simulation`（绝不替代真人 48–72 小时延迟记忆实测，支持通过 `paperstudio blind probe` 执行）；因独立主文评审包刻意不含外部附录完整证明，Codex 在未见附录时保守将 ICML 总分压在 `6.3–6.4`，同时对 5 项主文理解与验证任务给出了 `10/10 PASS`（均分 `9.05/10`）。

---

## 30 秒零门槛快速体验（无需 API Key）

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 基础安装（含 CLI、双语 Web 工作台、v9.0 五层引擎与无损回写器）
pip install .

# 可选扩展：启用 1:1 PDF 渲染与 PyMuPDF 布局指标（AGPL-3.0 可选依赖）
pip install ".[pdf]"

# 自检环境、LaTeX 编译器（tectonic/pdflatex）、179 篇三层定律库与前端静态包
paperstudio doctor

# 按赛道输出 v9.0 179 篇三层写作宪法
paperstudio standard --v9 --type theory

# 对任意论文项目执行 Layer 0 硬错 + Layer 2/5 语义流与减法审计，并启动双语 Web 工作台
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio v9-audit ./mini.paperproject --track architecture_mechanism
paperstudio studio ./mini.paperproject
```

---

## 工程架构与实测质量

- **`paperstudio/v9/`（v9.0 全新引擎）**：`baseline_audit.py`（Layer 0 整稿硬错审计）、`claim_graph.py`（Layer 1/4 命题依赖图与认识论守恒）、`visual_spec.py`（Layer 3 数学驱动矢量图契约、受限 AST 边界断言与真实 TikZ 编译）、`reconstruction.py`（Layer 2 双门禁候选排序与四版本消融）、`semantic_flow.py`（Layer 2/5 零模型分布语义流、纯散文符号法医与强制减法）。
- **后端与 CLI（32 条子命令）**：融合 v8.0 可逆结构编译器、P1 实体化重解析与 7 分量指纹 $H_C$、179 篇三层实证库 `semantic_symbol_laws_v9.json` + 134 篇深读档案 + 612 条去名化算子、防幻觉引用核查与 FastAPI `/api/v9/laws` + `/api/projects/{id}/v9-audit`。
- **双语 Web 工作台（`frontend/`）**：新增 `V9SemanticAuditPanel`（Layer 0 交付洁净度前后对比 + Layer 2 语义流 + Layer 5 减法与声线）、1:1 同步双边 PDF 画布、零外链本地打包 KaTeX/字体、EN/中文一键切换。
- **全量验证**：**`1,159`** 项后端 pytest（含 **89 项 v9.0 单测/API/CLI/真实 TikZ 编译测试** + **14 项 v8.0 反事实测试**）+ **`18`** 项前端 Vitest（共 **`1,177` 项全通过，0 失败**），`ruff check` 0 告警，`dist/paper-studio-skill-v9.0.0.zip` 打包验证通过，`1440×900` EN/中文真机浏览器实测 0 控制台报错、0 HTTP 4xx/5xx 失败。

## 开源许可

MIT License — 详见 [LICENSE](./LICENSE)。179 篇实证基准仅保存公开元数据、链接与 SHA-256，仓库不分发任何第三方版权 PDF。可选的 PyMuPDF 渲染依赖（`pip install ".[pdf]"`）采用独立的 AGPL-3.0 协议。
