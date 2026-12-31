"""Final-embedded-size figure legend overflow, table/figure font-size drop, and cross-figure color semantics audit (v12.0 §2.1, §5.4)."""

from __future__ import annotations

import math
import re
import statistics
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.models import Schema

_FIG_CAP_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s+([A-Z]?\d+)\s*[.:—–\-]", re.I)
_TAB_CAP_RE = re.compile(r"^\s*(?:Table|TABLE)\s+([A-Z]?\d+)\s*[.:—–\-]", re.I)

# Semantic binary-label patterns for cross-figure color consistency checks (e.g. Fig 1 vs Fig 6)
_SEMANTIC_ZERO_RE = re.compile(r"\b(?:match\s+to\s+0|Y\s*=\s*0|label\s*0|class\s*0)\b", re.I)
_SEMANTIC_ONE_RE = re.compile(r"\b(?:match\s+to\s+1|Y\s*=\s*1|label\s*1|class\s*1)\b", re.I)


class LegendOverflowFinding(Schema):
    page: int
    figure_label: str = ""
    text: str
    box_bbox: tuple[float, float, float, float]
    span_bbox: tuple[float, float, float, float]
    overflow_side: Literal["right", "left", "top", "bottom"]
    overflow_pt: float
    crop_path: str = ""
    crop_sha256: str = ""


class RenderedFontFinding(Schema):
    page: int
    region_kind: Literal["table", "figure_legend"]
    region_label: str
    median_pt: float
    min_pt: float
    threshold_pt: float
    severity: Literal["BLOCK", "WARN"]
    sample_text: str = ""


class ColorPolarityConflict(Schema):
    semantic_group: str
    figure_a: str
    page_a: int
    label_a: str
    rgb_a: tuple[float, float, float]
    hue_a: str
    figure_b: str
    page_b: int
    label_b: str
    rgb_b: tuple[float, float, float]
    hue_b: str
    message: str


class EmbeddedLayoutAuditReport(Schema):
    schema_version: str = "12.0"
    file_path: str
    pdf_sha256: str
    body_median_pt: float | None = None
    legend_overflows: list[LegendOverflowFinding] = Field(default_factory=list)
    font_findings: list[RenderedFontFinding] = Field(default_factory=list)
    color_conflicts: list[ColorPolarityConflict] = Field(default_factory=list)
    passed: bool = True


def _hue_bucket(rgb: tuple[float, float, float]) -> str:
    r, g, b = rgb
    mx, mn = max(r, g, b), min(r, g, b)
    # Require real color saturation (ignores dark slate/gray body text like (0.27, 0.35, 0.39)!)
    if mx - mn < 0.18:
        return "neutral"
    if r > b + 0.15 and r >= g:
        return "warm_rust_orange"
    if b >= r + 0.08 or (g > r + 0.08 and b >= 0.35):
        return "cool_teal_blue"
    if g > r + 0.12 and g > b + 0.12:
        return "green"
    if r > g + 0.12 and b > g + 0.12:
        return "purple"
    return "other"


def _rgb_dist(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def _is_closed_frame_drawing(dr: dict, pw: float, ph: float) -> tuple[float, float, float, float] | None:
    """Identify closed rectangular borders (stroked OR opaque filled legend boxes) while ignoring page borders & tiny glyphs."""
    rect = dr.get("rect")
    if rect is None:
        return None
    w, h = float(rect.width), float(rect.height)
    if w < 24.0 or h < 12.0 or w > pw * 0.72 or h > ph * 0.45:
        return None
    has_stroke = dr.get("color") is not None and float(dr.get("width") or 0.0) > 0.05
    # Also recognize opaque white/tinted legend background boxes (e.g. Matplotlib/TikZ legend boxes without stroke!)
    fill = dr.get("fill")
    has_legend_fill = (
        isinstance(fill, (tuple, list))
        and len(fill) == 3
        and w <= 190.0
        and h <= 95.0
        and min(float(c) for c in fill) >= 0.88
    )
    if not (has_stroke or has_legend_fill):
        return None
    items = dr.get("items") or []
    is_rect_like = any(it[0] == "re" for it in items) or (len(items) >= 4 and bool(dr.get("closePath")))
    if not is_rect_like:
        return None
    return (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))


