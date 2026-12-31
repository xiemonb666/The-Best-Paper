"""Six-stage graded equation discovery & structural reliability separation (v12.0 §3.4)."""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.models import Schema

from .coverage import _font_has_valid_tounicode, _is_math_font

EquationKind = Literal[
    "inline",
    "display",
    "multiline_aligned",
    "piecewise",
    "matrix",
    "in_figure_or_table",
]
SymbolStructureStatus = Literal[
    "VERIFIED_TEX",
    "VERIFIED_UNICODE",
    "FONT_CMAP_UNTRUSTED",
    "PARSE_FAILED",
]
MathSemanticsStatus = Literal["VERIFIED", "CROP_ONLY_UNVERIFIED", "INDETERMINATE"]

_EQ_NUM_RE = re.compile(r"\(([A-Z]?\d+(?:\.\d+)*)\)\s*$")
_MATH_OP_RE = re.compile(r"[=≈≠≤≥∑∫∏√∝⇒⇔∈∉⊂⊆∪∩∀∃∂∇∞±×·]")
_CAPTION_NEAR_RE = re.compile(r"^(?:Figure|Fig\.|Table)\s+[A-Z]?\d+", re.I)


class EquationGradeRecord(Schema):
    equation_id: str
    page: int
    bbox: tuple[float, float, float, float]
    region_detected: bool = True
    kind: EquationKind = "display"
    multiline_group_id: str | None = None
    equation_number: str | None = None
    symbol_structure_status: SymbolStructureStatus = "VERIFIED_UNICODE"
    math_semantics_status: MathSemanticsStatus = "CROP_ONLY_UNVERIFIED"
    eligible_for_exact_equation_stats: bool = True
    detection_signals: list[str] = Field(default_factory=list)
    math_font_ratio: float = 0.0
    missing_tounicode_fonts: list[str] = Field(default_factory=list)
    extracted_preview: str = ""
    crop_path: str = ""
    crop_sha256: str = ""


class EquationGradingReport(Schema):
    schema_version: str = "12.0"
    file_path: str
    pdf_sha256: str
    total_detected_regions: int = 0
    numbered_display_count: int = 0
    unnumbered_display_count: int = 0
    multiline_groups_count: int = 0
    eligible_for_exact_stats_count: int = 0
    excluded_untrusted_count: int = 0
    records: list[EquationGradeRecord] = Field(default_factory=list)


def _horizontal_fraction_bars(page) -> list[tuple[float, float, float, float]]:
    bars: list[tuple[float, float, float, float]] = []
    for dr in page.get_drawings():
        r = dr.get("rect")
        if r is None:
            continue
        w, h = float(r.width), float(r.height)
        # Thin short horizontal line typical of fraction bars or sqrt overbars
        if 8.0 <= w <= 220.0 and h <= 2.2:
            bars.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    return bars


def _has_overlapping_bar(bbox: tuple[float, float, float, float], bars: list[tuple[float, float, float, float]]) -> bool:
    x0, y0, x1, y1 = bbox
    for bx0, by0, bx1, by1 in bars:
        if bx0 >= x0 - 6 and bx1 <= x1 + 6 and by0 >= y0 - 4 and by1 <= y1 + 4:
            return True
    return False


