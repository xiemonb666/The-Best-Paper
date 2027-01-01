"""Cross-interface release checks using real project state and HTTP adapter logic."""

import json

import httpx
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from paperstudio import cli
from paperstudio.mcp_server import MCPServer
from paperstudio.providers import http
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService
from paperstudio.trace import verify_trace
from paperstudio.v8.materialize import expand_materialized_manuscript


def test_research_web_to_cli_and_mcp_preserves_run_and_last_export(tmp_path, monkeypatch):
    requests = []

    def respond(request):
        if request.url.path == "/api/show":
            return httpx.Response(200, json={"model_info": {"general.architecture": "test"}})
        assert request.url.path == "/api/generate"
        body = json.loads(request.content)
        prompt = json.loads(body["prompt"])
        requests.append(prompt)
        units = prompt["evidence_units"]
        values = {"string": "Unknown from this evidence", "array": [], "boolean": True}
        answer = {k: values[v["type"]] for k, v in body["format"]["properties"].items()}
        answer.update(evaluated_units=[u["unit_id"] for u in units], findings=[])
        return httpx.Response(200, json={
            "response": json.dumps(answer), "model": "test:local", "done": True, "done_reason": "stop",
            "prompt_eval_count": 13, "eval_count": 7,
        })

    def client(base_url, timeout):
        return httpx.AsyncClient(base_url=base_url, transport=httpx.MockTransport(respond), timeout=timeout)

    monkeypatch.setenv("OLLAMA_NO_CLOUD", "1")
    monkeypatch.setattr(http, "_client", client)
    source = tmp_path / "paper.md"
    source.write_bytes(b"Assume independence holds.\n\nThe withheld result is negative.\n")
    directory = tmp_path / "article.paperproject"
    service = PaperStudioService()
    pid = service.open_project(source, project_dir=directory).id
    base = f"/api/projects/{pid}"
    with TestClient(create_app(service, workspace_root=tmp_path / "workspace")) as studio:
        res = studio.post(base + "/research/runs", json={
            "mode": "live", "provider": "ollama", "model": "test", "consent_granted": True,
        })
        assert res.status_code == 200, res.text
        run = res.json()
        assert run["execution_source"] == "live_model_call" and run["status"] == "complete"
        assert len(run["roles"]) == 4
        checkpoints = [r for r in requests if r["role"] == "general_ml_reader"]
        assert len(checkpoints) >= 2 and "withheld" not in json.dumps(checkpoints[0])
        assert "Assume independence holds." in json.dumps(checkpoints[0])
        assert len({m["evaluation_run_id"] for m in run["model_runs"]}) == len(requests)
        assert all(m["returned_model"] == "test:local" and m["finish_reason"] == "stop"
                   for m in run["model_runs"])
        rid = run["run_id"]
        initial = studio.get(base + "/trace", params={"run_id": rid}).json()
        assert verify_trace(initial)
        service.get_merged_view(pid)
        assert service.export_project(pid, tmp_path / "output", export_kind="draft").success
        final = studio.get(base + "/trace", params={"run_id": rid}).json()
        assert verify_trace(final) and final["chain_sha256"] != initial["chain_sha256"]
        assert [s["status"] for s in final["stations"][-2:]] == ["recorded", "recorded"]
        assert run == studio.get(base + "/research/runs/" + rid).json()
    for tool, command, expected in (("trace.get", "trace", final), ("research.get", "research-get", run)):
        rpc = MCPServer().handle({
            "jsonrpc": "2.0", "method": "tools/call", "id": 1,
            "params": {"name": tool, "arguments": {"project_dir": str(directory), "run_id": rid}},
        })
        assert rpc["result"]["structuredContent"] == expected
        result = CliRunner().invoke(cli.app, [command, str(directory), "--run-id", rid, "--json"])
        assert result.exit_code == 0, result.output
        assert json.loads(result.stdout) == expected
    assert len(requests) == len(run["model_runs"])


def test_materialized_scope_includes_only_active_data_and_resources():
    files = {
        "main.tex": (
            r"\newcommand{\series}{trial}\providecommand{\series}{decoy}"
            r"\iffalse\input{dead}\else\input{live}\fi"
            r"\bibliographystyle{plain}\bibliography{first,second}\lstinputlisting{plot.py}"
        ),
        "live.tex": r"\addplot table {\series.csv};",
        "trial.csv": "x,y\n1,2",
        "plot.py": "pass",
        "first.bib": "% first",
        "second.bib": "% second",
    }
    result = expand_materialized_manuscript(files, "main.tex")
    assert result.coverage_status == "COMPLETE" and result.included_files == ["main.tex", "live.tex"]
    assert set(result.referenced_assets) == {"trial.csv", "plot.py", "first.bib", "second.bib"}
    del files["trial.csv"]
    incomplete = expand_materialized_manuscript(files, "main.tex")
    assert incomplete.coverage_status == "INCOMPLETE" and incomplete.missing_assets == ["trial.csv"]
