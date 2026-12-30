# Paper Studio v7.1 中文使用与故障恢复手册

本手册面向一线科研作者，介绍如何在干净环境中用一篇从未见过的真实论文完成全流程导入、Gate 1 诊断与审批、Gate 2 协同升维、Gate 3 隔离科学保真打分、1:1 双边 PDF 可视化审阅、无损导出与故障恢复。

---

## 1. 导入论文与环境自检

首次使用建议先运行环境自检（确认 Python、PyMuPDF、LaTeX 编译器、Schema 2.1 实证标准与离线前端包均就绪）：

```bash
paperstudio doctor
```

支持三种稿件形态：
- **多文件 LaTeX 工程**：指向含 `\documentclass` 的主文件（如 `main.tex`），或在浏览器上传整个论文 `.zip` 压缩包（服务端自动拦截路径穿越与符号链接）。系统会追踪所有 `\input` / `\include` 子文件及 `.bib` 引用键，并将原始字节按 SHA-256 不可变存入 `.paperproject/objects/`。
- **Markdown / 纯文本**：直接导入 `.md` / `.txt`，保留代码块、列表、公式块与脚注。
- **PDF 论文**：导入单份 `.pdf` 可查看原版页面红框覆盖及注明损失的可编辑重建稿；如已有前后两版 PDF，可在导入弹窗中同时选择“第二份对照 PDF”。

---

## 2. Gate 1 → Gate 4 标准闭环

1. **Gate 1（全面诊断与内部矛盾筛查，不动正文）**：
   - 运行 `paperstudio diagnose <proj>`（或通过 `paperstudio packet --stage diagnose` 使用原生宿主 Agent）。
   - Stage 1.5 会先确定性检测原稿内部自相矛盾（如 $p$ 值范围矛盾、零新增参数与表格参数量冲突等），并结合 CrossRef/OpenAlex/arXiv 完成防幻觉引用核查。
   - 在 Web 端「Gate 1 审批清单」或命令行执行 `paperstudio approve <proj> --all`（可用 `--skip ISS-03` 跳过不希望改动的条目，跳过区间将在 Gate 2 由代码强制锁死）。
2. **Gate 2（全文协同升维与 1:1 双 PDF 实编）**：
   - 基于 7 条深层认知建构法则与全稿连贯宪章生成协同修改包，Stage 5.5 合并后自动检查跨段指代断裂、兄弟图注不对称（如只扩写图 4 而遗漏图 5–6）及相邻段落语域割裂。
   - 运行 `paperstudio compile-pdf <proj> --mode preview` 实时编译 1:1 双边 Tectonic/LaTeX PDF。
3. **Gate 3（全新隔离上下文逐条打分与保真硬拦截）**：
   - 在独立隔离上下文（可配置单 Harness 或双 Harness）中逐条核验每处修改的科学保真与收益；任何 `factual_pass=False` 或改文后失效（stale）的修改均会被 `batch-decide --accept-pass` 与 `export` 硬拦截，杜绝科学失真流入终稿。
4. **Gate 4（可视化审阅、无损导出与审阅包分享）**：
   - 可随时导出自包含 `review-bundle.zip` 交给合作者或外部模型讨论；`mode=accepted` 下绝不会把 `preview` 态 PDF 误标为已采纳成稿。

---

## 3. 读懂 1:1 双边 PDF 精读台与三套护眼主题

- **顶栏一键切换**：支持 **EN / 中文** 无刷新切换（切换语言不丢当前项目）与 **纸张 / 暖纸 / 暗色** 三套高对比度主题。
- **1:1 双边 PDF 精读视图（支持 `翻页` / `连读` 与独立右页偏移 `±` 对齐）**：
  - 提供 `侧条下划线` / `细外框` / `变字色` / `纯净` 四种标注模式。
  - **悬浮预览卡片**：鼠标停留在任意标注上 180ms 即在非遮挡位置浮现红→绿词级语义对比、诊断理由、修改收益、Gate 3 独立打分与一键复制 Agent 精修指令；点击页边编号（如 `02✓`）直接打开右侧精读抽屉并自动收起悬浮卡，互不遮挡。
- **手改保护（防误覆盖）**：
  - 在右侧抽屉点击「手改」后，修改保存为独立 `custom` 状态并立即重跑科学守卫；普通 `accept` 不会静默覆盖手改文本，必须显式确认「恢复 AI 原建议」才可切换回模型方案。
- **科学签核前检（`signoff-preflight`）**：
  - 仅启发式科学告警支持作者填写理由并绑定当前文本 SHA-256 签核放行；语法/LaTeX/引用/硬依赖阻塞不可签核，点击签核前界面会自动检查硬拦截与联动前置依赖闭包。
- **常用快捷键**：`←`/`→` 翻页（弹窗打开或输入框聚焦时自动禁用）、`J`/`K` 切换批注、`A` 采纳当前页可见批注、`R` 保留原文、`Ctrl+Z` 撤销、`Ctrl+Y` 重做、`Esc` 关闭弹窗或悬浮卡片。

---

## 4. 关闭、重开、外部编辑同步与无损恢复

- 所有审阅决定、手改内容、签核与撤销栈均以事务方式写入 `.paperproject/project.sqlite3`（WAL 模式），关闭浏览器后随时 `paperstudio studio ./my-paper.paperproject` 即可完整恢复。
- 若在 VS Code / Overleaf 中直接修改了原 `.tex` 文件，执行 `paperstudio sync ./my-paper.paperproject` 可安全重新锚定受影响区间。
- 点击「核验并导出」或运行 `paperstudio export ./my-paper.paperproject ./exported_v1 --compile`：
  - 系统先执行 `export-preflight` 检查（拦截硬性守卫 `BLOCK` 与 Gate 3 科学失真失败项），仅把 `accept` / `custom` 修改无损写入新目录，并输出 `changes.diff`、`reverse.json`、编译 PDF 与零外链离线 `paperstudio_report.html`。
  - **100% 原始字节还原**：

```python
from paperstudio.service import PaperStudioService
PaperStudioService.restore_export("./exported_v1", "./restored_original")
```

还原后的文件与最初导入的原始文件 SHA-256 逐字节一致。

---

## 5. 三轨双向盲审与 11 项真人盲读实验台

1. **11 项盲读题签（`paperstudio blind probe`）**：将 `inputs/` 中的单一题签发给互不重叠的读者，切勿将遮挡题（P03/P04）与全文复述题（P05）发给同一人；P06（48–72 小时延迟记忆）严格限定真人填写，代码拒绝写入模型记录。
2. **三轨制双向盲审（`paperstudio blind pair` / `score`）**：正序与反序在隔离上下文中盲评，同时汇报 **Track 1 绝对严谨度**（原稿固有瑕疵可触发 `NEITHER` 双方否决）与 **Track 2 改稿增量保真度**（区分 `pre_existing` 原稿瑕疵与 `edit_introduced` 改稿失真）。模型盲审严格标记为 `model_simulation`，不替代真人延迟记忆实测。
