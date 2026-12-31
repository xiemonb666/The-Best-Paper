"""CLI contracts at the boundaries between analysis, stored evidence and presentation."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from paperstudio import cli
from paperstudio.editorial.pipeline import AnalysisOutcome
from paperstudio.models import Proposal
from paperstudio.providers import ProviderGateway
from paperstudio.providers.base import Reply
from paperstudio.providers.http import OllamaProvider
from paperstudio.service import PaperStudioService


def _project(tmp_path: Path, body: str) -> Path:
    source = tmp_path / "article.md"
    source.write_text(f"# Local measurement\n\n{body}\n", encoding="utf-8")
    directory = tmp_path / "article.paperproject"
    PaperStudioService().open_project(source, project_dir=directory)
    return directory


@pytest.fixture
def project(tmp_path):
    return _project(tmp_path, "We compare the two measurements under constant temperature.")


def _invoke(command, project, *args, expected=0):
    result = CliRunner().invoke(cli.app, [command, str(project), *args])
    assert result.exit_code == expected, (result.output, result.exception)
    return result


def _outcome(project_id):
    return AnalysisOutcome(
        project_id=project_id, provider="offline", model="offline", provider_tier="offline",
        metrics={}, narrative={}, claims_count=0, proposals_count=0, dependencies_count=0,
        validation_status="PASS",
    )


def test_stop_gate_is_not_a_successful_cli_run(tmp_path):
    project = _project(tmp_path, "Our numbers do not match. TODO: supply the missing experiment.")
    result = _invoke("analyze", project, "--json", expected=1)
    payload = json.loads(result.stdout)
    assert payload["execution_status"] == "halted_stop_gate"
    assert any("STOP_EVIDENCE_GAP" in warning for warning in payload["warnings"])
    saved = json.loads((project / "artifacts/analysis/latest.json").read_bytes())
    assert saved["execution_status"] == payload["execution_status"]
    output = _invoke("analyze", project, expected=1).output
    assert "halted_stop_gate" in output
    assert "分析完成" not in output and "100%" not in output


@pytest.mark.parametrize("command", ["diagnose", "analyze"])
def test_explicit_noncomplete_status_suppresses_terminal_progress(project, monkeypatch, command):
    class Stopped(AnalysisOutcome):
        execution_status: str

    def run(self, svc, pid, config, *, on_progress):
        on_progress("done", "Analysis complete", 100)
        return Stopped(**{**_outcome(pid).model_dump(), "execution_status": "halted_manual_review"})

    monkeypatch.setattr(cli.PaperAnalysisPipeline, "run", run)
    output = _invoke(command, project, expected=1).output
    assert "halted_manual_review" in output
    assert "Analysis complete" not in output and "分析完成" not in output and "诊断清单已生成" not in output


@pytest.mark.parametrize("command", ["analyze", "diagnose", "score-edits"])
@pytest.mark.parametrize("limit", [None, 0, 71])
def test_request_limit_is_always_explicit(project, monkeypatch, command, limit):
    def observe(self, svc, pid, config, **kwargs):
        assert config.max_requests == limit
        # Legacy exhaustive analysis only respects explicitly supplied request limits.
        assert "max_requests" in config.model_fields_set
        return {"harness_count": 1} if command == "score-edits" else _outcome(pid)

    method = "score_edits_independently" if command == "score-edits" else "run"
    monkeypatch.setattr(cli.PaperAnalysisPipeline, method, observe)
    flags = [] if limit is None else ["--max-requests", str(limit)]
    result = _invoke(command, project, "--json", *flags)
    if command != "score-edits":
        assert json.loads(result.stdout)["execution_status"] == "complete"


@pytest.mark.parametrize("command", ["diagnose", "score-edits"])
def test_harness_count_must_be_positive(project, command):
    _invoke(command, project, "--harnesses", "0", expected=2)


def test_diagnosis_forwards_width_without_inventing_peers(project, monkeypatch):
    def diagnose(self, svc, pid, config, **kwargs):
        assert config.harness_count == 13 and config.peer_provider == "none"
        return _outcome(pid)

    monkeypatch.setattr(cli.PaperAnalysisPipeline, "run", diagnose)
    report = _invoke("diagnose", project, "--harnesses", "13", "--json")
    assert "--peer-provider" in report.output
    assert json.loads(report.stdout)["execution_status"] == "complete"


@pytest.mark.parametrize("with_peer", [False, True])
def test_thirteen_independent_reviews_reach_the_transport(project, monkeypatch, with_peer):
    svc = PaperStudioService()
    pid = svc.load_project(project).id
    node = svc.get_state(pid).nodes[-1]
    proposal = Proposal(kind="keep", source_anchors=[node.anchor])
    svc.add_proposals(pid, [proposal])
    calls = []

    async def respond(self, prompt, schema, timeout, **kwargs):
        calls.append(self.model)
        item = {
            "proposal_id": proposal.id, "scientific_fidelity_pass": True,
            "scientific_fidelity_score": 8.0, "coherence_fit_score": 7.0,
            "curiosity_and_pull_score": 6.0, "voice_naturalness_score": 8.0,
            "verdict": "neutral_keep", "rationale_zh": "Keep the condition.",
        }
        return Reply(json.dumps({"summary_zh": str(len(calls)), "items": [item]}), 40, 60)

    monkeypatch.setattr(OllamaProvider, "_generate", respond)
    flags = ["--peer-provider", "ollama", "--peer-model", "peer"] if with_peer else []
    result = _invoke(
        "score-edits", project, "--harnesses", "13", "--provider", "ollama", "--model", "first",
        "--consent", "--json", *flags,
    )
    payload = json.loads(result.stdout)
    assert payload == json.loads((project / "artifacts/analysis/per_edit_scores.json").read_bytes())
    assert len(calls) == payload["harness_count"] == payload["required_harness_count"] == 13
    assert set(calls) == ({"first", "peer"} if with_peer else {"first"})
    assert len(payload["by_proposal_id"][proposal.id]["scores_by_harness"]) == 13
    _, runs = ProviderGateway.read_ledger(project)
    assert len(runs) == 13 and all(run.bypass_cache and run.status == "success" for run in runs)
    assert len({run.evaluation_run_id for run in runs}) == 13


def test_partial_multi_review_cannot_replace_previous_report(project, monkeypatch):
    destination = project / "artifacts/analysis/per_edit_scores.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b'{"previous":true}')
    calls = []

    async def respond(self, *args, **kwargs):
        calls.append(self.model)
        return Reply('{"summary_zh":"no edits","items":[]}', 10, 20)

    monkeypatch.setattr(OllamaProvider, "_generate", respond)
    result = _invoke(
        "score-edits", project, "--harnesses", "4", "--provider", "ollama", "--max-requests", "2",
        "--consent", expected=1,
    )
    assert "request_limit" in result.output and len(calls) == 2
    assert destination.read_bytes() == b'{"previous":true}'


def test_multi_review_rejects_concurrent_source_changes(project, monkeypatch):
    svc = PaperStudioService()
    pid = svc.load_project(project).id
    calls = []

    async def respond(self, *args, **kwargs):
        calls.append(self.model)
        svc.sync_external_source(pid, {"article.md": b"An updated manuscript.\n"})
        return Reply('{"summary_zh":"no edits","items":[]}', 10, 20)

    monkeypatch.setattr(OllamaProvider, "_generate", respond)
    result = _invoke("score-edits", project, "--harnesses", "3", "--provider", "ollama", "--consent", expected=1)
    assert "Project changed" in result.output and len(calls) == 1
    assert not (project / "artifacts/analysis/per_edit_scores.json").exists()


def test_explicit_output_cap_is_forwarded_or_rejected_for_an_older_engine(project, monkeypatch):
    def run(self, svc, pid, config, **kwargs):
        assert config.max_output_tokens == 20123
        return _outcome(pid)

    monkeypatch.setattr(cli.PaperAnalysisPipeline, "run", run)
    supported = "max_output_tokens" in cli.AnalysisConfig.model_fields
    result = _invoke("analyze", project, "--max-output-tokens", "20123", "--json", expected=0 if supported else 2)
    if not supported:
        assert "v16" in result.output


def test_research_discloses_rule_source_and_audits_the_supplied_ledger(project, tmp_path):
    output = _invoke("research", project).output
    assert "Paper Studio v16 Research Analysis" in output
    assert "execution_source=deterministic_offline_rules" in output
    data = json.loads(_invoke("research", project, "--json").stdout)
    assert data["execution_source"] == "deterministic_offline_rules"
    assert not data["five_pass_audit"]["passed"]
    assert data["five_pass_audit"]["reason"] == "MISSING_LEDGER"
    ledger = tmp_path / "ledger.json"
    ledger.write_text(json.dumps({"manuscript_sha256": data["manuscript_sha256"]}), encoding="utf-8")
    audited = json.loads(_invoke("research", project, "--ledger", str(ledger), "--json").stdout)
    assert not audited["five_pass_audit"]["passed"]
    assert audited["five_pass_audit"]["issues"]
    assert audited["five_pass_audit"]["reason"] != "MISSING_LEDGER"
    human = _invoke("research", project, "--ledger", str(ledger)).output
    assert audited["five_pass_audit"]["status"] in human
    assert audited["five_pass_audit"]["issues"][0] in human
    ledger.write_text(json.dumps({"manuscript_sha256": "0" * 64}), encoding="utf-8")
    stale = json.loads(_invoke("research", project, "--ledger", str(ledger), "--json").stdout)
    assert stale["five_pass_audit"]["reason"] == "STALE_MANUSCRIPT"
    assert not stale["five_pass_audit"]["passed"]


def test_research_renders_source_as_reported_by_service(project, monkeypatch):
    real = PaperStudioService.research_analysis

    def verified(self, *args, **kwargs):
        return {**real(self, *args, **kwargs), "execution_source": "model_verified"}

    monkeypatch.setattr(PaperStudioService, "research_analysis", verified)
    assert "execution_source=model_verified" in _invoke("research", project).output


def test_venue_constraints_are_not_inferred_for_explicit_name(project, monkeypatch):
    from paperstudio.manuscript import venue_audit

    def audit(svc, pid, options, *, pdf_path):
        return options.model_dump(exclude_none=True)

    monkeypatch.setattr(venue_audit, "audit_project_venue", audit)
    args = ["--venue", "Research Forum", "--article-type", "short", "--submission-track", "data", "--json"]
    options = json.loads(_invoke("v11-audit", project, *args).stdout)
    assert options["track"] == "theory" and options["submission_track"] == "data"
    assert options["article_type"] == "short"
    assert "year" not in options and "phase" not in options


@pytest.mark.parametrize("flags,expected", [([], 27), (["--max-layout-pages", "8"], 8)])
def test_layout_reads_every_page_unless_limited(tmp_path, monkeypatch, flags, expected):
    from types import SimpleNamespace

    from paperstudio import forensics, layout
    from paperstudio.ingest import optional_pdf

    pdf = tmp_path / "layout.pdf"
    pdf.touch()
    report = SimpleNamespace(physical_pages=27, model_dump=lambda **kwargs: {})
    calls = {}

    def capture(path, **kwargs):
        calls.update(kwargs)
        return report

    monkeypatch.setattr(optional_pdf, "require_pymupdf", lambda: None)
    monkeypatch.setattr(forensics, "audit_pdf_forensics", capture)
    monkeypatch.setattr(layout, "audit_embedded_pdf_layout", capture)
    monkeypatch.setattr(layout, "audit_pdf_reading_order", capture)
    _invoke("v12-forensics", pdf, "--json", *flags)
    assert calls["pages"] == list(range(1, expected + 1))
    assert calls["max_pages"] == expected
