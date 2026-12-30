"""Map review spans onto the original PDF in normalized PNG coordinates."""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import cached_property
from operator import itemgetter
from pathlib import Path
import re
from typing import Literal
from unicodedata import normalize
import warnings

from paperstudio.models import PdfPageInfo

from .pdf import _pymupdf

Side = Literal["before", "after"]
Confidence = Literal["exact", "sentence_span", "approximate", "unmatched"]
ConfidenceTier = Literal["exact", "approximate", "unmatched"]
Rects = list[list[float]]


def confidence_tier(confidence: Confidence | None) -> ConfidenceTier:
    """Collapse the legacy sentence-level localization into the public v7 tiers."""
    if confidence == "exact":
        return "exact"
    return "approximate" if confidence in ("sentence_span", "approximate") else "unmatched"


class Match(tuple):
    """Legacy (first page, its rectangles, confidence) plus all one-based page boxes."""

    page_rects: dict[int, Rects]

    def __new__(cls, page_rects: dict[int, Rects], confidence: Confidence):
        page = next(iter(page_rects), None)
        match = super().__new__(cls, (page, page_rects.get(page, []), confidence))
        match.page_rects = page_rects
        return match

    @property
    def confidence_tier(self) -> ConfidenceTier:
        return confidence_tier(self[2])

    def __getnewargs__(self):
        return self.page_rects, self[2]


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
    r"includegraphics|hspace|vspace|textcolor|color|tikz|tikzset|usetikzlibrary|pgfkeys|pgfplotsset|urlstyle|href)"
    r"\*?(?![a-zA-Z])(?:\s*\[[^\]]*\])*\s*\{(?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*\}"
)
_SYMBOLS = dict(zip(
    "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau "
    "upsilon phi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split(),
    "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ", strict=True,
))
_SYMBOLS.update({
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠", "times": "×",
    "cdot": "·", "pm": "±", "sum": "∑", "prod": "∏", "int": "∫", "infty": "∞", "approx": "≈",
    "to": "→", "in": "∈", "partial": "∂", "nabla": "∇", "sqrt": "√", "log": "log",
    "exp": "exp", "sin": "sin", "cos": "cos",
})


