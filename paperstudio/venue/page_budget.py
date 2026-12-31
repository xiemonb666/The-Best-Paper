"""Compiled-PDF Page-Budget Engine & SpaceTransaction accounting (v11.0).

Separates TWO distinct spatial quantities:
1. Authoritative Hard Constraint: physical last page occupied by ANY counted region
   (including floating tables/figures/footnotes that spilled onto page L+1!).
2. Soft Optimization Accounting: deduplicated union-area column-inches and page-equivalents
   used for SpaceTransaction planning (NEVER substituting for the physical page check!).
"""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.models import Schema

from .policy import VenuePolicy

BudgetStatus = Literal["PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE", "STALE"]

_REF_HEAD_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(?:References|Bibliography|Bibliographical\s+References|R\s*EFERENCES|Literature\s+Cited)\s*$",
    re.I,
)
_MANDATORY_HEAD_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(?:Impact\s+Statement|Broader\s+Impact|Ethics\s+Statement|"
    r"Reproducibility\s+Statement|NeurIPS\s+Paper\s+Checklist|Limitations|"
    r"AI\s+(?:Disclosure(?:\s+Statement)?|(?:Use|Usage)\s+Statement)|LLM\s+Usage\s+Statement|"
    r"Social\s+Responsibility|Societal\s+Impact)\s*$",
    re.I,
)
_ACK_HEAD_RE = re.compile(r"^\s*(?:\d+\.?\s*)?Acknowledg(?:e)?ments?\s*$", re.I)
_METHODS_HEAD_RE = re.compile(r"^\s*(?:Online\s+)?Methods\s*$", re.I)
_EXTENDED_DATA_RE = re.compile(r"^\s*Extended\s+Data\s+(?:Fig(?:ure)?\.?|Table)\b", re.I)
_REPORTING_SUMMARY_RE = re.compile(r"^\s*(?:nature\s+portfolio\s+)?reporting\s+summary\b", re.I)
_APPENDIX_HEAD_RE = re.compile(
    r"^\s*(?:\d+\.?\s+)?(?:Appendix|Appendices|"
    r"Supplementary\s+(?:Material|Materials|Information|Methods|Note|Notes|Text)|"
    r"Extra\s+information|Technical\s+Appendices)(?:\s+[A-Z0-9]+)?(?:\s*[:.\-—](?!\d)\s*.{1,80})?\s*$",
    re.I,
)
_LETTER_SEC_HEAD_RE = re.compile(
    r"""^\s*([A-Z](?:\.\d+)*)\.?\s+(["'“‘(]?[A-Z0-9][^\r\n]{1,119})\s*$"""
)
_STANDALONE_LETTER_RE = re.compile(r"^\s*([A-Z])\.?\s*$")
_MAIN_SEC_HEAD_RE = re.compile(r"^[1-9]\d?\.?\s+\S.{1,119}$")
_BIB_ENTRY_START_RE = re.compile(r"^(?:\[\d+\]|\d+\.\s+[A-Z]|[A-Z][a-z]+,\s+[A-Z]\.|[A-Z]\.\s+[A-Z][a-z]+(?:,|\s+and\s+))")
_CAPTION_FIG_RE = re.compile(r"^\s*(?:Figure|Fig\.?)\s+(?:[A-Z]?\d+|[IVX]{1,4})\s*[.:|—–\-]", re.I)
_CAPTION_TAB_RE = re.compile(r"^\s*(?:Table|TABLE)\s+(?:[A-Z]?\d+|[IVX]{1,4})\s*[.:|—–\-]", re.I)
_ABSTRACT_RE = re.compile(r"^\s*Abstract\s*[:.]?\s*$", re.I)
_TOC_DOTS_RE = re.compile(r"(?:\.\s*){4,}\d*\s*$")


class CompiledPageRegion(Schema):
    page: int
    column: Literal["full", "left", "right"]
    bbox_pt: list[float]  # [x0, y0, x1, y1] in PDF points
    region_kind: str
    counted: bool
    area_sq_pt: float
    column_inches: float
    confidence: Literal["high", "medium", "low"] = "high"
    evidence: str = ""
    text_preview: str = ""


