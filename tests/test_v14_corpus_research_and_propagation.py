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
        "Table 1: Skew sensitivity comparison (static Count-Min vs two-stage sketch, fixed memory budget).\n\n"
        "| Method | Skew alpha=1.5 Error | Memory |\n"
        "| --- | --- | --- |\n"
        "| Static Count-Min | 0.25 | 100 KB |\n"
        "| Two-Stage Sketch | 0.15 | 100 KB |\n\n"
        "## 2. Method and Theorem\n\n"
        "Assume all stream keys arrive independently from a bounded Zipfian distribution.\n\n"
        "### Proof of Theorem 1\n\n"
        "Proof. Partitioning heavy keys into the top tier isolates head collisions; applying Markov's inequality yields the 25% variance reduction. QED.\n\n"
        "It should be noted that Theorem 1 proves that reserving 25% of counters reduces heavy-hitter collision variance versus static Count-Min in order to achieve tighter error bounds.\n",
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
        "\\section{Convergence Analysis}\n"
        "\\begin{proof}Standard telescoping yields bounded variance.\\end{proof}\n"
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

    # Pass-1 causality check: real core theorem at idx > 0 AND table at idx == 0 (NEVER peeks!)
    tex_core = tmp_path / "core_causal.tex"
    tex_core.write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\title{Causal Test Paper}\n"
        "\\begin{abstract}We study adaptive allocation compared against a non-adaptive baseline.\\end{abstract}\n"
        "\\section{Introduction}\nLet $B_{\\text{pre}} := 10$ denote the pilot budget.\n"
        "\\begin{theorem}For $R_{\\text{core}} := B_{\\text{pre}}^{-3/2}$, the bound holds.\\end{theorem}\n"
        "\\section{Discussion}\nSee Appendix for details.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    proj_core = svc.open_project(tex_core, project_dir=tmp_path / "core_causal.paperproject")
    st_core = svc.get_state(proj_core.id)
    core_node = next(n for n in st_core.nodes if n.type in ("theorem", "proposition", "algorithm", "table"))
    bundle_core = build_research_bundle(st_core)
    pre_cp = next(c for c in bundle_core.expression_track.forward_checkpoints if c.stage == "pre_core_result")
    assert pre_cp.node_id is not None and pre_cp.node_id != core_node.id
    assert "R_{\\text{core}}" not in pre_cp.defined_symbols_so_far
    assert "B_{\\text{pre}}^{-3/2}" not in pre_cp.inferable_now

    # Table-at-index-0 causality check: pre_core_result MUST NOT read nodes[0]!
    table_first_md = tmp_path / "table_first.md"
    table_first_md.write_text(
        "| Method | Score |\n|---|---|\n| SecretResult99 | 99.9 |\n\n# Discussion\nCompared against baseline.\n",
        encoding="utf-8",
    )
    proj_tbl = svc.open_project(table_first_md, project_dir=tmp_path / "table_first.paperproject")
    st_tbl = svc.get_state(proj_tbl.id)
    assert st_tbl.nodes[0].type == "table"
    bundle_tbl = build_research_bundle(st_tbl)
    pre_tbl = next(c for c in bundle_tbl.expression_track.forward_checkpoints if c.stage == "pre_core_result")
    assert pre_tbl.node_id is None
    assert "SecretResult99" not in pre_tbl.inferable_now

    # Markdown `%` percentage MUST NOT swallow trailing TODO markers!
    md_pct = tmp_path / "pct_todo.md"
    md_pct.write_text(
        "# Draft\nAccuracy improved by 35% over baseline; TODO: insert table before submission.\n",
        encoding="utf-8",
    )
    proj_pct = svc.open_project(md_pct, project_dir=tmp_path / "pct_todo.paperproject")
    gate_pct = build_research_bundle(svc.get_state(proj_pct.id)).science_track.sufficiency_gate
    assert gate_pct.status == "STOP_EVIDENCE_GAP" and gate_pct.should_halt_polishing is True

    # Native proposal ingestion MUST be refused on STOP_EVIDENCE_GAP!
    st_bad = svc.get_state(proj_bad.id)
    bad_node = st_bad.nodes[-1]
    with pytest.raises(ValueError, match="STOP_EVIDENCE_GAP"):
        pipe.ingest_native_proposals(
            svc,
            proj_bad.id,
            {
                "manuscript_sha256": svc.manuscript_sha256(proj_bad.id) if hasattr(svc, "manuscript_sha256") else __import__("paperstudio.editorial.pipeline", fromlist=["manuscript_sha256"]).manuscript_sha256(st_bad),
                "proposals": [
                    {
                        "id_hint": "NAT-1",
                        "node_id": bad_node.id,
                        "kind": "replace",
                        "category": "prose_clarity",
                        "issue_dimension": "prose_clarity",
                        "severity": "medium",
                        "title": "Polish broken draft",
                        "target_quote": bad_node.text[:40],
                        "revised_text": "Polished text hiding missing proof.",
                        "why_hard_to_read": "test",
                        "how_revised": "test",
                    }
                ],
            },
        )

    # Export preflight MUST return can_export_verified=False on STOP_EVIDENCE_GAP even with a passing Gate-3 fixture!
    preflight_bad = svc.get_export_preflight(
        proj_bad.id,
        export_kind="verified",
        gate3_report={"status": "PASS", "scores": {}, "verdict": "PASS"},
    )
    assert preflight_bad["can_export_verified"] is False
    assert any(r["code"] == "stop_evidence_gap" for r in preflight_bad["blocking_reasons"])

    # Cumulative POST /research-propagation A then B MUST keep BOTH A and B frozen in POST response AND GET!
    distinct_ivs: list[tuple[str, str]] = []
    seen_ev: set[str] = set()
    for iv in bundle.expression_track.interventions:
        ev_id = iv.evidence_source_ids[0]
        if ev_id not in seen_ev:
            seen_ev.add(ev_id)
            distinct_ivs.append((iv.intervention_id, ev_id))
        if len(distinct_ivs) == 2:
            break
    assert len(distinct_ivs) == 2
    client.post(f"/api/projects/{proj.id}/research-propagation", json={"clear": True})
    r_a = client.post(
        f"/api/projects/{proj.id}/research-propagation",
        json={"trigger_table": "manuscript_self_audit", "changed_evidence_ids": [distinct_ivs[0][1]], "freeze_on_conflict": True},
    )
    assert r_a.status_code == 200
    r_b = client.post(
        f"/api/projects/{proj.id}/research-propagation",
        json={"trigger_table": "manuscript_self_audit", "changed_evidence_ids": [distinct_ivs[1][1]], "freeze_on_conflict": True},
    )
    assert r_b.status_code == 200
    post_frozen = sorted(iv["intervention_id"] for iv in r_b.json()["bundle"]["expression_track"]["interventions"] if iv["frozen_by_upstream_conflict"])
    get_frozen = sorted(iv["intervention_id"] for iv in client.get(f"/api/projects/{proj.id}/research-analysis").json()["expression_track"]["interventions"] if iv["frozen_by_upstream_conflict"])
    assert post_frozen == get_frozen
    assert {distinct_ivs[0][0], distinct_ivs[1][0]} <= set(post_frozen)

    # Frozen anchor enforcement in pipeline.run() AND custom-edit bypass prevention in service.py!
    end_iv = next(iv for iv in bundle.expression_track.interventions if iv.intervention_id == "INT-END-01")
    assert end_iv.anchor_node_id
    client.post(
        f"/api/projects/{proj.id}/research-propagation",
        json={"trigger_table": "manuscript_self_audit", "changed_evidence_ids": list(end_iv.evidence_source_ids), "freeze_on_conflict": True},
    )
    pipe.run(svc, proj.id, AnalysisConfig(provider="offline", workflow_stage="full_optimize"))
    st_after_run = svc.get_state(proj.id)
    frozen_targets = {end_iv.anchor_node_id, *end_iv.downstream_ripple_node_ids}
    frozen_anchor_props = [
        prop for prop in st_after_run.proposals
        if any(anc.node_id in frozen_targets for anc in prop.source_anchors)
    ]
    assert len(frozen_anchor_props) >= 1, "Expected at least one deterministic proposal on INT-END-01 frozen anchor"
    for prop in frozen_anchor_props:
        assert prop.kind in ("keep", "scientific_gap") and not prop.suggested_ops

    # Exact Codex Round-3 & Round-4 reproductions with REAL candidate-bound PASSING Gate-3 report:
    # (a) HTTP POST /edit turns `keep` on frozen anchor into `custom` replacing phrase -> Gate 3 PASS -> STILL blocked solely by upstream_evidence_frozen!
    target_keep = frozen_anchor_props[0]
    edit_res = client.post(
        f"/api/projects/{proj.id}/proposals/{target_keep.id}/edit",
        json={"new_text": "Note that"},
    )
    assert edit_res.status_code == 200
    st_edited = svc.get_state(proj.id)
    base_assess = svc.assess_candidate(proj.id)
    passing_gate3 = {
        "candidate_hash": base_assess.candidate_hash,
        "project_revision_id": st_edited.project_revision_id,
        "by_proposal_id": {target_keep.id: {"scientific_fidelity_pass": True}},
    }
    pre_frozen = svc.get_export_preflight(proj.id, export_kind="verified", gate3_report=passing_gate3)
    assert pre_frozen["effective_edit_count"] >= 1
    assert pre_frozen["gate3_fail_count"] == 0 and pre_frozen["gate3_stale_count"] == 0 and pre_frozen["gate3_unscored_count"] == 0
    assert not pre_frozen["missing_evidence"]
    assert pre_frozen["can_export_verified"] is False
    assert "upstream_evidence_frozen" in [r["code"] for r in pre_frozen["blocking_reasons"]]
    with pytest.raises(ValueError, match="upstream_evidence_frozen"):
        svc.certify_release(proj.id, gate3_report=passing_gate3)

    # (b) Baseline-clean manuscript with ZERO other blockers: verify BOTH
    #     (i) HTTP POST /edit on frozen `keep` ("in order to" -> "to") AND
    #     (ii) spoofed-node_id physical-span custom_ops targeting frozen INT-END-01
    #     fail SOLELY because of `upstream_evidence_frozen` (and succeed when unfrozen!).
    clean_md = tmp_path / "clean_freeze_gate.md"
    clean_md.write_text(
        "# Clean Adaptive Sketch\n\n"
        "## Abstract\n\n"
        "We compare a two-stage sketch against static Count-Min sketching.\n\n"
        "## 1. Introduction\n\n"
        "The practitioner chooses between static allocation and two-stage refinement.\n\n"
        "## 2. Method\n\n"
        "Theorem 1 establishes variance reduction in order to tighten the bound.\n",
        encoding="utf-8",
    )
    proj_cl = svc.open_project(clean_md, project_dir=tmp_path / "clean_freeze.paperproject")
    st_cl0 = svc.get_state(proj_cl.id)
    cl_bundle = build_research_bundle(st_cl0)
    cl_end_iv = next(iv for iv in cl_bundle.expression_track.interventions if iv.intervention_id == "INT-END-01")
    cl_end_node = next(n for n in st_cl0.nodes if n.id == cl_end_iv.anchor_node_id)
    cl_other_node = next(n for n in st_cl0.nodes if n.id != cl_end_node.id and not n.read_only and len(n.text.strip()) >= 20)
    # Freeze INT-END-01 on clean_md
    client.post(
        f"/api/projects/{proj_cl.id}/research-propagation",
        json={"trigger_table": "manuscript_self_audit", "changed_evidence_ids": list(cl_end_iv.evidence_source_ids), "freeze_on_conflict": True},
    )
    # Add one `keep` proposal on frozen INT-END-01 and one unfrozen proposal on cl_other_node
    from paperstudio.models import PatchOp, Proposal

    phrase = "in order to"
    idx_ph = cl_end_node.text.index(phrase)
    end_anc = svc.make_anchor(proj_cl.id, cl_end_node.id, idx_ph, idx_ph + len(phrase))
    other_anc = svc.make_anchor(proj_cl.id, cl_other_node.id, 0, min(15, len(cl_other_node.text)))
    p_keep = Proposal(
        kind="keep",
        category="prose_clarity",
        issue_dimension="prose_clarity",
        severity="low",
        title="Frozen keep",
        why_hard_to_read="frozen",
        how_revised="keep",
        source_anchors=[end_anc],
        suggested_ops=[],
    )
    p_other = Proposal(
        kind="replace",
        category="prose_clarity",
        issue_dimension="prose_clarity",
        severity="low",
        title="Unfrozen edit",
        why_hard_to_read="clarity",
        how_revised="tighten",
        source_anchors=[other_anc],
        suggested_ops=[PatchOp(op="replace", anchor=other_anc, new_text=cl_other_node.text[:15])],
    )
    st_cl1 = svc.add_proposals(proj_cl.id, [p_keep, p_other], replace=True, expected_version=st_cl0.project.version)
    kp_id, oth_id = st_cl1.proposals[0].id, st_cl1.proposals[1].id

    # (b-i) HTTP POST /edit turns `keep` on frozen INT-END-01 into `custom` replacing "in order to" -> "to"
    r_ed = client.post(f"/api/projects/{proj_cl.id}/proposals/{kp_id}/edit", json={"new_text": "to"})
    assert r_ed.status_code == 200
    st_b1 = svc.get_state(proj_cl.id)
    a_b1 = svc.assess_candidate(proj_cl.id)
    g3_b1 = {"candidate_hash": a_b1.candidate_hash, "project_revision_id": st_b1.project_revision_id, "by_proposal_id": {kp_id: {"scientific_fidelity_pass": True}}}
    pf_b1 = svc.get_export_preflight(proj_cl.id, export_kind="verified", gate3_report=g3_b1)
    assert pf_b1["effective_edit_count"] == 1
    assert pf_b1["gate3_fail_count"] == 0 and pf_b1["gate3_unscored_count"] == 0 and not pf_b1["missing_evidence"]
    assert pf_b1["can_export_verified"] is False
    assert [r["code"] for r in pf_b1["blocking_reasons"]] == ["upstream_evidence_frozen"]
    with pytest.raises(ValueError, match="upstream_evidence_frozen"):
        svc.certify_release(proj_cl.id, gate3_report=g3_b1)

    # (b-ii) Spoofed-node_id physical-span attack on unfrozen proposal targeting frozen INT-END-01's exact bytes!
    svc.reset_proposal(proj_cl.id, kp_id)
    spoof_anc = end_anc.model_copy(update={"node_id": cl_other_node.id})
    svc.edit_proposal(
        proj_cl.id,
        oth_id,
        custom_ops=[{"op": "replace", "anchor": spoof_anc.model_dump(mode="json"), "new_text": "to"}],
    )
    st_b2 = svc.get_state(proj_cl.id)
    a_b2 = svc.assess_candidate(proj_cl.id)
    g3_b2 = {"candidate_hash": a_b2.candidate_hash, "project_revision_id": st_b2.project_revision_id, "by_proposal_id": {oth_id: {"scientific_fidelity_pass": True}}}
    pf_b2 = svc.get_export_preflight(proj_cl.id, export_kind="verified", gate3_report=g3_b2)
    assert pf_b2["effective_edit_count"] == 1
    assert pf_b2["gate3_fail_count"] == 0 and pf_b2["gate3_unscored_count"] == 0 and not pf_b2["missing_evidence"]
    assert pf_b2["can_export_verified"] is False
    assert [r["code"] for r in pf_b2["blocking_reasons"]] == ["upstream_evidence_frozen"]
    with pytest.raises(ValueError, match="upstream_evidence_frozen"):
        svc.certify_release(proj_cl.id, gate3_report=g3_b2)

    # Verify same edit SUCCEEDS once freeze is cleared (proving freeze was the SOLE gate!)
    client.post(f"/api/projects/{proj_cl.id}/research-propagation", json={"clear": True})
    cert_ok = svc.certify_release(proj_cl.id, gate3_report=g3_b2)
    assert cert_ok.candidate_hash == a_b2.candidate_hash

    end_node = next(n for n in st_after_run.nodes if n.id == end_iv.anchor_node_id)
    non_frozen_node = next(n for n in st_after_run.nodes if n.id not in frozen_targets and not n.read_only and len(n.text.strip()) >= 40)

    # Also verify native `replace`, `move` (frozen destination), and `merge` (frozen secondary) targeting the frozen anchor are all rejected!
    ms_sha = __import__("paperstudio.editorial.pipeline", fromlist=["manuscript_sha256"]).manuscript_sha256(st_after_run)
    for bad_prop in (
        {
            "id_hint": "NAT-FROZEN-REPLACE",
            "node_id": end_node.id,
            "kind": "replace",
            "category": "prose_clarity",
            "issue_dimension": "prose_clarity",
            "severity": "medium",
            "title": "Touch frozen anchor",
            "target_quote": end_node.text[:40],
            "revised_text": "Should be blocked by upstream freeze.",
            "why_hard_to_read": "test",
            "how_revised": "test",
        },
        {
            "id_hint": "NAT-FROZEN-MOVE-DST",
            "node_id": non_frozen_node.id,
            "kind": "move",
            "move_target_node_id": end_node.id,
            "category": "coherence_flow",
            "issue_dimension": "coherence_flow",
            "severity": "medium",
            "title": "Move into frozen destination",
            "target_quote": non_frozen_node.text[:40],
            "revised_text": non_frozen_node.text[:40],
            "why_hard_to_read": "test",
            "how_revised": "test",
        },
        {
            "id_hint": "NAT-FROZEN-MERGE-SEC",
            "node_id": non_frozen_node.id,
            "kind": "merge",
            "secondary_node_ids": [end_node.id],
            "category": "coherence_flow",
            "issue_dimension": "coherence_flow",
            "severity": "medium",
            "title": "Merge with frozen secondary",
            "target_quote": non_frozen_node.text[:40],
            "revised_text": "Merged text absorbing frozen anchor.",
            "why_hard_to_read": "test",
            "how_revised": "test",
        },
    ):
        with pytest.raises(ValueError, match="Blocked by upstream evidence freeze"):
            pipe.ingest_native_proposals(svc, proj.id, {"manuscript_sha256": ms_sha, "proposals": [bad_prop]})

    # Single source of truth: standard --json & handbooks MUST agree 100% including ALL alias keys (ZERO 182.5 / 657.50 / 40.5 / 40.0 split truth!)
    from paperstudio.corpus.benchmarks import get_reusable_writing_standard

    std = get_reusable_writing_standard("overall")
    assert "182.5" not in std["craft_codex_12d"][1]["rule_en"]
    assert "178 words" in std["craft_codex_12d"][1]["rule_en"]
    assert "n=130" in std["craft_codex_12d"][1]["rule_en"]
    assert std["craft_laws"]["abstract_words"]["median"] == 178.0
    assert std["craft_laws"]["abstract_words"]["n"] == 130
    assert std["craft_laws"]["intro_total_words"]["median"] == 680.0
    assert std["craft_laws"]["intro_total_words"]["n"] == 117
    assert std["intro_architecture_standard"]["intro_paragraph_count"]["median"] == 8.0
    assert "680.00 词（n=117" in std["core_laws"][2]["headline_stat"]
    assert "657.50" not in std["core_laws"][2]["headline_stat"]
    cap_dp = std["discriminative_power"]["caption_words_median"]
    assert cap_dp["classic_median"] == cap_dp["classics_median"] == 48.0
    assert cap_dp["control_median"] == cap_dp["controls_median"] == 27.5
    assert std["visual_layout_standard"]["caption_words_median"]["median"] == 48.0
    for dp_k in ("tension_per_1k_words", "short_punch_sentence_pct"):
        row_dp = std["discriminative_power"][dp_k]
        assert row_dp["classic_median"] == row_dp["classics_median"]
        assert row_dp["control_median"] == row_dp["controls_median"]

    # Packaged resources handbooks MUST stay byte-identical to root handbooks and contain ZERO 40.5 / 182.5!
    repo_root = Path(__file__).resolve().parents[1]
    hb_zh = (repo_root / "BEST_PAPER_WRITING_STANDARD.zh-CN.md").read_text(encoding="utf-8")
    hb_en = (repo_root / "BEST_PAPER_WRITING_STANDARD.md").read_text(encoding="utf-8")
    assert hb_zh == (repo_root / "paperstudio/resources/BEST_PAPER_WRITING_STANDARD.zh-CN.md").read_text(encoding="utf-8")
    assert hb_en == (repo_root / "paperstudio/resources/BEST_PAPER_WRITING_STANDARD.md").read_text(encoding="utf-8")
    assert "| `caption_words_median` | 48 |" in hb_en
    assert "| `caption_words_median` | 48 |" in hb_zh
    assert "| `caption_words_median` | 40.5 |" not in hb_en
    assert "| `caption_words_median` | 40.5 |" not in hb_zh
