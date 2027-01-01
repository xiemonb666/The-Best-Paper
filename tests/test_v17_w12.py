"""Production editorial pipeline tests with a scripted, metered transport."""

import json
import re

import pytest

from paperstudio.editorial import pipeline as pl
from paperstudio.editorial.candidate_tree import get_candidate_tree
from paperstudio.models import Claim
from paperstudio.providers import OllamaProvider, ProviderGateway
from paperstudio.providers.base import Reply
from paperstudio.service import PaperStudioService


def manuscript(tmp_path, count=4):
    path = tmp_path / "study.md"
    paragraphs = ["Opening premise before the first heading.", "## Method"]
    paragraphs += [f"Premise number {i} follows." for i in range(count)]
    path.write_text("\n\n".join(paragraphs), encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(path, project_dir=tmp_path / "study.paperproject")
    return service, project, service.get_state(project.id).nodes


def claim(node_id, text):
    return dict(node_id=node_id, statement=text, quantifiers_and_scope="local",
                evidence_level="empirical_measured", must_preserve_boundary="", honesty_warning="", relations=[])


def edit(node, hint, revision, **kwargs):
    return pl._NativeEdit(
        node_id=node.id, id_hint=hint, kind="replace", target_quote=node.text,
        revised_text=revision, title=hint, **kwargs,
    ).model_dump()


def scripted(monkeypatch, nodes, *, truncate="", claims=(), edits=(), omit=(), stitch=None):
    calls = []

    async def generate(provider, prompt, schema, timeout, *, images=()):
        task = schema["title"]
        calls.append((task, provider.model, prompt))
        if task == truncate:
            return Reply("{}", finish_reason="length")
        digest = prompt.rsplit("MANUSCRIPT NODES:\n", 1)[-1]
        sent = [n.id for n in nodes if f"[{n.id}]" in digest and n.id not in omit]
        if task == "LLMStage2Claims":
            data = dict(detected_paper_type="theory", detected_domain="general",
                        core_scientific_question="Why?", claims=claims, scientific_gaps=[])
        elif task == "LLMStage3Narrative":
            data = dict(reader_journey_summary="", signature_analogy_or_paradox="", figure_audit_summary="",
                        intro_pacing_diagnosis="", lunch_retell_three_sentences=["A", "B", "C"],
                        next_day_lab_question="", bottleneck_tags=[], checkpoints=[], narrative_routes=[],
                        good_paragraphs_to_keep=[])
        elif task == "LLMDiagnosisPlan":
            data = dict(executive_summary_zh="Review", issues=[], audited_node_ids=sent)
        elif task == "LLMDiagnosisPeerReview":
            data = dict(peer_summary_zh="Checked")
        elif task == "LLMStage5Proposals":
            data = dict(proposals=[e for e in edits if e["node_id"] in sent], audited_node_ids=sent)
        elif task == "LLMStage5bCoherenceStitch":
            data = dict(overall_coherence_verdict="coherent", coherence_summary_zh="Checked",
                        stitch_proposals=stitch(prompt) if stitch else [])
        elif task == "LLMStage6SemanticAudit":
            pairs = json.loads(prompt.split("PROPOSAL PAIRS:\n")[1].split("\nDETERMINISTIC VALIDATION")[0])
            data = dict(overall_scientific_fidelity="high", summary="Checked", items=[
                dict(proposal_id=p["proposal_id"], verdict="EQUIVALENT", explanation="Clear",
                     missing_condition="", scientific_fidelity_score=9, curiosity_and_pull_score=8,
                     coherence_fit_score=9, voice_naturalness_score=9, recommendation="strong_upgrade")
                for p in pairs
            ])
        elif task == "LLMPerEditScoreBatch":
            data = dict(summary_zh="Checked", items=[])
        else:
            raise AssertionError(task)
        return Reply(json.dumps(data), finish_reason="stop", returned_model=provider.model)

    monkeypatch.setattr(OllamaProvider, "_generate", generate)
    return calls


def config(**kwargs):
    return pl.AnalysisConfig(provider="ollama", model="primary", consent_granted=True, **kwargs)


@pytest.mark.parametrize("mixed", [False, True])
def test_stage2_quarantine_preserves_prior_claims_and_excludes_invalid_prompt_data(tmp_path, monkeypatch, mixed):
    service, project, nodes = manuscript(tmp_path)
    prior = Claim(text="Author evidence", anchors=[nodes[0].anchor], verified=True)
    service.add_claims(project.id, [prior])
    bad = claim("absent", "UNSUPPORTED_SENTINEL")
    claims = [bad] + ([claim(nodes[-1].id, "Valid result")] if mixed else [])
    calls = scripted(monkeypatch, nodes, claims=claims)
    out = pl.PaperAnalysisPipeline().run(service, project.id, config())
    saved = service.get_state(project.id).claims
    assert saved[0] == prior and len(saved) == 1 + mixed
    assert out.execution_status == "partial"
    assert out.quarantined_claims[0]["node_id"] == "absent"
    assert all("UNSUPPORTED_SENTINEL" not in prompt for _, _, prompt in calls[1:])
    if mixed:
        assert saved[1].anchors[0].node_id == nodes[-1].id
        assert saved[1].id in calls[1][2]


def test_native_claim_quarantine(tmp_path):
    svc, project, nodes = manuscript(tmp_path)
    prior = Claim(text="Valid", anchors=[nodes[-1].anchor], verified=True)
    svc.add_claims(project.id, [prior])
    plan = pl.PaperAnalysisPipeline().ingest_native_diagnosis_plan(svc, project.id, {
        "executive_summary_zh": "Review", "issues": [], "claims": [claim("ghost", "Rejected")],
    })
    assert not plan["claims"] and plan["quarantined_claims"][0]["node_id"] == "ghost"
    assert svc.get_state(project.id).claims == [prior]
    packet = pl.PaperAnalysisPipeline().export_native_packet(svc, project.id, "optimize")
    assert "quarantined_claims" not in packet["diagnosis_plan"]


@pytest.mark.parametrize("schema,task", [
    ("LLMDiagnosisPeerReview", "stage4c_diagnosis_peer_review"),
    ("LLMStage5bCoherenceStitch", "stage5b_coherence_stitch"),
    ("LLMStage6SemanticAudit", "stage6_semantic_audit"),
])
def test_length_is_terminal_and_no_peer_consent_in_single_harness(tmp_path, monkeypatch, schema, task):
    svc, project, nodes = manuscript(tmp_path)
    edits = [edit(n, f"e{i}", f"Clarified premise {i}.") for i, n in enumerate(nodes[-3:])]
    calls = scripted(monkeypatch, nodes, truncate=schema, edits=edits)
    monkeypatch.setattr(pl, "audit_merged_manuscript_coherence",
                        lambda *a, **kw: {"summary_zh": "Review", "seams": [{"node_id": nodes[-1].id}]})
    settings = config(harnesses=1, peer_provider="ollama", peer_model="unauthorized",
                      workflow_stage="diagnose_only" if task.startswith("stage4") else "full_optimize")
    pipe = pl.PaperAnalysisPipeline()
    events = []
    out = pipe.run(svc, project.id, settings, on_progress=lambda *e: events.append(e))
    assert out.execution_status == out.pipeline_trace["execution_status"] == "incomplete_truncated"
    assert out.finish_reason == "length" and out.truncated_stages == [task]
    assert events[-1][0] == "incomplete_truncated" and task not in out.stages_completed
    assert pipe.load_analysis_artifact(project.project_dir)["execution_status"] == out.execution_status
    consents, runs = ProviderGateway.read_ledger(project.project_dir)
    assert [c.model for c in consents] == ["primary"]
    assert all(m == "primary" for _, m, _ in calls)
    assert out.model_run_ids == [run.id for run in runs]
    assert next(run for run in runs if run.task == task).finish_reason == "length"


def test_single_judge_and_disabled_diagnosis_peer(tmp_path, monkeypatch):
    svc, project, nodes = manuscript(tmp_path)
    calls = scripted(monkeypatch, nodes)
    settings = config(workflow_stage="diagnose_only", peer_provider="ollama", peer_model="forbidden",
                      harness_count=1, run_semantic_audit=False)
    pipe = pl.PaperAnalysisPipeline()
    out = pipe.run(svc, project.id, settings)
    assert out.execution_status == "complete"
    assert "LLMDiagnosisPeerReview" not in [t for t, _, _ in calls]
    assert pipe.load_diagnosis_plan(project.project_dir)["collaboration_mode"] == "solo"
    pipe.score_edits_independently(svc, project.id, settings, dual_harness=True)
    consents, _ = ProviderGateway.read_ledger(project.project_dir)
    assert {c.model for c in consents} == {"primary"}


@pytest.mark.parametrize("limit", [None, 3])
def test_standard_coverage_counts_only_submitted_and_confirmed_nodes(tmp_path, monkeypatch, limit):
    svc, project, nodes = manuscript(tmp_path, 10)
    calls = scripted(monkeypatch, nodes, omit=[nodes[0].id])
    out = pl.PaperAnalysisPipeline().run(svc, project.id, config(analysis_depth="standard", max_nodes_to_send=limit))
    assert out.execution_status == "partial"
    assert len(out.submitted_units) == (limit or len(nodes))
    assert nodes[0].id in out.submitted_units and nodes[0].id in out.uncovered_units
    assert set(out.evaluated_units) == set(out.submitted_units) - {nodes[0].id}
    assert set(out.uncovered_units) == {n.id for n in nodes} - set(out.evaluated_units)
    assert all(nodes[0].text in p for _, _, p in calls)
    long = nodes[0].model_copy(update={"text": "x" * 8000 + "END"})
    assert pl._compact_manuscript_digest([long], max_nodes=1).endswith("END")


def test_standard_mode_reports_cache_per_invocation_and_keeps_long_macros(tmp_path, monkeypatch):
    svc, project, nodes = manuscript(tmp_path)
    scripted(monkeypatch, nodes)
    pipe = pl.PaperAnalysisPipeline()
    settings = config(analysis_depth="standard", run_semantic_audit=False)
    first = pipe.run(svc, project.id, settings)
    second = pipe.run(svc, project.id, settings)
    assert first.execution_source == "live_model_call"
    assert second.execution_source == "cached_response"
    assert first.run_id != second.run_id and set(first.model_run_ids).isdisjoint(second.model_run_ids)
    assert second.execution_status == "complete" and not second.uncovered_units
    macro = r"\newcommand{\Signal}{" + "t" * 5000 + "TAIL}"
    preamble = nodes[0].model_copy(update={"type": "other", "text": macro})
    assert macro in pl._extract_preamble_macros([preamble], [])


def test_rejected_sibling_is_persisted_but_absent_from_later_wave(tmp_path, monkeypatch):
    svc, project, nodes = manuscript(tmp_path, 46)
    winner = edit(nodes[0], "W1-A", "Selected revision.", severity="high")
    sibling = edit(nodes[0], "W1-B", "REJECTED_REVISION_SENTINEL", severity="low")
    dependent = edit(nodes[-1], "W2-C", "Dependent revision.", depends_on_id_hints=["W1-B"])
    calls = scripted(monkeypatch, nodes, edits=[sibling, winner, dependent])
    out = pl.PaperAnalysisPipeline().run(svc, project.id, config(run_semantic_audit=False))
    prompts = [prompt for task, _, prompt in calls if task == "LLMStage5Proposals"]
    assert len(prompts) == 2 and "Selected revision." in prompts[1]
    assert "REJECTED_REVISION_SENTINEL" not in prompts[1] and "W1-B" not in prompts[1]
    assert out.proposals_count == 1 and out.dependencies_count == 0
    tree = get_candidate_tree(svc.get_state(project.id))
    assert {row["id_hint"] for row in tree["rejected_pool"]} >= {"W1-B", "W2-C"}
    assert {row["branch"] for row in tree["candidates"]} == {"R0", "R1", "R2"}


def test_stitch_cannot_delete_linked_edits_by_naming_them(tmp_path, monkeypatch):
    svc, project, nodes = manuscript(tmp_path)
    a, b, c = nodes[-3:]
    edits = [edit(a, "A", "New premise."), edit(b, "B", "Dependent.", depends_on_id_hints=["A"]),
             edit(c, "C", "Independent.")]
    monkeypatch.setattr(pl, "audit_merged_manuscript_coherence",
                        lambda *a, **kw: {"summary_zh": "Review", "seams": [{"node_id": c.id}]})

    def stitch(prompt):
        ids = {entry["title"]: entry["proposal_id"] for entry in map(json.loads, re.findall(
            r'\{"proposal_id": "[a-f0-9]+", "span": \[\d+, \d+\], "title": "[ABC]"\}', prompt,
        ))}
        return [edit(a, "X", "Forbidden repair.", supersedes_proposal_id=ids["A"]),
                edit(c, "Y", "Corrected independent.", supersedes_proposal_id=ids["C"])]

    scripted(monkeypatch, nodes, edits=edits, stitch=stitch)
    out = pl.PaperAnalysisPipeline().run(svc, project.id, config(run_semantic_audit=False))
    assert out.coherence_audit["stitch_proposals_added"] == 1
    assert out.dependencies_count == 1
    assert {p.title for p in svc.get_state(project.id).proposals} == {"A", "B", "Y"}
