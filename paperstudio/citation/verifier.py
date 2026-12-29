"""Audit immutable bibliography objects. Registry queries are strictly opt-in."""

from __future__ import annotations

import hashlib
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from contextlib import nullcontext
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from paperstudio.guard._syntax import (
    citation_links, citation_spans as citation_spans, expand_latex_inputs, visible,
)
from paperstudio.models import ProjectState, SourceFile


class CitationEntryAudit(BaseModel):
    key: str
    entry_type: str = ""
    raw_title: str = ""
    raw_authors: str = ""
    raw_year: str = ""
    raw_venue: str = ""
    raw_doi: str = ""
    raw_arxiv: str = ""
    cited_in_body: bool = False
    cite_count: int = 0
    local_issues: list[str] = Field(default_factory=list)
    verification_status: Literal[
        "VERIFIED", "METADATA_MISMATCH", "SUSPECT_HALLUCINATION",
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
    total_bib_entries: int = 0
    total_cited_keys: int = 0
    undefined_keys: list[str] = Field(default_factory=list)
    unused_keys: list[str] = Field(default_factory=list)
    duplicate_keys: list[list[str]] = Field(default_factory=list)
    verified_count: int = 0
    mismatch_count: int = 0
    suspect_hallucination_count: int = 0
    unverified_count: int = 0
    entries: list[CitationEntryAudit] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


_HEADER = re.compile(r"@(\w+)\s*([{(])")
_FIELD = re.compile(r"([\w:-]+)\s*=\s*")
_ARXIV = re.compile(r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z.-]+/\d{7}(?:v\d+)?)", re.I)


def _balanced(text: str, pos: int) -> tuple[str, int]:
    """Consume one delimited value. Quotes inside braces are literal."""
    closing = {"{": "}", "(": ")", '"': '"'}[text[pos]]
    start = pos + 1
    pos = start
    depth = 0
    quoted = False
    while pos < len(text):
        char = text[pos]
        if char == "\\":
            pos += 2
            continue
        if closing == ")" and not depth and char == '"':
            quoted = not quoted
        if not depth and not quoted and char == closing:
            return text[start:pos], pos + 1
        if char == "{":
            depth += 1
        elif char == "}" and depth:
            depth -= 1
        pos += 1
    raise ValueError("unclosed BibTeX value")


def _parse_bib(text: str, path: str, warnings: list[str]):
    pos = 0
    macros = {}
    while header := _HEADER.search(text, pos):
        pos = header.end()
        if re.search(r"(?<!\\)%", text[text.rfind("\n", 0, header.start()) + 1:header.start()]):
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
                if rest[i] == "%":
                    i = rest.find("\n", i) + 1 or len(rest)
                    continue
                field = _FIELD.match(rest, i)
                if not field:
                    raise ValueError("invalid BibTeX field")
                i = field.end()
                parts = []
                while True:
                    if i < len(rest) and rest[i] in '{"':
                        value, i = _balanced(rest, i)
                    else:
                        bare = re.match(r"[^,\s#]+", rest[i:])
                        if not bare:
                            raise ValueError("missing BibTeX value")
                        value = macros.get(bare[0].lower(), bare[0])
                        i += bare.end()
                    parts.append(value)
                    while i < len(rest) and rest[i].isspace():
                        i += 1
                    if i >= len(rest) or rest[i] != "#":
                        break
                    i += 1
                    while i < len(rest) and rest[i].isspace():
                        i += 1
                fields[field[1].lower()] = "".join(parts).strip()
            if kind == "string":
                macros.update(fields)
            else:
                yield kind, key.strip(), fields
        except ValueError as exc:
            warnings.append(f"{path} @{header.start()} — {exc}")


def _normalize(value: str) -> str:
    value = re.sub(r"""\\(?:["'^~=.\x60]|[uvHckr]\b)\s*""", "", value)
    value = re.sub(r"\\(?:text\w+|emph|mathrm)\b", "", value)
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c) and c not in "{}")
    return " ".join(re.findall(r"[^\W_]+", value))


