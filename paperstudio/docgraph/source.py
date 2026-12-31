"""Static, read-only TeX to PDF cross-check. Never run a project or repair PDF text."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher
from pathlib import Path

from paperstudio.ingest import latex
from paperstudio.ingest.pdf_locator import strip_latex_for_pdf_match

from .models import DocumentGraph, DocumentObject, FieldMeasurement, WorkVersionIdentity
from .tex_projection import (
    CITE, REF, TAG, Reading, StaticMacros, accent_reading, compare_forms, pdf_reading, tex_reading,
)


@dataclass
class _Unit:
    role: str
    text: str
    file: str
    occurrence: int
    span: tuple[int, int]
    kind: str = ""
    labels: list[str] = field(default_factory=list)
    expanded: str = ""
    macro_definitions: list[int] = field(default_factory=list)
    uncertain: list[str] = field(default_factory=list)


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
        self.macros = StaticMacros()
        self.switches = {"iftrue": True, "iffalse": False}
        self.branches: list[dict] = []
        self.environment = ""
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
            if not self.in_document and role == "body":
                return
            expanded, used, uncertain = self.macros.expand(part)
            if self.in_document:
                self.citations.extend(_keys(expanded, "cite"))
            if role == "body" and self.floats:
                return
            if role == "body" and self.abstract:
                role = "abstract"
            if role == "body" and self.environment:
                kind, self.environment = self.environment, ""
            if not expanded.strip():
                return
            if uncertain:
                self.issues.extend(f"{file.path}: {reason}" for reason in uncertain)
            self.units.append(_Unit(role, part, file.path, occurrence, (left, right), kind,
                                    _keys(expanded, "label"), expanded, used, uncertain))

        while token := latex._TOKEN.search(text, pos):
            pos = token.end()
            cmd = (token[1] or "").rstrip("*")
            if token[0].isspace() or cmd == "par":
                record(start, token.start(), "body")
            elif cmd in latex._MACROS:
                record(start, token.start(), "body")
                end = latex._macro_end(text, pos, cmd)
                self.macros.define(text, pos, end, cmd, dict(file=file.path, occurrence=occurrence,
                                                             span=(token.start(), end)))
                pos = end
            elif cmd == "newif" and (switch := latex._NEW_IF.match(text, pos)):
                record(start, token.start(), "body")
                self.conditionals.add(switch[1])
                self.switches[switch[1]] = False
                pos = switch.end()
            elif ((setter := re.fullmatch(r"(.+?)(true|false)", cmd)) and
                  "if" + setter[1] in self.switches):
                record(start, token.start(), "body")
                self.switches["if" + setter[1]] = setter[2] == "true"
            elif cmd in self.conditionals:
                record(start, token.start(), "body")
                bounds = latex._conditional_bounds(text, pos, cmd, self.conditionals)
                if not bounds:
                    self.issues.append(f"{file.path}: unclosed conditional {cmd}")
                    return
                otherwise, close = bounds
                active = self.switches.get(cmd)
                if cmd == "ifdefined" and (operand := latex._OPERAND.match(text, pos)):
                    name = operand[0].strip().removeprefix("\\")
                    if name in self.macros.commands or name in self.switches:
                        active = True
                        pos = operand.end()
                if cmd == "ifnum" and (test := re.compile(
                        r"\s*([+-]?\d{1,10})\s*([<=>])\s*([+-]?\d{1,10})(?!\d)").match(text, pos)):
                    a, b = int(test[1]), int(test[3])
                    active = {"<": a < b, "=": a == b, ">": a > b}[test[2]]
                    pos = test.end()
                self.branches.append(dict(file=file.path, occurrence=occurrence, command=cmd,
                                          span=(token.start(), close.end()), active=active,
                                          selected_span=(
                                              (pos, otherwise.start() if otherwise else close.start())
                                              if active else (otherwise.end(), close.start())
                                              if active is False and otherwise else None)))
                if active is True:
                    if otherwise:
                        skip_else[otherwise.start()] = close.end()
                elif active is False:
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
            elif cmd in self.macros.commands:
                # Do not visit dependencies or conditional branches inside the
                # unevaluated arguments of a printing macro.
                try:
                    _, pos = self.macros.arguments(text, pos, cmd)
                except ValueError as exc:
                    self.issues.append(f"{file.path}: {exc}")
                continue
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
                elif name in {"theorem", "proposition", "definition", "lemma", "corollary",
                              "remark", "example", "proof"}:
                    self.environment = name if cmd == "begin" else ""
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


def _display(obj: DocumentObject, raw: str) -> str:
    # Retain physical lines for discretionary hyphenation and script recovery.
    if recovery := obj.metadata.get("folio_recovery"):
        prefix = recovery["heading"]["prefix"]
        raw = raw.removeprefix(prefix)
    if obj.role == "heading":
        return _NUMBER.sub("", raw)
    if obj.role == "caption":
        return _CAPTION.sub("", raw)
    if obj.role == "equation":
        return re.sub(r"\s*\((?:[A-Z]\.)?\d+(?:\.\d+)*[a-z]?\)\s*$", "", raw)
    if obj.role == "abstract":
        return re.sub(r"^Abstract\b\s*[:.]?\s*", "", raw, flags=re.I)
    return raw


def _printed(obj: DocumentObject) -> str:
    return _display(obj, obj.raw_text)


def _signature(text: str) -> str:
    """Bookmark comparison is separate from the glyph and structure checks."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


