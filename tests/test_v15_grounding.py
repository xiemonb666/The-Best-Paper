"""Synthetic source trees exercise evidence provenance without provider or network access."""

from __future__ import annotations

import pytest

from paperstudio.ingest import SourceMap, ingest
from paperstudio.manuscript.grounding import ground_proposals, invalidate_downstream, reconcile_sources
from paperstudio.models import AuthorSignOff, Claim, ClaimRelation, Dependency, PatchOp, Project, ProjectState, Proposal
from paperstudio.patch.engine import validate_span


def _parse(root, source, **files):
    root.mkdir(exist_ok=True)
    for name, data in files.items():
        (root / name).write_bytes(data)
    entry = root / ("paper.tex" if "\\section" in source else "paper.md")
    entry.write_bytes(source.encode())
    bundle = ingest(entry)
    state = ProjectState(project=Project(name="synthetic", project_dir=str(root), format=bundle.format,
                                         entrypoint=entry.name), files=bundle.files, nodes=bundle.nodes)
    return state, bundle.objects


def _edit(state, key, match, *, replace=None, status="accept"):
    node = next(n for n in state.nodes if match in n.text)
    p = Proposal(id=key, status=status, source_anchors=[node.anchor], suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text=replace or node.text.replace("5", "6")),
    ])
    if status == "accept":
        p.approval_status = "author_approved"
        p.author_decision = "accepted"
        p.author_signoff = AuthorSignOff(pair_sha256="0" * 64, codes=["number_drift"], reason="synthetic")
    state.proposals.append(p)
    return p


def _sync(previous, old, new):
    fresh, objects = new
    snapshot = previous.model_dump_json()
    reconcile_sources(previous, fresh, old, objects)
    assert previous.model_dump_json() == snapshot
    for p in fresh.proposals:
        for a in [*p.source_anchors, *(op.anchor for op in [*p.suggested_ops, *p.custom_ops])]:
            validate_span(SourceMap(objects[a.source_file_id]), a)
            assert any(n.id == a.node_id for n in fresh.nodes)
    return fresh


def test_grounding_is_idempotent_and_never_confirms_a_new_number(tmp_path):
    state, originals = _parse(tmp_path, "# Findings\n\nThe error is 5 percent.\n\nWe  agree.\n\nThis is prose.")
    p = _edit(state, "result", "error", status="pending")
    p.verification_status = "AUTHOR_CONFIRMED"
    p.dependency_kind = "typographic_only"
    typo = _edit(state, "typo", "agree", replace="We agree.")
    generic = _edit(state, "prose", "prose", replace="This is text.", status="pending")
    ground_proposals(state, originals)
    assert p.dependency_kind == "scientific" and p.verification_status == "UNRESOLVED"
    assert p.evidence_paths == ["paper.md"]
    assert typo.dependency_kind == "typographic_only" and not typo.claim_ids
    assert generic.dependency_kind == "unresolved" and generic.verification_status == "UNRESOLVED"
    claim, = state.claims
    dep, = state.dependencies
    assert p.claim_ids == [claim.id] and dep.claim_id == claim.id and dep.kind == "claim_evidence"
    assert claim.text == "The error is 5 percent." and claim.anchors == p.source_anchors and not claim.verified
    snapshot = state.model_dump_json()
    ground_proposals(state, originals)
    assert state.model_dump_json() == snapshot
    assert ProjectState.model_validate_json(snapshot) == state


def test_invalid_span_is_never_promoted_to_typography_or_used_as_evidence(tmp_path):
    state, objects = _parse(tmp_path, "A  word.")
    p = _edit(state, "bad", "word", replace="A word.")
    p.suggested_ops[0].anchor = p.suggested_ops[0].anchor.model_copy(update={"original_span_sha256": "0" * 64})
    ground_proposals(state, objects)
    assert p.dependency_kind == "unresolved" and p.verification_status == "UNRESOLVED"
    assert not (state.claims or state.dependencies or p.evidence_paths)


