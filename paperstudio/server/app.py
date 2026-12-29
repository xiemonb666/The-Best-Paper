"""FastAPI Local Studio backend — single-source-of-truth wrapper over PaperStudioService.

Serves:
- Full REST API for opening/uploading `.tex`/`.zip`/`.md`/`.pdf`, running real 7-stage
  AI or offline deterministic analysis (with SSE live stage progress!), reviewing,
  accepting/rejecting/editing/resetting/regenerating/undoing/redoing, validating whole
  merged manuscripts + cross-proposal dependencies, exporting lossless source projects
  and standalone HTML reports, browsing curated primary-source exemplars, and generating
  11-item blind reader probes.
- Locally bundled offline React + KaTeX SPA from `paperstudio/server/static/` (ZERO CDN calls!).
"""

from __future__ import annotations

import asyncio
import difflib
import html
import io
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from paperstudio import __version__
from paperstudio.corpus.profiles import EDITORIAL_PROFILES, get_editorial_brief
from paperstudio.corpus.store import ExemplarCorpus, RetrievalQuery
from paperstudio.editorial.diagnostics import compute_document_metrics
from paperstudio.editorial.pipeline import (
    AnalysisConfig,
    PaperAnalysisPipeline,
    build_provider_from_config,
)
from paperstudio.eval.blind_lab import BlindEvaluator
from paperstudio.providers import ConsentRequired, ProviderError, ProviderGateway
from paperstudio.service import PaperStudioService

STATIC_DIR = Path(__file__).resolve().parent / "static"


# ---------------------------------------------------------------------------
# Request DTOs
# ---------------------------------------------------------------------------


class OpenProjectReq(BaseModel):
    path: str
    project_dir: str | None = None
    compare_path: str | None = None
    companion_pdf: str | None = None
    name: str | None = None


class AttachPdfReq(BaseModel):
    path: str


class LoadProjectReq(BaseModel):
    project_dir: str


class ConsentReq(BaseModel):
    provider: Literal["ollama", "codex_cli", "openai_compat", "anthropic", "gemini"]
    model: str
    base_url: str = ""
    api_key: str = ""
    granted: bool = True


class DecideReq(BaseModel):
    decision: Literal["accept", "reject", "deferred", "pending"]
    expected_version: int | None = None
    accept_dependencies: list[str] = Field(default_factory=list)


class EditProposalReq(BaseModel):
    new_text: str
    expected_version: int | None = None


class AcknowledgeReq(BaseModel):
    reason: str
    codes: list[str] | None = None
    expected_version: int | None = None


class RegenerateReq(BaseModel):
    instruction: str = ""
    config: AnalysisConfig


class ExportReq(BaseModel):
    output_dir: str | None = None
    compile_tex: bool = False
    shared_policy: Literal["reject", "all_occurrences"] = "reject"


class ProbeReq(BaseModel):
    target_node_id: str | None = None
    out_dir: str | None = None


class BatchDecideReq(BaseModel):
    decisions: dict[str, Literal["accept", "reject", "deferred", "pending"]] = Field(default_factory=dict)
    accept_all_pass: bool = False
    expected_version: int | None = None


class ReadingStatusReq(BaseModel):
    reading_status: Literal["unread", "reviewed", "question", "discuss_external"]


class UpdateDiagnosisPlanReq(BaseModel):
    approved_issue_ids: list[str] | None = None
    issues: list[dict[str, Any]] | None = None


class CitationVerifyReq(BaseModel):
    online: bool = False
    max_online: int = 50


def _find_companion_pdf(source_path: Path) -> Path | None:
    """Auto-discover a sibling or parent-directory compiled PDF next to a .tex manuscript."""
    if source_path.suffix.lower() not in (".tex", ".md"):
        return None
    same_stem = source_path.with_suffix(".pdf")
    if same_stem.is_file():
        return same_stem
    for search_dir in (source_path.parent, source_path.parent.parent):
        if not search_dir.is_dir():
            continue
        pdfs = sorted(search_dir.glob("*.pdf"))
        if len(pdfs) == 1:
            return pdfs[0]
    return None


def _extract_latex_macros(state: Any) -> dict[str, str]:
    """Extract simple zero-argument author LaTeX math macros for crisp KaTeX rendering."""
    import re

    macros: dict[str, str] = {}
    # Standard math calligraphy shortcuts used across theory papers (overridden by author defs if present)
    for ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        macros[f"\\c{ch}"] = f"\\mathcal{{{ch}}}"
        macros[f"\\b{ch}"] = f"\\mathbb{{{ch}}}"
    macros.update({"\\R": "\\mathbb{R}", "\\N": "\\mathbb{N}", "\\Z": "\\mathbb{Z}", "\\E": "\\mathbb{E}", "\\P": "\\mathbb{P}", "\\eps": "\\varepsilon"})

    newcmd_re = re.compile(r"\\(?:re)?newcommand\*?\s*\{?(\\[A-Za-z]+)\}?\s*(?:\[0\])?\s*\{([^{}]+(?:\{[^{}]*\}[^{}]*)*)\}")
    math_op_re = re.compile(r"\\DeclareMathOperator\*?\s*\{(\\[A-Za-z]+)\}\s*\{([^{}]+)\}")
    for n in state.nodes[:80]:
        txt = n.text
        if "\\" not in txt:
            continue
        for m in newcmd_re.finditer(txt):
            name, body = m.group(1), m.group(2).strip()
            if "#1" not in body and len(body) <= 80:
                macros[name] = body
        for m in math_op_re.finditer(txt):
            macros[m.group(1)] = f"\\operatorname{{{m.group(2).strip()}}}"
    return macros


def _detect_environment() -> dict[str, Any]:
    """Report actual local capabilities honestly (compilers, PyMuPDF, Codex CLI, Ollama)."""
    pymupdf_version = None
    try:
        import pymupdf  # type: ignore

        pymupdf_version = getattr(pymupdf, "VersionBind", "installed")
    except Exception:
        pass

    compilers = {}
    suffix = ".exe" if os.name == "nt" else ""
    for tool in ("tectonic", "latexmk", "pdflatex", "xelatex"):
        p = shutil.which(tool + suffix) or shutil.which(tool)
        if not p and tool == "tectonic":
            local_cand = Path.home() / ".local" / "bin" / f"tectonic{suffix}"
            if local_cand.is_file():
                p = str(local_cand)
        if p:
            compilers[tool] = p

    codex_path = shutil.which("codex") or shutil.which("codex.cmd") or shutil.which("codex.ps1")
    if not codex_path and os.getenv("APPDATA"):
        try:
            npm_dir = Path(os.environ["APPDATA"]) / "npm"
            for name in ("codex.cmd", "codex.ps1"):
                candidate = npm_dir / name
                if os.path.isfile(candidate):
                    codex_path = str(candidate)
                    break
        except OSError:
            codex_path = None

    return {
        "version": __version__,
        "pymupdf": pymupdf_version,
        "tex_compilers": compilers,
        "codex_cli_detected": bool(codex_path),
        "codex_cli_path": codex_path,
        "ollama_host": os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"),
        "env_api_keys_present": {
            "openai": bool(os.environ.get("OPENAI_API_KEY")),
            "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
            "gemini": bool(os.environ.get("GEMINI_API_KEY")),
        },
        "offline_frontend_ready": (STATIC_DIR / "index.html").is_file(),
    }


def _find_tex_entrypoint(extract_dir: Path, preferred: str | None = None) -> Path:
    """Locate the main .tex file inside an uploaded ZIP bundle (never choosing appendix/supplement over main.tex)."""
    tex_files = sorted(extract_dir.rglob("*.tex"))
    if not tex_files:
        md_files = sorted(extract_dir.rglob("*.md"))
        if md_files:
            return md_files[0]
        raise ValueError("No .tex or .md file found in ZIP archive")
    if preferred:
        pref_norm = preferred.replace("\\", "/").lstrip("/")
        for tf in tex_files:
            rel = tf.relative_to(extract_dir).as_posix()
            if rel == pref_norm or tf.name == Path(pref_norm).name:
                return tf

    def _rank(tf: Path) -> tuple[int, int, str]:
        stem = tf.stem.lower()
        rel_depth = len(tf.relative_to(extract_dir).parts)
        has_doc = False
        try:
            content = tf.read_text(encoding="utf-8", errors="ignore")
            has_doc = "\\documentclass" in content and "\\begin{document}" in content
        except Exception:
            has_doc = False
        is_aux = any(k in stem for k in ("appendix", "supp", "supplement", "rebuttal", "response", "cover", "checklist"))
        is_main = stem in ("main", "paper", "manuscript", "root", "article")
        # Lowest tuple wins: real document first, main/paper name first, non-auxiliary before aux, shallower path first
        return (0 if has_doc else 1, 0 if is_main else (2 if is_aux else 1), rel_depth, tf.as_posix())

    return min(tex_files, key=_rank)


