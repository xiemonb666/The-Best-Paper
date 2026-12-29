"""Apply operations in immutable source coordinates, and invert in output coordinates."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Literal

from paperstudio.ingest.common import SourceMap
from paperstudio.models import Anchor, PatchOp, ProjectState, Proposal, StructuralNode

Mode = Literal["accepted", "preview"]
SharedPolicy = Literal["reject", "all_occurrences"]


class PatchError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


@dataclass
class _Edit:
    proposal_id: str
    anchor: Anchor
    insert: bool
    text: str
    out_start: int = 0
    move_destination: bool = False

    @property
    def start(self) -> int:
        return self.anchor.char_start

    @property
    def end(self) -> int:
        return self.start if self.insert else self.anchor.char_end

    @property
    def out_end(self) -> int:
        return self.out_start + len(self.text)


@dataclass
class PatchResult:
    merged: dict[str, bytes]
    reverse_ops: list[PatchOp]
    selected_ids: set[str]
    edits: dict[str, list[_Edit]]
    warnings: list[str]


def effective_ops(proposal: Proposal) -> list[PatchOp]:
    """Expand a merge into the same single-span operations used by the guard.

    The first source anchor is the primary. Additional source anchors, or
    the explicit target of a merge replacement, identify absorbed spans.
    Never infer a deletion from physical adjacency.
    """
    ops = proposal.custom_ops if proposal.status == "custom" else proposal.suggested_ops
    if proposal.kind != "merge" or not any(op.op == "replace" for op in ops):
        return ops

    expanded = []
    absorbed = list(proposal.source_anchors[1:])
    for op in ops:
        if op.op == "replace" and op.target_anchor is not None:
            absorbed.append(op.target_anchor)
            op = op.model_copy(update={"target_anchor": None})
        expanded.append(op)
    for anchor in absorbed:
        # Explicit deletes and legacy replacements spanning several nodes
        # already consume those bytes. Partial overlaps are still conflicts.
        if any(op.op in ("replace", "delete") and op.anchor.source_file_id == anchor.source_file_id
               and op.anchor.char_start <= anchor.char_start <= anchor.char_end <= op.anchor.char_end
               for op in expanded):
            continue
        expanded.append(PatchOp(op="delete", anchor=anchor))
    return expanded


def is_annotation(op: PatchOp, originals: dict[str, bytes]) -> bool:
    """Offline findings can quote a span verbatim to suggest a future edit."""
    a = op.anchor
    return (op.op == "replace" and op.target_anchor is None
            and op.new_text.encode("utf-8", errors="surrogatepass")
            == originals[a.source_file_id][a.byte_start:a.byte_end])


def validate_span(source: SourceMap, anchor: Anchor) -> None:
    if source.sha256 != anchor.source_sha256:
        raise PatchError("stale_source", anchor.source_file_id)
    if not 0 <= anchor.char_start <= anchor.char_end <= len(source.text):
        raise PatchError("invalid_anchor", f"Invalid character range in {anchor.source_file_id}")
    span = source.anchor(anchor.source_file_id, anchor.char_start, anchor.char_end)
    if (span.byte_start, span.byte_end, span.utf16_start, span.utf16_end) != (
        anchor.byte_start, anchor.byte_end, anchor.utf16_start, anchor.utf16_end
    ):
        raise PatchError("invalid_anchor", f"Inconsistent Unicode offsets in {anchor.source_file_id}")
    if (span.line_start, span.line_end) != (anchor.line_start, anchor.line_end):
        raise PatchError("invalid_anchor", f"Inconsistent line numbers in {anchor.source_file_id}")
    if span.original_span_sha256 != anchor.original_span_sha256:
        raise PatchError("stale_span", f"{anchor.source_file_id} at byte {anchor.byte_start}")


_DOCUMENT_END = re.compile(r"\\end\s*\{document\}")


def _move_destination(
    source: SourceMap, nodes: list[StructuralNode], target: Anchor, text: str,
) -> tuple[Anchor, str]:
    """Resolve heading-relative moves in the destination's physical source."""
    headings = {"section", "heading"}
    for index, node in enumerate(nodes):
        a = node.anchor
        if node.type not in headings or (target.node_id and target.node_id != node.id):
            continue
        if target.occurrence_id and target.occurrence_id != a.occurrence_id:
            continue
        if a.char_start == target.char_start or (
            target.node_id and a.char_start <= target.char_start <= a.char_end
        ):
            break
    else:
        return target, text

    validate_span(source, a)
    if node.read_only:
        raise PatchError("read_only", f"Heading {node.id}")
    # An empty section ends at the next heading or the document terminator.
    # Keep the move in this occurrence, even for a repeated input file.
    position, node_id = len(source.text), None
    for body in nodes[index + 1:]:
        b = body.anchor
        if b.occurrence_id != a.occurrence_id or b.char_start < a.char_end:
            continue
        if body.metadata.get("include"):
            # The body starts in another file. Keep the insertion on the
            # heading side of the include without editing the shared source.
            position = a.char_end
            break
        if body.type == "comment" or (body.type == "other" and body.read_only
                                      and not _DOCUMENT_END.fullmatch(body.text)):
            continue
        validate_span(source, b)
        position, node_id = b.char_start, body.id
        break
    point = source.anchor(target.source_file_id, position, position,
                          occurrence_id=a.occurrence_id, node_id=node_id)
    # Whole paragraph anchors omit separators. Preserve caller-supplied
    # paragraph breaks and the destination source's newline convention.
    newline = "\r\n" if "\r\n" in source.text else "\n"
    if text and position == a.char_end and not text.startswith(("\r", "\n")):
        text = newline + text
    if text and not text.endswith(("\r", "\n")):
        text += newline * 2
    return point, text


