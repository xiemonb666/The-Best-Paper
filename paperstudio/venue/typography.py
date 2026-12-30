"""Compiled-PDF visual typography, compile-log warnings, and anti-cheating layout audit (v11.0)."""

from __future__ import annotations

import re
import statistics
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

from .policy import VenuePolicy

_OVERFULL_HBOX_RE = re.compile(r"Overfull \\hbox \(([0-9.]+)pt too wide\)")
_OVERFULL_VBOX_RE = re.compile(r"Overfull \\vbox \(([0-9.]+)pt too high\)")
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


def _detect_submission_line_numbers(doc) -> tuple[bool, int]:
    """Detect sequential conference submission line numbers (e.g. ICML 000..431, NeurIPS/ICLR/CVPR/ACL).

    Inspects margin/gutter short integer tokens on the first 2 pages to verify
    that an initial-submission PDF actually carries submission line numbers.
    """
    margin_ints: set[int] = set()
    body_lines = 0
    for pno in range(min(2, len(doc))):
        page = doc[pno]
        pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
        for blk in page.get_text("dict").get("blocks", []):
            if blk.get("type") != 0:
                continue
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
                    margin_ints.add(int(txt))
    # Require >= 15 distinct margin/gutter line numbers forming sequential runs
    if len(margin_ints) < 15:
        return (False, body_lines)
    ordered = sorted(margin_ints)
    step_one = sum(1 for a, b in zip(ordered, ordered[1:]) if b - a == 1)
    return (step_one >= 12, body_lines)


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
                has_ln, body_lines = _detect_submission_line_numbers(doc)
                submission_line_numbers_detected = has_ln
                # Enforce hard block on full manuscripts (>= 15 body lines on pp. 1-2)
                if not has_ln and body_lines >= 15:
                    issues.append(
                        TypographyIssue(
                            code="MISSING_SUBMISSION_LINE_NUMBERS",
                            severity="BLOCK",
                            location=str(pdf_path),
                            message=(
                                f"Policy '{policy.policy_id}' requires official submission line numbers, "
                                "but none were detected in the compiled PDF margins/gutter."
                            ),
                        )
                    )
            body_sizes: list[float] = []
            for pno in range(len(doc)):
                page = doc[pno]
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
                d = page.get_text("dict")
                for blk in d.get("blocks", []):
                    if blk.get("type") != 0:
                        continue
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
