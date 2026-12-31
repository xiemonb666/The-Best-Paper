"""Wave 1 contracts exercised through the public project service and real files."""

from hashlib import sha256

import pytest
from pydantic import ValidationError

from paperstudio.ingest.pdf import _pymupdf
from paperstudio.models import (
    ISSUE_DIMENSIONS, Claim, ClaimEvidenceLink, Dependency, DiagnosisPlanHeader,
    EpistemicTensionStep, FigureRoleEntry, NotationEntry, PaperEpistemicModel,
    PatchOp, ProjectState, Proposal, SkimStackAudit, UpgradeBundle,
)
from paperstudio.patch.engine import apply_patches
from paperstudio.patch.export import _executable
from paperstudio.service import PaperStudioService
from paperstudio.storage import VersionConflict


def _project(tmp_path, source="First paragraph.\n\nSecond paragraph.", name="main.tex"):
    path = tmp_path / name
    path.write_bytes(source.encode())
    svc = PaperStudioService()
    return svc, svc.open_project(path, tmp_path / "project").id


def _replace(pid, anchor, text, **fields):
    return Proposal(id=pid, suggested_ops=[PatchOp(op="replace", anchor=anchor, new_text=text)], **fields)


def test_v7_contract_and_legacy_state():
    legacy = ProjectState.model_validate({
        "project": {"name": "Legacy", "project_dir": ".", "format": "latex", "entrypoint": "main.tex"},
        "proposals": [{"id": "p"}, {"id": "q", "issue_dimension": "formula_intuition"}],
        "dependencies": [{"source_proposal_id": "p", "target_proposal_id": "q", "kind": "ordering"}],
    })
    p, q = legacy.proposals
    assert p.reading_status == "unread" and p.guard_exempt_intent == "none"
    assert p.bundle_id is p.match_confidence is legacy.rendered_compile_mode is None
    assert not legacy.revised_pdf_stale and not legacy.rendered_proposal_ids
    assert q.issue_dimension == "formula_clarity"
    assert ISSUE_DIMENSIONS == (
        "curiosity_tension", "clarity_expression", "formula_math", "visual_figure",
        "coherence_flow", "anti_defense", "citation_bib", "scientific_rigor",
        "keep_strength", "macro_architecture", "formula_clarity", "figure_visual",
        "memory_anchor", "over_defense", "repetition_bloat", "prose_clarity", "citation_rigor",
        "title_header", "appendix_architecture", "page_budget", "anonymity_compliance",
    )
    for key in ISSUE_DIMENSIONS:
        assert Proposal(issue_dimension=key).issue_dimension == key
    p.rationales_i18n["en"] = {"why": "Define the units."}
    assert not q.rationales_i18n
    edge = {"source_proposal_id": "p", "target_proposal_id": "q"}
    assert Dependency(**edge).kind == "requires_definition"
    for kind in ("co_required", "conflicts_with", "notation_consistency", "narrative_arc"):
        assert Dependency(**edge, kind=kind).kind == kind
    legacy.epistemic_model = PaperEpistemicModel(
        core_question="How much does it cost?",
        tension_steps=[EpistemicTensionStep(node_id="n", question="Which unit?")],
        notation=[NotationEntry(symbol="t", meaning="time")],
        claim_evidence_links=[ClaimEvidenceLink(claim_id="c", evidence_node_ids=["n"])],
        figure_roles=[FigureRoleEntry(node_id="n", claim_ids=["c"])],
        skim_stack=SkimStackAudit(headings=["Runtime"]),
    )
    legacy.upgrade_bundles = [UpgradeBundle(proposal_ids=["p", "q"])]
    p.bundle_id = legacy.upgrade_bundles[0].id
    legacy.diagnosis_plan_header = DiagnosisPlanHeader(
        manuscript_sha256=sha256(b"input").hexdigest(), project_version=0, workflow_stage="diagnose_only",
    )
    assert ProjectState.model_validate_json(legacy.model_dump_json()) == legacy
    with pytest.raises(ValidationError):
        DiagnosisPlanHeader(manuscript_sha256="bad", project_version=-1, workflow_stage="")
    for key in ("reading_status", "match_confidence", "guard_exempt_intent"):
        with pytest.raises(ValidationError):
            Proposal(**{key: "arbitrary"})


