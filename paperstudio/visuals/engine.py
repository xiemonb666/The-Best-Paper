"""Paper Studio v11.0 4-Action Visual, Drawing-Style, Provenance & 6-Axis Verification Engine.

Implements the four tightly coupled visual operations grounded in our 179-paper + 6-landmark audit:
1. Diagnose: per-figure/table scientific utility, visual legibility, color/grayscale safety, placement, and PDF crop checks.
2. Optimize: task-to-visual-grammar selection & cohesive palette/layout spec (TikZ, pgfplots, Matplotlib, booktabs).
3. Supplement: ClaimGraph-driven discovery of high-leverage missing visuals (Paradox Curve, Minimal Primitive,
   Regime Map, Toy State Evolution, Summary Comparison Table, Failure-Mode Matrix) funded via SpaceTransaction.
4. Verify: strict 6-axis verification (`syntax`, `provenance`, `scientific`, `geometry`, `compiled_render`,
   `reader_ablation`) with strict 5-type evidence lineage (`EMPIRICAL`, `ANALYTICAL`, `CONCEPTUAL`,
   `REPRODUCED`, `PROPOSED_NOT_MEASURED`) — blocking fabricated empirical curves, blank SVGs, and stale crops!
"""

from __future__ import annotations

import math
import re
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from paperstudio.ingest.latex import _argument
from paperstudio.models import Schema
from paperstudio.v9.claim_graph import ClaimGraph
from paperstudio.v9.visual_spec import (
    BoundaryAssertion,
    MathVisualSpec,
    verify_visual_spec,
)

VisualEvidenceType = Literal[
    "EMPIRICAL",
    "ANALYTICAL",
    "CONCEPTUAL",
    "REPRODUCED",
    "PROPOSED_NOT_MEASURED",
]

VisualBackend = Literal["tikz", "pgfplots", "matplotlib_pdf", "svg", "latex_booktabs", "raster_original"]

VisualGrammarArchetype = Literal[
    "paradox_dual_curve_resnet",
    "minimal_primitive_blueprint_resnet",
    "shared_grammar_state_evolution_gan",
    "hierarchical_zoom_and_table_attention",
    "semantic_coordinate_layout_unet",
    "hybrid_width_vector_and_intuition_flow",
    "multi_evidence_and_failure_panel_af3",
    "summary_comparison_table",
    "ablation_small_multiples",
    "regime_map",
]

# Okabe-Ito / colorblind-safe publication palette (distinct in Deuteranopia, Protanopia, Tritanopia & grayscale)
COLORBLIND_SAFE_PALETTE: dict[str, str] = {
    "ink": "#1E293B",
    "muted": "#475569",
    "teal": "#0F766E",
    "amber": "#B45309",
    "rust": "#C2410C",
    "blue": "#0369A1",
    "purple": "#6D28D9",
    "slate_bg": "#F1F5F9",
}


class VisualDataLineage(Schema):
    evidence_type: VisualEvidenceType
    source_description: str
    source_file_sha256: str = ""
    script_sha256: str = ""
    asset_sha256: str = ""
    candidate_pdf_sha256: str = ""
    rendered_crop_sha256: str = ""
    explicitly_marked_conceptual: bool = False
    ai_generated_media: bool = False
    ai_editorial_permission_documented: bool = False


class FigureArgumentContract(Schema):
    """Paper Studio v15 (§6): Every candidate figure must answer what reader judgment changes."""

    before_reader_judgment: str
    after_reader_judgment: str
    visual_task: Literal[
        "compare_error_directions",
        "expose_mechanism_difference",
        "locate_failure_regime",
        "show_exact_geometric_construction",
        "summarize_multi_axis_tradeoff",
    ] = "expose_mechanism_difference"
    alternatives_compared: list[Literal[
        "original_figure",
        "minimal_evidence_figure",
        "redesigned_figure",
        "delete_figure",
        "compact_table",
        "single_sentence",
    ]] = Field(default_factory=lambda: ["original_figure", "minimal_evidence_figure", "compact_table"])
    standalone_evidence_question: str = "What visual evidence supports your conclusion, and what cannot be inferred from the figure alone?"
    standalone_checked: bool = False
    figure_plus_caption_checked: bool = False
    in_context_checked: bool = False
    equal_area_fair_comparison: bool = True


