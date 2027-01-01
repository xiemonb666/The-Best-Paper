"""Independent checks of the private seven-station ledger and its receipts."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
import sqlite3
from unittest.mock import AsyncMock

from pydantic import BaseModel
import pytest

from paperstudio.models import Claim, PatchOp, Project, ProjectState, Proposal, SourceFile
from paperstudio.providers import OpenAICompatProvider, ProviderGateway, Reply
from paperstudio.service import PaperStudioService
from paperstudio.trace import (
    STATIONS, payload_digest, read_trace, record_activity, record_trace, trace_digests, trace_probe,
    verify_trace,
)


def _state(root):
    project = Project(name="Paper", entrypoint="main.md", format="markdown", project_dir=str(root))
    source = SourceFile(id="source", path="main.md", size_bytes=1, sha256=sha256(b"A").hexdigest())
    return ProjectState(project=project, files=[source])


def _hash(obj):
    raw = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return sha256(raw.encode()).hexdigest()


def test_trace_protocol_and_tampering(tmp_path):
    state = _state(tmp_path)
    data = {"findings": ["中文"], "result": "unpublished"}
    trace = record_trace(tmp_path, state, run_id="r", kind="research", storage=data)
    assert trace["execution_source"] == "offline_rules_only"
    assert trace["stations"][4]["payload"]["artifact_sha256"] == _hash(data)
    assert [s["status"] for s in trace["stations"][5:]] == ["not_requested", "not_requested"]
    assert "unpublished" not in json.dumps(trace)
    assert trace_probe(trace)["verified"]
    previous = _hash({k: v for k, v in trace.items() if k not in ("stations", "chain_sha256")})
    assert tuple(r["station"] for r in trace["stations"]) == STATIONS
    for station in trace["stations"]:
        assert station["previous_sha256"] == previous
        assert station["payload_sha256"] == _hash(station["payload"])
        previous = _hash({k: v for k, v in station.items() if k != "sha256"})
        assert previous == station["sha256"]
    assert trace["chain_sha256"] == previous
    assert not verify_trace(trace, expected_chain_sha256="f" * 64)
    for key in ("run_id", "project_id", "kind", "status", "comparison_sha256", "chain_sha256"):
        assert not verify_trace({**trace, key: "edited"})
    assert not verify_trace({**trace, "stations": trace["stations"][:-1]})
    assert not verify_trace({**trace, "stations": trace["stations"][::-1]})
    for i in range(7):
        forged = deepcopy(trace)
        forged["stations"][i]["payload"]["foo"] = "changed"
        assert not trace_probe(forged)["ok"]
    assert read_trace(tmp_path) == trace


def test_split_manifests_distinguish_comparison_from_materialization(tmp_path):
    state = _state(tmp_path)
    base = trace_digests(state)
    state.files.append(SourceFile(id="ref", path="comparison/参照.pdf", size_bytes=1, sha256="a" * 64))
    compared = trace_digests(state)
    assert compared["main_manuscript_sha256"] == base["main_manuscript_sha256"]
    assert compared["comparison_sha256"] != base["comparison_sha256"]
    tree = {"source": b"B", "ref": b"C"}
    revised = trace_digests(state, compile_tree=tree)
    assert revised["main_manuscript_sha256"] == base["main_manuscript_sha256"]
    assert revised["comparison_sha256"] == compared["comparison_sha256"]
    assert revised["compile_tree_sha256"] != compared["compile_tree_sha256"]
    assert revised == trace_digests(state, compile_tree={"comparison/参照.pdf": b"C", "main.md": b"B"})
    assert len(set(revised.values())) == 3
    state.files.reverse()
    assert trace_digests(state) == compared


def test_real_gateway_scope_and_anchored_decisions(tmp_path, monkeypatch):
    class Reading(BaseModel):
        text: str

    source = tmp_path / "main.md"
    source.write_text("# Results\n\nA private sentence.\n", encoding="utf-8")
    root = tmp_path / "project"
    service = PaperStudioService()
    project = service.open_project(source, root)
    state = service.get_state(project.id)
    anchor = state.nodes[-1].anchor
    state.claims = [Claim(id="c1", text="Private claim", anchors=[anchor])]
    operation = PatchOp(op="replace", anchor=anchor, new_text="Private edit", op_id="op1", claim_ids=["c1"])
    state.proposals = [Proposal(id="p1", claim_ids=["c1"], suggested_ops=[operation], source_anchors=[anchor])]
    gateway = ProviderGateway(root)
    provider = OpenAICompatProvider("reader")
    gateway.set_consent(provider, True)
    answer = '{"text":"Private response"}'
    generate = AsyncMock(return_value=Reply(answer, 7, 9, finish_reason="stop", returned_model="reader-v2"))
    monkeypatch.setattr(OpenAICompatProvider, "_generate", generate)
    for _ in range(2):
        gateway.run(provider, task="review", prompt="Private prompt", schema=Reading)
    assert generate.await_count == 1
    trace = record_trace(root, state, run_id="study", kind="analysis", model_runs=gateway.invocation_runs)
    assert trace["execution_source"] == "mixed_live_and_cache"
    calls = trace["stations"][1]["payload"]["model_runs"]
    responses = trace["stations"][2]["payload"]["model_runs"]
    assert calls[0]["input_sha256"] == sha256(b"Private prompt").hexdigest()
    assert responses[1]["cache_source_run_id"] == calls[0]["id"]
    assert responses[1]["output_sha256"] == sha256(answer.encode()).hexdigest()
    assert responses[0]["returned_model"] == "reader-v2"
    selection = trace["stations"][3]["payload"]
    assert selection["claims"][0]["anchors"][0]["byte_start"] == anchor.byte_start
    assert selection["proposals"][0]["operations"][0]["claim_ids"] == ["c1"]
    assert "private" not in json.dumps(trace).casefold()
    assert service.get_trace(project.id, "study") == trace


def test_immutable_run_and_later_receipts(tmp_path):
    state = _state(tmp_path)
    before = record_trace(tmp_path, state, run_id="a", kind="research", storage={"x": 1})
    with pytest.raises(ValueError):
        record_trace(tmp_path, state, run_id="a", kind="analysis")
    state.project.version += 1
    after = record_activity(tmp_path, state, station="preview", payload={"selected_ids": ["s"]},
                            compile_tree={"source": b"Revised"})
    exported = record_activity(tmp_path, state, station="export", payload={"success": False})
    assert exported["previous_chain_sha256"] == after["chain_sha256"]
    assert after["previous_chain_sha256"] == before["chain_sha256"]
    assert after["stations"][5]["payload"]["selected_ids"] == ["s"]
    assert exported["stations"][6]["status"] == "failed"
    assert exported["stations"][4]["payload"]["artifact_sha256"] == payload_digest({"x": 1})
    assert read_trace(tmp_path, "a", revision=1) == before
    assert read_trace(tmp_path, "a", revision=2) == after
    assert read_trace(tmp_path) == exported
    state.files[0].sha256 = "e" * 64
    with pytest.raises(ValueError):
        record_activity(tmp_path, state, station="export", payload={}, run_id="a")
    standalone = record_activity(tmp_path, state, station="preview", payload={"mode": "preview"})
    assert standalone["run_id"] != "a"
    assert read_trace(tmp_path, "a") == exported


def test_concurrent_runs_and_receipts_have_no_lost_updates(tmp_path):
    state = _state(tmp_path)

    def create(i):
        return record_trace(tmp_path, state, run_id=f"run-{i}", kind="analysis")

    def preview(i):
        return record_activity(tmp_path, state, run_id="run-0", station="preview", payload={"selected_ids": [i]})

    with ThreadPoolExecutor(max_workers=6) as pool:
        created = list(pool.map(create, range(12)))
        receipts = sorted(pool.map(preview, range(12)), key=lambda t: t["revision"])
    assert all(read_trace(tmp_path, t["run_id"], revision=1) == t for t in created)
    assert [r["revision"] for r in receipts] == list(range(2, 14))
    for previous, current in zip([created[0], *receipts], receipts):
        assert current["previous_chain_sha256"] == previous["chain_sha256"]
    assert read_trace(tmp_path, "run-0") == receipts[-1]


def test_missing_malformed_and_corrupt_traces_fail_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_trace(tmp_path)
    assert not list(tmp_path.iterdir())
    state = _state(tmp_path)
    for run_id in ("..", "", "../bad", "a/b", " "):
        with pytest.raises(ValueError):
            read_trace(tmp_path, run_id)
    failed = {"id": "failure", "status": "failed", "finish_reason": "length"}
    trace = record_trace(tmp_path, state, run_id="r", kind="analysis", model_runs=[failed])
    assert trace["status"] == "incomplete_truncated"
    assert trace["execution_source"] == "partial_incomplete"
    with closing(sqlite3.connect(tmp_path / "trace.sqlite3")) as db, db:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("DELETE FROM traces")
        db.execute("DROP TRIGGER no_UPDATE")
        db.execute("UPDATE traces SET document = ?", (b"{}",))
    with pytest.raises(ValueError, match="Invalid stored trace"):
        read_trace(tmp_path, "r")


def test_offline_run_preview_and_draft_are_bound_after_reopening(tmp_path):
    source = tmp_path / "study.md"
    source.write_text("# Study\n\nOur data contain 48 questions.\n", encoding="utf-8")
    service = PaperStudioService()
    root = tmp_path / "work"
    project = service.open_project(source, root)
    result = service.run_research(project.id, mode="offline")
    first = service.get_trace(project.id, result["run_id"])
    assert first["main_manuscript_sha256"] == result["manuscript_sha256"]
    view = service.get_merged_view(project.id)
    second = service.get_trace(project.id)
    assert second["stations"][5]["payload"]["artifact_sha256"] == payload_digest(view)
    service.get_merged_view(project.id)
    assert service.get_trace(project.id) == second
    target = tmp_path / "draft"
    exported = service.export_project(project.id, target, export_kind="draft", compile_tex=False)
    assert exported.success
    assert not (target / "trace.sqlite3").exists()
    reopened = PaperStudioService()
    reopened.load_project(root)
    final = reopened.get_trace(project.id, result["run_id"])
    assert verify_trace(final)
    assert first["chain_sha256"] == second["previous_chain_sha256"]
    assert second["chain_sha256"] == final["previous_chain_sha256"]
    assert final["stations"][6]["payload"]["artifact_sha256"] == payload_digest(exported)
    assert reopened.get_research(project.id, result["run_id"]) == result


def test_evidence_links_and_render_receipts_survive_only_matching_views(tmp_path):
    state = _state(tmp_path)
    unit = {"unit_id": "u5", "quote_sha256": "e" * 64, "text": "Hidden manuscript"}
    item = {"unit_id": "u5", "quote_sha256": "e" * 64, "statement": "Hidden interpretation"}
    trace = record_trace(tmp_path, state, run_id="research", kind="research",
                         selection={"verified_findings": [item]}, storage={"evidence_units": [unit]})
    link = trace["stations"][3]["payload"]["verified_findings"][0]
    assert link["unit_id"] == trace["stations"][0]["payload"]["evidence_units"][0]["unit_id"]
    assert link["finding_sha256"] == payload_digest(item)
    assert "Hidden" not in json.dumps(trace)
    render = {"status": "compiled", "revised_pdf_sha256": "c" * 64, "mode": "preview"}
    record_activity(tmp_path, state, station="preview", payload=render, compile_tree={"source": b"A"})
    view = {"mode": "preview", "selected_ids": []}
    matching = record_activity(tmp_path, state, station="preview", payload=view, compile_tree={"source": b"A"})
    assert matching["stations"][5]["payload"]["revised_pdf_sha256"] == "c" * 64
    changed = record_activity(tmp_path, state, station="preview", payload=view, compile_tree={"source": b"B"})
    assert "revised_pdf_sha256" not in changed["stations"][5]["payload"]