def grade_pdf_equations(
    pdf_path: str | Path,
    *,
    pages: list[int] | None = None,
    crop_out_dir: str | Path | None = None,
) -> EquationGradingReport:
    """Detect and 6-stage grade equations independent of Unicode text-layer perfection.

    Key v12.0 rule (§3.4):
    - Presence of a math font span, fraction bar, or equation tag detects the region even if
      /ToUnicode CMap is missing (and never confuses a lone integral sign with an equation).
    - Failed / CMap-corrupted transcriptions keep their verified bbox + rendered crop while
      setting `eligible_for_exact_equation_stats = False` so they NEVER pollute structural stats.
    """
    path = Path(pdf_path)
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    crop_dir = Path(crop_out_dir) if crop_out_dir is not None else None
    if crop_dir is not None:
        crop_dir.mkdir(parents=True, exist_ok=True)

    fitz = require_pymupdf()

    records: list[EquationGradeRecord] = []
    eq_counter = 0
    group_counter = 0

    with fitz.open(str(path)) as doc:
        # Precompute font -> has_tounicode map per page via font name
        target_pages = pages if pages is not None else list(range(1, len(doc) + 1))
        for pno in target_pages:
            if pno < 1 or pno > len(doc):
                continue
            page = doc[pno - 1]
            pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
            font_tu: dict[str, bool] = {}
            for f in page.get_fonts(full=True):
                xref, basefont = int(f[0]), str(f[3])
                font_tu[basefont] = _font_has_valid_tounicode(doc, xref)

            bars = _horizontal_fraction_bars(page)
            d = page.get_text("dict")
            page_candidates: list[dict] = []

            for blk in d.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                bx0, by0, bx1, by1 = [float(v) for v in blk.get("bbox", [0, 0, 0, 0])]
                if by0 < ph * 0.05 or by1 > ph * 0.94:
                    continue
                lines = blk.get("lines", [])
                blk_text = " ".join(
                    "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                    for ln in lines
                ).strip()
                if not blk_text or _CAPTION_NEAR_RE.match(blk_text):
                    continue

                total_chars = 0
                math_font_chars = 0
                missing_tu_fonts: set[str] = set()
                has_superscript_or_sub = False
                base_sizes: list[float] = []
                for ln in lines:
                    for sp in ln.get("spans", []):
                        stxt = sp.get("text", "").strip()
                        if not stxt:
                            continue
                        fname = str(sp.get("font", ""))
                        sz = float(sp.get("size", 0.0))
                        if sz > 0:
                            base_sizes.append(sz)
                        total_chars += len(stxt)
                        is_math, _is_op = _is_math_font(fname)
                        if is_math:
                            math_font_chars += len(stxt)
                            # Check font ToUnicode status by suffix/exact match
                            for bf, has_tu in font_tu.items():
                                if (fname == bf or bf.endswith("+" + fname) or fname in bf) and not has_tu:
                                    missing_tu_fonts.add(bf)
                if len(base_sizes) >= 2 and min(base_sizes) <= 0.78 * max(base_sizes):
                    has_superscript_or_sub = True

                math_ratio = math_font_chars / max(1, total_chars)
                eq_match = _EQ_NUM_RE.search(blk_text)
                eq_num = eq_match.group(1) if eq_match else None
                has_bar = _has_overlapping_bar((bx0, by0, bx1, by1), bars)
                has_ops = bool(_MATH_OP_RE.search(blk_text))
                prose_words = len(re.findall(r"\b[A-Za-z]{4,}\b", blk_text))

                # Determine whether this block is a real equation region (not a lone symbol or ordinary prose)
                signals: list[str] = []
                if eq_num:
                    signals.append("equation_number_tag")
                if math_ratio >= 0.30 and total_chars >= 4:
                    signals.append("math_font_span_cluster")
                if has_bar and (math_ratio >= 0.15 or has_ops):
                    signals.append("fraction_or_radical_bar")
                if has_ops and prose_words <= 4 and total_chars >= 5:
                    signals.append("unicode_math_operators")
                if has_superscript_or_sub and math_ratio >= 0.25:
                    signals.append("script_size_hierarchy")

                # Must have structural equation evidence (a lone integral sign with <4 chars is NOT an equation)
                if not signals or total_chars < 3:
                    continue
                if prose_words > 12 and not eq_num and math_ratio < 0.45:
                    continue

                # Classify kind
                kind: EquationKind = "display"
                if "{" in blk_text and len(lines) >= 2 and re.search(r"\b(?:if|otherwise|for)\b", blk_text, re.I):
                    kind = "piecewise"
                elif len(lines) >= 3 and prose_words <= 2 and re.search(r"[\[\(\|]", blk_text):
                    kind = "matrix"
                elif len(lines) >= 2 and blk_text.count("=") >= 2:
                    kind = "multiline_aligned"

                page_candidates.append(
                    {
                        "bbox": (round(bx0, 2), round(by0, 2), round(bx1, 2), round(by1, 2)),
                        "kind": kind,
                        "eq_num": eq_num,
                        "signals": signals,
                        "math_ratio": round(math_ratio, 3),
                        "missing_tu": sorted(missing_tu_fonts),
                        "preview": blk_text[:180],
                    }
                )

            # Group vertically adjacent display fragments into multiline groups
            page_candidates.sort(key=lambda c: (c["bbox"][1], c["bbox"][0]))
            prev_cand: dict | None = None
            prev_group: str | None = None
            for cand in page_candidates:
                eq_counter += 1
                eq_id = f"eq-{pno:03d}-{eq_counter:04d}"
                group_id: str | None = None
                if prev_cand is not None:
                    same_col = abs(cand["bbox"][0] - prev_cand["bbox"][0]) < pw * 0.28
                    vgap = cand["bbox"][1] - prev_cand["bbox"][3]
                    if same_col and -4.0 <= vgap <= 14.0 and (cand["eq_num"] is None or prev_cand["eq_num"] is None):
                        if prev_group is None:
                            group_counter += 1
                            prev_group = f"eqgrp-{pno:03d}-{group_counter:03d}"
                            if records:
                                records[-1].multiline_group_id = prev_group
                                if records[-1].kind == "display":
                                    records[-1].kind = "multiline_aligned"
                        group_id = prev_group
                        if cand["kind"] == "display":
                            cand["kind"] = "multiline_aligned"
                    else:
                        prev_group = None

                if cand["missing_tu"]:
                    sym_status: SymbolStructureStatus = "FONT_CMAP_UNTRUSTED"
                    sem_status: MathSemanticsStatus = "CROP_ONLY_UNVERIFIED"
                    eligible = False
                else:
                    sym_status = "VERIFIED_UNICODE"
                    sem_status = "CROP_ONLY_UNVERIFIED"
                    eligible = True

                crop_path_str = ""
                crop_hash = ""
                if crop_dir is not None:
                    x0, y0, x1, y1 = cand["bbox"]
                    clip = fitz.Rect(max(0.0, x0 - 6), max(0.0, y0 - 4), min(pw, x1 + 6), min(ph, y1 + 4))
                    if clip.width > 10 and clip.height > 6:
                        png = page.get_pixmap(clip=clip, dpi=150).tobytes("png")
                        crop_hash = sha256(png).hexdigest()
                        cfile = crop_dir / f"{eq_id}.png"
                        cfile.write_bytes(png)
                        crop_path_str = str(cfile)

                records.append(
                    EquationGradeRecord(
                        equation_id=eq_id,
                        page=pno,
                        bbox=cand["bbox"],
                        region_detected=True,
                        kind=cand["kind"],
                        multiline_group_id=group_id,
                        equation_number=cand["eq_num"],
                        symbol_structure_status=sym_status,
                        math_semantics_status=sem_status,
                        eligible_for_exact_equation_stats=eligible,
                        detection_signals=cand["signals"],
                        math_font_ratio=cand["math_ratio"],
                        missing_tounicode_fonts=cand["missing_tu"],
                        extracted_preview=cand["preview"],
                        crop_path=crop_path_str,
                        crop_sha256=crop_hash,
                    )
                )
                prev_cand = cand

    numbered = sum(1 for r in records if r.equation_number is not None)
    unnumbered = len(records) - numbered
    groups = len({r.multiline_group_id for r in records if r.multiline_group_id})
    eligible_n = sum(1 for r in records if r.eligible_for_exact_equation_stats)
    excluded_n = len(records) - eligible_n

    return EquationGradingReport(
        file_path=str(path.resolve()),
        pdf_sha256=digest,
        total_detected_regions=len(records),
        numbered_display_count=numbered,
        unnumbered_display_count=unnumbered,
        multiline_groups_count=groups,
        eligible_for_exact_stats_count=eligible_n,
        excluded_untrusted_count=excluded_n,
        records=records,
    )
