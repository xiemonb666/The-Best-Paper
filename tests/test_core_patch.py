"""Physical byte splices, projection onto blocks, and exact reversal."""

import random

import pytest

from paperstudio.ingest.common import SourceMap
from paperstudio.models import PatchOp, Project, ProjectState, Proposal, SourceFile, StructuralNode
from paperstudio.patch import PatchError, apply_patches, apply_reverse, render_merged_preview


def manuscript(**texts):
    files, nodes, originals, maps = [], [], {}, {}
    for fid, text in texts.items():
        data = originals[fid] = text.encode()
        source = maps[fid] = SourceMap(data)
        files.append(SourceFile(id=fid, path=f"{fid}.tex", sha256=source.sha256,
                                size_bytes=len(data), occurrence_ids=["first"]))
        nodes.append(StructuralNode(id=f"node-{fid}", type="paragraph", text=text,
                                   order_index=len(nodes), anchor=source.anchor(
                                       fid, 0, len(text), occurrence_id="first", node_id=f"node-{fid}")))
    project = Project(name="Paper", project_dir=".", format="latex", entrypoint=files[0].path)
    return ProjectState(project=project, files=files, nodes=nodes, proposals=[]), originals, maps


def issue(pid, *ops, status="accept", kind="replace", **kwargs):
    return Proposal(id=pid, title=pid, kind=kind, status=status,
                    suggested_ops=list(ops), **kwargs)


def test_modes_preserve_bytes_custom_and_merged_positions():
    text = "\ufeff标题🙂\r\nabcde\n% 注\r\n"
    state, originals, maps = manuscript(main=text)

    def replace(old, new):
        start = text.index(old)
        return PatchOp(op="replace", anchor=maps["main"].anchor("main", start, start + len(old)),
                       new_text=new)

    state.proposals = [
        issue("p", replace("cd", "中文"), status="pending"),
        issue("r", replace("a", "ignored"), status="reject"),
        issue("a", replace("标题", "Title")),
        issue("c", replace("e", "ignored"), status="custom", custom_ops=[replace("e", "后")]),
        issue("later", replace("b", "ignored"), status="deferred"),
    ]
    before = state.model_dump()
    for mode, expected in [("accepted", "abcd后"), ("preview", "ab中文后")]:
        merged = text.replace("标题", "Title").replace("abcde", expected)
        result = apply_patches(state, originals, mode=mode)
        view = render_merged_preview(state, originals, mode=mode)
        assert result.merged == {"main": merged.encode()}
        assert apply_reverse(result.merged, result.reverse_ops) == originals
        assert result.selected_ids == ({"a", "c", "p"} if mode == "preview" else {"a", "c"})
        assert view.files == {"main.tex": merged}
        block, = view.blocks
        assert block.text == merged and block.original_text == text and block.anchor == state.nodes[0].anchor
        assert "".join(s.text for s in block.segments) == merged
        assert [(s.proposal_ids, s.text) for s in block.segments if s.proposal_ids] == [
            (["a"], "Title"), (["p"], expected[2:4]), (["c"], "后")]
    assert originals == {"main": text.encode()} and state.model_dump() == before


def test_overlapping_diagnostics_and_conflicting_mutations():
    state, originals, maps = manuscript(main="abcdef")
    source = maps["main"]
    a, b, c = [source.anchor("main", *span) for span in [(0, 3), (1, 4), (2, 5)]]
    state.proposals = [
        issue("a", status="pending", source_anchors=[a, b]),
        issue("b", PatchOp(op="replace", anchor=c, new_text="Z"), status="pending"),
    ]
    block, = render_merged_preview(state, originals).blocks
    assert [(s.start, s.end, s.text, s.proposal_ids) for s in block.segments] == [
        (0, 2, "ab", ["a"]), (2, 4, "cd", ["a", "b"]), (4, 5, "e", ["b"]), (5, 6, "f", [])]
    state.proposals[0].suggested_ops = [PatchOp(op="delete", anchor=a)]
    with pytest.raises(PatchError, match="patch_conflict"):
        render_merged_preview(state, originals, mode="preview")


