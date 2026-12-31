"""Frozen v7.1 layout replay from 529011b, for the v7/v8 snapshot builders only.

This intentionally includes original stream order and margin text in archived
denominators. Production measurements use the document graph. Do not import
this module from the application or use it for new editorial recommendations.
"""

from __future__ import annotations

import re
import statistics
from pathlib import Path
from typing import Any, NamedTuple

from paperstudio.editorial.pdf_metrics import (
    EXTENDED_FIG_RE, FIG_CAPTION_RE, NATURE_METHODS_RE, PDF_APPENDIX_HEAD_RE,
    PDF_REF_HEAD_RE, TAB_CAPTION_RE, _PDF_BIB_LINE_RE, _PDF_LETTER_APP_RE,
    _PDF_MARGIN_NUMBER_RE, _PDF_STATEMENT_HEAD_RE, _is_toc_page,
    _parse_fig_or_tab_num, count_natural_words, detect_pdf_column_layout,
)

_BODY_MENTION_RE = re.compile(
    r"^(?:shows?|illustrates?|demonstrates?|compares?|presents?|depicts?|plots?|summarizes?|"
    r"reports?|lists?|gives?|contains?|provides?|displays?|indicates?|reveals?|highlights?|"
    r"confirms?|and\s+(?:Fig|Tab))\b",
    re.I,
)
_CAPTION_DELIM_RE = re.compile(r"^\s*(?:Figure|Fig\.?|Table|TABLE)\s+(?:\d+|[IVX]{1,4})\s*[.:|—–\-]", re.I)

PDF_EQ_NUM_LINE_RE = re.compile(r"^\s*\((\d{1,3}(?:\.\d+)?[a-z]?)\)\.?\s*$")
PDF_EQ_NUM_TAIL_RE = re.compile(r"\s+\((\d{1,3}(?:\.\d+)?[a-z]?)\)\.?\s*$")
_EQ_MATH_TOKEN_RE = re.compile(r"[=<>≤≥∑∫∈∀∃+*/^_]|\\|\b(?:min|max|arg|log|exp|lim)\b")
def _is_body_mention_caption(btxt: str, m: re.Match[str]) -> bool:
    after_num = btxt[m.end() - 1 :].lstrip()
    return bool(
        _BODY_MENTION_RE.match(after_num)
        and ":" not in btxt[:28]
        and "|" not in btxt[:28]
        and not _CAPTION_DELIM_RE.match(btxt)
    )


class _TextBlock(NamedTuple):
    bbox: tuple[float, float, float, float]
    text: str
    lines: list[dict[str, Any]]


def _text_from_page_dict(pdict: dict[str, Any]) -> tuple[str, list[_TextBlock]]:
    """Keep line geometry for caption joins without re-extracting or duplicating page text."""
    page_lines: list[str] = []
    blocks_out: list[_TextBlock] = []
    for blk in pdict.get("blocks", []):
        if blk.get("type") != 0:
            continue
        bbox = blk.get("bbox")
        lines_txt: list[str] = []
        for ln in blk.get("lines", []):
            ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", []))
            if ltxt:
                lines_txt.append(ltxt)
        if lines_txt:
            btxt = "\n".join(lines_txt)
            page_lines.append(btxt)
            if bbox:
                blocks_out.append(_TextBlock(tuple(bbox), btxt, blk["lines"]))
    return "\n".join(page_lines), blocks_out