@pytest.mark.parametrize("heading", ["# ", "\\section{"])
def test_external_edit_retains_unrelated_signoff_and_unicode_coordinates(tmp_path, heading):
    def section(name, body):
        return heading + name + ("}" if heading.endswith("{") else "") + "\r\n\r\n" + body + "\r\n\r\n"

    source = section("One", "First value 5.") + section("Two", "Second value 5.")
    state, old = _parse(tmp_path, source)
    _edit(state, "first", "First")
    other = _edit(state, "second", "Second")
    ground_proposals(state, old)
    fresh = _sync(state, old, _parse(tmp_path, source.replace("First value 5.", "🧪 测量值为 8。")))
    assert fresh.invalidation["affected_proposal_ids"] == fresh.invalidation["removed_proposal_ids"] == ["first"]
    assert fresh.invalidation["invalidated_signoff_ids"] == ["first"]
    kept, = fresh.proposals
    assert kept.id == other.id and kept.author_signoff == other.author_signoff
    assert kept.author_decision == "accepted" and kept.status == "accept"
    a = kept.source_anchors[0]
    assert a.byte_start > a.utf16_start > a.char_start and a.source_sha256 != other.source_anchors[0].source_sha256
    assert len(fresh.claims) == len(fresh.dependencies) == 1


def test_reordered_sections_invalidate_only_the_moved_contexts(tmp_path):
    one, two, three = ("# A\n\nA is 5.\n\n", "# B\n\nB is 5.\n\n", "# C\n\nC is 5.\n\n")
    state, old = _parse(tmp_path, one + two + three)
    for key in "ABC":
        _edit(state, key, key + " is")
    ground_proposals(state, old)
    fresh = _sync(state, old, _parse(tmp_path, two + one + three))
    assert fresh.invalidation["affected_proposal_ids"] == ["A", "B"]
    assert fresh.invalidation["removed_proposal_ids"] == []
    assert [p.status for p in fresh.proposals] == ["pending", "pending", "accept"]
    assert [p.verification_status for p in fresh.proposals[:2]] == ["STALE", "STALE"]
    assert fresh.proposals[2].author_signoff == state.proposals[2].author_signoff


def test_repeated_heading_titles_do_not_hide_a_section_move(tmp_path):
    source = "# Results\n\nAlpha 5.\n\n# Results\n\nBeta 5.\n\n# Other\n\nGamma 5."
    state, old = _parse(tmp_path, source)
    for name in ("Alpha", "Beta", "Gamma"):
        _edit(state, name, name)
    ground_proposals(state, old)
    swapped = source.replace("Alpha", "TEMP").replace("Beta", "Alpha").replace("TEMP", "Beta")
    fresh = _sync(state, old, _parse(tmp_path, swapped))
    assert fresh.invalidation["invalidated_signoff_ids"] == ["Alpha", "Beta"]
    assert fresh.proposals[-1].author_signoff


@pytest.mark.parametrize("source", [
    "# A\n\nSee @fig:cost, value 5.\n\n![Cost](plot.png){#fig:cost}\n\n# B\n\nOther value 5.",
    "\\section{A}\nSee Figure~\\ref{fig:cost}, value 5.\n\n"
    "\\begin{figure}\\includegraphics[width=2cm]{plot}\\caption{Cost}\\label{fig:cost}\\end{figure}\n"
    "\\section{B}\nOther value 5.",
])
def test_binary_figure_invalidates_referencing_prose_only(tmp_path, source):
    state, old = _parse(tmp_path, source, **{"plot.png": b"\x89PNG\x00before"})
    linked = _edit(state, "linked", "See")
    _edit(state, "other", "Other")
    ground_proposals(state, old)
    assert "plot.png" in linked.evidence_paths
    assert state.claims[0].relations[0].evidence_anchor is not None
    fresh = _sync(state, old, _parse(tmp_path, source, **{"plot.png": b"\x89PNG\x00after"}))
    assert fresh.invalidation["changed_files"] == ["plot.png"]
    assert fresh.invalidation["affected_proposal_ids"] == ["linked"]
    assert fresh.proposals[0].verification_status == "STALE" and not fresh.proposals[0].author_signoff
    assert fresh.proposals[1].author_signoff


