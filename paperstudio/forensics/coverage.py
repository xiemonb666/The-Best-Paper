"""Heterogeneous PDF forensic reader: Font-CMap silent math-erasure detection, multi-engine verification,
and bookmark-aware References-vs-Appendix boundary segmentation (v12.0 §3.2, §3.3, §3.7)."""

from __future__ import annotations

import collections
import re
import shutil
import subprocess
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.models import Schema

PageExtractionState = Literal[
    "OK",
    "MISSING_SOURCE",
    "BLANK",
    "PARSE_FAILED",
    "CONFIRMED_ABSENT",
    "INDETERMINATE",
]

_MATH_FONT_TOKENS = (
    "CMEX",
    "CMSY",
    "CMMI",
    "CMMIB",
    "MSBM",
    "MSAM",
    "EUFM",
    "LMMATH",
    "TXEX",
    "TXSY",
    "PXEX",
    "PXSY",
    "STIX",
    "MTEX",
    "MTSY",
    "MATH",
    "SYMBOL",
)
_OPERATOR_FONT_TOKENS = ("CMEX", "CMSY", "TXEX", "TXSY", "PXEX", "PXSY", "MTEX", "MTSY", "LMMATHEXT")
_MATH_UNICODE_OPS = ("∫", "∑", "∏", "√")

# Raw Type-1 CMEX10/CMSY10 fallback corruption fingerprints when /ToUnicode is absent:
# CMEX10 0x52='R' (text \int), 0x5A='Z' (display \int), 0x50='P' (text \sum), 0x58='X' (display \sum),
# 0x70='p'/0x71='q' (\sqrt); CMSY10 0x6B='k' (\|), 0x3E='>' (\top), '6=' (\neq)
_CMEX_INTEGRAL_RZ_RE = re.compile(r"(?:^|\s)[RZ]\s*(?:[0-9∞\-\+\[\]a-zA-Z]{1,6}\s+){0,3}.{0,40}\bd[txyzuvs]\b")
_CMEX_SUM_PX_RE = re.compile(r"(?:^|\s)[PX]\s*[a-zA-Z][^\n]{0,12}=\s*[01]")
_CMSY_NORM_K_RE = re.compile(r"\bk[a-zA-Z](?:\([^)]{1,8}\))?k\b")
_CMSY_NEQ_RE = re.compile(r"\b6=")
_VALID_TOUNICODE_REF_RE = re.compile(r"/ToUnicode\s+(\d+)\s+\d+\s+R")


def _font_has_valid_tounicode(doc, xref: int) -> bool:
    """Return True iff the font object carries a real, non-null /ToUnicode stream/object.

    Rejects both missing /ToUnicode keys AND `/ToUnicode null` (which breaks both PyMuPDF and pypdf!).
    """
    obj = doc.xref_object(xref) or ""
    if "/ToUnicode" not in obj:
        return False
    if re.search(r"/ToUnicode\s+null\b", obj):
        return False
    m = _VALID_TOUNICODE_REF_RE.search(obj)
    if m:
        target_xref = int(m.group(1))
        try:
            target_obj = (doc.xref_object(target_xref) or "").strip()
            if not target_obj or target_obj.lower() == "null":
                return False
            stream = doc.xref_stream(target_xref)
            if not stream or not stream.strip():
                return False
            # E12: Verify genuine CMap operators rather than arbitrary non-empty garbage bytes!
            low = stream.lower()
            return (
                (b"begincmap" in low and b"endcmap" in low)
                or b"beginbfchar" in low
                or b"beginbfrange" in low
            )
        except Exception:
            return False
    return True


class FontCMapFinding(Schema):
    font_name: str
    font_type: str
    xref: int
    is_math_font: bool
    is_operator_font: bool
    has_tounicode_cmap: bool
    pages: list[int] = Field(default_factory=list)


class EngineTextSummary(Schema):
    engine: Literal["pymupdf", "pypdf", "poppler_pdftotext"]
    available: bool = True
    extracted_chars: int = 0
    operator_counts: dict[str, int] = Field(default_factory=dict)
    appendix_operator_counts: dict[str, int] = Field(default_factory=dict)
    error: str = ""


