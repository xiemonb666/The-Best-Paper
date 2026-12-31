"""Adversarial end-to-end controls for mathematical edits and evidence pointers."""

from pathlib import Path

import pytest

from paperstudio.models import PatchOp, Proposal, SemanticParaphraseDisposition
from paperstudio.service import PaperStudioService
from paperstudio.v8 import audit_bidirectional_claims, issue_release_certificate


def _project(tmp_path: Path, body: str, *, markdown=False):
    path = tmp_path / ("study.md" if markdown else "study.tex")
    source = body if markdown else "\\begin{document}\n" + body + "\n\\end{document}"
    path.write_bytes(source.encode())
    service = PaperStudioService()
    pid = service.open_project(path, tmp_path / "review.paperproject").id
    return service, pid


def _approve_pair(service, pid, old, new):
    service.acknowledge_proposal(pid, "edit", "Checked the revised argument.")
    state = service.get_state(pid)
    state.proposals[0].semantic_paraphrases = [
        SemanticParaphraseDisposition(
            source_anchors=[n.anchor for n in old], revised_anchors=[n.anchor for n in new],
            verified=True, verification_status="AUTHOR_CONFIRMED", evidence_ids=["editor-review"],
        )
    ]
    service._store(pid).save(state, action="record_review", expected_version=state.project.version)
    a = service.assess_candidate(pid)
    return {"candidate_hash": a.candidate_hash, "project_revision_id": a.project_revision_id,
            "by_proposal_id": {"edit": {"scientific_fidelity_pass": True}}}


@pytest.mark.parametrize("result", ["theorem", "lemma", "proposition"])
def test_preserving_labels_and_changing_the_proof_does_not_prove_a_new_result(tmp_path, result):
    service, pid = _project(tmp_path, (
        rf"\begin{{{result}}}\label{{res:count}}Each cell has $k+3$ faces.\end{{{result}}}" + "\n"
        r"\begin{proof}\label{arg:count}Counting gives $k+3$ faces.\end{proof}"
    ))
    assert service.certify_release(pid).export_kind == "verified"
    old = [n for n in service.get_state(pid).nodes if n.type in {result, "proof"}]
    assert len(old) == 2
    service.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=n.anchor, new_text=n.text.replace("k+3", "k")) for n in old
    ])])
    revised = service.materialize_and_reingest(pid)
    new = [n for n in revised.nodes if n.type in {result, "proof"}]
    assert [n.label for n in old] == [n.label for n in new]
    vote = _approve_pair(service, pid, old, new)
    audit = service.materialize_and_reingest(pid).claim_audit
    assert not audit.certified and not audit.semantic_paraphrases
    assert audit.unresolved_count >= 2 and audit.unsupported_addition_count >= 2
    with pytest.raises(ValueError, match="claim_audit_uncertified"):
        service.certify_release(pid, gate3_report=vote)


