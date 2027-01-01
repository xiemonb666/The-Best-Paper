"""Regression checks for full-source analysis and preview projection."""

import pytest

from paperstudio.editorial.coherence import (
    RunningCoherenceLedger,
    audit_merged_manuscript_coherence,
    build_coherence_charter,
)
from paperstudio.editorial.diagnostics import (
    detect_computed_findings,
    detect_internal_contradictions,
    find_cross_paragraph_repetitions,
)
from paperstudio.ingest.common import SourceMap
from paperstudio.models import PatchOp, Project, ProjectState, Proposal, SourceFile, StructuralNode
from paperstudio.patch import PatchError, render_merged_preview
from paperstudio.research.expression_track import analyze_expression_and_coherence, build_research_bundle
from paperstudio.research.five_pass import (
    CommitmentPayoffCheck,
    FivePassReconstructionLedger,
    audit_five_pass_ledger,
)
from paperstudio.research.models import (
    DecisionReconstruction,
    OrphanedAdviceRecord,
    ScientificSufficiencyGate,
    SymbolConflictRecord,
)


def manuscript(*parts):
    source = SourceMap("\n\n".join(text for _, text in parts).encode())
    nodes = []
    pos = 0
    for i, (kind, text) in enumerate(parts):
        key = f"n{i}"
        nodes.append(StructuralNode(
            id=key, type=kind, order_index=i, text=text,
            anchor=source.anchor("main", pos, pos + len(text), occurrence_id="one", node_id=key),
        ))
        pos += len(text) + 2
    project = Project(name="Test", project_dir=".", format="markdown", entrypoint="main.md")
    file = SourceFile(id="main", path="main.md", sha256=source.sha256,
                      size_bytes=len(source.data), occurrence_ids=["one"])
    return ProjectState(project=project, files=[file], nodes=nodes), source


def test_complete_expression_includes_late_promises_and_every_conflict():
    defined = [f"x_{i}" for i in range(26)]
    unknown = [f"y_{i}" for i in range(26)]
    abstract = " ".join([*(f"Let {d}." for d in defined), *unknown, "ABSTRACT_END"])
    promise = "We show " + ("invariant " * 65) + "terminal inequality for stochastic losses."
    disclaimers = "We do not claim uniform convergence. " * 23 + "DISCLAIMER_END"
    state, _ = manuscript(
        ("title", "Scope"), ("abstract", abstract), ("paragraph", "Pilot budget."),
        ("theorem", "Let z_core := secret."), *(("paragraph", "Setup.") for _ in range(25)),
        ("paragraph", "Unexpectedly, a boundary emerged."),
        *(("paragraph", promise) for _ in range(15)), ("paragraph", disclaimers),
        ("paragraph", "The invariant terminal inequality controls stochastic losses."),
    )
    decision = DecisionReconstruction(
        manuscript_sha256="0" * 64, problem_decision="Choice", strongest_baseline="Control",
        sufficiency_gate=ScientificSufficiencyGate(status="SUFFICIENT_FOR_EXPOSITION"),
        symbol_conflicts=[SymbolConflictRecord(
            symbol=s, first_use_node_id="n1", issue_kind="undefined_symbol", evidence_snippets=[s, "second witness"],
        ) for s in unknown],
        orphaned_advice=[OrphanedAdviceRecord(node_id=f"n{i}", snippet="Check.", reason="Missing.")
                         for i in range(8)],
    )
    result = analyze_expression_and_coherence(state, decision)
    assert result.status == "complete" and result.execution_source == "offline_rules_only"
    assert result.submitted_units == result.evaluated_units == [node.id for node in state.nodes]
    assert not result.uncovered_units
    cps = {cp.stage: cp for cp in result.forward_checkpoints}
    assert cps["abstract"].inferable_now == abstract
    assert set(cps["abstract"].defined_symbols_so_far) == set(defined)
    assert set(cps["abstract"].forward_undefined_symbols) == set(unknown)
    assert "z_core" not in cps["pre_core_result"].defined_symbols_so_far
    assert result.narrative_mode == "paradox_or_anomaly"
    assert len(result.payoff_traces) == 15
    assert result.payoff_traces[-1].foreshadow_snippet == promise
    assert result.payoff_traces[-1].payoff_node_id == state.nodes[-1].id
    assert len(result.defensive_disclaimers) == 23
    assert result.defensive_disclaimers[-1]["snippet"] == disclaimers
    assert len(result.coherence_links) == len(unknown)
    assert all(link.key_evidence.endswith("second witness") for link in result.coherence_links)
    assert len(result.redundant_passages) == 15 * 14 // 2
    ids = {iv.intervention_id for iv in result.interventions}
    assert {"INT-DEF-23", "INT-SYM-26", "INT-ORPHAN-08", "INT-REDUND-105"} <= ids
    decision.sufficiency_gate.should_halt_polishing = True
    stop, = analyze_expression_and_coherence(state, decision).interventions
    assert stop.recommended_strategy == "keep_original"
    assert stop.downstream_ripple_node_ids == result.submitted_units


