"""Compiled-PDF visual typography, compile-log warnings, and anti-cheating layout audit (v11.0)."""

from __future__ import annotations

import re
import statistics
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from paperstudio.models import Schema

from .page_budget import (
    _APPENDIX_HEAD_RE,
    _BIB_ENTRY_START_RE,
    _LETTER_SEC_HEAD_RE,
    _REF_HEAD_RE,
    _STANDALONE_LETTER_RE,
    _bookmark_zone_hints,
    _reading_order_blocks,
)
from .policy import VenuePolicy

_OVERFULL_HBOX_RE = re.compile(r"Overfull \\hbox \(([0-9.]+)pt too wide\)")
_OVERFULL_VBOX_RE = re.compile(r"Overfull \\vbox \(([0-9.]+)pt too high\)")
_UNDERFULL_VBOX_RE = re.compile(r"Underfull\s+\\vbox\s*\(badness\s+10000\)", re.I)
_URL_COLLISION_RE = re.compile(r"\bURL(?:\\url\s*\{)?https?://", re.I)
_SMALL_BIB_RE = re.compile(
    r"\\(?:small|footnotesize|scriptsize|tiny)\b\s*"
    r"(?:\\bibliographystyle\s*\{[^{}]*\}\s*)?"
    r"(?:\\(?:bibliography|printbibliography)\b|\\begin\s*\{thebibliography\})"
    r"|\\begin\s*\{thebibliography\}\s*\{[^{}]*\}\s*\\(?:small|footnotesize|scriptsize|tiny)\b"
    r"|\\(?:renewcommand|def)\s*\{?\\bibfont\}?\s*\{\s*\\(?:small|footnotesize|scriptsize|tiny)\b"
)
_UNDEF_REF_RE = re.compile(r"LaTeX Warning: Reference `([^']+)' on page \d+ undefined")
_UNDEF_CITE_RE = re.compile(r"LaTeX Warning: Citation `([^']+)' on page \d+ undefined")
_MULTI_LABEL_RE = re.compile(r"LaTeX Warning: Label `([^']+)' multiply defined")
_NEG_VSPACE_RE = re.compile(r"\\vspace\*?\s*\{\s*-\s*([0-9.]+)\s*(pt|mm|cm|in|em|ex)\s*\}", re.I)
_BASESTRETCH_RE = re.compile(r"\\renewcommand\s*\{\\baselinestretch\}\s*\{([0-9.]+)\}")
_LINESPREAD_RE = re.compile(r"\\linespread\s*\{([0-9.]+)\}")
_TINY_BODY_GROUP_RE = re.compile(r"\{\s*\\(?:tiny|scriptsize|footnotesize)\b[^{}]{350,}\}", re.I)
_TINY_BODY_PARA_RE = re.compile(r"(?:^|\n\n)\s*\\(?:tiny|scriptsize|footnotesize)\b[^\n]{150,}", re.I)


class TypographyIssue(Schema):
    code: str
    severity: Literal["BLOCK", "WARN"]
    location: str
    message: str
    evidence: str = ""


class TypographyAuditReport(Schema):
    status: Literal["PASS", "FAIL", "UNKNOWN"]
    issues: list[TypographyIssue] = Field(default_factory=list)
    median_body_font_pt: float | None = None
    max_overfull_hbox_pt: float = 0.0
    undefined_references: list[str] = Field(default_factory=list)
    undefined_citations: list[str] = Field(default_factory=list)
    margin_bleed_pages: list[int] = Field(default_factory=list)
    submission_line_numbers_detected: bool | None = None
    official_template_detected: bool | None = None

    @property
    def blocking_count(self) -> int:
        return sum(1 for i in self.issues if i.severity == "BLOCK")