def test_move_across_files_and_adjacent_deletes_reverse_after_serialization():
    state, originals, maps = manuscript(main="甲🙂\r\nabc", dest="\nZ")
    move = PatchOp(op="delete", anchor=maps["main"].anchor("main", 0, 4),
                   target_anchor=maps["dest"].anchor("dest", 1, 2))
    state.proposals = [
        issue("move", move, kind="move"),
        issue("cut", *(PatchOp(op="delete", anchor=maps["main"].anchor("main", n, n + 1))
                       for n in (5, 4)), kind="delete"),
    ]
    result = apply_patches(state, originals)
    assert result.merged == {"main": b"c", "dest": "\n甲🙂\r\nZ".encode()}
    reverse = [PatchOp.model_validate_json(op.model_dump_json()) for op in result.reverse_ops]
    assert apply_reverse(result.merged, reverse) == originals
    with pytest.raises(PatchError, match="stale_source"):
        apply_reverse({**result.merged, "dest": b"changed"}, reverse)
    cut, dest = render_merged_preview(state, originals).blocks
    assert cut.text == "c" and "move" in cut.segments[0].badges
    assert "move_src" in cut.segments[0].badges and "move_dst" in dest.segments[1].badges
    assert cut.segments[0].text == "" and cut.segments[0].proposal_ids == ["cut", "move"]
    assert [(s.text, s.proposal_ids) for s in dest.segments if s.proposal_ids] == [
        ("甲🙂\r\n", ["move"])]
    state.proposals[0].status = "pending"
    cut, dest = render_merged_preview(state, originals).blocks
    assert [(s.text, s.proposal_ids) for s in cut.segments if "move_src" in s.badges] == [
        ("甲🙂\r\n", ["move"])]
    assert [(s.text, s.proposal_ids) for s in dest.segments if "move_dst" in s.badges] == [
        ("Z", ["move"])]


def test_repeated_input_is_one_physical_edit_and_two_rendered_occurrences():
    state, originals, maps = manuscript(main="abc")
    state.files[0].occurrence_ids.append("second")
    state.nodes.append(state.nodes[0].model_copy(update={
        "id": "second-node", "order_index": 1, "anchor": maps["main"].anchor(
            "main", 0, 3, occurrence_id="second", node_id="second-node")}))
    span = maps["main"].anchor("main", 0, 1, occurrence_id="first")
    state.proposals = [issue("one", PatchOp(op="replace", anchor=span, new_text="XY"))]
    with pytest.raises(PatchError, match="shared_source"):
        apply_patches(state, originals)
    view = render_merged_preview(state, originals, shared_policy="all_occurrences")
    assert view.warnings and view.files == {"main.tex": "XYbc"}
    assert [b.text for b in view.blocks] == ["XYbc"] * 2
    assert [b.segments[0].proposal_ids for b in view.blocks] == [["one"]] * 2


@pytest.mark.parametrize(("change", "code"), [
    ({"byte_start": 1}, "invalid_anchor"), ({"original_span_sha256": "0" * 64}, "stale_span"),
    ({"source_sha256": "0" * 64}, "stale_source"), ({"occurrence_id": "fake"}, "invalid_anchor"),
])
def test_stale_or_misaligned_anchors(change, code):
    state, originals, maps = manuscript(main="甲abc")
    span = maps["main"].anchor("main", 1, 2).model_copy(update=change)
    state.proposals = [issue("x", PatchOp(op="replace", anchor=span, new_text="Y"))]
    with pytest.raises(PatchError) as exc:
        apply_patches(state, originals)
    assert exc.value.code == code


def test_protected_nodes_cannot_be_bypassed_by_omitting_node_id():
    state, originals, maps = manuscript(main="abc")
    state.nodes[0].read_only = True
    span = maps["main"].anchor("main", 1, 2)
    state.proposals = [issue("x", PatchOp(op="insert", anchor=span, new_text="!"), kind="insert")]
    with pytest.raises(PatchError, match="read_only"):
        apply_patches(state, originals)
    state.nodes[0].read_only = False
    state.files[0].read_only = True
    with pytest.raises(PatchError, match="read_only"):
        apply_patches(state, originals)
    state.files[0].read_only = False
    with pytest.raises(PatchError, match="stale_source"):
        apply_patches(state, {"main": b"def"})


