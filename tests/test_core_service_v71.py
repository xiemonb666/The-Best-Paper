"""End-to-end v7.1 checks of public service contracts and persisted state."""

from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import ValidationError

from paperstudio import service
from paperstudio.ingest.pdf_locator import Match
from paperstudio.models import Dependency, PaperEpistemicModel, PatchOp, Proposal
from paperstudio.patch import apply_patches
from paperstudio.service import PaperStudioService, select_safe_pass_proposals


def project(tmp_path, text="First.\n\nSecond.\n\nThird.\n\nFourth.", name="main.tex"):
    path = tmp_path / name
    path.write_bytes(text.encode())
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "project").id
    return svc, pid, [n.anchor for n in svc.get_state(pid).nodes if not n.read_only]


def change(pid, anchor, text, **kwargs):
    return Proposal(id=pid, suggested_ops=[PatchOp(op="replace", anchor=anchor, new_text=text)], **kwargs)


def requires(a, b, kind="requires_definition"):
    return Dependency(source_proposal_id=a, target_proposal_id=b, kind=kind)


def test_model_defaults_and_geometry():
    p = Proposal(theme_id="t", issue_id="i", supersedes_proposal_id="old")
    assert p.move_position == "before"
    assert PaperEpistemicModel().baseline_reductions == PaperEpistemicModel().competing_hypotheses == []
    for rect in ([-0.1, 0, 1, 1], [0, 0, 1.1, 1], [0, 0, 1], [0, .6, .8, .4]):
        with pytest.raises(ValidationError):
            Proposal(after_pdf_rects=[rect])
        with pytest.raises(ValidationError):
            Proposal(after_pdf_page_rects={1: [rect]})


def test_batched_ranges_and_reading_metadata_do_not_repeat_work(tmp_path, monkeypatch):
    svc, pid, (a, b, *_) = project(tmp_path, name="paper.txt")
    source_map, load = service.SourceMap, svc._current
    calls = []
    monkeypatch.setattr(service, "SourceMap", lambda data: calls.append("map") or source_map(data))
    monkeypatch.setattr(svc, "_current", lambda *args: calls.append("load") or load(*args))
    spans = svc.make_anchors_batch(pid, [(a.node_id, 0, 3), {"node_id": b.node_id, "start": 0, "end": 3}])
    assert calls == ["load", "map"]
    assert [x.original_span_sha256 for x in spans] == [sha256(s).hexdigest() for s in (b"Fir", b"Sec")]
    state = svc.add_proposals(pid, [change("p", a, "Opening.")])
    monkeypatch.setattr(service, "_evaluate", lambda *args, **kwargs: pytest.fail("unexpected revalidation"))
    assert svc.set_reading_status(pid, "p", "reviewed").validation == state.validation


def test_dependency_closure_scientific_signoff_and_unrelated_failure(tmp_path):
    svc, pid, (a, b, c, d) = project(tmp_path, "Time is 5 ms.\n\nSecond.\n\nThird.\n\nFourth.")
    state = svc.add_proposals(pid, [
        change("A", a, "Time is 6 ms."), change("B", b, "Another sentence."),
        change("C", c, "Another paragraph."), change("D", d, r"Broken \ref{missing}.", status="accept"),
    ], [requires("B", "A", "co_required"), requires("B", "C")])
    check = svc.get_signoff_preflight(pid, "A")
    assert check["missing_dependencies"] == ["B", "C"]
    assert "number_drift" in check["signable_codes"] and not check["hard_blockers"]
    assert check["can_sign_with_dependencies"] and not check["can_sign"]
    for group in (["B"], ["B", "C", "D"]):
        with pytest.raises(ValueError, match="dependency"):
            svc.acknowledge_proposal(pid, "A", "Checked", accept_dependencies=group)
    with pytest.raises(ValueError, match="dependency"):
        svc.decide_proposal(pid, "A", "accept", accept_dependencies=["D"])
    signed = svc.acknowledge_proposal(pid, "A", "Checked", accept_dependencies=["B", "C"])
    assert signed.project.version == state.project.version + 1
    assert all(p.status == "accept" for p in signed.proposals)
    assert signed.proposals[0].author_signoff and signed.proposals[0].guard_status == "WARN"
    assert signed.validation.status == "BLOCK"
    assert svc.undo(pid).proposals == state.proposals


def test_signoff_respects_own_hard_checks(tmp_path):
    svc, pid, (a,) = project(tmp_path, "It works.")
    svc.add_proposals(pid, [change("p", a, r"It does not work. \ref{missing}")])
    check = svc.get_signoff_preflight(pid, "p")
    assert "missing_reference" in check["hard_blockers"] and not check["can_sign"]
    with pytest.raises(ValueError, match="missing_reference"):
        svc.acknowledge_proposal(pid, "p", "Not sufficient")


