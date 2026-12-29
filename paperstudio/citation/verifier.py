"""Audit immutable bibliography objects. Registry queries are strictly opt-in."""

from __future__ import annotations

import hashlib
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import httpx
from pydantic import BaseModel, Field

from paperstudio.models import ProjectState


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


_CITE = re.compile(
    r"(?<!\\)\\(?:auto|par|paren|text|foot|footfull|full|smart|super|side|short|long|online)?"
    r"cite(?:[pt]|al[pt]|author|year(?:par)?|title|num|page|s|alp|alt|pnum)?\*?\s*(?:\[[^\]]*\]\s*)*\{([^{}]+)\}",
    re.I,
)
_HEADER = re.compile(r"@(\w+)\s*([{(])")
_FIELD = re.compile(r"([\w:-]+)\s*=\s*")
_ARXIV = re.compile(r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z.-]+/\d{7}(?:v\d+)?)", re.I)


def citation_spans(text: str, *, latex: bool = True):
    """Yield citation spans and keys, retaining offsets across comments."""
    if latex:
        text = re.sub(r"(?<!\\)%[^\n]*", lambda m: " " * len(m[0]), text)
    for match in _CITE.finditer(text):
        keys = [k.strip() for k in match[1].split(",") if k.strip() and k.strip() != "*"]
        if keys:
            yield match.start(), match.end(), keys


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


def _surname(authors: str) -> str:
    first = re.split(r"\s+and\s+", authors, maxsplit=1, flags=re.I)[0].split(",")[0]
    return (_normalize(first).split() or [""])[-1]


