"""Exercise file provenance with fresh requests and real engineering implementations."""

import base64
import hashlib
import json
import secrets
from unittest.mock import Mock

import pytest

from paperstudio.evaluation.public_regression_adapter import (
    run_public_regression_batch,
    run_venue_cases_adapter,
)
from paperstudio.guard import compare_edit
from paperstudio.ingest import open_tex_bundle
from paperstudio.release.anonymity import scan_export_bytes


def _sha(obj):
    data = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def _batch(*operations):
    tag = secrets.token_hex(16)
    requests = []
    for operation, payload in operations:
        request = {"operation": operation, "payload": payload}
        key = _sha({"run_id": tag, "request": request})
        requests.append({"id": key, **request})
    return {"schema": "public-regression/1", "run_id": tag, "requests": requests}


def _run(root, batch, digest=None):
    path = root / "in.json"
    path.write_text(json.dumps(batch, ensure_ascii=False, indent=2), encoding="utf-8")
    return run_public_regression_batch(
        path, root / "out.json", root / "traces", digest if digest is not None else secrets.token_hex(32)
    )


def test_real_product_records_bind_each_request_and_trace(tmp_path):
    edit = dict(node_id="π", before="The residual is $u/v$.", after="The residual is $v/u$.")
    tex = dict(entry="intro.tex", files={"intro.tex": r"\input{Appendix.tex}", "appendix.tex": "New words."})
    content = "新しい文章".encode("utf-8")
    export = dict(name="example.txt", bytes_b64=base64.b64encode(content).decode())
    batch = _batch(("compare_edit", edit), ("open_tex", tex), ("scan_export", export))
    responses = [compare_edit(**edit), open_tex_bundle(**tex), scan_export_bytes(export["name"], content)]
    build = secrets.token_hex(32)
    result = _run(tmp_path, batch, build)
    assert result == json.loads((tmp_path / "out.json").read_bytes())
    assert result == dict(
        schema=batch["schema"], batch_sha256=_sha(batch), build_sha256=build,
        source="adapter", records=result["records"],
    )
    for request, row, response in zip(batch["requests"], result["records"], responses, strict=True):
        key = request["id"]
        raw_bytes = (tmp_path / "traces" / f"{key}.json").read_bytes()
        assert row == {"id": key, **response, "trace_sha256": hashlib.sha256(raw_bytes).hexdigest()}
        assert json.loads(raw_bytes) == {
            "id": key, "build_sha256": build, "raw": response, "normalized": response,
        }
    with pytest.raises(FileExistsError):
        _run(tmp_path, batch)
    assert json.loads((tmp_path / "out.json").read_bytes()) == result


def test_research_routes_preserve_raw_product_details(tmp_path, monkeypatch):
    # The research package is integrated separately. Verify the callable contracts
    # without teaching the adapter to synthesize a response for a missing product.
    from paperstudio.corpus import benchmarks
    from paperstudio.research import five_pass, science_track

    claim = dict(claim_id="result", claim="A sample.", evidence_id="ref", sections={"ref": "Source."})
    closure = {"artifact": {"title": "A draft"}}
    metrics = {"current": {"field": {"count": [4]}}, "views": ["summary", "prompt"]}
    response = dict(status="HOLD", reason="UNSUPPORTED", at="result", facts={}, debug=["details"])
    row = dict(cohort="all", metric="count", source="current", median=4, measurable=1, applicable=1, total=1)
    views = {name: [row] for name in metrics["views"]}
    check, audit, compute = Mock(return_value=response), Mock(return_value=response), Mock(return_value=views)
    monkeypatch.setattr(science_track, "check_claim_against_evidence", check, raising=False)
    monkeypatch.setattr(five_pass, "audit_closure_record", audit, raising=False)
    monkeypatch.setattr(benchmarks, "compute_stratified_metrics", compute, raising=False)
    batch = _batch(("check_claim", claim), ("audit_closure", closure), ("render_metrics", metrics))
    result = _run(tmp_path, batch)
    check.assert_called_once_with(**claim)
    audit.assert_called_once_with(closure)
    compute.assert_called_once_with(**metrics)
    for record in result["records"][:2]:
        trace = json.loads((tmp_path / "traces" / (record["id"] + ".json")).read_bytes())
        assert trace["raw"] == response
        assert "debug" not in record and "debug" not in trace["normalized"]
        assert record["status"] == "HOLD"
    assert result["records"][2]["facts"] == views
    assert result["records"][2]["status"] == "PASS"