def test_batch_is_one_revision_and_reading_status_is_independent(tmp_path):
    svc, pid = _project(tmp_path)
    first, second = svc.get_state(pid).nodes
    state = svc.add_proposals(pid, [
        _replace("A", first.anchor, "Let ARC denote the cost."),
        _replace("B", second.anchor, "Use ARC."),
    ], [Dependency(source_proposal_id="B", target_proposal_id="A", term="ARC")])
    version = state.project.version
    for invalid, error in [({"B": "accept", "lost": "accept"}, KeyError),
                           ({"B": "accept", "A": "custom"}, ValueError)]:
        with pytest.raises(error):
            svc.batch_decide_proposals(pid, invalid, expected_version=version)
        assert svc.get_state(pid) == state
    assert svc.batch_decide_proposals(pid, {}) == state
    accepted = svc.batch_decide_proposals(pid, {"B": "accept", "A": "accept"}, expected_version=version)
    assert accepted.validation.status == "PASS" and accepted.project.version == version + 1
    assert svc.history(pid)[-1].action == "batch_decide_proposals"
    with pytest.raises(VersionConflict):
        svc.batch_decide_proposals(pid, {"B": "reject"}, expected_version=version)
    assert [p.status for p in svc.undo(pid).proposals] == ["pending", "pending"]
    assert [p.status for p in svc.redo(pid).proposals] == ["accept", "accept"]
    for value in ("reviewed", "question", "discuss_external", "unread"):
        state = svc.set_reading_status(pid, "B", value)
        assert state.proposals[1].reading_status == value and state.proposals[1].status == "accept"
        assert svc.get_state(pid) == state
    with pytest.raises(ValueError):
        svc.set_reading_status(pid, "B", "accepted")
    with pytest.raises(KeyError):
        svc.set_reading_status(pid, "missing", "reviewed")
    with pytest.raises(VersionConflict):
        svc.set_reading_status(pid, "B", "question", expected_version=0)
    assert svc.batch_decide_proposals(pid, {"A": "deferred"}).validation.status == "BLOCK"
    svc.edit_proposal(pid, "B", "Use the cost.")
    reset = svc.batch_decide_proposals(pid, {"B": "pending", "A": "reject"})
    assert not reset.proposals[1].custom_ops and reset.validation.status == "PASS"