class PageBudgetReport(Schema):
    """Independent compiled-PDF spatial compliance & soft-budget measurement."""

    # Accept legacy reports, but never serialize a local filename into evidence.
    # The digest identifies the PDF even when it is copied or renamed.
    pdf_path: str = Field(default="", exclude=True, repr=False)
    pdf_sha256: str = ""
    policy_id: str = ""
    status: BudgetStatus = "UNKNOWN"
    total_pages: int = 0
    layout_columns: Literal["single", "double"] = "two_column" if False else "single"
    main_page_limit: int | None = None

    # Authoritative hard check (physical last page containing ANY counted region)
    last_counted_physical_page: int = 0
    last_counted_page_fill_frac: float = 0.0
    overflow_pages: int = 0
    overflow_regions: list[CompiledPageRegion] = Field(default_factory=list)

    # Soft planning metrics (union-area deduplicated; NEVER overrides physical page limit!)
    column_inches_total: float = 0.0
    page_equivalent_total: float = 0.0
    region_page_equivalents: dict[str, float] = Field(default_factory=dict)

    # Zone page ranges
    counted_pages: list[int] = Field(default_factory=list)
    mandatory_statement_pages: list[int] = Field(default_factory=list)
    reference_pages: list[int] = Field(default_factory=list)
    appendix_pages: list[int] = Field(default_factory=list)
    mixed_boundary_pages: list[int] = Field(default_factory=list)
    unextractable_text_pages: list[int] = Field(default_factory=list)
    bookmark_count: int = 0

    regions: list[CompiledPageRegion] = Field(default_factory=list)
    failure_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SpaceTransaction(Schema):
    """Explicit space-funding contract for every high-cost addition or relocation."""

    transaction_id: str
    reader_problem: str
    added_atoms: list[str] = Field(default_factory=list)
    removed_atoms: list[str] = Field(default_factory=list)
    relocated_atoms: list[str] = Field(default_factory=list)
    protected_atoms: list[str] = Field(default_factory=list)
    estimated_cost_pages: float = 0.0
    compiled_cost_delta_pages: float | None = None
    funding_operations: list[str] = Field(default_factory=list)
    boundary_check_passed: bool = False
    reader_gain_evidence: str = ""
    rollback_id: str = ""
    status: Literal["PROPOSED", "COMPILED_PASS", "BUDGET_REGRESSION", "ROLLED_BACK"] = "PROPOSED"


def _union_area(rects: list[tuple[float, float, float, float]]) -> float:
    """Exact sweep-line union area of axis-aligned rectangles in pt^2 (zero double-counting)."""
    if not rects:
        return 0.0
    xs = sorted({x for r in rects for x in (r[0], r[2])})
    total = 0.0
    for i in range(len(xs) - 1):
        x0, x1 = xs[i], xs[i + 1]
        if x1 <= x0:
            continue
        ys = sorted((r[1], r[3]) for r in rects if r[0] <= x0 and r[2] >= x1 and r[3] > r[1])
        if not ys:
            continue
        cur_s, cur_e = ys[0]
        y_len = 0.0
        for s, e in ys[1:]:
            if s <= cur_e:
                cur_e = max(cur_e, e)
            else:
                y_len += cur_e - cur_s
                cur_s, cur_e = s, e
        y_len += cur_e - cur_s
        total += (x1 - x0) * y_len
    return total


def _is_toc_page(text: str) -> bool:
    dots = sum(1 for ln in text.splitlines() if _TOC_DOTS_RE.search(ln))
    return dots >= 3


