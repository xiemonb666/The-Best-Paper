<div align="center">

# The Best Paper（`Paper Studio` v17.0）

### *把科学扎实但表达生硬、公式密集的稿件，打磨为读者合上 PDF 后能比刚才多做一个具体科学判断的佳作。*

<p>
  <a href="./README.md"><img src="https://img.shields.io/badge/Docs-English-18181b?style=flat-square" alt="English"></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-MIT-047857?style=flat-square" alt="MIT License"></a>
  <img src="https://img.shields.io/badge/Version-v17.0.1-0f172a?style=flat-square" alt="Version v17.0.1">
  <img src="https://img.shields.io/badge/Python-3.11%2B-2563eb?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Corpus-3%20edition--bound%20records-7c3aed?style=flat-square" alt="3 edition-bound four-test records">
  <img src="https://img.shields.io/badge/Export-Anonymous%20or%20private-047857?style=flat-square" alt="Anonymous or private export">
</p>

[English](./README.md) · **简体中文** · [双平台协作指南 (EN)](./docs/DUAL_HARNESS_GUIDE.md) · [顶级论文写作标准手册（中文）](./BEST_PAPER_WRITING_STANDARD.zh-CN.md) · [架构设计](./docs/ARCHITECTURE.md) · [Agent Skill (`SKILL.md`)](./skill/paper-studio/SKILL.md)

</div>

---

> **更深的普通残差网络明明严格包含浅层网络的解空间，为什么实际训练误差反而更高？**
> **GAN 的零和博弈为什么能把隐式分布匹配精准落到 Jensen–Shannon 散度均衡点，而 Proposition 2 在真实有限容量训练里又会在哪一步失效？**
>
> 真正优秀的科研论文从不靠华丽辞藻制造伪悬念、删掉限定条件换取表面流畅，或迎合内部打分器刷分。它在目标会刊的真实页数限制内，用可复核的数学推导、独立承担论证的代码绘矢量图以及无损的源码—PDF 证据链，让读者建立可以带走并改变后续研究判断的心智模型。

**The Best Paper**（*Paper Studio v17.0*）是由 **Antigravity** 与 **Codex（通过 Counterpoint Pure-MCP 最高可用推理档位协作）** 共同打造的面向整个 AI 研究领域（顶会、顶刊与未选刊稿件）的本地优先、无损精读、科学保真写作与验证工作台。

---

## v17.0 新功能

1. 默认离线研究会检查前提、实验条件、分母、速率和耗时换算。在线研究需要本次明确授权。领域同行、通用机器学习读者、反方审阅者和原稿辩护者分别调用模型。读者按行文顺序接收证据，未核验的观点只能进入候选区。
2. 编辑前可比较原稿、删减和结构改写。恢复被拒提案会创建一个待审子项。阶段 6 发现无依据的漂移或建议撤回时，自动采纳会停止。完整性报告列出未读证据及截断请求，图片像素和有损提取需要另行复核。
3. 命令行、Web 和 MCP 复用同一条七站证据链。请单独保存链头摘要，以便核实整个项目是否被替换。匿名包排除原稿副本、逆向补丁、差异和私有报告。需要恢复能力时，请在本地选择 `private_audit`。

## 既有一体化底座（v15.0 → v16.0）

1. **分区域精确计量与密码学版本绑定（`paperstudio/ingest/tex_metrics.py`、`paperstudio/manuscript/binding.py`）**：
   - 跨多文件 TeX 工程严格拆分 **`main_body`（主文）**、**`references`（文献）** 与 **`appendix`（附录）**，分别统计 `display_environments`、`equation_lines`、`numbered_equations`、`inline_math`、`prose_words` 与 `sections`，并支持逐项回钻至源文件行号与真实页码（`GET /api/projects/{id}/metrics?mode=preview|accepted`）。
   - 每次分析、审计、手册与导出均强制绑定 `manuscript_sha256`、`corpus_version`、`denominator_definition`、`template_version` 与 `algorithm_version`，彻底根除 CLI、Web、手册与 wheel 之间的口径分裂。
   - 遇到未解析宏、缺失 `\input` 或纯 PDF 场景时明确标注 `REVIEW_REQUIRED` / `UNCONFIRMED`，绝不静默报 `0`。