@dataclass
class _Match:
    units: list[_Unit]
    objects: list[DocumentObject]
    method: str
    operations: list[str]
    issues: list[str]
    unverified: list[str]
    comparison: dict | None


def _spatial_accent(graph, units, objects, pdf):
    """Check scope only for a complete, independently located display."""
    if len(units) != 1 or len(objects) != 1 or units[0].role != "equation":
        return None
    obj = objects[0]
    if obj.page > len(graph.pages):
        return None
    regions = graph.pages[obj.page - 1].get("math_regions") or []
    indices = obj.metadata.get("math_region_indices") or []
    active = [(i, regions[i]) for i in indices if isinstance(i, int) and 0 <= i < len(regions)]
    tex = units[0].expanded
    if not any(re.search(r"\\(?:overline|bar|hat|widehat)\b", text)
               for text in [tex, *(r.get("latex", "") for _, r in active)]):
        return None
    if len(active) != 1 or active[0][1].get("object_ids") != [obj.object_id]:
        return {"status": "EXTRACTION_FAILED", "reason": "ambiguous_accent_region"}
    index, region = active[0]
    observed = region.get("latex", "")
    check = dict(region_index=index, status="EXTRACTION_FAILED", reason="unverified_accent_scope")
    if region.get("review_reasons") or not region.get("tree") or not region.get("evidence"):
        return check
    left, right = accent_reading(tex, _KEYS), accent_reading(observed, _KEYS)
    if left.uncertain or right.uncertain:
        return check
    # Reject stale/cropped regions or content drift. Only the accent can differ.
    def bare(text):
        return re.sub(r"\\(?:overline|bar|hat|widehat)\b", "", text)
    visible = tex_reading(bare(observed), _KEYS)
    if visible.text != tex_reading(bare(tex), _KEYS).text or visible.key != pdf[0].key:
        return check
    return dict(region_index=index, status="MEASURED" if left.text == right.text else "EVIDENCE_CONFLICT")


