"""Compiled-PDF reading-order reconstruction: float-split sentences, cross-page theorems & line-number jumps (v12.0 §2.1)."""

from __future__ import annotations

import re
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.docgraph.boundaries import inspect_boundaries
from paperstudio.models import Schema

_FLOAT_HEADER_RE = re.compile(r"^\s*(?:Figure|Fig\.?|Table|TABLE|Algorithm)\s+[A-Z]?\d+\b", re.I)
_THEOREM_START_RE = re.compile(
    r"^\s*(?:Theorem|Théorème|Satz|Proposition|Lemma|Lemme|Corollary)\s+"
    r"(?:(?:[A-Z]\.?)?\d+(?:\.\d+)*|[IVXLCDM]+)\b", re.I,
)
_TERMINAL_PUNCT_RE = re.compile(r"[.!?:;)\]}'\"”’]$")
_SECTION_HEAD_RE = re.compile(r"^(?:\d+(?:\.\d+)*\.?\s+|[A-Z]\.\s+)[A-Z]")


class ReadingOrderBreakFinding(Schema):
    kind: Literal["FLOAT_SPLIT_SENTENCE", "CROSS_PAGE_SPLIT_THEOREM"]
    start_page: int
    end_page: int
    column: str
    tail_excerpt: str
    continuation_excerpt: str
    intervening_floats: list[str] = Field(default_factory=list)
    message: str


class LineNumberJumpFinding(Schema):
    prev_page: int
    next_page: int
    prev_max_line: int | None
    next_min_line: int | None
    message: str


class ReadingOrderReport(Schema):
    schema_version: str = "12.0"
    file_path: str
    pdf_sha256: str
    pages_audited: int
    reading_breaks: list[ReadingOrderBreakFinding] = Field(default_factory=list)
    line_number_jumps: list[LineNumberJumpFinding] = Field(default_factory=list)
    folio_recoveries: list[dict] = Field(default_factory=list)
    pending_review: list[dict] = Field(default_factory=list)
    passed: bool = True


def _extract_page_line_numbers(page) -> list[int]:
    pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
    # E16: Preserve duplicates and vertical order in left/center/right submission-line-number bands,
    # keeping only the dominant margin column (min 8 entries) and excluding bottom-center page numbers!
    band_items: dict[int, list[tuple[float, int]]] = {0: [], 1: [], 2: []}
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        for ln in blk.get("lines", []):
            txt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
            bb = ln.get("bbox", [0, 0, 0, 0])
            if not txt or bb[1] < ph * 0.06 or bb[3] > ph * 0.92:
                continue
            if not re.fullmatch(r"\d{3,4}", txt):
                continue
            if bb[0] < pw * 0.11:
                band_items[0].append((float(bb[1]), int(txt)))
            elif pw * 0.45 <= bb[0] and bb[2] <= pw * 0.55 and bb[3] < ph * 0.89:
                band_items[1].append((float(bb[1]), int(txt)))
            elif bb[2] > pw * 0.89:
                band_items[2].append((float(bb[1]), int(txt)))
    # Select the dominant submission line-number band(s) (e.g. ICML left margin, or NeurIPS/ACL left+right)
    active = [b for b, items in band_items.items() if len(items) >= 8]
    if not active:
        return []
    out: list[int] = []
    for b in sorted(active):
        out.extend(n for _, n in sorted(band_items[b], key=lambda item: item[0]))
    return out