2. **一手原页四道理解题经典精读库（`paperstudio/corpus/primary_deep_reads.py`）**：
   - 随包八份档案中，三份具备有效版本哈希、页数与四题记录，其中两份还与当前目录匹配。其余五份不授予版本核验状态。
   - 显式区分每篇文献的精读状态 `DeepReadStatus`（`PRIMARY_PAGE_VERIFIED_4TESTS`、`PRIMARY_EXCERPT_VERIFIED`、`SHA_IDENTITY_ONLY`、`COLLECTED_STATS_ONLY`、`LEGACY_UNREVIEWED`），杜绝把描述统计冒充完成精读。
3. **五遍整篇重构工作流与加固科学停工门禁（`paperstudio/research/five_pass.py`、`science_track.py`、`expression_track.py`）**：
   - 规范执行五遍整篇重构：**第一遍只读科学**（还原可反驳主张、最强对照与反例，加固后的 `STOP_EVIDENCE_GAP` 不再被导言区 `\newtheorem` 或注释行误导）→ **第二遍多路线认真竞争**（至少 3 条路线，含克制编辑与允许 `ORIGINAL_WINS` 原稿胜出）→ **第三遍最强反对意见驱动下一段** → **第四遍逐处兑现与保留原文好句** → **第五遍按官方模板实编成品通读**。
   - 证据变更传播默认支持 `dry_run` 预演，并提供显式 `apply` / `clear` 与按受影响范围精准失效签核。
4. **图表即独立论证的代码绘图验证（`paperstudio/visuals/engine.py`）**：
   - 强制要求 `FigureArgumentContract`（看图前判断 → 看图后新增决策 → 与短表/正文一句的公平比较），**硬拦截一切扩散模型与 AI 生图用于科研配图**，并执行三类色觉缺陷（红/绿/蓝弱）+ 灰度检查与真实几何体检（`audit_figure_geometry_v15`：文本重叠、越界裁切、过小字号与重复图例）。
5. **反刷分三臂盲测框架与离线真人盲读包（`paperstudio/evaluation/v15_harness.py`、`human_kit.py`）**：
   - 冻结相同科学事实后盲比 **Arm A（仅修科学错误的强原稿）**、**Arm B（不用本系统的熟练编辑对照）** 与 **Arm C（Paper Studio v15）**，八个维度逐项独立交卷——**严禁拼总分、严禁把做题正确率换算为主观 9.5 分、严禁伪造 48 小时延迟回忆**。
   - 以三类平衡迁移判断（正例、近似反例、缺信息例）与单列“自信但错误”归因为核心行为指标；明确隔离 `INTERNAL_SIMULATION_ONLY`（模型模拟）与 `HUMAN_UNVERIFIED`（离线区组平衡真人包 `build_balanced_block_schedule`）。
6. **匿名导出检查、四态治理、按依赖成组采纳与整树一键回退（`paperstudio/release/anonymity.py`、`storage/snapshot.py`、`frontend/`）**：
   - 默认导出模式为 **`anonymous`**，递归清扫嵌套 ZIP、PDF 元数据、JSON 与日志中的本机路径、用户名与私有目录（`private_audit` 仅限本地内部复核显式选用）。
   - **Web Studio v17** 提供分区域指标与回钻面板、四态提案治理（`preview_status` / `author_decision` / `verification_status` / `author_signoff`）、保留原文理由展示、按依赖成组原子采纳（`/accept-group`）、匿名/私有导出切换及**单次一键回退整棵受管源码树**（`/rollback`：含 `.tex`、二进制图、绘图脚本、`.bib` 与版面）。

---

## 快速上手（本地审计与工作台零 API Key 启动）

