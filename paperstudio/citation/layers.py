"""Measure citation evidence without substituting links for works or for support."""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

from paperstudio.docgraph.models import Anchor, FieldMeasurement, MeasurementStatus as Status
from paperstudio.guard._syntax import citation_links, visible
from paperstudio.models import StructuralNode

_REFERENCES = re.compile(
    r"^(?:#+\s*)?(?:\d+\.?\s+)?(?:references|bibliography|literature cited|参考文献)\s*[:.]?$", re.I
)
_END = re.compile(
    r"^(?:#+\s*)?(?:appendix\b|appendices\b|supplementary (?:material|information)|"
    r"acknowledg[e]?ments?\s*$|附录)", re.I
)
_NUMBERED = re.compile(r"^(?:\[(\d+|[A-Za-z]+\d{2,4}[a-z]?)\]|(\d{1,3})[.)])(?:\s|$)")
_AUTHOR = re.compile(r"^[^\W\d_][^,.;:]{0,42},\s*(?:Jr\.,\s*)?[^\W\d_][^\s,]{0,3}\s*[¸¨´]?\.")
_YEAR = r"(?:18|19|20)\d{2}[a-z]?"
_AUTHOR_YEAR = re.compile(rf"^[A-Z][^:;]{{1,80}}[.(, ]{_YEAR}(?:[)., ]|$)")
_NAME = r"[A-ZÀ-Þ](?:[\w’'¨\x60´-]|\s+[¨\x60´](?=\w))+"
_TEXT_CITE = re.compile(
    r"\[[1-9]\d{0,3}(?:\s*[,;–—-]\s*[1-9]\d{0,3})*\]"
    rf"|\b{_NAME}(?:\s+et\s+al\.?|\s+(?:and|&)\s+{_NAME})?"
    rf"(?:,\s*|\s+\(){_YEAR}\b"
)


@dataclass
class _Observations:
    fragments: list[Anchor] = field(default_factory=list)
    targets: Counter[str] = field(default_factory=Counter)
    text_anchors: list[Anchor] = field(default_factory=list)
    mentions: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    ref_anchors: list[Anchor] = field(default_factory=list)
    section: bool = False
    in_references: bool = False
    reference_heading: bool = False
    main_fragments: int = 0
    main_targets: set[str] = field(default_factory=set)
    readable: bool = False
    errors: list[str] = field(default_factory=list)
    link_errors: list[str] = field(default_factory=list)
    previous_line: str = ""
    text_origins_only: bool = False

    def line(self, text: str, anchor: Anchor | None = None, *, heading=False, indent=False, script=False):
        text = text.strip()
        if not text:
            return
        self.readable = True
        if _REFERENCES.fullmatch(text) or text.startswith(r"\begin{thebibliography}"):
            self.section = self.in_references = self.reference_heading = True
            self.previous_line = ""
            return
        if (_END.match(text) or text.startswith(r"\end{thebibliography}")
                or (heading and re.match(r"^[A-Z]\.\s+[A-Z]", text))):
            self.in_references = False
            self.section = True
        if self.in_references:
            if _NUMBERED.match(text) or (not indent and (_AUTHOR.match(text) or _AUTHOR_YEAR.match(text))):
                self.references.append(text)
                if anchor:
                    self.ref_anchors.append(anchor)
            elif self.references and not text.isdecimal():
                self.references[-1] += " " + text
            return
        # Author and year can cross a physical line or page. The final line
        # owns the match, so the prefix never counts as a second mention.
        prefix = self.previous_line + " " if self.previous_line else ""
        for match in _TEXT_CITE.finditer(prefix + text):
            if match.end() <= len(prefix):
                continue
            self.mentions.append(match.group())
            if anchor:
                self.text_anchors.append(anchor)
        if not script:
            self.previous_line = text[-120:]

    def link(self, name: str, anchor: Anchor):
        if not name.startswith("cite.") or not name[5:]:
            return
        key = name[5:]
        self.targets[key] += 1
        self.fragments.append(anchor)
        if not self.section:
            self.main_fragments += 1
            self.main_targets.add(key)


def _read_pdf(data: bytes, obs: _Observations):
    from paperstudio.ingest.pdf import _page_lines, _pymupdf

    digest = hashlib.sha256(data).hexdigest()
    fitz = _pymupdf()
    if fitz is None:
        return _plain_pdf(data, digest, obs)
    with fitz.open(stream=data, filetype="pdf") as doc:
        seen_margins = set()
        for page in doc:
            number = page.number + 1
            info = page.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)
            lines = _page_lines(info)
            try:
                links = list(page.get_links())
            except (ValueError, RuntimeError, KeyError) as exc:
                obs.link_errors.append(f"Page {number} links unavailable ({type(exc).__name__}).")
                links = []
            _consume_page(number, info["width"], info["height"], lines, links, seen_margins, digest, obs)


