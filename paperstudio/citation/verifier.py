"""Audit immutable bibliography objects. Registry queries are strictly opt-in."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from contextlib import nullcontext
from datetime import date
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any, Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from paperstudio.guard._syntax import (
    citation_links, citation_spans as citation_spans, expand_latex_inputs, visible,
)
from paperstudio.models import ProjectState, SourceFile
from .layers import measure_citation_layers as measure_citation_layers


class CitationEntryAudit(BaseModel):
    key: str
    entry_type: str = ""
    publication_version: str = ""
    raw_title: str = ""
    raw_authors: str = ""
    raw_year: str = ""
    raw_venue: str = ""
    raw_doi: str = ""
    raw_arxiv: str = ""
    raw_reference: str = ""
    cited_in_body: bool = False
    cite_count: int = 0
    local_issues: list[str] = Field(default_factory=list)
    reason_codes: list[str] = Field(default_factory=list)
    verification_status: Literal[
        "VERIFIED", "METADATA_MISMATCH", "SUSPECT_HALLUCINATION",
        "NO_CONFIDENT_MATCH", "AMBIGUOUS_MATCH",
        "UNVERIFIED_OFFLINE", "LOOKUP_ERROR", "UNDEFINED_KEY",
    ] = "UNVERIFIED_OFFLINE"
    matched_source: str = ""
    matched_title: str = ""
    matched_authors: str = ""
    matched_year: str = ""
    matched_url: str = ""
    title_similarity: float = 0.0
    mismatches: list[str] = Field(default_factory=list)
    explanation: str = ""


class CitationAuditReport(BaseModel):
    mode: Literal["offline", "online"] = "offline"
    manuscript_sha256: str = ""
    bib_sha256: str = ""
    total_bib_entries: int | None = 0
    total_cited_keys: int | None = 0
    citation_layers: dict[str, dict[str, Any]] = Field(default_factory=dict)
    undefined_keys: list[str] = Field(default_factory=list)
    unused_keys: list[str] = Field(default_factory=list)
    duplicate_keys: list[list[str]] = Field(default_factory=list)
    verified_count: int = 0
    mismatch_count: int = 0
    suspect_hallucination_count: int = 0
    no_confident_match_count: int = 0
    ambiguous_match_count: int = 0
    unverified_count: int = 0
    entries: list[CitationEntryAudit] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


_HEADER = re.compile(r"\\.|%[^\r\n]*|@(\w+)\s*([{(])")
_FIELD = re.compile(r"([\w:-]+)\s*=\s*")
_BARE = re.compile(r"[^,\s#]+")
_MONTHS = {month[:3].lower(): month for month in (
    "January", "February", "March", "April", "May", "June", "July", "August",
    "September", "October", "November", "December",
)}


def _balanced(text: str, pos: int, *, entry: bool = True) -> tuple[str, int]:
    """Read one entry or value, ignoring comments only between entry fields."""
    closing = {"{": "}", "(": ")", '"': '"'}[text[pos]]
    entry = entry and closing != '"'
    start = pos = pos + 1
    chunks = []
    depth = 0
    quoted = False
    while pos < len(text):
        char = text[pos]
        if char == "\\":
            pos += 2
            continue
        if not depth and not quoted and char == closing:
            chunks.append(text[start:pos])
            return "".join(chunks), pos + 1
        if entry and not depth and char == '"':
            quoted = not quoted
        elif entry and not depth and not quoted and char == "%":
            chunks.append(text[start:pos])
            pos = text.find("\n", pos)
            if pos < 0:
                break
            start = pos
        elif char == "{":
            depth += 1
        elif char == "}" and depth:
            depth -= 1
        pos += 1
    raise ValueError("unclosed BibTeX value")


def _bib_parts(text: str, path: str, warnings: list[str]):
    pos = 0
    while header := _HEADER.search(text, pos):
        pos = header.end()
        if header[1] is None:  # An escaped character or an outside comment.
            continue
        kind = header[1].lower()
        try:
            body, pos = _balanced(text, pos - 1)
            if kind in {"comment", "preamble"}:
                continue
            key, sep, rest = body.partition(",")
            if kind == "string":
                rest = body
            elif not sep or not key.strip() or re.search(r"[\s{}]", key.strip()):
                raise ValueError("invalid BibTeX key")
            fields = {}
            i = 0
            while i < len(rest):
                if rest[i] in " \t\r\n,":
                    i += 1
                    continue
                field = _FIELD.match(rest, i)
                if not field:
                    raise ValueError("invalid BibTeX field")
                i = field.end()
                parts = []
                while True:
                    if i < len(rest) and rest[i] in '{"':
                        value, i = _balanced(rest, i, entry=False)
                        parts.append((value, False))
                    else:
                        bare = _BARE.match(rest, i)
                        if not bare:
                            raise ValueError("missing BibTeX value")
                        parts.append((bare[0], True))
                        i = bare.end()
                    while i < len(rest) and rest[i].isspace():
                        i += 1
                    if i >= len(rest) or rest[i] != "#":
                        break
                    i += 1
                    while i < len(rest) and rest[i].isspace():
                        i += 1
                fields[field[1].lower()] = parts
            yield kind, key.strip(), fields
        except ValueError as exc:
            warnings.append(f"{path} @{header.start()} — {exc}")


def _parse_sources(sources, warnings: list[str]):
    # File enumeration order need not put the @string library first. Keep
    # quoted fragments distinct from macro references until all files are read.
    macros = {}
    entries = []
    for path, text in sources:
        for kind, key, fields in _bib_parts(text, path, warnings):
            if kind == "string":
                for name, parts in fields.items():
                    macros.setdefault(name, parts)
            entries.append((kind, key, fields))

    resolved = {k: v for k, v in _MONTHS.items() if k not in macros}

    def expand(parts, stack=()):
        result = []
        size = 0
        for token, bare in parts:
            if bare:
                name = token.lower()
                if name in macros and name not in resolved:
                    if name in stack or len(stack) >= 32:
                        raise ValueError(f"cyclic or excessively nested @string {name}")
                    resolved[name] = expand(macros[name], (*stack, name))
                token = resolved.get(name, token)
            size += len(token)
            if size > 1_000_000:
                raise ValueError("BibTeX field expansion is too large")
            result.append(token)
        return "".join(result)

    for kind, key, fields in entries:
        values = {}
        for field, parts in fields.items():
            try:
                if kind == "string":
                    # A later redefinition affects only subsequent entries.
                    resolved[field] = expand(parts)
                else:
                    values[field] = expand(parts).strip()
            except ValueError as exc:
                warnings.append(f"{'@string' if kind == 'string' else key}.{field} — {exc}")
        if kind != "string":
            yield kind, key, values


def _parse_bib(text: str, path: str, warnings: list[str]):
    """Shared single-source parser for the ingest key inventory."""
    yield from _parse_sources([(path, text)], warnings)


_TEX_LETTERS = {"o": "o", "l": "l", "i": "i", "j": "j", "ss": "ss",
                "ae": "ae", "oe": "oe", "aa": "a"}
_LETTERS = str.maketrans({"ø": "o", "ł": "l", "ı": "i", "æ": "ae", "œ": "oe"})
_NAME_SEPARATOR = re.compile(r"\\.|[{}]|\s+and\s+|,", re.I)
_PARTICLES = {"al", "bin", "da", "de", "del", "della", "den", "der", "di", "dos",
              "du", "el", "la", "le", "van", "von", "zu", "zur"}
_SUFFIX = re.compile(r"(?:,|\s)\s*(?:jr|sr|ii|iii|iv)\.?\s*$", re.I)


def _clean(value: str) -> str:
    value = re.sub(r"""\\(?:["'^~=.\x60]|[uvHckr]\b)\s*""", "", value)
    value = re.sub(r"\\(ss|ae|oe|aa|[olij])\b\s*", lambda m: _TEX_LETTERS[m[1].lower()], value, flags=re.I)
    value = re.sub(r"\\(?:text\w+|emph|mathrm)\b", "", value)
    return " ".join(value.replace("{", "").replace("}", "").split())


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", _clean(value).casefold().translate(_LETTERS))
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\bnon[-‐‑–]\s*(?=\w)", "non", value)
    return " ".join(re.findall(r"[^\W_]+", value))


def _split_names(value: str, *, commas: bool = False):
    depth = start = 0
    for token in _NAME_SEPARATOR.finditer(value):
        char = token[0]
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif not depth and not char.startswith("\\") and (char == ",") == commas:
            yield value[start:token.start()].strip()
            start = token.end()
    yield value[start:].strip()


def _authors(value: str) -> list[tuple[str, str]]:
    """Return ordered (family, given) pairs, preserving corporate names."""
    names = []
    for author in _split_names(value.strip()):
        parts = list(_split_names(_SUFFIX.sub("", author), commas=True))
        if len(parts) > 1:
            last, first = parts[0], parts[-1]
        elif author.startswith("{") and author.endswith("}"):
            last, first = author, ""
        else:
            words = _clean(parts[0]).split()
            if not words:
                continue
            i = len(words) - 1
            while i > 1 and words[i - 1].lower() in _PARTICLES:
                i -= 1
            last, first = " ".join(words[i:]), " ".join(words[:i])
        if family := _normalize(last):
            names.append((family, _normalize(first)))
    return names


def _same_name(a: tuple[str, str], b: tuple[str, str]) -> bool:
    last, first = a
    other_last, other_first = b
    # A registry display name has no comma to delimit a compound family name.
    if len(last) < len(other_last):
        last, first, other_last, other_first = other_last, other_first, last, first
    if last != other_last:
        full = f"{other_first} {other_last}".strip()
        if full == last and not first:
            return True
        if not full.endswith(" " + last):
            return False
        other_first = full[:-len(last)].strip()
    for x, y in zip(first.split(), other_first.split()):
        if x != y and (min(len(x), len(y)) > 1 or x[0] != y[0]):
            return False
    return True


def _authors_match(left: str, right: str) -> bool:
    if left.strip().startswith("{") or right.strip().startswith("{"):
        if _normalize(left) == _normalize(right) and _normalize(left):
            return True
    a, b = _authors(left), _authors(right)
    # BibTeX's terminal "and others" elides a nonempty suffix only.
    if a and a[-1] == ("others", "") and len(a) <= len(b):
        a = a[:-1]
        b = b[:len(a)]
    elif b and b[-1] == ("others", "") and len(b) <= len(a):
        b = b[:-1]
        a = a[:len(b)]
    return bool(a) and len(a) == len(b) and all(_same_name(x, y) for x, y in zip(a, b))


_VENUE_FIELDS = {
    "techreport": ("institution",),
    "phdthesis": ("school",),
    "mastersthesis": ("school",),
    "misc": ("howpublished", "eprint", "archiveprefix", "note"),
    "unpublished": ("howpublished", "eprint", "archiveprefix", "note"),
}

# arXiv changed from archive/YYMMNNN to YYMM.NNNN in April 2007
# and added the fifth sequence digit in January 2015.
_MONTH = r"(?:0[1-9]|1[0-2])"
_ARXIV_ID = (
    rf"(?:"
    rf"(?:07(?:0[4-9]|1[0-2])|(?:0[89]|1[0-4]){_MONTH})\.(?!0000)[0-9]{{4}}"
    rf"|(?:1[5-9]|[2-9][0-9]){_MONTH}\.(?!00000)[0-9]{{5}}"
    rf"|[a-z][a-z-]*(?:\.[a-z]{{2}})?/"
    rf"(?:91(?:0[7-9]|1[0-2])|(?:9[2-9]|0[0-6]){_MONTH}|070[1-3])(?!000)[0-9]{{3}}"
    rf")(?:v[1-9][0-9]*)?"
)
_ARXIV = re.compile(
    r"(?<![\w.-])(?:(?:https?://)?(?:(?:www|export)\.)?arxiv\.org/(?:abs|pdf|html)/"
    r"|arxiv(?:\s+preprint)?(?:\s*[:.]\s*|\s+))"
    rf"({_ARXIV_ID})(?:\.pdf)?(?![\w/-]|\.[a-z0-9])", re.I,
)


def _arxiv_id(fields: dict[str, str]) -> str:
    prefix = fields.get("archiveprefix") or fields.get("eprinttype", "")
    if _normalize(prefix) in {"", "arxiv"}:
        eprint = _clean(fields.get("eprint", ""))
        if re.fullmatch(_ARXIV_ID, eprint, re.I):
            return eprint
        if match := _ARXIV.search(eprint):
            return match[1]
    for field in ("url", "note", "journal", "booktitle", "howpublished"):
        if match := _ARXIV.search(fields.get(field, "").replace("{", "").replace("}", "")):
            return match[1]
    return ""


def _publication_year(fields: dict[str, str]) -> str:
    """Prefer an explicit year. Accept BibLaTeX dates at year, month or day precision."""
    if year := fields.get("year", "").strip():
        return year
    value = fields.get("date", "").strip()
    if not re.fullmatch(r"[0-9]{4}(?:-[0-9]{2}(?:-[0-9]{2})?)?", value):
        return ""
    try:
        date.fromisoformat(value + "-01" * (2 - value.count("-")))
    except ValueError:
        return ""
    return value[:4]


def _entry(kind, key, fields, count):
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", fields.get("doi", ""), flags=re.I)
    if not doi and (url := re.match(r"https?://(?:dx\.)?doi\.org/(.+)", fields.get("url", ""), re.I)):
        doi = url[1]
    arxiv = _arxiv_id(fields)
    venues = ("booktitle", "journal", "publisher", *_VENUE_FIELDS.get(kind, ()))
    venue = next((fields[name] for name in venues if fields.get(name)), "")
    if not venue and arxiv and kind == "misc":
        venue = "arXiv"
    # Preserve explicit edition information even when titles and authors
    # coincide. These are local descriptors, never external verification.
    description = " ".join(fields.get(k, "") for k in ("title", "note", "version", "edition"))
    if re.search(r"\b(?:extended|expanded|full)\s+(?:paper|version|edition)\b", _normalize(description)):
        version = "extended"
    elif kind in {"conference", "inproceedings"}:
        version = "conference"
    elif kind == "article" and fields.get("journal") and "arxiv" not in _normalize(venue):
        version = "journal"
    else:
        version = "preprint" if arxiv else ""
    entry = CitationEntryAudit(
        key=key, entry_type=kind, publication_version=version,
        raw_title=fields.get("title", ""), raw_authors=fields.get("author", ""),
        raw_venue=venue, raw_year=_publication_year(fields), raw_doi=doi, raw_arxiv=arxiv,
        cite_count=count, cited_in_body=bool(count),
    )
    issues = entry.local_issues
    if not count:
        issues.append("unused_in_body")
    for name, value in (("title", entry.raw_title), ("author", entry.raw_authors),
                        ("year", entry.raw_year), ("venue", entry.raw_venue)):
        if not value:
            issues.append("missing_" + name)
    if entry.raw_year:
        if not re.fullmatch(r"[0-9]{4}", entry.raw_year):
            issues.append("invalid_year")
        elif int(entry.raw_year) > date.today().year:
            issues.append("future_year")
    if re.search(r"\b(?:tbd|x{4,}|2099|placeholder)\b", " ".join([key, *fields.values()]), re.I):
        issues.append("suspicious_placeholder")
    return entry


def _duplicates(report: CitationAuditReport) -> None:
    by_key = defaultdict(list)
    by_doi = defaultdict(list)
    by_title_author = defaultdict(list)
    for entry in report.entries:
        by_key[entry.key].append(entry)
        if entry.raw_doi:
            by_doi[entry.raw_doi.casefold()].append(entry)
        title = _normalize(entry.raw_title)
        if title:
            surnames = {last for last, _ in _authors(entry.raw_authors)} - {"others"}
            for surname in sorted(surnames):
                by_title_author[title, surname, entry.publication_version].append(entry)

    seen = set()

    def mark(group, issue="duplicate_entry"):
        if len(group) < 2:
            return
        keys = tuple(sorted(e.key for e in group))
        if keys not in seen:
            seen.add(keys)
            report.duplicate_keys.append(list(keys))
        for entry in group:
            if issue not in entry.local_issues:
                entry.local_issues.append(issue)

    for group in by_key.values():
        mark(group, "duplicate_key")
    for group in by_doi.values():
        mark(group)
    for group in by_title_author.values():
        if len(group) < 2:
            continue
        # A record with no DOI may match either of two editions. Do not
        # transitively label the distinct DOI-bearing editions as duplicates.
        editions = defaultdict(list)
        for entry in group:
            editions[entry.raw_doi.casefold()].append(entry)
        unknown = editions.pop("", [])
        if not editions:
            mark(unknown)
        elif unknown:
            for edition in editions.values():
                mark(edition + unknown)


def _read_object(root: Path, file: SourceFile) -> bytes | None:
    for folder in ("objects/sha256", "objects"):
        obj = root / folder / file.sha256
        try:
            if obj.resolve() != obj or not obj.is_file():
                continue
            data = obj.read_bytes()
            if hashlib.sha256(data).hexdigest() == file.sha256:
                return data
        except (OSError, RuntimeError):
            continue
    return None


def _read_text(root: Path, file: SourceFile, report: CitationAuditReport) -> str | None:
    data = _read_object(root, file)
    if data is not None:
        try:
            return data.decode(file.encoding or "utf-8")
        except (UnicodeError, LookupError):
            pass
    report.warnings.append(f"Cannot read, decode or verify the SHA-256 of {file.path}. Check missing citations.")
    return None


def _body_texts(state: ProjectState, root: Path, report: CitationAuditReport):
    # A read-only container may reference a chapter or an inline bibliography
    # without producing editable nodes. Count repeated inputs in reading order.
    if state.project.format == "latex" and state.files:
        files = {}
        for file in state.files:
            if file.encoding and not file.path.lower().endswith(".bib"):
                text = _read_text(root, file, report)
                if text is not None:
                    files[file.path.replace("\\", "/")] = visible(text, markdown=False)[0]
        entry = state.project.entrypoint.replace("\\", "/")
        if entry in files:
            issues = Counter()
            yield expand_latex_inputs(entry, files, issues)
            report.warnings.extend(f"{code}: {path}" for code, path in issues)
            return
    for node in state.nodes:
        if node.type not in ("comment", "code") and node.metadata.get("pdf_role") != "comparison":
            yield node.text


def _local_audit(state: ProjectState, report: CitationAuditReport):
    root = Path(state.project.project_dir).resolve()
    counts = Counter()
    inline = set()
    texts = list(_body_texts(state, root, report))
    body_warnings = len(report.warnings)
    for text in texts:
        for _, _, op, keys in citation_links(text, latex=state.project.format == "latex"):
            if op == "bibitem":
                inline.update(keys)
            else:
                counts.update(keys)
    defined = set()
    sources = (
        (file.path, text) for file in state.files if file.path.lower().endswith(".bib")
        if (text := _read_text(root, file, report)) is not None
    )
    for kind, key, fields in _parse_sources(sources, report.warnings):
        report.entries.append(_entry(kind, key, fields, counts[key]))
        defined.add(key)
    _duplicates(report)
    # Inline bibliographies are free-form text. A key is known, but structured
    # metadata cannot be inferred safely or sent to an online registry.
    for key in sorted(inline - defined):
        report.entries.append(CitationEntryAudit(
            key=key, entry_type="bibitem", cite_count=counts[key], cited_in_body=bool(counts[key]),
            local_issues=[] if counts[key] else ["unused_in_body"],
        ))
    defined.update(inline)
    report.total_bib_entries = len(report.entries)
    report.total_cited_keys = len(counts)
    report.unused_keys = sorted(defined - counts.keys())
    report.undefined_keys = sorted(counts.keys() - defined)
    for key in report.undefined_keys:
        report.entries.append(CitationEntryAudit(
            key=key, cited_in_body=True, cite_count=counts[key], local_issues=["undefined_in_bib"],
            verification_status="UNDEFINED_KEY", explanation="No entry was found for this citation key.",
        ))
    for entry in report.entries:
        entry.reason_codes.extend(entry.local_issues)
    report.citation_layers = measure_citation_layers(
        source_text="\n".join(texts), latex=state.project.format == "latex",
        bib_keys=[e.key for e in report.entries if e.entry_type],
        source_errors=report.warnings[:body_warnings], bibliography_errors=report.warnings[body_warnings:],
    )


def _pdf_audit(state: ProjectState, report: CitationAuditReport):
    primary = next((f for f in state.files if f.path.lower().endswith(".pdf")
                    and not f.path.replace("\\", "/").casefold().startswith("comparison/")), None)
    data = _read_object(Path(state.project.project_dir).resolve(), primary) if primary else None
    if data is None:
        report.warnings.append("Primary PDF missing or SHA-256 mismatch. Link coverage unavailable.")
    report.citation_layers = measure_citation_layers(
        nodes=state.nodes, pdf_data=data, source_errors=report.warnings,
    )
    links = report.citation_layers["in_text_links"]
    bibliography = report.citation_layers["bibliography"]
    for layer in (links, bibliography):
        if layer["reason"]:
            report.warnings.append(layer["reason"])
    records = bibliography["evidence"]["parsed_references"]
    # Ordinals identify records locally. They do not imply a mapping to
    # hyperref destinations or to source BibTeX keys.
    report.entries = [
        CitationEntryAudit(key=f"pdf-reference-{i}", entry_type="pdf_reference", raw_reference=text,
                           explanation="PDF reference text only. Registry and source support not verified.")
        for i, text in enumerate(records, 1)
    ]
    report.total_bib_entries = len(records) if records or bibliography["status"] == "VERIFIED_ABSENT" else None
    destinations = links["evidence"]["destination_fragments"]
    report.total_cited_keys = len(destinations) if destinations or links["status"] == "VERIFIED_ABSENT" else None
    if report.total_cited_keys is None:
        report.warnings.append("Unique citation keys unavailable. Text matches cannot establish unique works.")
    report.warnings.append("PDF-only audit counts named destinations and parsed references. "
                           "No registry metadata or claim support was verified.")


class _Record(BaseModel):
    source: str
    title: str = Field(min_length=1)
    authors: str
    year: str
    url: str


def _crossref(item: dict) -> _Record:
    names = [" ".join(filter(None, (a.get("given"), a.get("family") or a.get("name"))))
             for a in item.get("author", [])]
    year = next((str(item[k]["date-parts"][0][0]) for k in
                 ("published", "published-print", "published-online", "issued", "created")
                 if item.get(k, {}).get("date-parts")), "")
    title = item["title"]
    return _Record(source="crossref", title=title[0] if isinstance(title, list) else title,
                   authors=" and ".join(names), year=year,
                   url=item.get("URL") or ("https://doi.org/" + item["DOI"] if item.get("DOI") else ""))


def _openalex(item: dict) -> _Record:
    return _Record(
        source="openalex", title=item.get("title") or item["display_name"],
        authors=" and ".join(a["author"]["display_name"] for a in item.get("authorships", [])),
        year=str(item.get("publication_year") or ""), url=item.get("doi") or item.get("id") or "",
    )


def _atom(xml: str) -> list[_Record]:
    if "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
        raise ValueError("unexpected DTD")
    feed = ET.fromstring(xml)
    if feed.tag.split("}")[-1] != "feed":
        raise ValueError("invalid Atom")
    records = []
    items = feed.findall("{*}entry")
    for item in items:
        title = " ".join(item.findtext("{*}title", "").split())
        if not _normalize(title) or title.lower() == "error":
            continue
        records.append(_Record(
            source="arxiv", title=title, year=item.findtext("{*}published", "")[:4],
            authors=" and ".join(a.text or "" for a in item.findall("{*}author/{*}name")),
            url=item.findtext("{*}id", ""),
        ))
    if items and not records:
        raise ValueError("no usable arXiv entries")
    return records


def _title_score(left: str, right: str) -> tuple[bool, float]:
    a, b = (_normalize(t).split() for t in (left, right))
    if not a or not b:
        return False, 0.0
    # Similarity ranks candidates for inspection. Even a single substituted
    # word in an otherwise identical long title can change the claimed result.
    if a == b:
        return True, 1.0
    return False, SequenceMatcher(None, a, b, autojunk=False).ratio()


def _year_gap(year: str, other: str) -> int | None:
    if all(re.fullmatch(r"[0-9]{4}", y) for y in (year, other)):
        return abs(int(year) - int(other))
    return None


_CROSSREF = "https://api.crossref.org/works"
_OPENALEX = "https://api.openalex.org/works"
_ARXIV_API = "https://export.arxiv.org/api/query"
_ARXIV_LOCK = Lock()
_ARXIV_INTERVAL = 3.0
_arxiv_next = 0.0
_LOOKUP_ERRORS = (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, LookupError,
                  AttributeError, TypeError, ET.ParseError, OverflowError)


def _retry_delay(response: httpx.Response, attempt: int) -> float:
    value = response.headers.get("Retry-After", "").strip()
    if value.isascii() and value.isdigit():
        return float(value)
    if value:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    return 0.5 * (2 ** attempt)


def _get(client: httpx.Client, timeout: float, url: str, **params) -> httpx.Response:
    global _arxiv_next
    for attempt in range(3):
        # Serialize arXiv requests across simultaneous audits, including retries.
        with _ARXIV_LOCK if url == _ARXIV_API else nullcontext():
            if url == _ARXIV_API:
                wait = _arxiv_next - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                _arxiv_next = time.monotonic() + _ARXIV_INTERVAL
            response = client.get(url, params=params, timeout=timeout, follow_redirects=True, headers={
                "User-Agent": "PaperStudio/7.1 (scientific-citation-audit)",
            })
        if response.status_code not in (429, 503) or attempt == 2:
            break
        delay = _retry_delay(response, attempt)
        if delay > 10:  # Defer to another provider instead of retrying too early.
            break
        time.sleep(delay)
    response.raise_for_status()
    return response


def _records(items, parse) -> list[_Record]:
    if not isinstance(items, list):
        raise ValueError("invalid registry result list")
    records = []
    for item in items:
        try:
            record = parse(item)
            if _normalize(record.title):
                records.append(record)
        except _LOOKUP_ERRORS:
            continue
    if items and not records:
        raise ValueError("no usable registry records")
    return records


def _rank(entry: CitationEntryAudit, record: _Record):
    exact, similarity = _title_score(entry.raw_title, record.title)
    author = _authors_match(entry.raw_authors, record.authors)
    gap = _year_gap(entry.raw_year, record.year)
    year = gap in (0, 1)
    return exact and author and year, similarity, exact, author, year, gap == 0


def _describe_match(entry: CitationEntryAudit, best: _Record, *, by_id: bool):
    verified, similarity, title, author, year, same_year = _rank(entry, best)
    entry.matched_source, entry.matched_title = best.source, best.title
    entry.matched_authors, entry.matched_year = best.authors, best.year
    entry.matched_url, entry.title_similarity = best.url, similarity
    label = {"crossref": "Crossref", "openalex": "OpenAlex", "arxiv": "arXiv"}[best.source]
    for field, original, result, matches in (
        ("title", entry.raw_title, best.title, title),
        ("authors", entry.raw_authors, best.authors, author),
        ("year", entry.raw_year, best.year, year),
    ):
        if not matches:
            entry.reason_codes.append(field + "_mismatch")
            entry.mismatches.append(
                f"Check the {field}. BibTeX lists {original or '[missing]'}. "
                f"{label} lists {result or '[missing]'}."
            )
    if verified and not entry.mismatches:
        entry.verification_status = "VERIFIED"
        entry.reason_codes.append("metadata_match")
        entry.explanation = f"The title and authors match the {label} record."
    else:
        # A search miss is never evidence of fabrication. Reserve this warning
        # for a resolved identifier that points to an unrelated work and team.
        left = {n for n, _ in _authors(entry.raw_authors)} - {"others"}
        right = {n for n, _ in _authors(best.authors)} - {"others"}
        if (by_id and similarity < .35 and _normalize(entry.raw_title)
                and not author and left and right and left.isdisjoint(right)):
            entry.verification_status = "SUSPECT_HALLUCINATION"
            entry.reason_codes.append("identifier_contradiction")
            entry.explanation = "The identifier resolves to a different work. Check the original source. "
        else:
            entry.verification_status = "METADATA_MISMATCH"
            entry.explanation = "Check the candidate record. "
        entry.explanation += " ".join(entry.mismatches)
    if year and not same_year:
        entry.reason_codes.append("year_offset_one")
        entry.explanation += (f" The dates differ by 1 year ({entry.raw_year} and {best.year}). "
                              "This can reflect preprint and publication dates.")


def _lookup(entry: CitationEntryAudit, client: httpx.Client, timeout: float):
    def get(url, **params):
        return _get(client, timeout, url, **params)

    failed = []

    def attempt(source, request, *, identifier=False):
        try:
            results = request()
        except _LOOKUP_ERRORS as exc:
            if not (identifier and isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404):
                entry.reason_codes.append(source + "_lookup_error")
                failed.append(source)
                return []
            results = []
        if identifier and not results:
            if source == "doi":
                entry.mismatches.append(f"Crossref did not return DOI {entry.raw_doi} (404).")
            else:
                entry.mismatches.append(f"arXiv did not return identifier {entry.raw_arxiv}.")
            entry.reason_codes.append(source + "_not_found")
        return results

    if entry.raw_doi:
        url = _CROSSREF + "/" + quote(entry.raw_doi, safe="/")
        records = attempt("doi", lambda: _records([get(url).json()["message"]], _crossref), identifier=True)
        if records:
            _describe_match(entry, records[0], by_id=True)
            return
    if entry.raw_arxiv:
        records = attempt("arxiv_id", lambda: _atom(get(_ARXIV_API, id_list=entry.raw_arxiv).text),
                          identifier=True)
        if records:
            _describe_match(entry, records[0], by_id=True)
            return

    clean = _clean(entry.raw_title)
    if not _normalize(clean):
        entry.verification_status = "LOOKUP_ERROR" if failed else "NO_CONFIDENT_MATCH"
        entry.reason_codes.append("missing_search_title")
        entry.explanation = "No usable identifier or title is available for verification."
        return

    def title_search():
        names = _authors(entry.raw_authors)
        params = {"query.title": clean, "rows": 10}
        # OpenAlex interprets commas and colons as filter syntax even after
        # URL decoding. Keep punctuation intact for matching and other registries.
        openalex_title = " ".join(re.sub(r"[,:]", " ", clean).split())
        if names:
            params["query.author"] = names[0][0]
        for source, request in (
            ("openalex", lambda: _records(
                get(_OPENALEX, filter="title.search:" + openalex_title, **{"per-page": 10}).json()["results"],
                _openalex,
            )),
            ("crossref", lambda: _records(get(_CROSSREF, **params).json()["message"]["items"], _crossref)),
            ("arxiv", lambda: _atom(get(
                _ARXIV_API, search_query='ti:"' + clean.replace('"', " ") + '"', max_results=10,
            ).text)),
        ):
            candidates = [(_rank(entry, r), r) for r in attempt(source, request)]
            yield from candidates
            if any(rank[0] for rank, _ in candidates):
                break

    ranked = sorted(title_search(), key=lambda pair: pair[0], reverse=True)
    if ranked:
        rank, best = ranked[0]
        _, similarity, exact, author, year, _ = rank
        if exact or (similarity >= .55 and (author or (similarity >= .8 and year))):
            # Multiple equally good identities require a human decision. Repeated
            # hits for the same DOI or the same metadata carry no extra weight.
            for other_rank, other in ranked[1:]:
                if other_rank != rank:
                    break
                if best.url and best.url.casefold() == other.url.casefold():
                    continue
                if (best.source == other.source and best.url and other.url
                        or _normalize(best.title) != _normalize(other.title)
                        or _normalize(best.authors) != _normalize(other.authors)
                        or best.year != other.year):
                    entry.verification_status = "AMBIGUOUS_MATCH"
                    entry.reason_codes.append("ambiguous_match")
                    entry.explanation = "Multiple records fit this citation equally well. Check the identifier."
                    return
            _describe_match(entry, best, by_id=False)
            return
    if failed:
        entry.verification_status = "LOOKUP_ERROR"
        entry.explanation = "Some registry requests failed and no confident match was found."
    else:
        entry.verification_status = "NO_CONFIDENT_MATCH"
        entry.reason_codes.append("no_confident_match")
        entry.explanation = "The search found no confident match. Check the original source."


def _fingerprints(state: ProjectState) -> tuple[str, str]:
    # Match the diagnosis-plan manifest without importing editorial.pipeline,
    # which itself depends on this module.
    files = sorted((f.path, f.sha256) for f in state.files)

    def digest(manifest):
        return hashlib.sha256(json.dumps(manifest, ensure_ascii=False).encode("utf-8")).hexdigest()

    return digest(files), digest([(p, h) for p, h in files if p.lower().endswith(".bib")])


def verify_project_citations(state: ProjectState, *, online: bool = False, max_online: int = 50,
                             timeout: float = 12.0, http_client: httpx.Client | None = None) -> CitationAuditReport:
    manuscript_sha256, bib_sha256 = _fingerprints(state)
    report = CitationAuditReport(mode="online" if online else "offline", manuscript_sha256=manuscript_sha256,
                                 bib_sha256=bib_sha256)
    if state.project.format in ("pdf", "pdf_compare"):
        _pdf_audit(state, report)
    else:
        _local_audit(state, report)
    cited = [e for e in report.entries if e.cited_in_body and e.entry_type and e.entry_type != "bibitem"]
    cited.sort(key=lambda e: -e.cite_count)
    limit = max(0, max_online)
    if online and len(cited) > limit:
        report.warnings.append(f"truncated_at_cap: max_online={limit}, skipped={len(cited) - limit}")
        for entry in cited[limit:]:
            entry.reason_codes.append("online_limit")
    if online and cited and limit:
        with (nullcontext(http_client) if http_client is not None else httpx.Client(follow_redirects=True)) as client:
            for entry in cited[:limit]:
                try:
                    _lookup(entry, client, timeout)
                except _LOOKUP_ERRORS as exc:
                    entry.verification_status = "LOOKUP_ERROR"
                    entry.reason_codes.append("lookup_error")
                    entry.explanation = f"Could not retrieve or parse the registry record ({type(exc).__name__})."
    counts = Counter(e.verification_status for e in report.entries)
    report.verified_count = counts["VERIFIED"]
    report.mismatch_count = counts["METADATA_MISMATCH"]
    report.suspect_hallucination_count = counts["SUSPECT_HALLUCINATION"]
    report.no_confident_match_count = counts["NO_CONFIDENT_MATCH"]
    report.ambiguous_match_count = counts["AMBIGUOUS_MATCH"]
    report.unverified_count = (counts["UNVERIFIED_OFFLINE"] + counts["LOOKUP_ERROR"]
                               + counts["NO_CONFIDENT_MATCH"] + counts["AMBIGUOUS_MATCH"])
    if online and cited:
        from paperstudio.docgraph.models import FieldMeasurement, MeasurementStatus as Status

        conflict = report.mismatch_count + report.suspect_hallucination_count
        status = (Status.EVIDENCE_CONFLICT if conflict else
                  Status.MEASURED if report.verified_count == len(cited) else Status.EXTRACTION_FAILED)
        evidence = {"eligible": len(cited), "verified": report.verified_count,
                    "mismatches": conflict, "outcomes": dict(Counter(e.verification_status for e in cited))}
        report.citation_layers["external_metadata"] = FieldMeasurement(
            status=status, value=evidence if status == Status.MEASURED else None, evidence=evidence,
            reason=("Registry records contradict manuscript metadata." if conflict else
                    "Registry coverage incomplete." if status == Status.EXTRACTION_FAILED else None),
        ).model_dump(mode="json")
    return report


def save_citation_audit(project_dir: Path, report: CitationAuditReport) -> Path:
    path = Path(project_dir) / "artifacts" / "citation_audit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with stream:
            stream.write(report.model_dump_json(indent=2).encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)
    return path


def load_citation_audit(project_dir: Path, *, state: ProjectState | None = None) -> CitationAuditReport | None:
    path = Path(project_dir) / "artifacts" / "citation_audit.json"
    if not path.is_file():
        return None
    report = CitationAuditReport.model_validate_json(path.read_bytes())
    if not report.citation_layers:
        # Older reports contain no proof that the PDF was inspected. Readers
        # without a ProjectState cannot safely infer the original input type.
        return None
    if state is not None and _fingerprints(state) != (report.manuscript_sha256, report.bib_sha256):
        return None
    return report
