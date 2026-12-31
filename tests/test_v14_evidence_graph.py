"""Spatial coverage and dependency replay use small, synthetic observations."""

from copy import deepcopy
from hashlib import sha256
import json

import pytest

from paperstudio.docgraph import (
    DiscardRegion, DocumentGraph, DocumentObject, FieldMeasurement, WorkVersionIdentity, extract_document,
)
from paperstudio.docgraph.audit import audit_document
from paperstudio.docgraph.evidence_graph import build_evidence_graph, recompute_evidence


def _graph(data=b""):
    identity = WorkVersionIdentity(work_id="test", version_id="v1", source_role="primary",
                                   artifact_sha256=sha256(data).hexdigest())
    return DocumentGraph(identity=identity, route="native_pdf",
                         pages=[{"page": 1, "lines": []}, {"page": 2, "lines": []}])


def _obj(key, page=1, text="one two", box=(10, 10, 20, 20), **kwargs):
    return DocumentObject(object_id=key, page=page, raw_text=text, bbox=box, role="body", **kwargs)


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_exact_union_and_discard_ink_in_rotated_page(rotation):
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        page = doc.new_page(width=180, height=120)
        for x in (10, 30, 50, 70):
            page.draw_rect((x, 10, x + 10, 20), fill=(0, 0, 0), color=None)
        page.set_rotation(rotation)
        doc.new_page()
        data = doc.tobytes()
    graph = _graph(data)
    graph.objects = [
        _obj("wide", box=(0, 0, 180, 120)),
        _obj("review", box=(30, 10, 40, 20), conflict_evidence=["ambiguous"]),
    ]
    # The word boxes overlap, and their parent box spans all the other ink.
    graph.pages[0]["lines"] = [dict(object_id="wide", words=[
        dict(bbox=(10, 10, 18, 20)), dict(bbox=(12, 10, 20, 20)),
    ])]
    graph.discards = [
        DiscardRegion(object_id="drop", page=1, raw_text="Fig. 2", role="footer",
                      bbox=(50, 10, 60, 20), reason="margin"),
        DiscardRegion(object_id="copy", page=1, raw_text="Title", role="header",
                      bbox=(10, 10, 20, 20), reason="duplicate_layer"),
    ]
    original_lines = deepcopy(graph.pages[0]["lines"])
    summary = audit_document(graph, data)
    audit, blank = (p["audit"] for p in graph.pages)
    assert graph.pages[0]["lines"] == original_lines
    assert [o["ink_pixels"] for o in audit["objects"]] == [100] * 4
    assert audit["object_counts"] == dict(total=4, kept=1, review=1, dropped=2, quarantined=1,
                                          by_role={"body": 2, "header": 1, "footer": 1})
    assert audit["dropped_reasons"] == {"margin": 1, "duplicate_layer": 1}
    assert audit["review_reasons"]["ambiguous"] == 1
    for key, expected in dict(ink_pixels=400, explained_ink_pixels=200,
                              review_only_ink_pixels=100, dropped_only_ink_pixels=100,
                              unassigned_ink_pixels=100, unexplained_ink_pixels=200).items():
        assert audit[key] == expected == sum(tile[key] for tile in audit["regions"]) == summary[key]
    assert summary["explained_ink_fraction"] == audit["explained_ink_fraction"] == .5
    assert blank["status"] == "VERIFIED_ABSENT" and blank["explained_ink_fraction"] is None
    assert audit_document(graph, data) == summary
    with pytest.raises(ValueError, match="identity"):
        audit_document(graph, data + b"x")


def test_extraction_preserves_raw_page_evidence_and_unread_ink():
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as doc:
        page = doc.new_page(width=300, height=400)
        page.insert_text((30, 80), "A short observation.")
        page.draw_rect((50, 200, 100, 210), fill=(0, 0, 0), color=None)
        data = doc.tobytes()
    graph = extract_document(data, ocr=False, cross_check=False)
    summary = audit_document(graph, data)
    assert summary["ink_pixels"] == graph.pages[0]["ink_pixels"]
    assert summary["explained_ink_pixels"] > 0 and summary["unassigned_ink_pixels"] >= 500
    assert graph.pages[0]["drawings"]
    assert json.loads(graph.model_dump_json())["metadata"]["page_audit"] == summary
    snapshot = build_evidence_graph(graph)
    replay = recompute_evidence(snapshot, {graph.objects[0].object_id: None})["graph"]
    for key in ("document:audit", "document:body_text", "measurement:page_lines"):
        assert snapshot["nodes"][key]["status"] == "CURRENT"
        assert replay["nodes"][key]["status"] == "FROZEN"