@pytest.mark.parametrize("source", [
    "---\nbibliography: refs.bib\n---\n\n# Findings\n\nAlpha 5 [@aaa].\n\nBeta 5 [@bbb].",
    "\\section{Findings}\nAlpha 5 \\citep{aaa}.\n\nBeta 5 \\cite{bbb}.\n\n\\bibliography{refs}",
])
def test_bibliography_tracks_keys_and_expanded_string_values(tmp_path, source):
    bib = b'@string{publisher="Old"}\n@misc{aaa,title=publisher}\n@misc{bbb,title={Fixed}}'
    state, old = _parse(tmp_path, source, **{"refs.bib": bib})
    _edit(state, "alpha", "Alpha")
    _edit(state, "beta", "Beta")
    ground_proposals(state, old)
    assert all("refs.bib" in p.evidence_paths for p in state.proposals)
    fresh = _sync(state, old, _parse(tmp_path, source, **{"refs.bib": bib.replace(b"Old", b"New")}))
    assert fresh.invalidation["affected_proposal_ids"] == ["alpha"]
    assert not fresh.proposals[0].author_signoff and fresh.proposals[1].author_signoff
    extra = _sync(state, old, _parse(tmp_path, source, **{"refs.bib": bib + b"\n@misc{ccc,title={Another}}"}))
    assert not extra.invalidation["affected_proposal_ids"]


def test_cross_file_bibliography_inheritance_is_scoped_and_cycle_safe(tmp_path):
    source = "\\section{One}\nAlpha 5 \\cite{aaa}.\n\nBeta 5 \\cite{bbb}.\n\n\\bibliography{main,parent}"
    files = {
        "main.bib": b"@inproceedings{aaa,crossref={venue}}\n@misc{bbb,title={Other}}",
        "parent.bib": b"@proceedings{venue,title={Old},xref={aaa}}",
    }
    state, old = _parse(tmp_path, source, **files)
    alpha = _edit(state, "alpha", "Alpha")
    beta = _edit(state, "beta", "Beta")
    ground_proposals(state, old)
    assert "parent.bib" in alpha.evidence_paths and "parent.bib" not in beta.evidence_paths
    files["parent.bib"] = files["parent.bib"].replace(b"Old", b"New")
    fresh = _sync(state, old, _parse(tmp_path, source, **files))
    assert fresh.invalidation["affected_proposal_ids"] == ["alpha"]


def test_manual_edit_invalidates_consumers_transitively_but_preserves_custom_payload(tmp_path):
    state, old = _parse(tmp_path, "\n\n".join(f"{k} is 5." for k in "ABCD"))
    for key in "ABCD":
        _edit(state, key, key + " is")
    state.dependencies = [Dependency(source_proposal_id="B", target_proposal_id="A"),
                          Dependency(source_proposal_id="B", target_proposal_id="C", kind="co_required")]
    ground_proposals(state, old)
    p = state.proposals[0]
    p.custom_ops = [PatchOp(op="replace", anchor=p.source_anchors[0], new_text="A is 7.")]
    p.status = "custom"
    invalidate_downstream(state, {"A"})
    assert p.status == "custom" and p.custom_ops[0].new_text == "A is 7."
    assert state.invalidation["invalidated_signoff_ids"] == ["A", "B", "C"]
    assert [p.status for p in state.proposals] == ["custom", "pending", "pending", "accept"]
    assert all(p.verification_status == "STALE" for p in state.proposals[:3])
    assert state.proposals[3].author_signoff


