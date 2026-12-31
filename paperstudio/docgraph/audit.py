"""Pixel support for retained, reviewed and discarded PDF objects.

Coverage is spatial. A pixel under an extracted word is not proof that the
word was read correctly. Raw image placements and drawing extents alone do
not explain ink, in particular on pages occupied by a full-size scan.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from hashlib import sha256

from paperstudio.ingest.optional_pdf import require_pymupdf

from .models import DiscardRegion, DocumentGraph

_THRESHOLD = 220
_INK = bytes(int(i < _THRESHOLD) for i in range(256))
_MARK = {name: bytes.maketrans(b"\x01", bytes([label]))
         for label, name in enumerate(("kept", "review", "dropped"), start=2)}


def _entry(obj):
    dropped = isinstance(obj, DiscardRegion)
    reasons = list(dict.fromkeys(obj.conflict_evidence))
    if obj.review_reason and obj.review_reason != ", ".join(reasons):
        reasons.append(obj.review_reason)
    return dict(object_id=obj.object_id, role=obj.role, bbox=list(obj.bbox),
                disposition="dropped" if dropped else "review" if reasons else "kept",
                dropped_reason=obj.reason if dropped else None, review_reasons=reasons,
                quarantined=dropped and obj.quarantine, ink_pixels=None)


def _inventory(entries):
    counts = Counter(e["disposition"] for e in entries)
    return dict(
        object_counts=dict(total=len(entries), kept=counts["kept"], review=counts["review"],
                           dropped=counts["dropped"], quarantined=sum(e["quarantined"] for e in entries),
                           by_role=dict(Counter(e["role"] for e in entries))),
        dropped_reasons=dict(Counter(e["dropped_reason"] for e in entries if e["dropped_reason"])),
        review_reasons=dict(Counter(reason for e in entries for reason in e["review_reasons"])),
    )


def _runs(rects, pix, matrix, fitz):
    """Disjoint scanline runs avoid double counting overlapping word boxes."""
    rows = defaultdict(list)
    x0, y0, x1, y1 = pix.irect
    stride = pix.stride
    for rect in rects:
        box = (fitz.Rect(rect) * matrix).irect
        left, right = max(x0, box.x0), min(x1, box.x1)
        if left < right:
            for y in range(max(y0, box.y0), min(y1, box.y1)):
                start = (y - y0) * stride - x0
                rows[y].append((start + left, start + right))
    for intervals in rows.values():
        intervals.sort()
        start, end = intervals[0]
        for left, right in intervals[1:]:
            if left > end:
                yield start, end
                start = left
            end = max(end, right)
        yield start, end


def _coverage(ink, explained, reviewed, dropped):
    return dict(ink_pixels=ink, explained_ink_pixels=explained,
                review_only_ink_pixels=reviewed, dropped_only_ink_pixels=dropped,
                unexplained_ink_pixels=ink - explained,
                unassigned_ink_pixels=ink - explained - dropped,
                explained_ink_fraction=explained / ink if ink else None)


def _render_audit(page, receipt, entries, fitz):
    scale = min(1., 1500 / max(page.rect.width, page.rect.height))
    zoom = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=zoom, colorspace=fitz.csGRAY, alpha=False, annots=False)
    matrix = page.rotation_matrix * zoom
    ink = pix.samples.translate(_INK)
    mask = bytearray(ink)
    boxes = defaultdict(list)
    for line in receipt.get("lines", []):
        boxes[line["object_id"]].extend(w["bbox"] for w in line.get("words") or [line])
    # Only reconstructed rules contribute. A drawing's enclosing rectangle
    # might include an entire plot or column of otherwise unassigned text.
    rules = defaultdict(list)
    for region in receipt.get("math_regions", []):
        for oid in region.get("object_ids", []):
            rules[oid].extend(rule["bbox"] for rule in region.get("evidence", {}).get("rules", []))
    # Kept wins ties over review, and both win over a duplicate discarded layer.
    for disposition, mark in _MARK.items():
        for entry in entries:
            if entry["disposition"] != disposition:
                continue
            rects = boxes.get(entry["object_id"]) or [entry["bbox"]]
            hits = 0
            for start, end in _runs(rects + rules[entry["object_id"]], pix, matrix, fitz):
                hits += ink.count(1, start, end)
                mask[start:end] = mask[start:end].translate(mark)
            entry["ink_pixels"] = hits

    # Disjoint tiles locate missing content even on an otherwise well-read page.
    regions = []
    bounds = page.rect * page.derotation_matrix
    stride = pix.stride
    for row in range(4):
        top, bottom = row * pix.height // 4, (row + 1) * pix.height // 4
        for column in range(4):
            left, right = column * pix.width // 4, (column + 1) * pix.width // 4
            if left == right or top == bottom:
                continue
            tile = b"".join(mask[y * stride + left:y * stride + right]
                            for y in range(top, bottom))
            box = fitz.Rect(left + pix.x, top + pix.y, right + pix.x, bottom + pix.y) * ~matrix
            review = tile.count(3)
            regions.append(dict(bbox=list(box & bounds), **_coverage(
                len(tile) - tile.count(0), tile.count(2) + review, review, tile.count(4))))
    dark = ink.count(1)
    review = mask.count(3)
    return dict(status="MEASURED" if dark else "VERIFIED_ABSENT",
                render_scale=scale, render_size=[pix.width, pix.height],
                gray_threshold=_THRESHOLD, regions=regions,
                **_coverage(dark, mask.count(2) + review, review, mask.count(4)))


def audit_document(graph: DocumentGraph, doc) -> dict:
    """Attach page audits and an ink-weighted summary using PDF bytes or an open PDF.

    Pass the extractor's own open document, or pass bytes for a digest-checked
    replay. Original line, object, discard and rendered page receipts are retained.
    """
    fitz = require_pymupdf()

    if isinstance(doc, bytes):
        if sha256(doc).hexdigest() != graph.identity.artifact_sha256:
            raise ValueError("PDF bytes do not match graph identity")
        with fitz.open(stream=doc, filetype="pdf") as opened:
            return audit_document(graph, opened)
    stream = getattr(doc, "stream", None)
    if stream is not None and sha256(stream).hexdigest() != graph.identity.artifact_sha256:
        raise ValueError("Open PDF does not match graph identity")
    if len(doc) != len(graph.pages) or any(
        p["page"] != i for i, p in enumerate(graph.pages, 1)
    ):
        raise ValueError("PDF and graph pages disagree")
    grouped = defaultdict(list)
    seen = set()
    for obj in (*graph.objects, *graph.discards):
        if obj.page > len(doc):
            raise ValueError("object outside PDF page range")
        if obj.object_id in seen:
            raise ValueError("duplicate object in page audit")
        seen.add(obj.object_id)
        grouped[obj.page].append(_entry(obj))
    totals = Counter()
    failures = []
    for page, receipt in zip(doc, graph.pages):
        entries = grouped[receipt["page"]]
        audit = dict(page=receipt["page"], objects=entries, **_inventory(entries))
        try:
            audit.update(_render_audit(page, receipt, entries, fitz))
        except (RuntimeError, ValueError, OSError) as exc:
            failures.append(receipt["page"])
            audit.update(status="EXTRACTION_FAILED", reason=type(exc).__name__, regions=[],
                         **dict.fromkeys(_coverage(0, 0, 0, 0)))
        else:
            for key in ("ink_pixels", "explained_ink_pixels", "review_only_ink_pixels",
                        "dropped_only_ink_pixels"):
                totals[key] += audit[key]
        receipt["audit"] = audit
    summary = dict(page_count=len(doc), rendered_pages=len(doc) - len(failures), failed_pages=failures,
                   **_inventory([e for page in grouped.values() for e in page]),
                   **_coverage(totals["ink_pixels"], totals["explained_ink_pixels"],
                               totals["review_only_ink_pixels"], totals["dropped_only_ink_pixels"]))
    if failures and len(failures) == len(doc):
        summary.update(dict.fromkeys(_coverage(0, 0, 0, 0)))
    graph.metadata["page_audit"] = summary
    return summary