def _caption_with_continuations(
    blocks: list[_TextBlock], index: int, cut_y: float | None,
) -> tuple[tuple[float, float, float, float], str]:
    """Join fragments by geometry, even if other columns were painted in between."""
    block = blocks[index]
    x0, y0, x1, y1 = block.bbox
    parts = [block.text.strip()]
    size = max((sp["size"] for sp in block.lines[0]["spans"]), default=0)
    if not size:
        return block.bbox, parts[0]
    used = {index}
    while True:
        # Compare the *last line* with the next fragment. A radical or raised
        # exponent may be inside the preceding multiline block's bounding box.
        _, top, right, bottom = block.lines[-1]["bbox"]
        candidates: list[tuple[bool, float, int]] = []
        for j, candidate in enumerate(blocks):
            if j in used or (cut_y is not None and candidate.bbox[1] >= cut_y):
                continue
            left, ntop, _, nbottom = candidate.lines[0]["bbox"]
            # Finish the current line before wrapping to the nearest row.
            if (
                -0.2 * size <= left - right <= 0.8 * size
                and max(top, ntop) <= min(bottom, nbottom) + 0.2 * size
            ):
                candidates.append((False, abs(left - right), j))
            elif abs(left - x0) <= size and -0.4 * size <= ntop - y1 <= 0.45 * size:
                candidates.append((True, ntop - y1, j))
        if not candidates:
            break
        wrapped, _, j = min(candidates)
        used.add(j)
        nxt = blocks[j]
        text = nxt.text.strip()
        if not text:
            continue
        if FIG_CAPTION_RE.match(text) or TAB_CAPTION_RE.match(text) or EXTENDED_FIG_RE.match(text):
            break
        next_size = max((sp["size"] for sp in nxt.lines[0]["spans"]), default=0)
        if next_size > 1.07 * size or (wrapped and next_size < 0.93 * size):
            break
        x0, y0 = min(x0, nxt.bbox[0]), min(y0, nxt.bbox[1])
        x1, y1 = max(x1, nxt.bbox[2]), max(y1, nxt.bbox[3])
        parts.append(text)
        block = nxt
    return (x0, y0, x1, y1), " ".join(parts)