def _authors(value: str) -> list[tuple[str, str]]:
    """Keep author order and multiplicity across BibTeX and registry name styles."""
    names = []
    for author in re.split(r"\s+and\s+", value.strip(), flags=re.I):
        parts = author.split(",")
        words = _normalize(parts[0]).split()
        if not words:
            continue
        given = _normalize(parts[-1]).split() if len(parts) > 1 else words[:-1]
        names.append((words[-1], given[0] if given else ""))
    return names


def _authors_match(left: str, right: str) -> bool:
    a, b = _authors(left), _authors(right)
    if not a or len(a) != len(b):
        return False
    for (last, first), (other_last, other_first) in zip(a, b):
        if last != other_last:
            return False
        if first and other_first and first != other_first:
            if min(len(first), len(other_first)) > 1 or first[0] != other_first[0]:
                return False
    return True


_VENUE_FIELDS = {
    "techreport": ("institution",),
    "phdthesis": ("school",),
    "mastersthesis": ("school",),
    "misc": ("howpublished", "eprint", "archiveprefix", "note"),
    "unpublished": ("howpublished", "eprint", "archiveprefix", "note"),
}


def _entry(kind, key, fields, count):
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", fields.get("doi", ""), flags=re.I)
    if not doi and (url := re.match(r"https?://(?:dx\.)?doi\.org/(.+)", fields.get("url", ""), re.I)):
        doi = url[1]
    arxiv = _ARXIV.search(fields.get("eprint", ""))
    if not arxiv:
        arxiv = re.search(r"arxiv(?:\.org/(?:abs|pdf)/|\s*:\s*)" + _ARXIV.pattern,
                          fields.get("url", "") + " " + fields.get("note", ""), re.I)
    venues = ("booktitle", "journal", "publisher", *_VENUE_FIELDS.get(kind, ()))
    entry = CitationEntryAudit(
        key=key, entry_type=kind, raw_title=fields.get("title", ""), raw_authors=fields.get("author", ""),
        raw_venue=next((fields[name] for name in venues if fields.get(name)), ""),
        raw_year=fields.get("year", ""), raw_doi=doi, raw_arxiv=arxiv[1] if arxiv else "",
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
                by_title_author[title, surname].append(entry)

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


def _read_text(root: Path, file: SourceFile, report: CitationAuditReport) -> str | None:
    for folder in ("objects/sha256", "objects"):
        obj = root / folder / file.sha256
        try:
            if obj.resolve() != obj or not obj.is_file():
                continue
            data = obj.read_bytes()
            if hashlib.sha256(data).hexdigest() == file.sha256:
                return data.decode(file.encoding or "utf-8")
        except (OSError, UnicodeError, LookupError, RuntimeError):
            continue
    report.warnings.append(f"{file.path} 无法读取、解码或 SHA-256 核验失败，缺失引用需人工复查。")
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
        if node.type not in ("comment", "code"):
            yield node.text


def _local_audit(state: ProjectState, report: CitationAuditReport):
    root = Path(state.project.project_dir).resolve()
    counts = Counter()
    inline = set()
    for text in _body_texts(state, root, report):
        for _, _, op, keys in citation_links(text, latex=state.project.format == "latex"):
            if op == "bibitem":
                inline.update(keys)
            else:
                counts.update(keys)
    defined = set()
    for file in state.files:
        if not file.path.lower().endswith(".bib"):
            continue
        text = _read_text(root, file, report)
        if text is None:
            continue
        for kind, key, fields in _parse_bib(text, file.path, report.warnings):
            entry = _entry(kind, key, fields, counts[key])
            report.entries.append(entry)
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
            verification_status="UNDEFINED_KEY", explanation="已读入的 BibTeX 条目中没有此引用键。",
        ))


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


