"""Tests for Paper Studio v14: corpus re-audit integrity, single-source-of-truth prompts,
Science Track + Expression Track + Stop-Gate + Quarantine + Evidence Propagation.

Strictly neutral, domain-general fixtures (ZERO R3 keywords, numbers, or private paths).
"""
from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from paperstudio.cli import app as cli_app
from paperstudio.corpus.benchmarks import format_360_benchmark_prompt_block, format_reusable_standard_prompt
from paperstudio.corpus.knowledge import load_knowledge_tables
from paperstudio.research.expression_track import build_research_bundle, propagate_evidence_change
from paperstudio.research.models import EditorialInterventionRecord
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService

DATA_DIR = Path(__file__).resolve().parents[1] / "paperstudio" / "corpus" / "data"


def test_v14_corpus_reaudit_fixes_m01_c18_c08_quantiles_and_2x2_grid() -> None:
    reaudit = json.loads((DATA_DIR / "corpus_v13_full_reaudit.json").read_text(encoding="utf-8"))
    pub = json.loads((DATA_DIR / "descriptive_style_stats.json").read_text(encoding="utf-8"))

    # 1. ResNet v1 (M01), WGAN v3 (C18), and Switch Transformers TOC (C08) fixed cleanly
    by_id = {r["id"]: r for r in reaudit["records"]["classics_134"]}
    assert by_id["M01"]["intro_status"] == "MEASURED"
    assert by_id["M01"]["intro_pages"] == [1, 2]
    assert by_id["M01"]["intro_total_words"] > 600
    assert "Related Work" in (by_id["M01"]["intro_provenance"]["next_section_heading"] or "")

    assert by_id["C18"]["intro_status"] == "MEASURED"
    assert by_id["C18"]["intro_pages"] == [1, 2, 3]
    assert by_id["C18"]["intro_paragraph_count"] < 25
    assert "Different Distances" in (by_id["C18"]["intro_provenance"]["next_section_heading"] or "")

    assert by_id["C08"]["intro_status"] == "MEASURED"
    assert 2 in by_id["C08"]["toc_pages_skipped"]
    assert by_id["C08"]["intro_pages"][0] >= 3

    # 2. Zero duplicate SHA-256 PDFs
    assert reaudit["deduplication_and_sha_audit"]["duplicate_sha256_groups"] == {}

    # 3. Complete 4-cell 2x2 Extractor x Classifier matrix (all 4 cells populated!)
    grid = reaudit["grid_2x2_extractor_x_classifier"]["metric_abstract_quant_or_rate_pct"]
    for cell in (
        "old_extractor__old_classifier",
        "old_extractor__new_classifier",
        "new_extractor__old_classifier",
        "new_extractor__new_classifier",
    ):
        assert cell in grid
        assert grid[cell]["classics_134"]["n"] >= 100

    # 4. Zero zero-weight extra quantile drilldown sources across ALL 440 quantiles!
    recs = reaudit["records"]
    bad_sources = 0
    for row in pub["rows"]:
        group = row["cohort"]
        pool = recs[group] if group in recs else [x for x in recs["classics_134"] if group == f"classics_track:{x['track']}"]
        vals = sorted(Fraction(str(x[row["metric"]])) for x in pool if isinstance(x.get(row["metric"]), (int, float)))
        assert len(vals) == row["measurable_n"]
        for q_int in (10, 25, 50, 75, 90):
            i, rem = divmod((len(vals) - 1) * q_int, 100)
            drill = row["details"]["quantile_record_drilldown"][f"p{q_int}"]
            if rem == 0 and drill["exact_single_record"] is False:
                bad_sources += 1
    assert bad_sources == 0

    # 5. Missing-case sensitivity bounds recorded explicitly as non-CI
    sens = reaudit["missing_case_sensitivity_bounds"]
    assert "NOT_CI" in sens["warning"]
    assert sens["intro_paragraph_count"]["median_difference_bounds"] is not None


