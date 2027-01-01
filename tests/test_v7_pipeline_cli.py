"""Wave 2 contracts across local storage, native host, simulated provider and CLI."""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zipfile import ZipFile

import pytest
from typer.testing import CliRunner

from paperstudio.citation.verifier import CitationAuditReport, CitationEntryAudit
from paperstudio.cli import app
from paperstudio.editorial import pipeline as pl
from paperstudio.providers import ConsentRequired, ProviderError, ProviderGateway, codex
from paperstudio.service import PaperStudioService

TEXT = """# Introduction

The first premise holds. Leave this sentence alone.

The second premise holds.

Here we introduce the example.

## Results

The first observation follows.

The comparison is precise.

The last claim holds.
"""


def project(tmp_path, text=TEXT, name="main.md"):
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    svc = PaperStudioService()
    proj = svc.open_project(source, project_dir=tmp_path / "paper.paperproject")
    state = svc.get_state(proj.id)
    return SimpleNamespace(svc=svc, pid=proj.id, path=Path(proj.project_dir), pipe=pl.PaperAnalysisPipeline(),
                           nodes=state.nodes, args=(svc, proj.id))


@pytest.fixture
def doc(tmp_path):
    return project(tmp_path)


def node(doc, text):
    return next(n for n in doc.nodes if text in n.text)


def issue(doc, key, text):
    return dict(issue_id=key, node_id=node(doc, text).id, section_title="Introduction", target_quote=text,
                title="Trace this premise", issue_dimension="prose_clarity", severity="medium",
                why_problem_zh="Hidden premise", proposed_direction_zh="State the premise.")


def edit(doc, text, revised="", kind="replace", **kwargs):
    return dict(node_id=node(doc, text).id, target_quote=text, revised_text=revised, kind=kind, **kwargs)


def score(pid, passed=True):
    return dict(proposal_id=pid, scientific_fidelity_pass=passed, scientific_fidelity_score=8.0,
                curiosity_and_pull_score=8.0, coherence_fit_score=8.0, voice_naturalness_score=8.0,
                overall_edit_score=8.0, verdict="strong_upgrade", rationale_zh="Clear.")


def cli(*args, code=0):
    result = CliRunner().invoke(app, list(map(str, args)))
    assert result.exit_code == code, (result.output, result.exception)
    assert "Traceback" not in result.output
    return result.output


@pytest.mark.parametrize("closed_book", [False, True])
def test_codex_uses_configured_model_and_keeps_sandbox(closed_book):
    with patch.object(codex, "_launcher", return_value=("codex",)):
        provider = pl.build_provider_from_config(pl.AnalysisConfig(provider="codex_cli", disable_web_search=closed_book))
        explicit = pl.build_provider_from_config(pl.AnalysisConfig(provider="codex_cli", model="chosen"))
    assert provider.model == "configured-default" and explicit.model == "chosen"
    with patch.object(asyncio, "create_subprocess_exec", AsyncMock(return_value=SimpleNamespace(returncode=0))) as proc, \
            patch.object(codex, "_communicate", AsyncMock(return_value=(b"{}", b""))) as send:
        asyncio.run(provider._generate("private", {}, 10))
        args = proc.call_args.args
        assert "--model" not in args and "--ignore-user-config" not in args and "private" not in args
        assert "read-only" in args and "--ephemeral" in args and send.call_args.args[1] == b"private"
        overrides = [args[i + 1] for i, arg in enumerate(args) if arg == "-c"]
        assert "--web-search" not in args and 'approval_policy="never"' in overrides
        assert ('web_search="disabled"' in overrides) == closed_book
        assert ("features.shell_tool=false" in overrides) == closed_book


