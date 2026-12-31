"""Reconstruct semantic PDF blocks from native and scanned line geometry.

All internal boxes are unrotated PDF points in the top-left coordinate frame.
The separate normalized rectangles follow the rendered page, including rotation.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
import re

from .boundaries import margin_folio


@dataclass
class _Line:
    block: int
    text: str
    box: tuple[float, float, float, float]
    size: float = 0
    bold: bool = False
    spans: list[dict] = field(default_factory=list)
    words: list[dict] = field(default_factory=list)
    stream_index: int = 0
    glyph_start: int = 0
    source: str = "native"
    column: int = 0
    band: int = 0
    folio_evidence: dict | None = None

    @property
    def center(self) -> float:
        return (self.box[1] + self.box[3]) / 2


@dataclass
class _Block:
    text: str
    kind: str = "paragraph"
    title: str | None = None
    metadata: dict = field(default_factory=dict)
    rects: list[list[float]] = field(default_factory=list)
    lines: list[_Line] = field(default_factory=list)


@dataclass
class PageLayout:
    blocks: list[_Block]
    discarded: list[_Block]
    bands: list[dict]
    body_size: float


_CAPTION = re.compile(
    r"^(?P<kind>fig(?:ure)?|tab(?:le)?|algorithm)\.?\s*(?P<number>[A-Z]?\d+(?:\.\d+)*[a-z]?|[IVXLCDM]+)"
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
_TAG = re.compile(r"\(((?:[A-Z]\.?)?\d+(?:\.\d+)*[a-z]?)\)\s*$")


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
    if not (re.search(r"[=≈≍≠≤≥<>∑∏∫∝±√∞∈→∼≡^]|(?<=\w)\s*[+*/−]\s*(?=\w)", text)
            or re.fullmatch(r"(?:[^\W\d_]|\d+(?:\.\d+)?)\s*-\s*(?:[^\W\d_]|\d+(?:\.\d+)?)", text)
            or re.fullmatch(r"[\w.]+\([^()]+\)\s*\([A-Z]?\d+(?:\.\d+)*[a-z]?\)", text)):
        return False
    prose = re.findall(r"[a-zA-Z]{4,}", text)
    return len(prose) <= 2 and not re.search(r"\b[A-Za-z]{2,}\s+[A-Za-z]{2,}\b", text)


def _classify(line: _Line, body_size: float) -> _Block:
    text = line.text
    if evidence := line.folio_evidence:
        if evidence["status"] != "MEASURED":
            return _Block(text, metadata={"folio_evidence": evidence})
        head = evidence["heading"]
        if head["kind"] == "section":
            block = _classify(replace(line, text=text[head["start"]:], folio_evidence=None), body_size)
            block.text = text
        else:
            block = _Block(text, head["kind"], head["title"], {"number": head["number"]})
        block.metadata["folio_recovery"] = evidence
        return block
    if _ABSTRACT.match(text):
        return _Block(text, "abstract", "Abstract")
    if match := _CAPTION.match(text):
        caption = text[match.end():]
        if match["separator"] or not re.match(
            r"(?:shows?|illustrates?|reports?|presents?|depicts?|is|was|provides?)\b", caption, re.I
        ):
            kind = "figure" if match["kind"].lower().startswith("fig") else "table"
            if match["kind"].lower() == "algorithm":
                kind = "algorithm"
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
    if boundary or _TOP.fullmatch(title) or (short and numbered and title[0:1].isupper()):
        metadata = {"level": 2 + (numbered[1].count(".") if numbered else 0)}
        if numbered:
            metadata["section_number"] = numbered[1]
        if boundary:
            metadata["boundary"] = boundary
        return _Block(text, "section", title, metadata)
    return _Block(text)


def page_lines(info: dict, words=()) -> list[_Line]:
    """Preserve stream offsets as evidence, not as reading-order constraints."""
    by_line = defaultdict(list)
    for x0, y0, x1, y1, text, block, row, *_ in words:
        by_line[block, row].append({"text": text, "bbox": (x0, y0, x1, y1)})
    lines = []
    offset = 0
    for i, block in enumerate(info["blocks"]):
        number = block.get("number", i)
        for row, line in enumerate(block.get("lines", [])):
            spans = line["spans"]
            raw = "".join(s["text"] for s in spans)
            text = raw.strip()
            if text:
                main = max(spans, key=lambda s: len(s["text"]))
                lines.append(_Line(
                    number, text, tuple(line["bbox"]), main["size"], bool(main["flags"] & 16),
                    spans, by_line[number, row], len(lines), offset + len(raw) - len(raw.lstrip()),
                ))
            offset += len(raw)
    return lines


def collect_lines(page, fitz, ocr_lines=()) -> list[_Line]:
    layer = page.get_textpage(flags=fitz.TEXTFLAGS_TEXT)
    lines = page_lines(layer.extractDICT(), layer.extractWORDS())
    for i, row in enumerate(ocr_lines):
        words = row.get("words", [])
        # Some recognizers combine simultaneous lines from adjacent columns.
        chunks = [[]]
        for word in sorted(words, key=lambda w: w["bbox"][0]):
            if chunks[-1]:
                prev = chunks[-1][-1]["bbox"]
                gap = word["bbox"][0] - prev[2]
                if gap > max(3 * (prev[3] - prev[1]), page.cropbox.width * .05):
                    chunks.append([])
            chunks[-1].append(word)
        for chunk in chunks:
            box = tuple(row["bbox"])
            text = row["text"].strip()
            if len(chunks) > 1:
                box = enclosing_box([w["bbox"] for w in chunk])
                text = " ".join(w["text"] for w in chunk)
            if text:
                lines.append(_Line(-1 - i, text, box, max(1., box[3] - box[1]),
                                   words=chunk, stream_index=len(lines), source="ocr"))
    return lines


def enclosing_box(boxes):
    x0, y0, x1, y1 = zip(*boxes)
    return min(x0), min(y0), max(x1), max(y1)


def _margin_key(line, height):
    y = line.center / height
    if y <= .08 or y >= .92:
        key = " ".join(line.text.casefold().split())
        if len(key) >= 4 and not key.isdecimal():
            return round(100 * y), re.sub(r"\s+(?:page )?\d+$", "", key)
    return None


def _numeric_key(line, height):
    # Unlike a text header, a numerical value is position-sensitive. A figure
    # label in the body must not vote for a matching value in the margin.
    return ("number", round(line.box[0]), round(1000 * line.center / height), line.text)


def recurring_lines(pages):
    """One vote per page prevents repeated same-page labels becoming headers."""
    counts = Counter()
    for lines, height in pages:
        counts.update({k for line in lines if (k := _margin_key(line, height))})
        counts.update({_numeric_key(line, height) for line in lines if line.text.isdecimal()})
    return frozenset(key for key, count in counts.items() if count >= 2)


def repeated_margins(doc, fitz):
    return recurring_lines((collect_lines(p, fitz), p.cropbox.height) for p in doc)


def _discard_reasons(lines, width, height, repeated, rules, body):
    reasons = {}
    seen = set()
    # A duplicate OCR/search layer can be drawn on top of native glyphs. Keep
    # repeated phrases at distinct positions and give native glyphs priority.
    for line in sorted(lines, key=lambda row: row.source != "native"):
        key = (" ".join(line.text.split()), *(round(x) for x in line.box))
        if key in seen:
            reasons[id(line)] = "duplicate_layer"
        seen.add(key)
    digits = [line for line in lines if re.fullmatch(r"\d{1,5}", line.text)]
    # OCR may put a word boundary inside a three-digit submission line number.
    margin_runs = Counter(round(row.box[0] / 4) for row in digits
                          if row.source == "ocr" and row.size < body
                          and (row.box[2] < width * .09 or row.box[0] > width * .91))
    for line in lines:
        if (line.source == "ocr" and line.size < body and margin_runs[round(line.box[0] / 4)] >= 3
                and line.box[2] - line.box[0] < 2.5 * body
                and re.fullmatch(r"\d{1,3}(?:\s+\d{1,2})?", line.text)):
            reasons[id(line)] = "line_number"
    for line in digits:
        x = (line.box[0] + line.box[2]) / (2 * width)
        if line.center < .065 * height or line.center > .91 * height:
            reasons[id(line)] = "page_number"
        if x < .105 or x > .895 or abs(x - .5) < .04:
            # A three-digit table entry or an isolated experimental value can
            # also sit in the margin. Require padding or a local sequence.
            small_label = len(line.text) >= 3 and (
                line.text.startswith("0") and line.size < body
                or _numeric_key(line, height) in repeated and (line.size < body or x < .09 or x > .91)
            )
            if small_label or any(
                abs(other.box[0] - line.box[0]) < 4
                and abs(int(other.text) - int(line.text)) == 1
                and .5 * body < abs(other.center - line.center) < 3 * body
                for other in digits
            ):
                reasons[id(line)] = "line_number"
    for line in lines:
        if line.folio_evidence:
            continue
        if margin_folio(line, width, height):
            reasons.setdefault(id(line), "page_number")
        elif _margin_key(line, height) in repeated:
            reasons[id(line)] = "header" if line.center < height / 2 else "footer"
        elif line.center > .92 * height and line.size < .94 * body:
            reasons.setdefault(id(line), "footer")
        elif line.center < .055 * height and line.size < .94 * body:
            reasons.setdefault(id(line), "header")
    # A short footnote rule followed by small print gives a physical boundary.
    for x0, y0, x1, _ in rules:
        if not (.6 * height < y0 < .91 * height and .06 * width < x1 - x0 < .22 * width):
            continue
        below = [line for line in lines if line.center > y0
                 and x0 - 5 <= line.box[0] < x0 + width * .37 and line.size < .95 * body]
        if not below or min(line.box[1] for line in below) > y0 + 2 * body:
            continue
        if any(re.search(r"@|\b(?:correspondence|university|institution|affiliation|"
                         r"preliminary work|equal contribution|copyright|proceedings of)\b",
                         line.text, re.I) for line in below):
            for line in below:
                reasons.setdefault(id(line), "affiliation")
    small = {line.block for line in lines if line.center > .7 * height and line.size < .96 * body
             and re.search(r"\b(?:correspondence to|preliminary work|under review by|"
                           r"anonymous institution|copyright by)\b|\S+@\S+", line.text, re.I)}
    for line in lines:
        if line.block in small and line.size < .98 * body:
            reasons.setdefault(id(line), "affiliation")
    return reasons


def _gutters(lines, width):
    """Estimate gutters from supported column starts and nearby line ends."""
    starts = Counter(round(line.box[0] / 4) * 4 for line in lines
                     if .13 * width < line.box[2] - line.box[0] < .48 * width)
    peaks = sorted(x for x, n in starts.most_common(6) if n >= 3)
    if (len(peaks) == 3 and peaks[0] < width * .2
            and all(.22 * width < b - a < .39 * width for a, b in zip(peaks, peaks[1:]))):
        return [x - width * .018 for x in peaks[1:]]
    right = next((x for x, n in starts.most_common()
                  if n >= 2 and .43 * width < x < .61 * width), None)
    if right:
        ends = Counter(round(line.box[2] / 4) * 4 for line in lines
                       if line.box[0] < right - width * .2
                       and right - .16 * width < line.box[2] < right)
        if ends:
            # Prefer the outer supported edge over an indented abstract.
            supported = [x for x, count in ends.items() if count >= 2]
            # Histogram bins round the right edge by up to two points. Ensure
            # right-column starts cannot fall on the left of their own gutter.
            return [min(right - .016 * width, (max(supported or ends) + right) / 2)]
    return [width / 2]


def _sort_rows(lines):
    """A raised radical or index belongs between its horizontal neighbours."""
    result = []
    for line in lines:
        y = line.center
        if len(line.text) <= 4 and not line.text.isalpha():
            neighbours = [other for other in lines if len(other.text) > 4
                          and abs(other.center - line.center) < .95 * other.size
                          and min(abs(other.box[0] - line.box[2]),
                                  abs(other.box[2] - line.box[0])) < .65 * other.size]
            if neighbours:
                y = min(neighbours, key=lambda other: abs(other.center - y)).center
        result.append((y, line.box[0], line))
    ordered, row = [], []
    for y, _, line in sorted(result, key=lambda item: item[:2]):
        if row and y - row[0][0] > .32 * min(line.size, row[0][1].size):
            ordered.extend(sorted((item[1] for item in row), key=lambda item: item.box[0]))
            row.clear()
        row.append((y, line))
    ordered.extend(sorted((item[1] for item in row), key=lambda item: item.box[0]))
    return ordered


def _ordered(lines, width):
    # Pair right-justified tags before inferring columns. Detached equation
    # numbers can otherwise create an entire spurious second column.
    tags = {}
    paired = set()
    for tag in (line for line in lines if _TAG.fullmatch(line.text)):
        candidates = [line for line in lines if line.box[2] <= tag.box[0]
                      and abs(line.center - tag.center) <= .65 * max(tag.size, line.size)
                      and _equation(line.text) and id(line) not in tags]
        if candidates:
            tags[id(max(candidates, key=lambda line: line.box[2]))] = tag
            paired.add(id(tag))
    lines = [line for line in lines if id(line) not in paired]
    gutters = _gutters(lines, width)
    ordered, bands, band = [], [], []

    def emit(group, count):
        if not group:
            return
        for line in group:
            line.band = len(bands)
            ordered.append(line)
            if tag := tags.get(id(line)):
                tag.column, tag.band = line.column, line.band
                ordered.append(tag)
        bounds = enclosing_box([line.box for line in group])
        bands.append({"bbox": bounds, "columns": count, "gutters": gutters if count > 1 else []})

    def flush():
        cols = defaultdict(list)
        for line in band:
            cols[sum(line.box[0] > g for g in gutters)].append(line)
        occupied = [cols[k] for k in sorted(cols)]
        if len(occupied) > 1 and all(
            min(row.box[1] for row in a) < max(row.box[3] for row in b)
            and min(row.box[1] for row in b) < max(row.box[3] for row in a)
            for a, b in zip(occupied, occupied[1:])
        ):
            for i, col in enumerate(occupied, 1):
                for line in col:
                    line.column = i
            emit([line for col in occupied for line in col], len(occupied))
        else:
            emit(band, 1)
        band.clear()

    for line in _sort_rows(lines):
        if any(line.box[0] + 1 < g < line.box[2] - 1 for g in gutters):
            flush()
            emit([line], 1)
        else:
            band.append(line)
    flush()
    return ordered, bands


def _caption_groups(lines, body, rules):
    """Bind continuations before column sorting, including spanning captions."""
    grouped, taken = {}, set()
    for start in lines:
        first = _classify(start, body)
        if "caption" not in first.metadata or id(start) in taken:
            continue
        rows = [start]
        baseline = start
        if first.kind != "algorithm":
            stops = [y for x, y, end, _ in rules if y > start.center
                     and end > start.box[0] and x < start.box[2] and end - x > 5 * body]
            limit = min(stops, default=float("inf"))
            for line in _sort_rows([line for line in lines
                                    if start.center - body < line.center < limit
                                    and line.box[2] >= start.box[0] - body]):
                if line is start or id(line) in taken:
                    continue
                size = max(1., start.size)
                gap = line.center - baseline.center
                # Scan rows already join words within the same baseline. Avoid
                # bridging a narrow column gutter from a left-column caption.
                scan = line.source == "ocr"
                beside = (abs(gap) < size * (.45 if scan else 1.) and
                          -size * .5 <= line.box[0] - rows[-1].box[2] < size * (.8 if scan else 1.8))
                if gap < .6 * size and not beside:
                    continue
                if not beside and (line.box[0] > start.box[2] or line.box[2] < start.box[0]):
                    continue
                if gap > 2.8 * size:
                    break
                if not beside:
                    if abs(line.box[0] - start.box[0]) > 3 * size:
                        if line.box[0] > start.box[0] and line.box[0] < start.box[2]:
                            break
                        continue
                    if _classify(line, body).kind in {"section", "abstract", "figure", "table", "algorithm"}:
                        break
                    if line.source == "native" and line.size > start.size * 1.07:
                        break
                    if (gap > 1.75 * size and rows[-1].text.endswith((".", "?", "!"))
                            and not (start.bold and not line.bold or start.source == "ocr"
                                     or start.size < .96 * body
                                     or any(other.size > 1.08 * size and not other.bold
                                            and other.text.endswith((".", "!", "?"))
                                            and _classify(other, body).kind == "paragraph"
                                            for other in lines))):
                        break
                    baseline = line
                rows.append(line)
                taken.add(id(line))
        first.lines = rows
        first.text = "\n".join(row.text for row in rows)
        first.metadata["caption"] = "\n".join(
            [first.metadata["caption"], *(row.text for row in rows[1:])]
        ).strip()
        grouped[id(start)] = first
    return grouped, taken


def _float_regions(captions, lines, shapes, rules, width, body):
    """Associate labels and cell text with nearby drawing or rule geometry."""
    roles = {}
    for cap in captions.values():
        box = enclosing_box([line.box for line in cap.lines])
        left, top, right, bottom = box
        mid = (left + right) / 2
        if cap.kind == "figure":
            visible = [r for r in shapes if r[3] - r[1] >= 1.5 * body
                       and top - 14 * body < r[3] <= top + body and r[0] < right and r[2] > left]
            markers = [line for line in lines if top - 20 * body < line.center < top
                       and re.match(r"^\([a-z]\)(?:\s|$)", line.text)]
            if not visible and not markers:
                continue
            y0 = min([r[1] - body * 3 for r in visible] + [line.box[1] - body for line in markers])
            if left < width / 2 < right or len(markers) > 1:
                x0, x1 = 0, width
            elif mid < width / 2:
                x0, x1 = 0, width / 2
            else:
                x0, x1 = width / 2 - body, width
            for line in lines:
                if (y0 <= line.center < top and x0 <= line.box[0] < x1
                        and (line.size < .96 * body or len(line.text.split()) <= 5)
                        and _classify(line, body).kind not in {"section", "abstract"}):
                    roles[id(line)] = "figure_label"
        else:
            edges = sorted((y, x0, x1) for x0, y, x1, _ in rules if x0 < mid < x1
                           and x1 - x0 > 8 * body and bottom - body < y < bottom + 30 * body)
            if len(edges) < 2 or edges[0][0] > bottom + 2 * body:
                continue
            y0, x0, x1 = edges[0]
            stops = [y for y, a, b in edges[1:] if abs(x0 - a) < body and abs(x1 - b) < body]
            if not stops:
                continue
            # The first line after the header may be a midrule.
            y1 = stops[1] if len(stops) > 1 and stops[0] - y0 < 3 * body else stops[0]
            for line in lines:
                if y0 < line.center < y1 and x0 - 2 <= line.box[0] < x1:
                    roles[id(line)] = "table_cell" if cap.kind == "table" else "algorithm_step"
    return roles


def _block_for(line, body, bookmarks, first, width, page_number, next_line):
    part = _classify(line, body)
    if line.folio_evidence:
        return part
    if part.kind == "section" and part.title not in bookmarks and not line.bold:
        # A following wrap at the paragraph line pitch suggests a list item.
        number = part.metadata.get("section_number")
        if (line.source == "ocr" and number and number.isalpha()
                and line.text.startswith(number + " ") and re.search(r"\w\.\s+[A-Z]", part.title)):
            return _Block(line.text)
        wrapped = (next_line and line.column == next_line.column
                   and 0 <= next_line.center - line.center < 1.5 * body
                   and not _TOP.fullmatch(part.title) and line.size <= 1.06 * body)
        if number and (line.size < .8 * body or number == "0" or
                       (wrapped and (len(part.title.split()) >= 6 or
                                     line.block == next_line.block and number.isalpha()))):
            return _Block(line.text)
    if part.kind == "paragraph" and line.text in bookmarks:
        return _Block(line.text, "section", line.text, {"level": bookmarks[line.text] + 1})
    if part.kind == "paragraph" and page_number == 0 and line.center < 210:
        centered = abs((line.box[0] + line.box[2]) / 2 - width / 2) < .12 * width
        if first and line.size > 1.24 * body and len(line.text.split()) <= 30:
            if centered or line.box[2] > width * .5:
                return _Block(line.text, "title", line.text, {"level": 1})
            if not line.text.endswith(".") and not re.search(r"[=+@]", line.text):
                return _Block(line.text, "section", line.text, {"level": 2})
        if (re.search(r"\banonymous authors?\d*\b", line.text, re.I)
                or (centered and next_line and _ABSTRACT.match(next_line.text))):
            return _Block(line.text, "author")
    return part


def _append_to(previous, part, line, body):
    if (previous is None or previous.lines[-1].column != line.column
            or line.folio_evidence or previous.lines[-1].folio_evidence):
        return False
    last = previous.lines[-1]
    gap = line.center - last.center
    if previous.kind == "equation" and (tag := _TAG.fullmatch(line.text)) and abs(gap) < body:
        previous.metadata["number"] = tag[1]
        return True
    if part.kind != "paragraph" or previous.kind not in {"paragraph", "abstract"}:
        return False
    if previous.kind == "abstract" and re.fullmatch(r"abstract[:.]?|\u6458\u8981[:\uff1a]?",
                                                   previous.text, re.I):
        return 0 < gap < 4 * body
    if gap < -.6 * body or gap > 1.65 * body:
        return False
    if abs(gap) < .45 * body:
        return -.5 * body <= line.box[0] - last.box[2] < 1.5 * body
    # Indentation can mark a paragraph boundary even inside one PDF block.
    if line.box[0] - last.box[0] > .6 * body and last.text.endswith((".", "!", "?")):
        return False
    return (line.block == last.block or
            (gap < 1.38 * body and abs(line.box[0] - last.box[0]) < .6 * body))


def layout_page(page, fitz, repeated=frozenset(), *, ocr_lines=(), bookmarks=(),
                lines=None, shapes=None) -> PageLayout:
    """Classify and order one page while retaining all rejected regions."""
    if lines is None:
        lines = collect_lines(page, fitz, ocr_lines)
    if shapes is None:
        shapes = [tuple(d["rect"]) for d in page.get_drawings()]
    width, height = page.cropbox.width, page.cropbox.height
    sizes = Counter()
    for line in lines:
        sizes[round(line.size)] += len(line.text)
    body = max(1., sizes.most_common(1)[0][0]) if sizes else 10.
    rules = [r for r in shapes if r[3] - r[1] < 1.5]
    reasons = _discard_reasons(lines, width, height, repeated, rules, body)
    discarded = [_Block(line.text, reasons[id(line)], lines=[line])
                 for line in lines if id(line) in reasons]
    lines = [line for line in lines if id(line) not in reasons]
    captions, taken = _caption_groups(lines, body, rules)
    labels = _float_regions(captions, lines, shapes, rules, width, body)
    # A second caption line may be the first to cross the gutter. Sort the
    # whole caption as one unit, then recover all original line rectangles.
    sortable = []
    for line in lines:
        if id(line) in taken:
            continue
        if cap := captions.get(id(line)):
            line = replace(line, box=enclosing_box([row.box for row in cap.lines]))
            captions[id(line)] = cap
        sortable.append(line)
    ordered, bands = _ordered(sortable, width)
    displays, components = _display_groups(ordered, labels, captions, body)
    by_title = {item["title"]: item["level"] for item in bookmarks}
    blocks = []
    for i, line in enumerate(ordered):
        if id(line) in components:
            continue
        if display := displays.get(id(line)):
            blocks.append(display)
            continue
        if cap := captions.get(id(line)):
            for row in cap.lines:
                row.column, row.band = line.column, line.band
            blocks.append(cap)
            continue
        if not line.folio_evidence and (label := labels.get(id(line))):
            part = _Block(line.text, label)
        else:
            following = ordered[i + 1] if i + 1 < len(ordered) else None
            part = _block_for(line, body, by_title, not blocks, width, page.number, following)
            if part.kind == "equation":
                part = _Block(line.text)
        prev = blocks[-1] if blocks else None
        if _append_to(prev, part, line, body):
            prev.lines.append(line)
            prev.text += "\n" + line.text
        else:
            part.lines.append(line)
            blocks.append(part)
    bounds = page.rect
    for block in blocks + discarded:
        for line in block.lines:
            rect = (fitz.Rect(line.box) * page.rotation_matrix) & bounds
            if not rect.is_empty:
                block.rects.append([rect.x0 / bounds.width, rect.y0 / bounds.height,
                                    rect.x1 / bounds.width, rect.y1 / bounds.height])
    return PageLayout(blocks, discarded, bands, body)


_MATH_FONT = re.compile(r"^(?:CM(?:MI|SY|EX|R|B|S)|MS[AB]M|LM(?:Math|MI|SY))|math|symbol", re.I)
_RELATION = re.compile(r"[=\u2248\u224d\u2260\u2264\u2265<>\u221d\u223c\u2261]")


def _math_piece(line):
    if _TAG.fullmatch(line.text):
        return True
    main_size = max((span["size"] for span in line.spans), default=line.size)
    prose = " ".join(span["text"] for span in line.spans
                     if not _MATH_FONT.search(span.get("font", ""))
                     and span["size"] > .82 * main_size)
    if not line.spans:
        prose = line.text
    natural = re.sub(r"\b(?:max|min|sin|cos|sup|inf|log|exp|lim|arg)\b", "", prose)
    if re.search(r"\b[a-zA-Z]{2,}\b", natural):
        return False
    return (_equation(line.text) or bool(_RELATION.search(line.text)) or len(line.text) <= 2
            or any(_MATH_FONT.search(s.get("font", "")) for s in line.spans))


def _display_groups(ordered, labels, captions, body):
    """Group stacked formula components before counting displays."""
    grouped, taken = {}, set()
    i = 0
    while i < len(ordered):
        start = i
        group = []
        while i < len(ordered):
            line = ordered[i]
            if line.folio_evidence or id(line) in captions or id(line) in labels or not _math_piece(line):
                break
            if group and (line.column != group[-1].column
                          or abs(line.center - group[-1].center) > body * 2.45
                          or _TAG.fullmatch(line.text) and any(_TAG.fullmatch(g.text) for g in group)):
                break
            group.append(line)
            i += 1
        if not group:
            i += 1
            continue
        tags = [row for row in group if _TAG.fullmatch(row.text)]
        content = [row for row in group if row not in tags]
        if not content:
            continue
        previous = ordered[start - 1] if start else None
        following = ordered[i] if i < len(ordered) else None
        near = [row for row in (previous, following) if row and row.column == group[0].column]
        separated = all(abs(row.center - part.center) > 1.35 * body for row in near for part in content)
        signal = [part for part in content if _RELATION.search(part.text) or _equation(part.text)]
        if not signal or not (tags or separated):
            continue
        baselines = []
        for row in signal:
            # A summation limit such as i=1 is not another derivation.
            for span in row.spans or [{"text": row.text, "size": row.size}]:
                if span["size"] < .82 * body or not _RELATION.search(span["text"]):
                    continue
                at = span["origin"][1] if "origin" in span else row.center
                if all(abs(y - at) > body for y in baselines):
                    baselines.append(at)
        # Follow the horizontal axis on each relation baseline. Indices and
        # radicals above it otherwise jump ahead of their left operands.
        def by_baseline(part):
            y = min(baselines, key=lambda at: abs(part.center - at)) if baselines else 0
            return y, part.box[0], part.box[1]

        rows = sorted(content, key=by_baseline) + tags
        text = "\n".join(row.text for row in rows)
        metadata = {"derivation_lines": max(1, len(baselines))}
        if match := _TAG.search(text):
            metadata["number"] = match[1]
        grouped[id(group[0])] = _Block(text, "equation", metadata=metadata, lines=rows)
        taken.update(id(row) for row in group[1:])
    return grouped, taken
