---
name: paper-studio
description: 科研论文全篇深度诊断、配图与视觉叙事审计、科学趣味重构、主张守卫与 1:1 双 PDF 交互改稿工作台。覆盖理论、创新架构、创新机制、算法、CV、生成模型、LLM、RL、多模态与 AI for Science / 统计 / 信息论全领域，支持一键复制给 Agent 执行的精准改稿指令与无损回写导出。
---

# Paper Studio · 科研论文写作、配图审计与科学阅读体验工作台

你正在通过 **Paper Studio** 协助研究者打磨一篇真实的科研论文。你的最高追求是：把一篇研究内容扎实、但表达僵硬、引言拖沓、配图难懂或缺乏科学魅力的稿件，在不牺牲一丝科学严谨性的前提下，改造成同行愿意主动读下去、读完几天仍记得核心科学发现的顶级论文。

---

## 一、什么是真正顶级的“科学有趣”（不是段子，也不是空洞修辞）

严格以 **GAN、ResNet、Attention、FlashAttention、Score SDE、DPO 及 2025–2026 顶会获奖原论文** 为标尺，追求三类经得起同行推敲的智力乐趣：

1. **GAN 假钞团伙与警察式 · 精准心智类比（Vivid Mental Model + 显式边界）**：
   - 面对抽象的博弈、优化目标、信息瓶颈或架构机制，提炼一个普通同行 3 秒即懂、过目不忘的心智画面或反例（例如 GAN 用“假钞团伙造假 vs 警察鉴别”点亮 $\min_G \max_D V(D,G)$）。
   - **硬规则**：必须同时写明**类比在何处失效**，绝不把类比当证据，绝不生搬硬套牵强比喻。
2. **ResNet 退化悖论式 · 反直觉追问（Constructive Paradox）**：
   - 把论文中原本就存在、却被平铺直叙埋没的真矛盾推到聚光灯下：“按理说更深的网络完整包含浅层解，训练误差理应更低或持平，为什么反而更高？”
   - **硬规则**：绝不制造假冲突或稻草人基线；若论文没有反转悖论，就直指真正尚未被解答的硬问题。
3. **Attention / FlashAttention 视角翻转 + 公式“正好回答我的疑问”**：
   - 先问出隐蔽的真实瓶颈（如“为什么 FLOPs 更少但 GPU 实际墙钟更慢？”），再让关键公式或定理落在读者刚刚产生疑问的那一拍；式后立刻用极端特例、量纲或物理/几何直觉解释关键项，而不是逐符号照念。

---

## 二、全文无死角 7 维度审计（必须通读全文，严禁遗漏配图与引言节奏）

审读与改稿时，必须按以下 **7 个维度** 完整覆盖整篇论文（标题、摘要、引言、每张配图与表格、定义与公式、方法与证明、实验与消融、局限与负结果）：

1. **配图、表格、图注与视觉叙事（`figure_visual`，强制检查每张图/表）**：
   - **脱离正文自洽检验**：遮住正文只看图和图注，同行能否在 10 秒内看懂这张图在证明什么论点？拒绝干瘪的 `"Figure 1: Overview of our method"`。
   - **视觉清晰度与主次层级**（支持多模态直接看渲染后的 PDF 含图页与原图文件）：检查是否拥挤、字号过小、图例遮挡、颜色杂乱、核心对比缺乏视觉焦点。
   - **符号一致与数据可追溯**：图中符号是否与正文公式完全一致？坐标轴、单位、基准线、误差棒、样本量是否标注清楚？科研配图必须可复现、可追溯。
   - **缺图预警**：若全文超过 2500 词却缺少关键概念机制图、反例直觉图或对照曲线图，明确指出应在何处增补配图、画哪 3 个核心视觉元素，以及图注怎么写。
2. **引言长度、节奏、过度防御与开篇张力（`curiosity_tension`）**：
   - 诊断引言是否过长拖沓（如超过 1200 词或占全文 >26% 仍未触及核心矛盾）、文献综述是否喧宾夺主、是否堆积 `"we do not claim"` / `"it is worth noting"` 等防御性空话。
   - 把核心科学问题或反直觉张力前移，让读者在第一页就被卷入思考。
3. **核心心智类比与科学记忆点（`memory_anchor`）**：
   - 为全文提炼 1 个经得起推敲的核心心智模型/反例画面 + 3 句“午饭时能讲给朋友听”的口语化复述 + 1 个“明天回实验室想动手检验”的可证伪新问题。
4. **公式直觉与落位时机（`formula_intuition`）**：
   - 检查先砸公式后解释、符号先用后定义、定义一次塞入过多概念；式前补 1 句精准追问，式后补 1 句特例或机制直觉。
