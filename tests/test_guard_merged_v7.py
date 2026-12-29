"""Exercise v7 manuscript checks against real, byte-anchored patch results."""

from hashlib import sha256

import pytest

from paperstudio.guard import validate_merged
from paperstudio.guard._merged import verified_alpha_renamings
from paperstudio.ingest import SourceMap
from paperstudio.models import Dependency, PatchOp, Project, ProjectState, Proposal, SourceFile, StructuralNode
from paperstudio.patch import apply_patches
from paperstudio.service import _evaluate


def _paper(text, *, markdown=False, **extra):
    path = "paper.md" if markdown else "paper.tex"
    project = Project(name="Guard", project_dir=".", entrypoint=path,
                      format="markdown" if markdown else "latex")
    files = {name: contents.encode() for name, contents in {path: text, **extra}.items()}
    state = ProjectState(project=project, files=[
        SourceFile(id=name, path=name, sha256=sha256(raw).hexdigest(), size_bytes=len(raw))
        for name, raw in files.items()
    ])
    return state, files


def _span(files, needle, name="paper.tex", *, point=False):
    source = SourceMap(files[name])
    start = source.text.index(needle)
    return source.anchor(name, start, start if point else start + len(needle))


def _replace(files, old, new, name="paper.tex"):
    return PatchOp(op="replace", anchor=_span(files, old, name), new_text=new)


def _rename(pid, *ops, status="accept"):
    return Proposal(id=pid, status=status, suggested_ops=list(ops),
                    guard_exempt_intent="global_alpha_renaming")


def _review(state, files, mode="accepted"):
    result = apply_patches(state, files, mode=mode, shared_policy="all_occurrences")
    review = validate_merged(state, files, result.merged, selected_ids=result.selected_ids)
    return review, result


@pytest.mark.parametrize("kind", ["requires_definition", "co_required", "notation_consistency", "narrative_arc"])
@pytest.mark.parametrize("inactive", ["gap", "quote", "custom", "empty_insert", "empty_delete"])
def test_selected_no_op_cannot_supply_dependency(kind, inactive):
    state, files = _paper("Introduction. Results.")
    consumer = Proposal(id="consumer", status="accept", suggested_ops=[
        _replace(files, "Results.", "Use ARC.")])
    provider = Proposal(id="provider", status="accept", kind="scientific_gap")
    if inactive == "quote":
        provider.suggested_ops = [_replace(files, "Introduction.", "Introduction.")]
    elif inactive == "custom":
        provider.status = "custom"
        provider.suggested_ops = [_replace(files, "Introduction.", "Let ARC denote cost.")]
        provider.custom_ops = [_replace(files, "Introduction.", "Introduction.")]
    elif inactive.startswith("empty_"):
        provider.suggested_ops = [PatchOp(op=inactive.removeprefix("empty_"),
                                          anchor=_span(files, "Introduction.", point=True))]
    state.proposals = [provider, consumer]
    state.dependencies = [Dependency(source_proposal_id=consumer.id, target_proposal_id=provider.id,
                                     kind=kind, term="ARC" if kind == "requires_definition" else None)]
    report, result = _review(state, files)
    assert report.change_class == "UNSUPPORTED_DRIFT"
    assert any(c.code == "dependency_" + kind and c.status == "BLOCK" and c.proposal_id == consumer.id
               for c in report.checks)
    assert result.merged["paper.tex"] == b"Introduction. Use ARC."
    consumer.status = "reject"
    assert _review(state, files)[0].status == "PASS"


def test_definition_in_merged_text_can_satisfy_a_missing_provider():
    state, files = _paper("Introduction. Results.")
    state.proposals = [
        Proposal(id="consumer", status="custom", custom_ops=[
            _replace(files, "Results.", "Let ARC denote the cost. Use ARC.")]),
        Proposal(id="gap", kind="scientific_gap", status="accept"),
    ]
    state.dependencies = [Dependency(source_proposal_id="consumer", target_proposal_id="gap",
                                     kind="requires_definition", term="ARC")]
    assert _review(state, files)[0].status == "PASS"