def _atom(xml: str) -> list[_Record]:
    if "<!DOCTYPE" in xml.upper() or "<!ENTITY" in xml.upper():
        raise ValueError("unexpected DTD")
    feed = ET.fromstring(xml)
    if feed.tag.split("}")[-1] != "feed":
        raise ValueError("invalid Atom")
    records = []
    for item in feed.findall("{*}entry"):
        title = " ".join(item.findtext("{*}title", "").split())
        if title.lower() == "error":
            raise ValueError("arXiv error")
        records.append(_Record(
            source="arxiv", title=title, year=item.findtext("{*}published", "")[:4],
            authors=" and ".join(a.text or "" for a in item.findall("{*}author/{*}name")),
            url=item.findtext("{*}id", ""),
        ))
    return records


_NEGATION = {"no", "not", "non", "never", "without", "cannot", "neither", "nor"}


def _title_score(left: str, right: str) -> tuple[bool, float]:
    a, b = (_normalize(t).split() for t in (left, right))
    if not a or not b:
        return False, 0.0
    score = SequenceMatcher(None, a, b, autojunk=False).ratio()
    # A high similarity can conceal a negation or a reversal of the subject
    # and object in one clause of a long title.
    left_words, right_words = set(a), set(b)
    shared = left_words & right_words
    ordered = [w for w in a if w in shared] == [w for w in b if w in shared]
    same_polarity = [w for w in a if w in _NEGATION] == [w for w in b if w in _NEGATION]
    prefix_flip = (any("non" + w in right_words for w in left_words - shared)
                   or any("non" + w in left_words for w in right_words - shared))
    return score >= .78 and ordered and same_polarity and not prefix_flip, score


def _year_gap(year: str, other: str) -> int | None:
    if all(re.fullmatch(r"[0-9]{4}", y) for y in (year, other)):
        return abs(int(year) - int(other))
    return None