class PageForensicRecord(Schema):
    page_id: str
    page: int
    printed_label: str
    state: PageExtractionState
    failure_reason: str = ""
    render_digest: str = ""
    ink_ratio: float = 0.0
    layout_columns: Literal["single", "double", "mixed", "unknown"] = "unknown"
    char_count: int = 0
    word_count: int = 0
    has_line_numbers: bool = False
    zone: Literal["main", "mandatory_statement", "references", "appendix", "shared_boundary", "unknown"] = "unknown"
    shared_zones: list[str] = Field(default_factory=list)
    math_fonts_present: list[str] = Field(default_factory=list)
    math_fonts_missing_tounicode: list[str] = Field(default_factory=list)
    operator_counts: dict[str, int] = Field(default_factory=dict)
    raw_type1_corruption_signals: list[str] = Field(default_factory=list)
    math_text_layer_trusted: bool = True
    bookmark_titles: list[str] = Field(default_factory=list)


class DocumentForensicReport(Schema):
    schema_version: str = "12.0"
    file_path: str
    pdf_sha256: str
    physical_pages: int
    main_page_range: tuple[int, int] | None = None
    references_page_range: tuple[int, int] | None = None
    appendix_page_range: tuple[int, int] | None = None
    shared_boundary_pages: list[int] = Field(default_factory=list)
    engines: list[EngineTextSummary] = Field(default_factory=list)
    font_cmap_findings: list[FontCMapFinding] = Field(default_factory=list)
    math_fonts_without_tounicode: list[str] = Field(default_factory=list)
    operator_fonts_without_tounicode: list[str] = Field(default_factory=list)
    silent_math_erasure_suspected: bool = False
    ghost_xobject_text_leak_suspected: bool = False
    ghost_xobject_pages: list[int] = Field(default_factory=list)
    math_text_layer_trusted: bool = True
    eligible_for_exact_math_symbol_stats: bool = True
    untrusted_reasons: list[str] = Field(default_factory=list)
    pages: list[PageForensicRecord] = Field(default_factory=list)


def _is_math_font(basefont: str) -> tuple[bool, bool]:
    up = (basefont or "").upper()
    is_math = any(tok in up for tok in _MATH_FONT_TOKENS)
    is_op = any(tok in up for tok in _OPERATOR_FONT_TOKENS)
    return is_math, is_op


def _detect_columns(page) -> Literal["single", "double", "mixed", "unknown"]:
    pw = float(page.rect.width) or 612.0
    ph = float(page.rect.height) or 792.0
    left_blocks = 0
    right_blocks = 0
    wide_blocks = 0
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        x0, y0, x1, y1 = blk.get("bbox", [0, 0, 0, 0])
        if y0 < ph * 0.08 or y1 > ph * 0.92:
            continue
        w = x1 - x0
        if w < pw * 0.14:
            continue
        if w > pw * 0.56:
            wide_blocks += 1
        elif x1 < pw * 0.52:
            left_blocks += 1
        elif x0 > pw * 0.48:
            right_blocks += 1
    if left_blocks >= 2 and right_blocks >= 2:
        return "mixed" if wide_blocks >= 2 else "double"
    if wide_blocks >= 1 or (left_blocks + right_blocks) >= 1:
        return "single"
    return "unknown"


def _page_has_line_numbers(page) -> bool:
    pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
    nums: set[int] = set()
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
            bb = ln.get("bbox", [0, 0, 0, 0])
            if not txt or bb[1] < ph * 0.05 or bb[3] > ph * 0.95:
                continue
            in_margin = (
                bb[0] < pw * 0.14
                or bb[2] > pw * 0.86
                or (pw * 0.44 <= bb[0] and bb[2] <= pw * 0.56)
            )
            if in_margin and re.fullmatch(r"\d{1,4}", txt):
                nums.add(int(txt))
    if len(nums) < 10:
        return False
    ordered = sorted(nums)
    return sum(1 for a, b in zip(ordered, ordered[1:]) if b - a == 1) >= 8


def _looks_like_bibliography_page(text: str) -> bool:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) < 5:
        return False
    year_hits = len(re.findall(r"\b(?:19|20)\d{2}\b", text))
    bib_markers = len(
        re.findall(
            r"\b(?:pp\.|vol\.|proceedings|arxiv|conference|journal|workshop|icml|neurips|iclr|cvpr|jmlr|et al\.)\b",
            text,
            re.I,
        )
    )
    # Non-bib prose indicators: theorem/proof/table/algorithm/numbered equations
    non_bib_strong = len(
        re.findall(
            r"^(?:Theorem|Lemma|Proposition|Corollary|Proof\.|Algorithm\s+\d|Figure\s+[A-Z]?\d|Table\s+[A-Z]?\d|Appendix\b)",
            text,
            re.M,
        )
    )
    if non_bib_strong >= 2 and bib_markers < 6:
        return False
    return (year_hits >= 8 and bib_markers >= 4) or (bib_markers >= 8)


