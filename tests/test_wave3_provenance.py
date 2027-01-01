"""Legacy native imports compute a narrative locally, without invoking a provider."""

import pytest
from fastapi.testclient import TestClient

from paperstudio.editorial.pipeline import PaperAnalysisPipeline
from paperstudio.providers import ProviderGateway
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService


@pytest.mark.parametrize("stage", ["diagnosis", "proposals"])
def test_native_import_keeps_computed_narrative(tmp_path, stage):
    source = tmp_path / "study.md"
    source.write_text("The premise holds.\n\nThe conclusion follows.", encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "project")
    nodes = service.get_state(project.id).nodes
    pipeline = PaperAnalysisPipeline()
    if stage == "diagnosis":
        pipeline.ingest_native_diagnosis_plan(service, project.id, {
            "executive_summary_zh": "Review the premise.",
            "issues": [],
            "epistemic_model": {"core_question": "Which premise matters?"},
            "scientific_gaps": ["Explain the boundary."],
        })
    else:
        pipeline.ingest_native_proposals(service, project.id, {
            "audited_node_ids": [node.id for node in nodes],
            "proposals": [{"kind": "keep", "node_id": nodes[0].id, "target_quote": nodes[0].text}],
        })

    assert ProviderGateway.read_ledger(project.project_dir) == ([], [])
    saved = pipeline.load_analysis_artifact(project.project_dir)
    assert saved["provider"] == "native_host"
    assert saved["model_run_ids"] == saved["pipeline_trace"]["model_run_ids"] == []
    assert saved["execution_source"] == saved["pipeline_trace"]["execution_source"] == "offline_rules_only"
    assert saved["narrative"]["evidence_source"] == "computed"
    if stage == "diagnosis":
        assert saved["narrative"]["core_scientific_question"] == "Which premise matters?"
        assert saved["narrative"]["scientific_gaps"] == ["Explain the boundary."]

    with TestClient(create_app(service, workspace_root=tmp_path / "work")) as client:
        response = client.get(f"/api/projects/{project.id}/state")
        assert response.status_code == 200, response.text[:200]
        analysis = response.json()["analysis"]
        assert analysis["execution_source"] == "offline_rules_only"
        assert analysis["narrative"]["evidence_source"] == "computed"