def _ordered_page_blocks(page, boundary=None) -> tuple[list[dict], list[str]]:
    """Extract main-prose blocks in true column reading order, separating figure/table/algorithm floats."""
    pw, ph = float(page.rect.width) or 612.0, float(page.rect.height) or 792.0
    left_blocks: list[dict] = []
    right_blocks: list[dict] = []
    float_labels: list[str] = []

    # First identify float caption bands (above Figure, below Table/Algorithm)
    float_rects: list[tuple[str, tuple[float, float, float, float]]] = []
    raw_blocks = []
    for blk in page.get_text("dict").get("blocks", []):
        if blk.get("type") != 0:
            continue
        bx0, by0, bx1, by1 = [float(v) for v in blk.get("bbox", [0, 0, 0, 0])]
        first = next(iter(blk.get("lines", [])), {})
        match = boundary and list(first.get("bbox", ())) == boundary["bbox"]
        # A verified heading may itself be within the running-header band.
        if not match and (by0 < ph * 0.075 or by1 > ph * 0.915):
            continue
        txt = " ".join(
            "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
            for ln in blk.get("lines", [])
        ).strip()
        if match and boundary["status"] == "MEASURED" and txt.startswith(boundary["raw_text"]):
            txt = boundary["normalized_text"] + txt[len(boundary["raw_text"]):]
        if not txt or re.fullmatch(r"(?:\d{1,4}\s*)+", txt):
            continue
        if (bx0 < pw * 0.13 and bx1 < pw * 0.16) or (pw * 0.45 <= bx0 and bx1 <= pw * 0.55):
            continue
        # Detect footnote rule / ICML affiliation notice
        if txt.startswith("Preliminary work.") or txt.startswith("1Anonymous Institution"):
            continue
        raw_blocks.append((bx0, by0, bx1, by1, txt))
        if m := _FLOAT_HEADER_RE.match(txt):
            lbl = m.group(0).strip()
            float_labels.append(lbl)
            cx0, cx1 = (36.0, pw * 0.505) if bx0 < pw * 0.48 else (pw * 0.495, pw - 36.0)
            if (bx1 - bx0) > pw * 0.55:
                cx0, cx1 = 36.0, pw - 36.0
            if lbl.lower().startswith("fig"):
                # Cover both the figure graphic above AND multi-line caption continuation below!
                float_rects.append((lbl, (cx0, max(40.0, by0 - ph * 0.34), cx1, min(ph - 45.0, by1 + 52.0))))
            else:
                float_rects.append((lbl, (cx0, by0 - 4.0, cx1, min(ph - 45.0, by1 + ph * 0.28))))

    for bx0, by0, bx1, by1, txt in raw_blocks:
        cx, cy = 0.5 * (bx0 + bx1), 0.5 * (by0 + by1)
        owner_float = next(
            (lbl for lbl, r in float_rects if r[0] <= cx <= r[2] and r[1] <= cy <= r[3]),
            None,
        )
        col = "left" if bx0 < pw * 0.48 else "right"
        item = {
            "col": col,
            "bbox": (bx0, by0, bx1, by1),
            "text": txt,
            "is_float": owner_float is not None,
            "float_label": owner_float or "",
        }
        if col == "left":
            left_blocks.append(item)
        else:
            right_blocks.append(item)

    left_blocks.sort(key=lambda b: b["bbox"][1])
    right_blocks.sort(key=lambda b: b["bbox"][1])
    return left_blocks + right_blocks, float_labels


