"""Apply operations in immutable source coordinates, and invert in output coordinates."""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import accumulate
import re
from typing import Literal
import unicodedata

from paperstudio.ingest.common import SourceMap
from paperstudio.models import Anchor, PatchOp, ProjectState, Proposal, StructuralNode

Mode = Literal["accepted", "preview"]
SharedPolicy = Literal["reject", "all_occurrences"]


class PatchError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"{code}: {message}")


def is_comparison(path: str) -> bool:
    return path.replace("\\", "/").casefold().startswith("comparison/")


_META = re.compile(
    r"\b(?:standalone\s+form\s+xobject|actual_replacement_text|edit_instruction|how_revised|"
    r"why_hard_to_read|reader_misconception|guard_conditions|rationale_id)\b"
    r"|(?:^|\n)\s*(?:rationale|edit instruction|replacement text|revision notes?|"
    r"修改理由|编辑指令|修改建议|改写说明)\s*[:：]"
    r"|\[(?:truncated|long_node_partial_view|caption:|todo\b)", re.I)
_DIRECTIVE = re.compile(
    r"^(?:(?:please|you should|we should|the author should)\s+)?"
    r"(?:rewrite|rephrase|revise|reword|shorten|expand|clarify|replace|remove|delete|"
    r"insert|add|move|tighten|split|merge|redraw|reorder|improve|edit)\s+"
    r"(?:(?:this|the|that|a|an|these|those|following|original|previous|new)\s+)*"
    r"(?:abstract|title|introduction|section|paragraph|sentence|text|phrase|caption|"
    r"wording|figure|table|hook|citation|equation|explanation|transition|conclusion|"
    r"claim|example|context|details?|motivation|prose|opening|heading|it|here)\b"
    r"|^(?:please\s+|please$|rewrite\s+(?:to|as|for)|replace\s+.+\s+with\s+)"
    r"|^(?:rewrite|revise|rephrase|shorten|expand|clarify|delete|redraw)(?:\s+(?:this|it))?$"
    r"|^(?:请|建议|应当|需要)(?:将|把|在|对|修改|重写|改写|补充|添加|删除|替换|精简|拆分|调整|扩展)"
    r"|^(?:改写|重写|删除|替换|润色|精简|补充|合并|拆分)(?:此|该|这|原|上|下|段落|句子|标题|图注)", re.I)


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    return " ".join(text.split()).casefold().strip(" .。!\u200b")


def validate_payload(proposal: Proposal, ops: list[PatchOp]) -> None:
    """Enforce text roles at execution, including on mutable or legacy objects."""
    if proposal.is_blocking:
        raise PatchError("blocked_severity", proposal.id)
    explanations = {_plain(value) for value in (
        proposal.rationale, proposal.why_hard_to_read, proposal.edit_instruction, proposal.how_revised,
        *(s for op in (*proposal.suggested_ops, *proposal.custom_ops, *ops)
          for s in (op.rationale, op.edit_instruction)),
    ) if value.strip()}
    empty = False
    for op in ops:
        if op.op == "delete":
            if op.new_text:
                raise PatchError("invalid_patch", "Deletion carries replacement text")
            continue
        text = op.new_text
        if not text.strip():
            empty = True
            continue
        if _plain(text) in explanations:
            raise PatchError("explanation_as_text", proposal.id)
        normalized = unicodedata.normalize("NFKC", text)
        sentences = re.split(r"[\r\n]+|(?<=[.!?])\s+|(?<=[。！？])", normalized)
        if _META.search(normalized) or any(_DIRECTIVE.match(_plain(s)) for s in sentences):
            raise PatchError("editorial_instruction", proposal.id)
    if empty:
        raise PatchError("empty_replacement", proposal.id)


_SPLICE_DEFECT = re.compile(
    r"\b(?P<repeat>[a-z]{2,}(?:[ \t]+[a-z]+){0,3})[ \t]+(?P=repeat)\b"
    r"|(?<![\w./@-])[a-z]{2,}\.[a-z]{2,}\b(?![./@-])"
    r"|(?:^|(?<=[.!?])\s+)[ \t]*for\s+(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)"
    r"(?=[ \t]*(?:[.!?](?:\s|$)|$))", re.I | re.M)