def test_metrics_must_be_complete_and_consistent(tmp_path, monkeypatch):
    from paperstudio.corpus import benchmarks

    row = dict(cohort="all", metric="count", source="current", median=5, measurable=1, applicable=1, total=1)
    payload = {"current": {"group": {"count": [5]}}, "views": ["summary", "prompt"]}
    batch = _batch(("render_metrics", payload))
    compute = Mock()
    monkeypatch.setattr(benchmarks, "compute_stratified_metrics", compute, raising=False)
    for invalid in ({}, {"summary": [row]}, {"summary": [row], "prompt": [dict(row, total=True)]}):
        compute.return_value = invalid
        with pytest.raises(ValueError):
            _run(tmp_path, batch)
    compute.return_value = {"summary": [row], "prompt": [dict(row, median=8)]}
    assert _run(tmp_path, batch)["records"][0]["status"] == "HOLD"


def test_prompt_must_cover_the_other_views(tmp_path, monkeypatch):
    from paperstudio.corpus import benchmarks

    row = dict(cohort="all", metric="length", source="current", median=1, measurable=1, applicable=1, total=1)
    views = {"summary": [row], "by_discipline": [dict(row, cohort="group")], "prompt": [row]}
    monkeypatch.setattr(benchmarks, "compute_stratified_metrics", Mock(return_value=views), raising=False)
    payload = {"current": {"group": {"length": [1]}}, "views": list(views)}
    assert _run(tmp_path, _batch(("render_metrics", payload)))["records"][0]["status"] == "HOLD"


def test_missing_implementation_does_not_generate_a_result(tmp_path, monkeypatch):
    from paperstudio.research import five_pass

    monkeypatch.delattr(five_pass, "audit_closure_record", raising=False)
    with pytest.raises(ImportError):
        _run(tmp_path, _batch(("audit_closure", {})))
    assert not (tmp_path / "out.json").exists()
    assert not (tmp_path / "traces").exists()


@pytest.mark.parametrize("failure", ["id", "replay", "duplicate", "extra", "build", "operation", "bytes"])
def test_refuse_invalid_or_unbound_batches_before_publication(tmp_path, failure):
    payload = dict(name="note.txt", bytes_b64="!" if failure == "bytes" else "Zg==")
    op = "unknown" if failure == "operation" else "scan_export"
    batch = _batch((op, payload))
    request = batch["requests"][0]
    if failure == "id":
        request["id"] = "../outside"
    if failure == "replay":
        batch["run_id"] = secrets.token_hex(16)
    if failure == "duplicate":
        batch["requests"].append(request)
    if failure == "extra":
        request["answer"] = {}
    with pytest.raises(ValueError):
        _run(tmp_path, batch, "0" * 64 if failure == "build" else None)
    assert not (tmp_path / "out.json").exists()
    assert not (tmp_path / "traces").exists()


def test_malformed_json_and_reused_trace_are_rejected(tmp_path):
    path = tmp_path / "batch.json"
    for text in ('{"a":1,"a":2}', '{"a":1e400}', '{"a":NaN}'):
        path.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="duplicate JSON key|Out of range"):
            run_public_regression_batch(path, tmp_path / "out.json", tmp_path / "traces", secrets.token_hex(32))
    batch = _batch(("scan_export", dict(name="note.txt", bytes_b64="Zg==")))
    trace = tmp_path / "traces" / (batch["requests"][0]["id"] + ".json")
    trace.parent.mkdir()
    trace.write_bytes(b"prior")
    with pytest.raises(FileExistsError):
        _run(tmp_path, batch)
    assert trace.read_bytes() == b"prior"
    assert not (tmp_path / "out.json").exists()


def test_venue_queries_bind_to_supplied_registry_and_ids(tmp_path):
    entry = dict(key="mu", venue="Delta Forum", track="theory", article_type="regular", year=2037, phase="final")
    queries = [
        {"id": "α", "query": {"name": "Delta Forum"}},
        {"id": "β", "query": {"key": "mu", "year": 2036}},
    ]
    path, out = tmp_path / "input.json", tmp_path / "answers.json"
    data = {"fixture_only": True, "registry": [entry], "queries": queries}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8-sig")
    run_venue_cases_adapter(path, out)
    assert json.loads(out.read_bytes()) == [
        {"id": "α", "status": "RESOLVED", "key": "mu"},
        {"id": "β", "status": "REVIEW", "key": None},
    ]
    queries.append(queries[0])
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        run_venue_cases_adapter(path, tmp_path / "repeat.json")