def test_reader_boundaries_follow_structure_and_preserve_appendix_evidence():
    state, _ = manuscript(
        ("heading", "# Paper"), ("heading", "## Introduction"),
        *(("paragraph", "Context.") for _ in range(21)),
        ("paragraph", "Appendix A shows a supporting example."), ("paragraph", "End of introduction."),
        ("heading", "## Results"), ("paragraph", "Final body."),
        ("heading", "## Appendix A"), ("paragraph", "We show a supplementary observation."),
    )
    trace = analyze_expression_and_coherence(state)
    checkpoints = {cp.stage: cp for cp in trace.forward_checkpoints}
    assert checkpoints["intro_end"].inferable_now == "End of introduction."
    assert checkpoints["ending"].inferable_now == "Final body."
    assert trace.payoff_traces[-1].foreshadow_node_id == state.nodes[-1].id
    assert trace.payoff_traces[-1].status == "unpaid_promise"


def test_bundle_coverage_tracks_both_offline_passes(monkeypatch):
    state, _ = manuscript(("comment", "No substantive manuscript text."))
    bundle = build_research_bundle(state, apply_persisted_freezes=False)
    assert bundle.status == bundle.expression_track.status == "partial"
    assert bundle.submitted_units == bundle.evaluated_units == []
    state, _ = manuscript(("paragraph", "A comparison against a baseline."), ("paragraph", "Final criterion."))
    bundle = build_research_bundle(state, apply_persisted_freezes=False)
    for item in (bundle, bundle.science_track, bundle.expression_track):
        assert item.execution_source == "offline_rules_only"
        assert item.submitted_units == item.evaluated_units == ["n0", "n1"]
        assert not item.uncovered_units and item.status == "complete"
    missing = bundle.science_track.model_copy(update={
        "evaluated_units": ["n0"], "uncovered_units": ["n1"], "status": "partial",
    })
    monkeypatch.setattr("paperstudio.research.expression_track.reconstruct_scientific_decision",
                        lambda *args, **kwargs: missing)
    partial = build_research_bundle(state, apply_persisted_freezes=False)
    assert partial.status == "partial" and partial.uncovered_units == ["n1"]
    assert partial.evaluated_units == ["n0"]


def test_full_charter_and_running_commitments():
    names = [f"Section {i}" for i in range(35)]
    state, _ = manuscript(*(("section", rf"\section{{{name}}}") for name in names))
    charter = build_coherence_charter(
        state.nodes, {"dropoff_danger_zones": names, "reviewer_objection_radar": names},
        {"layout_visual_blueprint": [{"title_en": n} for n in names]},
        {"notation": [{"symbol": n} for n in names], "competing_hypotheses": names,
         "baseline_reductions": names, "figure_roles": [{"node_id": n} for n in names]},
    )
    for key in ("notation_contracts", "section_sequence", "competing_hypotheses", "baseline_reductions",
                "layout_directives", "dropoff_danger_zones", "reviewer_objection_radar"):
        assert charter[key] == names
    assert [r["node_id"] for r in charter["figure_role_contracts"]] == names
    ledger = RunningCoherenceLedger(charter)
    long = "content " * 127 + "TAIL"
    for i, name in enumerate(names):
        ledger.record(id_hint=name, node_id=f"n{i}", section_title=name, kind="move",
                      issue_dimension="curiosity_tension" if i else "over_defense",
                      title=name, what_changed=long, charm_hook=long, dependency_term=name,
                      takeaway_after="Payoff", revised_excerpt=long)
    receipt = ledger.to_prompt_dict()
    assert [r["excerpt"] for r in receipt["recent_actual_revised_prose"]] == [long] * len(names)
    assert receipt["proposals_by_thread"]["curiosity_arc"][-1]["change"] == long
    assert receipt["anti_defense_voice_cleanups_keep_uniform"][0].endswith(long)
    assert receipt["active_curiosity_promises_to_pay_off"][-1].endswith(long)
    assert receipt["terminology_and_framing_shifts_to_keep_consistent"][-1]["summary"] == long
    assert receipt["trimmed_or_relocated_passages_do_not_orphan_backrefs"][-1]["summary"] == long


def test_coherence_reads_late_references_but_respects_local_antecedent():
    prefix = "We repeat the setup. " * 20
    state, source = manuscript(("paragraph", "A surrogate and an estimator are available."),
                               ("paragraph", prefix + "This surrogate uses this estimator."))
    view = render_merged_preview(state, {"main": source.data})
    view.blocks[0].text = "A baseline is available."
    audit = audit_merged_manuscript_coherence(state.nodes, view, [], [])
    assert audit["status"] == "complete" and audit["evaluated_units"] == ["n0", "n1"]
    assert sum(s["seam_type"] == "dangling_anaphora" for s in audit["seams"]) == 2
    view.blocks[1].text = prefix + "A second surrogate is available. This surrogate is local."
    clean = audit_merged_manuscript_coherence(state.nodes, view, [], [])
    assert not any(s["seam_type"] == "dangling_anaphora" for s in clean["seams"])
    view.blocks.pop()
    partial = audit_merged_manuscript_coherence(state.nodes, view, [], [])
    assert partial["status"] == "partial" and partial["uncovered_units"] == ["n1"]
    assert partial["evaluated_units"] == ["n0"]