def measure_pdf_visuals(pdf_path: Path | None, *, return_cropped_text: bool = False) -> dict[str, Any]:
    """Reproduce the original page crops, denominators and detector behavior."""
    if not pdf_path or not pdf_path.is_file():
        return {"pdf_measured": False}
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:
        try:
            import fitz  # type: ignore
        except Exception:
            return {"pdf_measured": False}

    doc = fitz.open(str(pdf_path))
    try:
        total_pages = len(doc)
        main_end_page = total_pages
        methods_at_end = False
        has_appendix = False
        appendix_start_page: int | None = None
        found_refs = False
        page_dicts: dict[int, dict[str, Any]] = {}
        page_texts: dict[int, str] = {}
        page_blocks: dict[int, list[_TextBlock]] = {}

        def _get_page(pno: int) -> tuple[dict[str, Any], str, list[_TextBlock]]:
            if pno not in page_dicts:
                d = doc[pno].get_text("dict")
                t, blks = _text_from_page_dict(d)
                page_dicts[pno] = d
                page_texts[pno] = t
                page_blocks[pno] = blks
            return page_dicts[pno], page_texts[pno], page_blocks[pno]

        toc = doc.get_toc() or []
        toc_app_pages = {
            int(entry[2])
            for entry in toc
            if len(entry) >= 3
            and int(entry[2]) >= 4
            and (
                PDF_APPENDIX_HEAD_RE.match(str(entry[1]).strip())
                or re.match(r"^[A-Z](?:\.\d+)?\s+[A-Za-z]", str(entry[1]).strip())
            )
        }

        seen_page_tops: set[str] = set()
        for pno in range(total_pages):
            _, txt, _ = _get_page(pno)
            if pno <= 2 and _is_toc_page(txt):
                continue
            # Submission gutters can precede the running title in extraction
            # order and consume the entire twelve-line appendix search window.
            page_lines_clean = [
                s for ln in txt.splitlines() if (s := ln.strip()) and not _PDF_MARGIN_NUMBER_RE.fullmatch(s)
            ]
            if page_lines_clean:
                top = page_lines_clean[0]
                if top in seen_page_tops and len(page_lines_clean) > 1:
                    page_lines_clean.pop(0)
                seen_page_tops.add(top)
            if pno >= 1:
                # Only a statement starting the page removes it from the main
                # body. Keep the page if it also contains preceding main prose.
                if not found_refs and page_lines_clean and _PDF_STATEMENT_HEAD_RE.match(page_lines_clean[0]):
                    main_end_page = min(main_end_page, pno)
                if NATURE_METHODS_RE.search(txt) and pno >= 3:
                    methods_at_end = True
                if not found_refs and PDF_REF_HEAD_RE.search(txt):
                    main_end_page = min(main_end_page, pno + 1)
                    found_refs = True
                    # Do NOT `continue` blindly: check remainder of same page for shared Refs+Appendix boundary!
                    rm_same = PDF_REF_HEAD_RE.search(txt)
                    post_ref_txt = txt[rm_same.end():] if rm_same else ""
                    if any(
                        PDF_APPENDIX_HEAD_RE.match(ln.strip())
                        and not ln.strip().endswith((").", "),", ",", ";"))
                        and len(ln.strip()) <= 75
                        for ln in post_ref_txt.splitlines()
                    ):
                        has_appendix = True
                        appendix_start_page = pno + 1
                    continue
                has_explicit_app = any(
                    PDF_APPENDIX_HEAD_RE.match(s)
                    and not s.endswith((").", "),", ",", ";"))
                    and len(s) <= 75
                    for s in page_lines_clean
                )
                has_letter_app = False
                if found_refs:
                    for idx_l, s in enumerate(page_lines_clean[:12]):
                        if _PDF_BIB_LINE_RE.match(s):
                            continue
                        if _PDF_LETTER_APP_RE.match(s) and not s.endswith((".", ",", ";")):
                            has_letter_app = True
                            break
                        if re.fullmatch(r"[A-Z]", s) and idx_l + 1 < len(page_lines_clean):
                            nxt = page_lines_clean[idx_l + 1]
                            if 3 <= len(nxt) <= 65 and nxt[0].isupper() and not _PDF_BIB_LINE_RE.match(nxt):
                                has_letter_app = True
                                break
                has_toc_app = found_refs and ((pno + 1) in toc_app_pages) and bool(page_lines_clean) and not _PDF_BIB_LINE_RE.match(page_lines_clean[0])
                if (found_refs or pno >= 3) and (has_explicit_app or has_letter_app or has_toc_app):
                    if not found_refs:
                        main_end_page = min(main_end_page, pno)
                    has_appendix = True
                    if appendix_start_page is None:
                        appendix_start_page = pno + 1
                    if found_refs and methods_at_end:
                        break
                    if not found_refs:
                        break

        main_end_page = max(1, min(total_pages, main_end_page))
        appendix_page_numbers = (
            list(range(appendix_start_page, total_pages + 1))
            if (has_appendix and appendix_start_page is not None)
            else []
        )
        layout_columns = detect_pdf_column_layout(doc, main_end_page, page_dicts=page_dicts)

        fig_pages: dict[int, int] = {}
        fig_captions: dict[int, str] = {}
        fig_areas: dict[int, float] = {}
        fig_widths: dict[int, float] = {}
        fig_bboxes: dict[int, list[float]] = {}
        tab_pages: dict[int, int] = {}
        extended_figs = 0
        visual_pages: set[int] = set()
        numbered_equations_seen: set[str] = set()
        main_body_pdf_words = 0
        cropped_pages: list[str] = []

        for pno in range(main_end_page):
            page = doc[pno]
            pw = float(page.rect.width) or 612.0
            ph = float(page.rect.height) or 792.0
            parea = pw * ph
            pdict, page_text, blocks = _get_page(pno)
            # Crop text strictly before References header on the boundary page
            ref_cut_y: float | None = None
            if pno == main_end_page - 1:
                rm = PDF_REF_HEAD_RE.search(page_text)
                if rm:
                    page_text = page_text[: rm.start()]
                    for block in blocks:
                        if PDF_REF_HEAD_RE.search(block.text):
                            ref_cut_y = block.bbox[1]
                            break
            main_body_pdf_words += count_natural_words(page_text)
            if return_cropped_text:
                cropped_pages.append(page_text)

            page_fig_nums: list[tuple[int, Any, str]] = []
            for block_index, (bbox, btxt_raw, _) in enumerate(blocks):
                if ref_cut_y is not None and bbox[1] >= ref_cut_y:
                    continue
                btxt = btxt_raw.strip()
                if not btxt:
                    continue
                if EXTENDED_FIG_RE.match(btxt):
                    extended_figs += 1
                    continue
                fm = FIG_CAPTION_RE.match(btxt)
                if fm:
                    fnum = _parse_fig_or_tab_num(fm.group(1))
                    if fnum is not None and not _is_body_mention_caption(btxt, fm):
                        bbox, btxt = _caption_with_continuations(blocks, block_index, ref_cut_y)
                        if fnum not in fig_pages:
                            fig_pages[fnum] = pno + 1
                            fig_captions[fnum] = re.sub(r"\s+", " ", btxt)
                        page_fig_nums.append((fnum, fitz.Rect(bbox), btxt))
                        visual_pages.add(pno + 1)
                tm = TAB_CAPTION_RE.match(btxt)
                if tm:
                    tnum = _parse_fig_or_tab_num(tm.group(1))
                    if tnum is not None and not _is_body_mention_caption(btxt, tm):
                        if tnum not in tab_pages:
                            tab_pages[tnum] = pno + 1
                        visual_pages.add(pno + 1)

            # Count right-margin numbered equations using the already-parsed pdict
            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                bb = blk.get("bbox")
                if ref_cut_y is not None and bb and bb[1] >= ref_cut_y:
                    continue
                for ln in blk.get("lines", []):
                    lb = ln.get("bbox")
                    if not lb:
                        continue
                    ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                    if not ltxt:
                        continue
                    m_full = PDF_EQ_NUM_LINE_RE.match(ltxt)
                    if m_full and (lb[2] >= pw * 0.42):
                        numbered_equations_seen.add(m_full.group(1))
                        continue
                    m_tail = PDF_EQ_NUM_TAIL_RE.search(ltxt)
                    if m_tail and lb[2] >= (pw * 0.44 if layout_columns == "double" else pw * 0.72):
                        prefix = ltxt[: m_tail.start()].strip()
                        if len(prefix) >= 3 and _EQ_MATH_TOKEN_RE.search(prefix):
                            numbered_equations_seen.add(m_tail.group(1))

            if page_fig_nums:
                graphic_rects: list[Any] = []
                for img_info in page.get_image_info(xrefs=False):
                    bbox = img_info.get("bbox")
                    if bbox:
                        r = fitz.Rect(bbox)
                        if r.width > 16 and r.height > 16 and r.get_area() < parea * 0.88:
                            graphic_rects.append(r)
                # Prefer PyMuPDF's native clustered drawings (avoids O(F*G) on 50k matplotlib paths)
                clustered: list[Any] = []
                if hasattr(page, "cluster_drawings"):
                    try:
                        clustered = list(page.cluster_drawings())
                    except Exception:
                        clustered = []
                if clustered:
                    for r in clustered:
                        fr = fitz.Rect(r)
                        if fr.width < 12 or fr.height < 12:
                            continue
                        if fr.get_area() > parea * 0.85:
                            continue
                        if fr.y0 < ph * 0.04 or fr.y1 > ph * 0.96:
                            continue
                        graphic_rects.append(fr)
                else:
                    for drw in page.get_drawings():
                        r = drw.get("rect")
                        if r is None:
                            continue
                        fr = fitz.Rect(r)
                        if fr.height < 1.5 and fr.width > pw * 0.45:
                            continue
                        if fr.width < 1.5 and fr.height > ph * 0.45:
                            continue
                        if fr.get_area() > parea * 0.85:
                            continue
                        if fr.y0 < ph * 0.04 or fr.y1 > ph * 0.96:
                            continue
                        graphic_rects.append(fr)

                page_fig_nums.sort(key=lambda item: (item[1].y0, item[1].x0))
                for idx_c, (fnum, cap_rect, _) in enumerate(page_fig_nums):
                    if fnum in fig_areas:
                        continue
                    prev_y_fence = 0.0
                    for _, prev_cr, _ in page_fig_nums[:idx_c]:
                        if prev_cr.y1 <= cap_rect.y0:
                            if min(prev_cr.x1, cap_rect.x1) - max(prev_cr.x0, cap_rect.x0) > 20:
                                prev_y_fence = max(prev_y_fence, prev_cr.y1)

                    above = [
                        r for r in graphic_rects
                        if r.y1 <= cap_rect.y0 + 18 and r.y0 >= max(prev_y_fence, cap_rect.y0 - ph * 0.58)
                    ]
                    below = [
                        r for r in graphic_rects
                        if r.y0 >= cap_rect.y1 - 8 and r.y1 <= min(ph, cap_rect.y1 + ph * 0.48)
                    ]
                    nearby = above if above else below

                    is_single_col_cap = layout_columns == "double" and cap_rect.width < pw * 0.48
                    if is_single_col_cap and nearby:
                        col_nearby = [
                            r for r in nearby
                            if min(r.x1, cap_rect.x1 + 36) - max(r.x0, cap_rect.x0 - 36) > 8
                        ]
                        if col_nearby:
                            cy0 = min(r.y0 for r in col_nearby)
                            cy1 = max(r.y1 for r in col_nearby)
                            twin_band = [
                                r for r in nearby
                                if r.y0 >= cy0 - 15 and r.y1 <= cy1 + 15
                            ]
                            other_cap_same_band = any(
                                abs(oc.y0 - cap_rect.y0) < 40 and ofn != fnum
                                for ofn, oc, _ in page_fig_nums
                            )
                            nearby = (
                                col_nearby
                                if other_cap_same_band
                                else (twin_band if len(twin_band) > len(col_nearby) and cap_rect.y0 < ph * 0.45 else col_nearby)
                            )

                    if nearby:
                        ux0 = min(r.x0 for r in nearby)
                        uy0 = min(r.y0 for r in nearby)
                        ux1 = max(r.x1 for r in nearby)
                        uy1 = max(r.y1 for r in nearby)
                        w_pct = round(100.0 * max(0.0, ux1 - ux0) / pw, 1)
                        a_pct = round(100.0 * max(0.0, (ux1 - ux0) * (uy1 - uy0)) / parea, 1)
                        if 1.0 <= a_pct <= 88.0:
                            fig_areas[fnum] = a_pct
                            fig_widths[fnum] = min(100.0, w_pct)
                            fig_bboxes[fnum] = [
                                round(max(0.0, ux0), 2),
                                round(max(0.0, uy0), 2),
                                round(ux1, 2),
                                round(uy1, 2),
                            ]

        # Derive visual_pages strictly from the canonical first-occurrence figure & table page maps!
        visual_pages = set(fig_pages.values()) | set(tab_pages.values())
        max_drought = 0
        cur_drought = 0
        drought_spans: list[tuple[int, int]] = []
        d_start: int | None = None
        for p in range(1, main_end_page + 1):
            if p in visual_pages:
                if cur_drought >= 3 and d_start is not None:
                    drought_spans.append((d_start, p - 1))
                cur_drought = 0
                d_start = None
            else:
                if d_start is None:
                    d_start = p
                cur_drought += 1
                max_drought = max(max_drought, cur_drought)
        if cur_drought >= 3 and d_start is not None:
            drought_spans.append((d_start, main_end_page))

        # Standard statistical median (fixes v7.0 upper-median bias across 69/155 PDFs!)
        cap_wcs = [count_natural_words(c) for c in fig_captions.values() if c.strip()]
        cap_median = float(statistics.median(cap_wcs)) if cap_wcs else None

        # Only populate fig1_* when Figure 1 actually exists; report first_detected_figure separately
        fig1_num: int | None = 1 if 1 in fig_pages else None
        first_det_fig: int | None = min(fig_pages.keys()) if fig_pages else None

        per_fig = [
            {
                "figure_num": fn,
                "page": fig_pages[fn],
                "bbox_pt": fig_bboxes.get(fn),
                "area_pct": fig_areas.get(fn),
                "width_pct": fig_widths.get(fn),
                "caption_words": count_natural_words(fig_captions.get(fn, "")),
                "caption_preview": fig_captions.get(fn, "")[:140],
            }
            for fn in sorted(fig_pages.keys())
        ]

        out: dict[str, Any] = {
            "pdf_measured": True,
            "layout_columns": layout_columns,
            "methods_at_end": methods_at_end,
            "has_appendix": has_appendix,
            "appendix_page_numbers": appendix_page_numbers,
            "total_pdf_pages": total_pages,
            "main_body_pages": main_end_page,
            "main_body_pdf_words": main_body_pdf_words,
            "main_body_figures_pdf": len(fig_pages),
            "extended_data_figures_pdf": extended_figs,
            "main_body_tables_pdf": len(tab_pages),
            "table_pages": {str(k): v for k, v in sorted(tab_pages.items())},
            "numbered_equations_pdf": len(numbered_equations_seen),
            "fig1_page": fig_pages.get(fig1_num) if fig1_num is not None else None,
            "fig1_area_pct": fig_areas.get(fig1_num) if fig1_num is not None else None,
            "fig1_width_pct": fig_widths.get(fig1_num) if fig1_num is not None else None,
            "first_detected_figure": first_det_fig,
            "avg_fig_area_pct": (sum(fig_areas.values()) / len(fig_areas)) if fig_areas else None,
            "caption_words_median_pdf": cap_median,
            "max_visual_drought_pages": max_drought,
            "visual_drought_spans": drought_spans,
            "per_figure_details": per_fig,
        }
        if return_cropped_text:
            out["cropped_pages_text"] = cropped_pages
        return out
    finally:
        doc.close()
