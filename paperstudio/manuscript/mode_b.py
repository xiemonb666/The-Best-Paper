"""Preserve a PDF suffix or verify a PDF-only manuscript reconstruction."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from .inventory import (
    PageInventory,
    ScientificAtom,
    build_pdf_page_inventory,
    enumerate_source_atoms,
)


@dataclass(frozen=True)
class StitchReport:
    source_pdf_sha256: str
    compiled_main_pdf_sha256: str
    output_pdf_sha256: str
    output_pdf_path: Path
    page_mapping: tuple[tuple[int, int], ...]
    mixed_boundary: bool
    mixed_boundary_policy: str
    issues: tuple[str, ...]
    preserved_link_count: int = 0

    @property
    def passed(self) -> bool:
        return not self.issues

    @property
    def lossless(self) -> bool:
        """A mixed page also contains material outside the preserved appendix."""
        return self.passed and not self.mixed_boundary


def _checked_bytes(path: Path, inventory: PageInventory) -> bytes:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != inventory.source_pdf_sha256:
        raise ValueError(f"PDF changed after inventory: {path}")
    return data


def _bookmarks(main, source, start: int) -> list[list]:
    """Rebase internal destinations, repairing depth when an ancestor was omitted."""
    result = []
    for document, first, offset in (
        (main, 1, 0),
        (source, start, len(main) - start + 1),
    ):
        depth = 0
        rows = []
        for level, title, page in document.get_toc():
            if not first <= page <= len(document) or not title.strip():
                continue
            depth = min(depth + 1, max(1, level))
            rows.append([depth, title, page + offset])
        if document is source and not any(row[2] == len(main) + 1 for row in rows):
            rows.insert(0, [1, "Appendix", len(main) + 1])
        result.extend(rows)
    return result


_ANON_AUTHOR = re.compile(r"^\(?anonymous(?:\s+authors?|\s+author\(s\))?\)?$", re.I)


def _has_author(document) -> bool:
    author = ((document.metadata or {}).get("author") or "").strip()
    if author and not _ANON_AUTHOR.fullmatch(author):
        return True
    xml_meta = document.get_xml_metadata() or ""
    for m in re.finditer(
        r"<(?:dc:creator|pdf:Author)\b[^>]*>\s*([^<\s][^<]*)|"
        r"<dc:creator\b[^>]*>.*?<rdf:li\b[^>]*>\s*([^<\s][^<]*)",
        xml_meta,
        re.I | re.S,
    ):
        val = (m.group(1) or m.group(2) or "").strip()
        if val and not _ANON_AUTHOR.fullmatch(val):
            return True
    # An embedded PDF object can carry an /Author even without a trailer /Info.
    for xref in range(1, document.xref_length()):
        kind, value = document.xref_get_key(xref, "Author")
        cleaned = value.strip()
        if kind != "null" and cleaned and not _ANON_AUTHOR.fullmatch(cleaned):
            return True
    return False


def _headers(document, pages: range) -> set[str]:
    counts: Counter[str] = Counter()
    explicit = re.compile(r"^(?:running (?:title|head(?:er)?)|header)\s*[:\-]")
    for index in pages:
        page = document[index]
        seen: set[str] = set()
        for _, top, _, _, text, _, kind in page.get_text("blocks"):
            if kind or top > page.rect.height * 0.085 or not text.strip():
                continue
            line = " ".join(text.strip().splitlines()[0].casefold().split())
            line = re.sub(r"^(?:page )?\d+\s+|\s+(?:page )?\d+$", "", line)
            if line and not line.isnumeric():
                seen.add(line)
        for line in seen:
            counts[line] += 1
    if len(pages) >= 3:
        return {line for line, c in counts.items() if c >= 2 or explicit.match(line)}
    return set(counts)


_THEOREM = re.compile(
    r"\b(theorem|lemma|proposition|corollary|assumption|thm\.?)\s+"
    r"([A-Z]?\d+(?:\.\d+)*|[A-Z]\.\d+(?:\.\d+)*)\b",
    re.I,
)


def _statements(text: str) -> dict[tuple[str, str], str]:
    statements = {}
    for line in text.splitlines():
        match = _THEOREM.match(line.strip())
        if match:
            kind, number = match.groups()
            key = (
                "theorem" if kind.lower().startswith("thm") else kind.lower(),
                number,
            )
            statements[key] = line.strip()[match.end() :].strip(" .:").casefold()
    return statements


def _mismatches(source, main, output, start: int) -> list[str]:
    issues = []
    for label, document in (
        ("source", source),
        ("compiled main", main),
        ("output", output),
    ):
        if _has_author(document):
            issues.append(f"{label} contains /Author metadata")
    old = _headers(source, range(start - 1))
    new = _headers(main, range(len(main)))
    preserved = _headers(output, range(len(main), len(output)))
    explicit = re.compile(r"^(?:running (?:title|head(?:er)?)|header)\s*[:\-]")
    if ((old & preserved) - new) or (
        any(explicit.match(line) for line in new)
        and any(explicit.match(line) for line in preserved - new)
    ):
        issues.append("stale running header in preserved appendix")

    before = _statements("\n".join(source[i].get_text() for i in range(start - 1)))
    after = _statements("\n".join(page.get_text() for page in main))
    suffix = "\n".join(output[i].get_text() for i in range(len(main), len(output)))
    references = {
        ("theorem" if kind.lower().startswith("thm") else kind.lower(), number)
        for kind, number in _THEOREM.findall(suffix)
    }
    for (kind, number), body in before.items():
        if (kind, number) not in references:
            continue
        if (kind, number) not in after or (
            body
            and after[kind, number] != body
            and any(k == kind and text == body for (k, _), text in after.items())
        ):
            issues.append(f"stale appendix reference to renumbered or missing {kind} {number}")
    return issues


def _convert_link_to(fitz_mod, doc, page_idx: int, raw_to, *, flip_y: bool):
    """Normalize a link target Point into PyMuPDF top-down page coordinates.

    PyMuPDF's ``get_links()`` returns top-down coordinates for ``LINK_GOTO``
    annotations, whereas ``LINK_NAMED`` / ``resolve_names()`` return raw PDF
    bottom-up coordinates from the ``/Dests`` array.
    """
    if raw_to is None:
        return None
    try:
        x = float(raw_to[0])
        y = float(raw_to[1])
    except (TypeError, IndexError, ValueError):
        return None
    rect = doc[page_idx].rect
    if flip_y:
        y = rect.height - y
    x = max(0.0, min(rect.width, x))
    y = max(0.0, min(rect.height, y))
    return fitz_mod.Point(x, y)


def _preserve_links(fitz_mod, stitched, main, source, start: int) -> int:
    """Restore internal & external links across the Mode B-Preserve boundary.

    Handles all four navigation directions without modifying any page content
    stream or visible pixels (PyMuPDF writes zero-width border annotations):
      1. Prefix -> Prefix (from ``main``)
      2. Prefix -> Preserved Appendix (unresolved named links in ``main`` that
         match an appendix named destination in ``source``)
      3. Preserved Appendix -> Preserved Appendix (rebased by page offset)
      4. Preserved Appendix -> Prefix (remapped to ``main``'s matching named
         destination when present, or the corresponding prefix page otherwise)
    """
    main_names = main.resolve_names() if hasattr(main, "resolve_names") else {}
    source_names = source.resolve_names() if hasattr(source, "resolve_names") else {}
    offset = len(main) - (start - 1)
    inserted = 0

    def _add_goto(dst_pno: int, from_rect, target_pno: int, raw_to, *, flip_y: bool) -> None:
        nonlocal inserted
        if not (0 <= target_pno < len(stitched)):
            return
        payload = {
            "kind": fitz_mod.LINK_GOTO,
            "from": from_rect,
            "page": target_pno,
        }
        pt = _convert_link_to(fitz_mod, stitched, target_pno, raw_to, flip_y=flip_y)
        if pt is not None:
            payload["to"] = pt
        stitched[dst_pno].insert_link(payload)
        inserted += 1

    # 1 & 2. Reconstructed prefix pages (0 .. len(main) - 1)
    for pno in range(len(main)):
        for lnk in main[pno].get_links():
            kind = lnk.get("kind")
            from_rect = lnk.get("from")
            if from_rect is None:
                continue
            if kind == fitz_mod.LINK_URI and lnk.get("uri"):
                stitched[pno].insert_link(
                    {"kind": fitz_mod.LINK_URI, "from": from_rect, "uri": lnk["uri"]}
                )
                inserted += 1
            elif kind == fitz_mod.LINK_GOTO:
                tp = lnk.get("page", -1)
                if isinstance(tp, int) and 0 <= tp < len(main):
                    _add_goto(pno, from_rect, tp, lnk.get("to"), flip_y=False)
            elif kind == fitz_mod.LINK_NAMED:
                name = lnk.get("nameddest") or ""
                if name and name in main_names:
                    dest = main_names[name]
                    tp = dest.get("page", -1)
                    if isinstance(tp, int) and 0 <= tp < len(main):
                        _add_goto(pno, from_rect, tp, dest.get("to"), flip_y=True)
                        continue
                if name and name in source_names:
                    dest = source_names[name]
                    tp = dest.get("page", -1)
                    if isinstance(tp, int) and tp >= start - 1:
                        _add_goto(pno, from_rect, tp + offset, dest.get("to"), flip_y=True)
                        continue
                tp = lnk.get("page", -1)
                if isinstance(tp, int) and 0 <= tp < len(main):
                    _add_goto(pno, from_rect, tp, lnk.get("to"), flip_y=True)

    # 3 & 4. Preserved appendix pages (start - 1 .. len(source) - 1)
    for src_pno in range(start - 1, len(source)):
        dst_pno = src_pno + offset
        for lnk in source[src_pno].get_links():
            kind = lnk.get("kind")
            from_rect = lnk.get("from")
            if from_rect is None:
                continue
            if kind == fitz_mod.LINK_URI and lnk.get("uri"):
                stitched[dst_pno].insert_link(
                    {"kind": fitz_mod.LINK_URI, "from": from_rect, "uri": lnk["uri"]}
                )
                inserted += 1
            elif kind in (fitz_mod.LINK_GOTO, fitz_mod.LINK_NAMED):
                is_named = kind == fitz_mod.LINK_NAMED
                name = lnk.get("nameddest") or ""
                tp = lnk.get("page", -1)
                if (not isinstance(tp, int) or tp < 0) and name and name in source_names:
                    tp = source_names[name].get("page", -1)
                if not isinstance(tp, int) or tp < 0:
                    continue
                if tp >= start - 1:
                    raw_to = lnk.get("to")
                    if raw_to is None and name and name in source_names:
                        raw_to = source_names[name].get("to")
                    _add_goto(dst_pno, from_rect, tp + offset, raw_to, flip_y=is_named)
                elif len(main) > 0:
                    if name and name in main_names:
                        dest = main_names[name]
                        m_tp = dest.get("page", -1)
                        if isinstance(m_tp, int) and 0 <= m_tp < len(main):
                            _add_goto(dst_pno, from_rect, m_tp, dest.get("to"), flip_y=True)
                            continue
                    target_prefix = min(tp, len(main) - 1)
                    raw_to = lnk.get("to")
                    if raw_to is None and name and name in source_names:
                        raw_to = source_names[name].get("to")
                    _add_goto(dst_pno, from_rect, target_prefix, raw_to, flip_y=is_named)

    return inserted


def stitch_preserved_appendix_pdf(
    source_pdf_path: str | Path,
    compiled_main_pdf_path: str | Path,
    output_pdf_path: str | Path,
    appendix_start_page: int,
    mixed_boundary_policy: Literal["reject", "preserve_whole_page"] = "reject",
) -> StitchReport:
    """Use 1-based physical pages. Invalid boundaries never replace an existing output.

    A caller choosing preserve_whole_page accepts responsibility for leaving the
    non-appendix part of that page out of the compiled main. Mismatch diagnostics
    are returned with the stitched artifact and block a clean report.
    """
    try:
        import pymupdf as fitz
    except ImportError:  # PyMuPDF < 1.24
        import fitz

    source_path, main_path, output_path = map(
        Path, (source_pdf_path, compiled_main_pdf_path, output_pdf_path)
    )
    inventory = build_pdf_page_inventory(source_path)
    start = appendix_start_page
    if type(start) is not int or not 1 <= start <= inventory.page_count:
        raise ValueError("appendix_start_page must be a valid 1-based physical page")
    if inventory.appendix_start_page is not None and inventory.appendix_start_page != start:
        raise ValueError("appendix_start_page disagrees with the source inventory boundary")
    if mixed_boundary_policy not in ("reject", "preserve_whole_page"):
        raise ValueError("unknown mixed boundary policy")
    mixed = inventory.pages[start - 1].mixed_boundary
    if mixed and mixed_boundary_policy == "reject":
        raise ValueError("mixed boundary page requires explicit classification or reconstruction")
    if output_path.resolve() in (source_path.resolve(), main_path.resolve()):
        raise ValueError("output must be distinct from the input PDFs")
    main_inventory = build_pdf_page_inventory(main_path)
    mapping = tuple(
        (page, main_inventory.page_count + 1 + page - start)
        for page in range(start, inventory.page_count + 1)
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output_path.parent) as work:
        candidate = Path(work) / "stitched.pdf"
        with (
            fitz.open(stream=_checked_bytes(source_path, inventory), filetype="pdf") as source,
            fitz.open(stream=_checked_bytes(main_path, main_inventory), filetype="pdf") as main,
            fitz.open() as stitched,
        ):
            stitched.insert_pdf(main, links=False)
            stitched.insert_pdf(source, from_page=start - 1, links=False)
            preserved_links = _preserve_links(fitz, stitched, main, source, start)
            toc = _bookmarks(main, source, start)
            stitched.set_toc(toc)
            stitched.save(str(candidate), garbage=3, deflate=True)
            result = build_pdf_page_inventory(candidate)
            expected = (*main_inventory.pages, *inventory.pages[start - 1 :])
            if len(expected) != result.page_count:
                raise ValueError("stitched page count mismatch")
            for original, delivered in zip(expected, result.pages, strict=True):
                for field in (
                    "media_box",
                    "crop_box",
                    "rotation",
                    "render_digest",
                    "content_digest",
                ):
                    if getattr(original, field) != getattr(delivered, field):
                        raise ValueError(f"stitched page {delivered.source_page}: {field} mismatch")
            with fitz.open(str(candidate)) as output:
                if output.get_toc() != toc:
                    raise ValueError("stitched bookmark destinations changed")
                issues = _mismatches(source, main, output, start)
        candidate.replace(output_path)
    return StitchReport(
        inventory.source_pdf_sha256,
        main_inventory.source_pdf_sha256,
        result.source_pdf_sha256,
        output_path,
        mapping,
        mixed,
        mixed_boundary_policy,
        tuple(issues),
        preserved_links,
    )


@dataclass(frozen=True)
class AtomVerification:
    kind: str
    source_atom_id: str | None
    tex_atom_id: str | None
    delivery_atom_id: str | None
    status: Literal["EXACT_VERIFIED", "HUMAN_CHECK_NEEDED", "UNRESOLVED"]


@dataclass(frozen=True)
class FullRebuildPlan:
    source_pdf_sha256: str
    reconstructed_tex_sha256: str
    compiled_pdf_sha256: str
    verifications: tuple[AtomVerification, ...]
    source_coverage: float
    tex_coverage: float
    delivery_coverage: float
    issues: tuple[str, ...]

    @property
    def unresolved_count(self) -> int:
        return sum(entry.status == "UNRESOLVED" for entry in self.verifications)

    @property
    def g1_passed(self) -> bool:
        return (
            not self.issues
            and self.source_coverage == self.tex_coverage == self.delivery_coverage == 1
            and all(row.status == "EXACT_VERIFIED" for row in self.verifications)
        )

    @property
    def passed(self) -> bool:
        return self.g1_passed


def _body(atom: ScientificAtom, *, tex: bool) -> str:
    """Remove presentation syntax only. Preserve case, signs, indices and table data."""
    body = atom.text.strip()
    kind = atom.kind
    if tex:
        body = re.sub(r"\\label\s*\{[^{}]+\}", "", body).strip()
        body = re.sub(r"^\\begin\{[\w*]+\}(?:\[[^]]*\])?|\\end\{[\w*]+\}$", "", body).strip()
        body = re.sub(r"^\\(?:\[|\()|\\(?:\]|\))$", "", body).strip()
        if kind == "equation":
            body = body.strip("$").strip()
        if kind in {"section", "appendix_section"}:
            body = re.sub(r"^\\(?:sub)*section\*?\s*\{(.*)\}$", r"\1", body, flags=re.S)
        if kind in {"table", "figure"}:
            body = re.sub(r"\\caption\{([^{}]*)\}", r"\1", body)
    elif kind == "section":
        body = re.sub(r"^\d+(?:\.\d+)*\.?\s+", "", body)
    elif kind == "equation":
        body = re.sub(r"\s+\(\d+(?:\.\d+)*\)$", "", body)
    elif kind != "appendix_section":
        body = re.sub(
            rf"^{re.escape(kind)}\b(?:\s+(?:[A-Z]\.?)?\d+(?:\.\d+)*)?[.:]?\s*",
            "",
            body,
            flags=re.I,
        )
    if kind == "equation":
        body = re.sub(r"\s*([=+\-*/^_<>])\s*", r"\1", body)
    return " ".join(body.split())


def _index(atoms, *, tex: bool):
    """Use queues so a single delivered occurrence cannot discharge two obligations."""
    buckets = defaultdict(deque)
    for atom in atoms:
        key = (atom.kind, atom.zone.value == "appendix", _body(atom, tex=tex))
        buckets[key].append(atom)
    return buckets


def _unclassified_appendix_pages(
    inventory: PageInventory, atoms: tuple[ScientificAtom, ...]
) -> Counter[str]:
    """Preserve evidence for continuation pages with no new heading or display."""
    start = inventory.appendix_start_page
    if start is None:
        return Counter()
    classified = {atom.source_page for atom in atoms}
    return Counter(
        page.content_digest
        for page in inventory.pages[start - 1 :]
        if page.source_page not in classified and page.has_extractable_text
    )


def build_full_rebuild_plan(
    source_inventory: PageInventory,
    reconstructed_tex_files: Mapping[str, str],
    compiled_pdf_path: str | Path,
) -> FullRebuildPlan:
    """Re-enumerate all three artifacts independently, including unpaired additions."""
    files = dict(reconstructed_tex_files)
    compiled = build_pdf_page_inventory(compiled_pdf_path)
    source_atoms = tuple(enumerate_source_atoms(source_inventory))
    tex_atoms = tuple(enumerate_source_atoms(files))
    delivery_atoms = tuple(enumerate_source_atoms(compiled))
    tex_index = _index(tex_atoms, tex=True)
    pdf_index = _index(delivery_atoms, tex=False)
    issues = []
    for label, inventory in (("source", source_inventory), ("compiled", compiled)):
        if not inventory.complete:
            issues.append(f"{label} physical pages or independent atom inventory incomplete")
        for page in inventory.pages:
            if not page.has_extractable_text:
                issues.append(f"{label} page {page.source_page} requires non-text verification")
    if not source_atoms or not tex_atoms or not delivery_atoms:
        issues.append("source, reconstructed TeX and compiled PDF must all contain atom evidence")
    if _unclassified_appendix_pages(source_inventory, source_atoms) != (
        _unclassified_appendix_pages(compiled, delivery_atoms)
    ):
        issues.append("unclassified appendix page content or multiplicity changed")

    rows = []
    mapped = 0
    for atom in source_atoms:
        key = (atom.kind, atom.zone.value == "appendix", _body(atom, tex=False))
        tex = tex_index[key].popleft() if tex_index[key] else None
        pdf = pdf_index[key].popleft() if pdf_index[key] else None
        if tex is None or pdf is None:
            status = "UNRESOLVED"
            issues.append(f"missing TeX or rendered counterpart for {atom.atom_id}")
        else:
            mapped += 1
            status = "EXACT_VERIFIED"
            if not key[2] or atom.text_digest != pdf.text_digest:
                status = "HUMAN_CHECK_NEEDED"
            if atom.kind in {"table", "figure"}:
                # A matching caption cannot certify different underlying artwork.
                original = source_inventory.pages[atom.source_page - 1]
                rendered = compiled.pages[pdf.source_page - 1]
                if original.render_digest != rendered.render_digest:
                    status = "HUMAN_CHECK_NEEDED"
            if status == "HUMAN_CHECK_NEEDED":
                issues.append(f"human verification required for {atom.atom_id}")
        rows.append(
            AtomVerification(
                atom.kind,
                atom.atom_id,
                tex.atom_id if tex else None,
                pdf.atom_id if pdf else None,
                status,
            )
        )

    for label, index in (("TeX", tex_index), ("compiled PDF", pdf_index)):
        for bucket in index.values():
            for atom in bucket:
                issues.append(f"unmapped {label} atom {atom.atom_id}")
                rows.append(
                    AtomVerification(
                        atom.kind,
                        None,
                        atom.atom_id if label == "TeX" else None,
                        atom.atom_id if label == "compiled PDF" else None,
                        "UNRESOLVED",
                    )
                )

    snapshot = json.dumps(files, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return FullRebuildPlan(
        source_inventory.source_pdf_sha256,
        hashlib.sha256(snapshot.encode()).hexdigest(),
        compiled.source_pdf_sha256,
        tuple(rows),
        mapped / len(source_atoms) if source_atoms else 0.0,
        mapped / len(tex_atoms) if tex_atoms else 0.0,
        mapped / len(delivery_atoms) if delivery_atoms else 0.0,
        tuple(issues),
    )