def test_offline_gate_empty_selection_and_stale_binding(tmp_path):
    doc = project(tmp_path, r"""\documentclass{article}
\begin{document}
\section{Introduction}
Known premise \cite{absent}.
\end{document}
""", "main.tex")
    cli("diagnose", doc.path, "--json")
    state = doc.svc.get_state(doc.pid)
    plan = doc.pipe.load_diagnosis_plan(doc.path)
    assert plan["manuscript_sha256"] == pl.manuscript_sha256(state)
    assert plan["issues"] and state.proposals and all(not p.suggested_ops for p in state.proposals)
    assert json.loads(cli("analyze", doc.path, "--approved", "", "--json"))["proposals_count"] == 0
    key = next(it["issue_id"] for it in plan["issues"] if it["issue_dimension"] == "citation_rigor")
    cli("approve", doc.path, "--skip", key)
    doc.pipe.run(*doc.args, pl.AnalysisConfig())
    assert not any(p.issue_dimension == "citation_rigor" for p in doc.svc.get_state(doc.pid).proposals)
    cli("approve", doc.path, "--ids", "unknown", code=1)
    cli("approve", doc.path, "--all")
    stale = tmp_path / "stale.json"
    stale.write_text(json.dumps({**plan, "manuscript_sha256": "0" * 64}), encoding="utf8")
    cli("approve", doc.path, "--plan-file", stale, code=1)
    # v7.1 fail-closed contract: stale approved plan MUST refuse optimization with exit code 1!
    stale_out = cli("analyze", doc.path, "--approved-plan", stale, "--intensity", "surgical_polish",
                    "--lang", "en", "--json", code=1)
    assert "stale" in stale_out.lower()
    # Re-approving the current plan succeeds cleanly
    outcome = json.loads(cli("analyze", doc.path, "--intensity", "surgical_polish", "--lang", "en", "--json"))
    assert outcome["proposals_count"] >= 1
    assert any(p.issue_dimension == "citation_rigor" for p in doc.svc.get_state(doc.pid).proposals)


def test_critical_citations_only(doc):
    n = doc.nodes[0].model_copy(update={"text": r"See \cite{lint,duplicate,x,y,z}."})
    entries = [
        CitationEntryAudit(key="lint", cited_in_body=True, local_issues=["missing_doi", "missing_venue"]),
        CitationEntryAudit(key="duplicate", cited_in_body=True, local_issues=["duplicate_key"]),
        *[CitationEntryAudit(key=k, cited_in_body=True, verification_status=status) for k, status in
          zip("xyz", ("UNDEFINED_KEY", "SUSPECT_HALLUCINATION", "METADATA_MISMATCH"))],
    ]
    audit = CitationAuditReport(mode="online", entries=entries, undefined_keys=["x"])
    finding, = pl._citation_findings([n], audit, True)
    assert "duplicate" not in finding["why"] and "missing_doi" not in finding["why"]
    assert all(e.verification_status in finding["why"] for e in entries[2:])


def test_native_approval_spans_and_atomic_bundles(doc):
    plan = dict(executive_summary_zh="Review", issues=[
        issue(doc, "I1", "The first premise holds."), issue(doc, "I2", "Leave this sentence alone."),
        issue(doc, "I3", "The second premise holds."),
    ])
    doc.pipe.ingest_native_diagnosis_plan(*doc.args, plan)
    doc.pipe.approve_diagnosis_plan(*doc.args, approved_ids=["I1"])
    edits = [
        edit(doc, "The first premise holds.", "The first premise applies."),
        edit(doc, "sentence alone", "sentence changed"),
        edit(doc, "The first observation follows.", "Combined.", "merge",
             secondary_node_ids=[node(doc, "second premise").id], bundle_id="joint"),
        edit(doc, "The last claim holds.", "Conclusion.", bundle_id="joint"),
    ]
    state = doc.pipe.ingest_native_proposals(*doc.args, {"proposals": edits})
    assert [p.suggested_ops[0].new_text for p in state.proposals] == ["The first premise applies."]
    assert doc.pipe.load_analysis_artifact(doc.path)["warnings"]
    with pytest.raises(ValueError):
        doc.pipe.ingest_native_diagnosis_plan(*doc.args, {**plan, "issues": [plan["issues"][0]] * 2})
    with pytest.raises(ValueError):
        doc.pipe.ingest_native_proposals(*doc.args, {"proposals": [{**edits[0], "target_quote": "nonexistent"}]})
    assert doc.svc.get_state(doc.pid).project.version == state.project.version


