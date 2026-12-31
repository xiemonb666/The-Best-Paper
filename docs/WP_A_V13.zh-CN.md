# Paper Studio v13 工作包 A 验证指南

本文对应工程分支。四张实证表由研究数据分支交付，发布版本号由集成阶段维护。

## 提取与定位

使用 Python 3.11 或更高版本，在仓库根目录安装 `python -m pip install -e ".[pdf,dev]"`。Windows 可使用已安装的 Windows.Media.Ocr 语言包。其他系统可使用本地 Tesseract。缺少引擎或语言包时查看逐页 OCR 状态和诊断。提取过程无需下载模型。

```python
from pathlib import Path
from paperstudio.docgraph import extract_document

graph = extract_document(Path("paper.pdf"), panels=True)
Path("graph.json").write_text(graph.model_dump_json(indent=2), encoding="utf-8")
```

有同版本源码时传入 `tex_path=Path("main.tex")`。静态遍历可达的输入文件，检查标题、书签、链接与公式。TeX 匹配结果不证明可编译性。PDF 身份由原始字节的 SHA-256 标识。页码从 1 开始，文字和图形的包围盒以未旋转页面左上角为原点，单位为 PDF 点。将锚点的 `href` 追加到同哈希 PDF 的查看地址，即可定位页面。支持 `bbox` 的查看器还可标注区域。

每个字段区分 `MEASURED`、`VERIFIED_ABSENT`、`STRUCTURALLY_NA`、`EXTRACTION_FAILED`、`EVIDENCE_CONFLICT`。文档图按状态汇总可判定样本。统计表的 `measurable_n` 专指数值样本，`details.verified_absent_n` 记录已确认不存在、因而没有数值位置的事件。`resolved_n` 为两者之和。不可把不存在的首次引用位置填为零。用 `paperstudio.corpus.load_knowledge_tables(directory)` 验证指定目录的四表。缺文件会报错，空真人证据表保持 `HUMAN_UNVERIFIED`。

## 黑盒与回归复跑

在 PowerShell 中设置 `$kit` 为验证包目录，`$work` 为含输入快照和论文的工作目录，`$out` 为可写输出目录。以下命令需要可读的历史 Git 提交 `529011b`。若已有指定种子的全新样本，复用该目录，跳过生成命令。

```powershell
$env:PYTHONUTF8 = "1"
$env:PAPERSTUDIO_HOGSGAARD_PDF = "$work/primary_classics/hogsgaard_2023_adaboost_icml.pdf"
$env:PAPERSTUDIO_BLIND_DIR = "$kit/lab/blind"
New-Item -ItemType Directory -Force -Path $out | Out-Null
python -B "$kit/fixture_lab.py" make "$work/fresh_lab_4107" --seed 4107
python -B -m paperstudio.docgraph.blind_adapter "$kit/lab/blind" "$out/blind_lab_predictions.json" "$out/blind_lab_raw_evidence.json"
python -B "$kit/fixture_lab.py" check "$kit/lab" "$out/blind_lab_predictions.json"
python -B -m paperstudio.docgraph.blind_adapter "$work/fresh_lab_4107/blind" "$out/fresh_lab_4107_predictions.json" "$out/fresh_lab_4107_raw_evidence.json"
python -B "$kit/fixture_lab.py" check "$work/fresh_lab_4107" "$out/fresh_lab_4107_predictions.json"
python -B scripts/verify_wp_a.py --kit $kit --snapshot "$work/day1_readonly_snapshot.json" --hogsgaard $env:PAPERSTUDIO_HOGSGAARD_PDF --output "$out/wp_a_verification_receipt.json"
python -B -m pytest -q -rs
```

适配器只枚举输入目录下的 PDF。预测与原始证据必须分开写入输入目录外的 JSON 文件。逐个检查两个验证器的退出码、失败字段、额外文档，以及原始证据中的冲突与弃答。相同 PDF 的重排不能当作独立新样本。图形解析适用于横向连接的节点组，支持直线和可沿横轴跟踪的曲线。概率解析限于明示的独立公平硬币试验和受支持的事件句式。歧义和缺证应保留在回执里。

## 如何读回执

- `before` 在隔离进程中从 Git 基线读取同一份 PDF。`historical_export_v4` 单列归档诊断包里的结果。`scripts/legacy_pdf_metrics_v7.py` 仅用于复算旧版已发布基准。
- `after` 保留原生页、跨页断词、公式类别、图注双口径、引文四层状态和逐项定位。展示公式与推导行可重叠，类别不能相加。PDF 链接存在不证明外部元数据准确，也不证明原文支持论断。
- `scan_variant` 把正文页重新渲染为 144 dpi 灰度图再做 OCR。逐项比较标题与图注，仍需人工核对公式和引文。该变体与原生页共用同一来源。
- `historical_probes` 逐项报告退出码及与归档结果的差异。可通过 `--delivery` 指定匹配的原始交付包。相邻版本的 TeX 只用于检查冲突，不能代替原版源码。
- `legacy_payload_replay` 对归档建议逐条在内存中检查。回放不授予作者批准，也不修改稿件。导出检查另见 `tests/test_v13_patch_safety.py`。
