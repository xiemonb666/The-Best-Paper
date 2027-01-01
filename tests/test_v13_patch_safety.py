"""Execution, approval provenance and archive boundaries for manuscript edits."""

from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from paperstudio.ingest import SourceMap
from paperstudio.models import Dependency, PatchOp, Proposal, ValidationReport
from paperstudio.patch import PatchError, apply_patches, apply_reverse, render_merged_preview
from paperstudio.patch.export import export_files
from paperstudio.service import PaperStudioService, select_safe_pass_proposals


def draft(tmp_path, text="Original sentence.\n\nSecond paragraph."):
    path = tmp_path / "paper.md"
    path.write_bytes(text.encode())
    svc = PaperStudioService()
    pid = svc.open_project(path).id
    state = svc.get_state(pid)
    return svc, pid, state, svc._originals(state)


def replace(node, text, **kwargs):
    return Proposal(source_anchors=[node.anchor], actual_replacement_text=text, **kwargs)


def test_replacement_roles_roundtrip_and_conflicting_aliases(tmp_path):
    _, _, state, _ = draft(tmp_path)
    p = replace(state.nodes[0], "The theorem follows.", why_hard_to_read="The premise is implicit.",
                how_revised="Clarify the premise.")
    data = p.model_dump(mode="json")
    assert data["rationale"] == p.why_hard_to_read
    assert data["edit_instruction"] == p.how_revised
    assert data["actual_replacement_text"] == data["suggested_ops"][0]["new_text"]
    assert Proposal.model_validate(data) == p
    op = data["suggested_ops"][0]
    assert PatchOp.model_validate({k: v for k, v in op.items() if k != "new_text"}) == p.suggested_ops[0]
    with pytest.raises(ValueError, match="Conflicting"):
        PatchOp.model_validate({**op, "new_text": "Untracked words."})
    with pytest.raises(ValueError, match="disagree"):
        Proposal.model_validate({**data, "actual_replacement_text": "Untracked words."})


@pytest.mark.parametrize("text,explanation,code", [
    ("", {}, "empty_replacement"),
    (" \n ", {}, "empty_replacement"),
    ("Make the case clearer.", {"rationale": " Make  the case clearer "}, "explanation_as_text"),
    ("Eliminate ambiguity.", {"how_revised": "Eliminate ambiguity."}, "explanation_as_text"),
    ("Add more motivation.", {"edit_instruction": "Add more motivation."}, "explanation_as_text"),
    ("Rewrite the paragraph to motivate the proof.", {}, "editorial_instruction"),
    ("The result follows. Rewrite the paragraph to motivate the proof.", {}, "editorial_instruction"),
    ("The result follows.\n\nRevise the introduction.", {}, "editorial_instruction"),
    ("由此可得。请将这句话改写得更易于理解。", {}, "editorial_instruction"),
    ("请将这句话改写得更易于理解。", {}, "editorial_instruction"),
    ("Output: Pure standalone Form XObject with embedded fonts.", {}, "editorial_instruction"),
])
def test_forbidden_content_cannot_reach_preview_or_export(tmp_path, text, explanation, code):
    _, _, state, originals = draft(tmp_path)
    p = replace(state.nodes[0], text, **explanation)
    state.proposals = [p]
    with pytest.raises(PatchError, match=code):
        render_merged_preview(state, originals, mode="preview")
    p.status = "accept"
    with pytest.raises(PatchError, match=code):
        apply_patches(state, originals)
    p.status = "custom"
    p.custom_ops = p.suggested_ops
    with pytest.raises(PatchError, match=code):
        apply_patches(state, originals)


def test_custom_edit_cannot_reuse_prior_operation_explanations(tmp_path):
    svc, pid, state, _ = draft(tmp_path)
    op = PatchOp(op="replace", anchor=state.nodes[0].anchor, new_text="A clear revision.",
                 rationale="The premise is implicit.", edit_instruction="State it earlier.")
    p = Proposal(suggested_ops=[op])
    saved = svc.add_proposals(pid, [p])
    for text in (op.rationale, op.edit_instruction):
        with pytest.raises(PatchError, match="explanation_as_text"):
            svc.edit_proposal(pid, p.id, text)
        assert svc.get_state(pid) == saved
    saved = svc.edit_proposal(pid, p.id, "First revision.", rationale="An assumption was missing.")
    with pytest.raises(PatchError, match="explanation_as_text"):
        svc.edit_proposal(pid, p.id, "An assumption was missing.")
    assert svc.get_state(pid) == saved