def test_merge_move_pairs_and_bundle_guard(doc):
    dst = node(doc, "Results")
    first, second = node(doc, "first premise"), node(doc, "second premise")
    edits = [
        edit(doc, first.text, "Both premises hold.", "merge", secondary_node_ids=[second.id],
             bundle_id="A", id_hint="merge"),
        edit(doc, "Here we introduce the example.", kind="move", move_target_node_id=dst.id, bundle_id="A"),
        edit(doc, "The first observation follows.", "Next observation.", "insert",
             depends_on_id_hints=["merge"], dependency_kind="ordering"),
        edit(doc, "The comparison is precise.", kind="delete"),
        edit(doc, "The last claim holds.", "The last claim\n\nholds.", "split"),
    ]
    state = doc.pipe.ingest_native_proposals(*doc.args, {"proposals": edits})
    merge, move, *_ = state.proposals
    assert [op.op for op in merge.suggested_ops] == ["replace", "delete"]
    assert [a.node_id for a in merge.source_anchors] == [first.id, second.id]
    ins = move.suggested_ops[1]
    assert ins.anchor.char_start == ins.anchor.char_end == dst.anchor.char_end
    assert ins.new_text == "\n\nHere we introduce the example."
    assert {edge.kind for edge in state.dependencies} == {"ordering", "co_required"}
    view = doc.svc.get_merged_view(doc.pid, mode="preview").files["main.md"]
    assert second.text not in view and view.index("Results") < view.index("introduce the example")
    pairs = doc.pipe.export_native_packet(*doc.args, "score")["pairs"]
    assert pairs[0]["original"] == first.text + "\n\n" + second.text
    assert pairs[0]["revised"] == "Both premises hold."
    assert pairs[1]["revised"] == pairs[1]["original"] and pairs[1]["move_destination"]["node_id"] == dst.id
    assert pairs[2]["revised"] == "The first observation follows. Next observation."
    assert pairs[3]["revised"] == "" and pairs[4]["revised"] == edits[-1]["revised_text"]
    partial = doc.svc.decide_proposal(doc.pid, merge.id, "accept")
    assert partial.validation.status == "BLOCK"
    assert any(move.id in c.message for c in partial.validation.checks)



def test_native_cli_roundtrip_bundles_sync_and_scores(doc, tmp_path):
    packet_path = tmp_path / "packet.json"
    data = tmp_path / "response.json"

    def packet(stage):
        cli("packet", doc.path, "--stage", stage, "--out", packet_path)
        obj = json.loads(packet_path.read_text("utf8"))
        assert obj["stage"] == stage
        assert obj["expected_schema"]["additionalProperties"] is False
        return obj

    def ingest(command, payload):
        data.write_text(json.dumps(payload), "utf8")
        return json.loads(cli(command, doc.path, data))

    diag = packet("diagnose")
    assert diag["nodes"] and diag["best_paper_audit"] and diag["matched_exemplars"]
    assert "7 Deep Epistemic" in diag["scientific_craft_codex"] and "citation_summary" in diag
    text = "The first premise holds."
    plan = ingest("ingest-plan", {"executive_summary_zh": "Start here", "issues": [issue(doc, "I", text)],
                                  "epistemic_model": {"core_question": "Which premise?"}})
    assert plan["manuscript_sha256"] == diag["manuscript_sha256"]
    assert not doc.svc.get_state(doc.pid).proposals[0].suggested_ops
    cli("bundle", doc.path, tmp_path / "diag.zip", "--kind", "diagnosis")
    with ZipFile(tmp_path / "diag.zip") as zf:
        assert "01_APPROVAL_PLAN.json" in zf.namelist()
    cli("approve", doc.path, "--ids", "I")
    assert packet("optimize")["diagnosis_plan"]["issues"][0]["approved"]
    ingest("ingest-proposals", {"proposals": [
        edit(doc, text, "The first premise applies.", how_revised="SALES-PITCH"),
        edit(doc, "The comparison is precise.", kind="keep"),
        edit(doc, "The last claim holds.", kind="scientific_gap"),
    ]})
    analysis = doc.pipe.load_analysis_artifact(doc.path)
    assert analysis["narrative"]["epistemic_model"]["core_question"] == "Which premise?"
    assert analysis["coherence_audit"] and analysis["proposals_count"] == 3
    judge = packet("score")
    assert "SALES-PITCH" not in json.dumps(judge) and "diagnosis_plan" not in judge
    scores = {"items": [score(p["proposal_id"]) for p in judge["pairs"]], "summary_zh": "Done."}
    report = ingest("ingest-scores", scores)
    assert report == doc.pipe.load_per_edit_scores(doc.path)
    assert report["total_edits_scored"] == 3
    for bad in ({"items": [score("unknown")]}, {"items": scores["items"] * 2},
                {"manuscript_sha256": "f" * 64}, {"items": [dict(score("x"), overall_edit_score=11)]}):
        with pytest.raises(ValueError):
            doc.pipe.ingest_native_scores(*doc.args, {**scores, **bad})
    assert report == doc.pipe.load_per_edit_scores(doc.path)
    cli("batch-decide", doc.path, "--accept-pass")
    assert [p.status for p in doc.svc.get_state(doc.pid).proposals] == ["accept", "pending", "pending"]
    cli("bundle", doc.path, "--out", tmp_path / "review.zip", "--kind", "review", "--mode", "accepted")
    with ZipFile(tmp_path / "review.zip") as zf:
        assert zf.testzip() is None and zf.namelist()
    modified = tmp_path / "modified.md"
    modified.write_text(TEXT + "\n\nNew discovery.", "utf8")
    cli("sync", doc.path, modified, "--rel-path", "main.md")
    assert any("New discovery" in n.text for n in doc.svc.get_state(doc.pid).nodes)


