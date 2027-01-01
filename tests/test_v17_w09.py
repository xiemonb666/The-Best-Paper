"""Benchmark provenance must survive platform changes and loss of live evidence."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from paperstudio.corpus import benchmarks as b
from paperstudio.corpus import knowledge


def _tables_with(rows, tables):
    stats = tables.descriptive_style_stats.model_copy(update={"rows": rows})
    return tables.model_copy(update={"descriptive_style_stats": stats})


def test_public_results_do_not_expose_the_cached_snapshot():
    snapshot = b.get_empirical_benchmarks_readonly()
    with pytest.raises(TypeError):
        snapshot["groups"]["overall"]["metrics"]["intro_total_words"]["median"] = -1
    with pytest.raises(TypeError):
        snapshot["core_laws"][0]["id"] = "changed"
    editable = b.load_empirical_benchmarks()
    editable["groups"]["overall"]["metrics"]["intro_total_words"]["median"] = -1
    editable["provenance"]["catalog_sha256"].clear()
    fresh = b.get_empirical_benchmarks_readonly()
    assert fresh["groups"]["overall"]["metrics"]["intro_total_words"]["median"] > 0
    assert fresh["provenance"]["catalog_sha256"]
    group = b.get_benchmark_group("theory")
    group["metrics"]["intro_total_words"].clear()
    assert b.get_benchmark_group("theory")["metrics"]["intro_total_words"]["median"] == 964


def test_live_and_archived_distribution_provenance():
    group = b.get_benchmark_group("theory")
    binding = group["corpus_binding"]
    live = group["metrics"]["intro_total_words"]
    assert live["effective_cohort"] == binding["cohort"] == "classics_track:theory"
    assert live["denominator_n"] == binding["denominator_n"] == live["n"] == 26
    assert live["source_sha256"] == binding["source_sha256"] == binding["corpus_sha256"]
    assert len(live["source_sha256"]) == 64 and live["fallback_reason"] is None
    archive = group["metrics"]["sentence_length_cv"]
    assert archive["source_sha256"] != live["source_sha256"]
    assert archive["denominator_n"] == archive["n"]
    assert archive["fallback_reason"] and "live" not in archive["source"]
    assert b.get_360_craft_laws("theory")["valid_n"]["intro_total_words"] == 26


def test_missing_track_uses_actual_overall_cohort(monkeypatch):
    tables = knowledge.load_knowledge_tables()
    rows = [row for row in tables.descriptive_style_stats.rows if row.cohort != "classics_track:theory"]
    changed = _tables_with(rows, tables)
    monkeypatch.setattr(knowledge, "load_knowledge_tables", lambda: changed)
    group = b.get_benchmark_group("theory")
    for item in [group["corpus_binding"], group["metrics"]["intro_total_words"]]:
        assert item["effective_cohort"] == item["cohort"] == "classics_134"
        assert item["denominator_n"] == 117
        assert item["requested_cohort"] == "classics_track:theory" and item["fallback_reason"]
    assert "effective_cohort=classics_134" in b.format_360_benchmark_prompt_block("theory")


def test_partial_quantiles_never_inherit_archive(monkeypatch):
    tables = knowledge.load_knowledge_tables()
    rows = [
        r.model_copy(update={"details": {}, "value": 900})
        if (r.cohort, r.metric) == ("classics_134", "intro_total_words") else r
        for r in tables.descriptive_style_stats.rows
    ]
    monkeypatch.setattr(knowledge, "load_knowledge_tables", lambda: _tables_with(rows, tables))
    block = b.get_benchmark_group()["metrics"]["intro_total_words"]
    assert block["median"] == 900
    assert block["q25"] is None and block["q75"] is None and block["mean"] is None


def test_duplicate_knowledge_rows_rejected_even_with_distinct_ids():
    tables = knowledge.load_knowledge_tables()
    table = tables.descriptive_style_stats
    rows = list(table.rows) + [table.rows[0].model_copy(update={"id": "independent-id"})]
    with pytest.raises(ValueError, match="Duplicate cohort metric"):
        knowledge.DescriptiveStyleStats.model_validate({**table.model_dump(), "rows": rows})
    with pytest.raises(ValueError, match="Duplicate cohort metric"):
        b.format_360_benchmark_prompt_block(knowledge_tables=_tables_with(rows, tables))


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_values_rejected_in_input_and_knowledge(invalid):
    with pytest.raises(ValueError):
        b.compute_stratified_metrics({"a": {"x": [invalid, 0]}})
    tables = knowledge.load_knowledge_tables()
    rows = list(tables.descriptive_style_stats.rows)
    rows[0] = rows[0].model_copy(update={"details": {"p10": invalid}})
    with pytest.raises(ValueError):
        b.format_360_benchmark_prompt_block(knowledge_tables=_tables_with(rows, tables))


def test_summary_and_prompt_cannot_duplicate_or_share_rows():
    current = {"a": {"x": [0, 1, "NA", None]}, "b": {"x": [2]}}
    response = b.compute_stratified_metrics(current)
    row = response["summary"][0]
    assert row["effective_cohort"] == "all" and row["denominator_n"] == 3
    assert row["median"] == 1 and row["fallback_reason"] is None
    assert response["prompt"][0] == row
    row.clear()
    assert response["prompt"][0]["median"] == 1
    reverse = b.compute_stratified_metrics(dict(reversed(current.items())))
    assert response["prompt"][0]["source_sha256"] == reverse["summary"][0]["source_sha256"]
    for order in ({"cohort_order": ["a", "a"]}, {"metric_order": ["x", "x"]}):
        with pytest.raises(ValueError, match="Duplicate"):
            b.compute_stratified_metrics(current, **order)
    with pytest.raises(ValueError):
        b.compute_stratified_metrics({"all": {"x": [1]}})


def test_warm_reaudit_cannot_survive_file_loss(monkeypatch, tmp_path):
    warm = b.get_reusable_writing_standard()
    assert warm["corpus_binding"]["intro_words_median_live"] == 680
    monkeypatch.setattr(b, "files", lambda package: tmp_path)
    prompt = b.format_360_benchmark_prompt_block()
    assert "LEGACY_V12_ARCHIVE" in prompt and "v14.0-live" not in prompt
    assert warm["corpus_binding"]["corpus_sha256"][:12] not in prompt
    fallback = b.get_reusable_writing_standard()
    assert fallback["corpus_binding"]["intro_words_median_live"] is None
    assert fallback["corpus_binding"]["fallback_reason"]
    assert fallback["intro_architecture_standard"]["intro_total_words"]["median"] == 657.5
    assert not any("live" in law["source"] for law in fallback["core_laws"])
    assert "v14 live" not in json.dumps(fallback["craft_codex_12d"])
    assert "v14 live" not in json.dumps(b.CRAFT_CODEX_12D)
    with pytest.raises(ValueError, match="live evidence"):
        b.render_handbook_en(b.load_empirical_benchmarks())
    for row in b._live_v14_discriminative_power(warm["discriminative_power"]).values():
        assert "live" not in row["source"] and row["fallback_reason"]
        assert row["source_sha256"] == fallback["corpus_binding"]["source_sha256"]


@pytest.mark.parametrize("eol", [b"\n", b"\r\n"])
def test_normalized_catalog_pins_are_portable_but_detect_tampering(tmp_path, monkeypatch, eol):
    data = Path(b.__file__).parent / "data"
    snapshot = json.loads((data / "best_paper_empirical_laws.json").read_bytes())
    pins = snapshot["provenance"]["catalog_sha256"]
    canonical = {}
    for name in pins:
        lf = (data / f"{name}.json").read_bytes().replace(b"\r\n", b"\n")
        canonical[name] = hashlib.sha256(lf).hexdigest()
        (tmp_path / f"{name}.json").write_bytes(lf.replace(b"\n", eol))
    prov = {"catalog_sha256": pins}
    b._verify_catalogs(tmp_path, prov)
    assert prov["canonical_catalog_sha256"] == canonical
    assert prov["pinned_catalog_sha256"] == pins
    path = tmp_path / "exemplars_v4.json"
    valid = path.read_bytes()
    path.write_bytes(valid + b" ")
    with pytest.raises(ValueError, match="mismatch"):
        b._verify_catalogs(tmp_path, {"catalog_sha256": pins})
    path.write_bytes(valid)
    pytest.importorskip("fitz")
    from scripts import measure_best_paper_laws as measure

    monkeypatch.setattr(measure, "DATA", tmp_path)
    assert measure.catalogs() and measure.verified_batch()
    path.write_bytes(valid + b" ")
    with pytest.raises(ValueError, match="Unreviewed catalog"):
        measure.catalogs()
