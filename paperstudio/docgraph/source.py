"""Static, read-only TeX to PDF cross-check. Never run a project or repair PDF text."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from paperstudio.ingest import latex
from paperstudio.ingest.pdf_locator import strip_latex_for_pdf_match

from .models import DocumentGraph, DocumentObject, FieldMeasurement, WorkVersionIdentity


@dataclass
class _Unit:
    role: str
    text: str
    file: str
    occurrence: int
    span: tuple[int, int]
    kind: str = ""
    labels: list[str] = field(default_factory=list)


_KEYS = re.compile(
    r"\\([A-Za-z]*cite[A-Za-z]*|(?:eq|auto|page|c|C|name|v)?ref|label)"
    r"\*?(?:\s*\[[^\]]*\])*\s*\{([^{}]+)\}"
)


def _keys(text: str, category: str) -> list[str]:
    return [key.strip() for cmd, group in _KEYS.findall(text) if category in cmd
            for key in group.split(",") if key.strip()]


class _Project(latex._LatexProject):
    """Use the ingest parser's bounded project resolver, lexer and balanced arguments.

    Record edges at the call sites, even in floats. Masking inactive branches preserves
    the original byte digest and Python character offsets, including BOM and CRLF.
    """

    def __init__(self, entry: Path):
        super().__init__(entry)
        self.edges: list[dict] = []
        self.units: list[_Unit] = []
        self.occurrences: list[str] = []
        self.include_only: set[str] | None = None
        self.in_document = False
        self.floats: list[str] = []
        self.abstract = False
        self.issues: list[str] = []
        self.citations: list[str] = []
        self.visit(entry)

    def visit(self, path: Path, stack: tuple[Path, ...] = ()) -> None:
        if path in stack or len(stack) >= 64 or len(self.occurrences) >= 4096:
            self.issues.append(f"Cycle or expansion limit at {path.relative_to(self.root)}")
            return
        file, source, _ = self.occurrence(path)
        occurrence = len(file.occurrence_ids)
        self.occurrences.append(file.path)
        text = latex._OPAQUE.sub(lambda m: " " * len(m[0]) if m[0].startswith(("%", r"\verb"))
                                 else m[0], source.text)
        if not stack and not latex._DOCUMENT.search(text):
            self.in_document = True  # A standalone fragment.
        pos = start = int(text.startswith("\ufeff"))
        skip_else = {}

        def record(left: int, right: int, role: str, kind: str = "") -> None:
            raw = text[left:right]
            left += len(raw) - len(raw.lstrip())
            right -= len(raw) - len(raw.rstrip())
            if left >= right:
                return
            part = text[left:right]
            if self.in_document:
                self.citations.extend(_keys(part, "cite"))
            if role == "body" and (not self.in_document or self.floats):
                return
            if role == "body" and self.abstract:
                role = "abstract"
            if not strip_latex_for_pdf_match(part):
                return
            self.units.append(_Unit(role, part, file.path, occurrence, (left, right), kind,
                                    _keys(part, "label")))

        while token := latex._TOKEN.search(text, pos):
            pos = token.end()
            cmd = (token[1] or "").rstrip("*")
            if token[0].isspace() or cmd == "par":
                record(start, token.start(), "body")
            elif cmd in latex._MACROS:
                record(start, token.start(), "body")
                pos = latex._macro_end(text, pos, cmd)
            elif cmd == "newif" and (switch := latex._NEW_IF.match(text, pos)):
                record(start, token.start(), "body")
                self.conditionals.add(switch[1])
                pos = switch.end()
            elif cmd in self.conditionals:
                record(start, token.start(), "body")
                bounds = latex._conditional_bounds(text, pos, cmd, self.conditionals)
                if not bounds:
                    self.issues.append(f"{file.path}: unclosed conditional {cmd}")
                    return
                otherwise, close = bounds
                if cmd == "iftrue":
                    if otherwise:
                        skip_else[otherwise.start()] = close.end()
                elif cmd == "iffalse":
                    pos = otherwise.end() if otherwise else close.end()
                else:
                    self.issues.append(f"{file.path}: unresolved conditional {cmd}")
                    pos = close.end()
            elif cmd in {"else", "fi"}:
                record(start, token.start(), "body")
                pos = skip_else.get(token.start(), pos)
            elif cmd == "endinput":
                record(start, token.start(), "body")
                return
            elif cmd in {"IfFileExists", "IfPackageLoadedTF", "ifthenelse", "ifdef", "ifstrempty"}:
                record(start, token.start(), "body")
                self.issues.append(f"{file.path}: opaque conditional {cmd}")
                pos = latex._args_end(text, pos)
            elif cmd in {"input", "include", "includeonly"}:
                record(start, token.start(), "body")
                arg = latex._structure_arg(text, pos, cmd)
                if not arg:
                    self.issues.append(f"{file.path}: dynamic or malformed {cmd}")
                else:
                    name, pos = arg
                    name = name.strip().strip('"')
                    if cmd == "includeonly":
                        self.include_only = {v.strip().removesuffix(".tex") for v in name.split(",")}
                    elif (cmd != "include" or self.include_only is None
                          or name.removesuffix(".tex") in self.include_only):
                        target = latex._include_target(self, path, name)
                        self.edges.append(dict(parent=file.path, occurrence=occurrence, command=cmd,
                                               span=(token.start(), pos), argument=name,
                                               child=target.relative_to(self.root).as_posix()
                                               if target else None))
                        if target:
                            self.visit(target, (*stack, path))
                            if self.finished:
                                return
                        else:
                            self.issues.append(f"{file.path}: unresolved {cmd} {name!r}")
            elif cmd in {"begin", "end"} and (arg := latex._argument(text, pos)):
                record(start, token.start(), "body")
                env, pos = arg
                name = env.rstrip("*")
                if name == "document":
                    self.in_document = cmd == "begin"
                    if not self.in_document:
                        self.finished = True
                        return
                elif name in {"figure", "algorithm", "table"}:
                    if cmd == "begin":
                        self.floats.append(name)
                    elif self.floats:
                        self.floats.pop()
                elif name == "abstract":
                    self.abstract = cmd == "begin"
                elif cmd == "begin" and (latex._ENV.get(name) in {"code", "equation"}
                                         or name in {"comment", "tikzpicture", "pgfpicture"}):
                    close = re.compile(r"\\end\s*\{" + re.escape(env) + r"\}").search(text, pos)
                    if not close:
                        self.issues.append(f"{file.path}: unclosed environment {env}")
                        return
                    if latex._ENV.get(name) == "equation":
                        record(pos, close.start(), "equation", env)
                    pos = close.end()
            elif cmd == "[" or token[0] == "$$":
                record(start, token.start(), "body")
                close = text.find(r"\]" if cmd else "$$", pos)
                if close < 0:
                    self.issues.append(f"{file.path}: unclosed display")
                    return
                record(pos, close, "equation")
                pos = close + 2
            elif cmd in latex._ASSETS and (arg := latex._argument(text, pos)):
                record(start, token.start(), "body")
                value, pos = arg
                latex._asset(self, path, cmd, value)
            elif cmd == "label" and (arg := latex._argument(text, pos)):
                if not text[start:token.start()].strip() and self.units:
                    label, pos = arg
                    self.units[-1].labels.append(label.strip())
                else:
                    continue
            elif (cmd in latex._SECTIONS or cmd in {"caption", "title", "icmltitle", "abstract"}):
                record(start, token.start(), "body")
                if arg := latex._argument(text, pos):
                    value, pos = arg
                    role = ("heading" if cmd in latex._SECTIONS else "title" if cmd.endswith("title")
                            else cmd)
                    kind = self.floats[-1] if cmd == "caption" and self.floats else cmd
                    record(pos - len(value) - 1, pos - 1, role, kind)
                else:
                    self.issues.append(f"{file.path}: malformed {cmd}")
            else:
                continue
            start = pos
        record(start, len(text), "body")

_NUMBER = re.compile(r"^\s*(?:[A-Z][.)]|(?:[A-Z]\.)?\d+(?:\.\d+)*[.)]?)\s+")
_CAPTION = re.compile(
    r"^\s*(fig(?:ure)?|tab(?:le)?|algorithm)\.?\s*([A-Z]?\d+(?:\.\d+)*)\s*[.:]?\s*", re.I
)


def _printed(obj: DocumentObject) -> str:
    if obj.role == "heading":
        return obj.metadata.get("title") or _NUMBER.sub("", obj.normalized_text)
    if obj.role == "caption":
        return obj.metadata.get("caption") or _CAPTION.sub("", obj.normalized_text)
    if obj.role == "equation":
        return re.sub(r"\s*\(\d+(?:\.\d+)*\)\s*$", "", obj.normalized_text)
    if obj.role == "abstract":
        return re.sub(r"^Abstract\b\s*[:.]?\s*", "", obj.normalized_text, flags=re.I)
    return obj.raw_text if "\n" in obj.raw_text else obj.normalized_text


def _signature(text: str) -> str:
    """Retain numbers, decimal points, signs and operators during alignment."""
    text = unicodedata.normalize("NFKC", text).replace("−", "-").replace("\xad", "")
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)
    return " ".join(re.findall(r"\d+(?:\.\d+)*|[^\W\d_]+|[+\-*/<>=≤≥≠√%|∈∉≈±∪∩∀∃⇒⇔→]", text.casefold()))


def _pdf_signature(obj: DocumentObject, cites: bool, refs: bool) -> str:
    text = _printed(obj)
    if cites:
        text = re.sub(r"\[\d+(?:[\s,\d–-]+)?\]", "", text)
    if refs:
        text = re.sub(r"(?i)(\b(?:figure|table|section|algorithm|fig|eq|sec)\.?)"
                      r"\s*\(?\d+(?:\.\d+)*\)?", r"\1", text)
    return _signature(text)


def _align(project: _Project, graph: DocumentGraph):
    """Only promote unique exact anchors. Nearby or mutated strings are review evidence."""
    from .math_check import check_math_integrity

    groups = defaultdict(list)
    for obj in graph.objects:
        groups[obj.role].append(obj)
    pairs = []
    misses = []
    used = set()
    signatures = {}
    ordinals = Counter()
    for unit in project.units:
        expected = _signature(strip_latex_for_pdf_match(unit.text))
        if not expected:
            continue
        candidates = [o for o in groups[unit.role] if o.object_id not in used]
        if unit.role == "caption" and unit.kind != "caption":
            ordinals[unit.kind] += 1
            slots = []
            for obj in candidates:
                prefix = _CAPTION.match(obj.raw_text)
                kind = obj.metadata.get("kind") or (prefix[1].lower() if prefix else "")
                num = obj.metadata.get("number") or (prefix[2] if prefix else "")
                if unit.kind.startswith(kind.rstrip(".")) and str(num) == str(ordinals[unit.kind]):
                    slots.append(obj)
            if slots:
                candidates = slots
        flags = (bool(_keys(unit.text, "cite")), bool(_keys(unit.text, "ref")))
        if flags not in signatures:
            signatures[flags] = {o.object_id: _pdf_signature(o, *flags) for o in graph.objects}
        observed = [(o, signatures[flags][o.object_id]) for o in candidates]
        matches = [o for o, s in observed if s == expected]
        issues = []
        if len(matches) == 1:
            obj = matches[0]
        elif not matches and observed:
            # Approximation identifies a conflict location only. Never use it for edits.
            tokens = expected.split()
            words = set(tokens)
            near = [(o, s) for o, s in observed if 0.6 <= len(s) / len(expected) <= 1.6
                    and len(words.intersection(s.split())) >= 0.5 * len(words)]
            near = [(o, s) for o, s in near if
                    SequenceMatcher(None, tokens, s.split(), autojunk=False).ratio() >= 0.75]
            if len(near) == 1:
                obj = near[0][0]
            elif len(observed) == 1 and (unit.role in {"caption", "heading", "title", "equation"}
                                        or len(groups[unit.role]) == 1):
                obj = observed[0][0]
            else:
                misses.append(unit)
                continue
            issues.append("source_text_mismatch")
        else:
            misses.append(unit)
            continue
        used.add(obj.object_id)
        comparison = None
        if unit.role == "equation" or re.search(r"\$|\\(?:\(|sqrt)|[_^]", _KEYS.sub("", unit.text)):
            comparison = check_math_integrity(unit.text, _printed(obj))
            issues.extend(comparison["conflicts"])
        pairs.append((unit, obj, issues, comparison))
    order = {o.object_id: rank for rank, o in enumerate(graph.objects)}
    last_heading = -1
    for unit, obj, issues, _ in pairs:
        if unit.role == "heading":
            if order[obj.object_id] < last_heading:
                issues.append("heading_order_mismatch")
            last_heading = order[obj.object_id]
    return pairs, misses


def _navigation(graph: DocumentGraph, project: _Project, pairs) -> tuple[list, list]:
    bookmarks, links = [], []
    targets = defaultdict(list)
    for unit, obj, issues, _ in pairs:
        for label in unit.labels:
            targets[label].append(obj)
        if unit.role != "heading":
            continue
        title = _signature(strip_latex_for_pdf_match(unit.text))
        exact = [b for b in graph.bookmarks if _signature(_NUMBER.sub("", b["title"])) == title]
        if any(b.get("page") == obj.page for b in exact):
            result = "MEASURED"
        elif exact:
            issues.append("bookmark_page_mismatch")
            result = "EVIDENCE_CONFLICT"
        elif any(b.get("page") == obj.page and
                 _signature(_NUMBER.sub("", b["title"])).startswith(title + " ")
                 for b in graph.bookmarks):
            issues.append("bookmark_title_contamination")
            result = "EVIDENCE_CONFLICT"
        else:
            result = "EXTRACTION_FAILED"
        bookmarks.append(dict(object_id=obj.object_id, status=result, candidates=exact))

    for index, link in enumerate(graph.links):
        dest = link.get("dest") or ""
        box = link.get("bbox")
        origins = [(u, o, issues) for u, o, issues, _ in pairs if o.page == link.get("page")
                   and box and o.bbox[0] < box[2] and o.bbox[2] > box[0]
                   and o.bbox[1] < box[3] and o.bbox[3] > box[1]]
        receipt = dict(link_index=index, dest=dest, status="EXTRACTION_FAILED")
        reason = None
        if dest.startswith("cite."):
            expected = {k for u, _, _ in origins for k in _keys(u.text, "cite")}
            if dest[5:] in (expected or project.citations):
                receipt["status"] = "MEASURED"
            elif expected or project.citations or (origins and not project.issues):
                reason = "citation_key_mismatch"
        elif link.get("target_page") and len(origins) == 1:
            labels = _keys(origins[0][0].text, "ref")
            if len(labels) == 1 and len(targets[labels[0]]) == 1:
                target = targets[labels[0]][0]
                receipt.update(target_object_id=target.object_id, status="MEASURED")
                if target.page != link["target_page"]:
                    reason = "link_target_page_mismatch"
                elif link.get("point") and target.role == "heading":
                    _, y = link["point"]
                    if link.get("point_frame") == "pdf_bottom_left":
                        y = graph.pages[target.page - 1]["height"] - y
                    if y < target.bbox[1] - 40 or y > target.bbox[3] + 10:
                        reason = "link_target_position_mismatch"
        elif link.get("uri"):
            receipt["status"] = "STRUCTURALLY_NA"
        if reason:
            receipt.update(status="EVIDENCE_CONFLICT", reason=reason)
            if len(origins) == 1:
                origins[0][2].append(reason)
        links.append(receipt)
    return bookmarks, links


def attach_source(graph: DocumentGraph, tex_path: str | Path) -> None:
    """Compare the supplied PDF with literal reachable source, without assuming a shared version.

    The entrypoint's parent bounds all includes. Source spans are file-local half-open
    Unicode offsets. Static agreement is never proof that a project compiles.
    """
    entry = Path(tex_path).resolve(strict=True)
    if entry.is_dir():
        entry = latex._entrypoint(entry)
        if not entry.resolve().is_relative_to(entry.parent):
            raise ValueError("LaTeX entrypoint outside project directory")
    project = _Project(entry)
    hashes = {f.path: f.sha256 for f in project.result.files}
    manifest = json.dumps([entry.name, hashes], sort_keys=True).encode()
    digest = hashlib.sha256(manifest).hexdigest()
    pairs, misses = _align(project, graph)
    bookmarks, links = _navigation(graph, project, pairs)
    conflict = any(issues for _, _, issues, _ in pairs) or any(
        link["status"] == "EVIDENCE_CONFLICT" for link in links
    )
    substantive = any(unit.role in {"body", "abstract", "caption", "equation"}
                      for unit, _, _, _ in pairs)
    matched = {obj.object_id for _, obj, _, _ in pairs}
    extra = [obj.object_id for obj in graph.objects if obj.role in
             {"heading", "caption", "title", "body", "abstract", "equation"}
             and obj.object_id not in matched and _signature(_printed(obj))]
    unverified = [obj.object_id for _, obj, _, check in pairs if check and check.get("unverified")]
    consistent = not (conflict or project.issues or project.result.warnings
                      or misses or extra or unverified) and substantive
    identity = WorkVersionIdentity(
        work_id=graph.identity.work_id if consistent else f"candidate:{digest}",
        version_id=graph.identity.version_id if consistent else f"tex:{digest}",
        artifact_sha256=digest, source_role="latex_source", compilable_status="unknown",
    )
    graph.metadata.setdefault("pdf_route", graph.route)
    graph.route = "latex_pdf"
    # Rechecking a graph against a different version must revoke old source anchors.
    previous = {m["object_id"]: m for m in graph.source_evidence.get("matches", [])}
    for obj in graph.objects:
        if prev := previous.get(obj.object_id):
            if obj.metadata.pop("tex_source", None):
                obj.source_char_span = None
                if obj.formula_tree:
                    obj.formula_tree.pop("source_comparison", None)
                    obj.formula_tree = obj.formula_tree or None
            for reason in prev.get("added_conflicts", []):
                if reason in obj.conflict_evidence:
                    obj.conflict_evidence.remove(reason)
            if prev.get("added_review_reason") == obj.review_reason:
                obj.review_reason = None
    evidence = graph.source_evidence = {
        "identity": identity.model_dump(), "pdf_sha256": graph.identity.artifact_sha256,
        "entrypoint": entry.name, "source_sha256": hashes[entry.name], "file_hashes": hashes,
        "reachable_files": list(dict.fromkeys(project.occurrences)), "edges": project.edges,
        "occurrences": project.occurrences, "citations": project.citations,
        "diagnostics": project.issues + project.result.warnings,
        "status": "EVIDENCE_CONFLICT" if conflict else "MEASURED" if consistent else "EXTRACTION_FAILED",
        "version_alignment": "consistent" if consistent else "conflict" if conflict else "unverified",
        "method": "static_source_pdf_cross_check", "bookmark_checks": bookmarks,
        "link_checks": links, "matches": [],
        "unmatched": [dict(file=u.file, span=u.span, role=u.role) for u in misses],
        "unmatched_pdf": extra, "unverified_math": unverified,
    }
    for unit, obj, issues, comparison in pairs:
        anchor = dict(file=unit.file, source_sha256=hashes[unit.file], source_char_span=unit.span,
                      occurrence=unit.occurrence, labels=unit.labels)
        receipt = dict(**anchor, object_id=obj.object_id, page=obj.page, role=unit.role,
                       bbox=obj.bbox, href=obj.anchor().href, conflicts=issues, math_check=comparison,
                       status="EVIDENCE_CONFLICT" if issues else
                       "EXTRACTION_FAILED" if obj.object_id in unverified else "MEASURED")
        evidence["matches"].append(receipt)
        if issues:
            added = [i for i in dict.fromkeys(issues) if i not in obj.conflict_evidence]
            obj.conflict_evidence.extend(added)
            receipt["added_conflicts"] = added
            if not obj.review_reason:
                receipt["added_review_reason"] = obj.review_reason = ", ".join(issues)
        if consistent:
            obj.source_char_span = unit.span
            obj.metadata["tex_source"] = anchor
            if comparison:
                obj.formula_tree = {**(obj.formula_tree or {}), "source_comparison": comparison}
    graph.measurements["source_alignment"] = FieldMeasurement(
        status=evidence["status"], value="consistent" if consistent else None,
        reason=None if consistent else "Source and PDF version agreement was not established",
        anchors=[o.anchor(graph.identity.artifact_sha256) for _, o, issues, _ in pairs
                 if issues or consistent],
    )