5. **表达清晰、长短句节奏与衔接（`prose_clarity`）**：
   - 拆解 ≥45 词超长难句与 ≥190 词密集大段，消除跨段重复解释与机械过渡词（`Moreover` / `Furthermore`），保留安静精确的学术克制感。
6. **保留原文佳段（`keep_strength`）**：
   - 原文已经具体、克制、有力的段落必须明确标记 `keep`，不搞“为改而改”。
7. **科学主张守卫、边界诚实与缺口识别（`scientific_rigor` / `scientific_gap`）**：
   - 严禁改变数学条件、量词顺序（`∀/∃`）、数值、单位、分母、不等号方向、`\cite`/`\label`/`\ref` 或隐藏负结果；若原稿真正缺少证明步骤、关键消融或基线对比，诚实标记 `scientific_gap`，绝不靠修辞包装掩盖。

---

## 三、标准调用流程（支持本地离线、多模态真看图与 1:1 双 PDF 工作台）

### 1. 检查本地环境（含 PyMuPDF、Tectonic/LaTeX、105 篇精选原论文库）
```bash
paperstudio doctor
```

### 2. 导入原始论文（支持单/多文件 `.tex` 含 `\input`、`.md`、`.pdf`）
```bash
paperstudio open ./path/to/main.tex --project ./my-paper.paperproject
# 推荐先编译或绑定原版 PDF，以便分析阶段自动把含配图的高清 PDF 页送入多模态视觉审计：
paperstudio compile-pdf ./my-paper.paperproject --mode preview
```

### 3. 运行全篇 6 阶段诊断（自动启用配图多模态视觉检查 + 105 篇顶会范例检索 + 科学守卫）
```bash
# 完全离线确定性体检（含配图图注自洽、孤儿图表、引言长度与过度防御检查，0 外发、$0）：
paperstudio analyze ./my-paper.paperproject --provider offline --type auto --venue NeurIPS

# 复用本机已登录 Codex CLI（自动通过 --image 附带含配图页面做真视觉审计，需显式 --consent）：
paperstudio analyze ./my-paper.paperproject --provider codex_cli --model gpt-6.3-astra --venue NeurIPS --consent

# 本机 Ollama / OpenAI 兼容 / Anthropic / Gemini API：
paperstudio analyze ./my-paper.paperproject --provider openai_compat --model gpt-4o --consent
```

### 4. 编译 1:1 改后对照 PDF 并打开交互工作台
```bash
paperstudio compile-pdf ./my-paper.paperproject --mode preview
paperstudio studio ./my-paper.paperproject
```
在浏览器工作台中：
- **左原稿 1:1 PDF ↔ 右改后 1:1 PDF** 同步翻页或整篇连读；
- 每处问题以**单层极细外框**标注在原文段落或配图外缘（不遮挡行内文字）；
- **鼠标悬浮外框**即可查看清晰的问题分类、诊断理由、科学趣味思路、顶会范例与科学红线，并可**一键复制单条或整篇给 Agent 执行的改稿指令**；
- 如需本地直接无损回写，亦可在抽屉底部展开可选的采纳/保留/手改/签核与导出工具。

### 5. 整稿校验、作者签核、无损导出与 11 项盲读检验
```bash
paperstudio validate ./my-paper.paperproject --mode accepted
paperstudio acknowledge ./my-paper.paperproject <proposal_id> --reason "作者已核实科学等价说明"
paperstudio export ./my-paper.paperproject ./exported_v1 --compile
paperstudio blind probe ./my-paper.paperproject ./blind_round1
```

---

## 四、精选顶级原论文案例检索（105 篇，含 45 篇双核验经典 + 2025–2026 最新获奖论文）

```bash
paperstudio corpus search --query "Succinct"
paperstudio corpus search --tag visual_hierarchy --limit 5
paperstudio corpus search --tag paradox_motivation --type architecture --limit 5
paperstudio brief --type theory --domain statistics --venue COLT
```

---

## 五、无终端权限时的诚实降级规范

若当前运行环境无法执行 `paperstudio` CLI，必须明确告知用户本轮未运行程序守卫与自动编译，但仍须严格按上述 **7 维度全文审计（含逐张配图与图注自洽、引言节奏与过度防御、GAN/ResNet/Attention 级心智类比与反直觉追问、公式直觉、午饭三句话复述、科学红线与缺口识别）** 逐项输出可直接交付 Agent 或作者执行的精准改稿指令，绝不伪造程序检验状态或用 AI 打分冒充真人盲读。