def _bookmark_zone_hints(toc: list[list[Any]], *, first_ref_page: int | None = None) -> dict[int, str]:
    """Use PDF outline bookmarks as supporting (never sole) zone hints."""
    hints: dict[int, str] = {}
    for entry in toc:
        if len(entry) < 3:
            continue
        title = str(entry[1]).strip()
        page = int(entry[2])
        if page < 1:
            continue
        if _REF_HEAD_RE.match(title):
            hints.setdefault(page, "REFERENCES")
            if first_ref_page is None:
                first_ref_page = page
        elif _MANDATORY_HEAD_RE.match(title):
            hints.setdefault(page, "MANDATORY_STATEMENT")
        elif _METHODS_HEAD_RE.match(title):
            hints.setdefault(page, "METHODS")
        elif _EXTENDED_DATA_RE.match(title):
            hints.setdefault(page, "EXTENDED_DATA")
        elif _APPENDIX_HEAD_RE.match(title) or (
            _LETTER_SEC_HEAD_RE.match(title)
            and not re.match(r"^I\.?\s+Introduction\b", title, re.I)
            and (entry[0] == 1 or title[1] == "." or first_ref_page is not None)
        ):
            # A nested heading like "A Simplified SSM Architecture" is ambiguous before References.
            hints.setdefault(page, "APPENDIX")
        elif (
            entry[0] == 1 and title and first_ref_page is not None and page > first_ref_page
            and not _ACK_HEAD_RE.match(title) and not _REPORTING_SUMMARY_RE.match(title)
        ):
            # Hyperref commonly omits appendix letters and the unnumbered References bookmark.
            hints.setdefault(page, "APPENDIX")
    return hints


def _detect_columns(doc: Any) -> Literal["single", "double"]:
    narrow, wide = 0, 0
    for pno in range(min(len(doc), 5)):
        page = doc[pno]
        pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
        d = page.get_text("dict")
        for blk in d.get("blocks", []):
            if blk.get("type") != 0:
                continue
            bb = blk.get("bbox", [0, 0, 0, 0])
            if bb[1] < ph * 0.10 or bb[3] > ph * 0.90:
                continue
            for ln in blk.get("lines", []):
                lb = ln.get("bbox", [0, 0, 0, 0])
                txt = "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                if len(txt) < 28:
                    continue
                frac = (lb[2] - lb[0]) / pw
                if 0.25 <= frac <= 0.48:
                    narrow += 1
                elif frac >= 0.58:
                    wide += 1
    return "double" if (narrow >= 14 and narrow > wide * 1.35) else "single"


def _block_column(bbox: tuple[float, float, float, float], pw: float, layout: str) -> Literal["full", "left", "right"]:
    if layout != "double":
        return "full"
    x0, _, x1, _ = bbox
    if x0 < pw * 0.46 and x1 > pw * 0.54:
        return "full"
    return "left" if (x0 + x1) / 2.0 < pw * 0.5 else "right"


def _reading_order_blocks(blocks: list[dict[str, Any]], pw: float, layout: str) -> list[dict[str, Any]]:
    """Sort blocks in authentic top-to-bottom band reading order (respecting two-column split)."""
    enriched = []
    for b in blocks:
        bb = tuple(float(v) for v in b["bbox"])
        col = _block_column(bb, pw, layout)
        enriched.append((bb, col, b))
    if layout != "double":
        enriched.sort(key=lambda item: (item[0][1], item[0][0]))
        return [item[2] for item in enriched]
    # Split by full-width spanning blocks so left column finishes before right column in each band
    enriched.sort(key=lambda item: (item[0][1], item[0][0]))
    out: list[dict[str, Any]] = []
    band: list[tuple[tuple[float, float, float, float], str, dict[str, Any]]] = []

    def flush() -> None:
        if not band:
            return
        left = [it for it in band if it[1] == "left"]
        right = [it for it in band if it[1] == "right"]
        left.sort(key=lambda it: (it[0][1], it[0][0]))
        right.sort(key=lambda it: (it[0][1], it[0][0]))
        out.extend(it[2] for it in left + right)
        band.clear()

    for it in enriched:
        if it[1] == "full":
            flush()
            out.append(it[2])
        else:
            band.append(it)
    flush()
    return out