@pytest.mark.parametrize(("body", "reason"), [
    (r"We establish optimality in Section 6.", "missing_target"),
    (r"Table~3 shows a gain of 8.4\%.", "missing_target"),
    (r"We prove the bound in \S 4. % \section{Proof}", "missing_target"),
    (r"See Sections 1 and 3.\section{Methods}This section contains our methods.", "missing_target"),
    (r"See Sections~1, 2, and 7.\section{First}Start.\section{Second}End.", "missing_target"),
    (r"See Table 1.\begin{table}\centering\end{table}", "empty_target"),
    (r"See Table 1.\begin{table}\centering\begin{tabular}{cc}\hline\end{tabular}\end{table}", "empty_target"),
    (r"Accuracy is 85\% (Table 1).\begin{table}Accuracy & 32\%\end{table}", "unsupported_quantity"),
    (r"Accuracy is 85\% (Table 1).\begin{table}Accuracy & 32\% \\ Recall & 85\%\end{table}",
     "unsupported_quantity"),
    (r"Table 1 shows a gain of 8.4\%.\begin{table}Loss & -8.4\%\end{table}", "unsupported_quantity"),
    (r"Table 1 shows a gain of 8.4\%.\begin{table}Loss & 8.4\%\end{table}", "unsupported_quantity"),
    (r"We achieve 77\% precision (Table 1).\begin{table}Recall & 77\%\end{table}", "unsupported_quantity"),
    (r"Table 1 shows a gain of 8.4\%.\begin{table}Time & 8.4 seconds\end{table}", "unsupported_quantity"),
    (r"We prove termination. See Section 1.\section{Setup}Some notation.", "missing_proof"),
    (r"We prove termination in §1.\section{Setup}This is the setup.", "missing_proof"),
    (r"\section{Main}We prove this in Section 1.", "empty_target"),
    (r"We prove the result in Section~\ref{details}.\section{Setup}\label{details}"
     r"\iffalse\begin{proof}Count the paths.\end{proof}\fi Other details.", "missing_proof"),
    (r"Table~\ref{details} shows a gain of 8.4\%.\section{Setup}\label{details}Gain: 8.4\%.",
     "wrong_target_type"),
    (r"Table~\ref{cost} shows a gain of 8.4\%."
     r"\begin{table}\caption{Cost}\label{cost}\begin{tabular}{cc}Gain & 2.2\% \\ \end{tabular}\end{table}"
     r"\begin{table}\caption{Other}Gain: 8.4\%.\end{table}", "unsupported_quantity"),
    (r"Table 1 shows a gain of 8.4\%.\begin{table}\caption{Gain of 8.4\%}\end{table}", "empty_target"),
])
def test_missing_wrong_or_empty_evidence_blocks_even_without_edits(tmp_path, body, reason):
    service, pid = _project(tmp_path, body)
    a = service.assess_candidate(pid)
    assert not a.verified_eligible
    gaps = [r for r in a.blocking_reasons if r.code == "unsupported_reference_claim"]
    assert reason in {r.details["reason"] for r in gaps}
    with pytest.raises(ValueError, match="unsupported_reference_claim"):
        service.certify_release(pid)
    # Clearing assessment flags cannot bypass the check on the actual revision.
    forged = a.model_copy(update={"verified_eligible": True, "baseline_clean": True,
                                  "blocking_reasons": [], "missing_evidence": []})
    with pytest.raises(ValueError, match="incomplete_release_checks"):
        issue_release_certificate(forged, service.materialize_and_reingest(pid))


def test_author_approval_does_not_supply_the_missing_table(tmp_path):
    service, pid = _project(tmp_path, r"We observed a 15\% gain.")
    old = [n for n in service.get_state(pid).nodes if n.type == "paragraph"]
    service.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=old[0].anchor,
                new_text=old[0].text + "\n\n" + r"Table 7 additionally confirms a gain of 21\%."),
    ])])
    new = [n for n in service.materialize_and_reingest(pid).nodes if n.type == "paragraph"]
    vote = _approve_pair(service, pid, old, new)
    with pytest.raises(ValueError, match="unsupported_reference_claim"):
        service.certify_release(pid, gate3_report=vote)


@pytest.mark.parametrize("body", [
    r"\section{Start}We prove convergence in Section 2.\section{Argument}"
    r"\begin{proof}Apply the contraction principle.\end{proof}",
    r"We prove termination in Section~\ref{arg}.\section{Argument}\label{arg}"
    r"\begin{proof}Each step removes an edge from the finite graph.\end{proof}",
    r"We report a gain of 8.40\% in Table~\ref{delta}."
    r"\begin{table}\caption{Accuracy}\label{delta}\begin{tabular}{cc}Gain & 8.4\% \\ \end{tabular}\end{table}",
    r"Accuracy is 85\% (Table 1).\begin{table}\begin{tabular}{lc}Method & Accuracy (\%) \\"
    r"Proposed & 85 \\ Baseline & 32 \\\end{tabular}\end{table}",
    r"See Sections 1 and 2.\section{First}Start.\section{Second}End.",
    r"See Section 1.1.\section{Results}\subsection{Runtime}Timings follow.",
    r"Short note. % Section 80 is absent." + "\n" + r"\iffalse We prove this in Section 9.\fi",
])
def test_retained_targets_and_inactive_references_allow_release(tmp_path, body):
    service, pid = _project(tmp_path, body)
    assert service.certify_release(pid).export_kind == "verified"