def render_review_markdown(
    state_dict: dict[str, Any],
    merged_dict: dict[str, Any],
    analysis: dict[str, Any] | None,
    exemplars_map: dict[str, dict[str, Any]],
    citation_audit: dict[str, Any] | None = None,
) -> str:
    """Generate a self-contained, ChatGPT & human-peer-ready Markdown review brief."""
    proj = state_dict["project"]
    proposals = state_dict.get("proposals", [])
    val = state_dict.get("validation") or {}
    files_by_id = {f["id"]: f["path"] for f in state_dict.get("files", [])}
    blocks_by_node = {b["node_id"]: b for b in merged_dict.get("blocks", [])}

    dim_labels = {
        "curiosity_tension": "科学趣味与悬念",
        "formula_clarity": "公式主次与符号",
        "formula_intuition": "公式主次与符号",
        "figure_visual": "配图合理性与视觉",
        "memory_anchor": "类比与科学记忆点",
        "over_defense": "过度表达与过度防御",
        "repetition_bloat": "反复重复与冗余",
        "prose_clarity": "表达流畅与结构衔接",
        "citation_rigor": "引用核查与科学严谨",
        "scientific_rigor": "引用核查与科学严谨",
        "keep_strength": "原文佳段 · 建议保留",
    }

    lines: list[str] = []
    lines.append(f"# Paper Studio 论文审阅与改稿完整报告：{proj['name']}")
    lines.append("")
    lines.append(
        f"- **项目格式**：`{proj['format']}` · 主入口 `{proj['entrypoint']}` · 版本 `v{proj['version']}`"
    )
    lines.append(f"- **整稿科学守卫状态**：`{val.get('status', 'N/A')}` · 共 **{len(proposals)}** 处审阅与改稿记录")
    if analysis:
        lines.append(
            f"- **分析后端**：`{analysis.get('provider', '')}/{analysis.get('model', '')}`（证据通道严格分离）"
        )
    lines.append("")

    bp_audit = (analysis or {}).get("best_paper_audit") if isinstance(analysis, dict) else None
    if isinstance(bp_audit, dict) and bp_audit.get("metric_comparisons"):
        lines.append("## 零、真实 Best Paper 量化对标、好奇心牵引力与版面配图蓝图")
        lines.append(
            f"- **对标组别**：`{bp_audit.get('matched_group_label_zh', bp_audit.get('matched_group', ''))}`"
            f"（实测精选样本 N = {bp_audit.get('benchmark_sample_n', 0)}，总库 N = {bp_audit.get('overall_sample_n', 0)}）"
        )
        lines.append("")
        lines.append("| 指标 | 当前稿件 | 佳作核心区间 (P25–P75) | 中位数 | 状态与建议 |")
        lines.append("|---|---:|---:|---:|---|")
        for c in bp_audit.get("metric_comparisons", []):
            if c.get("user_value") is None and c.get("target_median") is None:
                continue
            unit = c.get("unit") or ""
            uval = f"{c['user_value']}{unit}" if c.get("user_value") is not None else "—"
            band = f"[{c.get('target_q25')}, {c.get('target_q75')}]{unit}" if c.get("target_q25") is not None else "—"
            med = f"{c.get('target_median')}{unit}" if c.get("target_median") is not None else "—"
            st_lbl = {"in_band": "✓ 落在核心区间", "above_band": "↑ 偏高", "below_band": "↓ 偏低"}.get(c.get("status", ""), "—")
            lines.append(f"| {c.get('label_zh', '')} | {uval} | {band} | {med} | {st_lbl} {c.get('action_zh') or ''} |")
        lines.append("")
        if bp_audit.get("intro_slot_comparison"):
            lines.append("- **引言六槽位功能分布对照**：" + "；".join(
                f"{s['label_zh']}：本稿 {s['user_pct']}% ({s['user_words']}词) vs 佳作 {s['target_pct']}%"
                for s in bp_audit["intro_slot_comparison"]
            ))
        if bp_audit.get("layout_visual_blueprint"):
            lines.append("- **非文字版面/配图/字数重构建议**：")
            for mv in bp_audit["layout_visual_blueprint"]:
                lines.append(f"  - **{mv['title_zh']}**：{mv['target_zh']}")
        lines.append("")

    coh_audit = (analysis or {}).get("coherence_audit") if isinstance(analysis, dict) else None
    if isinstance(coh_audit, dict) and coh_audit.get("summary_zh"):
        lines.append("## 零之二、合并全稿上下文连贯性审计（跨节贯穿核查）")
        lines.append(f"- **连贯性结论**：{coh_audit['summary_zh']}")
        for ta in coh_audit.get("ai_thread_audits", []):
            lines.append(f"  - **{ta.get('thread_name', '')}** [`{ta.get('status', '')}`]：{ta.get('diagnosis_zh', '')} → {ta.get('fix_applied_zh', '')}")
        for sm in coh_audit.get("seams", []):
            lines.append(f"  - 接缝 [{sm.get('severity', '')}] `{sm.get('section_title', '')}`：{sm.get('description_zh', '')}")
        lines.append("")

    if analysis and analysis.get("narrative"):
        nar = analysis["narrative"]
        lines.append("## 一、全文科学叙事、好奇心牵引力与审稿人视角总览")
        if nar.get("core_scientific_question"):
            lines.append(f"- **核心科学问题**：{nar['core_scientific_question']}")
        if nar.get("signature_analogy_or_paradox"):
            lines.append(f"- **核心心智类比 / 反直觉张力（含边界）**：{nar['signature_analogy_or_paradox']}")
        if nar.get("curiosity_pull_blueprint"):
            lines.append("- **全文逐节好奇心牵引力链（悬念 → 揭晓 → 推向下一节钩子）**：")
            for b in nar["curiosity_pull_blueprint"]:
                lines.append(
                    f"  - **{b.get('section_name', '')}**：现状={b.get('current_pull_diagnosis', '')} ｜ "
                    f"埋下悬念={b.get('curiosity_question_planted', '')} ｜ 揭晓={b.get('payoff_moment', '')} ｜ "
                    f"下节钩子={b.get('cliffhanger_to_next', '')}"
                )
        if nar.get("dropoff_danger_zones"):
            lines.append("- **读者流失高危区与救援方案**：")
            for dz in nar["dropoff_danger_zones"]:
                lines.append(f"  - {dz}")
        if nar.get("layout_and_visual_moves"):
            lines.append("- **AI 视觉/配图/结构重配方案**：")
            for lm in nar["layout_and_visual_moves"]:
                lines.append(
                    f"  - [{lm.get('move_type', '')}] `{lm.get('target_location', '')}` ({lm.get('recommended_spec', '')}): {lm.get('rationale_zh', '')}"
                )
        if nar.get("intro_pacing_diagnosis"):
            lines.append(f"- **引言节奏与过度防御体检**：{nar['intro_pacing_diagnosis']}")
        if nar.get("figure_audit_summary"):
            lines.append(f"- **全篇配图与表格体检**：{nar['figure_audit_summary']}")
        if nar.get("promise_consistency_check"):
            lines.append(f"- **标题–摘要–引言–结论承诺一致性**：{nar['promise_consistency_check']}")
        if nar.get("lunch_retell_three_sentences"):
            lines.append("- **午饭三句话复述**：")
            for i, s in enumerate(nar["lunch_retell_three_sentences"], 1):
                lines.append(f"  {i}. {s}")
        if nar.get("next_day_lab_question"):
            lines.append(f"- **回实验室可检验的新问题**：{nar['next_day_lab_question']}")
        if nar.get("reviewer_objection_radar"):
            lines.append("- **审稿人高危狙击预判**：")
            for i, obj in enumerate(nar["reviewer_objection_radar"], 1):
                lines.append(f"  {i}. {obj}")
        if nar.get("scientific_gaps"):
            lines.append("- **诚实科学缺口（不可用润色掩盖）**：")
            for g in nar["scientific_gaps"]:
                lines.append(f"  - {g}")
        lines.append("")

    if citation_audit:
        lines.append("## 二、防幻觉参考文献核查摘要")
        lines.append(
            f"- 核查模式：`{citation_audit.get('mode', 'offline')}` · BibTeX 条目 `{citation_audit.get('total_bib_entries', 0)}` · "
            f"正文引用 `{citation_audit.get('total_cited_keys', 0)}` · 权威已核实 `{citation_audit.get('verified_count', 0)}` · "
            f"字段偏差 `{citation_audit.get('mismatch_count', 0)}` · 疑似幻觉 `{citation_audit.get('suspect_hallucination_count', 0)}` · "
            f"未定义引用键 `{len(citation_audit.get('undefined_keys', []))}`"
        )
        flagged_cits = [
            e
            for e in citation_audit.get("entries", [])
            if e.get("verification_status") in ("SUSPECT_HALLUCINATION", "METADATA_MISMATCH", "UNDEFINED_KEY")
            or e.get("local_issues")
        ]
        for e in flagged_cits[:25]:
            lines.append(
                f"  - `{e.get('key')}` [{e.get('verification_status')}]: {e.get('raw_title') or '（缺标题）'} "
                f"— {'; '.join(e.get('mismatches') or e.get('local_issues') or [e.get('explanation', '')])}"
            )
        lines.append("")

    lines.append("## 三、逐项修改结果、修改思路与科学原因")
    lines.append("")
    sem_map = ((analysis or {}).get("pipeline_trace") or {}).get("semantic_audit_by_proposal") or {}

    for idx, p in enumerate(proposals, 1):
        dim_key = p.get("issue_dimension") or ""
        dim_zh = dim_labels.get(dim_key, p.get("category") or p.get("kind") or "诊断")
        ancs = p.get("source_anchors") or []
        loc_parts = []
        orig_text = ""
        if ancs:
            a0 = ancs[0]
            fpath = files_by_id.get(a0.get("source_file_id", ""), proj["entrypoint"])
            loc_parts.append(fpath)
            if a0.get("line_start"):
                loc_parts.append(f"L{a0['line_start']}-L{a0.get('line_end', a0['line_start'])}")
            if a0.get("pdf_page"):
                loc_parts.append(f"原 PDF 第 {a0['pdf_page']} 页")
            blk = blocks_by_node.get(a0.get("node_id"))
            if blk:
                lo = max(0, int(a0.get("char_start", 0)) - int(blk["anchor"]["char_start"]))
                hi = min(len(blk["original_text"]), max(lo, int(a0.get("char_end", 0)) - int(blk["anchor"]["char_start"])))
                orig_text = (blk["original_text"][lo:hi] or blk["original_text"]).strip()

        ops = p.get("custom_ops") or p.get("suggested_ops") or []
        rev_text = "\n".join(o.get("new_text", "") for o in ops).strip() if ops else orig_text

        lines.append(f"### #{idx:02d} [{dim_zh}] {p.get('title') or p.get('category') or 'Proposal'}")
        lines.append(
            f"- **位置**：`{' · '.join(loc_parts) or proj['entrypoint']}` | **动作**：`{p.get('kind')}` | "
            f"**审阅决定**：`{p.get('status')}` | **科学守卫**：`{p.get('guard_status')}`"
        )
        if p.get("why_hard_to_read"):
            lines.append(f"- **原稿问题所在**：{p['why_hard_to_read']}")
        if p.get("reader_misconception"):
            lines.append(f"- **审稿人 / 读者痛点与误解**：{p['reader_misconception']}")
        if p.get("what_changed_summary"):
            lines.append(f"- **改后具体变化与增益**：{p['what_changed_summary']}")
        if p.get("scientific_charm_hook"):
            lines.append(f"- **科学趣味与记忆点钩子**：{p['scientific_charm_hook']}")
        if p.get("how_revised"):
            lines.append(f"- **完整修改思路**：{p['how_revised']}")
        if p.get("tradeoff_cost"):
            lines.append(f"- **修改代价与权衡**：{p['tradeoff_cost']}")
        if p.get("guard_conditions"):
            lines.append(f"- **不可动科学条件**：{'；'.join(p['guard_conditions'])}")
        ex_list = [exemplars_map[eid] for eid in (p.get("exemplar_ids") or []) if eid in exemplars_map]
        if ex_list:
            lines.append(
                "- **参考顶会原论文范例**："
                + "；".join(f"{ex['id']}《{ex['title']}》({ex['venue']}): {ex['transferable_move']}" for ex in ex_list)
            )
        sem = sem_map.get(p.get("id"))
        if sem:
            score_bits = []
            if sem.get("overall_edit_score") is not None:
                score_bits.append(f"综合 {sem['overall_edit_score']}/10")
            if sem.get("scientific_fidelity_score") is not None:
                score_bits.append(f"保真 {sem['scientific_fidelity_score']}")
            if sem.get("curiosity_and_pull_score") is not None:
                score_bits.append(f"好奇心 {sem['curiosity_and_pull_score']}")
            if sem.get("coherence_fit_score") is not None:
                score_bits.append(f"连贯 {sem['coherence_fit_score']}")
            if sem.get("voice_naturalness_score") is not None:
                score_bits.append(f"自然度 {sem['voice_naturalness_score']}")
            score_str = f"（{' · '.join(score_bits)}）" if score_bits else ""
            lines.append(f"- **独立上下文逐条评审 (`{sem.get('verdict')}`){score_str}**：{sem.get('explanation', '')}")

        if orig_text:
            lines.append("")
            lines.append("**原稿片段：**")
            lines.append("```latex" if proj["format"] == "latex" else "```text")
            lines.append(orig_text)
            lines.append("```")
        if rev_text and rev_text != orig_text and p.get("kind") not in ("keep", "scientific_gap"):
            lines.append("")
            lines.append("**修改后片段：**")
            lines.append("```latex" if proj["format"] == "latex" else "```text")
            lines.append(rev_text)
            lines.append("```")
        lines.append("")

    lines.append("---")
    lines.append("## 四、给 ChatGPT / Codex / Gemini 审阅讨论修改前后优势的引导指令")
    lines.append("你可以将本压缩包（或本 Markdown + `original_manuscript/` + `revised_manuscript/` + `per_edit_independent_scores.json`）直接发给 ChatGPT、Codex、Gemini 或合作者，并附上以下问题：")
    lines.append("1. **逐条对比改前 vs 改后优势**：哪些修改真正提升了科学好奇心、公式主次清晰度、配图可读性或跨节连贯性？")
    lines.append("2. **独立打分与分歧核查**：对独立上下文评分低于 8 分或存在双 Harness 分歧的条目，应保留原稿、微调改写还是彻底回退？")
    lines.append("3. **科学严谨一票否决**：是否有任何一处改写无意间扩大/收窄了定理假设、改变了量词顺序、破坏了指代（如 `such a concept`）或引入了 AI 助教腔？")
    lines.append("4. **遗漏缺口**：原稿是否还存在尚未指出的论证漏洞、图表数据偏差或文献风险？")
    lines.append("")
    return "\n".join(lines)


