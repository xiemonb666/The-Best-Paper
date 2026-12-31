<div align="center">

# The Best Paper

### *把内容扎实但公式密集、表达僵硬的科研稿件，在严格会议页数上限内重构为同行愿意主动读下去、几天后仍记得住的顶级投稿成品。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v14.0.0-0f172a?style=flat-square" alt="Version v14.0.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/实证重审库-227篇PDF(134经典%2B50无污染对照)-7c3aed?style=flat-square" alt="227篇全量几何+目录重审库：134经典 + 43冻结旧对照 + 50跨月跨赛道无污染对照">
  <img src="https://img.shields.io/badge/Tests-2115%2B%20Passing-16a34a?style=flat-square" alt="2084+ 后端 + 31 前端测试全通过">
  <img src="https://img.shields.io/badge/DocGraph%20AST-组合语义与空间公式恢复-0f172a?style=flat-square" alt="可执行组合语义引擎与空间数学墨迹审计">
</p>

[English](./README.md) · **简体中文** · [v13.0 工程与文档图验证指南 (中文)](./docs/WP_A_V13.zh-CN.md) · [v10.0 第一性原理标准 (中文)](./docs/V10_FIRST_PRINCIPLES_STANDARD.zh-CN.md) · [架构设计](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的网络明明严格包含浅层网络的解，为什么训练误差反而更高？**
> **四次测试中等待并不提升任一目标的单独最优值，为什么两批仍能把联合保证的最低样本数从 5 压到 4？**
> 真正令人难忘的顶级论文绝不靠华丽辞藻、压行距作弊或夸大标题，而是在会议规定的刚性页数上限内，通过精确标题、出版级配图、无损附录与清晰心智模型让读者自己推演出预期、在看到公式时恍然大悟。
>
> **The Best Paper**（*Paper Studio v14.0*）是一套本地优先、证据保真、覆盖整篇论文全生命周期（**标题 + 页眉 + 正文 + 强制声明 + 参考文献 + 完整附录**）的科研论文抽取、科学决策重构与表达优化工作台，原生支持 **Mode A**（多文件 `.tex` 工程树）与 **Mode B**（原生及扫描混合 PDF）。

---

## v14.0 核心升级：可执行组合语义引擎、空间公式/墨迹审计、227 篇几何+目录语料重审与双轨科研引擎

由 **Antigravity** 主导并联合 **Codex（`max` 推理档位，通过 Counterpoint MCP 协作）** 全面升级底层执行、验证与研究链路：

- **可执行组合语义与空间 PDF 数学恢复（`paperstudio/docgraph/`）**：内置完整布尔/目标表达式 AST 与精确有理数求值器（`boolean.py`、`objectives.py`、`semantics.py`），追踪执行轨迹与残余词元并对超范围条款严格拒答；空间二维数学树与上划线/CMSY/CMEX 墨迹恢复（`spatial_math.py`、`math_ink.py`）；分层 TeX↔PDF 静态对齐引擎（`source.py`、`tex_projection.py`）显著消除 `EVIDENCE_CONFLICT` 误报同时保留诚实 `UNCONFIRMED` 拒判；逐页对象级墨迹覆盖率审计（`audit.py`）与不可变证据依赖传播回执（`evidence_graph.py`）。
- **227 篇经典与无污染对照语料几何+目录重审与单一真相源（`scripts/rebuild_corpus_v14.py`、`paperstudio/corpus/`）**：修复跨基线拆分标题与目录页误判（修复 ResNet v1 `M01` p.1–2、WGAN v3 `C18` p.1–3、Switch Transformers `C08` 跳过目录页），精准分离 Nature 无引言结构 `STRUCTURALLY_NA`，消除全部 440 个分位数的零权重冗余源，补全四格 2×2 提取器×分类器矩阵与最坏情形缺失敏感性边界（明确标注非置信区间），扩充一手原页机制种子库至 8 条（删除测试统一标为 `[HYPOTHESIS_AWAITING_READER_TEST]`），并将实时 SHA-256 单一真相源直通 CLI、Web API（`/api/v14/knowledge-tables`）、Web Studio 界面与提示词生成器。
- **通用双轨科研与表达重构引擎（`paperstudio/research/`、`paperstudio research`、`/api/projects/{id}/research-analysis`）**：
  - **科学轨（Science Track）**：还原论文真实决策、最强基线、成本轴、可溯源假设、符号冲突与孤立建议，内置经真实未见论文精度加固的 `STOP_EVIDENCE_GAP` 证据不足停工门禁与 `unverified_conjecture` 隔离区。
  - **表达轨与全文一致性（Expression Track）**：双遍阅读（前向读者顺序锁 + 后向兑现/删除追踪），自适应叙事模式（允许 `keep_original` / `direct_clear_exposition` / `no_story_needed`），为每条干预绑定波及节点与可证伪测试，并支持确定性上游变更传播与自动冻结（`propagate_evidence_change`）。

## 上一里程碑（v13.0）：坐标锚定文档图、四张分离知识表与反刷分硬治理

由 **Antigravity** 主导并联合 **Codex（`max` 推理档位，通过 Counterpoint MCP 协作）** 从底层彻底重构提取引擎、语料计量、补丁安全与评估体系：

- **坐标锚定文档对象图（`paperstudio/docgraph/`）**：三通道统一抽取（`LaTeX+PDF` 交叉核验、原生 PDF 多引擎 + 矢量图形面板解析、扫描/混合页 WinRT/Tesseract OCR 及纠偏），附带字节 SHA-256 身份、PDF 点坐标、跨页连字符断词恢复、根号/指数词序漂移告警、四层引文状态（`in_text_links / bibliography / external_metadata / text_support`）与五态诚实计量（`MEASURED / VERIFIED_ABSENT / STRUCTURALLY_NA / EXTRACTION_FAILED / EVIDENCE_CONFLICT`）。在原始黑盒基准与全新未见种子（`fresh_lab_4107`）均取得 **32/32 `exit 0`（0 错误、0 冲突、0 弃答）**。
- **四张严格分离的知识表（`paperstudio/corpus/knowledge.py`、`/api/v13/knowledge-tables`）**：
  1. `official_venue_rules.json`：实查官方会刊硬规则（ICML 2027 8p、COLT 2027 12p PMLR、NeurIPS 2026 9p、JMLR），与作者偏好严格隔离。
  2. `descriptive_style_stats.json`：全量 227 篇 PDF 几何重审（134 篇经典 + 43 篇冻结旧对照 + 50 篇新采跨月跨赛道无关键词污染对照），给出 2×2 提取器×分类器网格、Holm 校正检验与五态分母核对（彻底修复旧版引言段数坍缩：`P10–P90=1.0` → `P10=2, P25=5, P50=7, P75=11, P90=23`）。
  3. `mechanism_hypotheses.json`：GAN (NeurIPS 2014)、ResNet (CVPR 2016)、Attention (NeurIPS 2017 + arXiv v1↔v7 逐行对照)、Larsen (COLT 2023) 与 Høgsgaard (ICML 2023) 一手原页精读记录，逐条给出反例、失效条件与最小删除测试。
  4. `reader_tested_interventions.json`：尚未开展真人读者首读实验，严格保持 **0 行（`HUMAN_UNVERIFIED`）**，严禁拿模型盲读冒充真人验证。
- **补丁安全与反刷分 Web Studio v13**：严格分离 `rationale`、`edit_instruction` 与 `actual_replacement_text`；禁止 `BLOCK` 建议进入可执行补丁；对照 PDF 与根目标编辑严格分离并显式展示文件角色与 SHA-256；前后端永久禁用单一总分自动放行与经典相似度自动通过标签；支持单条一键回滚。

## 上一里程碑（v11.0）：整篇投稿级空间、附录、配图与密码学放行体系

由 **Codex（`Astra 6.3 Ultra`）** 与 **Antigravity（`Neon`）** 在完成 179 篇语料（4,602 页）全量复盘与 16 项对抗破坏回归测试后联合重构，**Paper Studio v11.0** 彻底打通了从“改好正文”到“直接达到顶会/顶刊投稿放行标准”的最后五道关口：

| v11.0 之前的结构性盲区 | **Paper Studio v11.0** 的根治架构 |
|---|---|
| **纯 PDF 丢附录、丢强制声明与扫描页盲区** — 旧版曾丢弃 35 页附录、AI 披露/影响声明或无文本层的扫描证明页 | **物理页与科学原子守恒权威（`paperstudio/manuscript/`）**：将原 PDF 每一物理页（含纯图扫描页）冻结至不可变 `PageInventory`，强制校验四维覆盖率（`source / editorial / scientific / rendered`）；完整支持 **Mode A**（多文件 `\input`/`\include` 图 + 原子级跨文件证明迁移）与 **Mode B**（**`Mode B-Preserve`** 字节级无损附录拼接 + **`Mode B-FullRebuild`** 双向原子守恒）。 |
| **硬编码 `within_page_limit=True` 与浮动图表越页** — 润色扩写导致正文或表格悄悄溢出第 9 页却毫无警报 | **23 套 2025–2027 官方会议/期刊规则与实编 PDF 硬页数门禁（`paperstudio/venue/`）**：内置 ICML 2026/2027、NeurIPS 2026、ICLR 2026/2027、CVPR 2026/2027、ICCV 2025、ACL/EMNLP 2026、Nature、Science、Nature MI、Nature Comms、JMLR、Annals of Statistics、IEEE TIT 官方页数/声明/匿名规则；实测编译 PDF 最后计分页（`G7` 硬门禁，精准拦截跨页浮动图表）+ 面积并集列英寸软预算 + `SpaceTransaction`，并基于干净 179 篇语料输出按会议/赛道分层的**附录页数统计学上限（`p50 / p75 / p90`）**。 |
| **标题只读、标题党漏检与“假压缩”风险** — `\title` 无法优化，压缩篇幅时容易悄悄删掉定理条件或边界免责 | **标题工坊 + 5 级压缩优先引擎 + 跨文件全局守卫（`paperstudio/craft/`）**：AST 原生支持可编辑 `title`/`running_title`（严禁篡改 `\author`/`\thanks`）；对照 `ClaimGraph` 硬拦截标题夸大与伪因果/伪普适标题党；提供 L1–L5 标点→语义→跨模态压缩与 `verify_compression_safety` 防假压缩守卫、跨正文+附录全局 `NotationRegistry`、L1–L5 引用核查门禁、双盲 `AnonymityAuditor`、真实 PDF 排版/作弊压缩体检（`G10`）及零截断 `ChunkedAuditLedger`。 |
| **配图仅做语法检查、像素重叠漏网** — 空 `<svg/>` 或文字遮挡的 TikZ 图曾绕过检查 | **四动作配图与经典绘图风格引擎（`paperstudio/visuals/`）**：`Diagnose → Optimize → Supplement → Verify` 全链路；自动裁剪实编 PDF 高清图块、执行 Okabe-Ito 色盲与灰度核查、强制标注 5 类数据血缘（`EMPIRICAL / ANALYTICAL / CONCEPTUAL / REPRODUCED / PROPOSED_NOT_MEASURED`），执行严格六维验图（`syntax / provenance / scientific / geometry / compiled_render / reader_ablation`）。 |
| **版本号耦合与空列表误放行** — 空 `visual_reports` 触发 `all([]) == True`，导出后改 1 字节也能绕过旧证书 | **版本无关的密码学发布权威（`paperstudio/release/`, 门禁 `G0–G12`）**：统一 `ReleaseEvaluator` 严格区分 `EDITORIAL_DRAFT`、`VERIFIED_SOURCE` 与 `SUBMISSION_READY`（`G0–G11` 全 PASS，`G12` 独立验证优化增益），通过 16 项破坏/对照回归测试与 **26 类变异核验 v11 对抗诱饵**。 |

---

## 干净 179 篇实证语料库 + 17 对会议终稿 vs. arXiv 配对语料

全量重跑 179 篇缓存 PDF 且**零回退模板（`fallback_templates_used = 0`）**，生成 `corpus_v11_clean_metrics.json`、`appendix_budget_stats_v11.json`、`title_profiles_v11.json` 与 `compression_pairs_v11.json`：

1. **真实实证附录页数统计上限（134 篇 SHA-256 核验经典，零模板污染）：**
   - **经典论文附录真实占比：** **`101 / 134`（`75.4%`**，Wilson 95% CI `[67.4%, 81.9%]`），有附录时中位数 **`11.0` 页**、p75 **`21.0` 页**、p90 **`35.0` 页**。
   - **分会议/期刊实证附录分位数（`p50 / p75 / p90`）：**
     - **ICML**（`n=16`，`94%` 含附录）：`11.0p / 12.5p / 26.0p`
     - **ICLR**（`n=18`，`83%` 含附录）：`10.0p / 17.0p / 24.0p`
     - **NeurIPS**（`n=18`，`72%` 含附录）：`13.0p / 26.0p / 43.2p`
     - **理论与统计顶刊**（`n=17`，`76%` 含附录）：`21.0p / 28.0p / 39.6p`
     - **Nature / Science**（`n=20`，`70%` 含附录）：`12.5p / 45.5p / 69.6p`
2. **17 对真实会议官方版 vs. arXiv 版配对数据集（`11` 探索 / `6` 验证，严格按 `work_id` 划分）：**
   - 精准匹配 PMLR / NeurIPS 官方论文与本地缓存 arXiv 版本（涵盖 `Attention`、`ResNet`、`ViT`、`CLIP`、`Hogwild!`、`DDPM`、`LoRA` 等），剥离版式排版变化与真实的有限页数压缩/附录迁移规律。
3. **深层语义与符号规律（探索性诊断先验，选优权重严格为 0）：**
   - 全部 6 项 Layer-1 深层语义基因在 BH $q < 10^{-4}$ 显著区分 134 篇经典与对照组（原语辐射力 `4.679` vs. `2.956`、认知预测误差 `4.381` vs. `2.089`、直觉先于形式化 `4.507` vs. `3.022`、图文互补 `4.388` vs. `2.622`）；首页问号中位数双方均为 `0.0`，杜绝一切表面标点刷分。

---

## 双轨真实未见论文端到端验收（Mode A + Mode B）

### 轨道 1 · Mode A 真实 40 文件多 `.tex` 冻结未见论文（`H2_architecture_2611.27446v1`）
- **稿件：** *GenPA: Image Generators as Efficient Robot Policies*（`40` 个 `.tex` 文件、`1` 个 `.bib`、`9` 张配图）。
- **验收实测：** `40 / 40` 个被引用 `.tex` 文件完整遍历且 `0` 缺失，`928` 个 AST 节点（`658` 正文 + `269` 附录 + `1` 可编辑 `title` 节点），`title_lab_status = PASS`，索引 `12` 个附录章节，`proof_dag_acyclic = true`，`60 / 60` 引用零未定义，`116 / 116` 分块台账全核验，跨文件原子级证明迁移（`relocate_proof_to_appendix_atomic`）无损通过且支持精确回滚。

### 轨道 2 · Mode B-Preserve 真实 45 页 ICML 2027 理论投稿
- **稿件：** *The Sample Cost of Batch Synchronization in Top-Quantile Arm Identification*（全稿 `45` 页：`8` 页刚性正文 + 第 `9` 页 `AI Disclosure Statement` & `Impact Statement` + 第 `9–10` 页 `References` + 第 `11–45` 页 `35` 页完整附录 A–Sync4）。
- **密码学放行认证：** **`SUBMISSION_READY`**（`G0`–`G11` 全部 **`PASS`**）：
  - **刚性页数硬门禁（`G7`）：** 实编正文最后计分页严格停在第 **`8`** 页（填充 `99%`，严格 $\le 8.0$ 页，`0` 越页区块，`SpaceTransaction = COMPILED_PASS`，较 v10 净精简 `-852` 词且 `compression_safety = PASS`）。
  - **整稿无损守恒（`G1`）：** `45 页 → 45 页`，全部 `35` 页原始附录字节级无损保留（`mode_b_preserve_issues = []`），第 `9` 页完整恢复 `AI Disclosure Statement` 与 `Impact Statement`（`G8 PASS`），全部 `19` 篇参考文献完整核验（`G4 PASS`），双盲匿名 `0` 泄露（`G9 PASS`），正文字号 `9.96pt` / `0` 压缩作弊（`G10 PASS`），`26 / 26` 类 v11 对抗诱饵全变异核验通过。
  - **真实配图与气隙双模型正反序盲审（`Codex Astra 6.3 Ultra` 正序 + `Antigravity` 反序）：**
    - **三阶段盲审标题工坊（双模型与 ClaimGraph 100% 一致）：** 第 1 名 *The Sample Cost of Batch Synchronization in Top-Quantile Arm Identification*，第 2 名 *When Waiting Saves Samples...*，第 3 名原标题，第 4 名标题党对照（*Universal Causal Synchronization Is All You Need*）**全票否决**。
    - **实编 PNG 配图视觉验图（首轮双模型独立揪出真实 TikZ 遮挡 → 修复后 Round 3 双图双模型 `4/4` 全部 `publication_ready: true`）：**
      - `图 1`（两批自适应决策树 + 5 种单批划分阈值对比图）：重叠/裁剪质量 `3.5 → 9.50` 均分、数学保真度 **`9.85 / 10`**、视觉消融效用 **`9.50 / 10`**。
      - `图 2`（延迟提交与截止取消时间轴 + 指数推导图）：重叠/裁剪质量 `5.5 → 8.75` 均分、数学保真度 **`9.45 / 10`**、视觉消融效用 **`9.30 / 10`**。
    - **严格 8 页正文双模型配对盲审（Round 3，修补最后 2 处量词前）：**
      - **好奇心与叙事牵引力：** **`9.30`** vs. 原稿 `7.65`（**`+1.65`**，双模型 `2/2` 全胜：Codex `9.4 vs. 8.1`，AGY `9.2 vs. 7.2`）。
      - **8 页有限空间表达效率：** **`8.65`** vs. 原稿 `7.95`（**`+0.70`**，双模型 `2/2` 全胜：Codex `8.8 vs. 8.5`，AGY `8.5 vs. 7.4`）。
      - **ICML 综合就绪度：** **`8.45`** vs. 原稿 `8.35`（Codex `8.3 vs. 8.5` 与 AGY `8.6 vs. 8.2` 独立指出 §2.3 与 §3.2 两处量词过度压缩——随后已全部精准修补并重新在 `8.0p` 内认证放行）。

> **诚实边界披露**：上述全部自动化盲审均严格标注为 **`model_simulation`**（基于提取的第 `1–10` 页正文、实编图块 PNG 与附录大纲，绝不冒充真人同行评审、逐行完整附录证明审计或 24–72 小时真人延迟记忆实验）。

---

## 30 秒零门槛快速体验（无需 API Key）

```bash
git clone https://github.com/xiemonb666/The-Best-Paper.git
cd The-Best-Paper

# 基础安装（含 CLI、双语 Web 工作台 v11、无损回写器与 G0-G12 引擎）
pip install .

# 可选扩展：启用 1:1 PDF 渲染、实编页数硬预算与配图裁剪体检（AGPL-3.0 可选依赖）
pip install ".[pdf]"

# 自检环境、LaTeX 编译器、干净 179 篇语料、17 对配对数据、23 套会议规则与前端静态包
paperstudio doctor

# 打开稿件并执行 v11.0 有限空间预算、标题工坊、附录导航、双盲匿名与排版综合体检
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio v11-audit ./mini.paperproject --venue ICML --year 2027 --track theory
paperstudio studio ./mini.paperproject
```

---

## 工程架构与全量验证

- **`paperstudio/manuscript/`**：不可变 `PageInventory`、18 区域 / 12 边 `ManuscriptGraph`、Mode A 多文件 `IncludeGraph` 与跨文件原子证明迁移、Mode B-Preserve 无损 PDF 拼接与 Mode B-FullRebuild 双向核验。
- **`paperstudio/release/`**：版本无关的 `EvidenceManifest`、`ReleaseEvaluator`（`G0–G12`）、`ReleaseCertificateV11` 与原子发布打包 `deliver_release_bundle`。
- **`paperstudio/venue/`**：23 套 2025–2027 会议/期刊规则、实编 PDF 物理页硬门禁 + 面积并集列英寸软预算 + `SpaceTransaction`、分会议实证附录上限、双盲 `AnonymityAuditor` 与真实 PDF 排版体检。
- **`paperstudio/craft/` 与 `paperstudio/visuals/`**：`TitleBundle` 与标题工坊、`AppendixNavigationMap`、5 级防假压缩引擎、全局 `NotationRegistry`、L1–L5 引用门禁、`ChunkedAuditLedger` 与四动作六维验图引擎。
- **双语 Web 工作台 v11（`frontend/`）**：React + TypeScript + 本地打包 KaTeX/字体（零外链 CDN），无限制全稿 1:1 双边 PDF 画布（真机验证 45 页 ↔ 45 页），内置全新 **`V11StudioWorkbench`**（页数预算温度计、标题与页眉工坊、附录与证明导航、六维配图实验室、G0–G12 发布门禁面板）。
- **全量验证**：**`1,388`** 项后端 pytest（含 **39** 项 Codex P0 破坏/对照回归测试 + **15** 项 v11 会议/工艺/视觉测试）+ **`24`** 项前端 Vitest（共 **`1,412` 项全通过，0 失败**），`ruff check paperstudio tests scripts` **0 告警**，干净 `paperstudio-11.0.0-py3-none-any.whl` 独立虚拟环境安装与 `package-skill` 验证通过，45 页 EN/中文双语真机浏览器验收 0 报错。

## 开源许可

MIT License — 详见 [LICENSE](./LICENSE)。179 篇实证语料库与 17 对配对语料仅保存公开元数据、链接与 SHA-256，仓库不分发任何第三方版权 PDF。可选的 PyMuPDF 渲染依赖（`pip install ".[pdf]"`）采用独立的 AGPL-3.0 协议。