def test_no_op_is_neither_a_conflicting_edit_nor_an_ordering_provider():
    state, files = _paper("Before. After.")
    state.proposals = [
        Proposal(id="noop", kind="scientific_gap", status="accept"),
        Proposal(id="edit", status="accept", suggested_ops=[_replace(files, "Before.", "Now.")]),
    ]
    edge = Dependency(source_proposal_id="edit", target_proposal_id="noop", kind="conflicts_with")
    state.dependencies = [edge]
    assert _review(state, files)[0].status == "PASS"
    edge.kind = "ordering"
    assert _review(state, files)[0].status == "BLOCK"


def test_alpha_renaming_uses_the_exact_selection_and_expanded_document():
    state, files = _paper(
        "Let $x$ denote cost. \\input{body}\\input{body}\n% $x$\n\\verb|$x$|",
        **{"body.tex": r"Use \(x_i+x^2\).", "unused.tex": "$x$."},
    )
    state.proposals = [
        _rename("definition", _replace(files, "$x$", "$z$")),
        _rename("use", _replace(files, "x_i+x^2", "z_i+z^2", "body.tex"), status="pending"),
    ]
    partial, result = _review(state, files)
    assert partial.status == "BLOCK"
    assert verified_alpha_renamings(state, files, result.merged) == {}
    complete, result = _review(state, files, "preview")
    assert complete.status == "PASS"
    assert verified_alpha_renamings(state, files, result.merged, selected_ids=result.selected_ids) == {
        "definition": {"x": "z"}, "use": {"x": "z"},
    }
    stale = {**result.merged, "body.tex": br"Use \(z_i+x^2\)."}
    assert verified_alpha_renamings(state, files, stale, selected_ids=result.selected_ids) == {}


def test_alpha_service_rechecks_partial_selection_and_interacting_fragments():
    before = "Let $x$ vary. Use $x^2$. Cost is 7 ms."
    state, files = _paper(before)
    state.nodes = [StructuralNode(type="paragraph", text=before, anchor=_span(files, before))]
    state.proposals = [
        _rename("first", _replace(files, "$x$", "$z$")),
        _rename("last", _replace(files, "$x^2$", "$z^2$"), status="pending"),
    ]
    assert _evaluate(state, files)[0].status == "BLOCK"
    assert _evaluate(state, files, mode="preview")[0].status == "PASS"
    assert all(p.guard_status == "PASS" for p in state.proposals)
    assert _evaluate(state, files)[0].status == "BLOCK"
    state.proposals.append(Proposal(id="drift", status="accept", suggested_ops=[_replace(files, "7", "8")]))
    report, _ = _evaluate(state, files, mode="preview")
    assert any(c.code == "number_drift" and c.status == "BLOCK" for c in report.checks)


@pytest.mark.parametrize(("before", "after", "mapping"), [
    (r"Let $\alpha$ vary. \[\alpha_t < \alpha\]", r"Let $\beta$ vary. \[\beta_t < \beta\]",
     {r"\alpha": r"\beta"}),
    (r"Take $x_i < y_i$. Now $x+y$.", r"Take $s_i < t_i$. Now $s+t$.", {"x": "s", "y": "t"}),
    (r"Let $θ$ vary. \begin{equation}θ^2\end{equation}",
     r"Let $φ$ vary. \begin{equation}φ^2\end{equation}", {"θ": "φ"}),
])
def test_consistent_math_renaming_uses_actual_custom_ops(before, after, mapping):
    state, files = _paper(before)
    p = _rename("rename", _replace(files, before, "Unrelated."), status="custom")
    p.custom_ops = [_replace(files, before, after)]
    state.proposals = [p]
    report, result = _review(state, files)
    assert report.status == "PASS"
    assert verified_alpha_renamings(state, files, result.merged) == {"rename": mapping}


