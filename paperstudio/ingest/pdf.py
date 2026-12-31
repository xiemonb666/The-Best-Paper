"""Keep PDF bytes immutable and anchor editable text in a lossy Markdown copy."""

from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from typing import get_args

from paperstudio.docgraph import DocumentObject
from paperstudio.docgraph.boundaries import heading_candidate
from paperstudio.docgraph.review import mark_untrusted
from paperstudio.docgraph.layout import (
    _CAPTION, _TAG, _Block, _Line, _classify, _margin_key, _ordered,
    _lettered_appendix as _lettered_appendix, _math_fragment as _math_fragment,
    page_lines, repeated_margins,
)
from paperstudio.docgraph.math_check import caption_metrics, check_math_integrity, math_run_count
from paperstudio.models import IngestResult, NodeType, SourceFile, StructuralNode

from .common import SourceMap

# Compatibility exports for the physical page inventory.
_page_lines = page_lines
_repeated_margins = repeated_margins
_NODE_KINDS = frozenset(get_args(NodeType))


_LOSS = (
    "Lossy PDF reconstruction. Verify reading order, equations, tables and figures "
    "against the original PDF. Edits apply only to Markdown."
)
_NOTICE = f"> {_LOSS}"


def _page_banner(number):
    return f"## Page {number}"


def reconstruction_markers(state, originals) -> list[StructuralNode]:
    """Recover generated read-only spans for audit, outside the editable node list.

    Walk the immutable draft in lockstep with its original PDF anchors. This
    keeps authored lookalikes as content and supports old projects and blank
    pages. Never search a revised manuscript for banner-shaped strings.
    """
    if state.project.format not in {"pdf", "pdf_compare"} or state.project.entrypoint != "reconstruction.md":
        return []
    draft = next(f for f in state.files if f.path == state.project.entrypoint)
    source = SourceMap(originals[draft.id])
    if source.sha256 != draft.sha256 or len(draft.occurrence_ids) != 1:
        raise ValueError("Invalid PDF reconstruction identity")
    contents = iter(sorted((n for n in state.nodes if n.anchor.source_file_id == draft.id),
                           key=lambda n: n.anchor.char_start))
    node = next(contents, None)
    markers, cursor, page = [], 0, 0
    while cursor < len(source.text):
        if node and node.anchor.char_start == cursor:
            end = node.anchor.char_end
            if (not page or node.anchor.pdf_page != page or node.anchor.source_sha256 != source.sha256
                    or end <= cursor or source.text[cursor:end] != node.text):
                raise ValueError("Inconsistent PDF reconstruction content anchor")
            node = next(contents, None)
        else:
            page = len(markers)
            text = _page_banner(page) if page else _NOTICE
            end = cursor + len(text)
            if source.text[cursor:end] != text:
                raise ValueError("Unexpected gap in original PDF reconstruction")
            anchor = source.anchor(draft.id, cursor, end, occurrence_id=draft.occurrence_ids[0])
            anchor.pdf_page = page or None
            marker = StructuralNode(
                id=f"pdf-marker-{draft.id}-{page}", type="other", text=text, anchor=anchor,
                order_index=len(markers), read_only=True,
                metadata={"pdf_generated": "page_banner" if page else "loss_notice", "pdf_role": "primary"},
            )
            marker.anchor.node_id = marker.id
            markers.append(marker)
        if source.text[end:end + 2] != "\n\n":
            raise ValueError("Missing original PDF reconstruction separator")
        cursor = end + 2
    if node or len(markers) < 2:
        raise ValueError("Incomplete PDF reconstruction ledger")
    return markers


def _pymupdf():
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # PyMuPDF < 1.24
        except ImportError:
            return None
    return pymupdf


def _structure(lines: list[_Line]):
    """Split structural transitions within a text-only fallback paragraph."""
    blocks = []
    parts = []

    def finish():
        if len(parts) > 1:
            block = blocks[-1]
            block.text = "\n".join(parts)
            if "caption" in block.metadata:
                parts[0] = block.metadata["caption"]
                block.metadata["caption"] = "\n".join(parts).strip()
        parts.clear()

    for line in lines:
        part = _classify(line, 0)
        prev = blocks[-1] if blocks else None
        if prev and prev.kind == "equation" and (tag := _TAG.fullmatch(line.text)):
            prev.metadata["number"] = tag[1]
        elif not (prev and part.kind == "paragraph" and prev.kind in
                  ("paragraph", "abstract", "figure", "table", "algorithm")):
            finish()
            blocks.append(part)
        parts.append(line.text)
    finish()
    return blocks


