"""Exercise the cross-module contract, including all 128 partial acceptances."""

from hashlib import sha256
from itertools import product
from pathlib import Path
import subprocess
import sys

import pytest

from paperstudio.guard import validate_merged
from paperstudio.models import Claim, Dependency, PatchOp, Proposal
from paperstudio.patch import PatchError, apply_patches
from paperstudio.providers import OfflineProvider, OpenAICompatProvider
from paperstudio.service import PaperStudioService
from paperstudio.storage import VersionConflict

FIXTURE = Path(__file__).parent / "fixtures" / "torture_paper"


def _node(state, phrase):
    return next(n for n in state.nodes if phrase in n.text)


def _change(pid, a, text, kind="replace"):
    return Proposal(id=pid, kind=kind, source_anchors=[a], suggested_ops=[
        PatchOp(op="replace", anchor=a, new_text=text)
    ])


@pytest.fixture
def manuscript(tmp_path):
    svc = PaperStudioService()
    project = svc.open_project(FIXTURE / "main.tex", tmp_path / "论文.paperproject")
    pid = project.id
    state = svc.get_state(pid)
    assert state.bib_keys == ["dao2022"]
    assert state.validation.status == "PASS"
    assert len(state.files) == 5
    sentence = _node(state, "utilize")

    def part(words):
        offset = sentence.text.index(words)
        return svc.make_anchor(pid, sentence.id, offset, offset + len(words))

    source = _node(state, "This discussion")
    destination = _node(state, "The baseline")
    measure = _node(state, "FlashAttention")
    split = _node(state, "The audit is local.")
    edits = [
        _change("M1", part("utilize"), "use"),
        _change("M2", _node(state, "We specify").anchor, "Let ARC denote the audit score."),
        _change("M3", split.anchor, split.text.replace(". The", ".\n\nThe"), "split"),
        _change("M4", _node(state, "score guides").anchor, "ARC guides the review."),
        Proposal(id="M5", kind="move", suggested_ops=[
            PatchOp(op="delete", anchor=source.anchor),
            PatchOp(op="insert", anchor=svc.make_anchor(pid, destination.id, 0, 0),
                    new_text=source.text + "\n\n"),
        ]),
        _change("M6", part("in order to"), "to"),
        _change("M7", measure.anchor, measure.text.replace("traffic", "transfers")),
    ]
    dependency = Dependency(source_proposal_id="M4", target_proposal_id="M2",
                            kind="requires_definition", reason="Introduce the score.", term="ARC")
    svc.add_proposals(pid, edits, [dependency], expected_version=0)
    return svc, pid


def test_all_partial_acceptances(manuscript):
    svc, pid = manuscript
    state = svc.get_state(pid)
    original = {f.id: (FIXTURE / f.path).read_bytes() for f in state.files}
    broken = 0
    for decisions in product([False, True], repeat=7):
        for p, accept in zip(state.proposals, decisions, strict=True):
            p.status = "accept" if accept else "reject"
        patch = apply_patches(state, original)
        report = validate_merged(state, original, patch.merged, selected_ids=patch.selected_ids)
        expected = decisions[3] and not decisions[1]
        assert (report.status == "BLOCK") == expected, (decisions, report)
        if expected:
            broken += 1
            check = next(c for c in report.checks if c.code == "dependency_requires_definition")
            assert check.proposal_id == "M4"
            assert set(check.resolution_options) == {"accept_dependencies", "edit_self_contained"}
    assert broken == 32


