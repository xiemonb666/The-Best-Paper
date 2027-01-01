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
import hashlib
import html
import json
import os
import re
import shutil
import tempfile
import threading
import uuid
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import quote, unquote, urlsplit

import anyio
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, StrictBool

from paperstudio import __version__
from paperstudio.corpus.benchmarks import load_empirical_benchmarks
from paperstudio.corpus.profiles import EDITORIAL_PROFILES, get_editorial_brief
from paperstudio.corpus.store import ExemplarCorpus, RetrievalQuery, get_default_corpus
from paperstudio.editorial.diagnostics import compute_document_metrics
from paperstudio.editorial.pipeline import (
    AnalysisConfig,
    PaperAnalysisPipeline,
    build_provider_from_config,
    manuscript_sha256,
)
from paperstudio.eval.blind_lab import BlindEvaluator
from paperstudio.manuscript.venue_audit import V11AuditRequest, audit_project_venue, read_current_venue_audit
from paperstudio.models import ProjectState
from paperstudio.patch.engine import is_comparison
from paperstudio.patch.export import compile_log_tail
from paperstudio.providers import ConsentRequired, ProviderError
from paperstudio.release.anonymity import ExportMode
from paperstudio.release.review import build_diagnosis_bundle_bytes, build_review_bundle_bytes
from paperstudio.service import PaperStudioService, select_safe_pass_proposals
from paperstudio.storage import VersionConflict

if TYPE_CHECKING:
    from paperstudio.v8.materialize import MaterializedRevision

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_ZIP_FILES = 500
MAX_ZIP_UNCOMPRESSED_BYTES = 200 * 1024 * 1024  # 200 MB safety cap
_STATE_AUDIT_CACHE_MAX = 32
DownloadLanguage = Literal["en", "zh", "zh-CN"]


def _report_language(lang: DownloadLanguage) -> Literal["en", "zh-CN"]:
    return "en" if lang == "en" else "zh-CN"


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
    granted: StrictBool


class DecideReq(BaseModel):
    decision: Literal["accept", "reject", "deferred", "pending"]
    expected_version: int | None = None
    accept_dependencies: list[str] = Field(default_factory=list)
    revert_to_suggested: bool = False


class EditProposalReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actual_replacement_text: str = Field(validation_alias=AliasChoices("actual_replacement_text", "new_text"),
                                         pattern=r"\S")
    rationale: str = ""
    edit_instruction: str = ""
    expected_version: int | None = None


class AcknowledgeReq(BaseModel):
    reason: str
    codes: list[str] | None = None
    expected_version: int | None = None
    accept_dependencies: list[str] = Field(default_factory=list)


class AnalysisRequest(AnalysisConfig):
    """The HTTP API leaves reading uncapped unless the caller supplies a limit."""

    max_requests: int | None = Field(default=None, ge=0, strict=True)
    consent_granted: StrictBool = False
    harness_count: int | None = Field(
        default=None, ge=1, strict=True, validation_alias=AliasChoices("harness_count", "harnesses"),
    )


class ResearchRunReq(BaseModel):
    """Only named, configured providers may receive manuscript evidence."""

    model_config = ConfigDict(extra="forbid")
    mode: Literal["offline", "live"] = "offline"
    provider: Literal["offline", "ollama", "codex_cli", "openai_compat", "anthropic", "gemini"] = "offline"
    model: str = ""
    consent_granted: StrictBool = False
    max_requests: int | None = Field(default=None, ge=0, strict=True)
    max_tokens: int | None = Field(default=None, ge=0, strict=True)
    expected_version: int | None = Field(default=None, ge=0, strict=True)
    ledger: dict[str, Any] | None = None


class RegenerateReq(BaseModel):
    instruction: str = ""
    config: AnalysisRequest