def _segment_document_zones(
    page_texts: list[str],
    bookmarks_by_page: dict[int, list[tuple[int, str]]],
) -> tuple[list[tuple[str, list[str]]], tuple[int, int] | None, tuple[int, int] | None, tuple[int, int] | None]:
    """Bookmark-aware + layout-aware segmentation preventing References from swallowing Appendices (fixes A01/A02 bug)."""
    n = len(page_texts)
    ref_start: int | None = None
    app_start: int | None = None

    ref_head_re = re.compile(r"^\s*(?:\d+\.?\s*)?(?:references|bibliography)\s*$", re.I | re.M)
    app_head_re = re.compile(
        r"^\s*(?:appendix(?:\s+[A-Z0-9])?|appendices|supplementary\s+material|technical\s+appendix|"
        r"A(?:\.\s+|\s+)[A-Z][A-Za-z0-9 ,:\-–—'/()]{3,90})\s*$",
        re.I | re.M,
    )
    mandatory_re = re.compile(
        r"^\s*(?:impact\s+statement|broader\s+impact|ai\s+disclosure(?:\s+statement)?|ethics\s+statement|"
        r"reproducibility\s+statement)\s*$",
        re.I | re.M,
    )

    # 1. Detect References start (via heading or top-level bookmark)
    for idx in range(n):
        pno = idx + 1
        bms = bookmarks_by_page.get(pno, [])
        if any(lvl <= 2 and re.fullmatch(r"(?:\d+\.?\s*)?(?:references|bibliography)", t.strip(), re.I) for lvl, t in bms):
            ref_start = pno
            break
        if ref_head_re.search(page_texts[idx]):
            ref_start = pno
            break

    # 2. Detect Appendix start using THREE independent signals (explicit heading, post-Ref top-level bookmark, bib-to-prose transition!)
    search_from = ref_start or 1
    for pno in range(search_from, n + 1):
        txt = page_texts[pno - 1]
        bms = bookmarks_by_page.get(pno, [])
        # Signal A: Explicit appendix heading in text or bookmark
        if any(
            lvl <= 2 and re.match(r"^(?:appendix|appendices|supplementary|A(?:\.\s+|\s+)[A-Z])", t.strip(), re.I)
            for lvl, t in bms
        ):
            app_start = pno
            break
        # Signal B: Any non-reference top-level bookmark strictly AFTER References started!
        # (Fixes AlphaEdit A02 where Appendix starts at p.15 with top-level bookmark "Experimental Setup"!)
        if ref_start is not None and pno > ref_start:
            non_ref_top = [
                t for lvl, t in bms
                if lvl == 1
                and not re.match(
                    r"^(?:references|bibliography|impact\s+statement|ethics|acknowledg|reproducibility|ai\s+disclosure)",
                    t.strip(),
                    re.I,
                )
            ]
            if non_ref_top and not _looks_like_bibliography_page(txt):
                app_start = pno
                break
        # Signal C: Explicit heading in page text
        if ref_start is not None and pno >= ref_start:
            if pno == ref_start:
                # Only treat as mixed boundary if appendix heading appears AFTER references heading
                m_ref = ref_head_re.search(txt)
                tail = txt[m_ref.end() :] if m_ref else ""
                if app_head_re.search(tail):
                    app_start = pno
                    break
            elif app_head_re.search(txt) and not _looks_like_bibliography_page(txt):
                app_start = pno
                break
        # Signal D: Clear end of bibliography into theorem/proof/figure/section body (>1 page after ref_start)
        if ref_start is not None and pno >= ref_start + 2 and not _looks_like_bibliography_page(txt):
            # Confirm previous page was bibliography-like and current page has substantive non-bib structure
            if _looks_like_bibliography_page(page_texts[pno - 2]) and re.search(
                r"^(?:Theorem|Lemma|Proposition|Algorithm|Table|Figure|[A-Z]\.\d+\s+[A-Z]|\d+\s+[A-Z][a-z]+)",
                txt,
                re.M,
            ):
                app_start = pno
                break

    zones: list[tuple[str, list[str]]] = []
    for pno in range(1, n + 1):
        txt = page_texts[pno - 1]
        active: list[str] = []
        if app_start is not None and pno >= app_start:
            if ref_start is not None and pno == ref_start:
                active.extend(["references", "appendix"])
            else:
                active.append("appendix")
        elif ref_start is not None and pno >= ref_start:
            if pno == ref_start and mandatory_re.search(txt):
                active.extend(["mandatory_statement", "references"])
            else:
                active.append("references")
        else:
            if mandatory_re.search(txt) and ref_start is not None and pno >= ref_start - 1:
                active.extend(["main", "mandatory_statement"])
            else:
                active.append("main")
        primary = "shared_boundary" if len(active) > 1 else active[0]
        zones.append((primary, active))

    main_pages = [i + 1 for i, (_, act) in enumerate(zones) if "main" in act]
    ref_pages = [i + 1 for i, (_, act) in enumerate(zones) if "references" in act]
    app_pages = [i + 1 for i, (_, act) in enumerate(zones) if "appendix" in act]
    return (
        zones,
        (min(main_pages), max(main_pages)) if main_pages else None,
        (min(ref_pages), max(ref_pages)) if ref_pages else None,
        (min(app_pages), max(app_pages)) if app_pages else None,
    )