def test_sync_is_reparseable_and_undoable_across_restart(tmp_path):
    src = tmp_path / "chapters"
    src.mkdir()
    (src / "old.tex").write_bytes(b"Original text.\r\n")
    (tmp_path / "plots.png").write_bytes(b"\x89PNG\x00\xff")
    entry = "\\input{chapters/old}\r\n\\includegraphics{plots.png}\r\n"
    svc, pid = _project(tmp_path, entry, "submission.tex")
    node = next(n for n in svc.get_state(pid).nodes if not n.read_only)
    svc.add_claims(pid, [Claim(text=node.text, anchors=[node.anchor])])
    before = svc.add_proposals(pid, [_replace("A", node.anchor, "Old proposal.", status="accept")])
    assert svc.sync_external_source(pid, {"submission.tex": entry.encode()}) == before
    edits = {
        "submission.tex": (entry + "\\input{chapters/new}\r\n\\bibliography{library}").encode(),
        "chapters/old.tex": "外部修改 🚀\r\n".encode(),
        "chapters/new.tex": b"Third paragraph.",
        "library.bib": b"@misc{book, title={A title}}",
    }
    state = svc.sync_external_source(pid, edits, expected_version=before.project.version)
    assert state.project.id == pid and state.project.version == before.project.version + 1
    assert state.project.entrypoint == "submission.tex" and state.bib_keys == ["book"]
    assert not state.proposals and not state.claims and not state.dependencies
    assert [n.text for n in state.nodes if not n.read_only] == ["外部修改 🚀", "Third paragraph."]
    assert (src / "old.tex").read_bytes() == b"Original text.\r\n"
    assert svc.history(pid)[-1].action == "sync_external_source"
    assert svc.export_project(pid, tmp_path / "exported").success
    for name, data in edits.items():
        assert (tmp_path / "exported" / name).read_bytes() == data
    assert (tmp_path / "exported/plots.png").read_bytes() == (tmp_path / "plots.png").read_bytes()
    svc.close_project(pid)
    svc = PaperStudioService()
    assert svc.load_project(tmp_path / "project").id == pid
    old = svc.undo(pid)
    assert old.files == before.files and old.nodes == before.nodes and old.claims == before.claims
    assert svc.get_merged_view(pid).files["chapters/old.tex"] == "Old proposal.\r\n"
    assert svc.redo(pid).files == state.files
    assert svc.get_merged_view(pid).files["chapters/old.tex"] == "外部修改 🚀\r\n"
    with pytest.raises(VersionConflict):
        svc.sync_external_source(pid, edits, expected_version=before.project.version)


@pytest.mark.parametrize("name", [
    "../escape.tex", "C:" + "/root.tex", "/" + "tmp/root.tex", r"dir\..\outside.tex",
    "con.tex", "MAIN.tex", "main.tex/child.tex", "not_referenced.tex",
])
def test_invalid_sync_is_atomic(tmp_path, name):
    svc, pid = _project(tmp_path)
    snapshot = svc.get_state(pid)
    with pytest.raises(ValueError):
        svc.sync_external_source(pid, {name: b"Unexpected."})
    with pytest.raises(ValueError):
        svc.sync_external_source(pid, {"main.tex": b"\xff\xff"})
    assert svc.get_state(pid) == snapshot and not svc.history(pid)
    assert not (tmp_path / "project/escape.tex").exists()


def test_markdown_sync_drops_unreferenced_asset_and_rebuilds_anchors(tmp_path):
    (tmp_path / "plot.png").write_bytes(b"\x89PNG")
    svc, pid = _project(tmp_path, "![Before](plot.png)", "paper.md")
    state = svc.sync_external_source(pid, {"paper.md": "# Title\n\n新段落。".encode()})
    assert [n.type for n in state.nodes] == ["heading", "paragraph"]
    assert {f.path for f in state.files} == {"paper.md"}
    a = svc.make_anchor(pid, state.nodes[1].id, 0, 3)
    assert a.original_span_sha256 == sha256("新段落".encode()).hexdigest()
    assert svc.undo(pid).nodes[0].type == "figure"


def test_wrapped_static_inputs_are_available_to_the_merged_guard(tmp_path):
    (tmp_path / "shared.tex").write_bytes(rb"\label{fig:one}")
    (tmp_path / "plot.tikz").write_bytes(rb"\begin{tikzpicture}\draw (1,0)--(0,1);\end{tikzpicture}")
    svc, pid = _project(tmp_path, r"\begin{center}\input{shared}\end{center}\input{plot.tikz} See \ref{fig:one}.")
    state = svc.get_state(pid)
    assert state.validation.status == "PASS", state.validation
    assert all(f.read_only for f in state.files if f.path != "main.tex")