def _reading_order(lines: list[_Line], width: float) -> list[_Line]:
    """Shared band ordering for the physical page inventory and PDF ingestion."""
    return _ordered(lines, width)[0]


# Kept for callers of the pre-graph helper. Ordering now also pairs detached tags.
_pair_tags = _reading_order


def _submission_numbers(lines: list[_Line], width: float) -> set[int]:
    """Require aligned, consecutive labels, even at the outer margins."""
    labels = set()
    candidates = defaultdict(list)
    for line in lines:
        if not re.fullmatch(r"[0-9]{3,4}", line.text):
            continue
        x = (line.box[0] + line.box[2]) / (2 * width)
        if x <= .105 or x >= .895 or abs(x - .5) <= .04:
            candidates[int(line.text)].append(line)
    # A wrapped threshold, year or table cell may share a label's x position.
    # Check the vertical direction and spacing as well as the numeric sequence.
    for value, rows in candidates.items():
        for line in rows:
            for other in candidates.get(value + 1, ()):
                if (abs(other.box[0] - line.box[0]) < 6
                        and 0 < other.center - line.center <= 3 * max(line.size, other.size, 10)):
                    labels.update((id(line), id(other)))
    return labels


def _graph_block(obj: DocumentObject) -> _Block:
    """Project a graph block without changing the text its Markdown anchor covers."""
    metadata = dict(obj.metadata)
    kind = metadata.pop("kind")
    title = metadata.pop("title", None)
    rects = metadata.pop("rects", [])
    # Keep the measured runs. Copying every font dictionary into every undo
    # snapshot would dwarf the manuscript and duplicate the immutable PDF.
    if spans := metadata.pop("spans", None):
        metadata["math_run_count"] = math_run_count(spans)
    if kind not in _NODE_KINDS:
        kind = "other"
    if obj.first_ref_id:
        metadata.update(docgraph_first_ref_id=obj.first_ref_id, docgraph_back_ref_ids=obj.back_ref_ids)
    if obj.review_reason:
        metadata["docgraph_review_reason"] = obj.review_reason
    metadata.update(
        docgraph_role=obj.role,
        docgraph_object_id=obj.object_id,
        bbox_pt=list(obj.bbox),
        column=obj.column,
        pipeline_version=obj.pipeline_version,
        reading_order_rank=obj.reading_order_rank,
        normalized_text=obj.normalized_text,
    )
    if metadata.get("folio_recovery") or metadata.get("pending_review"):
        metadata.update(raw_text=obj.raw_text, norm_ops_inverse_map=obj.norm_ops_inverse_map)
    text = obj.normalized_text if metadata.get("folio_recovery") else obj.raw_text
    return _Block(text, kind, title, metadata, rects)


def _plain_blocks(text: str):
    """Keep explicit paragraph gaps and unambiguous wrapped continuations."""
    lines = []
    for raw in text.splitlines():
        part = raw.strip()
        # pypdf often emits just one newline even between separate blocks.
        # Don't absorb a fresh sentence into the preceding caption.
        if not part and lines and _CAPTION.match(lines[0].text):
            continue
        if lines and (not part or not part[0].islower()
                      or lines[-1].text.endswith((".", "!", "?", "。", "！", "？"))):
            yield from _structure(lines)
            lines.clear()
        if part:
            lines.append(_Line(0, part, (0, 0, 0, 0)))
    yield from _structure(lines)


def _plain_pages(reader):
    """Use pypdf's text origins as hints, retaining its reconstructed line breaks."""
    pages = []
    counts = Counter()
    for page in reader.pages:
        box = page.cropbox
        width, height = float(box.width), float(box.height)
        fragments = []

        def visit(text, cm, tm, font, size):
            # Transform the text origin into unrotated, crop-relative coordinates.
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4] - float(box.left)
            y = float(box.top) - (tm[4] * cm[1] + tm[5] * cm[3] + cm[5])
            if text.strip():
                fragments.append(_Line(0, text.strip(), (x, y, x, y), size))

        text = page.extract_text(visitor_text=visit) or ""
        labels = _submission_numbers(fragments, width)
        # Match the exact occurrence. Removing the first line with the same
        # string can delete a body result that precedes its margin namesake.
        occurrences = Counter()
        margins = {}
        for fragment in fragments:
            value = fragment.text
            occurrences[value] += 1
            key = _margin_key(fragment, height) if fragment.center < height * .08 else None
            if id(fragment) in labels or key:
                margins[value, occurrences[value]] = key
        counts.update({key for key in margins.values() if key})
        pages.append((text, margins, {value: occurrences[value] for value, _ in margins}))
    for text, margins, occurrences in pages:
        keep = []
        lines = text.splitlines()
        totals = Counter(raw.strip() for raw in lines)
        seen = Counter()
        for raw in lines:
            value = raw.strip()
            seen[value] += 1
            occurrence = value, seen[value]
            # Text fragments need not be in one-to-one correspondence with
            # reconstructed lines. Retain ambiguity instead of guessing.
            if occurrence in margins and totals[value] == occurrences[value]:
                key = margins[occurrence]
                if key is None or counts[key] >= 2:
                    continue
            keep.append(raw)
        yield list(_plain_blocks("\n".join(keep)))


