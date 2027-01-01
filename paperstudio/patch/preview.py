"""Project original blocks and overlapping issue ranges onto one merged snapshot."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass

from paperstudio.ingest.common import SourceMap
from paperstudio.models import (
    MergedBlock, MergedView, ProjectState, Proposal, StructuralNode, SweepSegment,
)

from .engine import (
    Mode, PatchError, PatchResult, SharedPolicy, _Edit, _merge_for_review,
    effective_ops, is_annotation, validate_span,
)


class _Projection:
    """Map a source boundary to a character offset in the patched file."""

    def __init__(self, edits: list[_Edit]):
        self.edits = edits
        self.starts = [edit.start for edit in edits]
        self.insertions = {edit.start: edit.out_end for edit in edits if edit.insert}

    def boundary(self, position: int, *, highlight_start: bool = False) -> int:
        if highlight_start and position in self.insertions:
            return self.insertions[position]
        index = bisect_left(self.starts, position)
        if not index:
            return position
        previous = self.edits[index - 1]
        if position < previous.end:
            # A replacement spanning two blocks belongs to the first block.
            # A diagnostic inside it covers the replacement as a whole.
            return previous.out_start if highlight_start else previous.out_end
        return previous.out_end + (position - previous.end)


@dataclass(frozen=True)
class _Mark:
    start: int
    end: int
    proposal_id: str
    source_start: int
    role: str = ""


class _MarkSweep:
    """Visit intervals in output coordinates and deletion points in source coordinates."""

    def __init__(self, marks: list[_Mark]):
        self.intervals = sorted((m for m in marks if m.start < m.end), key=lambda m: m.start)
        self.points = sorted((m for m in marks if m.start == m.end), key=lambda m: m.source_start)
        self.i = self.j = 0
        self.active: list[_Mark] = []

    def spans(self, node: StructuralNode, left: int, right: int, trailing: bool):
        if left < right:
            while self.i < len(self.intervals) and self.intervals[self.i].start < right:
                self.active.append(self.intervals[self.i])
                self.i += 1
            self.active = [mark for mark in self.active if mark.end > left]
            for mark in self.active:
                if mark.start < right:
                    yield (max(left, mark.start) - left, min(right, mark.end) - left,
                           mark.proposal_id, mark.role)
        # Several adjacent cuts can collapse onto one output offset. Keep
        # each on its original block, including blocks emptied by deletion.
        anchor = node.anchor
        while self.j < len(self.points) and self.points[self.j].source_start < anchor.char_start:
            self.j += 1
        k = self.j
        while k < len(self.points):
            mark = self.points[k]
            if mark.source_start >= anchor.char_end + int(trailing):
                break
            offset = min(right - left, max(0, mark.start - left))
            yield offset, offset, mark.proposal_id, mark.role
            k += 1


def _display_nodes(state: ProjectState, originals: dict[str, bytes],
                   edits: dict[str, list[_Edit]]) -> list[StructuralNode]:
    """Expose edits in otherwise omitted whitespace, including an empty file."""
    ordered = [(node.order_index, 0, node) for node in state.nodes]
    groups = defaultdict(list)
    for node in state.nodes:
        groups[node.anchor.source_file_id, node.anchor.occurrence_id].append(node)
    represented = {fid for fid, _ in groups}
    for file in state.files:
        if file.id in edits and file.id not in represented:
            for occurrence in file.occurrence_ids or [""]:
                groups[file.id, occurrence] = []
    for (fid, occurrence), nodes in groups.items():
        if fid not in edits:
            continue
        nodes.sort(key=lambda n: n.anchor.char_start)
        starts = [node.anchor.char_start for node in nodes]
        gaps = set()
        for edit in edits[fid]:
            i = bisect_right(starts, edit.start)
            if i and (edit.start < nodes[i - 1].anchor.char_end or
                      edit.insert and edit.start == nodes[i - 1].anchor.char_end):
                continue
            gaps.add(i)
        if not gaps:
            continue
        source = SourceMap(originals[fid])
        for i in sorted(gaps):
            lo = nodes[i - 1].anchor.char_end if i else 0
            hi = nodes[i].anchor.char_start if i < len(nodes) else len(source.text)
            order = nodes[i].order_index if i < len(nodes) else (
                nodes[-1].order_index + 1 if nodes else len(state.nodes))
            key = f"gap:{fid}:{occurrence}:{lo}"
            anchor = source.anchor(fid, lo, hi, occurrence_id=occurrence, node_id=key)
            gap = StructuralNode(id=key, order_index=order, type="other", anchor=anchor,
                                 text=source.text[lo:hi], metadata={"synthetic": True})
            ordered.append((order, -1, gap))
    return [node for _, _, node in sorted(ordered, key=lambda item: item[:2])]


def _sweep(text: str, spans: list[tuple[int, int, str, str]],
           proposals: dict[str, Proposal]) -> list[SweepSegment]:
    # Count ranges independently: two overlapping anchors of the same issue
    # must keep it active until the last matching end event.
    events, points = defaultdict(Counter), defaultdict(set)
    for start, end, pid, role in spans:
        if start == end:
            points[start].add((pid, role))
            continue
        events[start][pid, role] += 1
        events[end][pid, role] -= 1
    active = Counter()
    segments = []

    def segment(start, end, issues):
        ids = sorted({pid for pid, _ in issues})
        badges = {value for pid in ids for value in (proposals[pid].status, proposals[pid].kind)}
        badges.update(proposals[pid].approval_status for pid in ids)
        if any(proposals[pid].is_blocking or proposals[pid].guard_status == "BLOCK" for pid in ids):
            badges.add("BLOCK")
        badges.update(role for _, role in issues if role)
        return SweepSegment(start=start, end=end, text=text[start:end],
                            proposal_ids=ids, badges=sorted(badges))

    start = 0
    for end in sorted({*events, *points, len(text)}):
        if start < end:
            current = segment(start, end, active)
            if (segments and segments[-1].text and segments[-1].proposal_ids == current.proposal_ids
                    and segments[-1].badges == current.badges):
                segments[-1].text += current.text
                segments[-1].end = end
            else:
                segments.append(current)
        if end in points:
            segments.append(segment(end, end, points[end]))
        active += events[end]
        start = end
    return segments


def render_merged_preview(
    state: ProjectState, originals: dict[str, bytes], *,
    mode: Mode = "accepted", shared_policy: SharedPolicy = "reject",
) -> MergedView:
    """Return text from the same byte merge used by export, with original anchors.

    Segment coordinates are local Python character offsets into each block.
    Deleted spans are represented by zero-width segments at the cut.
    """
    result = _merge_for_review(state, originals, mode=mode, shared_policy=shared_policy,
                               compute_reverse=False)
    return project_merged_view(state, originals, result, mode=mode)


def project_merged_view(
    state: ProjectState, originals: dict[str, bytes], result: PatchResult, *, mode: Mode,
) -> MergedView:
    """Project a previously merged snapshot, including heading-relative moves."""
    texts = {file.id: result.merged[file.id].decode("utf-8")
             for file in state.files if file.encoding is not None}
    projections = {fid: _Projection(result.edits.get(fid, [])) for fid in texts}
    source_maps: dict[str, SourceMap] = {}
    occurrences = {file.id: set(file.occurrence_ids) for file in state.files}
    for node in state.nodes:
        if node.anchor.occurrence_id:
            occurrences[node.anchor.source_file_id].add(node.anchor.occurrence_id)
    warnings = list(result.warnings)
    proposals = {proposal.id: proposal for proposal in state.proposals}
    operations = {p.id: effective_ops(p) for p in state.proposals}
    moves = {pid for pid, ops in operations.items() if proposals[pid].kind == "move" or any(
        op.op == "delete" and op.target_anchor is not None for op in ops)}
    marks = defaultdict(list)
    for fid, group in result.edits.items():
        for edit in group:
            role = ""
            if edit.proposal_id in moves:
                role = "move_dst" if edit.insert else "move_src"
            marks[fid, ""].append(_Mark(edit.out_start, edit.out_end, edit.proposal_id, edit.start,
                                        role=role))

    for proposal in state.proposals:
        ops = operations[proposal.id]
        if proposal.status in ("reject", "deferred"):
            continue
        if proposal.id in result.selected_ids and ops:
            # An unchanged quote is a diagnostic, not a byte splice. It can
            # overlap a real edit and still needs its own projected highlight.
            ops = [op for op in ops if is_annotation(op, originals)]
            if not ops:
                continue
        # Pending diagnostics remain visible on the accepted document. Prefer
        # the precise operation spans over paragraph-level evidence anchors.
        anchors = []
        for op in ops:
            if op.op == "insert":
                anchors.append((op.target_anchor or op.anchor, "move_dst"))
            else:
                anchors.append((op.anchor, "move_src"))
                if op.op == "delete" and op.target_anchor:
                    anchors.append((op.target_anchor, "move_dst"))
        if not anchors:
            anchors = [(a, "move_src") for a in proposal.source_anchors]
        for anchor, role in anchors:
            fid = anchor.source_file_id
            # A diagnostic is projected from the immutable source. Reject an
            # inconsistent mark without disturbing independent valid edits.
            try:
                if fid not in projections or fid not in originals:
                    raise PatchError("invalid_anchor", f"Unknown or non-text source {fid}")
                if anchor.occurrence_id and anchor.occurrence_id not in occurrences[fid]:
                    raise PatchError("invalid_anchor", f"Unknown occurrence {anchor.occurrence_id}")
                if fid not in source_maps:
                    source_maps[fid] = SourceMap(originals[fid])
                validate_span(source_maps[fid], anchor)
            except PatchError as exc:
                warnings.append(
                    f"Diagnostic anchor offset mismatch for proposal {proposal.id} in "
                    f"{fid} [{anchor.char_start}, {anchor.char_end}): {exc}. Highlight skipped."
                )
                continue
            projection = projections[fid]
            start = projection.boundary(anchor.char_start, highlight_start=True)
            end = projection.boundary(anchor.char_end)
            marks[fid, anchor.occurrence_id].append(_Mark(
                start, max(start, end), proposal.id, anchor.char_start,
                role if proposal.id in moves else ""))

    nodes = _display_nodes(state, originals, result.edits)
    starts = {(n.anchor.source_file_id, n.anchor.occurrence_id, n.anchor.char_start)
              for n in nodes if n.anchor.char_start != n.anchor.char_end}
    # Logical reading order can interleave files or revisit an included
    # source. Use independent monotone cursors and restore reading order.
    sweeps = {}
    blocks = [None] * len(nodes)
    for index, node in sorted(enumerate(nodes), key=lambda pair: pair[1].anchor.char_start):
        anchor = node.anchor
        fid = anchor.source_file_id
        projection = projections[fid]
        left = projection.boundary(anchor.char_start)
        right = projection.boundary(anchor.char_end)
        # Attach an insertion at the end of a paragraph to that paragraph
        # only if no following block starts exactly at the same boundary.
        trailing = (fid, anchor.occurrence_id, anchor.char_end) not in starts
        if trailing:
            right = projection.insertions.get(anchor.char_end, right)
        text = texts[fid][left:right]
        key = fid, anchor.occurrence_id
        if key not in sweeps:
            group = marks[key]
            if anchor.occurrence_id:
                group = group + marks[fid, ""]
            sweeps[key] = _MarkSweep(group)
        spans = list(sweeps[key].spans(node, left, right, trailing))
        blocks[index] = MergedBlock(node_id=node.id, type=node.type, anchor=anchor,
                                    title=node.title, original_text=node.text, text=text,
                                    metadata=node.metadata, segments=_sweep(text, spans, proposals))
    return MergedView(mode=mode, blocks=blocks, selected_ids=sorted(result.selected_ids),
                      files={file.path: texts[file.id] for file in state.files if file.id in texts},
                      warnings=warnings)
