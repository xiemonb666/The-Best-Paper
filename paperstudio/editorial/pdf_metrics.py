"""Canonical unified PDF visual layout & lexical measurement engine (v7.0).

Used identically by BOTH:
1. Offline empirical corpus builders (`scripts/measure_best_paper_laws.py` / `scripts/build_empirical_standard_v7.py`)
2. Runtime manuscript auditing (`paperstudio/editorial/best_paper_audit.py` & `coherence.py`)

Sharing a single implementation guarantees ZERO measurement divergence between
the empirical benchmark snapshot and runtime user audits.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from paperstudio.models import StructuralNode

# ---------------------------------------------------------------------------
# Unified lexical detectors (zero corpus-vs-runtime double standards!)
# ---------------------------------------------------------------------------

EN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")

# Genuine posture/filler defensive phrases ONLY — never penalizing legitimate
# scientific discourse markers like "interestingly", "importantly", "notably".
DEFENSIVE_PHRASE_RE = re.compile(
    r"\b(?:we do not claim|does not necessarily imply|beyond the scope of this (?:paper|work|study)|"
    r"we make no claim|should not be interpreted as|it is worth noting that|it should be noted that|"
    r"to the best of our knowledge|we cautiously note)\b",
    re.I,
)

# Empty superlatives ONLY when unaccompanied by numbers, bounds, or explicit baselines.
EMPTY_SUPERLATIVE_RE = re.compile(
    r"\b(?:comprehensive framework|unprecedented|groundbreaking|effortlessly|seamlessly|"
    r"dramatically outperforms?|vastly superior)\b",
    re.I,
)

# Broad quantitative signal detector for abstracts (includes chemistry/bio/LLM/theory notation!).
QUANT_ABSTRACT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:%|×|x\b|ms\b|s\b|GB\b|MB\b|FLOPs?\b|GFLOPs?\b|TFLOPs?\b|Å|angstrom|nm\b|kcal|dB\b|fps\b|Hz\b|M\b|B\b|K\b|tokens?\b|params?\b|parameters?\b|layers?\b|epochs?\b|steps?\b|fold\b))"
    r"|(?:\b(?:BLEU|FID|PSNR|SSIM|AUC|RMSE|MAE|F1|IoU|mAP|top-[15]|pass@\d+|AIME|GSM8K|MMLU|MATH|RMSD|LDDT|TM-score|perplexity|accuracy|error rate|speedup)\b[^.]{0,35}\d)"
    r"|(?:[OΩΘ]\s*\([^)]{1,32}\)|2\s*\^\s*\{?\\?Omega|p\s*[<≤]\s*0?\.\d+|\b\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?\s*%|\bn\s*=\s*\d+)",
    re.I,
)

# Real epistemic tension / contrast / puzzle markers (excluding mechanical fillers).
EPISTEMIC_TENSION_RE = re.compile(
    r"\b(?:however|yet|surprisingly|paradox(?:ical(?:ly)?)?|degradation|fails?\s+to|failing|contrary\s+to|"
    r"despite|bottlenecks?|unfortunately|remains?\s+open|in\s+contrast|violat(?:es?|ing)|"
    r"counter-?intuitive(?:ly)?|breaks?\s+down|cannot\s+(?:explain|capture|achieve|converge)|"
    r"unexpected(?:ly)?|tension\s+between|trade-?off)\b"
    r"|然而|但是|却|为何|为什么|尽管|反而|矛盾|悖论|失效|退化|瓶颈|反直觉",
    re.I,
)

# Substantive bridge cues — explicitly EXCLUDING empty mechanical fillers
# like "in this section", "we first", "we next", "above", "below".
SUBSTANTIVE_BRIDGE_RE = re.compile(
    r"\b(?:building\s+on|given\s+this|to\s+(?:answer|address|resolve|overcome|test|isolate|explain)|"
    r"this\s+(?:leads|raises|motivates|implies|leaves|rules\s+out)|"
    r"having\s+(?:established|shown|ruled\s+out)|"
    r"while\s+(?:the\s+)?(?:previous|preceding)\s+(?:section|analysis|experiment)|"
    r"why\s+does|can\s+we)\b"
    r"|为了回答|为此|这引出|既然|排除.*之后|基于上述",
    re.I,
)

# Equation pre-motivation & post-unpacking markers (includes natural mathematical/physical cues!).
EQ_PRE_MOTIVATION_RE = re.compile(
    r"[?？]|\b(?:goal|aim|want|seek|wish|need|motivat\w*|intuition|intuitively|in\s+order\s+to|we\s+ask\s+how|"
    r"to\s+(?:understand|show|derive|achieve|obtain|address|avoid|solve|prove|minimize|maximize|capture|ensure|estimate|explain|overcome|measure|bound|quantify|compare|control|characterize|answer|resolve|reparameterize|test|fix|prevent|eliminate|check)|"
    r"our\s+objective|because|since|so\s+that|which\s+(?:pulls?|pushes?|drives?|controls?|measures?|bounds?|balances?|forces?)|"
    r"instead|therefore|thus|hence|consequently|trade-?off|balance)\b"
    r"|为何|如何|直觉|目标|衡量|刻画|权衡|比较|关键在于|为了|因此",
    re.I,
)

EQ_POST_UNPACKING_RE = re.compile(
    r"\b(?:where|here|notice|observe|intuitively|specifically|when\s+[^,]{1,40}=|reduces?\s+to|"
    r"in\s+the\s+limit|as\s+[^,]{1,20}(?:→|\\to|->)|first\s+term|second\s+term|dominat\w*|"
    r"special\s+case|for\s+example|denotes?|represents?|measures?|equals?)\b",
    re.I,
)

REF_SECTION_RE = re.compile(
    r"^(?:references|bibliography|acknowledg(?:e)?ments?|appendix|appendices|supplement(?:ary|al)?|"
    r"extended\s+data|参考文献|附录)\b",
    re.I,
)

NATURE_METHODS_RE = re.compile(r"^(?:online\s+)?methods\b", re.I)

# Caption patterns covering NeurIPS / ICML / ICLR / CVPR / COLT / Nature / Science / PNAS
FIG_CAPTION_RE = re.compile(
    r"^\s*(?:Figure|Fig\.?)\s+(\d+)\s*(?:[:.|—–\-]|\s+[A-Z(])",
    re.I | re.M,
)
EXTENDED_FIG_RE = re.compile(
    r"^\s*(?:Extended\s+Data\s+(?:Figure|Fig\.?)|Supplementary\s+(?:Figure|Fig\.?)|Figure\s+[SA]\d+)\b",
    re.I | re.M,
)
TAB_CAPTION_RE = re.compile(
    r"^\s*Table\s+(\d+)\s*(?:[:.|—–\-]|\s+[A-Z(])",
    re.I | re.M,
)
PDF_REF_HEAD_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(?:References|Bibliography|R\s*EFERENCES|Acknowledgements?\s*&\s*References)\s*$",
    re.I | re.M,
)
PDF_APPENDIX_HEAD_RE = re.compile(
    r"^\s*(?:[A-Z]\.?\s+)?(?:Appendix|Appendices|APPENDIX|APPENDICES|Supplementary\s+(?:Material|Information|Methods|Note))(?:\s+[A-Z0-9]+)?(?:\s*[:.\-—]\s*[A-Z][^\n]{2,55})?\s*$",
    re.M,
)
PDF_TOC_LINE_RE = re.compile(r"\.{4,}\s*\d+\s*$")
PDF_EQ_NUM_LINE_RE = re.compile(r"^\s*\((\d{1,3}(?:\.\d+)?[a-z]?)\)\.?\s*$")
PDF_EQ_NUM_TAIL_RE = re.compile(r"\s+\((\d{1,3}(?:\.\d+)?[a-z]?)\)\.?\s*$")


def count_natural_words(text: str) -> int:
    stripped = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    return len(EN_WORD_RE.findall(stripped)) + len(CJK_CHAR_RE.findall(stripped))


def heading_plain_text(node: StructuralNode) -> str:
    title = node.title or node.text
    return re.sub(
        r"^(?:#+\s*|\\(?:sub)*section\*?\s*\{|(?:\d+(?:\.\d+)*|[IVX]+)[.)、]?\s+)",
        "",
        title.strip(),
    ).rstrip("}").strip()


def detect_min_body_heading_level(nodes: list[StructuralNode]) -> int:
    """Dynamically determine the top-level section heading depth for this manuscript.

    Fixes the v6 `level <= 1` bug where standard LaTeX `\\section{...}` (`level = 2`)
    and Markdown `## Section` (`level = 2`) collapsed the entire paper into 1 fake section.
    """
    levels: list[int] = []
    for n in nodes:
        if n.type in ("section", "heading"):
            title = heading_plain_text(n)
            if not title or REF_SECTION_RE.match(title):
                continue
            lvl = n.metadata.get("level")
            if isinstance(lvl, int) and lvl >= 0:
                levels.append(lvl)
    if not levels:
        return 2
    return min(levels)


def is_top_level_heading(node: StructuralNode, top_level: int) -> bool:
    if node.type not in ("section", "heading"):
        return False
    lvl = node.metadata.get("level", top_level)
    return isinstance(lvl, int) and lvl <= top_level


def count_question_sentences(text: str) -> int:
    """Count genuine interrogative sentences (1 per sentence ending with ?, ignoring quoted prompt examples)."""
    cleaned = re.sub(r"``[^']*''|\"[^\"]{15,}\"", " ", text)
    parts = re.split(r"(?<=[.!?。！？])\s+", cleaned)
    return sum(1 for p in parts if p.strip().endswith(("?", "？")) and count_natural_words(p) >= 4)


def detect_pdf_column_layout(doc: Any, main_end_page: int) -> Literal["single", "double"]:
    """Estimate single- vs double-column body layout from mid-page line span widths."""
    sample_start = min(1, max(0, main_end_page - 1))
    sample_end = min(main_end_page, sample_start + 5)
    narrow_lines = 0
    wide_lines = 0
    for pno in range(sample_start, sample_end):
        page = doc[pno]
        pw = float(page.rect.width) or 612.0
        ph = float(page.rect.height) or 792.0
        d = page.get_text("dict")
        for blk in d.get("blocks", []):
            if blk.get("type") != 0:
                continue
            bbox = blk.get("bbox")
            if not bbox or bbox[1] < ph * 0.12 or bbox[3] > ph * 0.90:
                continue
            for ln in blk.get("lines", []):
                lb = ln.get("bbox")
                if not lb:
                    continue
                ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                if len(ltxt) < 28:
                    continue
                frac = (lb[2] - lb[0]) / pw
                if 0.25 <= frac <= 0.48:
                    narrow_lines += 1
                elif frac >= 0.58:
                    wide_lines += 1
    if narrow_lines >= 18 and narrow_lines > wide_lines * 1.4:
        return "double"
    return "single"


def _is_toc_page(text: str) -> bool:
    toc_lines = sum(1 for ln in text.splitlines() if PDF_TOC_LINE_RE.search(ln))
    return toc_lines >= 4 or (bool(re.search(r"^\s*(?:Table\s+of\s+)?Contents\s*$", text, re.I | re.M)) and toc_lines >= 2)


def measure_pdf_visuals(pdf_path: Path | None) -> dict[str, Any]:
    """Unified PyMuPDF visual, boundary, layout-column, and equation measurement.

    Fixes all verified v6 divergences:
    - Ignores TOC dotted lines when finding References / Appendix boundaries
    - Recognizes Nature/Science pipe captions (`Figure 1 |`) and excludes Extended Data Figs
    - Unions multi-panel graphics across both columns cleanly (fixing ResNet 3.8% -> ~16%)
    - Counts right-margin numbered equations `(1)` even when sharing a line with math
    - Detects single- vs double-column page geometry
    """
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

        for pno in range(total_pages):
            txt = doc[pno].get_text("text")
            if pno <= 2 and _is_toc_page(txt):
                continue
            if pno >= 2:
                # Check for Nature-style Methods at end (after Results/Discussion)
                if re.search(r"^\s*(?:Online\s+)?Methods\s*$", txt, re.I | re.M) and pno >= 3:
                    methods_at_end = True
                if PDF_REF_HEAD_RE.search(txt):
                    # Main body ends at References page
                    main_end_page = pno + 1
                    if pno + 1 < total_pages:
                        has_appendix = True
                    break
                if pno >= 3 and any(
                    PDF_APPENDIX_HEAD_RE.match(ln.strip())
                    and not ln.strip().endswith((").", "),", ",", ";"))
                    and len(ln.strip()) <= 64
                    for ln in txt.splitlines()
                ):
                    main_end_page = pno
                    has_appendix = True
                    break

        main_end_page = max(1, min(total_pages, main_end_page))
        layout_columns = detect_pdf_column_layout(doc, main_end_page)

        fig_pages: dict[int, int] = {}
        fig_captions: dict[int, str] = {}
        fig_areas: dict[int, float] = {}
        fig_widths: dict[int, float] = {}
        tab_pages: dict[int, int] = {}
        extended_figs = 0
        visual_pages: set[int] = set()
        numbered_equations_seen: set[str] = set()
        main_body_pdf_words = 0

        for pno in range(main_end_page):
            page = doc[pno]
            pw = float(page.rect.width) or 612.0
            ph = float(page.rect.height) or 792.0
            parea = pw * ph
            page_text = page.get_text("text")
            # Stop counting words after References header on the boundary page
            if pno == main_end_page - 1:
                rm = PDF_REF_HEAD_RE.search(page_text)
                if rm:
                    page_text = page_text[: rm.start()]
            main_body_pdf_words += count_natural_words(page_text)

            blocks = page.get_text("blocks")
            page_fig_nums: list[tuple[int, Any, str]] = []
            for blk in blocks:
                btxt = str(blk[4]).strip()
                if not btxt:
                    continue
                if EXTENDED_FIG_RE.search(btxt):
                    extended_figs += 1
                    continue
                fm = FIG_CAPTION_RE.search(btxt)
                if fm:
                    fnum = int(fm.group(1))
                    # Ignore bogus high figure numbers on page 1-2 or body sentences starting with "Figure 1 shows..."
                    after_num = btxt[fm.end() - 1 :].lstrip()
                    is_body_mention = bool(
                        re.match(r"^(?:shows?|illustrates?|demonstrates?|compares?|presents?|depicts?|plots?|summarizes?|and\s+Fig)\b", after_num, re.I)
                        and ":" not in btxt[:28]
                        and "|" not in btxt[:28]
                        and not re.match(r"^\s*(?:Figure|Fig\.?)\s+\d+\s*[.:|—–]", btxt, re.I)
                    )
                    if not is_body_mention:
                        if fnum not in fig_pages:
                            fig_pages[fnum] = pno + 1
                            fig_captions[fnum] = re.sub(r"\s+", " ", btxt)
                        page_fig_nums.append((fnum, fitz.Rect(blk[:4]), btxt))
                        visual_pages.add(pno + 1)
                tm = TAB_CAPTION_RE.search(btxt)
                if tm:
                    tnum = int(tm.group(1))
                    if tnum not in tab_pages:
                        tab_pages[tnum] = pno + 1
                    visual_pages.add(pno + 1)

            # Count right-margin numbered equations accurately (fixes 25/110 0-equation bug!)
            pdict = page.get_text("dict")
            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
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
                        # Require math-like tokens in prefix so we don't count prose citations like "(2024)"
                        if (
                            len(prefix) >= 3
                            and not re.match(r"^(?:19|20)\d\d$", m_tail.group(1))
                            and re.search(r"[=<>≤≥∑∫∈∀∃+\-*/^_]|\\|\b(?:min|max|arg|log|exp|lim)\b", prefix)
                        ):
                            numbered_equations_seen.add(m_tail.group(1))

            if page_fig_nums:
                graphic_rects: list[Any] = []
                for img_info in page.get_image_info(xrefs=False):
                    bbox = img_info.get("bbox")
                    if bbox:
                        r = fitz.Rect(bbox)
                        if r.width > 16 and r.height > 16 and r.get_area() < parea * 0.88:
                            graphic_rects.append(r)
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

                # Sort page captions vertically so multi-figure pages don't steal each other's graphics
                page_fig_nums.sort(key=lambda item: (item[1].y0, item[1].x0))
                for idx_c, (fnum, cap_rect, _) in enumerate(page_fig_nums):
                    if fnum in fig_areas:
                        continue
                    # Upper vertical fence: previous caption bottom if stacked in same horizontal span
                    prev_y_fence = 0.0
                    for prev_fnum, prev_cr, _ in page_fig_nums[:idx_c]:
                        if prev_cr.y1 <= cap_rect.y0:
                            # Same column or full-width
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

                    # If caption is clearly single-column in a 2-column layout, restrict to its column UNLESS
                    # top-of-page twin panels sit symmetrically above a full-span or centered caption
                    is_single_col_cap = layout_columns == "double" and cap_rect.width < pw * 0.48
                    if is_single_col_cap and nearby:
                        col_nearby = [
                            r for r in nearby
                            if min(r.x1, cap_rect.x1 + 36) - max(r.x0, cap_rect.x0 - 36) > 8
                        ]
                        # Check if another panel sits at identical vertical band in the opposite column (e.g. ResNet Fig 1)
                        if col_nearby:
                            cy0 = min(r.y0 for r in col_nearby)
                            cy1 = max(r.y1 for r in col_nearby)
                            twin_band = [
                                r for r in nearby
                                if r.y0 >= cy0 - 15 and r.y1 <= cy1 + 15
                            ]
                            # Only expand across columns if no OTHER figure caption exists in the opposite column on this band
                            other_cap_same_band = any(
                                abs(oc.y0 - cap_rect.y0) < 40 and ofn != fnum
                                for ofn, oc, _ in page_fig_nums
                            )
                            nearby = col_nearby if other_cap_same_band else (twin_band if len(twin_band) > len(col_nearby) and cap_rect.y0 < ph * 0.45 else col_nearby)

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

        # Max consecutive pages in main body without any figure or table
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

        cap_wcs = sorted(count_natural_words(c) for c in fig_captions.values() if c.strip())
        cap_median = float(cap_wcs[len(cap_wcs) // 2]) if cap_wcs else None

        # Only treat Figure 1 as fig1 if actual Fig 1 exists (or Fig 1-3 in early main body; never Appendix Fig 14!)
        fig1_num: int | None = 1 if 1 in fig_pages else (min(fig_pages.keys()) if fig_pages and min(fig_pages.keys()) <= 2 else None)

        per_fig = []
        for fn in sorted(fig_pages.keys()):
            per_fig.append({
                "figure_num": fn,
                "page": fig_pages[fn],
                "area_pct": fig_areas.get(fn),
                "width_pct": fig_widths.get(fn),
                "caption_words": count_natural_words(fig_captions.get(fn, "")),
                "caption_preview": fig_captions.get(fn, "")[:140],
            })

        return {
            "pdf_measured": True,
            "layout_columns": layout_columns,
            "methods_at_end": methods_at_end,
            "has_appendix": has_appendix,
            "total_pdf_pages": total_pages,
            "main_body_pages": main_end_page,
            "main_body_pdf_words": main_body_pdf_words,
            "main_body_figures_pdf": len(fig_pages),
            "extended_data_figures_pdf": extended_figs,
            "main_body_tables_pdf": len(tab_pages),
            "numbered_equations_pdf": len(numbered_equations_seen),
            "fig1_page": fig_pages.get(fig1_num) if fig1_num is not None else None,
            "fig1_area_pct": fig_areas.get(fig1_num) if fig1_num is not None else None,
            "fig1_width_pct": fig_widths.get(fig1_num) if fig1_num is not None else None,
            "avg_fig_area_pct": round(sum(fig_areas.values()) / len(fig_areas), 1) if fig_areas else None,
            "caption_words_median_pdf": cap_median,
            "max_visual_drought_pages": max_drought,
            "visual_drought_spans": drought_spans,
            "per_figure_details": per_fig,
        }
    finally:
        doc.close()


# Type alias import placed at bottom to keep module lightweight
from typing import Literal  # noqa: E402