def test_round_trip_across_restart_and_undo(manuscript, tmp_path):
    svc, pid = manuscript
    original = svc.get_state(pid)
    preview = svc.get_merged_view(pid, "preview")
    assert len(preview.selected_ids) == 7
    assert svc.get_merged_view(pid).selected_ids == []
    assert "We use a ledger to explain" in preview.files["章节/引言.tex"]
    assert svc.decide_proposal(pid, "M4", "accept").validation.status == "BLOCK"
    assert not svc.export_project(pid, tmp_path / "blocked").success
    assert not (tmp_path / "blocked").exists()
    for key in ["M2", "M1", "M3", "M5"]:
        svc.decide_proposal(pid, key, "accept")
    svc.edit_proposal(pid, "M6", "so as to")
    svc.decide_proposal(pid, "M7", "reject")
    accepted = svc.get_merged_view(pid)
    assert "We use a ledger so as to explain" in accepted.files["章节/引言.tex"]
    assert "local.\n\nThe records" in accepted.files["章节/引言.tex"]
    assert "This discussion" not in accepted.files["章节/引言.tex"]
    assert "with the measurements.\n\nThe baseline" in accepted.files["results.tex"]
    assert "HBM traffic" in accepted.files["results.tex"]
    assert all("".join(s.text for s in b.segments) == b.text for b in accepted.blocks)
    assert svc.validate_project(pid).status == "PASS"
    assert svc.restore_original(pid).can_undo
    assert svc.get_merged_view(pid).selected_ids == []
    subprocess.run([sys.executable, "-c", """
import sys
from paperstudio.service import PaperStudioService
s = PaperStudioService()
p = s.load_project(sys.argv[1])
assert s.undo(p.id).can_redo
assert len(s.get_merged_view(p.id).selected_ids) == 6
""", original.project.project_dir], check=True)
    fresh = PaperStudioService()
    project = fresh.load_project(original.project.project_dir)
    assert project.id == pid and fresh.get_merged_view(pid) == accepted
    fresh.redo(pid)
    assert fresh.get_merged_view(pid).selected_ids == []
    restored = fresh.undo(pid)
    exported = fresh.export_project(pid, tmp_path / "revised", export_mode="private_audit",
                                    expected_version=restored.project.version)
    assert exported.success and exported.validation.status == "PASS"
    assert b"+We use a ledger so as to" in Path(exported.diff_path).read_bytes()
    assert Path(exported.reverse_path).is_file()
    recovered = fresh.restore_export(exported.output_dir, tmp_path / "rebuilt")
    for file in original.files:
        raw = (FIXTURE / file.path).read_bytes()
        assert (tmp_path / "revised" / file.path).read_bytes() == accepted.files[file.path].encode()
        assert raw == recovered[file.id] == (tmp_path / "rebuilt" / file.path).read_bytes()
        assert sha256(raw).hexdigest() == file.sha256
    main = (tmp_path / "revised" / "main.tex").read_bytes()
    assert b"\r\n" in main and b"\n" in main.replace(b"\r\n", b"")
    assert [e.action for e in fresh.history(pid)][-4:] == ["restore", "undo", "redo", "undo"]


def test_custom_guard_is_recomputed_and_undoable(manuscript, tmp_path):
    svc, pid = manuscript
    state = svc.get_state(pid)
    text = _node(state, "FlashAttention").text
    flipped = text.replace("66.6 to 75.2", "75.2 to 66.6").replace("40.3 to 4.4", "4.4 to 40.3")
    result = svc.edit_proposal(pid, "M7", flipped)
    assert result.proposals[-1].guard_status == result.validation.status == "BLOCK"
    assert result.proposals[-1].change_class == "UNSUPPORTED_DRIFT"
    assert "metric_relation_drift" in {c.code for c in result.proposals[-1].guard_checks}
    assert not svc.export_project(pid, tmp_path / "unsafe").success
    assert svc.edit_proposal(pid, "M7", text).validation.status == "PASS"
    assert svc.undo(pid).validation.status == "BLOCK"
    assert svc.redo(pid).validation.status == "PASS"
    assert not svc.reset_proposal(pid, "M7").proposals[-1].custom_ops
    assert svc.undo(pid).proposals[-1].status == "custom"
    svc.regenerate(pid, [Proposal(id="new", kind="keep")])
    assert [p.id for p in svc.get_state(pid).proposals] == ["new"]
    assert len(svc.undo(pid).proposals) == 7
    assert svc.history(pid)[-2].action == "regenerate"