def test_merge_review_compares_absorbed_text_and_preserves_deletion_on_custom_edit(tmp_path):
    svc, pid = _project(tmp_path, "Evidence is available.\n\nThe cost is 5 ms.")
    a, b = svc.get_state(pid).nodes
    proposal = Proposal(id="both", kind="merge", suggested_ops=[
        PatchOp(op="replace", anchor=a.anchor, target_anchor=b.anchor,
                new_text="Evidence is available. The cost is 5 ms."),
    ])
    state = svc.add_proposals(pid, [proposal])
    assert state.proposals[0].guard_status == "PASS"
    merged = svc.edit_proposal(pid, "both", "The evidence shows a cost of 5 ms.")
    assert merged.validation.status == "PASS"
    assert svc.get_merged_view(pid).files["main.tex"].strip() == "The evidence shows a cost of 5 ms."
    unsafe = svc.edit_proposal(pid, "both", "The evidence shows a cost of 8 ms.")
    assert unsafe.validation.status == "BLOCK"


def test_moving_a_single_negation_blocks_export(tmp_path):
    svc, pid = _project(tmp_path, "A does not converge.\n\nB does converge.")
    a, b = svc.get_state(pid).nodes
    cut = svc.make_anchor(pid, a.id, 7, 11)
    paste = svc.make_anchor(pid, b.id, 7, 7)
    state = svc.add_proposals(pid, [Proposal(id="move", kind="move", status="accept", suggested_ops=[
        PatchOp(op="delete", anchor=cut, target_anchor=paste),
    ])])
    assert svc.get_merged_view(pid).files["main.tex"] == "A does converge.\n\nB does not converge."
    assert any(c.code == "negation_drift" and c.status == "BLOCK" for c in state.validation.checks)
    assert state.proposals[0].guard_status == "BLOCK"
    assert not svc.export_project(pid, tmp_path / "blocked").success


def test_whole_paragraph_moves_preserve_existing_measurements(tmp_path):
    text = "Time is 5 ms.\n\nMemory is 8 GB.\n\n\\section{Results}\n\nSee discussion."
    svc, pid = _project(tmp_path, text)
    first, second, heading, body = svc.get_state(pid).nodes
    state = svc.add_proposals(pid, [
        Proposal(kind="move", status="accept", suggested_ops=[
            PatchOp(op="delete", anchor=node.anchor, target_anchor=heading.anchor),
        ]) for node in (first, second)
    ] + [_replace("body", body.anchor, "Read the discussion.", status="accept")])
    assert state.validation.status == "PASS", state.validation
    view = svc.get_merged_view(pid)
    assert view.blocks[-1].text == "Time is 5 ms.\n\nMemory is 8 GB.\n\nRead the discussion."
    assert svc.export_project(pid, tmp_path / "published").success


def test_consistent_alpha_is_verified_against_wrapped_dependency(tmp_path):
    (tmp_path / "other.tex").write_bytes(b"Also use $x$.")
    svc, pid = _project(tmp_path, "Let $x$ vary.\n\n" + r"\begin{center}\input{other}\end{center}")
    node = svc.get_state(pid).nodes[0]
    state = svc.add_proposals(pid, [_replace(
        "rename", node.anchor, "Let $z$ vary.", guard_exempt_intent="global_alpha_renaming", status="accept",
    )])
    assert state.validation.status == "BLOCK"
    assert "unverified_alpha_renaming" in {c.code for c in state.validation.checks}


def test_toy_values_and_empirical_measurements_in_the_same_node(tmp_path):
    svc, pid = _project(tmp_path, "For illustration, take $x=2$. We measure a cost of 8 ms.")
    node = svc.get_state(pid).nodes[0]

    def span(token):
        index = node.text.index(token)
        return svc.make_anchor(pid, node.id, index, index + len(token))

    state = svc.add_proposals(pid, [
        _replace("toy", span("illustration"), "illustration with 3 samples",
                 guard_exempt_intent="illustrative_toy_example", status="accept"),
        _replace("mutation", span("2"), "3", guard_exempt_intent="illustrative_toy_example"),
        _replace("word", span("measure"), "observe", status="accept"),
        _replace("data", span("8"), "9"),
    ])
    assert state.validation.status == "PASS", state.validation
    assert next(p for p in state.proposals if p.id == "mutation").guard_status == "BLOCK"
    assert svc.decide_proposal(pid, "data", "accept").validation.status == "BLOCK"


