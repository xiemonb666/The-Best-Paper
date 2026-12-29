"""Map review spans onto the original PDF in normalized PNG coordinates."""
from __future__ import annotations

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
import re
from typing import Literal
from unicodedata import normalize
import warnings

from paperstudio.models import PdfPageInfo

from .pdf import _pymupdf

Side = Literal["before", "after"]
Confidence = Literal["exact", "sentence_span", "approximate", "unmatched"]
Match = tuple[int | None, list[list[float]], Confidence]


def _render_page(page, render_dir: Path, side: Side, scale: float, fitz) -> PdfPageInfo:
    if side not in ("before", "after") or not scale > 0:
        raise ValueError("Invalid rendering side or scale")
    render_dir.mkdir(parents=True, exist_ok=True)
    name = f"{side}_p{page.number + 1:03d}.png"
    pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    (render_dir / name).write_bytes(pixmap.tobytes("png"))
    return PdfPageInfo(page=page.number + 1, width=page.rect.width, height=page.rect.height,
                       side=side, image_filename=name)


def render_pdf_pages(pdf_bytes: bytes, render_dir: Path, *, side: Side = "before",
                     scale: float = 2.0) -> list[PdfPageInfo]:
    """Dimensions are in PDF points, independent of rasterization scale."""
    fitz = _pymupdf()
    if fitz is None:
        warnings.warn("PyMuPDF unavailable. PDF previews disabled.", RuntimeWarning, stacklevel=2)
        return []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        if doc.needs_pass or not len(doc):
            raise ValueError("Password-protected or empty PDF")
        return [_render_page(page, render_dir, side, scale, fitz) for page in doc]


_DROP = re.compile(
    r"\\(?:[a-zA-Z]*cite[a-zA-Z]*|(?:auto|eq|page|c|C|name|v)?ref|label|begin|end|parbox|"
    r"includegraphics|hspace|vspace)\*?(?![a-zA-Z])(?:\s*\[[^\]]*\])*\s*\{(?:[^{}]|\{[^{}]*\})*\}"
)


def strip_latex_for_pdf_match(text: str) -> str:
    text = re.sub(r"(?<![\\\d])%[^\r\n]*", " ", text)
    text = _DROP.sub(" ", text)
    text = re.sub(r"\\([%&#_$])", r"\1", text)
    text = re.sub(r"\\(?:[a-zA-Z@]+\*?|.)|[~{}^_$]", " ", text)
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return " ".join(normalize("NFKC", text).split())


def _tokens(text):
    text = normalize("NFKC", text).casefold().replace("\xad", "")
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    return re.findall(r"[\u3400-\u9fff]|(?:(?![\u3400-\u9fff])[^\W_])+", text)


class _Words:
    """Extract once. Keep token-to-word offsets across hyphenated breaks."""

    def __init__(self, page):
        self.words = page.get_text("words")
        self.tokens, self.offsets = [], []
        self.index = defaultdict(list)
        for i, word in enumerate(self.words):
            parts = _tokens(word[4])
            if (parts and self.tokens and i and self.words[i-1][4].endswith(("-", "\xad"))
                    and self.words[i-1][5:7] != word[5:7]):
                self.tokens[-1] += parts.pop(0)
                self.offsets[-1][1] = i
            for part in parts:
                self.tokens.append(part)
                self.offsets.append([i, i])
        for i, token in enumerate(self.tokens):
            self.index[token].append(i)


def _rectangles(page, boxes, fitz):
    # Merge before rotation. Do not bridge gutters or neighbouring lines.
    lines = []
    for box in boxes:
        rect = fitz.Rect(box[:4])
        if rect.is_empty:
            continue
        if lines:
            last = lines[-1]
            overlap = min(last.y1, rect.y1) - max(last.y0, rect.y0)
            if (overlap >= .48 * min(last.height, rect.height)
                    and -last.height <= rect.x0 - last.x1 <= 2 * last.height):
                lines[-1] = last | rect
                continue
        lines.append(rect)
    result = []
    for line in lines:
        rect = (line * page.rotation_matrix) & page.rect
        if not rect.is_empty:
            w, h = page.rect.width, page.rect.height
            result.append([max(0, rect.x0 / w - .003), max(0, rect.y0 / h - .003),
                           min(1, rect.x1 / w + .003), min(1, rect.y1 / h + .003)])
    return result