def _validate_splices(source: SourceMap, merged: bytes, edits: list[_Edit]) -> None:
    """Inspect the final joint splice, including seams made by adjacent edits."""
    text = merged.decode("utf-8")
    for edit in edits:
        lo, hi = edit.out_start, edit.out_end
        left, right = max(0, lo - 128), hi + 128
        for pattern in (_SPLICE_DEFECT, _META):
            for match in pattern.finditer(text, left, right):
                if match.end() < lo or match.start() > hi:
                    continue
                defect = match[0].strip()
                if pattern is _SPLICE_DEFECT and re.search(
                    r"\.(?:com|org|edu|net|io|ai|pdf|tex|md|csv|py|json|png|jpg|svg|bib)$", defect, re.I
                ):
                    continue
                # Preserve pre-existing findings only when the source already
                # matched the rule. A deletion can turn a valid prefix into a fragment.
                if any(old[0].strip() == defect and old.start() <= edit.end and old.end() >= edit.start
                       for old in pattern.finditer(source.text, max(0, edit.start - 128), edit.end + 128)):
                    continue
                code = "splice_hygiene" if pattern is _SPLICE_DEFECT else "editorial_instruction"
                raise PatchError(code, f"{edit.proposal_id}: {defect!r}")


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

    def change_counts(self, originals: dict[str, bytes]) -> tuple[int, int]:
        """Count changed files and effective physical splices, excluding net-zero files."""
        changed = {fid for fid, data in self.merged.items() if data != originals[fid]}
        count = 0
        for fid in changed:
            for edit in self.edits.get(fid, ()):
                a = edit.anchor
                before = b"" if edit.insert else originals[fid][a.byte_start:a.byte_end]
                count += edit.text.encode("utf-8") != before
        return len(changed), count


def effective_ops(proposal: Proposal) -> list[PatchOp]:
    """Expand a merge into the same single-span operations used by the guard.

    The first source anchor is the primary. Additional source anchors, or
    the explicit target of a merge replacement, identify absorbed spans.
    Never infer a deletion from physical adjacency.
    """
    if proposal.is_blocking:
        return []
    ops = proposal.custom_ops if proposal.status == "custom" else proposal.suggested_ops
    # Legacy diagnostic markers and compound plans can include a zero-width
    # empty insert. It supplies no text, edit, or dependency. Never execute it.
    if proposal.kind in {"keep", "scientific_gap"} or len(ops) > 1:
        ops = [op for op in ops if not (op.op == "insert" and op.new_text == ""
               and op.anchor.char_start == op.anchor.char_end and op.target_anchor is None)]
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
_BARE_LF = re.compile(r"(?<!\r)\n")


def _move_destination(
    source: SourceMap, nodes: list[StructuralNode], target: Anchor, text: str, *, after: bool,
) -> tuple[Anchor, str]:
    """Resolve heading-relative moves in the destination's physical source."""
    headings = {"section", "heading"}
    for index, node in enumerate(nodes):
        a = node.anchor
        if target.node_id and target.node_id != node.id:
            continue
        if target.occurrence_id and target.occurrence_id != a.occurrence_id:
            continue
        if node.type not in headings:
            if after and ((a.char_start, a.char_end) == (target.char_start, target.char_end)
                          or target.node_id and target.char_start == target.char_end
                          and target.char_start in (a.char_start, a.char_end)):
                validate_span(source, a)
                if node.read_only:
                    raise PatchError("read_only", f"Move destination {node.id}")
                point = source.anchor(target.source_file_id, a.char_end, a.char_end,
                                      occurrence_id=a.occurrence_id, node_id=node.id)
                # Paragraph anchors omit the separator. A move originally
                # expressed as "text + blank line" now needs it on the left.
                if text and not text.startswith(("\r", "\n")):
                    text = "\n\n" + text.removesuffix("\r\n\r\n").removesuffix("\n\n")
                return point, text
            continue
        if a.char_start == target.char_start or (
            target.node_id and a.char_start <= target.char_start <= a.char_end
        ):
            break
    else:
        if after and target.char_start < target.char_end:
            target = source.anchor(target.source_file_id, target.char_end, target.char_end,
                                   occurrence_id=target.occurrence_id, node_id=target.node_id)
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
    compute_reverse: bool = True,
) -> PatchResult:
    """Merge a decision snapshot without mutating the state or source bundle."""
    for proposal in state.proposals:
        if proposal.guard_status == "BLOCK" and not proposal.is_blocking and (
            proposal.status in ("accept", "custom") or mode == "preview" and proposal.status == "pending"
        ):
            raise PatchError("blocked_guard", proposal.id)
    return _merge_for_review(state, originals, mode=mode, shared_policy=shared_policy,
                             compute_reverse=compute_reverse)


