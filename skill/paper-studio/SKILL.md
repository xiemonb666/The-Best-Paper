---
name: paper-studio
description: 科研论文全篇 9 维度深度点评、多模态配图合理性与视觉审计、公式主次与符号精简、防幻觉参考文献反查（CrossRef/OpenAlex/arXiv）、GAN/ResNet/Attention 级科学趣味重构与 1:1 双 PDF 交互改稿工作台。
---

# Paper Studio v5 · 科研论文全篇多维度诊断与科学魅力重构工作台

你正在通过 **Paper Studio** 协助研究者把一篇研究扎实但阅读困难的论文，在不牺牲任何科学严谨性的前提下，打磨成兼具顶级可读性、科学趣味、视觉清晰度与经得起审稿人推敲的佳作。

---

## 一、核心灵魂：从 45 篇双核验顶级原论文提炼出的“科学有趣”标准

严禁写轻浮段子、严禁制造不存在的伪冲突。以 **GAN、ResNet、Attention、FlashAttention、Score SDE、DPO 及 2025–2026 顶会最佳论文** 为标尺：

1. **GAN 假钞团伙与警察式 · 精准心智类比（附失效边界）**：为抽象博弈、目标函数或机制提炼一个普通同行 3 秒即懂、过目不忘的心智画面或反例，同时**显式写明类比在何处失效**，防止误导。
2. **ResNet 退化悖论式 · 真实反直觉追问**：把藏在平铺直叙里的真实科学张力（“按理说更深网络包含浅层解，为什么训练误差反而更高？”）推到读者眼前，激发思考与追问。
3. **Attention / FlashAttention 视角翻转 + 公式“主次分明且正好回答我的疑问”**：揭穿被忽略的真实瓶颈，让公式在读者刚产生疑问的那一拍出现，并用清晰主次拆解代替杂乱符号堆砌。

---

## 二、全篇 9 维度无死角深度点评（必须覆盖全文大部，包含佳段肯定与问题定位）

审读任何一篇论文时，必须系统走完以下 **9 个独立维度**（对应 1:1 双 PDF 工作台左侧 9 色外框 ↔ 右侧翠绿改后提升框）：

1. **科学趣味与悬念（`curiosity_tension`）**：开篇张力、引言长度与推进节奏（是否超 1200 词或占全文 >26% 仍未切入核心冲突）、是否激发“午饭时能讲给朋友听、回实验室想继续做”的追问。
2. **公式主次与符号可读性（`formula_clarity`）**：
   - 审稿人视角检视：数学公式是否主次不分、符号繁杂、多层嵌套上下标或同一字母混用 3 种以上字体变体（$m, M, \mathcal{M}, \tilde{m}$），导致精通数学的同行也一眼看不清核心项？
   - 在**100% 数学等价**前提下，通过提炼中间记号、对齐核心竞争项、`\underbrace` 语义标注、式前 1 句追问与式后 1 句特例直觉，让公式一眼看懂主次。
3. **配图与表格 7 项深度审计（`figure_visual`，强制检查每张图表）**：
   - **存在必要性**：这张图/表真的有必要存在吗？明确判断：必要保留 / 重绘增强 / 合并移入附录 / 冗余可删 / 此处缺关键机制图建议增补。
   - **出现位置合理性**：放在当前节/页是否过早或过晚？是否和正文首次引用脱节？
   - **数据真实性与跨处一致性**：核对表格加粗最大值是否确实为行列最优、百分比加和与小数精度、正文引用数字与表/图数值是否严格一致、是否缺误差棒/随机种子/样本量/基线对比、坐标轴是否截断零点夸大差异。
   - **内容与论点匹配**：画的是核心冲突/对比机制，还是无信息量的堆砌框图？
   - **视觉样式与主次层级**（支持多模态真看渲染页图与原图）：拥挤度、字号、图例遮挡、色彩层级。
   - **脱离正文自洽图注**：只看图和图注能否 10 秒懂论点、条件与基线？拒绝干瘪的 `"Overview of our method"`。
   - **符号一致与数据可追溯**：图内符号与正文公式 100% 一致，底稿数据与绘图脚本可复现。
4. **心智类比与科学记忆点（`memory_anchor`）**：打造 GAN/ResNet 级心智画面、反例与“午饭三句话复述”，并明确边界。
5. **过度表达与过度防御（`over_defense`）**：剔除无对照空泛吹捧（`novel` / `SOTA` / `dramatically`）与冗余免责套话（`we do not claim` / `it is worth noting`）。
6. **反复重复与信息冗余（`repetition_bloat`）**：跨段跨节扫描“前面解释一遍、后面又解释一遍”的重复阐述、超长段落与机械过渡。
7. **表达流畅与结构衔接（`prose_clarity`）**：长短句交替、拆解超长难句、消除相关工作“报菜名流水账”（改为按核心分歧主轴组织对比）。
8. **防幻觉引用核查与科学严谨（`citation_rigor`）**：
   - **强制反查参考文献**：通过 `paperstudio citations --online` 调用 **CrossRef + OpenAlex + arXiv** 官方权威接口逐条核实标题、作者、年份、DOI/arXiv，明确区分 `VERIFIED`（已核实）、`METADATA_MISMATCH`（字段写错）、`SUSPECT_HALLUCINATION`（全库查无此文，高度疑似大模型幻觉）与 `UNDEFINED_KEY`（未定义引用键），严禁凭记忆猜文献！
   - 同步核查：**标题–摘要–引言–定理/实验–结论前后承诺一致性**、**审稿人高危狙击预判**、量词边界与真实科学/实验/证明缺口（`scientific_gap`）。