class FigureGeometryAuditV15(Schema):
    """Vector PDF/SVG visual collision, margin-clipping, legibility & duplicate-legend audit."""

    passed: bool
    text_overlap_pairs: list[dict[str, Any]] = Field(default_factory=list)
    edge_clip_warnings: list[dict[str, Any]] = Field(default_factory=list)
    small_text_spans: list[dict[str, Any]] = Field(default_factory=list)
    duplicate_legend_entries: list[str] = Field(default_factory=list)
    extractor_available: bool = True
    notes: list[str] = Field(default_factory=list)


class VisualSpecV11(Schema):
    figure_id: str
    panel_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    question_answered: str
    grammar_archetype: VisualGrammarArchetype
    backend: VisualBackend = "tikz"
    span_mode: Literal["single_column", "full_width", "appendix_full"] = "single_column"
    estimated_page_fraction: float = 0.22
    palette_hex: list[str] = Field(default_factory=lambda: ["#1E293B", "#0F766E", "#C2410C"])
    caption: str = ""
    tikz_source: str = ""
    svg_source: str = ""
    latex_table_source: str = ""
    lineage: VisualDataLineage
    boundary_assertions: list[BoundaryAssertion] = Field(default_factory=list)
    argument_contract: FigureArgumentContract | None = None


class SixAxisVerification(Schema):
    syntax_verified: bool = False
    provenance_verified: bool = False
    scientific_verified: bool = False
    geometry_verified: bool = False
    compiled_render_verified: bool = False
    reader_ablation_verified: bool = False


class VisualAuditReportV11(Schema):
    figure_id: str
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    evidence_type: VisualEvidenceType
    axes: SixAxisVerification = Field(default_factory=SixAxisVerification)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    colorblind_distinct_pairs_ratio: float | None = None
    rendered_crop_path: str = ""
    rendered_crop_sha256: str = ""


class VisualOpportunity(Schema):
    opportunity_id: str
    target_section: str
    claim_ids: list[str]
    reader_difficulty: str
    recommended_archetype: VisualGrammarArchetype
    recommended_span: Literal["single_column", "full_width", "appendix_full"]
    alternatives_compared: list[str]
    estimated_page_cost: float
    funding_hint: str
    evidence_type_required: VisualEvidenceType


class VisualAblationStimulus(Schema):
    figure_id: str
    arm_original_figure_path: str = ""
    arm_revised_figure_path: str = ""
    arm_text_only_excerpt: str = ""
    arm_figure_plus_text_excerpt: str = ""
    frozen_reader_tasks: list[str] = Field(default_factory=list)
    blind_ready: bool = False


def _hex_to_rgb(h: str) -> tuple[float, float, float] | None:
    s = h.strip().lstrip("#")
    if len(s) != 6 or not re.fullmatch(r"[0-9A-Fa-f]{6}", s):
        return None
    return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)