def _pages(source: SourceFile, data: bytes, render_dir: Path, result: IngestResult):
    from .pdf_locator import _render_page

    warnings = result.warnings
    fitz = _pymupdf()
    if fitz is None:
        from pypdf import PdfReader

        warnings.append(
            f"{source.path}: PyMuPDF unavailable. pypdf text-only fallback loses "
            "page images, bounding boxes and two-column reading order."
        )
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError(f"{source.path}: password-protected PDF")
        for number, blocks in enumerate(_plain_pages(reader), 1):
            blocks = list(_join_labels(blocks))
            mark_untrusted(blocks)
            if blocks and (head := heading_candidate(blocks[0].text.splitlines()[0])) and head["prefix"]:
                reason = "text-only extraction cannot confirm a folio boundary"
                blocks[0].metadata.update(inference_frozen=True, pending_review=dict(
                    page=number, bbox=None, status="EXTRACTION_FAILED", reason=reason,
                    raw_text=blocks[0].text, artifact_sha256=source.sha256,
                ))
                warnings.append(f"{source.path}, page {number}: pending review ({reason}).")
            yield blocks, None
        return

    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError(f"{source.path}: password-protected PDF")
        from paperstudio.docgraph.extractor import extract_document

        comparison = source.path.startswith("comparison/")
        graph = extract_document(data, source_role="comparison" if comparison else "primary")
        by_page = defaultdict(list)
        joined = defaultdict(list)
        for evidence in graph.joined_words:
            joined[evidence["from_id"]].append(evidence)
            joined[evidence["to_id"]].append(evidence)
        for obj in graph.objects:
            block = _graph_block(obj)
            # Consumers of IngestResult do not retain the whole graph. Preserve
            # the spatial alternatives alongside the original Markdown anchor.
            if indices := block.metadata.get("math_region_indices"):
                regions = graph.pages[obj.page - 1]["math_regions"]
                block.metadata["math_candidates"] = [
                    {key: regions[i][key] for key in ("latex", "bbox", "number", "review_reasons", "object_ids")}
                    for i in indices
                ]
            if obj.object_id in joined:
                block.metadata["joined_words"] = joined[obj.object_id]
            by_page[obj.page].append(block)
        warnings.extend(f"{source.path}: {message}" for message in graph.diagnostics)
        for number, page in enumerate(doc, 1):
            blocks = by_page[number]
            side = "after" if comparison else "before"
            try:
                info = _render_page(page, render_dir, side, 2.0, fitz)
                result.pdf_pages.append(info)
                render_path = f"artifacts/render/{info.image_filename}"
            except (OSError, RuntimeError, ValueError) as exc:
                warnings.append(f"{source.path}, page {number}: rendering failed ({exc}).")
                render_path = None
            yield blocks, render_path


def _source(path: str, data: bytes, *, pdf=False, read_only=False) -> SourceFile:
    return SourceFile(
        path=path,
        sha256=sha256(data).hexdigest(),
        size_bytes=len(data),
        encoding=None if pdf else "utf-8",
        media_type="application/pdf" if pdf else "text/markdown",
        read_only=pdf or read_only,
    )


def _join_labels(blocks):
    """Join standalone labels and text in the pypdf-only fallback."""
    pending = None
    for block in blocks:
        if pending and block.kind == "paragraph":
            if pending.kind == "equation" and (tag := _TAG.fullmatch(block.text)):
                pending.metadata["number"] = tag[1]
            elif pending.kind in ("figure", "table", "algorithm") and not pending.metadata["caption"]:
                pending.metadata["caption"] = block.text
            elif not (pending.kind == "abstract" and re.fullmatch(r"abstract[:.]?|摘要[:：]?",
                                                                 pending.text, re.I)):
                yield pending
                pending = block
                continue
            pending.text += "\n" + block.text
            pending.rects.extend(block.rects)
            continue
        if pending:
            yield pending
        pending = block
    if pending:
        yield pending