def test_markdown_code_cannot_fabricate_a_section(tmp_path):
    body = "We prove the bound in Section 4.\n\n~~~\n# 4 Derivation\nProof. Count the paths.\n~~~"
    service, pid = _project(tmp_path, body, markdown=True)
    with pytest.raises(ValueError, match="unsupported_reference_claim"):
        service.certify_release(pid)


def test_cross_file_proof_is_resolved_in_reading_order(tmp_path):
    (tmp_path / "derivation.tex").write_bytes(
        rb"\section{Analysis}\begin{proof}Apply the chain rule twice.\end{proof}"
    )
    service, pid = _project(tmp_path, r"\section{Overview}We prove the result in Section 2.\input{derivation}")
    assert service.certify_release(pid).export_kind == "verified"


@pytest.mark.parametrize(("before", "after"), [
    ("Assume P(x) and Q(y).", "Assume P(y) and Q(x)."),
    ("$x$ is blue and $y$ is red.", "$y$ is blue and $x$ is red."),
    ("A is bounded.", "a is bounded."),
    ("The graph is connected.", "The graph is planar."),
    ("Each factor is continuous.", "Each factor is differentiable."),
])
def test_individual_site_waivers_cannot_substitute_for_formal_equivalence(tmp_path, before, after):
    body = "\n".join(
        rf"\begin{{{kind}}}\label{{block:{kind}}}{before}\end{{{kind}}}" for kind in ("theorem", "proof")
    )
    service, pid = _project(tmp_path, body)
    state = service.get_state(pid)
    source = [n for n in state.nodes if n.type in {"theorem", "proof"}]
    service.add_proposals(pid, [Proposal(id="edit", status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=n.anchor, new_text=n.text.replace(before, after)) for n in source
    ])])
    revision = service.materialize_and_reingest(pid)
    target = [n for n in revision.nodes if n.type in {"theorem", "proof"}]
    approvals = [
        SemanticParaphraseDisposition(
            source_anchors=[left.anchor], revised_anchors=[right.anchor], verified=True,
            verification_status="AUTHOR_CONFIRMED", evidence_ids=["checked-by-author"],
        )
        for left, right in zip(source, target, strict=True)
    ]
    audit = audit_bidirectional_claims(state, revision.nodes, semantic_paraphrases=approvals)
    assert not audit.certified and not audit.semantic_paraphrases
    assert not service.assess_candidate(pid).verified_eligible


def test_stale_matching_formal_strings_cannot_override_source_bytes(tmp_path):
    service, pid = _project(tmp_path, r"\begin{lemma}\label{res}All fibers have $p+2$ elements.\end{lemma}")
    state = service.get_state(pid)
    old = service._originals(state)
    lemma = next(n for n in state.nodes if n.type == "lemma")
    lemma.text = lemma.text.replace("p+2", "p")
    audit = audit_bidirectional_claims(state, state.nodes, originals=old)
    assert not audit.certified and audit.unresolved_count


def test_formal_equivalence_is_accepted_with_preserved_structure(tmp_path):
    service, pid = _project(tmp_path, r"\begin{lemma}\label{res}The share is $m/(m+n)$.\end{lemma}")
    source = next(n for n in service.get_state(pid).nodes if n.type == "lemma")
    service.add_proposals(pid, [Proposal(status="accept", suggested_ops=[
        PatchOp(op="replace", anchor=source.anchor, new_text=source.text.replace("m+n", "n+m"))
    ])])
    audit = service.materialize_and_reingest(pid).claim_audit
    assert audit.certified and audit.semantic_paraphrases
    assert audit.semantic_paraphrases[0].verification_status == "PROVED_BY_DETERMINISTIC_CHECK"
