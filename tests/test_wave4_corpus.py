"""Evidence needs visible text, and benchmark identity must survive checkout EOL changes."""

import hashlib
import json

import pytest
from pydantic import ValidationError

from paperstudio.corpus.primary_deep_reads import (
    REGISTRY_FILENAME,
    PrimaryDeepReadRecord,
    load_primary_deep_reads,
    summarize_primary_deep_reads,
)
from paperstudio.editorial import best_paper_audit as audit
from paperstudio.manuscript.binding import bind_tree


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("matched_peer_id", " \u200b\ufeff\t"),
        ("confounder_control_notes", "\u200e\u2060\u200c\u200d\u00ad"),
        ("confounder_control_notes", "\u00a0\u3000\u0000\n"),
        ("binding_swap_cascade", ["one swap", "\u034f\ufe0f"]),
        ("transferable_without_novelty", ["\u2066\u200b\u2069"]),
        ("transferable_without_novelty", ["\u115f\u1160\u2800\u3164\uffa0"]),
    ],
)
def test_invisible_evidence_quarantines_only_the_affected_row(tmp_path, field, value):
    first, second, *_ = load_primary_deep_reads().verified_editions().values()
    row = first.model_dump()
    row[field] = value
    with pytest.raises(ValidationError):
        PrimaryDeepReadRecord.model_validate(row)
    registry = tmp_path / REGISTRY_FILENAME
    registry.write_text(json.dumps({"records": [row, second.model_dump()]}), encoding="utf-8")
    assert summarize_primary_deep_reads(registry)["paper_ids"] == [second.paper_id]


def test_visible_evidence_preserves_joiners_and_combining_marks():
    row = next(iter(load_primary_deep_reads().verified_editions().values())).model_dump()
    row["confounder_control_notes"] = "对照组 \u200c e\u0301"
    row["transferable_without_novelty"] = ["👩\u200d🔬", "Δ"]
    assert PrimaryDeepReadRecord.model_validate(row).model_dump() == row


def test_benchmark_version_uses_lf_for_each_payload_and_tracks_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "_CORPUS_DIR", tmp_path)
    names = ("descriptive_style_stats.json", "best_paper_empirical_laws.json", "corpus_v13_full_reaudit.json")
    expected = hashlib.sha256()
    for index, name in enumerate(names):
        raw = json.dumps({"index": index, "escaped": "\r\n"}, indent=2).encode() + b"\n"
        expected.update(name.encode())
        expected.update(hashlib.sha256(raw).digest())
        (tmp_path / name).write_bytes(raw)
    version = "paperstudio-descriptive-v15-sha256:" + expected.hexdigest()
    assert audit.benchmark_binding()["corpus_version"] == version
    for name in names:
        path = tmp_path / name
        crlf = path.read_bytes().replace(b"\n", b"\r\n")
        path.write_bytes(crlf)
        assert bind_tree({})["corpus_version"] == version
        path.write_bytes(crlf.replace(b"index", b"edited"))
        assert audit.benchmark_binding()["corpus_version"] != version
        path.write_bytes(crlf)


def test_english_audit_diagnoses_single_sections_and_displays():
    from tests.test_v13_editorial import _node, _opening

    nodes = _opening("We compare two schedules.") + [_node("equation", r"\[x=2\]")]
    keys = {"section_count_main": "section", "equation_count_main": "display"}
    stats = {key: {"q25": 0, "q75": 3, "median": 1} for key in keys}
    result = audit.audit_against_best_paper_standard(nodes, benchmarks_data={"groups": {"overall": {"metrics": stats}}})
    diagnoses = {row["key"]: row["diagnosis_en"] for row in result["metric_comparisons"]}
    for key, unit in keys.items():
        assert f"Measured 1 {unit}," in diagnoses[key]
        assert f"[0, 3] {unit}s (median 1 {unit})" in diagnoses[key]
