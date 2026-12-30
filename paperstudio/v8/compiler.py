"""Compile an authorized exposition plan in immutable source coordinates.

Gate 1 is supplied by the caller, never inferred from a plan. Its allow-lists
are allowed_operations, source_atom_ids and destination_anchor_ids (original
node IDs), source_anchors and destination_anchors (trusted Anchor objects or
their JSON forms), and occurrence_ids (required for every use of shared files).
Plan-local atom names can address subspans but cannot grant access to them.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256

from pydantic import Field

from paperstudio.ingest.common import SourceMap
from paperstudio.ingest.latex import (
    _MACROS, _OPAQUE, _args_end, _conditional_bounds, _group, _macro_end, _mask,
)
from paperstudio.models import (
    AlignmentEdge, Anchor, ExpositionPlan, OutputBlock, PatchOp, PatchSet,
    ProjectState, Proposal, Schema, StructuralNode,
)
from paperstudio.patch.engine import PatchError, apply_patches, apply_reverse, validate_span


class CompilationError(Schema):
    code: str
    message: str
    block_id: str | None = None


class CompiledPlanResult(Schema):
    success: bool
    patch_set: PatchSet
    plan: ExpositionPlan | None = None
    alignment_edges: list[AlignmentEdge] = Field(default_factory=list)
    errors: list[CompilationError] = Field(default_factory=list)
    merged: dict[str, bytes] = Field(default_factory=dict)

    @property
    def ops(self) -> list[PatchOp]:
        return self.patch_set.ops


_RETAIN = {"KEEP", "RETAIN_PROTECTED_SOURCE"}
_MOVES = {"MOVE_EXACT", "MOVE_BLOCK", "MOVE_SECTION_SUBTREE"}
_INSERT = _MOVES | {"PREVIEW_EXISTING_RESULT", "INSERT_VERIFIED_BRIDGE"}
_HEADINGS = {"heading", "section"}
_PROTECTED = {
    "theorem", "lemma", "proposition", "corollary", "definition", "assumption", "proof",
    "equation", "figure", "table", "algorithm", "code", "comment",
}
_CONTROL = re.compile(r"\\(?:[A-Za-z@]+\*?|[\s\S])|%[^\r\n]*|\$\$?|[{}\\]")
_GROUP = re.compile(r"\\(begingroup|endgroup|bgroup|egroup)(?![A-Za-z@])")
_PARAGRAPH = re.compile(r"(?>\r\n?|\n)(?:[ \t]*(?>\r\n?|\n))+")


@dataclass(frozen=True)
class _Island:
    start: int
    end: int
    barrier: bool = False


def _islands(text: str) -> list[_Island]:
    """Conservative nonexpanding lexer. Unclosed constructs own the remainder."""
    masked = _OPAQUE.sub(_mask, text)
    conditionals = set(re.findall(r"\\(if[A-Za-z@]*)", masked)) - {
        "iff", "ifthenelse", "ifdef", "ifstrempty",
    }
    result = []
    pos = 0
    while token := _CONTROL.search(text, pos):
        start, pos = token.span()
        raw = token[0]
        cmd = raw[1:].rstrip("*")
        barrier = False
        if raw in ("$", "$$", r"\(", r"\["):
            end = {r"\(": r"\)", r"\[": r"\]"}.get(raw, raw)
            closer = re.compile(r"\\[^\r\n]|" + re.escape(end))
            pos = next((m.end() for m in closer.finditer(masked, pos) if m[0] == end), len(text))
        elif raw == "{":
            group = _group(masked, start)
            pos = group[1] if group else len(text)
            barrier = True
        elif raw.startswith("%") or raw == "}":
            pass
        elif cmd == "verb":
            opaque = _OPAQUE.match(text, start)
            pos = opaque.end() if opaque else len(text)
        elif cmd in _MACROS:
            pos, barrier = _macro_end(masked, pos, cmd), True
        elif cmd in {"let", "futurelet", "catcode"}:
            # Primitive assignments have no balanced argument boundary.
            newline = re.compile(r"[\r\n]").search(text, pos)
            pos, barrier = newline.start() if newline else len(text), True
        elif cmd == "newif":
            declaration = re.compile(r"\s*\\if[A-Za-z@]+").match(masked, pos)
            pos, barrier = declaration.end() if declaration else len(text), True
        elif cmd in conditionals:
            bounds = _conditional_bounds(masked, pos, cmd, conditionals)
            pos, barrier = bounds[1].end() if bounds else len(text), True
        elif cmd in {"begingroup", "bgroup"}:
            depth = 1
            for other in _GROUP.finditer(masked, pos):
                depth += 1 if other[1] in {"begingroup", "bgroup"} else -1
                if depth == 0:
                    pos = other.end()
                    break
            else:
                pos = len(text)
            barrier = True
        elif cmd in {"begin", "end"} and (env := _group(masked, pos)):
            name, pos = env
            barrier = name == "document"
            if cmd == "begin" and name not in {"document", "abstract"}:
                pairs = re.compile(r"\\(begin|end)\s*\{" + re.escape(name) + r"\}")
                depth = 1
                for other in pairs.finditer(masked, pos):
                    depth += 1 if other[1] == "begin" else -1
                    if depth == 0:
                        pos = other.end()
                        break
                else:
                    pos = len(text)
        elif cmd.isalpha():
            pos = _args_end(masked, pos)
            barrier = (cmd.endswith(("DocumentCommand", "DocumentEnvironment"))
                       or cmd in {"input", "include", "makeatletter", "makeatother",
                                  "endgroup", "egroup", "global"})
        result.append(_Island(start, pos, barrier))
    return result


def _contains(outer: Anchor, inner: Anchor) -> bool:
    return (outer.source_file_id == inner.source_file_id
            and outer.char_start <= inner.char_start <= inner.char_end <= outer.char_end
            and (not outer.occurrence_id or not inner.occurrence_id
                 or outer.occurrence_id == inner.occurrence_id))


def _parts(text: str):
    start = 0
    for match in _PARAGRAPH.finditer(text):
        if text[start:match.start()].strip():
            yield start, match.start()
        start = match.end()
    if text[start:].strip():
        yield start, len(text)


@dataclass
class _Fragment:
    block: OutputBlock
    sources: list[Anchor]
    start: int
    end: int


@dataclass
class _Splice:
    anchor: Anchor
    text: str
    fragments: list[_Fragment]
    block_id: str


def _subtree(state: ProjectState, root: Anchor) -> list[StructuralNode]:
    """Resolve a heading and all descendants in expanded reading order."""
    index = next((i for i, node in enumerate(state.nodes) if node.id == root.node_id), None)
    if index is None or (heading := state.nodes[index]).type not in _HEADINGS or not (
        _contains(root, heading.anchor) and _contains(heading.anchor, root)
    ):
        raise PatchError("invalid_anchor", "A section operation requires a complete heading")
    result, parents = [heading], {heading.id}
    for node in state.nodes[index + 1:]:
        if (node.parent_id not in parents or node.metadata.get("command") in {
                "appendix", "printbibliography", "end",
        } or re.match(r"\\(?:end\s*\{document\}|bibliography\b)", node.text)):
            break
        parents.add(node.id)
        result.append(node)
    return result


def _destination(state: ProjectState, block: OutputBlock, target: Anchor) -> tuple[Anchor, bool]:
    """Return the physical boundary node and whether the splice follows it."""
    position = block.destination_position or block.position
    if position in {"BEFORE_SECTION", "AFTER_SECTION", "FIRST_CHILD", "LAST_CHILD"}:
        section = _subtree(state, target)
        if position in {"AFTER_SECTION", "LAST_CHILD"}:
            target = section[-1].anchor
        elif position == "FIRST_CHILD" and len(section) > 1:
            return section[1].anchor, False
    return target, position in {"after", "AFTER_NODE", "AFTER_SECTION", "FIRST_CHILD", "LAST_CHILD"}


def _move_span(state: ProjectState, source: SourceMap, heading: Anchor) -> tuple[Anchor, list[StructuralNode]]:
    nodes = _subtree(state, heading)
    if any(n.anchor.source_file_id != heading.source_file_id
           or n.anchor.occurrence_id != heading.occurrence_id for n in nodes):
        raise PatchError("macro_boundary", "A section spanning multiple include scopes cannot be spliced")
    if any(n.read_only for n in nodes):
        raise PatchError("protected_island", "A section includes read-only source")
    span = source.anchor(heading.source_file_id, heading.char_start, nodes[-1].anchor.char_end,
                         occurrence_id=heading.occurrence_id, node_id=heading.node_id)
    return span, nodes


class _Compiler:
    def __init__(self, state: ProjectState, originals: dict[str, bytes], plan: ExpositionPlan):
        self.state, self.originals, self.plan = state, originals, plan
        self.nodes = {n.id: n for n in state.nodes}
        self.files = {f.id: f for f in state.files}
        self.maps: dict[str, SourceMap] = {}
        self.islands: dict[str, list[_Island]] = {}
        self.by_file: dict[str, list[StructuralNode]] = defaultdict(list)
        self.occurrences = {f.id: set(f.occurrence_ids) for f in state.files}
        self.includes: dict[str, StructuralNode] = {}
        self.order = {n.id: i for i, n in enumerate(state.nodes)}
        for index, node in enumerate(state.nodes):
            a = node.anchor
            self.by_file[a.source_file_id].append(node)
            if a.occurrence_id:
                self.occurrences.setdefault(a.source_file_id, set()).add(a.occurrence_id)
                if index and (previous := state.nodes[index - 1]).metadata.get("include"):
                    if previous.anchor.source_file_id != a.source_file_id:
                        self.includes.setdefault(a.occurrence_id, previous)
        self.changes: list[_Splice] = []
        self.block_id = None

    def _map(self, fid: str) -> SourceMap:
        if fid not in self.files or fid not in self.originals:
            raise PatchError("invalid_anchor", f"Unknown file {fid}")
        if fid not in self.maps:
            source = self.maps[fid] = SourceMap(self.originals[fid])
            self.islands[fid] = _islands(source.text) if self.state.project.format == "latex" else []
        return self.maps[fid]

    def _resolve(self, value: str | Anchor) -> Anchor:
        if isinstance(value, str):
            if value in self.nodes:
                value = self.nodes[value].anchor
            elif value in self.plan.source_atoms:
                value = self.plan.source_atoms[value]
            else:
                raise PatchError("invalid_anchor", f"Unknown source atom {value}")
        validate_span(self._map(value.source_file_id), value)
        uses = self.occurrences[value.source_file_id]
        if value.occurrence_id and uses and value.occurrence_id not in uses:
            raise PatchError("invalid_anchor", f"Unknown occurrence {value.occurrence_id}")
        if value.node_id and (value.node_id not in self.nodes
                              or not _contains(self.nodes[value.node_id].anchor, value)):
            raise PatchError("invalid_anchor", f"Span escapes node {value.node_id}")
        return value

    def _scope(self, scope: dict) -> None:
        def ids(key: str) -> set[str]:
            values = scope.get(key, ())
            if not isinstance(values, (tuple, list, set, frozenset)) or not all(
                    isinstance(v, str) and v for v in values):
                raise PatchError("invalid_scope", f"Expected a list of IDs for {key}")
            return set(values)

        def grants(key: str, regions: str) -> list[Anchor]:
            allowed = ids(key)
            if not allowed <= self.nodes.keys():
                raise PatchError("invalid_scope", f"{key} must refer to original nodes")
            values = scope.get(regions, ())
            if not isinstance(values, (tuple, list)):
                raise PatchError("invalid_scope", f"Expected a list of anchors for {regions}")
            return [self._resolve(k) for k in sorted(allowed)] + [
                self._resolve(Anchor.model_validate(v)) for v in values
            ]

        if not isinstance(scope, dict) or scope.keys() - {
            "allowed_operations", "source_atom_ids", "destination_anchor_ids",
            "source_anchors", "destination_anchors", "occurrence_ids",
        }:
            raise PatchError("invalid_scope", "Unknown Gate 1 authorization fields")
        self.operations = ids("allowed_operations")
        self.granted_occurrences = ids("occurrence_ids")
        self.sources = grants("source_atom_ids", "source_anchors")
        self.destinations = grants("destination_anchor_ids", "destination_anchors")

    def _opaque(self, node: StructuralNode) -> bool:
        seen = set()
        while node:
            if node.read_only or node.type in _PROTECTED or node.id in seen:
                return True
            seen.add(node.id)
            node = self.nodes.get(node.parent_id)
        return False

    def _check_include_scope(self, occurrence: str):
        """An ordinary-looking child file may be included inside an opaque group."""
        visited = set()
        while occurrence in self.includes:
            include = self.includes[occurrence]
            if occurrence in visited:
                raise PatchError("shared_source", "Cyclic include ancestry")
            visited.add(occurrence)
            a = include.anchor
            self._map(a.source_file_id)
            if any(t.start < a.char_start < t.end for t in self.islands[a.source_file_id]):
                raise PatchError("protected_island", "Include occurs inside protected TeX")
            occurrence = a.occurrence_id

    def _authorize(self, a: Anchor, *, destination=False, editing=True, intact=False):
        grants = self.destinations if destination else self.sources
        role = "destination" if destination else "source"
        if not any(_contains(grant, a) for grant in grants):
            raise PatchError(f"unauthorized_{role}", f"No Gate 1 {role} grant for {a.node_id or a.source_file_id}")
        if not editing:
            return
        fid = a.source_file_id
        file = self.files[fid]
        if file.read_only or not file.encoding:
            raise PatchError("read_only", file.path)
        uses = self.occurrences[fid]
        if len(uses) > 1 and not uses <= self.granted_occurrences:
            raise PatchError("shared_source", f"All occurrences of {file.path} need approval")
        for occurrence in sorted(uses):
            self._check_include_scope(occurrence)
            if len(uses) > 1:
                local = a.model_copy(update={"occurrence_id": occurrence})
                if not any(_contains(grant, local) for grant in grants):
                    raise PatchError("shared_source", f"No {role} grant in occurrence {occurrence}")
        covered = set()
        for node in self.by_file[fid]:
            span = node.anchor
            if span.char_start <= a.char_start <= a.char_end <= span.char_end:
                covered.add(span.occurrence_id)
            if (span.char_start < a.char_end and a.char_start < span.char_end
                    or a.node_id == node.id) and self._opaque(node) and not (
                        intact and not node.read_only and _contains(a, span)
                    ):
                raise PatchError("protected_island", f"Protected {node.type} in {file.path}")
        if len(uses) > 1 and not uses <= covered:
            raise PatchError("shared_source", f"Opaque or unparsed occurrence of {file.path}")

    def _slice(self, a: Anchor, start: int, end: int) -> Anchor:
        span = self._map(a.source_file_id).anchor(a.source_file_id, start, end,
                                                 occurrence_id=a.occurrence_id, node_id=a.node_id)
        if start < end and a.pdf_page is not None and len(a.pdf_page_rects) <= 1:
            span.pdf_page = a.pdf_page
        return span

    def _text(self, a: Anchor) -> str:
        return self._map(a.source_file_id).text[a.char_start:a.char_end]

    def _check_islands(self, a: Anchor, replacement: str = "") -> None:
        if self.state.project.format != "latex":
            return
        raw = self._map(a.source_file_id).text
        protected = []
        for island in self.islands[a.source_file_id]:
            if island.start < a.char_end and a.char_start < island.end:
                if island.barrier or island.start < a.char_start or island.end > a.char_end:
                    raise PatchError("protected_island", "Edit crosses a protected TeX boundary")
                protected.append(raw[island.start:island.end])
        if protected != [replacement[i.start:i.end] for i in _islands(replacement)]:
            raise PatchError("protected_island", "An edit changes protected TeX tokens")

    def _check_move(self, a: Anchor, target: Anchor) -> None:
        if a.source_file_id != target.source_file_id:
            if any(len(self.occurrences[x.source_file_id]) > 1 for x in (a, target)):
                raise PatchError("shared_source", "Cross-file move changes occurrence multiplicity")
            if self.state.project.format != "latex":
                return
            if a.node_id not in self.order or target.node_id not in self.order:
                raise PatchError("macro_boundary", "Cross-file move needs known reading-order anchors")
            lo, hi = sorted((self.order[a.node_id], self.order[target.node_id]))
            for i in range(lo, hi + 1):
                node = self.state.nodes[i]
                span = node.anchor
                self._map(span.source_file_id)
                if node.metadata.get("include"):
                    if i + 1 <= hi and self.includes.get(
                            self.state.nodes[i + 1].anchor.occurrence_id) is node:
                        continue
                    raise PatchError("macro_boundary", "Move crosses an unresolved include")
                if any(t.barrier and t.start < span.char_end and span.char_start < t.end
                       for t in self.islands[span.source_file_id]):
                    raise PatchError("macro_boundary", "Move crosses a TeX scope in reading order")
            return
        if a.char_start <= target.char_start <= a.char_end:
            raise PatchError("patch_conflict", "Move destination intersects its source")
        lo, hi = sorted((a.char_start, target.char_start))
        if any(t.barrier and lo <= t.start < hi for t in self.islands[a.source_file_id]):
            raise PatchError("macro_boundary", "Move crosses a macro, group or input boundary")

    def _normalize(self, fid: str, text: str) -> str:
        data = self.originals[fid]
        if b"\r\n" in data and data.count(b"\n") == data.count(b"\r\n"):
            return re.sub(r"(?<!\r)\n", "\r\n", text)
        return text

    def _add(self, block: OutputBlock, a: Anchor, text: str, fragments: list[_Fragment]):
        self.changes.append(_Splice(a, text, fragments, block.block_id))

    def _section_boundary(self, block, members, target, boundary, after):
        """An intact heading may not take over another section's prose."""
        node = self.nodes.get(boundary.node_id)
        if not node or not _contains(boundary, node.anchor):
            raise PatchError("invalid_anchor", "Place a section at a complete node boundary")
        moved = {n.id for n in members}
        if node.id in moved:
            raise PatchError("patch_conflict", "A section cannot move into itself")
        position = self.order[node.id] + int(after)
        level = members[0].metadata.get("level", 0)
        for n in self.state.nodes[position:]:
            if n.id in moved or n.type in {"comment", "other"}:
                continue
            if n.type not in _HEADINGS or n.metadata.get("level", 0) > level:
                raise PatchError("relocation_boundary", "The heading would capture an unrelated descendant")
            break
        if (block.destination_position or block.position) in {"FIRST_CHILD", "LAST_CHILD"}:
            parent = next((n.id for n in reversed(self.state.nodes[:position])
                           if n.id not in moved and n.type in _HEADINGS and n.metadata.get("level", 0) < level), None)
            if parent != target.node_id:
                raise PatchError("relocation_boundary", "The heading level is incompatible with its parent")

    def _insert(self, block: OutputBlock, sources: list[Anchor]):
        if block.destination_anchor is None:
            raise PatchError("invalid_block", "An insertion needs a destination")
        target = self._resolve(block.destination_anchor)
        self._authorize(target, destination=True, intact=block.operation in _MOVES)
        boundary, after = _destination(self.state, block, target)
        if boundary.source_file_id != target.source_file_id:
            # A heading grant cannot authorize editing a different physical file.
            self._authorize(boundary, destination=True)
        offset = boundary.char_end if after else boundary.char_start
        point = self._slice(boundary, offset, offset)
        fid = point.source_file_id
        sep = self._normalize(fid, "\n\n")
        if block.operation in _MOVES:
            members = None
            if block.operation == "MOVE_SECTION_SUBTREE":
                if len(sources) != 1:
                    raise PatchError("invalid_block", "Move one section subtree per block")
                root = sources[0]
                span, members = _move_span(self.state, self._map(root.source_file_id), root)
                self._section_boundary(block, members, target, boundary, after)
                sources = [span]
            elif block.operation == "MOVE_BLOCK":
                for a in sources:
                    node = self.nodes.get(a.node_id)
                    if not node or node.type in _HEADINGS or not _contains(a, node.anchor):
                        raise PatchError("invalid_block", "MOVE_BLOCK requires complete non-heading nodes")
            elif any(a.node_id in self.nodes and self.nodes[a.node_id].type in _HEADINGS for a in sources):
                raise PatchError("invalid_block", "Headings require MOVE_SECTION_SUBTREE")
            texts = [self._text(a) for a in sources]
            body = sep.join(texts)
            if block.generated_prose not in (None, body) or self._normalize(fid, body) != body:
                raise PatchError("invalid_block", "Moves must preserve the original bytes")
            fragments = []
            pos = 0
            for a, text in zip(sources, texts):
                self._check_move(a, point)
                self._check_islands(a, text)
                self._add(block, a, "", [])
                for anchor in ([n.anchor for n in members] if members else [a]):
                    start = pos + anchor.char_start - a.char_start
                    fragments.append(_Fragment(block, [anchor], start, start + anchor.char_end - anchor.char_start))
                pos += len(text) + len(sep)
            self._check_islands(point)
        else:
            if not block.evidence_ids and not block.claim_ids:
                raise PatchError("invalid_block", "A preview or bridge needs provenance")
            body = self._normalize(fid, block.generated_prose or "")
            if not body.strip():
                raise PatchError("invalid_block", "Missing preview or bridge prose")
            fragments = [_Fragment(block, sources, i, j) for i, j in _parts(body)]
            self._check_islands(point, body)
        if after:
            body = sep + body
            for fragment in fragments:
                fragment.start += len(sep)
                fragment.end += len(sep)
        else:
            body += sep
        self._add(block, point, body, fragments)

    def _split(self, block: OutputBlock, a: Anchor, body: str) -> list[_Fragment]:
        text = self._text(a)
        ranges = list(_parts(body))
        if len(ranges) < 2:
            raise PatchError("invalid_block", "A split requires distinct paragraphs")
        fragments = []
        cursor = 0
        for start, end in ranges:
            piece = body[start:end]
            if not text.startswith(piece, cursor):
                raise PatchError("invalid_block", "A split may only replace boundary whitespace")
            lo = a.char_start + cursor
            source = self._slice(a, lo, lo + len(piece))
            fragments.append(_Fragment(block, [source], start, end))
            cursor += len(piece)
            if cursor < len(text) and not text[cursor].isspace():
                raise PatchError("invalid_block", "A split cannot break a token")
            while cursor < len(text) and text[cursor].isspace():
                cursor += 1
        if cursor != len(text):
            raise PatchError("invalid_block", "A split cannot omit source text")
        return fragments

    def _lower(self, block: OutputBlock):
        op = block.operation
        if op not in _RETAIN and op not in self.operations:
            raise PatchError("unauthorized_operation", f"No Gate 1 approval for {op}")
        if op not in _RETAIN | _INSERT | {"MERGE_WITH_PROVENANCE", "REPHRASE", "SPLIT_AT_SAFE_BOUNDARY"}:
            raise PatchError("invalid_block", f"Unsupported plan operation {op}")
        sources = [self._resolve(s) for s in block.source_atom_ids]
        if (not sources and op != "INSERT_VERIFIED_BRIDGE"
                or any(a.char_start == a.char_end for a in sources)):
            raise PatchError("invalid_block", "Expected nonempty source spans")
        if op not in _INSERT and block.destination_anchor is not None:
            raise PatchError("invalid_block", f"{op} must be in place")
        if op in _RETAIN:
            for a in sources:
                text = self._text(a)
                if block.generated_prose not in (None, text):
                    raise PatchError("invalid_block", f"{op} cannot change source text")
                self._add(block, a, text, [_Fragment(block, [a], 0, len(text))])
            return
        for a in sources:
            self._authorize(a, editing=op not in {"PREVIEW_EXISTING_RESULT", "INSERT_VERIFIED_BRIDGE"},
                            intact=op == "MOVE_BLOCK")
        if op in _INSERT:
            self._insert(block, sources)
            return
        if op == "MERGE_WITH_PROVENANCE":
            if len(sources) < 2:
                raise PatchError("invalid_block", "A merge needs at least two sources")
        elif len(sources) != 1:
            raise PatchError("invalid_block", f"{op} needs a single source")
        primary = sources[0]
        body = block.generated_prose
        if body is None and op == "MERGE_WITH_PROVENANCE":
            body = " ".join(self._text(a) for a in sources)
        if not body or not body.strip():
            raise PatchError("invalid_block", f"{op} cannot silently delete prose")
        body = self._normalize(primary.source_file_id, body)
        self._check_islands(primary, body)
        for a in sources[1:]:
            self._check_move(a, primary)
            self._check_islands(a)
            self._add(block, a, "", [])
        if op == "SPLIT_AT_SAFE_BOUNDARY":
            fragments = self._split(block, primary, body)
        else:
            fragments = [_Fragment(block, sources, i, j) for i, j in _parts(body)]
        self._add(block, primary, body, fragments)

    def _splices(self) -> list[_Splice]:
        ordered = sorted(self.changes, key=lambda c: (
            c.anchor.source_file_id, c.anchor.char_start, c.anchor.char_end))
        result = []
        for change in ordered:
            self.block_id = change.block_id
            a = change.anchor
            if result and (last := result[-1]).anchor.source_file_id == a.source_file_id:
                if a.char_start < last.anchor.char_end:
                    raise PatchError("patch_conflict", f"Overlapping blocks {last.block_id}, {change.block_id}")
                if a.char_start == a.char_end == last.anchor.char_start:
                    for fragment in change.fragments:
                        fragment.start += len(last.text)
                        fragment.end += len(last.text)
                    last.fragments.extend(change.fragments)
                    last.text += change.text
                    continue
            result.append(change)
        return result

    def _contexts(self, placed: list[tuple[_Fragment, AlignmentEdge]], ops: list[PatchOp]):
        """Use actual output coordinates, not the order of requests in the plan.

        Cross-file dependencies are checked on the fresh parse by materialization.
        """
        ends = defaultdict(list)
        for part, edge in placed:
            location = edge.revised_file_id, edge.revised_char_end
            ends[part.block.block_id].append(location)
            if part.block.operation == "MOVE_SECTION_SUBTREE":
                for a in part.sources:
                    ends[a.node_id].append(location)
            if part.block.operation not in {"PREVIEW_EXISTING_RESULT", "INSERT_VERIFIED_BRIDGE"}:
                for atom in part.block.source_atom_ids:
                    if any(_contains(self._resolve(atom), a) for a in part.sources):
                        ends[atom].append(location)
        for part, edge in placed:
            self.block_id = part.block.block_id
            for key in part.block.required_context_ids:
                if key not in ends:
                    if key not in self.nodes and key not in self.plan.source_atoms:
                        raise PatchError("missing_context", f"Unknown prerequisite {key}")
                    original = self._resolve(key)
                    end = original.char_end
                    for op in ops:
                        a = op.anchor
                        if a.source_file_id != original.source_file_id:
                            continue
                        if a.char_end <= original.char_start:
                            end += len(op.new_text) - (a.char_end - a.char_start)
                        elif a.char_start < original.char_end:
                            raise PatchError("missing_context", f"Unmapped change to prerequisite {key}")
                    ends[key].append((original.source_file_id, end))
                if any(fid == edge.revised_file_id and end > edge.revised_char_start
                       for fid, end in ends[key]):
                    raise PatchError("missing_context", f"Prerequisite {key} must precede its consumer")

    def _verify_islands(self, fid, edits, after):
        """Replay the authorized token splices, then check for lexical boundary changes."""
        before, islands = self.maps[fid].text, self.islands[fid]
        expected, cursor, delta = [], 0, 0
        for edit in edits:
            while cursor < len(islands) and (token := islands[cursor]).start < edit.start:
                expected.append((token.start + delta, before[token.start:token.end]))
                cursor += 1
            while cursor < len(islands) and islands[cursor].start < edit.end:
                cursor += 1
            expected.extend((edit.out_start + t.start, edit.text[t.start:t.end]) for t in _islands(edit.text))
            delta = edit.out_end - edit.end
        expected.extend((t.start + delta, before[t.start:t.end]) for t in islands[cursor:])
        if expected != [(t.start, after[t.start:t.end]) for t in _islands(after)]:
            raise PatchError("protected_island", "A splice changes adjacent TeX syntax")

    def compile(self, scope: dict) -> CompiledPlanResult:
        if len(self.nodes) != len(self.state.nodes) or any(
            key in self.nodes and self.nodes[key].anchor != anchor
            for key, anchor in self.plan.source_atoms.items()
        ):
            raise PatchError("invalid_anchor", "Ambiguous source atom identifiers")
        self._scope(scope)
        blocks = [*self.plan.blocks, *(b for s in self.plan.sections for b in s.blocks)]
        seen = set()
        for block in blocks:
            self.block_id = block.block_id
            if block.block_id in seen:
                raise PatchError("invalid_block", "Duplicate output block ID")
            self._lower(block)
            seen.add(block.block_id)
        ops, placed = [], []
        by_block = {block.block_id: block for block in blocks}
        deltas = defaultdict(int)
        for change in self._splices():
            self.block_id = change.block_id
            a = change.anchor
            fid = a.source_file_id
            offset = a.char_start + deltas[fid]
            if change.text != self._text(a):
                kind = "insert" if a.char_start == a.char_end else "replace" if change.text else "delete"
                block = by_block[change.block_id]
                metadata = {}
                if block.operation in _MOVES and (
                    block.operation != "MOVE_EXACT" or (block.destination_position or block.position).isupper()
                ):
                    # A legacy move proposal reinterprets insert anchors at
                    # headings as first-child moves. A zero-width replacement
                    # preserves the exact, already resolved destination.
                    if kind == "insert":
                        kind = "replace"
                    metadata = dict(op_id=f"{block.block_id}:{len(ops)}", role=block.operation,
                                    claim_ids=block.claim_ids)
                ops.append(PatchOp(op=kind, anchor=a, new_text=change.text, **metadata))
                deltas[fid] += len(change.text) - (a.char_end - a.char_start)
            for part in change.fragments:
                edge = AlignmentEdge(
                    edge_id=f"{self.plan.plan_id}:{part.block.block_id}:{len(placed)}",
                    source_anchors=part.sources, revised_file_id=fid,
                    revised_char_start=offset + part.start, revised_char_end=offset + part.end,
                    relation_type=part.block.operation, claim_ids=part.block.claim_ids,
                    evidence_ids=part.block.evidence_ids,
                    original_pdf_page=part.sources[0].pdf_page if part.sources else None,
                )
                placed.append((part, edge))
        if any(b.required_context_ids for b in blocks):
            self._contexts(placed, ops)
        self.block_id = None
        proposal = Proposal(id=self.plan.plan_id, status="accept", suggested_ops=ops)
        state = self.state.model_copy(update={"proposals": [proposal]})
        result = apply_patches(state, self.originals, shared_policy="all_occurrences")
        if self.state.project.format == "latex":
            for fid, edits in result.edits.items():
                self._verify_islands(fid, edits, result.merged[fid].decode("utf-8"))
        if apply_reverse(result.merged, result.reverse_ops) != self.originals:
            raise PatchError("reverse_failed", "Reversing the compiled plan changes original bytes")
        patch_id = sha256(proposal.model_dump_json().encode("utf-8")).hexdigest()
        patch_set = PatchSet(id=patch_id, proposal_ids=[proposal.id], ops=ops,
                             reverse_ops=result.reverse_ops)
        return CompiledPlanResult(success=True, patch_set=patch_set, plan=self.plan.model_copy(deep=True),
                                  alignment_edges=[edge for _, edge in placed], merged=result.merged)


def compile_exposition_plan(
    state: ProjectState, originals: dict[str, bytes], plan: ExpositionPlan, *,
    approved_scope: dict | None = None,
) -> CompiledPlanResult:
    """Lower one atomic plan. A rejected plan exposes no partial edits."""
    compiler = _Compiler(state, originals, plan)
    try:
        return compiler.compile({} if approved_scope is None else approved_scope)
    except ValueError as exc:
        code = exc.code if isinstance(exc, PatchError) else "invalid_plan"
        error = CompilationError(code=code, message=str(exc), block_id=compiler.block_id)
        return CompiledPlanResult(success=False, patch_set=PatchSet(id=plan.plan_id), errors=[error])
