"""Join TeX execution spans to immutable structural nodes and edited source."""

from __future__ import annotations

import re
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Mapping
from hashlib import sha256
from typing import NamedTuple

from paperstudio.ingest._tex_scope import Dependency, Event, analyze_tex
from paperstudio.models import Anchor, BlockingReason, PatchOp, ProjectState, StructuralNode
from paperstudio.patch.engine import is_comparison

_LITERAL_REF = re.compile(
    r"\\(?:(?:eq|auto|page|c|C|name|v)?ref|[a-zA-Z]*cite[a-zA-Z]*)\*?\s*"
    r"(?:\[[^\\%{}\[\]]*\]\s*)*\{[^\\%{}]*\}"
)


def _same_references(before: str, after: str) -> bool:
    """Avoid replaying a whole manuscript for plain prose around unchanged references."""
    return (not re.search(r"[\\%{}]", _LITERAL_REF.sub("", before))
            and not re.search(r"[\\%{}]", _LITERAL_REF.sub("", after))
            and _LITERAL_REF.findall(before) == _LITERAL_REF.findall(after))


def _snapshot(state: ProjectState, originals: dict[str, bytes]) -> dict[str, bytes]:
    return {f.path: originals[f.id] for f in state.files
            if f.id in originals and not is_comparison(f.path)}


def asset_blockers(state: ProjectState, originals: dict[str, bytes],
                   candidate_files: Mapping[str, bytes] | None) -> list[BlockingReason]:
    """Check the actual release snapshot, even when no proposals were rendered."""
    if state.project.format != "latex":
        return []
    files = candidate_files if candidate_files is not None else _snapshot(state, originals)
    scope = analyze_tex(state.project.entrypoint, files)
    missing = [
        {"file": d.file, "occurrence": d.occurrence, "char_start": d.char_start,
         "command": d.command, "name": d.name}
        for d in scope.assets if not d.path or d.path not in files
    ]
    if not missing:
        return []
    return [BlockingReason(code="unresolved_tex_asset", details={"assets": missing},
                           message="The manuscript refers to a graphic or data file missing from the release.")]


def _fragment(event: Event, start: int, end: int) -> str:
    """Clip a literal event at a node boundary. Macro output belongs to its call."""
    if event.macro is None and event.char_end - event.char_start == len(event.text):
        return event.text[max(start - event.char_start, 0):end - event.char_start]
    return event.text


class AssetBinding(NamedTuple):
    """One executed use. Its position in the evidence sequence identifies the call."""

    file: str
    command: str
    path: str | None
    content_sha256: str | None
    unresolved_name: str | None = None


class TexEvidence:
    """Index a snapshot once, keeping repeated includes in separate macro scopes."""

    def __init__(self, state: ProjectState, originals: dict[str, bytes]):
        self.files = _snapshot(state, originals)
        self.entrypoint = state.project.entrypoint
        self.paths = {f.id: f.path for f in state.files}
        self.occurrences = {(f.id, key): i for f in state.files
                            for i, key in enumerate(f.occurrence_ids, 1)}
        self.scope = analyze_tex(self.entrypoint, self.files)
        self._digests: dict[str, str] = {}
        self.bindings = self._bindings(self.scope.assets)
        self.text = self._project(state.nodes)
        self._indices: dict[str, list[int]] = {}
        self._edits: dict[tuple, tuple[str, tuple[AssetBinding, ...]]] = {}

    def _bindings(self, uses: list[Dependency]) -> tuple[AssetBinding, ...]:
        """Hash the snapshot bytes once per file, retaining every executed use."""
        bindings = []
        for d in uses:
            if d.path is None:
                bindings.append(AssetBinding(d.file, d.command, None, None, d.name))
                continue
            if d.path not in self._digests:
                self._digests[d.path] = sha256(self.files[d.path]).hexdigest()
            bindings.append(AssetBinding(d.file, d.command, d.path, self._digests[d.path]))
        return tuple(bindings)

    def _location(self, anchor: Anchor) -> tuple[str, int]:
        fid = anchor.source_file_id
        return self.paths[fid], self.occurrences.get((fid, anchor.occurrence_id), 1)

    def _project(self, nodes: list[StructuralNode]) -> dict[str, str]:
        """Read labels, references and citations only from executed fragments."""
        groups = defaultdict(list)
        for node in nodes:
            groups[self._location(node.anchor)].append(node)
        for group in groups.values():
            group.sort(key=lambda n: n.anchor.char_start)
        fragments = defaultdict(list)
        for event in self.scope.events:
            # Read-only drawing inputs have no nodes of their own. Attribute
            # their labels and references to the nearest enclosing input.
            span = event
            if (event.file, event.occurrence) not in groups:
                span = next((p for p in reversed(event.parents) if (p.file, p.occurrence) in groups), event)
            group = groups.get((span.file, span.occurrence), ())
            index = bisect_right(group, span.char_start, key=lambda n: n.anchor.char_end)
            while index < len(group) and group[index].anchor.char_start < span.char_end:
                node = group[index]
                a = node.anchor
                fragments[node.id].append(_fragment(event, a.char_start, a.char_end) if span is event else event.text)
                index += 1
        return {n.id: "".join(fragments[n.id]) for n in nodes}

    def graph_node(self, node: StructuralNode) -> StructuralNode:
        # Raw parser metadata can contain labels from an inactive branch.
        metadata = {k: v for k, v in node.metadata.items() if k not in {"labels", "refs", "conditional"}}
        return node.model_copy(update={"text": self.text[node.id], "label": None, "metadata": metadata})

    def asset_indices(self, node: StructuralNode) -> list[int]:
        if node.id not in self._indices:
            a = node.anchor
            path, occurrence = self._location(a)
            self._indices[node.id] = self.scope.dependency_indices_for(path, a.char_start, a.char_end, occurrence)
        return self._indices[node.id]

    def replacement(self, op: PatchOp, owners: list[StructuralNode]) -> tuple[str, tuple[AssetBinding, ...]]:
        """Resolve evidence introduced by an edit in its original execution context."""
        a = (op.target_anchor or op.anchor) if op.op == "insert" else op.anchor
        # A TikZ path can continue through an input whose entire body is an
        # unescaped plot operation, including edits to just the filename.
        if ("\\" not in op.new_text and "plot" not in op.new_text
                and all("\\" not in n.text and "plot" not in n.text for n in owners)):
            return op.new_text, ()
        if (op.op == "replace" and len(owners) == 1 and (node := owners[0]).anchor == a
                and node.type == "paragraph" and self.text[node.id] == node.text
                and _same_references(node.text, op.new_text)):
            return op.new_text, ()
        path, occurrence = self._location(a)
        start = a.char_start
        end = start if op.op == "insert" else a.char_end
        key = (path, occurrence, start, end, op.new_text)
        if key not in self._edits:
            source = self.files[path].decode("utf-8")
            edited = source[:start] + op.new_text + source[end:]
            scope = analyze_tex(self.entrypoint, {**self.files, path: edited})
            left, right = start, start + len(op.new_text)
            if len(owners) == 1:
                # Fragment edits may change just the key or filename argument.
                left = min(left, owners[0].anchor.char_start)
                right = max(right, owners[0].anchor.char_end + len(op.new_text) - (end - start))
            text = "".join(_fragment(e, left, right) for e in scope.events
                           if e.file == path and e.occurrence == occurrence
                           and e.char_start < right and left < e.char_end)
            uses = scope.dependencies_for(path, left, right, occurrence)
            self._edits[key] = text, self._bindings(uses)
        return self._edits[key]