def _deuteranopia_sim(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Viénot et al. deuteranopia projection in linear-approx RGB for colorblind contrast screening."""
    r, g, b = rgb
    return (
        min(1.0, max(0.0, 0.625 * r + 0.375 * g)),
        min(1.0, max(0.0, 0.700 * r + 0.300 * g)),
        min(1.0, max(0.0, 0.300 * g + 0.700 * b)),
    )


def _protanopia_sim(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Viénot et al. protanopia projection in linear-approx RGB."""
    r, g, b = rgb
    return (
        min(1.0, max(0.0, 0.567 * r + 0.433 * g)),
        min(1.0, max(0.0, 0.558 * r + 0.442 * g)),
        min(1.0, max(0.0, 0.242 * g + 0.758 * b)),
    )


def _tritanopia_sim(rgb: tuple[float, float, float]) -> tuple[float, float, float]:
    """Viénot et al. tritanopia projection in linear-approx RGB."""
    r, g, b = rgb
    return (
        min(1.0, max(0.0, 0.950 * r + 0.050 * g)),
        min(1.0, max(0.0, 0.433 * g + 0.567 * b)),
        min(1.0, max(0.0, 0.475 * g + 0.525 * b)),
    )


def _luminance(rgb: tuple[float, float, float]) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def check_palette_accessibility(palette_hex: list[str]) -> tuple[float, list[str]]:
    """Verify palette discriminability across grayscale, deuteranopia, protanopia, and tritanopia."""
    rgbs = [(h, _hex_to_rgb(h)) for h in palette_hex]
    valid = [(h, c) for h, c in rgbs if c is not None]
    if len(valid) < 2:
        return 1.0, []
    total_pairs = 0
    distinct_pairs = 0
    warnings: list[str] = []
    for i in range(len(valid)):
        for j in range(i + 1, len(valid)):
            total_pairs += 1
            h1, c1 = valid[i]
            h2, c2 = valid[j]
            d1, d2 = _deuteranopia_sim(c1), _deuteranopia_sim(c2)
            p1, p2 = _protanopia_sim(c1), _protanopia_sim(c2)
            t1, t2 = _tritanopia_sim(c1), _tritanopia_sim(c2)
            deut_dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(d1, d2)))
            prot_dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(p1, p2)))
            trit_dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(t1, t2)))
            min_cvd = min(deut_dist, prot_dist, trit_dist)
            gray_diff = abs(_luminance(c1) - _luminance(c2))
            if min_cvd >= 0.14 or gray_diff >= 0.16:
                distinct_pairs += 1
            else:
                warnings.append(
                    f"Palette pair ({h1}, {h2}) has low colorblind/grayscale separation "
                    f"(min_cvd={min_cvd:.2f}, gray={gray_diff:.2f}); differentiate also by dash/marker shape."
                )
    return round(distinct_pairs / max(total_pairs, 1), 3), warnings


def _load_pymupdf():
    """Load PyMuPDF cleanly via shared optional_pdf helper when available, else clean actionable RuntimeError."""
    try:
        from paperstudio.ingest.optional_pdf import require_pymupdf  # type: ignore

        return require_pymupdf()
    except ImportError:
        pass
    try:
        import pymupdf as fitz  # type: ignore

        return fitz
    except ImportError:
        try:
            import fitz  # type: ignore

            return fitz
        except ImportError as exc:
            raise RuntimeError("Install optional PDF support with: pip install 'paperstudio[pdf]'") from exc


