# Paper Studio (v4) · 科研论文写作、科学主张核查与阅读体验工作台

> **核心追求**：把一篇研究扎实但表达僵硬、公式突兀、阅读吃力的论文，在不牺牲任何科学严谨性、数学条件、量词顺序、分母与负结果的前提下，打磨成一篇同行愿意主动读下去、在关键公式前正好看懂作者回答了自己疑问、几天后午饭时仍能用三句话讲给朋友听并激发新研究问题的优秀论文。

由 **Codex** 与 **Antigravity** 联合研究、交叉质疑、共同开发并经干净环境独立验收。

---

## 一、核心能力一览

1. **无损三层论文引擎（Source / Syntax / Semantic）**
   - **原始字节不可变存储**：按 SHA-256 存入本地对象库，未触及的任何字符、注释、自定义宏、换行符（LF/CRLF）和中文路径**逐字节原样保留**。
   - **真实多文件 LaTeX**：原生解析 `\input` / `\include`（跟踪重复包含的 `occurrence_id`，防止静默污染共享文件）、`abstract`、章节、`theorem`/`lemma`/`proposition`/`corollary`/`definition`/`assumption`/`proof`、公式环境、`figure`/`table`/`algorithm`、`\label`/`\ref`/`\eqref`/`\cref`/`\cite` 与 `.bib`。
   - **Markdown 与 PDF**：支持 Markdown 完整语法跨度；支持单版 PDF 原版页面渲染 + 归一化红框坐标 + 注明损失的可编辑重建稿，以及双版 PDF 定位对照（仅对含源码工程承诺无损回写）。
2. **科学主张账本与三层确定性守卫（Scientific Claim Guard）**
   - 保护**关系型科学陈述**（比较主体 × 基线 × 指标 × 数值 × 单位 × 条件 × 方向 × 分母），不仅检查数字集合，更能直接拦截诸如“保留 66.6/75.2 GFLOPs 与 40.3/4.4 GB 却颠倒对比方向”的隐蔽科学错误。
   - 本地确定性检查涵盖：量词翻转（`for each ... exists` vs `exists ... for every`）、严格不等号变化（`<` vs `<=`）、极性反转 / 删除负结果（`negation_drift`）、相关性升级为因果性、`\label`/`\ref`/`\cite` 完整性、数学括号与定界符平衡、符号先用后定义。
   - **跨段依赖保护、作者科学签核与整稿复核**：防范逐条合理的改写因部分采纳造成逻辑断裂（如 M2/M4 依赖问题），在采纳、拒绝、手改或撤销后立即重新计算整篇合并稿的科学风险；支持 4 类科学变化分级（`EQUIVALENT`、`NARROWED`、`EVIDENCE_CORRECTED`、`UNSUPPORTED_DRIFT`）——允许有据收窄原稿中的过强主张。对于经作者亲自核实确属科学等价或有意收窄的启发式告警，提供绑定当前文本指纹（`pair_sha256`）的**作者显式科学签核**（`paperstudio acknowledge` / 前端一键签核），再次编辑后自动失效；任何语法/引用/锚点/依赖类硬拦截均严禁绕过。
3. **7 阶段阅读体验诊断与改写流水线（无需手工编写答案 JSON）**
   - 直接导入从未见过的原始论文，自动完成：① 本地确定性可读性扫描 → ② 科学主张账本与诚实科学缺口审计 → ③ 读者好奇心轨迹、午饭三句话复述与实验室新问题 → ④ 按阅读难点检索原论文核验的精选范例 → ⑤ 精准定位改写 / 增补 / 删除 / 移动 / 拆分 / 合并 / **原文已佳 (`keep`)** / **科学缺口 (`scientific_gap`)** → ⑥ 确定性守卫与全稿语义复核 → ⑦ 单条带指令重新生成。
4. **本地离线 1:1 双 PDF 对照与出版级可视化工作台（Local Web Studio）**
   - 离线内置 React + TypeScript + 本地 KaTeX 字体（**零外部 CDN 请求**），普通用户安装 Python 包即可直接运行，无需 Node.js。
   - **1:1 左右整篇双 PDF 对照（默认主视图）**：左边呈现整篇原版交付 PDF，右边实时编译呈现整篇改后新版 1:1 PDF（支持本机 Tectonic / pdflatex / latexmk），支持**翻页对照（`←/→`）**与**整篇同步连读**；在两边真实 PDF 句级位置浮现按等级着色的 **红框（核心问题）/ 蓝框（表达优化）/ 绿框（已采纳与佳段）/ 橙框（科学缺口）**，鼠标悬浮立即显示问题所在、完整修改思路、中文守卫词元比对与顶会原论文范例。
   - **全部修改思路总览 & 内核透视抽屉**：右侧抽屉完整透出关联科学主张账本、确定性守卫词元级比对、Stage 6 独立对抗语义复核、Stage 3 读者好奇心轨迹时间线与 6 阶段执行记录；另支持「页边连线批注视图」与去 LaTeX 杂讯的「洁净排版三栏对照」。
   - SQLite WAL 事务持久化 + 跨进程重启完整恢复 + 完整撤销/重做栈 + 一键恢复原稿与字节级 SHA-256 逆向验证。
