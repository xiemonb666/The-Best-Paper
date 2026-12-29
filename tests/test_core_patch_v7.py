"""Compound operations on parsed source files and their exact inverses."""

import pytest

from paperstudio.ingest import SourceMap, ingest
from paperstudio.models import PatchOp, Project, ProjectState, Proposal
from paperstudio.patch import PatchError, apply_patches, apply_reverse, render_merged_preview


def manuscript(tmp_path, text, suffix="tex"):
    path = tmp_path / f"main.{suffix}"
    path.write_bytes(text.encode())
    doc = ingest(path)
    project = Project(name="Draft", project_dir=str(tmp_path), format=doc.format, entrypoint=path.name)
    state = ProjectState(project=project, files=doc.files, nodes=doc.nodes)
    return state, doc.objects


def point(node, data, offset=0):
    a = node.anchor
    pos = a.char_start + offset
    return SourceMap(data[a.source_file_id]).anchor(
        a.source_file_id, pos, pos, occurrence_id=a.occurrence_id, node_id=node.id)


def test_merge_implicit_and_explicit_secondary_spans_round_trip(tmp_path):
    text = "First.\r\n\r\nKeep me.\r\n\r\n二.\r\n\r\nLast 🙂."
    state, data = manuscript(tmp_path, text, "md")
    first, keep, second, last = state.nodes
    pid = "merge"
    proposal = Proposal(
        id=pid, kind="merge", source_anchors=[first.anchor, second.anchor, last.anchor],
        suggested_ops=[PatchOp(op="replace", anchor=first.anchor, new_text="Combined."),
                       PatchOp(op="delete", anchor=last.anchor)])
    state.proposals = [proposal]
    before = state.model_dump()
    assert apply_patches(state, data).merged == data
    patch = apply_patches(state, data, mode="preview")
    fid = first.anchor.source_file_id
    assert patch.merged[fid] == b"Combined.\r\n\r\nKeep me.\r\n\r\n\r\n\r\n"
    assert [edit.proposal_id for edit in patch.edits[fid]] == [pid] * 3
    blocks = render_merged_preview(state, data, mode="preview").blocks
    assert [b.text for b in blocks] == ["Combined.", keep.text, "", ""]
    assert blocks[-1].segments[0].proposal_ids == [pid]
    assert apply_reverse(patch.merged, patch.reverse_ops) == data
    assert state.model_dump() == before

    proposal.status = "custom"
    proposal.custom_ops = [PatchOp(op="replace", anchor=first.anchor, new_text="Custom.")]
    changed = apply_patches(state, data)
    assert changed.merged[fid] == patch.merged[fid].replace(b"Combined.", b"Custom.")
    assert apply_reverse(changed.merged, changed.reverse_ops) == data


def test_merge_target_across_files_and_conflicting_edit_are_atomic(tmp_path):
    (tmp_path / "part.tex").write_bytes("Absorbed 字.".encode())
    state, data = manuscript(tmp_path, "Primary.\n\\input{part}\n")
    first, last = state.nodes[0], state.nodes[-1]
    assert first.anchor.source_file_id != last.anchor.source_file_id
    state.proposals = [Proposal(
        kind="merge", status="accept", suggested_ops=[
            PatchOp(op="replace", anchor=first.anchor, target_anchor=last.anchor, new_text="Both.")])]
    result = apply_patches(state, data)
    assert result.merged[first.anchor.source_file_id] == b"Both.\n\\input{part}\n"
    assert result.merged[last.anchor.source_file_id] == b""
    assert apply_reverse(result.merged, result.reverse_ops) == data
    state.proposals.append(Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=last.anchor, new_text="Alternative.")]))
    snapshot = state.model_dump(), data.copy()
    with pytest.raises(PatchError, match="patch_conflict"):
        apply_patches(state, data)
    assert (state.model_dump(), data) == snapshot


def test_merge_validates_absorbed_anchors_and_protected_nodes(tmp_path):
    state, data = manuscript(tmp_path, "Primary.\n\nSecondary.\n\\end{document}")
    first, second, end = state.nodes
    proposal = Proposal(
        kind="merge", status="accept", source_anchors=[first.anchor, end.anchor],
        suggested_ops=[PatchOp(op="replace", anchor=first.anchor, new_text="Both.")])
    state.proposals = [proposal]
    with pytest.raises(PatchError, match="read_only"):
        apply_patches(state, data)
    proposal.source_anchors[1] = second.anchor.model_copy(update={"original_span_sha256": "0" * 64})
    with pytest.raises(PatchError, match="stale_span"):
        apply_patches(state, data)