def _splice(source: SourceMap, edits: list[_Edit]) -> bytes:
    # Stable sorting preserves proposal/operation order for moves to the
    # same destination. Unrelated coincident inserts still require review.
    edits.sort(key=lambda edit: (edit.start, edit.end))
    output = bytearray()
    cursor = delta = 0
    previous = None
    for edit in edits:
        if previous and (edit.start < previous.end or
                         (edit.start == edit.end == previous.start == previous.end
                          and not (previous.move_destination and edit.move_destination))):
            raise PatchError("patch_conflict", f"{previous.proposal_id} and {edit.proposal_id} "
                             f"overlap in {edit.anchor.source_file_id} at character {edit.start}")
        output.extend(source.data[cursor:edit.anchor.byte_start])
        try:
            output.extend(edit.text.encode("utf-8"))
        except UnicodeEncodeError as exc:
            raise PatchError("invalid_patch", f"Invalid UTF-8 in {edit.proposal_id}") from exc
        edit.out_start = edit.start + delta
        delta = edit.out_end - edit.end
        cursor = edit.anchor.byte_start if edit.insert else edit.anchor.byte_end
        previous = edit
    output.extend(source.data[cursor:])
    return bytes(output)


def _inverse(file_id: str, source: SourceMap, merged: bytes, edits: list[_Edit]):
    result = SourceMap(merged)
    index = 0
    while index < len(edits):
        first = last = edits[index]
        index += 1
        # Adjacent deletions collapse onto the same output point. Restore
        # each contiguous run as one operation to keep the inverse unambiguous.
        while index < len(edits) and edits[index].start == last.end:
            last = edits[index]
            index += 1
        span = result.anchor(file_id, first.out_start, last.out_end)
        text = source.text[first.start:last.end]
        if result.text[span.char_start:span.char_end] != text:
            kind = "delete" if not text else "insert" if first.out_start == last.out_end else "replace"
            yield PatchOp(op=kind, anchor=span, new_text=text)


