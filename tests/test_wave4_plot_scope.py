"""A plotted file is evidence for both the caption and its readers."""

from hashlib import sha256

import pytest

from paperstudio.ingest import ingest
from paperstudio.ingest._tex_scope import analyze_tex
from paperstudio.manuscript.asset_scope import TexEvidence, asset_blockers
from paperstudio.manuscript.grounding import reconcile_sources
from paperstudio.models import PatchOp, Project, ProjectState, Proposal
from paperstudio.service import PaperStudioService


_ORIGINAL = b"0 83\n1 54\n"
_TIKZ = r"\begin{tikzpicture}\draw plot file {data.dat};\end{tikzpicture}"
_PGFPLOTS = (
    r"\begin{tikzpicture}\begin{axis}\addplot file {data.dat};\end{axis}\end{tikzpicture}"
)


def _review(tmp_path, drawing, files, *, preamble=""):
    source = "\n".join((
        preamble, r"\section{Results}",
        r"See Figure~\ref{fig:result} for the latency of 83 ms.", "",
        r"\begin{figure}", drawing, r"\caption{Latency 83 ms.}\label{fig:result}", r"\end{figure}",
        "", "Other tasks take 83 ms.",
    ))
    entry = tmp_path / "main.tex"
    entry.write_bytes(source.encode())
    for path, data in files.items():
        (tmp_path / path).write_bytes(data)
    service = PaperStudioService()
    pid = service.open_project(entry, tmp_path / "review.paperproject").id
    nodes = service.get_state(pid).nodes
    for key, phrase in (("caption", "Latency 83"), ("reader", "See Figure"), ("other", "Other tasks")):
        node = next(n for n in nodes if phrase in n.text)
        op = PatchOp(op="replace", anchor=node.anchor, new_text=node.text.replace("83 ms", "62 ms"))
        service.add_proposals(pid, [Proposal(id=key, suggested_ops=[op])])
        service.decide_proposal(pid, key, "accept")
        signed = service.acknowledge_proposal(pid, key, "Checked the measurements.")
    assert signed.signoffs_top == 3
    assert all("number_drift" in p.author_signoff.codes for p in signed.proposals)
    return service, signed


def _assert_revoked(signed, changed):
    assert changed.invalidation["removed_proposal_ids"] == []
    assert changed.invalidation["invalidated_signoff_ids"] == ["caption", "reader"]
    assert changed.invalidation["invalidated_approval_ids"] == ["caption", "reader"]
    assert changed.signoffs_top == 1
    for p in changed.proposals:
        if p.id == "other":
            assert p.author_signoff == next(q.author_signoff for q in signed.proposals if q.id == "other")
            assert p.approval_status == "author_approved"
        else:
            assert p.status == p.author_decision == "pending"
            assert p.approval_status == "proposed"
            assert p.verification_status == "STALE"
            assert p.author_signoff is None


@pytest.mark.parametrize("drawing,external,command", [
    (_TIKZ, None, "plot"),
    (_TIKZ, "chart.tikz", "plot"),
    (_TIKZ, "chart.pgf", "plot"),
    (_PGFPLOTS, None, "addplot"),
], ids=["inline-tikz", "input-tikz", "input-pgf", "pgfplots"])
def test_plotted_bytes_and_deletion_revoke_number_waivers(tmp_path, drawing, external, command):
    files = {"data.dat": _ORIGINAL}
    if external:
        files[external] = drawing.encode()
        drawing = rf"\input{{{external}}}"
    service, signed = _review(tmp_path, drawing, files)
    for p in signed.proposals:
        assert ("data.dat" in p.evidence_paths) == (p.id != "other")
    old = {f.id: (tmp_path / f.path).read_bytes() for f in signed.files}
    evidence = TexEvidence(signed, old)
    use, = [binding for binding in evidence.bindings if binding.path == "data.dat"]
    assert (use.file, use.command) == (external or "main.tex", command)
    assert use.content_sha256 == sha256(_ORIGINAL).hexdigest()
    assert not asset_blockers(signed, old, None)
    candidate = {path: data for path, data in evidence.files.items() if path != "data.dat"}
    missing, = asset_blockers(signed, old, candidate)
    assert missing.code == "unresolved_tex_asset"

    pid = signed.project.id
    changed = service.sync_external_source(pid, {"data.dat": _ORIGINAL.replace(b"83", b"62")})
    _assert_revoked(signed, changed)
    accepted = service.decide_proposal(pid, "caption", "accept")
    assert any(c.code == "number_drift" and c.status == "BLOCK" and c.proposal_id == "caption"
               for c in accepted.validation.checks)

    # Re-ingest a genuinely missing file. Syncing an empty byte string would
    # still leave a resolvable file in the snapshot.
    (tmp_path / "data.dat").unlink()
    bundle = ingest(tmp_path / "main.tex")
    deleted = ProjectState(project=signed.project, files=bundle.files, nodes=bundle.nodes)
    reconcile_sources(signed, deleted, old, bundle.objects)
    _assert_revoked(signed, deleted)
    reason, = asset_blockers(deleted, bundle.objects, None)
    assert reason == missing
    asset, = reason.details["assets"]
    assert (asset["file"], asset["command"], asset["name"]) == (use.file, command, "data.dat")


