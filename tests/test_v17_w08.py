"""Regression tests for edition-bound primary readings and live revocation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from paperstudio.corpus.primary_deep_reads import (
    REGISTRY_FILENAME,
    PrimaryDeepReadRecord,
    load_primary_deep_reads,
    summarize_primary_deep_reads,
)
from paperstudio.corpus.store import DATA_DIR, ExemplarCorpus, RetrievalQuery

VERIFIED = "PRIMARY_PAGE_VERIFIED_4TESTS"


@pytest.fixture
def reading():
    rows = json.loads((DATA_DIR / REGISTRY_FILENAME).read_text(encoding="utf-8"))["records"]
    return next(row for row in rows if row["paper_id"] == "M03_GAN")


def _write_corpus(directory: Path, reading: dict, **catalog_changes) -> Path:
    entry = {
        "id": reading["paper_id"],
        "title": "Edition evidence",
        "pdf_sha256": reading["pdf_sha256"].upper(),
        "pdf_pages": reading["pdf_pages"],
        "verified_quote": "An independently verified excerpt.",
        # Copied catalog annotations must never grant a badge on their own.
        "deep_read_status": VERIFIED,
        "primary_deep_read_v15": reading,
        **catalog_changes,
    }
    (directory / "exemplars_v4.json").write_text(json.dumps([entry]), encoding="utf-8")
    registry = directory / REGISTRY_FILENAME
    registry.write_text(json.dumps({"records": [reading]}), encoding="utf-8")
    return registry


def test_actual_registry_separates_notes_from_verified_editions():
    registry = load_primary_deep_reads()
    summary = summarize_primary_deep_reads()
    assert set(summary["paper_ids"]) == {"M03_GAN", "M01_ResNet", "M02_Transformer"}
    assert summary["total_deep_read_4tests"] == sum(summary["perturbation_verdicts"].values()) == 3
    assert summary["confounder_matched_controls_n"] == 0
    unbound = [r for r in registry.records if not r.pdf_sha256]
    assert len(unbound) == 5
    assert all(r.deep_read_status == "COLLECTED_STATS_ONLY" for r in unbound)
    assert set(summary["unverified_paper_ids"]) == {r.paper_id for r in unbound}

    corpus = ExemplarCorpus()
    assert corpus.stats()["primary_4test_deep_read_count"] == 3
    assert {r.id for r in corpus.list_all() if r.deep_read_status == VERIFIED} == {"M02", "M03"}
    assert corpus.get("M01").deep_read_status == "V8_DOSSIER_EXTRACTED"


@pytest.mark.parametrize(("field", "value"), [
    ("pdf_sha256", None), ("pdf_sha256", ""), ("pdf_sha256", "g" * 64),
    ("pdf_sha256", "a" * 63), ("pdf_sha256", "a" * 65), ("pdf_sha256", 1),
    ("pdf_pages", None), ("pdf_pages", -1), ("pdf_pages", 0),
    ("pdf_pages", True), ("pdf_pages", 9.0), ("pdf_pages", "9"),
])
@pytest.mark.parametrize("side", ["registry", "catalog"])
def test_exact_id_requires_typed_edition_on_both_sides(tmp_path, reading, field, value, side):
    change = {field: value}
    registry = _write_corpus(tmp_path, reading, **(change if side == "catalog" else {}))
    if side == "registry":
        reading.update(change)
        registry.write_text(json.dumps({"records": [reading]}), encoding="utf-8")
        assert summarize_primary_deep_reads(registry)["total_deep_read_4tests"] == 0
    corpus = ExemplarCorpus(tmp_path)
    entry = corpus.get(reading["paper_id"])
    assert entry.deep_read_status == "PRIMARY_EXCERPT_VERIFIED"
    assert "primary_deep_read_v15" not in entry.details
    assert corpus.stats()["primary_4test_catalog_matched_count"] == 0


@pytest.mark.parametrize("field", ["pdf_sha256", "pdf_pages", "deep_read_status"])
def test_omitted_registry_field_cannot_verify_exact_id(tmp_path, reading, field):
    registry = _write_corpus(tmp_path, reading)
    del reading[field]
    registry.write_text(json.dumps({"records": [reading]}), encoding="utf-8")
    assert load_primary_deep_reads(registry).records[0].deep_read_status != VERIFIED
    assert ExemplarCorpus(tmp_path).get(reading["paper_id"]).deep_read_status != VERIFIED


@pytest.mark.parametrize("change", [{"pdf_pages": 10}, {"pdf_sha256": "a" * 64}])
def test_different_edition_never_inherits_verified_status(tmp_path, reading, change):
    _write_corpus(tmp_path, reading, **change)
    assert ExemplarCorpus(tmp_path).get(reading["paper_id"]).deep_read_status != VERIFIED


@pytest.mark.parametrize(("field", "value"), [
    ("artifact_ablation", {}), ("artifact_ablation", {"untyped": True}),
    ("artifact_ablation.removed_artifact", "  "),
    ("assumption_perturbation", {}), ("assumption_perturbation", ["claimed"]),
    ("assumption_perturbation.verdict", "claimed"),
    ("assumption_perturbation.construction_or_derivation", "\t "),
    ("key_object_locators", []), ("key_object_locators", [" "]),
    ("key_object_locators", "p.1"), ("key_object_locators", [1]),
    ("pivotal_evidence", "  \n"), ("pivotal_evidence", {"x": 1}),
])
def test_empty_or_untyped_evidence_is_quarantined_per_row(tmp_path, reading, field, value):
    registry = _write_corpus(tmp_path, reading)
    target, _, child = field.partition(".")
    if child:
        reading[target][child] = value
    else:
        reading[target] = value
    with pytest.raises(ValidationError):
        PrimaryDeepReadRecord.model_validate(reading)
    # An independently valid reading in the same file must remain available.
    valid = next(r for r in load_primary_deep_reads().records if r.paper_id == "M02_Transformer")
    registry.write_text(json.dumps({"records": [reading, valid.model_dump()]}), encoding="utf-8")
    assert summarize_primary_deep_reads(registry)["paper_ids"] == [valid.paper_id]
    assert ExemplarCorpus(tmp_path).get(reading["paper_id"]).deep_read_status != VERIFIED


def test_registry_removal_and_replacement_update_every_public_read(tmp_path, reading):
    registry = _write_corpus(tmp_path, reading)
    original = registry.read_bytes()
    corpus = ExemplarCorpus(tmp_path)
    eid = reading["paper_id"]

    def public_records():
        return (
            corpus.get(eid),
            corpus.get_many([eid])[eid],
            corpus.list_all()[0],
            corpus.retrieve(RetrievalQuery(query_text="Edition")).hits[0].exemplar,
        )

    for record in public_records():
        assert record.deep_read_status == VERIFIED
        assert record.details["primary_deep_read_v15"]["paper_id"] == eid
        record.details.clear()
    load_primary_deep_reads(registry).records.clear()
    assert corpus.stats()["primary_4test_catalog_matched_count"] == 1
    assert corpus.get(eid).details["id"] == eid

    registry.unlink()
    stats = corpus.stats()
    assert stats["primary_4test_registry_present"] is False
    assert stats["primary_4test_catalog_matched_count"] == stats["primary_4test_deep_read_count"] == 0
    assert summarize_primary_deep_reads(registry)["total_deep_read_4tests"] == 0
    for record in public_records():
        assert record.deep_read_status == "PRIMARY_EXCERPT_VERIFIED"
        assert "primary_deep_read_v15" not in record.details
    registry.write_bytes(original)
    assert corpus.get(eid).deep_read_status == VERIFIED
    registry.write_text("{", encoding="utf-8")
    assert corpus.stats()["primary_4test_deep_read_count"] == 0
    assert corpus.get(eid).deep_read_status != VERIFIED