def _run_pypdf_check(pdf_path: Path, appendix_start: int | None) -> EngineTextSummary:
    try:
        from pypdf import PdfReader
    except Exception as exc:
        return EngineTextSummary(engine="pypdf", available=False, error=str(exc))
    try:
        reader = PdfReader(str(pdf_path))
        full_parts: list[str] = []
        app_parts: list[str] = []
        for idx, page in enumerate(reader.pages):
            txt = page.extract_text() or ""
            full_parts.append(txt)
            if appendix_start is not None and (idx + 1) >= appendix_start:
                app_parts.append(txt)
        full_txt = "\n".join(full_parts)
        app_txt = "\n".join(app_parts)
        c_full = collections.Counter(full_txt)
        c_app = collections.Counter(app_txt)
        return EngineTextSummary(
            engine="pypdf",
            available=True,
            extracted_chars=len(full_txt),
            operator_counts={k: c_full[k] for k in _MATH_UNICODE_OPS},
            appendix_operator_counts={k: c_app[k] for k in _MATH_UNICODE_OPS},
        )
    except Exception as exc:
        return EngineTextSummary(engine="pypdf", available=True, error=str(exc))


def _run_poppler_check(pdf_path: Path, appendix_start: int | None) -> EngineTextSummary:
    exe = shutil.which("pdftotext")
    if not exe:
        return EngineTextSummary(
            engine="poppler_pdftotext",
            available=False,
            error="pdftotext binary not found on PATH",
        )
    try:
        full_txt = subprocess.check_output(
            [exe, "-layout", "-enc", "UTF-8", str(pdf_path), "-"],
            stderr=subprocess.DEVNULL,
            timeout=30,
        ).decode("utf-8", errors="replace")
        c_full = collections.Counter(full_txt)
        app_counts: dict[str, int] = {}
        if appendix_start is not None:
            app_txt = subprocess.check_output(
                [exe, "-f", str(appendix_start), "-layout", "-enc", "UTF-8", str(pdf_path), "-"],
                stderr=subprocess.DEVNULL,
                timeout=30,
            ).decode("utf-8", errors="replace")
            c_app = collections.Counter(app_txt)
            app_counts = {k: c_app[k] for k in _MATH_UNICODE_OPS}
        return EngineTextSummary(
            engine="poppler_pdftotext",
            available=True,
            extracted_chars=len(full_txt),
            operator_counts={k: c_full[k] for k in _MATH_UNICODE_OPS},
            appendix_operator_counts=app_counts,
        )
    except Exception as exc:
        return EngineTextSummary(engine="poppler_pdftotext", available=True, error=str(exc))