def _locate_caption_bands(page) -> tuple[list[tuple[str, tuple[float, float, float, float]]], list[tuple[str, tuple[float, float, float, float]]]]:
    """Locate Figure and Table caption blocks and infer their column-bounded graphic/table regions."""
    pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
    figs: list[tuple[str, tuple[float, float, float, float]]] = []
    tabs: list[tuple[str, tuple[float, float, float, float]]] = []
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        txt = " ".join(
            "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
            for ln in blk.get("lines", [])
        ).strip()
        bx0, by0, bx1, by1 = [float(v) for v in blk.get("bbox", [0, 0, 0, 0])]
        # Column bounds (preserve full-width vs left/right column)
        if (bx1 - bx0) > pw * 0.55:
            cx0, cx1 = 36.0, pw - 36.0
        elif bx0 < pw * 0.48:
            cx0, cx1 = 36.0, pw * 0.51
        else:
            cx0, cx1 = pw * 0.49, pw - 36.0
        if m := _FIG_CAP_RE.match(txt):
            # Figure graphic lies immediately ABOVE its caption
            figs.append((f"Figure {m.group(1)}", (cx0, max(36.0, by0 - ph * 0.34), cx1, by0)))
        elif m := _TAB_CAP_RE.match(txt):
            # Table body lies immediately BELOW its caption (ICML/NeurIPS/ICLR standard)
            tabs.append((f"Table {m.group(1)}", (cx0, by1, cx1, min(ph - 40.0, by1 + ph * 0.26))))
    return figs, tabs


def _in_region(bbox: tuple[float, float, float, float], reg: tuple[float, float, float, float]) -> bool:
    cx = 0.5 * (bbox[0] + bbox[2])
    cy = 0.5 * (bbox[1] + bbox[3])
    return reg[0] <= cx <= reg[2] and reg[1] <= cy <= reg[3]