class VersionedReq(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: int | None = None


class AcceptGroupReq(VersionedReq):
    proposal_ids: list[str] = Field(min_length=1)


class ExportReq(BaseModel):
    export_mode: ExportMode = "anonymous"
    output_dir: str | None = None
    compile_tex: bool = False
    shared_policy: Literal["reject", "all_occurrences"] = "reject"
    export_kind: Literal["auto", "verified", "draft"] = "auto"


class V8MaterializeReq(BaseModel):
    mode: Literal["preview", "accepted"] = "preview"
    compile_pdf: bool = False
    shared_policy: Literal["reject", "all_occurrences"] = "reject"


class V8SelectRouteReq(BaseModel):
    route_id: str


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


class ResearchPropagationReq(BaseModel):
    trigger_table: str = "descriptive_style_stats"
    changed_evidence_ids: list[str] = Field(default_factory=list)
    freeze_on_conflict: bool = True
    before_values: dict[str, Any] | None = None
    after_values: dict[str, Any] | None = None
    dry_run: bool = False
    clear: bool = False


class CitationVerifyReq(BaseModel):
    online: bool = False
    max_online: int = 50


def _source_entrypoint(source_path: Path) -> Path:
    if source_path.is_dir():
        from paperstudio.ingest.latex import _entrypoint

        root = source_path.resolve(strict=True)
        source_path = _entrypoint(root)
        if not source_path.resolve(strict=True).is_relative_to(root):
            raise ValueError("LaTeX entrypoint outside project directory")
    return source_path


def _resume_source_digests(src: Path, state: ProjectState) -> tuple[str, str]:
    """Compare the input against the current saved revision, never the original import."""
    entry = _source_entrypoint(src)
    if state.project.format in {"pdf", "pdf_compare"}:
        # The editable entrypoint is reconstruction.md, not the supplied PDF.
        stored = next(f for f in state.files if f.media_type == "application/pdf" and not is_comparison(f.path))
    else:
        stored = next(f for f in state.files if f.path == state.project.entrypoint)
    if Path(stored.path).name != entry.name:
        raise ValueError("Project already exists with a different entrypoint")
    with entry.open("rb") as stream:
        incoming = hashlib.file_digest(stream, "sha256").hexdigest()
    if stored.sha256 != incoming or state.project.format != "latex":
        return stored.sha256, incoming

    # A chapter can change while main.tex stays byte-identical. Compare only
    # executed TeX inputs, excluding neighboring drafts and generated PDFs.
    if any(f.occurrence_ids and f.id != stored.id for f in state.files) or state.ingest_metadata.get("tex_path_issues"):
        from paperstudio.ingest import ingest_latex
        from paperstudio.manuscript.binding import bind_digests

        current = bind_digests((f.path, f.sha256) for f in state.files if f.occurrence_ids)
        pending = bind_digests((f.path, f.sha256) for f in ingest_latex(entry).files if f.occurrence_ids)
        return current["manuscript_sha256"], pending["manuscript_sha256"]
    return stored.sha256, incoming


def _find_companion_pdf(source_path: Path) -> Path | None:
    """Only an unreferenced, same-stem PDF beside the entrypoint is a candidate."""
    source_path = _source_entrypoint(source_path)
    if source_path.suffix.lower() not in {".tex", ".ltx", ".md", ".markdown"}:
        return None
    candidate = source_path.with_suffix(".pdf")
    figure_dirs = {"fig", "figs", "figure", "figures", "img", "images", "graphics", "assets", "plots"}
    if (not candidate.is_file() or candidate.is_symlink()
            or any(part.casefold() in figure_dirs for part in candidate.parent.parts)):
        return None
    if source_path.suffix.lower() in {".tex", ".ltx"}:
        from paperstudio.ingest import ingest_latex

        # The parser resolves includes, extensionless references and graphicspath.
        parsed = ingest_latex(source_path)
        if any(f.path.casefold() == candidate.name.casefold() for f in parsed.files):
            return None
    elif candidate.name.casefold() in source_path.read_text(encoding="utf-8", errors="replace").casefold():
        return None
    return candidate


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
    for n in _root_nodes_only(state)[:80]:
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


class _FrontendScripts(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.sources: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script":
            attributes = dict(attrs)
            kind = (attributes.get("type") or "").strip().lower()
            if "src" in attributes and kind in {"", "module", "text/javascript", "application/javascript"}:
                self.sources.append(attributes["src"] or "")


def _offline_frontend_ready(static_dir: Path | None = None) -> bool:
    """Check actual entry scripts, including Vite's content-hashed filenames."""
    try:
        root = (static_dir or STATIC_DIR).resolve(strict=True)
        index = (root / "index.html").resolve(strict=True)
        if not index.is_relative_to(root) or not index.is_file():
            return False
        parser = _FrontendScripts()
        parser.feed(index.read_text(encoding="utf-8"))
        parser.close()
        for source in parser.sources:
            url = urlsplit(source)
            path = unquote(url.path)
            if url.scheme or url.netloc or path.startswith("//") or "\\" in path or ":" in path:
                return False
            script = (root / path.removeprefix("/")).resolve(strict=True)
            if not script.is_relative_to(root) or script.suffix.lower() not in {".js", ".mjs"} or not script.is_file():
                return False
        return bool(parser.sources)
    except (OSError, ValueError, RuntimeError):
        return False


def _detect_environment(*, frontend_ready: bool | None = None) -> dict[str, Any]:
    """Report actual local capabilities honestly (compilers, PyMuPDF/fitz, Codex CLI, Ollama)."""
    pymupdf_version = None
    try:
        import pymupdf  # type: ignore

        pymupdf_version = getattr(pymupdf, "VersionBind", None) or getattr(pymupdf, "__version__", "installed")
    except Exception:
        try:
            import fitz  # type: ignore

            pymupdf_version = getattr(fitz, "VersionBind", None) or getattr(fitz, "__version__", "installed")
        except Exception:
            pass

    from paperstudio.patch.export import detect_tex_compilers

    compilers = detect_tex_compilers()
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
        "offline_frontend_ready": _offline_frontend_ready() if frontend_ready is None else frontend_ready,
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


def _root_nodes_only(st: Any) -> list[Any]:
    """Filter out read-only comparison/ reference file nodes from root manuscript metrics and audits."""
    comp_ids = {f.id for f in st.files if is_comparison(f.path)}
    if not comp_ids:
        return list(st.nodes)
    return [n for n in st.nodes if n.anchor.source_file_id not in comp_ids]


def _effective_proposal_ops_dict(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Mirror `paperstudio.patch.engine.effective_ops` exactly on serialized proposal dicts."""
    if p.get("severity", "").strip().casefold() == "block":
        return []
    if p.get("status") == "custom" and p.get("custom_ops"):
        return list(p["custom_ops"])
    return list(p.get("suggested_ops") or [])


def _format_effective_revision(p: dict[str, Any], orig_text: str) -> str:
    ops = _effective_proposal_ops_dict(p)
    if not ops:
        return orig_text
    kind = p.get("kind")
    if kind == "delete" and all(o.get("op") == "delete" for o in ops):
        return "[DELETED]"
    if kind == "move":
        ins = next((o for o in ops if o.get("op") == "insert"), None)
        moved = (ins.get("new_text", "") if ins else ops[0].get("new_text", "")).strip() or orig_text
        return f"[MOVED]\n{moved}"
    parts = [o.get("new_text", "") for o in ops if o.get("op") != "delete" or o.get("new_text")]
    return "\n\n".join(part for part in parts if part).strip() or (orig_text if kind in ("keep", "scientific_gap") else "[DELETED]")


def _source_spans(
    proposal: dict[str, Any], files: dict[str, str], blocks: dict[str, dict[str, Any]], entrypoint: str,
) -> list[tuple[str, str]]:
    """Resolve each half-open anchor separately, preserving source and occurrence order."""
    spans = []
    for anchor in proposal.get("source_anchors") or []:
        file_id = anchor.get("source_file_id")
        parts = [files.get(file_id) or file_id or entrypoint]
        if line := anchor.get("line_start"):
            parts.append(f"L{line}-L{anchor.get('line_end') or line}")
        if page := anchor.get("pdf_page"):
            parts.append(f"PDF p. {page}")
        if occurrence := anchor.get("occurrence_id"):
            parts.append(f"occurrence {occurrence}")
        node_id = anchor.get("node_id")
        if node_id:
            parts.append(str(node_id))
        start, end = anchor.get("char_start"), anchor.get("char_end")
        if start is not None and end is not None:
            parts.append(f"[{start}, {end})")
        block = blocks.get(node_id) or {}
        text = block.get("original_text", "")
        base = (block.get("anchor") or {}).get("char_start", 0)
        if start is not None and end is not None:
            # Zero-length insertions and invalid spans must never quote the whole paragraph.
            text = text[start - base:end - base] if base <= start <= end <= base + len(text) else ""
        spans.append((" · ".join(parts), text))
    return spans


def _safe_extract_zip(zip_path: Path, extract_dir: Path) -> None:
    """Safely unpack a user-uploaded ZIP with symlink rejection, is_relative_to, and size/count caps."""
    extract_root = extract_dir.resolve()
    total_bytes = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"ZIP archive contains too many entries ({len(infos)} > {MAX_ZIP_FILES}).")
        for member in infos:
            mode = (member.external_attr >> 16) & 0o170000
            if mode == 0o120000:
                raise ValueError(f"ZIP archive contains a forbidden symlink: {member.filename}")
            if member.file_size > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError(f"ZIP entry exceeds uncompressed size limit: {member.filename}")
            dest = (extract_root / member.filename).resolve()
            if not dest.is_relative_to(extract_root):
                raise ValueError(f"ZIP archive contains illegal path traversal: {member.filename}")
        for member in infos:
            dest = (extract_root / member.filename).resolve()
            if member.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src_f, dest.open("wb") as dst_f:
                while True:
                    chunk = src_f.read(65536)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > MAX_ZIP_UNCOMPRESSED_BYTES:
                        raise ValueError("ZIP archive exceeds total uncompressed size cap (200 MB).")
                    dst_f.write(chunk)


def _citation_summary_lines(audit: dict[str, Any]) -> list[str]:
    entries, keys = audit.get("total_bib_entries"), audit.get("total_cited_keys")
    lines = [
        f"- 核查模式 {audit.get('mode', 'offline')} · 文献条目 {entries if entries is not None else '未测得'}"
        f" · 唯一引用键 {keys if keys is not None else '未恢复'} · 未定义键 {len(audit.get('undefined_keys', []))}",
    ]
    for name, layer in (audit.get("citation_layers") or {}).items():
        lines.append(f"- {name} · {layer['status']} {layer.get('reason') or ''}".strip())
    lines.extend(f"- ⚠ {warning}" for warning in audit.get("warnings", []))
    return lines


def render_review_markdown(
    state_dict: dict[str, Any],
    merged_dict: dict[str, Any],
    analysis: dict[str, Any] | None,
    exemplars_map: dict[str, dict[str, Any]],
    citation_audit: dict[str, Any] | None = None,
    *,
    lang: Literal["en", "zh-CN"] = "zh-CN",
) -> str:
    """Generate a self-contained, ChatGPT & human-peer-ready Markdown review brief."""
    proj = state_dict["project"]
    proposals = state_dict.get("proposals", [])
    val = state_dict.get("validation") or {}
    files_by_id = {f["id"]: f["path"] for f in state_dict.get("files", [])}
    blocks_by_node = {b["node_id"]: b for b in merged_dict.get("blocks", [])}
    selected_ids = set(merged_dict.get("selected_ids", ()))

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
    alignment = (bp_audit or {}).get("companion_pdf_alignment") or state_dict.get("companion_assessment") or {}
    if alignment.get("warning"):
        lines.extend([f"> {alignment['warning']}", ""])
    if isinstance(bp_audit, dict) and bp_audit.get("metric_comparisons"):
        lines.append("## 零、真实 Best Paper 量化对标、好奇心牵引力与版面配图蓝图")
        lines.append(
            f"- **对标组别**：`{bp_audit.get('matched_group_label_zh', bp_audit.get('matched_group', ''))}`"
            f"（实测精选样本 N = {bp_audit.get('benchmark_sample_n', 0)}，总库 N = {bp_audit.get('overall_sample_n', 0)}）"
        )
        lines.append("")
        lines.append("| 指标 | 当前稿件 | 参照区间 (P25–P75) | 中位数 | 有效样本数 | 状态与建议 |")
        lines.append("|---|---:|---:|---:|---:|---|")
        for c in bp_audit.get("metric_comparisons", []):
            revised = c.get("diagnosis_version") == "revised"
            value = c.get("revised_value" if revised else "user_value")
            status = c.get("revised_status" if revised else "status")
            if value is None and c.get("target_median") is None:
                continue
            unit = c.get("unit") or ""
            uval = f"{value}{unit}" if value is not None else "—"
            band = f"[{c.get('target_q25')}, {c.get('target_q75')}]{unit}" if c.get("target_q25") is not None else "—"
            med = f"{c.get('target_median')}{unit}" if c.get("target_median") is not None else "—"
            n = c.get("target_n") if c.get("target_n") is not None else "—"
            if c.get("comparison_status") == "NONCOMPARABLE" or status == "noncomparable":
                advice = "口径不同，仅作描述性参考"
            else:
                label = {"in_band": "落在参照区间", "above_band": "高于参照区间", "below_band": "低于参照区间"}
                advice = f"{label.get(status, '—')} {c.get('action_zh') or ''}".rstrip()
            lines.append(f"| {c.get('label_zh', '')} | {uval} | {band} | {med} | {n} | {advice} |")
        lines.append("")
        if bp_audit.get("intro_slot_comparison"):
            prefix = "revised" if bp_audit.get("layout_version") == "revised" else "user"
            slots = []
            for slot in bp_audit["intro_slot_comparison"]:
                pct, words = slot.get(f"{prefix}_pct"), slot.get(f"{prefix}_words")
                count = f"{pct}% ({words}词)" if pct is not None and words is not None else "未测得"
                slots.append(f"{slot['label_zh']} 本稿 {count}，参照 {slot['target_pct']}%")
            lines.append("- **引言六槽位功能分布对照** " + "，".join(slots))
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
        lines.append("## 二、防幻觉参考文献核查摘要（当前修订稿）")
        lines.extend(_citation_summary_lines(citation_audit))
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
        spans = _source_spans(p, files_by_id, blocks_by_node, proj["entrypoint"])
        loc_parts = [location for location, _ in spans]
        orig_text = "\n\n".join(text for _, text in spans if text)

        rev_text = _format_effective_revision(p, orig_text) if p["id"] in selected_ids else ""

        lines.append(f"### #{idx:02d} [{dim_zh}] {p.get('title') or p.get('category') or 'Proposal'}")
        lines.append(
            f"- **位置**：`{' · '.join(loc_parts) or proj['entrypoint']}` | **动作**：`{p.get('kind')}` | "
            f"**审阅决定**：`{p.get('status')}` | **科学守卫**：`{p.get('guard_status')}` | "
            f"**阅读状态**：`{p.get('reading_status', 'unread')}` | "
            f"**作者审批**：`{p.get('approval_status', 'proposed')}`"
        )
        if rationale := p.get("rationale") or p.get("why_hard_to_read"):
            lines.append(f"- **原稿问题所在**：{rationale}")
        if p.get("reader_misconception"):
            lines.append(f"- **审稿人 / 读者痛点与误解**：{p['reader_misconception']}")
        if p.get("what_changed_summary"):
            lines.append(f"- **改后具体变化与增益**：{p['what_changed_summary']}")
        if p.get("scientific_charm_hook"):
            lines.append(f"- **科学趣味与记忆点钩子**：{p['scientific_charm_hook']}")
        if instruction := p.get("edit_instruction") or p.get("how_revised"):
            lines.append(f"- **完整修改思路**：{instruction}")
        if p.get("tradeoff_cost"):
            lines.append(f"- **修改代价与权衡**：{p['tradeoff_cost']}")
        if p.get("reader_takeaway_after"):
            lines.append(f"- **修改后的读者理解**：{p['reader_takeaway_after']}")
        if p.get("evidence_paths"):
            lines.append("- **证据路径**：" + "；".join(f"`{path}`" for path in p["evidence_paths"]))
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

        for number, (location, text) in enumerate(spans, 1):
            if text:
                lines.extend(["", f"**原稿片段 {number}** · `{location}`",
                              "```latex" if proj["format"] == "latex" else "```text", text, "```"])
        if rev_text and rev_text != orig_text and p.get("kind") not in ("keep", "scientific_gap"):
            lines.append("")
            lines.append("**修改后片段：**")
            lines.append("```latex" if proj["format"] == "latex" else "```text")
            lines.append(rev_text)
            lines.append("```")
        lines.append("")

    lines.append("---")
    if lang == "en":
        lines.append("## 4. Review Prompt for ChatGPT / Codex / Gemini / Co-Authors")
        lines.append("Share this bundle (or this Markdown + `original_manuscript/` + `revised_manuscript/` + `per_edit_independent_scores.json`) and ask:")
        lines.append("1. **Before vs. After Value**: Which edits genuinely raise curiosity, formula clarity, visual readability, or cross-section flow?")
        lines.append("2. **Independent Scores & Disagreements**: For edits scored below 8/10 or showing harness disagreement, should we keep the original, refine, or revert?")
        lines.append("3. **Scientific Fidelity Veto**: Did any edit widen/narrow assumptions, reorder quantifiers, break anaphoric references, or introduce robotic prose?")
        lines.append("4. **Missing Gaps**: Are there remaining logical gaps, table/figure discrepancies, or citation risks?")
    else:
        lines.append("## 四、给 ChatGPT / Codex / Gemini 审阅讨论修改前后优势的引导指令")
        lines.append("你可以将本压缩包（或本 Markdown + `original_manuscript/` + `revised_manuscript/` + `per_edit_independent_scores.json`）直接发给 ChatGPT、Codex、Gemini 或合作者，并附上以下问题：")
        lines.append("1. **逐条对比改前 vs 改后优势**：哪些修改真正提升了科学好奇心、公式主次清晰度、配图可读性或跨节连贯性？")
        lines.append("2. **独立打分与分歧核查**：对独立上下文评分低于 8 分或存在双 Harness 分歧的条目，应保留原稿、微调改写还是彻底回退？")
        lines.append("3. **科学严谨一票否决**：是否有任何一处改写无意间扩大/收窄了定理假设、改变了量词顺序、破坏了跨句指代或引入了机械助教腔？")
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
        lines.append("## 一、全稿诊断总览")
        mode = plan.get("collaboration_mode")
        run = analysis or {}
        offline = any(
            record.get(key) in {"offline", "offline_rules_only", "deterministic_offline_rules"}
            for record in (plan, run) for key in ("collaboration_mode", "mode", "provider", "execution_source")
        )
        runs = run.get("model_runs", state_dict.get("model_runs")) or []
        run_ids = set(run.get("model_run_ids") or [])
        successful = [
            r for r in runs if r.get("status") in {"success", "cached"}
            and ("model_run_ids" not in run or r.get("id") in run_ids)
        ]
        peer_reviewed = (
            not offline and mode in {"dual_harness_two_model", "single_harness_two_session"}
            and len(successful) >= 2 and "stage4c_diagnosis_peer_review" in (run.get("stages_completed") or [])
        )
        if peer_reviewed:
            mode_zh = "双 Harness 双模型协作" if mode == "dual_harness_two_model" else "单 Harness 双独立会话协作"
            lines.append(
                f"- **诊断协作模式**：`{mode_zh}`（初审 `{plan.get('diagnostician_harness', '')}` ↔ 复核 `{plan.get('peer_reviewer_harness', '')}`）"
            )
        elif offline:
            lines.append("- **诊断模式**：离线规则分析")
        else:
            lines.append("- **诊断模式**：未验证独立复核")
        lines.append(plan["executive_summary_zh"])
        if peer_reviewed and plan.get("peer_review_summary_zh"):
            lines.append(f"- **独立复核意见**：{plan['peer_review_summary_zh']}")
        if peer_reviewed and plan.get("peer_disagreements_zh"):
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
        lines.extend(_citation_summary_lines(citation_audit))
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
    *,
    lang: Literal["en", "zh-CN"] = "zh-CN",
) -> str:
    """Generate a self-contained, zero-network HTML audit report using true `effective_ops` + merged blocks."""
    proj = state_dict["project"]
    proposals = state_dict.get("proposals", [])
    val = state_dict.get("validation") or {}
    files_by_id = {f["id"]: f["path"] for f in state_dict.get("files", [])}
    blocks_by_node = {b["node_id"]: b for b in (merged_dict or {}).get("blocks", [])}
    selected_ids = set((merged_dict or {}).get("selected_ids", ()))
    esc = html.escape
    en = lang == "en"

    rows = []
    for i, p in enumerate(proposals, 1):
        status_badge = p.get("status", "pending")
        guard_badge = p.get("guard_status", "UNVERIFIED")
        spans = _source_spans(p, files_by_id, blocks_by_node, proj["entrypoint"])
        orig_hint = " | ".join(location for location, _ in spans)
        orig_text = "\n\n".join(text for _, text in spans if text)
        rev = _format_effective_revision(p, orig_text) if p["id"] in selected_ids else ""
        diff_html = "".join(
            f"<div class='lbl'>{'Original' if en else '原稿片段'} {number} · {esc(location)}</div>"
            f"<pre class='orig'>{esc(text)}</pre>"
            for number, (location, text) in enumerate(spans, 1) if text
        )
        if rev and (rev != orig_text or p.get("kind") in ("delete", "move")):
            diff_html += f"<div class='lbl'>{'Revised (Effective)' if en else '修改后（当前生效）'}</div><pre class='rev'>{esc(rev)}</pre>"
        rows.append(
            f"<div class='card'>"
            f"<div class='meta'><strong>#{i:02d} {esc(p.get('title') or p.get('category') or 'Proposal')}</strong>"
            f"<span>{esc(p.get('kind', ''))} · {esc(orig_hint)} · {'Decision' if en else '决定'}: <b>{esc(status_badge)}</b> · {'Guard' if en else '科学守卫'}: <b>{esc(guard_badge)}</b></span></div>"
            f"<p>{esc(p.get('reading_status', 'unread'))} · {esc(p.get('approval_status', 'proposed'))}</p>"
            f"<p><b>{'Why hard to read' if en else '哪里难读'}：</b>{esc(p.get('rationale') or p.get('why_hard_to_read', ''))}</p>"
            f"<p><b>{'Reader misconception' if en else '读者误解'}：</b>{esc(p.get('reader_misconception', ''))}</p>"
            f"<p><b>{'Tradeoff cost' if en else '修改代价与权衡'}：</b>{esc(p.get('tradeoff_cost') or '')}</p>"
            f"<p><b>{'Reader takeaway' if en else '修改后的读者理解'}：</b>{esc(p.get('reader_takeaway_after') or '')}</p>"
            f"<p><b>{'Evidence paths' if en else '证据路径'}：</b>{esc(' · '.join(p.get('evidence_paths') or []))}</p>"
            f"<p><b>{'How revised' if en else '修改方案'}：</b>{esc(p.get('edit_instruction') or p.get('how_revised', ''))}</p>"
            f"<p><b>{'Must-preserve conditions' if en else '不可丢失条件'}：</b>{esc('; '.join(p.get('guard_conditions') or []))}</p>"
            f"{diff_html}"
            f"</div>"
        )

    narrative_html = ""
    if analysis and analysis.get("narrative"):
        nar = analysis["narrative"]
        retell = "".join(f"<li>{esc(s)}</li>" for s in nar.get("lunch_retell_three_sentences", []))
        narrative_html = (
            f"<section><h2>{'Narrative & 3-Sentence Lunch Retell' if en else '叙事与午饭三句话复述'} ({esc(nar.get('evidence_source', 'computed'))})</h2>"
            f"<p><b>{'Core scientific question' if en else '核心科学问题'}：</b>{esc(nar.get('core_scientific_question', ''))}</p>"
            f"<p>{esc(nar.get('reader_journey_summary', ''))}</p>"
            f"{'<ol>' + retell + '</ol>' if retell else ''}"
            f"<p><b>{'Next-day lab question' if en else '回实验室的新问题'}：</b>{esc(nar.get('next_day_lab_question', ''))}</p></section>"
        )

    html_lang = "en" if en else "zh-CN"
    page_title = f"Paper Studio Audit Report — {esc(proj['name'])}" if en else f"Paper Studio 审阅报告 — {esc(proj['name'])}"
    h1_title = f"Paper Studio Scientific Review Report: {esc(proj['name'])}" if en else f"Paper Studio 科学审阅与改稿报告：{esc(proj['name'])}"
    sub_line = (
        f"v{proj['version']} · {esc(proj['format'])} · {esc(proj['entrypoint'])} · Guard: {esc(val.get('status', 'N/A'))} · {len(proposals)} annotations"
        if en
        else f"版本 v{proj['version']} · 格式 {esc(proj['format'])} · 入口 {esc(proj['entrypoint'])} · 科学守卫总状态: {esc(val.get('status', 'N/A'))} · 共 {len(proposals)} 条批注"
    )
    if merged_dict and merged_dict.get("mode"):
        sub_line += f" · {esc(merged_dict['mode'])}"
    audit = (analysis or {}).get("best_paper_audit") or {}
    alignment = audit.get("companion_pdf_alignment") or state_dict.get("companion_assessment") or {}
    warning = f"<aside>{esc(alignment['warning'])}</aside>" if alignment.get("warning") else ""
    sec_title = "Item-by-Item Proposals & Decisions" if en else "逐项批注与决定"
    empty_msg = "<p>No proposals yet.</p>" if en else "<p>暂无批注。</p>"

    return f"""<!doctype html>
<html lang="{html_lang}">
<head>
<meta charset="utf-8" />
<title>{page_title}</title>
<style>
  body {{ font-family: system-ui, -apple-system, 'Segoe UI', sans-serif; max-width: 980px; margin: 28px auto; padding: 0 20px; color: #1c2430; background: #f8f9fb; line-height: 1.65; }}
  h1 {{ font-size: 24px; margin-bottom: 4px; }}
  .sub {{ color: #5b6676; font-size: 13px; margin-bottom: 20px; }}
  section {{ background: #fff; border: 1px solid #dde3ec; border-radius: 10px; padding: 16px 20px; margin-bottom: 16px; }}
  .card {{ background: #fff; border: 1px solid #dde3ec; border-left: 4px solid #2a63b8; border-radius: 8px; padding: 14px 18px; margin-bottom: 12px; }}
  .meta {{ display: flex; justify-content: space-between; gap: 12px; border-bottom: 1px solid #eef1f6; padding-bottom: 8px; margin-bottom: 8px; font-size: 13px; }}
  .lbl {{ font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; color: #5b6676; margin-top: 8px; }}
  pre {{ background: #f4f6fa; padding: 10px 12px; border-radius: 6px; white-space: pre-wrap; word-break: break-word; font-size: 13px; margin-top: 4px; }}
  pre.orig {{ border-left: 3px solid #c94a38; }}
  pre.rev {{ border-left: 3px solid #1f7a53; }}
</style>
</head>
<body>
  <h1>{h1_title}</h1>
  <div class="sub">{sub_line}</div>
  {warning}
  {narrative_html}
  <section><h2>{sec_title}</h2>{''.join(rows) if rows else empty_msg}</section>
</body>
</html>"""


def _verified_sources(svc: PaperStudioService, st: ProjectState) -> dict[str, bytes]:
    """Bind every source, including binary assets and comparisons, to this snapshot."""
    from paperstudio.manuscript.binding import bind_tree

    objects = svc._originals(st)
    tree = {f.path: objects[f.id] for f in st.files}
    binding = bind_tree(tree)
    previous = st.analysis_binding.get("manuscript_sha256")
    if previous is not None and previous != binding["manuscript_sha256"]:
        raise ValueError("Source tree disagrees with the project's analysis binding")
    st.analysis_binding = binding
    return tree


def _matches_snapshot(st: ProjectState, data: Any) -> bool:
    """Reject cross-project and stale metadata, including legacy revision keys."""
    expected = {
        "project_id": st.project.id, "project_revision_id": st.project_revision_id,
        "revision_id": st.project_revision_id, "analysis_binding": st.analysis_binding,
        "manuscript_sha256": st.analysis_binding.get("manuscript_sha256"),
    }
    return isinstance(data, dict) and all(data[k] == v for k, v in expected.items() if k in data)


def _current_sidecar(st: ProjectState, name: str) -> dict[str, Any] | None:
    """A flat summary cannot authenticate a certificate or ledger by itself."""
    from paperstudio.patch.export import _read

    try:
        raw = _read(Path(st.project.project_dir) / "artifacts" / name)
        digest = st.evidence_pointers.get(name)
        if digest or name in {"v8/release_certificate.json", "v10/rationale_ledger.json", "v10/calibration.json"}:
            if hashlib.sha256(raw).hexdigest() != digest:
                return None
        data = json.loads(raw)
        return data if _matches_snapshot(st, data) else None
    except (OSError, ValueError):
        return None


def _bound_analysis(st: ProjectState) -> dict[str, Any] | None:
    try:
        analysis = PaperAnalysisPipeline.load_analysis_artifact(st.project.project_dir)
    except (ValueError, OSError):
        return None
    if (not isinstance(analysis, dict) or analysis.get("analysis_binding") != st.analysis_binding
            or analysis.get("project_id") != st.project.id
            or analysis.get("project_revision_id") != st.project_revision_id):
        return None
    # These two audits depend on the selection as well as on the source tree.
    return {k: v for k, v in analysis.items() if k not in {"best_paper_audit", "coherence_audit"}}


def _tex_metrics(st: ProjectState, tree: dict[str, bytes]) -> dict[str, Any] | None:
    if st.project.format != "latex":
        return None
    from paperstudio.manuscript.binding import measure_tree

    return measure_tree(st, tree)


def _source_metrics(svc: PaperStudioService, st: ProjectState) -> dict[str, Any]:
    tree = _verified_sources(svc, st)
    return compute_document_metrics(_root_nodes_only(st), tex_metrics=_tex_metrics(st, tree))


def _verified_pdfs(svc: PaperStudioService, st: ProjectState, mode: str) -> dict[str, bytes]:
    """Only use content-addressed bytes. Flat artifacts may belong to other revisions."""
    store = svc._store(st.project.id)
    pdfs = {}
    original = st.companion_pdf_sha256
    if st.project.format in {"pdf", "pdf_compare"}:
        original = next(f.sha256 for f in st.files if not is_comparison(f.path) and f.media_type == "application/pdf")
    if original:
        pdfs["original"] = store.read_object(original)
    if st.revised_pdf_sha256 and st.rendered_compile_mode == mode and not st.revised_pdf_stale:
        pdfs["revised"] = store.read_object(st.revised_pdf_sha256)
    return pdfs


def _render_hashes(svc: PaperStudioService, st: ProjectState) -> dict[str, str]:
    """Use the PNG hashes bound to this revision, never hashes inferred from mutable aliases."""
    from paperstudio.storage.snapshot import _page_hash, layout_digests, prewarm_layout

    store = svc._store(st.project.id)
    pdfs = layout_digests(st)
    if st.revised_pdf_stale and st.project.format != "pdf_compare":
        pdfs.pop("after", None)
    pages = [p for p in st.pdf_pages if p.side in pdfs]
    if any(not _page_hash(store, st, page, pdfs[page.side]) for page in pages):
        # Legacy imports lack PNG receipts. Rebuild from the verified source PDF.
        prewarm_layout(store, st)
    hashes = {}
    for page in pages:
        name = page.image_filename
        sha = _page_hash(store, st, page, pdfs[page.side])
        if name != f"{page.side}_p{page.page:03d}.png" or name in hashes or not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("Invalid rendered page receipt")
        hashes[name] = sha
    return hashes


def _audit_snapshot(
    st: ProjectState,
    revision: MaterializedRevision | None,
    analysis: dict[str, Any] | None,
    tree: dict[str, bytes],
    tex_metrics: dict[str, Any] | None,
    pdfs: dict[str, bytes],
) -> dict[str, Any]:
    from paperstudio.editorial.best_paper_audit import audit_against_best_paper_standard
    from paperstudio.ingest.tex_pages import bind_pages
    from paperstudio.patch.companion import assess_companion

    primary = {f.id for f in st.files if not is_comparison(f.path)}
    after_nodes = None
    revised_tex_metrics = None
    if revision is not None:
        after_nodes = [n for n in revision.nodes if n.anchor.source_file_id in primary]
        revised_tree = {f.path: revision.merged[f.id] for f in st.files}
        revised_tex_metrics = _tex_metrics(st, revised_tree)
        if revised_tex_metrics and "revised" in pdfs:
            revised_tex_metrics = bind_pages(revised_tex_metrics, revised_tree, pdfs["revised"])
    alignment = None
    if st.project.format not in {"pdf", "pdf_compare"} and "original" in pdfs:
        prior = st.companion_assessment
        compiled = bool(prior.get("compiled_from_source") and
                        prior.get("source_sha256") == st.analysis_binding.get("manuscript_sha256") and
                        prior.get("pdf_sha256") == hashlib.sha256(pdfs["original"]).hexdigest())
        alignment = assess_companion(st, pdfs["original"], compiled_from_source=compiled, objects=tree)
        if tex_metrics and alignment.get("causal_attribution"):
            tex_metrics = bind_pages(tex_metrics, tree, pdfs["original"])
    narrative = (analysis or {}).get("narrative") or {}
    with tempfile.TemporaryDirectory() as temp:
        paths = {}
        for key, raw in pdfs.items():
            if key == "original" and alignment is not None and not alignment.get("causal_attribution"):
                continue
            paths[key] = Path(temp) / f"{key}.pdf"
            paths[key].write_bytes(raw)
        audit = audit_against_best_paper_standard(
            _root_nodes_only(st), paper_type=narrative.get("detected_paper_type") or "overall",
            domain=narrative.get("detected_domain") or "", pdf_path=paths.get("original"),
            revised_nodes=after_nodes, revised_pdf_path=paths.get("revised"),
            tex_metrics=tex_metrics, revised_tex_metrics=revised_tex_metrics,
        )
    if alignment is not None:
        audit["companion_pdf_alignment"] = alignment
    if revision is not None:
        audit["revised_source_sha256"] = {
            f.path: hashlib.sha256(revision.merged[f.id]).hexdigest() for f in st.files
            if f.id in primary and f.encoding is not None
        }
    return audit


def _anonymous_reports(
    st: ProjectState, merged: dict[str, Any], lang: str, citations: dict[str, Any],
) -> tuple[str, str]:
    """Allow only revised manuscript excerpts and counts. Never project the private audit."""
    primary = {f.id for f in st.files if not is_comparison(f.path) and f.encoding is not None}
    excerpts = [
        block["text"] for block in merged.get("blocks", [])
        if block["anchor"]["source_file_id"] in primary and block.get("text")
        and block["text"] != block.get("original_text")
    ]
    count = len(merged.get("selected_ids", []))
    keys = citations.get("total_cited_keys")
    if lang == "en":
        title = "Paper Studio · Anonymous review brief"
        summary = f"Unique citation keys {keys if keys is not None else 'unknown'} · {count} selected changes."
        prompt = "For ChatGPT or a human reviewer, which claims need clearer evidence or tighter scope?"
    else:
        title = "Paper Studio · 匿名审阅摘要"
        summary = f"唯一引用键 {keys if keys is not None else '未知'} · 已选用 {count} 项修改，以下仅展示修改后的正文片段。"
        prompt = "请 ChatGPT 或审阅者指出哪些结论还需补充证据或明确适用范围。"
    # Indented code blocks preserve TeX while keeping embedded markup inert.
    snippets = ["\n".join("    " + line for line in text.splitlines()) for text in excerpts]
    md = "\n\n".join([f"# {title}", summary, *snippets, prompt, ""])
    body = "".join(f"<pre>{html.escape(text)}</pre>" for text in excerpts)
    report = (
        f'<!doctype html><html lang="{lang}"><meta charset="utf-8"><title>{title}</title>'
        f'<body><h1>{title}</h1><p>{summary}</p>{body}<p>{prompt}</p></body></html>'
    )
    return md, report


def _collect_review_payload_pure(
    svc: PaperStudioService,
    project_id: str,
    mode: Literal["preview", "accepted"] = "preview",
    *,
    corpus: ExemplarCorpus | None = None,
    lang: Literal["en", "zh-CN"] = "zh-CN",
    export_mode: ExportMode = "anonymous",
    return_revision: bool = False,
):
    corp = corpus if corpus is not None else get_default_corpus()

    st, mv, revision = svc.review_snapshot(project_id, mode)
    tree = _verified_sources(svc, st)
    analysis = _bound_analysis(st)
    ex_ids = {eid for p in st.proposals for eid in p.exemplar_ids}
    ex_map = {eid: rec.model_dump(mode="json") for eid, rec in corp.get_many(ex_ids).items()}
    from paperstudio.release.review import _citation_audit, _citation_counts

    # A saved online check belongs to the import. Re-evaluate the selected
    # source bytes before producing either standalone or bundled summaries.
    revised = {f.path: revision.merged[f.id] for f in st.files}
    cit_dict = _citation_counts(st, revised) if export_mode == "anonymous" else _citation_audit(st, revised, export_mode)
    st_dict = st.model_dump(mode="json")
    mv_dict = mv.model_dump(mode="json")
    pdfs = _verified_pdfs(svc, st, mode)
    audit = _audit_snapshot(st, revision, analysis, tree, _tex_metrics(st, tree), pdfs)
    if audit.get("revised_profile") is not None and "citation_layers" in cit_dict:
        audit["revised_profile"]["citation_layers"] = cit_dict["citation_layers"]
    analysis = {**(analysis or {}), "analysis_binding": st.analysis_binding, "best_paper_audit": audit}
    if export_mode == "anonymous":
        from paperstudio.release.anonymity import redact_metadata, scan_export_bytes

        st_dict, mv_dict, analysis, ex_map, cit_dict = redact_metadata(
            [st_dict, mv_dict, analysis, ex_map, cit_dict], project_dir=st.project.project_dir,
        )
        st_dict["project"]["name"] = "Anonymous manuscript"
        md, html_doc = _anonymous_reports(st, mv_dict, lang, cit_dict)
        scan_export_bytes(md.encode(), name="review.md", project_dir=st.project.project_dir)
        scan_export_bytes(html_doc.encode(), name="report.html", project_dir=st.project.project_dir)
    elif export_mode == "private_audit":
        md = render_review_markdown(st_dict, mv_dict, analysis, ex_map, cit_dict, lang=lang)
        html_doc = render_standalone_html_report(st_dict, mv_dict, analysis, lang=lang)
    else:
        raise ValueError("Unknown export mode")
    payload = st, mv, st_dict, mv_dict, analysis, cit_dict, md, html_doc, pdfs
    return (*payload, revision) if return_revision else payload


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
    corpus = get_default_corpus()
    pipeline = PaperAnalysisPipeline(corpus=corpus)
    work_dir = Path(workspace_root) if workspace_root else (Path.home() / ".paperstudio" / "workspaces")
    work_dir.mkdir(parents=True, exist_ok=True)

    # Registry of known projects across restarts (locked + atomic temp-file replace!)
    registry_file = work_dir / "projects_registry.json"
    registry_lock = threading.Lock()
    audit_cache: dict[tuple[Any, ...], tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]]] = {}
    audit_cache_lock = threading.Lock()
    active_sse_tasks: set[asyncio.Task[Any]] = set()

    def _load_registry() -> list[str]:
        with registry_lock:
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
        with registry_lock:
            tmp_fd, tmp_name = tempfile.mkstemp(prefix=".reg-", suffix=".json", dir=str(work_dir))
            try:
                with os.fdopen(tmp_fd, "w", encoding="utf-8") as fh:
                    json.dump(unique, fh, ensure_ascii=False, indent=2)
                os.replace(tmp_name, registry_file)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise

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
            svc.load_project(pdir, restore_layout=False)
            return
        raise HTTPException(status_code=404, detail=f"Project not found: {project_id}")

    def _safe_project_slug(raw: str) -> str:
        slug = re.sub(r"[^A-Za-z0-9._-]+", "_", raw).strip("._-")
        return (slug[:48] or "paper")

    def _handle_service_error(exc: Exception) -> None:
        if isinstance(exc, VersionConflict):
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        if isinstance(exc, FileNotFoundError):
            raise HTTPException(status_code=404, detail="Requested project artifact not found") from exc
        if isinstance(exc, KeyError):
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if isinstance(exc, ConsentRequired):
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)}) from exc
        if isinstance(exc, ProviderError):
            raise HTTPException(status_code=502, detail=_provider_failure(exc)) from exc
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ------------------------------------------------------------------
    # System & Environment
    # ------------------------------------------------------------------

    # Routes are fixed at startup. A later build cannot enable a fallback-only
    # app, but a mounted bundle can disappear or be restored while it runs.
    static_root = STATIC_DIR.resolve() if _offline_frontend_ready() else None

    def _frontend_index() -> Path | None:
        if static_root is not None and _offline_frontend_ready(static_root):
            return static_root / "index.html"
        return None

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "environment": _detect_environment(frontend_ready=_frontend_index() is not None),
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
            raise HTTPException(status_code=400, detail=f"Source file not found: {src}")
        if req.project_dir:
            pdir = Path(req.project_dir).expanduser()
        elif (src / "project.sqlite3").is_file():
            pdir = src
        else:
            src_hash = hashlib.sha256(str(src.resolve()).encode("utf-8")).hexdigest()[:10]
            pdir = work_dir / f"{_safe_project_slug(src.stem)}_{src_hash}.paperproject"
        try:
            resumed = (pdir / "project.sqlite3").is_file()
            if resumed:
                proj = svc.load_project(pdir)
            else:
                comp_pdf = Path(req.companion_pdf).expanduser() if req.companion_pdf else _find_companion_pdf(src)
                proj = svc.open_project(
                    src, project_dir=pdir, compare_path=req.compare_path, name=req.name, companion_pdf=comp_pdf,
                )
            st = svc.get_state(proj.id)
            notice: dict[str, Any] = {"resumed_existing_project": resumed}
            warnings = list(st.warnings)
            if resumed and not src.samefile(pdir):
                existing, incoming = _resume_source_digests(src, st)
                if existing != incoming:
                    warning = (
                        "Resumed the existing project. The incoming manuscript differs from the saved source "
                        "and was not imported. To import it separately, upload the manuscript or choose "
                        "a new project directory."
                    )
                    notice.update(existing_source_sha256=existing, incoming_source_sha256=incoming, warning=warning)
                    warnings.append(warning)
            _register_project(proj.id, proj.project_dir)
            return {
                "project": proj.model_dump(mode="json"),
                "metrics": _source_metrics(svc, st),
                "warnings": warnings,
                **notice,
            }
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/load")
    def load_project(req: LoadProjectReq) -> dict[str, Any]:
        pdir = Path(req.project_dir).expanduser()
        if not pdir.is_dir():
            raise HTTPException(status_code=400, detail=f"Project directory not found: {pdir}")
        try:
            proj = svc.load_project(pdir)
            _register_project(proj.id, proj.project_dir)
            st = svc.get_state(proj.id)
            return {
                "project": proj.model_dump(mode="json"),
                "metrics": _source_metrics(svc, st),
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
        """Upload a .tex, .md, .txt, .pdf, or multi-file LaTeX .zip directly in browser (sandboxed & cleaned up)."""
        filename = Path(file.filename or "manuscript.md").name
        suffix = Path(filename).suffix.lower()
        if suffix not in (".tex", ".md", ".txt", ".pdf", ".zip"):
            raise HTTPException(status_code=400, detail=f"Unsupported file format: {suffix} (expected .tex/.md/.txt/.pdf/.zip)")

        main_bytes = await file.read()
        compare_name = Path(compare_file.filename).name if (compare_file and compare_file.filename) else None
        compare_bytes = await compare_file.read() if compare_name else None
        companion_name = Path(companion_pdf.filename).name if (companion_pdf and companion_pdf.filename) else None
        companion_bytes = await companion_pdf.read() if companion_name else None

        def _ingest_sync() -> dict[str, Any]:
            with tempfile.TemporaryDirectory(prefix="paperstudio-upload-", dir=str(work_dir)) as tmp_dir:
                staging = Path(tmp_dir)
                saved_path = staging / filename
                saved_path.write_bytes(main_bytes)

                compare_saved = None
                if compare_name and compare_bytes is not None:
                    compare_saved = staging / ("compare_" + compare_name)
                    compare_saved.write_bytes(compare_bytes)

                companion_saved = None
                if companion_name and companion_bytes is not None:
                    companion_saved = staging / ("companion_" + companion_name)
                    companion_saved.write_bytes(companion_bytes)

                entry_path = saved_path
                if suffix == ".zip":
                    extract_dir = staging / "unpacked"
                    extract_dir.mkdir(parents=True, exist_ok=True)
                    _safe_extract_zip(saved_path, extract_dir)
                    entry_path = _find_tex_entrypoint(extract_dir, preferred=entrypoint)
                    if companion_saved is None:
                        companion_saved = _find_companion_pdf(entry_path)

                proj_name = (name or Path(filename).stem).strip() or "Untitled"
                pdir = work_dir / f"{_safe_project_slug(proj_name)}_{uuid.uuid4().hex[:10]}.paperproject"
                open_kwargs: dict[str, Any] = {
                    "project_dir": pdir,
                    "compare_path": compare_saved,
                    "name": proj_name,
                }
                if suffix == ".zip":
                    open_kwargs["source_bundle"] = True
                if companion_saved and companion_saved.is_file() and hasattr(svc, "attach_pdf"):
                    open_kwargs["companion_pdf"] = companion_saved
                proj = svc.open_project(entry_path, **open_kwargs)
                _register_project(proj.id, proj.project_dir)
                st = svc.get_state(proj.id)
                return {
                    "project": proj.model_dump(mode="json"),
                    "metrics": _source_metrics(svc, st),
                    "warnings": st.warnings,
                }

        try:
            return await anyio.to_thread.run_sync(_ingest_sync)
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
            raise HTTPException(status_code=501, detail="PDF attachment is not enabled in the core service.")
        filename = Path(file.filename or "original.pdf").name
        if Path(filename).suffix.lower() != ".pdf":
            raise HTTPException(status_code=400, detail="Please upload a .pdf file.")
        pdf_bytes = await file.read()

        def _attach_sync() -> dict[str, Any]:
            with tempfile.TemporaryDirectory(prefix="paperstudio-pdf-", dir=str(work_dir)) as tmp_dir:
                saved = Path(tmp_dir) / filename
                saved.write_bytes(pdf_bytes)
                st = svc.attach_pdf(project_id, saved)
                return {"state": st.model_dump(mode="json")}

        try:
            return await anyio.to_thread.run_sync(_attach_sync)
        except Exception as exc:
            _handle_service_error(exc)
            raise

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
        pdir = Path(st.project.project_dir)
        try:
            tree = _verified_sources(svc, st)
            pdfs = _verified_pdfs(svc, st, st.rendered_compile_mode or "preview")
            render_hashes = _render_hashes(svc, st)
        except (ValueError, OSError) as exc:
            _handle_service_error(exc)
            raise
        analysis = _bound_analysis(st)
        root_nodes = _root_nodes_only(st)
        tex_metrics = _tex_metrics(st, tree)
        metrics = compute_document_metrics(root_nodes, tex_metrics=tex_metrics)

        # Hydrate referenced exemplars in ONE batched query (eliminates N+1!)
        ex_ids = {eid for p in st.proposals for eid in p.exemplar_ids}
        exemplars_map = {eid: rec.model_dump(mode="json") for eid, rec in corpus.get_many(ex_ids).items()}

        # Content-hash PDF image URLs so proposal decisions NEVER invalidate 30 MB of cached browser PNGs!
        before_rendered_sha = hashlib.sha256(pdfs["original"]).hexdigest() if "original" in pdfs else None
        after_rendered_sha = None
        after_rendered_role = None
        if "revised" in pdfs:
            after_rendered_sha = hashlib.sha256(pdfs["revised"]).hexdigest()
            after_rendered_role = f"compiled_{st.rendered_compile_mode}"
        elif st.project.format == "pdf_compare":
            after_rendered_sha = next(
                (f.sha256 for f in st.files if is_comparison(f.path) and f.media_type == "application/pdf"), None,
            )
            after_rendered_role = "comparison_reference" if after_rendered_sha else None
        pdf_pages: dict[str, list[dict[str, Any]]] = {"before": [], "after": []}
        for meta in sorted(st.pdf_pages, key=lambda x: (x.side, x.page)):
            side = "after" if meta.side == "after" else "before"
            digest = after_rendered_sha if side == "after" else before_rendered_sha
            if digest:
                render_sha = render_hashes[meta.image_filename]
                pdf_pages[side].append({
                    "page": meta.page,
                    "width": meta.width,
                    "height": meta.height,
                    "filename": meta.image_filename,
                    "render_sha256": render_sha,
                    "url": f"/api/projects/{project_id}/render/{meta.image_filename}?sha={render_sha}",
                })

        citation_audit_dict: dict[str, Any] | None = None
        try:
            from paperstudio.citation.verifier import load_citation_audit, verify_project_citations

            cached_cit = load_citation_audit(pdir, state=st)
            if cached_cit is None:
                cached_cit = verify_project_citations(st, online=False)
            citation_audit_dict = cached_cit.model_dump(mode="json")
        except Exception:
            citation_audit_dict = None

        # Verify object bytes even on cache hits. A changed filesystem alias
        # or a re-used mtime must never authenticate a previous assessment.
        cache_key = (
            project_id, st.project_revision_id, st.project.version,
            tuple(sorted(st.analysis_binding.items())), before_rendered_sha, after_rendered_sha,
            after_rendered_role, hashlib.sha256(json.dumps(analysis, sort_keys=True).encode()).hexdigest(),
        )
        with audit_cache_lock:
            cached_audits = audit_cache.get(cache_key)
        if cached_audits is not None:
            best_paper_audit_dict, coherence_audit_dict, v8_mat_edges = cached_audits
        else:
            from paperstudio.editorial.coherence import audit_merged_manuscript_coherence, build_coherence_charter

            revision = mv = None
            v8_mat_edges = []
            preview_pdfs = {key: raw for key, raw in pdfs.items() if key == "original"}
            try:
                snap, mv, preview = svc.review_snapshot(project_id, "preview")
            except (ValueError, OSError):
                # A blocked selection has no valid revised manuscript.
                pass
            else:
                if snap.project_revision_id != st.project_revision_id or snap.project.version != st.project.version:
                    raise HTTPException(status_code=409, detail="Project changed during assessment")
                if st.proposals or st.rendered_compile_mode == "preview":
                    revision = preview
                    if not snap.revised_pdf_stale and snap.rendered_compile_mode == "preview" and "revised" in pdfs:
                        preview_pdfs["revised"] = pdfs["revised"]
                    v8_mat_edges = [e.model_dump(mode="json") for e in revision.alignment_edges]
            try:
                best_paper_audit_dict = _audit_snapshot(st, revision, analysis, tree, tex_metrics, preview_pdfs)
            except (ValueError, OSError, RuntimeError):
                best_paper_audit_dict = None
            coherence_audit_dict = None
            if mv is not None:
                nar_dict = (analysis or {}).get("narrative")
                charter = build_coherence_charter(
                    root_nodes, nar_dict, best_paper_audit_dict,
                    epistemic_model=(nar_dict or {}).get("epistemic_model") or st.epistemic_model,
                )
                coherence_audit_dict = audit_merged_manuscript_coherence(
                    root_nodes, mv, st.proposals, st.dependencies, charter=charter,
                    before_profile=(best_paper_audit_dict or {}).get("profile"),
                    after_profile=(best_paper_audit_dict or {}).get("revised_profile"),
                )

            if best_paper_audit_dict is not None:
                with audit_cache_lock:
                    if len(audit_cache) >= _STATE_AUDIT_CACHE_MAX:
                        audit_cache.pop(next(iter(audit_cache)))
                    audit_cache[cache_key] = (best_paper_audit_dict, coherence_audit_dict, v8_mat_edges)
        if analysis is not None:
            analysis.update(best_paper_audit=best_paper_audit_dict, coherence_audit=coherence_audit_dict)

        blind_report_dict: dict[str, Any] | None = None
        try:
            from paperstudio.eval.blind_lab import load_blind_review_report

            blind_report_dict = load_blind_review_report(pdir)
            if not _matches_snapshot(st, blind_report_dict):
                blind_report_dict = None
        except Exception:
            blind_report_dict = None

        diagnosis_plan_dict = PaperAnalysisPipeline.load_diagnosis_plan(pdir)
        per_edit_scores_dict = PaperAnalysisPipeline.load_per_edit_scores(pdir)
        if not _matches_snapshot(st, diagnosis_plan_dict):
            diagnosis_plan_dict = None
        if not _matches_snapshot(st, per_edit_scores_dict):
            per_edit_scores_dict = None

        # Load persisted v8/v10 sidecars — NEVER synthesize a fake green verified certificate!
        v8_tournament_dict = _current_sidecar(st, "v8/tournament.json")
        v8_discovery_dict = _current_sidecar(st, "v8/discovery_workbench.json")
        v8_cert_dict = _current_sidecar(st, "v8/release_certificate.json")
        v10_ledger_dict = _current_sidecar(st, "v10/rationale_ledger.json")
        v10_calibration_dict = _current_sidecar(st, "v10/calibration.json")

        # Authoritative unified v10 CandidateAssessment (same kernel as preflight & export!)
        v10_assessment_dict: dict[str, Any] | None = None
        try:
            compiled_cert_hash = (
                v8_cert_dict.get("candidate_hash")
                if isinstance(v8_cert_dict, dict)
                and (v8_cert_dict.get("evidence_digests") or {}).get("rendered_pdf")
                else None
            )
            assessment = svc.assess_candidate(
                project_id,
                mode="accepted",
                read_only=True,
                compile_pdf=bool(compiled_cert_hash),
                gate3_report=per_edit_scores_dict,
                reviewed_hash=compiled_cert_hash,
            )
            v10_assessment_dict = assessment.model_dump(mode="json")
        except Exception as exc:
            v10_assessment_dict = {
                "candidate_hash": "",
                "mode": "accepted",
                "materialization_status": "FAILED",
                "guard_status": "BLOCK",
                "baseline_clean": False,
                "claim_audit_certified": False,
                "draft_eligible": False,
                "verified_eligible": False,
                "blocking_reasons": [{"code": "assessment_failed", "message": str(exc)}],
                "missing_evidence": [],
            }

        # Map AlignmentEdge records cleanly to frontend UI format, marking inferred fallback honestly!
        node_page_before: dict[str, int | None] = {
            n.id: n.anchor.pdf_page for n in st.nodes if n.anchor and n.anchor.pdf_page
        }
        v8_edges_ui: list[dict[str, Any]] = []
        for idx_e, ed in enumerate(v8_mat_edges, 1):
            orig_ids = [str(a.get("node_id") or "") for a in (ed.get("source_anchors") or []) if a.get("node_id")]
            orig_pg = next((node_page_before.get(nid) for nid in orig_ids if node_page_before.get(nid)), None)
            v8_edges_ui.append({
                "edge_id": str(ed.get("edge_id") or f"E-{idx_e:02d}"),
                "source_anchors": list(ed.get("source_anchors") or []),
                "revised_file_id": str(ed.get("revised_file_id") or ""),
                "revised_char_start": int(ed.get("revised_char_start") or 0),
                "revised_char_end": int(ed.get("revised_char_end") or 0),
                "relation_type": str(ed.get("relation_type") or "REWRITE"),
                "claim_ids": list(ed.get("claim_ids") or []),
                "evidence_ids": list(ed.get("evidence_ids") or []),
                "original_node_ids": orig_ids,
                "revised_node_ids": list(ed.get("revised_node_ids") or []),
                "original_pdf_page": orig_pg,
                "revised_pdf_page": ed.get("revised_pdf_page"),
                "localization_confidence": str(ed.get("localization_confidence") or "exact"),
                "provenance_kind": "compiled",
            })
        if not v8_edges_ui and st.proposals:
            for idx_p, prop in enumerate(st.proposals, 1):
                if prop.kind in ("keep", "scientific_gap"):
                    continue
                orig_pg = next((a.pdf_page for a in prop.source_anchors if a.pdf_page), None)
                rev_pg = prop.after_pdf_page
                if orig_pg or rev_pg:
                    v8_edges_ui.append({
                        "edge_id": f"E-{idx_p:02d}",
                        "source_anchors": [a.model_dump(mode="json") for a in prop.source_anchors],
                        "revised_file_id": prop.source_anchors[0].source_file_id if prop.source_anchors else "",
                        "revised_char_start": 0,
                        "revised_char_end": 0,
                        "relation_type": prop.kind.upper(),
                        "claim_ids": list(prop.claim_ids),
                        "evidence_ids": [],
                        "original_node_ids": [a.node_id for a in prop.source_anchors if a.node_id],
                        "revised_node_ids": [],
                        "original_pdf_page": orig_pg,
                        "revised_pdf_page": rev_pg,
                        "localization_confidence": str(prop.after_pdf_match_confidence or prop.match_confidence or "inferred"),
                        "provenance_kind": "inferred_fallback",
                    })

        v11_snapshot_dict = read_current_venue_audit(svc, st)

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
            "pdf_digests": {
                "before": before_rendered_sha,
                "after": after_rendered_sha,
                "after_role": after_rendered_role,
            },
            "latex_macros": _extract_latex_macros(st),
            "v8_tournament": v8_tournament_dict,
            "v8_discovery_workbench": v8_discovery_dict,
            "v8_alignment_edges": v8_edges_ui,
            "v8_release_certificate": v8_cert_dict,
            "v10_assessment": v10_assessment_dict,
            "v10_rationale_ledger": v10_ledger_dict,
            "v10_calibration": v10_calibration_dict,
            "v11_snapshot": v11_snapshot_dict,
        }

    @app.post("/api/projects/{project_id}/v11-audit")
    def v11_audit(project_id: str, req: V11AuditRequest | None = None) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            return audit_project_venue(svc, project_id, req or V11AuditRequest())
        except (OSError, ValueError, KeyError, RuntimeError, ImportError, OverflowError) as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/metrics")
    def project_metrics(project_id: str, mode: Literal["preview", "accepted"] = "preview") -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            return svc.project_metrics(project_id, mode=mode)
        except Exception as exc:
            _handle_service_error(exc)
            raise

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
    def get_rendered_image(
        project_id: str,
        filename: str,
        request: Request,
        sha: str | None = None,
        render_sha256: str | None = None,
    ) -> Response:
        from paperstudio.patch.export import _read
        from paperstudio.storage.snapshot import layout_digests

        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        try:
            expected = _render_hashes(svc, st).get(filename)
        except (ValueError, OSError) as exc:
            raise HTTPException(status_code=409, detail="Rendered page could not be verified") from exc
        if not expected:
            raise HTTPException(status_code=410 if sha or render_sha256 else 404, detail="Rendered page not found")
        supplied = request.query_params.getlist("sha") + request.query_params.getlist("render_sha256")
        if not supplied or any(value != expected for value in supplied):
            raise HTTPException(status_code=409, detail="Rendered page changed. Refresh the project state.")
        side = filename.split("_", 1)[0]
        pdf_digest = layout_digests(st)[side]
        folder = svc._store(project_id).project_dir / "artifacts"
        for target in (folder / "by-sha256" / pdf_digest / filename, folder / "render" / filename):
            try:
                raw = _read(target)
            except (OSError, ValueError):
                continue
            # Hash the bytes actually sent, including on conditional GET.
            if hashlib.sha256(raw).hexdigest() == expected:
                break
        else:
            raise HTTPException(status_code=409, detail="Rendered bytes disagree with the project snapshot")
        etag = f'"{expected}"'
        headers = {"ETag": etag, "Cache-Control": "private, max-age=3600, immutable"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(content=raw, media_type="image/png", headers=headers)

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
                "log": compile_log_tail(log or "", 2000),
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
        cfg = AnalysisConfig(
            provider=req.provider,
            model=req.model,
            base_url=req.base_url,
            api_key=req.api_key,
            consent_granted=req.granted,
        )
        provider = build_provider_from_config(cfg)
        gw = svc.provider_gateway(project_id)
        consent = gw.set_consent(provider, req.granted)
        return {
            "consent": consent.model_dump(mode="json"),
            "disclosure": provider.disclosure,
            "tier": provider.tier,
            "endpoint": provider.endpoint,
        }

    def _prepare_analysis_config(cfg: AnalysisRequest) -> AnalysisConfig:
        # Mark even an omitted cap as explicit. Older exhaustive pipelines otherwise
        # derive a finite limit based on the number of waves.
        updates: dict[str, Any] = {"max_requests": cfg.max_requests}
        if (cfg.provider == "offline" or cfg.harness_count == 1 or cfg.review_harness_mode == "single_harness"
                or cfg.peer_provider == "none"):
            updates.update(peer_provider="none", peer_model="", peer_api_key="", peer_base_url="",
                           review_harness_mode="single_harness")
            if cfg.provider == "offline" or cfg.review_harness_mode == "single_harness":
                updates.update(harness_count=1)
        return cfg.model_copy(update=updates)

    def run_bound_analysis(project_id, config, **kwargs):
        from paperstudio.manuscript.binding import bind_state

        binding = bind_state(svc.get_state(project_id))
        outcome = pipeline.run(svc, project_id, config, **kwargs)
        return svc.bind_analysis_result(project_id, binding, outcome)

    def _provider_failure(exc: ProviderError) -> dict[str, str]:
        return {"code": "provider_error", "provider_code": exc.code, "message": str(exc)}

    @app.post("/api/projects/{project_id}/analyze")
    def analyze_project(project_id: str, cfg: AnalysisRequest) -> dict[str, Any]:
        _ensure_loaded(project_id)
        safe_cfg = _prepare_analysis_config(cfg)
        try:
            return run_bound_analysis(project_id, safe_cfg)
        except ConsentRequired as exc:
            raise HTTPException(
                status_code=403,
                detail={"code": "consent_required", "disclosure": str(exc)},
            )
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=_provider_failure(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/diagnose")
    def diagnose_project(project_id: str, cfg: AnalysisRequest) -> dict[str, Any]:
        """Explicit Gate-1 Diagnosis-Only endpoint (lists macro + micro issues for approval BEFORE editing)."""
        _ensure_loaded(project_id)
        safe_cfg = _prepare_analysis_config(cfg).model_copy(update={"workflow_stage": "diagnose_only"})
        try:
            return run_bound_analysis(project_id, safe_cfg)
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)})
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail=_provider_failure(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.put("/api/projects/{project_id}/diagnosis-plan")
    def update_diagnosis_plan(project_id: str, req: UpdateDiagnosisPlanReq) -> dict[str, Any]:
        """Save user's Gate-1 issue approval selections via the single verified `approve_diagnosis_plan` kernel."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        pdir = Path(st.project.project_dir)
        existing = PaperAnalysisPipeline.load_diagnosis_plan(pdir)
        try:
            plan_data = dict(existing) if existing else None
            if req.issues is not None:
                if plan_data is None:
                    plan_data = {
                        "workflow_stage": "diagnose_only",
                        "manuscript_sha256": manuscript_sha256(st),
                        "issues": req.issues,
                    }
                else:
                    plan_data = {**plan_data, "issues": req.issues}
            approved_ids = req.approved_issue_ids
            if approved_ids is None and req.issues is not None:
                approved_ids = [
                    str(it["issue_id"])
                    for it in req.issues
                    if isinstance(it, dict) and it.get("approved", True) is True
                ]
            updated = pipeline.approve_diagnosis_plan(
                svc, project_id, approved_ids=approved_ids, plan_data=plan_data,
            )
            return {"diagnosis_plan": updated}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/diagnosis-plan/import")
    async def import_diagnosis_plan(project_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        """Import an externally discussed & approved `01_APPROVAL_PLAN.json` with strict sha256 & bundle validation."""
        _ensure_loaded(project_id)
        raw = await file.read()

        def _import_sync() -> dict[str, Any]:
            plan = json.loads(raw.decode("utf-8-sig"))
            if not isinstance(plan, dict) or not isinstance(plan.get("issues"), list):
                raise ValueError("Invalid diagnosis plan JSON: missing 'issues' list")
            approved_ids = [
                str(it["issue_id"])
                for it in plan["issues"]
                if isinstance(it, dict) and it.get("approved", True) is True
            ]
            updated = pipeline.approve_diagnosis_plan(
                svc, project_id, approved_ids=approved_ids, plan_data=plan,
            )
            return {"diagnosis_plan": updated}

        try:
            return await anyio.to_thread.run_sync(_import_sync)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid approval plan JSON: {exc}")

    @app.post("/api/projects/{project_id}/score-edits")
    def score_edits_route(project_id: str, cfg: AnalysisRequest) -> dict[str, Any]:
        """Trigger Gate-3 independent per-edit scoring (1 or 2 harnesses) directly from Web Studio."""
        _ensure_loaded(project_id)
        safe_cfg = _prepare_analysis_config(cfg)
        if safe_cfg.provider == "offline":
            raise HTTPException(status_code=400, detail="Independent per-edit scoring requires an LLM provider (not offline).")
        dual = safe_cfg.peer_provider != "none" and safe_cfg.review_harness_mode != "single_harness"
        try:
            scores = pipeline.score_edits_independently(svc, project_id, safe_cfg, dual_harness=dual)
            return {"per_edit_scores": scores}
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)})
        except ProviderError as exc:
            raise HTTPException(status_code=502, detail={"code": "provider_error", "message": str(exc)})
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/analyze/stream")
    async def analyze_project_stream(project_id: str, cfg: AnalysisRequest, request: Request) -> StreamingResponse:
        _ensure_loaded(project_id)
        safe_cfg = _prepare_analysis_config(cfg)
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def on_prog(stage: str, message: str, pct: int) -> None:
            # The pipeline may announce "done" even after a scientific stop.
            # Only the bound outcome can authorize a terminal event.
            if stage in {"done", "complete", "halted_stop_gate", "partial", "incomplete_truncated", "hold", "blocked"}:
                return
            if not loop.is_closed():
                loop.call_soon_threadsafe(
                    queue.put_nowait, {"event": "progress", "stage": stage, "message": message, "percent": pct}
                )

        def worker() -> None:
            try:
                outcome = run_bound_analysis(project_id, safe_cfg, on_progress=on_prog)
                if not loop.is_closed():
                    loop.call_soon_threadsafe(
                        queue.put_nowait, {"event": outcome["execution_status"], "outcome": outcome}
                    )
            except ConsentRequired as exc:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        {"event": "error", "code": "consent_required", "message": str(exc)},
                    )
            except ProviderError as exc:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(queue.put_nowait, {"event": "error", **_provider_failure(exc)})
            except Exception as exc:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        {"event": "error", "code": "analysis_failed", "message": str(exc)},
                    )
            finally:
                if not loop.is_closed():
                    loop.call_soon_threadsafe(queue.put_nowait, None)

        task = asyncio.create_task(asyncio.to_thread(worker))
        active_sse_tasks.add(task)
        task.add_done_callback(active_sse_tasks.discard)

        async def event_gen():
            try:
                while True:
                    if await request.is_disconnected():
                        task.cancel()
                        break
                    try:
                        item = await asyncio.wait_for(queue.get(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    if item is None:
                        break
                    yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(event_gen(), media_type="text/event-stream")

    # ------------------------------------------------------------------
    # Review Decisions, Custom Edit, Reset, Regenerate, Undo/Redo, Restore
    # ------------------------------------------------------------------

    @app.post("/api/projects/{project_id}/rollback")
    def rollback_project(project_id: str, req: VersionedReq | None = None) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.rollback_project(project_id, expected_version=req.expected_version if req else None)
            return st.model_dump(mode="json")
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/rollback-preview")
    def rollback_preview(project_id: str) -> dict[str, Any]:
        """Compare verified import and active source bytes without applying a rollback."""
        from paperstudio.storage.snapshot import read_original_bundle

        _ensure_loaded(project_id)
        current = svc.get_state(project_id)
        try:
            original, objects = read_original_bundle(svc._store(project_id).project_dir)
            before = {file.path: objects[file.id] for file in original.files}
            after = _verified_sources(svc, current)
        except Exception as exc:
            _handle_service_error(exc)
            raise
        binaries = {f.path for state in (original, current) for f in state.files if f.encoding is None}
        return {
            "project_version": current.project.version,
            "files": [
                {
                    "path": path, "is_binary": path in binaries,
                    "original_sha256": hashlib.sha256(before[path]).hexdigest() if path in before else None,
                    "current_sha256": hashlib.sha256(after[path]).hexdigest() if path in after else None,
                }
                for path in sorted(before.keys() | after.keys())
            ],
        }

    @app.post("/api/projects/{project_id}/rollback-group")
    def rollback_group(project_id: str, req: AcceptGroupReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        if any(not pid.strip() for pid in req.proposal_ids) or len(set(req.proposal_ids)) != len(req.proposal_ids):
            raise HTTPException(status_code=422, detail="Proposal IDs must be nonempty and unique")
        try:
            st = svc.rollback_group(project_id, req.proposal_ids, expected_version=req.expected_version)
            return st.model_dump(mode="json")
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/accept-group")
    def accept_group(project_id: str, req: AcceptGroupReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        if any(not pid.strip() for pid in req.proposal_ids) or len(set(req.proposal_ids)) != len(req.proposal_ids):
            raise HTTPException(status_code=422, detail="Proposal IDs must be nonempty and unique")
        try:
            st = svc.accept_group(project_id, req.proposal_ids, expected_version=req.expected_version)
            return st.model_dump(mode="json")
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/proposals/batch-decide")
    def batch_decide_proposals_route(project_id: str, req: BatchDecideReq) -> dict[str, Any]:
        """Batch accept/reject/defer proposals using unified `select_safe_pass_proposals` (respects Gate 3 + deps)."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        decisions = dict(req.decisions)
        skipped: list[dict[str, Any]] = []
        if req.accept_all_pass:
            gate3 = PaperAnalysisPipeline.load_per_edit_scores(st.project.project_dir)
            allowed_hashes = svc.valid_gate3_candidate_hashes(project_id, mode="preview")
            safe_decisions, skipped = select_safe_pass_proposals(
                st,
                gate3_report=gate3,
                allowed_candidate_hashes=allowed_hashes,
                require_binding=True,
            )
            decisions = dict(safe_decisions)
        if not decisions:
            return {"state": st.model_dump(mode="json"), "updated_count": 0, "skipped": skipped}
        try:
            version = req.expected_version
            if req.accept_all_pass and version is None:
                version = st.project.version
            new_st = svc.batch_decide_proposals(project_id, decisions, expected_version=version,
                                                actor="auto_pass" if req.accept_all_pass else "author")
            return {"state": new_st.model_dump(mode="json"), "updated_count": len(decisions), "skipped": skipped}
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/reading-status")
    def set_reading_status_route(project_id: str, proposal_id: str, req: ReadingStatusReq) -> dict[str, Any]:
        """Persist researcher reading progress ('unread' | 'reviewed' | 'question' | 'discuss_external')."""
        _ensure_loaded(project_id)
        try:
            st = svc.set_reading_status(project_id, proposal_id, req.reading_status)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/sync-source")
    async def sync_external_source_route(
        project_id: str,
        file: UploadFile = File(...),
        relative_path: str | None = Form(None),
        expected_version: int | None = Form(None),
    ) -> dict[str, Any]:
        """Sync an exact binary or text source file and invalidate stale sidecars."""
        _ensure_loaded(project_id)
        raw_bytes = await file.read()

        def _sync_work() -> dict[str, Any]:
            st = svc.get_state(project_id)
            if relative_path:
                target_rel = relative_path.replace("\\", "/")
            else:
                # A browser usually sends only the basename. Never infer a target
                # when two included chapters have the same filename.
                name = file.filename or ""
                matches = [f.path for f in st.files if not is_comparison(f.path) and
                           (f.path == name or Path(f.path).name == name)]
                if len(matches) != 1:
                    raise ValueError("Upload filename has no unique source match. Specify relative_path.")
                target_rel = matches[0]
            new_st = svc.sync_external_source(
                project_id, {target_rel: raw_bytes},
                expected_version=st.project.version if expected_version is None else expected_version,
            )
            return {"state": new_st.model_dump(mode="json"), "synced_path": target_rel}

        try:
            return await anyio.to_thread.run_sync(_sync_work)
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/export-preflight")
    def export_preflight(
        project_id: str, export_kind: Literal["auto", "verified", "draft"] = "auto",
    ) -> dict[str, Any]:
        """Unified export preflight backed by `service.get_export_preflight` + Gate 3 score checks."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        gate3 = PaperAnalysisPipeline.load_per_edit_scores(st.project.project_dir)
        core = svc.get_export_preflight(project_id, gate3_report=gate3, export_kind=export_kind)
        actionable = [p for p in st.proposals if p.kind not in ("keep", "scientific_gap") and (p.suggested_ops or p.custom_ops)]
        return {
            **core,
            "total_proposals": len(st.proposals),
            "actionable_count": len(actionable),
            "pending_count": sum(1 for p in actionable if p.status == "pending"),
            "rejected_count": sum(1 for p in actionable if p.status == "reject"),
            "deferred_count": sum(1 for p in actionable if p.status == "deferred"),
            "validation_status": (core.get("validation") or {}).get("status", "PASS"),
        }

    @app.get("/api/projects/{project_id}/proposals/{proposal_id}/signoff-preflight")
    def signoff_preflight_route(project_id: str, proposal_id: str) -> dict[str, Any]:
        """Return dependency closure, signable codes, and hard blockers before author scientific sign-off."""
        _ensure_loaded(project_id)
        try:
            return svc.get_signoff_preflight(project_id, proposal_id)
        except Exception as exc:
            _handle_service_error(exc)
            raise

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
                revert_to_suggested=req.revert_to_suggested,
            )
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/edit")
    def edit_proposal(project_id: str, proposal_id: str, req: EditProposalReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.edit_proposal(
                project_id, proposal_id, new_text=req.actual_replacement_text, expected_version=req.expected_version,
                rationale=req.rationale, edit_instruction=req.edit_instruction,
            )
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/reset")
    def reset_proposal(project_id: str, proposal_id: str, req: VersionedReq | None = None) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            st = svc.reset_proposal(project_id, proposal_id, expected_version=req.expected_version if req else None)
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            _handle_service_error(exc)
            raise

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
                accept_dependencies=req.accept_dependencies or None,
            )
            return {"state": st.model_dump(mode="json")}
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.post("/api/projects/{project_id}/proposals/{proposal_id}/regenerate")
    def regenerate_proposal(project_id: str, proposal_id: str, req: RegenerateReq) -> dict[str, Any]:
        _ensure_loaded(project_id)
        safe_cfg = _prepare_analysis_config(req.config)
        try:
            st = pipeline.regenerate_single(svc, project_id, proposal_id, req.instruction, safe_cfg)
            return {"state": st.model_dump(mode="json")}
        except ConsentRequired as exc:
            raise HTTPException(status_code=403, detail={"code": "consent_required", "disclosure": str(exc)})
        except Exception as exc:
            _handle_service_error(exc)
            raise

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

    @app.post("/api/projects/{project_id}/v8/materialize")
    def v8_materialize_route(project_id: str, req: V8MaterializeReq) -> dict[str, Any]:
        """P1 Materialize & Re-Ingest actual revised files, computing candidate hash H_C, claim audit & provenance edges."""
        _ensure_loaded(project_id)
        try:
            rev = svc.materialize_and_reingest(
                project_id,
                mode=req.mode,
                compile_pdf=req.compile_pdf,
                shared_policy=req.shared_policy,
            )
            st = svc.get_state(project_id)
            v8_dir = Path(st.project.project_dir) / "artifacts" / "v8"
            v8_dir.mkdir(parents=True, exist_ok=True)
            summary = {
                "mode": req.mode,
                "candidate_hash": rev.fingerprint.candidate_hash,
                "fingerprint": rev.fingerprint.model_dump(mode="json"),
                "reverse_verified": rev.reverse_verified,
                "validation": rev.validation.model_dump(mode="json"),
                "claim_audit": rev.claim_audit.model_dump(mode="json"),
                "alignment_edges": [e.model_dump(mode="json") for e in rev.alignment_edges],
                "revised_nodes_count": len(rev.nodes),
                "compiler_status": rev.compiler_status,
                "compiled_pdf_sha256": rev.compiled_pdf_sha256,
                "warnings": rev.warnings,
            }
            (v8_dir / "materialized_latest.json").write_text(
                json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return summary
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/projects/{project_id}/v8/tournament/select")
    def v8_select_tournament_route(project_id: str, req: V8SelectRouteReq) -> dict[str, Any]:
        """Authorize a feasible Gate 1 v8.0 Architecture Tournament route."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        t_path = Path(st.project.project_dir) / "artifacts" / "v8" / "tournament.json"
        if not t_path.is_file():
            raise HTTPException(status_code=404, detail="No v8.0 tournament artifact exists for this project.")
        t_data = _current_sidecar(st, "v8/tournament.json")
        if t_data is None:
            raise HTTPException(status_code=409, detail="Tournament is stale or unreadable")
        routes = list(t_data.get("routes") or [])
        if not routes:
            routes = [
                *(t_data.get("admissible_routes") or []),
                *(t_data.get("eliminated_routes") or []),
            ]
        match = next((r for r in routes if r.get("route_id") == req.route_id), None)
        if not match:
            raise HTTPException(status_code=404, detail=f"Unknown route_id: {req.route_id}")
        if match.get("feasible") is not True:
            raise HTTPException(status_code=400, detail=f"Route {req.route_id} was eliminated for scientific fidelity risk and cannot be authorized.")
        t_data["selected_route_id"] = req.route_id
        t_path.write_text(json.dumps(t_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return {"v8_tournament": t_data}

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
        gate3 = PaperAnalysisPipeline.load_per_edit_scores(st.project.project_dir)
        cert_obj = None
        cert_path = Path(st.project.project_dir) / "artifacts" / "v8" / "release_certificate.json"
        if cert_path.is_file():
            try:
                from paperstudio.models import ReleaseCertificate

                cert_obj = ReleaseCertificate.model_validate_json(cert_path.read_text(encoding="utf-8"))
            except Exception:
                cert_obj = None
        try:
            res = svc.export_project(
                project_id,
                out_dir,
                compile_tex=req.compile_tex,
                shared_policy=req.shared_policy,
                export_kind=req.export_kind,
                export_mode=req.export_mode,
                include_report=True,
                release_certificate=cert_obj,
                gate3_report=gate3,
            )
            # Reports are sanitized and staged atomically with the exported tree.
            data = res.model_dump(mode="json")
            report_path = Path(res.output_dir) / "paperstudio_report.html"
            report_str = str(report_path) if res.success and report_path.is_file() else None
            data["report_html_path"] = report_str
            data["html_report"] = report_str
            return data
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/projects/{project_id}/report.html")
    def download_html_report(
        project_id: str,
        mode: Literal["preview", "accepted"] = "accepted",
        lang: DownloadLanguage = "zh-CN",
        export_mode: ExportMode = "anonymous",
    ) -> HTMLResponse:
        _ensure_loaded(project_id)
        try:
            *_, content, _pdfs = _collect_review_payload_pure(
                svc, project_id, mode=mode, corpus=corpus, lang=_report_language(lang), export_mode=export_mode,
            )
        except Exception as exc:
            _handle_service_error(exc)
            raise
        return HTMLResponse(content=content)

    @app.get("/api/projects/{project_id}/review-brief.md")
    def download_review_markdown(
        project_id: str,
        mode: Literal["preview", "accepted"] = "preview",
        lang: DownloadLanguage = "zh-CN",
        export_mode: ExportMode = "anonymous",
    ) -> Response:
        _ensure_loaded(project_id)
        try:
            _, _, state_dict, _, _, _, md, _, _ = _collect_review_payload_pure(
                svc, project_id, mode=mode, corpus=corpus, lang=_report_language(lang), export_mode=export_mode,
            )
        except Exception as exc:
            _handle_service_error(exc)
            raise
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", state_dict["project"]["name"]).strip("_") or "paper"
        fname = f"{safe_stem}_review_for_chatgpt.md"
        return Response(
            content=md.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename=\"{fname}\"; filename*=UTF-8''{quote(fname)}"},
        )

    @app.get("/api/projects/{project_id}/review-bundle.zip")
    async def download_review_bundle_zip(
        project_id: str,
        mode: Literal["preview", "accepted"] = "preview",
        lang: DownloadLanguage = "zh-CN",
        export_mode: ExportMode = "anonymous",
    ) -> Response:
        _ensure_loaded(project_id)
        try:
            zip_name, payload = await anyio.to_thread.run_sync(
                lambda: build_review_bundle_bytes(svc, project_id, mode=mode, corpus=corpus, lang=_report_language(lang), export_mode=export_mode)
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=500, detail=str(exc))
        except ValueError as exc:
            _handle_service_error(exc)
            raise
        return Response(
            content=payload,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=\"{zip_name}\"; filename*=UTF-8''{quote(zip_name)}"},
        )

    @app.get("/api/projects/{project_id}/diagnosis-bundle.zip")
    async def download_diagnosis_plan_bundle_zip(
        project_id: str,
        lang: DownloadLanguage = "zh-CN",
        export_mode: ExportMode = "anonymous",
    ) -> Response:
        """Export Gate-1 Pre-Edit Diagnosis & Approval Review Bundle (lists ALL issues for approval BEFORE editing)."""
        _ensure_loaded(project_id)
        try:
            zip_name, payload = await anyio.to_thread.run_sync(
                lambda: build_diagnosis_bundle_bytes(svc, project_id, corpus=corpus, lang=_report_language(lang), export_mode=export_mode)
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=500, detail=str(exc))
        except ValueError as exc:
            _handle_service_error(exc)
            raise
        return Response(
            content=payload,
            media_type="application/zip",
            headers={"Content-Disposition": f"attachment; filename=\"{zip_name}\"; filename*=UTF-8''{quote(zip_name)}"},
        )

    @app.get("/api/projects/{project_id}/citations")
    def get_project_citations(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        from paperstudio.citation.verifier import load_citation_audit, save_citation_audit, verify_project_citations

        rep = load_citation_audit(Path(st.project.project_dir), state=st)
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

    @app.get("/api/v9/laws")
    def v9_three_layer_laws(track: str = "overall") -> dict[str, Any]:
        """Return the v9.0 179-paper 3-layer (Semantic Genome x Distributional Flow x 42-Symbol) laws."""
        from paperstudio.corpus.benchmarks import format_v9_three_layer_prompt_en, get_v9_three_layer_standard

        std = get_v9_three_layer_standard(track)
        std["prompt_constitution_en"] = format_v9_three_layer_prompt_en(track)
        return std

    @app.get("/api/v10/standard")
    def v10_first_principles_standard(track: str = "overall") -> dict[str, Any]:
        """Return Paper Studio v10.0 First-Principles Constitution, 12 Eligible Routes & 179-paper data."""
        from paperstudio.corpus.benchmarks import (
            format_v10_first_principles_prompt_en,
            get_v9_three_layer_standard,
        )
        from paperstudio.v10.eligibility import TWELVE_ELIGIBLE_ROUTES

        std = get_v9_three_layer_standard(track)
        std["schema_version"] = "10.0"
        std["prompt_constitution_en"] = format_v10_first_principles_prompt_en(track)
        std["twelve_eligible_routes"] = [r.model_dump(mode="json") for r in TWELVE_ELIGIBLE_ROUTES]
        return std

    @app.get("/api/projects/{project_id}/v10/assessment")
    def v10_project_assessment(
        project_id: str,
        mode: Literal["preview", "accepted"] = "accepted",
        compile_pdf: bool | None = None,
    ) -> dict[str, Any]:
        """Return the single authoritative CandidateAssessment (identical kernel to preflight & export)."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        gate3 = PaperAnalysisPipeline.load_per_edit_scores(st.project.project_dir)
        cert_hash: str | None = None
        if mode == "accepted" and (cert_obj := _current_sidecar(st, "v8/release_certificate.json")):
            if (cert_obj.get("evidence_digests") or {}).get("rendered_pdf"):
                cert_hash = cert_obj.get("candidate_hash")
        use_compile = bool(cert_hash) if compile_pdf is None else compile_pdf
        assessment = svc.assess_candidate(
            project_id,
            mode=mode,
            read_only=True,
            compile_pdf=use_compile,
            gate3_report=gate3,
            reviewed_hash=cert_hash if use_compile else None,
        )
        return assessment.model_dump(mode="json")

    @app.post("/api/projects/{project_id}/v10/certify")
    def v10_certify_release(project_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Issue and persist a real cryptographic release_certificate.json if verified_eligible."""
        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        body = payload or {}
        gate3 = PaperAnalysisPipeline.load_per_edit_scores(st.project.project_dir)
        try:
            cert = svc.certify_release(
                project_id,
                expected_hash=body.get("expected_hash"),
                compile_pdf=bool(body.get("compile_pdf", False)),
                gate3_report=gate3,
            )
            return cert.model_dump(mode="json")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/projects/{project_id}/v10/ledger")
    def v10_get_rationale_ledger(project_id: str) -> dict[str, Any]:
        """Load and verify the persisted operation-level RationaleLedger for this project."""
        _ensure_loaded(project_id)
        from paperstudio.editorial.rationale_ledger import RationaleLedger, verify_rationale_ledger

        st = svc.get_state(project_id)
        lpath = Path(st.project.project_dir) / "artifacts" / "v10" / "rationale_ledger.json"
        data = _current_sidecar(st, "v10/rationale_ledger.json")
        if not lpath.is_file() or data is None:
            return {"exists": False, "ledger": None, "verification": None}
        ledger = RationaleLedger.model_validate(data)
        verification = verify_rationale_ledger(ledger, source_nodes=st.nodes, claims=st.claims)
        return {
            "exists": True,
            "ledger": ledger.model_dump(mode="json"),
            "verification": verification.model_dump(mode="json"),
        }

    @app.put("/api/projects/{project_id}/v10/ledger")
    def v10_put_rationale_ledger(
        project_id: str, payload: dict[str, Any], compile_pdf: bool = False,
    ) -> dict[str, Any]:
        """Persist only ledgers that cover the current accepted candidate."""
        _ensure_loaded(project_id)
        from paperstudio.editorial.rationale_ledger import RationaleLedger
        from paperstudio.v10 import ReconstructionOrchestrator

        try:
            ledger = RationaleLedger.model_validate(payload)
            verification = ReconstructionOrchestrator(svc).save_ledger(project_id, ledger, compile_pdf=compile_pdf)
        except (ValueError, KeyError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not verification.passed:
            raise HTTPException(status_code=422, detail=verification.model_dump(mode="json"))
        return {
            "saved": True,
            "ledger": ledger.model_dump(mode="json"),
            "verification": verification.model_dump(mode="json"),
        }

    @app.get("/api/projects/{project_id}/v9-audit")
    def v9_project_audit(
        project_id: str,
        track: str = "theory",
        mode: Literal["preview", "accepted"] = "preview",
    ) -> dict[str, Any]:
        """Run Paper Studio v10.0 whole-manuscript multi-file Baseline Audit + Exploratory Flow Diagnostics."""
        _ensure_loaded(project_id)
        from paperstudio.v9.baseline_audit import audit_manuscript_baseline, expand_latex_includes
        from paperstudio.v9.semantic_flow import audit_subtraction_and_voice

        st = svc.get_state(project_id)
        store = svc._store(project_id)
        entry_file = next((f for f in st.files if f.path == st.project.entrypoint), st.files[0] if st.files else None)
        if entry_file is None:
            raise HTTPException(status_code=400, detail="Project has no source files")

        orig_files_map: dict[str, str] = {}
        for f in st.files:
            if is_comparison(f.path):
                continue
            try:
                orig_files_map[f.path] = store.read_object(f.sha256).decode("utf-8", errors="replace")
            except Exception:
                continue
        orig_tex = orig_files_map.get(entry_file.path) or store.read_object(entry_file.sha256).decode("utf-8", errors="replace")

        # NEVER silently swallow materialization failures and substitute orig_tex!
        try:
            rev = svc.materialize_and_reingest(project_id, mode=mode, compile_pdf=False)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Candidate materialization failed: {exc}")

        rev_files_map: dict[str, str] = {}
        for f in st.files:
            if is_comparison(f.path):
                continue
            raw_b = rev.merged.get(f.id)
            if raw_b is not None:
                rev_files_map[f.path] = raw_b.decode("utf-8", errors="replace")
            elif f.path in orig_files_map:
                rev_files_map[f.path] = orig_files_map[f.path]
        rev_tex = rev_files_map.get(entry_file.path, orig_tex)
        candidate_hash = rev.fingerprint.candidate_hash

        proj_root = Path(st.project.project_dir)
        comp_ids = {f.id for f in st.files if is_comparison(f.path)}
        orig_root_nodes = [n for n in st.nodes if n.anchor.source_file_id not in comp_ids]
        rev_root_nodes = [n for n in rev.nodes if n.anchor.source_file_id not in comp_ids]
        base_audit_orig = audit_manuscript_baseline(
            orig_tex,
            nodes=orig_root_nodes,
            source_files=orig_files_map,
            entrypoint=entry_file.path,
            project_root=proj_root,
        )
        base_audit_rev = audit_manuscript_baseline(
            rev_tex,
            nodes=rev_root_nodes,
            source_files=rev_files_map,
            entrypoint=entry_file.path,
            project_root=proj_root,
        )
        expanded_orig, _, _, _ = expand_latex_includes(
            orig_tex, source_files=orig_files_map, entrypoint=entry_file.path, project_root=proj_root,
        )
        expanded_rev, _, _, _ = expand_latex_includes(
            rev_tex, source_files=rev_files_map, entrypoint=entry_file.path, project_root=proj_root,
        )
        flow_orig = audit_subtraction_and_voice(expanded_orig, track=track)
        flow_rev = audit_subtraction_and_voice(expanded_rev, track=track, baseline_source_tex=expanded_orig)
        return {
            "schema_version": "10.0",
            "project_id": project_id,
            "mode": mode,
            "track": flow_rev.track,
            "candidate_hash": candidate_hash,
            "materialization_error": None,
            "baseline_before": base_audit_orig.model_dump(mode="json"),
            "baseline_after": base_audit_rev.model_dump(mode="json"),
            "semantic_flow_before": flow_orig.model_dump(mode="json"),
            "semantic_flow_after": flow_rev.model_dump(mode="json"),
        }

    @app.get("/api/corpus/stats")
    def corpus_stats() -> dict[str, Any]:
        empirical = None
        try:
            bm = load_empirical_benchmarks()
            empirical = {
                "schema_version": bm.get("schema_version"),
                "corpus": bm.get("corpus"),
                "control_group_n": (bm.get("control_group") or {}).get("n", 0),
                "provenance": {
                    k: (bm.get("provenance") or {}).get(k)
                    for k in ("total_pdfs_measured", "control_pdfs_measured", "unified_parser", "rebuilt_v80_at", "rebuilt_v71_at")
                },
            }
        except Exception:
            empirical = None
        return {"index": corpus.stats(), "empirical_pdf_stats": empirical}

    def _build_knowledge_tables_payload(schema_version: str) -> dict[str, Any]:
        """Return all 4 strictly separated knowledge tables with live SHA-256 provenance, 2x2 grid & sensitivity bounds."""
        from importlib.resources import files as _res_files
        from paperstudio.corpus.knowledge import load_knowledge_tables

        tables = load_knowledge_tables()
        payload = tables.model_dump(mode="json")
        payload["schema_version"] = schema_version
        payload["table_data_version"] = "14.0"
        payload["source_sha256"] = hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        try:
            reaudit_raw = _res_files("paperstudio.corpus").joinpath("data", "corpus_v13_full_reaudit.json").read_bytes()
            reaudit = json.loads(reaudit_raw)
            payload["reaudit_sha256"] = hashlib.sha256(reaudit_raw).hexdigest()
            payload["grid_2x2_extractor_x_classifier"] = reaudit.get("grid_2x2_extractor_x_classifier")
            payload["missing_case_sensitivity_bounds"] = reaudit.get("missing_case_sensitivity_bounds")
            payload["extended_structural_metrics_v14"] = reaudit.get("extended_structural_metrics_v14")
            payload["v13_to_v14_correction_diff_count"] = reaudit.get("v13_to_v14_correction_diff_count", 0)
        except Exception:
            pass
        return payload

    @app.get("/api/v13/knowledge-tables")
    def v13_knowledge_tables() -> dict[str, Any]:
        return _build_knowledge_tables_payload("13.0")

    @app.get("/api/v14/knowledge-tables")
    def v14_knowledge_tables() -> dict[str, Any]:
        return _build_knowledge_tables_payload("14.0")

    @app.post("/api/projects/{project_id}/research/runs")
    def run_research(project_id: str, req: ResearchRunReq) -> dict[str, Any]:
        """Run synchronously in FastAPI's worker pool, sharing the CLI and MCP service."""
        _ensure_loaded(project_id)
        if req.mode == "live":
            if not req.consent_granted:
                raise HTTPException(status_code=403, detail={
                    "code": "consent_required", "disclosure": "Live research sends manuscript evidence to the provider.",
                })
            if req.provider == "offline":
                raise HTTPException(status_code=422, detail="Live research requires a model provider")
        try:
            return svc.run_research(project_id, **req.model_dump())
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/research/runs/latest")
    def latest_research(project_id: str) -> dict[str, Any]:
        return get_research_run(project_id, None)

    @app.get("/api/projects/{project_id}/research/runs/{run_id}")
    def get_research_run(project_id: str, run_id: str | None) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            return svc.get_research(project_id, run_id=run_id)
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/candidate-tree")
    def get_candidate_tree(project_id: str) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            return svc.get_candidate_tree(project_id)
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/candidate-tree/rejected")
    def rejected_pool(project_id: str) -> dict[str, Any]:
        tree = get_candidate_tree(project_id)
        return {key: tree[key] for key in ("project_id", "version", "rejected_pool")}

    @app.post("/api/projects/{project_id}/candidate-tree/{candidate_id}/revive")
    def revive_candidate(
        project_id: str, candidate_id: str, req: VersionedReq | None = None,
    ) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            return svc.revive_candidate(project_id, candidate_id, expected_version=req.expected_version if req else None)
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/trace")
    def get_trace(project_id: str, run_id: str | None = None) -> dict[str, Any]:
        _ensure_loaded(project_id)
        try:
            return svc.get_trace(project_id, run_id=run_id)
        except Exception as exc:
            _handle_service_error(exc)
            raise

    @app.get("/api/projects/{project_id}/research-analysis")
    def project_research_analysis(project_id: str) -> dict[str, Any]:
        """Return research findings, execution provenance and the five-pass audit."""
        _ensure_loaded(project_id)
        return svc.research_analysis(project_id)

    @app.post("/api/projects/{project_id}/research-analysis")
    def audit_research_analysis(project_id: str, ledger: dict[str, Any]) -> dict[str, Any]:
        """Audit a supplied five-pass ledger against the current manuscript."""
        _ensure_loaded(project_id)
        try:
            return svc.research_analysis(project_id, ledger=ledger)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/api/projects/{project_id}/research-propagation")
    def project_research_propagation(
        project_id: str, req: ResearchPropagationReq, dry_run: bool = False, clear: bool = False,
    ) -> dict[str, Any]:
        """Execute and persist upstream evidence change propagation to dependent interventions & prompt blocks."""
        from paperstudio.research.expression_track import (
            build_research_bundle,
            propagate_evidence_change,
            save_persisted_evidence_freeze,
        )

        _ensure_loaded(project_id)
        st = svc.get_state(project_id)
        dry_run = dry_run or req.dry_run
        clear = clear or req.clear
        base_bundle = build_research_bundle(st, apply_persisted_freezes=not clear)
        changed_ids = [] if clear else req.changed_evidence_ids
        updated, impact = propagate_evidence_change(
            base_bundle,
            trigger_table=req.trigger_table,
            changed_evidence_ids=changed_ids,
            freeze_on_conflict=req.freeze_on_conflict,
            before_values=req.before_values,
            after_values=req.after_values,
        )
        persist = not dry_run and (clear or (req.freeze_on_conflict and bool(changed_ids)))
        if persist:
            save_persisted_evidence_freeze(
                st.project.project_dir, trigger_table=req.trigger_table,
                changed_evidence_ids=changed_ids, clear=clear,
            )
        cum_frozen = [iv.intervention_id for iv in updated.expression_track.interventions if iv.frozen_by_upstream_conflict]
        impact = impact.model_copy(
            update={
                "frozen_intervention_ids": cum_frozen,
                "before_after_summary": {
                    **impact.before_after_summary,
                    "newly_frozen_ids": list(impact.frozen_intervention_ids),
                    "cumulative_frozen_ids": cum_frozen,
                    "frozen_count": len(cum_frozen),
                },
            }
        )
        return {
            "bundle": updated.model_dump(mode="json"), "impact": impact.model_dump(mode="json"),
            "dry_run": dry_run, "clear": clear, "persisted": persist,
        }

    @app.post("/api/projects/{project_id}/research-propagation/clear")
    def clear_research_propagation(
        project_id: str, req: ResearchPropagationReq | None = None, dry_run: bool = False,
    ) -> dict[str, Any]:
        request = ResearchPropagationReq(clear=True, dry_run=dry_run or bool(req and req.dry_run))
        return project_research_propagation(project_id, request)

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
        nodes_dicts = [n.model_dump(mode="json") for n in _root_nodes_only(st)]
        bundle = BlindEvaluator.probe(st.project.name, nodes_dicts, target_node_id=req.target_node_id, out_dir=out_dir)
        data = bundle.model_dump(mode="json")
        data["saved_dir"] = str(out_dir)
        return data

    # ------------------------------------------------------------------
    # Static Bundled Offline Frontend (React + Vite + local KaTeX)
    # ------------------------------------------------------------------

    @app.get("/")
    def serve_root() -> Response:
        index = _frontend_index()
        if index is not None:
            return FileResponse(index)
        return JSONResponse({
            "name": "Paper Studio API",
            "version": __version__,
            "note": "Frontend bundle unavailable. Run `npm run build` in `frontend/` and restart the server.",
        })

    if static_root is not None:
        assets_dir = static_root / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = (static_root / full_path).resolve()
            if candidate != static_root / "index.html" and candidate.is_relative_to(static_root) and candidate.is_file():
                return FileResponse(str(candidate))
            return serve_root()

    return app
