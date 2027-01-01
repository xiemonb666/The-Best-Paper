"""CLI and MCP tests over the Studio project's real service and storage."""

import io
import json
from hashlib import sha256
from pathlib import Path

import pytest
from typer.testing import CliRunner

from paperstudio import __version__, cli
from paperstudio.editorial.pipeline import AnalysisOutcome, PaperAnalysisPipeline
from paperstudio.manuscript.binding import bind_state
from paperstudio.mcp_server import MCPServer, serve
from paperstudio.models import PatchOp, Proposal
from paperstudio.providers import ProviderError
from paperstudio.providers.http import OllamaProvider
from paperstudio.service import PaperStudioService


def rpc(method, params=None, rid=1):
    return {"jsonrpc": "2.0", "id": rid, "method": method, "params": params or {}}


def call(server, name, *, failed=False, **arguments):
    response = server.handle(rpc("tools/call", {"name": name, "arguments": arguments}))
    assert "result" in response, response
    result = response["result"]
    data = result["structuredContent"]
    assert result["isError"] is failed, data
    assert json.loads(result["content"][0]["text"]) == data
    return data


def command(name, project, *flags, code=0):
    result = CliRunner().invoke(cli.app, [name, str(project), *flags, "--json"])
    assert result.exit_code == code, (result.output, result.exception)
    return json.loads(result.stdout)


@pytest.fixture
def project(tmp_path):
    source = tmp_path / "article.md"
    source.write_text("# Measurement\n\nWe compare the measurements under constant temperature.\n", encoding="utf-8")
    service = PaperStudioService()
    opened = call(MCPServer(service), "project.open", path=str(source))
    return service, opened["project_id"], Path(opened["project"]["project_dir"])


def test_cli_stdio_handshake_and_schema():
    frames = [
        rpc("initialize", {"protocolVersion": "2025-06-18"}, "hello"),
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        rpc("tools/list", rid=0),
        rpc("ping", rid=7),
    ]
    run = CliRunner().invoke(cli.app, ["mcp"], input="".join(json.dumps(row) + "\n" for row in frames))
    assert run.exit_code == 0, (run.output, run.exception)
    hello, listing, ping = [json.loads(line) for line in run.stdout.splitlines()]
    assert hello["id"] == "hello" and hello["result"]["protocolVersion"] == "2025-06-18"
    assert hello["result"]["serverInfo"]["version"] == __version__
    assert ping == {"jsonrpc": "2.0", "id": 7, "result": {}}
    tools = listing["result"]["tools"]
    assert listing["id"] == 0 and {tool["name"] for tool in tools} == {
        "project.open", "research.run", "research.get", "analyze.run", "candidate_tree.get",
        "proposal.decide", "project.rollback", "export.run", "trace.get",
    }
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object" and tool["inputSchema"]["additionalProperties"] is False
        assert "api_key" not in tool["inputSchema"]["properties"]


def test_stdio_errors_recover_and_never_dispatch_notifications(monkeypatch):
    calls = []

    def noisy(self, pid, **kwargs):
        calls.append(pid)
        print("diagnostic only")
        raise RuntimeError("bad ledger")

    monkeypatch.setattr(PaperStudioService, "run_research", noisy)
    valid = rpc("tools/call", {"name": "research.run", "arguments": {"project_id": "p"}})
    lines = [
        b'{"jsonrpc":\xff}', b'{"id":1,"id":2}', b'{"x":NaN}', b'{"x":1e9999}',
        json.dumps(rpc("ping", rid=False)), json.dumps(rpc("bogus")),
        json.dumps(rpc("tools/call", {"name": "unknown"})),
        json.dumps(rpc("tools/call", {"name": "research.run", "arguments": {
            "project_id": "p", "consent_granted": "true", "api_key": "untrusted_secret",
        }})),
        json.dumps({k: v for k, v in valid.items() if k != "id"}),
        json.dumps(valid), json.dumps(rpc("ping")),
    ]
    output = io.StringIO()
    serve(lines, output)
    assert calls == ["p"]
    assert "untrusted_secret" not in output.getvalue() and "diagnostic only" not in output.getvalue()
    responses = [json.loads(line) for line in output.getvalue().splitlines()]
    assert [item["error"]["code"] for item in responses[:-2]] == [-32700] * 4 + [-32600, -32601, -32602, -32602]
    assert responses[-2]["result"]["isError"] and responses[-1]["result"] == {}


