# Paper Studio v8.0 中文使用与故障恢复手册

本手册面向一线科研作者，介绍如何在干净环境中用一篇从未见过的真实论文完成全流程导入、Stage 1 全稿深度考古、Stage 2 多路线架构竞技场与独立科学共创、Stage 3 可逆结构升维、P1 实体化重解析、多模态隔离 Gate 3 核验、1:1 双边 PDF 可视化审阅、无损导出与故障恢复。

---

## 1. 导入论文与环境自检

首次使用建议先运行环境自检（确认 Python、PyMuPDF、LaTeX 编译器、Schema 2.2 实证标准、134 篇经典四遍档案与离线前端包均就绪）：

```bash
paperstudio doctor
```

支持三种稿件形态：
- **多文件 LaTeX 工程**：指向含 `\documentclass` 的主文件（如 `main.tex`），或在浏览器上传整个论文 `.zip` 压缩包（服务端自动拦截路径穿越与符号链接）。支持标准 `\begin{abstract}...\end{abstract}` 与 JHEP/物理期刊导言区 `\abstract{...}`，并将原始字节按 SHA-256 不可变存入 `.paperproject/objects/`。
- **Markdown / 纯文本**：直接导入 `.md` / `.txt`，保留代码块、列表、公式块与脚注。
- **PDF 论文**：导入单份 `.pdf` 可查看原版页面覆盖批注；如已有前后两版 PDF，可在导入弹窗中同时选择“第二份对照 PDF”。

---

## 2. v8.0 五阶段标准闭环（大模型主导 × 程序确定性护航）

1. **Stage 1（全稿深度考古与 Stage 1.5 矛盾/引用核查，不动正文）**：
   - 运行 `paperstudio diagnose <proj>`（或通过 `paperstudio packet --stage diagnose` 使用原生宿主 Agent 零外加 Key 深度阅读全稿公式、证明与原图）。
   - Stage 1.5 确定性排查原稿固有内部矛盾（如摘要宣称完全坍塌但实验节保留持续滞后、$p$ 值范围矛盾等），并结合 CrossRef/OpenAlex/arXiv 完成防幻觉引用核查。
2. **Stage 2（多路线全稿架构竞技场 + 隔离式科学共创台 + Gate 1 审批）**：
   - 在 Web 端「科学魅力 → 多路线对比」查看 3–4 条差异化架构路线（**`R0_original` 原稿顺序永远保留参赛资格**，存在保真风险的路线在排序前先被硬淘汰）及其约 180 词一次性试读样稿，由作者选定授权路线。
   - 任何建议新增的诊断实验或消融分镜仅保存在「独立科学共创台」并强制标记 **`PROPOSED_NOT_MEASURED`**，绝不伪造写入正文。
   - 通过 Web 清单或 `paperstudio approve <proj> --all`（支持 `--skip ISS-03`）审批问题清单，跳过的区间将在起草阶段由代码强制锁死。
3. **Stage 3（P0 可逆结构编译与协同升维）**：
   - 基于作者授权路线、10 个可组合推理算子（`OP01–OP10`）与来自 134 篇经典的 612 条去名化障碍算子生成原子协同修改包，Stage 5.5 合并后自动检查跨段指代断裂、兄弟图注不对称及语域接缝。
4. **Stage 4（P1 实体化重解析、1:1 双 PDF 实编与 $H_C$ 指纹）**：
   - 运行 `paperstudio v8-materialize <proj> --mode preview --compile`（采纳后运行 `--mode accepted --compile`），系统将改后源码真实落盘重解析、编译 1:1 双边 Tectonic/LaTeX PDF、生成多对多页码溯源边并计算 7 分量候选指纹 $H_C$。
5. **Stage 5（多模态隔离 Gate 3 核验与诚实导出）**：
   - 在全新隔离上下文（支持单/双 Harness 配置）中直读渲染原图 PNG 与差异逐条打分；任何 `factual_pass=False` 或改文后失效（stale）的修改均会被 `batch-decide --accept-pass` 与 `export` 硬拦截。