5. **严格筛选的顶级原论文精选库与 11 项盲读实验台**
   - 索引总计 **105 篇**（含 **45 篇 `curated_v4` 双审原论文精读** + 15 篇 v3 经典精读 + 45 篇 v3 理论获奖案例），覆盖 AI 各方向、统计学、概率论、信息论与 **10 篇 2025–2026 最新 ICLR / NeurIPS / ICML / CVPR / ACL 官方获奖精读**。所有新入库案例均直接读取原 PDF、记录 SHA-256 与物理页码、逐词拆解并附明确失效边界（`when_it_fails`），并经 Codex 与 Antigravity 独立交叉复核升级为 `dual_verified`；另在 `curation_rejections*.json` 诚实保留 **19 篇被淘汰/暂缓的经典与顶会获奖篇目**及逐页淘汰证据。
   - 严格区分四类证据通道（程序计算 / 模型诊断 / 作者裁决 / 真人盲读实测），严禁以模型模拟或无依据“好奇心评分”替代真人 48–72 小时延迟记忆检验。

---

## 二、干净环境安装

要求 **Python 3.11+**（推荐在独立虚拟环境 `.venv` 中安装）：

```bash
# 1. 创建并激活虚拟环境
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# 2. 核心安装（MIT 许可，内置离线前端与 pypdf）
pip install .

# 3. 可选：启用完整 PDF 页面渲染与精确字符坐标框（依赖 PyMuPDF >= 1.22，注意 PyMuPDF 为 AGPL-3.0 许可）
pip install ".[pdf]"

# 4. 检查本机环境、可选依赖与精选案例库状态
paperstudio doctor
```

---

## 三、五分钟真实论文上手

### 方式 A：本地可视化三栏工作台（推荐）

```bash
# 直接打开一篇论文（支持 .tex / .md / .pdf 或已有 .paperproject 目录）
paperstudio studio ./your-paper/main.tex

# 或启动空白工作台后在浏览器中拖拽上传 .tex / 多文件 .zip / .md / .pdf
paperstudio studio
```

浏览器打开 `http://127.0.0.1:8765` 后即可完成导入、模型选择与授权确认、流式分析、红框定位审阅、手改、撤销重做、关闭重开以及无损导出。

### 方式 B：命令行全流程

```bash
# 1. 导入原始论文（原稿按 SHA-256 不可变快照保存）
paperstudio open ./paper/main.tex --project ./my-paper.paperproject

# 2a. 完全离线确定性诊断（0 外发、$0）
paperstudio analyze ./my-paper.paperproject --provider offline --type auto --venue NeurIPS

# 2b. 使用本机 Ollama 模型（本地推理，建议设置 OLLAMA_NO_CLOUD=1）
paperstudio analyze ./my-paper.paperproject --provider ollama --model qwen2.5:14b --consent

# 2c. 使用本机已登录 Codex CLI（外部推理并消耗账户额度，需显式 --consent）
paperstudio analyze ./my-paper.paperproject --provider codex_cli --model gpt-6.3-astra --consent

# 2d. 使用 OpenAI 兼容 / Anthropic / Gemini API（需对应环境变量 Key 与显式 --consent）
paperstudio analyze ./my-paper.paperproject --provider openai_compat --model gpt-4o-mini --consent

# 3. 逐项审阅、可选作者科学签核（仅放行启发式告警，不可绕过结构硬拦截）并无损导出
paperstudio validate ./my-paper.paperproject --mode accepted
paperstudio acknowledge ./my-paper.paperproject <proposal_id> --reason "已核实仅补充范围澄清句，未改变量词与结论极性"
paperstudio export ./my-paper.paperproject ./exported_v1 --compile

# 4. 生成 11 项隔离盲读探针包（inputs/ 发给不同读者，private/ 由主持人保管）
paperstudio blind probe ./my-paper.paperproject ./blind_round1
```