def test_dependency_decisions_are_atomic_and_self_contained_edits_work(manuscript):
    svc, pid = manuscript
    with pytest.raises(KeyError):
        svc.decide_proposal(pid, "M4", "accept", accept_dependencies=["M2", "ghost"])
    before = svc.get_state(pid)
    assert before.project.version == 1 and before.proposals[1].status == "pending"
    state = svc.decide_proposal(pid, "M4", "accept", expected_version=1, accept_dependencies=["M2"])
    assert state.project.version == 2 and state.validation.status == "PASS"
    with pytest.raises(VersionConflict):
        svc.decide_proposal(pid, "M4", "reject", expected_version=1)
    assert svc.undo(pid).project.version == 3
    assert not svc.get_merged_view(pid).selected_ids
    state = svc.edit_proposal(pid, "M4", "The audit score guides the review.")
    assert state.validation.status == "PASS" and not state.can_redo


def test_repeated_inputs_require_explicit_export_policy(manuscript, tmp_path):
    svc, pid = manuscript
    shared = [n for n in svc.get_state(pid).nodes if "This passage" in n.text]
    assert len(shared) == 2
    a, b = [n.anchor for n in shared]
    assert a.occurrence_id != b.occurrence_id and a.source_file_id == b.source_file_id
    svc.add_proposals(pid, [_change("S", a, "Shared wording.")])
    report = svc.decide_proposal(pid, "S", "accept").validation
    assert report.status == "BLOCK" and report.checks[0].code == "shared_source"
    with pytest.raises(PatchError, match="shared_source"):
        svc.get_merged_view(pid)
    assert not svc.export_project(pid, tmp_path / "blocked").success
    view = svc.get_merged_view(pid, shared_policy="all_occurrences")
    assert len([b for b in view.blocks if b.text == "Shared wording."]) == 2
    result = svc.export_project(pid, tmp_path / "explicit", shared_policy="all_occurrences")
    assert result.success and result.warnings
    assert (tmp_path / "explicit" / "shared.tex").read_bytes().count(b"Shared wording.") == 1


def test_evidence_links_and_privacy_ledger_are_independent_of_undo(manuscript):
    svc, pid = manuscript
    source = _node(svc.get_state(pid), "FlashAttention")
    claim = Claim(text=source.text, anchors=[source.anchor], evidence_source="human", verified=True)
    assert svc.add_claims(pid, [claim]).claims == [claim]
    invalid = source.anchor.model_copy(update={"original_span_sha256": "0" * 64})
    with pytest.raises(ValueError, match="Stale"):
        svc.add_claims(pid, [Claim(text="incorrect source", anchors=[invalid])])
    gateway = svc.provider_gateway(pid)
    provider = OpenAICompatProvider(model="test")
    gateway.set_consent(provider, True)
    gateway.set_consent(provider, False)
    assert gateway.run(OfflineProvider(), task="local", prompt=claim.model_dump_json(), schema=Claim) == claim
    state = svc.undo(pid)
    assert not state.claims
    assert [c.granted for c in state.consents] == [True, False]
    assert [r.status for r in state.model_runs] == ["success"]
    assert svc.get_state(pid).consents == state.consents
    assert svc.redo(pid).claims == [claim]
    assert not svc.remove_claim(pid, claim.id).claims


def test_markdown_custom_fragment_preserves_polarity_and_unicode(tmp_path):
    md = tmp_path / "paper.md"
    raw = "\ufeff# 标题🚀\r\n\r\n模型🚀 did not improve accuracy.\n"
    md.write_bytes(raw.encode())
    svc = PaperStudioService()
    pid = svc.open_project(md).id
    node = _node(svc.get_state(pid), "did not")
    pos = node.text.index("not")
    a = svc.make_anchor(pid, node.id, pos, pos + 4)
    assert a.utf16_start == a.char_start + 2
    svc.add_proposals(pid, [_change("neg", a, "not ")])
    state = svc.edit_proposal(pid, "neg", "")
    assert state.validation.status == "BLOCK"
    assert any(c.code == "negation_drift" for c in state.proposals[0].guard_checks)
    assert svc.reset_proposal(pid, "neg").validation.status == "PASS"
    assert svc.get_merged_view(pid).files["paper.md"].encode() == raw.encode()


