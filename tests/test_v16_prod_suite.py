"""Paper Studio v16 — Comprehensive Research & Product Verification Suite.

Covers all Antigravity-owned Stage 2 product/research guarantees using ONLY synthetic
or public fixtures (ZERO private manuscript paths, strings, hashes, or hardcoded IDs):
1. Lossless `science_track.py`: no 18-node, 24-assumption, 280/320-char, 25/15, or <4-word caps;
   full-text falsification catches 40-char common-prefix polarity/quantifier flips;
   non-bypassable stop-gate blocks empty docs, dangling refs, and \\iffalse hidden proofs;
   denominator/scope-aware `check_claim_against_evidence` (including unseen neighbors);
   8-contribution x 22-domain multi-label classification.
2. Strict `five_pass.py`: `audit_five_pass_ledger` and `audit_closure_record` reject empty
   passes 3-5, open gaps, failed delivery, unknown routes, and stale artifact SHA digests.
3. Honest `corpus/store.py` & `corpus/benchmarks.py`: strict separation between
   `PRIMARY_PAGE_VERIFIED_4TESTS` (sourced only from `primary_deep_reads_v15.json`, dropping
   to 0 when absent) vs `V8_DOSSIER_EXTRACTED`; live reconciliation of BP02/BP03/BP06 across
   overall + all 5 tracks (incl. theory 964 / n=26); pure `compute_stratified_metrics` handling
   0, None, and "NA" consistently across summary, by_discipline, and prompt without stale cache.
4. Strict `evaluation/v15_harness.py`: bans cross-provenance pooling, bans self-declared
   `HUMAN_VERIFIED` without external 64-hex seal, bans simulated `followup`, catches duplicate
   composite keys and cross-arm exposure, and flags single-paper evaluations as non-generalizable.
5. Uncapped `editorial/pipeline.py`: `max_requests=None` and `max_nodes_to_send=None` by default,
   `title` preserved in `_body_nodes`, `"We also report latency."` in abstract does NOT hijack
   an RL paper to `systems/systems`, zero 25/320 cap in `_extract_offline_claims`, and
   stop-gate halt emits `execution_status="halted_stop_gate"` (never `complete`).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from paperstudio.corpus.benchmarks import (
    compute_stratified_metrics,
    get_empirical_core_laws,
)
from paperstudio.corpus.store import ExemplarCorpus
from paperstudio.editorial.pipeline import (
    AnalysisConfig,
    PaperAnalysisPipeline,
    _body_nodes,
    _extract_offline_claims,
    _guess_paper_type_and_domain,
)
from paperstudio.evaluation.v15_harness import (
    ArmEvaluationRecord,
    ArmProvenanceReceipt,
    BehavioralTaskItemResult,
    ThreeArmBlindEvaluation,
    summarize_three_arm_evaluation,
)
from paperstudio.models import Anchor, StructuralNode
from paperstudio.research.five_pass import (
    FivePassReconstructionLedger,
    NarrativeRouteCandidate,
    RefutableScientificClaim,
    audit_closure_record,
    audit_five_pass_ledger,
    canonical_artifact_digest,
)
from paperstudio.research.science_track import (
    check_claim_against_evidence,
    check_scientific_sufficiency,
    classify_contributions_and_domains,
    reconstruct_scientific_decision,
    run_independent_falsification,
)
from paperstudio.service import PaperStudioService


def _mk_node(nid: str, ntype: str, text: str, title: str = "") -> StructuralNode:
    import hashlib
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return StructuralNode(
        id=nid,
        type=ntype,
        title=title,
        text=text,
        anchor=Anchor(
            source_file_id="f1",
            source_sha256=h,
            node_id=nid,
            char_start=0,
            char_end=len(text),
            byte_start=0,
            byte_end=len(text.encode("utf-8")),
            utf16_start=0,
            utf16_end=len(text),
            line_start=1,
            line_end=1,
            original_span_sha256=h,
        ),
    )


def test_v16_science_track_zero_truncation_short_premise_and_full_falsification(tmp_path: Path) -> None:
    svc = PaperStudioService()
    # Place decision at node #22 (>18), 30 assumptions (>24), 3-word premise (<4 words), and >360-char tail flip!
    filler = "\n\n".join(f"Paragraph {i} gives background context on synthetic queuing." for i in range(1, 21))
    assumptions_block = "\n".join(
        f"Assume auxiliary invariant {i} holds across all bounded batches." for i in range(1, 29)
    )
    prefix = "Assume the final denominator of the run "
    assert len(prefix) == 40
    long_pad = "under multi-stage adaptive scheduling across homogeneous workers with fixed timeout cap " * 4
    sent_a = f"{prefix}{long_pad}includes failed trials."
    sent_b = f"{prefix}{long_pad}excludes failed trials."
    short_premise = "Assume independence holds."

    md_a = tmp_path / "var_a.md"
    md_a.write_text(
        "# Queue Allocation Study\n\n"
        f"{filler}\n\n"
        "## 2. Core Decision\n\n"
        "We compare adaptive batching versus static batching to decide when a second probe is worthwhile.\n\n"
        f"{short_premise}\n\n"
        f"{assumptions_block}\n\n"
        f"{sent_a}\n\n"
        "Proof. Direct algebra on the bounded queue shows the inequality holds. QED.\n",
        encoding="utf-8",
    )
    md_b = tmp_path / "var_b.md"
    md_b.write_text(md_a.read_text(encoding="utf-8").replace(sent_a, sent_b), encoding="utf-8")

    pa = svc.open_project(md_a, project_dir=tmp_path / "pa.paperproject")
    pb = svc.open_project(md_b, project_dir=tmp_path / "pb.paperproject")
    ra = reconstruct_scientific_decision(svc.get_state(pa.id))
    rb = reconstruct_scientific_decision(svc.get_state(pb.id))

    assert len(ra.assumptions) >= 30
    assert any("Assume independence holds." in a.statement for a in ra.assumptions)
    assert any("includes failed trials." in a.statement for a in ra.assumptions)
    assert any("excludes failed trials." in a.statement for a in rb.assumptions)
    assert ra.problem_decision != ""
    assert "adaptive batching" in ra.problem_decision.lower()

    # Cross-falsifying manuscript A's full assumptions against manuscript B MUST refute the flipped tail!
    cross_res = run_independent_falsification(ra, svc.get_state(pb.id))
    flipped_verdict = next(
        v for v in cross_res.falsification_verdicts
        if "includes failed trials." in v.rationale or v.verdict == "refuted"
    )
    assert flipped_verdict.verdict == "refuted"


def test_v16_stop_gate_blocks_empty_dangling_and_iffalse_proof(tmp_path: Path) -> None:
    svc = PaperStudioService()

    # 1. Empty-ish doc
    empty_tex = tmp_path / "empty.tex"
    empty_tex.write_text("\\documentclass{article}\\begin{document}\n\\end{document}\n", encoding="utf-8")
    p_empty = svc.open_project(empty_tex, project_dir=tmp_path / "empty.paperproject")
    g_empty = check_scientific_sufficiency(svc.get_state(p_empty.id))
    assert g_empty.status == "STOP_EVIDENCE_GAP" and g_empty.should_halt_polishing is True

    # 2. Dangling Section 2 reference
    dangling_tex = tmp_path / "dangling.tex"
    dangling_tex.write_text(
        "\\documentclass{article}\\begin{document}\n"
        "\\section{Introduction}\n"
        "We prove that all primes are odd. See Section 2.\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    p_dang = svc.open_project(dangling_tex, project_dir=tmp_path / "dang.paperproject")
    g_dang = check_scientific_sufficiency(svc.get_state(p_dang.id))
    assert g_dang.status == "STOP_EVIDENCE_GAP"
    assert any("Section 2" in g for g in g_dang.blocking_gaps)

    # 3. \iffalse hidden proof must NEVER bypass stop-gate!
    iffalse_tex = tmp_path / "iffalse.tex"
    iffalse_tex.write_text(
        "\\documentclass{article}\\begin{document}\n"
        "\\section{Introduction}\n"
        "We prove Theorem 1 gives zero regret on every graph.\n"
        "\\iffalse\n\\begin{proof}Bogus hidden proof.\\end{proof}\n\\fi\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    p_if = svc.open_project(iffalse_tex, project_dir=tmp_path / "if.paperproject")
    g_if = check_scientific_sufficiency(svc.get_state(p_if.id))
    assert g_if.status == "STOP_EVIDENCE_GAP"


def test_v16_check_claim_against_evidence_unseen_neighbors() -> None:
    # Unseen neighbor 1: rate contradiction via denominator shift (lower error claimed, higher rate observed)
    res_contra = check_claim_against_evidence(
        "c_rate",
        "On the alpine benchmark, Alpha's failure rate is lower than Beta's.",
        "tbl_a",
        tables={
            "tbl_a": {
                "caption": "alpine benchmark failures",
                "columns": ["system", "failures", "runs"],
                "rows": [["Alpha", 4, 10], ["Beta", 10, 50]],
            }
        },
    )
    assert res_contra["status"] == "BLOCK" and res_contra["reason"] == "CONTRADICTED"

    # Unseen neighbor 2: supported comparison on matching benchmark
    res_ok = check_claim_against_evidence(
        "c_rate2",
        "On the alpine benchmark, Alpha's failure rate is lower than Beta's.",
        "tbl_b",
        tables={
            "tbl_b": {
                "caption": "alpine benchmark failures",
                "columns": ["system", "failures", "runs"],
                "rows": [["Alpha", 4, 50], ["Beta", 10, 50]],
            }
        },
    )
    assert res_ok["status"] == "PASS" and res_ok["reason"] == "SUPPORTED"

    # Unseen neighbor 3: wrong scope
    res_scope = check_claim_against_evidence(
        "c_scope",
        "On the alpine benchmark, Alpha's failure rate is lower than Beta's.",
        "tbl_c",
        tables={
            "tbl_c": {
                "caption": "coastal benchmark failures",
                "columns": ["system", "failures", "runs"],
                "rows": [["Alpha", 4, 50], ["Beta", 10, 50]],
            }
        },
    )
    assert res_scope["status"] == "HOLD" and res_scope["reason"] == "SCOPE_UNSUPPORTED"


def test_v16_five_pass_strict_closure_blocks_missing_passes_gaps_and_stale_digest() -> None:
    artifact = {"title": "Graph Partitioning", "paragraphs": ["Every tree has n-1 edges."]}
    base = {
        "artifact": artifact,
        "claims": [{"id": "c1", "claim": "Every tree on n vertices has n-1 edges.", "source": "p1"}],
        "gaps": [],
        "routes": [{"id": "keep", "method": "keep"}, {"id": "edit", "method": "copy_edit"}],
        "selected_route": "keep",
        "objections": [{"question": "Does this require connectivity?", "reply_at": "p1"}],
        "commitments": [{"claim_id": "c1", "resolved_at": "p1", "resolved": True}],
        "delivery": {"inspected": True, "passed": True, "artifact_sha256": canonical_artifact_digest(artifact)},
    }
    assert audit_closure_record(base)["status"] == "PASS"
    assert audit_closure_record({**base, "gaps": ["Open proof step"]})["reason"] == "OPEN_GAP"
    assert audit_closure_record({**base, "objections": []})["reason"] == "INCOMPLETE"
    assert audit_closure_record({**base, "commitments": []})["reason"] == "INCOMPLETE"
    assert audit_closure_record({**base, "delivery": None})["reason"] == "INCOMPLETE"
    assert audit_closure_record({**base, "delivery": {**base["delivery"], "passed": False}})["reason"] == "FAILED_DELIVERY"
    assert audit_closure_record({**base, "selected_route": "nonexistent"})["reason"] == "MISSING_TARGET"
    assert audit_closure_record({**base, "artifact": {**artifact, "title": "Edited"}})["reason"] == "STALE_ARTIFACT"

    # FivePassReconstructionLedger audit also blocks empty pass3/pass4/pass5 & open gaps
    incomplete = FivePassReconstructionLedger(
        manuscript_sha256="deadbeef",
        pass1_claims=[
            RefutableScientificClaim(
                claim_id="C1",
                scientific_object="Tree edge count",
                conditions_and_quantifiers=["Connected acyclic graph"],
                evidence_pointer="Prop 1",
                direction="equivalence",
                magnitude_or_rate="n-1",
            )
        ],
        pass1_scientific_gaps=["Missing base case"],
        pass2_routes=[
            NarrativeRouteCandidate(
                route_id="R0", kind="keep_original", pitch_30s="Keep", keeper_figure_or_table="None",
                driving_reader_question="Q?", most_dangerous_misread="M", abort_conditions=["A"],
            ),
            NarrativeRouteCandidate(
                route_id="R1", kind="restrained_edit", pitch_30s="Edit", keeper_figure_or_table="None",
                driving_reader_question="Q?", most_dangerous_misread="M", abort_conditions=["A"],
            ),
            NarrativeRouteCandidate(
                route_id="R2", kind="structural_reordering", pitch_30s="Reorder", keeper_figure_or_table="None",
                driving_reader_question="Q?", most_dangerous_misread="M", abort_conditions=["A"],
            ),
        ],
        selected_route_id="R0",
    )
    res = audit_five_pass_ledger(incomplete)
    assert res["passed"] is False
    assert any("gap" in iss.lower() for iss in res["issues"])
    assert any("pass 3" in iss.lower() for iss in res["issues"])
    assert any("pass 4" in iss.lower() for iss in res["issues"])
    assert any("pass 5" in iss.lower() for iss in res["issues"])


def test_v16_corpus_deep_read_separation_and_benchmarks_reconciliation(tmp_path: Path) -> None:
    corpus = ExemplarCorpus()
    st = corpus.stats()
    assert st["by_tier"]["curated_v4"] == 134
    assert st["total"] == 194
    assert st["primary_4test_deep_read_count"] == 3
    assert st["primary_4test_catalog_matched_count"] == 2  # M02 (11pp) + M03 (9pp); M01 9pp CVF must NOT inherit 12pp arXiv 4-test!
    assert st["v8_dossier_count"] == 132
    assert corpus.get("M01").deep_read_status != "PRIMARY_PAGE_VERIFIED_4TESTS"
    assert corpus.get("M02").deep_read_status == "PRIMARY_PAGE_VERIFIED_4TESTS"
    assert corpus.get("M03").deep_read_status == "PRIMARY_PAGE_VERIFIED_4TESTS"

    # Removing primary_deep_reads_v15.json MUST drop primary_4test counts to 0!
    temp_data = tmp_path / "corpus_data"
    shutil.copytree(corpus.data_dir, temp_data)
    (temp_data / "primary_deep_reads_v15.json").unlink()
    corpus_no_v15 = ExemplarCorpus(data_dir=temp_data)
    st_no_v15 = corpus_no_v15.stats()
    assert st_no_v15["primary_4test_deep_read_count"] == 0
    assert st_no_v15["primary_4test_catalog_matched_count"] == 0
    assert st_no_v15["primary_4test_registry_present"] is False

    # Reconciled core_laws: BP03 theory MUST match live 964 / n=26 (NOT stale 723 / n=30), BP06 live 50% / n=93!
    laws = {law["id"]: law for law in get_empirical_core_laws()}
    assert "964" in laws["BP03"]["paper_type_variations"]["theory"]
    assert "n=26" in laws["BP03"]["paper_type_variations"]["theory"]
    assert "723" not in laws["BP03"]["paper_type_variations"]["theory"]
    assert "50.00" in laws["BP06"]["headline_stat"]
    assert "n=93" in laws["BP06"]["headline_stat"]
    assert "16.14" in laws["BP06"]["headline_stat"]

    # Pure stratified metrics calculator: counts 0, excludes None from median, excludes "NA" from applicable, ignores archive!
    cur = {
        "alpha": {"x": [0, 10, None, "NA"], "y": [2, 4, 6]},
        "beta": {"x": [20, 30], "y": ["NA", 8, None]},
    }
    res = compute_stratified_metrics(cur, archive={"all": {"x": 999}}, views=["summary", "by_discipline", "prompt"])
    assert res["prompt"] == res["summary"] + res["by_discipline"]
    all_x = next(r for r in res["summary"] if r["cohort"] == "all" and r["metric"] == "x")
    assert (all_x["median"], all_x["measurable"], all_x["applicable"], all_x["total"]) == (15.0, 4, 5, 6)
    alpha_x = next(r for r in res["by_discipline"] if r["cohort"] == "alpha" and r["metric"] == "x")
    assert (alpha_x["median"], alpha_x["measurable"], alpha_x["applicable"], alpha_x["total"]) == (5.0, 2, 3, 4)


def test_v16_harness_strict_provenance_isolation_and_custodian_seal() -> None:
    # Self-declared HUMAN_VERIFIED without valid 64-hex custodian seal MUST raise ValueError!
    with pytest.raises(ValueError, match="Self-declared HUMAN_VERIFIED"):
        ArmEvaluationRecord(
            arm="arm_c_paper_studio_v16",
            pdf_sha256="ccc",
            reader_stratum="general_ml",
            provenance="HUMAN_VERIFIED",
        )

    # Simulated followup phase MUST raise ValueError!
    with pytest.raises(ValueError, match="Follow-up phase"):
        ArmEvaluationRecord(
            arm="arm_c_paper_studio_v16",
            pdf_sha256="ccc",
            reader_stratum="general_ml",
            provenance="INTERNAL_SIMULATION_ONLY",
            phase="followup",
        )

    # Mixed provenances (INTERNAL_SIMULATION_ONLY + HUMAN_UNVERIFIED) MUST NOT be pooled!
    ev_mixed = ThreeArmBlindEvaluation(
        paper_id="P1",
        is_unseen_holdout=True,
        protocol_sha256="proto",
        arms=[
            ArmProvenanceReceipt(arm="arm_a_science_fixed_original", pdf_sha256="aaa"),
            ArmProvenanceReceipt(arm="arm_b_skilled_editor_control", pdf_sha256="bbb"),
            ArmProvenanceReceipt(arm="arm_c_paper_studio_v16", pdf_sha256="ccc", uses_paper_studio_v16=True),
        ],
        records=[
            ArmEvaluationRecord(
                arm="arm_c_paper_studio_v16",
                pdf_sha256="ccc",
                reader_stratum="general_ml",
                provenance="INTERNAL_SIMULATION_ONLY",
                reader_id="R1",
                behavioral_items=[BehavioralTaskItemResult(item_id="T1", kind="positive_application", decision_correct=True, justification_correct=True)],
            ),
            ArmEvaluationRecord(
                arm="arm_c_paper_studio_v16",
                pdf_sha256="ccc",
                reader_stratum="general_ml",
                provenance="HUMAN_UNVERIFIED",
                reader_id="R2",
                behavioral_items=[BehavioralTaskItemResult(item_id="T1", kind="positive_application", decision_correct=False, justification_correct=False)],
            ),
        ],
    )
    out = summarize_three_arm_evaluation(ev_mixed)
    assert out["mixed_provenance_detected"] is True
    assert out["valid_structure"] is False
    assert out["by_arm"]["arm_c_paper_studio_v16"]["decision_and_justification_accuracy"] is None
    assert out["by_arm"]["arm_c_paper_studio_v16"]["pooling_blocked"] is True
    assert out["generalizability_status"] == "SINGLE_PAPER_ONLY_NOT_GENERALIZABLE"


def test_v16_pipeline_uncapped_title_retained_no_rl_hijack_and_stop_gate_status(tmp_path: Path) -> None:
    cfg = AnalysisConfig()
    assert cfg.max_requests is None
    assert cfg.max_nodes_to_send is None

    # Title node preserved in _body_nodes (both standard & exhaustive)
    nodes = [
        _mk_node("n0", "title", "Policy Gradient Methods for Continuous Control"),
        _mk_node("n1", "abstract", "We study policy optimization on continuous control tasks. We also report latency."),
        _mk_node("n2", "paragraph", "We study reinforcement learning with a policy gradient and reward shaping across MuJoCo environments."),
        _mk_node("n3", "paragraph", "Our reinforcement learning policy gradient algorithm baseline updates actor-critic value functions in empirical experiments."),
    ]
    assert any(n.id == "n0" for n in _body_nodes(nodes, exhaustive=False))
    assert any(n.id == "n0" for n in _body_nodes(nodes, exhaustive=True))

    # Single incidental "We also report latency." in abstract MUST NOT hijack RL paper to systems/systems!
    ptype, dom = _guess_paper_type_and_domain(nodes)
    assert dom == "rl"
    assert ptype != "systems"

    # Multi-label 8-contribution x 22-domain classifier works cleanly
    contribs, domains = classify_contributions_and_domains(nodes)
    assert "rl_offline_decision" in domains
    assert len(contribs) >= 1

    # _extract_offline_claims has zero 25-claim / 320-char truncation!
    many_nodes = [
        _mk_node(f"c{i}", "paragraph", f"We prove theorem {i} achieves 99.1% accuracy " + ("with detailed derivation " * 25))
        for i in range(30)
    ]
    claims = _extract_offline_claims(many_nodes, exhaustive=False)
    assert len(claims) == 30
    assert all(len(c.text) > 400 for c in claims)

    # Stop-gate failure returns execution_status="halted_stop_gate" (NEVER "complete")!
    svc = PaperStudioService()
    bad_md = tmp_path / "empty_tbl.md"
    bad_md.write_text("# Broken\n\n## Intro\n\nTable 1 is empty. We prove all primes are odd.\n", encoding="utf-8")
    proj = svc.open_project(bad_md, project_dir=tmp_path / "bad.paperproject")
    events: list[str] = []
    outcome = PaperAnalysisPipeline().run(
        svc,
        proj.id,
        AnalysisConfig(provider="offline"),
        on_progress=lambda stg, msg, pct: events.append(stg),
    )
    assert outcome.execution_status == "halted_stop_gate"
    assert "halted_stop_gate" in events
    assert "done" not in events


def test_v16_universal_field_guide_covers_8_contributions_22_domains_and_multidomain_paper(tmp_path: Path) -> None:
    from paperstudio.research import CONTRIBUTION_GUIDE, DOMAIN_GUIDE
    from paperstudio.research.science_track import _CONTRIBUTION_PATTERNS, _DOMAIN_PATTERNS

    assert len(CONTRIBUTION_GUIDE) == 8
    assert len(DOMAIN_GUIDE) == 22
    assert set(CONTRIBUTION_GUIDE) == {k for k, _ in _CONTRIBUTION_PATTERNS}
    assert set(DOMAIN_GUIDE) == {k for k, _ in _DOMAIN_PATTERNS}

    # Multi-domain manuscript (Vision + Dynamic Architecture + Learning Theory/Stats + ML Systems)
    svc = PaperStudioService()
    multi_md = tmp_path / "early_exit_vision_sys.md"
    multi_md.write_text(
        "# Adaptive Early-Exit Vision Inspection under Tail-Latency Constraints\n\n"
        "## Abstract\n\n"
        "We propose a dynamic routing early-exit vision architecture for industrial image defect detection. "
        "We prove a minimax statistical generalization bound and measure serving p99 tail latency and throughput on GPUs.\n\n"
        "## 1. Method and Theorem\n\n"
        "Our theorem bounds subgroup error rates under stratified sampling across two factories. "
        "Proof. Conditioning on site covariates yields the stratified variance identity. QED.\n",
        encoding="utf-8",
    )
    proj = svc.open_project(multi_md, project_dir=tmp_path / "multi.paperproject")
    rec = reconstruct_scientific_decision(svc.get_state(proj.id))
    assert {"vision_video_3d", "architectures_dynamic_compute", "learning_theory_stats", "ml_systems_hw"} <= set(rec.detected_domains)
    assert len(rec.domain_review_guidance) >= 4
    guided_ids = {g["id"] for g in rec.domain_review_guidance}
    assert {"vision_video_3d", "architectures_dynamic_compute", "learning_theory_stats", "ml_systems_hw"} <= guided_ids


def test_v16_v11_audit_expands_nested_tex_inputs_before_appendix(tmp_path: Path) -> None:
    from paperstudio.manuscript.venue_audit import V11AuditRequest, audit_project_venue

    (tmp_path / "sec").mkdir()
    (tmp_path / "app").mkdir()
    (tmp_path / "sec" / "intro.tex").write_text(
        "\\section{Introduction}\\label{sec:intro}\n"
        "We establish a sharp sampling rate bound for stratified estimators across finite grids. "
        "The full proof appears in Appendix~\\ref{app:proofs}, and every hypothesis is verified directly.\n",
        encoding="utf-8",
    )
    (tmp_path / "body.tex").write_text("\\input{sec/intro.tex}\n", encoding="utf-8")
    (tmp_path / "app" / "proofs.tex").write_text(
        "\\section{Proof Details}\\label{app:proofs}\n"
        "\\begin{proof}By induction on sample size $n$, the variance bound holds.\\end{proof}\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.tex"
    main.write_text(
        "\\documentclass{article}\n\\title{Stratified Rates}\n\\begin{document}\n\\maketitle\n"
        "\\input{body.tex}\n\\appendix\n\\input{app/proofs.tex}\n\\end{document}\n",
        encoding="utf-8",
    )
    svc = PaperStudioService()
    proj = svc.open_project(main, project_dir=tmp_path / "nested.paperproject")
    snap = audit_project_venue(svc, proj.id, V11AuditRequest(venue="ICML", year=2026, phase="initial", save_snapshot=False))
    app_secs = snap["appendix_nav"]["appendix_sections"]
    assert len(app_secs) == 1
    assert app_secs[0]["title"] == "Proof Details"
    assert app_secs[0]["referenced_from_main"] is True


def test_v16_anonymous_export_has_no_builtin_private_phrases_and_blocks_real_leaks() -> None:
    from paperstudio.release import public_leaks
    from paperstudio.release.anonymity import scan_export_bytes

    assert public_leaks._SIGNATURES == {}
    clean = b"\\section{Rates}\nOur randomized scheme averages 3721/5 evaluations on uniform grids.\n"
    assert scan_export_bytes("draft.tex", clean)["status"] == "PASS"
    dirty = b"\\section{Rates}\nLoaded from " + b"V:" + b"/" + b"Us" + b"ers/alice/secret/data.csv.\n"
    assert scan_export_bytes("draft.tex", dirty)["status"] == "BLOCK"


def test_v16_tex_metrics_accepts_section_sign_and_macro_includegraphics(tmp_path: Path) -> None:
    from paperstudio.ingest.tex_metrics import analyze_tex_tree
    from paperstudio.v9.baseline_audit import audit_manuscript_baseline

    tex = (
        "\\documentclass{article}\n"
        "\\newcommand{\\FigWrap}[1]{\\includegraphics{figs/#1.pdf}}\n"
        "\\begin{document}\n"
        "\\section{Overview}\\label{sec:ov}\n"
        "See \\S\\ref{sec:ov} for details.\n"
        "\\end{document}\n"
    )
    main = tmp_path / "main.tex"
    main.write_text(tex, encoding="utf-8")
    metrics = analyze_tex_tree(tmp_path, "main.tex")
    unknowns = [u for u in metrics["uncertainties"] if u["code"] == "unknown_command" and u["detail"] == "S"]
    assert not unknowns

    clean_audit = audit_manuscript_baseline(tex, source_files={"main.tex": tex})
    assert not any(d.code == "missing_graphic_asset" for d in clean_audit.defects)

    missing_tex = tex.replace("See \\S\\ref{sec:ov}", "\\includegraphics{figs/missing_real.pdf}")
    bad_audit = audit_manuscript_baseline(missing_tex, source_files={"main.tex": missing_tex})
    assert any(d.code == "missing_graphic_asset" for d in bad_audit.defects)


def test_v16_reference_checks_resolves_paragraph_labels_and_blocks_missing(tmp_path: Path) -> None:
    from paperstudio.v8.support import reference_checks

    tex = tmp_path / "para_ref.tex"
    tex.write_text(
        "\\documentclass{article}\\begin{document}\n"
        "\\section{Main}\n"
        "We prove the claim in \\S\\ref{app:detail}.\n"
        "We also cite nonexistent \\S\\ref{app:ghost}.\n"
        "\\appendix\n"
        "\\section{Proofs}\n"
        "\\paragraph{Detail.}\\label{app:detail}\n"
        "\\begin{proof}Direct algebra establishes the claim.\\end{proof}\n"
        "\\end{document}\n",
        encoding="utf-8",
    )
    svc = PaperStudioService()
    proj = svc.open_project(tex, project_dir=tmp_path / "para.paperproject")
    checks = list(reference_checks(svc.get_state(proj.id).nodes, latex=True))
    targets = {c.details["target"] for c in checks}
    assert "app:detail" not in targets
    assert "app:ghost" in targets


def test_v16_0_1_remediation_d1_to_d6_counterexamples(tmp_path: Path) -> None:
    import hashlib
    import json
    from paperstudio.guard.semantic import compare_edit
    from paperstudio.ingest.latex import ingest_latex
    from paperstudio.manuscript.grounding import reconcile_sources
    from paperstudio.models import AuthorSignOff, PatchOp, Project, ProjectState, Proposal
    from paperstudio.release.anonymity import scan_export_bytes
    from paperstudio.venue import audit_venue_compliance, resolve_venue_policy

    # D1: Imperative, passive-voice, and variable-reassignment step reordering must NEVER receive PASS PRESERVED
    for left, right in [
        ("Freeze the model. Score the test set.", "Score the test set. Freeze the model."),
        ("Divide by two. Add one.", "Add one. Divide by two."),
        ("Randomize the cohorts. Measure the response.", "Measure the response. Randomize the cohorts."),
        ("The input is doubled. One is added to the input.", "One is added to the input. The input is doubled."),
        ("The model is frozen. The test set is scored.", "The test set is scored. The model is frozen."),
        ("The mean is computed. Outliers are removed.", "Outliers are removed. The mean is computed."),
        ("x = x + 1. x = 2*x.", "x = 2*x. x = x + 1."),
    ]:
        res = compare_edit("step_swap", left, right)
        assert res["status"] == "HOLD", (left, res)

    # D2: LaTeX spacing, styling, switches, inline braces, and zero-width chars cannot bypass sensitive_terms
    for payload in [
        br"\author{Jane~Doe}",
        br"\author{Jane\ Doe}",
        br"\author{Jane \textbf{Doe}}",
        br"\author{Jane{} Doe}",
        br"\author{Ja{ne} Doe}",
        br"\author{Jane\space Doe}",
        br"\author{Jane {\itshape Doe}}",
        "Jane\u200b Doe".encode("utf-8"),
    ]:
        res = scan_export_bytes("x.tex", payload, sensitive_terms=["Jane Doe"])
        assert res["status"] == "BLOCK" and res["reason"] == "LOCAL_IDENTITY", (payload, res)

    # D3: Valid TeX math spacing ($P:\, x$) and compact PDF math fractions (/2J/σ) PASS, while real paths BLOCK
    assert scan_export_bytes("m.tex", br"$P:\, x$")["status"] == "PASS"
    assert scan_export_bytes("m.tex", "/2J/σ".encode("utf-8"))["status"] == "PASS"
    assert scan_export_bytes("m.tex", b"/" + b"ho" + b"me/alice/data")["status"] == "BLOCK"
    assert scan_export_bytes("m.tex", b"/" + b"ho" + b"me/\xcf\x83")["status"] == "BLOCK"
    assert scan_export_bytes("m.tex", b"[source]" + b"/" + b"ho" + b"me/Alice/private.pdf")["status"] == "BLOCK"
    assert scan_export_bytes("m.tex", b"/" + b"la" + b"b/\xce\xb1/Alice/private.tex")["status"] == "BLOCK"
    assert scan_export_bytes("m.tex", b"P:" + b"\\" + b"Us" + b"ers\\alice")["status"] == "BLOCK"

    # D4: Impact Statement inside verbatim / SaveVerbatim / BVerbatim / LVerbatim must NOT pass venue compliance
    pol = resolve_venue_policy("ICML", year=2026, phase="initial")
    stmt = (
        r"\section*{Impact Statement}"
        "Our approach may reduce costs but requires independent human review before any deployment in safety critical settings."
    )
    for env_name, arg in [("verbatim", ""), ("SaveVerbatim", "{saved}"), ("BVerbatim", ""), ("LVerbatim", "")]:
        in_verb = audit_venue_compliance(
            pol,
            r"\begin{document}Main."
            + f"\n\\begin{{{env_name}}}{arg}\n"
            + stmt
            + f"\n\\end{{{env_name}}}\n"
            + r"\end{document}",
        )
        assert in_verb.status == "FAIL" and in_verb.checked_mandatory_sections["Impact Statement"] == "MISSING", env_name
    in_prose = audit_venue_compliance(
        pol,
        r"\begin{document}Main." + "\n" + stmt + "\n" + r"\end{document}",
    )
    assert in_prose.status == "PASS" and in_prose.checked_mandatory_sections["Impact Statement"] == "PASS"

    # D5: Macro-loaded figure (\providecommand + dead \iffalse override) byte changes MUST revoke author signoff
    fig_dir = tmp_path / "figs"
    fig_dir.mkdir()
    (fig_dir / "curve-narrow.pdf").write_bytes(b"%PDF-1.4 original curve")
    (fig_dir / "other.pdf").write_bytes(b"%PDF-1.4 other figure")
    (tmp_path / "macros.tex").write_text(
        r"\providecommand{\FigVariant}{narrow}" "\n"
        r"\providecommand{\LoadFig}[1]{\includegraphics[width=\linewidth]{figs/#1-\FigVariant.pdf}}" "\n"
        r"\iffalse" "\n"
        r"\renewcommand{\LoadFig}[1]{\includegraphics{figs/other.pdf}}" "\n"
        r"\fi" "\n",
        encoding="utf-8",
    )
    (tmp_path / "main.tex").write_text(
        r"\documentclass{article}" "\n"
        r"\input{macros}" "\n"
        r"\begin{document}" "\n"
        r"\begin{figure}\centering\LoadFig{curve}\caption{Curve.}\label{fig:c}\end{figure}" "\n"
        r"\end{document}" "\n",
        encoding="utf-8",
    )
    doc = ingest_latex(tmp_path)
    old_bytes = {f.id: (tmp_path / f.path).read_bytes() for f in doc.files}
    fig_node = next(n for n in doc.nodes if n.type == "figure")
    st_a = ProjectState(
        project=Project(name="m", project_dir=".", format="latex", entrypoint="main.tex"),
        files=doc.files,
        nodes=doc.nodes,
    )
    st_b = st_a.model_copy(deep=True)
    op = PatchOp(op="replace", anchor=fig_node.anchor, new_text=fig_node.text.replace(r"\centering", r"\centering "))
    sig = AuthorSignOff(pair_sha256="a" * 64, codes=["checked"], reason="ok")
    st_a.proposals = [
        Proposal(
            id="p_macro_fig",
            source_anchors=[fig_node.anchor],
            suggested_ops=[op],
            status="accept",
            author_signoff=sig,
            author_decision="accepted",
            approval_status="author_approved",
        )
    ]
    fig_file = next(f for f in st_b.files if f.path == "figs/curve-narrow.pdf")
    new_bytes = dict(old_bytes)
    new_bytes[fig_file.id] = b"%PDF-1.4 mutated curve bytes"
    fig_file.sha256 = hashlib.sha256(new_bytes[fig_file.id]).hexdigest()
    fig_file.size_bytes = len(new_bytes[fig_file.id])
    reconcile_sources(st_a, st_b, old_bytes, new_bytes)
    assert "p_macro_fig" in st_b.invalidation["invalidated_signoff_ids"]
    assert st_b.proposals[0].author_signoff is None
    assert st_b.proposals[0].status == "pending"
    assert st_b.proposals[0].verification_status == "STALE"

    # D6: Mismatched pages, missing SHA prefix spoofing, or missing 4-test fields must NEVER grant PRIMARY_PAGE_VERIFIED_4TESTS
    corpus_dir = tmp_path / "corpus_d6"
    shutil.copytree(ExemplarCorpus().data_dir, corpus_dir)
    (corpus_dir / "primary_deep_reads_v15.json").write_text(
        json.dumps(
            {
                "schema_version": "15.0",
                "records": [
                    {
                        "paper_id": "M01_WRONG_EDITION",
                        "pdf_pages": 9,
                        "deep_read_status": "PRIMARY_PAGE_VERIFIED_4TESTS",
                        "artifact_ablation": {"x": 1},
                        "assumption_perturbation": {"x": 1},
                        "key_object_locators": ["p.1"],
                        "pivotal_evidence": "p.1",
                    },
                    {
                        "paper_id": "M02_Transformer",
                        "pdf_sha256": "d87d482d5ae7960e2e43d7dd6d21377e60e73e8fce1bf2a01aff7aca8a08c537",
                        "pdf_pages": 999,
                        "deep_read_status": "PRIMARY_PAGE_VERIFIED_4TESTS",
                        "artifact_ablation": {"x": 1},
                        "assumption_perturbation": {"x": 1},
                        "key_object_locators": ["p.1"],
                        "pivotal_evidence": "p.1",
                    },
                    {
                        "paper_id": "M03_GAN",
                        "pdf_sha256": "331961622a2f6588c48a34ecddc6a3d052ffe8fcfba333f233d5f27b2da5565d",
                        "pdf_pages": 9,
                        "deep_read_status": "PRIMARY_PAGE_VERIFIED_4TESTS",
                        "artifact_ablation": None,
                        "assumption_perturbation": {"x": 1},
                        "key_object_locators": ["p.1"],
                        "pivotal_evidence": "p.1",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    c_d6 = ExemplarCorpus(data_dir=corpus_dir)
    assert c_d6.get("M01").deep_read_status != "PRIMARY_PAGE_VERIFIED_4TESTS"
    assert c_d6.get("M02").deep_read_status != "PRIMARY_PAGE_VERIFIED_4TESTS"
    assert c_d6.get("M03").deep_read_status != "PRIMARY_PAGE_VERIFIED_4TESTS"
    assert c_d6.stats()["primary_4test_catalog_matched_count"] == 0