def _consume_page(number, width, height, lines, links, seen_margins, digest, obs):
    from paperstudio.ingest.pdf import _margin_key, _reading_order, _submission_numbers

    labels = _submission_numbers(lines, width)
    ordered = _reading_order(
        [line for line in lines if id(line) not in labels
         and _margin_key(line, height) not in seen_margins], width
    )
    seen_margins.update(key for line in lines if (key := _margin_key(line, height)))
    if not ordered:
        obs.errors.append(f"No usable text on page {number}.")
    # Consume annotations with their nearest line so a mid-page
    # References heading does not exclude earlier body citations.
    by_line: dict[int, list] = {}
    for link in links:
        name = link.get("nameddest") or link.get("name") or ""
        if not name.startswith("cite."):
            continue
        rect = link["from"]
        left, top, right, bottom = rect
        anchor = Anchor(page=number, bbox=tuple(rect), artifact_sha256=digest, object_id=name)
        if not ordered:
            obs.link(name, anchor)
            continue

        def distance(line):
            x0, y0, x1, y1 = line.box
            return max(x0 - right, left - x1, 0) + abs(y0 + y1 - top - bottom)

        nearest = min(ordered, key=distance)
        by_line.setdefault(id(nearest), []).append((name, anchor))
    # A hanging indent distinguishes an author at the start of a
    # record from another author on a wrapped continuation line.
    lefts: dict[bool, float] = {}
    sizes = Counter()
    for line in ordered:
        if not line.text.isdecimal():
            sizes[round(line.size, 1)] += len(line.text)
            side = line.box[0] >= width / 2
            lefts[side] = min(lefts.get(side, float("inf")), line.box[0])
    body_size = sizes.most_common(1)[0][0] if sizes else 0
    for line in ordered:
        side = line.box[0] >= width / 2
        # pypdf supplies a point anchor (equal corners), labelled as such in
        # evidence. Only the native engine supplies measured glyph extents.
        anchor = Anchor(page=number, bbox=line.box, artifact_sha256=digest)
        obs.line(line.text, anchor, heading=line.bold or line.size > 1.1 * body_size,
                 script=line.size < 0.8 * body_size and len(line.text) < 8,
                 indent=line.box[0] > lefts.get(side, line.box[0]) + 0.6 * line.size)
        for name, target in by_line.get(id(line), ()):
            obs.link(name, target)


def _plain_pdf(data: bytes, digest: str, obs: _Observations):
    """The required pypdf backend still sees destinations without PyMuPDF."""
    from pypdf import PdfReader
    from paperstudio.docgraph.layout import _Line

    obs.text_origins_only = True
    seen_margins = set()
    for number, page in enumerate(PdfReader(BytesIO(data)).pages, 1):
        links = []
        box = page.cropbox
        left, top = float(box.left), float(box.top)
        annotations = page.get("/Annots")
        for ref in annotations.get_object() if annotations else ():
            annotation = ref.get_object()
            if annotation.get("/Subtype") != "/Link":
                continue
            action = annotation.get("/A")
            dest = annotation.get("/Dest") or (action.get_object().get("/D") if action else None)
            name = str(dest).lstrip("/")
            if name.startswith("cite."):
                x0, y0, x1, y1 = map(float, annotation["/Rect"])
                links.append({"nameddest": name, "from": (x0-left, top-y1, x1-left, top-y0)})

        # pypdf reports text origins. Reassemble font runs at the same
        # origin and sort geometrically, without inventing glyph extents.
        rows = {}

        def visit(text, cm, tm, font, size):
            x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4] - left
            y = top - (tm[4] * cm[1] + tm[5] * cm[3] + cm[5])
            for index, part in enumerate(text.splitlines()):
                if not part.strip():
                    continue
                at = (round(x, 2), round(y, 2), index)
                if at in rows:
                    rows[at].text += part
                else:
                    bold = "bold" in str((font or {}).get("/BaseFont", "")).lower()
                    rows[at] = _Line(len(rows), part, (x, y, x, y), size, bold)

        page.extract_text(visitor_text=visit)
        _consume_page(number, float(box.width), float(box.height), list(rows.values()),
                      links, seen_margins, digest, obs)


def _field(status: Status, value=None, *, reason=None, anchors=(), **evidence):
    return FieldMeasurement(
        status=status, value=value, reason=reason, evidence=evidence,
        anchors=list(anchors), applicable_n=int(status != Status.STRUCTURALLY_NA),
    ).model_dump(mode="json")