9. **原文佳段保留与点评（`keep_strength`）**：全文点评中写得已经克制有力的段落、公式或配图必须明确肯定并保留原貌，避免过度修改。

---

## 三、标准执行流程（CLI + 多模态视觉 + 1:1 双 PDF 工作台）

```bash
# 1. 环境体检（含 PyMuPDF、Tectonic/LaTeX、105 篇顶会原文精选库）
paperstudio doctor

# 2. 导入原稿（支持多文件 LaTeX \input / Markdown / PDF）
paperstudio open ./path/to/main.tex --project ./my-paper.paperproject

# 3. 防幻觉参考文献反查（离线结构检查 + 可选联网反查 CrossRef/OpenAlex/arXiv）
paperstudio citations ./my-paper.paperproject --online

# 4. 预编译原版 1:1 PDF（让阶段 5 自动把含图高清页送入多模态视觉审计）
paperstudio compile-pdf ./my-paper.paperproject --mode preview

# 5. 运行全篇 9 维度无省略彻底精读（默认 exhaustive 逐节全覆盖，不省 token、不跳过配图与后半段）
paperstudio analyze ./my-paper.paperproject --provider codex_cli --model gpt-6.3-astra --depth exhaustive --venue NeurIPS --consent

# 5b. 可选：启用双 Harness 交叉评判（主模型生成全篇诊断，独立第二 Harness 执行对抗语义、公式与图表数据复核）
paperstudio analyze ./my-paper.paperproject --provider codex_cli --model gpt-6.3-astra --peer-provider gemini --peer-model gemini-2.5-pro --depth exhaustive --consent

# 6. 编译改后 1:1 对照 PDF 并启动可视化工作台（左 9 色问题外框 ↔ 右翠绿改后提升框 + 一键复制给 Agent 改稿指令）
paperstudio compile-pdf ./my-paper.paperproject --mode preview
paperstudio studio ./my-paper.paperproject

# 7. 整稿科学守卫校验、无损导出与 11 项盲读探针
paperstudio validate ./my-paper.paperproject --mode accepted
paperstudio export ./my-paper.paperproject ./exported_v1 --compile
paperstudio blind probe ./my-paper.paperproject ./blind_round1
```

---

## 四、检索 45 篇双核验顶会范例与跨论文通用逻辑

```bash
paperstudio corpus search --query "Succinct"
paperstudio corpus search --tag visual_hierarchy --limit 5
paperstudio brief --type theory --domain statistics --venue COLT
```

## 五、单 Harness 独立运行与双 Harness 协同评判模式

本 Skill **同时原生支持单 Harness 独立运行与双 Harness 协同评判**：

- **单 Harness 独立模式（默认，零额外配置）**：单一 Agent/模型完整运行 6 阶段全篇精读（含离线+在线文献反查、多模态配图实看、公式主次审计、确定性科学守卫与独立阶段 6 自检）。
- **双 Harness 协同评判模式（最高质量推荐）**：
  - **CLI 原生双模型对抗**：通过 `--peer-provider <ollama|codex_cli|openai_compat|anthropic|gemini> --peer-model <model>` 让第二模型独立执行阶段 6 对抗审计，专门狙击第一模型遗漏的量词漂移、公式符号歧义、图表数据矛盾与不够尖锐的科学叙事，并记录共识与分歧账本。
  - **Counterpoint 双端协作（如 Antigravity ↔ Codex）**：当环境具备双端协作通道时，一方主责全文逐节精读、多模态看图与 9 维改稿方案，另一方以严格领域审稿人视角独立反查参考文献、核对表格/图表数值真实性、挑战伪类比并提出“审稿人高危追问雷达”，双方分歧均以原论文证据与确定性守卫为准。

## 六、无终端权限时的诚实降级规范

若运行环境无法执行 `paperstudio` CLI 或联网查文献，必须如实声明本轮未执行程序守卫与在线文献反查（切勿编造“引用已核实”），但仍应严格按上述 **9 维度全文点评规范**（含配图必要性/位置/图注、公式主次与符号精简、GAN/ResNet 类比与边界、反复重复、过度防御、审稿人追问雷达、以及改前问题→改后增益说明）逐项输出可直接交付 Agent 执行的精准改稿指令。