def audit_figure_geometry_v15(
    pdf_path: str | Path,
    *,
    min_font_pt: float = 6.0,
    edge_margin_pt: float = 1.5,
) -> FigureGeometryAuditV15:
    """Audit rendered vector PDF figure for text-text collisions, clipped edges, tiny fonts, and duplicate legend tokens."""
    path = Path(pdf_path)
    if not path.is_file():
        return FigureGeometryAuditV15(passed=False, extractor_available=False, notes=[f"Missing PDF: {path.name}"])
    try:
        fitz = _load_pymupdf()
    except RuntimeError as exc:
        return FigureGeometryAuditV15(
            passed=False,
            extractor_available=False,
            notes=[str(exc)],
        )

    overlaps: list[dict[str, Any]] = []
    clips: list[dict[str, Any]] = []
    smalls: list[dict[str, Any]] = []
    dup_legends: list[str] = []

    doc = fitz.open(str(path))
    try:
        for pno in range(len(doc)):
            page = doc[pno]
            pw, ph = float(page.rect.width), float(page.rect.height)
            spans: list[tuple[str, tuple[float, float, float, float], float]] = []
            seen_legend: dict[str, int] = {}
            data = page.get_text("dict")
            for blk in data.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        txt = str(sp.get("text") or "").strip()
                        if not txt:
                            continue
                        x0, y0, x1, y1 = [float(v) for v in sp.get("bbox", (0, 0, 0, 0))]
                        sz = float(sp.get("size") or 0.0)
                        spans.append((txt, (x0, y0, x1, y1), sz))
                        if 0 < sz < min_font_pt and len(txt) >= 2:
                            smalls.append({"page": pno + 1, "text": txt[:40], "font_pt": round(sz, 2)})
                        if x0 < -edge_margin_pt or y0 < -edge_margin_pt or x1 > pw + edge_margin_pt or y1 > ph + edge_margin_pt:
                            clips.append({"page": pno + 1, "text": txt[:40], "bbox": [round(v, 1) for v in (x0, y0, x1, y1)]})
                        if len(txt) >= 5 and re.search(r"[A-Za-z]{3,}", txt):
                            key = re.sub(r"\s+", " ", txt).strip().lower()
                            seen_legend[key] = seen_legend.get(key, 0) + 1
            for key, cnt in seen_legend.items():
                if cnt >= 3 and key not in {"time t", "position z", "iteration", "epoch", "accuracy", "loss"}:
                    dup_legends.append(f"p{pno + 1}: {key!r} x{cnt}")

            for i in range(len(spans)):
                t1, (ax0, ay0, ax1, ay1), _ = spans[i]
                area1 = max(1e-3, (ax1 - ax0) * (ay1 - ay0))
                for j in range(i + 1, len(spans)):
                    t2, (bx0, by0, bx1, by1), _ = spans[j]
                    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
                    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
                    if ix1 > ix0 + 1.5 and iy1 > iy0 + 1.5:
                        inter = (ix1 - ix0) * (iy1 - iy0)
                        area2 = max(1e-3, (bx1 - bx0) * (by1 - by0))
                        ratio = inter / min(area1, area2)
                        if ratio >= 0.22:
                            overlaps.append({
                                "page": pno + 1,
                                "text_a": t1[:30],
                                "text_b": t2[:30],
                                "overlap_ratio": round(ratio, 3),
                            })
    finally:
        doc.close()

    return FigureGeometryAuditV15(
        passed=(not overlaps and not clips and not smalls),
        text_overlap_pairs=overlaps[:20],
        edge_clip_warnings=clips[:20],
        small_text_spans=smalls[:20],
        duplicate_legend_entries=dup_legends[:15],
        extractor_available=True,
    )


def diagnose_pdf_figures(pdf_path: str | Path, *, crop_out_dir: Path | None = None) -> list[dict[str, Any]]:
    """Extract real compiled-PDF visual inventory & render deterministic PNG crops for Vision inspection."""
    path = Path(pdf_path)
    if not path.is_file():
        return []
    fitz = _load_pymupdf()

    doc = fitz.open(str(path))
    findings: list[dict[str, Any]] = []
    cap_re = re.compile(r"^\s*(?:Figure|Fig\.?|Table|TABLE)\s+([A-Z]?\d+|[IVX]{1,4})\s*[.:|—–\-]", re.I)
    try:
        if crop_out_dir is not None:
            crop_out_dir.mkdir(parents=True, exist_ok=True)
        for pno in range(len(doc)):
            page = doc[pno]
            pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
            d = page.get_text("dict")
            for idx, blk in enumerate(d.get("blocks", [])):
                if blk.get("type") != 0:
                    continue
                btxt = " ".join(
                    "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                    for ln in blk.get("lines", [])
                ).strip()
                m = cap_re.match(btxt)
                if not m:
                    continue
                bb = blk["bbox"]
                kind = "table" if btxt.lower().startswith("tab") else "figure"
                label = f"{kind}_{m.group(1)}_p{pno + 1}"
                # Capture figure+caption band crop
                clip_y0 = max(0.0, bb[1] - ph * 0.36) if kind == "figure" else max(0.0, bb[1] - 12.0)
                clip_y1 = min(ph, bb[3] + 18.0) if kind == "figure" else min(ph, bb[3] + ph * 0.30)
                clip_rect = fitz.Rect(max(0.0, bb[0] - 16.0), clip_y0, min(pw, bb[2] + 16.0), clip_y1)
                crop_path = ""
                crop_hash = ""
                if crop_out_dir is not None and clip_rect.width > 30 and clip_rect.height > 30:
                    pix = page.get_pixmap(clip=clip_rect, dpi=150)
                    png_bytes = pix.tobytes("png")
                    crop_hash = sha256(png_bytes).hexdigest()
                    out_file = crop_out_dir / f"{label}.png"
                    out_file.write_bytes(png_bytes)
                    crop_path = str(out_file)
                findings.append(
                    {
                        "visual_id": label,
                        "kind": kind,
                        "number": m.group(1),
                        "page": pno + 1,
                        "caption_words": len(btxt.split()),
                        "caption_preview": btxt[:160],
                        "width_frac": round((bb[2] - bb[0]) / pw, 3),
                        "crop_path": crop_path,
                        "crop_sha256": crop_hash,
                    }
                )
    finally:
        doc.close()
    return findings


