"""Model visibility provenance ledger, composite cache keys, and 3-zone needle-drop stress testing (v12.0 §3.5, §3.7)."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Callable, Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.models import Schema

DropStage = Literal["none", "download", "parse", "index", "model_input", "edit_review"]


def build_cache_fingerprint(
    *,
    source_sha256: str,
    parser_version: str = "12.0",
    template_id: str = "",
    model_id: str = "",
    config_payload: dict | None = None,
) -> str:
    """Composite cache key preventing cross-version / cross-template / cross-parser cache pollution."""
    canonical = json.dumps(
        {
            "source_sha256": source_sha256,
            "parser_version": parser_version,
            "template_id": template_id,
            "model_id": model_id,
            "config": config_payload or {},
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


class ModelVisibilityLedger(Schema):
    schema_version: str = "12.0"
    source_sha256: str
    cache_fingerprint: str
    total_input_pages: int
    parsed_pages: list[int] = Field(default_factory=list)
    indexed_pages: list[int] = Field(default_factory=list)
    dispatched_by_task: dict[str, list[int]] = Field(default_factory=dict)
    cited_pages: list[int] = Field(default_factory=list)
    duplicate_page_entries: list[int] = Field(default_factory=list)
    stale_cache_detected: bool = False

    def missing_after_parse(self) -> list[int]:
        expected = set(range(1, self.total_input_pages + 1))
        return sorted(expected - set(self.parsed_pages))

    def missing_after_index(self) -> list[int]:
        return sorted(set(self.parsed_pages) - set(self.indexed_pages))

    def unseen_by_any_task(self) -> list[int]:
        seen = {p for pages in self.dispatched_by_task.values() for p in pages}
        return sorted(set(self.indexed_pages) - seen)

    def coverage_summary(self) -> dict:
        expected = max(1, self.total_input_pages)
        seen_by_tasks = {p for pages in self.dispatched_by_task.values() for p in pages}
        return {
            "total_input_pages": self.total_input_pages,
            "parsed_ratio": round(len(set(self.parsed_pages)) / expected, 4),
            "indexed_ratio": round(len(set(self.indexed_pages)) / expected, 4),
            "task_dispatched_ratio": round(len(seen_by_tasks) / expected, 4),
            "cited_pages_count": len(set(self.cited_pages)),
            "missing_after_parse": self.missing_after_parse(),
            "missing_after_index": self.missing_after_index(),
            "unseen_by_any_task": self.unseen_by_any_task(),
            "duplicate_page_entries": self.duplicate_page_entries,
            "stale_cache_detected": self.stale_cache_detected,
        }


class NeedleProbeResult(Schema):
    zone: Literal["first_page", "middle_page", "last_page"]
    page: int
    needle_token: str
    present_in_download: bool = False
    present_in_parse: bool = False
    present_in_index: bool = False
    present_in_model_input: bool = False
    present_in_edit_review: bool = False
    first_drop_stage: DropStage = "none"


class ThreeZoneStressReport(Schema):
    schema_version: str = "12.0"
    source_pdf_sha256: str
    mutated_pdf_sha256: str
    all_zones_survived: bool
    probes: list[NeedleProbeResult] = Field(default_factory=list)


def strip_tounicode_cmaps_fixture(
    source_pdf: str | Path,
    dest_pdf: str | Path,
    *,
    pages: tuple[int, ...] | None = None,
    mode: Literal["delete_key", "null_key"] = "null_key",
) -> Path:
    """Create a deterministic regression fixture reproducing dual-extractor math erasure.

    When `mode='null_key'` (default), sets `/ToUnicode null` on CMEX/CMSY/CMMI Type-1 fonts
    so BOTH PyMuPDF AND pypdf emit identical corrupted ASCII (`R`/`Z` for `\\int`, `0` Unicode `∫`),
    while leaving rendered pixels 100% unchanged! Never mutates `source_pdf`.
    """
    fitz = require_pymupdf()

    src = Path(source_pdf)
    dst = Path(dest_pdf)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with fitz.open(str(src)) as doc:
        if pages is not None:
            out = fitz.open()
            for pno in pages:
                if 1 <= pno <= len(doc):
                    out.insert_pdf(doc, from_page=pno - 1, to_page=pno - 1)
        else:
            out = doc
        try:
            for pno in range(len(out)):
                for f in out[pno].get_fonts(full=True):
                    xref, basefont = int(f[0]), str(f[3]).upper()
                    if any(k in basefont for k in ("CMEX", "CMSY", "CMMI", "MSBM", "MSAM", "EUFM")):
                        obj = out.xref_object(xref)
                        if "/ToUnicode" in obj:
                            if mode == "null_key":
                                out.xref_set_key(xref, "ToUnicode", "null")
                            else:
                                new_obj = re.sub(r"/ToUnicode\s+\d+\s+\d+\s+R", "", obj)
                                out.update_object(xref, new_obj)
            out.save(str(dst), deflate=True)
        finally:
            if out is not doc:
                out.close()
    return dst


def run_three_zone_needle_stress_test(
    source_pdf: str | Path,
    work_dir: str | Path,
    *,
    parse_fn: Callable[[Path], dict[int, str]],
    index_fn: Callable[[dict[int, str]], dict[int, str]] | None = None,
    model_input_fn: Callable[[dict[int, str]], str] | None = None,
    review_fn: Callable[[str], str] | None = None,
) -> ThreeZoneStressReport:
    """Plant subtle semantic/quantifier micro-differences on Page 1, middle page, and final page,
    then localize the exact pipeline stage (download/parse/index/model_input/edit_review) if any drops!"""
    fitz = require_pymupdf()

    src = Path(source_pdf)
    src_sha = sha256(src.read_bytes()).hexdigest()
    wdir = Path(work_dir)
    wdir.mkdir(parents=True, exist_ok=True)
    mutated = wdir / f"{src.stem}_three_zone_stress.pdf"

    with fitz.open(str(src)) as doc:
        n = len(doc)
        if n == 0:
            raise ValueError("Empty PDF cannot be stress tested.")
        mid = max(1, (n + 1) // 2)
        targets: list[tuple[Literal["first_page", "middle_page", "last_page"], int, str]] = [
            ("first_page", 1, "at most one job per machine in each round"),
            ("middle_page", mid, "each leaf shares its slot with every other leaf"),
            ("last_page", n, "adjacent jobs never occupy the same slot"),
        ]
        for _zone, pno, needle in targets:
            page = doc[pno - 1]
            # Insert crisp readable text in bottom safe band (does not mimic regex patterns)
            page.insert_text((48, float(page.rect.height) - 24), needle, fontsize=7.5, fontname="helv")
        doc.save(str(mutated))

    mut_bytes = mutated.read_bytes()
    mut_sha = sha256(mut_bytes).hexdigest()

    # Stage 1: download / file readable
    parsed_pages = parse_fn(mutated)
    indexed_pages = index_fn(parsed_pages) if index_fn is not None else dict(parsed_pages)
    model_payload = (
        model_input_fn(indexed_pages)
        if model_input_fn is not None
        else "\n".join(indexed_pages[k] for k in sorted(indexed_pages))
    )
    review_output = review_fn(model_payload) if review_fn is not None else model_payload

    probes: list[NeedleProbeResult] = []
    for zone, pno, needle in targets:
        in_dl = mutated.is_file() and len(mut_bytes) > 0
        in_parse = needle in (parsed_pages.get(pno) or "")
        in_index = needle in (indexed_pages.get(pno) or "")
        in_model = needle in model_payload
        in_review = needle in review_output

        drop: DropStage = "none"
        if not in_dl:
            drop = "download"
        elif not in_parse:
            drop = "parse"
        elif not in_index:
            drop = "index"
        elif not in_model:
            drop = "model_input"
        elif not in_review:
            drop = "edit_review"

        probes.append(
            NeedleProbeResult(
                zone=zone,
                page=pno,
                needle_token=needle,
                present_in_download=in_dl,
                present_in_parse=in_parse,
                present_in_index=in_index,
                present_in_model_input=in_model,
                present_in_edit_review=in_review,
                first_drop_stage=drop,
            )
        )

    return ThreeZoneStressReport(
        source_pdf_sha256=src_sha,
        mutated_pdf_sha256=mut_sha,
        all_zones_survived=all(p.first_drop_stage == "none" for p in probes),
        probes=probes,
    )