def test_render_failure_is_unknown_with_inventory_intact(monkeypatch):
    fitz = pytest.importorskip("pymupdf")
    graph = _graph()
    graph.objects = [_obj("x")]

    def failed(*args, **kwargs):
        raise RuntimeError("unavailable")

    monkeypatch.setattr(fitz.Page, "get_pixmap", failed)
    with fitz.open() as doc:
        doc.new_page()
        doc.new_page()
        summary = audit_document(graph, doc)
    assert summary["failed_pages"] == [1, 2] and summary["ink_pixels"] is None
    audit = graph.pages[0]["audit"]
    assert audit["status"] == "EXTRACTION_FAILED" and audit["ink_pixels"] is None
    assert audit["object_counts"]["total"] == 1


def test_changed_object_recomputes_text_but_freezes_recorded_measurement_and_audit():
    graph = _graph()
    graph.objects = [_obj("a"), _obj("b", 2, "three")]
    graph.pages[0]["audit"] = {"ink_pixels": 39}
    graph.measurements["page_lines"] = FieldMeasurement(status="MEASURED", value=2)
    old = build_evidence_graph(graph)
    saved = deepcopy(old)
    replacement = {**old["nodes"]["a"]["value"], "raw_text": "new longer observation"}
    result = recompute_evidence(old, {"a": replacement})
    assert result == recompute_evidence(json.loads(json.dumps(old)), {"a": replacement})
    assert old == saved and graph.objects[0].raw_text == "one two"
    after = result["graph"]["nodes"]
    assert old["nodes"]["document:word_count"]["value"] == 3
    assert after["document:word_count"]["value"] == 4
    assert after["document:text"]["value"] == "new longer observation\nthree"
    assert after["page:2:text"] == old["nodes"]["page:2:text"]
    for key in ("measurement:page_lines", "page:1:audit"):
        assert after[key]["status"] == "FROZEN" and after[key]["value"] is None
        assert after[key]["reason"] == "requires_fresh_verification"
    diff = {change["id"]: change for change in result["diff"]}
    assert "page:2:text" not in diff
    for key, row in diff.items():
        assert row["before"] == old["nodes"][key]
        assert row["after"] == after[key]
        assert result["graph"]["receipts"][row["before"]["digest"]] == row["before"]
    replacement["raw_text"] = "mutated"
    diff["a"]["after"]["value"]["raw_text"] = "mutated again"
    assert after["a"]["value"]["raw_text"] == "new longer observation"
    assert recompute_evidence(result["graph"], {}) == {"graph": result["graph"], "diff": []}


def test_group_alignment_depends_on_every_object_and_source_file():
    graph = _graph()
    graph.objects = [_obj("a"), _obj("b", 2)]
    graph.source_evidence = {
        "file_hashes": {"part.tex": "a" * 64, "other.tex": "b" * 64, "macros.tex": "c" * 64},
        "macro_definitions": [{"file": "macros.tex"}],
        "matches": [dict(object_id="a", object_ids=["a", "b"], status="MEASURED",
                         source_spans=[{"file": "part.tex", "macro_definitions": [0]},
                                       {"file": "other.tex"}])],
    }
    graph.measurements["source_alignment"] = FieldMeasurement(status="MEASURED", value="consistent")
    initial = build_evidence_graph(graph)
    for key in ("a", "b", "source:a", "file:part.tex", "file:other.tex", "file:macros.tex"):
        removed = recompute_evidence(initial, {key: None})["graph"]
        assert removed["nodes"][key]["status"] == "INVALIDATED"
        for child in ("alignment:a", "measurement:source_alignment"):
            assert removed["nodes"][child]["status"] == "FROZEN"
            assert removed["nodes"][child]["value"] is None
        restored = recompute_evidence(removed, {key: initial["nodes"][key]["value"]})["graph"]
        assert restored["nodes"] == initial["nodes"] and restored["receipts"]
    changed = recompute_evidence(initial, {"file:other.tex": "c" * 64})["graph"]
    assert changed["nodes"]["alignment:a"]["status"] == "FROZEN"
    assert changed["nodes"]["measurement:source_alignment"]["status"] == "FROZEN"
    assert changed["nodes"]["document:text"] == initial["nodes"]["document:text"]