def measure_compiled_page_budget(
    pdf_path: str | Path,
    policy: VenuePolicy | None = None,
) -> PageBudgetReport:
    """Independently measure compiled PDF physical boundaries, intra-page zones, and column-inch usage."""
    path = Path(pdf_path)
    if not path.is_file():
        return PageBudgetReport(
            policy_id=policy.policy_id if policy else "unknown",
            status="UNKNOWN",
            failure_reasons=["Compiled PDF not found."],
        )

    pdf_bytes = path.read_bytes()
    pdf_hash = sha256(pdf_bytes).hexdigest()

    fitz = require_pymupdf()

    # Inspect exactly the bytes that were hashed, without reopening the path.
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        total_pages = len(doc)
        if total_pages == 0:
            return PageBudgetReport(
                pdf_sha256=pdf_hash,
                policy_id=policy.policy_id if policy else "unknown",
                status="FAIL",
                failure_reasons=["Compiled PDF has 0 pages."],
            )

        toc = doc.get_toc() or []
        bm_hints = _bookmark_zone_hints(toc)
        top_level_titles: dict[int, set[str]] = {}
        roman_sections = any(
            level == 1 and re.match(r"^II\.?\s+", title.strip()) for level, title, _ in toc
        )
        for level, title, page_number in toc:
            if level == 1:
                top_level_titles.setdefault(page_number, set()).add(" ".join(title.casefold().split()))
        layout = _detect_columns(doc)
        counted_set = set(policy.counted_regions) if policy else {
            "TITLE", "ABSTRACT", "MAIN_PROSE", "MAIN_EQUATION",
            "MAIN_FIGURE", "MAIN_TABLE", "MAIN_CAPTION", "MAIN_FOOTNOTE",
        }

        # Estimate dominant body font size from first few pages
        font_counts: dict[float, int] = {}
        for pno in range(min(total_pages, 5)):
            for blk in doc[pno].get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        sz = round(float(sp.get("size", 0.0)), 1)
                        nch = len(sp.get("text", "").strip())
                        if sz > 5.0 and nch > 0:
                            font_counts[sz] = font_counts.get(sz, 0) + nch
        body_font_pt = max(font_counts, key=font_counts.get) if font_counts else 10.0

        # Detect repeating running headers/footers across pages (e.g. \fancyhead / \icmltitlerunning)
        header_line_pages: dict[str, set[int]] = {}
        for pno in range(total_pages):
            page = doc[pno]
            ph_p = float(page.rect.height) or 792.0
            for blk in page.get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                bb_p = blk.get("bbox", [0, 0, 0, 0])
                if bb_p[3] <= ph_p * 0.10 or bb_p[1] >= ph_p * 0.915:
                    ltxt = " ".join(
                        "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                        for ln in blk.get("lines", [])
                    ).strip()
                    if ltxt and len(ltxt) <= 140:
                        header_line_pages.setdefault(ltxt, set()).add(pno + 1)
        repeated_headers = {txt for txt, pgs in header_line_pages.items() if len(pgs) >= 2}

        current_zone = "MAIN_PROSE"
        seen_references = False
        first_ref_page: int | None = None
        regions: list[CompiledPageRegion] = []
        unextractable_pages: list[int] = []
        mixed_boundary_pages: list[int] = []
        std_usable_area = 0.0

        for pno in range(total_pages):
            page = doc[pno]
            page_num = pno + 1
            pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
            usable_w = pw * 0.80
            usable_h = ph * 0.84
            col_w = (usable_w * 0.48) if layout == "double" else usable_w
            if pno == 0:
                std_usable_area = usable_w * usable_h

            pdict = page.get_text("dict")
            raw_text = page.get_text("text") or ""
            text_blocks = [b for b in pdict.get("blocks", []) if b.get("type") == 0]
            if not raw_text.strip():
                unextractable_pages.append(page_num)
                # Still register page so image-only Reporting Summary / scanned proofs are NEVER invisible!
                z = bm_hints.get(page_num, current_zone if current_zone != "MAIN_PROSE" else "REPORTING_FORM")
                regions.append(
                    CompiledPageRegion(
                        page=page_num,
                        column="full",
                        bbox_pt=[0.0, 0.0, pw, ph],
                        region_kind=z,
                        counted=z in counted_set,
                        area_sq_pt=pw * ph,
                        column_inches=round((ph / 72.0) * (pw / max(col_w, 1.0)), 3),
                        confidence="low",
                        evidence="image_only_page_no_text_layer",
                    )
                )
                continue

            if page_num <= 3 and _is_toc_page(raw_text):
                # Do not trigger section transitions from a Table of Contents page
                regions.append(
                    CompiledPageRegion(
                        page=page_num,
                        column="full",
                        bbox_pt=[0.0, 0.0, pw, ph],
                        region_kind="MAIN_PROSE",
                        counted="MAIN_PROSE" in counted_set,
                        area_sq_pt=usable_w * usable_h,
                        column_inches=round((usable_h / 72.0) * (usable_w / max(col_w, 1.0)), 3),
                        confidence="medium",
                        evidence="table_of_contents_page",
                    )
                )
                continue

            ordered = _reading_order_blocks(text_blocks, pw, layout)
            page_zones_seen: set[str] = set()
            prev_standalone_letter: str | None = None

            # Check page-level bookmark transition if PDF outline explicitly marks APPENDIX/METHODS/EXTENDED_DATA
            bm_hint = bm_hints.get(page_num)
            if page_num >= 4 and (
                bm_hint in {"METHODS", "EXTENDED_DATA"}
                or (bm_hint == "APPENDIX" and not seen_references and not roman_sections)
            ):
                first_lines = [ln.strip() for ln in raw_text.splitlines()[:6] if ln.strip()]
                if first_lines and not _BIB_ENTRY_START_RE.match(first_lines[0]):
                    current_zone = bm_hint

            for blk in ordered:
                bb = tuple(float(v) for v in blk["bbox"])
                # Ignore running page headers/footers and ICML line-number margins
                if bb[3] < ph * 0.065 or bb[1] > ph * 0.935:
                    continue
                if bb[2] < pw * 0.08 or bb[0] > pw * 0.92:
                    continue
                raw_blk_joined = " ".join(
                    "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                    for ln in blk.get("lines", [])
                ).strip()
                if (bb[3] <= ph * 0.10 or bb[1] >= ph * 0.915) and raw_blk_joined in repeated_headers:
                    continue

                lines_info: list[tuple[str, float, bool]] = []
                for ln in blk.get("lines", []):
                    ltxt = "".join(s.get("text", "") for s in ln.get("spans", [])).strip()
                    if not ltxt:
                        continue
                    max_sz = max((float(s.get("size", 0.0)) for s in ln.get("spans", [])), default=body_font_pt)
                    is_bold = any(bool(s.get("flags", 0) & 16) for s in ln.get("spans", []))
                    lines_info.append((ltxt, max_sz, is_bold))
                if not lines_info:
                    continue

                first_line, first_sz, first_bold = lines_info[0]
                full_blk_txt = "\n".join(x[0] for x in lines_info)
                styled_heading = first_bold or (first_sz >= body_font_pt * 1.07)
                # TeX can position a section label and its title on separate PDF lines in one block.
                if len(lines_info) >= 2 and re.fullmatch(r"(?:[A-Z]|[1-9]\d?)\.?", first_line):
                    first_line += " " + lines_info[1][0]
                    styled_heading = styled_heading or lines_info[1][2] or lines_info[1][1] >= body_font_pt * 1.07

                # Skip bare line-number columns (ICML review templates print 000..054 along margins)
                if all(re.fullmatch(r"\d{3,4}", x[0]) for x in lines_info):
                    continue

                # Zone transition checks (intra-page, block-by-block!)
                region_kind = current_zone
                evidence = "zone_continuation"

                if page_num == 1 and bb[1] < ph * 0.25 and first_sz >= body_font_pt * 1.25:
                    region_kind = "TITLE"
                    evidence = f"title_font_{first_sz:.1f}pt"
                elif page_num <= 2 and _ABSTRACT_RE.match(first_line):
                    region_kind = "ABSTRACT"
                    evidence = "abstract_heading"
                elif _REPORTING_SUMMARY_RE.search(first_line):
                    current_zone = "REPORTING_FORM"
                    region_kind = "REPORTING_FORM"
                    evidence = "reporting_summary_heading"
                elif page_num >= 2 and _MANDATORY_HEAD_RE.match(first_line) and (styled_heading or len(lines_info) <= 2):
                    current_zone = "MANDATORY_STATEMENT"
                    region_kind = "MANDATORY_STATEMENT"
                    evidence = f"mandatory_heading:{first_line[:40]}"
                elif page_num >= 2 and _ACK_HEAD_RE.match(first_line) and styled_heading:
                    current_zone = "ACKNOWLEDGEMENTS"
                    region_kind = "ACKNOWLEDGEMENTS"
                    evidence = "acknowledgements_heading"
                elif page_num >= 2 and (
                    _REF_HEAD_RE.match(first_line)
                    or (bm_hint == "REFERENCES" and re.match(r"^\[1\]\s+", first_line))
                ):
                    current_zone = "REFERENCES"
                    seen_references = True
                    if first_ref_page is None:
                        first_ref_page = page_num
                        bm_hints = _bookmark_zone_hints(toc, first_ref_page=first_ref_page)
                    region_kind = "REFERENCES"
                    evidence = "references_heading"
                elif (
                    current_zone == "MANDATORY_STATEMENT" and not seen_references
                    and _MAIN_SEC_HEAD_RE.match(first_line)
                    and (styled_heading or (len(lines_info) <= 2 and not first_line.endswith(".")))
                ):
                    current_zone = "MAIN_PROSE"
                    region_kind = "MAIN_PROSE"
                    evidence = f"numbered_main_heading:{first_line[:40]}"
                elif page_num >= 3 and _METHODS_HEAD_RE.match(first_line) and styled_heading:
                    current_zone = "METHODS"
                    region_kind = "METHODS"
                    evidence = "methods_heading"
                elif page_num >= 3 and _EXTENDED_DATA_RE.match(first_line):
                    current_zone = "EXTENDED_DATA"
                    region_kind = "EXTENDED_DATA"
                    evidence = "extended_data_heading"
                elif page_num >= 3 and _APPENDIX_HEAD_RE.match(first_line) and (styled_heading or len(first_line) <= 65):
                    current_zone = "APPENDIX"
                    region_kind = "APPENDIX"
                    evidence = f"appendix_heading:{first_line[:40]}"
                elif (
                    seen_references and (bm_hint == "APPENDIX" or page_num == first_ref_page)
                    and " ".join(first_line.casefold().split()) in top_level_titles.get(page_num, ())
                    and not _ACK_HEAD_RE.match(first_line)
                ):
                    # Preserve reference entries above a mid-page appendix heading.
                    current_zone = "APPENDIX"
                    region_kind = "APPENDIX"
                    evidence = f"appendix_bookmark_heading:{first_line[:40]}"
                elif (
                    (seen_references or (not roman_sections and (bm_hint == "APPENDIX" or page_num >= 8)))
                    and len(lines_info) >= 1
                    and _LETTER_SEC_HEAD_RE.match(first_line)
                    and styled_heading
                    and (not _BIB_ENTRY_START_RE.match(first_line) or (
                        first_sz >= body_font_pt * 1.07 and "," not in first_line and not first_line.endswith(".")
                    ))
                ):
                    current_zone = "APPENDIX"
                    region_kind = "APPENDIX"
                    evidence = f"lettered_appendix_heading:{first_line[:40]}"
                elif (
                    (seen_references or bm_hint == "APPENDIX")
                    and prev_standalone_letter is not None
                    and styled_heading
                    and len(first_line.split()) <= 12
                    and not _BIB_ENTRY_START_RE.match(first_line)
                ):
                    # Handles NeurIPS/ICLR two-line `A\nRelated Work` headings!
                    current_zone = "APPENDIX"
                    region_kind = "APPENDIX"
                    evidence = f"two_line_appendix_heading:{prev_standalone_letter} {first_line[:35]}"
                elif current_zone == "MAIN_PROSE":
                    if _CAPTION_FIG_RE.match(first_line):
                        region_kind = "MAIN_CAPTION"
                        evidence = "figure_caption"
                    elif _CAPTION_TAB_RE.match(first_line):
                        region_kind = "MAIN_CAPTION"
                        evidence = "table_caption"

                prev_standalone_letter = (
                    first_line.strip()
                    if (styled_heading and _STANDALONE_LETTER_RE.match(first_line))
                    else None
                )

                # Only classify a digit-numbered Figure/Table inside REFERENCES/MANDATORY_STATEMENT as
                # a floated main-body float when it appears right on the boundary page (<= 1p past ref start),
                # never 20 pages later inside an unlabelled appendix!
                near_ref_boundary = first_ref_page is None or (page_num - first_ref_page) <= 1
                if current_zone in {"REFERENCES", "MANDATORY_STATEMENT"} and near_ref_boundary:
                    if re.match(r"^\s*(?:Table|TABLE)\s+\d+\s*[.:|—–\-]", first_line):
                        region_kind = "MAIN_TABLE"
                        evidence = f"floated_main_table_in_{current_zone.lower()}"
                    elif re.match(r"^\s*(?:Figure|Fig\.?)\s+\d+\s*[.:|—–\-]", first_line):
                        region_kind = "MAIN_FIGURE"
                        evidence = f"floated_main_figure_in_{current_zone.lower()}"

                w = max(0.0, bb[2] - bb[0])
                h = max(0.0, bb[3] - bb[1])
                area = w * h
                col_in = (h / 72.0) * (w / max(col_w, 1.0))
                col_name = _block_column(bb, pw, layout)
                counted = region_kind in counted_set
                page_zones_seen.add(region_kind)

                regions.append(
                    CompiledPageRegion(
                        page=page_num,
                        column=col_name,
                        bbox_pt=[round(v, 2) for v in bb],
                        region_kind=region_kind,
                        counted=counted,
                        area_sq_pt=round(area, 2),
                        column_inches=round(col_in, 4),
                        confidence="high",
                        evidence=evidence,
                        text_preview=full_blk_txt[:110].replace("\n", " "),
                    )
                )

            # Also register raster images / clustered vector drawings on pages containing counted regions
            # so a figure graphic floating without text cannot escape counting!
            if any(z in counted_set for z in page_zones_seen):
                for img in page.get_image_info(xrefs=False):
                    ibb = img.get("bbox")
                    if not ibb:
                        continue
                    w, h = max(0.0, ibb[2] - ibb[0]), max(0.0, ibb[3] - ibb[1])
                    if w < 18 or h < 18:
                        continue
                    regions.append(
                        CompiledPageRegion(
                            page=page_num,
                            column=_block_column(tuple(ibb), pw, layout),
                            bbox_pt=[round(float(v), 2) for v in ibb],
                            region_kind="MAIN_FIGURE",
                            counted="MAIN_FIGURE" in counted_set,
                            area_sq_pt=round(w * h, 2),
                            column_inches=round((h / 72.0) * (w / max(col_w, 1.0)), 4),
                            confidence="medium",
                            evidence="embedded_raster_figure",
                        )
                    )

            # Detect mixed boundary page (e.g. REFERENCES + APPENDIX or MAIN + REFERENCES on same page)
            macro_zones = {
                "MAIN" if z in counted_set else z
                for z in page_zones_seen
            }
            if len(macro_zones) >= 2 and ("APPENDIX" in macro_zones or ("MAIN" in macro_zones and "REFERENCES" in macro_zones)):
                mixed_boundary_pages.append(page_num)

        # Aggregate hard & soft metrics
        counted_regions = [r for r in regions if r.counted]
        counted_pages = sorted({r.page for r in counted_regions})
        mandatory_pages = sorted({r.page for r in regions if r.region_kind == "MANDATORY_STATEMENT"})
        ref_pages = sorted({r.page for r in regions if r.region_kind == "REFERENCES"})
        app_pages = sorted({r.page for r in regions if r.region_kind in {"APPENDIX", "EXTENDED_DATA", "SUPPLEMENT"}})

        last_counted_page = max(counted_pages) if counted_pages else 0
        last_page_fill = 0.0
        if last_counted_page > 0:
            ph_last = float(doc[last_counted_page - 1].rect.height) or 792.0
            last_y1 = max(r.bbox_pt[3] for r in counted_regions if r.page == last_counted_page)
            last_page_fill = round(max(0.0, min(1.0, (last_y1 - ph_last * 0.06) / (ph_last * 0.86))), 3)

        # Deduplicated union-area page equivalents per region kind
        by_page_all_counted: dict[int, list[tuple[float, float, float, float]]] = {}
        by_kind_page: dict[str, dict[int, list[tuple[float, float, float, float]]]] = {}
        for r in regions:
            rect = (r.bbox_pt[0], r.bbox_pt[1], r.bbox_pt[2], r.bbox_pt[3])
            by_kind_page.setdefault(r.region_kind, {}).setdefault(r.page, []).append(rect)
            if r.counted:
                by_page_all_counted.setdefault(r.page, []).append(rect)

        total_counted_area = sum(_union_area(rs) for rs in by_page_all_counted.values())
        page_equiv = round(total_counted_area / max(std_usable_area, 1.0), 3)
        col_inches_total = round(sum(r.column_inches for r in counted_regions), 2)

        region_equivs = {
            kind: round(sum(_union_area(rs) for rs in pmap.values()) / max(std_usable_area, 1.0), 3)
            for kind, pmap in sorted(by_kind_page.items())
        }

        limit = policy.main_page_limit if policy else None
        overflow_regions: list[CompiledPageRegion] = []
        failure_reasons: list[str] = []
        warnings: list[str] = []

        if policy is None:
            status: BudgetStatus = "UNKNOWN"
            failure_reasons.append("No verified VenuePolicy supplied; cannot certify page budget.")
        elif limit is None:
            if policy.total_page_hard_limit is not None:
                if total_pages > policy.total_page_hard_limit:
                    status = "FAIL"
                    failure_reasons.append(
                        f"Total compiled pages ({total_pages}) exceed {policy.policy_id} hard limit ({policy.total_page_hard_limit})."
                    )
                else:
                    status = "PASS"
            else:
                status = "NOT_APPLICABLE"
        else:
            overflow_regions = [r for r in counted_regions if r.page > limit]
            if last_counted_page > limit:
                status = "FAIL"
                overflow_kinds = sorted({r.region_kind for r in overflow_regions})
                failure_reasons.append(
                    f"Hard physical page limit exceeded for {policy.policy_id}: last counted region on page "
                    f"{last_counted_page} (fill {last_page_fill:.0%}) > limit {limit}p; "
                    f"overflow region kinds={overflow_kinds} ({len(overflow_regions)} blocks)."
                )
            elif last_counted_page == 0:
                status = "UNKNOWN"
                failure_reasons.append("Could not identify counted main-body regions in compiled PDF.")
            else:
                status = "PASS"
                if last_counted_page == limit and last_page_fill > 0.96:
                    warnings.append(
                        f"Main body sits at {last_page_fill:.0%} of page {limit}; minimal safety margin against reflow."
                    )

        return PageBudgetReport(
            pdf_sha256=pdf_hash,
            policy_id=policy.policy_id if policy else "unknown",
            status=status,
            total_pages=total_pages,
            layout_columns=layout,
            main_page_limit=limit,
            last_counted_physical_page=last_counted_page,
            last_counted_page_fill_frac=last_page_fill,
            overflow_pages=max(0, last_counted_page - limit) if (limit is not None and last_counted_page > limit) else 0,
            overflow_regions=overflow_regions,
            column_inches_total=col_inches_total,
            page_equivalent_total=page_equiv,
            region_page_equivalents=region_equivs,
            counted_pages=counted_pages,
            mandatory_statement_pages=mandatory_pages,
            reference_pages=ref_pages,
            appendix_pages=app_pages,
            mixed_boundary_pages=sorted(set(mixed_boundary_pages)),
            unextractable_text_pages=unextractable_pages,
            bookmark_count=len(toc),
            regions=regions,
            failure_reasons=failure_reasons,
            warnings=warnings,
        )
    finally:
        doc.close()


def verify_space_transaction(
    tx: SpaceTransaction,
    before: PageBudgetReport,
    after: PageBudgetReport,
) -> SpaceTransaction:
    """Reconcile a SpaceTransaction against actual compiled before/after PDF page budgets."""
    delta = round(after.page_equivalent_total - before.page_equivalent_total, 3)
    boundary_ok = after.status in {"PASS", "NOT_APPLICABLE"}
    new_status: Literal["PROPOSED", "COMPILED_PASS", "BUDGET_REGRESSION", "ROLLED_BACK"] = (
        "COMPILED_PASS" if boundary_ok else "BUDGET_REGRESSION"
    )
    return tx.model_copy(
        update={
            "compiled_cost_delta_pages": delta,
            "boundary_check_passed": boundary_ok,
            "status": new_status,
        }
    )
