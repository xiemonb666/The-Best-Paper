"""Localize a potential leading folio without changing any PDF text layer."""

from __future__ import annotations

from io import BytesIO
import re

from .models import normalize_with_map

# An identifier such as 8Lemma2 has no boundary before its purported number.
_STATEMENT = re.compile(
    r"^(theorem|lemma|proposition|corollary|assumption|definition|théorème|lemme|satz)"
    r"\s+((?:[A-Z]\.?)?\d+(?:\.\d+)*|[IVXLCDM]+)\b", re.I,
)
_ALIASES = {"théorème": "theorem", "lemme": "lemma", "satz": "theorem"}
_PREFIX = re.compile(r"^([0-9]{1,5})(?=[^\W\d_])")
_FOLIO = re.compile(
    r"(?:[-–—·]\s*)?(?:page\s+|p\.\s*)?(\d{1,5})(?:\s*(?:/|of)\s*\d+)?(?:\s*[-–—·])?", re.I,
)


def margin_folio(line, width, height):
    """A bottom folio has a plausible position even when numbering starts mid-book."""
    if line.center < .91 * height:
        return None
    x = (line.box[0] + line.box[2]) / (2 * width)
    if not (x <= .18 or x >= .82 or .4 <= x <= .6):
        return None
    match = _FOLIO.fullmatch(line.text)
    return match[1] if match else None


def heading_candidate(text):
    """Return the recognized heading and the local raw span of any suspect prefix."""
    from .layout import _APPENDIX, _REFERENCES, _TOP

    prefix = _PREFIX.match(text)
    start = prefix.end() if prefix else 0
    suffix = text[start:]
    statement = _STATEMENT.match(suffix)
    if statement:
        kind = statement[1].casefold()
        return dict(kind=_ALIASES.get(kind, kind), title=statement[0], number=statement[2],
                    start=start, prefix=text[:start])
    title = suffix.rstrip(":：")
    if (_TOP.fullmatch(title) or _REFERENCES.fullmatch(title)
            or (title[1:2] != "." and len(title) <= 120 and _APPENDIX.fullmatch(title))):
        return dict(kind="section", title=title, start=start, prefix=text[:start])
    return None


def _reading(check, alternatives):
    """An order-independent page score cannot establish this specific boundary."""
    rows = {normalize_with_map(row)[0] for row in check.get("text", "").splitlines()}
    match = next((value for value in alternatives if normalize_with_map(value)[0] in rows), None)
    return dict(status=check["status"], matched_line=match)


def resolve_boundaries(pages, sizes, cross_check, repeated):
    """Resolve only the first substantive line, anchored to the preceding footer.

    The results key on (one-based page, native stream index). The raw observation,
    removed span and independent reader's local matches remain available for replay.
    """
    from .layout import _margin_key

    found = {}
    previous = []
    for number, (lines, (width, height)) in enumerate(zip(pages, sizes), 1):
        leading = [line for line in lines if line.center <= .20 * height
                   and not line.text.isdecimal()
                   and (_margin_key(line, height) not in repeated or _PREFIX.match(line.text))]
        if leading:
            line = min(leading, key=lambda row: (row.box[1], row.box[0]))
            head = heading_candidate(line.text)
            if head and (head["prefix"] or previous):
                prefix = head["prefix"]
                footers = [(row, label) for row, label in previous if not prefix or label == prefix]
                footer, label = footers[0] if len(footers) == 1 else (None, prefix)
                suffix = line.text[head["start"]:]
                checks = {"heading": _reading(cross_check(number), [
                    line.text, suffix, label + suffix, label + " " + suffix,
                ])}
                if footer:
                    checks["folio"] = _reading(cross_check(number - 1), [footer.text])
                reason = None
                if not footer:
                    reason = "missing or ambiguous preceding margin folio"
                elif line.source != "native" or footer.source != "native":
                    reason = "folio boundary lacks native glyph evidence"
                elif any(c["status"] != "MEASURED" or not c["matched_line"] for c in checks.values()):
                    reason = "independent reader did not confirm the folio and heading"
                # A clean native heading needs no repair when nothing corroborates a join.
                if not reason or prefix:
                    start = 0 if reason else head["start"]
                    normalized, offsets = normalize_with_map(line.text[start:])
                    found[number, line.stream_index] = dict(
                        status="EVIDENCE_CONFLICT" if reason else "MEASURED", reason=reason,
                        method="adjacent_page_geometry_and_pypdf", page=number,
                        bbox=list(line.box), stream_index=line.stream_index, raw_text=line.text,
                        normalized_text=normalized, norm_ops_inverse_map=[i + start for i in offsets],
                        removed_span=[0, start], heading=head, folio=label,
                        folio_page=number - 1 if footer else None,
                        folio_bbox=list(footer.box) if footer else None,
                        folio_stream_index=footer.stream_index if footer else None,
                        folio_raw_text=footer.text if footer else None, pypdf=checks,
                    )
        previous = [(row, label) for row in lines if (label := margin_folio(row, width, height))]
    return found


def inspect_boundaries(doc, fitz, data, *, limit=None):
    """Use the same decision in physical inventory and reading-order audits.

    Only candidate pages and their neighbours require a second parser.
    """
    from .extractor import _cross_check
    from .layout import collect_lines, recurring_lines

    numbers = range(len(doc) if limit is None else limit)
    sizes = [(doc[i].cropbox.width, doc[i].cropbox.height) for i in numbers]
    pages = [collect_lines(doc[i], fitz) for i in numbers]
    repeated = recurring_lines((lines, size[1]) for lines, size in zip(pages, sizes))
    checks = {}
    reader = None

    def check(number):
        nonlocal reader
        if number not in checks:
            if reader is None:
                from pypdf import PdfReader
                try:
                    reader = PdfReader(BytesIO(data))
                except Exception:
                    return {"status": "EXTRACTION_FAILED"}
            checks[number] = _cross_check(reader, number - 1, "\n".join(row.text for row in pages[number - 1]))
        return checks[number]

    return resolve_boundaries(pages, sizes, check, repeated), repeated