def test_block_is_diagnostic_even_for_batch_and_dependency_paths(tmp_path):
    svc, pid, state, originals = draft(tmp_path)
    with pytest.raises(ValueError, match="BLOCK"):
        Proposal(severity="block", status="accept")
    a = replace(state.nodes[0], "Replacement.", id="a", severity=" BLOCK ")
    b = replace(state.nodes[1], "Changed.", id="b")
    saved = svc.add_proposals(pid, [a, b], [Dependency(source_proposal_id="b", target_proposal_id="a")])
    assert "a" not in svc.get_merged_view(pid, mode="preview").selected_ids
    assert select_safe_pass_proposals(saved)[0] == {}
    for call in (
        lambda: svc.batch_decide_proposals(pid, {"b": "accept", "a": "accept"}),
        lambda: svc.decide_proposal(pid, "b", "accept", accept_dependencies=["a"]),
        lambda: svc.edit_proposal(pid, "a", "New revision."),
    ):
        with pytest.raises(PatchError, match="blocked_severity"):
            call()
        assert svc.get_state(pid) == saved
    with pytest.raises(ValueError, match="BLOCK"):
        a.status = "accept"
    assert a.status == "pending"
    state.proposals = [a.model_copy(update={"status": "accept"})]
    with pytest.raises(PatchError, match="blocked_severity"):
        apply_patches(state, originals)


@pytest.mark.parametrize("source,match,replacement", [
    ("We sample with the rule.", "rule", "with the prior"),
    ("For each task.", "each", "For every"),
    ("The model draws. Every test.", " Every", "full"),
    ("For four trials.", " trials", None),
    ("The model is stable.", "is stable", "is is stable"),
])
def test_joint_splice_boundaries(tmp_path, source, match, replacement):
    _, _, state, originals = draft(tmp_path, source)
    fid = state.files[0].id
    i = source.index(match)
    anchor = SourceMap(originals[fid]).anchor(fid, i, i + len(match))
    op = PatchOp(op="delete" if replacement is None else "replace", anchor=anchor, new_text=replacement or "")
    state.proposals = [Proposal(status="accept", suggested_ops=[op])]
    with pytest.raises(PatchError, match="splice_hygiene"):
        apply_patches(state, originals)


def test_review_decisions_idempotent_merge_and_single_rollback(tmp_path):
    svc, pid, state, originals = draft(tmp_path)
    a = replace(state.nodes[0], "First revision.", id="a", status="accept", approval_status="author_approved")
    b = replace(state.nodes[1], "Second revision.", id="b")
    assert svc.add_proposals(pid, [a, b]).author_signoffs == 0
    saved = svc.batch_decide_proposals(pid, {"b": "accept"}, actor="auto_pass")
    assert saved.author_signoffs == 0 and all(p.reading_status == "unread" for p in saved.proposals)
    saved = svc.decide_proposal(pid, "a", "accept")
    assert saved.author_signoffs == 1 and saved.proposals[0].approval_status == "author_approved"
    reviewed = svc.set_reading_status(pid, "b", "reviewed")
    assert reviewed.author_signoffs == 1
    first = apply_patches(saved, originals)
    repeated = svc.decide_proposal(pid, "a", "accept")
    assert repeated.project.version == reviewed.project.version
    again = apply_patches(repeated, originals)
    assert first.merged == again.merged and first.reverse_ops == again.reverse_ops
    assert apply_reverse(again.merged, again.reverse_ops) == originals
    rolled = svc.reset_proposal(pid, "a")
    assert rolled.author_signoffs == 0
    assert svc.get_merged_view(pid).files["paper.md"] == "Original sentence.\n\nSecond revision."
    assert apply_patches(svc.undo(pid), originals).merged == first.merged
    assert svc.redo(pid).author_signoffs == 0


def test_export_replays_accepted_payload_and_checks_namespace(tmp_path):
    _, _, state, originals = draft(tmp_path)
    p = replace(state.nodes[0], "The result follows.", status="accept")
    state.proposals = [p]
    patch = apply_patches(state, originals)
    p.rationale = p.actual_replacement_text
    with pytest.raises(PatchError, match="explanation_as_text"):
        export_files(state, originals, patch, tmp_path / "out", validation=ValidationReport())
    p.rationale = ""
    state.files[0].path = "Comparison/paper.md"
    with pytest.raises(PatchError, match="read_only"):
        apply_patches(state, originals)
    with pytest.raises(ValueError, match="Read-only"):
        export_files(state, originals, patch, tmp_path / "out", validation=ValidationReport())
    assert not (tmp_path / "out").exists()


def test_guard_block_cannot_be_imported_or_exported_as_a_pass(tmp_path):
    svc, pid, state, originals = draft(tmp_path)
    p = replace(state.nodes[0], "New claim.", severity="high", guard_status="BLOCK", status="accept")
    state.proposals = [p]
    with pytest.raises(PatchError, match="blocked_guard"):
        svc.add_proposals(pid, [p])
    with pytest.raises(PatchError, match="blocked_guard"):
        apply_patches(state, originals)
    # Reviewers can still inspect scientific disagreements on a marked view.
    view = render_merged_preview(state, originals)
    assert "BLOCK" in view.blocks[0].segments[0].badges


