"""Keep PDF bytes immutable and anchor editable text in a lossy Markdown copy."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from hashlib import sha256
from io import BytesIO
from itertools import groupby
from pathlib import Path
import re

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
    size: float = 0
    bold: bool = False


@dataclass
class _Block:
    text: str
    kind: str = "paragraph"
    title: str | None = None
    metadata: dict = field(default_factory=dict)
    rects: list[list[float]] = field(default_factory=list)


_CAPTION = re.compile(
    r"^(?P<kind>fig(?:ure)?|tab(?:le)?)\.?\s*(?P<number>[A-Z]?\d+(?:\.\d+)*[a-z]?|[IVXLCDM]+)"
    r"(?:\s*(?P<separator>[.:|–—-])\s*|\s+(?=(?-i:[A-Z]))|$)", re.I
)
_HEADING = re.compile(r"^(\d+(?:\.\d+)*|[IVXLCDM]+|[A-Z](?:\.\d+)+|[A-Z](?=\.))[.)]?\s+(.+)$")
_ABSTRACT = re.compile(r"^(?:abstract|摘要)(?:$|\s*[:.：–—-])", re.I)
_TOP = re.compile(
    r"(?:introduction|background|related work|prior work|preliminaries|overview|motivation|"
    r"problem (?:formulation|statement)|(?:materials and )?methods?|methodology|approach|"
    r"model|analysis|theory|main results?|(?:experimental )?(?:setup|results?|evaluation)|"
    r"experiments?(?: and results)?|discussion|results and discussion|conclusions?(?: and future work)?|"
    r"limitations?|future work|broader impact|acknowledg[e]?ments?|data availability|"
    r"引言|绪论|相关工作|背景|方法|实验|结果|讨论|结论|致谢)", re.I
)
_REFERENCES = re.compile(r"references|bibliography|literature cited|参考文献", re.I)
_APPENDIX = re.compile(
    r"append(?:ix|ices)(?:\s+[A-Z0-9]+)?(?:\s*[:.–—-]\s*.+|\s+[A-Z].*)?"
    r"|supplementary (?:material|information)|附录.*"
    r"|(?-i:[A-Z]\.\s+[A-Z0-9“‘\"'(].{0,119})", re.I
)
_BIB_LINE = re.compile(
    r"^[A-Z]\.\s+(?:[A-Z][\w’-]+,|[A-Z]\.|[A-Z][\w’-]+\s+(?:and|&)\s+[A-Z]\.)"
    r"|\b(?:pp\.|vol\.|volume\b|proceedings\b|arxiv:|doi:|https?://|in\s+(?-i:[A-Z]{3,})\b)"
    r"|\b(?:and|or|of|for|with|in|to|on|by|from|the|a|an|as|at)$|[.,:;]$", re.I
)
_TAG = re.compile(r"\(([A-Z]?\d+(?:\.\d+)*[a-z]?)\)\s*$")


def _lettered_appendix(text: str) -> bool:
    # A wrapped citation can begin with the last author's initial and a title.
    if text[1:2] != "." or not _APPENDIX.fullmatch(text) or _BIB_LINE.search(text):
        return False
    # A sentence or a formula split after a capital can mimic a heading.
    return not re.search(r"\.\s+[A-Z]|[=≤≥→].*,\s+[a-z]", text[2:])


def _math_fragment(text: str) -> bool:
    # MuPDF emits large operators and their lower limits on separate baselines.
    return (
        len(text) < 2
        or bool(re.fullmatch(r"[ijklmnrst]\s*=\s*[01]|[^\w]+|[∫∑∏][\ufe00-\ufe0f]?\w{0,2}", text))
        or bool(re.search(r"^[=≈≠≤≥∝⇒⇔]|[=≈≠≤≥∝⇒⇔]$", text))
    )


def _equation(text: str) -> bool:
    if text.startswith(("$$", r"\[")):
        return True
    if _math_fragment(text):
        return False
    # Avoid treating an inline relation embedded in prose as a display.
    if not (re.search(r"[=≈≠≤≥<>∑∏∫∝±√∞∈→∼≡^]|(?<=\w)\s*[+*/−]\s*(?=\w)", text)
            or re.fullmatch(r"[\w.]+\([^()]+\)\s*\([A-Z]?\d+(?:\.\d+)*[a-z]?\)", text)):
        return False
    prose = re.findall(r"[a-zA-Z]{4,}", text)
    return len(prose) <= 2 and not re.search(r"\b[A-Za-z]{2,}\s+[A-Za-z]{2,}\b", text)


def _classify(line: _Line, body_size: float) -> _Block:
    text = line.text
    if _ABSTRACT.match(text):
        return _Block(text, "abstract", "Abstract")
    if match := _CAPTION.match(text):
        caption = text[match.end():]
        if match["separator"] or not re.match(
            r"(?:shows?|illustrates?|reports?|presents?|depicts?|is|was|provides?)\b", caption, re.I
        ):
            kind = "figure" if match["kind"].lower().startswith("fig") else "table"
            return _Block(text, kind, metadata={"caption": caption, "number": match["number"]})
    lettered = _lettered_appendix(text)
    if not lettered and _equation(text):
        tag = _TAG.search(text)
        return _Block(text, "equation", metadata={"number": tag[1]} if tag else {})

    numbered = _HEADING.match(text)
    title = (numbered[2] if numbered else text).strip().rstrip(":：")
    styled = line.bold or (body_size and line.size > body_size * 1.09)
    # A bare "I" can be the subject of a sentence. Require typography,
    # punctuation or a conventional heading before treating it as Roman 1.
    if (numbered and numbered[1] == "I" and text[1].isspace() and not styled
            and not (_TOP.fullmatch(title) or _REFERENCES.fullmatch(title))):
        return _Block(text)
    if numbered and text[1:2] == "." and numbered[1].isalpha() and not lettered and not styled:
        return _Block(text)
    short = (
        len(title) <= 120 and len(title.split()) <= 16
        and not text.endswith((".", "!", ";", "。"))
        and (not text.endswith("?") or numbered is not None)
    )
    boundary = None
    if lettered:
        boundary = "appendix"
    elif _REFERENCES.fullmatch(title):
        boundary = "references"
    elif short and _APPENDIX.fullmatch(title) and title[1:2] != ".":
        boundary = "appendix"
    if boundary or _TOP.fullmatch(title) or (
        short and (styled or (numbered and title[0:1].isupper()) or
                   (len(title) > 3 and title.isupper() and " " in title))
    ):
        metadata = {"level": 2 + (numbered[1].count(".") if numbered else 0)}
        if numbered:
            metadata["section_number"] = numbered[1]
        if boundary:
            metadata["boundary"] = boundary
        return _Block(text, "section", title, metadata)
    return _Block(text)


def _structure(lines: list[_Line], body_size: float, rectangle):
    """Split structural transitions even inside a single MuPDF text block."""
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
        part = _classify(line, body_size)
        prev = blocks[-1] if blocks else None
        if prev and prev.kind == "equation" and (tag := _TAG.fullmatch(line.text)):
            prev.metadata["number"] = tag[1]
        elif not (prev and part.kind == "paragraph" and prev.kind in
                  ("paragraph", "abstract", "figure", "table")):
            finish()
            blocks.append(part)
        parts.append(line.text)
        if rect := rectangle(line):
            blocks[-1].rects.append(rect)
    finish()
    return blocks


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


def _pair_tags(lines: list[_Line], width: float) -> list[_Line]:
    """Pair detached tags with nearby formulas before sorting the columns."""
    tags = [line for line in lines if _TAG.fullmatch(line.text)]
    if not tags:
        return _reading_order(lines, width)
    # The largest possible vertical tolerance fits in one neighbouring bucket.
    step = max(1., max(line.size for line in lines) * .5)
    rows = defaultdict(list)
    for line in lines:
        if _equation(line.text):
            rows[int(line.box[3] // step)].append(line)
    paired = {}
    removed = set()
    for tag in tags:
        row = int(tag.box[3] // step)
        candidates = (
            line for key in (row - 1, row, row + 1) for line in rows.get(key, ())
            if id(line) not in paired and line.box[2] <= tag.box[0]
            and abs(line.box[3] - tag.box[3]) <= max(tag.size, line.size) * .5
        )
        if formula := max(candidates, key=lambda line: line.box[2], default=None):
            paired[id(formula)] = tag
            removed.add(id(tag))
    ordered = []
    for line in _reading_order([item for item in lines if id(item) not in removed], width):
        ordered.append(line)
        if id(line) in paired:
            ordered.append(paired[id(line)])
    return ordered


def _page_lines(info) -> list[_Line]:
    lines = []
    for i, block in enumerate(info["blocks"]):
        for line in block.get("lines", []):
            text = "".join(span["text"] for span in line["spans"]).strip()
            if text:
                span = max(line["spans"], key=lambda s: len(s["text"]))
                lines.append(_Line(i, text, line["bbox"], round(span["size"], 1),
                                   bool(span["flags"] & 16)))
    return lines


def _margin_key(line: _Line, height: float) -> tuple[int, str] | None:
    y = (line.box[1] + line.box[3]) / (2 * height)
    if y <= .09 or y >= .91:
        text = " ".join(line.text.casefold().split())
        if len(text) >= 4 and not text.isdecimal():
            return round(100 * y), text
    return None


def _repeated_margins(doc, fitz) -> frozenset[tuple[int, str]]:
    """Count a running line at most once per page and only at the same height."""
    counts = Counter()
    if len(doc) >= 2:
        for page in doc:
            info = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
            counts.update({
                key for line in _page_lines(info) if (key := _margin_key(line, info["height"]))
            })
    return frozenset(key for key, count in counts.items() if count >= 2)


def _submission_numbers(lines: list[_Line], width: float) -> set[int]:
    """Identify margin labels before a gutter label can split a two-column band."""
    labels = set()
    gutter = []
    for line in lines:
        if not re.fullmatch(r"[0-9]{3,4}", line.text):
            continue
        x = (line.box[0] + line.box[2]) / (2 * width)
        if x <= .105 or x >= .895:
            labels.add(id(line))
        elif abs(x - .5) <= .04:
            gutter.append(line)
    # A lone year or table cell can be centred. Look for zero padding or a
    # sequence of aligned labels before removing numbers inside the page.
    for line in gutter:
        if line.text.startswith("0") or any(
            abs(other.box[0] - line.box[0]) < 6 and abs(int(other.text) - int(line.text)) == 1
            for other in gutter
        ):
            labels.add(id(line))
    return labels


def _layout(page, fitz, repeated_margins=frozenset()):
    info = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
    lines = _page_lines(info)
    labels = _submission_numbers(lines, info["width"])
    lines = [
        line for line in lines if id(line) not in labels
        and _margin_key(line, info["height"]) not in repeated_margins
    ]

    # Extracted coordinates are unrotated. Overlays must follow the rendered PNG.
    bounds, rotation = page.rect, page.rotation_matrix
    width, height = bounds.width, bounds.height
    # A separate right-aligned equation number must travel with its formula,
    # otherwise the layout sorter may send every tag to a fictitious column.
    ordered = _pair_tags(lines, info["width"])
    sizes = Counter()
    for line in ordered:
        sizes[line.size] += len(line.text)
    body_size = sizes.most_common(1)[0][0] if sizes else 0

    def rectangle(line):
        rect = (fitz.Rect(line.box) * rotation) & bounds
        if not rect.is_empty:
            return [rect.x0 / width, rect.y0 / height, rect.x1 / width, rect.y1 / height]

    for _, group in groupby(
        ordered, key=lambda line: (line.block, line.box[0] >= info["width"] / 2)
    ):
        yield from _structure(list(group), body_size, rectangle)


def _plain_blocks(text: str):
    """Keep explicit paragraph gaps and unambiguous wrapped continuations."""
    lines = []
    for raw in text.splitlines():
        part = raw.strip()
        # pypdf often emits just one newline even between separate blocks.
        # Don't absorb a fresh sentence into the preceding caption.
        if lines and (not part or not part[0].islower()
                      or lines[-1].text.endswith((".", "!", "?", "。", "！", "？"))):
            yield from _structure(lines, 0, lambda line: None)
            lines.clear()
        if part:
            lines.append(_Line(0, part, (0, 0, 0, 0)))
    yield from _structure(lines, 0, lambda line: None)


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
            if text.strip() and (y < height * .08 or re.fullmatch(r"\s*\d{3,4}\s*", text)):
                fragments.append(_Line(0, text.strip(), (x, y, x, y)))

        text = page.extract_text(visitor_text=visit) or ""
        labels = _submission_numbers(fragments, width)
        numbers = Counter(f.text for f in fragments if id(f) in labels)
        headers = {f.text: key for f in fragments if (key := _margin_key(f, height))}
        counts.update(set(headers.values()))
        pages.append((text, numbers, headers))
    for text, numbers, headers in pages:
        keep = []
        for raw in text.splitlines():
            value = raw.strip()
            if numbers[value]:
                numbers[value] -= 1
            elif counts[headers.pop(value, None)] < 2:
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
        for blocks in _plain_pages(reader):
            yield blocks, None
        return

    with fitz.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError(f"{source.path}: password-protected PDF")
        repeated_margins = _repeated_margins(doc, fitz)
        for number, page in enumerate(doc, 1):
            blocks = list(_layout(page, fitz, repeated_margins))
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


def _join_labels(blocks):
    """MuPDF often puts a standalone label and its content in separate blocks."""
    pending = None
    for block in blocks:
        if pending and block.kind == "paragraph":
            if pending.kind == "equation" and (tag := _TAG.fullmatch(block.text)):
                pending.metadata["number"] = tag[1]
            elif pending.kind in ("figure", "table") and not pending.metadata["caption"]:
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
        for block in _join_labels(blocks):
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
            read_only=reference,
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