def measure_citation_layers(
    *, nodes: Iterable[StructuralNode] = (), pdf_path: str | Path | None = None,
    pdf_data: bytes | None = None, source_text: str | None = None,
    bib_keys: Iterable[str] | None = None, latex: bool = True,
    source_errors: Iterable[str] = (), bibliography_errors: Iterable[str] = (),
) -> dict[str, dict[str, Any]]:
    """Return four document-level measurements. Distinct counters may overlap."""
    nodes = [n for n in nodes if n.metadata.get("pdf_role") != "comparison" and n.type not in ("comment", "code")]
    pdf = pdf_path is not None or pdf_data is not None
    pdf_nodes = any(n.metadata.get("pdf_role") == "primary" for n in nodes)
    if source_text is None and nodes and not pdf_nodes:
        source_text = "\n".join(n.text for n in nodes)
    obs = _Observations(errors=list(source_errors))
    if pdf:
        try:
            _read_pdf(pdf_data if pdf_data is not None else Path(pdf_path).read_bytes(), obs)
        except Exception as exc:
            # Both PDF engines can fail on broken xrefs, encrypted objects or
            # malformed streams. Never turn a partial read into an absence.
            obs.errors.append(f"Cannot inspect PDF ({type(exc).__name__}).")
    if not pdf or not obs.readable:
        text = source_text or "\n".join(n.text for n in nodes)
        if not pdf_nodes:
            text = visible(text, markdown=not latex)[0]
        for line in text.splitlines():
            obs.line(line)
        if pdf_nodes:
            obs.link_errors.append("Only reconstructed text available. PDF annotations were not inspected.")
    if not obs.readable:
        obs.errors.append("No readable manuscript.")

    keys: Counter[str] = Counter()
    inline = set()
    commands = 0
    if source_text:
        for _, _, op, group in citation_links(source_text, latex=latex):
            if op == "bibitem":
                inline.update(group)
            else:
                commands += 1
                keys.update(group)
    definitions = list(bib_keys or ())
    definitions.extend(sorted(inline.difference(definitions)))
    # In a purely author/year bibliography, bracketed integer intervals are
    # not evidence for numbered works. Keep explicit link annotations intact.
    if obs.references and not any(_NUMBERED.match(ref) for ref in obs.references):
        keep = [i for i, hit in enumerate(obs.mentions) if not hit.startswith("[")]
        obs.mentions = [obs.mentions[i] for i in keep]
        obs.text_anchors = [obs.text_anchors[i] for i in keep if i < len(obs.text_anchors)]
    observed = bool(keys or obs.targets or obs.mentions)
    source = bool(source_text) and not pdf_nodes
    counts = {
        "pdf_link_fragments": len(obs.fragments) if pdf and not obs.link_errors else None,
        "citation_destinations": len(obs.targets) if pdf and not obs.link_errors else None,
        "main_pdf_link_fragments": obs.main_fragments if pdf and not obs.link_errors else None,
        "main_citation_destinations": len(obs.main_targets) if pdf and not obs.link_errors else None,
        "textual_citations": len(obs.mentions),
        "commands": commands if source else None, "key_mentions": sum(keys.values()) if source else None,
        "keys": len(keys) if source else None,
    }
    errors = obs.errors + obs.link_errors
    link_status = Status.MEASURED if observed else Status.VERIFIED_ABSENT
    if not observed and (pdf or pdf_nodes) and (obs.references or obs.reference_heading):
        errors.append("References present but no in-text citation pattern could be resolved.")
    if obs.errors or (errors and not observed):
        link_status = Status.EXTRACTION_FAILED
    elif keys and obs.targets and keys.keys() != obs.targets.keys():
        link_status = Status.EVIDENCE_CONFLICT
        errors.append("Source citation keys and PDF destinations differ.")
    links = _field(
        link_status, counts if link_status == Status.MEASURED else None,
        anchors=obs.fragments + obs.text_anchors, reason=" ".join(errors) or None,
        destination_fragments=dict(obs.targets), textual_matches=obs.mentions, source_keys=dict(keys),
        text_origins_only=obs.text_origins_only,
        **({"observed": counts} if errors else {}),
    )
    refs = len(obs.references) or len(definitions)
    bib_status = Status.MEASURED if refs else Status.VERIFIED_ABSENT
    bib_errors = [*obs.errors, *bibliography_errors]
    if not refs and (observed or obs.reference_heading or bib_errors):
        bib_status = Status.EXTRACTION_FAILED
        bib_errors.append("No reference entries could be resolved from available evidence.")
    elif refs and len(obs.targets) > refs:
        bib_status = Status.EVIDENCE_CONFLICT
        bib_errors.append("More distinct citation destinations than parsed references.")
    elif len(definitions) != len(set(definitions)):
        bib_status = Status.EVIDENCE_CONFLICT
        bib_errors.append("A bibliography key was defined more than once.")
    elif bib_errors:
        bib_status = Status.EXTRACTION_FAILED
    bibliography = _field(
        bib_status, {"entries": refs} if bib_status == Status.MEASURED else None,
        anchors=obs.ref_anchors, reason=" ".join(bib_errors) or None,
        parsed_references=obs.references, source_entries=len(definitions) if source else None,
        pdf_entries=len(obs.references) if pdf and obs.references else None,
        text_origins_only=obs.text_origins_only,
    )
    absent = link_status == bib_status == Status.VERIFIED_ABSENT
    return {
        "in_text_links": links, "bibliography": bibliography,
        "external_metadata": _field(Status.STRUCTURALLY_NA if absent else Status.EXTRACTION_FAILED,
                                    reason="No citations or references." if absent else "Registry metadata not checked."),
        "text_support": _field(Status.STRUCTURALLY_NA if link_status == Status.VERIFIED_ABSENT else Status.EXTRACTION_FAILED,
                               reason="No citation claims." if link_status == Status.VERIFIED_ABSENT
                               else "No claim-to-source passage verification was performed."),
    }
