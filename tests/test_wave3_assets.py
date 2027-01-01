"""A review belongs to the data shown at each use, including repeated uses."""

import pytest

from paperstudio.models import PatchOp, Proposal
from paperstudio.service import PaperStudioService


def _review(tmp_path, figure, files, *, replacement=None):
    root = tmp_path / "source"
    source = "\n".join((
        r"\input{definitions}",
        r"\section{Results}",
        r"See Figure~\ref{fig:result} for a width of 5 cm.", "",
        r"\begin{figure}", figure, r"\caption{Width 5 cm.}\label{fig:result}", r"\end{figure}",
        "", "Other measurements span 5 cm.",
    ))
    for name, data in {"main.tex": source.encode(), **files}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    service = PaperStudioService()
    pid = service.open_project(root, tmp_path / "review.paperproject").id
    nodes = service.get_state(pid).nodes
    for key, phrase in (("reader", "See Figure"), ("caption", "Width 5"), ("other", "Other measurements")):
        node = next(n for n in nodes if phrase in n.text)
        text = node.text.replace("5 cm", "6 cm")
        if key == "other" and replacement:
            text += replacement
        patch = PatchOp(op="replace", anchor=node.anchor, new_text=text)
        service.add_proposals(pid, [Proposal(id=key, suggested_ops=[patch])])
        service.decide_proposal(pid, key, "accept")
        signed = service.acknowledge_proposal(pid, key, "Checked the plotted measurements.")
    assert signed.signoffs_top == 3
    assert all(p.approval_status == "author_approved" and p.author_signoff for p in signed.proposals)
    return service, pid, signed, source


def _assert_revoked(previous, state, ids):
    assert state.invalidation["removed_proposal_ids"] == []
    assert state.invalidation["invalidated_signoff_ids"] == ids
    assert state.invalidation["invalidated_approval_ids"] == ids
    assert state.signoffs_top == len(previous.proposals) - len(ids)
    old = {p.id: p for p in previous.proposals}
    for proposal in state.proposals:
        assert proposal.evidence_paths == old[proposal.id].evidence_paths
        if proposal.id in ids:
            assert proposal.author_signoff is None
            assert proposal.status == proposal.author_decision == "pending"
            assert proposal.approval_status == "proposed"
            assert proposal.verification_status == "STALE"
        else:
            assert proposal.author_signoff == old[proposal.id].author_signoff
            assert proposal.approval_status == "author_approved"


_PANELS = (
    r"\graphicspath{{left/}}\includegraphics{panel}"
    r"\graphicspath{{right/}}\includegraphics{panel}"
    r"\graphicspath{\lastdir}\includegraphics{panel}"
)
_PLOTS = (
    r"\begin{tikzpicture}\begin{axis}"
    r"\addplot[solid] table {\firstseries};"
    r"\addplot[dashed] table {\secondseries};"
    r"\end{axis}\end{tikzpicture}"
)
_TABLES = rb"\pgfplotstableread{a.csv}\firstseries\pgfplotstableread{b.csv}\secondseries"
_SWAPPED = rb"\pgfplotstableread{b.csv}\firstseries\pgfplotstableread{a.csv}\secondseries"


@pytest.mark.parametrize("figure,before,after,assets", [
    (_PANELS, rb"\def\lastdir{{left/}}", rb"\def\lastdir{{right/}}", ("left/panel.png", "right/panel.png")),
    (_PLOTS, _TABLES, _SWAPPED, ("a.csv", "b.csv")),
], ids=["third-panel", "swap-solid-dashed"])
def test_rebinding_without_changing_paths_or_bytes_revokes_signed_consumers(
        tmp_path, figure, before, after, assets):
    files = {"definitions.tex": before, **dict.fromkeys(assets, b"x,y\n1,2")}
    service, pid, signed, source = _review(tmp_path, figure, files)
    assert set(assets) <= set(signed.proposals[0].evidence_paths)
    # Earlier unrelated calls can change absolute offsets and global asset ordinals.
    prefix = r"\includegraphics{extra.png}" + "\n"
    shifted = service.sync_external_source(pid, {"main.tex": (prefix + source).encode(), "extra.png": b"new"})
    _assert_revoked(signed, shifted, [])
    changed = service.sync_external_source(pid, {"definitions.tex": after})
    _assert_revoked(shifted, changed, ["caption", "reader"])
    assert service.undo(pid).signoffs_top == 3
    assert service.redo(pid).signoffs_top == 1


def test_drawings_follow_table_bytes_through_nested_inputs(tmp_path):
    files = {
        "definitions.tex": rb"\pgfplotstableread{series.csv}\measurements",
        "plot.tikz": rb"\begin{tikzpicture}\addplot+[solid] table \measurements;\end{tikzpicture}",
        "series.csv": b"x,y\n1,2",
    }
    service, pid, signed, _ = _review(tmp_path, r"\input{plot.tikz}", files)
    assert {"plot.tikz", "series.csv"} <= set(signed.proposals[0].evidence_paths)
    changed = service.sync_external_source(pid, {"series.csv": b"x,y\n1,8"})
    _assert_revoked(signed, changed, ["caption", "reader"])


def test_assets_introduced_only_by_the_proposed_edit_are_ordered(tmp_path):
    files = {"definitions.tex": _TABLES, "a.csv": b"x,y\n1,2", "b.csv": b"x,y\n2,3"}
    service, pid, signed, _ = _review(tmp_path, "Control diagram.", files, replacement=_PLOTS)
    assert {"a.csv", "b.csv"} <= set(signed.proposals[-1].evidence_paths)
    changed = service.sync_external_source(pid, {"definitions.tex": _SWAPPED})
    _assert_revoked(signed, changed, ["other"])


def test_swapping_both_the_plot_order_and_their_bindings_still_changes_each_plot(tmp_path):
    solid = r"\begin{tikzpicture}\addplot[solid] table {\firstseries};\end{tikzpicture}"
    dashed = r"\begin{tikzpicture}\addplot[dashed] table {\secondseries};\end{tikzpicture}"
    files = {"definitions.tex": _TABLES, "a.csv": b"x,y\n1,2", "b.csv": b"x,y\n2,3"}
    service, pid, signed, source = _review(tmp_path, solid + dashed, files)
    changed = service.sync_external_source(pid, {
        "definitions.tex": _SWAPPED,
        "main.tex": source.replace(solid + dashed, dashed + solid).encode(),
    })
    _assert_revoked(signed, changed, ["caption", "reader"])


def test_markdown_reference_images_can_be_rebound_outside_the_edited_node(tmp_path):
    source = ("# Results\n\nWidth 5 cm. ![left][l] ![right][r] ![last][z]\n\n"
              "[l]: a.png\n[r]: b.png\n[z]: a.png\n")
    path = tmp_path / "paper.md"
    path.write_bytes(source.encode())
    for name in ("a.png", "b.png"):
        (tmp_path / name).write_bytes(b"image")
    service = PaperStudioService()
    pid = service.open_project(path, tmp_path / "review.paperproject").id
    node = next(n for n in service.get_state(pid).nodes if "Width 5" in n.text)
    patch = PatchOp(op="replace", anchor=node.anchor, new_text=node.text.replace("5 cm", "6 cm"))
    service.add_proposals(pid, [Proposal(id="width", suggested_ops=[patch])])
    service.decide_proposal(pid, "width", "accept")
    signed = service.acknowledge_proposal(pid, "width", "Checked the panel widths.")
    changed = service.sync_external_source(pid, {path.name: source.replace("[z]: a.png", "[z]: b.png").encode()})
    _assert_revoked(signed, changed, ["width"])