def test_custom_input_and_batch_approval_provenance(tmp_path):
    from paperstudio.server.app import EditProposalReq

    svc, pid, state, _ = draft(tmp_path)
    change = replace(state.nodes[0], "A clear revision.", id="p")
    svc.add_proposals(pid, [change])
    approved = svc.batch_decide_proposals(pid, {"p": "accept"})
    assert approved.model_dump()["author_signoffs"] == 0
    assert svc.batch_decide_proposals(pid, {"p": "accept"}, actor="author").author_signoffs == 1
    with pytest.raises(ValueError):
        EditProposalReq(new_text="One", actual_replacement_text="Two")
    with pytest.raises(ValueError):
        EditProposalReq(actual_replacement_text="  ")
    assert EditProposalReq(new_text="Edited.").actual_replacement_text == "Edited."
    with pytest.raises(PatchError, match="explanation_as_text"):
        svc.edit_proposal(pid, "p", "Clarify the finding.", rationale="Clarify the finding.")
    assert svc.get_state(pid).author_signoffs == 1
    saved = svc.edit_proposal(pid, "p", "The evidence is clear.", edit_instruction="Clarify the finding.")
    assert saved.author_signoffs == 0
    assert saved.proposals[0].custom_ops[0].edit_instruction == "Clarify the finding."


def test_memory_volume_synonym_does_not_waive_unit_subject_or_metric_changes():
    from paperstudio.guard import guard_change

    before = "DRAM traffic fell from 20 to 10 GB."
    assert guard_change(before, "DRAM transfers fell from 20 to 10 GB.").status == "PASS"
    for change in ("HBM transfers fell from 20 to 10 GB.", "DRAM transfers fell from 20 to 10 Gb.",
                   "DRAM writes fell from 20 to 10 GB.", "DRAM transfers fell from 20 to 10 GB/s."):
        assert guard_change(before, change).status == "BLOCK"
    for unit in ("ms", "GB/s", "samples", ""):
        phrase = f"DRAM traffic is 10 {unit}."
        assert guard_change(phrase, phrase.replace("traffic", "transfers")).status == "BLOCK"
    rate = "DRAM traffic fell from 20 to 10 GB/s."
    assert guard_change(rate, rate.replace("traffic", "transfers")).status == "BLOCK"


def test_bundle_reprofiles_exact_requested_mode_despite_stale_cache(tmp_path, monkeypatch):
    from paperstudio.editorial.pipeline import PaperAnalysisPipeline
    from paperstudio.server.app import build_review_bundle_bytes

    svc, pid, state, _ = draft(tmp_path, "# Introduction\n\nThe result is clear.\n\n# Results\n\nAnother fact.")
    old = next(n for n in state.nodes if n.text == "The result is clear.")
    svc.add_proposals(pid, [replace(old, "The longer proof offers a precise and useful explanation.")])
    monkeypatch.setattr(PaperAnalysisPipeline, "load_analysis_artifact",
                        lambda *_: {"best_paper_audit": {"revised_profile": None}})
    counts = {}
    for mode in ("accepted", "preview"):
        with ZipFile(BytesIO(build_review_bundle_bytes(svc, pid, mode, export_mode="private_audit")[1])) as archive:
            raw = archive.read("revised_manuscript/paper.md")
            data = json.loads(archive.read("review_data.json"))
            audit = data["analysis"]["best_paper_audit"]
            assert data["author_signoffs"] == 0
            assert audit["revised_source_sha256"] == {"paper.md": sha256(raw).hexdigest()}
            counts[mode] = audit["revised_profile"]["metrics"]["intro_total_words"]
            assert (b"longer proof" in raw) == (mode == "preview")
    assert counts["preview"] > counts["accepted"] > 0


def test_pdf_compare_is_an_immutable_separate_reference(tmp_path):
    fitz = pytest.importorskip("fitz")
    from paperstudio.server.app import build_review_bundle_bytes

    for name, text in (("main", "Our primary manuscript."), ("peer", "Different comparison material.")):
        with fitz.open() as doc:
            doc.new_page().insert_text((72, 120), text)
            doc.save(tmp_path / f"{name}.pdf")
    svc = PaperStudioService()
    pid = svc.open_project(tmp_path / "main.pdf", compare_path=tmp_path / "peer.pdf").id
    state = svc.get_state(pid)
    primary = next(n for n in state.nodes if "primary" in n.text)
    svc.add_proposals(pid, [replace(primary, "Our revised explanation.", status="accept")])
    with ZipFile(BytesIO(build_review_bundle_bytes(svc, pid, "accepted", export_mode="private_audit")[1])) as archive:
        assert archive.read("comparison/peer.pdf") == (tmp_path / "peer.pdf").read_bytes()
        assert b"Different comparison" in archive.read("comparison/reconstruction.md")
        assert all("/comparison/" not in name for name in archive.namelist())
        assert b"revised explanation" in archive.read("revised_manuscript/reconstruction.md")
        assert b"comparison" not in archive.read("changes.diff")
        data = json.loads(archive.read("review_data.json"))
        assert not data["revised_pdf_included"]
        assert list(data["analysis"]["best_paper_audit"]["revised_source_sha256"]) == ["reconstruction.md"]