def discover_visual_opportunities(
    tex_source: str,
    claim_graph: ClaimGraph | None = None,
) -> list[VisualOpportunity]:
    """Identify ClaimGraph & prose locations where a compact visual or table beats dense text."""
    clean = re.sub(r"(?<!\\)%[^\n]*", "", tex_source)
    # Count floats, not individual subpanels. At six figures, prefer reusing
    # existing panels over proposing another plot on keyword evidence alone.
    without_tables = re.sub(r"\\begin\s*\{(table\*?)\}.*?\\end\s*\{\1\}", "", clean, flags=re.S)
    figure_count = len(re.findall(
        r"\\(?:begin\s*\{(?:wrap|sideways)?figure\*?\}|captionof\*?\s*\{figure\})", without_tables
    ))
    caption_texts = [
        arg[0] for m in re.finditer(r"\\caption(?:of\*?\s*\{figure\}|\b\*?)", without_tables)
        if (arg := _argument(without_tables, m.end()))
    ]
    captions = "\n".join(caption_texts)
    plot_space = (figure_count or len(caption_texts)) < 6
    opps: list[VisualOpportunity] = []
    oid = 0

    # 1. Paradox/counter-intuitive claim lacking a paradox visual
    if plot_space and re.search(r"\b(?:paradox|degradation|counter-?intuitive|fails?\s+despite|revers(?:es?|al)|worse\s+than)\b", clean, re.I):
        if not re.search(r"paradox|degradation|counter-?intuitive|revers(?:es?|al)|why\s+waiting|fails?|worse\s+than", captions, re.I):
            oid += 1
            opps.append(
                VisualOpportunity(
                    opportunity_id=f"VOPP-{oid:02d}",
                    target_section="Introduction",
                    claim_ids=[c.claim_id for c in (claim_graph.claims[:2] if claim_graph else [])],
                    reader_difficulty="Prose describes a counter-intuitive reversal/paradox without a side-by-side falsification plot.",
                    recommended_archetype="paradox_dual_curve_resnet",
                    recommended_span="single_column",
                    alternatives_compared=["keep_prose", "single_column_paradox_plot", "full_width_dual_panel"],
                    estimated_page_cost=0.19,
                    funding_hint="Trim repetitive background setup (~0.10p) + tighten verbose intro transitions (~0.10p).",
                    evidence_type_required="ANALYTICAL",
                )
            )

    # 2. Multi-regime theorem/phase transition lacking a regime map
    if plot_space and re.search(r"\b(?:low-price|high-price|regime|phase\s+transition|threshold|interpolat(?:es?|ing)\s+between)\b", clean, re.I):
        if not re.search(r"regime|exponent|timeline|phase|trade-?off|threshold|(?:low|high)-price|interpolat", captions, re.I):
            oid += 1
            opps.append(
                VisualOpportunity(
                    opportunity_id=f"VOPP-{oid:02d}",
                    target_section="Main Results / Theory",
                    claim_ids=[c.claim_id for c in (claim_graph.claims if claim_graph else [])[:2]],
                    reader_difficulty="Theorem depends on multiple parameter regimes that readers struggle to track algebraically.",
                    recommended_archetype="regime_map",
                    recommended_span="full_width",
                    alternatives_compared=["keep_equations_only", "single_column_curve", "full_width_timeline_plus_exponent"],
                    estimated_page_cost=0.28,
                    funding_hint="Relocate routine algebraic derivation steps to linked Appendix section (-0.30p).",
                    evidence_type_required="ANALYTICAL",
                )
            )

    # 3. Multi-method numeric comparison wall -> compact booktabs table
    for m in re.finditer(r"(?:[^\n]+\n){3,12}", clean):
        block = m.group(0)
        if "\\begin{tabular}" in block:
            continue
        if len(re.findall(r"\b\d+(?:\.\d+)?%", block)) >= 6 and len(re.findall(r"\b(?:vs\.|versus|outperforms?|baseline|method)\b", block, re.I)) >= 3:
            oid += 1
            opps.append(
                VisualOpportunity(
                    opportunity_id=f"VOPP-{oid:02d}",
                    target_section="Experiments / Evaluation",
                    claim_ids=[],
                    reader_difficulty="Multiple numeric comparisons are buried in prose paragraphs.",
                    recommended_archetype="summary_comparison_table",
                    recommended_span="single_column",
                    alternatives_compared=["compress_prose", "single_column_booktabs_table", "main_summary_plus_appendix_full_table"],
                    estimated_page_cost=-0.06,
                    funding_hint="Net space SAVING: compact booktabs table replaces verbose prose comparison.",
                    evidence_type_required="EMPIRICAL",
                )
            )
            break

    return opps