def _compare(graph, units, objects, source, pdf, bound):
    """A locator can nominate a region, never certify its content or a conflict."""
    from .math_check import check_math_integrity

    expected = "".join(r.text for r in source)
    observed = _join_pdf(pdf)
    left, right = compare_forms(expected, observed)
    steps = {op for r in source + pdf for op in r.operations}
    unsure = {reason for r in source + pdf for reason in r.uncertain}
    for unit in units:
        unsure.update(unit.uncertain)
        if unit.macro_definitions:
            steps.add("macro_expansion")
    issues, comparison = [], None
    math = any(u.role == "equation" or re.search(r"\$|\\(?:\(|sqrt)|[_^]", _KEYS.sub("", u.expanded))
               for u in units)
    if math:
        comparison = check_math_integrity(left, right)
        comparison["input"] = "projected_printed_forms"
        if spatial := _spatial_accent(graph, units, objects, pdf):
            comparison["spatial_accent"] = spatial
            steps.add("spatial_accent_scope")
            if spatial["status"] == "EXTRACTION_FAILED":
                unsure.add(spatial["reason"])
            else:
                unsure.difference_update("unsupported_command:" + cmd
                                         for cmd in ("overline", "bar", "hat", "widehat"))
                if spatial["status"] == "EVIDENCE_CONFLICT":
                    issues.append("spatial_accent_mismatch")
                    comparison["status"] = "EVIDENCE_CONFLICT"
                    comparison["conflicts"].append("spatial_accent_mismatch")
    method = "exact_projection" if left == right else "bound_slot" if bound else "nearby_text"
    if "spatial_accent_scope" in steps:
        method = "spatial_accent_scope"
    if any(left.count(slot) != right.count(slot) for slot in (REF, CITE, TAG)):
        unsure.add("unresolved_printed_label")
    if "↦→" in right and right.replace("↦→", "↦") == left:
        unsure.add("composite_operator_unverified")
    if (not math and left == right and "environment_title" not in steps
            and not any(slot in left for slot in (REF, CITE, TAG))):
        # Compaction helps locate fragments but cannot validate merged words
        # or digits (e.g. "not able" and "notable").
        raw = "\n".join(_printed(o) for o in objects)
        body = strip_latex_for_pdf_match(" ".join(u.expanded for u in units))
        unwrapped = re.sub(r"(?<=[^\W\d_])[-‐\xad]\s*\n\s*(?=[^\W\d_])", "", raw)
        def words(text):
            return re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", re.sub("[-‐–—\xad]", "", text)))
        if words(body) != words(unwrapped):
            unsure.add("word_boundary_unverified")
    if left != right and not unsure:
        def flat(x):
            return re.sub(r"[_^{}]", "", x)
        if "span_baselines" in steps and re.search(r"[_^]\{[^{}]*[_^]\{", left):
            unsure.add("nested_script_geometry_unverified")
        elif math and flat(left) == flat(right) and len(re.findall("[_^]", left)) > len(re.findall("[_^]", right)):
            unsure.add("script_baseline_unverified")
        elif math and comparison and not (comparison["conflicts"] or comparison["unverified"]) and (
                "^" in left or "_" in left):
            # The math parser also recognizes equivalent x_i^2 and x^2_i.
            method = "script_bindings"
        else:
            edits = [op for op in SequenceMatcher(None, left, right, autojunk=False).get_opcodes()
                     if op[0] != "equal"] if max(len(left), len(right)) < 4096 else []
            # Avoid interpreting reflowed fragments, uncertain geometry or
            # multiple disjoint edits as a trustworthy version contradiction.
            partial = (min(len(left), len(right)) < 0.85 * max(len(left), len(right))
                       or len(edits) > 3)
            if not bound and (partial or not edits):
                unsure.add("incomplete_or_reordered_text")
            elif (not bound and "span_baselines" in steps and ("^" in left or "_" in left)
                  and flat(left) != flat(right) and len(edits) > 1):
                unsure.add("complex_math_layout")
            else:
                issues.append("source_text_mismatch")
                if comparison:
                    issues.extend(comparison["conflicts"])
    if comparison:
        if unsure:
            comparison["projection_unverified"] = sorted(unsure)
            comparison["parser_status"] = comparison["status"]
            comparison["status"] = "EXTRACTION_FAILED"
        else:
            issues.extend(i for i in comparison["conflicts"] if i not in issues)
            unsure.update(comparison["unverified"])
    return _Match(units, objects, method, sorted(steps), issues, sorted(unsure), comparison)