def _pdf(*lines):
    backend = _pymupdf()
    if backend is None:
        pytest.skip("Optional PyMuPDF renderer unavailable")
    with backend.open() as doc:
        for line in lines:
            doc.new_page().insert_text((48, 60), line)
        return doc.tobytes()


def test_cross_page_boxes_round_trip_in_sqlite(tmp_path):
    first, second = "The first part of our paragraph", "continues with a second observation."
    svc, pid = _project(tmp_path, f"{first} {second}")
    anchor = svc.get_state(pid).nodes[0].anchor
    pdf = tmp_path / "original.pdf"
    pdf.write_bytes(_pdf(first, second))
    svc.attach_pdf(pid, pdf)
    svc.add_proposals(pid, [Proposal(source_anchors=[anchor])])
    p = svc.get_state(pid).proposals[0]
    assert p.match_confidence == "exact"
    a = p.source_anchors[0]
    assert a.pdf_page == 1 and a.pdf_rects == a.pdf_page_rects[1]
    assert set(a.pdf_page_rects) == {1, 2} and a.pdf_page_rects[2]


def test_revised_locator_disambiguates_against_the_merged_context(tmp_path):
    original = "Original words identify the old location."
    svc, pid = _project(tmp_path, original)
    node = svc.get_state(pid).nodes[0]
    state = svc.add_proposals(pid, [
        _replace("fragment", svc.make_anchor(pid, node.id, 0, 8), "Repeated", status="accept"),
        _replace("context", svc.make_anchor(pid, node.id, 9, len(original)), "tokens in a revised passage.",
                 status="accept"),
    ])
    originals = {state.files[0].id: original.encode()}
    patch = apply_patches(state, originals)
    pdf = _pdf("Repeated words identify the old location.", "Repeated tokens in a revised passage.")
    svc._locate_revised(state, originals, patch, pdf)
    p = state.proposals[0]
    assert p.after_pdf_page == 2 and p.after_pdf_match_confidence == "exact"
    assert p.after_pdf_rects == p.after_pdf_page_rects[2]


@pytest.mark.skipif(_pymupdf() is None or not any(_executable(e) for e in ("tectonic", "pdflatex")),
                    reason="Requires a local TeX engine and PyMuPDF")