def test_macro_rebinding_revokes_reviews_even_when_path_set_and_bytes_match(tmp_path):
    drawing = (r"\begin{tikzpicture}"
               r"\draw[solid] plot file {\first};\draw[dashed] plot file {\second};"
               r"\end{tikzpicture}")
    files = {"names.tex": rb"\def\first{a.dat}\def\second{b.dat}", "a.dat": _ORIGINAL, "b.dat": _ORIGINAL}
    service, signed = _review(tmp_path, drawing, files, preamble=r"\input{names}")
    for p in signed.proposals:
        if p.id != "other":
            assert set(p.evidence_paths) == {"main.tex", "a.dat", "b.dat"}
    changed = service.sync_external_source(signed.project.id, {
        "names.tex": rb"\def\first{b.dat}\def\second{a.dat}",
    })
    assert [p.evidence_paths for p in changed.proposals] == [p.evidence_paths for p in signed.proposals]
    _assert_revoked(signed, changed)


def test_nested_drawings_preserve_execution_order_repeated_uses_and_macro_scopes():
    call = r"\input{chart.tikz}"
    source = r"\def\series{a.dat}" + call + r"\def\series{b.dat}" + call
    chart = (r"\begin{tikzpicture}\path[draw] (0,0) -- plot[smooth] file {\series};"
             r"\input{lines.pgf}\end{tikzpicture}")
    lines = (r"\begin{axis}\addplot3+[mark=*,blue] file {c.dat};"
             r"\addplot+[dashed] file {\series};\end{axis}")
    scope = analyze_tex("main.tex", {
        "main.tex": source, "chart.tikz": chart, "lines.pgf": lines,
        "a.dat": _ORIGINAL, "b.dat": _ORIGINAL, "c.dat": _ORIGINAL,
    })
    assert not scope.issues
    for occurrence, path, start in ((1, "a.dat", source.index(call)), (2, "b.dat", source.rindex(call))):
        uses = scope.dependencies_for("main.tex", start, start + len(call), 1)
        assert [(d.command, d.path) for d in uses] == [
            ("input", "chart.tikz"), ("plot", path), ("input", "lines.pgf"),
            ("addplot", "c.dat"), ("addplot", path),
        ]
        assert scope.dependencies_for("lines.pgf", 0, len(lines), occurrence) == uses[-2:]


def test_only_executed_plot_operations_request_data():
    source = (
        "Inspect the plot file {example.dat} for details.\n"
        r"\path{results.csv} is a plot file {description.dat}. "
        r"\path|results.csv| labels the plot file {legend.dat}."
        r"\verb|\draw plot file {literal.dat};|"
        r"\newcommand{\unused}{\addplot file {unused.dat};}"
        "% \\draw plot file {comment.dat};\n"
        r"\iffalse\draw plot file {disabled.dat};\addplot file {other.dat};\fi"
        r"\tikz\draw plot file {active.dat} node {plot file {label.dat}};"
        r"\begin{axis}\addplot coordinates {(0,1)};\addplot {x^2};\end{axis}"
    )
    scope = analyze_tex("main.tex", {"main.tex": source})
    assert [(d.name, d.path) for d in scope.assets] == [("active.dat", None)]
    assert [(i["code"], i["detail"]) for i in scope.issues] == [("unresolved_asset", "active.dat")]


def test_release_reports_only_missing_active_data_in_use_order(tmp_path):
    entry = tmp_path / "main.tex"
    entry.write_bytes(
        rb"\section{Results}Measured latency.\begin{figure}\begin{tikzpicture}"
        rb"\draw plot file {z.dat};\begin{axis}\iffalse\addplot file {unused.dat};\fi"
        rb"\addplot file {a.dat};\end{axis}\end{tikzpicture}\caption{Latency.}\end{figure}"
    )
    service = PaperStudioService()
    pid = service.open_project(entry, tmp_path / "review.paperproject").id
    result = service.assess_candidate(pid)
    assert not result.verified_eligible
    reason, = [r for r in result.blocking_reasons if r.code == "unresolved_tex_asset"]
    assert [a["name"] for a in reason.details["assets"]] == ["z.dat", "a.dat"]


def test_unescaped_plot_fragment_uses_the_replacement_snapshot_bytes(tmp_path):
    (tmp_path / "main.tex").write_bytes(rb"\newcommand{\drawline}{\tikz\draw}\drawline \input{piece};")
    (tmp_path / "piece.tex").write_bytes(b"plot file {base.dat}")
    for name in ("base.dat", "new.dat"):
        (tmp_path / name).write_bytes(_ORIGINAL)
    bundle = ingest(tmp_path)
    project = Project(format="latex", name="Plot", project_dir=str(tmp_path), entrypoint=bundle.entrypoint)
    state = ProjectState(project=project, files=bundle.files, nodes=bundle.nodes)
    node = next(n for n in state.nodes if n.text == "plot file {base.dat}")
    op = PatchOp(op="replace", anchor=node.anchor, new_text="plot file {new.dat}")
    # The candidate contains new bytes while the file manifest still describes the original.
    new_id = next(f.id for f in bundle.files if f.path == "new.dat")
    replacement = _ORIGINAL.replace(b"83", b"62")
    evidence = TexEvidence(state, {**bundle.objects, new_id: replacement})
    _, (binding,) = evidence.replacement(op, [node])
    assert binding.path == "new.dat"
    assert binding.content_sha256 == sha256(replacement).hexdigest()