def test_score_full_context_no_rationales_duplicate_harness_factual_veto(tmp_path):
    doc = project(tmp_path, TEXT + "\n\n" + "Words in context. " * 1500 + "\n\n## Tail\n\nTAIL-EVIDENCE.")
    state = doc.pipe.ingest_native_proposals(*doc.args, {"proposals": [
        edit(doc, "The first premise holds.", "The first premise applies.", why_hard_to_read="DO-NOT-LEAK"),
        edit(doc, "The second premise holds.", kind="keep", how_revised="DO-NOT-LEAK"),
    ]})
    first, second = state.proposals

    def respond(provider, *, task, schema, prompt, **kwargs):
        assert "TAIL-EVIDENCE" in prompt and len(prompt) > 18_000 and "DO-NOT-LEAK" not in prompt
        assert "how_revised" not in prompt and "why_hard_to_read" not in prompt
        assert "English" in prompt and "Simplified Chinese" not in prompt
        primary = task.endswith("h1")
        return schema(summary_zh="Review", items=[score(first.id, not primary)] + ([score(second.id)] if primary else []))

    cfg = pl.AnalysisConfig(provider="ollama", model="same", peer_provider="ollama", peer_model="same",
                            language_for_explanations="en")
    with patch.object(ProviderGateway, "run", side_effect=respond):
        result = doc.pipe.score_edits_independently(*doc.args, cfg, dual_harness=True)
    assert result["factual_fail_count"] == 1 and not result["edits"][0]["scientific_fidelity_pass_all"]
    assert result["omitted_proposal_ids"] == [second.id]
    assert result["harnesses"][1]["omitted_proposal_ids"] == [second.id]
    assert set(result["edits"][0]["scores_by_harness"]) == {"h1::ollama/same", "h2::ollama/same"}


def test_long_context_marks_omissions_and_excludes_preamble():
    blocks = [SimpleNamespace(type=t, text=text) for t, text in [
        ("other", "PREAMBLE"), ("comment", "HIDDEN"), ("section", "Opening"), ("paragraph", "x" * 125000),
        ("heading", "Conclusion"), ("paragraph", "Last complete sentence."),
    ]]
    # v8.0 sends full uncompressed context by default (`max_chars=None`), excluding preamble/comments
    full_ctx = pl._score_context(SimpleNamespace(blocks=blocks))
    assert "PREAMBLE" not in full_ctx and "HIDDEN" not in full_ctx
    assert "Opening" in full_ctx and full_ctx.endswith("Last complete sentence.") and len(full_ctx) > 125000
    # Explicit max_chars still marks omissions cleanly when a caller requests bounded truncation
    bounded = pl._score_context(SimpleNamespace(blocks=blocks), max_chars=120000)
    assert "PREAMBLE" not in bounded and "HIDDEN" not in bounded and "blocks omitted" in bounded
    assert "Opening" in bounded and bounded.endswith("Last complete sentence.") and len(bounded) < 120000


