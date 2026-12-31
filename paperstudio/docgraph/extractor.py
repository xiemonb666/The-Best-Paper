"""Read PDF observations once, retaining coordinates, alternatives and failures."""

from __future__ import annotations

from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
import unicodedata

from paperstudio.ingest.optional_pdf import require_pymupdf

from .layout import collect_lines, enclosing_box, layout_page, recurring_lines
from .audit import audit_document
from .boundaries import resolve_boundaries
from .math_check import caption_metrics, check_math_integrity
from .review import collect_reviews
from .models import (
    Anchor, DiscardRegion, DocumentGraph, DocumentObject, FieldMeasurement, MeasurementStatus,
    WorkVersionIdentity,
)

_ROLES = {"section": "heading", "paragraph": "body", "figure": "caption",
          "table": "caption", "algorithm": "caption",
          **dict.fromkeys(("theorem", "lemma", "proposition", "corollary", "assumption", "definition"), "body")}
_HYPHEN = re.compile(r"([^\W\d_]{2,})[-\u2010\u00ad]$")
_NEXT = re.compile(r"([^\W\d_]+)")
_INK = bytes(1 if value < 220 else 0 for value in range(256))


def _destination(link):
    point = link.get("to")
    return {
        "point": [float(point.x), float(point.y)] if hasattr(point, "x") else None,
        "dest": link.get("nameddest") or link.get("name"),
        "point_frame": "pdf_bottom_left" if link.get("nameddest") else "top_left",
    }


def _outline(doc, graph):
    try:
        for level, title, page, detail in doc.get_toc(simple=False):
            graph.bookmarks.append(dict(page=page, level=level, title=title, **_destination(detail)))
    except (ValueError, RuntimeError, TypeError) as exc:
        graph.diagnostics.append(f"Cannot read PDF outline ({exc})")


def _links(page, graph):
    try:
        for link in page.get_links():
            target = link.get("page", -1)
            box = link.get("from")
            graph.links.append(dict(
                page=page.number + 1, bbox=list(box) if box is not None else None,
                target_page=target + 1 if isinstance(target, int) and target >= 0 else None,
                kind=link.get("kind"), uri=link.get("uri"), **_destination(link),
            ))
    except (ValueError, RuntimeError, TypeError) as exc:
        graph.diagnostics.append(f"Page {page.number + 1}: link extraction failed ({exc})")


def _cross_check(reader, index, native):
    """Order-independent character overlap. Different layout orders are expected."""
    if reader is None:
        return {"status": "EXTRACTION_FAILED", "reason": "reader unavailable"}
    try:
        text = reader.pages[index].extract_text() or ""
    except Exception as exc:  # A pypdf failure does not invalidate the native observations.
        return {"status": "EXTRACTION_FAILED", "reason": str(exc)}

    def counts(value):
        return Counter(c for c in unicodedata.normalize("NFKC", value) if not c.isspace())

    left, right = counts(native), counts(text)
    overlap = (left & right).total()
    total = left.total() + right.total()
    agreement = 2 * overlap / total if total else None
    if not total:
        status = "STRUCTURALLY_NA"
    elif agreement < .85:
        status = "EVIDENCE_CONFLICT"
    else:
        status = "MEASURED"
    return dict(status=status, text=text, native_chars=left.total(), pypdf_chars=right.total(),
                character_dice=agreement, comparison="nonspace NFKC character multiset")


def _render(page, fitz, lines):
    # Bound memory on unusual media sizes and keep this independent of OCR.
    scale = min(1., 1500 / max(page.rect.width, page.rect.height))
    matrix = fitz.Matrix(scale, scale)
    pix = page.get_pixmap(matrix=matrix, colorspace=fitz.csGRAY, alpha=False, annots=False)
    pixels = pix.samples.translate(_INK)
    dark = pixels.count(1)
    uncovered = bytearray(pixels)
    for line in lines:
        box = (fitz.Rect(line.box) * page.rotation_matrix * matrix).irect & pix.irect
        if box.is_empty:
            continue
        white = bytes(box.width)
        for y in range(box.y0, box.y1):
            at = (y - pix.y) * pix.stride + box.x0 - pix.x
            uncovered[at:at + box.width] = white
    return dict(ink_coverage=dark / max(1, len(pixels)), ink_pixels=dark,
                ink_outside_line_boxes=uncovered.count(1), render_scale=scale,
                render_size=[pix.width, pix.height], gray_threshold=220)


