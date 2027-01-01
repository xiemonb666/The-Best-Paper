"""Unified Paper Studio CLI — shares the exact same service & storage as Studio UI and Skill."""

from __future__ import annotations

import json
import platform
import sys
import webbrowser
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Optional
from uuid import uuid4

import typer
import uvicorn
from rich.console import Console
from rich.table import Table

from paperstudio import __version__
from paperstudio.corpus.benchmarks import load_empirical_benchmarks
from paperstudio.corpus.profiles import get_editorial_brief
from paperstudio.corpus.store import RetrievalQuery, get_default_corpus
from paperstudio.editorial.diagnostics import compute_document_metrics
from paperstudio.editorial.pipeline import AnalysisConfig, AnalysisOutcome, PaperAnalysisPipeline
from paperstudio.eval.blind_lab import BlindEvaluator, save_blind_review_report
from paperstudio.models import ProjectState
from paperstudio.providers import ConsentRequired, ProviderError
from paperstudio.resources import get_handbook_path, get_skill_dir
from paperstudio.server.app import (
    _detect_environment,
    _find_companion_pdf,
    build_diagnosis_bundle_bytes,
    build_review_bundle_bytes,
    create_app,
)
from paperstudio.service import PaperStudioService, select_safe_pass_proposals
from paperstudio.storage import VersionConflict

app = typer.Typer(
    name="paperstudio",
    help="Paper Studio — 本地优先的科研论文科学主张核查、阅读体验诊断与交互改稿工作台。",
    no_args_is_help=True,
)
corpus_app = typer.Typer(help="检索与查看经原文核验的顶级科研论文精选案例库。")
blind_app = typer.Typer(help="11 项盲读探针生成、匿名配对与分通道评分工具。")
app.add_typer(corpus_app, name="corpus")
app.add_typer(blind_app, name="blind")

console = Console()


class _CLIAnalysisConfig(AnalysisConfig):
    # Retain requested width on older pipeline builds, which otherwise
    # silently discard unknown configuration fields.
    if "harness_count" not in AnalysisConfig.model_fields:
        harness_count: int = 1


def _check_output_limit(value: int | None) -> int | None:
    if value is not None and "max_output_tokens" not in AnalysisConfig.model_fields:
        raise typer.BadParameter("当前分析引擎不支持自定义输出上限，请更新到 v16。")
    return value


def _load_service_and_project(project_dir: Path) -> tuple[PaperStudioService, str]:
    svc = PaperStudioService()
    proj = svc.load_project(project_dir)
    return svc, proj.id


@contextmanager
def _cli_errors(*, json_out: bool = False) -> Iterator[None]:
    """Emit operation errors as JSON when requested, otherwise use stderr."""
    try:
        yield
    except typer.Exit:
        raise
    except ProviderError as exc:
        consent_needed = isinstance(exc, ConsentRequired)
        if json_out:
            error = {"error": exc.code}
            if exc.finish_reason == "length":
                error["execution_status"] = "incomplete_truncated"
            typer.echo(json.dumps(error, ensure_ascii=False))
        elif consent_needed:
            typer.echo(f"Explicit consent required: {exc}. Re-run with --consent after reviewing data flow.", err=True)
        else:
            typer.echo(f"Provider call failed: {exc}", err=True)
        raise typer.Exit(2 if consent_needed else 1) from exc
    except typer.BadParameter as exc:
        if not json_out:
            raise
        typer.echo(json.dumps({"error": str(exc)}, ensure_ascii=False))
        raise typer.Exit(2) from exc
    except (OSError, ValueError, KeyError, RuntimeError, OverflowError, ImportError) as exc:
        if json_out:
            typer.echo(json.dumps({"error": str(exc)}, ensure_ascii=False))
        else:
            prefix = "Version conflict" if isinstance(exc, VersionConflict) else "Operation failed"
            typer.echo(f"{prefix}: {exc}", err=True)
        raise typer.Exit(1) from exc


def _command_errors(command: Callable[..., None]) -> Callable[..., None]:
    """Forward Typer's --json option to the operation error handler."""
    @wraps(command)
    def run(*args: Any, **kwargs: Any) -> None:
        with _cli_errors(json_out=kwargs.get("json_out", False)):
            command(*args, **kwargs)

    return run


def _read_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise typer.BadParameter(f"{path} 必须包含一个 JSON 对象")
    return data


def _issue_ids(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    return [item.strip() for item in raw.split(",") if item.strip()]


def _validate_export_mode(export_mode: str) -> None:
    if export_mode not in ("anonymous", "private_audit"):
        raise typer.BadParameter("--export-mode must be anonymous | private_audit")


def _revision_info(state: ProjectState) -> dict[str, Any]:
    return {
        "version": state.project.version,
        **state.model_dump(mode="json", include={"project_revision_id", "invalidation", "analysis_binding"}),
    }


def _run_analysis(
    svc: PaperStudioService, pid: str, config: AnalysisConfig, *, json_out: bool,
) -> AnalysisOutcome:
    from paperstudio.manuscript.binding import bind_state

    def progress(stage: str, message: str, percent: int) -> None:
        # Older pipelines also emitted "done" at a stop gate. Only the bound
        # outcome can tell us whether a run actually finished.
        if stage not in {"done", "complete"} and percent < 100:
            console.print(f"[cyan][{percent:3d}%][/cyan] {message}")

    source = bind_state(svc.get_state(pid))
    outcome = PaperAnalysisPipeline().run(
        svc, pid, config,
        on_progress=None if json_out else progress,
    )
    state = svc.get_state(pid)
    if source != bind_state(state):
        raise ValueError("Analysis inputs changed. Re-run the analysis against the current manuscript.")
    bound = svc.bind_analysis_result(pid, source, outcome)
    # Binding also checks the stored provider receipts for truncation.
    # Never overwrite that terminal state with an earlier pipeline status.
    status = bound["execution_status"]
    if json_out:
        payload = {**_revision_info(state), **bound}
        typer.echo(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2))
    else:
        typer.echo(f"run_id={bound['run_id']} execution_source={bound['execution_source']}")
    if status != "complete":
        if not json_out:
            typer.echo(f"分析已停止（execution_status={status}）", err=True)
            for warning in outcome.warnings:
                typer.echo(f"警告：{warning}", err=True)
        raise typer.Exit(1)
    return outcome


def _use_peer(provider: str, peer_provider: str, harnesses: int | None = None) -> bool:
    if provider == "offline" and peer_provider != "none":
        raise typer.BadParameter("offline 模式禁止配置外部 --peer-provider")
    if harnesses is not None and harnesses > 1 and peer_provider == "none":
        typer.echo(f"警告：--harnesses {harnesses} 未指定 --peer-provider，仅使用主模型配置。", err=True)
    return peer_provider != "none" and harnesses != 1


def _score_edits(
    svc: PaperStudioService, pid: str, config: _CLIAnalysisConfig, *, dual: bool,
) -> dict[str, Any]:
    """Run isolated sessions, publishing one report only after every batch returns."""
    width = config.harness_count
    if width == 1 or (width == 2 and dual):
        return PaperAnalysisPipeline().score_edits_independently(svc, pid, config, dual_harness=dual)

    from paperstudio.patch.export import _check_links

    initial = svc.get_state(pid)
    collected = []

    def check_revision(state: ProjectState) -> None:
        if (state.project.id, state.project.version, state.project_revision_id) != (
            pid, initial.project.version, initial.project_revision_id,
        ):
            raise ValueError("Project changed during independent scoring. Re-run against the current edits.")

    class Collector(PaperAnalysisPipeline):
        @staticmethod
        def _save_score_report(state, batches, *args, **kwargs):
            check_revision(state)
            for label, batch in batches:
                collected.append((f"h{len(collected) + 1}::{label.partition('::')[-1]}", batch))
            return {}

    pipeline = Collector()
    # Reuse the pipeline's closed-book prompts, consent and project-wide
    # budget. The gateway bypasses its cache for each isolated score task.
    while len(collected) < width:
        check_revision(svc.get_state(pid))
        before = len(collected)
        paired = dual and width - before >= 2
        count = 2 if paired else 1
        current = config.model_copy(update={"harness_count": count})
        pipeline.score_edits_independently(svc, pid, current, dual_harness=paired)
        if len(collected) != before + count:
            raise ValueError("Unexpected number of independent score batches.")

    # The pipeline writer persists its result as a side effect. Stage it off
    # the live path until the final revision check and atomic publication.
    destination = Path(initial.project.project_dir) / "artifacts" / "analysis" / "per_edit_scores.json"
    _check_links(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staging = initial.model_copy(update={"project": initial.project.model_copy(update={"project_dir": tmp})})
        report = PaperAnalysisPipeline._save_score_report(
            staging, collected, config.language_for_explanations,
            evaluation_run_id=uuid4().hex, required_harness_count=width,
        )
        report["review_harness_mode"] = "multi_session_isolated"
        staged = Path(tmp) / destination.name
        staged.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2), encoding="utf-8")
        with svc._store(pid).atomic() as head:
            check_revision(head)
            staged.replace(destination)
    return report


