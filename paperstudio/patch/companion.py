"""Check whether a companion PDF can support source-localized comparisons."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable, Mapping
from hashlib import sha256
from io import BytesIO
import json
import re
from typing import Any
from unicodedata import normalize

from paperstudio.ingest.pdf import _pymupdf
from paperstudio.ingest.pdf_locator import _tokens, strip_latex_for_pdf_match
from paperstudio.models import ProjectState, Proposal
from .companion_assets import compare_graphics


def _extract(data: bytes) -> list[str]:
    if fitz := _pymupdf():
        with fitz.open(stream=data, filetype="pdf") as doc:
            return [page.get_text("text") for page in doc]
    from pypdf import PdfReader

    return [page.extract_text() or "" for page in PdfReader(BytesIO(data)).pages]


def _passages(state: ProjectState) -> Iterable[tuple[str, str]]:
    for node in state.nodes:
        if node.type in {"other", "code", "comment", "running_title", "equation"}:
            continue
        if node.type in {"figure", "table", "algorithm"}:
            text = node.metadata.get("caption") or ""
        elif node.type == "title":
            text = node.title or node.text
        else:
            text = node.text
        if state.project.format == "latex":
            text = strip_latex_for_pdf_match(text)
        if text:
            yield node.type, text


def _phrases(words: list[str]) -> Counter:
    return Counter(zip(words, words[1:], words[2:]))


def _fraction(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 6) if denominator else 0.0


def _ordered_fraction(source: Counter, printed: Counter) -> float | None:
    """Longest ordered subsequence of unique shared trigrams, in O(n log n)."""
    positions = {k: i for i, k in enumerate(printed) if printed[k] == source[k] == 1}
    ends = []
    for key in source:
        if key not in positions:
            continue
        index = bisect_left(ends, positions[key])
        if index == len(ends):
            ends.append(positions[key])
        else:
            ends[index] = positions[key]
    return _fraction(len(ends), len(positions)) if positions else None


def _numbers(text: str) -> Counter:
    # The word tokenizer intentionally drops operators. Preserve the sign and
    # decimal part of a measurement before deciding whether to trust a baseline.
    text = normalize("NFKC", text).replace("−", "-")
    return Counter(re.findall(r"(?<![\w.])[+-]?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?", text))


def assess_companion(state: ProjectState, pdf: bytes, *,
                     compiled_from_source: bool = False,
                     objects: Mapping[str, bytes] | None = None) -> dict[str, Any]:
    """Measure source coverage without treating a filename as evidence.

    An internally compiled baseline has known provenance. For external PDFs
    require broad ordered text agreement, including the title when available.
    Repeated boilerplate cannot stand in for absent passages. Positive document
    evidence still requires independent localization of the individual edit.
    """
    inventory = sorted((f.path, f.sha256) for f in state.files)
    result: dict[str, Any] = {
        "pdf_sha256": sha256(pdf).hexdigest(),
        "source_sha256": sha256(json.dumps(inventory, ensure_ascii=False).encode()).hexdigest(),
        "compiled_from_source": compiled_from_source,
        "metrics": {},
    }

    def finish(status: str, reason: str) -> dict[str, Any]:
        warning = ""
        if status != "matched":
            warning = (f"Companion PDF {status}. {reason}. Visual comparison only. "
                       "Changes cannot be attributed to individual source edits.")
        return {**result, "status": status, "reason": reason, "warning": warning,
                "causal_attribution": status == "matched"}

    if compiled_from_source:
        return finish("matched", "Compiled from the current source snapshot")
    graphics = compare_graphics(state, pdf, objects)
    result["graphics"] = graphics
    try:
        pages = _extract(pdf)
    except Exception:
        # Extraction is supplementary. A renderer may still display these pages.
        return finish("unverified", "Could not extract PDF text")
    visible = list(_passages(state))
    passages = [(kind, _tokens(text)) for kind, text in visible]
    pdf_text = "\n".join(pages)
    printed = _tokens(pdf_text)
    missing_values = (_numbers("\n".join(text for _, text in visible)) - _numbers(pdf_text)).total()
    source = [word for _, words in passages for word in words]
    source_phrases = Counter()
    printed_phrases = _phrases(printed)
    absent = 0
    for kind, words in passages:
        phrases = _phrases(words)
        source_phrases.update(phrases)
        if kind != "title" and len(words) >= 6 and not (phrases.keys() & printed_phrases.keys()):
            absent += 1
    shared = (source_phrases & printed_phrases).total()
    order_coverage = _ordered_fraction(source_phrases, printed_phrases)
    coverage = _fraction(shared, source_phrases.total())
    pdf_coverage = _fraction(shared, printed_phrases.total())
    terms = (Counter(source) & Counter(printed)).total()
    term_coverage = _fraction(terms, len(source))
    title = next((words for kind, words in passages if kind == "title" and len(words) >= 4), [])
    title_coverage = (_fraction((Counter(title) & Counter(_tokens(pages[0]))).total(), len(title))
                      if title and pages else None)
    result["metrics"] = {
        "source_tokens": len(source), "pdf_tokens": len(printed),
        "matched_trigrams": shared, "source_trigrams": source_phrases.total(),
        "source_coverage": coverage, "pdf_coverage": pdf_coverage,
        "order_coverage": order_coverage, "missing_numbers": missing_values,
        "term_coverage": term_coverage, "title_coverage": title_coverage,
        "absent_passages": absent, "pages": len(pages),
    }
    if graphics["mismatch"]:
        return finish("mismatch", "Referenced graphic content differs from the embedded PDF objects")
    if not printed or not source:
        return finish("unverified", "The source or PDF has no comparable text")
    if title_coverage is not None and title_coverage < .5:
        return finish("mismatch", "The first page does not support the manuscript title")
    if len(source) >= 2 and term_coverage < .4:
        return finish("mismatch", "Most manuscript terms are absent from the PDF")
    if len(source) < 4 or not source_phrases:
        return finish("unverified", "Too little distinct source text to check ordered phrases")
    if coverage < .35 or absent and coverage < .65:
        return finish("mismatch", "The PDF does not contain the ordered manuscript passages")
    if graphics["unverified"]:
        return finish("unverified", "Not all referenced graphics could be verified in the PDF")
    if missing_values:
        return finish("unverified", "The PDF does not support all printed source values and signs")
    if order_coverage is None or order_coverage < .9:
        return finish("unverified", "Passage order is ambiguous or differs from the source")
    if (coverage < .9 or term_coverage < .9 or pdf_coverage < .25 or absent
            or title_coverage is not None and title_coverage < .8
            or len(set(source)) < 4):
        return finish("unverified", "Partial text agreement cannot establish a common baseline")
    return finish("matched", "Ordered manuscript passages are supported by the PDF text")


def clear_companion_locations(proposals: Iterable[Proposal]) -> None:
    """Revoke stale source-side coordinates without deleting the visual comparison."""
    for proposal in proposals:
        proposal.match_confidence = "unmatched"
        anchors = list(proposal.source_anchors)
        for op in (*proposal.suggested_ops, *proposal.custom_ops):
            anchors.append(op.anchor)
            if op.target_anchor is not None:
                anchors.append(op.target_anchor)
        for anchor in anchors:
            anchor.pdf_page, anchor.pdf_rects, anchor.pdf_page_rects = None, [], {}
            anchor.pdf_match_confidence = "unmatched"
