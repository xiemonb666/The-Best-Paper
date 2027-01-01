"""v17 live research through a real gateway with only the transport replaced."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from paperstudio.providers import OllamaProvider, Reply
from paperstudio.research.live_engine import ResearchRequest, ResearchService
from paperstudio.service import PaperStudioService
from paperstudio.storage import VersionConflict
from paperstudio.trace import read_trace, verify_trace


@pytest.fixture
def project(tmp_path):
    source = tmp_path / "paper.md"
    source.write_text(
        "# First view\n\nEarly claim.\n\n<!-- HIDDEN_TOKEN -->\n\n"
        "| latency (ms) | n=51 |\n|---|---|\n| 4 | 51 |\n\n"
        "[^a]: Footnote " + "evidence " * 200 + "END_NOTE\n\n"
        "## Appendix\n\nNegative result of ablation LATE_TOKEN.", encoding="utf-8"
    )
    service = PaperStudioService()
    return service, service.open_project(source)


@pytest.fixture
def spy(monkeypatch):
    records = []

    async def generate(self, prompt, schema, timeout, **kwargs):
        payload = json.loads(prompt)
        records.append(payload)
        units = payload["evidence_units"]
        reply = {}
        for name, info in schema["properties"].items():
            reply[name] = {"string": payload["role"] + "_interpretation", "boolean": True,
                           "array": []}[info["type"]]
        reply["evaluated_units"] = [u["unit_id"] for u in units]
        u = units[0]
        finding = dict(unit_id=u["unit_id"], quote=u["text"], statement=u["text"],
                       quote_sha256=u["quote_sha256"], provenance="author_verbatim")
        reply["findings"] = [
            finding, dict(finding, quote_sha256="0" * 64), dict(finding, unit_id="forged"),
            dict(finding, provenance="unverified_conjecture", statement="Unsupported hypothesis"),
            dict(finding, provenance="external_literature"), dict(finding, statement="Unrelated statement"),
        ]
        return Reply(json.dumps(reply), input_tokens=11, output_tokens=7, finish_reason="stop",
                     returned_model=self.model)

    monkeypatch.setattr(OllamaProvider, "_generate", generate)
    return records


def _run(project, **options):
    service, paper = project
    return ResearchService(service).run(ResearchRequest(
        project_id=paper.id, mode="live", provider="ollama", model="research-model",
        consent_granted=True, **options,
    ))


def test_roles_grounding_causality_and_receipts(project, spy):
    service, paper = project
    result = _run(project)
    assert result["execution_source"] == "live_model_call" and result["status"] == "complete"
    assert result["evaluated_units"] == result["submitted_units"] and not result["uncovered_units"]
    assert len(result["evaluated_units"]) == len(result["evidence_units"])
    assert {r["role"] for r in spy} == {
        "domain_peer", "general_ml_reader", "adversarial_critic", "original_defender"
    }
    readers = [r for r in spy if r["role"] == "general_ml_reader"]
    assert len(readers) == len(result["evidence_units"])
    assert all("LATE_TOKEN" not in json.dumps(r) for r in readers[:-1])
    assert "LATE_TOKEN" in json.dumps(readers[-1])
    assert "HIDDEN_TOKEN" not in json.dumps(spy)
    assert "domain_peer_interpretation" not in json.dumps(spy)
    assert readers[0]["prior_reader_state"] is None
    assert readers[1]["prior_reader_state"]["unknown"]
    assert any("END_NOTE" in r["text"] and "footnote" in r["tags"] for r in result["evidence_units"])
    table = next(r for r in result["evidence_units"] if r["kind"] == "table")
    assert "ms" in table["units"] and "n=51" in table["denominators"] and table["headers"]
    runs = result["model_runs"]
    assert len(spy) == len(runs) == len({r["evaluation_run_id"] for r in runs})
    assert all(r["bypass_cache"] and r["status"] == "success" for r in runs)
    assert result["usage"]["metered_tokens"] == len(runs) * 18
    assert len(result["verified_findings"]) == len(runs)
    assert len(result["research_candidate_zone"]) == 5 * len(runs)
    assert all(not item["executable"] for item in result["research_candidate_zone"])
    assert not service.get_state(paper.id).proposals
    trace = read_trace(paper.project_dir, result["run_id"])
    assert verify_trace(trace) and len(trace["stations"]) == 7
    assert "LATE_TOKEN" not in json.dumps(trace)
    reopened = PaperStudioService()
    reopened.load_project(paper.project_dir)
    assert ResearchService(reopened).get(paper.id) == result
    assert ResearchService(reopened).get(paper.id, result["run_id"]) == result


def test_consent_version_budget_and_offline(project, spy):
    service, paper = project
    runner = ResearchService(service)
    with pytest.raises(ValueError, match="consent"):
        runner.run(ResearchRequest(project_id=paper.id, mode="live", provider="ollama"))
    with pytest.raises(ValueError):
        ResearchRequest(project_id=paper.id, consent_granted="false")
    with pytest.raises(VersionConflict):
        _run(project, expected_version=paper.version + 1)
    offline = runner.run(ResearchRequest(project_id=paper.id))
    assert offline["execution_source"] == offline["science_track"]["execution_source"] == "offline_rules_only"
    assert not spy and not offline["model_runs"]
    result = _run(project, max_requests=1)
    assert len(spy) == 1
    assert result["execution_source"] == result["science_track"]["execution_source"] == "partial_incomplete"
    assert result["status"] == "partial" and result["uncovered_units"] and not result["evaluated_units"]
    assert result["model_runs"][-1]["status"] == "rejected_before_dispatch"
    assert runner.get(paper.id, offline["run_id"]) == offline
    path = Path(paper.project_dir) / "artifacts" / "research" / (result["run_id"] + ".json")
    path.write_text(json.dumps(dict(result, status="complete")), encoding="utf-8")
    with pytest.raises(ValueError, match="trace"):
        runner.get(paper.id)
    with pytest.raises(ValueError):
        runner.get(paper.id, "../../provider")


def test_truncated_does_not_count(project, monkeypatch):
    async def truncated(*args, **kwargs):
        return Reply("{}", finish_reason="length")

    monkeypatch.setattr(OllamaProvider, "_generate", truncated)
    result = _run(project)
    assert result["status"] == "incomplete_truncated" and result["truncation_occurred"]
    assert not result["evaluated_units"] and result["uncovered_units"]
    assert result["execution_source"] == "partial_incomplete"


def test_arithmetic_gate(tmp_path):
    from paperstudio.research.live_evidence import build_inventory
    from paperstudio.research.live_gate import Finding, VerificationGate

    source = tmp_path / "equations.md"
    source.write_text("2 ms + 3 ms = 5 ms\n\n2 ms + 3 s = 5 ms\n\nA=17/18, B=17/18, A-B=17/342", encoding="utf-8")
    service = PaperStudioService()
    paper = service.open_project(source)
    inv = build_inventory(service.get_state(paper.id), service._store(paper.id).read_object)
    gate = VerificationGate(inv)
    assert {c["code"] for c in gate.checks} >= {"UNIT_MISMATCH", "ARITHMETIC_CONTRADICTION"}
    for uid, unit in inv.units.items():
        text = unit["text"]
        item = Finding(provenance="recomputable_corollary", statement=text, quote=text,
                       quote_sha256=sha256(text.encode()).hexdigest(), unit_id=uid)
        gate.verify(item, "domain_peer", {uid})
    assert [row["statement"] for row in gate.verified] == ["2 ms + 3 ms = 5 ms"]


def test_tex_active_tree_uses_immutable_occurrences(tmp_path, spy):
    main = tmp_path / "main.tex"
    main.write_text(
        r"""\documentclass{article}