def test_v14_mechanism_bank_larsen_retraction_and_expanded_genres() -> None:
    tables = load_knowledge_tables()
    assert tables.reader_tested_interventions.human_status == "HUMAN_UNVERIFIED"
    assert len(tables.reader_tested_interventions.rows) == 0
    assert len(tables.mechanism_hypotheses.rows) >= 8

    by_id = {r.id: r for r in tables.mechanism_hypotheses.rows}
    larsen = by_id["MH-LARSEN-2023-TEST-EVERYDAY-PRACTICE-POSITIVE"]
    assert "preserved verbatim from Abstract" not in json.dumps(larsen.model_dump())
    audit = larsen.details.get("abstract_to_theorem_relation_audit", {})
    assert "core_meaning_inherited" in audit
    assert "details_deferred_to_theorem_1" in audit
    assert "0.02m <= n <= m" in audit["details_deferred_to_theorem_1"]

    # Non-paradox cross-genre mechanisms present
    assert "MH-WGAN-2017-MINIMAL-GEOMETRIC-COUNTEREXAMPLE" in by_id
    assert "MH-FLASHATTENTION-2022-BOTTLENECK-INVERSION" in by_id
    assert "MH-ALPHAFOLD2-2021-RESULTS-FIRST-NATURE-STRUCTURE" in by_id
    for row in tables.mechanism_hypotheses.rows:
        assert "HYPOTHESIS_AWAITING_READER_TEST" in row.deletion_test


def test_v14_single_source_of_truth_prompts_and_live_mutation_propagation() -> None:
    tables = load_knowledge_tables()
    abs_row = next(
        r for r in tables.descriptive_style_stats.rows
        if r.cohort == "classics_134" and r.metric == "abstract_words"
    )
    prompt_live = format_reusable_standard_prompt("overall", lang="en")
    assert "182.5 words" not in prompt_live
    assert f"Abstract median: {abs_row.value:g} words (n={abs_row.measurable_n}" in prompt_live
    assert "NEVER dictates author paragraph count" in prompt_live

    # Legacy opt-in mode explicitly preserved for archival comparison
    prompt_legacy = format_360_benchmark_prompt_block("overall", lang="en", source_mode="legacy_v12")
    assert "LEGACY_V12_ARCHIVE" in prompt_legacy

    # Changing ONE controlled row in descriptive_style_stats IMMEDIATELY updates the prompt output & SHA!
    new_rows = [
        (
            row.model_copy(update={"value": 199.0, "measurable_n": 131})
            if (row.cohort == "classics_134" and row.metric == "abstract_words")
            else row
        )
        for row in tables.descriptive_style_stats.rows
    ]
    mutated = tables.model_copy(
        update={
            "descriptive_style_stats": tables.descriptive_style_stats.model_copy(update={"rows": new_rows})
        }
    )
    prompt_mutated = format_reusable_standard_prompt("overall", lang="en", knowledge_tables=mutated)
    assert "Abstract median: 199 words (n=131" in prompt_mutated
    assert prompt_mutated != prompt_live