def _object(block, page, rank, object_id, *, discarded=False):
    lines = block.lines
    role = _ROLES.get(block.kind, block.kind)
    spans = [s for line in lines for s in line.spans]
    metadata = dict(block.metadata, kind=block.kind, title=block.title, rects=block.rects,
                    spans=spans, band=lines[0].band,
                    stream_indices=[line.stream_index for line in lines],
                    source="ocr" if lines[0].source == "ocr" else "native")
    glyphs = [i for line in lines if line.source == "native"
              for i in range(line.glyph_start, line.glyph_start + len(line.text))]
    conflicts, tree = [], None
    if role in {"caption", "equation"}:
        stream = "\n".join(row.text for row in sorted(lines, key=lambda row: row.stream_index))
        # A raised glyph may be correct in the stream but displaced by naive y sorting.
        naive = "\n".join(row.text for row in sorted(lines, key=lambda row: (row.box[1], row.box[0])))
        tree = check_math_integrity(block.text, stream, spans=spans)
        conflicts = tree["conflicts"].copy()
        if naive not in (block.text, stream):
            alternate = check_math_integrity(block.text, naive, spans=spans)
            conflicts = sorted(set(conflicts + alternate["conflicts"]))
            tree["top_left_comparison"] = alternate
        metadata.update(math_conflicts=conflicts, stream_text=stream, top_left_text=naive)
        if role == "caption":
            metadata.update(caption_metrics(block.text, spans=spans))
    cls = DiscardRegion if discarded else DocumentObject
    recovery = metadata.get("folio_recovery", {})
    return cls(
        object_id=object_id, page=page, bbox=enclosing_box([line.box for line in lines]),
        column=lines[0].column, raw_text=block.text, role=role, reading_order_rank=rank,
        normalized_text=recovery.get("normalized_text", ""),
        norm_ops_inverse_map=recovery.get("norm_ops_inverse_map", []),
        glyph_order=glyphs, metadata=metadata, conflict_evidence=conflicts,
        formula_tree=tree, review_reason=", ".join(conflicts) or None,
        applicable_fields=[role], **({"reason": block.kind} if discarded else {}),
    )


def _records(block, obj):
    for line in block.lines:
        yield dict(text=line.text, bbox=line.box, words=line.words, role=obj.role,
                   column=line.column, band=line.band, object_id=obj.object_id, source=line.source,
                   stream_index=line.stream_index, font_size=line.size)