def _join_pdf(readings):
    text = "\n".join(r.text for r in readings)
    return re.sub(r"(?<=[^\W\d_])-\n(?=[^\W\d_])", "\ue008", text).replace("\n", "")


def _shingles(text):
    return {text[i:i+5] for i in range(len(text)-4)} if len(text) > 5 else {text}


def _spatial_display(graph, objects, by_id, pdf, projected):
    """Join detached math symbols only with a complete geometric witness.

    Require independent agreement of the layout glyph inventory, the geometric
    expression (including attachments), and the projected source. The inventory
    alone is insensitive to order and cannot certify equality.
    """
    if (len(projected) != 1 or projected[0].uncertain or objects[0].role != "equation"
            or objects[0].page > len(graph.pages) or objects[-1].page != objects[0].page):
        return None
    indices = objects[0].metadata.get("math_region_indices") or []
    regions = graph.pages[objects[0].page - 1].get("math_regions") or []
    if len(indices) != 1 or not isinstance(indices[0], int) or not 0 <= indices[0] < len(regions):
        return None
    region = regions[indices[0]]
    ids = region.get("object_ids") or []
    if (region.get("review_reasons") or not region.get("evidence") or not region.get("tree")
            or not ids or len(ids) > 8 or len(set(ids)) != len(ids)
            or any(i not in pdf or by_id[i].metadata.get("math_region_indices") != indices
                   or by_id[i].page != objects[0].page for i in ids)):
        return None
    members = [by_id[i] for i in ids]
    if [o for o in members if o.role == "equation"] != objects:
        return None
    extras = [o for o in members if o.role != "equation"]
    if any(o.role != "body" or not re.fullmatch(r"[√∫∑∏∮∬∭]", pdf[o.object_id].text) for o in extras):
        return None
    # A set-difference glyph can be encoded as an ASCII reverse solidus.
    latex = region.get("latex", "")
    if not extras and r"\backslash" not in latex:
        return None
    spatial = tex_reading(re.sub(r"\\backslash\b", "∖", latex), _KEYS)
    raw = _join_pdf([pdf[i] for i in ids]).replace("\\", "∖")
    if spatial.uncertain or spatial.text != projected[0].text or Counter(raw) != Counter(spatial.text):
        return None
    return members, [Reading(spatial.text, operations=("spatial_display",))], indices[0]