def test_real_format_comment_and_deleted_bibliography(tmp_path):
    (tmp_path / "old.bib").write_bytes(b"@misc{old,title={Title}}")
    svc, pid, anchors = project(tmp_path, "We did not replicate it.\n\n\\bibliography{old}")
    state = svc.add_proposals(pid, [change("p", anchors[0], "% We did not replicate it.")])
    assert "latex_comment_drift" in {c.code for c in state.proposals[0].guard_checks if c.status == "BLOCK"}
    assert state.bib_keys == ["old"]
    synced = svc.sync_external_source(pid, {"main.tex": b"Other text."})
    assert not synced.bib_keys and [f.path for f in synced.files] == ["main.tex"]


def test_batch_gate3_dependencies_and_physical_conflicts(tmp_path):
    svc, pid, (a, b, c, d) = project(tmp_path)
    state = svc.add_proposals(pid, [
        change("A", a, "Opening."), change("B", b, "Body."),
        change("C", c, "End."), change("D", d, "Closing."),
    ], [requires("B", "A", "co_required"), requires("B", "C")])
    assert len(select_safe_pass_proposals(state)[0]) == 4
    passed = {pid: {"scientific_fidelity_pass": True} for pid in "ABCD"}
    decisions, skipped = select_safe_pass_proposals(state, gate3_report={"by_proposal_id": {"C": passed["C"]}})
    assert decisions == {"C": "accept"}
    assert {s["proposal_id"]: s["reason"] for s in skipped} == dict.fromkeys("ABD", "gate3_unscored")
    for row in ({"scientific_fidelity_pass": False}, {"scientific_fidelity_pass_all": False},
                {"stale": True}, {"scores_by_harness": {"judge": {"scientific_fidelity_pass": False}}}):
        decisions, skipped = select_safe_pass_proposals(state, gate3_report={"by_proposal_id": {**passed, "C": row}})
        assert decisions == {"D": "accept"}
        assert {s["proposal_id"]: s["reason"] for s in skipped} == {
            "A": "dependency", "B": "dependency", "C": "gate3_stale" if row.get("stale") else "gate3_fail",
        }
    state.proposals[2].guard_status = "WARN"
    assert select_safe_pass_proposals(state)[0] == {"D": "accept"}
    conflict = svc.add_proposals(pid, [change("E", b, "Other.")])
    decisions, skipped = select_safe_pass_proposals(conflict)
    assert set(decisions) == {"C", "D"}
    assert {s["proposal_id"] for s in skipped if s["reason"] == "overlap"} == {"B", "E"}


def test_export_byte_counts_and_scores(tmp_path):
    svc, pid, (a, b, c, d) = project(tmp_path)
    svc.add_proposals(pid, [change("A", a, "First.", status="accept"), change("B", b, "Body."),
                            change("C", c, "Other."), change("D", d, "End.")])
    pre = svc.get_export_preflight(pid)
    assert not pre["has_changes"] and pre["effective_edit_count"] == pre["changed_file_count"] == 0
    svc.edit_proposal(pid, "B", "Custom.")
    svc.decide_proposal(pid, "C", "accept")
    pre = svc.get_export_preflight(pid, gate3_report={"by_proposal_id": {
        "B": {"scientific_fidelity_pass": True}, "C": {"scientific_fidelity_pass_all": False}}})
    assert pre["has_changes"] and pre["changed_file_count"] == 1 and pre["effective_edit_count"] == 2
    assert pre["gate3_fail_count"] == pre["gate3_stale_count"] == pre["gate3_unscored_count"] == 1
    result = svc.export_project(pid, tmp_path / "out")
    assert result.success and (result.changed_file_count, result.effective_edit_count) == (1, 2)
    with pytest.raises(ValueError, match="custom"):
        svc.batch_decide_proposals(pid, {"B": "accept"})


def test_locate_every_edit_and_aggregate_pages(tmp_path, monkeypatch):
    svc, pid, (a, b, *_) = project(tmp_path)
    p = change("p", a, "Opening.", status="accept")
    p.suggested_ops.append(PatchOp(op="replace", anchor=b, new_text="Body."))
    state = svc.add_proposals(pid, [p])
    originals = svc._originals(state)
    patch = apply_patches(state, originals, compute_reverse=False)

    def locate(data, queries):
        assert [q[0] for q in queries] == ["Opening.", "Body."]
        return [Match({i: [[0, 0, .5, .2]]}, "exact") for i in (1, 3)]

    monkeypatch.setattr(service, "locate_many_on_pdf", locate)
    svc._locate_revised(state, originals, patch, b"")
    assert set(state.proposals[0].after_pdf_page_rects) == {1, 3}