def _reading_text(graph):
    """Keep joins beside the two original objects so both locations stay inspectable."""
    lines = defaultdict(list)
    for page in graph.pages:
        for line in page["lines"]:
            lines[line["object_id"]].append(line)
    texts, previous = [], None
    for obj in graph.objects:
        if obj.metadata.get("data_only") or obj.metadata.get("inference_frozen"):
            previous = None
            continue
        if obj.role == "heading":
            previous = None
        if obj.role != "body" or obj.metadata.get("in_references"):
            continue
        raw = obj.normalized_text if obj.metadata.get("folio_recovery") else obj.raw_text
        text = re.sub(r"(?<=[^\W\d_])[-\u2010\u00ad]\s*\n\s*(?=[a-z])", "", raw)
        text = " ".join(text.split())
        start = _NEXT.match(text)
        end = _HYPHEN.search(previous.raw_text) if previous else None
        if (start and end and start[1][0].islower() and obj.page - previous.page <= 1):
            if obj.page != previous.page or obj.column != previous.column:
                record = dict(
                    word=end[1] + start[1], from_page=previous.page, to_page=obj.page,
                    from_id=previous.object_id, to_id=obj.object_id,
                    from_bbox=previous.bbox, to_bbox=obj.bbox,
                    from_column=previous.column, to_column=obj.column,
                )
                left = lines[previous.object_id][-1]
                right = lines[obj.object_id][0]
                record["from_fragment"] = end[0]
                record["to_fragment"] = start[1]
                record["from_word_bbox"] = (left["words"] or [left])[-1]["bbox"]
                record["to_word_bbox"] = (right["words"] or [right])[0]["bbox"]
                if obj.page != previous.page:
                    graph.joined_words.append(record)
                else:
                    graph.metadata.setdefault("column_joins", []).append(record)
                    for part in (previous, obj):
                        part.metadata.setdefault("column_joins", []).append(record)
            texts[-1] = texts[-1][:-1] + text
        else:
            texts.append(text)
        previous = obj
    return "\n".join(texts)


def _structure(graph):
    sections = {}
    region = None
    targets, references = {}, defaultdict(list)
    last_table, cells = None, []
    for obj in graph.objects:
        meta = obj.metadata
        if meta.get("data_only") or meta.get("inference_frozen"):
            if region:
                meta[f"in_{region}"] = True
            continue
        if obj.role == "heading":
            if region is None and re.match(r"^[IVXLCDM]\.\s", obj.raw_text):
                meta.pop("boundary", None)
            if boundary := meta.get("boundary"):
                region = boundary
            level = meta["level"]
            sections = {k: v for k, v in sections.items() if k < level}
        if region:
            meta[f"in_{region}"] = True
        if sections:
            parent = sections[max(sections)]
            obj.parent_id = parent.object_id
            parent.child_ids.append(obj.object_id)
        if obj.role == "heading":
            sections[meta["level"]] = obj
        if obj.role == "caption":
            targets[meta["kind"], meta["number"]] = obj
        elif obj.role == "equation" and meta.get("number"):
            targets["equation", meta["number"]] = obj
        elif obj.role in {"body", "abstract"}:
            for match in re.finditer(r"\b(fig(?:ure)?|tab(?:le)?|algorithm)\.?\s*([A-Z]?\d+(?:\.\d+)*)", obj.raw_text, re.I):
                kind = {"f": "figure", "t": "table", "a": "algorithm"}[match[1][0].lower()]
                references[kind, match[2]].append(obj.object_id)
            for match in re.finditer(r"\b(?:eq(?:uation)?s?)\.?\s*\(((?:[A-Z]\.?)?\d+(?:\.\d+)*)\)",
                                     obj.raw_text, re.I):
                references["equation", match[1]].append(obj.object_id)
        if meta["kind"] == "table":
            last_table, cells = obj, []
            last_table.table_topology = {"cells": cells, "method": "rule_bounded_text_boxes"}
        elif obj.role == "table_cell" and last_table and obj.page == last_table.page:
            cells.append({"object_id": obj.object_id, "bbox": obj.bbox})
    for key, ids in references.items():
        if target := targets.get(key):
            target.back_ref_ids = list(dict.fromkeys(ids))
            target.first_ref_id = ids[0]
    graph.metadata["body_text"] = _reading_text(graph)


