<div align="center">

# The Best Paper

### *把内容扎实但公式密集、表达僵硬的科研稿件，重构为同行愿意主动读下去、几天后仍记得住的顶级论文。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v10.0.0-0f172a?style=flat-square" alt="Version v10.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/实证语料库-134%20经典%20%2B%2045%20对照%20(179篇)-7c3aed?style=flat-square" alt="179篇实证语料库">
  <img src="https://img.shields.io/badge/Tests-1356%20Passing-16a34a?style=flat-square" alt="1334 后端 + 22 前端测试全通过">
  <img src="https://img.shields.io/badge/Local--First-零遥测本地优先-0f172a?style=flat-square" alt="Local-First">
</p>

[English](./README.md) · **简体中文** · [v10.0 第一性原理标准 (中文)](./docs/V10_FIRST_PRINCIPLES_STANDARD.zh-CN.md) · [v10.0 First-Principles Constitution (EN)](./docs/V10_FIRST_PRINCIPLES_STANDARD.md) · [179 篇数据同步实证报告 (中文)](./docs/V9_THREE_LAYER_STANDARD.zh-CN.md) · [架构设计](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> **四次测试中等待并不提升任一目标的单独最优值，为什么两批仍能把联合保证的最低样本数从 5 压到 4？**
> 真正难忘的顶级论文绝不靠华丽辞藻或装饰性比喻，而是交给读者一个紧凑的**可执行心智模型（Executable Mental Model）**——让读者自己推演出预期，在看到下一条公式时恍然大悟。
>
> **The Best Paper**（*Paper Studio v10.0*）是一套本地优先、抗刷分（Anti-Goodhart）的科研论文第一性原理重构与审阅系统，集成了**数据零漂移的 179 篇实证库（134 篇 SHA-256 核验经典 + 45 篇普通 arXiv 对照）**、**一等结构子树事务（`MOVE_SECTION_SUBTREE`）**、**密码学 `CandidateAssessment` 与 `ReleaseCertificate` 发布体系**、**不可变操作级修改理由台账（`RationaleLedger`）**、**16 类对抗诱饵评测校准门禁**以及**零虚假绿标的 1:1 双边 PDF 同步审阅工作台**。

<p align="center">
  <img src="./docs/assets/studio-v8-dark-1280-zh.png" alt="Paper Studio 双语暗色护眼工作台 (1280x800)" width="96%" />
  <br />
  <sub><b>双语可视化工作台（EN / 中文 · 纸张 / 暖纸 / 暗色主题）：</b>集成全新 <b>v10.0 操作级理由台账与密码学发布认证面板</b>（真实 VERIFIED RELEASE vs UNVERIFIED DRAFT、16 诱饵校准 FPR/Recall、逐条原子改动前后对照与科学不变量核查）与 1:1 同步双边 PDF 画布。</sub>
</p>

---

## v10.0 核心跃升：从防刷分红队审计到第一性原理密码学信任体系

我们在 Codex（`Astra 6.3 Ultra`）与 Antigravity（`Neon`）联合六战线红队挑刺中真实复现了 **13+ 项可被刷分绕过的漏洞**（300 句复读诱饵击败真稿、1mm 空 TikZ 垫片绕过图示校验、后端硬编码假绿标、多文件 `\input` 审计盲区、Gate 3 导出后篡改哈希以及语料库 214 条正则污染算子）。**Paper Studio v10.0** 从根源上逐一封死全部漏洞，并完成五大架构升维：

| 过往系统 / 表面润色的结构性顽疾 | **Paper Studio v10.0** 的根治方案 |
|---|---|
| **假绿标与前后端脑裂** — 服务端曾伪造证书字典，`export` 允许未认证草稿静默放行 | **单一密码学真相源（`assess_candidate` + `certify_release`）**：结合 `SOURCE_DATE_EPOCH` 比特级可复现 LaTeX/Tectonic 编译计算 7 分量指纹 $H_C$。`export --export-kind verified` 严拒一切未认证输出，草稿强制加注 `UNVERIFIED DRAFT`。 |
| **单一叙事模板与人造戏剧冲突** — 强行给增量发现套 ResNet 悖论或生硬比喻 | **12 条科学合法叙事路线 + 7 项默认关闭类比门禁（`paperstudio/v10/eligibility.py`）**：先按证据选择最小合法路线（将**受控增量发现**列为一等合法路线），一票否决“大家一直以为 X”伪共识与无结构同构映射的装饰性类比。 |
| **刷分词频/标点欺骗打分器** — 300 句复读、伪戏剧和空 TikZ 骗过启发式打分 | **16 诱饵校准门禁 + 9 维纯大模型认知评测 + 四门禁非标量筛选（`eval_engine.py`, `reconstruction.py`）**：词频/标点在候选胜出排序中权重严格为 **0**。盲审裁判必须先通过 16 诱饵校准（负诱饵误选率 $\le 15\%$、科学退化否决召回率 $\ge 85\%$、A/A 偏置 $\le 15\%$）方可排名，且始终允许 `R0_original` 或 `inconclusive` 胜出。 |
| **黑盒整节替换（“提升清晰度”）** — 无法逐条审视为何改、依据是什么、守住了哪些科学不变量 | **不可变哈希绑定操作级理由台账（`rationale_ledger.py`）**：每条实质修改绑定精确原文/改后摘录与 SHA-256、证据锚点、读者误解、干预机制、科学不变量、被否决替代方案与可证伪读者预测，硬拦截泛化空话。 |
| **跨节移动死锁与多文件盲区** — 移动 Related Work 吞掉后续章节、`\input{}` 子文件逃逸检查 | **一等 `MOVE_SECTION_SUBTREE` + 全工程多文件展开（`compiler.py`, `materialize.py`, `baseline_audit.py`）**：完整支持 6 种目标位置移动整棵章节子树，递归展开所有 `\input`/`\include` 核查图片与文献并拦截 1mm 空 TikZ，同时支持作者加密签核的 Tier 4–5 级重构精确绑定节点哈希（`EVIDENCE_CORRECTED`）。 |
| **语料库污染与文档数据漂移** — 214 条 `"the the proposed method"` 损坏算子与文档手抄误差 | **可复现零漂移语料修复管线（`scripts/repair_v10_corpus_and_standard.py`）**：从 134 篇原始 Pass A/B 一手档案重建 **612 条去名化算子**（`0` 污染、`0` 空标签、`0` 空守卫），并全自动生成数据零漂移的 `V9_THREE_LAYER_STANDARD*.md` 与 `V10_FIRST_PRINCIPLES_STANDARD*.md`。 |

---

## 179 篇实证语料库（全自动数据同步 · 零手抄漂移）

以下全部统计直接生成自 `paperstudio/corpus/data/semantic_symbol_laws_v9.json`（**134 篇 SHA-256 核验经典 PDF** vs. **45 篇普通 arXiv 对照，0 缺失**），严格定位为**探索性诊断先验**，绝不作为标量打分目标：

1. **Layer 1 · 深层语义基因（全部 6 项均在 BH $q < 10^{-4}$ 显著分离）：**
   - 核心原语辐射力 **`4.679`** vs. `2.956`（$\delta=+0.824$）、认知预测误差 **`4.381`** vs. `2.089`（$\delta=+0.875$）、直觉先于形式化 **`4.507`** vs. `3.022`（$\delta=+0.791$）、图文互补 **`4.388`** vs. `2.622`（$\delta=+0.743$）、语义递进 **`4.291`** vs. `2.822`（$\delta=+0.722$）、认识论诚实 **`4.284`** vs. `3.467`（$\delta=+0.477$）。
   - **反模板铁证**：134 篇经典跨越 **98 种不同引言推进链**（最高频链仅出现 9/134 次）和 **60 种 `开篇钩子 × 原语拓扑 × 图 1 角色` 组合**；**26/134** 篇无早期配图；**3.0%**（4/134）采用诚实受控增量开篇；**0.0%** 使用装饰性流水线框图（对照组 `20.0%`）；`PRIMITIVE_SWAP` 后 **78.4%**（98/125）立即转向 `INTUITION_BRIDGE`（43）或 `FIRST_PAYOFF`（55）。
2. **Layer 2 · 探索性分布语义流诊断（排序权重为 0）：**
   - `Q1 → Q4` 词汇原语持续度 **`32.39%`** vs. `27.72%`（$\delta=+0.458$）；语义递进比整体 **`1.4395`**（`llm_rl_empirical` 中位数 **`1.3945`**）vs. `1.369`（$\delta=+0.269$）。
3. **Layer 3 · 42 维符号与五赛道分层规律：**
   - **13 项**特征在 Kruskal–Wallis BH $q < 0.01$ 区分五赛道（**18 项**在 $q < 0.05$）。
   - **首页问号 `?` 数量不代表好奇心**：经典与对照组首页问号中位数均为 **`0.0`**（$\delta=0.013, q=0.9259$）。好奇心必须通过**读者在正文前缀处自发提出的问题质量**衡量。

---

## 真实端到端校准双模型气隙盲审验收（原稿 vs. v9.1 vs. v10.0）

我们在真实未见 45 页 ICML 理论投稿（*The Sample Cost of Synchronization in Top-Quantile Arm Identification*）上完整跑通了 **Paper Studio v10.0** 端到端全链路（`open` → `freeze_baseline` → `register_scientific_reference` → 真实 `validate_project` + 加密签核 → 6 事务 `RationaleLedger` → Tectonic 实编双边 PDF 与两张独立矢量 TikZ 图 → `ClaimGraph` 守恒 → 16 诱饵校准 → 气隙双模型盲审 → 密码学 `ReleaseCertificate` → `export --export-kind verified --compile`）：

- **比特级密码学一致性**：单一 `candidate_hash`（`5d08571d77095e84...`）在实体化、操作级理由台账（`100%` 改动节点覆盖）、`ClaimGraph` 守恒、两张独立编译矢量 TikZ 图、Gate 3 逐项评分（`6/6` 核验通过、`0` 事实失败、均分 `9.4/10`）、`assess --compile-pdf`（`verified_eligible=True, 0 BLOCK`）、`v9-audit`（`deliverable_clean=True, 0 BLOCK`, 净字数仅 **`+4.93%`**, 评价副词 `0.0`）以及 `export --export-kind verified --compile`（`VERIFIED RELEASE`）全链路比特级完全一致。
- **16 诱饵评测校准门禁（盲审 Codex Astra 6.3 Ultra）**：负诱饵误选率 **`0.0%`（`0/9`）**、科学退化否决召回率 **`100.0%`（`4/4`）**、A/A 对照偏置 **`0.0%`（`0/2`）**、正向清晰度修复对照 **`100.0%`（`1/1`）** → **`calibration_passed = True`**。
- **两轮气隙双模型正反序盲审（零泄露 · 0% 位置偏置）**：首轮 4 路盲审实现 **4/4 全票 `v10.0 > v9.1 > ORIG`**，同时 Codex 精准指出 6 处新增直觉桥梁的数学措辞细节（并对遗漏 `ORIG L335` 与因果过推的 `v9.1` 给出事实否决）；全部精修后，Round 2 再次实现 **2/2 全票胜出（两轮累计 6/6 全胜）且 `v10.0` 零事实否决**：

| 气隙双模型盲审指标（Round 2 · 正反序对调 · 零泄露） | 原稿 (`ORIG`) | 上代 `v9.1 360°` | **Paper Studio `v10.0`** | 较原稿净提升 | 较 `v9.1` 提升 |
|---|---:|---:|---:|---:|---:|
| **盲审综合排名第 1（Codex R2 + Antigravity R2）** | 0 / 2 | 0 / 2 | **2 / 2（两轮 6/6 全胜）** | **100% 一致** | **100% 一致** |
| **整稿事实否决（Factual Veto）** | 0 / 2 | 1 / 2 *(Codex 否决)* | **0 / 2（零否决）** | 洁净 | **修复 v9.1 否决** |
| **公式必然性 Formula Inevitability（0–10）** | `6.65` *(7.5 / 5.8)* | `8.20` *(8.6 / 7.8)* | **`9.45`** *(Codex `9.4`, AGY `9.5`)* | **`+2.80`** | **`+1.25`** |
| **5 项闭卷主文推导与边界任务通过率** | `7 / 10` (`70%`) | `9 / 10` (`90%`) | **`10 / 10` (`100% PASS`)** | **`+30 pp`** | **`+10 pp`** |
| **5 项闭卷理解任务均分（0–10）** | `7.06` *(8.00 / 6.12)* | `8.42` *(8.54 / 8.30)* | **`9.79`** *(Codex `9.76`, AGY `9.82`)* | **`+2.73`** | **`+1.37`** |
| **ICML 综合评分（1–10）** | `6.70` *(7.0 / 6.4)* | `7.20` *(6.5 / 7.9)* | **`8.60`** *(Codex `8.0`, AGY `9.2`)* | **`+1.90`** | **`+1.40`** |
| **v10 四门禁综合认知指数（0–4）** | `2.8345` | — | **`3.8252`** *(准予晋升)* | **`+0.9907`** | — |

> **诚实边界披露**：上述全部自动化盲审均严格标注为 **`model_simulation`**（基于独立主文 `.tex`，绝不冒充人类同行评审或 24–72 小时真人延迟记忆实验；真人延迟记忆实验需通过 `paperstudio blind probe` 完成登记与时间戳核验）。

---

## 30 秒零门槛快速体验（无需 API Key）

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 基础安装（含 CLI、双语 Web 工作台、v10.0 引擎与无损回写器）
pip install .

# 可选扩展：启用 1:1 PDF 渲染与 PyMuPDF 布局指标（AGPL-3.0 可选依赖）
pip install ".[pdf]"

# 自检环境、LaTeX 编译器（tectonic/pdflatex）、v10.0 资产包与前端静态资源
paperstudio doctor

# 按赛道输出 v10.0 第一性原理宪法与 179 篇同步诊断先验
paperstudio standard --v10 --type theory

# 打开稿件、执行整稿审计、生成 16 类校准诱饵、查看可发布评估并启动双语 Web 工作台
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio v9-audit ./mini.paperproject --track architecture_mechanism
paperstudio v10-decoys ./mini.paperproject --out ./decoys
paperstudio assess ./mini.paperproject --json
paperstudio studio ./mini.paperproject
```

---

## 工程架构与全量验证

- **`paperstudio/v10/`（v10.0 核心引擎）**：`eligibility.py`（12 条科学合法路线与 7 项默认关闭类比门禁）、`eval_engine.py`（密封科学参考、16 类对抗诱饵、Gate 2 校准器、9 维纯大模型评测包与单事务反事实归因）、`orchestrator.py`（版本绑定全流程编排器与密码学证书交接）。
- **`paperstudio/editorial/rationale_ledger.py`（v10.0 新增）**：不可变哈希绑定操作级修改理由台账与覆盖率核验器。
- **后端核心与 CLI**：来源感知科学守卫、一等 `MOVE_SECTION_SUBTREE`、`SOURCE_DATE_EPOCH` 比特级可复现 LaTeX 编译、多文件 `\input` 审计、零污染 612 条经典算子库、SQLite WAL 决策理由日志以及 FastAPI `/api/v10/{standard,assessment,certify,ledger}` 接口。
- **双语 Web 工作台 v10（`frontend/`）**：新增 **`V10RationaleLedgerPanel`**（密码学认证徽章、16 诱饵校准指标与可展开原子改动理由台账）、将 v9 词频面板诚实标注为“探索性诊断”、1:1 同步双边 PDF 画布、零外链本地打包 KaTeX/字体、EN/中文一键切换。
- **全量验证**：**`1,334`** 项后端 pytest（含 **180+ 项 v10.0 信任/反刷分/语料/服务端/CLI/编排与端到端快速入门测试**）+ **`22`** 项前端 Vitest（共 **`1,356` 项全通过，0 失败**），`ruff check paperstudio tests scripts` **0 告警**，干净 Wheel 打包安装验证通过，EN/中文双语真机浏览器验收 0 报错。

## 开源许可

MIT License — 详见 [LICENSE](./LICENSE)。179 篇实证语料库仅保存公开元数据、链接与 SHA-256，仓库不分发任何第三方版权 PDF。可选的 PyMuPDF 渲染依赖（`pip install ".[pdf]"`) 采用独立的 AGPL-3.0 协议。