def test_explicit_claim_with_changed_evidence_cannot_retain_its_waiver(tmp_path):
    source = "A is 5.\n\nUnderlying measurement 5.\n\nUnrelated 5."
    state, old = _parse(tmp_path, source)
    p = _edit(state, "a", "A is")
    _edit(state, "other", "Unrelated")
    claim = Claim(text="A is 5.", anchors=[state.nodes[0].anchor], verified=True, evidence_source="human",
                  relations=[ClaimRelation(evidence_anchor=state.nodes[1].anchor)])
    state.claims.append(claim)
    p.claim_ids = [claim.id]
    ground_proposals(state, old)
    fresh = _sync(state, old, _parse(tmp_path, source.replace("measurement 5", "measurement 8")))
    assert fresh.invalidation["affected_proposal_ids"] == ["a"]
    assert fresh.invalidation["invalidated_claim_ids"] == [claim.id]
    assert not any(c.verified for c in fresh.claims)
    assert all(d.claim_id in {c.id for c in fresh.claims} for d in fresh.dependencies)


def test_duplicate_span_is_retired_instead_of_transferring_approval_to_a_copy(tmp_path):
    state, old = _parse(tmp_path, "# Results\n\nError 5.\n\nUnrelated 5.")
    _edit(state, "ambiguous", "Error")
    _edit(state, "stable", "Unrelated")
    ground_proposals(state, old)
    fresh = _sync(state, old, _parse(tmp_path, "# Results\n\nError 5.\n\nError 5.\n\nUnrelated 5."))
    assert fresh.invalidation["removed_proposal_ids"] == ["ambiguous"]
    assert [p.id for p in fresh.proposals if p.author_signoff] == ["stable"]


def test_same_fragment_in_changed_context_loses_waiver_without_losing_anchor(tmp_path):
    source = "# Observations\n\nThe error is 5 percent."
    state, old = _parse(tmp_path, source)
    p = _edit(state, "value", "error")
    a = p.source_anchors[0]
    start = source.index("5")
    fragment = SourceMap(old[a.source_file_id]).anchor(
        a.source_file_id, start, start + 1, occurrence_id=a.occurrence_id, node_id=a.node_id)
    p.source_anchors = [fragment]
    p.suggested_ops = [PatchOp(op="replace", anchor=fragment, new_text="6")]
    ground_proposals(state, old)
    fresh = _sync(state, old, _parse(tmp_path, source.replace("error", "precision")))
    assert fresh.invalidation["affected_proposal_ids"] == ["value"]
    assert fresh.invalidation["removed_proposal_ids"] == []
    assert fresh.proposals[0].verification_status == "STALE" and not fresh.proposals[0].author_signoff
    assert fresh.claims[0].text == "The precision is 5 percent."


def test_manual_figure_change_invalidates_referencing_text_without_a_hand_written_edge(tmp_path):
    source = ("\\section{Results}\nAs Figure~\\ref{fig:x} shows, cost is 5.\n\n"
              "\\begin{figure}\\caption{Cost 5.}\\label{fig:x}\\end{figure}\n\nOther 5.")
    state, old = _parse(tmp_path, source)
    _edit(state, "reader", "As Figure")
    _edit(state, "figure", "caption")
    _edit(state, "other", "Other")
    ground_proposals(state, old)
    invalidate_downstream(state, {"figure"})
    assert state.invalidation["invalidated_signoff_ids"] == ["figure", "reader"]
    assert state.proposals[2].author_signoff


def test_external_edit_retires_lost_input_and_marks_only_its_consumers(tmp_path):
    source = "\\section{Results}\n\\input{basis}\n\nConsumer 5.\n\nOther 5."
    state, old = _parse(tmp_path, source, **{"basis.tex": b"Basis 5."})
    _edit(state, "basis", "Basis")
    _edit(state, "consumer", "Consumer")
    _edit(state, "independent", "Other")
    state.dependencies.append(Dependency(source_proposal_id="consumer", target_proposal_id="basis"))
    ground_proposals(state, old)
    fresh = _sync(state, old, _parse(tmp_path, source.replace("\\input{basis}", "")))
    assert fresh.invalidation["removed_proposal_ids"] == ["basis"]
    assert fresh.invalidation["affected_proposal_ids"] == ["basis", "consumer"]
    assert [p.status for p in fresh.proposals] == ["pending", "accept"]
    assert all(d.target_proposal_id != "basis" for d in fresh.dependencies)