def test_multi_node_custom_edit_cannot_hide_a_polarity_swap(tmp_path):
    source = tmp_path / "paper.md"
    source.write_text("A did not improve accuracy.\n\nB did improve recall.\n", encoding="utf-8")
    svc = PaperStudioService()
    pid = svc.open_project(source).id
    first, second = svc.get_state(pid).nodes
    negate = svc.make_anchor(pid, first.id, 6, 10).model_copy(update={"node_id": None})
    insert = svc.make_anchor(pid, second.id, 6, 6)
    svc.add_proposals(pid, [Proposal(id="test", source_anchors=[first.anchor, second.anchor])])
    result = svc.edit_proposal(pid, "test", custom_ops=[
        PatchOp(op="delete", anchor=negate), PatchOp(op="insert", anchor=insert, new_text="not "),
    ])
    assert result.validation.status == result.proposals[0].guard_status == "BLOCK"
    assert {c.code for c in result.validation.checks} == {"negation_drift"}
    assert not svc.export_project(pid, tmp_path / "blocked").success


def test_stale_custom_span_is_blocked_before_publication(manuscript):
    svc, pid = manuscript
    valid = svc.get_state(pid).proposals[0].source_anchors[0]
    wrong = valid.model_copy(update={"original_span_sha256": "0" * 64})
    result = svc.edit_proposal(pid, "M1", custom_ops=[PatchOp(op="delete", anchor=wrong)])
    assert result.proposals[0].guard_status == result.validation.status == "BLOCK"
    assert result.validation.checks[0].code == "stale_span"
    assert svc.undo(pid).validation.status == "PASS"


def test_proposal_crud_keeps_the_graph_intact(manuscript):
    svc, pid = manuscript
    with pytest.raises(ValueError, match="depends on"):
        svc.remove_proposal(pid, "M2")
    with pytest.raises(ValueError, match="Duplicate"):
        svc.add_proposals(pid, [Proposal(id="M4")])
    assert len(svc.history(pid)) == 1
    reduced = svc.remove_proposal(pid, "M4")
    assert not reduced.dependencies and len(reduced.proposals) == 6
    assert len(svc.undo(pid).dependencies) == 1
    svc.close_project(pid)
    with pytest.raises(KeyError):
        svc.get_state(pid)


@pytest.mark.parametrize("declaration", ["'refs.bib'", "[refs.bib]", "\n  - refs.bib"])
def test_markdown_citation_groups_resolve_from_front_matter(tmp_path, declaration):
    source = tmp_path / "paper.md"
    source.write_bytes(f"---\nbibliography: {declaration}\n---\n\nSee [@first; @second].\n".encode())
    bib = tmp_path / "refs.bib"
    bib.write_bytes(b"\xef\xbb\xbf@article{first, title={A}}\n@article{second, title={B}}\n")
    svc = PaperStudioService()
    pid = svc.open_project(source).id
    state = svc.get_state(pid)
    assert state.bib_keys == ["first", "second"]
    assert state.validation.status == "PASS"
    node = _node(state, "See")
    svc.add_proposals(pid, [_change("cite", node.anchor, "See [@first; @typo].")])
    result = svc.decide_proposal(pid, "cite", "accept")
    assert any(c.code == "missing_citation" and c.status == "BLOCK" for c in result.validation.checks)
    assert not svc.export_project(pid, tmp_path / "bad").success
    svc.reset_proposal(pid, "cite")
    assert svc.export_project(pid, tmp_path / "out").success
    assert (tmp_path / "out" / "refs.bib").read_bytes() == bib.read_bytes()



def _review_project(tmp_path, text):
    path = tmp_path / "main.tex"
    path.write_bytes(text.encode())
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "review.paperproject").id
    return svc, pid, svc.get_state(pid).nodes[0]