### 方式 C：作为 Agent Skill 集成

项目根目录提供自包含的 [skill/paper-studio/SKILL.md](skill/paper-studio/SKILL.md)，可通过以下命令打包独立安装包：

```bash
paperstudio package-skill ./paper-studio-skill.zip
```

---

## 四、模型后端权限、费用、数据去向与失败处理

Paper Studio **默认完全离线**，绝不静默切换模型商或未经授权发送私稿：

| 后端标识 | 数据去向分级 | 凭证要求 | 费用 / 额度说明 | 失败处理 |
|---|---|---|---|---|
| `offline` | `LOCAL_OFFLINE`（0 外发） | 无需凭证 | `$0` | 本地确定性规则始终可用 |
| `ollama` | `LOCAL_MODEL`（本机回环） | 无需 Key | 本机算力（建议设 `OLLAMA_NO_CLOUD=1` 禁用云端路由） | 提示本机服务未启动或模型未拉取，保留离线诊断 |
| `codex_cli` | `EXTERNAL_CLI`（经 `codex exec` 发往远端） | 复用本机已登录 Codex CLI | 消耗 Codex 账户额度（不可用金额上限约束，支持请求次数上限） | 返回明确错误码，绝不静默切换其他后端 |
| `openai_compat` | `EXTERNAL_API`（发往声明的 `base_url`） | `OPENAI_API_KEY`（仅官方域名自动读取；自定义域名须显式提供 Key） | 按端点费率估算并支持请求数/美元预算拦截 | 严格 JSON Schema 校验，不合法输出拒绝写入可采纳修改 |
| `anthropic` / `gemini` | `EXTERNAL_API`（发往官方端点） | `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` | 按官方费率估算 | 同样走原子预算预留、缓存与失败隔离 |

*注意：项目内 `provider.sqlite3` 仅保存经校验的结构化输出缓存与用量记录，不保存 API Key 或原始提示词；请按未发表论文的同等保密级别妥善保管 `.paperproject` 目录。*

---

## 五、目录结构与文档索引

- `paperstudio/models.py` — 全系统统一的 Pydantic v2 数据契约
- `paperstudio/storage/` — SQLite WAL 事务存储、不可变字节对象库与事件溯源撤销栈
- `paperstudio/ingest/` — 多文件 LaTeX（含 `\input` 重复包含追踪）、Markdown、PDF 三层解析器
- `paperstudio/patch/` — 字节级可逆补丁引擎、扫描线高亮视图、无损导出与逆补丁恢复
- `paperstudio/guard/` — 关系型科学主张守卫、跨段依赖检测与整稿合并验证
- `paperstudio/providers/` — 隐私授权、缓存、预算与多后端统一网关
- `paperstudio/corpus/` — 原论文核验精选案例库（SQLite FTS5 + 难点检索 + 跨论文统计）
- `paperstudio/editorial/` — 本地确定性可读性诊断与 7 阶段科学编辑流水线
- `paperstudio/eval/` — 11 项盲读探针生成、匿名配对、防泄漏扫描与分通道评分器
- `paperstudio/server/` — FastAPI 本地服务、SSE 进度流与内置离线前端包
- `frontend/` — React + TypeScript + Vite + 本地 KaTeX 源码
- `skill/paper-studio/` — 助手自然调用 Skill 入口
- `docs/USER_GUIDE.zh-CN.md` — 详细中文使用、审阅与故障恢复手册
- `docs/ARCHITECTURE.md` — 联合架构设计与双人技术决策记录

---

## 六、已知边界与诚实声明

- **单 PDF 模式**：无源码的 PDF 仅交付原版页面红框对照与注明损失的可编辑重建稿，不承诺无损恢复原始 LaTeX 排版。
- **LaTeX 复杂宏与条件编译**：对 `\if...` 自定义条件宏、动态拼接 `\input` 路径或非常规 catcode，解析器会保守标记为 `read_only` 以防损坏源码字节。
- **LaTeX 编译校验**：依赖本机安装的 `tectonic`、`latexmk`、`pdflatex` 或 `xelatex`（安全执行且关闭 shell-escape）；若本机未安装编译器，导出时会诚实返回 `compiler_unavailable` 并仅报告源码级语法/引用核验。
- **真人阅读实验**：程序无法模拟真实人类的好奇心或 48–72 小时后的遗忘曲线；未开展真人盲读时，界面严格标注“尚未录入真人实测”。

## 七、运行测试

```bash
python -m pytest -q
```