@pytest.mark.parametrize(("before", "after"), [
    ("Take $x$. Use $x$.", "Take $z$. Use $x$."),
    ("Take $x$. Use $x$.", "Take $z$. Use $t$."),
    ("$x+y$", "$y+y$"),
    ("$x+y$", "$z+z$"),
    ("$x<y$", "$y<x$"),
    ("$x<2$", "$z>2$"),
    ("$x_1$", "$z_2$"),
    ("$x$ costs 3 ms.", "$z$ costs 5 ms."),
    ("Model A achieved 90%.", "Model B achieved 90%."),
    ("Model $A$ achieved 90%.", "Model $B$ achieved 90%."),
    (r"$x$ holds \cite{x}.", r"$y$ holds \cite{y}."),
    ("Let $x$ vary. Use $xy$.", "Let $z$ vary. Use $xy$."),
    (r"$\sin(x)$", r"$\cos(z)$"),
    ("$x$ converges. Use x.", "$z$ converges. Use x."),
    ("$x$ converges. \\input{unknown}", "$z$ converges. \\input{unknown}"),
    ("$x$ converges.", "$z$ does not converge."),
])
def test_alpha_intent_cannot_excuse_partial_renames_capture_or_semantic_changes(before, after):
    state, files = _paper(before)
    state.proposals = [_rename("rename", _replace(files, before, after))]
    report, result = _review(state, files)
    assert report.status == "BLOCK" and report.change_class == "UNSUPPORTED_DRIFT"
    assert any(c.code == "unverified_alpha_renaming" and c.proposal_id == "rename" for c in report.checks)
    assert verified_alpha_renamings(state, files, result.merged) == {}


@pytest.mark.parametrize("transfer", ["target", "two_ops", "two_proposals", "replace"])
def test_negation_cannot_move_between_separate_claims(transfer):
    before = "A does not converge.\n\nB does converge."
    after = "A does converge.\n\nB does not converge."
    state, files = _paper(before)
    start = _span(files, "not ")
    pos = before.rindex("converge.")
    target = SourceMap(files["paper.tex"]).anchor("paper.tex", pos, pos)
    delete = PatchOp(op="delete", anchor=start)
    insert = PatchOp(op="insert", anchor=target, new_text="not ")
    p = Proposal(id="transfer", kind="move", status="accept")
    state.proposals = [p]
    if transfer == "target":
        delete.target_anchor = target
        p.suggested_ops = [delete]
    elif transfer == "two_ops":
        p.suggested_ops = [delete, insert]
    elif transfer == "two_proposals":
        p.suggested_ops = [delete]
        state.proposals.append(Proposal(id="other", kind="insert", status="accept", suggested_ops=[insert]))
    else:
        p.kind = "replace"
        p.suggested_ops = [_replace(files, before, after)]
    report, result = _review(state, files)
    assert result.merged["paper.tex"].decode() == after
    assert any(c.code == "negation_drift" and c.status == "BLOCK" for c in report.checks)


@pytest.mark.parametrize("markdown", [False, True])
def test_switching_valid_citations_across_independent_edits(markdown):
    first, second = ("[@first]", "[@second]") if markdown else (r"\cite{first}", r"\cite{second}")
    state, files = _paper(f"A converges {first}.\n\nB diverges {second}.", markdown=markdown)
    state.bib_keys = ["first", "second"]
    state.proposals = [
        Proposal(id=old, status="accept", suggested_ops=[_replace(files, old, new, state.project.entrypoint)])
        for old, new in [(first, second), (second, first)]
    ]
    report, _ = _review(state, files)
    assert [(c.code, c.status) for c in report.checks] == [("citation_binding_drift", "BLOCK")]


def test_intact_claim_reordering_preserves_negations_and_sources():
    first, second = r"A does not converge \cite{first}.", r"B converges \cite{second}."
    state, files = _paper(first + "\n\n" + second)
    state.bib_keys = ["first", "second"]
    state.proposals = [Proposal(id="reorder", status="accept", kind="move", suggested_ops=[
        _replace(files, first + "\n\n" + second, second + "\n\n" + first)])]
    assert _review(state, files)[0].status == "PASS"