def test_model_prompts_gate_stitch_and_reaudit(doc):
    first = "The first premise holds."
    skip = "Leave this sentence alone."
    items = [issue(doc, "A", first), issue(doc, "B", skip)]
    prompts = {}
    seen_nodes = []

    def candidate(text, **kwargs):
        return pl._NativeEdit(**edit(doc, text, text + " Clarified.", id_hint=text, **kwargs)).model_dump()

    def respond(provider, *, task, schema, prompt, **kwargs):
        prompts[task] = prompt
        if task == "stage2_claims":
            return schema(detected_paper_type="theory", detected_domain="general", core_scientific_question="WHY?",
                          claims=[], scientific_gaps=[])
        if task == "stage3_narrative":
            assert "images" in kwargs
            return schema(reader_journey_summary="Good.", signature_analogy_or_paradox="", figure_audit_summary="",
                          intro_pacing_diagnosis="", lunch_retell_three_sentences=["A", "B", "C"], next_day_lab_question="",
                          bottleneck_tags=[], checkpoints=[], narrative_routes=[], good_paragraphs_to_keep=[],
                          epistemic_model={"core_question": "WHY?", "central_claim": "C"})
        if task == "stage4b_diagnosis_plan":
            return schema(executive_summary_zh="Plan", issues=items)
        if task == "stage4c_diagnosis_peer_review":
            return schema(peer_summary_zh="Reviewed")
        if task == "stage5_proposals":
            return schema(proposals=[candidate(first, bundle_id="core"), candidate(skip),
                                     candidate("The second premise holds.", bundle_id="core"),
                                     candidate("The first observation follows.")])
        if task == "stage5b_coherence_stitch":
            return schema(overall_coherence_verdict="minor_seams", coherence_summary_zh="Done",
                          stitch_proposals=[candidate("The last claim holds."), candidate(skip), candidate(first)])
        assert task == "stage6_semantic_audit"
        return schema(overall_scientific_fidelity="high", summary="OK", items=[])

    real_audit = pl.audit_against_best_paper_standard

    def audit(nodes, **kwargs):
        if kwargs.get("revised_nodes"):
            seen_nodes.extend(kwargs["revised_nodes"])
        return real_audit(nodes, **kwargs)

    cfg = pl.AnalysisConfig(provider="ollama", language_for_explanations="en", elevation_intensity="architectural_lift")
    with patch.object(ProviderGateway, "run", side_effect=respond), \
            patch.object(pl, "audit_against_best_paper_standard", side_effect=audit), \
            patch.object(pl, "audit_merged_manuscript_coherence", return_value={"summary_zh": "Review", "seams": [{"node_id": doc.nodes[-1].id}]}):
        outcome = doc.pipe.run(*doc.args, cfg.model_copy(update={"workflow_stage": "diagnose_only"}))
        assert outcome.narrative.epistemic_model.central_claim == "C"
        assert doc.pipe.load_diagnosis_plan(doc.path)["manuscript_sha256"]
        result = doc.pipe.run(*doc.args, cfg.model_copy(update={"approved_issue_ids": ["A"]}))
        empty = doc.pipe.run(*doc.args, cfg.model_copy(update={"approved_issue_ids": []}))
    assert empty.proposals_count == 0 and not doc.svc.get_state(doc.pid).proposals
    assert result.narrative.epistemic_model.core_question == "WHY?"
    assert result.proposals_count == 4 and result.dependencies_count == 1
    assert result.coherence_audit["stitch_proposals_added"] == 1
    assert any("The last claim holds. Clarified." in n.text for n in seen_nodes)
    assert all(skip + " Clarified." not in n.text for n in seen_nodes)
    assert any(c.get("revised_value") is not None for c in result.best_paper_audit["metric_comparisons"])
    for key in ("stage3_narrative", "stage5_proposals", "stage5b_coherence_stitch"):
        assert "7 Deep Epistemic Construction Laws" in prompts[key] and "architectural_lift" in prompts[key]
    assert all("English" in p for p in prompts.values())
    stitch = prompts["stage5b_coherence_stitch"]
    assert all(s in stitch for s in ("CLAIMS LEDGER", "WHY?", "already_edited", "UNTOUCHED"))



@pytest.mark.parametrize("command", ["score-edits", "diagnose"])
@pytest.mark.parametrize("exc,code", [(ConsentRequired("consent_needed"), 2), (ProviderError("provider_failed"), 1)])
def test_clean_errors_and_missing_peer_warning(doc, command, exc, code):
    with patch.object(ProviderGateway, "run", side_effect=exc):
        output = cli(command, doc.path, "--provider", "ollama", "--harnesses", 2, "--lang", "en", code=code)
    assert str(exc) in output and "--peer-provider" in output


@pytest.mark.parametrize("command", ["score-edits", "diagnose", "analyze"])
def test_offline_cli_refuses_peers(doc, command):
    with patch.object(ProviderGateway, "run") as send:
        cli(command, doc.path, "--provider", "offline", "--peer-provider", "codex_cli", code=2)
        send.assert_not_called()