def test_digest_artifacts_publish_before_commit_and_cache(tmp_path, monkeypatch):
    svc, pid, (a, *_) = project(tmp_path)
    prior = svc.add_proposals(pid, [change("p", a, "Opening.")])
    root = Path(prior.project.project_dir) / "artifacts"
    calls = []

    def compile_pdf(files, paths, entrypoint, dest, **kwargs):
        calls.append(True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"%PDF-" + next(iter(files.values())))
        return "compiled", ""

    def render(data, directory, *, side="before"):
        from paperstudio.models import PdfPageInfo
        directory.mkdir(parents=True, exist_ok=True)
        name = f"{side}_p001.png"
        (directory / name).write_bytes(data)
        return [PdfPageInfo(page=1, width=1, height=1, image_filename=name, side=side)]

    monkeypatch.setattr(service, "compile_latex_to_pdf", compile_pdf)
    monkeypatch.setattr(service, "render_pdf_pages", render)
    monkeypatch.setattr(service, "locate_many_on_pdf", lambda data, qs: [Match({}, "unmatched") for _ in qs])
    with monkeypatch.context() as m:
        def fail(*args):
            assert list((root / "by-sha256").glob("*/revised.pdf"))
            raise OSError("publish failed")
        m.setattr(svc, "_publish_pdf", fail)
        with pytest.raises(OSError, match="publish failed"):
            svc.compile_preview_pdf(pid)
        assert svc.get_state(pid) == prior
    calls.clear()
    state = svc.compile_preview_pdf(pid)[0]
    assert len(calls) == 2 and svc.compile_preview_pdf(pid)[0] == state and len(calls) == 2
    assert (root / "by-sha256" / state.revised_pdf_sha256 / "after_p001.png").is_file()
    assert svc.decide_proposal(pid, "p", "reject").revised_pdf_stale
    assert not svc.decide_proposal(pid, "p", "pending").revised_pdf_stale
    assert svc.decide_proposal(pid, "p", "deferred").revised_pdf_stale
    current = svc.compile_preview_pdf(pid)[0]
    assert current.revised_pdf_sha256 == current.companion_pdf_sha256 and len(calls) == 2
    (root / "render/after_p001.png").unlink()
    (root / "pdf/revised.pdf").write_bytes(b"corrupt")
    fresh = PaperStudioService()
    fresh.load_project(root.parent)
    assert (root / "render/after_p001.png").is_file()
    assert sha256((root / "pdf/revised.pdf").read_bytes()).hexdigest() == current.revised_pdf_sha256
    with monkeypatch.context() as m:
        m.setattr(fresh, "_publish_pdf", fail)
        with pytest.raises(OSError, match="publish failed"):
            fresh.undo(pid)
        assert fresh.get_state(pid) == current


def test_incoming_conflict_is_attributed_to_signoff_target(tmp_path):
    svc, pid, (a, b) = project(tmp_path, "It works.\n\nAnother paragraph.")
    svc.add_proposals(pid, [
        change("A", a, "It does not work."), change("B", b, "Changed paragraph.", status="accept"),
    ], [requires("B", "A", "conflicts_with")])
    check = svc.get_signoff_preflight(pid, "A")
    assert "dependency_conflicts_with" in check["hard_blockers"]
    assert not check["can_sign_with_dependencies"]
    with pytest.raises(ValueError, match="dependency_conflicts_with"):
        svc.acknowledge_proposal(pid, "A", "Checked")


def test_signoff_reviews_only_the_target_among_pending_proposals(tmp_path, monkeypatch):
    svc, pid, (a, b, c, d) = project(tmp_path, "It works.\n\nSecond.\n\nThird.\n\nFourth.")
    svc.add_proposals(pid, [
        change("A", a, "It does not work."), change("B", b, "Different."),
        change("C", c, "Modified."), change("D", d, "Changed."),
    ])
    calls, original = [], service._guard_proposal

    def count(state, proposal, *args, **kwargs):
        calls.append(proposal.id)
        return original(state, proposal, *args, **kwargs)

    monkeypatch.setattr(service, "_guard_proposal", count)
    signed = svc.acknowledge_proposal(pid, "A", "Verified", accept_dependencies=[])
    assert signed.proposals[0].status == "pending"
    assert calls == ["A", "A"]