def _audit_visual_pdf(path: Path, backend: VisualBackend, blocking: list[str], warnings: list[str]) -> bool:
    """Check the final embedded geometry and any unintended text outside a vector crop."""
    from paperstudio.layout.geometry import audit_embedded_pdf_layout

    with path.open("rb") as stream:
        if b"%PDF-" not in stream.read(1024):
            raise ValueError("Missing PDF header")
    report = audit_embedded_pdf_layout(path)
    initial_blocks = len(blocking)
    for overflow in report.legend_overflows:
        blocking.append(
            f"Legend overflow in {overflow.figure_label} on p.{overflow.page} "
            f"({overflow.overflow_side}, {overflow.overflow_pt:g} pt)."
        )
    for font in report.font_findings:
        issues = blocking if font.severity == "BLOCK" else warnings
        issues.append(
            f"Small font in {font.region_label} on p.{font.page} "
            f"(minimum {font.min_pt:g} pt, median {font.median_pt:g} pt, threshold {font.threshold_pt:g} pt)."
        )
    blocking.extend(f"Color conflict: {conflict.message}" for conflict in report.color_conflicts)
    if not report.passed and len(blocking) == initial_blocks:
        blocking.append("Embedded PDF geometry audit failed.")

    if backend == "matplotlib_pdf":
        from paperstudio.venue.anonymity import pdf_ghost_text_leaks

        for leak in pdf_ghost_text_leaks(path):
            blocking.append(
                f"M1 suspected ghost XObject on p.{leak['page']}: pypdf extracted {leak['extracted_chars']} "
                f"characters vs {leak['visible_chars']} visible in PyMuPDF. Redact the source before embedding."
            )
    return len(blocking) == initial_blocks