def test_diamond_recomputation_detects_equal_value_and_preserves_history():
    graph = _graph()
    inputs = {"left": {"value": 2}, "right": 4}
    derived = {"a": dict(op="field", field="value", depends_on=["left"]),
               "sum": dict(op="sum", depends_on=["a", "right"]),
               "mean": dict(op="mean", depends_on=["a", "right"]),
               "release": dict(op="recorded", value="checked", depends_on=["sum", "mean"])}
    initial = build_evidence_graph(graph, sources=inputs, derived=derived)
    inputs["left"]["value"] = 1000
    assert initial["nodes"]["sum"]["value"] == 6
    change = recompute_evidence(initial, {"left": {"value": 4}, "right": 2})
    assert change == recompute_evidence(initial, {"right": 2, "left": {"value": 4}})
    updated = change["graph"]
    assert updated["nodes"]["mean"]["value"] == 3
    assert updated["nodes"]["sum"]["digest"] != initial["nodes"]["sum"]["digest"]
    assert updated["nodes"]["release"]["status"] == "FROZEN"
    failed = recompute_evidence(updated, {"left": {"status": "EVIDENCE_CONFLICT"}})["graph"]
    assert failed["nodes"]["mean"]["value"] is None
    assert failed["nodes"]["release"]["blocked_by"] == ["sum", "mean"]
    assert failed["receipts"][initial["nodes"]["left"]["digest"]] == initial["nodes"]["left"]
    for key in ("unknown", "sum"):
        with pytest.raises(ValueError, match="source IDs"):
            recompute_evidence(initial, {key: 42})
    failed["nodes"]["right"]["value"] = 9
    with pytest.raises(ValueError, match="digest"):
        recompute_evidence(failed, {})


def test_semantic_consumers_recompute_and_abstain_on_invalid_replacements():
    graph = _graph()
    prompt = "Toss three independent fair coins. Accept iff exactly two heads."
    graph.objects = [_obj("statement", text=prompt)]
    specs = {
        "prompt": dict(op="field", field="raw_text", depends_on=["statement"]),
        "rule": dict(op="acceptance_rule", depends_on=["prompt"]),
        "probability": dict(op="field", field="probability", depends_on=["rule"]),
        "calculation": dict(op="loss", depends_on=["expression", "rows"]),
        "loss": dict(op="field", field="loss", depends_on=["calculation"]),
    }
    initial = build_evidence_graph(graph, derived=specs, sources={
        "expression": "mean(input / label)", "rows": [[2, 1], [3, 3]],
    })
    assert initial["nodes"]["probability"]["value"] == "3/8"
    assert initial["nodes"]["loss"]["value"] == "3/2"
    statement = initial["nodes"]["statement"]["value"]
    updated = recompute_evidence(initial, {
        "statement": {**statement, "raw_text": prompt.replace("exactly", "at least")},
        "expression": "mean(input) / mean(label)",
    })["graph"]
    assert updated["nodes"]["probability"]["value"] == "1/2"
    assert updated["nodes"]["loss"]["value"] == "5/4"
    assert updated["nodes"]["calculation"]["value"]["execution_trace"][-1]["result"] == "5/4"
    failed = recompute_evidence(updated, {
        "statement": {**statement, "raw_text": prompt.replace("iff", "only if")},
        "rows": [[2, 1], [3, -1]],
    })["graph"]
    for key in ("probability", "loss", "rule", "calculation"):
        assert failed["nodes"][key]["status"] == "FROZEN"
        assert failed["nodes"][key]["value"] is None
    assert failed["nodes"]["rule"]["diagnostic"]["unparsed_residual"]
    assert failed["nodes"]["calculation"]["diagnostic"]["reason"] == "zero denominator"
    assert initial["nodes"]["loss"]["value"] == "3/2"


def test_replay_does_not_call_unaffected_verifiers(monkeypatch):
    from paperstudio.docgraph import semantics

    snapshot = build_evidence_graph(
        _graph(), sources={"prompt": "Toss two independent fair coins. Accept iff exactly one head.",
                           "unrelated": 0},
        derived={"rule": dict(op="acceptance_rule", depends_on=["prompt"])},
    )
    monkeypatch.setattr(semantics, "read_rule", lambda text: pytest.fail("unrelated verifier ran"))
    change = recompute_evidence(snapshot, {"unrelated": 1})
    assert [item["id"] for item in change["diff"]] == ["unrelated"]


@pytest.mark.parametrize("deps", [["consumer"], ["missing"], ["source", "source"]])
def test_broken_dependency_specs_are_rejected(deps):
    with pytest.raises(ValueError):
        build_evidence_graph(_graph(), sources={"source": 1},
                             derived={"consumer": dict(op="sum", depends_on=deps)})