def test_author_review_persists_and_is_bound_to_text(tmp_path):
    svc, pid, node = _review_project(tmp_path, "A improved loss.")
    svc.add_proposals(pid, [_change("a", node.anchor, "A did not improve loss.")])
    state = svc.decide_proposal(pid, "a", "accept")
    assert state.validation.status == "BLOCK"
    for reason, codes in [("  ", None), ("checked", ["missing_reference"]), ("ok", []),
                          ("checked", ["number_drift"]), ("checked", ["negation_drift", "read_only"])]:
        with pytest.raises(ValueError):
            svc.acknowledge_proposal(pid, "a", reason, codes=codes)
    with pytest.raises(VersionConflict):
        svc.acknowledge_proposal(pid, "a", "verified", expected_version=0)
    state = svc.acknowledge_proposal(pid, "a", "  verified  ", expected_version=state.project.version)
    assert state.validation.status == "WARN"
    assert state.validation.change_class != "UNSUPPORTED_DRIFT"
    signed = state.proposals[0].author_signoff
    assert signed.codes == ["negation_drift"] and signed.reason == "verified"
    event = svc.history(pid)[-1]
    assert (event.action, event.proposal_id) == ("acknowledge", "a")
    assert svc.export_project(pid, tmp_path / "signed").success
    fresh = PaperStudioService()
    fresh.load_project(state.project.project_dir)
    assert fresh.undo(pid).validation.status == "BLOCK"
    restored = fresh.redo(pid)
    assert restored.proposals[0].author_signoff == signed
    check = fresh.validate_project(pid).checks[0]
    assert check.status == "WARN" and check.details.items() >= {
        "author_acknowledged": True, "author_reason": "verified", "acknowledged_by": "human",
    }.items()
    assert check.details["before_tokens"] == [] and check.details["after_tokens"] == ["not"]
    changed = fresh.edit_proposal(pid, "a", "A never improved loss.")
    assert changed.validation.status == "BLOCK" and changed.proposals[0].author_signoff is None
    fresh.acknowledge_proposal(pid, "a", "new review")
    assert fresh.reset_proposal(pid, "a").proposals[0].author_signoff is None
    fresh.undo(pid)
    assert fresh.restore_original(pid).proposals[0].author_signoff is None
    assert fresh.decide_proposal(pid, "a", "accept").validation.status == "BLOCK"


@pytest.mark.parametrize("text", [r"A did not improve loss. \textbf{", r"A did not improve loss. \ref{missing}"])
def test_author_review_cannot_bypass_hard_checks(tmp_path, text):
    svc, pid, node = _review_project(tmp_path, "A improved loss.")
    svc.add_proposals(pid, [_change("a", node.anchor, text)])
    with pytest.raises(ValueError):
        svc.acknowledge_proposal(pid, "a", "verified", codes=["negation_drift"])
    assert svc.get_state(pid).proposals[0].author_signoff is None


def test_partial_review_and_interaction(tmp_path):
    svc, pid, node = _review_project(tmp_path, "A improved loss by 3 units.")
    svc.add_proposals(pid, [
        _change("a", svc.make_anchor(pid, node.id, 2, 20), "did not improve loss by 5"),
        _change("b", svc.make_anchor(pid, node.id, 21, 26), "units overall"),
    ])
    state = svc.acknowledge_proposal(pid, "a", "checked polarity", codes=["negation_drift"])
    assert state.proposals[0].guard_status == "BLOCK" and state.proposals[0].status == "pending"
    svc.acknowledge_proposal(pid, "a", "checked both")
    svc.decide_proposal(pid, "a", "accept")
    assert svc.decide_proposal(pid, "b", "accept").validation.status == "WARN"
    changed = svc.edit_proposal(pid, "b", "points")
    assert changed.validation.status == "BLOCK"
    assert any(c.code == "unit_drift" for c in changed.validation.checks)


def test_interaction_detects_new_combined_risk(tmp_path):
    svc, pid, node = _review_project(tmp_path, "A may converge. B might converge.")
    for key, word in [("a", "may "), ("b", "might ")]:
        start = node.text.index(word)
        anchor = svc.make_anchor(pid, node.id, start, start + len(word))
        svc.add_proposals(pid, [_change(key, anchor, "")])
        state = svc.decide_proposal(pid, key, "accept")
    assert all(p.guard_status != "BLOCK" for p in state.proposals)
    assert state.validation.status == "BLOCK"
    assert any(c.code == "certainty_drift" and c.details["proposal_ids"] == ["a", "b"]
               for c in state.validation.checks)