def test_research_survives_restart_and_trace_matches_cli(project):
    service, pid, directory = project
    server = MCPServer(service)
    offline = call(server, "research.run", project_id=pid)
    assert offline["execution_source"] == offline["science_track"]["execution_source"] == "offline_rules_only"
    run_id = offline["run_id"]
    restarted = MCPServer()
    assert call(restarted, "project.open", project_dir=str(directory))["project_id"] == pid
    assert call(restarted, "research.get", project_id=pid, run_id=run_id) == offline
    assert command("research-get", directory, "--run-id", run_id) == offline
    trace = call(server, "trace.get", project_id=pid, run_id=run_id)
    assert trace == command("trace", directory, "--run-id", run_id)
    assert trace["verified"] and len(trace["stations"]) == 7
    assert call(server, "candidate_tree.get", project_id=pid) == command("candidate-tree", directory)
    assert command("research", directory, "--mode", "offline")["execution_source"] == "offline_rules_only"


def test_live_requires_consent_and_propagates_budget_and_partial_status(project, monkeypatch):
    service, pid, directory = project
    flags = ["--mode", "live", "--provider", "ollama", "--model", "local"]
    assert "consent" in command("research", directory, *flags, code=2)["error"]
    call(MCPServer(service), "research.run", project_id=pid, mode="live", provider="ollama", failed=True)
    assert not service.get_state(pid).model_runs

    def run(self, project_id, **options):
        assert project_id == pid
        assert options == dict(
            mode="live", provider="ollama", model="local", consent_granted=True, max_requests=0,
            max_tokens=1000, expected_version=0, ledger=None,
        )
        return {"status": "partial", "execution_source": "partial_incomplete", "uncovered_units": ["unit1"]}

    monkeypatch.setattr(PaperStudioService, "run_research", run)
    payload = command("research", directory, *flags, "--consent", "--max-requests", "0",
                      "--max-tokens", "1000", "--expected-version", "0", code=1)
    assert payload == call(
        MCPServer(service), "research.run", project_id=pid, mode="live", provider="ollama",
        model="local", consent_granted=True, max_requests=0, max_tokens=1000, expected_version=0, failed=True,
    )


@pytest.mark.parametrize("status", ["partial", "incomplete_truncated"])
def test_noncomplete_analysis_is_not_success_on_either_transport(project, monkeypatch, status):
    service, pid, directory = project

    def run(self, service, project_id, config, **kwargs):
        outcome = AnalysisOutcome(
            project_id=pid, provider="offline", model="", provider_tier="offline",
            metrics={}, narrative={}, claims_count=0, proposals_count=0, dependencies_count=0,
            validation_status="PASS", execution_status=status, uncovered_units=["x"],
        )
        # Like the pipeline, publish the fresh outcome before binding it.
        latest = directory / "artifacts" / "analysis" / "latest.json"
        latest.parent.mkdir(parents=True, exist_ok=True)
        latest.write_text(outcome.model_dump_json(), encoding="utf-8")
        return outcome

    monkeypatch.setattr(PaperAnalysisPipeline, "run", run)
    assert command("analyze", directory, code=1)["execution_status"] == status
    result = call(MCPServer(service), "analyze.run", project_id=pid, failed=True)
    assert result["execution_status"] == status and result["uncovered_units"] == ["x"]


def test_scoring_provider_failure_returns_only_structured_error(project, monkeypatch):
    _, _, directory = project

    def truncate(*args, **kwargs):
        raise ProviderError("TRUNCATED_LENGTH", stderr="private diagnostic")

    monkeypatch.setattr(PaperAnalysisPipeline, "score_edits_independently", truncate)
    assert command("score-edits", directory, code=1) == {
        "error": "TRUNCATED_LENGTH", "execution_status": "incomplete_truncated",
    }