def _entry(kind, key, fields, count):
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", fields.get("doi", ""), flags=re.I)
    if not doi and (url := re.match(r"https?://(?:dx\.)?doi\.org/(.+)", fields.get("url", ""), re.I)):
        doi = url[1]
    arxiv = _ARXIV.search(fields.get("eprint", ""))
    if not arxiv:
        arxiv = re.search(r"arxiv(?:\.org/(?:abs|pdf)/|\s*:\s*)" + _ARXIV.pattern,
                          fields.get("url", "") + " " + fields.get("note", ""), re.I)
    entry = CitationEntryAudit(
        key=key, entry_type=kind, raw_title=fields.get("title", ""), raw_authors=fields.get("author", ""),
        raw_venue=fields.get("booktitle") or fields.get("journal") or fields.get("publisher", ""),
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


def _local_audit(state: ProjectState, report: CitationAuditReport):
    root = Path(state.project.project_dir).resolve()
    counts = Counter(key for node in state.nodes if node.type not in ("comment", "code")
                     for _, _, keys in citation_spans(node.text, latex=state.project.format == "latex")
                     for key in keys)
    groups = defaultdict(list)
    defined = set()
    for file in state.files:
        if not file.path.lower().endswith(".bib"):
            continue
        for folder in ("objects/sha256", "objects"):
            obj = root / folder / file.sha256
            try:
                if obj.resolve() != obj or not obj.is_file():
                    continue
                data = obj.read_bytes()
                if hashlib.sha256(data).hexdigest() != file.sha256:
                    continue
                text = data.decode(file.encoding or "utf-8")
                break
            except (OSError, UnicodeError, LookupError, RuntimeError):
                continue
        else:
            report.warnings.append(f"{file.path} 无法读取、解码或 SHA-256 核验失败，缺失引用需人工复查。")
            continue
        for kind, key, fields in _parse_bib(text, file.path, report.warnings):
            entry = _entry(kind, key, fields, counts[key])
            report.entries.append(entry)
            defined.add(key)
            for name, value in (("key", key), ("title", _normalize(entry.raw_title)), ("doi", entry.raw_doi.casefold())):
                if value:
                    groups[name, value].append(entry)
    report.total_bib_entries = len(report.entries)
    report.total_cited_keys = len(counts)
    report.unused_keys = sorted(defined - counts.keys())
    report.undefined_keys = sorted(counts.keys() - defined)
    for entries in groups.values():
        if len(entries) < 2:
            continue
        keys = sorted(e.key for e in entries)
        if keys not in report.duplicate_keys:
            report.duplicate_keys.append(keys)
        for entry in entries:
            if "duplicate_entry" not in entry.local_issues:
                entry.local_issues.append("duplicate_entry")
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


def _similarity(left: str, right: str) -> float:
    a, b = (set(_normalize(t).split()) for t in (left, right))
    return 2 * len(a & b) / max(1, len(a) + len(b))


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
        similarity = _similarity(entry.raw_title, record.title)
        author = bool(_surname(entry.raw_authors)) and _surname(entry.raw_authors) == _surname(record.authors)
        year = _year_gap(entry.raw_year, record.year) in (0, 1)
        return similarity >= .78 and author and year, similarity, author, year

    crossref = "https://api.crossref.org/works"
    if entry.raw_doi:
        records = [_crossref(get(crossref + "/" + quote(entry.raw_doi, safe="/")).json()["message"])]
    elif entry.raw_arxiv:
        records = _atom(get("https://export.arxiv.org/api/query", id_list=entry.raw_arxiv).text)
    elif _normalize(entry.raw_title):
        items = get("https://api.openalex.org/works", search=entry.raw_title, **{"per-page": 3}).json()["results"]
        if not isinstance(items, list):
            raise ValueError("invalid OpenAlex response")
        records = [_Record(
            source="openalex", title=i.get("title") or i["display_name"],
            authors=" and ".join(a["author"]["display_name"] for a in i.get("authorships", [])),
            year=str(i.get("publication_year") or ""), url=i.get("doi") or i.get("id") or "",
        ) for i in items]
        if not any(rank(r)[0] for r in records):
            query = (entry.raw_title + " " + _surname(entry.raw_authors)).strip()
            items = get(crossref, **{"query.bibliographic": query, "rows": 3}).json()["message"]["items"]
            if not isinstance(items, list):
                raise ValueError("invalid CrossRef response")
            records.extend(_crossref(item) for item in items)
    else:
        entry.explanation = "缺少可检索的标题和标识符。"
        return

    if records:
        best = max(records, key=rank)
        verified, similarity, author, year = rank(best)
        entry.matched_source, entry.matched_title = best.source, best.title
        entry.matched_authors, entry.matched_year = best.authors, best.year
        entry.matched_url, entry.title_similarity = best.url, similarity
        label = {"crossref": "CrossRef", "openalex": "OpenAlex", "arxiv": "arXiv"}[best.source]
        for field, original, result, matches in (
            ("标题", entry.raw_title, best.title, similarity >= .78),
            ("第一作者", entry.raw_authors, best.authors, author),
            ("年份", entry.raw_year, best.year, year),
        ):
            if not matches:
                entry.mismatches.append(f"{field}不一致，BibTeX 为 {original or '缺失'}，{label} 记录为 {result or '缺失'}")
        if verified:
            entry.verification_status = "VERIFIED"
            entry.explanation = f"{label} 标题与第一作者匹配。"
        elif similarity >= .55 or not _normalize(entry.raw_title):
            entry.verification_status = "METADATA_MISMATCH"
            entry.explanation = "请核对候选记录。" + "。".join(entry.mismatches)
        if year and entry.raw_year != best.year:
            entry.explanation += f"年份相差 1 年（{entry.raw_year} 与 {best.year}），可能源于预印本与正式发表时间差。"
        if entry.verification_status != "UNVERIFIED_OFFLINE":
            return
    entry.verification_status = "SUSPECT_HALLUCINATION"
    entry.explanation = "检索成功但未找到标题相近的记录，请人工核实，不能据此断定文献不存在。"


def verify_project_citations(state: ProjectState, *, online: bool = False, max_online: int = 50,
                             timeout: float = 12.0, http_client: httpx.Client | None = None) -> CitationAuditReport:
    report = CitationAuditReport(mode="online" if online else "offline")
    _local_audit(state, report)
    if online and max_online > 0:
        with (nullcontext(http_client) if http_client is not None else httpx.Client()) as client:
            cited = [e for e in report.entries if e.cited_in_body and e.entry_type]
            for entry in cited[:max_online]:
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