def test_shared_heading_destination_resolves_after_label_and_comment(tmp_path):
    text = ("甲🙂.\r\n\r\nSecond.\r\n\r\n\\section{Results}\\label{sec:r}\r\n"
            "% keep with header\r\nBody.\r\n\\end{document}")
    state, data = manuscript(tmp_path, text)
    first, second, heading, comment, body, end = state.nodes
    dst = point(heading, data)
    state.proposals = [
        Proposal(id="z", kind="move", status="accept", suggested_ops=[
            PatchOp(op="delete", anchor=second.anchor),
            PatchOp(op="insert", anchor=dst, target_anchor=dst, new_text="Second.\r\n\r\n")]),
        Proposal(id="a", kind="move", status="accept", suggested_ops=[
            PatchOp(op="delete", anchor=first.anchor, target_anchor=heading.anchor)]),
    ]
    patch = apply_patches(state, data)
    fid = heading.anchor.source_file_id
    assert patch.merged[fid].decode() == (
        "\r\n\r\n\r\n\r\n\\section{Results}\\label{sec:r}\r\n% keep with header\r\n"
        "Second.\r\n\r\n甲🙂.\r\n\r\nBody.\r\n\\end{document}")
    assert [e.start for e in patch.edits[fid] if e.insert] == [body.anchor.char_start] * 2
    assert apply_reverse(patch.merged, patch.reverse_ops) == data
    blocks = render_merged_preview(state, data).blocks
    assert [blocks[i].text for i in (2, 3, 5)] == [heading.text, comment.text, end.text]
    assert [(s.text, s.proposal_ids) for s in blocks[4].segments if "move_dst" in s.badges] == [
        ("Second.\r\n\r\n", ["z"]), ("甲🙂.\r\n\r\n", ["a"])]

    # Sharing between two moves must not relax collisions with normal inserts.
    state.proposals.append(Proposal(kind="insert", status="accept", suggested_ops=[
        PatchOp(op="insert", anchor=point(body, data), new_text="Ambiguous.")]))
    with pytest.raises(PatchError, match="patch_conflict"):
        apply_patches(state, data)


@pytest.mark.parametrize(("suffix", "prefix", "boundary"), [
    ("md", "# A\n\n", "# B\n\nBody."), ("tex", "\\section{A}\n", "\\end{document}"),
])
def test_move_does_not_cross_empty_section_boundary(tmp_path, suffix, prefix, boundary):
    state, data = manuscript(tmp_path, "Note.\n\n" + prefix + boundary, suffix)
    first, heading = state.nodes[:2]
    state.proposals = [Proposal(kind="move", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=first.anchor, target_anchor=heading.anchor)])]
    result = apply_patches(state, data)
    assert result.merged[first.anchor.source_file_id].decode() == (
        "\n\n" + prefix + "Note.\n\n" + boundary)
    assert apply_reverse(result.merged, result.reverse_ops) == data


def test_heading_move_precedes_included_body_without_modifying_shared_file(tmp_path):
    (tmp_path / "shared.tex").write_bytes(b"Body.")
    state, data = manuscript(
        tmp_path, "Note.\n\n\\section{A}\n\\input{shared}\n\\section{B}\n\\input{shared}")
    first, heading = state.nodes[:2]
    state.proposals = [Proposal(kind="move", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=first.anchor, target_anchor=heading.anchor)])]
    result = apply_patches(state, data)
    updated = result.merged[first.anchor.source_file_id].decode()
    assert updated.index("\\section{A}") < updated.index("Note.") < updated.index("\\input{shared}")
    assert result.merged[state.files[1].id] == b"Body."
    assert apply_reverse(result.merged, result.reverse_ops) == data


def test_multiple_moves_before_same_body_replacement_keep_proposal_order(tmp_path):
    state, data = manuscript(tmp_path, "A B C End.", "md")
    fid = state.files[0].id
    source = SourceMap(data[fid])
    destination = source.anchor(fid, 6, 10)
    state.proposals = [
        Proposal(kind="move", status="accept", suggested_ops=[
            PatchOp(op="delete", anchor=source.anchor(fid, start, start + 2),
                    target_anchor=destination)])
        for start in (4, 0, 2)]
    state.proposals.insert(1, Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=destination, new_text="Done.")]))
    result = apply_patches(state, data)
    assert result.merged[fid] == b"C A B Done."
    assert apply_reverse(result.merged, result.reverse_ops) == data
    assert render_merged_preview(state, data).blocks[0].text == "C A B Done."


def test_only_zero_width_insert_at_document_terminator_is_permitted(tmp_path):
    text = "\\begin{document}\nBody.\n\\end{document}\n"
    state, data = manuscript(tmp_path, text)
    begin, _, end = state.nodes
    assert begin.read_only and end.read_only
    op = PatchOp(op="insert", anchor=point(end, data), new_text="Afterword.\n")
    state.proposals = [Proposal(kind="insert", status="accept", suggested_ops=[op])]
    patch = apply_patches(state, data)
    assert patch.merged[end.anchor.source_file_id] == text.replace(
        "\\end", "Afterword.\n\\end").encode()
    assert apply_reverse(patch.merged, patch.reverse_ops) == data
    for anchor in [point(begin, data), point(end, data, 1), end.anchor]:
        op.anchor = anchor
        with pytest.raises(PatchError, match="read_only"):
            apply_patches(state, data)
