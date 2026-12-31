"""Attach conservative, replayable page evidence to a source-only measurement."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import re
import unicodedata

from pypdf import PdfReader

from . import latex
from .pdf_locator import _SYMBOLS
from .tex_metrics import _WORD

_SECTION = re.compile(r"\\section\*?(?![A-Za-z@])")
_SECTION_NUMBER = re.compile(r"^(?:\d+(?:\.\d+)*|[IVXLCDM]+|[A-Z])[.)]?\s+")
_ROW_END = re.compile(r"\\\\|\\(?:end\b|cr\b|tabularnewline\b|\])|\$\$")
_TAG = re.compile(r"\s+\(([A-Za-z]?\d+(?:\.\d+)*[a-z]?|[A-Z])\)$")
_META = re.compile(r"\\(?:label|tag\*?)\s*\{[^{}]*\}|\\(?:nonumber|notag|quad|qquad)\b|\\[,!:; ]")
_OP = re.compile(r"\s*([=≠≈≤≥<>+−*/×·^-])\s*")
_CONTINUATION = set("=≠≈≤≥<>+−-*/×·^_")
_RELATION = re.compile("[=≠≈≤≥<>]")
_ALLOWED = {"section", "prose_words", "inline_math", "equation_line"}


def _plain(value):
    # Keep case, punctuation and script positions. In particular, NFKC would
    # conflate superscripts, subscripts and ordinary baseline digits.
    return " ".join(unicodedata.normalize("NFC", value).split())


def _math(value):
    return _OP.sub(r"\1", _plain(value).replace("−", "-").replace("⋅", "·"))


def _tex_math(value):
    value = _META.sub("", value).replace("&", "")
    value = re.sub(r"\\([A-Za-z@]+)", lambda m: _SYMBOLS.get(m[1], m[0]), value)
    # Never remove an unfamiliar control, fraction, radical or script marker
    # to force a match against a flattened PDF transcription.
    if any(c in value for c in "\\{}$%#"):
        return ""
    return _math(value)


def _probe(row, text):
    """Read a literal source span at this exact offset, never the nearest line."""
    start = row.get("char_start")
    if row.get("macro") or not isinstance(start, int) or not 0 <= start < len(text):
        return None
    kind = row["kind"]
    if kind == "section":
        match = _SECTION.match(text, start)
        arg = match and latex._argument(text, match.end())
        if arg and arg[0] == row.get("title") and not re.search(r"[\\{}$%]", arg[0]):
            title = _plain(arg[0].replace("~", " "))
            if len(title) >= 3:
                return title, arg[1]
    elif kind == "prose_words":
        match = re.compile(r"[^\\{}$%\r\n]+").match(text, start)
        if match:
            phrase = _plain(match[0].replace("~", " "))
            words = _WORD.findall(phrase)
            if (len(words) == row.get("count") and len(words) >= 3
                    and (len(phrase) >= 12 or len(re.findall(r"[\u3400-\u9fff]", phrase)) >= 6)):
                return phrase, match.end()
    elif kind == "equation_line":
        # An input file can end in the middle of an environment, so EOF is
        # also a possible row end. Unsupported long or compound rows abstain.
        stop = _ROW_END.search(text, start, start + 2048)
        end = stop.start() if stop else len(text)
        if end - start <= 2048:
            key = _tex_math(text[start:end])
            if len(key) >= 3 and _RELATION.search(key):
                return key, end
    elif kind == "inline_math":
        name = row.get("environment")
        if name == "ensuremath" and text.startswith(r"\ensuremath", start):
            arg = latex._group(text, start + len(r"\ensuremath"))
            if not arg:
                return None
            value, end = arg
        else:
            pair = {"$": ("$", "$"), r"\(": (r"\(", r"\)"),
                    "math": (r"\begin{math}", r"\end{math}")}.get(name)
            if not pair or not text.startswith(pair[0], start):
                return None
            left = start + len(pair[0])
            right = text.find(pair[1], left, left + 256)
            if right < left:
                return None
            value, end = text[left:right], right + len(pair[1])
        key = _tex_math(value)
        if len(key) >= 3 and _RELATION.search(key):
            return key, end
    return None


def _extract(pdf):
    def check_render_mode(op, args, *_):
        if op == b"Tr" and args and int(args[0]) in {3, 7}:
            raise ValueError("invisible text cannot establish page location")

    reader = PdfReader(BytesIO(pdf))
    if reader.is_encrypted or not len(reader.pages):
        raise ValueError("unavailable text layer")
    pages = []
    for page in reader.pages:
        text = page.extract_text(visitor_operand_before=check_render_mode)
        if not text.strip() and page.get_contents() is not None:
            # A scanned or undecodable page could hide a second occurrence.
            raise ValueError("incomplete text layer")
        pages.append(text)
    return pages


def _independent_pages(pdf, count):
    """Corroborate intact spans when a font has unmapped characters elsewhere."""
    from .optional_pdf import require_pymupdf

    pages = []
    with require_pymupdf().open(stream=pdf, filetype="pdf") as doc:
        if doc.is_encrypted or len(doc) != count:
            raise ValueError("Inconsistent PDF pages")
        for page in doc:
            if any(s.get("type") == 3 or s.get("opacity") == 0 for s in page.get_texttrace()):
                raise ValueError("Invisible text cannot establish a page")
            text = page.get_text()
            if not text.strip():
                raise ValueError("Incomplete independent text layer")
            pages.append(text)
    return pages


class _Index:
    def __init__(self, pages):
        self.prose = []
        self.inline = []
        self.lines = defaultdict(list)
        for page, text in enumerate(pages, 1):
            self.prose.append(_plain(text))
            self.inline.append(_math(text))
            for line_no, raw in enumerate(text.splitlines(), 1):
                line = _plain(raw)
                if not line:
                    continue
                for title in {line, _SECTION_NUMBER.sub("", line)}:
                    self.lines["section", title].append((page, line_no))
                expression = _math(_TAG.sub("", line))
                if _RELATION.search(expression):
                    self.lines["equation_line", expression].append((page, line_no))

    def _spans(self, kind, needle):
        for page, content in enumerate(self.prose if kind == "prose_words" else self.inline, 1):
            start = 0
            while (pos := content.find(needle, start)) >= 0:
                end = pos + len(needle)
                start = pos + 1
                if (pos and content[pos - 1] in "\x00\ufffd") or (end < len(content) and content[end] in "\x00\ufffd"):
                    continue
                if pos and content[pos - 1].isalnum() and needle[0].isalnum():
                    continue
                if end < len(content) and content[end].isalnum() and needle[-1].isalnum():
                    continue
                if kind == "inline_math" and (
                    (pos and content[pos - 1] in _CONTINUATION)
                    or (end < len(content) and content[end] in _CONTINUATION)
                ):
                    continue
                yield {"page": page, "normalized_page_span": [pos, end]}

    def find(self, kind, needle):
        if kind in {"section", "equation_line"}:
            lines = self.lines.get((kind, needle), ())
            for page, line in lines:
                yield {"page": page, "pdf_text_line": line}
            if kind == "equation_line" and len(lines) == 1:
                # A second, embedded copy still makes a short expression ambiguous.
                spans = self._spans("inline_math", needle)
                next(spans, None)
                yield from spans
        else:
            yield from self._spans(kind, needle)


def _source_key(kind, key):
    return ("math" if kind in {"equation_line", "inline_math"} else kind), key


def _unresolved(row, reason):
    row.update(page=None, page_evidence={"status": "REVIEW_REQUIRED", "reason": reason})


def _resolve(rows, tree, pages):
    idx = _Index(pages)
    cache = {}
    probes = {}
    keys = Counter()
    for i, row in enumerate(rows):
        _unresolved(row, "no_literal_anchor")
        if row["kind"] not in _ALLOWED:
            continue
        path = row["file"]
        if path not in cache:
            try:
                cache[path] = tree[path].decode("utf-8")
            except (KeyError, UnicodeError):
                cache[path] = ""
        if probe := _probe(row, cache[path]):
            probes[i] = probe
            keys[_source_key(row["kind"], probe[0])] += 1
    for i, (key, _) in probes.items():
        row = rows[i]
        kind = row["kind"]
        if keys[_source_key(kind, key)] != 1:
            _unresolved(row, "repeated_source")
            continue
        if kind == "inline_math" and len(key) < 5:
            _unresolved(row, "insufficient_inline_context")
            continue
        hits = idx.find(kind, key)
        first = next(hits, None)
        if not first:
            _unresolved(row, "not_found")
        elif next(hits, None):
            _unresolved(row, "ambiguous_pdf_match")
        else:
            row.update(page=first["page"], page_evidence={
                **first, "status": "VERIFIED", "method": "unique_pdf_" + kind,
                "match_sha256": sha256(key.encode()).hexdigest(),
            })
    _bind_groups(rows, probes)


def _bind_groups(rows, probes):
    """A display can span pages. Link a number only to its own matched source row."""
    for i, event in enumerate(rows):
        if event["kind"] != "display_environment":
            continue
        end = i + 1 + event["equation_lines"]
        indices = range(i + 1, end)
        if end > len(rows) or any(rows[n]["kind"] != "equation_line" for n in indices):
            continue
        pages = {rows[n]["page"] for n in indices}
        if len(pages) == 1 and None not in pages:
            event.update(page=rows[i + 1]["page"], page_evidence={
                "status": "VERIFIED", "method": "all_display_rows", "drilldown_indices": list(indices),
            })
        else:
            _unresolved(event, "unresolved_display_rows" if None in pages else "multiple_display_pages")
        for number in rows[end:end + event["numbered_equations"]]:
            if number["kind"] != "numbered_equation" or number.get("macro"):
                continue
            for n in indices:
                line = rows[n]
                if (line["page"] and line["file"] == number["file"]
                        and line["occurrence"] == number["occurrence"]
                        and line["char_start"] <= number["char_start"] < probes[n][1]):
                    number.update(page=line["page"], page_evidence={
                        "status": "VERIFIED", "method": "matched_source_row", "drilldown_indices": [n],
                    })
                    break


def bind_pages(report: dict, tree: dict[str, bytes], pdf: bytes) -> dict:
    """Locate events in a caller-bound PDF, without modifying the source report.

    Evidence is about page location only. The TeX number and counts remain
    source measurements, independent of what the PDF text layer can reproduce.
    """
    result = deepcopy(report)
    rows = result["drilldown"]
    pages = []
    reason = None
    independent = None
    damaged = []
    if digest := (report.get("analysis_binding") or {}).get("manuscript_sha256"):
        from paperstudio.manuscript.binding import bind_tree

        if bind_tree(tree)["manuscript_sha256"] != digest:
            reason = "source_binding_mismatch"
    if not reason:
        try:
            pages = _extract(pdf)
            damaged = [i for i, page in enumerate(pages, 1) if "\x00" in page or "\ufffd" in page]
            if damaged:
                independent = _independent_pages(pdf, len(pages))
        except Exception:
            # Reader and font decoders can raise backend-specific exceptions.
            reason = "pdf_text_unavailable"
    if reason:
        for row in rows:
            _unresolved(row, reason)
    else:
        _resolve(rows, tree, pages)
        if independent is not None:
            # Keep unreadable glyphs as barriers. Do not strip them and
            # concatenate neighboring text into a spurious exact match.
            second = deepcopy(rows)
            _resolve(second, tree, independent)
            for row, other in zip(rows, second, strict=True):
                if row["page"] is None:
                    continue
                if row["page"] != other["page"]:
                    _unresolved(row, "pdf_reader_disagreement")
                else:
                    row["page_evidence"]["corroboration"] = {
                        "reader": "pymupdf", "page": other["page"], **other["page_evidence"],
                    }
    sections = [row for row in rows if row["kind"] == "section"]
    if "section_details" in result:
        result["section_details"] = sections
    resolved = sum(r["page"] is not None for r in rows)
    result["page_binding"] = {
        "status": "VERIFIED" if resolved and resolved == len(rows) and not damaged else "REVIEW_REQUIRED",
        "pdf_sha256": sha256(pdf).hexdigest(), "page_count": len(pages) or None,
        "resolved": resolved, "unresolved": len(rows) - resolved,
        "method": "unique_pypdf_text" if not damaged else "cross_parser_unique_text",
        "reason": reason or ("unmapped_pdf_glyphs" if damaged else None),
        "unmapped_glyph_pages": damaged,
    }
    return result
