"""Exercise Stage 4c receipts with complete manuscript coverage and scripted peer output."""

import json

import pytest

from paperstudio.editorial.pipeline import AnalysisConfig, PaperAnalysisPipeline
from paperstudio.providers import OllamaProvider
from paperstudio.providers.base import Reply
from paperstudio.service import PaperStudioService


STAGE = "stage4c_diagnosis_peer_review"


def _diagnose(tmp_path, monkeypatch, reviews, *, empty_plan=False):
    source = tmp_path / "study.md"
    source.write_text("# Study\n\nThe first premise holds.\n\nThe second premise holds.", encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "study.paperproject")
    nodes = service.get_state(project.id).nodes
    issues = [] if empty_plan else [
        dict(issue_id=key, node_id=node.id, section_title="Study", issue_dimension="prose_clarity",
             severity="medium", title="Clarify premise", target_quote=node.text,
             why_problem_zh="Unclear scope", proposed_direction_zh="Explain scope")
        for key, node in zip(("A", "B"), [n for n in nodes if n.type == "paragraph"], strict=True)
    ]

    async def generate(provider, prompt, schema, timeout, *, images=()):
        responses = {
            "LLMStage2Claims": dict(detected_paper_type="theory", detected_domain="general",
                                    core_scientific_question="Why?", claims=[], scientific_gaps=[]),
            "LLMStage3Narrative": dict(reader_journey_summary="", signature_analogy_or_paradox="",
                                       figure_audit_summary="", intro_pacing_diagnosis="",
                                       lunch_retell_three_sentences=["A", "B", "C"], next_day_lab_question="",
                                       bottleneck_tags=[], checkpoints=[], narrative_routes=[],
                                       good_paragraphs_to_keep=[]),
            "LLMDiagnosisPlan": dict(executive_summary_zh="Plan", issues=issues, audited_node_ids=[n.id for n in nodes]),
            "LLMDiagnosisPeerReview": dict(peer_summary_zh="Review", issue_reviews=[
                dict(issue_id=key, peer_verdict=verdict, peer_comment_zh="Checked", refined_direction_zh="Updated")
                for key, verdict in reviews
            ]),
        }
        return Reply(json.dumps(responses[schema["title"]]), finish_reason="stop", returned_model=provider.model)

    monkeypatch.setattr(OllamaProvider, "_generate", generate)
    pipe = PaperAnalysisPipeline()
    config = AnalysisConfig(provider="ollama", model="primary", consent_granted=True, workflow_stage="diagnose_only")
    result = pipe.run(service, project.id, config)
    assert not result.uncovered_units
    assert pipe.load_analysis_artifact(project.project_dir)["execution_status"] == result.execution_status
    return result, pipe.load_diagnosis_plan(project.project_dir)


@pytest.mark.parametrize("reviews,expected,error", [
    ([], ("not_reviewed", "not_reviewed"), "missing"),
    ([("X", "drop")], ("not_reviewed", "not_reviewed"), "unknown"),
    ([("A", "agree"), ("B", "drop"), ("X", "agree")], ("agree", "drop"), "unknown"),
    ([("A", "refine")], ("refine", "not_reviewed"), "missing"),
    ([("A", "drop"), ("A", "drop"), ("B", "agree")], ("not_reviewed", "agree"), "duplicate"),
    ([("A", "agree"), ("B", "refine"), ("A", "drop")], ("not_reviewed", "refine"), "duplicate"),
])
def test_incomplete_or_ambiguous_peer_verdicts(tmp_path, monkeypatch, reviews, expected, error):
    result, plan = _diagnose(tmp_path, monkeypatch, reviews)
    assert result.execution_status == result.pipeline_trace["execution_status"] == "partial"
    assert result.execution_source == "partial_incomplete"
    assert STAGE not in result.stages_completed
    assert any(f["stage"] == STAGE for f in result.pipeline_trace["incomplete_stages"])
    assert any(f"{error} issue IDs" in warning for warning in result.warnings)
    status = "unreviewed" if set(expected) == {"not_reviewed"} else "partial"
    assert plan["peer_review_status"] == result.pipeline_trace["peer_review_status"] == status
    assert [item["issue_id"] for item in plan["issues"]] == ["A", "B"]
    assert tuple(item["peer_verdict"] for item in plan["issues"]) == expected
    for item in plan["issues"]:
        if item["peer_verdict"] == "not_reviewed":
            assert item["proposed_direction_zh"] == "Explain scope"
            assert item["peer_comment_zh"] == "" and item["approved"]


def test_explicit_not_reviewed_is_never_a_completed_receipt(tmp_path, monkeypatch):
    result, plan = _diagnose(tmp_path, monkeypatch, [("A", "agree"), ("B", "not_reviewed")])
    assert result.execution_status == "partial" and STAGE not in result.stages_completed
    assert plan["peer_review_status"] != "reviewed"
    assert plan["issues"][1]["peer_verdict"] == "not_reviewed"


@pytest.mark.parametrize("empty_plan", [True, False])
def test_exact_peer_coverage_accepts_out_of_order_results_and_empty_plan(tmp_path, monkeypatch, empty_plan):
    reviews = [] if empty_plan else [("B", "drop"), ("A", "agree")]
    result, plan = _diagnose(tmp_path, monkeypatch, reviews, empty_plan=empty_plan)
    assert result.execution_status == "complete" and STAGE in result.stages_completed
    assert plan["peer_review_status"] == "reviewed"
    assert [item["approved"] for item in plan["issues"]] == ([] if empty_plan else [True, False])
