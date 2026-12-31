"""Immutable source manifest, physical-vs-printed page integrity, and pedigree deduplication (v12.0 §3.1)."""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.models import Schema

EditionStage = Literal["preprint", "submission", "camera_ready", "journal_extension", "unknown"]
DownloadStatus = Literal["LOCAL_VERIFIED", "DOWNLOADED_VERIFIED", "MISSING", "ERROR_PAGE", "CORRUPTED"]


class PageAnomaly(Schema):
    page: int
    kind: Literal[
        "BLANK_PAGE",
        "ERROR_OR_PLACEHOLDER",
        "DUPLICATE_PAGE_RENDER",
        "SUSPECT_TRUNCATED_END",
        "PRINTED_LABEL_JUMP",
    ]
    detail: str


class DocumentPedigree(Schema):
    work_family_id: str
    canonical_title: str
    primary_sha256: str
    edition_stage: EditionStage = "unknown"
    related_sha256s: list[str] = Field(default_factory=list)
    doi: str = ""
    arxiv_id: str = ""
    venue: str = ""
    acceptance_category: str = ""
    acceptance_evidence_url: str = ""


class SourceManifest(Schema):
    schema_version: str = "12.0"
    file_path: str
    file_name: str
    sha256: str
    size_bytes: int
    download_status: DownloadStatus = "LOCAL_VERIFIED"
    official_source_url: str = ""
    version_date: str = ""
    doi: str = ""
    arxiv_id: str = ""
    venue: str = ""
    acceptance_category: str = ""
    acceptance_evidence: str = ""
    edition_stage: EditionStage = "unknown"
    work_family_id: str = ""
    main_pdf_sha256: str = ""
    supplement_sha256s: dict[str, str] = Field(default_factory=dict)
    physical_page_count: int = 0
    printed_page_labels: list[str] = Field(default_factory=list)
    incremental_update_count: int = 1
    anomalies: list[PageAnomaly] = Field(default_factory=list)
    integrity_passed: bool = True


_ERROR_PAGE_RE = re.compile(
    r"(?:404\s+not\s+found|403\s+forbidden|access\s+denied|cloudflare|captcha|pdf\s+unavailable|"
    r"this\s+page\s+intentionally\s+left\s+blank|placeholder\s+document)",
    re.I,
)
_ARXIV_RE = re.compile(r"\barXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)\b", re.I)
_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")