_HIDDEN = (
    re.compile(r"(?<![\\\d])%[^\r\n]*"),
    re.compile(r"\\begin\s*\{(tikzpicture|pgfpicture|axis|groupplot)\}.*?\\end\s*\{\1\}", re.S),
    re.compile(r"\\(?:draw|filldraw|path|node|coordinate|addplot)\b[^;]*;"),
    re.compile(r"\\begin\{(?:minipage|tabular\*?|array)\}(?:\s*\[[^\]]*\])?\s*\{[^{}]*\}"),
    re.compile(r"\\(?:begin\{[^{}]+\}|caption\*?|section\*?)\s*\[[^\]]*\]"),
)
_FRACTION = re.compile(r"\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
_ESCAPE = re.compile(r"\\([%&#_$])")
_COMMAND = re.compile(r"\\([a-zA-Z@]+)\*?|\\.|[~{}$]")
_PUNCTUATION = re.compile(r"\s+([.,;:!?])")
_HYPHEN_BREAK = re.compile(r"(?<=\w)-\s*\n\s*(?=\w)")
_TOKEN = re.compile(r"[\u3400-\u9fff]|(?:(?![\u3400-\u9fff])[^\W_])+")
_DIGITS = re.compile(r"\d+")
_MATH_SPACE = re.compile(r"[\s_^{}]|[.,;:]$")
_DISPLAY = re.compile(r"\s*(?:\${1,2}.*?\${1,2}|\\\(.*?\\\)|\\\[.*?\\\])\s*[.,;]?\s*", re.S)
_MATH_SYMBOL = re.compile(r"[=≈≠≤≥<>∑∏∫±√∞∈→∼≡+×·]")
_EXPRESSION = re.compile(r"[\w)]\s*[_^]|\b\w\s*[-/−*]\s*\w\b")
_REFERENCE = re.compile(r"\\(?:[a-zA-Z]*cite|[a-zA-Z]*ref)\b")
_SCRIPT = re.compile(r"[_^]")


def _visible_text(text: str) -> str:
    for pattern in _HIDDEN:
        text = pattern.sub(" ", text)
    text = _FRACTION.sub(r" \1 / \2 ", text)
    text = _DROP.sub(" ", text)
    text = _ESCAPE.sub(r"\1", text)
    return _COMMAND.sub(lambda m: _SYMBOLS.get(m[1], " "), text)


def _clean_text(visible: str) -> str:
    text = _PUNCTUATION.sub(r"\1", _SCRIPT.sub(" ", visible))
    return " ".join(normalize("NFKC", text).split())


def strip_latex_for_pdf_match(text: str) -> str:
    return _clean_text(_visible_text(text))


def _tokens(text):
    text = normalize("NFKC", text).casefold().replace("\xad", "")
    return _TOKEN.findall(_HYPHEN_BREAK.sub("", text))


def _normalize_math(text):
    # PDF producers disagree about spaces between math glyphs and about minus signs.
    text = normalize("NFKC", text).replace("−", "-").replace("≤", "<=").replace("≥", ">=")
    text = text.replace("≠", "!=").replace("∗", "*").replace("⋅", "·")
    return text


def _math_tokens(text):
    return list(_MATH_SPACE.sub("", _normalize_math(text)))


_SUPERSCRIPTS = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+")
_SUBSCRIPTS = re.compile(r"[₀₁₂₃₄₅₆₇₈₉₊₋]+")
_NON_SYMBOL = re.compile(r"[^\w=≈≠≤≥<>∑∏∫±√∞∈→∼≡+×·%*/!^-]+")
_SYMBOLIC_SUBSCRIPT = re.compile(r"_(?![+-]?\d)")
_OPERATOR = re.compile(r"[=≈≠≤≥<>∑∏∫±√∞∈→∼≡+×·%*/^_-]|!=")


def _operator_positions(text):
    # NFKC folds both ² and ₂ to 2. Preserve the script first, and compare
    # positions as well as signs so moving an operator cannot pass as exact.
    text = _SUPERSCRIPTS.sub(r"^\g<0>", text)
    text = _SUBSCRIPTS.sub(r"_\g<0>", text)
    compact = _NON_SYMBOL.sub("", _normalize_math(text))
    # Preserve conventional PDF ligation of symbolic indices (x_i -> xi).
    compact = _SYMBOLIC_SUBSCRIPT.sub("", compact)
    return [(m.start(), m[0]) for m in _OPERATOR.finditer(compact)]


def _span_text(streams, spans):
    parts = []
    for number, start, end in spans:
        stream = streams[number]
        first, last = stream.offsets[start][0], stream.offsets[end-1][1]
        for i in range(first, last + 1):
            word = stream.words[i]
            if i > first and parts[-1].endswith("-") and stream.words[i-1][5:7] != word[5:7]:
                parts.append("\n")
            parts.append(word[4])
    return _HYPHEN_BREAK.sub("", " ".join(parts))


class _Stream:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = defaultdict(list)
        for i, token in enumerate(tokens):
            self.index[token].append(i)


class _Words(_Stream):
    """Extract once. Keep token-to-word offsets across hyphenated breaks."""

    def __init__(self, words, *, math=False):
        self.words = words
        tokens, self.offsets = [], []
        for i, word in enumerate(self.words):
            parts = _math_tokens(word[4]) if math else _tokens(word[4])
            if (not math and parts and tokens and i and self.words[i-1][4].endswith(("-", "\xad"))
                    and self.words[i-1][5:7] != word[5:7]):
                tokens[-1] += parts.pop(0)
                self.offsets[-1][1] = i
            for part in parts:
                tokens.append(part)
                self.offsets.append([i, i])
        super().__init__(tokens)

    @cached_property
    def math(self):
        return _Words(self.words, math=True)

    def nearby_tokens(self, first, last):
        # Offsets can span two words at a hyphenated line break. Context is
        # measured in PDF words even when the match uses individual glyphs.
        lo = bisect_left(self.offsets, first - 40, key=itemgetter(1))
        hi = bisect_left(self.offsets, last + 41, key=itemgetter(0))
        return self.tokens[lo:hi]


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


def _candidates(stream, query, *, math=False):
    n = len(query)
    probe = min(range(n), key=lambda j: len(stream.index.get(query[j], ())))
    exact = [i - probe for i in stream.index.get(query[probe], ())
             if i >= probe and stream.tokens[i-probe:i-probe+n] == query]
    if math:
        # A prefix of a longer number or variable is not an exact formula.
        for i in exact:
            if ((i == 0 or stream.offsets[i-1] != stream.offsets[i]) and
                    (i+n == len(stream.tokens) or stream.offsets[i+n-1] != stream.offsets[i+n])):
                yield 1., i, i+n, "exact"
        return
    if exact:
        for i in exact:
            yield 1., i, i+n, "exact"
        return
    if n < 4:
        # Permit word joining and small spelling differences, but require enough
        # characters to avoid turning a short unrelated label into a hit.
        compact = "".join(query)
        if len(compact) < 6:
            return
        digits = _DIGITS.findall(compact)
        for start, word in enumerate(stream.tokens):
            if not word.startswith(query[0][0]):
                continue
            candidate = ""
            for end in range(start+1, min(len(stream.tokens), start+n+1)+1):
                candidate += stream.tokens[end-1]
                if len(candidate) > len(compact)+1:
                    break
                if abs(len(candidate)-len(compact)) > 1:
                    continue
                if _DIGITS.findall(candidate) != digits:
                    continue
                score = SequenceMatcher(None, compact, candidate, autojunk=False).ratio()
                if score >= .88:
                    yield .95 * score, start, end, "approximate"
        return
    # Matching bigrams vote for a local window. Never align unrelated page ends.
    votes = Counter()
    for j in range(n - 1):
        following = query[j+1]
        for i in stream.index.get(query[j], ()):
            if i + 1 < len(stream.tokens) and stream.tokens[i+1] == following:
                votes[i-j] += 1
    margin = max(5, n // 3)
    seen = set()
    for offset, _ in votes.most_common(8):
        lo = max(0, offset - margin)
        window = stream.tokens[lo:offset+n+margin]
        matches = SequenceMatcher(None, query, window, autojunk=False).get_matching_blocks()[:-1]
        if not matches or (max(m.size for m in matches) < 3 and
                           not (n == 4 and [m.size for m in matches] == [2, 2])):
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


@dataclass(frozen=True)
class _Candidate:
    score: float
    tier: Confidence
    # Zero-based page index and half-open token offsets, never mixed across pages.
    spans: tuple[tuple[int, int, int], ...]


def _windows(pages, query, math):
    terms = set(query)
    for number, page in enumerate(pages):
        for score, start, end, tier in _candidates(page, query, math=math):
            yield _Candidate(score, tier, ((number, start, end),))
        if math or number == 0 or len(query) < 2:
            continue
        previous = pages[number-1]
        if not previous.tokens or not page.tokens:
            continue
        # Only a bounded suffix and prefix can participate in a boundary match.
        width = len(query) + max(5, len(query)//3)
        left = previous.tokens[-width:]
        stream = _Stream(left + page.tokens[:width])
        cut = len(left)
        for score, start, end, tier in _candidates(stream, query):
            if start < cut < end:
                # Trim unrelated running headers and page numbers from both
                # highlights without changing the score penalty for those gaps.
                a, b = cut, cut
                if tier != "exact":
                    while a > start and stream.tokens[a-1] not in terms:
                        a -= 1
                    while b < end and stream.tokens[b] not in terms:
                        b += 1
                    if a == start or b == end:
                        continue
                yield _Candidate(score, tier, (
                    (number-1, len(previous.tokens)-cut+start, len(previous.tokens)-cut+a),
                    (number, b-cut, end-cut),
                ))


def _choose(choices, preferred_page):
    if not choices:
        return None
    best = max(choice.score for choice in choices)
    tied = [c for c in choices if best - c.score <= .015 + 1e-12]
    if preferred_page is not None:
        # Prefer the nearest page in reading order, advancing on equal distance.
        def distance(candidate):
            delta = candidate.spans[0][0] + 1 - preferred_page
            return abs(delta), delta < 0

        nearest = min(map(distance, tied))
        tied = [c for c in tied if distance(c) == nearest]
    winner = max(tied, key=lambda c: (c.score, c.tier == "exact"))
    page, start, end = winner.spans[0]
    for other in tied:
        number, lo, hi = other.spans[0]
        if number != page or hi <= start or lo >= end:
            return None  # A page hint cannot disambiguate occurrences on that page.
    return winner


def _locate(doc, pages, raw, context, fitz, preferred_page) -> Match:
    visible = _visible_text(raw)
    clean = _clean_text(visible)
    query = _tokens(clean)
    math = bool(
        _DISPLAY.fullmatch(raw)
        or (len(query) <= 4 and (_MATH_SYMBOL.search(clean) or _EXPRESSION.search(raw)))
    )
    surrounding = set(_tokens(strip_latex_for_pdf_match(context))) - set(query)
    if math:
        query = _math_tokens(clean)
    elif preferred_page is None and len(query) >= 4:
        # At the start of a document prefer the first occurrence of repeated
        # prose. A short repeated label still needs context or a page hint.
        preferred_page = 1
    if not query:
        return Match({}, "unmatched")
    streams = [p.math for p in pages] if math else pages
    operators = _operator_positions(visible)
    choices = []
    for hit in _windows(streams, query, math):
        if hit.tier == "exact" and operators != _operator_positions(_span_text(streams, hit.spans)):
            # A token match locates the passage, but flattened scripts or a
            # conflicting sign cannot certify the same scientific statement.
            hit = _Candidate(hit.score - .2, "approximate", hit.spans)
        support = set()
        if surrounding:
            for number, start, end in hit.spans:
                stream = streams[number]
                first, last = stream.offsets[start][0], stream.offsets[end-1][1]
                support.update(surrounding.intersection(pages[number].nearby_tokens(first, last)))
        choices.append(_Candidate(hit.score + min(.12, .02 * len(support)), hit.tier, hit.spans))
    winner = _choose(choices, preferred_page)
    if winner is None:
        return Match({}, "unmatched")
    tier = winner.tier
    page_rects = {}
    for number, start, end in winner.spans:
        page, stream = doc[number], streams[number]
        left, right = stream.offsets[start][0], stream.offsets[end-1][1]
        boxes = stream.words[left:right+1]
        if tier == "exact" and len(winner.spans) == 1:
            # Search gives character precision. Only use hits in this occurrence.
            hits = page.search_for(clean)
            local = [r for r in hits if any(r.intersects(fitz.Rect(w[:4])) for w in boxes)]
            if local and all(any(r.intersects(fitz.Rect(w[:4])) for r in local) for w in boxes):
                boxes = local
            elif _REFERENCE.search(raw):
                tier = "sentence_span"
        rects = _rectangles(page, boxes, fitz)
        if not rects:
            return Match({}, "unmatched")
        page_rects[number+1] = rects
    return Match(page_rects, tier)


def locate_many_on_pdf(pdf_bytes: bytes, queries: list[tuple[str, str]], *,
                       preferred_pages: list[int | None] | None = None) -> list[Match]:
    """Use one-based page hints only to break near-ties in the supplied reading order."""
    if preferred_pages is not None and len(preferred_pages) != len(queries):
        raise ValueError("Expected one preferred page per query")
    fitz = _pymupdf()
    if not queries or fitz is None:
        return [Match({}, "unmatched") for _ in queries]
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        if doc.needs_pass:
            raise ValueError("Password-protected PDF")
        pages = [_Words(page.get_text("words")) for page in doc]
        results = []
        previous = None
        for i, (raw, context) in enumerate(queries):
            preferred = preferred_pages[i] if preferred_pages is not None else previous
            match = _locate(doc, pages, raw, context, fitz, preferred)
            results.append(match)
            previous = max(match.page_rects, default=previous)
        return results


def locate_text_on_pdf(pdf_bytes: bytes, raw_text: str, *, context_text: str = "",
                       preferred_page: int | None = None) -> Match:
    return locate_many_on_pdf(pdf_bytes, [(raw_text, context_text)], preferred_pages=[preferred_page])[0]
