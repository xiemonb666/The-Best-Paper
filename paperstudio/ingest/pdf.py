"""Keep PDF bytes immutable and anchor editable text in a lossy Markdown copy."""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from itertools import groupby
from pathlib import Path

from paperstudio.models import IngestResult, SourceFile, StructuralNode

from .common import SourceMap


_LOSS = (
    "Lossy PDF reconstruction. Verify reading order, equations, tables and figures "
    "against the original PDF. Edits apply only to Markdown."
)


def _pymupdf():
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf  # PyMuPDF < 1.24
        except ImportError:
            return None
    return pymupdf


@dataclass
class _Line:
    block: int
    text: str
    box: tuple[float, float, float, float]


def _reading_order(lines: list[_Line], width: float) -> list[_Line]:
    """Read each band between spanning lines down the left, then the right."""
    # MuPDF can put both columns of one row in the *same* text block.
    # Sort lines before reassembling contiguous runs of a block.
    lines.sort(key=lambda line: (line.box[1], line.box[0]))
    band, ordered = [], []

    def flush_band():
        left = [line for line in band if line.box[0] < width / 2]
        right = [line for line in band if line.box[0] >= width / 2]
        # A right-aligned header followed by short single-column lines
        # is not evidence of two columns. Require vertical overlap.
        if (
            left
            and right
            and left[0].box[1] < right[-1].box[3]
            and right[0].box[1] < left[-1].box[3]
        ):
            ordered.extend(left + right)
        else:
            ordered.extend(band)
        band.clear()

    for line in lines:
        x0, _, x1, _ = line.box
        if x0 < width / 2 < x1:
            flush_band()
            ordered.append(line)
        else:
            band.append(line)
    flush_band()
    return ordered


def _layout(page, fitz):
    info = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
    lines = []
    for i, block in enumerate(info["blocks"]):
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                lines.append(_Line(i, text, line["bbox"]))

    # Extracted coordinates are unrotated. Overlays must follow the rendered PNG.
    bounds, rotation = page.rect, page.rotation_matrix
    width, height = bounds.width, bounds.height
    ordered = _reading_order(lines, info["width"])
    for _, group in groupby(
        ordered, key=lambda line: (line.block, line.box[0] >= info["width"] / 2)
    ):
        texts, rects = [], []
        for line in group:
            texts.append(line.text)
            rect = fitz.Rect(line.box) * rotation
            rect &= bounds
            if not rect.is_empty:
                rects.append([rect.x0 / width, rect.y0 / height, rect.x1 / width, rect.y1 / height])
        yield "\n".join(texts), rects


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
        for page in reader.pages:
            text = (page.extract_text() or "").strip()
            yield [(text, [])] if text else [], None
        return

    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError(f"{source.path}: password-protected PDF")
        for number, page in enumerate(doc, 1):
            blocks = list(_layout(page, fitz))
            side = "after" if source.path.startswith("comparison/") else "before"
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


def _add_document(result: IngestResult, path: Path, role: str, render_dir: Path):
    reference = role == "comparison"
    prefix = "comparison/" if reference else ""
    data = path.read_bytes()
    if b"%PDF-" not in data[:1024]:
        raise ValueError(f"{path.name}: missing PDF header")
    original = _source(prefix + path.name, data, pdf=True)
    markdown = [f"> {_LOSS}\n\n"]
    cursor = len(markdown[0])
    spans = []
    pages = _pages(original, data, render_dir, result)
    for number, (blocks, render_path) in enumerate(pages, 1):
        heading = f"## Page {number}\n\n"
        markdown.append(heading)
        cursor += len(heading)
        if not blocks:
            result.warnings.append(
                f"{original.path}, page {number}: no extractable text. No OCR performed."
            )
        for text, rects in blocks:
            spans.append((cursor, text, number, rects, render_path))
            markdown.append(text + "\n\n")
            cursor += len(text) + 2

    encoded = "".join(markdown).encode("utf-8")
    draft = _source(prefix + result.entrypoint, encoded, read_only=reference)
    occurrence = f"{draft.id}:1"
    draft.occurrence_ids.append(occurrence)
    result.files.extend([original, draft])
    result.objects.update({original.id: data, draft.id: encoded})
    offsets = SourceMap(encoded)
    for start, text, page, rects, render_path in spans:
        anchor = offsets.anchor(draft.id, start, start + len(text), occurrence_id=occurrence)
        anchor.pdf_page = page
        anchor.pdf_rects = rects
        node = StructuralNode(
            type="paragraph",
            order_index=len(result.nodes),
            text=text,
            anchor=anchor,
            read_only=reference,
            metadata={
                "pdf_file_id": original.id,
                "pdf_role": role,
                "render_path": render_path,
                "lossy": True,
            },
        )
        node.anchor.node_id = node.id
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