def _text_blocks(page) -> list[dict]:
    # Keep the normal text clipping flags. flags=0 also exposes the off-crop
    # source of a Form XObject to the typography and bibliography checks.
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    return [b for b in page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"] if b["type"] == 0]


def _pages_with_references(doc) -> Iterator[tuple[Any, list[dict], list[dict], bool]]:
    """Track bibliography text through continuation pages and mixed-page boundaries."""
    toc = doc.get_toc()
    hints = _bookmark_zone_hints(toc)
    in_refs = False
    for page_no, page in enumerate(doc, 1):
        blocks = _text_blocks(page)
        ordered = _reading_order_blocks(blocks, page.rect.width, "double")
        lines = [
            (line, "".join(sp["text"] for sp in line["spans"]).strip())
            for block in ordered for line in block["lines"]
        ]
        hint = hints.get(page_no)
        if hint == "REFERENCES":
            # A bookmark can point halfway down a page of main prose.
            in_refs = not any(_REF_HEAD_RE.fullmatch(text) for _, text in lines)
        elif hint:
            in_refs = False
        refs = []
        prev_letter = False
        for line, text in lines:
            if _REF_HEAD_RE.fullmatch(text):
                if not in_refs:
                    # Some outlines omit the unnumbered References heading.
                    hints = _bookmark_zone_hints(toc, first_ref_page=page_no)
                in_refs = True
            elif in_refs:
                styled = any(sp.get("flags", 0) & 16 or sp["size"] >= 11 for sp in line["spans"])
                # Uppercase initials such as "N. C.," and "G. O." are common
                # wrapped bibliography lines, even in the middle of a page.
                lettered = (_LETTER_SEC_HEAD_RE.fullmatch(text) and not _BIB_ENTRY_START_RE.match(text)
                            and not re.fullmatch(r"(?:[A-Z]\.\s*)+[,;]?", text))
                if _APPENDIX_HEAD_RE.fullmatch(text) or (
                    (lettered or prev_letter) and (styled or (text.isupper() and re.search(r"[A-Z]{3}", text)))
                ):
                    in_refs = False
                elif text and not text.isdigit():
                    refs.append(line)
            prev_letter = bool(_STANDALONE_LETTER_RE.fullmatch(text) and not text.endswith("."))
        yield page, blocks, refs, in_refs


def _url_collision(location: str, evidence: str) -> TypographyIssue:
    return TypographyIssue(
        code="URL_SPACING_COLLISION", severity="WARN", location=location,
        message="Add a space between the URL label and the web address.", evidence=evidence,
    )


def _detect_submission_line_numbers(
    doc, *, issues: list[TypographyIssue] | None = None,
) -> tuple[bool, int]:
    """Check per-page ruler runs and transitions, ignoring isolated table/page numbers."""
    pages = []
    for page in doc:
        aligned: dict[tuple[int, int], list[tuple[float, int]]] = defaultdict(list)
        body_lines = 0
        pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
        for blk in _text_blocks(page):
            for ln in blk.get("lines", []):
                txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                bb = ln.get("bbox", [0, 0, 0, 0])
                if not txt or bb[1] < ph * 0.05 or bb[3] > ph * 0.94:
                    continue
                if len(txt) >= 25:
                    body_lines += 1
                # Line numbers appear in left margin, center gutter (2-col), or right margin
                in_margin = (
                    bb[0] < pw * 0.14
                    or bb[2] > pw * 0.86
                    or (pw * 0.44 <= bb[0] and bb[2] <= pw * 0.56)
                )
                if in_margin and re.fullmatch(r"\d{1,4}", txt):
                    # A ruler may be left- or right-aligned when 999 becomes 1000.
                    # Never combine different columns of figure labels and page numbers.
                    for edge in (0, 2):
                        aligned[edge, round(bb[edge])].append((bb[1], int(txt)))
        candidates = [[n for _, n in sorted(column)] for column in aligned.values()]
        pages.append((body_lines, candidates))

    total_body = sum(count for count, _ in pages)
    previous = None
    missing = []
    gaps = []
    detected = 0
    for page_no, (count, candidates) in enumerate(pages, 1):
        def score(values):
            adjacent = sum(b == a + 1 for a, b in zip(values, values[1:]))
            continues = previous is not None and values[0] == previous + 1
            return adjacent, continues, len(values)

        # Retain vertical order and duplicates so that swaps and repeats are visible.
        run = max(candidates, key=score, default=[])
        if not run or (score(run)[0] < 2 and not (count <= 2 and score(run)[1])):
            if count:
                missing.append(page_no)
            continue
        for n in run:
            if previous is not None and n != previous + 1:
                gaps.append((page_no, previous, n))
            previous = n
        detected += len(run)
    if issues is not None:
        if total_body >= 15 and (missing or detected < 15):
            issues.append(TypographyIssue(
                code="MISSING_SUBMISSION_LINE_NUMBERS",
                severity="BLOCK",
                location=f"pages {missing}" if missing else "compiled PDF",
                message="Required submission line numbers are missing or insufficient in the margins or gutter.",
            ))
        if gaps and detected >= 15:
            issues.append(TypographyIssue(
                code="SUBMISSION_LINE_NUMBER_DISCONTINUITY",
                severity="BLOCK",
                location=f"pages {sorted({p for p, _, _ in gaps})}",
                message="Submission line numbers skip or restart in the compiled PDF.",
                evidence=", ".join(f"p.{p}: {a} -> {b}" for p, a, b in gaps[:10]),
            ))
    return detected >= 15 and not missing and not gaps, total_body


def _to_pt(val: float, unit: str) -> float:
    u = unit.lower()
    if u == "pt":
        return val
    if u == "mm":
        return val * 2.8346
    if u == "cm":
        return val * 28.346
    if u == "in":
        return val * 72.0
    if u == "em":
        return val * 10.0
    if u == "ex":
        return val * 4.5
    return val


def audit_pdf_typography(
    *,
    pdf_path: str | Path | None = None,
    compile_log: str = "",
    source_texts: dict[str, str] | None = None,
    policy: VenuePolicy | None = None,
) -> TypographyAuditReport:
    """Audit real compiled PDF typography, margin bleed, compile warnings, and space-cheating hacks."""
    issues: list[TypographyIssue] = []
    undef_refs: list[str] = []
    undef_cites: list[str] = []
    max_overfull = 0.0

    # 1. LaTeX / Tectonic log checks
    if compile_log:
        for m in _OVERFULL_HBOX_RE.finditer(compile_log):
            pts = float(m.group(1))
            max_overfull = max(max_overfull, pts)
            if pts >= 18.0:
                issues.append(
                    TypographyIssue(
                        code="SEVERE_OVERFULL_HBOX",
                        severity="BLOCK",
                        location="compile_log",
                        message=f"Severe horizontal overflow ({pts:.1f}pt too wide) clips text/formula into margin.",
                        evidence=m.group(0),
                    )
                )
            elif pts >= 6.0:
                issues.append(
                    TypographyIssue(
                        code="OVERFULL_HBOX",
                        severity="WARN",
                        location="compile_log",
                        message=f"Horizontal overflow ({pts:.1f}pt too wide).",
                        evidence=m.group(0),
                    )
                )
        for m in _OVERFULL_VBOX_RE.finditer(compile_log):
            pts = float(m.group(1))
            if pts >= 18.0:
                issues.append(
                    TypographyIssue(
                        code="SEVERE_OVERFULL_VBOX",
                        severity="BLOCK",
                        location="compile_log",
                        message=f"Severe vertical overflow ({pts:.1f}pt too high).",
                        evidence=m.group(0),
                    )
                )
        if m := _UNDERFULL_VBOX_RE.search(compile_log):
            issues.append(TypographyIssue(
                code="UNDERFULL_VBOX",
                severity="WARN",
                location="compile_log",
                message="LaTeX could not fill a vertical box. Inspect the affected page for excessive white space.",
                evidence=m.group(),
            ))
        undef_refs = sorted(set(_UNDEF_REF_RE.findall(compile_log)))
        undef_cites = sorted(set(_UNDEF_CITE_RE.findall(compile_log)))
        multi_labels = sorted(set(_MULTI_LABEL_RE.findall(compile_log)))
        if undef_refs:
            issues.append(
                TypographyIssue(
                    code="UNDEFINED_LATEX_REFERENCES",
                    severity="BLOCK",
                    location="compile_log",
                    message=f"{len(undef_refs)} undefined LaTeX reference(s) rendered as '??': {', '.join(undef_refs[:8])}.",
                )
            )
        if undef_cites:
            issues.append(
                TypographyIssue(
                    code="UNDEFINED_LATEX_CITATIONS",
                    severity="BLOCK",
                    location="compile_log",
                    message=f"{len(undef_cites)} undefined citation(s) rendered as '[?]': {', '.join(undef_cites[:8])}.",
                )
            )
        if multi_labels:
            issues.append(
                TypographyIssue(
                    code="MULTIPLY_DEFINED_LABELS",
                    severity="WARN",
                    location="compile_log",
                    message=f"Multiply defined label(s): {', '.join(multi_labels[:8])}.",
                )
            )

    # 2. Source-level typography cheat detection (forbidding illegal space compression!)
    strict_venue = policy is not None and policy.main_page_limit is not None
    for rel, raw in (source_texts or {}).items():
        clean = re.sub(r"(?<!\\)%[^\n]*", "", raw)
        if m := _SMALL_BIB_RE.search(clean):
            issues.append(TypographyIssue(
                code="BIBLIOGRAPHY_FONT_SHRINK",
                severity="WARN",
                location=rel,
                message="Check that the venue template permits reducing the bibliography font.",
                evidence=m.group(),
            ))
        if m := _URL_COLLISION_RE.search(clean):
            issues.append(_url_collision(rel, m.group()))
        neg_hits = [_to_pt(float(m.group(1)), m.group(2)) for m in _NEG_VSPACE_RE.finditer(clean)]
        severe_neg = [pt for pt in neg_hits if pt >= 12.0]
        if severe_neg or len(neg_hits) >= 4:
            issues.append(
                TypographyIssue(
                    code="NEGATIVE_VSPACE_CHEAT",
                    severity="BLOCK" if (strict_venue and (max(neg_hits, default=0) >= 14.0 or len(neg_hits) >= 6)) else "WARN",
                    location=rel,
                    message=f"Detected {len(neg_hits)} negative \\vspace hacks (max -{max(neg_hits, default=0):.1f}pt).",
                )
            )
        for rx, name in ((_BASESTRETCH_RE, "baselinestretch"), (_LINESPREAD_RE, "linespread")):
            for m in rx.finditer(clean):
                factor = float(m.group(1))
                if factor < 0.94:
                    issues.append(
                        TypographyIssue(
                            code="ILLEGAL_LINE_SPACING_COMPRESSION",
                            severity="BLOCK" if strict_venue else "WARN",
                            location=rel,
                            message=f"Line spacing compressed via {name}={factor} (< 0.94), violating venue formatting rules.",
                            evidence=m.group(0),
                        )
                    )
        # Check body-prose shrinking strictly inside document body and outside floats/headers/footnotes
        doc_start = clean.find(r"\begin{document}")
        body_only = clean[doc_start + len(r"\begin{document}") :] if doc_start != -1 else clean
        no_floats = re.sub(
            r"\\begin\{(?:figure|table|algorithm|tikzpicture)\*?\}[\s\S]*?\\end\{(?:figure|table|algorithm|tikzpicture)\*?\}",
            "",
            body_only,
        )
        no_floats = re.sub(r"\\(?:footnote|caption|fancyhead|fancyfoot)\s*(?:\[[^\]]*\])?\{[^{}]*\}", "", no_floats)
        if _TINY_BODY_GROUP_RE.search(no_floats) or _TINY_BODY_PARA_RE.search(no_floats):
            issues.append(
                TypographyIssue(
                    code="BODY_FONT_SHRINK_CHEAT",
                    severity="BLOCK" if strict_venue else "WARN",
                    location=rel,
                    message="Detected large body-prose block wrapped in tiny/scriptsize/footnotesize.",
                )
            )

    # 2b. Official venue style package check (when source_texts and policy style patterns are provided)
    official_template_detected: bool | None = None
    if policy is not None and policy.style_package_patterns and source_texts:
        combined_clean = "\n".join(re.sub(r"(?<!\\)%[^\n]*", "", raw) for raw in source_texts.values())
        if r"\documentclass" in combined_clean:
            official_template_detected = any(
                re.search(pat, combined_clean, re.I) for pat in policy.style_package_patterns
            )
            if not official_template_detected:
                issues.append(
                    TypographyIssue(
                        code="NON_OFFICIAL_VENUE_TEMPLATE",
                        severity="BLOCK",
                        location="source_texts",
                        message=(
                            f"Policy '{policy.policy_id}' requires official style '{policy.template_id}', "
                            "but LaTeX source does not load it (generic article.cls lookalikes violate conference format rules)."
                        ),
                    )
                )

    # 3. Real compiled PDF geometry, font-size, line-number, and margin-bleed audit
    median_body_pt: float | None = None
    margin_bleed_pages: list[int] = []
    submission_line_numbers_detected: bool | None = None
    if pdf_path is not None and Path(pdf_path).is_file():
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore

        doc = fitz.open(str(pdf_path))
        try:
            if policy is not None and policy.requires_line_numbers:
                submission_line_numbers_detected, _ = _detect_submission_line_numbers(doc, issues=issues)
            body_sizes: list[float] = []
            for pno, (page, blocks, refs, _) in enumerate(_pages_with_references(doc)):
                pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
                # Check vector drawings bleeding within 10pt of physical page edge
                for dr in page.get_drawings():
                    r = dr.get("rect")
                    if r is None or r.width < 1.0 or r.height < 1.0:
                        continue
                    # Ignore full-page background fills
                    if r.width > pw * 0.95 and r.height > ph * 0.95:
                        continue
                    if r.x0 < 10.0 or r.x1 > pw - 10.0 or r.y0 < 10.0 or r.y1 > ph - 10.0:
                        if (pno + 1) not in margin_bleed_pages:
                            margin_bleed_pages.append(pno + 1)
                        break
                ref_sizes = [
                    round(sp["size"], 2) for line in refs for sp in line["spans"]
                    if len(sp["text"].strip()) >= 8 and sp["size"] > 4
                ]
                if ref_sizes and (median_ref := statistics.median(ref_sizes)) < 9.3:
                    issues.append(TypographyIssue(
                        code="COMPILED_BIBLIOGRAPHY_FONT_TOO_SMALL",
                        severity="WARN",
                        location=f"p.{pno + 1}",
                        message=f"Median bibliography font is {median_ref:.2f}pt (< 9.3pt). Check venue requirements.",
                    ))
                for blk in blocks:
                    for line in blk["lines"]:
                        if m := _URL_COLLISION_RE.search("".join(s["text"] for s in line["spans"])):
                            issues.append(_url_collision(f"p.{pno + 1}", m.group()))
                    bb = blk.get("bbox", [0, 0, 0, 0])
                    # Margin bleed outside physical printable boundary (<12pt from edge)
                    if bb[0] < 10.0 or bb[2] > pw - 10.0 or bb[1] < 10.0 or bb[3] > ph - 10.0:
                        txt = "".join(
                            s.get("text", "") for ln in blk.get("lines", []) for s in ln.get("spans", [])
                        ).strip()
                        if txt and not re.fullmatch(r"\d{1,4}", txt):
                            if (pno + 1) not in margin_bleed_pages:
                                margin_bleed_pages.append(pno + 1)
                    if pno < 6 and ph * 0.12 <= bb[1] <= ph * 0.88:
                        for ln in blk.get("lines", []):
                            if ln in refs:
                                continue
                            for sp in ln.get("spans", []):
                                t = sp.get("text", "").strip()
                                sz = float(sp.get("size", 0.0))
                                if len(t) >= 20 and sz > 4.0:
                                    body_sizes.append(round(sz, 2))
            if body_sizes:
                median_body_pt = round(float(statistics.median(body_sizes)), 2)
                if strict_venue and median_body_pt < 8.6:
                    issues.append(
                        TypographyIssue(
                            code="COMPILED_BODY_FONT_TOO_SMALL",
                            severity="BLOCK",
                            location=str(pdf_path),
                            message=f"Compiled median body font is {median_body_pt}pt (< 8.6pt floor for conference templates).",
                        )
                    )
            if margin_bleed_pages:
                issues.append(
                    TypographyIssue(
                        code="PDF_MARGIN_BLEED",
                        severity="BLOCK" if len(margin_bleed_pages) >= 1 else "WARN",
                        location=f"pages {margin_bleed_pages[:6]}",
                        message=f"Content bleeds within 10pt of physical page edge on page(s) {margin_bleed_pages[:6]}.",
                    )
                )
        finally:
            doc.close()
    elif not compile_log and not source_texts:
        return TypographyAuditReport(status="UNKNOWN")

    status: Literal["PASS", "FAIL", "UNKNOWN"] = (
        "FAIL" if any(i.severity == "BLOCK" for i in issues) else "PASS"
    )
    return TypographyAuditReport(
        status=status,
        issues=issues,
        median_body_font_pt=median_body_pt,
        max_overfull_hbox_pt=round(max_overfull, 2),
        undefined_references=undef_refs,
        undefined_citations=undef_cites,
        margin_bleed_pages=margin_bleed_pages,
        submission_line_numbers_detected=submission_line_numbers_detected,
        official_template_detected=official_template_detected,
    )