def _lookup(entry: CitationEntryAudit, client: httpx.Client, timeout: float):
    def get(url, **params):
        response = client.get(url, params=params, timeout=timeout,
                              headers={"User-Agent": "PaperStudio/4.0 (scientific-citation-audit)"})
        response.raise_for_status()
        return response

    def rank(record: _Record):
        if not _normalize(record.title):
            raise ValueError("missing registry title")
        title, similarity = _title_score(entry.raw_title, record.title)
        author = _authors_match(entry.raw_authors, record.authors)
        year = _year_gap(entry.raw_year, record.year) in (0, 1)
        return title and author and year, similarity, title, author, year

    crossref = "https://api.crossref.org/works"

    def title_search():
        items = get("https://api.openalex.org/works", search=entry.raw_title, **{"per-page": 3}).json()["results"]
        if not isinstance(items, list):
            raise ValueError("invalid OpenAlex response")
        records = [_Record(
            source="openalex", title=i.get("title") or i["display_name"],
            authors=" and ".join(a["author"]["display_name"] for a in i.get("authorships", [])),
            year=str(i.get("publication_year") or ""), url=i.get("doi") or i.get("id") or "",
        ) for i in items]
        if not any(rank(r)[0] for r in records):
            names = _authors(entry.raw_authors)
            query = (entry.raw_title + " " + (names[0][0] if names else "")).strip()
            items = get(crossref, **{"query.bibliographic": query, "rows": 3}).json()["message"]["items"]
            if not isinstance(items, list):
                raise ValueError("invalid CrossRef response")
            records.extend(_crossref(item) for item in items)
        return records

    if entry.raw_doi:
        try:
            response = get(crossref + "/" + quote(entry.raw_doi, safe="/"))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 404:
                raise
            entry.mismatches.append(f"CrossRef 未收录 DOI {entry.raw_doi}（404）")
            if not _normalize(entry.raw_title):
                entry.verification_status = "LOOKUP_ERROR"
                entry.explanation = entry.mismatches[0] + "，无标题可供进一步检索。"
                return
            records = title_search()
        else:
            records = [_crossref(response.json()["message"])]
    elif entry.raw_arxiv:
        records = _atom(get("https://export.arxiv.org/api/query", id_list=entry.raw_arxiv).text)
    elif _normalize(entry.raw_title):
        records = title_search()
    else:
        entry.explanation = "缺少可检索的标题和标识符。"
        return

    if records:
        best = max(records, key=rank)
        verified, similarity, title, author, year = rank(best)
        entry.matched_source, entry.matched_title = best.source, best.title
        entry.matched_authors, entry.matched_year = best.authors, best.year
        entry.matched_url, entry.title_similarity = best.url, similarity
        label = {"crossref": "CrossRef", "openalex": "OpenAlex", "arxiv": "arXiv"}[best.source]
        for field, original, result, matches in (
            ("标题", entry.raw_title, best.title, title),
            ("作者", entry.raw_authors, best.authors, author),
            ("年份", entry.raw_year, best.year, year),
        ):
            if not matches:
                entry.mismatches.append(f"{field}不一致，BibTeX 为 {original or '缺失'}，{label} 记录为 {result or '缺失'}")
        if verified and not entry.mismatches:
            entry.verification_status = "VERIFIED"
            entry.explanation = f"{label} 标题与作者列表匹配。"
        elif similarity >= .55 or not _normalize(entry.raw_title):
            entry.verification_status = "METADATA_MISMATCH"
            entry.explanation = "请核对候选记录。" + "。".join(entry.mismatches)
        if year and entry.raw_year != best.year:
            entry.explanation += f"年份相差 1 年（{entry.raw_year} 与 {best.year}），可能源于预印本与正式发表时间差。"
        if entry.verification_status != "UNVERIFIED_OFFLINE":
            return
    entry.verification_status = "SUSPECT_HALLUCINATION"
    entry.explanation = "。".join([*entry.mismatches, "检索成功但未找到标题相近的记录，请人工核实，不能据此断定文献不存在。"])


def verify_project_citations(state: ProjectState, *, online: bool = False, max_online: int = 50,
                             timeout: float = 12.0, http_client: httpx.Client | None = None) -> CitationAuditReport:
    report = CitationAuditReport(mode="online" if online else "offline")
    _local_audit(state, report)
    cited = [e for e in report.entries if e.cited_in_body and e.entry_type and e.entry_type != "bibitem"]
    limit = max(0, max_online)
    if online and len(cited) > limit:
        report.warnings.append(f"truncated_at_cap: max_online={limit}, skipped={len(cited) - limit}")
    if online and cited and limit:
        with (nullcontext(http_client) if http_client is not None else httpx.Client()) as client:
            for entry in cited[:limit]:
                try:
                    _lookup(entry, client, timeout)
                except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, LookupError,
                        AttributeError, TypeError, ET.ParseError) as exc:
                    entry.verification_status = "LOOKUP_ERROR"
                    entry.explanation = f"请求失败或权威记录无法解析（{type(exc).__name__}），无法判定真伪。"
    counts = Counter(e.verification_status for e in report.entries)
    report.verified_count = counts["VERIFIED"]
    report.mismatch_count = counts["METADATA_MISMATCH"]
    report.suspect_hallucination_count = counts["SUSPECT_HALLUCINATION"]
    report.unverified_count = counts["UNVERIFIED_OFFLINE"] + counts["LOOKUP_ERROR"]
    return report


def save_citation_audit(project_dir: Path, report: CitationAuditReport) -> Path:
    path = Path(project_dir) / "artifacts" / "citation_audit.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_citation_audit(project_dir: Path) -> CitationAuditReport | None:
    path = Path(project_dir) / "artifacts" / "citation_audit.json"
    return CitationAuditReport.model_validate_json(path.read_bytes()) if path.is_file() else None
