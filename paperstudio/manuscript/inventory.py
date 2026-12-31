"""Physical page and scientific content inventories for the G1 gate."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal, get_args

from paperstudio.ingest.optional_pdf import require_pymupdf
from paperstudio.docgraph.boundaries import inspect_boundaries, margin_folio
from paperstudio.ingest.pdf import (
    _lettered_appendix,
    _margin_key,
    _math_fragment,
    _page_lines,
    _reading_order,
    _submission_numbers,
)

from .regions import RegionKind, iter_node_regions, node_field, node_kind, node_text

AtomKind = Literal[
    "theorem",
    "lemma",
    "proposition",
    "equation",
    "figure",
    "table",
    "assumption",
    "limitation",
    "proof",
    "section",
    "appendix_section",
]
Disposition = Literal[
    "PRESERVED",
    "RECONSTRUCTED_EQUIVALENT",
    "REWRITTEN_VERIFIED",
    "RELOCATED",
    "MERGED_WITH_TRACE",
    "REMOVED_WITH_EXPLICIT_JUSTIFICATION",
    "UNRESOLVED",
]
Box = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class ScientificAtom:
    atom_id: str
    kind: AtomKind
    source_location: str
    zone: RegionKind
    text_digest: str
    required_in_main: bool = False
    disposition: Disposition = "UNRESOLVED"
    delivery_location: str = ""
    evidence_note: str = ""
    text: str = ""
    source_page: int | None = None


@dataclass(frozen=True, slots=True)
class RegionHint:
    kind: RegionKind
    bbox: Box
    text: str
    inference_frozen: bool = False


@dataclass(frozen=True, slots=True)
class PageRecord:
    source_pdf_sha256: str
    source_page: int
    printed_page_label: str
    media_box: Box
    crop_box: Box
    rotation: int
    render_digest: str
    has_extractable_text: bool
    regions: tuple[RegionKind, ...]
    text_block_count: int
    math_block_count: int
    visual_block_count: int
    bookmark_titles: tuple[str, ...]
    extraction_status: str
    output_disposition: str
    content_digest: str
    text: str
    mixed_boundary: bool = False
    region_hints: tuple[RegionHint, ...] = ()
    folio_recoveries: tuple[dict, ...] = ()
    pending_review: tuple[dict, ...] = ()

    @property
    def preservation_key(self) -> tuple:
        return self.media_box, self.crop_box, self.rotation, self.render_digest, self.content_digest


@dataclass(frozen=True, slots=True)
class PageInventory:
    source_pdf_sha256: str
    page_count: int
    pages: tuple[PageRecord, ...]
    source_atoms: tuple[ScientificAtom, ...]

    @property
    def appendix_start_page(self) -> int | None:
        return next((p.source_page for p in self.pages if RegionKind.APPENDIX in p.regions), None)

    @property
    def mixed_boundary_pages(self) -> tuple[int, ...]:
        return tuple(p.source_page for p in self.pages if p.mixed_boundary)

    @property
    def registered_page_count(self) -> int:
        return sum(
            p.source_page == number
            and p.source_pdf_sha256 == self.source_pdf_sha256
            and bool(p.render_digest and p.content_digest)
            and p.output_disposition != "UNRESOLVED"
            for number, p in enumerate(self.pages, 1)
        )

    @property
    def complete(self) -> bool:
        return (
            self.page_count > 0
            and self.registered_page_count == len(self.pages) == self.page_count
            and self.source_atoms == _pdf_atoms(self.pages)
        )


@dataclass(frozen=True, slots=True)
class ConservationReport:
    source_coverage: float
    editorial_coverage: float
    scientific_coverage: float
    rendered_coverage: float
    issues: tuple[str, ...]
    source_pdf_sha256: str
    delivery_pdf_sha256: str

    @property
    def passed(self) -> bool:
        return (
            not self.issues
            and min(
                self.source_coverage,
                self.editorial_coverage,
                self.scientific_coverage,
                self.rendered_coverage,
            )
            == 1.0
        )

    @property
    def gate_status(self) -> str:
        return "PASS" if self.passed else "FAIL"


_APPENDIX = re.compile(
    r"^(?:appendix|appendices|technical appendix|附录)"
    r"(?:\s*$|(?:\s+[A-Z0-9]{1,8})?(?:\s*[:.\-—–]\s*[^.!?]{1,110})?$)",
    re.I,
)
_APPENDIX_PROSE_FILTER = re.compile(
    r"^appendix\s+\S+(?:['’]s\b|\s+(?:shows?|proves?|gives?|constructs?|contains?|provides?|"
    r"summarizes?|derives?|establishes?|presents?|handles?|treats?|extends?|compares?|"
    r"details?|analy[sz]es?|is|are|was|were|has|have|can|will|may|also|further)\b)",
    re.I,
)
_LETTER_APPENDIX_HEAD = re.compile(
    r"^[A-Z]\s+[A-Z][A-Za-z0-9 ,:\-–—'/()&?]{3,110}$"
)
_NUMBERED_SECTION = re.compile(
    r"^[1-9]\d?(?:\.\d+)*(?:\.\s+(?=\S)|\s+(?=[A-Z]))(?!.*[.;]$).{1,130}$"
)
_DANGLING_PROSE_END = re.compile(
    r"(?:\b(?:and|or|of|for|with|in|to|on|by|from|the|a|an|as|at)|[:,;])$", re.I
)
_BIB_HINT = re.compile(r"\b(?:pp\.|vol\.|volume|proceedings|arxiv:|doi:|https?://|in\s+[A-Z]{3,})\b", re.I)
_HEADING = {
    "references": RegionKind.REFERENCES,
    "bibliography": RegionKind.REFERENCES,
    "abstract": RegionKind.ABSTRACT,
    "impact statement": RegionKind.MANDATORY_STATEMENT,
    "broader impact": RegionKind.MANDATORY_STATEMENT,
    "broader impact statement": RegionKind.MANDATORY_STATEMENT,
    "ai disclosure statement": RegionKind.MANDATORY_STATEMENT,
    "ethics statement": RegionKind.MANDATORY_STATEMENT,
    "reproducibility statement": RegionKind.MANDATORY_STATEMENT,
    "acknowledgements": RegionKind.ACKNOWLEDGEMENTS,
    "acknowledgments": RegionKind.ACKNOWLEDGEMENTS,
    "methods": RegionKind.METHODS,
    "extended data": RegionKind.EXTENDED_DATA,
    "supplementary material": RegionKind.SUPPLEMENT,
    "reporting summary": RegionKind.REPORTING_FORM,
    "introduction": RegionKind.MAIN_PROSE,
    "results": RegionKind.MAIN_PROSE,
    "conclusion": RegionKind.MAIN_PROSE,
    "discussion": RegionKind.MAIN_PROSE,
}
_STATEMENT = re.compile(
    r"^(theorem|théorème|satz|lemma|lemme|proposition|corollary|proof|assumption|limitations?|equation|fig(?:ure)?|table)"
    r"(?=\s|[.:()]|$)",
    re.I,
)
_EQUATION = re.compile(r"[=≈≠≤≥∑∫∝⇒⇔]|\b\w+\([^)]*\)\s*\([A-Z]?\d+(?:\.\d+)*\)$")
_MAIN_KIND = {
    "figure": RegionKind.MAIN_FIGURE,
    "table": RegionKind.MAIN_TABLE,
    "equation": RegionKind.MAIN_EQUATION,
}
_ALIASES = {
    "théorème": "theorem", "satz": "theorem", "lemme": "lemma",
    "fig": "figure",
    "limitations": "limitation",
    "corollary": "theorem",
    "claim": "theorem",
    "conjecture": "theorem",
}


def _is_appendix_heading(
    text: str, *, after_backmatter: bool = False, already_in_appendix: bool = False
) -> bool:
    stripped = text.strip()
    if not stripped or len(stripped) > 130:
        return False
    if _APPENDIX_PROSE_FILTER.match(stripped):
        return False
    if _APPENDIX.match(stripped):
        # Reject long wrapped sentences that merely start with "Appendix ..."
        if len(stripped) > 65 and stripped.endswith("."):
            return False
        return True
    if _lettered_appendix(stripped):
        return after_backmatter or already_in_appendix or stripped[0] not in "IVXLCDM"
    if after_backmatter or already_in_appendix:
        if _LETTER_APPENDIX_HEAD.match(stripped):
            if (
                stripped.endswith(".")
                or _DANGLING_PROSE_END.search(stripped)
                or _BIB_HINT.search(stripped)
                or re.match(r"^[A-Z]\.\s+[A-Z][a-z]+,", stripped)
            ):
                return False
            return True
    return False


def _line_kind(
    text: str, *, after_backmatter: bool = False, already_in_appendix: bool = False
) -> str | None:
    if _is_appendix_heading(
        text, after_backmatter=after_backmatter, already_in_appendix=already_in_appendix
    ):
        return "appendix_section"
    if m := _STATEMENT.match(text):
        name = m[1].lower()
        return _ALIASES.get(name, name)
    if not already_in_appendix and _NUMBERED_SECTION.fullmatch(text):
        return "section"
    if (
        _EQUATION.search(text)
        and not _math_fragment(text)
        and len(re.findall(r"[a-zA-Z]{4,}", text)) <= 3
    ):
        return "equation"
    if text.casefold().rstrip(":") in _HEADING:
        return "section"
    return None


def _read_page(page, digest, titles, context, pdf, repeated_margins=frozenset(), boundaries=None):
    number = page.number + 1
    # Skip image bytes in the text dictionary. The rendered digest covers graphics.
    info = page.get_text("dict", flags=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES)
    blocks = info["blocks"]
    raw = _page_lines(info)
    labels = _submission_numbers(raw, info["width"])
    # Keep marginalia in the physical ledger without breaking column flow.
    ordered = _reading_order([line for line in raw if id(line) not in labels], info["width"])
    ordered.extend(line for line in raw if id(line) in labels)
    lines = [(tuple(line.box), line.text) for line in ordered]
    hints: list[RegionHint] = []
    recovered, pending = [], []
    after_backmatter = context in {
        RegionKind.REFERENCES,
        RegionKind.MANDATORY_STATEMENT,
        RegionKind.ACKNOWLEDGEMENTS,
    }
    if any(_is_appendix_heading(t, after_backmatter=after_backmatter) for t in titles) and not any(
        _is_appendix_heading(t, after_backmatter=after_backmatter) for _, t in lines
    ):
        context = RegionKind.APPENDIX
    math_count = 0
    for line in ordered:
        box, text = tuple(line.box), line.text
        if decision := (boundaries or {}).get((number, line.stream_index)):
            if decision["status"] != "MEASURED":
                pending.append(decision)
                hints.append(RegionHint(RegionKind.UNKNOWN, box, text, inference_frozen=True))
                continue
            recovered.append(decision)
            text = decision["normalized_text"]
        in_margin = box[1] < page.cropbox.height * 0.085 or box[3] > page.cropbox.height * 0.915
        is_header_footer = not decision and (
            id(line) in labels
            or margin_folio(line, info["width"], info["height"])
            or _margin_key(line, info["height"]) in repeated_margins
            or in_margin and (
                re.fullmatch(r"(?:page\s*)?(?:\d+|[ivxlcdm]+)", text, re.I)
                or re.match(r"(?:running (?:title|head(?:er)?)|header|footer)\s*[:\-]", text, re.I)
            )
        )
        if is_header_footer:
            hints.append(RegionHint(RegionKind.HEADER_FOOTER, box, text))
            continue
        after_backmatter = context in {
            RegionKind.REFERENCES,
            RegionKind.MANDATORY_STATEMENT,
            RegionKind.ACKNOWLEDGEMENTS,
        }
        kind = _line_kind(
            text,
            after_backmatter=after_backmatter,
            already_in_appendix=(context == RegionKind.APPENDIX),
        )
        math_count += kind == "equation"
        heading = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", text.casefold()).rstrip(":")
        if kind == "appendix_section":
            context = RegionKind.APPENDIX
        elif context != RegionKind.APPENDIX and heading in _HEADING:
            context = _HEADING[heading]
        elif context == RegionKind.ABSTRACT and _NUMBERED_SECTION.fullmatch(text):
            context = RegionKind.MAIN_PROSE
        zone = context
        if context != RegionKind.APPENDIX and kind in _MAIN_KIND:
            zone = _MAIN_KIND[kind]
        hints.append(RegionHint(zone, box, text))
    regions = tuple(dict.fromkeys(h.kind for h in hints)) or (context,)
    mixed = RegionKind.APPENDIX in regions and bool(
        set(regions) - {RegionKind.APPENDIX, RegionKind.HEADER_FOOTER}
    )
    pix = page.get_pixmap(matrix=pdf.Matrix(1, 1), colorspace=pdf.csRGB, alpha=False, annots=True)
    render = sha256(f"rgb:{pix.width}x{pix.height}:".encode())
    render.update(pix.samples_mv)
    visual = len(page.get_image_info()) + len(page.get_drawings())
    text = "\n".join(value for _, value in lines)
    status = "EXTRACTED" if text else ("IMAGE_ONLY" if visual else "NO_TEXT")
    record = PageRecord(
        source_pdf_sha256=digest,
        source_page=number,
        printed_page_label=page.get_label() or str(number),
        media_box=tuple(page.mediabox),
        crop_box=tuple(page.cropbox),
        rotation=page.rotation,
        render_digest=render.hexdigest(),
        has_extractable_text=bool(text),
        regions=regions,
        text_block_count=sum(b["type"] == 0 for b in blocks),
        math_block_count=math_count,
        visual_block_count=visual,
        bookmark_titles=titles,
        extraction_status=status,
        output_disposition="UNRESOLVED" if pending else "PRESERVED",
        content_digest=sha256(repr(lines).encode()).hexdigest(),
        text=text,
        mixed_boundary=mixed,
        region_hints=tuple(hints),
        folio_recoveries=tuple(recovered),
        pending_review=tuple(pending),
    )
    return record, context


def build_pdf_page_inventory(pdf_path: str | Path | bytes) -> PageInventory:
    """Inventory a single immutable byte snapshot, including scans and blank pages."""
    pdf = require_pymupdf()
    data = pdf_path if isinstance(pdf_path, bytes) else Path(pdf_path).read_bytes()
    digest = sha256(data).hexdigest()
    pages = []
    bookmarks = defaultdict(list)
    with pdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not doc.page_count:
            raise ValueError("Cannot inventory an encrypted or empty manuscript")
        for _, title, page in doc.get_toc():
            bookmarks[page].append(title)
        boundaries, repeated_margins = inspect_boundaries(doc, pdf, data)
        context = RegionKind.MAIN_PROSE
        for page in doc:
            record, context = _read_page(
                page, digest, tuple(bookmarks[page.number + 1]), context, pdf, repeated_margins, boundaries
            )
            pages.append(record)
        return PageInventory(digest, doc.page_count, tuple(pages), _pdf_atoms(pages))


class _AtomBuilder:
    def __init__(self):
        self.atoms = []
        self.counts = Counter()

    def add(self, kind, text, zone, location, page=None, *, required=None, identity=""):
        if kind == "section" and zone == RegionKind.APPENDIX:
            kind = "appendix_section"
        digest = sha256(" ".join(text.split()).encode()).hexdigest()
        # No random parser node IDs or page numbers in semantic identity. Identical
        # repeated equations still have distinct occurrence IDs.
        key = f"{kind}:{identity or digest}"
        self.counts[key] += 1
        if required is None:
            required = zone != RegionKind.APPENDIX and kind in {
                "theorem",
                "lemma",
                "proposition",
                "assumption",
                "limitation",
            }
        self.atoms.append(
            ScientificAtom(
                f"{key}:{self.counts[key]}",
                kind,
                location,
                zone,
                digest,
                required,
                "PRESERVED",
                location,
                text=text,
                source_page=page,
            )
        )


def _pdf_atoms(pages: Iterable[PageRecord]) -> tuple[ScientificAtom, ...]:
    builder = _AtomBuilder()
    for page in pages:
        hints = [h for h in page.region_hints if h.kind != RegionKind.HEADER_FOOTER]
        kinds = [
            None if h.inference_frozen else _line_kind(h.text, already_in_appendix=h.kind == RegionKind.APPENDIX)
            for h in hints
        ]
        for i, hint in enumerate(hints):
            kind = kinds[i]
            if not kind:
                continue
            end = i + 1
            # A heading alone is not evidence for the text of the proof below
            # it. Keep wrapped statement lines until the next independent atom.
            if kind in {"theorem", "lemma", "proposition", "proof", "assumption", "limitation"}:
                while end < len(hints) and not kinds[end] and hints[end].kind == hint.kind:
                    end += 1
            text = "\n".join(h.text for h in hints[i:end])
            builder.add(
                kind, text, hint.kind, f"page:{page.source_page}:line:{i + 1}", page.source_page
            )
    return tuple(builder.atoms)


_ENV = re.compile(
    r"\\begin\s*\{(theorem|lemma|proposition|corollary|proof|assumption|limitations?|"
    r"figure|table|equation|align(?:at)?|gather|multline|flalign|displaymath|eqnarray)(\*?)\}"
)
_DISPLAY = re.compile(r"\\\[.*?\\\]|\$\$.*?\$\$", re.S)
_SECTION = re.compile(
    r"\\(?:chapter|(?:sub)*section|paragraph|part)\*?\s*(?:\[[^]]*\]\s*)?"
    r"\{(?:[^{}]|\{[^{}]*\})*\}(?:\s*\\label\s*\{[^}]*\})?"
)
_SWITCH = re.compile(r"\\(?:appendix\b|begin\s*\{appendices\})")
_LINK = re.compile(r"\\(?:label|(?:eq|auto|page|[cC]|name|v)?ref)\*?\s*\{[^}]+\}")
_SKIP = re.compile(
    r"(?<!\\)%[^\r\n]*|\\begin\{(verbatim|lstlisting|minted|comment)\}.*?\\end\{\1\}"
    r"|\\verb\*?([^\sA-Za-z]).*?\2",
    re.S,
)
_MATH_ENVS = {"align", "alignat", "gather", "multline", "flalign", "displaymath", "eqnarray"}


def _tex_spans(text: str):
    # Scan nested begins independently: an equation inside a proof can be
    # invisible to the ingestion layer if it emitted just one structural node.
    covered = []
    for match in _ENV.finditer(text):
        kind = match[1]
        closing = re.compile(r"\\end\s*\{" + re.escape(kind + match[2]) + r"\}")
        end = closing.search(text, match.end())
        span = match.start(), end.end() if end else len(text)
        covered.append(span)
        yield *span, "equation" if kind in _MATH_ENVS else _ALIASES.get(kind, kind)
    for regex, kind in ((_DISPLAY, "equation"), (_SECTION, "section")):
        for m in regex.finditer(text):
            covered.append(m.span())
            if kind == "section" and re.search(r"\{limitations?\}", m[0], re.I):
                following = _SECTION.search(text, m.end())
                end = following.start() if following else len(text)
                boundary = re.search(r"\\(?:appendix\b|end\s*\{document\})", text[m.end() : end])
                if boundary:
                    end = m.end() + boundary.start()
                yield m.start(), end, "limitation"
            else:
                yield *m.span(), kind
    for m in _LINK.finditer(text):
        if not any(start <= m.start() < end for start, end in covered):
            yield *m.span(), "section"


def _tex_nodes(files: Mapping) -> Iterable[Any]:
    tex = {str(k): v for k, v in files.items() if str(k).lower().endswith((".tex", ".ltx"))}
    if not tex:
        raise ValueError("No TeX source files to inventory")
    tex = {k: v.decode("utf-8") if isinstance(v, bytes) else v for k, v in tex.items()}
    roots = [name for name, text in tex.items() if r"\documentclass" in text]
    root = roots[0] if len(roots) == 1 else ("main.tex" if "main.tex" in tex else None)
    if root and any(re.search(r"\\(?:input|include)\b", s) for s in tex.values()):
        from .mode_a import build_include_graph

        graph = build_include_graph(tex, root)
        if not graph.ok:
            raise ValueError(f"Incomplete source tree: {graph.errors}")
        yield from graph.nodes
    else:
        for name in sorted(tex):
            yield {"file_id": name, "text": tex[name]}


def enumerate_source_atoms(nodes_or_pdf: Any) -> tuple[ScientificAtom, ...]:
    """Derive atoms from original nodes, TeX files, or PDF independently of any ledger."""
    if isinstance(nodes_or_pdf, PageInventory):
        return _pdf_atoms(nodes_or_pdf.pages)
    if isinstance(nodes_or_pdf, (str, Path, bytes)):
        return build_pdf_page_inventory(nodes_or_pdf).source_atoms
    if isinstance(nodes_or_pdf, Mapping):
        nodes = [nodes_or_pdf] if "text" in nodes_or_pdf else _tex_nodes(nodes_or_pdf)
    else:
        nodes = getattr(nodes_or_pdf, "nodes", nodes_or_pdf)
    builder = _AtomBuilder()
    appendix = False
    for i, (node, zone) in enumerate(iter_node_regions(nodes)):
        name = node_kind(node)
        if (name in {"comment", "code"} or node_field(node, "macro")
                or node_field(node, "inference_frozen") or node_field(node, "data_only")):
            continue
        text = _SKIP.sub(lambda m: " " * len(m[0]), node_text(node))
        switch = _SWITCH.search(text)
        prefix = node_field(node, "file_id") or node_field(
            node_field(node, "anchor"), "file_id", ""
        )
        location = f"{prefix}:node:{i}"
        span = node_field(node, "source_span")
        if span is not None:
            location = f"{prefix}:occurrence:{node_field(node, 'occurrence_id')}:{span[0]}"
        spans = sorted(_tex_spans(text))
        name = _ALIASES.get(name, name)
        if name in get_args(AtomKind) and not any(k == name for _, _, k in spans):
            if not (name == "section" and any(k == "limitation" for _, _, k in spans)):
                spans.insert(0, (0, len(text), name))
        if not spans and (kind := _line_kind(text.strip())):
            spans.append((0, len(text), kind))
        for start, end, kind in spans:
            region = zone
            if switch and start < switch.start() and not appendix:
                region = RegionKind.MAIN_PROSE
            if region in {RegionKind.MAIN_PROSE, RegionKind.UNKNOWN}:
                region = _MAIN_KIND.get(kind, RegionKind.MAIN_PROSE)
            raw = text[start:end]
            label = re.search(r"\\label\s*\{([^{}]+)\}", raw)
            builder.add(
                kind,
                raw,
                region,
                f"{location}:{start}-{end}",
                required=node_field(node, "required_in_main"),
                identity=label[1] if label else "",
            )
        appendix |= zone == RegionKind.APPENDIX
    return tuple(builder.atoms)


def _fraction(good: int, total: int) -> float:
    return good / total if total else 1.0


def _documented(atom: ScientificAtom) -> bool:
    if atom.disposition == "PRESERVED":
        return True
    if atom.disposition not in get_args(Disposition) or atom.disposition == "UNRESOLVED":
        return False
    if not atom.evidence_note.strip():
        return False
    if atom.disposition == "REMOVED_WITH_EXPLICIT_JUSTIFICATION":
        return not atom.required_in_main
    return bool(atom.delivery_location.strip())


def _check_atoms(source, delivery, independent, actual, issues):
    source_by_id = {a.atom_id: a for a in source}
    delivered = {a.atom_id: a for a in delivery}
    for label, rows, index in (("source", source, source_by_id), ("delivery", delivery, delivered)):
        if len(rows) != len(index):
            issues.append(f"duplicate {label} atom IDs")
        for atom in rows:
            if not _documented(atom):
                issues.append(f"{label} {atom.disposition} or undocumented atom {atom.atom_id}")
    editorial = scientific = 0
    for atom in source:
        candidate = delivered.get(atom.atom_id)
        if candidate is None:
            issues.append(f"missing source atom {atom.atom_id}")
            continue
        if not (_documented(atom) and _documented(candidate)):
            continue
        editorial += 1
        if candidate.kind != atom.kind or (
            atom.required_in_main
            and (
                candidate.zone in {RegionKind.APPENDIX, RegionKind.SUPPLEMENT}
                or candidate.disposition == "REMOVED_WITH_EXPLICIT_JUSTIFICATION"
            )
        ):
            issues.append(f"changed kind or required main location for {atom.atom_id}")
        elif (
            candidate.disposition in {"PRESERVED", "RELOCATED"}
            and atom.text_digest != candidate.text_digest
        ):
            issues.append(f"unverified content change for {atom.atom_id}")
        else:
            scientific += 1

    # Reconstruct both sides from physical pages too. Jointly truncated caller
    # ledgers must not override the independent rendering evidence.
    pdf_ledger = not source or any(a.source_page is not None for a in source)
    remaining_actual: Counter[tuple[str, str, bool]] = Counter(
        (d.kind, d.text_digest, d.zone == RegionKind.APPENDIX) for d in actual
    )
    accounted = 0
    for atom in independent:
        entry = source_by_id.get(atom.atom_id)
        if pdf_ledger and (not entry or entry.text_digest != atom.text_digest):
            issues.append(f"incomplete independent source inventory: {atom.atom_id}")
            continue
        candidate = delivered.get(atom.atom_id)
        if candidate and _documented(candidate):
            if (
                candidate.disposition == "REMOVED_WITH_EXPLICIT_JUSTIFICATION"
                and not atom.required_in_main
            ):
                accounted += 1
                continue
            if candidate.disposition in {
                "RECONSTRUCTED_EQUIVALENT",
                "REWRITTEN_VERIFIED",
                "MERGED_WITH_TRACE",
            }:
                if any(
                    d.kind == atom.kind
                    and d.text_digest == candidate.text_digest
                    and (not atom.required_in_main or d.zone != RegionKind.APPENDIX)
                    for d in actual
                ):
                    accounted += 1
                    continue
        # Match by (kind, text_digest, zone-class) multiset so rewriting earlier
        # pages does not cause spurious occurrence-counter shifts on preserved
        # appendix pages, while still requiring 1-to-1 count conservation.
        in_appendix = atom.zone == RegionKind.APPENDIX
        preferred_key = (atom.kind, atom.text_digest, in_appendix)
        alt_key = (atom.kind, atom.text_digest, not in_appendix)
        allow_cross_zone = (
            candidate is not None
            and candidate.disposition == "RELOCATED"
            and (not atom.required_in_main or not alt_key[2])
        )
        if remaining_actual[preferred_key] > 0:
            remaining_actual[preferred_key] -= 1
            accounted += 1
        elif allow_cross_zone and remaining_actual[alt_key] > 0:
            remaining_actual[alt_key] -= 1
            accounted += 1
        else:
            issues.append(f"missing or displaced rendered atom {atom.atom_id}")
    return _fraction(editorial, len(source)), min(
        _fraction(scientific, len(source)),
        _fraction(accounted, len(independent)),
    )


def _check_pages(source, result, preserve, issues):
    start = source.appendix_start_page
    suffix = (start or 1) - 1
    # Anchor the original ordered suffix at the delivery end, including the
    # entire shared boundary. Don't infer its length from what survived.
    offset = result.page_count - source.page_count
    if preserve and start and result.appendix_start_page != start + offset:
        issues.append("appendix boundary or number of preserved pages changed")
    if preserve and start is None and offset:
        issues.append("page count changed without an identified appendix boundary")
    if preserve and start and start > 1 and start + offset <= 1:
        issues.append("entire main body is absent")
    verified = 0
    available = Counter(p.preservation_key for p in result.pages)
    observed = {a.source_page for a in source.source_atoms}
    if preserve:
        # A copied scan cannot also account for a missing scan from the main.
        available = Counter(p.preservation_key for p in result.pages[: max(0, suffix + offset)])
    result_text = " ".join(" ".join(p.text.split()) for p in result.pages)
    result_ref_tokens = {
        w.casefold()
        for p in result.pages
        if RegionKind.REFERENCES in p.regions
        for w in re.findall(r"[A-Za-z]{5,}", p.text)
    }
    for i, page in enumerate(source.pages):
        if preserve and i >= suffix:
            j = i + offset
            ok = (
                0 <= j < result.page_count
                and result.pages[j].preservation_key == page.preservation_key
            )
        elif not page.has_extractable_text or (
            i >= suffix and start and page.source_page not in observed
        ):
            ok = available[page.preservation_key] > 0
            available[page.preservation_key] -= 1
        else:
            # Reflowed pages require atom evidence, unchanged untagged prose, or
            # (for pure References continuation pages) >=70% citation token retention.
            ref_only = bool(page.regions) and set(page.regions) <= {
                RegionKind.REFERENCES,
                RegionKind.HEADER_FOOTER,
            }
            if ref_only and result_ref_tokens:
                src_ref_tokens = {
                    w.casefold() for w in re.findall(r"[A-Za-z]{5,}", page.text)
                }
                ok = (
                    bool(src_ref_tokens)
                    and len(src_ref_tokens & result_ref_tokens) / len(src_ref_tokens) >= 0.70
                )
            else:
                ok = page.source_page in observed or " ".join(page.text.split()) in result_text
        if ok:
            verified += 1
        else:
            boundary = "mixed boundary" if page.mixed_boundary else "physical"
            issues.append(f"{boundary} page {page.source_page} missing, reordered or substituted")
    return _fraction(verified, source.page_count)


def verify_source_to_delivery_conservation(
    source_inventory: PageInventory,
    delivery_pdf_path: str | Path | bytes,
    source_atoms: Iterable[ScientificAtom],
    delivery_atoms: Iterable[ScientificAtom],
    mode: str,
) -> ConservationReport:
    """Check the physical ledger, dispositions, scientific content and renders."""
    normalized = re.sub(r"[\s_-]", "", mode.lower()).removeprefix("mode")
    if normalized not in {"a", "bpreserve", "preserve", "bfullrebuild", "fullrebuild"}:
        raise ValueError(f"Unknown conservation mode: {mode}")
    issues = []
    source = source_inventory
    registered = source.registered_page_count
    if (
        not source.page_count
        or registered != source.page_count
        or len(source.pages) != source.page_count
    ):
        issues.append("invalid physical source inventory or unresolved page")
    independent = enumerate_source_atoms(source)
    if independent != source.source_atoms:
        issues.append("source atom ledger disagrees with its physical pages")
    source_coverage = registered / max(source.page_count, len(source.pages), 1)
    try:
        result = build_pdf_page_inventory(delivery_pdf_path)
    except (OSError, RuntimeError, ValueError) as exc:
        issues.append(f"cannot inventory delivered PDF: {exc}")
        return ConservationReport(
            source_coverage, 0, 0, 0, tuple(issues), source.source_pdf_sha256, ""
        )
    if any(page.pending_review for page in result.pages):
        issues.append("unresolved folio boundary in delivered PDF")
    editorial, scientific = _check_atoms(
        tuple(source_atoms),
        tuple(delivery_atoms),
        independent,
        result.source_atoms,
        issues,
    )
    preserve = normalized in {"bpreserve", "preserve"}
    rendered = _check_pages(source, result, preserve, issues)
    if normalized in {"bfullrebuild", "fullrebuild"}:
        if not independent or not result.source_atoms:
            issues.append("full rebuild requires independent source and rendered atoms")
        if any(not p.has_extractable_text for p in (*source.pages, *result.pages)):
            issues.append("full rebuild requires manual verification of non-text pages")
        extra = {a.atom_id for a in result.source_atoms} - {a.atom_id for a in independent}
        if extra:
            issues.append(f"unmapped rendered atoms: {sorted(extra)}")
    return ConservationReport(
        source_coverage,
        editorial,
        scientific,
        rendered,
        tuple(issues),
        source.source_pdf_sha256,
        result.source_pdf_sha256,
    )