def audit_pdf_reading_order(
    pdf_path: str | Path,
    *,
    max_pages: int | None = None,
) -> ReadingOrderReport:
    """Reconstruct compiled-PDF reading order and catch float-split sentences, split theorems, and line-number jumps."""
    path = Path(pdf_path)
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()

    fitz = require_pymupdf()

    breaks: list[ReadingOrderBreakFinding] = []
    jumps: list[LineNumberJumpFinding] = []

    with fitz.open(stream=raw, filetype="pdf") as doc:
        n = min(len(doc), max_pages) if max_pages else len(doc)
        decisions, _ = inspect_boundaries(doc, fitz, raw, limit=n)
        boundaries = {row["page"]: row for row in decisions.values()}
        unresolved = [row for row in decisions.values() if row["status"] != "MEASURED"]
        stream: list[dict] = []
        prev_ln_max: int | None = None
        prev_ln_page: int = 0

        for idx in range(n):
            pno = idx + 1
            page = doc[idx]
            lnums = _extract_page_line_numbers(page)
            if lnums:
                cur_min, cur_max = lnums[0], lnums[-1]
                # E16: Check intra-page strict +1 continuity (catches duplicates like 002,002 AND skips like 002->004!)
                for prev_n, next_n in zip(lnums, lnums[1:]):
                    if next_n != prev_n + 1:
                        jumps.append(
                            LineNumberJumpFinding(
                                prev_page=pno,
                                next_page=pno,
                                prev_max_line=prev_n,
                                next_min_line=next_n,
                                message=f"Intra-page submission line number discontinuity on p.{pno}: {prev_n} -> {next_n}.",
                            )
                        )
                        break
                if prev_ln_page > 0 and prev_ln_max is not None:
                    if cur_min != prev_ln_max + 1:
                        jumps.append(
                            LineNumberJumpFinding(
                                prev_page=prev_ln_page,
                                next_page=pno,
                                prev_max_line=prev_ln_max,
                                next_min_line=cur_min,
                                message=f"Line numbers jumped from {prev_ln_max} (p.{prev_ln_page}) to {cur_min} (p.{pno}).",
                            )
                        )
                elif pno > 1 and cur_min >= 50:
                    jumps.append(
                        LineNumberJumpFinding(
                            prev_page=pno - 1,
                            next_page=pno,
                            prev_max_line=None,
                            next_min_line=cur_min,
                            message=f"Submission line numbers absent on preceding pages, then abruptly start at {cur_min} on p.{pno}.",
                        )
                    )
                prev_ln_max = cur_max
                prev_ln_page = pno

            blocks, _floats = _ordered_page_blocks(page, boundaries.get(pno))
            for b in blocks:
                stream.append({"page": pno, **b})

        # Walk reading stream to find prose interrupted by floats or theorem blocks split across pages
        last_prose: dict | None = None
        intervening_floats: list[str] = []
        for item in stream:
            if item["is_float"]:
                fl = item["float_label"]
                if fl and fl not in intervening_floats:
                    intervening_floats.append(fl)
                continue

            txt = item["text"]
            if last_prose is not None:
                prev_txt = last_prose["text"]
                # 1. Float-interrupted sentence: previous prose ends mid-sentence (no terminal punct, not a heading)
                # AND at least one float sits between it and the continuation (which starts lowercase or mid-clause)
                prev_no_term = (
                    len(prev_txt) >= 12
                    and not _TERMINAL_PUNCT_RE.search(prev_txt)
                    and not _SECTION_HEAD_RE.match(prev_txt)
                )
                cont_mid_sentence = bool(txt) and (txt[0].islower() or txt[0] in ",;)]")
                if prev_no_term and cont_mid_sentence and intervening_floats:
                    breaks.append(
                        ReadingOrderBreakFinding(
                            kind="FLOAT_SPLIT_SENTENCE",
                            start_page=last_prose["page"],
                            end_page=item["page"],
                            column=f"{last_prose['col']}->{item['col']}",
                            tail_excerpt=prev_txt[-65:],
                            continuation_excerpt=txt[:65],
                            intervening_floats=list(intervening_floats),
                            message=(
                                f"Sentence split across float(s) {intervening_floats} "
                                f"(p.{last_prose['page']} -> p.{item['page']}): '...{prev_txt[-35:]}' / '{txt[:35]}...'"
                            ),
                        )
                    )

                # 2. Cross-page split theorem/proposition statement
                if (
                    _THEOREM_START_RE.match(prev_txt)
                    and item["page"] == last_prose["page"] + 1
                    and (not _TERMINAL_PUNCT_RE.search(prev_txt) or cont_mid_sentence)
                ):
                    breaks.append(
                        ReadingOrderBreakFinding(
                            kind="CROSS_PAGE_SPLIT_THEOREM",
                            start_page=last_prose["page"],
                            end_page=item["page"],
                            column=f"{last_prose['col']}->{item['col']}",
                            tail_excerpt=prev_txt[-65:],
                            continuation_excerpt=txt[:65],
                            intervening_floats=list(intervening_floats),
                            message=(
                                f"Theorem/Proposition statement splits across pages "
                                f"p.{last_prose['page']} -> p.{item['page']}."
                            ),
                        )
                    )

            last_prose = item
            intervening_floats = []

    return ReadingOrderReport(
        file_path=str(path.resolve()),
        pdf_sha256=digest,
        pages_audited=n,
        reading_breaks=breaks,
        line_number_jumps=jumps,
        folio_recoveries=[row for row in decisions.values() if row["status"] == "MEASURED"],
        pending_review=unresolved,
        passed=(not breaks and not jumps and not unresolved),
    )