def _align(project: _Project, graph: DocumentGraph):
    """Index candidate starts, then compare bounded contiguous regions in both views.

    Five-character overlaps are for localization only. A missing or ambiguous
    location remains unmatched. Counts are kept per PDF object, with all source
    spans and all object IDs attached to every group receipt.
    """
    src = {id(u): tex_reading(u.expanded, _KEYS, u.kind) for u in project.units}
    pdf = {o.object_id: pdf_reading(o.raw_text, lambda s: _display(o, s), o.metadata.get("spans"))
           for o in graph.objects if o.role in {"body", "abstract", "title", "heading", "equation", "caption"}}
    units = [u for u in project.units if src[id(u)].text or src[id(u)].uncertain or u.uncertain]
    grouped = defaultdict(list)
    for obj in graph.objects:
        if obj.object_id in pdf and pdf[obj.object_id].key:
            grouped[obj.role].append(obj)
    heading_keys = {pdf[o.object_id].key for o in grouped["heading"]}
    roles = ["body" if u.kind in {"paragraph", "subparagraph"} and src[id(u)].key not in heading_keys
             else u.role for u in units]
    counts = Counter(roles)
    order = {o.object_id: i for i, o in enumerate(graph.objects)}
    by_id = {o.object_id: o for o in graph.objects}
    breakers = [0]
    for o in graph.objects:
        breakers.append(breakers[-1] + int(o.role in {"heading", "title", "equation", "abstract"}))
    inverted = defaultdict(list)
    keys = {oid: r.key for oid, r in pdf.items()}
    for role, group in grouped.items():
        for i, obj in enumerate(group):
            for shingle in _shingles(keys[obj.object_id]):
                inverted[role, shingle].append(i)

    proposals = []
    ordinal = Counter()
    for first, unit in enumerate(units):
        role = roles[first]
        candidates = grouped[role]
        slot = []
        if role == "caption" and unit.kind != "caption":
            ordinal[unit.kind] += 1
            for i, obj in enumerate(candidates):
                prefix = _CAPTION.match(obj.raw_text)
                kind = obj.metadata.get("kind") or (prefix[1].lower() if prefix else "")
                number = obj.metadata.get("number") or (prefix[2] if prefix else "")
                if kind and unit.kind.startswith(kind.rstrip(".")) and str(number) == str(ordinal[unit.kind]):
                    slot.append(i)
        bound = len(slot) == 1 or (counts[role] == len(candidates) == 1)
        needle = src[id(unit)].key
        if not needle or not candidates:
            continue
        hits = Counter()
        for gram in _shingles(needle[:96]):
            hits.update(inverted.get((role, gram), ()))
        starts = slot or ([0] if bound else sorted(hits, key=lambda i: (-hits[i], i))[:8])
        if len(needle) < 12 and not slot:
            starts = [i for i, o in enumerate(candidates) if keys[o.object_id].startswith(needle)
                      or needle.startswith(keys[o.object_id])]
            if bound:
                starts = [0]
        multiline = role in {"body", "abstract", "equation"}
        for width in range(1, (4 if multiline else 1) + 1):
            segment = units[first:first+width]
            if len(segment) != width or roles[first + width - 1] != role:
                break
            projected = [src[id(u)] for u in segment]
            expected = "".join(r.key for r in projected)
            query = _shingles(expected)
            locations = []
            for start in starts:
                observed = ""
                for last in range(start, min(len(candidates), start + (6 if multiline else 1))):
                    obj = candidates[last]
                    if last > start:
                        prev = candidates[last - 1]
                        if (obj.page - prev.page not in (0, 1) or
                                breakers[order[obj.object_id]] != breakers[order[prev.object_id] + 1]):
                            break
                    observed += keys[obj.object_id]
                    if not bound and len(observed) > len(expected) * 1.6:
                        break
                    if not bound and len(observed) < len(expected) * 0.6:
                        continue
                    exact = expected == observed
                    score = 1.0
                    if not exact:
                        grams = _shingles(observed)
                        score = 2 * len(query & grams) / (len(query) + len(grams))
                    if not bound and score < (0.70 if width == 1 else 0.88) and len(expected) > 24:
                        continue
                    region = candidates[start:last+1]
                    readings = [pdf[o.object_id] for o in region]
                    if not exact:
                        a, b = compare_forms("".join(r.text for r in projected), _join_pdf(readings))
                        if a == b:
                            score = 1.0
                        elif not bound and score < .70:
                            continue
                    locations.append((score, region, readings))
            locations.sort(key=lambda item: item[0], reverse=True)
            if not locations:
                continue
            score, region, readings = locations[0]
            if len(locations) > 1 and (score == locations[1][0] or
                                        (score < 1 and score - locations[1][0] < .025)):
                continue
            if width > 1 and score < 1 and not any(u.kind == "paragraph" for u in segment):
                continue
            proposals.append((score, first, segment, region, projected, readings, bound))

    # Prefer the smallest exact anchor. A broad fuzzy region cannot consume it.
    proposals.sort(key=lambda p: (-p[0], len(p[2]) + len(p[3])))
    assigned, used, pairs = set(), set(), []
    for _, first, segment, region, projected, readings, bound in proposals:
        if any(id(u) in assigned for u in segment) or any(o.object_id in used for o in region):
            continue
        spatial = _spatial_display(graph, region, by_id, pdf, projected)
        if spatial and not any(o.object_id in used for o in spatial[0]):
            region, readings, index = spatial
        match = _compare(graph, segment, region, projected, readings, bound)
        if "spatial_display" in match.operations:
            match.comparison["region_index"] = index
            match.method = "spatial_display"
        assigned.update(id(u) for u in segment)
        used.update(o.object_id for o in region)
        pairs.append((first, match))
    last_heading = last_body = -1
    result = []
    for _, match in sorted(pairs, key=lambda p: p[0]):
        if match.objects[0].role == "heading":
            rank = order[match.objects[0].object_id]
            if rank < last_heading:
                match.issues.append("heading_order_mismatch")
            last_heading = rank
        elif match.objects[0].role == "body":
            rank = order[match.objects[0].object_id]
            if rank < last_body:
                match.unverified.append("body_order_unverified")
            last_body = rank
        result.append(match)
    return result, [u for u in units if id(u) not in assigned]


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
    groups, misses = _align(project, graph)
    by_object = {o.object_id: group for group in groups for o in group.objects}
    pairs = []
    for group in groups:
        combined = replace(group.units[0], text=" ".join(u.expanded for u in group.units),
                           role=group.objects[0].role,
                           labels=[label for u in group.units for label in u.labels])
        for obj in group.objects:
            pairs.append((combined, obj, group.issues, group.comparison))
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
    unresolved = [oid for oid, group in by_object.items() if group.unverified]
    unverified = [oid for oid in unresolved if by_object[oid].comparison]
    consistent = not (conflict or project.issues or project.result.warnings or graph.pending_review
                      or misses or extra or unresolved) and substantive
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
        "macro_definitions": [dict(**record, source_sha256=hashes[record["file"]])
                              for record in project.macros.definitions],
        "conditional_checks": project.branches,
        "diagnostics": project.issues + project.result.warnings,
        "status": "EVIDENCE_CONFLICT" if conflict else "MEASURED" if consistent else "EXTRACTION_FAILED",
        "version_alignment": "consistent" if consistent else "conflict" if conflict else "unverified",
        "method": "static_source_pdf_cross_check", "bookmark_checks": bookmarks,
        "link_checks": links, "matches": [],
        "unmatched": [dict(file=u.file, span=u.span, role=u.role, occurrence=u.occurrence,
                           source_sha256=hashes[u.file]) for u in misses],
        "unmatched_pdf": extra, "unverified_math": unverified,
    }
    for unit, obj, issues, comparison in pairs:
        group = by_object[obj.object_id]
        sources = [dict(file=u.file, source_sha256=hashes[u.file], source_char_span=u.span,
                        occurrence=u.occurrence, labels=u.labels, role=u.role,
                        macro_definitions=u.macro_definitions) for u in group.units]
        anchor = dict(file=unit.file, source_sha256=hashes[unit.file], source_char_span=unit.span,
                      occurrence=unit.occurrence, labels=unit.labels, source_spans=sources,
                      object_ids=[o.object_id for o in group.objects])
        receipt = dict(**anchor, object_id=obj.object_id, page=obj.page, role=obj.role,
                       bbox=obj.bbox, href=obj.anchor().href, conflicts=issues, math_check=comparison,
                       method=group.method, operations=group.operations, unverified=group.unverified,
                       status="EVIDENCE_CONFLICT" if issues else
                       "EXTRACTION_FAILED" if group.unverified else "MEASURED")
        evidence["matches"].append(receipt)
        if issues:
            added = [i for i in dict.fromkeys(issues) if i not in obj.conflict_evidence]
            obj.conflict_evidence.extend(added)
            receipt["added_conflicts"] = added
            if not obj.review_reason:
                receipt["added_review_reason"] = obj.review_reason = ", ".join(issues)
        if consistent:
            # Only one file-local interval can be represented by this legacy field.
            obj.source_char_span = unit.span if len(sources) == 1 else None
            obj.metadata["tex_source"] = anchor
            if comparison:
                obj.formula_tree = {**(obj.formula_tree or {}), "source_comparison": comparison}
    graph.measurements["source_alignment"] = FieldMeasurement(
        status=evidence["status"], value="consistent" if consistent else None,
        reason=None if consistent else "Source and PDF version agreement was not established",
        anchors=[o.anchor(graph.identity.artifact_sha256) for _, o, issues, _ in pairs
                 if issues or consistent],
    )