def verify_visual_v11(
    spec: VisualSpecV11,
    *,
    compile_tikz: bool = False,
    out_pdf_path: Path | None = None,
    rendered_crop_path: Path | None = None,
    vision_render_inspected: bool = False,
    reader_ablation_passed: bool = False,
    valid_claim_ids: set[str] | None = None,
    venue_forbids_unapproved_ai_images: bool = False,
    require_compiled_render: bool = False,
) -> VisualAuditReportV11:
    """Strict 6-axis visual verification — ZERO over-certification and ZERO fabricated data tolerance."""
    blocking: list[str] = []
    warnings: list[str] = []

    # 0. Strict 5-type evidence lineage checks (preventing curve fabrication & diffusion/AI-generated figures!)
    lin = spec.lineage
    if lin.evidence_type == "PROPOSED_NOT_MEASURED":
        blocking.append(
            "PROPOSED_NOT_MEASURED visual cannot enter a submission manuscript; keep only as an external study proposal."
        )
    if lin.ai_generated_media:
        blocking.append(
            "Paper Studio v15 (§6) prohibits diffusion or generative image models for scientific figures; render deterministically via code (PDF/SVG/TikZ/Matplotlib)."
        )
    if spec.argument_contract is not None:
        if not spec.argument_contract.before_reader_judgment.strip() or not spec.argument_contract.after_reader_judgment.strip():
            blocking.append(
                "FigureArgumentContract must explicitly state both before_reader_judgment and after_reader_judgment."
            )

    provenance_ok = False
    if lin.evidence_type in {"EMPIRICAL", "REPRODUCED"}:
        if not lin.source_file_sha256:
            blocking.append(
                f"{lin.evidence_type} chart lacks source_file_sha256 binding (blocks curve fabrication / swapped data)."
            )
        elif not lin.script_sha256 and spec.backend in {"matplotlib_pdf", "pgfplots", "tikz"}:
            warnings.append("Missing plotting script_sha256; bind deterministic plotting script for full reproducibility.")
            provenance_ok = True
        else:
            provenance_ok = True
    elif lin.evidence_type == "ANALYTICAL":
        if not lin.source_description.strip():
            blocking.append("ANALYTICAL visual must state exact mathematical formula and parameter domain.")
        else:
            provenance_ok = True
    elif lin.evidence_type == "CONCEPTUAL":
        if not lin.explicitly_marked_conceptual:
            blocking.append("CONCEPTUAL schematic must explicitly set explicitly_marked_conceptual=True so it is never mistaken for empirical data.")
        else:
            provenance_ok = True

    # 1. Syntax & scientific boundary checks
    syntax_ok = False
    scientific_ok = False
    compile_requested = compile_tikz and spec.backend in {"tikz", "pgfplots"}
    compile_failed = False

    if spec.backend == "latex_booktabs":
        syntax_ok = bool(spec.latex_table_source.strip()) and "\\begin{tabular" in spec.latex_table_source
        if not syntax_ok:
            blocking.append("Missing or malformed LaTeX tabular source for booktabs table.")
        scientific_ok = provenance_ok
    else:
        legacy_spec = MathVisualSpec(
            figure_id=spec.figure_id,
            claim_ids=spec.claim_ids or ["UNSPECIFIED"],
            question_answered=spec.question_answered,
            semantic_role="PARADOX_PROOF",
            visual_kind=spec.grammar_archetype,
            source_data_or_formula=lin.source_description,
            boundary_assertions=spec.boundary_assertions,
            tikz_source=spec.tikz_source,
            svg_source=spec.svg_source,
            caption=spec.caption,
        )
        v9_rep = verify_visual_spec(
            legacy_spec,
            compile_tikz=compile_requested,
            out_pdf_path=out_pdf_path,
            valid_claim_ids=valid_claim_ids,
            require_assertions=(lin.evidence_type == "ANALYTICAL"),
        )
        if spec.backend in {"matplotlib_pdf", "raster_original"}:
            syntax_ok = bool(lin.source_file_sha256 or lin.asset_sha256)
            if not syntax_ok:
                blocking.append(
                    f"Backend '{spec.backend}' requires source_file_sha256 or asset_sha256 binding."
                )
        else:
            syntax_ok = (v9_rep.tikz_syntax_ok and v9_rep.svg_syntax_ok) and bool(spec.tikz_source.strip() or spec.svg_source.strip())
            if not syntax_ok:
                blocking.extend(v9_rep.warnings or ["Visual source syntax check failed."])
        if v9_rep.failed_assertions:
            blocking.extend(f"Assertion {a.case_id} failed: {a.error or a.expression}" for a in v9_rep.failed_assertions)
        scientific_ok = (
            not v9_rep.failed_assertions
            and (bool(v9_rep.passed_assertions) if lin.evidence_type == "ANALYTICAL" else provenance_ok)
        )
        if lin.evidence_type == "ANALYTICAL" and not v9_rep.passed_assertions:
            blocking.append("ANALYTICAL visual requires at least one verified non-tautological boundary assertion.")
        compile_failed = compile_requested and v9_rep.compile_status != "compiled"
        if compile_failed:
            blocking.append(f"TikZ compilation did not succeed ({v9_rep.compile_status}).")

    # 2. Palette accessibility check
    cb_ratio, cb_warns = check_palette_accessibility(spec.palette_hex)
    warnings.extend(cb_warns)

    # 3. Real compiled-render crop hash check (prevents reviewing original figure while delivering revised!)
    crop_hash = ""
    crop_str = ""
    if rendered_crop_path is not None and rendered_crop_path.is_file():
        crop_str = str(rendered_crop_path)
        crop_hash = sha256(rendered_crop_path.read_bytes()).hexdigest()
        if lin.rendered_crop_sha256 and lin.rendered_crop_sha256 != crop_hash:
            blocking.append(
                f"Stale visual asset review: rendered crop hash {crop_hash[:12]} != lineage hash {lin.rendered_crop_sha256[:12]}."
            )

    geometry_ok = False
    compiled_ok = False
    if not compile_failed and out_pdf_path is not None and out_pdf_path.is_file():
        try:
            geometry_ok = _audit_visual_pdf(out_pdf_path, spec.backend, blocking, warnings)
            compiled_ok = True
        except Exception as exc:
            # An unavailable extractor or unreadable PDF cannot certify a visual.
            blocking.append(f"Embedded PDF verification failed ({type(exc).__name__}): {exc}")

    crop_current = bool(crop_hash) and (not lin.rendered_crop_sha256 or crop_hash == lin.rendered_crop_sha256)
    compiled_render_ok = compiled_ok and crop_current and vision_render_inspected

    if require_compiled_render and not compiled_render_ok:
        blocking.append(
            "Final submission requires compiled_render_verified=True (compiled PDF + rendered crop + visual inspection)."
        )

    axes = SixAxisVerification(
        syntax_verified=syntax_ok,
        provenance_verified=provenance_ok,
        scientific_verified=scientific_ok,
        geometry_verified=geometry_ok,
        compiled_render_verified=compiled_render_ok,
        reader_ablation_verified=reader_ablation_passed,
    )
    if not require_compiled_render and not compiled_render_ok:
        unverified = [name for name, verified in axes.model_dump().items() if not verified]
        warnings.append("Partial visual verification. Unverified axes: " + ", ".join(unverified) + ".")

    status: Literal["PASS", "FAIL", "UNKNOWN"] = "FAIL" if blocking else "PASS"
    return VisualAuditReportV11(
        figure_id=spec.figure_id,
        status=status,
        evidence_type=lin.evidence_type,
        axes=axes,
        blocking_reasons=blocking,
        warnings=warnings,
        colorblind_distinct_pairs_ratio=cb_ratio,
        rendered_crop_path=crop_str,
        rendered_crop_sha256=crop_hash,
    )


def build_visual_ablation_stimulus(
    figure_id: str,
    *,
    original_crop_path: Path | None,
    revised_crop_path: Path | None,
    text_only_excerpt: str,
    figure_plus_text_excerpt: str,
    frozen_reader_tasks: list[str],
) -> VisualAblationStimulus:
    """Build real isolated visual-ablation packets (Original vs Revised vs Text-Only vs Figure+Text)."""
    has_rev = revised_crop_path is not None and revised_crop_path.is_file()
    return VisualAblationStimulus(
        figure_id=figure_id,
        arm_original_figure_path=str(original_crop_path) if (original_crop_path and original_crop_path.is_file()) else "",
        arm_revised_figure_path=str(revised_crop_path) if has_rev else "",
        arm_text_only_excerpt=text_only_excerpt.strip(),
        arm_figure_plus_text_excerpt=figure_plus_text_excerpt.strip(),
        frozen_reader_tasks=list(frozen_reader_tasks),
        blind_ready=has_rev and bool(text_only_excerpt.strip()) and bool(frozen_reader_tasks),
    )