def render_diagnosis_plan_markdown(
    state_dict: dict[str, Any],
    analysis: dict[str, Any] | None = None,
    plan: dict[str, Any] | None = None,
    citation_audit: dict[str, Any] | None = None,
) -> str:
    """Render Gate-1 pre-edit diagnosis & approval plan markdown (NO manuscript edits applied yet)."""
    proj = state_dict["project"]
    proposals = state_dict.get("proposals", [])
    issues = (plan or {}).get("issues") or []
    lines: list[str] = [
        f"# Paper Studio · 修改前全量问题诊断与审批清单：{proj['name']}",
        "",
        "> **当前阶段：Gate 1（仅诊断与列问题，尚未修改论文正文）**。",
        "> 请审阅下方全部问题与拟修改方向（可直接在对话中审批，或编辑 `01_APPROVAL_PLAN.json` 的 `approved` 字段后交回执行优化）。",
        "",
        f"- **项目名称**：`{proj['name']}` | **格式**：`{proj['format']}` | **入口文件**：`{proj['entrypoint']}`",
        f"- **已检出问题 / 待审批项**：`{len(issues) or len(proposals)}` 项",
        "",
    ]
    if plan and plan.get("executive_summary_zh"):
        lines.append("## 一、全稿 360° 诊断总览（协作复核）")
        if plan.get("collaboration_mode"):
            mode_zh = "双 Harness 双模型协作" if plan["collaboration_mode"] == "dual_harness_two_model" else "单 Harness 双独立会话协作"
            lines.append(
                f"- **诊断协作模式**：`{mode_zh}`（初审 `{plan.get('diagnostician_harness', '')}` ↔ 复核 `{plan.get('peer_reviewer_harness', '')}`）"
            )
        lines.append(plan["executive_summary_zh"])
        if plan.get("peer_review_summary_zh"):
            lines.append(f"- **独立复核意见**：{plan['peer_review_summary_zh']}")
        if plan.get("peer_disagreements_zh"):
            lines.append("- **双方分歧（供您审批拍板）**：")
            for dg in plan["peer_disagreements_zh"]:
                lines.append(f"  - {dg}")
        lines.append("")
    bpa = (analysis or {}).get("best_paper_audit") or {}
    if bpa.get("summary_zh"):
        lines.append("## 二、对标顶级 Best Paper 标准的结构与好奇心体检")
        lines.append(bpa["summary_zh"])
        lines.append("")
    if citation_audit:
        lines.append("## 三、参考文献初步核查")
        lines.append(
            f"- BibTeX `{citation_audit.get('total_bib_entries', 0)}` 条 | 正文引用 `{citation_audit.get('total_cited_keys', 0)}` 条 | "
            f"未定义键 `{len(citation_audit.get('undefined_keys', []))}` | 疑似问题 `{citation_audit.get('mismatch_count', 0) + citation_audit.get('suspect_hallucination_count', 0)}`"
        )
        lines.append("")

    lines.append("## 四、逐项问题清单与拟修改方向（请逐条勾选同意 / 跳过）")
    lines.append("")
    if issues:
        for idx, it in enumerate(issues, 1):
            lines.append(f"### [{it.get('issue_id', f'ISS-{idx:02d}')}] ({it.get('severity', 'medium').upper()} · {it.get('issue_dimension', '')}) {it.get('title', '')}")
            lines.append(f"- **所在章节**：{it.get('section_title') or '未标注'}")
            lines.append(f"- **问题诊断**：{it.get('why_problem_zh', '')}")
            lines.append(f"- **拟优化方向（待您同意后执行）**：{it.get('proposed_direction_zh', '')}")
            if it.get("guard_conditions"):
                lines.append(f"- **不可动科学边界**：{'；'.join(it['guard_conditions'])}")
            if it.get("target_quote"):
                lines.append(f"- **原稿定位摘录**：`{it['target_quote'][:240]}`")
            lines.append("")
    else:
        for idx, p in enumerate(proposals, 1):
            lines.append(f"### [ISS-{idx:02d}] ({p.get('severity', 'medium').upper()} · {p.get('issue_dimension', p.get('category', ''))}) {p.get('title', '')}")
            lines.append(f"- **所在章节**：{p.get('section_title') or '未标注'}")
            lines.append(f"- **问题诊断**：{p.get('why_hard_to_read', '')}")
            lines.append(f"- **拟优化方向**：{p.get('how_revised', '')}")
            if p.get("guard_conditions"):
                lines.append(f"- **不可动科学边界**：{'；'.join(p['guard_conditions'])}")
            lines.append("")

    lines.append("---")
    lines.append("## 五、审批回复方式")
    lines.append("1. 回复 **“同意全部，开始优化”** —— 按上述全部问题执行全稿连贯优化；")
    lines.append("2. 回复 **“同意优化，但跳过 ISS-04、ISS-09，并加强 Section 2 公式直觉”** —— 按定制清单执行；")
    lines.append("3. 可先将本审批包发给 ChatGPT / Codex / Gemini 讨论优先级后再确认开工。")
    lines.append("")
    return "\n".join(lines)