---

## 3. 读懂 v8.0 工作台、架构竞技场与三套护眼主题

- **顶栏一键切换**：支持 **EN / 中文** 无刷新切换（单行 28px 项目选择器零换行）与 **纸张 / 暖纸 / 暗色** 三套高对比度主题。
- **「科学魅力」面板（v8.0 架构竞技场 / 科学共创 / 多对多溯源）**：
  - `多路线对比`：查看各路线约束评分、展开一次性 Gate 1 样稿并一键授权路线。
  - `科学共创`：审阅标记 `PROPOSED_NOT_MEASURED` 的可证伪后续实验蓝图。
  - `多对多溯源`：点击任意溯源边的 `跳转` 按钮（如 `p.5 → p.5` 或 `p.18 → p.18`），直接精准切回 1:1 双边 PDF 的对应页码。
- **1:1 双边 PDF 精读视图（支持 `翻页` / `连读` 与独立右页偏移 `±` 对齐）**：
  - 提供 `侧条下划线` / `细外框` / `变字色` / `纯净` 四种标注模式，悬浮预览卡片不遮挡正文，点击页边编号（如 `07✓`）在右侧抽屉展开红→绿句级对比、Gate 3 多模态得分与一键复制 Agent 精修指令。
- **手改保护与科学签核前检（`signoff-preflight`）**：
  - 手改保存为独立 `custom` 状态并立即重算科学守卫；普通 `accept` 不会静默覆盖手改。仅启发式科学告警支持作者填写具体依据并绑定文本 SHA-256 签核放行，硬性结构/语法/引用拦截不可绕过。
- **常用快捷键**：`←`/`→` 翻页（弹窗或输入聚焦时禁用）、`J`/`K` 切换批注、`A` 采纳、`R` 保留原文、`Ctrl+Z` 撤销、`Ctrl+Y` 重做、`Esc` 关闭弹窗或悬浮卡片。

---

## 4. 诚实导出（`verified` vs. `draft`）、关闭重开与 100% 原始字节还原

- 所有审阅决定、手改、签核与撤销栈均事务写入 `.paperproject/project.sqlite3`（WAL 模式），关闭浏览器后随时 `paperstudio studio ./my-paper.paperproject` 完整恢复；外部在 VS Code / Overleaf 修改源码后可用 `paperstudio sync` 安全重锚定。
- 导出命令支持三种模式（`--export-kind auto|verified|draft`）：
  - `verified`：严格要求双向主张审计通过认证且 `ReleaseCertificate` 与当前 7 分量指纹 $H_C$ 精确匹配，否则直接硬阻断（绝不伪造认证）。
  - `auto`（默认）：若满足严格认证则导出 `verified` 认证包；若存在确定性校验保守标为 `UNVERIFIABLE` 的自然语言改写，则坦诚导出带 `UNVERIFIED_DRAFT_WARNING.txt` 警示清单的 `draft` 稿件包。
- **100% 原始字节无损还原：**

```python
from paperstudio.service import PaperStudioService
PaperStudioService.restore_export("./exported_v8", "./restored_original")
```

还原后的全部源码文件与最初导入的原始文件 SHA-256 逐字节一致。

---

## 5. 物理隔离气隙双向盲审与 11 项真人盲读实验台

1. **物理隔离双向盲审（`paperstudio blind pair` / `score`）**：为每次正序与反序评审生成独立洁净临时目录（零路径与版本提示泄露，内置 `leakage_warnings` 自动化泄露扫描），同时汇报 **Track 1 绝对严谨度** 与 **Track 2 改稿增量保真度**。模型盲审严格标记为 `model_simulation`，绝不替代真人延迟记忆实测。
2. **11 项真人盲读题签（`paperstudio blind probe`）**：将 `inputs/` 中的单一题签发给互不重叠的读者，P06（48–72 小时延迟记忆）严格限定真人填写，代码拒绝写入模型记录。