def test_service_persists_evidence_and_waiver_when_an_unrelated_section_changes(tmp_path):
    from paperstudio.service import PaperStudioService

    path = tmp_path / "evidence.md"
    source = "# Preamble\n\nA short note.\n\n# Result\n\nA improved loss."
    path.write_bytes(source.encode())
    svc = PaperStudioService()
    directory = tmp_path / "review.paperproject"
    pid = svc.open_project(path, directory).id
    node = svc.get_state(pid).nodes[-1]
    svc.add_proposals(pid, [Proposal(id="loss", suggested_ops=[
        PatchOp(op="replace", anchor=node.anchor, new_text="A did not improve loss."),
    ])])
    svc.decide_proposal(pid, "loss", "accept")
    signed = svc.acknowledge_proposal(pid, "loss", "Checked against the measurement.")
    assert signed.signoffs_top == 1
    claim, = signed.claims
    assert signed.proposals[0].claim_ids == [claim.id]
    assert signed.dependencies[0].claim_id == claim.id
    svc.close_project(pid)
    svc = PaperStudioService()
    svc.load_project(directory)
    restored = svc.get_state(pid)
    assert restored.claims == signed.claims and restored.dependencies == signed.dependencies
    fresh = svc.sync_external_source(pid, {path.name: source.replace("short", "substantially longer").encode()})
    assert fresh.signoffs_top == 1 and not fresh.invalidation["affected_proposal_ids"]
    assert fresh.proposals[0].author_signoff == signed.proposals[0].author_signoff
    assert fresh.claims[0].id == claim.id and fresh.claims[0].anchors != claim.anchors
    assert "did not improve loss" in svc.get_merged_view(pid).files[path.name]
    assert svc.undo(pid).claims == signed.claims
    assert svc.redo(pid).claims == fresh.claims


def test_supplied_provenance_scope_cannot_hide_an_explicit_assertion(tmp_path):
    from paperstudio.service import PaperStudioService

    path = tmp_path / "source.md"
    path.write_bytes(b"Opening.")
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "audit.paperproject").id
    node = svc.get_state(pid).nodes[0]
    spoofed = Claim(id="source-span-" + "a" * 32, text=node.text, anchors=[node.anchor],
                    scope="source_provenance")
    svc.add_claims(pid, [spoofed])
    state = svc.add_proposals(pid, [Proposal(id="edit", status="accept", claim_ids=[spoofed.id],
        suggested_ops=[PatchOp(op="replace", anchor=node.anchor, new_text="Preface.")])])
    assert len(state.claims) == 1 and state.claims[0].scope == "assertion"
    assert state.dependencies[0].claim_id == spoofed.id
    audit = svc.materialize_and_reingest(pid).claim_audit
    assert not audit.certified and audit.original_claim_dispositions[0].claim_id == spoofed.id


def test_generated_provenance_preserves_the_independent_scientific_audit(tmp_path):
    from paperstudio.service import PaperStudioService

    path = tmp_path / "source.md"
    path.write_bytes(b"We achieved 12% accuracy.")
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "audit.paperproject").id
    node = svc.get_state(pid).nodes[0]
    state = svc.add_proposals(pid, [Proposal(id="edit", status="accept", issue_dimension="prose_clarity",
        suggested_ops=[PatchOp(op="replace", anchor=node.anchor, new_text="We achieved 15% accuracy.")])])
    claim, = state.claims
    assert claim.scope == "source_provenance" and not claim.verified
    audit = svc.materialize_and_reingest(pid).claim_audit
    assert not audit.certified and audit.unsupported_addition_count == 1
    original, = audit.original_claim_dispositions
    assert original.claim_id == claim.id and original.disposition == "UNVERIFIABLE"