def test_doctor_and_bidirectional_cli(doc, tmp_path):
    result = json.loads(cli("doctor", "--json"))
    assert result["benchmark_standard"] == dict(ready=True, schema_version="2.2", classics_n=134, controls_n=43)
    assert result["environment"]["python_version"]
    revised = tmp_path / "rev.md"
    revised.write_text(TEXT.replace("premise", "hypothesis"), "utf8")
    package = json.loads(cli("blind", "create-bidirectional", tmp_path / "main.md", revised, tmp_path / "blind"))
    judgments = tmp_path / "rows.json"
    judgments.write_text(json.dumps([
        dict(model_family="native", role_id="reviewer", direction=direction, x_factual_pass=True,
             y_factual_pass=True, overall_winner=winner, dimension_scores={})
        for direction, winner in [("forward", "Y"), ("swapped", "X")]
    ]), "utf8")
    report = json.loads(cli("blind", "score-bidirectional", package["key_path"], judgments, "--project", doc.path))
    assert report["total_blind_judgments"] == 2



def test_native_guard_veto_and_batch_dependency_integrity(tmp_path):
    doc = project(tmp_path, "# Trial\n\nAccuracy reached 85 percent.\n\nThe claim is clear.")
    state = doc.pipe.ingest_native_proposals(*doc.args, {"proposals": [
        edit(doc, "Accuracy reached 85 percent.", "Accuracy reached 95 percent.", bundle_id="numbers"),
        edit(doc, "The claim is clear.", "The claim is precise.", bundle_id="numbers"),
    ]})
    assert state.validation.status == "BLOCK" and state.proposals[0].guard_status == "BLOCK"
    assert state.proposals[1].guard_status == "PASS"
    assert doc.pipe.load_analysis_artifact(doc.path)["validation_status"] == "BLOCK"
    cli("batch-decide", doc.path, "--accept-pass")
    assert all(p.status == "pending" for p in doc.svc.get_state(doc.pid).proposals)


def test_gate_propagates_skipped_prerequisites(doc):
    a, b = "The first premise holds.", "The second premise holds."
    doc.pipe.ingest_native_diagnosis_plan(*doc.args, {
        "executive_summary_zh": "Intro", "issues": [issue(doc, "A", a), dict(issue(doc, "B", b), approved=False)],
    })
    # v7.1 fail-closed: unapproved pending_user_approval plan raises ValueError until explicitly approved
    with pytest.raises(ValueError, match="pending user approval"):
        doc.pipe.ingest_native_proposals(*doc.args, {"proposals": [edit(doc, a, "New opening.")]})
    doc.pipe.approve_diagnosis_plan(*doc.args, approved_ids=["A"])
    state = doc.pipe.ingest_native_proposals(*doc.args, {"proposals": [
        edit(doc, a, "New opening.", id_hint="a", depends_on_id_hints=["b"]),
        edit(doc, b, "New definition.", id_hint="b"),
        edit(doc, "The last claim holds.", "New ending.", depends_on_id_hints=["a"]),
    ]})
    assert not state.proposals and not state.dependencies


def test_native_invalid_secondary_and_destination_leave_prior_state_intact(doc):
    target = "The last claim holds."
    before = doc.svc.get_state(doc.pid)
    for op in (edit(doc, target, "New.", "merge", secondary_node_ids=["unknown"]),
               edit(doc, target, kind="move", move_target_node_id=node(doc, target).id),
               edit(doc, target, "New.", depends_on_id_hints=["missing"])):
        with pytest.raises(ValueError):
            doc.pipe.ingest_native_proposals(*doc.args, {"proposals": [op]})
    assert doc.svc.get_state(doc.pid).project.version == before.project.version



def test_matching_cached_online_audit_survives_offline_analysis(tmp_path):
    doc = project(tmp_path, r"""\documentclass{article}
\begin{document}
\section{Introduction}
See \cite{paper}.
\begin{thebibliography}{1}
\bibitem{paper} A. Author. A result.
\end{thebibliography}
\end{document}""", "main.tex")
    cached = pl.verify_project_citations(doc.svc.get_state(doc.pid))
    cached.mode = "online"
    entry = next(e for e in cached.entries if e.key == "paper")
    entry.verification_status = "METADATA_MISMATCH"
    cached.mismatch_count = 1
    pl.save_citation_audit(doc.path, cached)
    doc.pipe.run(*doc.args, pl.AnalysisConfig())
    assert any("METADATA_MISMATCH" in p.why_hard_to_read for p in doc.svc.get_state(doc.pid).proposals)
    entry.raw_title = "Unrelated work"
    pl.save_citation_audit(doc.path, cached)
    doc.pipe.run(*doc.args, pl.AnalysisConfig())
    assert pl.load_citation_audit(doc.path).mode == "offline"