def _norm_title_family(title: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", " ", title.casefold()).strip()
    return sha256(cleaned.encode("utf-8")).hexdigest()[:16] if cleaned else ""


def _guess_title_from_first_page(doc) -> str:
    if len(doc) == 0:
        return ""
    meta_title = str((doc.metadata or {}).get("title") or "").strip()
    if meta_title and len(meta_title) >= 8 and not meta_title.lower().endswith(".pdf"):
        return meta_title
    page = doc[0]
    best: list[tuple[float, float, str]] = []
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        bb = blk.get("bbox", [0, 0, 0, 0])
        if bb[1] > float(page.rect.height) * 0.42:
            continue
        sizes: list[float] = []
        parts: list[str] = []
        for ln in blk.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
            if txt:
                parts.append(txt)
            for sp in ln.get("spans", []):
                if sp.get("text", "").strip():
                    sizes.append(float(sp.get("size", 0.0)))
        joined = " ".join(parts).strip()
        if sizes and len(joined) >= 10:
            best.append((max(sizes), -bb[1], joined))
    if not best:
        return ""
    best.sort(reverse=True)
    return best[0][2][:180]


def build_source_manifest(
    pdf_path: str | Path,
    *,
    official_source_url: str = "",
    version_date: str = "",
    doi: str = "",
    arxiv_id: str = "",
    venue: str = "",
    acceptance_category: str = "",
    acceptance_evidence: str = "",
    edition_stage: EditionStage = "unknown",
    supplement_paths: tuple[str | Path, ...] = (),
) -> SourceManifest:
    """Build an immutable physical manifest and check for placeholder/duplicate/truncated pages."""
    path = Path(pdf_path)
    if not path.is_file():
        return SourceManifest(
            file_path=str(path),
            file_name=path.name,
            sha256="",
            size_bytes=0,
            download_status="MISSING",
            official_source_url=official_source_url,
            version_date=version_date,
            doi=doi,
            arxiv_id=arxiv_id,
            venue=venue,
            acceptance_category=acceptance_category,
            acceptance_evidence=acceptance_evidence,
            edition_stage=edition_stage,
            integrity_passed=False,
        )

    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    eof_count = raw.count(b"%%EOF")

    if not raw.startswith(b"%PDF-"):
        return SourceManifest(
            file_path=str(path.resolve()),
            file_name=path.name,
            sha256=digest,
            size_bytes=len(raw),
            download_status="ERROR_PAGE" if b"<html" in raw[:512].lower() else "CORRUPTED",
            official_source_url=official_source_url,
            version_date=version_date,
            doi=doi,
            arxiv_id=arxiv_id,
            venue=venue,
            acceptance_category=acceptance_category,
            acceptance_evidence=acceptance_evidence,
            edition_stage=edition_stage,
            incremental_update_count=eof_count,
            anomalies=[PageAnomaly(page=1, kind="ERROR_OR_PLACEHOLDER", detail="File does not start with %PDF- header.")],
            integrity_passed=False,
        )

    fitz = require_pymupdf()

    supplements: dict[str, str] = {}
    for sp in supplement_paths:
        sp_path = Path(sp)
        if sp_path.is_file():
            supplements[sp_path.name] = sha256(sp_path.read_bytes()).hexdigest()

    anomalies: list[PageAnomaly] = []
    printed_labels: list[str] = []
    detected_doi = doi
    detected_arxiv = arxiv_id
    title = ""

    try:
        with fitz.open(str(path)) as doc:
            page_count = len(doc)
            title = _guess_title_from_first_page(doc)
            seen_renders: dict[str, int] = {}
            for idx in range(page_count):
                page = doc[idx]
                pno = idx + 1
                lbl = (page.get_label() or "").strip() or str(pno)
                printed_labels.append(lbl)
                txt = page.get_text("text") or ""
                if idx == 0:
                    if not detected_arxiv and (m := _ARXIV_RE.search(txt)):
                        detected_arxiv = m.group(1)
                    if not detected_doi and (m := _DOI_RE.search(txt)):
                        detected_doi = m.group(1)

                # Fast low-res render digest for blank / duplicate page forensics
                pix = page.get_pixmap(dpi=36, colorspace=fitz.csGRAY, alpha=False)
                samples = pix.samples
                render_hash = sha256(samples).hexdigest()
                # Non-white pixel ratio (< 250 out of 255)
                non_white = sum(1 for b in samples if b < 250)
                ink_ratio = non_white / max(1, len(samples))

                if ink_ratio < 0.0004 and not txt.strip():
                    anomalies.append(
                        PageAnomaly(
                            page=pno,
                            kind="BLANK_PAGE",
                            detail=f"Rendered ink ratio {ink_ratio:.5f} with zero extracted text.",
                        )
                    )
                elif _ERROR_PAGE_RE.search(txt) and len(txt.split()) < 80:
                    anomalies.append(
                        PageAnomaly(
                            page=pno,
                            kind="ERROR_OR_PLACEHOLDER",
                            detail="Page text matches web error or placeholder page pattern.",
                        )
                    )
                elif render_hash in seen_renders and ink_ratio >= 0.0004:
                    anomalies.append(
                        PageAnomaly(
                            page=pno,
                            kind="DUPLICATE_PAGE_RENDER",
                            detail=f"Rendered pixels identical to page {seen_renders[render_hash]}.",
                        )
                    )
                else:
                    seen_renders[render_hash] = pno

            # Truncation check: trailing incomplete sentence without period/references/proof marker
            if page_count >= 2:
                last_txt = (doc[page_count - 1].get_text("text") or "").strip()
                if last_txt and len(last_txt) > 120:
                    last_line = last_txt.splitlines()[-1].strip()
                    if (
                        len(last_line) > 25
                        and last_line[-1] not in ".!?:;)]}\"'"
                        and not re.fullmatch(r"\d{1,4}", last_line)
                        and last_line.endswith("-")
                    ):
                        anomalies.append(
                            PageAnomaly(
                                page=page_count,
                                kind="SUSPECT_TRUNCATED_END",
                                detail=f"Final line ends mid-word with hyphen: {last_line[-40:]!r}",
                            )
                        )
    except Exception as exc:
        return SourceManifest(
            file_path=str(path.resolve()),
            file_name=path.name,
            sha256=digest,
            size_bytes=len(raw),
            download_status="CORRUPTED",
            official_source_url=official_source_url,
            version_date=version_date,
            doi=detected_doi,
            arxiv_id=detected_arxiv,
            venue=venue,
            acceptance_category=acceptance_category,
            acceptance_evidence=acceptance_evidence,
            edition_stage=edition_stage,
            incremental_update_count=eof_count,
            anomalies=[PageAnomaly(page=1, kind="ERROR_OR_PLACEHOLDER", detail=f"PDF open failed: {exc}")],
            integrity_passed=False,
        )

    arxiv_base = re.sub(r"v\d+$", "", detected_arxiv.lower()) if detected_arxiv else ""
    family_id = (
        f"doi:{detected_doi.lower()}"
        if detected_doi
        else (
            f"arxiv:{arxiv_base}"
            if arxiv_base
            else f"title:{_norm_title_family(title) or digest[:16]}"
        )
    )
    blocking_kinds = {"ERROR_OR_PLACEHOLDER", "DUPLICATE_PAGE_RENDER"}
    integrity_ok = page_count > 0 and not any(a.kind in blocking_kinds for a in anomalies)

    return SourceManifest(
        file_path=str(path.resolve()),
        file_name=path.name,
        sha256=digest,
        size_bytes=len(raw),
        download_status="LOCAL_VERIFIED",
        official_source_url=official_source_url,
        version_date=version_date,
        doi=detected_doi,
        arxiv_id=detected_arxiv,
        venue=venue,
        acceptance_category=acceptance_category,
        acceptance_evidence=acceptance_evidence,
        edition_stage=edition_stage,
        work_family_id=family_id,
        main_pdf_sha256=digest,
        supplement_sha256s=supplements,
        physical_page_count=page_count,
        printed_page_labels=printed_labels,
        incremental_update_count=eof_count,
        anomalies=anomalies,
        integrity_passed=integrity_ok,
    )


def deduplicate_corpus_pedigrees(
    manifests: list[SourceManifest],
) -> tuple[list[DocumentPedigree], dict[str, list[str]]]:
    """Group editions of the same paper (preprint / submission / camera-ready / journal) so one paper votes once."""
    stage_priority = {
        "journal_extension": 4,
        "camera_ready": 3,
        "submission": 2,
        "preprint": 1,
        "unknown": 0,
    }
    by_family: dict[str, list[SourceManifest]] = {}
    for m in manifests:
        key = m.work_family_id or f"sha:{m.sha256[:16]}"
        by_family.setdefault(key, []).append(m)

    pedigrees: list[DocumentPedigree] = []
    duplicate_groups: dict[str, list[str]] = {}
    for fam_id, group in sorted(by_family.items()):
        ordered = sorted(
            group,
            key=lambda x: (stage_priority.get(x.edition_stage, 0), x.physical_page_count, x.size_bytes),
            reverse=True,
        )
        primary = ordered[0]
        related = [x.sha256 for x in ordered[1:] if x.sha256 != primary.sha256]
        if related:
            duplicate_groups[fam_id] = [primary.file_name, *(x.file_name for x in ordered[1:])]
        pedigrees.append(
            DocumentPedigree(
                work_family_id=fam_id,
                canonical_title=primary.file_name,
                primary_sha256=primary.sha256,
                edition_stage=primary.edition_stage,
                related_sha256s=related,
                doi=primary.doi,
                arxiv_id=primary.arxiv_id,
                venue=primary.venue,
                acceptance_category=primary.acceptance_category,
                acceptance_evidence_url=primary.official_source_url,
            )
        )
    return pedigrees, duplicate_groups