def audit_pdf_forensics(
    pdf_path: str | Path,
    *,
    run_secondary_engines: bool = True,
) -> DocumentForensicReport:
    """Perform full heterogeneous PDF forensics: per-page state, font CMap audit, multi-engine check & zone segmentation."""
    path = Path(pdf_path)
    if not path.is_file():
        return DocumentForensicReport(
            file_path=str(path),
            pdf_sha256="",
            physical_pages=0,
            math_text_layer_trusted=False,
            eligible_for_exact_math_symbol_stats=False,
            untrusted_reasons=["Source PDF file missing."],
        )

    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()

    fitz = require_pymupdf()

    font_map: dict[tuple[int, str], FontCMapFinding] = {}
    page_texts: list[str] = []
    bookmarks_by_page: dict[int, list[tuple[int, str]]] = {}

    with fitz.open(str(path)) as doc:
        n_pages = len(doc)
        for lvl, title, pno in doc.get_toc(simple=True):
            if 1 <= pno <= n_pages:
                bookmarks_by_page.setdefault(pno, []).append((int(lvl), str(title)))

        for idx in range(n_pages):
            page_texts.append(doc[idx].get_text("text") or "")

        zones, main_rng, ref_rng, app_rng = _segment_document_zones(page_texts, bookmarks_by_page)
        app_start = app_rng[0] if app_rng else None

        page_records: list[PageForensicRecord] = []
        fitz_full_ops = collections.Counter()
        fitz_app_ops = collections.Counter()
        total_fitz_chars = 0

        for idx in range(n_pages):
            page = doc[idx]
            pno = idx + 1
            txt = page_texts[idx]
            total_fitz_chars += len(txt)
            lbl = (page.get_label() or "").strip() or str(pno)
            pix = page.get_pixmap(dpi=36, colorspace=fitz.csGRAY, alpha=False)
            samples = pix.samples
            render_hash = sha256(samples).hexdigest()
            ink_ratio = round(sum(1 for b in samples if b < 250) / max(1, len(samples)), 5)

            page_math_fonts: list[str] = []
            page_missing_tu: list[str] = []
            for f in page.get_fonts(full=True):
                xref, _ext, ftype, basefont = int(f[0]), f[1], str(f[2]), str(f[3])
                is_math, is_op = _is_math_font(basefont)
                has_tu = _font_has_valid_tounicode(doc, xref)
                key = (xref, basefont)
                if key not in font_map:
                    font_map[key] = FontCMapFinding(
                        font_name=basefont,
                        font_type=ftype,
                        xref=xref,
                        is_math_font=is_math,
                        is_operator_font=is_op,
                        has_tounicode_cmap=has_tu,
                        pages=[pno],
                    )
                elif pno not in font_map[key].pages:
                    font_map[key].pages.append(pno)
                if is_math:
                    if basefont not in page_math_fonts:
                        page_math_fonts.append(basefont)
                    if not has_tu and basefont not in page_missing_tu:
                        page_missing_tu.append(basefont)

            p_ops = {k: txt.count(k) for k in _MATH_UNICODE_OPS}
            for k, v in p_ops.items():
                fitz_full_ops[k] += v
                if app_start is not None and pno >= app_start:
                    fitz_app_ops[k] += v

            # Detect raw Type-1 glyph corruption markers when math fonts lack /ToUnicode
            corrupt_signals: list[str] = []
            if page_missing_tu:
                if _CMEX_INTEGRAL_RZ_RE.search(txt):
                    corrupt_signals.append("CMEX10_INTEGRAL_MAPPED_TO_R_OR_Z")
                if _CMEX_SUM_PX_RE.search(txt):
                    corrupt_signals.append("CMEX10_SUM_MAPPED_TO_P_OR_X")
                if _CMSY_NORM_K_RE.search(txt):
                    corrupt_signals.append("CMSY10_NORM_MAPPED_TO_K")
                if _CMSY_NEQ_RE.search(txt):
                    corrupt_signals.append("CMSY10_NEQ_MAPPED_TO_6EQ")

            if ink_ratio < 0.0004 and not txt.strip():
                state: PageExtractionState = "BLANK"
                fail_reason = "Page appears visually blank with zero extracted text."
            elif ink_ratio >= 0.004 and len(txt.strip()) < 15:
                state = "PARSE_FAILED"
                fail_reason = "Visual ink present (likely scanned/image-only page) with near-zero text layer."
            else:
                state = "OK"
                fail_reason = ""

            page_op_missing = any(_is_math_font(fn)[1] for fn in page_missing_tu)
            page_math_trusted = (not page_op_missing) and (not corrupt_signals) and (state == "OK")
            z_primary, z_shared = zones[idx]

            page_records.append(
                PageForensicRecord(
                    page_id=f"{digest[:12]}:p{pno:03d}",
                    page=pno,
                    printed_label=lbl,
                    state=state,
                    failure_reason=fail_reason,
                    render_digest=render_hash,
                    ink_ratio=ink_ratio,
                    layout_columns=_detect_columns(page),
                    char_count=len(txt),
                    word_count=len(txt.split()),
                    has_line_numbers=_page_has_line_numbers(page),
                    zone=z_primary,  # type: ignore[arg-type]
                    shared_zones=z_shared,
                    math_fonts_present=page_math_fonts,
                    math_fonts_missing_tounicode=page_missing_tu,
                    operator_counts=p_ops,
                    raw_type1_corruption_signals=corrupt_signals,
                    math_text_layer_trusted=page_math_trusted,
                    bookmark_titles=[t for _, t in bookmarks_by_page.get(pno, [])],
                )
            )

    engines: list[EngineTextSummary] = [
        EngineTextSummary(
            engine="pymupdf",
            available=True,
            extracted_chars=total_fitz_chars,
            operator_counts={k: fitz_full_ops[k] for k in _MATH_UNICODE_OPS},
            appendix_operator_counts={k: fitz_app_ops[k] for k in _MATH_UNICODE_OPS},
        )
    ]
    if run_secondary_engines:
        engines.append(_run_pypdf_check(path, app_start))
        engines.append(_run_poppler_check(path, app_start))

    all_fonts = sorted(font_map.values(), key=lambda x: (not x.is_operator_font, not x.is_math_font, x.font_name))
    missing_math_fonts = sorted({f.font_name for f in all_fonts if f.is_math_font and not f.has_tounicode_cmap})
    missing_op_fonts = sorted({f.font_name for f in all_fonts if f.is_operator_font and not f.has_tounicode_cmap})

    untrusted_reasons: list[str] = []
    fitz_op_total = sum(fitz_full_ops.values())
    if missing_op_fonts:
        untrusted_reasons.append(
            f"Math operator font(s) lack /ToUnicode CMap ({', '.join(missing_op_fonts[:6])}); "
            f"Unicode operator sum={fitz_op_total} cannot be treated as true operator count."
        )
    if any(p.raw_type1_corruption_signals for p in page_records):
        sig_pages = [p.page for p in page_records if p.raw_type1_corruption_signals]
        untrusted_reasons.append(
            f"Raw Type-1 glyph corruption markers detected on page(s) {sig_pages[:8]}."
        )
    if any(p.state == "PARSE_FAILED" for p in page_records):
        fail_pages = [p.page for p in page_records if p.state == "PARSE_FAILED"]
        untrusted_reasons.append(f"Image-only/unextractable text on page(s) {fail_pages[:8]}.")
    # Check inter-engine operator discrepancy when both PyMuPDF and pypdf/poppler succeeded
    for eng in engines[1:]:
        if eng.available and not eng.error:
            eng_total = sum(eng.operator_counts.values())
            if abs(eng_total - fitz_op_total) >= max(5, int(0.25 * max(fitz_op_total, eng_total, 1))):
                untrusted_reasons.append(
                    f"Cross-engine operator divergence: pymupdf={fitz_op_total} vs {eng.engine}={eng_total}."
                )

    # Check M1 unredacted full-page ghost XObjects AND E07 invisible text-rendering mode (3 Tr / opacity==0)!
    ghost_pages: list[int] = []
    invisible_text_pages: list[int] = []
    with fitz.open(str(path)) as gdoc:
        for idx in range(len(gdoc)):
            try:
                has_invis = False
                for span in gdoc[idx].get_texttrace():
                    if span.get("type") == 3 or float(span.get("opacity", 1.0)) == 0.0:
                        s_txt = "".join(chr(c[0]) for c in span.get("chars", []) if c and c[0] > 0).strip()
                        if s_txt:
                            has_invis = True
                            break
                if has_invis:
                    invisible_text_pages.append(idx + 1)
                    if (idx + 1) not in ghost_pages:
                        ghost_pages.append(idx + 1)
            except Exception:
                pass
    if run_secondary_engines:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            for idx in range(min(len(reader.pages), len(page_records))):
                pypdf_txt = reader.pages[idx].extract_text() or ""
                fitz_len = page_records[idx].char_count
                # If unclipped pypdf extracts >= 1.55x more chars AND >= 1,400 excess chars on a page, flag ghost XObject leak!
                if len(pypdf_txt) >= max(fitz_len + 1400, int(fitz_len * 1.55)) and fitz_len >= 400:
                    if (idx + 1) not in ghost_pages:
                        ghost_pages.append(idx + 1)
        except Exception:
            pass
    ghost_pages.sort()
    if invisible_text_pages:
        untrusted_reasons.append(
            f"Invisible PDF text (mode 3 Tr or opacity=0) detected on page(s) {invisible_text_pages[:10]}."
        )
    if ghost_pages:
        untrusted_reasons.append(
            f"Unredacted ghost/invisible Form XObject text leak detected on page(s) {ghost_pages[:10]}."
        )

    silent_erasure = bool(missing_op_fonts) and (
        fitz_op_total == 0 or any(p.raw_type1_corruption_signals for p in page_records)
    )
    math_trusted = not bool(missing_op_fonts) and not any(p.raw_type1_corruption_signals for p in page_records)
    shared_pages = [p.page for p in page_records if p.zone == "shared_boundary"]

    return DocumentForensicReport(
        file_path=str(path.resolve()),
        pdf_sha256=digest,
        physical_pages=n_pages,
        main_page_range=main_rng,
        references_page_range=ref_rng,
        appendix_page_range=app_rng,
        shared_boundary_pages=shared_pages,
        engines=engines,
        font_cmap_findings=all_fonts,
        math_fonts_without_tounicode=missing_math_fonts,
        operator_fonts_without_tounicode=missing_op_fonts,
        silent_math_erasure_suspected=silent_erasure,
        ghost_xobject_text_leak_suspected=bool(ghost_pages),
        ghost_xobject_pages=ghost_pages,
        math_text_layer_trusted=math_trusted,
        eligible_for_exact_math_symbol_stats=math_trusted and not any(p.state == "PARSE_FAILED" for p in page_records),
        untrusted_reasons=untrusted_reasons,
        pages=page_records,
    )