def test_newif_declaration_does_not_swallow_manuscript(tmp_path):
    raw = (b"\\newif\\ifhornAnonymous\r\n\\hornAnonymousfalse\r\n"
           b"\\ifhornAnonymous\\else\r\n\\input{hidden}\\iftrue X\\fi % \\fi\r\n\\fi\r\n"
           b"\\section{Results}\r\n\r\nOriginal prose.\r\n")
    (tmp_path / "hidden.tex").write_bytes(b"Do not expand.")
    svc, pid, _ = _review_project(tmp_path, raw.decode())
    state = svc.get_state(pid)
    branch = _node(state, r"\input{hidden}")
    assert branch.read_only and branch.text.endswith(r"\fi")
    assert not any("Do not expand" in n.text for n in state.nodes)
    body = _node(state, "Original prose.")
    assert not body.read_only
    svc.add_proposals(pid, [_change("body", body.anchor, "Revised prose.")])
    svc.decide_proposal(pid, "body", "accept")
    out = tmp_path / "out"
    assert svc.export_project(pid, out).success
    assert (out / "main.tex").read_bytes() == raw.replace(b"Original", b"Revised")
    assert (tmp_path / "main.tex").read_bytes() == raw


def test_signed_change_does_not_cover_new_interaction(tmp_path):
    svc, pid, node = _review_project(tmp_path, "A may converge. B might converge in 3 steps.")
    start = node.text.index("3")
    svc.add_proposals(pid, [_change("number", svc.make_anchor(pid, node.id, start, start + 1), "5")])
    svc.acknowledge_proposal(pid, "number", "reviewed count")
    svc.decide_proposal(pid, "number", "accept")
    for key, word in [("a", "may "), ("b", "might ")]:
        start = node.text.index(word)
        anchor = svc.make_anchor(pid, node.id, start, start + len(word))
        svc.add_proposals(pid, [_change(key, anchor, "")])
        state = svc.decide_proposal(pid, key, "accept")
    assert {c.code for c in state.validation.checks if c.status == "BLOCK"} == {"certainty_drift"}
    assert any(c.code == "number_drift" and c.details.get("author_acknowledged")
               for c in state.validation.checks)


def test_signoff_rejects_dependency_conflict_and_untrusted_proposal(tmp_path):
    svc, pid, node = _review_project(tmp_path, "A improved loss.")
    a = _change("a", node.anchor, "A did not improve loss.")
    b = _change("b", node.anchor, "A improved the loss.")
    edge = Dependency(source_proposal_id="a", target_proposal_id="b", kind="co_required")
    svc.add_proposals(pid, [a, b], [edge])
    with pytest.raises(ValueError, match="dependency"):
        svc.acknowledge_proposal(pid, "a", "checked")
    svc.decide_proposal(pid, "b", "accept")
    with pytest.raises(ValueError, match="conflict"):
        svc.acknowledge_proposal(pid, "a", "checked")
    svc.add_proposals(pid, [a], replace=True)
    signed = svc.acknowledge_proposal(pid, "a", "confirmed").proposals[0]
    assert signed.author_signoff
    imported = svc.add_proposals(pid, [signed], replace=True).proposals[0]
    assert imported.author_signoff is None and imported.guard_status == "BLOCK"


def test_digest_rechecked_when_custom_decision_switches_to_suggestion(tmp_path):
    svc, pid, node = _review_project(tmp_path, "A improved loss.")
    svc.add_proposals(pid, [_change("a", node.anchor, "A did not improve loss.")])
    svc.edit_proposal(pid, "a", "A never improved loss.")
    svc.acknowledge_proposal(pid, "a", "custom review")
    with pytest.raises(ValueError, match="custom"):
        svc.decide_proposal(pid, "a", "accept")
    assert svc.get_state(pid).proposals[0].status == "custom"
    state = svc.decide_proposal(pid, "a", "accept", revert_to_suggested=True)
    assert state.proposals[0].author_signoff is None
    assert state.validation.status == "BLOCK"