def _observe(page, fitz, graph, reader, ocr, panels, cross_check):
    number = page.number + 1
    report = dict(lines=[], status="disabled", regions=[], backend=None)
    if ocr:
        from .scanned_ocr import scan_page
        try:
            report = scan_page(page)
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            report.update(status="failed", reason=str(exc))
    lines = collect_lines(page, fitz, report.pop("lines"))
    native = "\n".join(row.text for row in lines if row.source == "native")
    route = "native_pdf"
    image_boxes = [tuple(item["bbox"]) for item in page.get_image_info()]
    if image_boxes or report["regions"] or report["status"] in {"unavailable", "failed"}:
        route = "mixed" if native else "ocr"
    receipt = dict(page=number, width=page.cropbox.width, height=page.cropbox.height,
                   rotation=page.rotation, rotation_matrix=list(page.rotation_matrix),
                   route=route, ocr=report, image_boxes=image_boxes, lines=[], ink_coverage=None)
    if report["status"] in {"unavailable", "partial", "failed"}:
        graph.diagnostics.append(f"Page {number}: OCR {report['status']}")
    if cross_check:
        receipt["pypdf"] = _cross_check(reader, number - 1, native)
        status = receipt["pypdf"]["status"]
        if status in {"EVIDENCE_CONFLICT", "EXTRACTION_FAILED"}:
            graph.diagnostics.append(f"Page {number}: pypdf cross-check {status}")
    else:
        receipt["pypdf"] = {"status": "disabled"}
    try:
        receipt.update(_render(page, fitz, lines))
    except (RuntimeError, ValueError, OSError) as exc:
        graph.diagnostics.append(f"Page {number}: rendering failed ({exc})")
    if not lines and receipt["ink_coverage"]:
        graph.diagnostics.append(f"Page {number}: rendered ink without extractable text")
    if panels:
        from .visual_panels import read_panels
        try:
            receipt["panels"] = read_panels(page)
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            graph.diagnostics.append(f"Page {number}: panel extraction failed ({exc})")
            receipt["panels"] = None
    _links(page, graph)
    graph.pages.append(receipt)
    return lines


def _spatial_evidence(page, graph, receipt, objects):
    """Link a geometric reading to contributing blocks, preserving alternatives."""
    from .spatial_math import reconstruct_page

    receipt["math_regions"] = []
    try:
        regions = reconstruct_page(page)
    except (AttributeError, ImportError, ValueError, RuntimeError, OSError) as exc:
        receipt["math_review_reason"] = f"spatial extraction failed ({type(exc).__name__})"
        graph.diagnostics.append(f"Page {page.number + 1}: {receipt['math_review_reason']}")
        return
    receipt["math_regions"] = regions
    for idx, region in enumerate(regions):
        left, top, right, bottom = region["bbox"]
        contributors = region["object_ids"] = []
        for obj in objects:
            x0, y0, x1, y1 = obj.bbox
            overlap = max(0, min(x1, right) - max(x0, left)) * max(0, min(y1, bottom) - max(y0, top))
            area = min((right - left) * (bottom - top), (x1 - x0) * (y1 - y0))
            if not area or overlap < .45 * area:
                continue
            contributors.append(obj.object_id)
            obj.metadata.setdefault("math_region_indices", []).append(idx)
            if obj.formula_tree is not None:
                obj.formula_tree.setdefault("spatial_candidates", []).append(
                    dict(region_index=idx, latex=region["latex"], review_reasons=region["review_reasons"])
                )
            if region["review_reasons"]:
                reasons = [obj.review_reason] if obj.review_reason else []
                obj.review_reason = ", ".join(dict.fromkeys(reasons + region["review_reasons"]))
        if not contributors:
            region["review_reasons"].append("no_matching_layout_block")


def _layout(page, fitz, graph, lines, repeated):
    number, receipt = page.number + 1, graph.pages[page.number]
    try:
        drawings = page.get_drawings()
        shapes = [tuple(d["rect"]) for d in drawings]
        receipt["drawing_count"] = len(drawings)
        receipt["drawings"] = [{"bbox": tuple(d["rect"]), "type": d.get("type"),
                                "commands": [item[0] for item in d.get("items", [])]}
                               for d in drawings]
    except (RuntimeError, ValueError) as exc:
        shapes = []
        receipt["drawing_count"] = None
        graph.diagnostics.append(f"Page {number}: drawing extraction failed ({exc})")
    layout = layout_page(page, fitz, repeated, lines=lines, shapes=shapes,
                         bookmarks=[b for b in graph.bookmarks if b["page"] == number])
    receipt.update(bands=layout.bands, body_size=layout.body_size)
    prefix = f"{graph.identity.artifact_sha256[:16]}:p{number}"
    page_start = len(graph.objects)
    for index, block in enumerate(layout.blocks):
        obj = _object(block, number, len(graph.objects), f"{prefix}:b{index}")
        graph.objects.append(obj)
        receipt["lines"].extend(_records(block, obj))
    for index, block in enumerate(layout.discarded):
        obj = _object(block, number, index, f"{prefix}:d{index}", discarded=True)
        graph.discards.append(obj)
        receipt["lines"].extend(_records(block, obj))
    _spatial_evidence(page, graph, receipt, graph.objects[page_start:])