def test_uncapped_inline_math_long_diagnostics_and_contradictions():
    equation = "z = " + " + ".join(f"x_{{{i}}}" for i in range(36))
    inline_equation = "$" + equation + "$"
    prose = "Several terms " * 120 + "ENDING."
    parts = [("paragraph", f"We compute {inline_equation}."), ("paragraph", prose),
             ("equation", equation), ("paragraph", "A statement. " * 56 + "In the limit the cost vanishes.")]
    state, _ = manuscript(*parts)
    findings = detect_computed_findings(state.nodes)
    inline = next(f for f in findings if f["bottleneck_tag"] == "unmotivated_definition")
    assert inline["matched_text"] == inline_equation and "x_{35}" in inline["why_en"]
    assert any(f["matched_text"] == prose for f in findings)
    assert not any(f["bottleneck_tag"] == "unmotivated_equation" for f in findings)
    state.nodes.pop()
    assert any(f["bottleneck_tag"] == "unmotivated_equation" and f["matched_text"] == equation
               for f in detect_computed_findings(state.nodes))
    state, _ = manuscript(*(("paragraph", "We need no additional parameters.") for _ in range(7)),
                          ("table", "Parameters: 130M, 7M, 10M, 20M, 30M, 40M and 131M."),
                          ("table", "Parameters: 50M and 51M."))
    contradictions = detect_internal_contradictions(state.nodes)
    assert len(contradictions) == 7
    assert all("130M" in c["why_en"] and "51M" in c["why_en"] for c in contradictions)


def test_common_content_tokens_still_match_after_many_postings():
    p = "alpha beta gamma " * 11
    q = "gamma beta alpha " * 11
    state, _ = manuscript(*(("paragraph", p) for _ in range(29)), ("paragraph", q))
    hits, total = find_cross_paragraph_repetitions(state.nodes, return_pair_count=True)
    assert total == 30 * 29 // 2
    assert hits[-1][0].id == "n29" and hits[-1][2:] == (0.0, 1.0)


def test_five_pass_does_not_lose_qualifiers_in_failure_details():
    text = "A long promise " * 75 + "ONLY WITH A CONTROL."
    ledger = FivePassReconstructionLedger(
        manuscript_sha256="a" * 64,
        pass4_commitments=[CommitmentPayoffCheck(promise_text=text, promise_source="abstract",
                                                 double_deleted_example_detected=True, stale_caption_detected=True)],
    )
    report = audit_five_pass_ledger(ledger)
    assert report["status"] == "BLOCK"
    assert sum(text in issue for issue in report["issues"]) == 3


@pytest.mark.parametrize("change", [
    {"char_end": 999}, {"char_start": 0}, {"utf16_end": 2}, {"byte_start": 2},
    {"line_end": 2}, {"source_sha256": "0" * 64}, {"original_span_sha256": "0" * 64},
    {"occurrence_id": "missing"}, {"source_file_id": "unknown"},
])
def test_invalid_diagnostic_warns_without_displacing_real_edits(change):
    state, source = manuscript(("paragraph", "甲🙂 blue."))
    good = source.anchor("main", 1, 2, occurrence_id="one")
    bad = good.model_copy(update=change)
    addition = PatchOp(op="insert", anchor=source.anchor("main", 8, 8), new_text=" A dotted curve.")
    state.proposals = [
        Proposal(id="note", source_anchors=[bad]),
        Proposal(id="correct", source_anchors=[good]),
        Proposal(id="addition", status="accept", kind="insert", suggested_ops=[addition]),
    ]
    view = render_merged_preview(state, {"main": source.data})
    assert view.files["main.md"] == "甲🙂 blue. A dotted curve."
    assert len(view.warnings) == 1 and "offset mismatch" in view.warnings[0] and "note" in view.warnings[0]
    assert [(s.text, s.proposal_ids) for s in view.blocks[0].segments if s.proposal_ids] == [
        ("🙂", ["correct"]), (" A dotted curve.", ["addition"]),
    ]
    assert state.proposals[0].source_anchors == [bad]


def test_malformed_edit_still_fails_and_valid_diagnostics_are_silent():
    state, source = manuscript(("paragraph", "Neutral text."))
    quote = source.anchor("main", 0, 7)
    state.proposals = [Proposal(id="note", source_anchors=[quote])]
    assert not render_merged_preview(state, {"main": source.data}).warnings
    state.proposals[0].suggested_ops = [
        PatchOp(op="replace", anchor=quote.model_copy(update={"byte_start": 2}), new_text="Other"),
    ]
    assert render_merged_preview(state, {"main": source.data}).warnings
    with pytest.raises(PatchError, match="invalid_anchor"):
        render_merged_preview(state, {"main": source.data}, mode="preview")
