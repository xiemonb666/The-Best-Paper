"""Byte-preserving edits and occurrence-aware projection onto manuscript blocks."""

from random import Random

import pytest

from paperstudio.ingest import SourceMap, ingest
from paperstudio.models import PatchOp, Project, ProjectState, Proposal, StructuralNode
from paperstudio.patch import PatchError, apply_patches, apply_reverse, engine, render_merged_preview


def draft(tmp_path, text):
    path = tmp_path / "draft.md"
    path.write_bytes(text.encode())
    doc = ingest(path)
    project = Project(name="Draft", project_dir=str(tmp_path), format=doc.format, entrypoint=path.name)
    return ProjectState(project=project, files=doc.files, nodes=doc.nodes), doc.objects


def test_no_reverse_preserves_preview_and_never_constructs_inverse(tmp_path, monkeypatch):
    state, originals = draft(tmp_path, "First.\r\n\r\nSecond.\r\n")
    first, second = state.nodes
    state.proposals = [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=first.anchor, new_text="One.\nTwo.\r\nThree."),
        PatchOp(op="replace", anchor=second.anchor, new_text=second.text),
        PatchOp(op="insert", anchor=second.anchor, new_text="Earlier.\n\n"),
    ])]
    expected = b"One.\r\nTwo.\r\nThree.\r\n\r\nEarlier.\r\n\r\nSecond.\r\n"
    patch = apply_patches(state, originals)
    assert patch.merged[first.anchor.source_file_id] == expected
    assert patch.change_counts(originals) == (1, 2)
    assert apply_reverse(patch.merged, patch.reverse_ops) == originals
    monkeypatch.setattr(engine, "_inverse", lambda *args: pytest.fail("unexpected inverse"))
    preview = apply_patches(state, originals, compute_reverse=False)
    assert not preview.reverse_ops and preview.edits == patch.edits and preview.merged == patch.merged
    assert render_merged_preview(state, originals).files["draft.md"].encode() == expected


def test_normalized_no_op_and_empty_splices_do_not_count(tmp_path):
    state, originals = draft(tmp_path, "A\r\nB\r\n\r\nC")
    fid = state.files[0].id
    source = SourceMap(originals[fid])
    state.proposals = [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=source.anchor(fid, 0, 4), new_text="A\nB"),
        PatchOp(op="insert", anchor=source.anchor(fid, 5, 5), new_text=""),
    ])]
    result = apply_patches(state, originals)
    assert result.change_counts(originals) == (0, 0) and result.merged == originals
    state.proposals[0].suggested_ops.append(
        PatchOp(op="replace", anchor=state.nodes[-1].anchor, new_text="D"))
    assert apply_patches(state, originals).change_counts(originals) == (1, 1)


@pytest.mark.parametrize("explicit_insert", [False, True])
def test_after_move_uses_target_paragraph_end_and_separator(tmp_path, explicit_insert):
    state, originals = draft(tmp_path, "Moved.\r\n\r\nTarget.\r\n\r\nLast.")
    moved, target, last = state.nodes
    fid = moved.anchor.source_file_id
    if explicit_insert:
        a = target.anchor
        start = SourceMap(originals[fid]).anchor(
            fid, a.char_start, a.char_start, occurrence_id=a.occurrence_id, node_id=target.id)
        ops = [PatchOp(op="delete", anchor=moved.anchor),
               PatchOp(op="insert", anchor=start, new_text="Moved.\n\n")]
    else:
        ops = [PatchOp(op="delete", anchor=moved.anchor, target_anchor=target.anchor)]
    state.proposals = [Proposal(kind="move", status="accept", move_position="after", suggested_ops=ops)]
    patch = apply_patches(state, originals)
    assert patch.merged[fid] == b"\r\n\r\nTarget.\r\n\r\nMoved.\r\n\r\nLast."
    assert patch.change_counts(originals) == (1, 2)
    assert apply_reverse(patch.merged, patch.reverse_ops) == originals
    blocks = render_merged_preview(state, originals).blocks
    assert blocks[1].text == "Target.\r\n\r\nMoved." and blocks[2].text == last.text
    assert "move_src" in blocks[0].segments[0].badges and "move_dst" in blocks[1].segments[-1].badges


def test_inline_after_move_keeps_exact_spacing(tmp_path):
    state, originals = draft(tmp_path, "abcde")
    fid = state.files[0].id
    src = SourceMap(originals[fid])
    state.proposals = [Proposal(kind="move", status="accept", move_position="after", suggested_ops=[
        PatchOp(op="delete", anchor=src.anchor(fid, 0, 1), target_anchor=src.anchor(fid, 2, 4)),
    ])]
    patch = apply_patches(state, originals)
    assert patch.merged[fid] == b"bcdae"
    assert apply_reverse(patch.merged, patch.reverse_ops) == originals


@pytest.mark.parametrize("lo,hi,node_id", [(10, 10, None), (0, 5, None), (22, 23, "outer")])
def test_protected_lookup_preserves_nested_ranges_and_named_nodes(tmp_path, lo, hi, node_id):
    state, originals = draft(tmp_path, "123456789012345678901234")
    fid = state.files[0].id
    src = SourceMap(originals[fid])
    for name, a, b in (("inner", 5, 6), ("outer", 3, 20), ("duplicate", 5, 6)):
        state.nodes.append(StructuralNode(
            id=name, type="other", read_only=True, anchor=src.anchor(fid, a, b), text=src.text[a:b]))
    state.proposals = [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=src.anchor(fid, lo, hi, node_id=node_id), new_text="!")])]
    with pytest.raises(PatchError, match="read_only"):
        apply_patches(state, originals)


def test_sweep_matches_per_character_oracle_across_occurrences(tmp_path):
    state, originals = draft(tmp_path, "\n\n".join(f"Block {i}." for i in range(50)))
    file = state.files[0]
    fid = file.id
    source = SourceMap(originals[fid])
    file.occurrence_ids.append("repeat")
    nodes = list(state.nodes)
    for node in reversed(nodes):
        anchor = node.anchor.model_copy(update={"occurrence_id": "repeat"})
        state.nodes.append(node.model_copy(update={
            "id": "again-" + node.id, "order_index": len(state.nodes), "anchor": anchor}))
    rng = Random(17)
    for i in range(80):
        lo = rng.randrange(len(source.text))
        hi = min(lo + rng.randrange(1, 70), len(source.text))
        occurrence = rng.choice(["", *file.occurrence_ids])
        anchor = source.anchor(fid, lo, hi, occurrence_id=occurrence)
        state.proposals.append(Proposal(id=str(i), status="pending", source_anchors=[anchor]))
    blocks = render_merged_preview(state, originals).blocks
    assert [b.node_id for b in blocks] == [n.id for n in state.nodes]
    for block in blocks:
        a = block.anchor
        for segment in block.segments:
            for pos in range(a.char_start + segment.start, a.char_start + segment.end):
                expected = sorted(
                    p.id for p in state.proposals for mark in p.source_anchors
                    if mark.occurrence_id in ("", a.occurrence_id) and mark.char_start <= pos < mark.char_end
                )
                assert segment.proposal_ids == expected