def audit_embedded_pdf_layout(
    pdf_path: str | Path,
    *,
    pages: list[int] | None = None,
    min_table_font_pt: float = 8.4,
    min_figure_legend_pt: float = 6.75,
    legend_overflow_tolerance_pt: float = 0.4,
    crop_out_dir: str | Path | None = None,
) -> EmbeddedLayoutAuditReport:
    """Audit real compiled PDF embedded-size legend overflows, table/legend font drops, and cross-figure color semantics."""
    path = Path(pdf_path)
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    crop_dir = Path(crop_out_dir) if crop_out_dir is not None else None
    if crop_dir is not None:
        crop_dir.mkdir(parents=True, exist_ok=True)

    fitz = require_pymupdf()

    overflows: list[LegendOverflowFinding] = []
    font_findings: list[RenderedFontFinding] = []
    color_records: list[tuple[str, str, int, str, tuple[float, float, float], str]] = []
    body_sizes: list[float] = []

    with fitz.open(str(path)) as doc:
        target_pages = pages if pages is not None else list(range(1, len(doc) + 1))
        for pno in target_pages:
            if pno < 1 or pno > len(doc):
                continue
            page = doc[pno - 1]
            pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
            figs, tabs = _locate_caption_bands(page)
            drawings = page.get_drawings()

            # 1. Collect closed rectangular frames (legend boxes, inner panels) inside figure regions
            # Clip-aware: ignore drawings outside their active scissor clip (prevents ghost XObject false hits!)
            closed_boxes: list[tuple[str, tuple[float, float, float, float]]] = []
            colored_markers: list[tuple[tuple[float, float, float, float], tuple[float, float, float]]] = []
            for dr in drawings:
                rect = dr.get("rect")
                if rect is None:
                    continue
                scissor = dr.get("scissor")
                if scissor is not None:
                    try:
                        if rect.is_empty or (rect & scissor).is_empty:
                            continue
                    except Exception:
                        pass
                rbox = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
                for col_key in ("color", "fill"):
                    col = dr.get(col_key)
                    if isinstance(col, (tuple, list)) and len(col) == 3:
                        rgb = (float(col[0]), float(col[1]), float(col[2]))
                        if _hue_bucket(rgb) in {"warm_rust_orange", "cool_teal_blue", "green", "purple"}:
                            colored_markers.append((rbox, rgb))
                            break
                fbox = _is_closed_frame_drawing(dr, pw, ph)
                if fbox is not None:
                    # Only keep boxes that sit inside a figure region (or small legend-like boxes anywhere)
                    fig_owner = next((lbl for lbl, reg in figs if _in_region(fbox, reg)), "")
                    if fig_owner or (fbox[2] - fbox[0] <= 190.0 and fbox[3] - fbox[1] <= 95.0):
                        closed_boxes.append((fig_owner, fbox))

            # 2. Scan rendered text lines and spans
            d = page.get_text("dict")
            fig_spans: dict[str, list[tuple[float, str, tuple[float, float, float, float]]]] = {lbl: [] for lbl, _ in figs}
            tab_spans: dict[str, list[tuple[float, str]]] = {lbl: [] for lbl, _ in tabs}

            for blk in d.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    lbox = tuple(float(v) for v in ln.get("bbox", [0, 0, 0, 0]))
                    ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                    if not ltxt:
                        continue
                    sp_sizes = [float(sp.get("size", 0.0)) for sp in ln.get("spans", []) if sp.get("text", "").strip()]
                    if not sp_sizes:
                        continue
                    ln_pt = statistics.median(sp_sizes)

                    # Track body prose font baseline (excluding figure/table bands and margins)
                    in_any_fig = any(_in_region(lbox, reg) for _, reg in figs)
                    in_any_tab = any(_in_region(lbox, reg) for _, reg in tabs)
                    if not in_any_fig and not in_any_tab and len(ltxt) >= 24 and ph * 0.10 <= lbox[1] <= ph * 0.88:
                        body_sizes.append(round(ln_pt, 2))

                    for lbl, reg in figs:
                        if _in_region(lbox, reg):
                            fig_spans[lbl].append((ln_pt, ltxt, lbox))
                    for lbl, reg in tabs:
                        if _in_region(lbox, reg):
                            tab_spans[lbl].append((ln_pt, ltxt))

                    # 3. Check legend/box border overflow AT FINAL EMBEDDED SIZE!
                    # Positive control: ignore legitimate exterior labels whose entire span starts outside the box!
                    for fig_lbl, box in closed_boxes:
                        bx0, by0, bx1, by1 = box
                        bw, bh = bx1 - bx0, by1 - by0
                        # Skip large outer plot frames unless checking interior legend boxes (width <= 185, height <= 90)
                        if bw > 185.0 or bh > 95.0:
                            continue
                        sx0, sy0, sx1, sy1 = lbox
                        # Vertical center of text must lie strictly inside box's vertical interior
                        sy_mid = 0.5 * (sy0 + sy1)
                        if not (by0 + 1.0 <= sy_mid <= by1 - 1.0):
                            continue
                        # Span MUST start meaningfully INSIDE the box (prevents false positives on exterior labels!)
                        starts_inside = (sx0 >= bx0 - 1.5) and (sx0 <= bx1 - 6.0)
                        ends_inside = (sx1 <= bx1 + 1.5) and (sx1 >= bx0 + 6.0)
                        if starts_inside and sx1 > bx1 + legend_overflow_tolerance_pt:
                            over = round(sx1 - bx1, 2)
                            cpath, chash = "", ""
                            if crop_dir is not None:
                                clip = fitz.Rect(
                                    max(0.0, min(bx0, sx0) - 10),
                                    max(0.0, min(by0, sy0) - 10),
                                    min(pw, max(bx1, sx1) + 14),
                                    min(ph, max(by1, sy1) + 10),
                                )
                                png = page.get_pixmap(clip=clip, dpi=220).tobytes("png")
                                chash = sha256(png).hexdigest()
                                cf = crop_dir / f"overflow_p{pno}_{len(overflows) + 1}.png"
                                cf.write_bytes(png)
                                cpath = str(cf)
                            overflows.append(
                                LegendOverflowFinding(
                                    page=pno,
                                    figure_label=fig_lbl or f"p{pno}_box",
                                    text=ltxt,
                                    box_bbox=(round(bx0, 2), round(by0, 2), round(bx1, 2), round(by1, 2)),
                                    span_bbox=(round(sx0, 2), round(sy0, 2), round(sx1, 2), round(sy1, 2)),
                                    overflow_side="right",
                                    overflow_pt=over,
                                    crop_path=cpath,
                                    crop_sha256=chash,
                                )
                            )
                        elif ends_inside and sx0 < bx0 - legend_overflow_tolerance_pt:
                            over = round(bx0 - sx0, 2)
                            overflows.append(
                                LegendOverflowFinding(
                                    page=pno,
                                    figure_label=fig_lbl or f"p{pno}_box",
                                    text=ltxt,
                                    box_bbox=(round(bx0, 2), round(by0, 2), round(bx1, 2), round(by1, 2)),
                                    span_bbox=(round(sx0, 2), round(sy0, 2), round(sx1, 2), round(sy1, 2)),
                                    overflow_side="left",
                                    overflow_pt=over,
                                )
                            )

                    # 4. Extract semantic binary label -> nearest color stroke/marker inside figures
                    for fig_lbl, reg in figs:
                        if not _in_region(lbox, reg):
                            continue
                        sem_grp = ""
                        if _SEMANTIC_ZERO_RE.search(ltxt):
                            sem_grp = "binary_label_0"
                        elif _SEMANTIC_ONE_RE.search(ltxt):
                            sem_grp = "binary_label_1"
                        if not sem_grp:
                            continue
                        # First check text fill color itself (e.g. Fig 6 colored "Y = 1" / "Y = 0" text!)
                        span_rgb: tuple[float, float, float] | None = None
                        for sp in ln.get("spans", []):
                            c_int = sp.get("color")
                            if isinstance(c_int, int):
                                rgb = (((c_int >> 16) & 255) / 255.0, ((c_int >> 8) & 255) / 255.0, (c_int & 255) / 255.0)
                                if _hue_bucket(rgb) in {"warm_rust_orange", "cool_teal_blue", "green", "purple"}:
                                    span_rgb = rgb
                                    break
                        # Otherwise match nearest colored marker/line to the left or right on the same horizontal band
                        if span_rgb is None:
                            best_d = 45.0
                            sy_mid = 0.5 * (lbox[1] + lbox[3])
                            for mbox, rgb in colored_markers:
                                if not _in_region(mbox, reg):
                                    continue
                                my_mid = 0.5 * (mbox[1] + mbox[3])
                                if abs(my_mid - sy_mid) > 12.0:
                                    continue
                                # Horizontal gap between marker and text
                                hgap = max(0.0, lbox[0] - mbox[2], mbox[0] - lbox[2])
                                if hgap < best_d:
                                    best_d = hgap
                                    span_rgb = rgb
                        if span_rgb is not None:
                            hue = _hue_bucket(span_rgb)
                            color_records.append(
                                (
                                    sem_grp,
                                    fig_lbl,
                                    pno,
                                    ltxt,
                                    (round(span_rgb[0], 3), round(span_rgb[1], 3), round(span_rgb[2], 3)),
                                    hue,
                                )
                            )

            # 5. Audit Table & Figure embedded rendered font sizes (E15: check BOTH median AND severely tiny min spans!)
            for tab_lbl, entries in tab_spans.items():
                pts = [pt for pt, txt in entries if len(txt) >= 3 and not re.fullmatch(r"\d{1,4}", txt)]
                if len(pts) >= 3:
                    med = round(statistics.median(pts), 2)
                    mn = round(min(pts), 2)
                    severe_min_drop = mn < max(6.0, min_table_font_pt - 2.5)
                    if med < min_table_font_pt or severe_min_drop:
                        worst_txt = min(entries, key=lambda e: e[0])[1][:80] if severe_min_drop else entries[0][1][:80]
                        font_findings.append(
                            RenderedFontFinding(
                                page=pno,
                                region_kind="table",
                                region_label=tab_lbl,
                                median_pt=med,
                                min_pt=mn,
                                threshold_pt=min_table_font_pt,
                                severity="BLOCK" if (med < min_table_font_pt - 0.4 or severe_min_drop) else "WARN",
                                sample_text=worst_txt,
                            )
                        )
            for fig_lbl, entries in fig_spans.items():
                # Filter out tiny axis sub/superscripts & short math exponents (e.g. 'N (a-1)'); check substantive legend labels
                substantive = [
                    (pt, txt)
                    for pt, txt, _ in entries
                    if len(txt) >= 5
                    and not re.fullmatch(r"[A-Za-z]\s*\([a-z0-9+\-−]+\)", txt)
                    and "mu_m(0)" not in txt
                ]
                if len(substantive) >= 2:
                    pts = [pt for pt, _ in substantive]
                    med = round(statistics.median(pts), 2)
                    mn = round(min(pts), 2)
                    if mn < min_figure_legend_pt:
                        smallest_txt = min(substantive, key=lambda x: x[0])[1]
                        font_findings.append(
                            RenderedFontFinding(
                                page=pno,
                                region_kind="figure_legend",
                                region_label=fig_lbl,
                                median_pt=med,
                                min_pt=mn,
                                threshold_pt=min_figure_legend_pt,
                                severity="BLOCK" if mn < 6.45 else "WARN",
                                sample_text=smallest_txt[:80],
                            )
                        )

    # 6. Cross-figure color semantics consistency check (catches Fig. 1 vs Fig. 6 0/1 swap!)
    conflicts: list[ColorPolarityConflict] = []
    by_sem: dict[str, list[tuple[str, int, str, tuple[float, float, float], str]]] = {}
    for sem_grp, fig_lbl, pno, ltxt, rgb, hue in color_records:
        by_sem.setdefault(sem_grp, []).append((fig_lbl, pno, ltxt, rgb, hue))
    for sem_grp, items in by_sem.items():
        # Deduplicate by figure label
        seen_figs: dict[str, tuple[str, int, str, tuple[float, float, float], str]] = {}
        for it in items:
            seen_figs.setdefault(it[0], it)
        uniq = list(seen_figs.values())
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                fa, pa, la, rgba, ha = uniq[i]
                fb, pb, lb, rgbb, hb = uniq[j]
                if ha != hb and _rgb_dist(rgba, rgbb) >= 0.45:
                    conflicts.append(
                        ColorPolarityConflict(
                            semantic_group=sem_grp,
                            figure_a=fa,
                            page_a=pa,
                            label_a=la,
                            rgb_a=rgba,
                            hue_a=ha,
                            figure_b=fb,
                            page_b=pb,
                            label_b=lb,
                            rgb_b=rgbb,
                            hue_b=hb,
                            message=(
                                f"Color semantics inversion for {sem_grp}: {fa} (p.{pa}, '{la}') uses {ha} {rgba}, "
                                f"whereas {fb} (p.{pb}, '{lb}') uses {hb} {rgbb}."
                            ),
                        )
                    )

    body_med = round(statistics.median(body_sizes), 2) if body_sizes else None
    has_block = bool(overflows) or any(f.severity == "BLOCK" for f in font_findings) or bool(conflicts)
    return EmbeddedLayoutAuditReport(
        file_path=str(path.resolve()),
        pdf_sha256=digest,
        body_median_pt=body_med,
        legend_overflows=overflows,
        font_findings=font_findings,
        color_conflicts=conflicts,
        passed=not has_block,
    )
