"""Exercise scoped asset dependencies across real source snapshots."""

import pytest

from paperstudio.ingest import ingest
from paperstudio.manuscript.grounding import ground_proposals, grounding_blockers, reconcile_sources
from paperstudio.models import (
    AuthorSignOff, BidirectionalClaimAudit, PatchOp, Project, ProjectState, Proposal,
)


def _parse(root, source, assets, *, single=False):
    for path, data in {"main.tex": source.encode(), **assets}.items():
        target = root / path
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(data)
    bundle = ingest(root / "main.tex" if single else root)
    project = Project(format="latex", name="Review", project_dir=str(root), entrypoint=bundle.entrypoint)
    return ProjectState(project=project, nodes=bundle.nodes, files=bundle.files), bundle.objects


def _sign(state, key, phrase, *, occurrence=0, replacement=None):
    node = [n for n in state.nodes if phrase in n.text][occurrence]
    proposal = Proposal(
        id=key, status="accept", approval_status="author_approved", author_decision="accepted",
        author_signoff=AuthorSignOff(pair_sha256="0" * 64, codes=["number_drift"], reason="Checked data"),
        source_anchors=[node.anchor], suggested_ops=[PatchOp(
            op="replace", anchor=node.anchor, new_text=replacement or node.text.replace("5 cm", "6 cm"),
        )],
    )
    state.proposals.append(proposal)
    return proposal


def _paper(graphic, preamble="", *, reference=r"\ref{fig:chart}"):
    return "\ufeff" + "\r\n".join((
        preamble, r"\section{Results}", f"See Figure~{reference}, measured at 5 cm.", "",
        r"\begin{figure}", graphic, r"\caption{Width 5 cm.}\label{fig:chart}", r"\end{figure}",
        "", "Other results span 5 cm.",
    ))


@pytest.mark.parametrize("preamble,graphic,used,decoy,extra", [
    (r"\graphicspath{{used/}{old/}}", r"\includegraphics{panel}", "used/panel.pdf", "old/panel.pdf", {}),
    ("", r"\iffalse\iftrue\includegraphics{old}\fi\else\includegraphics{used}\fi",
     "used.pdf", "old.pdf", {}),
    (r"\newcommand{\Stem}{used}\providecommand{\Stem}{old}"
     r"\DeclareRobustCommand{\showplot}[1]{\includegraphics{\Stem#1.pdf}}",
     r"\showplot{A}", "usedA.pdf", "oldA.pdf", {}),
    (r"\input{z}\input{a}", r"\showplot",
     "used.pdf", "old.pdf", {"z.tex": rb"\def\showplot{\includegraphics{old}}",
                             "a.tex": rb"\renewcommand{\showplot}{\includegraphics{used}}"}),
    (r"\def\plotname{old}", r"{\def\plotname{used}\includegraphics{\plotname}}", "used.pdf", "old.pdf", {}),
    (r"\def\plotname{old}{\gdef\plotname{used}}", r"\includegraphics{\plotname}", "used.pdf", "old.pdf", {}),
    (r"\NewDocumentCommand{\panel}{m m}{\includegraphics{#1/#2}}", r"\panel{used}{chart}",
     "used/chart.png", "old/chart.png", {}),
    ("", r"\begin{tikzpicture}\begin{axis}\ifnum0=1\addplot table {old.csv};"
     r"\else\addplot table[x=a,y=b] {used.csv};\fi\end{axis}\end{tikzpicture}",
     "used.csv", "old.csv", {}),
    ("", r"\input{drawing.tikz}", "used.csv", "old.csv",
     {"drawing.tikz": rb"\begin{tikzpicture}\addplot table {used.csv};\end{tikzpicture}"}),
    ("", r"\input{used.tikz}", "used.tikz", "old.tikz", {}),
    ("", r"\pgfplotstableread[col sep=comma]{used.csv}\data", "used.csv", "old.csv", {}),
    (r"\pgfplotstableread{used.csv}\data",
     r"\begin{tikzpicture}\addplot table {\data};\end{tikzpicture}", "used.csv", "old.csv", {}),
])
def test_active_asset_changes_revoke_only_caption_and_reader(tmp_path, preamble, graphic, used, decoy, extra):
    source = _paper(graphic, preamble)
    files = {used: b"a,b\n1,2", decoy: b"old", **extra}
    state, old = _parse(tmp_path, source, files)
    caption = _sign(state, "caption", "Width 5")
    reader = _sign(state, "reader", "See Figure")
    other = _sign(state, "other", "Other results")
    ground_proposals(state, old)
    for p in (caption, reader):
        assert used in p.evidence_paths
        assert decoy not in p.evidence_paths
    assert other.evidence_paths == ["main.tex"]
    snapshot = state.model_dump_json()
    for changed, affected in [(decoy, []), (used, ["caption", "reader"])]:
        fresh, new = _parse(tmp_path, source, {**files, changed: b"a,b\n3,4"})
        reconcile_sources(state, fresh, old, new)
        assert fresh.invalidation["changed_files"] == [changed]
        assert fresh.invalidation["invalidated_signoff_ids"] == affected
        assert fresh.invalidation["invalidated_approval_ids"] == affected
        assert fresh.invalidation["removed_proposal_ids"] == []
        assert {p.id for p in fresh.proposals if p.verification_status == "STALE"} == set(affected)
        assert all(bool(p.author_signoff) == (p.id not in affected) for p in fresh.proposals)
        assert state.model_dump_json() == snapshot