def test_randomized_disjoint_splices_against_string_oracle():
    rng = random.Random(1024)
    for _ in range(50):
        text = "a🙂bc\r\n二三d\ne"
        state, originals, maps = manuscript(main=text)
        expected = ""
        ops = []
        for i in range(len(text) + 1):
            if rng.randrange(3) == 0:
                ops.append(PatchOp(op="insert", anchor=maps["main"].anchor("main", i, i),
                                   new_text="步"))
                expected += "步"
            if i == len(text):
                break
            new = rng.choice([text[i], "", "🙂甲"])
            expected += new
            if new != text[i]:
                ops.append(PatchOp(op="replace" if new else "delete",
                                   anchor=maps["main"].anchor("main", i, i + 1), new_text=new))
        rng.shuffle(ops)
        state.proposals = [issue("edit", *ops)]
        result = apply_patches(state, originals)
        assert result.merged["main"] == expected.encode()
        assert apply_reverse(result.merged, result.reverse_ops) == originals
        assert render_merged_preview(state, originals).blocks[0].text == expected


def test_gap_and_empty_manuscript_insertions_remain_visible():
    state, originals, maps = manuscript(main="A\n\nB", empty="")
    state.nodes = [
        StructuralNode(id=text, type="paragraph", order_index=i, text=text,
                       anchor=maps["main"].anchor("main", pos, pos + 1, occurrence_id="first"))
        for i, (text, pos) in enumerate([("A", 0), ("B", 3)])]
    state.proposals = [issue("insert",
        PatchOp(op="insert", anchor=state.nodes[0].anchor,
                target_anchor=maps["main"].anchor("main", 2, 2), new_text="C"),
        PatchOp(op="insert", anchor=maps["empty"].anchor("empty", 0, 0), new_text="D"),
        kind="insert")]
    view = render_merged_preview(state, originals)
    assert [b.text for b in view.blocks] == ["A", "\nC\n", "B", "D"]
    assert [s.text for b in view.blocks for s in b.segments if s.proposal_ids] == ["C", "D"]
    assert view.files == {"main.tex": "A\nC\nB", "empty.tex": "D"}


def test_reject_colliding_insertions_and_interior_move():
    state, originals, maps = manuscript(main="abcd")
    source = maps["main"]
    point = source.anchor("main", 1, 1)
    state.proposals = [issue("one", PatchOp(op="insert", anchor=point, new_text="1")),
                       issue("two", PatchOp(op="replace", anchor=point, new_text="2"))]
    with pytest.raises(PatchError, match="patch_conflict"):
        apply_patches(state, originals)
    state.proposals = [issue("move", PatchOp(op="delete", anchor=source.anchor("main", 0, 3),
                                            target_anchor=point), kind="move")]
    with pytest.raises(PatchError, match="patch_conflict"):
        apply_patches(state, originals)


def test_merge_and_split_across_node_boundaries():
    state, originals, maps = manuscript(main="One\n\nTwo")
    source = maps["main"]
    state.nodes = [
        StructuralNode(id=text, type="paragraph", order_index=i, text=text,
                       anchor=source.anchor("main", pos, pos + 3, occurrence_id="first"))
        for i, (text, pos) in enumerate([("One", 0), ("Two", 5)])]
    for kind, new in [("merge", "Together"), ("split", "First\n\nNext\n\nLast")]:
        state.proposals = [issue("x", PatchOp(op="replace", anchor=source.anchor("main", 0, 8),
                                              new_text=new), kind=kind)]
        view = render_merged_preview(state, originals)
        assert [b.text for b in view.blocks] == [new, ""]
        assert view.files == {"main.tex": new}
        result = apply_patches(state, originals)
        assert apply_reverse(result.merged, result.reverse_ops) == originals


def test_offline_verbatim_diagnostics_can_overlap_edits():
    state, originals, maps = manuscript(main="abcdef")
    source = maps["main"]
    state.proposals = [
        issue("review", PatchOp(op="replace", anchor=source.anchor("main", 1, 5),
                                 new_text="bcde"), status="pending"),
        issue("edit", PatchOp(op="replace", anchor=source.anchor("main", 2, 4),
                               new_text="X")),
    ]
    result = apply_patches(state, originals, mode="preview")
    assert result.merged["main"] == b"abXef"
    assert apply_reverse(result.merged, result.reverse_ops) == originals
    block, = render_merged_preview(state, originals, mode="preview").blocks
    assert [(s.text, s.proposal_ids) for s in block.segments if s.proposal_ids] == [
        ("b", ["review"]), ("X", ["edit", "review"]), ("e", ["review"]),
    ]
    state.files[0].occurrence_ids.append("second")
    state.proposals.pop()
    assert apply_patches(state, originals, mode="preview").merged == originals