def render_standalone_html_report(
    state_dict: dict[str, Any],
    merged_dict: dict[str, Any] | None = None,
    analysis: dict[str, Any] | None = None,
) -> str:
    """Generate a self-contained, zero-network HTML audit report for archival/sharing."""
    _ = merged_dict
    proj = state_dict["project"]
    proposals = state_dict.get("proposals", [])
    val = state_dict.get("validation") or {}
    esc = html.escape

    rows = []
    for i, p in enumerate(proposals, 1):
        status_badge = p.get("status", "pending")
        guard_badge = p.get("guard_status", "UNVERIFIED")
        orig_hint = ""
        if p.get("source_anchors"):
            orig_hint = f"L{p['source_anchors'][0].get('line_start', '?')}"
        rev = ""
        ops = p.get("custom_ops") or p.get("suggested_ops") or []
        if ops:
            rev = ops[0].get("new_text", "")
        rows.append(
            f"<div class='card'>"
            f"<div class='meta'><strong>#{i:02d} {esc(p.get('title') or p.get('category') or 'Proposal')}</strong>"
            f"<span>{esc(p.get('kind', ''))} · {esc(orig_hint)} · 决定: <b>{esc(status_badge)}</b> · 科学守卫: <b>{esc(guard_badge)}</b></span></div>"
            f"<p><b>哪里难读：</b>{esc(p.get('why_hard_to_read', ''))}</p>"
            f"<p><b>读者误解：</b>{esc(p.get('reader_misconception', ''))}</p>"
            f"<p><b>修改方案：</b>{esc(p.get('how_revised', ''))}</p>"
            f"<p><b>不可丢失条件：</b>{esc('；'.join(p.get('guard_conditions') or []))}</p>"
            f"<pre>{esc(rev)}</pre>"
            f"</div>"
        )

    narrative_html = ""
    if analysis and analysis.get("narrative"):
        nar = analysis["narrative"]
        retell = "".join(f"<li>{esc(s)}</li>" for s in nar.get("lunch_retell_three_sentences", []))
        narrative_html = (
            f"<section><h2>叙事与午饭三句话复述（来源：{esc(nar.get('evidence_source', 'computed'))}）</h2>"
            f"<p><b>核心科学问题：</b>{esc(nar.get('core_scientific_question', ''))}</p>"
            f"<p>{esc(nar.get('reader_journey_summary', ''))}</p>"
            f"{'<ol>' + retell + '</ol>' if retell else ''}"
            f"<p><b>回实验室的新问题：</b>{esc(nar.get('next_day_lab_question', ''))}</p></section>"
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>Paper Studio 审阅报告 — {esc(proj['name'])}</title>
<style>
  body {{ font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; max-width: 980px; margin: 28px auto; padding: 0 20px; color: #1c2430; background: #f8f9fb; line-height: 1.65; }}
  h1 {{ font-size: 24px; margin-bottom: 4px; }}
  .sub {{ color: #5b6676; font-size: 13px; margin-bottom: 20px; }}
  section {{ background: #fff; border: 1px solid #dde3ec; border-radius: 10px; padding: 16px 20px; margin-bottom: 16px; }}
  .card {{ background: #fff; border: 1px solid #dde3ec; border-left: 4px solid #2a63b8; border-radius: 8px; padding: 14px 18px; margin-bottom: 12px; }}
  .meta {{ display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px solid #eef1f6; padding-bottom: 8px; margin-bottom: 8px; font-size: 13px; }}
  pre {{ background: #f4f6fa; padding: 10px 12px; border-radius: 6px; white-space: pre-wrap; word-break: break-word; font-size: 13px; }}
</style>
</head>
<body>
  <h1>Paper Studio 科学审阅与改稿报告：{esc(proj['name'])}</h1>
  <div class="sub">版本 v{proj['version']} · 格式 {esc(proj['format'])} · 入口 {esc(proj['entrypoint'])} · 科学守卫总状态: {esc(val.get('status', 'N/A'))} · 共 {len(proposals)} 条批注</div>
  {narrative_html}
  <section><h2>逐项批注与决定</h2>{''.join(rows) if rows else '<p>暂无批注。</p>'}</section>
</body>
</html>"""


def create_app(
    service: PaperStudioService | None = None,
    workspace_root: Path | None = None,
    initial_project_dirs: list[Path] | None = None,
) -> FastAPI:
    app = FastAPI(title="Paper Studio Local Server", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8765", "http://localhost:8765"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    svc = service or PaperStudioService()
    corpus = ExemplarCorpus()
    pipeline = PaperAnalysisPipeline(corpus=corpus)
    work_dir = Path(workspace_root) if workspace_root else (Path.home() / ".paperstudio" / "workspaces")
    work_dir.mkdir(parents=True, exist_ok=True)

    # Registry of known projects across restarts
    registry_file = work_dir / "projects_registry.json"

    def _load_registry() -> list[str]:
        if registry_file.is_file():
            try:
                data = json.loads(registry_file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return [str(x) for x in data]
            except Exception:
                pass
        return []

    def _save_registry(paths: list[str]) -> None:
        unique = list(dict.fromkeys(paths))
        registry_file.write_text(json.dumps(unique, ensure_ascii=False, indent=2), encoding="utf-8")

    known_projects: dict[str, str] = {}  # project_id -> project_dir

    def _register_project(project_id: str, project_dir: str) -> None:
        known_projects[project_id] = project_dir
        paths = _load_registry()
        if project_dir not in paths:
            paths.insert(0, project_dir)
            _save_registry(paths[:40])

    # Auto-load registered or initial projects
    preload_dirs = [str(p) for p in (initial_project_dirs or [])] + _load_registry()
    for pdir in dict.fromkeys(preload_dirs):
        if Path(pdir).is_dir() and (Path(pdir) / "project.sqlite3").is_file():
            try:
                proj = svc.load_project(pdir)
                known_projects[proj.id] = proj.project_dir
            except Exception:
                continue

    def _ensure_loaded(project_id: str) -> None:
        try:
            svc.get_state(project_id)
            return
        except Exception:
            pass
        pdir = known_projects.get(project_id)
        if pdir and Path(pdir).is_dir():
            svc.load_project(pdir)
            return
        raise HTTPException(status_code=404, detail=f"未找到项目: {project_id}")

    # ------------------------------------------------------------------
    # System & Environment
    # ------------------------------------------------------------------

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "environment": _detect_environment(),
            "corpus_stats": corpus.stats(),
            "profiles": {
                "types": {k: v["label"] for k, v in EDITORIAL_PROFILES["types"].items()},
                "domains": {k: v["label"] for k, v in EDITORIAL_PROFILES["domains"].items()},
                "venues": list(EDITORIAL_PROFILES["venues"].keys()),
            },
        }

    # ------------------------------------------------------------------
    # Projects: List, Open Local Path, Upload File/ZIP, Load Existing
    # ------------------------------------------------------------------

    @app.get("/api/projects")
    def list_projects() -> dict[str, Any]:
        items = []
        for pid, pdir in list(known_projects.items()):
            try:
                st = svc.get_state(pid)
                items.append({
                    "id": st.project.id,
                    "name": st.project.name,
                    "format": st.project.format,
                    "entrypoint": st.project.entrypoint,
                    "project_dir": st.project.project_dir,
                    "version": st.project.version,
                    "proposals_count": len(st.proposals),
                    "claims_count": len(st.claims),
                    "updated_at": st.project.updated_at.isoformat(),
                })
            except Exception:
                continue
        return {"projects": items}

    @app.post("/api/projects/open")
    def open_project(req: OpenProjectReq) -> dict[str, Any]:
        src = Path(req.path).expanduser()
        if not src.exists():
            raise HTTPException(status_code=400, detail=f"源文件不存在: {src}")
        pdir = Path(req.project_dir) if req.project_dir else (work_dir / f"{src.stem}_{abs(hash(str(src.resolve()))) % 100000}.paperproject")
        comp_pdf = Path(req.companion_pdf).expanduser() if req.companion_pdf else _find_companion_pdf(src)
        try:
            open_kwargs: dict[str, Any] = {
                "project_dir": pdir,
                "compare_path": req.compare_path,
                "name": req.name,
            }
            if comp_pdf and comp_pdf.is_file() and hasattr(svc, "attach_pdf"):
                open_kwargs["companion_pdf"] = comp_pdf
            proj = svc.open_project(src, **open_kwargs)
            _register_project(proj.id, proj.project_dir)
            st = svc.get_state(proj.id)
            return {
                "project": proj.model_dump(mode="json"),
                "metrics": compute_document_metrics(st.nodes),
                "warnings": st.warnings,
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/load")
    def load_project(req: LoadProjectReq) -> dict[str, Any]:
        pdir = Path(req.project_dir).expanduser()
        if not pdir.is_dir():
            raise HTTPException(status_code=400, detail=f"项目目录不存在: {pdir}")
        try:
            proj = svc.load_project(pdir)
            _register_project(proj.id, proj.project_dir)
            st = svc.get_state(proj.id)
            return {
                "project": proj.model_dump(mode="json"),
                "metrics": compute_document_metrics(st.nodes),
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/upload")
    async def upload_project(
        file: UploadFile = File(...),
        compare_file: UploadFile | None = File(None),
        companion_pdf: UploadFile | None = File(None),
        name: str | None = Form(None),
        entrypoint: str | None = Form(None),
    ) -> dict[str, Any]:
        """Upload a .tex, .md, .txt, .pdf, or multi-file LaTeX .zip directly in browser."""
        filename = Path(file.filename or "manuscript.md").name
        suffix = Path(filename).suffix.lower()
        if suffix not in (".tex", ".md", ".txt", ".pdf", ".zip"):
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {suffix} (expected .tex/.md/.txt/.pdf/.zip)")

        staging = Path(tempfile.mkdtemp(prefix="paperstudio-upload-", dir=str(work_dir)))
        saved_path = staging / filename
        saved_path.write_bytes(await file.read())

        compare_saved = None
        if compare_file is not None and compare_file.filename:
            compare_saved = staging / ("compare_" + Path(compare_file.filename).name)
            compare_saved.write_bytes(await compare_file.read())

        companion_saved = None
        if companion_pdf is not None and companion_pdf.filename:
            companion_saved = staging / ("companion_" + Path(companion_pdf.filename).name)
            companion_saved.write_bytes(await companion_pdf.read())

        entry_path = saved_path
        if suffix == ".zip":
            extract_dir = staging / "unpacked"
            extract_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(saved_path, "r") as zf:
                for member in zf.infolist():
                    dest = (extract_dir / member.filename).resolve()
                    if not str(dest).startswith(str(extract_dir.resolve())):
                        raise HTTPException(status_code=400, detail="ZIP archive contains illegal path traversal")
                zf.extractall(extract_dir)
            try:
                entry_path = _find_tex_entrypoint(extract_dir, preferred=entrypoint)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            if companion_saved is None:
                zip_pdfs = sorted(extract_dir.rglob("*.pdf"))
                if len(zip_pdfs) == 1:
                    companion_saved = zip_pdfs[0]

        proj_name = (name or Path(filename).stem).strip() or "Untitled"
        pdir = work_dir / f"{proj_name}_{staging.name.split('-')[-1]}.paperproject"
        try:
            open_kwargs: dict[str, Any] = {
                "project_dir": pdir,
                "compare_path": compare_saved,
                "name": proj_name,
            }
            if companion_saved and companion_saved.is_file() and hasattr(svc, "attach_pdf"):
                open_kwargs["companion_pdf"] = companion_saved
            proj = svc.open_project(entry_path, **open_kwargs)
            _register_project(proj.id, proj.project_dir)
            st = svc.get_state(proj.id)
            return {
                "project": proj.model_dump(mode="json"),
                "metrics": compute_document_metrics(st.nodes),
                "warnings": st.warnings,
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/attach-pdf")
    async def attach_pdf_upload(
        project_id: str,
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        """Attach an original compiled PDF to any open project & map all proposals to sentence-level red boxes."""
        _ensure_loaded(project_id)
        if not hasattr(svc, "attach_pdf"):
            raise HTTPException(status_code=501, detail="当前核心服务尚未启用原版 PDF 绑定能力")
        filename = Path(file.filename or "original.pdf").name
        if Path(filename).suffix.lower() != ".pdf":
            raise HTTPException(status_code=400, detail="请上传 .pdf 格式的原版论文文件")
        staging = Path(tempfile.mkdtemp(prefix="paperstudio-pdf-", dir=str(work_dir)))
        saved = staging / filename
        saved.write_bytes(await file.read())
        try:
            st = svc.attach_pdf(project_id, saved)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/attach-pdf-path")
    def attach_pdf_by_path(project_id: str, req: AttachPdfReq) -> dict[str, Any]:
        """Attach a local compiled PDF path to an open project."""
        _ensure_loaded(project_id)
        pdf_p = Path(req.path).expanduser()
        if not pdf_p.is_file():
            raise HTTPException(status_code=400, detail=f"PDF 文件不存在: {pdf_p}")
        try:
            st = svc.attach_pdf(project_id, pdf_p)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # ------------------------------------------------------------------
    # State, Merged View, PDF Page Streaming
    # ------------------------------------------------------------------

    @app.get("/api/projects/{project_id}/state")
    def get_project_state(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        analysis = PaperAnalysisPipeline.load_analysis_artifact(st.project.project_dir)
        metrics = compute_document_metrics(st.nodes)

        # Hydrate referenced exemplars for instant Inspector rendering
        ex_ids = set()
        for p in st.proposals:
            ex_ids.update(p.exemplar_ids)
        exemplars_map = {}
        for eid in ex_ids:
            rec = corpus.get(eid)
            if rec:
                exemplars_map[eid] = rec.model_dump(mode="json")

        # Detect rendered PDF pages (prefer structured state.pdf_pages with exact page/dimensions!)
        render_dir = Path(st.project.project_dir) / "artifacts" / "render"
        pdf_pages: dict[str, list[dict[str, Any]]] = {"before": [], "after": []}
        state_pdf_pages = getattr(st, "pdf_pages", []) or []
        if state_pdf_pages:
            v_tag = st.project.version
            for meta in sorted(state_pdf_pages, key=lambda x: (x.side, x.page)):
                side = "after" if meta.side == "after" else "before"
                pdf_pages[side].append({
                    "page": meta.page,
                    "width": meta.width,
                    "height": meta.height,
                    "filename": meta.image_filename,
                    "url": f"/api/projects/{project_id}/render/{meta.image_filename}?v={v_tag}",
                })
        elif render_dir.is_dir():
            v_tag = st.project.version
            for idx_img, img in enumerate(sorted(render_dir.glob("*")), 1):
                if img.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    side = "after" if "after" in img.stem.lower() or "compare" in img.stem.lower() else "before"
                    pdf_pages[side].append({
                        "page": idx_img,
                        "width": 612,
                        "height": 792,
                        "filename": img.name,
                        "url": f"/api/projects/{project_id}/render/{img.name}?v={v_tag}",
                    })

        citation_audit_dict: dict[str, Any] | None = None
        try:
            from paperstudio.citation.verifier import load_citation_audit, verify_project_citations

            cached_cit = load_citation_audit(Path(st.project.project_dir))
            if cached_cit is None:
                cached_cit = verify_project_citations(st, online=False)
            citation_audit_dict = cached_cit.model_dump(mode="json")
        except Exception:
            citation_audit_dict = None

        best_paper_audit_dict: dict[str, Any] | None = None
        mv_prev_for_audit = None
        try:
            mv_prev_for_audit = svc.get_merged_view(project_id, mode="preview")
        except Exception:
            mv_prev_for_audit = None
        try:
            from paperstudio.editorial.best_paper_audit import audit_against_best_paper_standard

            p_type = (
                ((analysis or {}).get("narrative") or {}).get("detected_paper_type")
                or "overall"
            )
            p_dom = (
                ((analysis or {}).get("narrative") or {}).get("detected_domain")
                or ""
            )
            pdf_dir = Path(st.project.project_dir) / "artifacts" / "pdf"
            before_pdf = next((p for p in (pdf_dir / "before.pdf", pdf_dir / "original.pdf") if p.is_file()), None)
            after_pdf = next(
                (
                    p
                    for p in (
                        pdf_dir / "revised.pdf",
                        pdf_dir / "after_preview.pdf",
                        pdf_dir / "after_accepted.pdf",
                    )
                    if p.is_file()
                ),
                None,
            )
            revised_nodes = None
            if mv_prev_for_audit and st.proposals:
                by_id = {b.node_id: b.text for b in mv_prev_for_audit.blocks}
                revised_nodes = [n.model_copy(update={"text": by_id.get(n.id, n.text)}) for n in st.nodes]
            best_paper_audit_dict = audit_against_best_paper_standard(
                st.nodes,
                paper_type=p_type,
                domain=p_dom,
                pdf_path=before_pdf,
                revised_nodes=revised_nodes,
                revised_pdf_path=after_pdf,
            )
        except Exception:
            best_paper_audit_dict = (analysis or {}).get("best_paper_audit")

        coherence_audit_dict: dict[str, Any] | None = None
        try:
            from paperstudio.editorial.coherence import audit_merged_manuscript_coherence, build_coherence_charter

            mv_prev = mv_prev_for_audit or svc.get_merged_view(project_id, mode="preview")
            charter = build_coherence_charter(st.nodes, (analysis or {}).get("narrative"), best_paper_audit_dict)
            coherence_audit_dict = audit_merged_manuscript_coherence(
                st.nodes, mv_prev, st.proposals, st.dependencies, charter=charter
            )
            saved_coh = (analysis or {}).get("coherence_audit")
            if isinstance(saved_coh, dict):
                if saved_coh.get("ai_thread_audits"):
                    coherence_audit_dict["ai_thread_audits"] = saved_coh["ai_thread_audits"]
                    coherence_audit_dict["evidence_source"] = "hybrid"
                if saved_coh.get("stitch_proposals_added"):
                    coherence_audit_dict["stitch_proposals_added"] = saved_coh["stitch_proposals_added"]
        except Exception:
            coherence_audit_dict = (analysis or {}).get("coherence_audit")

        blind_report_dict: dict[str, Any] | None = None
        try:
            from paperstudio.eval.blind_lab import load_blind_review_report

            blind_report_dict = load_blind_review_report(Path(st.project.project_dir))
        except Exception:
            blind_report_dict = None

        diagnosis_plan_dict = PaperAnalysisPipeline.load_diagnosis_plan(st.project.project_dir)
        per_edit_scores_dict = PaperAnalysisPipeline.load_per_edit_scores(st.project.project_dir)

        return {
            "state": st.model_dump(mode="json"),
            "metrics": metrics,
            "analysis": analysis,
            "best_paper_audit": best_paper_audit_dict,
            "coherence_audit": coherence_audit_dict,
            "blind_review_report": blind_report_dict,
            "diagnosis_plan": diagnosis_plan_dict,
            "per_edit_scores": per_edit_scores_dict,
            "citation_audit": citation_audit_dict,
            "exemplars": exemplars_map,
            "pdf_renders": pdf_pages,
            "latex_macros": _extract_latex_macros(st),
        }

    @app.get("/api/projects/{project_id}/merged")
    def get_merged(
        project_id: str,
        mode: Literal["accepted", "preview"] = "preview",
        shared_policy: Literal["reject", "all_occurrences"] = "reject",
    ) -> dict[str, Any]:
        _ensure_loaded(project_id)
        mv = svc.get_merged_view(project_id, mode=mode, shared_policy=shared_policy)
        return mv.model_dump(mode="json")

    @app.get("/api/projects/{project_id}/render/{filename}")
    def get_rendered_image(project_id: str, filename: str) -> Response:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        safe_name = Path(filename).name
        target = Path(st.project.project_dir) / "artifacts" / "render" / safe_name
        if not target.is_file():
            raise HTTPException(status_code=404, detail="渲染页面不存在")
        ext = target.suffix.lower()
        media = "image/png" if ext == ".png" else "image/jpeg" if ext in (".jpg", ".jpeg") else "image/webp"
        raw = target.read_bytes()
        return Response(content=raw, media_type=media, headers={"Cache-Control": "no-store"})

    @app.post("/api/projects/{project_id}/compile-pdf")
    def compile_preview_pdf(
        project_id: str,
        mode: Literal["preview", "accepted"] = "preview",
        shared_policy: Literal["reject", "all_occurrences"] = "reject",
    ) -> dict[str, Any]:
        """Compile 1:1 Original & Revised LaTeX PDFs and map all proposals to bilateral sentence boxes."""
        _ensure_loaded(project_id)
        if not hasattr(svc, "compile_preview_pdf"):
            raise HTTPException(status_code=501, detail="当前核心服务尚未启用 1:1 双 PDF 实时编译能力")
        try:
            st, status, log = svc.compile_preview_pdf(
                project_id,
                mode=mode,
                shared_policy=shared_policy,
            )
            return {
                "status": status,
                "log": log[-2000:] if log else "",
                "state": st.model_dump(mode="json"),
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    # ------------------------------------------------------------------
    # Provider Consent & Real 7-Stage Analysis (Sync + SSE Streaming)
    # ------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/consent")
    def record_consent(project_id: str, req: ConsentReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        cfg = AnalysisConfig(
            provider=req.provider,
            model=req.model,
            base_url=req.base_url,
            api_key=req.api_key,
            consent_granted=req.granted,
        )
        provider = build_provider_from_config(cfg)
        gw = ProviderGateway(st.project.project_dir)
        consent = gw.set_consent(provider, req.granted)
        return {
            "consent": consent.model_dump(mode="json"),
            "disclosure": provider.disclosure,
            "tier": provider.tier,
            "endpoint": provider.endpoint,
        }

    def _enforce_offline_privacy(cfg: AnalysisConfig) -> AnalysisConfig:
        """Hard privacy boundary: offline mode can NEVER invoke an external peer harness."""
        if cfg.provider == "offline":
            return cfg.model_copy(update={"peer_provider": "none", "peer_model": "", "review_harness_mode": "single_harness"})
        return cfg

    @app.post("/api/projects/{project_id}/analyze")
    def analyze_project(project_id: str, cfg: AnalysisConfig) -> dict[str, Any]:
        _ensure_loaded(project_id)
        safe_cfg = _enforce_offline_privacy(cfg)
        try:
            outcome = pipeline.run(svc, project_id, safe_cfg)
            return outcome.model_dump(mode="json")
        except ConsentRequired as exc:
            raise HTTPException(
                status_code=403,
                detail={"code": "consent_required", "disclosure": str(exc)},
            )
        except ProviderError as exc:
            raise HTTPException(
                status_code=502,
                detail={"code": "provider_error", "message": str(exc)},
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/diagnose")
    def diagnose_project(project_id: str, cfg: AnalysisConfig) -> dict[str, Any]:
        """Explicit Gate-1 Diagnosis-Only endpoint (lists macro + micro issues for approval BEFORE editing)."""
        _ensure_loaded(project_id)
        safe_cfg = _enforce_offline_privacy(cfg).model_copy(update={"workflow_stage": "diagnose_only"})
        try:
            outcome = pipeline.run(svc, project_id, safe_cfg)
            return outcome.model_dump(mode="json")
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)})
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "provider_error", "message": str(exc)})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.put("/api/projects/{project_id}/diagnosis-plan")
    def update_diagnosis_plan(project_id: str, req: UpdateDiagnosisPlanReq) -> dict[str, Any]:
        """Save user's Gate-1 issue approval selections directly from Web Studio."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        pdir = Path(st.project.project_dir)
        plan_path = pdir / "artifacts" / "analysis" / "diagnosis_plan.json"
        plan = PaperAnalysisPipeline.load_diagnosis_plan(pdir) or {
            "workflow_stage": "diagnose_only",
            "approval_status": "approved_by_user",
            "issues": [],
        }
        if req.issues is not None:
            plan["issues"] = req.issues
        if req.approved_issue_ids is not None:
            allowed = set(req.approved_issue_ids)
            for it in plan.get("issues", []):
                if isinstance(it, dict):
                    iid = str(it.get("issue_id", ""))
                    it["approved"] = iid in allowed
                    it["status"] = "approved" if it["approved"] else "skipped"
        plan["approval_status"] = "approved_by_user"
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"diagnosis_plan": plan}

    @app.post("/api/projects/{project_id}/diagnosis-plan/import")
    async def import_diagnosis_plan(project_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        """Import an externally discussed & approved `01_APPROVAL_PLAN.json` into the current project."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        raw = await file.read()
        try:
            plan = json.loads(raw.decode("utf-8"))
            if not isinstance(plan, dict) or not isinstance(plan.get("issues"), list):
                raise ValueError("Invalid diagnosis plan JSON: missing 'issues' list")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid approval plan JSON: {exc}")
        plan["approval_status"] = "approved_by_user"
        pdir = Path(st.project.project_dir)
        plan_path = pdir / "artifacts" / "analysis" / "diagnosis_plan.json"
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"diagnosis_plan": plan}

    @app.post("/api/projects/{project_id}/score-edits")
    def score_edits_route(project_id: str, cfg: AnalysisConfig) -> dict[str, Any]:
        """Trigger Gate-3 independent per-edit scoring (1 or 2 harnesses) directly from Web Studio."""
        _ensure_loaded(project_id)
        safe_cfg = _enforce_offline_privacy(cfg)
        if safe_cfg.provider == "offline":
            raise HTTPException(status_code=400, detail="Independent per-edit scoring requires an LLM provider (not offline).")
        try:
            scores = pipeline.score_edits_independently(svc, project_id, safe_cfg)
            return {"per_edit_scores": scores}
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)})
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "provider_error", "message": str(exc)})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/analyze/stream")
    async def analyze_project_stream(project_id: str, cfg: AnalysisConfig) -> StreamingResponse:
        _ensure_loaded(project_id)
        safe_cfg = _enforce_offline_privacy(cfg)
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def on_prog(stage: str, message: str, pct: int) -> None:
            loop.call_soon_threadsafe(
                queue.put_nowait, {"event": "progress", "stage": stage, "message": message, "percent": pct}
            )

        def worker() -> None:
            try:
                outcome = pipeline.run(svc, project_id, safe_cfg, on_progress=on_prog)
                loop.call_soon_threadsafe(
                    queue.put_nowait, {"event": "complete", "outcome": outcome.model_dump(mode="json")}
                )
            except ConsentRequired as exc:
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {"event": "error", "code": "consent_required", "message": str(exc)},
                )
            except Exception as exc:
                loop.call_soon_threadsafe(
                    queue.put_nowait,
                    {"event": "error", "code": "analysis_failed", "message": str(exc)},
                )
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        asyncio.create_task(asyncio.to_thread(worker))

        async def event_gen():
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"

        return StreamingResponse(event_gen(), media_type="text/event-stream")

    # ------------------------------------------------------------------
    # Review Decisions, Custom Edit, Reset, Regenerate, Undo/Redo, Restore
    # ------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/proposals/batch-decide")
    def batch_decide_proposals_route(project_id: str, req: BatchDecideReq) -> dict[str, Any]:
        """Batch accept/reject/defer proposals (including one-click 'Accept all PASS actionable edits')."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        decisions = dict(req.decisions)
        if req.accept_all_pass:
            for p in st.proposals:
                if p.kind in ("keep", "scientific_gap") or not (p.suggested_ops or p.custom_ops):
                    continue
                if p.status != "pending":
                    continue
                has_block = any(c.status == "BLOCK" for c in (p.guard_checks or []))
                if not has_block:
                    decisions[p.id] = "accept"
        if not decisions:
            return {"state": st.model_dump(mode="json"), "updated_count": 0}
        try:
            if hasattr(svc, "batch_decide_proposals"):
                new_st = svc.batch_decide_proposals(project_id, decisions, expected_version=req.expected_version)
            else:
                new_st = st
                for pid, dec in decisions.items():
                    new_st = svc.decide_proposal(project_id, pid, dec)
            return {"state": new_st.model_dump(mode="json"), "updated_count": len(decisions)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/reading-status")
    def set_reading_status_route(project_id: str, proposal_id: str, req: ReadingStatusReq) -> dict[str, Any]:
        """Persist researcher reading progress ('unread' | 'reviewed' | 'question' | 'discuss_external')."""
        _ensure_loaded(project_id)
        try:
            if hasattr(svc, "set_reading_status"):
                st = svc.set_reading_status(project_id, proposal_id, req.reading_status)
                return {"state": st.model_dump(mode="json")}
            # Graceful fallback persisted in project artifact sidecar if service method not yet registered
            st = svc.get_state(project_id)
            rs_path = Path(st.project.project_dir) / "artifacts" / "analysis" / "reading_status.json"
            rs_path.parent.mkdir(parents=True, exist_ok=True)
            rs_map = json.loads(rs_path.read_text(encoding="utf-8")) if rs_path.is_file() else {}
            rs_map[proposal_id] = req.reading_status
            rs_path.write_text(json.dumps(rs_map, ensure_ascii=False, indent=2), encoding="utf-8")
            return {"state": st.model_dump(mode="json"), "reading_status_map": rs_map}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/sync-source")
    async def sync_external_source_route(
        project_id: str,
        file: UploadFile = File(...),
        relative_path: str | None = Form(None),
    ) -> dict[str, Any]:
        """Re-sync an externally edited .tex/.md file back into the SAME project (no orphan projects!)."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        raw_bytes = await file.read()
        target_rel = (relative_path or st.project.entrypoint).replace("\\", "/").lstrip("/")
        if hasattr(svc, "sync_external_source"):
            try:
                new_st = svc.sync_external_source(project_id, {target_rel: raw_bytes})
                return {"state": new_st.model_dump(mode="json"), "synced_path": target_rel}
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc))
        raise HTTPException(status_code=501, detail="External source sync requires core service v7.0")

    @app.get("/api/projects/{project_id}/export-preflight")
    def export_preflight(project_id: str) -> dict[str, Any]:
        """Return exact accepted/pending/blocked counts BEFORE export so users never silently export 0 edits."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        actionable = [p for p in st.proposals if p.kind not in ("keep", "scientific_gap") and (p.suggested_ops or p.custom_ops)]
        accepted = [p for p in actionable if p.status in ("accept", "custom")]
        pending = [p for p in actionable if p.status == "pending"]
        rejected = [p for p in actionable if p.status == "reject"]
        deferred = [p for p in actionable if p.status == "deferred"]
        blocked_accepted = [p for p in accepted if any(c.status == "BLOCK" for c in (p.guard_checks or []))]
        return {
            "total_proposals": len(st.proposals),
            "actionable_count": len(actionable),
            "accepted_count": len(accepted),
            "pending_count": len(pending),
            "rejected_count": len(rejected),
            "deferred_count": len(deferred),
            "blocked_accepted_count": len(blocked_accepted),
            "has_changes": len(accepted) > 0,
            "validation_status": st.validation.status if st.validation else "PASS",
        }

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/decide")
    def decide(project_id: str, proposal_id: str, req: DecideReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.decide_proposal(
                project_id,
                proposal_id,
                req.decision,
                expected_version=req.expected_version,
                accept_dependencies=req.accept_dependencies,
            )
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/edit")
    def edit_proposal(project_id: str, proposal_id: str, req: EditProposalReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.edit_proposal(
                project_id, proposal_id, new_text=req.new_text, expected_version=req.expected_version
            )
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/reset")
    def reset_proposal(project_id: str, proposal_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.reset_proposal(project_id, proposal_id)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/acknowledge")
    def acknowledge_proposal(project_id: str, proposal_id: str, req: AcknowledgeReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.acknowledge_proposal(
                project_id,
                proposal_id,
                req.reason,
                codes=req.codes,
                expected_version=req.expected_version,
            )
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/regenerate")
    def regenerate_proposal(project_id: str, proposal_id: str, req: RegenerateReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = pipeline.regenerate_single(svc, project_id, proposal_id, req.instruction, req.config)
            return {"state": st.model_dump(mode="json")}
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/undo")
    def undo(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.undo(project_id)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/redo")
    def redo(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.redo(project_id)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/projects/{project_id}/history")
    def history(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        events = svc.history(project_id)
        return {"events": [e.model_dump(mode="json") for e in events]}

    @app.post("/api/projects/{project_id}/restore")
    def restore(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.restore_original(project_id)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/validate")
    def validate(
        project_id: str,
        mode: Literal["accepted", "preview"] = "accepted",
        shared_policy: Literal["reject", "all_occurrences"] = "reject",
    ) -> dict[str, Any]:
        _ensure_loaded(project_id)
        rep = svc.validate_project(project_id, mode=mode, shared_policy=shared_policy)
        return rep.model_dump(mode="json")

    @app.post("/api/projects/{project_id}/export")
    def export_project(project_id: str, req: ExportReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        if req.output_dir:
            out_dir = Path(req.output_dir).expanduser()
        else:
            out_dir = Path(st.project.project_dir) / "exports" / f"v{st.project.version:03d}"
            # Avoid overwriting previous export directory
            idx = 1
            while out_dir.exists() and any(out_dir.iterdir()):
                out_dir = Path(st.project.project_dir) / "exports" / f"v{st.project.version:03d}_{idx}"
                idx += 1
        try:
            res = svc.export_project(
                project_id,
                out_dir,
                compile_tex=req.compile_tex,
                shared_policy=req.shared_policy,
            )
            # Also emit a zero-network archival HTML report ONLY when export succeeded
            report_path: Path | None = None
            if res.success and Path(res.output_dir).is_dir():
                mv = svc.get_merged_view(project_id, mode="accepted", shared_policy=req.shared_policy)
                analysis = PaperAnalysisPipeline.load_analysis_artifact(st.project.project_dir)
                report_path = Path(res.output_dir) / "paperstudio_report.html"
                report_path.write_text(
                    render_standalone_html_report(st.model_dump(mode="json"), mv.model_dump(mode="json"), analysis),
                    encoding="utf-8",
                )
            data = res.model_dump(mode="json")
            report_str = str(report_path) if (report_path and report_path.is_file()) else None
            data["report_html_path"] = report_str
            data["html_report"] = report_str
            return data
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/projects/{project_id}/report.html")
    def download_html_report(project_id: str) -> HTMLResponse:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        mv = svc.get_merged_view(project_id, mode="accepted")
        analysis = PaperAnalysisPipeline.load_analysis_artifact(st.project.project_dir)
        content = render_standalone_html_report(st.model_dump(mode="json"), mv.model_dump(mode="json"), analysis)
        return HTMLResponse(content=content)

    def _build_review_payload(project_id: str, mode: Literal["preview", "accepted"] = "preview"):
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        mv = svc.get_merged_view(project_id, mode=mode)
        analysis = PaperAnalysisPipeline.load_analysis_artifact(st.project.project_dir)
        ex_map = {}
        for p in st.proposals:
            for eid in p.exemplar_ids:
                if eid not in ex_map:
                    rec = corpus.get(eid)
                    if rec:
                        ex_map[eid] = rec.model_dump(mode="json")
        cit_dict = None
        try:
            from paperstudio.citation.verifier import load_citation_audit, verify_project_citations

            cit = load_citation_audit(Path(st.project.project_dir)) or verify_project_citations(st, online=False)
            cit_dict = cit.model_dump(mode="json")
        except Exception:
            cit_dict = None
        st_dict = st.model_dump(mode="json")
        mv_dict = mv.model_dump(mode="json")
        if analysis is None or not analysis.get("best_paper_audit"):
            try:
                from paperstudio.editorial.best_paper_audit import audit_against_best_paper_standard

                p_type = ((analysis or {}).get("narrative") or {}).get("detected_paper_type") or "overall"
                pdf_dir = Path(st.project.project_dir) / "artifacts" / "pdf"
                before_pdf = next((p for p in (pdf_dir / "before.pdf", pdf_dir / "original.pdf") if p.is_file()), None)
                bp_audit = audit_against_best_paper_standard(st.nodes, paper_type=p_type, pdf_path=before_pdf)
                analysis = {**(analysis or {}), "best_paper_audit": bp_audit}
            except Exception:
                pass
        md = render_review_markdown(st_dict, mv_dict, analysis, ex_map, cit_dict)
        html_doc = render_standalone_html_report(st_dict, mv_dict, analysis)
        return st, mv, st_dict, mv_dict, analysis, cit_dict, md, html_doc

    @app.get("/api/projects/{project_id}/review-brief.md")
    def download_review_markdown(project_id: str, mode: Literal["preview", "accepted"] = "preview") -> Response:
        st, _, _, _, _, _, md, _ = _build_review_payload(project_id, mode=mode)
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", st.project.name).strip("_") or "paper"
        fname = f"{safe_stem}_review_for_chatgpt.md"
        return Response(
            content=md.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=\"{fname}\"; filename*=UTF-8''{quote(fname)}"},
        )

    @app.get("/api/projects/{project_id}/review-bundle.zip")
    def download_review_bundle_zip(project_id: str, mode: Literal["preview", "accepted"] = "preview") -> Response:
        st, mv, st_dict, _, analysis, cit_dict, md, html_doc = _build_review_payload(project_id, mode=mode)
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", st.project.name).strip("_") or "paper"
        zip_name = f"{safe_stem}_review_bundle.zip"
        buf = io.BytesIO()
        pdir = Path(st.project.project_dir)

        # Build unified diff ONLY on text files, while preserving RAW untouched bytes for all binary assets!
        _TEXT_EXTS = {".tex", ".ltx", ".sty", ".cls", ".bib", ".bst", ".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml"}
        diff_chunks: list[str] = []
        orig_bytes_by_path: dict[str, bytes] = {}
        orig_text_by_path: dict[str, str] = {}
        for sf in st.files:
            for obj_p in (pdir / "objects" / "sha256" / sf.sha256, pdir / "objects" / sf.sha256):
                if obj_p.is_file():
                    try:
                        raw_b = obj_p.read_bytes()
                        orig_bytes_by_path[sf.path] = raw_b
                        if Path(sf.path).suffix.lower() in _TEXT_EXTS or (sf.media_type or "").startswith("text/"):
                            orig_text_by_path[sf.path] = raw_b.decode("utf-8", errors="replace")
                    except OSError:
                        pass
                    break
        for rel_path, new_text in sorted(mv.files.items()):
            old_text = orig_text_by_path.get(rel_path, "")
            if old_text != new_text:
                ud = difflib.unified_diff(
                    old_text.splitlines(keepends=True),
                    new_text.splitlines(keepends=True),
                    fromfile=f"original/{rel_path}",
                    tofile=f"revised/{rel_path}",
                )
                diff_chunks.append("".join(ud))

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("REVIEW_FOR_CHATGPT_AND_PEERS.md", md.encode("utf-8"))
            zf.writestr("review_report.html", html_doc.encode("utf-8"))
            zf.writestr("changes.diff", ("\n".join(diff_chunks) or "# No textual changes yet.\n").encode("utf-8"))
            zf.writestr(
                "review_data.json",
                json.dumps(
                    {
                        "project": st_dict["project"],
                        "validation": st_dict.get("validation"),
                        "claims": st_dict.get("claims", []),
                        "proposals": st_dict.get("proposals", []),
                        "dependencies": st_dict.get("dependencies", []),
                        "analysis": analysis,
                        "citation_audit": cit_dict,
                    },
                    ensure_ascii=False,
                    indent=2,
                ).encode("utf-8"),
            )
            for rel_path, raw_b in sorted(orig_bytes_by_path.items()):
                clean_rel = rel_path.lstrip("/\\").replace("\\", "/")
                if ".." not in Path(clean_rel).parts:
                    zf.writestr(f"original_manuscript/{clean_rel}", raw_b)
            # Also copy untouched binary assets into revised_manuscript/ so revised_manuscript compiles standalone!
            for rel_path, raw_b in sorted(orig_bytes_by_path.items()):
                if rel_path not in mv.files:
                    clean_rel = rel_path.lstrip("/\\").replace("\\", "/")
                    if ".." not in Path(clean_rel).parts:
                        zf.writestr(f"revised_manuscript/{clean_rel}", raw_b)
            for rel_path, new_text in sorted(mv.files.items()):
                clean_rel = rel_path.lstrip("/\\").replace("\\", "/")
                if ".." not in Path(clean_rel).parts:
                    zf.writestr(f"revised_manuscript/{clean_rel}", new_text.encode("utf-8"))
            per_edit_p = pdir / "artifacts" / "analysis" / "per_edit_scores.json"
            if per_edit_p.is_file():
                zf.write(per_edit_p, "per_edit_independent_scores.json")
            for std_name in ("BEST_PAPER_WRITING_STANDARD.md", "BEST_PAPER_WRITING_STANDARD.zh-CN.md"):
                std_md = Path(__file__).resolve().parent.parent.parent / std_name
                if std_md.is_file():
                    zf.write(std_md, std_name)
            blind_p = pdir / "artifacts" / "blind" / "bidirectional_report.json"
            if blind_p.is_file():
                zf.write(blind_p, "bidirectional_blind_review.json")
            for pdf_rel, arc_name in (
                (pdir / "artifacts" / "pdf" / "before.pdf", "pdfs/original.pdf"),
                (pdir / "artifacts" / "pdf" / "original.pdf", "pdfs/original.pdf"),
                (pdir / "artifacts" / "pdf" / "revised.pdf", f"pdfs/revised_{mode}.pdf"),
                (pdir / "artifacts" / "pdf" / f"after_{mode}.pdf", f"pdfs/revised_{mode}.pdf"),
                (pdir / "artifacts" / "pdf" / "after_preview.pdf", "pdfs/revised_preview.pdf"),
            ):
                if pdf_rel.is_file() and arc_name not in zf.namelist():
                    zf.write(pdf_rel, arc_name)

        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=\"{zip_name}\"; filename*=UTF-8''{quote(zip_name)}"},
        )

    @app.get("/api/projects/{project_id}/diagnosis-bundle.zip")
    def download_diagnosis_plan_bundle_zip(project_id: str) -> Response:
        """Export Gate-1 Pre-Edit Diagnosis & Approval Review Bundle (lists ALL issues for approval BEFORE editing)."""
        st, _, st_dict, _, analysis, cit_dict, _, _ = _build_review_payload(project_id, mode="preview")
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", st.project.name).strip("_") or "paper"
        zip_name = f"{safe_stem}_diagnosis_approval_bundle.zip"
        pdir = Path(st.project.project_dir)
        plan = PaperAnalysisPipeline.load_diagnosis_plan(pdir)
        if not plan:
            # Honest provenance: never pretend already-generated edits came from a Gate-1 diagnose-only run!
            has_edits = any(bool(p.get("suggested_ops")) for p in st_dict.get("proposals", []))
            plan = {
                "workflow_stage": "synthesized_from_existing_proposals" if has_edits else "diagnose_only",
                "is_pre_edit_plan": not has_edits,
                "approval_status": "already_has_proposals" if has_edits else "pending_user_approval",
                "executive_summary_zh": ((analysis or {}).get("narrative") or {}).get("reader_journey_summary", ""),
                "issues": [
                    {
                        "issue_id": f"ISS-{idx:02d}",
                        "proposal_id": p.get("id"),
                        "section_title": p.get("section_title", ""),
                        "issue_dimension": p.get("issue_dimension", p.get("category", "")),
                        "severity": p.get("severity", "medium"),
                        "title": p.get("title", ""),
                        "why_problem_zh": p.get("why_hard_to_read", ""),
                        "proposed_direction_zh": p.get("how_revised", ""),
                        "guard_conditions": p.get("guard_conditions", []),
                        "approved": True,
                    }
                    for idx, p in enumerate(st_dict.get("proposals", []), 1)
                ],
            }
        plan_md = render_diagnosis_plan_markdown(st_dict, analysis, plan, cit_dict)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("00_DIAGNOSIS_PLAN_FOR_APPROVAL.md", plan_md.encode("utf-8"))
            zf.writestr("01_APPROVAL_PLAN.json", json.dumps(plan, ensure_ascii=False, indent=2).encode("utf-8"))
            zf.writestr(
                "02_360_BENCHMARK_AUDIT.json",
                json.dumps((analysis or {}).get("best_paper_audit") or {}, ensure_ascii=False, indent=2).encode("utf-8"),
            )
            zf.writestr("03_CITATION_AUDIT.json", json.dumps(cit_dict or {}, ensure_ascii=False, indent=2).encode("utf-8"))
            for sf in st.files:
                for obj_p in (pdir / "objects" / "sha256" / sf.sha256, pdir / "objects" / sf.sha256):
                    if obj_p.is_file():
                        clean_rel = sf.path.lstrip("/\\").replace("\\", "/")
                        if ".." not in Path(clean_rel).parts:
                            zf.writestr(f"original_manuscript/{clean_rel}", obj_p.read_bytes())
                        break
            for pdf_rel in (pdir / "artifacts" / "pdf" / "before.pdf", pdir / "artifacts" / "pdf" / "original.pdf"):
                if pdf_rel.is_file():
                    zf.write(pdf_rel, "pdfs/original.pdf")
                    break

        return Response(
            content=buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=\"{zip_name}\"; filename*=UTF-8''{quote(zip_name)}"},
        )

    @app.get("/api/projects/{project_id}/citations")
    def get_project_citations(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        from paperstudio.citation.verifier import load_citation_audit, save_citation_audit, verify_project_citations

        rep = load_citation_audit(Path(st.project.project_dir))
        if rep is None:
            rep = verify_project_citations(st, online=False)
            save_citation_audit(Path(st.project.project_dir), rep)
        return rep.model_dump(mode="json")

    @app.post("/api/projects/{project_id}/citations/verify")
    def verify_project_citations_route(project_id: str, req: CitationVerifyReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        from paperstudio.citation.verifier import save_citation_audit, verify_project_citations

        rep = verify_project_citations(st, online=req.online, max_online=req.max_online)
        save_citation_audit(Path(st.project.project_dir), rep)
        return rep.model_dump(mode="json")

    # ------------------------------------------------------------------
    # Exemplar Corpus, Profiles, and Blind Reader Probe Lab
    # ------------------------------------------------------------------

    @app.get("/api/corpus/synthesis")
    def corpus_synthesis() -> dict[str, Any]:
        from paperstudio.corpus.synthesis import synthesize_corpus_principles

        return synthesize_corpus_principles(corpus)

    @app.get("/api/corpus/standard")
    def corpus_reusable_standard(paper_type: str = "overall") -> dict[str, Any]:
        """Return the pre-distilled reusable Best-Paper Writing Standard & empirical laws (O(1), zero corpus scan)."""
        try:
            from paperstudio.corpus.benchmarks import (
                format_reusable_standard_prompt,
                get_reusable_writing_standard,
                load_empirical_benchmarks,
            )

            raw = load_empirical_benchmarks()
            return {
                "standard": get_reusable_writing_standard(paper_type),
                "prompt_constitution": format_reusable_standard_prompt(paper_type),
                "provenance": raw.get("provenance", {}),
                "groups": raw.get("groups", {}),
                "core_laws": raw.get("core_laws", []),
            }
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Best-Paper 底层规律标准尚未加载: {exc}")

    @app.get("/api/corpus/stats")
    def corpus_stats() -> dict[str, Any]:
        stats_json_path = corpus.data_dir / "corpus_statistics.json"
        empirical = None
        if stats_json_path.is_file():
            try:
                empirical = json.loads(stats_json_path.read_text(encoding="utf-8"))
            except Exception:
                empirical = None
        return {"index": corpus.stats(), "empirical_pdf_stats": empirical}

    @app.get("/api/corpus/search")
    def corpus_search(
        q: str = "",
        tag: str | None = None,
        paper_type: str | None = None,
        domain: str | None = None,
        venue: str | None = None,
        tier: str | None = None,
        limit: int = Query(default=12, ge=1, le=60),
    ) -> dict[str, Any]:
        tags = [t.strip() for t in (tag or "").split(",") if t.strip()]
        res = corpus.retrieve(
            RetrievalQuery(
                bottleneck_tags=tags,
                query_text=q,
                paper_type=paper_type,
                domain=domain,
                venue=venue,
                tiers=[tier] if tier else None,
                limit=limit,
                min_score=0.0 if (not q and not tags) else 0.5,
            )
        )
        return res.model_dump(mode="json")

    @app.get("/api/corpus/{exemplar_id}")
    def corpus_detail(exemplar_id: str) -> dict[str, Any]:
        rec = corpus.get(exemplar_id)
        if not rec:
            raise HTTPException(status_code=404, detail=f"未找到案例: {exemplar_id}")
        return rec.model_dump(mode="json")

    @app.get("/api/profiles/brief")
    def profile_brief(paper_type: str = "theory", domain: str = "general", venue: str = "GENERAL") -> dict[str, Any]:
        return get_editorial_brief(paper_type, domain, venue)

    @app.post("/api/projects/{project_id}/probe")
    def generate_probe(project_id: str, req: ProbeReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        out_dir = Path(req.out_dir) if req.out_dir else (Path(st.project.project_dir) / "artifacts" / "probes" / f"v{st.project.version:03d}")
        nodes_dicts = [n.model_dump(mode="json") for n in st.nodes]
        bundle = BlindEvaluator.probe(st.project.name, nodes_dicts, target_node_id=req.target_node_id, out_dir=out_dir)
        data = bundle.model_dump(mode="json")
        data["saved_dir"] = str(out_dir)
        return data

    # ------------------------------------------------------------------
    # Static Bundled Offline Frontend (React + Vite + local KaTeX)
    # ------------------------------------------------------------------

    if STATIC_DIR.is_dir() and (STATIC_DIR / "index.html").is_file():
        assets_dir = STATIC_DIR / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = (STATIC_DIR / full_path).resolve()
            if full_path and str(candidate).startswith(str(STATIC_DIR.resolve())) and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(STATIC_DIR / "index.html"))
    else:
        @app.get("/")
        def fallback_root() -> JSONResponse:
            return JSONResponse({
                "name": "Paper Studio API",
                "version": __version__,
                "note": "Frontend bundle not built yet. Run `npm run build` in `frontend/`.",
            })

    return app