```bash
# 基础安装（含 CLI、双语 Web Studio v17、DocGraph、五遍重构与评估框架）
pip install .

# 可选扩展：启用 1:1 PDF 渲染、空间数学墨迹审计与配图几何体检（AGPL-3.0 可选依赖）
pip install ".[pdf]"

# 检查环境、LaTeX 编译器、实时语料版本绑定与可选 PDF 后端
paperstudio doctor --json

# 打开本地 LaTeX 或 PDF 稿件，运行双轨研究分析并启动 Web Studio v17
paperstudio open examples/mini_residual_study/main.tex --project ./mini.paperproject
paperstudio research ./mini.paperproject --mode offline --json
paperstudio trace ./mini.paperproject --json
paperstudio v11-audit ./mini.paperproject --venue ICML --year 2027 --phase initial --track theory --json
paperstudio studio ./mini.paperproject

# 默认导出零泄露匿名审阅包，或一键回退整棵受管源码树
paperstudio export ./mini.paperproject ./out_dir --export-mode anonymous --compile
paperstudio rollback ./mini.paperproject
```

如已在本机启动禁用云端的 Ollama 服务，并在客户端设置了 `OLLAMA_NO_CLOUD=1`，可将下面的模型名替换为本机模型。每个阅读检查点会单独调用模型。

~~~bash
paperstudio research ./mini.paperproject --mode live --provider ollama --model YOUR_MODEL --consent --json
paperstudio research-get ./mini.paperproject --json
paperstudio mcp
~~~

MCP 以标准输入输出收发逐行 JSON-RPC 消息。超出预算、响应截断或覆盖不足时，请先检查状态和证据链。

---

## 工程模块总览

- **`paperstudio/docgraph/` 与 `paperstudio/forensics/`**：可执行组合布尔/目标语义引擎、空间二维数学与上划线/CMSY/CMEX 墨迹恢复、分层 TeX↔PDF 静态对齐与五态诚实计量。
- **`paperstudio/ingest/` 与 `paperstudio/manuscript/`**：分区域 TeX 指标统计（`tex_metrics.py`）、内容树密码学绑定（`binding.py`）、不可变 `PageInventory`、Mode A 多文件包含图与 Mode B 附录无损拼接。
- **`paperstudio/corpus/`**：227 篇 PDF 几何+目录重审统计（`descriptive_style_stats.json`）、四张严格分离的知识表（官方规则 / 描述统计 / 机制假设 / 保持 `HUMAN_UNVERIFIED` 的真人表）及 八份分开核验版本的档案（`primary_deep_reads_v15.json`）。
- **`paperstudio/research/` 与 `paperstudio/visuals/`**：科学轨 + 表达轨 + 五遍整篇重构台账（`five_pass.py`）+ 禁 AI 生图的代码绘配图论证与几何/色觉验证引擎（`visuals/engine.py`）。
- **`paperstudio/evaluation/` 与 `paperstudio/release/`**：三臂八维盲测框架（`v15_harness.py`）、离线真人区组平衡盲读包（`human_kit.py`）、递归匿名导出清扫器（`release/anonymity.py`）、公开泄露守卫（`release/public_leaks.py`）与 `G0–G12` 发布门禁。
- **`frontend/`**：中英双语 React + TypeScript Web Studio v17，本地打包 KaTeX 与字体（零外链 CDN），内置双边 PDF 对照、分区域指标回钻、按依赖成组采纳、匿名导出开关与一键全树回退。

---

## 认识论与隐私承诺

- **反刷分底线**：语料分位数仅作描述先验而非优化目标；系统底层禁用单一总分放行及正确率换算主观分。
- **诚实区分模拟与真人**：全部大模型盲审一律标注 `INTERNAL_SIMULATION_ONLY`；在获得真实作者回收的人类盲读数据前，真人证据表永久保持 `HUMAN_UNVERIFIED`。
- **随包提供的基准语料**取自开放获取论文，包含书目信息、来源链接、SHA-256 摘要、测量结果、编辑批注及少量原文摘录。安装包不包含这些论文的 PDF。原论文及摘录的权利和许可条件以各自来源为准。

## 开源许可

MIT License — 详见 [LICENSE](./LICENSE)。可选的 PyMuPDF 渲染依赖（`pip install ".[pdf]"`）采用独立的 AGPL-3.0 协议。