def _candidate(tmp_path, before, after, **fields):
    from paperstudio.service import PaperStudioService

    path = tmp_path / "source.md"
    path.write_bytes(before.encode())
    svc = PaperStudioService()
    pid = svc.open_project(path, tmp_path / "audit.paperproject").id
    node = svc.get_state(pid).nodes[0]
    state = svc.add_proposals(pid, [Proposal(id="edit", status="accept", **fields,
        suggested_ops=[PatchOp(op="replace", anchor=node.anchor, new_text=after)])])
    return svc, pid, state


def _positive_vote(svc, pid):
    a = svc.assess_candidate(pid)
    return {"candidate_hash": a.candidate_hash, "project_revision_id": a.project_revision_id,
            "by_proposal_id": {"edit": {"scientific_fidelity_pass": True}}}


@pytest.mark.parametrize("tamper", ["claim", "consumer", "edge", "path", "forged_typography", "stale"])
def test_favorable_vote_cannot_repair_missing_or_stale_scientific_grounding(tmp_path, tamper):
    svc, pid, state = _candidate(tmp_path, "We achieved 12%.", "We reached 12%.", kind="keep")
    assert svc.assess_candidate(pid, gate3_report=_positive_vote(svc, pid)).verified_eligible
    p = state.proposals[0]
    if tamper == "claim":
        state.claims.clear()
    elif tamper == "consumer":
        p.claim_ids = []
    elif tamper == "edge":
        state.dependencies.clear()
    elif tamper == "path":
        p.evidence_paths = ["invented.md"]
    elif tamper == "forged_typography":
        p.dependency_kind = "typographic_only"
        p.verification_status = "PROVED_BY_DETERMINISTIC_CHECK"
    else:
        p.verification_status = "STALE"
    svc._store(pid).save(state, action="simulate_missing_evidence", expected_version=state.project.version)
    vote = _positive_vote(svc, pid)
    a = svc.assess_candidate(pid, gate3_report=vote)
    assert a.draft_eligible and a.evaluation_status == "COMPLETE" and not a.verified_eligible
    code = "scientific_edit_unresolved" if tamper == "stale" else "scientific_grounding_missing"
    assert any(r.code == code and r.proposal_ids == ["edit"] for r in a.blocking_reasons)
    with pytest.raises(ValueError, match=code):
        svc.certify_release(pid, gate3_report=vote)


def test_declared_scientific_change_needs_more_than_its_original_quote(tmp_path):
    svc, pid, _ = _candidate(tmp_path, "Opening.", "Preface.", issue_dimension="scientific_rigor")
    a = svc.assess_candidate(pid, gate3_report=_positive_vote(svc, pid))
    assert a.claim_audit_certified and a.draft_eligible and not a.verified_eligible
    assert [r.code for r in a.blocking_reasons] == ["scientific_edit_unresolved"]


@pytest.mark.parametrize("before,after", [
    ("We  achieved 12%.", "We achieved 12%."), ("An opening.", "We begin here."), ("A word.", "A phrase."),
    ("We achieved 12%.", "We achieved 12%."),
])
def test_true_typography_signposts_and_annotations_do_not_need_a_scientific_graph(tmp_path, before, after):
    svc, pid, state = _candidate(tmp_path, before, after)
    state.claims.clear()
    state.dependencies.clear()
    p = state.proposals[0]
    p.claim_ids = []
    p.evidence_paths = []
    p.verification_status = "MISSING"
    p.dependency_kind = "unresolved"
    svc._store(pid).save(state, action="simulate_legacy", expected_version=state.project.version)
    a = svc.assess_candidate(pid, gate3_report=_positive_vote(svc, pid))
    assert a.verified_eligible and not a.blocking_reasons