def test_real_pdf_is_a_persistent_snapshot_through_decisions_sync_and_undo(tmp_path):
    source = "\\documentclass{article}\n\\begin{document}\nFirst paragraph.\n\nSecond paragraph.\n\\end{document}"
    svc, pid = _project(tmp_path, source)
    first, second = [n for n in svc.get_state(pid).nodes if n.type == "paragraph"]
    svc.add_proposals(pid, [
        _replace("A", first.anchor, "A revised opening."),
        _replace("B", second.anchor, "A revised ending."),
        _replace("quote", first.anchor, first.text),
        Proposal(id="gap", kind="scientific_gap"),
    ])

    def compile_snapshot(mode):
        state, status, log = svc.compile_preview_pdf(pid, mode=mode, allow_network_bundle=False)
        if status == "failed" and any(t in log.lower() for t in ("not cached", "bundle cache", "no default bundle")):
            pytest.skip("Local TeX bundle is unavailable offline")
        assert status == "compiled", log
        assert state.rendered_compile_mode == state.preview_mode == mode and not state.revised_pdf_stale
        assert state.rendered_input_sha256 and state.revised_pdf_sha256
        return state

    preview = compile_snapshot("preview")
    assert preview.rendered_proposal_ids == ["A", "B"]
    pdf = tmp_path / "project/artifacts/pdf/revised.pdf"
    png = tmp_path / "project/artifacts/render/after_p001.png"
    cached = pdf.read_bytes(), png.read_bytes()
    assert sha256(cached[0]).hexdigest() == preview.revised_pdf_sha256
    assert not svc.decide_proposal(pid, "A", "accept").revised_pdf_stale
    for state in [
        svc.decide_proposal(pid, "B", "reject"),
        svc.decide_proposal(pid, "B", "deferred"),
        svc.set_reading_status(pid, "A", "reviewed"),
        svc.batch_decide_proposals(pid, {"A": "reject", "B": "accept"}),
        svc.edit_proposal(pid, "B", "A revised ending."),
    ]:
        assert state.revised_pdf_stale and state.revised_pdf_sha256 == preview.revised_pdf_sha256
        assert state.pdf_pages == preview.pdf_pages and state.rendered_proposal_ids == ["A", "B"]
    assert not svc.decide_proposal(pid, "A", "accept").revised_pdf_stale
    stale = svc.edit_proposal(pid, "B", "Another ending.")
    assert stale.revised_pdf_stale and stale.revised_pdf_sha256 == preview.revised_pdf_sha256
    assert (pdf.read_bytes(), png.read_bytes()) == cached
    assert not svc.undo(pid).revised_pdf_stale and svc.redo(pid).revised_pdf_stale
    svc.close_project(pid)
    svc = PaperStudioService()
    svc.load_project(tmp_path / "project")
    assert svc.get_state(pid).revised_pdf_stale
    svc.decide_proposal(pid, "A", "reject")
    accepted = compile_snapshot("accepted")
    assert accepted.rendered_proposal_ids == ["B"]
    assert not svc.decide_proposal(pid, "A", "pending").revised_pdf_stale
    assert not svc.set_reading_status(pid, "A", "question").revised_pdf_stale
    stale = svc.batch_decide_proposals(pid, {"A": "accept", "B": "reject"})
    assert stale.revised_pdf_stale and stale.rendered_proposal_ids == ["B"]
    assert stale.revised_pdf_sha256 == accepted.revised_pdf_sha256 and png.is_file()
    assert sha256(pdf.read_bytes()).hexdigest() == accepted.revised_pdf_sha256
    fresh = svc.sync_external_source(pid, {"main.tex": source.replace("First", "External").encode()})
    assert not fresh.pdf_pages and not fresh.revised_pdf_sha256 and not fresh.companion_pdf_sha256
    assert not pdf.exists() and not png.exists()
    restored = svc.undo(pid)
    assert restored.revised_pdf_sha256 == stale.revised_pdf_sha256 and restored.revised_pdf_stale
    assert sha256(pdf.read_bytes()).hexdigest() == stale.revised_pdf_sha256 and png.is_file()
    assert not svc.redo(pid).pdf_pages and not pdf.exists()


def test_acknowledge_heuristic_check_after_accepting_co_required_bundle(tmp_path):
    """Accepting co_required bundle peers together satisfies dependency checks so heuristic sign-off succeeds cleanly."""
    svc, pid = _project(tmp_path, "We observe an error of 5.\n\nOur method improves speed.")
    n1, n2 = svc.get_state(pid).nodes
    svc.add_proposals(pid, [
        _replace("B1", n1.anchor, "We observe an error of 6."),
        _replace("B2", n2.anchor, "Our method improves runtime speed."),
    ])
    svc.add_dependencies(pid, [
        Dependency(source_proposal_id="B1", target_proposal_id="B2", kind="co_required", reason="Atomic bundle"),
    ])
    svc.batch_decide_proposals(pid, {"B1": "accept", "B2": "accept"})
    signed = svc.acknowledge_proposal(pid, "B1", "Verified against Table 1", codes=["number_drift"])
    b1 = next(p for p in signed.proposals if p.id == "B1")
    assert b1.author_signoff is not None and "number_drift" in b1.author_signoff.codes
    assert signed.validation.status != "BLOCK"