def _candidates(stream, query):
    n = len(query)
    exact = [i for i in stream.index.get(query[0], ()) if stream.tokens[i:i+n] == query]
    if exact:
        for i in exact:
            yield 1., i, i+n, "exact"
        return
    if n < 4:
        return
    # Matching bigrams vote for a local window. Never align unrelated page ends.
    votes = Counter()
    for j, token in enumerate(query[:-1]):
        for i in stream.index.get(token, ()):
            if stream.tokens[i+1:i+2] == query[j+1:j+2]:
                votes[i-j] += 1
    margin = max(5, n // 3)
    seen = set()
    for offset, _ in votes.most_common(8):
        lo = max(0, offset - margin)
        window = stream.tokens[lo:offset+n+margin]
        matches = SequenceMatcher(None, query, window, autojunk=False).get_matching_blocks()[:-1]
        if not matches or max(m.size for m in matches) < 3:
            continue
        first, last = matches[0], matches[-1]
        start, end = lo + first.b, lo + last.b + last.size
        if (start, end) in seen:
            continue
        seen.add((start, end))
        count = sum(m.size for m in matches)
        coverage, density = count / n, count / (end - start)
        if coverage < .45 or density < .45 or count < 4:
            continue
        anchored = (first.a <= 1 and last.a + last.size >= n-1 and coverage >= .65
                    and density >= .6 and count >= min(6, n))
        yield .75 * coverage + .25 * density, start, end, "sentence_span" if anchored else "approximate"


def _locate(doc, pages, raw, context, fitz) -> Match:
    clean = strip_latex_for_pdf_match(raw)
    query = _tokens(clean)
    if not query:
        return None, [], "unmatched"
    surrounding = set(_tokens(strip_latex_for_pdf_match(context))) - set(query)
    choices = []
    for number, stream in enumerate(pages):
        for score, start, end, tier in _candidates(stream, query):
            nearby = stream.tokens[max(0, start-40):end+40]
            support = len(surrounding.intersection(nearby))
            choices.append((tier == "exact", score + min(.12, .02 * support), number, start, end, tier))
    if not choices:
        return None, [], "unmatched"
    choices.sort(reverse=True)
    exact, score, number, start, end, tier = choices[0]
    for other in choices[1:]:
        if other[0] != exact or score - other[1] > .015:
            break
        if other[2] != number or other[4] <= start or other[3] >= end:
            return None, [], "unmatched"
    page, stream = doc[number], pages[number]
    left, right = stream.offsets[start][0], stream.offsets[end-1][1]
    boxes = stream.words[left:right+1]
    if exact:
        # Search gives character precision. Only use hits in this occurrence.
        hits = page.search_for(clean)
        local = [r for r in hits if any(r.intersects(fitz.Rect(w[:4])) for w in boxes)]
        if local and all(any(r.intersects(fitz.Rect(w[:4])) for r in local) for w in boxes):
            boxes = local
        elif re.search(r"\\(?:[a-zA-Z]*cite|[a-zA-Z]*ref|alpha|beta|gamma|delta|neq|leq|geq|sum|prod)\b", raw):
            tier = "sentence_span"
    rects = _rectangles(page, boxes, fitz)
    return (number+1, rects, tier) if rects else (None, [], "unmatched")


def locate_many_on_pdf(pdf_bytes: bytes, queries: list[tuple[str, str]]) -> list[Match]:
    fitz = _pymupdf()
    if not queries or fitz is None:
        return [(None, [], "unmatched") for _ in queries]
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("Password-protected PDF")
        pages = [_Words(page) for page in doc]
        return [_locate(doc, pages, raw, context, fitz) for raw, context in queries]


def locate_text_on_pdf(pdf_bytes: bytes, raw_text: str, *, context_text: str = "") -> Match:
    return locate_many_on_pdf(pdf_bytes, [(raw_text, context_text)])[0]