def _recent_health() -> dict[str, dict[str, Any]]:
    """Probe packaged data and features without opening a user project or contacting a provider."""
    health: dict[str, dict[str, Any]] = {}
    try:
        from paperstudio.corpus.knowledge import load_knowledge_tables

        tables = load_knowledge_tables()
        counts = {name: len(table.rows) for name, table in tables}
        health["v13_knowledge_tables"] = {
            "schema_version": "13.0", "row_counts": counts,
            "human_status": tables.reader_tested_interventions.human_status,
            "ready": all(counts[k] for k in counts if k != "reader_tested_interventions"),
        }
    except (ImportError, OSError, ValueError, KeyError, TypeError) as exc:
        health["v13_knowledge_tables"] = {"ready": False, "error": str(exc)}
    try:
        raw = (Path(__file__).parent / "corpus" / "data" / "corpus_v13_full_reaudit.json").read_bytes()
        audit = json.loads(raw)
        counts = audit["cohort_counts"]
        total = sum(counts.values())
        sha_audit = audit["deduplication_and_sha_audit"]
        health["v14_corpus_reaudit"] = {
            "schema_version": audit["schema_version"], "cohort_counts": counts,
            "reaudit_sha256": sha256(raw).hexdigest(), "unique_sha256_count": sha_audit["unique_sha256_count"],
            "ready": (
                audit["schema_version"] == "14.0" and total > 0
                and {name: len(rows) for name, rows in audit["records"].items()} == counts
                and total == sha_audit["total_pdfs_checked"] == sha_audit["unique_sha256_count"]
                and bool(audit["grid_2x2_extractor_x_classifier"]) and bool(audit["missing_case_sensitivity_bounds"])
            ),
        }
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        health["v14_corpus_reaudit"] = {"ready": False, "error": str(exc)}
    try:
        from paperstudio.editorial.best_paper_audit import benchmark_binding
        from paperstudio.ingest.tex_metrics import count_tex_prose_words
        from paperstudio.release.package import verify_export_tree
        from paperstudio.storage.snapshot import read_original_bundle

        binding = benchmark_binding()
        checks = {
            "snapshot_reader": callable(read_original_bundle),
            "export_verifier": callable(verify_export_tree),
            "tex_prose_excludes_math": count_tex_prose_words("One two $x+y$.") == 2,
            **{name: callable(getattr(PaperStudioService, name, None))
               for name in ("project_metrics", "rollback_project", "accept_group")},
        }
        health["v15_revision_and_export"] = {
            "schema_version": "15.0", "checks": checks, "benchmark_binding": binding, "ready": all(checks.values()),
        }
    except (ImportError, OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        health["v15_revision_and_export"] = {"ready": False, "error": str(exc)}
    return health


@app.command()
@_cli_errors()
def doctor(json_out: bool = typer.Option(False, "--json", help="输出机器可读 JSON")) -> None:
    """检查本地 Python、PyMuPDF、LaTeX 编译器、Codex CLI、Ollama 与精选库状态。"""
    from typing import get_args

    from paperstudio.corpus.benchmarks import format_v10_first_principles_prompt_en
    from paperstudio.corpus.dossiers import load_transferable_operators
    from paperstudio.v10 import TWELVE_ELIGIBLE_ROUTES, DecoyKind
    from paperstudio.v9.semantic_flow import load_v9_three_layer_laws

    env = _detect_environment()
    env["python_version"] = platform.python_version()
    cstats = get_default_corpus().stats()
    try:
        data = load_empirical_benchmarks()
        benchmark = {
            "schema_version": data["schema_version"],
            "classics_n": data["groups"]["overall"]["n"],
            "controls_n": data.get("control_group", {}).get("n", 0),
        }
        benchmark["ready"] = (
            benchmark["schema_version"] in ("2.0", "2.1", "2.2") and benchmark["classics_n"] > 0 and benchmark["controls_n"] > 0
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        benchmark = {"ready": False, "error": str(exc)}
    try:
        laws = load_v9_three_layer_laws()
        counts = laws["counts"]
        semantic = {
            "schema_version": laws["schema_version"],
            "classics_n": counts["classics"],
            "controls_n": counts["controls"],
            "total_pdfs_analyzed": counts["total_pdfs_analyzed"],
        }
        semantic["ready"] = (
            semantic["schema_version"] == "9.0"
            and (semantic["classics_n"], semantic["controls_n"], semantic["total_pdfs_analyzed"]) == (134, 45, 179)
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        semantic = {"ready": False, "error": str(exc)}
    try:
        ops = load_transferable_operators()
        required = ("bottleneck_tags", "preconditions", "forbidden_inferences", "failure_conditions", "reader_test")
        corruptions = sum(
            not isinstance(op, dict)
            or not all(op.get(key) for key in required)
            or "the the proposed method" in json.dumps(op).lower()
            for op in ops
        )
        operators = {"total_operators": len(ops), "corruptions": corruptions, "ready": len(ops) == 612 and not corruptions}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        operators = {"ready": False, "error": str(exc)}
    try:
        skill = (get_skill_dir() / "SKILL.md").read_text(encoding="utf-8")
        principles = {
            "schema_version": "11.0",
            "eligible_routes": len({route.route_kind for route in TWELVE_ELIGIBLE_ROUTES}),
            "decoy_kinds": len(get_args(DecoyKind)),
            "skill_ready": any(
                f"Paper Studio v{major}.0" in skill for major in range(10, int(__version__.split(".")[0]) + 1)
            ),
            "standard_ready": "EXECUTABLE MENTAL MODEL" in format_v10_first_principles_prompt_en(),
        }
        principles["ready"] = (
            semantic["ready"] and operators["ready"] and principles["skill_ready"] and principles["standard_ready"]
            and principles["eligible_routes"] == 12 and principles["decoy_kinds"] >= 26
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        principles = {"ready": False, "error": str(exc)}
    try:
        from paperstudio.release.evidence import GATE_IDS
        from paperstudio.venue.registry import list_venue_policies

        data_dir = Path(__file__).resolve().parent / "corpus" / "data"
        clean_v11 = json.loads((data_dir / "corpus_v11_clean_metrics.json").read_text(encoding="utf-8"))
        app_stats_v11 = json.loads((data_dir / "appendix_budget_stats_v11.json").read_text(encoding="utf-8"))
        pairs_v11 = json.loads((data_dir / "compression_pairs_v11.json").read_text(encoding="utf-8"))
        v11_health = {
            "schema_version": "11.0",
            "clean_classics_n": clean_v11["counts"]["classics_ok"],
            "clean_controls_n": clean_v11["counts"]["controls_cleaned_ok"],
            "fallback_templates": clean_v11["counts"]["fallback_templates_used"],
            "classic_appendix_prevalence": app_stats_v11["overall_classics"]["appendix_prevalence"],
            "paired_editions_n": pairs_v11["total_pairs"],
            "venue_policies_n": len(list_venue_policies()),
            "release_gates_n": len(GATE_IDS),
            "v11_decoys_n": len(get_args(DecoyKind)),
            "ready": (
                clean_v11["counts"]["classics_ok"] == 134
                and clean_v11["counts"]["fallback_templates_used"] == 0
                and pairs_v11["total_pairs"] >= 15
                and len(list_venue_policies()) >= 16
                and len(GATE_IDS) == 13
                and len(get_args(DecoyKind)) >= 26
            ),
        }
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        v11_health = {"ready": False, "error": str(exc)}
    try:
        import shutil as _shutil
        from paperstudio.evaluation.redteam import build_six_family_redteam_cases
        from paperstudio.venue.adapters_v12 import list_v12_venue_adapters

        data_dir = Path(__file__).resolve().parent / "corpus" / "data"
        audit_v12_path = data_dir / "corpus_v12_forensic_audit.json"
        stats_v12_path = data_dir / "corpus_v12_deconfounded_stats.json"
        v12_ready = audit_v12_path.is_file() and stats_v12_path.is_file()
        trusted_n = 0
        if stats_v12_path.is_file():
            stats_v12 = json.loads(stats_v12_path.read_text(encoding="utf-8"))
            trusted_n = int((stats_v12.get("trusted") or stats_v12.get("trusted_subset") or {}).get("n") or 0)
        v12_health = {
            "schema_version": "12.0",
            "pdftotext_available": bool(_shutil.which("pdftotext")),
            "degraded_mode_supported": True,
            "corpus_v12_forensic_audit_ready": audit_v12_path.is_file(),
            "corpus_v12_deconfounded_stats_ready": stats_v12_path.is_file(),
            "corpus_v12_trusted_math_subset_n": trusted_n,
            "suspended_v9_metrics": ["math_symbols_1k", "contaminated_punctuation_densities"],
            "venue_adapters_v12_n": len(list_v12_venue_adapters()),
            "redteam_attack_cases_n": len(build_six_family_redteam_cases()),
            "human_blind_read_kit_supported": True,
            "composite_total_score_auto_pass_banned": True,
            "ready": v12_ready,
        }
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        v12_health = {"ready": False, "error": str(exc)}
    recent = _recent_health()
    payload = {
        "environment": env, "corpus": cstats, "benchmark_standard": benchmark,
        "semantic_symbol_laws_v9": semantic, "transferable_operators_v8": operators,
        "first_principles_v10": principles, "v11_space_and_release": v11_health,
        "v12_forensics_and_anti_goodhart": v12_health,
        **recent,
    }
    if json_out:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    table = Table(title=f"Paper Studio v{__version__} 环境体检")
    table.add_column("项目", style="cyan")
    table.add_column("状态", style="green")
    table.add_row("Python", env["python_version"])
    table.add_row("PyMuPDF (可选 \\[pdf] 扩展, AGPL)", str(env["pymupdf"] or "未安装（仅支持 pypdf 文本提取）"))
    table.add_row("LaTeX 编译器", ", ".join(env["tex_compilers"].keys()) or "未检测到（将执行源码级结构与引用校验）")
    table.add_row("Codex CLI", env["codex_cli_path"] or "未检测到")
    table.add_row("Ollama 地址", env["ollama_host"])
    table.add_row("环境变量 API Key", ", ".join(k for k, v in env["env_api_keys_present"].items() if v) or "无")
    table.add_row("离线前端构建包", "已就绪" if env["offline_frontend_ready"] else "未构建（需在 frontend/ 执行 npm run build）")
    table.add_row("精选范例库总量", f"{cstats['total']} 篇 ({cstats['by_tier']})")
    table.add_row(
        "实证写作标准",
        benchmark.get("error") or (
            f"v{benchmark['schema_version']} · 经典 {benchmark['classics_n']} 篇 · "
            f"对照 {benchmark['controls_n']} 篇 · {'已就绪' if benchmark['ready'] else '未就绪'}"
        ),
    )
    table.add_row(
        "semantic_symbol_laws_v9.json",
        semantic.get("error") or (
            f"经典 {semantic['classics_n']} + 对照 {semantic['controls_n']} = {semantic['total_pdfs_analyzed']} PDF"
            f" · {'已就绪' if semantic['ready'] else '未就绪'}"
        ),
    )
    table.add_row(
        "transferable_operators_v8.json",
        operators.get("error") or (
            f"{operators['total_operators']} operators · {operators['corruptions']} corruptions"
            f" · {'已就绪' if operators['ready'] else '未就绪'}"
        ),
    )
    table.add_row(
        "v10.0 / v11.0 写作标准与 Skill",
        principles.get("error") or (
            f"{principles['eligible_routes']} 条路线 · {principles['decoy_kinds']} 类校准样本"
            f" · {'已就绪' if principles['ready'] else '未就绪'}"
        ),
    )
    table.add_row(
        "v11.0 篇幅/附录/视觉/放行体系",
        v11_health.get("error") or (
            f"134 经典 (fallback={v11_health['fallback_templates']}) · "
            f"{v11_health['paired_editions_n']} 对会议/arXiv · "
            f"{v11_health['venue_policies_n']} 会议规则 · G0-G12"
            f" · {'已就绪' if v11_health['ready'] else '未就绪'}"
        ),
    )
    for name, status in recent.items():
        table.add_row(name, status.get("error") or ("已就绪" if status["ready"] else "未就绪"))
    console.print(table)


def _root_nodes_only(st: Any) -> list[Any]:
    """Return only primary-manuscript nodes, excluding read-only comparison/ files."""
    from paperstudio.patch.engine import is_comparison

    comp_ids = {f.id for f in st.files if is_comparison(f.path)}
    if not comp_ids:
        return list(st.nodes)
    return [n for n in st.nodes if n.anchor.source_file_id not in comp_ids]


def _discover_companion(source: Path) -> Path | None:
    """Use only the selected manuscript entrypoint, never a recursive PDF search."""
    if source.is_dir():
        from paperstudio.ingest.latex import _entrypoint

        root = source.resolve(strict=True)
        source = _entrypoint(root)
        if not source.resolve(strict=True).is_relative_to(root):
            raise ValueError("LaTeX entrypoint outside project directory")
    return _find_companion_pdf(source)


@app.command("open")
@_command_errors
def open_paper(
    source: Path = typer.Argument(..., exists=True, help="原始论文路径 (.tex / .md / .txt / .pdf)"),
    project_dir: Optional[Path] = typer.Option(None, "--project", "-p", help="本地 .paperproject 存储目录"),
    compare: Optional[Path] = typer.Option(None, "--compare", help="可选第二份 PDF 对照稿"),
    pdf: Optional[Path] = typer.Option(None, "--pdf", exists=True, dir_okay=False, help="显式指定配套 PDF"),
    name: Optional[str] = typer.Option(None, "--name", help="项目显示名称"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """导入原始论文（不可变保存原始字节与 SHA-256），建立本地项目库。"""
    pdir = project_dir or source.with_suffix(".paperproject")
    svc = PaperStudioService()
    companion = pdf or _discover_companion(source)
    proj = svc.open_project(source, project_dir=pdir, compare_path=compare, name=name, companion_pdf=companion)
    st = svc.get_state(proj.id)
    root_nodes = _root_nodes_only(st)
    metrics = compute_document_metrics(root_nodes, tex_metrics=st.ingest_metadata.get("tex_metrics"))
    res = {
        "project": proj.model_dump(mode="json"),
        **_revision_info(st),
        "nodes_count": len(st.nodes),
        "files_count": len(st.files),
        "metrics": metrics,
        "companion_assessment": st.companion_assessment,
        "warnings": st.warnings,
    }
    if json_out:
        typer.echo(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        console.print(f"[green]✓ 已导入论文：[/green]{proj.name} ({proj.format})")
        console.print(f"  项目目录: {proj.project_dir}")
        console.print(f"  解析节点: {len(st.nodes)} 个 | 文件: {len(st.files)} 个 | 估算词数: {metrics['word_count']}")
        if st.warnings:
            for w in st.warnings:
                console.print(f"  [yellow]提示:[/yellow] {w}")


@app.command()
@_command_errors
def diagnose(
    project_dir: Path = typer.Argument(..., exists=True, help=".paperproject 目录路径"),
    provider: str = typer.Option("offline", "--provider", help="offline | ollama | codex_cli | openai_compat | anthropic | gemini"),
    model: str = typer.Option("", "--model", help="模型名称，留空时使用后端默认配置"),
    lang: str = typer.Option("zh-CN", "--lang", help="en | zh-CN"),
    harnesses: int = typer.Option(1, "--harnesses", min=1, help="请求的诊断 Harness 数量（默认 1）"),
    peer_provider: str = typer.Option("none", "--peer-provider", help="多 Harness 诊断时使用的协作模型后端"),
    peer_model: str = typer.Option("", "--peer-model", help="第二协作 Harness 模型名称"),
    base_url: str = typer.Option("", "--base-url", help="自定义 OpenAI 兼容或 Ollama 地址"),
    paper_type: str = typer.Option("auto", "--type", help="auto | theory | architecture | mechanism | algorithm | empirical | systems | nature_science_ai4s"),
    domain: str = typer.Option("auto", "--domain", help="研究领域"),
    venue: str = typer.Option("GENERAL", "--venue", help="目标会议或期刊"),
    consent: bool = typer.Option(False, "--consent", help="显式同意发送稿件至所选模型"),
    trust_env: bool = typer.Option(False, "--trust-env", help="允许外部模型传输使用环境变量代理"),
    max_requests: Optional[int] = typer.Option(None, "--max-requests", min=0, help="可选模型请求次数上限，默认不限"),
    max_output_tokens: Optional[int] = typer.Option(None, "--max-output-tokens", min=1, callback=_check_output_limit, help="按模型接口要求设置单次输出上限"),
    max_cost_usd: Optional[float] = typer.Option(None, "--max-cost-usd", help="可选外部 API 费用上限（美元）"),
    timeout: float = typer.Option(240.0, "--timeout", help="单阶段超时时间（秒）"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Gate 1 · 列出诊断问题与优化方向，待审批后再修改正文。"""
    use_dual = _use_peer(provider, peer_provider, harnesses)
    svc, pid = _load_service_and_project(project_dir)
    cfg = _CLIAnalysisConfig(
        harness_count=harnesses,
        language_for_explanations=lang,  # type: ignore[arg-type]
        workflow_stage="diagnose_only",
        provider=provider,  # type: ignore[arg-type]
        model=model,
        peer_provider=peer_provider if use_dual else "none",  # type: ignore[arg-type]
        peer_model=peer_model if use_dual else "",
        review_harness_mode="dual_harness" if use_dual else "single_harness",
        base_url=base_url,
        paper_type=paper_type,
        domain=domain,
        venue=venue,
        consent_granted=consent,
        trust_env=trust_env,
        max_requests=max_requests,
        max_output_tokens=max_output_tokens,
        max_cost_usd=max_cost_usd,
        run_semantic_audit=True,
        timeout_seconds=timeout,
    )
    if harnesses > 1 and provider == "offline":
        typer.echo("离线诊断仅运行确定性规则，未调用独立模型。", err=True)
    elif use_dual and harnesses > 2:
        typer.echo(
            f"警告：已请求 {harnesses} 个 Harness。诊断只运行一次，使用主模型和一个协作模型配置，"
            "请按实际复核记录确认覆盖范围。", err=True,
        )
    outcome = _run_analysis(svc, pid, cfg, json_out=json_out)
    if not json_out:
        console.print(f"[green]✓ Gate 1 诊断清单已生成（正文未改动）[/green]：共 {outcome.proposals_count} 项待审批问题")
        console.print(f"  审批清单路径: {project_dir / 'artifacts' / 'analysis' / 'diagnosis_plan.json'}")
        console.print("  下一步：审阅清单，使用 `paperstudio approve` 确认范围，再运行 `paperstudio analyze`。")


@app.command("score-edits")
@_command_errors
def score_edits_cmd(
    project_dir: Path = typer.Argument(..., exists=True, help=".paperproject 目录路径"),
    provider: str = typer.Option("codex_cli", "--provider", help="主独立复核 Harness"),
    model: str = typer.Option("", "--model", help="模型名称，留空时使用后端默认配置"),
    lang: str = typer.Option("zh-CN", "--lang", help="en | zh-CN"),
    harnesses: int = typer.Option(1, "--harnesses", min=1, help="请求的独立复核 Harness 数量（默认 1）"),
    peer_provider: str = typer.Option("none", "--peer-provider", help="多 Harness 复核时使用的协作模型后端"),
    peer_model: str = typer.Option("", "--peer-model", help="第二独立 Harness 模型名称"),
    consent: bool = typer.Option(False, "--consent", help="显式同意发送稿件至所选模型"),
    trust_env: bool = typer.Option(False, "--trust-env", help="允许外部模型传输使用环境变量代理"),
    max_requests: Optional[int] = typer.Option(None, "--max-requests", min=0, help="可选模型请求次数上限，默认不限"),
    max_output_tokens: Optional[int] = typer.Option(None, "--max-output-tokens", min=1, callback=_check_output_limit, help="按模型接口要求设置单次输出上限"),
    max_cost_usd: Optional[float] = typer.Option(None, "--max-cost-usd", help="可选外部 API 费用上限（美元）"),
    timeout: float = typer.Option(240.0, "--timeout"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """在独立上下文中逐条复核每一处修改。"""
    dual = _use_peer(provider, peer_provider, harnesses)
    svc, pid = _load_service_and_project(project_dir)
    cfg = _CLIAnalysisConfig(
        harness_count=harnesses,
        language_for_explanations=lang,  # type: ignore[arg-type]
        provider=provider,  # type: ignore[arg-type]
        model=model,
        peer_provider=peer_provider if dual else "none",  # type: ignore[arg-type]
        peer_model=peer_model if dual else "",
        review_harness_mode="dual_harness" if dual else "single_harness",
        consent_granted=consent,
        trust_env=trust_env,
        max_requests=max_requests,
        max_output_tokens=max_output_tokens,
        max_cost_usd=max_cost_usd,
        timeout_seconds=timeout,
    )
    report = _score_edits(svc, pid, cfg, dual=dual)
    status = report.get("execution_status", "complete")
    if status == "complete" and (report.get("omitted_proposal_ids") or report.get("missing_required_harnesses")):
        status = "partial"
        report["execution_status"] = status
    if report.get("omitted_proposal_ids"):
        typer.echo(f"警告：存在未评分的修改 {report['omitted_proposal_ids']}", err=True)
    if json_out:
        typer.echo(json.dumps(report, ensure_ascii=False, indent=2))
    if status != "complete":
        if not json_out:
            typer.echo(f"逐条复核未完成（execution_status={status}）", err=True)
        raise typer.Exit(1)
    if not json_out:
        console.print(
            f"[green]✓ 独立上下文逐条打分完成[/green]：模式 `{report['review_harness_mode']}` "
            f"({report['harness_count']} Harness) | 共评 {report['total_edits_scored']} 处 | "
            f"科学保真失败 {report['factual_fail_count']} | 无法核查 {report['unverifiable_count']}"
        )


@app.command()
@_command_errors
def analyze(
    project_dir: Path = typer.Argument(..., exists=True, help=".paperproject 目录路径"),
    provider: str = typer.Option("offline", "--provider", help="offline | ollama | codex_cli | openai_compat | anthropic | gemini"),
    model: str = typer.Option("", "--model", help="模型名称，留空时使用后端默认配置"),
    lang: str = typer.Option("zh-CN", "--lang", help="en | zh-CN"),
    base_url: str = typer.Option("", "--base-url", help="自定义 OpenAI 兼容或 Ollama 地址"),
    approved_plan: Optional[Path] = typer.Option(None, "--approved-plan", exists=True, dir_okay=False, help="已审批的诊断清单 JSON"),
    approved: Optional[str] = typer.Option(None, "--approved", help="仅批准指定问题，例如 ISS-01,ISS-02。空字符串表示全部跳过"),
    intensity: str = typer.Option("auto", "--intensity", help="auto | architectural_lift | surgical_polish"),
    depth: str = typer.Option("exhaustive", "--depth", help="exhaustive（彻底逐节全篇，默认） | standard"),
    peer_provider: str = typer.Option("none", "--peer-provider", help="可选第二独立 Harness 复核：none | ollama | codex_cli | openai_compat | anthropic | gemini"),
    peer_model: str = typer.Option("", "--peer-model", help="可选第二独立 Harness 模型名称"),
    paper_type: str = typer.Option("auto", "--type", help="auto | theory | architecture | mechanism | algorithm | empirical | systems | nature_science_ai4s"),
    domain: str = typer.Option("auto", "--domain", help="auto | optimization | statistics | vision | generative | language | rl | multimodal | ai_for_science | systems | general"),
    venue: str = typer.Option("GENERAL", "--venue", help="目标会议或期刊"),
    consent: bool = typer.Option(False, "--consent", help="显式同意将该稿件发送至所选本地或外部模型"),
    trust_env: bool = typer.Option(False, "--trust-env", help="允许外部模型传输使用环境变量代理"),
    max_requests: Optional[int] = typer.Option(None, "--max-requests", min=0, help="可选模型请求次数上限，默认不限"),
    max_output_tokens: Optional[int] = typer.Option(None, "--max-output-tokens", min=1, callback=_check_output_limit, help="按模型接口要求设置单次输出上限"),
    max_cost_usd: Optional[float] = typer.Option(None, "--max-cost-usd", help="可选外部 API 费用上限（美元）"),
    no_semantic_audit: bool = typer.Option(False, "--no-semantic-audit", help="跳过阶段 6 的模型语义复核（仍运行确定性科学守卫）"),
    timeout: float = typer.Option(240.0, "--timeout", help="单阶段超时时间（秒）"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """运行全篇 9 维度诊断与改稿流水线（默认 exhaustive 彻底逐节全篇，支持单/双 Harness）。"""
    _use_peer(provider, peer_provider)
    svc, pid = _load_service_and_project(project_dir)
    cfg = AnalysisConfig(
        provider=provider,  # type: ignore[arg-type]
        model=model,
        approved_plan=_read_object(approved_plan) if approved_plan else None,
        approved_issue_ids=_issue_ids(approved),
        elevation_intensity=intensity,  # type: ignore[arg-type]
        language_for_explanations=lang,  # type: ignore[arg-type]
        analysis_depth=depth,  # type: ignore[arg-type]
        peer_provider=peer_provider,  # type: ignore[arg-type]
        peer_model=peer_model,
        base_url=base_url,
        paper_type=paper_type,
        domain=domain,
        venue=venue,
        consent_granted=consent,
        trust_env=trust_env,
        max_requests=max_requests,
        max_output_tokens=max_output_tokens,
        max_cost_usd=max_cost_usd,
        run_semantic_audit=not no_semantic_audit,
        timeout_seconds=timeout,
    )
    outcome = _run_analysis(svc, pid, cfg, json_out=json_out)
    if not json_out:
        for warning in outcome.warnings:
            typer.echo(f"警告：{warning}", err=True)
        console.print(f"[green]✓ 分析完成[/green] ({outcome.provider}/{outcome.model}, tier={outcome.provider_tier})")
        console.print(f"  科学主张: {outcome.claims_count} 条 | 批注建议: {outcome.proposals_count} 条 | 跨段依赖: {outcome.dependencies_count} 条 | 科学守卫: {outcome.validation_status}")
        if outcome.narrative.lunch_retell_three_sentences:
            console.print("\n[bold]午饭三句话复述（模型诊断）：[/bold]")
            for idx, s in enumerate(outcome.narrative.lunch_retell_three_sentences, 1):
                console.print(f"  {idx}. {s}")


@app.command()
@_cli_errors()
def approve(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    approve_all: bool = typer.Option(False, "--all", help="批准所有问题"),
    ids: Optional[str] = typer.Option(None, "--ids", help="仅批准这些问题，例如 ISS-01,ISS-02"),
    skip: Optional[str] = typer.Option(None, "--skip", help="跳过这些问题，批准其余问题"),
    plan_file: Optional[Path] = typer.Option(None, "--plan-file", exists=True, dir_okay=False, help="导入审阅过的诊断清单"),
) -> None:
    """更新 Gate 1 诊断清单，保留用户明确跳过的问题。"""
    choices = sum((approve_all, ids is not None, skip is not None))
    if choices > 1 or (choices == 0 and plan_file is None):
        raise typer.BadParameter("请选择 --all、--ids、--skip 之一，或提供 --plan-file")
    plan = _read_object(plan_file) if plan_file else None
    approved_ids = _issue_ids(ids)
    if choices == 0 and plan is not None:
        issues = plan.get("issues")
        if not isinstance(issues, list) or not all(isinstance(i, dict) for i in issues):
            raise typer.BadParameter("--plan-file 需要包含 issues 数组")
        approved_ids = [i["issue_id"] for i in issues if i.get("approved", True) is True]
    skip_ids = _issue_ids(skip)
    if skip_ids == []:
        raise typer.BadParameter("--skip 需要至少一个问题 ID")
    svc, pid = _load_service_and_project(project_dir)
    result = PaperAnalysisPipeline().approve_diagnosis_plan(
        svc, pid, approved_ids=approved_ids, skip_ids=skip_ids, plan_data=plan, approve_all=approve_all,
    )
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


@app.command()
@_cli_errors()
def packet(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    stage: str = typer.Option("diagnose", "--stage", help="diagnose | optimize | score"),
    mode: str = typer.Option("preview", "--mode", help="score 阶段可指定 accepted，重新评阅已采纳稿"),
    compile_pdf: bool = typer.Option(False, "--compile-pdf", help="将已采纳稿评分绑定到本次编译的 PDF"),
    out: Path = typer.Option(..., "--out", dir_okay=False, help="供宿主模型离线读取的 JSON 文件"),
) -> None:
    """导出包含原文、核查结果和返回格式的宿主任务包。"""
    if stage not in ("diagnose", "optimize", "score"):
        raise typer.BadParameter("--stage 必须是 diagnose、optimize 或 score")
    svc, pid = _load_service_and_project(project_dir)
    if stage == "score" and mode == "accepted":
        from paperstudio.v10 import ReconstructionOrchestrator

        data = ReconstructionOrchestrator(svc).accepted_score_packet(pid, compile_pdf=compile_pdf)
    else:
        if mode != "preview" or compile_pdf:
            raise typer.BadParameter("Use --stage score --mode accepted for release scoring or --compile-pdf")
        data = PaperAnalysisPipeline().export_native_packet(svc, pid, stage=stage)  # type: ignore[arg-type]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    typer.echo(str(out))


@app.command("ingest-plan")
@_cli_errors()
def ingest_plan(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    plan: Path = typer.Argument(..., exists=True, dir_okay=False),
) -> None:
    """校验并保存宿主生成的诊断清单，等待审批。"""
    svc, pid = _load_service_and_project(project_dir)
    result = PaperAnalysisPipeline().ingest_native_diagnosis_plan(svc, pid, _read_object(plan))
    typer.echo(json.dumps(result, ensure_ascii=False, indent=2))


@app.command("ingest-proposals")
@_cli_errors()
def ingest_proposals(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    proposals: Path = typer.Argument(..., exists=True, dir_okay=False),
) -> None:
    """将宿主改稿建议绑定到原文并执行科学守卫与连贯性检查。"""
    svc, pid = _load_service_and_project(project_dir)
    state = PaperAnalysisPipeline().ingest_native_proposals(svc, pid, _read_object(proposals))
    typer.echo(json.dumps({
        "proposals_count": len(state.proposals),
        **_revision_info(state),
        "validation_status": state.validation.status if state.validation else None,
    }))


@app.command("ingest-scores")
@_cli_errors()
def ingest_scores(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    scores: Path = typer.Argument(..., exists=True, dir_okay=False),
    mode: str = typer.Option("preview", "--mode", help="preview | accepted，须与评分包一致"),
) -> None:
    """校验并保存宿主提供的独立逐条评分。"""
    svc, pid = _load_service_and_project(project_dir)
    if mode == "accepted":
        from paperstudio.v10 import ReconstructionOrchestrator

        report = ReconstructionOrchestrator(svc).ingest_accepted_scores(pid, _read_object(scores))
    elif mode == "preview":
        report = PaperAnalysisPipeline().ingest_native_scores(svc, pid, _read_object(scores))
    else:
        raise typer.BadParameter("--mode must be accepted | preview")
    typer.echo(json.dumps(report, ensure_ascii=False, indent=2))


@app.command()
def sync(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    file_path: Path = typer.Argument(..., exists=True, dir_okay=False),
    rel_path: Optional[str] = typer.Option(None, "--rel-path", help="项目中的相对路径，默认使用源文件名"),
    expected_version: Optional[int] = typer.Option(None, "--expected-version", min=0),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """同步外部源文件，重新解析论文、清理过期衍生缓存并保留撤销历史。"""
    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        state = svc.sync_external_source(
            pid, {rel_path or file_path.name: file_path.read_bytes()}, expected_version=expected_version,
        )
        if json_out:
            typer.echo(json.dumps(_revision_info(state), ensure_ascii=False, indent=2))
        else:
            typer.echo(f"同步完成 (v{state.project.version})")


@app.command()
def rollback(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    expected_version: Optional[int] = typer.Option(None, "--expected-version", min=0),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """回滚项目并报告新版本及已失效的分析结果。"""
    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        state = svc.rollback_project(pid, expected_version=expected_version)
        info = _revision_info(state)
        if json_out:
            typer.echo(json.dumps(info, ensure_ascii=False, indent=2))
        else:
            typer.echo(f"回滚完成 (v{state.project.version})")
            typer.echo(json.dumps(info["invalidation"], ensure_ascii=False, indent=2))


@app.command()
def metrics(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    mode: str = typer.Option("preview", "--mode", help="preview | accepted"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """计算当前预览稿或已采纳稿的指标并显示其版本依据。"""
    if mode not in ("preview", "accepted"):
        raise typer.BadParameter("--mode must be preview | accepted")
    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        result = svc.project_metrics(pid, mode=mode)  # type: ignore[arg-type]
        if json_out:
            typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            console.print_json(data=result, ensure_ascii=False)


@app.command("accept-group")
def accept_group(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    proposal_ids: Optional[list[str]] = typer.Argument(None, help="提案 ID 列表"),
    ids: Optional[str] = typer.Option(None, "--ids", help="用逗号分隔的提案 ID"),
    expected_version: Optional[int] = typer.Option(None, "--expected-version", min=0),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """将指定提案作为一组原子采纳，遇到冲突时整组拒绝。"""
    if ids is not None and proposal_ids:
        raise typer.BadParameter("请使用提案 ID 位置参数或 --ids，不能同时使用")
    raw = [ids] if ids is not None else proposal_ids or []
    group = [item.strip() for value in raw for item in value.split(",")]
    if not group or not all(group) or len(set(group)) != len(group):
        raise typer.BadParameter("请提供非空且不重复的提案 ID 列表")
    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        state = svc.accept_group(pid, group, expected_version=expected_version)
        if json_out:
            typer.echo(json.dumps({**_revision_info(state), "proposal_ids": group}, ensure_ascii=False, indent=2))
        else:
            typer.echo(f"已成组采纳 {len(group)} 项提案 (v{state.project.version})")


@app.command("batch-decide")
@_command_errors
def batch_decide(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    accept_pass: bool = typer.Option(False, "--accept-pass", help="仅采纳科学守卫、阶段 6 语义审计与 Gate 3 均允许的待审修改"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """将通过检查的待审修改作为一次可撤销的决定保存（严格遵守科学守卫、Gate 3 评分、依赖闭包与区间冲突）。"""
    if not accept_pass:
        raise typer.BadParameter("请用 --accept-pass 确认批量采纳")
    svc, pid = _load_service_and_project(project_dir)
    state = svc.get_state(pid)
    gate3 = PaperAnalysisPipeline.load_per_edit_scores(state.project.project_dir)
    allowed_hashes = svc.valid_gate3_candidate_hashes(pid, mode="preview")
    decisions, skipped = select_safe_pass_proposals(
        state,
        gate3_report=gate3,
        allowed_candidate_hashes=allowed_hashes,
        require_binding=True,
    )
    # The selector applies the persisted semantic audit before dependency
    # closure. The service rechecks eligibility when committing an auto-pass.
    result = svc.batch_decide_proposals(
        pid, decisions, expected_version=state.project.version, actor="auto_pass",
    ) if decisions else state
    if json_out:
        typer.echo(json.dumps({**_revision_info(result), "decisions": decisions, "skipped": skipped}, ensure_ascii=False))
        return
    typer.echo(f"已采纳 {len(decisions)} 处修改，跳过 {len(skipped)} 处 (v{result.project.version})")
    for item in skipped:
        typer.echo(f"  {item['proposal_id']}: {item['reason']}")
    if decisions:
        typer.echo("发布前请用 packet --stage score --mode accepted 重新评分，并用 ingest-scores --mode accepted 导入。")
    if result.validation and result.validation.status != "PASS":
        typer.echo(f"整稿守卫：{result.validation.status}，请运行 paperstudio validate 查看详情。", err=True)


@app.command()
@_cli_errors()
def bundle(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    out_zip: Optional[Path] = typer.Argument(None, dir_okay=False),
    out: Optional[Path] = typer.Option(None, "--out", dir_okay=False, help="输出 ZIP 路径，也可使用位置参数"),
    kind: str = typer.Option(..., "--kind", help="diagnosis | review"),
    mode: str = typer.Option("preview", "--mode", help="preview | accepted"),
    lang: str = typer.Option("zh-CN", "--lang", help="en | zh-CN"),
    export_mode: str = typer.Option("anonymous", "--export-mode", help="anonymous | private_audit（仅限私下核查）"),
) -> None:
    """直接导出 Gate 1 诊断审批包或 Gate 2 审阅包（纯 Python 打包，无需启动服务器）。"""
    _validate_export_mode(export_mode)
    if (out_zip is None) == (out is None):
        raise typer.BadParameter("请提供一个输出路径，使用 OUT_ZIP 或 --out")
    if kind not in ("diagnosis", "review") or mode not in ("preview", "accepted") or lang not in ("en", "zh-CN"):
        raise typer.BadParameter("--kind 应为 diagnosis/review，--mode 应为 preview/accepted，--lang 应为 en/zh-CN")
    target = out_zip or out
    assert target is not None
    svc, pid = _load_service_and_project(project_dir)
    if kind == "diagnosis":
        _, raw_bytes = build_diagnosis_bundle_bytes(svc, pid, lang=lang, export_mode=export_mode)  # type: ignore[arg-type]
    else:
        _, raw_bytes = build_review_bundle_bytes(svc, pid, mode=mode, lang=lang, export_mode=export_mode)  # type: ignore[arg-type]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw_bytes)
    typer.echo(str(target))


def _check_studio_source(target: Path, state: ProjectState) -> None:
    """Only reuse a sibling project when the source bundle still matches."""
    from paperstudio.ingest import ingest
    from paperstudio.storage.snapshot import complete_bundle

    if target.is_file() and target.suffix.lower() == ".pdf":
        matches = state.project.format in ("pdf", "pdf_compare") and any(
            f.path == target.name and f.media_type == "application/pdf"
            and f.sha256 == sha256(target.read_bytes()).hexdigest()
            for f in state.files
        )
    else:
        current = ingest(target)
        directories = complete_bundle(current, target, Path(state.project.project_dir))
        matches = (
            current.format == state.project.format
            and current.entrypoint == state.project.entrypoint
            and directories == state.source_directories
            and {f.path: f.sha256 for f in current.files} == {f.path: f.sha256 for f in state.files}
        )
    if not matches:
        raise ValueError(
            "Source differs from the existing project. Use paperstudio sync for changed text sources, "
            "paperstudio open --project NEW_DIR for a fresh import, or studio PROJECT_DIR to open the saved revision."
        )


@app.command()
@_cli_errors()
def studio(
    target: Optional[Path] = typer.Argument(None, help="可选：直接打开原稿文件或已有 .paperproject 目录"),
    pdf: Optional[Path] = typer.Option(None, "--pdf", exists=True, dir_okay=False, help="可选：绑定原版编译 PDF 用于原版高清页面红框圈注"),
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8765, "--port"),
    no_browser: bool = typer.Option(False, "--no-browser", help="不自动打开系统浏览器"),
) -> None:
    """启动本地 Paper Studio 可视化三栏审阅工作台。"""
    svc = PaperStudioService()
    initial_dirs: list[Path] = []
    if target is not None:
        if target.is_dir() and (target / "project.sqlite3").is_file():
            proj = svc.load_project(target)
            if pdf is not None:
                svc.attach_pdf(proj.id, pdf)
            initial_dirs.append(target)
        elif target.is_file() or target.is_dir():
            pdir = target.with_suffix(".paperproject")
            companion = pdf or _discover_companion(target)
            if (pdir / "project.sqlite3").is_file():
                proj = svc.load_project(pdir)
                state = svc.get_state(proj.id)
                _check_studio_source(target, state)
                if companion is not None and sha256(companion.read_bytes()).hexdigest() != state.companion_pdf_sha256:
                    svc.attach_pdf(proj.id, companion, expected_version=state.project.version)
                initial_dirs.append(pdir)
            else:
                proj = svc.open_project(target, project_dir=pdir, companion_pdf=companion)
                initial_dirs.append(Path(proj.project_dir))
        else:
            console.print(f"[red]目标路径不存在:[/red] {target}")
            raise typer.Exit(code=1)

    if initial_dirs:
        from paperstudio.patch.export import detect_tex_compilers

        if detect_tex_compilers():
            for pdir_init in initial_dirs:
                try:
                    p_obj = svc.load_project(pdir_init)
                    st_init = svc.get_state(p_obj.id)
                    has_after = st_init.rendered_compile_mode == "preview" and any(
                        pg.side == "after" for pg in st_init.pdf_pages
                    )
                    if st_init.project.format == "latex" and (not has_after or st_init.revised_pdf_stale):
                        console.print("[cyan]正在自动编译右侧 1:1 对照 PDF…[/cyan]")
                        _, c_status, _ = svc.compile_preview_pdf(p_obj.id, mode="preview")
                        if c_status == "compiled":
                            console.print("[green]右侧 1:1 对照 PDF 自动编译完成。[/green]")
                        else:
                            typer.echo(f"自动编译未完成：{c_status}", err=True)
                except (OSError, ValueError, RuntimeError, ImportError) as exc:
                    typer.echo(f"自动编译未完成：{exc}", err=True)

    fastapi_app = create_app(service=svc, initial_project_dirs=initial_dirs)
    url = f"http://{host}:{port}"
    console.print(f"[bold green]Paper Studio v{__version__}[/bold green] 运行于 [underline]{url}[/underline]")
    if not no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    uvicorn.run(fastapi_app, host=host, port=port, log_level="warning")


@app.command("attach-pdf")
@_cli_errors()
def attach_pdf_cmd(
    project_dir: Path = typer.Argument(..., exists=True),
    pdf_path: Path = typer.Argument(..., exists=True, help="原版论文 PDF 路径"),
) -> None:
    """将原版编译 PDF 绑定到已有项目，并为所有批注生成原版 PDF 句级红框坐标。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.attach_pdf(pid, pdf_path)
    mapped = sum(1 for p in st.proposals if any(a.pdf_page for a in p.source_anchors))
    console.print(
        f"[green]✓ 已绑定原版 PDF[/green]：渲染 {len(st.pdf_pages)} 页，"
        f"成功定位 {mapped}/{len(st.proposals)} 条批注到原版 PDF 红框坐标 (v{st.project.version})"
    )


@app.command("compile-pdf")
@_cli_errors()
def compile_pdf_cmd(
    project_dir: Path = typer.Argument(..., exists=True),
    mode: str = typer.Option("preview", "--mode", help="preview (含全部建议) | accepted (仅已采纳)"),
) -> None:
    """使用本机 LaTeX 引擎 (Tectonic/pdflatex/latexmk) 实时编译 1:1 原版与改后新版 PDF 并生成双边句级定位框。"""
    svc, pid = _load_service_and_project(project_dir)
    st, status, log = svc.compile_preview_pdf(pid, mode=mode)  # type: ignore[arg-type]
    if status != "compiled":
        console.print(f"[yellow]编译状态：{status}[/yellow]\n{log[-600:]}")
        raise typer.Exit(code=1)
    before_n = sum(1 for pg in st.pdf_pages if pg.side == "before")
    after_n = sum(1 for pg in st.pdf_pages if pg.side == "after")
    mapped_l = sum(1 for p in st.proposals if any(a.pdf_page for a in p.source_anchors))
    mapped_r = sum(1 for p in st.proposals if p.after_pdf_page)
    console.print(
        f"[green]✓ 1:1 双 PDF 编译完成[/green]：原版 {before_n} 页 (定位 {mapped_l}/{len(st.proposals)}) | "
        f"新版 {after_n} 页 (定位 {mapped_r}/{len(st.proposals)}) (v{st.project.version})"
    )


@app.command()
@_cli_errors()
def decide(
    project_dir: Path = typer.Argument(..., exists=True),
    proposal_id: str = typer.Argument(...),
    decision: str = typer.Argument(..., help="accept | reject | pending | deferred"),
    revert_to_suggested: bool = typer.Option(False, "--revert-to-suggested", help="显式确认放弃手改文本并恢复 AI 原建议"),
) -> None:
    """记录对单条批注的审阅决定（自动持久化并支持撤销）。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.decide_proposal(pid, proposal_id, decision, revert_to_suggested=revert_to_suggested)  # type: ignore[arg-type]
    console.print(f"[green]✓[/green] 批注 {proposal_id} -> {decision} (项目版本 v{st.project.version})")


@app.command()
@_cli_errors()
def edit(
    project_dir: Path = typer.Argument(..., exists=True),
    proposal_id: str = typer.Argument(...),
    text: str = typer.Option(..., "--text", "-t", help="作者手改后的新文本"),
) -> None:
    """手改单条批注内容，并立即重跑科学主张守卫。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.edit_proposal(pid, proposal_id, new_text=text)
    prop = next((p for p in st.proposals if p.id == proposal_id), None)
    whole = st.validation.status if st.validation else "N/A"
    console.print(
        f"[green]✓[/green] 已保存手改 (v{st.project.version}) | "
        f"单条守卫: {prop.guard_status if prop else 'N/A'} | 整稿守卫: {whole}"
    )


@app.command()
@_cli_errors()
def acknowledge(
    project_dir: Path = typer.Argument(..., exists=True),
    proposal_id: str = typer.Argument(...),
    reason: str = typer.Option(..., "--reason", "-r", help="作者核实科学等价/收窄意图的显式说明"),
    codes: Optional[str] = typer.Option(None, "--codes", help="逗号分隔的科学守卫规则码（默认签核该条全部可签核科学告警）"),
    accept_deps: Optional[str] = typer.Option(None, "--accept-deps", help="逗号分隔需同步采纳的依赖提案 ID"),
) -> None:
    """作者对已核实的启发式科学告警进行显式签核（严禁绕过语法/引用/依赖硬拦截，改文后自动失效）。"""
    svc, pid = _load_service_and_project(project_dir)
    code_list = [c.strip() for c in codes.split(",") if c.strip()] if codes else None
    dep_list = [d.strip() for d in accept_deps.split(",") if d.strip()] if accept_deps else None
    st = svc.acknowledge_proposal(pid, proposal_id, reason, codes=code_list, accept_dependencies=dep_list)
    prop = next((p for p in st.proposals if p.id == proposal_id), None)
    console.print(
        f"[green]✓ 已记录作者科学签核[/green] (v{st.project.version}) | "
        f"当前守卫状态: {prop.guard_status if prop else 'N/A'} | 说明: {reason}"
    )


@app.command()
@_cli_errors()
def undo(project_dir: Path = typer.Argument(..., exists=True)) -> None:
    """撤销上一步决定或手改。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.undo(pid)
    console.print(f"[green]✓ 已撤销[/green] -> 当前版本 v{st.project.version}")


@app.command()
@_cli_errors()
def redo(project_dir: Path = typer.Argument(..., exists=True)) -> None:
    """重做已撤销的操作。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.redo(pid)
    console.print(f"[green]✓ 已重做[/green] -> 当前版本 v{st.project.version}")


@app.command()
@_cli_errors()
def citations(
    project_dir: Path = typer.Argument(..., exists=True, help=".paperproject 目录路径"),
    online: bool = typer.Option(False, "--online", help="联网反查 CrossRef + OpenAlex + arXiv（防止大模型引用幻觉）"),
    max_online: int = typer.Option(50, "--max-online", help="在线核查最大条目数"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """核查论文中所有 \\cite 引用键与 .bib 参考文献的完整性与真实性。"""
    from paperstudio.citation.verifier import save_citation_audit, verify_project_citations

    svc, pid = _load_service_and_project(project_dir)
    st = svc.get_state(pid)
    rep = verify_project_citations(st, online=online, max_online=max_online)
    save_citation_audit(Path(st.project.project_dir), rep)
    if json_out:
        typer.echo(rep.model_dump_json(indent=2))
        return
    console.print(
        f"参考文献核查完成 ({rep.mode}) · 文献条目 {rep.total_bib_entries if rep.total_bib_entries is not None else '未测得'} · "
        f"唯一引用键 {rep.total_cited_keys if rep.total_cited_keys is not None else '未恢复'} · "
        f"[green]已核实 {rep.verified_count}[/green] · [yellow]字段偏差 {rep.mismatch_count}[/yellow] · "
        f"[red]疑似幻觉 {rep.suspect_hallucination_count}[/red] · 未定义键 {len(rep.undefined_keys)}"
    )
    for name, layer in rep.citation_layers.items():
        console.print(f"  {name}  {layer['status']}  {layer.get('reason') or ''}", markup=False)
    for warning in rep.warnings:
        console.print(f"  ⚠ {warning}", markup=False)
    for e in rep.entries:
        if e.verification_status in ("SUSPECT_HALLUCINATION", "METADATA_MISMATCH", "UNDEFINED_KEY") or e.local_issues:
            console.print(f"  [{e.verification_status}] {e.key}: {e.raw_title or '(missing)'} — {'; '.join(e.mismatches or e.local_issues)}")


@app.command()
@_cli_errors()
def validate(
    project_dir: Path = typer.Argument(..., exists=True),
    mode: str = typer.Option("accepted", "--mode", help="accepted | preview"),
    fail_on: str = typer.Option("block", "--fail-on", help="block | warn | none"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """对当前合并后的整篇稿件执行确定性科学守卫与跨段依赖检查。"""
    if fail_on not in ("block", "warn", "none"):
        raise typer.BadParameter("--fail-on must be block, warn, or none")
    svc, pid = _load_service_and_project(project_dir)
    rep = svc.validate_project(pid, mode=mode)  # type: ignore[arg-type]
    if json_out:
        typer.echo(rep.model_dump_json(indent=2))
    else:
        console.print(f"整稿核验状态: [bold]{rep.status}[/bold] | 主张变化分类: {rep.change_class} | 检查项: {len(rep.checks)}")
        for c in rep.checks:
            color = "red" if c.status == "BLOCK" else ("yellow" if c.status == "WARN" else "green")
            console.print(f"  [{color}]{c.status}[/{color}] [{c.code}] {c.message}")
    if (fail_on == "block" and rep.status == "BLOCK") or (fail_on == "warn" and rep.status in ("WARN", "BLOCK")):
        raise typer.Exit(code=1)


@app.command()
def assess(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    mode: str = typer.Option("accepted", "--mode", help="accepted | preview"),
    compile_pdf: bool = typer.Option(False, "--compile-pdf"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """检查当前候选稿的草稿导出与正式发布资格，列出阻塞原因和缺失证据。"""
    if mode not in ("accepted", "preview"):
        raise typer.BadParameter("--mode must be accepted | preview")
    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        reviewed_hash = None
        if mode == "accepted" and compile_pdf:
            from paperstudio.v10 import ReconstructionOrchestrator

            reviewed_hash = ReconstructionOrchestrator(svc).reviewed_candidate_hash(pid)
        if reviewed_hash:
            assessment = svc._assess_snapshot(pid, compile_pdf=True, reviewed_hash=reviewed_hash).assessment
        else:
            assessment = svc.assess_candidate(pid, mode=mode, compile_pdf=compile_pdf)  # type: ignore[arg-type]
        if json_out:
            typer.echo(assessment.model_dump_json(indent=2))
            return
        typer.echo(f"candidate_hash: {assessment.candidate_hash}")
        typer.echo(f"draft_eligible: {assessment.draft_eligible}")
        typer.echo(f"verified_eligible: {assessment.verified_eligible}")
        for key in ("blocking_reasons", "missing_evidence"):
            reasons = getattr(assessment, key)
            typer.echo(f"{key}: {len(reasons)}")
            for reason in reasons:
                typer.echo(f"  {reason.model_dump_json(exclude_defaults=True)}")


@app.command()
def certify(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    expected_hash: Optional[str] = typer.Option(None, "--expected-hash"),
    compile_pdf: bool = typer.Option(False, "--compile-pdf"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """核验已采纳稿，符合发布条件时由项目服务写入发布证书。"""
    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        if compile_pdf and expected_hash is None:
            from paperstudio.v10 import ReconstructionOrchestrator

            expected_hash = ReconstructionOrchestrator(svc).reviewed_candidate_hash(pid)
        cert = svc.certify_release(pid, expected_hash=expected_hash, compile_pdf=compile_pdf)
        if json_out:
            typer.echo(cert.model_dump_json(indent=2))
        else:
            typer.echo(f"VERIFIED RELEASE\ncandidate_hash: {cert.candidate_hash}")
            typer.echo(f"证书路径: {project_dir / 'artifacts' / 'v8' / 'release_certificate.json'}")


@app.command()
def ledger(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    verify: bool = typer.Option(False, "--verify"),
    import_path: Optional[Path] = typer.Option(None, "--import", exists=True, dir_okay=False),
    compile_pdf: bool = typer.Option(False, "--compile-pdf", help="核对已编译候选稿的指纹"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """查看或核验逐条修改理由。导入时仅保存通过核验的台账。"""
    from paperstudio.editorial.rationale_ledger import RationaleLedger
    from paperstudio.v10 import ReconstructionOrchestrator

    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        path = project_dir / "artifacts" / "v10" / "rationale_ledger.json"
        orchestrator = ReconstructionOrchestrator(svc)
        record = (
            RationaleLedger.model_validate_json(import_path.read_text(encoding="utf-8-sig"))
            if import_path else orchestrator.load_ledger(pid)
        )
        if not verify and import_path is None:
            typer.echo(record.model_dump_json(indent=2))
            return
        check = orchestrator.save_ledger if import_path else orchestrator.verify_ledger
        report = check(pid, record, compile_pdf=compile_pdf)
        if json_out:
            typer.echo(report.model_dump_json(indent=2))
        else:
            typer.echo(f"{'PASS' if report.passed else 'BLOCK'} · {path}")
            typer.echo(f"candidate_hash: {report.candidate_hash}")
            typer.echo(f"事务 {report.transaction_count} · 修改 {report.atomic_edit_count} · 覆盖完整 {report.complete_coverage}")
            for violation in report.violations:
                typer.echo(f"{violation.severity} {violation.code}: {violation.message}")
        if not report.passed:
            raise typer.Exit(1)


@app.command("v10-decoys")
def v10_decoys(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    out: Optional[Path] = typer.Option(None, "--out", file_okay=False, help="新目录或空目录，默认 artifacts/v10/decoys"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """从项目原稿生成 26 类对抗样本和校准对照，保存正文及核验清单。"""
    from tempfile import TemporaryDirectory

    from paperstudio.patch.export import _destination, _publish
    from paperstudio.v10 import ReconstructionOrchestrator

    with _cli_errors(json_out=json_out):
        svc, pid = _load_service_and_project(project_dir)
        decoys = ReconstructionOrchestrator(svc).generate_decoys(pid)
        target = _destination(out or project_dir / "artifacts" / "v10" / "decoys")
        entries = []
        with TemporaryDirectory(dir=target.parent) as tmp:
            staged = Path(tmp) / "decoys"
            staged.mkdir()
            for decoy in decoys:
                name = f"{decoy.decoy_id}.tex"
                (staged / name).write_bytes(decoy.mutated_tex.encode("utf-8"))
                entries.append({**decoy.model_dump(mode="json", exclude={"mutated_tex"}), "file": name})
            payload = {"count": len(entries), "out_dir": ".", "decoys": entries}
            encoded = json.dumps(payload, ensure_ascii=False, indent=2)
            (staged / "manifest.json").write_text(encoded + "\n", encoding="utf-8")
            _publish(staged, target)
        if json_out:
            typer.echo(encoded)
        else:
            typer.echo(f"已生成 {len(entries)} 份对抗样本和对照 · {target / 'manifest.json'}")


@app.command()
@_command_errors
def export(
    project_dir: Path = typer.Argument(..., exists=True),
    out_dir: Path = typer.Argument(..., help="导出新目录（默认拒绝覆盖已有文件）"),
    compile_tex: bool = typer.Option(False, "--compile", help="若为 LaTeX 且本机装有编译器则尝试安全编译并交付 PDF"),
    require_compiled: bool = typer.Option(False, "--require-compiled", help="要求编译成功否则以非零退出"),
    shared_policy: str = typer.Option("reject", "--shared-policy", help="reject | all_occurrences"),
    export_kind: str = typer.Option("auto", "--export-kind", help="auto | verified | draft"),
    export_mode: str = typer.Option("anonymous", "--export-mode", help="anonymous | private_audit（仅限私下核查）"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """导出已采纳修改的论文工程。还原补丁和 HTML 审阅报告仅供 private_audit 私下核查。"""
    _validate_export_mode(export_mode)
    if export_kind not in ("auto", "verified", "draft"):
        raise typer.BadParameter("--export-kind 应为 auto | verified | draft")
    svc, pid = _load_service_and_project(project_dir)
    # Let the service read and recheck the persisted certificate and scores at publication.
    res = svc.export_project(
        pid,
        out_dir,
        compile_tex=compile_tex or require_compiled,
        shared_policy=shared_policy,  # type: ignore[arg-type]
        export_kind=export_kind,  # type: ignore[arg-type]
        export_mode=export_mode,  # type: ignore[arg-type]
        include_report=export_mode == "private_audit",
    )
    # The service stages and checks the report before publishing the directory.
    report_path = Path(res.output_dir) / "paperstudio_report.html"
    has_report = res.success and report_path.is_file()
    compile_failed = require_compiled and res.compiler_status != "compiled"
    if json_out:
        payload = res.model_dump(mode="json")
        if has_report:
            payload["html_report"] = str(report_path)
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        if not res.success or compile_failed:
            raise typer.Exit(code=1)
        return
    if res.success:
        if res.export_kind == "verified":
            console.print("[bold green]VERIFIED RELEASE[/bold green]")
        else:
            console.print("[bold yellow]UNVERIFIED DRAFT (NOT CERTIFIED)[/bold yellow]")
        console.print(f"[green]✓ 导出成功：[/green]{res.output_dir}")
    else:
        console.print(f"[red]✕ 导出受阻（科学守卫拦截）：[/red]{res.output_dir}")
    typer.echo(f"candidate_hash: {res.candidate_hash}")
    for warning in res.warnings:
        typer.echo(f"警告: {warning}")
    console.print(
        f"  文件数: {len(res.files)} | 实际修改文件: {res.changed_file_count} | 有效改动: {res.effective_edit_count} | "
        f"守卫状态: {res.validation.status} | 编译状态: {res.compiler_status}"
    )
    if res.compiled_pdf_path:
        console.print(f"  编译 PDF: {res.compiled_pdf_path}")
    if res.diff_path:
        console.print(f"  差异补丁: {res.diff_path}")
    if res.reverse_path:
        console.print(f"  逆向恢复补丁: {res.reverse_path}")
    if has_report:
        console.print(f"  离线审阅报告: {report_path}")
    if not res.success or compile_failed:
        raise typer.Exit(code=1)


@app.command()
@_cli_errors()
def restore(project_dir: Path = typer.Argument(..., exists=True)) -> None:
    """一键重置全部决定并恢复至原始字节状态（历史事件保留可撤销）。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.restore_original(pid)
    console.print(f"[green]✓ 已恢复至原始稿件状态[/green] (当前版本 v{st.project.version})")


@app.command()
@_cli_errors()
def brief(
    paper_type: str = typer.Option("theory", "--type"),
    domain: str = typer.Option("general", "--domain"),
    venue: str = typer.Option("GENERAL", "--venue"),
) -> None:
    """输出按论文类型、领域与目标会刊组合的差异化科学写作简报。"""
    typer.echo(json.dumps(get_editorial_brief(paper_type, domain, venue), ensure_ascii=False, indent=2))


@corpus_app.command("search")
@_cli_errors()
def corpus_search_cmd(
    query: str = typer.Argument("", help="关键词或阅读难点"),
    query_opt: Optional[str] = typer.Option(None, "--query", "-q", help="关键词或阅读难点（可选命名参数形式）"),
    tag: Optional[str] = typer.Option(None, "--tag", help="逗号分隔的难点标签"),
    paper_type: Optional[str] = typer.Option(None, "--type"),
    domain: Optional[str] = typer.Option(None, "--domain"),
    venue: Optional[str] = typer.Option(None, "--venue"),
    limit: int = typer.Option(8, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """按阅读难点检索经原文核验的顶级论文精选库。"""
    corp = get_default_corpus()
    tags = [t.strip() for t in (tag or "").split(",") if t.strip()]
    effective_query = (query_opt if query_opt is not None else query).strip()
    res = corp.retrieve(
        RetrievalQuery(
            bottleneck_tags=tags,
            query_text=effective_query,
            paper_type=paper_type,
            domain=domain,
            venue=venue,
            limit=limit,
            min_score=0.0 if (not effective_query and not tags) else 0.5,
        )
    )
    if json_out:
        typer.echo(res.model_dump_json(indent=2))
        return
    if not res.hits:
        console.print(f"[yellow]{res.empty_reason}[/yellow]")
        return
    for h in res.hits:
        e = h.exemplar
        console.print(f"[bold cyan]{e.id}[/bold cyan] [{e.tier}/{e.status}] {e.title} ({e.venue}) — score={h.score}")
        console.print(f"  可迁移动作: {e.transferable_move}")
        console.print(f"  失效边界: {e.when_it_fails}")


@corpus_app.command("stats")
@_cli_errors()
def corpus_stats_cmd() -> None:
    """查看精选案例库的分层统计与实时知识表版本指纹。"""
    import hashlib
    from paperstudio.corpus.knowledge import load_knowledge_tables

    tables = load_knowledge_tables()
    kt_sha = hashlib.sha256(
        json.dumps(tables.model_dump(mode="json"), sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    payload = {
        **get_default_corpus().stats(),
        "knowledge_tables_version": f"v14.0-live-{tables.descriptive_style_stats.schema_version}",
        "knowledge_tables_sha256": kt_sha,
        "knowledge_table_counts": {
            "official_venue_rules": len(tables.official_venue_rules.rows),
            "descriptive_style_stats": len(tables.descriptive_style_stats.rows),
            "mechanism_hypotheses": len(tables.mechanism_hypotheses.rows),
            "reader_tested_interventions": len(tables.reader_tested_interventions.rows),
            "human_status": tables.reader_tested_interventions.human_status,
        },
    }
    typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))


@app.command("research")
@_command_errors
def research_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False, help=".paperproject 目录路径"),
    mode: str = typer.Option("offline", "--mode", help="offline | live"),
    provider: str = typer.Option("offline", "--provider", help="offline | ollama | codex_cli | openai_compat | anthropic | gemini"),
    model: str = typer.Option("", "--model", help="模型名称"),
    consent: bool = typer.Option(False, "--consent", help="显式同意本次研究将稿件发送至所选模型"),
    max_requests: Optional[int] = typer.Option(None, "--max-requests", min=0, help="项目累计请求上限"),
    max_tokens: Optional[int] = typer.Option(None, "--max-tokens", min=0, help="项目累计令牌上限"),
    expected_version: Optional[int] = typer.Option(None, "--expected-version", min=0),
    ledger: Optional[Path] = typer.Option(None, "--ledger", exists=True, dir_okay=False, help="待核验的五遍重建账本 JSON"),
    json_out: bool = typer.Option(False, "--json", help="输出结构化 JSON"),
) -> None:
    """运行离线规则核验，或经明确授权启动四角色模型研究并保存证据轨迹。"""
    if mode not in {"offline", "live"}:
        raise typer.BadParameter("--mode must be offline | live")
    if mode == "live" and provider == "offline":
        raise typer.BadParameter("--mode live requires a model --provider")
    if mode == "live" and not consent:
        raise ConsentRequired("live_research_requires_consent")
    svc, pid = _load_service_and_project(project_dir)
    bundle = svc.run_research(
        pid, mode=mode, provider=provider, model=model, consent_granted=consent,
        max_requests=max_requests, max_tokens=max_tokens, expected_version=expected_version,
        ledger=_read_object(ledger) if ledger is not None else None,
    )
    _show_research(bundle, json_out=json_out)


@app.command("research-get")
@_command_errors
def research_get(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    run_id: Optional[str] = typer.Option(None, "--run-id", help="默认读取最近一次运行"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """读取已保存的研究结果，不发起模型请求。"""
    svc, pid = _load_service_and_project(project_dir)
    _show_research(svc.get_research(pid, run_id=run_id), json_out=json_out)


def _show_research(bundle: dict[str, Any], *, json_out: bool) -> None:
    status = bundle["status"]
    if json_out:
        typer.echo(json.dumps(bundle, ensure_ascii=False, allow_nan=False, indent=2))
    else:
        console.print("[bold cyan]Paper Studio v17 Research Analysis[/bold cyan]")
        typer.echo(f"  run_id={bundle['run_id']} status={status} execution_source={bundle['execution_source']}")
        if bundle["mode"] == "live":
            typer.echo(f"  {bundle['provider']}/{bundle['model']}  tokens={bundle['usage']['total_tokens']}")
            typer.echo(f"  Uncovered units: {len(bundle['uncovered_units'])}  Truncated: {bundle['truncation_occurred']}")
            for name, role in bundle["roles"].items():
                typer.echo(f"  {name}: {role['status']} ({len(role['evaluated_units'])} units)")
                for error in role["errors"]:
                    typer.echo(f"    {error}")
            typer.echo(f"  Verified: {len(bundle['verified_findings'])}  Quarantined: {len(bundle['research_candidate_zone'])}")
        else:
            _show_offline_research(bundle)
    if status != "complete":
        raise typer.Exit(1)


def _show_offline_research(bundle: dict[str, Any]) -> None:
    sc = bundle["science_track"]
    gate = sc["sufficiency_gate"]
    ex = bundle["expression_track"]
    audit = bundle["five_pass_audit"]
    typer.echo(f"  knowledge={bundle['knowledge_source_version']} ({bundle['knowledge_source_sha256'][:12]})")
    typer.echo(f"  Sufficiency Gate: {gate['status']} (halt_polishing={gate['should_halt_polishing']})")
    typer.echo(f"  Five-pass audit: {audit['status']} (passed={audit['passed']})")
    for issue in audit["issues"]:
        typer.echo(f"    Issue: {issue}")
    for warning in audit["warnings"]:
        typer.echo(f"    Warning: {warning}")
    typer.echo(f"  Narrative Mode: {ex['narrative_mode']} — {ex['narrative_mode_rationale']}")
    typer.echo(
        f"  Assumptions: {len(sc['assumptions'])} | Symbol Conflicts: {len(sc['symbol_conflicts'])} | "
        f"Orphaned Advice: {len(sc['orphaned_advice'])} | Interventions: {len(ex['interventions'])}"
    )


@app.command("trace")
@_command_errors
def trace_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    run_id: Optional[str] = typer.Option(None, "--run-id", help="默认读取最近一次运行"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """核验并展示从导入到导出的七站证据轨迹。"""
    svc, pid = _load_service_and_project(project_dir)
    trace = svc.get_trace(pid, run_id=run_id)
    if json_out:
        typer.echo(json.dumps(trace, ensure_ascii=False, allow_nan=False, indent=2))
    else:
        typer.echo(f"run_id={trace['run_id']} status={trace['status']} verified={trace['verified']}")
        for station in trace["stations"]:
            typer.echo(f"{station['station']}  {station['status']}  {station['sha256']}")
        typer.echo(f"chain_sha256={trace['chain_sha256']}")
    if not trace["verified"]:
        raise typer.Exit(1)


@app.command("candidate-tree")
@_command_errors
def candidate_tree_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    revive: Optional[str] = typer.Option(None, "--revive", help="将被拒候选恢复为待审子项"),
    expected_version: Optional[int] = typer.Option(None, "--expected-version", min=0),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """查看候选树和被拒候选的损失、理由与可恢复状态。"""
    if expected_version is not None and revive is None:
        raise typer.BadParameter("--expected-version requires --revive")
    svc, pid = _load_service_and_project(project_dir)
    tree = (svc.get_candidate_tree(pid) if revive is None else
            svc.revive_candidate(pid, revive, expected_version=expected_version))
    if json_out:
        typer.echo(json.dumps(tree, ensure_ascii=False, allow_nan=False, indent=2))
    else:
        console.print_json(data=tree, ensure_ascii=False)


@app.command("rollback-group")
@_command_errors
def rollback_group_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False),
    proposal_ids: list[str] = typer.Argument(..., help="需要成组回滚的提案 ID"),
    expected_version: Optional[int] = typer.Option(None, "--expected-version", min=0),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """原子回滚指定提案的审阅决定。"""
    svc, pid = _load_service_and_project(project_dir)
    state = svc.rollback_group(pid, proposal_ids, expected_version=expected_version)
    if json_out:
        typer.echo(json.dumps({**_revision_info(state), "proposal_ids": proposal_ids}, ensure_ascii=False))
    else:
        typer.echo(f"已成组回滚 {len(proposal_ids)} 项提案 (v{state.project.version})")


@app.command("mcp")
def mcp_cmd() -> None:
    """启动本地 MCP 服务器，每行读取并写入一条 JSON-RPC 2.0 消息。"""
    from paperstudio.mcp_server import serve

    serve()


@blind_app.command("probe")
@_cli_errors()
def blind_probe_cmd(
    project_dir: Path = typer.Argument(..., exists=True),
    out_dir: Path = typer.Argument(...),
    target_node_id: Optional[str] = typer.Option(None, "--node"),
) -> None:
    """为当前项目生成隔离的 11 项盲读探针材料与主持人私有对照表。"""
    svc, pid = _load_service_and_project(project_dir)
    st = svc.get_state(pid)
    root_nodes = _root_nodes_only(st)
    bundle = BlindEvaluator.probe(
        st.project.name,
        [n.model_dump(mode="json") for n in root_nodes],
        target_node_id=target_node_id,
        out_dir=out_dir,
    )
    console.print(f"[green]✓ 已生成盲读探针：[/green]{out_dir} (共 {len(bundle.probes)} 份隔离题签)")


@blind_app.command("pair")
@_cli_errors()
def blind_pair_cmd(
    left_dir: Path = typer.Argument(..., exists=True),
    right_dir: Path = typer.Argument(..., exists=True),
    out_dir: Path = typer.Argument(...),
    seed: Optional[int] = typer.Option(None, "--seed", help="仅在需要复现实验时指定随机种子"),
) -> None:
    """随机匿名配对两版稿件，检查版本/模型名泄漏并生成盲评目录。"""
    res = BlindEvaluator.pair(left_dir, right_dir, out_dir, seed=seed)
    typer.echo(json.dumps(res, ensure_ascii=False, indent=2))


@blind_app.command("score")
@_cli_errors()
def blind_score_cmd(review_dir: Path = typer.Argument(..., exists=True)) -> None:
    """按人/模型/自检分通道统计盲评结果，强制执行事实错误一票否决。"""
    res = BlindEvaluator.score(review_dir)
    typer.echo(json.dumps(res, ensure_ascii=False, indent=2))


@blind_app.command("create-bidirectional")
@_cli_errors()
def blind_create_bidirectional(
    orig_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    rev_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    out_dir: Optional[Path] = typer.Argument(None, file_okay=False),
    out: Optional[Path] = typer.Option(None, "--out", file_okay=False),
) -> None:
    """生成正反顺序的匿名稿件对，主持人密钥保存在 private 目录。"""
    destination = out_dir or out
    if destination is None or (out_dir is not None and out is not None):
        raise typer.BadParameter("请使用位置参数 OUT_DIR 或 --out 指定一个输出目录")
    package = BlindEvaluator.bidirectional_package(
        orig_file.read_text(encoding="utf-8-sig"), rev_file.read_text(encoding="utf-8-sig"), destination,
    )
    typer.echo(json.dumps(package, ensure_ascii=False, indent=2))


@blind_app.command("score-bidirectional")
@_cli_errors()
def blind_score_bidirectional(
    key: Path = typer.Argument(..., exists=True, dir_okay=False),
    judgments: Path = typer.Argument(..., exists=True, dir_okay=False),
    project: Optional[Path] = typer.Option(None, "--project", exists=True, file_okay=False),
) -> None:
    """汇总双向盲评，核验位置偏差与事实否决，可将报告写入项目。"""
    rows = json.loads(judgments.read_text(encoding="utf-8-sig"))
    if isinstance(rows, dict):
        rows = rows.get("judgments")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise typer.BadParameter("judgments 必须是由 JSON 对象组成的数组")
    for row in rows:
        for field in ("x_factual_pass", "y_factual_pass"):
            if field in row and not isinstance(row[field], bool):
                raise typer.BadParameter(f"{field} 必须是布尔值")
    report = BlindEvaluator.score_bidirectional(_read_object(key), rows)
    if project is not None:
        save_blind_review_report(project, report)
    typer.echo(json.dumps(report, ensure_ascii=False, indent=2))


@app.command("v8-archaeology")
@_cli_errors()
def v8_archaeology_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False, help=".paperproject 目录路径"),
    out: Optional[Path] = typer.Option(None, "--out", dir_okay=False, help="可选输出 JSON 文件路径"),
) -> None:
    """v8.0 Stage 1 · 导出无压缩全覆盖科学考古 packet（完整正文/定理/图表/覆盖清单）。"""
    from paperstudio.editorial.v8_engine import build_v8_archaeology_packet

    svc, pid = _load_service_and_project(project_dir)
    st = svc.get_state(pid)
    pkt = build_v8_archaeology_packet(st)
    encoded = json.dumps(pkt, ensure_ascii=False, indent=2)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(encoded + "\n", encoding="utf-8")
        console.print(f"[green]✓ 已导出 v8.0 Stage 1 Archaeology packet：[/green]{out} (覆盖对象 {pkt['coverage_manifest']['required_artifacts']} 项)")
    else:
        typer.echo(encoded)


@app.command("v8-tournament")
@_cli_errors()
def v8_tournament_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False, help=".paperproject 目录路径"),
    archaeology: Optional[Path] = typer.Option(None, "--archaeology", exists=True, dir_okay=False, help="可选 Stage 1 Archaeology JSON 路径"),
    out: Optional[Path] = typer.Option(None, "--out", dir_okay=False, help="可选输出 JSON 文件路径"),
) -> None:
    """v8.0 Stage 2 · 导出多路线全稿架构竞技场 packet（含 R0_original 对照、10 个可组合推理算子与匿名化障碍算子）。"""
    from paperstudio.editorial.v8_engine import build_v8_tournament_packet

    svc, pid = _load_service_and_project(project_dir)
    st = svc.get_state(pid)
    arch_obj = _read_object(archaeology) if archaeology is not None else {}
    pkt = build_v8_tournament_packet(st, arch_obj)
    encoded = json.dumps(pkt, ensure_ascii=False, indent=2)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(encoded + "\n", encoding="utf-8")
        console.print(f"[green]✓ 已导出 v8.0 Stage 2 Tournament packet：[/green]{out} (候选路线 {len(pkt['required_routes'])} 条)")
    else:
        typer.echo(encoded)


@app.command("v8-materialize")
@_cli_errors()
def v8_materialize_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False, help=".paperproject 目录路径"),
    mode: str = typer.Option("preview", "--mode", help="preview | accepted"),
    compile_pdf: bool = typer.Option(False, "--compile-pdf", help="同时编译修订稿 PDF 并绑定哈希至候选指纹 H_C"),
    shared_policy: str = typer.Option("reject", "--shared-policy", help="reject | all_occurrences"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """v8.0 P1 · 实体化并重新解析真实修订稿，计算 7 维候选指纹 H_C、双向主张核查与多对多溯源边。"""
    if mode not in ("preview", "accepted"):
        raise typer.BadParameter("--mode 应为 preview | accepted")
    svc, pid = _load_service_and_project(project_dir)
    rev = svc.materialize_and_reingest(
        pid,
        mode=mode,  # type: ignore[arg-type]
        compile_pdf=compile_pdf,
        shared_policy=shared_policy,  # type: ignore[arg-type]
    )
    summary = {
        "mode": mode,
        "candidate_hash": rev.fingerprint.candidate_hash,
        "reverse_verified": rev.reverse_verified,
        "validation_status": rev.validation.status,
        "claim_audit_certified": rev.claim_audit.certified,
        "alignment_edges_count": len(rev.alignment_edges),
        "revised_nodes_count": len(rev.nodes),
        "compiler_status": rev.compiler_status,
        "compiled_pdf_sha256": rev.compiled_pdf_sha256,
        "warnings": rev.warnings,
    }
    v8_dir = project_dir / "artifacts" / "v8"
    v8_dir.mkdir(parents=True, exist_ok=True)
    (v8_dir / "materialized_latest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if json_out:
        typer.echo(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        console.print(
            f"[green]✓ P1 实体化重解析完成 ({mode})[/green] · H_C=[cyan]{rev.fingerprint.candidate_hash[:12]}[/cyan] · "
            f"逆补丁校验={rev.reverse_verified} · 守卫={rev.validation.status} · 主张认证={rev.claim_audit.certified} · "
            f"溯源边={len(rev.alignment_edges)}"
        )


@app.command("audit")
@app.command("v9-audit")
@_cli_errors()
def v9_audit_cmd(
    project_dir: Path = typer.Argument(..., exists=True, file_okay=False, help=".paperproject directory path"),
    track: str = typer.Option(
        "theory",
        "--track",
        help="theory | architecture_mechanism | generative_vision | llm_rl_empirical | nature_science_ai4s",
    ),
    mode: str = typer.Option("preview", "--mode", help="preview | accepted"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """v9.0 Layer 0 + Layer 2/5 · Whole-manuscript Baseline Defect Audit, Distributional Semantic Flow, Symbol Forensics & Subtraction Pass."""
    from paperstudio.v10.orchestrator import audit_snapshot
    from paperstudio.v9.semantic_flow import audit_subtraction_and_voice

    if mode not in ("preview", "accepted"):
        raise typer.BadParameter("--mode must be preview | accepted")
    svc, pid = _load_service_and_project(project_dir)
    st = svc.get_state(pid)
    store = svc._store(pid)
    try:
        from paperstudio.patch.engine import is_comparison

        originals = {f.path: store.read_object(f.sha256) for f in st.files if not is_comparison(f.path)}
        rev = svc.materialize_and_reingest(pid, mode=mode, compile_pdf=False)  # type: ignore[arg-type]
        if rev.project_revision_id != st.project_revision_id:
            raise ValueError("project_revision_changed")
        comp_ids = {f.id for f in st.files if is_comparison(f.path)}
        orig_root_nodes = [n for n in st.nodes if n.anchor.source_file_id not in comp_ids]
        rev_root_nodes = [n for n in rev.nodes if n.anchor.source_file_id not in comp_ids]
        rev_root_files = {p: b for p, b in rev.files_by_path.items() if not is_comparison(p)}
        b0, original = audit_snapshot(st, originals, orig_root_nodes)
        b1, revised = audit_snapshot(st, rev_root_files, rev_root_nodes)
        chash = rev.fingerprint.candidate_hash
    except Exception as exc:
        if json_out:
            typer.echo(json.dumps({"materialization_error": str(exc)}, ensure_ascii=False))
        else:
            typer.echo(f"materialization_error: {exc}", err=True)
        raise typer.Exit(1) from exc

    f0 = audit_subtraction_and_voice(original.text, track=track)
    f1 = audit_subtraction_and_voice(revised.text, track=track, baseline_source_tex=original.text)
    payload = {
        "schema_version": "9.0",
        "track": f1.track,
        "mode": mode,
        "candidate_hash": chash,
        "baseline_before": b0.model_dump(mode="json"),
        "baseline_after": b1.model_dump(mode="json"),
        "coverage_before": original.model_dump(mode="json", exclude={"text"}),
        "coverage_after": revised.model_dump(mode="json", exclude={"text"}),
        "semantic_flow_before": f0.model_dump(mode="json"),
        "semantic_flow_after": f1.model_dump(mode="json"),
    }
    if json_out:
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        return

    console.print(f"[bold cyan]Paper Studio v9.0 Audit[/bold cyan] · track=[green]{f1.track}[/green] · H_C={chash[:12]}")
    console.print(
        f"  Layer 0 Baseline Deliverability: before=[{'green' if b0.deliverable_clean else 'red'}]{b0.deliverable_clean}[/] "
        f"(BLOCK={b0.blocking_count}, WARN={b0.warning_count}) -> "
        f"after=[{'green' if b1.deliverable_clean else 'red'}]{b1.deliverable_clean}[/] "
        f"(BLOCK={b1.blocking_count}, WARN={b1.warning_count})"
    )
    console.print(
        f"  Layer 2 Semantic Flow: Q1->Q4 persistence {f0.flow.q1_to_q4_primitive_persistence_pct}% -> "
        f"{f1.flow.q1_to_q4_primitive_persistence_pct}% (classic p50=32.4%) | "
        f"escalation {f0.flow.escalation_ratio} -> {f1.flow.escalation_ratio} (classic p50=1.44)"
    )
    console.print(
        f"  Layer 5 Voice & Subtraction: net_delta={f1.net_word_delta_pct}% | "
        f"eval_adverbs={f1.symbols.eval_adverbs_1k}/1k | init_however={f1.symbols.sent_init_however_1k}/1k | "
        f"findings={len(f1.subtraction_findings)}"
    )
    for d in b1.defects:
        console.print(f"    [red][{d.severity}][/red] {d.code}: {d.title}")
    for sf in f1.subtraction_findings:
        console.print(f"    [yellow][{sf.severity}][/yellow] {sf.code}: {sf.message}")


@app.command("standard")
@_cli_errors()
def standard_cmd(
    paper_type: str = typer.Option("overall", "--type", help="overall | theory | architecture_mechanism | generative_vision | llm_rl_empirical | nature_science_ai4s"),
    v9: bool = typer.Option(False, "--v9", help="Output v9.0 179-paper 3-layer (Semantic Genome x Flow x 42-Symbol) standard"),
    v10: bool = typer.Option(False, "--v10", help="Output the v10.0 first-principles scientific exposition standard"),
    as_json: bool = typer.Option(False, "--json", help="输出结构化 JSON（默认输出可直接复用的精炼写作宪法）"),
) -> None:
    """Writing standard from verified landmark papers benchmarked against cleaned ordinary arXiv controls."""
    from paperstudio.corpus.benchmarks import (
        format_reusable_standard_prompt,
        format_v9_three_layer_prompt_en,
        format_v10_first_principles_prompt_en,
        get_reusable_writing_standard,
        get_v9_three_layer_standard,
    )

    if v9 and v10:
        raise typer.BadParameter("Choose either --v9 or --v10")
    if v10:
        prompt = format_v10_first_principles_prompt_en(paper_type)
        if as_json:
            from paperstudio.v10 import TWELVE_ELIGIBLE_ROUTES

            standard = get_v9_three_layer_standard(paper_type)
            standard.update(
                schema_version="10.0", paper_type=paper_type, prompt=prompt, prompt_constitution_en=prompt,
                twelve_eligible_routes=[route.model_dump(mode="json") for route in TWELVE_ELIGIBLE_ROUTES],
            )
            typer.echo(json.dumps(standard, ensure_ascii=False, indent=2))
        else:
            typer.echo(prompt)
    elif v9:
        if as_json:
            typer.echo(json.dumps(get_v9_three_layer_standard(paper_type), ensure_ascii=False, indent=2))
        else:
            typer.echo(format_v9_three_layer_prompt_en(paper_type))
    elif as_json:
        typer.echo(json.dumps(get_reusable_writing_standard(paper_type), ensure_ascii=False, indent=2))
    else:
        typer.echo(format_reusable_standard_prompt(paper_type))


@app.command("venue")
@app.command("v11-audit")
@_command_errors
def v11_audit(
    project_dir: Path = typer.Argument(..., exists=True),
    venue: Optional[str] = typer.Option(None, "--venue", help="目标会议/期刊，如 ICML / NeurIPS / ICLR / CVPR / ACL / Nature / IEEE TIT"),
    year: Optional[int] = typer.Option(None, "--year", help="投稿年份"),
    phase: Optional[str] = typer.Option(None, "--phase", help="initial | rebuttal | camera_ready | preprint"),
    submission_track: Optional[str] = typer.Option(None, "--submission-track", help="会议或期刊的投稿赛道，如 main / data"),
    article_type: Optional[str] = typer.Option(None, "--article-type", help="投稿文章类型，如 full / short"),
    track: str = typer.Option("theory", "--track", help="论文赛道：theory | architecture_mechanism | generative_vision | llm_rl_empirical | nature_science_ai4s"),
    pdf_path: Optional[Path] = typer.Option(
        None, "--pdf", exists=True, dir_okay=False,
        help="指定外部 PDF。默认优先使用当前已采纳稿的编译结果，其次使用项目保存的配套 PDF。",
    ),
    save_snapshot: bool = typer.Option(True, "--save-snapshot/--no-save-snapshot", help="写入 artifacts/v11/v11_snapshot.json 供 Web Studio 展示"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """运行 Paper Studio v11.0 有限空间预算、标题工坊、附录导航、匿名性与排版综合体检。"""
    from paperstudio.manuscript.venue_audit import V11AuditRequest, audit_project_venue

    svc, pid = _load_service_and_project(project_dir)
    constraints = {
        "venue": venue, "year": year, "phase": phase, "submission_track": submission_track, "article_type": article_type,
    }
    options = V11AuditRequest(
        track=track, save_snapshot=save_snapshot, **{k: v for k, v in constraints.items() if v is not None},
    )
    snapshot = audit_project_venue(svc, pid, options, pdf_path=pdf_path)
    if json_out:
        typer.echo(json.dumps(snapshot, indent=2, ensure_ascii=False))
    else:
        policy = snapshot["policy"] or {}
        budget = snapshot["page_budget"] or {}
        typer.echo(
            f"v11.0 Audit · policy={policy.get('policy_id', 'UNKNOWN')} · "
            f"pdf_origin={snapshot['pdf_origin']} · pages={budget.get('total_pages', '-')} · "
            f"budget={budget.get('status', 'NO_PDF')} · "
            f"compliance={snapshot['compliance']['status']} · anonymity={snapshot['anonymity']['status']} · "
            f"typography={snapshot['typography']['status']}"
        )


@app.command("package-skill")
@_cli_errors()
def package_skill(
    out_zip: Path = typer.Argument(..., help="输出自包含 Skill ZIP 路径（拒绝覆盖已有文件）"),
) -> None:
    """打包可独立安装的 paper-studio Skill ZIP 并输出逐文件 SHA-256 校验摘要（支持源码与 wheel 两种安装形态）。"""
    import hashlib
    import zipfile

    if out_zip.exists():
        raise FileExistsError(f"Refusing to overwrite existing file: {out_zip}")

    skill_root = get_skill_dir()
    corpus_data = Path(__file__).resolve().parent / "corpus" / "data"
    if not (skill_root / "SKILL.md").is_file():
        raise FileNotFoundError(f"Skill source directory not found: {skill_root}")

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, str] = {}
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(skill_root.rglob("*")):
            if p.is_file():
                arc = f"paper-studio/{p.relative_to(skill_root).as_posix()}"
                raw = p.read_bytes()
                zf.writestr(arc, raw)
                manifest[arc] = hashlib.sha256(raw).hexdigest()
        for p in sorted(corpus_data.rglob("*")):
            if p.is_file() and p.suffix.lower() in (".json", ".csv", ".md"):
                arc = f"paper-studio/references/corpus/{p.relative_to(corpus_data).as_posix()}"
                raw = p.read_bytes()
                zf.writestr(arc, raw)
                manifest[arc] = hashlib.sha256(raw).hexdigest()
        for hb_name in ("BEST_PAPER_WRITING_STANDARD.md", "BEST_PAPER_WRITING_STANDARD.zh-CN.md"):
            hb_path = get_handbook_path(hb_name)
            if hb_path is not None and hb_path.is_file():
                raw_hb = hb_path.read_bytes()
                arc_hb = f"paper-studio/references/{hb_name}"
                zf.writestr(arc_hb, raw_hb)
                manifest[arc_hb] = hashlib.sha256(raw_hb).hexdigest()
        zf.writestr("paper-studio/MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    zip_sha = hashlib.sha256(out_zip.read_bytes()).hexdigest()
    typer.echo(json.dumps({"zip": str(out_zip), "files": len(manifest), "sha256": zip_sha}, ensure_ascii=False, indent=2))


@app.command("v12-forensics")
@_cli_errors()
def v12_forensics(
    pdf_path: Path = typer.Argument(..., exists=True, help="待审计的 PDF 路径"),
    max_layout_pages: Optional[int] = typer.Option(None, "--max-layout-pages", min=1, help="几何与阅读顺序检查页数上限（默认全部）"),
    json_out: bool = typer.Option(False, "--json", help="输出机器可读 JSON"),
) -> None:
    """运行 Paper Studio v12.0 异构 PDF 取证、Type-1 /ToUnicode 数学字体审计、嵌入几何与阅读顺序检查。"""
    from paperstudio.ingest.optional_pdf import require_pymupdf

    require_pymupdf()
    from paperstudio.forensics import audit_pdf_forensics
    from paperstudio.layout import audit_embedded_pdf_layout, audit_pdf_reading_order

    forensics = audit_pdf_forensics(pdf_path, run_secondary_engines=True)
    n_pages = forensics.physical_pages if max_layout_pages is None else min(forensics.physical_pages, max_layout_pages)
    layout = audit_embedded_pdf_layout(pdf_path, pages=list(range(1, n_pages + 1)))
    reading = audit_pdf_reading_order(pdf_path, max_pages=n_pages)
    result = {
        "schema_version": "12.0",
        "pdf_path": str(pdf_path),
        "forensics": forensics.model_dump(mode="json"),
        "layout": layout.model_dump(mode="json"),
        "reading_order": reading.model_dump(mode="json"),
    }
    if json_out:
        typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        typer.echo(
            f"v12.0 Forensics · pages={forensics.physical_pages} · "
            f"math_trusted={forensics.math_text_layer_trusted} · "
            f"silent_erasure={forensics.silent_math_erasure_suspected} · "
            f"ghost_xobjects={len(forensics.ghost_xobject_pages)} · "
            f"legend_overflows={len(layout.legend_overflows)} · "
            f"color_conflicts={len(layout.color_conflicts)} · "
            f"reading_breaks={len(reading.reading_breaks)}"
        )


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    app()


if __name__ == "__main__":
    main()