def scan_corpus_math_cmap_contamination(pdf_paths: list[Path]) -> dict:
    """Audit a corpus directory for Type-1 math CMap contamination and References-swallowing-Appendix errors."""
    total = 0
    missing_any_math_tu = 0
    missing_op_tu = 0
    zero_ops_with_op_font = 0
    exact_math_eligible = 0
    per_file: list[dict] = []

    for p in sorted(pdf_paths):
        if not p.is_file():
            continue
        total += 1
        rep = audit_pdf_forensics(p, run_secondary_engines=False)
        fitz_ops = rep.engines[0].operator_counts if rep.engines else {}
        if rep.math_fonts_without_tounicode:
            missing_any_math_tu += 1
        if rep.operator_fonts_without_tounicode:
            missing_op_tu += 1
            if sum(fitz_ops.values()) == 0:
                zero_ops_with_op_font += 1
        if rep.eligible_for_exact_math_symbol_stats:
            exact_math_eligible += 1
        per_file.append(
            {
                "file": p.name,
                "sha256": rep.pdf_sha256,
                "physical_pages": rep.physical_pages,
                "main_page_range": rep.main_page_range,
                "references_page_range": rep.references_page_range,
                "appendix_page_range": rep.appendix_page_range,
                "fitz_operators": fitz_ops,
                "missing_math_tounicode_n": len(rep.math_fonts_without_tounicode),
                "missing_op_tounicode_n": len(rep.operator_fonts_without_tounicode),
                "silent_math_erasure_suspected": rep.silent_math_erasure_suspected,
                "eligible_for_exact_math_symbol_stats": rep.eligible_for_exact_math_symbol_stats,
            }
        )

    return {
        "schema_version": "12.0",
        "total_pdfs_audited": total,
        "pdfs_with_math_font_missing_tounicode": missing_any_math_tu,
        "pdfs_with_operator_font_missing_tounicode": missing_op_tu,
        "pdfs_with_zero_unicode_ops_despite_operator_font": zero_ops_with_op_font,
        "pdfs_eligible_for_exact_math_symbol_stats": exact_math_eligible,
        "contamination_rate_any_math_cmap": round(missing_any_math_tu / max(1, total), 4),
        "silent_zero_op_rate": round(zero_ops_with_op_font / max(1, total), 4),
        "records": per_file,
    }