def test_repeated_include_retains_the_scope_of_each_use(tmp_path):
    source = r"\def\variant{first}\input{shared}\def\variant{second}\input{shared}"
    files = {"shared.tex": rb"\begin{figure}\includegraphics{\variant}\caption{Width 5 cm.}\end{figure}",
             "first.png": b"one", "second.png": b"two"}
    state, old = _parse(tmp_path, source, files)
    for i in range(2):
        _sign(state, f"edit{i}", "Width 5", occurrence=i)
    ground_proposals(state, old)
    first, second = state.proposals
    assert first.evidence_paths == ["first.png", "shared.tex"]
    assert second.evidence_paths == ["second.png", "shared.tex"]
    fresh, new = _parse(tmp_path, source, {**files, "first.png": b"changed"})
    reconcile_sources(state, fresh, old, new)
    assert fresh.invalidation["invalidated_signoff_ids"] == ["edit0"]


def test_scoped_new_reference_and_macro_label_do_not_follow_a_disabled_decoy(tmp_path):
    source = _paper(r"\includegraphics{used}", r"\newcommand{\chartref}{\ref{fig:chart}}",
                    reference=r"\chartref")
    source += r"\begin{figure}\includegraphics{old}\label{fig:old}\end{figure}"
    state, objects = _parse(tmp_path, source, {"used.png": b"a", "old.png": b"b"})
    _sign(state, "macro", "See Figure")
    _sign(state, "new", "Other results",
          replacement=r"See \iffalse\ref{fig:old}\else\chartref\fi for the result.")
    ground_proposals(state, objects)
    assert all(p.evidence_paths == ["main.tex", "used.png"] for p in state.proposals)


def test_retargeting_a_reference_rebuilds_the_computed_claim_edges(tmp_path):
    source = _paper(r"\includegraphics{first}", r"\newcommand{\chartref}{\ref{fig:chart}}",
                    reference=r"\chartref")
    source += r"\begin{figure}\includegraphics{second}\label{fig:next}\end{figure}"
    files = {"first.png": b"a", "second.png": b"b"}
    state, old = _parse(tmp_path, source, files)
    reader = _sign(state, "reader", "See Figure")
    ground_proposals(state, old)
    assert reader.evidence_paths == ["first.png", "main.tex"]
    fresh, new = _parse(tmp_path, source.replace(r"\ref{fig:chart}", r"\ref{fig:next}"), files)
    reconcile_sources(state, fresh, old, new)
    assert fresh.invalidation["invalidated_signoff_ids"] == ["reader"]
    assert fresh.proposals[0].evidence_paths == ["main.tex", "second.png"]
    snapshot = fresh.model_dump_json()
    ground_proposals(fresh, new)
    assert fresh.model_dump_json() == snapshot


def test_missing_data_blocks_the_candidate_even_without_any_edits(tmp_path):
    source = _paper(r"\input{drawing.tikz}")
    files = {"drawing.tikz": rb"\addplot table {used.csv};", "used.csv": b"a,b\n1,2"}
    state, objects = _parse(tmp_path, source, files, single=True)
    assert {f.path for f in state.files} >= set(files)
    audit = BidirectionalClaimAudit()
    assert not grounding_blockers(state, objects, set(), audit)
    candidate = {"main.tex": source.encode(), "drawing.tikz": files["drawing.tikz"]}
    reason, = grounding_blockers(state, objects, set(), audit, candidate_files=candidate)
    assert reason.code == "unresolved_tex_asset"
    assert reason.details["assets"][0]["name"] == "used.csv"
    candidate["drawing.tikz"] = rb"\iffalse\addplot table {used.csv};\fi"
    assert not grounding_blockers(state, objects, set(), audit, candidate_files=candidate)


def test_service_cannot_issue_verified_release_with_missing_table(tmp_path):
    from paperstudio.service import PaperStudioService

    path = tmp_path / "main.tex"
    path.write_bytes(rb"\section{Results}The measurements.\begin{figure}"
                     rb"\begin{tikzpicture}\addplot table{lost.csv};\end{tikzpicture}"
                     rb"\caption{Measured widths.}\end{figure}")
    service = PaperStudioService()
    pid = service.open_project(path, tmp_path / "review.paperproject").id
    result = service.assess_candidate(pid)
    assert not result.verified_eligible
    assert any(reason.code == "unresolved_tex_asset" for reason in result.blocking_reasons)
    with pytest.raises(ValueError):
        service.certify_release(pid)


def test_service_sync_keeps_then_revokes_signed_reviews_as_csv_bytes_change(tmp_path):
    from paperstudio.service import PaperStudioService

    source = _paper(r"\input{chart.tikz}")
    root = tmp_path / "source"
    root.mkdir()
    (root / "main.tex").write_bytes(source.encode())
    (root / "chart.tikz").write_bytes(rb"\iffalse\addplot table {old.csv};\else\addplot table {used.csv};\fi")
    for name in ("used.csv", "old.csv"):
        (root / name).write_bytes(b"x,y\n1,2")
    service = PaperStudioService()
    pid = service.open_project(root, tmp_path / "review.paperproject").id
    state = service.get_state(pid)
    for key, phrase in (("reader", "See Figure"), ("caption", "Width 5")):
        node = next(n for n in state.nodes if phrase in n.text)
        change = PatchOp(op="replace", anchor=node.anchor, new_text=node.text.replace("5 cm", "6 cm"))
        service.add_proposals(pid, [Proposal(id=key, suggested_ops=[change])])
        service.decide_proposal(pid, key, "accept")
        service.acknowledge_proposal(pid, key, "Checked against the data.")
    unchanged = service.sync_external_source(pid, {"old.csv": b"x,y\n3,4"})
    assert unchanged.signoffs_top == 2 and not unchanged.invalidation["affected_proposal_ids"]
    changed = service.sync_external_source(pid, {"used.csv": b"x,y\n3,4"})
    assert changed.signoffs_top == 0
    assert changed.invalidation["invalidated_signoff_ids"] == ["caption", "reader"]
    assert service.undo(pid).signoffs_top == 2