def apply_patches(
    state: ProjectState, originals: dict[str, bytes], *,
    mode: Mode = "accepted", shared_policy: SharedPolicy = "reject",
) -> PatchResult:
    """Merge a decision snapshot without mutating the state or source bundle."""
    if mode not in ("accepted", "preview"):
        raise PatchError("invalid_mode", mode)
    if shared_policy not in ("reject", "all_occurrences"):
        raise PatchError("invalid_policy", shared_policy)
    files = {file.id: file for file in state.files}
    for file in state.files:
        data = originals.get(file.id)
        if data is None or len(data) != file.size_bytes or sha256(data).hexdigest() != file.sha256:
            raise PatchError("stale_source", file.path)

    maps: dict[str, SourceMap] = {}
    edits: dict[str, list[_Edit]] = defaultdict(list)
    occurrences = {file.id: set(file.occurrence_ids) for file in state.files}
    protected = defaultdict(list)
    by_file = defaultdict(list)
    for node in state.nodes:
        fid = node.anchor.source_file_id
        by_file[fid].append(node)
        if node.anchor.occurrence_id:
            occurrences.setdefault(fid, set()).add(node.anchor.occurrence_id)
        if node.read_only:
            protected[fid].append(node)

    def checked(anchor: Anchor) -> SourceMap:
        fid = anchor.source_file_id
        if fid not in files:
            raise PatchError("invalid_anchor", f"Unknown file {fid}")
        if anchor.occurrence_id and occurrences[fid] and anchor.occurrence_id not in occurrences[fid]:
            raise PatchError("invalid_anchor", f"Unknown occurrence {anchor.occurrence_id}")
        if fid not in maps:
            try:
                maps[fid] = SourceMap(originals[fid])
            except UnicodeDecodeError as exc:
                raise PatchError("read_only", f"Non-UTF-8 file {files[fid].path}") from exc
        validate_span(maps[fid], anchor)
        return maps[fid]

    shared = set()

    def add(edit: _Edit):
        fid = edit.anchor.source_file_id
        file = files[fid]
        if file.read_only or file.encoding is None:
            raise PatchError("read_only", file.path)
        for node in protected[fid]:
            lo, hi = node.anchor.char_start, node.anchor.char_end
            if (edit.insert and edit.start == edit.anchor.char_end == lo
                    and state.project.format == "latex"
                    and _DOCUMENT_END.fullmatch(maps[fid].text, lo, hi)):
                continue
            if (node.id == edit.anchor.node_id or lo <= edit.start < hi or
                    edit.start < lo < edit.end):
                raise PatchError("read_only", f"{file.path} node {node.id}")
        if len(occurrences[fid]) > 1:
            if shared_policy == "reject":
                raise PatchError("shared_source", f"{file.path} requires shared_policy='all_occurrences'")
            shared.add(file.path)
        edits[fid].append(edit)

    def insert(pid: str, target: Anchor, text: str, *, move: bool):
        if move:
            fid = target.source_file_id
            target, text = _move_destination(maps[fid], by_file[fid], target, text)
        add(_Edit(pid, target, True, text, move_destination=move))

    selected = set()
    for proposal in state.proposals:
        if proposal.status not in ("accept", "custom") and not (
            mode == "preview" and proposal.status == "pending"
        ):
            continue
        pid = proposal.id
        selected.add(pid)
        ops = effective_ops(proposal)
        if proposal.kind == "merge" and any(op.op == "replace" for op in ops):
            # Validate even anchors subsumed by an explicit multi-node span.
            for anchor in proposal.source_anchors:
                checked(anchor)
            original_ops = proposal.custom_ops if proposal.status == "custom" else proposal.suggested_ops
            for original_op in original_ops:
                if original_op.target_anchor is not None:
                    checked(original_op.target_anchor)
        move = proposal.kind == "move" and any(
            op.op == "delete" and op.anchor.char_start < op.anchor.char_end for op in ops)
        for op in ops:
            source = checked(op.anchor)
            if is_annotation(op, originals):
                continue
            if op.target_anchor is not None:
                checked(op.target_anchor)
            if op.op == "insert":
                insert(pid, op.target_anchor or op.anchor, op.new_text, move=move)
            elif op.op == "delete":
                add(_Edit(pid, op.anchor, False, ""))
                if op.target_anchor is not None:
                    text = source.text[op.anchor.char_start:op.anchor.char_end]
                    insert(pid, op.target_anchor, text, move=True)
            elif op.op == "replace" and op.target_anchor is None:
                add(_Edit(pid, op.anchor, op.anchor.char_start == op.anchor.char_end, op.new_text))
            else:
                raise PatchError("invalid_patch", f"Ambiguous operation in {pid}")

    merged = originals.copy()
    reverse = []
    for fid, group in edits.items():
        merged[fid] = _splice(maps[fid], group)
        reverse.extend(_inverse(fid, maps[fid], merged[fid], group))
    warnings = [f"Editing all occurrences of {path}" for path in sorted(shared)]
    return PatchResult(merged, reverse, selected, dict(edits), warnings)


def apply_reverse(merged: dict[str, bytes], reverse_ops: list[PatchOp]) -> dict[str, bytes]:
    """Verify the merged snapshot and replay its inverse byte splices."""
    restored = merged.copy()
    groups = defaultdict(list)
    for op in reverse_ops:
        fid = op.anchor.source_file_id
        if fid not in merged:
            raise PatchError("stale_source", fid)
        if op.target_anchor is not None:
            raise PatchError("invalid_patch", "Inverse operations must be single-span")
        groups[fid].append(_Edit("inverse", op.anchor, op.op == "insert",
                                  "" if op.op == "delete" else op.new_text))
    for fid, group in groups.items():
        try:
            source = SourceMap(merged[fid])
        except UnicodeDecodeError as exc:
            raise PatchError("stale_source", fid) from exc
        for edit in group:
            validate_span(source, edit.anchor)
        restored[fid] = _splice(source, group)
    return restored