\newcommand{\unused}{DORMANT_SENTINEL}
\begin{document}
\section{Early}
Opening text.
\iffalse INACTIVE_SENTINEL\fi
% COMMENT_SENTINEL
\input{detail}
\appendix
\section{Later}
LATER_SENTINEL
\end{document}
TRAILING_SENTINEL
""", encoding="utf-8")
    child = tmp_path / "detail.tex"
    child.write_text(r"\begin{proof}PROOF_SENTINEL\footnote{FOOT_SENTINEL}\end{proof}", encoding="utf-8")
    service = PaperStudioService()
    paper = service.open_project(main)
    child.write_text("UNCOMMITTED_SENTINEL", encoding="utf-8")
    result = _run((service, paper))
    assert result["evidence_units"]
    packet = json.dumps(spy)
    assert "PROOF_SENTINEL" in packet and "FOOT_SENTINEL" in packet
    for marker in ("DORMANT", "INACTIVE", "COMMENT", "TRAILING", "UNCOMMITTED"):
        assert f"{marker}_SENTINEL" not in packet
    readers = [json.dumps(r) for r in spy if r["role"] == "general_ml_reader"]
    first_proof = next(i for i, packet in enumerate(readers) if "PROOF_SENTINEL" in packet)
    first_later = next(i for i, packet in enumerate(readers) if "LATER_SENTINEL" in packet)
    assert first_later > first_proof > 0


def test_incomplete_coverage_and_receipt_isolation(project, spy, monkeypatch):
    service, paper = project
    first = _run(project)
    generate = OllamaProvider._generate

    async def omitted(self, prompt, schema, timeout, **kwargs):
        reply = await generate(self, prompt, schema, timeout, **kwargs)
        result = json.loads(reply.text)
        if json.loads(prompt)["role"] == "adversarial_critic":
            result["evaluated_units"].pop()
        return Reply(json.dumps(result), finish_reason="stop")

    monkeypatch.setattr(OllamaProvider, "_generate", omitted)
    second = service.run_research(paper.id, mode="live", provider="ollama", consent_granted=True)
    assert second["status"] == "partial" and second["uncovered_units"] == [second["submitted_units"][-1]]
    assert {r["id"] for r in first["model_runs"]}.isdisjoint(r["id"] for r in second["model_runs"])
    assert service.get_research(paper.id) == second
    assert service.get_trace(paper.id, second["run_id"])["execution_source"] == "partial_incomplete"