def _merge_for_review(
    state: ProjectState, originals: dict[str, bytes], *,
    mode: Mode = "accepted", shared_policy: SharedPolicy = "reject",
    compute_reverse: bool = True,
) -> PatchResult:
    """Allow scientific checks on a trial. Content and severity vetoes always apply."""
    if mode not in ("accepted", "preview"):
        raise PatchError("invalid_mode", mode)
    if shared_policy not in ("reject", "all_occurrences"):
        raise PatchError("invalid_policy", shared_policy)
    files = {file.id: file for file in state.files}
    if (len(files) != len(state.files) or originals.keys() - files.keys()
            or len({f.path.casefold() for f in state.files}) != len(files)):
        raise PatchError("stale_source", "Source inventory differs from the review snapshot")
    for file in state.files:
        data = originals.get(file.id)
        if not isinstance(data, bytes) or len(data) != file.size_bytes or sha256(data).hexdigest() != file.sha256:
            raise PatchError("stale_source", file.path)

    maps: dict[str, SourceMap] = {}
    crlf = set()
    edits: dict[str, list[_Edit]] = defaultdict(list)
    occurrences = {file.id: set(file.occurrence_ids) for file in state.files}
    protected = defaultdict(list)
    protected_ids = {}
    by_file = defaultdict(list)
    for node in state.nodes:
        fid = node.anchor.source_file_id
        by_file[fid].append(node)
        if node.anchor.occurrence_id:
            occurrences.setdefault(fid, set()).add(node.anchor.occurrence_id)
        if node.read_only:
            protected[fid].append(node)
            protected_ids[fid, node.id] = node
    # Repeated includes and nested read-only regions can overlap. Prefix
    # maxima let us skip only intervals guaranteed to have ended already.
    ends = {}
    for fid, spans in protected.items():
        spans.sort(key=lambda node: node.anchor.char_start)
        ends[fid] = list(accumulate((n.anchor.char_end for n in spans), max))

    def checked(anchor: Anchor) -> SourceMap:
        fid = anchor.source_file_id
        if fid not in files:
            raise PatchError("invalid_anchor", f"Unknown file {fid}")
        if anchor.occurrence_id and occurrences[fid] and anchor.occurrence_id not in occurrences[fid]:
            raise PatchError("invalid_anchor", f"Unknown occurrence {anchor.occurrence_id}")
        if fid not in maps:
            try:
                maps[fid] = SourceMap(originals[fid])
                data = originals[fid]
                if b"\r\n" in data and data.count(b"\r\n") == data.count(b"\n"):
                    crlf.add(fid)
            except UnicodeDecodeError as exc:
                raise PatchError("read_only", f"Non-UTF-8 file {files[fid].path}") from exc
        validate_span(maps[fid], anchor)
        return maps[fid]

    shared = set()

    def add(edit: _Edit):
        fid = edit.anchor.source_file_id
        file = files[fid]
        if file.read_only or file.encoding is None or is_comparison(file.path):
            raise PatchError("read_only", file.path)
        spans = protected[fid]
        named = protected_ids.get((fid, edit.anchor.node_id))
        start = bisect_right(ends.get(fid, ()), edit.start)
        for index in range(start, len(spans)):
            node = spans[index]
            lo, hi = node.anchor.char_start, node.anchor.char_end
            if lo > edit.start and lo >= edit.end:
                break
            if (edit.insert and edit.start == edit.anchor.char_end == lo
                    and state.project.format == "latex"
                    and _DOCUMENT_END.fullmatch(maps[fid].text, lo, hi)):
                if named is node:
                    named = None
                continue
            if (node.id == edit.anchor.node_id or lo <= edit.start < hi or
                    edit.start < lo < edit.end):
                raise PatchError("read_only", f"{file.path} node {node.id}")
        if named is not None:
            raise PatchError("read_only", f"{file.path} node {named.id}")
        if len(occurrences[fid]) > 1:
            if shared_policy == "reject":
                raise PatchError("shared_source", f"{file.path} requires shared_policy='all_occurrences'")
            shared.add(file.path)
        if fid in crlf and "\n" in edit.text:
            edit.text = _BARE_LF.sub("\r\n", edit.text)
        edits[fid].append(edit)

    def insert(proposal: Proposal, target: Anchor, text: str, *, move: bool):
        if move:
            fid = target.source_file_id
            target, text = _move_destination(maps[fid], by_file[fid], target, text,
                                             after=proposal.move_position == "after")
        add(_Edit(proposal.id, target, True, text, move_destination=move))

    selected = set()
    for proposal in state.proposals:
        if proposal.status not in ("accept", "custom") and not (
            mode == "preview" and proposal.status == "pending"
        ):
            continue
        pid = proposal.id
        if proposal.is_blocking and proposal.status == "pending":
            continue  # Keep the diagnostic visible without selecting it in previews.
        selected.add(pid)
        ops = effective_ops(proposal)
        validate_payload(proposal, ops)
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
            if is_comparison(files[op.anchor.source_file_id].path):
                raise PatchError("read_only", files[op.anchor.source_file_id].path)
            if op.target_anchor is not None:
                checked(op.target_anchor)
            if op.op == "insert":
                insert(proposal, op.target_anchor or op.anchor, op.new_text, move=move)
            elif op.op == "delete":
                add(_Edit(pid, op.anchor, False, ""))
                if op.target_anchor is not None:
                    text = source.text[op.anchor.char_start:op.anchor.char_end]
                    insert(proposal, op.target_anchor, text, move=True)
            elif op.op == "replace" and op.target_anchor is None:
                add(_Edit(pid, op.anchor, op.anchor.char_start == op.anchor.char_end, op.new_text))
            else:
                raise PatchError("invalid_patch", f"Ambiguous operation in {pid}")

    merged = originals.copy()
    reverse = []
    for fid, group in edits.items():
        merged[fid] = _splice(maps[fid], group)
        _validate_splices(maps[fid], merged[fid], group)
        if compute_reverse:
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