def _add_document(result: IngestResult, path: Path, role: str, render_dir: Path):
    reference = role == "comparison"
    prefix = "comparison/" if reference else ""
    data = path.read_bytes()
    if b"%PDF-" not in data[:1024]:
        raise ValueError(f"{path.name}: missing PDF header")
    original = _source(prefix + path.name, data, pdf=True)
    markdown = [_NOTICE + "\n\n"]
    cursor = len(markdown[0])
    spans = []
    pages = _pages(original, data, render_dir, result)
    for number, (blocks, render_path) in enumerate(pages, 1):
        heading = _page_banner(number) + "\n\n"
        markdown.append(heading)
        cursor += len(heading)
        if not blocks:
            result.warnings.append(
                f"{original.path}, page {number}: no extractable text."
            )
        for block in blocks:
            if "caption" in block.metadata and "pdf_tokens" not in block.metadata:
                caption = block.metadata["caption"]
                block.metadata.update(caption_metrics(caption))
                block.metadata["math_conflicts"] = check_math_integrity(caption)["conflicts"]
            text = block.text
            spans.append((cursor, block, number, render_path))
            markdown.append(text + "\n\n")
            cursor += len(text) + 2

    encoded = "".join(markdown).encode("utf-8")
    draft = _source(prefix + result.entrypoint, encoded, read_only=reference)
    occurrence = f"{draft.id}:1"
    draft.occurrence_ids.append(occurrence)
    result.files.extend([original, draft])
    result.objects.update({original.id: data, draft.id: encoded})
    offsets = SourceMap(encoded)
    region = None
    sections = {}
    for start, block, page, render_path in spans:
        text = block.text
        anchor = offsets.anchor(draft.id, start, start + len(text), occurrence_id=occurrence)
        anchor.pdf_page = page
        anchor.pdf_rects = block.rects
        # "I. Introduction" is Roman numbering in the main body, whereas
        # "I. More proofs" after the bibliography is an appendix letter.
        if (region is None and block.metadata.get("boundary") == "appendix"
                and re.match(r"^[IVXLCDM]\.\s", text)):
            del block.metadata["boundary"]
        if boundary := block.metadata.get("boundary"):
            region = boundary
        if region:
            block.metadata[f"in_{region}"] = True
            if region == "appendix":
                block.metadata["zone"] = "appendix"
        if block.kind == "section":
            level = block.metadata["level"]
            sections = {k: v for k, v in sections.items() if k < level}
        node = StructuralNode(
            type=block.kind,
            title=block.title,
            section_number=block.metadata.get("section_number"),
            parent_id=sections[max(sections)] if sections else None,
            order_index=len(result.nodes),
            text=text,
            anchor=anchor,
            read_only=reference or bool(block.metadata.get("inference_frozen") or block.metadata.get("data_only")),
            metadata={
                "pdf_file_id": original.id,
                "pdf_role": role,
                "render_path": render_path,
                "lossy": True,
                **block.metadata,
            },
        )
        node.anchor.node_id = node.id
        if block.kind == "section":
            sections[level] = node.id
        result.nodes.append(node)


def ingest_pdf(
    path: str | Path,
    *,
    compare_path: str | Path | None = None,
    render_dir: str | Path | None = None,
) -> IngestResult:
    """Ingest an editable primary and an optional read-only comparison copy.

    For project ingestion pass the project's artifacts/render directory.
    Comparison opcodes describe block-level changes from primary to comparison.
    """
    path = Path(path)
    if path.suffix.lower() != ".pdf" or (
        compare_path is not None and Path(compare_path).suffix.lower() != ".pdf"
    ):
        raise ValueError("PDF ingestion requires .pdf inputs")
    output = Path(render_dir) if render_dir is not None else path.parent / "artifacts" / "render"
    result = IngestResult(
        format="pdf" if compare_path is None else "pdf_compare",
        entrypoint="reconstruction.md",
        files=[],
        nodes=[],
        objects={},
        warnings=[_LOSS],
        bib_keys=[],
    )
    _add_document(result, path, "primary", output)
    if compare_path is not None:
        boundary = len(result.nodes)
        _add_document(result, Path(compare_path), "comparison", output)
        primary, comparison = result.nodes[:boundary], result.nodes[boundary:]
        diff = SequenceMatcher(None, [n.text for n in primary], [n.text for n in comparison])
        for status, i, j, k, m in diff.get_opcodes():
            for node in primary[i:j] + comparison[k:m]:
                node.metadata["comparison_status"] = status
    return result