def extract_document(
    pdf_path: str | Path | bytes, *, tex_path: str | Path | None = None,
    source_role: str = "primary", work_id: str | None = None, version_id: str | None = None,
    ocr: bool = True, panels: bool = False, cross_check: bool = True,
) -> DocumentGraph:
    """Extract immutable PDF bytes, optionally checking a reachable LaTeX project.

    Page and link numbers are one based. Original layout boxes are unrotated
    points. The metadata rectangles map onto rotated viewer images.
    """
    fitz = require_pymupdf()
    path = None if isinstance(pdf_path, bytes) else Path(pdf_path)
    data = path.read_bytes() if path else pdf_path
    digest = sha256(data).hexdigest()
    identity = WorkVersionIdentity(
        work_id=work_id or f"pdf:{digest}", version_id=version_id or digest,
        artifact_sha256=digest, source_role=source_role, origin=str(path) if path else None,
    )
    graph = DocumentGraph(identity=identity, route="native_pdf")
    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError(f"{path or 'Input'}: password-protected PDF")
        _outline(doc, graph)
        reader = None
        if cross_check:
            from pypdf import PdfReader
            try:
                reader = PdfReader(BytesIO(data))
                if len(reader.pages) != len(doc):
                    graph.diagnostics.append("PDF engines disagree on page count")
            except Exception as exc:
                graph.diagnostics.append(f"pypdf reader unavailable ({exc})")
        pages = [_observe(page, fitz, graph, reader, ocr, panels, cross_check) for page in doc]
        repeated = recurring_lines((lines, info["height"]) for lines, info in zip(pages, graph.pages))
        decisions = resolve_boundaries(
            pages, [(info["width"], info["height"]) for info in graph.pages],
            lambda number: graph.pages[number - 1]["pypdf"], repeated,
        )
        for (number, stream_index), evidence in decisions.items():
            pages[number - 1][stream_index].folio_evidence = evidence
        for page, lines in zip(doc, pages):
            _layout(page, fitz, graph, lines, repeated)
        routes = {p["route"] for p in graph.pages}
        graph.route = "mixed" if len(routes) > 1 else next(iter(routes), "native_pdf")
        graph.metadata.update(pdf_route=graph.route, page_count=len(graph.pages))
        collect_reviews(graph)
        _structure(graph)
        if tex_path is not None:
            from .source import attach_source
            attach_source(graph, tex_path)
        audit_document(graph, doc)
    coverage = []
    for receipt in graph.pages:
        anchor = Anchor(page=receipt["page"], bbox=(0, 0, receipt["width"], receipt["height"]),
                        artifact_sha256=digest)
        count = len(receipt["lines"])
        if count:
            coverage.append(FieldMeasurement(status=MeasurementStatus.MEASURED, value=count,
                                             anchors=[anchor]))
        elif receipt["ink_coverage"] == 0:
            coverage.append(FieldMeasurement(status=MeasurementStatus.VERIFIED_ABSENT, anchors=[anchor]))
        else:
            coverage.append(FieldMeasurement(status=MeasurementStatus.EXTRACTION_FAILED, anchors=[anchor]))
    graph.measurements["page_lines"] = FieldMeasurement.summarize(coverage)
    return graph
