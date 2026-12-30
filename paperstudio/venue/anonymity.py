"""Double-blind submission anonymity leak auditor across LaTeX source AND compiled PDF metadata (v11.0)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

from .policy import VenuePolicy

_ANON_PLACEHOLDER_RE = re.compile(r"\b(?:anonymous|blind|hidden\s+for\s+review|redacted)\b", re.I)
_ANON_EMAIL_RE = re.compile(
    r"(?:^anon(?:ymous)?[._+-]|@(?:domain|example|anonymous|anon)\.(?:com|org|edu|net)$)",
    re.I,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_ORCID_RE = re.compile(r"\b\d{4}-\d{4}-\d{4}-\d{3}[0-9X]\b")
_GRANT_RE = re.compile(
    r"\b(?:NSF|NIH|ERC|NSFC|ONR|DARPA|AFOSR|ARO|EPSRC|MURI)\s*(?:Grant|Award|Contract|No\.?|#)?\s*[A-Z0-9\-]{4,}\b",
    re.I,
)
_ACK_CONTENT_RE = re.compile(
    r"(?:\\section\*?\s*\{Acknowledg(?:e)?ments?\}|\\begin\{acknowledgements?\})(.{20,800})",
    re.I | re.S,
)
_IDENTIFYING_URL_RE = re.compile(
    r"https?://(?:www\.)?(?:github\.com|gitlab\.com|huggingface\.co|bitbucket\.org)/([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?)",
    re.I,
)
_SELF_CITE_FIRST_PERSON_RE = re.compile(
    r"\b(?:in\s+our\s+(?:previous|prior|earlier)\s+(?:work|paper|study)|"
    r"we\s+previously\s+(?:showed|proposed|introduced|proved)|"
    r"our\s+earlier\s+work)\b[^.\n]{0,60}(?:\\[a-zA-Z]*cite\w*\{|\[\d+\]|\([A-Z][a-z]+)",
    re.I,
)
_AUTHOR_CMD_RE = re.compile(r"\\(?:author|icmlauthor|affil)\s*\{([^{}]{1,400})\}", re.S)
_THANKS_CMD_RE = re.compile(r"\\thanks\s*\{([^{}]{1,400})\}", re.S)
_SAFE_URL_OWNERS = {"anonymous", "anon", "anonymous-submission"}


class AnonymityLeak(Schema):
    code: str
    severity: Literal["BLOCK", "WARN"]
    location: str
    snippet: str
    remediation: str


class AnonymityAuditReport(Schema):
    status: Literal["PASS", "FAIL", "NOT_APPLICABLE"]
    double_blind_required: bool
    leaks: list[AnonymityLeak] = Field(default_factory=list)
    checked_sources: list[str] = Field(default_factory=list)
    pdf_metadata_checked: bool = False

    @property
    def blocking_count(self) -> int:
        return sum(1 for lk in self.leaks if lk.severity == "BLOCK")


def audit_double_blind_anonymity(
    *,
    policy: VenuePolicy | None = None,
    double_blind_required: bool | None = None,
    source_texts: dict[str, str] | None = None,
    pdf_path: str | Path | None = None,
    supplement_pdf_paths: list[str | Path] | None = None,
) -> AnonymityAuditReport:
    """Audit LaTeX sources, compiled PDF text/metadata/annotations, and supplementary PDFs for leaks."""
    required = double_blind_required if double_blind_required is not None else (
        policy.double_blind_required if policy is not None else True
    )
    if not required:
        return AnonymityAuditReport(
            status="NOT_APPLICABLE",
            double_blind_required=False,
        )

    leaks: list[AnonymityLeak] = []
    checked: list[str] = []
    pdf_meta_checked = False

    # 1. Scan LaTeX / text sources
    for rel_path, raw in (source_texts or {}).items():
        checked.append(rel_path)
        text = re.sub(r"(?<!\\)%[^\n]*", "", raw)

        for m in _AUTHOR_CMD_RE.finditer(text):
            inner = re.sub(r"\s+", " ", m.group(1)).strip()
            if inner and not _ANON_PLACEHOLDER_RE.search(inner):
                leaks.append(
                    AnonymityLeak(
                        code="NON_ANONYMOUS_AUTHOR_COMMAND",
                        severity="BLOCK",
                        location=rel_path,
                        snippet=inner[:120],
                        remediation="Replace author/affiliation block with Anonymous Author(s) for double-blind review.",
                    )
                )

        for m in _THANKS_CMD_RE.finditer(text):
            inner = re.sub(r"\s+", " ", m.group(1)).strip()
            if inner and not _ANON_PLACEHOLDER_RE.search(inner):
                leaks.append(
                    AnonymityLeak(
                        code="IDENTIFYING_THANKS_FOOTNOTE",
                        severity="BLOCK",
                        location=rel_path,
                        snippet=inner[:120],
                        remediation="Remove or anonymize \\thanks{...} funding/affiliation disclosures.",
                    )
                )

        for m in _EMAIL_RE.finditer(text):
            email_val = m.group(0)
            if not _ANON_PLACEHOLDER_RE.search(email_val) and not _ANON_EMAIL_RE.search(email_val):
                leaks.append(
                    AnonymityLeak(
                        code="EMAIL_LEAK",
                        severity="BLOCK",
                        location=rel_path,
                        snippet=m.group(0),
                        remediation="Remove author email addresses during double-blind review.",
                    )
                )

        for m in _ORCID_RE.finditer(text):
            leaks.append(
                AnonymityLeak(
                    code="ORCID_LEAK",
                    severity="BLOCK",
                    location=rel_path,
                    snippet=m.group(0),
                    remediation="Remove ORCID identifiers during double-blind review.",
                )
            )

        for m in _GRANT_RE.finditer(text):
            leaks.append(
                AnonymityLeak(
                    code="GRANT_NUMBER_LEAK",
                    severity="BLOCK",
                    location=rel_path,
                    snippet=m.group(0),
                    remediation="Remove grant numbers and funding agency disclosures for double-blind review.",
                )
            )

        for m in _IDENTIFYING_URL_RE.finditer(text):
            owner = m.group(1).split("/")[0].lower()
            if owner not in _SAFE_URL_OWNERS and "anonymous" not in m.group(0).lower():
                leaks.append(
                    AnonymityLeak(
                        code="IDENTIFYING_CODE_URL",
                        severity="BLOCK",
                        location=rel_path,
                        snippet=m.group(0),
                        remediation="Replace non-anonymous repository URL with an anonymized mirror (e.g. anonymous.4open.science) or supplementary code bundle.",
                    )
                )

        for m in _SELF_CITE_FIRST_PERSON_RE.finditer(text):
            leaks.append(
                AnonymityLeak(
                    code="FIRST_PERSON_SELF_CITATION",
                    severity="WARN",
                    location=rel_path,
                    snippet=re.sub(r"\s+", " ", m.group(0))[:140],
                    remediation="Rewrite self-citation in third person while preserving full bibliographic attribution.",
                )
            )

        for m in _ACK_CONTENT_RE.finditer(text):
            body = re.sub(r"\s+", " ", m.group(1)).strip()
            if body and not _ANON_PLACEHOLDER_RE.search(body[:120]):
                leaks.append(
                    AnonymityLeak(
                        code="NON_ANONYMOUS_ACKNOWLEDGEMENTS",
                        severity="BLOCK",
                        location=rel_path,
                        snippet=body[:120],
                        remediation="Omit Acknowledgements section during double-blind review.",
                    )
                )

    # 2. Scan compiled PDF & any supplementary PDFs (metadata, XMP, links, annotations, text)
    pdf_targets: list[Path] = []
    if pdf_path is not None:
        pdf_targets.append(Path(pdf_path))
    for sp in supplement_pdf_paths or []:
        pdf_targets.append(Path(sp))

    if pdf_targets:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore

        for target in pdf_targets:
            if not target.is_file():
                continue
            pdf_meta_checked = True
            checked.append(str(target))
            doc = fitz.open(str(target))
            try:
                meta = doc.metadata or {}
                author_meta = (meta.get("author") or "").strip()
                if author_meta and not _ANON_PLACEHOLDER_RE.search(author_meta):
                    leaks.append(
                        AnonymityLeak(
                            code="PDF_AUTHOR_METADATA_LEAK",
                            severity="BLOCK",
                            location=f"{target.name}:metadata/author",
                            snippet=author_meta[:120],
                            remediation="Clear PDF /Author metadata via \\hypersetup{pdfauthor={}} or strip metadata prior to submission.",
                        )
                    )
                xmp = doc.get_xml_metadata() or ""
                if xmp:
                    m_xmp = re.search(r"<dc:creator>.*?<rdf:li[^>]*>([^<]+)</rdf:li>", xmp, re.S | re.I)
                    if m_xmp and m_xmp.group(1).strip() and not _ANON_PLACEHOLDER_RE.search(m_xmp.group(1)):
                        leaks.append(
                            AnonymityLeak(
                                code="PDF_XMP_CREATOR_LEAK",
                                severity="BLOCK",
                                location=f"{target.name}:xmp/dc:creator",
                                snippet=m_xmp.group(1).strip()[:120],
                                remediation="Strip identifying XMP dc:creator metadata from the submission PDF.",
                            )
                        )
                # Scan PDF links, annotations, and page text (catches author leaks in preserved appendices!)
                for pno in range(len(doc)):
                    page = doc[pno]
                    for link in page.get_links() or []:
                        uri = str(link.get("uri") or "")
                        if uri and _IDENTIFYING_URL_RE.search(uri):
                            owner = _IDENTIFYING_URL_RE.search(uri).group(1).split("/")[0].lower()  # type: ignore[union-attr]
                            if owner not in _SAFE_URL_OWNERS and "anonymous" not in uri.lower():
                                leaks.append(
                                    AnonymityLeak(
                                        code="PDF_HYPERLINK_LEAK",
                                        severity="BLOCK",
                                        location=f"{target.name}:p.{pno + 1}",
                                        snippet=uri[:120],
                                        remediation="Remove or anonymize identifying hyperlink in PDF.",
                                    )
                                )
                    for annot in page.annots() or []:
                        info = annot.info or {}
                        title_a = str(info.get("title") or "").strip()
                        if title_a and not _ANON_PLACEHOLDER_RE.search(title_a):
                            leaks.append(
                                AnonymityLeak(
                                    code="PDF_ANNOTATION_AUTHOR_LEAK",
                                    severity="BLOCK",
                                    location=f"{target.name}:p.{pno + 1}:annot",
                                    snippet=title_a[:120],
                                    remediation="Strip PDF review annotations containing author usernames.",
                                )
                            )
                    ptxt = page.get_text("text") or ""
                    for m in _EMAIL_RE.finditer(ptxt):
                        email_val = m.group(0)
                        if not _ANON_PLACEHOLDER_RE.search(email_val) and not _ANON_EMAIL_RE.search(email_val):
                            leaks.append(
                                AnonymityLeak(
                                    code="PDF_TEXT_EMAIL_LEAK",
                                    severity="BLOCK",
                                    location=f"{target.name}:p.{pno + 1}",
                                    snippet=m.group(0),
                                    remediation="Remove email address from page text or appendix.",
                                )
                            )
                    for m in _GRANT_RE.finditer(ptxt):
                        leaks.append(
                            AnonymityLeak(
                                code="PDF_TEXT_GRANT_LEAK",
                                severity="BLOCK",
                                location=f"{target.name}:p.{pno + 1}",
                                snippet=m.group(0),
                                remediation="Remove grant/award numbers from page text or appendix.",
                            )
                        )
            finally:
                doc.close()

    # Deduplicate identical leaks
    dedup: list[AnonymityLeak] = []
    seen: set[tuple[str, str, str]] = set()
    for lk in leaks:
        key = (lk.code, lk.location, lk.snippet)
        if key not in seen:
            seen.add(key)
            dedup.append(lk)

    status: Literal["PASS", "FAIL", "NOT_APPLICABLE"] = (
        "FAIL" if any(lk.severity == "BLOCK" for lk in dedup) else "PASS"
    )
    return AnonymityAuditReport(
        status=status,
        double_blind_required=True,
        leaks=dedup,
        checked_sources=checked,
        pdf_metadata_checked=pdf_meta_checked,
    )