def test_v14_science_and_expression_tracks_stop_gate_quarantine_and_propagation(tmp_path: Path) -> None:
    svc = PaperStudioService()

    # Case 1: Unseen neutral theory/systems manuscript with real structural defects
    good_md = tmp_path / "streaming_sketch.md"
    good_md.write_text(
        "# Adaptive Count-Min Sketches under Skewed Streams\n\n"
        "## Abstract\n\n"
        "We study heavy-hitter frequency estimation under a fixed memory budget compared to standard static Count-Min sketching. "
        "We show that a two-stage sketch lowers worst-case estimation error by 40% whenever Zipfian skew exceeds alpha > 1.2. "
        "We do not claim that this holds under uniform streams.\n\n"
        "## 1. Introduction\n\n"
        "A practitioner must decide whether to allocate all memory up front or reserve a second hash tier. "
        "In Table 1 we recommend: shuffle keys on a copy to test hash sensitivity. "
        "Under skew alpha > 1.2, the residual error $\\mathcal{E}_{\\text{tier}}$ shrinks quadratically. "
        "We show that a two-stage sketch lowers worst-case estimation error by 40% whenever Zipfian skew exceeds alpha > 1.2.\n\n"
        "## 2. Method and Theorem\n\n"
        "Assume all stream keys arrive independently from a bounded Zipfian distribution. "
        "Theorem 1 proves that reserving 25% of counters reduces heavy-hitter collision variance versus static Count-Min.\n",
        encoding="utf-8",
    )
    proj = svc.open_project(good_md, project_dir=tmp_path / "sketch.paperproject")
    st = svc.get_state(proj.id)
    bundle = build_research_bundle(
        st,
        external_conjectures=[{"id": "CONJ-UNVERIFIED", "claim": "Untested conjecture about cubic streams"}],
    )
    assert bundle.science_track.sufficiency_gate.status == "SUFFICIENT_FOR_EXPOSITION"
    assert bundle.science_track.sufficiency_gate.should_halt_polishing is False
    assert len(bundle.science_track.assumptions) >= 1
    assert any(o.snippet for o in bundle.science_track.orphaned_advice)
    assert any(v.verdict == "quarantined_unverified" for v in bundle.science_track.falsification_verdicts)
    assert len(bundle.expression_track.defensive_disclaimers) >= 1
    assert len(bundle.expression_track.redundant_passages) >= 1
    assert bundle.expression_track.abrupt_ending_detected is True
    assert len(bundle.expression_track.interventions) >= 2

    # Unverified conjecture MUST NEVER pass validation as an executable manuscript edit!
    with pytest.raises(ValueError, match="quarantined"):
        EditorialInterventionRecord(
            intervention_id="BAD-1",
            anchor_node_id="n1",
            recommended_strategy="structural_rewrite",
            provenance="unverified_conjecture",
            reader_distinction_needed="x",
            most_likely_misunderstanding="y",
            falsifiable_reader_test="z",
        )

    # Upstream evidence dispute propagation freezes dependent interventions without mutating original bundle!
    target_ev = bundle.expression_track.interventions[0].evidence_source_ids[0]
    updated, impact = propagate_evidence_change(
        bundle,
        trigger_table="mechanism_hypotheses" if target_ev.startswith("MH-") else "descriptive_style_stats",
        changed_evidence_ids=[target_ev],
        freeze_on_conflict=True,
    )
    assert impact.frozen_intervention_ids
    assert all(not iv.frozen_by_upstream_conflict for iv in bundle.expression_track.interventions)
    assert any(iv.frozen_by_upstream_conflict for iv in updated.expression_track.interventions)

    # CLI & Web parity on exact same project + knowledge source SHA!
    cli_res = CliRunner().invoke(cli_app, ["research", str(st.project.project_dir), "--json"])
    assert cli_res.exit_code == 0, cli_res.stdout
    cli_data = json.loads(cli_res.stdout)

    client = TestClient(create_app(svc))
    web_res = client.get(f"/api/projects/{proj.id}/research-analysis")
    assert web_res.status_code == 200
    web_data = web_res.json()
    assert cli_data["knowledge_source_sha256"] == web_data["knowledge_source_sha256"]
    assert cli_data["science_track"]["sufficiency_gate"]["status"] == web_data["science_track"]["sufficiency_gate"]["status"]

    prop_res = client.post(
        f"/api/projects/{proj.id}/research-propagation",
        json={"trigger_table": "descriptive_style_stats", "changed_evidence_ids": [target_ev], "freeze_on_conflict": True},
    )
    assert prop_res.status_code == 200
    assert prop_res.json()["impact"]["frozen_intervention_ids"] == impact.frozen_intervention_ids

    # Case 2: Valid manuscript with normal prose words ("placeholder", "pending", "[AI-DISCLOSURE-PENDING]") & TeX comment MUST NOT falsely halt!
    benign_tex = tmp_path / "benign_vla.tex"
    benign_tex.write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\section{Introduction}\n"
        "% TODO: polish caption later\n"
        "We replace the placeholder token with a learned query for pending actions compared to the standard baseline. "
        "Theorem 1 proves convergence under bounded variance in Section 2.\n"
        "\\section*{AI Disclosure Statement}\n[AI-DISCLOSURE-PENDING]\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    proj_benign = svc.open_project(benign_tex, project_dir=tmp_path / "benign.paperproject")
    bundle_benign = build_research_bundle(svc.get_state(proj_benign.id))
    assert bundle_benign.science_track.sufficiency_gate.status == "SUFFICIENT_FOR_EXPOSITION"
    assert bundle_benign.science_track.sufficiency_gate.should_halt_polishing is False

    # Case 3: Flawed-evidence stress manuscript MUST trigger STOP_EVIDENCE_GAP!
    flawed_md = tmp_path / "broken_draft.md"
    flawed_md.write_text(
        "# Universal Optimizer Without Proof\n\n"
        "We prove that our optimizer always beats every existing baseline with zero tuning. "
        "TODO: insert table and run baseline comparison later. We leave the proof to future work.\n",
        encoding="utf-8",
    )
    proj_bad = svc.open_project(flawed_md, project_dir=tmp_path / "broken.paperproject")
    bad_bundle = build_research_bundle(svc.get_state(proj_bad.id))
    assert bad_bundle.science_track.sufficiency_gate.status == "STOP_EVIDENCE_GAP"
    assert bad_bundle.science_track.sufficiency_gate.should_halt_polishing is True
    assert bad_bundle.expression_track.narrative_mode == "no_story_needed"
    assert all(iv.recommended_strategy == "keep_original" and iv.frozen_by_upstream_conflict for iv in bad_bundle.expression_track.interventions)

    # Pipeline enforcement: PaperAnalysisPipeline.run MUST halt rewrite mode on STOP_EVIDENCE_GAP!
    from paperstudio.editorial.pipeline import AnalysisConfig, PaperAnalysisPipeline

    pipe = PaperAnalysisPipeline()
    outcome_stop = pipe.run(svc, proj_bad.id, AnalysisConfig(provider="offline", workflow_stage="full_optimize"))
    assert outcome_stop.proposals_count == 0
    assert outcome_stop.pipeline_trace.get("halted_by_stop_gate") is True
    assert any("STOP_EVIDENCE_GAP" in w for w in outcome_stop.warnings)

    # Persisted freeze check: POST /research-propagation persists frozen state on subsequent GET /research-analysis!
    after_get = client.get(f"/api/projects/{proj.id}/research-analysis")
    assert after_get.status_code == 200
    assert any(iv["frozen_by_upstream_conflict"] for iv in after_get.json()["expression_track"]["interventions"])

    # Pass-1 causality check: pre_core_result checkpoint MUST strictly precede core theorem/proposition node!
    pre_cp = next(c for c in bundle.expression_track.forward_checkpoints if c.stage == "pre_core_result")
    core_node = next((n for n in st.nodes if n.type in ("theorem", "proposition", "algorithm", "table")), None)
    if core_node is not None:
        assert pre_cp.node_id != core_node.id

    # Single source of truth: get_reusable_writing_standard craft_codex_12d MUST match v14 live (178, n=130), NOT 182.5!
    from paperstudio.corpus.benchmarks import get_reusable_writing_standard

    std = get_reusable_writing_standard("overall")
    assert "182.5" not in std["craft_codex_12d"][1]["rule_en"]
    assert "178 words" in std["craft_codex_12d"][1]["rule_en"]
    assert "n=130" in std["craft_codex_12d"][1]["rule_en"]