def test_cli_and_mcp_share_truncated_live_gateway_receipts_and_trace(project, monkeypatch):
    service, pid, directory = project

    async def truncate(self, *args, **kwargs):
        raise ProviderError("TRUNCATED_LENGTH", input_tokens=9, output_tokens=7)

    monkeypatch.setattr(OllamaProvider, "_generate", truncate)
    report = command("research", directory, "--mode", "live", "--provider", "ollama",
                     "--model", "local", "--consent", code=1)
    server = MCPServer(service)
    assert report["status"] == "incomplete_truncated"
    assert report["execution_source"] == "partial_incomplete"
    assert report["model_runs"] and all(run["finish_reason"] == "length" for run in report["model_runs"])
    assert report == call(server, "research.get", project_id=pid)
    trace = call(server, "trace.get", project_id=pid, run_id=report["run_id"])
    assert trace["verified"] and trace["status"] == report["status"]
    retry = call(server, "research.run", project_id=pid, mode="live", provider="ollama",
                 model="local", consent_granted=True, failed=True)
    assert retry["status"] == report["status"] and retry["run_id"] != report["run_id"]
    assert command("research-get", directory, code=1) == retry


def test_cli_preserves_terminal_status_from_service_receipt_check(project, monkeypatch):
    _, _, directory = project
    bind = PaperStudioService.bind_analysis_result

    def reconcile(self, *args):
        data = bind(self, *args)
        assert data["execution_status"] == "complete"
        return {**data, "execution_status": "incomplete_truncated", "execution_source": "partial_incomplete"}

    monkeypatch.setattr(PaperStudioService, "bind_analysis_result", reconcile)
    assert command("analyze", directory, code=1)["execution_status"] == "incomplete_truncated"


@pytest.mark.parametrize("veto", [{"change_class": "UNSUPPORTED_DRIFT"}, {"verdict": "revert_recommended"}])
def test_batch_and_mcp_cannot_overrule_semantic_veto(project, veto):
    service, pid, directory = project
    node = next(n for n in service.get_state(pid).nodes if n.type == "paragraph")
    anchor = service.make_anchor(pid, node.id, 0, len(node.text))
    replacement = "We note that we compare the measurements under constant temperature."
    state = service.add_proposals(pid, [Proposal(
        id="P1", kind="replace", source_anchors=[anchor],
        suggested_ops=[PatchOp(op="replace", anchor=anchor, new_text=replacement)],
    )])
    analysis = directory / "artifacts" / "analysis"
    analysis.mkdir(parents=True, exist_ok=True)
    good = {"manuscript_sha256": bind_state(state)["manuscript_sha256"], "by_proposal_id": {"P1": {
        "after_sha256": sha256(replacement.encode()).hexdigest(),
        "scores_by_harness": {"judge": {"scientific_fidelity_pass": True}},
    }}}
    assert cli.select_safe_pass_proposals(state, gate3_report=good, require_binding=True)[0] == {"P1": "accept"}
    (analysis / "per_edit_scores.json").write_text(json.dumps(good), encoding="utf-8")
    (analysis / "latest.json").write_text(
        json.dumps({"narrative": {"semantic_audit": {"items": [{"proposal_id": "P1", **veto}]}}}), encoding="utf-8",
    )
    batch = command("batch-decide", directory, "--accept-pass")
    assert batch["decisions"] == {} and batch["skipped"][0]["reason"] == "stage6_semantic_veto"
    server = MCPServer(service)
    call(server, "proposal.decide", project_id=pid, proposal_id="P1", decision="accept", failed=True)
    assert service.get_state(pid).project.version == state.project.version
    rejected = call(server, "proposal.decide", project_id=pid, proposal_id="P1", decision="reject")
    assert rejected["proposals"][0]["status"] == "reject"
    call(server, "project.rollback", project_id=pid, expected_version=state.project.version, failed=True)
    group = command("rollback-group", directory, "P1", "--expected-version", str(rejected["version"]))
    assert service.get_state(pid).proposals[0].status == "pending"
    rolled = call(server, "project.rollback", project_id=pid, expected_version=group["version"])
    assert rolled["proposals"] == [] and rolled["version"] > group["version"]


def test_mcp_real_analysis_and_anonymous_export(project, tmp_path):
    service, pid, directory = project
    server = MCPServer(service)
    analysis = call(server, "analyze.run", project_dir=str(directory))
    assert analysis["execution_status"] == "complete"
    assert command("trace", directory, "--run-id", analysis["run_id"])["kind"] == "analysis"
    destination = tmp_path / "release"
    report = call(server, "export.run", project_id=pid, output_dir=str(destination), export_kind="draft")
    assert report["success"] and report["export_mode"] == "anonymous"
    assert (destination / "release_manifest.json").is_file()
    assert not (destination / "paperstudio_report.html").exists()
