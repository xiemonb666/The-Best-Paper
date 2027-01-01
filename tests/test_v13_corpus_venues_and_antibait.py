"""Paper Studio v13 integration tests for the 4 separated knowledge tables, COLT/ICML/NeurIPS/JMLR venue rules, comparison isolation, and anti-bait governance."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from paperstudio import __version__
from paperstudio.corpus.knowledge import ReaderTestedIntervention, load_knowledge_tables
from paperstudio.editorial.pipeline import AnalysisConfig, PaperAnalysisPipeline
from paperstudio.evaluation.channels import (
    HeldOutEvalRecord,
    HumanReaderEvidence,
    MechanicalCheckSummary,
    ScientificFidelityEvidence,
    evaluate_four_channel_board,
)
from paperstudio.models import PatchOp, Proposal
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService, select_safe_pass_proposals
from paperstudio.venue.registry import resolve_venue_policy


def test_version_is_v17() -> None:
    assert __version__ == "17.0.4"


def test_shipped_v13_four_knowledge_tables_validate_strictly() -> None:
    tables = load_knowledge_tables()
    assert len(tables.official_venue_rules.rows) == 7
    assert len(tables.descriptive_style_stats.rows) == 88
    assert len(tables.mechanism_hypotheses.rows) >= 5
    # No real human trials have been enrolled yet -> MUST stay empty & HUMAN_UNVERIFIED.
    assert tables.reader_tested_interventions.rows == []
    assert tables.reader_tested_interventions.human_status == "HUMAN_UNVERIFIED"

    venues_present = {(r.venue, r.year) for r in tables.official_venue_rules.rows}
    assert ("ICML", 2027) in venues_present
    assert ("COLT", 2027) in venues_present
    assert ("NeurIPS", 2026) in venues_present
    assert ("JMLR", 2026) in venues_present

    # JMLR distinguishes >35 reviewer risk and >50 cover-letter justification.
    jmlr_row = next(r for r in tables.official_venue_rules.rows if r.venue == "JMLR")
    assert "35" in jmlr_row.rule and "50" in jmlr_row.rule
    assert jmlr_row.details.get("reviewer_assignment_risk_pages") == 35
    assert jmlr_row.details.get("cover_letter_justification_pages") == 50

    # Primary-source accuracy in mechanism_hypotheses (GAN Prop. 2 & 2 JSD; Larsen PMLR 195:450-468).
    gan = next(r for r in tables.mechanism_hypotheses.rows if "GAN" in r.id)
    assert "Prop. 2" in gan.failure_mode
    assert "2 JSD" in str(gan.details.get("evidence_changing_prediction", ""))
    larsen = next(r for r in tables.mechanism_hypotheses.rows if "LARSEN" in r.id)
    assert "450-468" in larsen.source

    # Every descriptive stat reconciles 5-state denominators AND matches p50 drilldown exactly.
    for row in tables.descriptive_style_stats.rows:
        na = row.missing_breakdown.get("STRUCTURALLY_NA", 0)
        fail = row.missing_breakdown.get("EXTRACTION_FAILED", 0)
        conf = row.missing_breakdown.get("EVIDENCE_CONFLICT", 0)
        assert row.total_n == row.applicable_n + na
        assert row.applicable_n == row.resolved_n + fail + conf
        drill = (row.details or {}).get("quantile_record_drilldown")
        if isinstance(drill, dict) and "p50" in drill and row.value is not None:
            assert drill["p50"]["value"] == pytest.approx(row.value, abs=1e-3)


def test_v13_venue_registry_covers_icml2027_colt2027_neurips2026_jmlr() -> None:
    icml = resolve_venue_policy("icml_2027_initial")
    assert icml is not None
    assert icml.main_page_limit == 8
    assert icml.ai_disclosure_required is True
    assert icml.double_blind_required is True

    colt = resolve_venue_policy("colt_2027_initial")
    assert colt is not None
    assert colt.main_page_limit == 12
    assert colt.layout == "single_column"
    assert colt.double_blind_required is True
    assert colt.style_package_patterns == []  # Do not hard-block on unannounced 2027 package name
    assert any("AI" in s.name for s in colt.optional_sections)
    import re
    ai_spec = next(s for s in colt.optional_sections if "AI" in s.name)
    assert any(re.search(pat, "\n\\section*{AI usage}\nWe used GPT for editing.", re.I) for pat in ai_spec.section_patterns)
    assert "learningtheory.org/colt2027/cfp.html" in colt.official_sources[0]
    assert resolve_venue_policy("colt") == colt

    neurips = resolve_venue_policy("neurips_2026_initial")
    assert neurips is not None
    assert neurips.main_page_limit == 9
    assert neurips.double_blind_required is True

    jmlr = resolve_venue_policy("jmlr_article")
    assert jmlr is not None
    assert jmlr.main_page_limit is None
    assert jmlr.total_page_soft_warning == 35


def test_api_v13_knowledge_tables_endpoint() -> None:
    client = TestClient(create_app())
    resp = client.get("/api/v13/knowledge-tables")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schema_version"] == "13.0"
    assert len(body["official_venue_rules"]["rows"]) == 7
    assert len(body["descriptive_style_stats"]["rows"]) == 88
    assert len(body["mechanism_hypotheses"]["rows"]) >= 5
    assert body["reader_tested_interventions"]["rows"] == []
    assert body["reader_tested_interventions"]["status"] == "HUMAN_UNVERIFIED"


def test_forbid_simulated_human_interventions_and_bare_transfer_counts() -> None:
    # 1. Knowledge table rejects INTERNAL_SIMULATION_ONLY, LOGICAL_SEPARATION_INTERNAL_SIMULATION, SIMULATED_ONLY.
    for bad_ev in ("INTERNAL_SIMULATION_ONLY blind cold read", "LOGICAL_SEPARATION_INTERNAL_SIMULATION", "SIMULATED_ONLY run"):
        with pytest.raises(ValidationError):
            ReaderTestedIntervention(
                id="SIM-01",
                source="blind_cold_read_archive.json",
                intervention="Hook rewrite",
                reader_group="LLM Stratum 1",
                readers_n=4,
                status="HUMAN_VERIFIED",
                outcome="PARTIAL_WIN",
                evidence=bad_ev,
            )

    # 2. Channels board refuses HUMAN_VERIFIED for bare transfer_total=1 AND for accuracy tagged INTERNAL_SIMULATION_ONLY.
    for bad_role in (
        {"ml_researcher": {"transfer_total": 1}},
        {"A": {"transfer_total": 1, "transfer_accuracy": 1, "status": "INTERNAL_SIMULATION_ONLY"}},
    ):
        board = evaluate_four_channel_board(
            original_sha256="a" * 64,
            candidate_sha256="b" * 64,
            mechanical=MechanicalCheckSummary(),
            scientific=ScientificFidelityEvidence(checked_claims=12, evidence_pointer="verify_all.json"),
            heldout_records=[
                HeldOutEvalRecord(
                    paper_id="unseen_01",
                    is_unseen_paper=True,
                    isolation_mode="LOGICAL_SEPARATION_INTERNAL_SIMULATION",
                    outcome="ORIGINAL_WINS",
                    verbatim_evidence=["Original kept exact qualifier."],
                )
            ],
            human_reader=HumanReaderEvidence(enrolled_human_readers=1, by_reader_role=bad_role),
        )
        assert board.composite_total_score_banned is True
        assert board.human_effect_status == "HUMAN_UNVERIFIED"
        assert board.axes.reader_outcomes == "HUMAN_UNVERIFIED"
        assert board.simulated_eval_status == "ORIGINAL_WINS"
        assert "KEEP ORIGINAL" in board.recommendation


def test_gate3_rejects_arbitrary_positive_numbers_and_unbound_aggregate_pass(tmp_path: Path) -> None:
    src = tmp_path / "paper.md"
    src.write_text("# Intro\n\nWe use a trial in order to test a hypothesis.\n", encoding="utf-8")
    svc = PaperStudioService()
    proj = svc.open_project(src, project_dir=tmp_path / "proj.paperproject")
    st = svc.get_state(proj.id)
    node = next(n for n in st.nodes if n.type == "paragraph")
    anc = svc.make_anchor(proj.id, node.id, 0, len(node.text))
    st = svc.add_proposals(
        proj.id,
        [
            Proposal(
                id="P1",
                kind="replace",
                category="Clarity",
                severity="low",
                evidence_source="author",
                title="Clarify",
                why_hard_to_read="Brief",
                how_revised="Sharper",
                source_anchors=[anc],
                suggested_ops=[PatchOp(op="replace", anchor=anc, new_text="We use a trial to test a hypothesis.")],
            )
        ],
    )
    from hashlib import sha256 as _sha256

    m_sha = _sha256(json.dumps(sorted((f.path, f.sha256) for f in st.files), ensure_ascii=False).encode()).hexdigest()
    good_after_sha = _sha256(b"We use a trial to test a hypothesis.").hexdigest()
    # Arbitrary positive numeric score MUST NOT vote pass.
    assert select_safe_pass_proposals(st, scores={"P1": 0.01})[0] == {}
    assert select_safe_pass_proposals(st, scores={"P1": 10.0})[0] == {}
    assert select_safe_pass_proposals(st, scores={"P1": True}, require_binding=True)[0] == {}
    # Bare scientific_fidelity_pass_all=True with 0 per-harness votes MUST NOT pass.
    assert select_safe_pass_proposals(
        st,
        gate3_report={"by_proposal_id": {"P1": {"scientific_fidelity_pass_all": True}}},
    )[0] == {}
    # Unbound report, forged proposal_hash, forged candidate_hash, or revision_id without manuscript_sha256 MUST FAIL.
    for forged in (
        {"by_proposal_id": {"P1": {"scores_by_harness": {"judge1": {"scientific_fidelity_pass": True}}}}},
        {"manuscript_sha256": m_sha, "by_proposal_id": {"P1": {"proposal_hash": "0" * 64, "scores_by_harness": {"judge1": {"scientific_fidelity_pass": True}}}}},
        {"manuscript_sha256": m_sha, "by_proposal_id": {"P1": {"candidate_hash": "0" * 64, "scores_by_harness": {"judge1": {"scientific_fidelity_pass": True}}}}},
        {"project_revision_id": st.project_revision_id, "by_proposal_id": {"P1": {"after_sha256": good_after_sha, "scores_by_harness": {"judge1": {"scientific_fidelity_pass": True}}}}},
    ):
        assert select_safe_pass_proposals(st, gate3_report=forged, require_binding=True)[0] == {}
    # Properly bound manuscript_sha256 + recomputed after_sha256 + per-harness vote PASSES!
    valid = {
        "manuscript_sha256": m_sha,
        "by_proposal_id": {
            "P1": {
                "after_sha256": good_after_sha,
                "scores_by_harness": {"judge1": {"scientific_fidelity_pass": True}},
            }
        },
    }
    assert select_safe_pass_proposals(st, gate3_report=valid, require_binding=True)[0] == {"P1": "accept"}

    # Strict mode omitting gate3_report completely MUST NEVER auto-accept!
    assert select_safe_pass_proposals(st, require_binding=True)[0] == {}
    assert select_safe_pass_proposals(st, require_binding=True, require_gate3=False)[0] == {}

    # Native _save_score_report: untouched passes, but tampering ONLY candidate_hash to 64 zeros
    # MUST be rejected across direct selector, CLI batch-decide, and Web batch-decide!
    from paperstudio.editorial.pipeline import LLMPerEditScoreBatch, LLMPerEditScoreItem
    from typer.testing import CliRunner
    from paperstudio.cli import app as cli_app

    batch = LLMPerEditScoreBatch(
        summary_zh="ok",
        summary_en="ok",
        items=[
            LLMPerEditScoreItem(
                proposal_id="P1",
                scientific_fidelity_pass=True,
                scientific_fidelity_score=5.0,
                curiosity_and_pull_score=4.5,
                coherence_fit_score=4.5,
                voice_naturalness_score=4.5,
                verdict="strong_upgrade",
                evidence_status="verified",
                rationale_zh="ok",
                rationale_en="ok",
            )
        ],
    )
    native_report = PaperAnalysisPipeline._save_score_report(st, [("h1::native", batch)], required_harness_count=1)
    assert select_safe_pass_proposals(st, gate3_report=native_report, require_binding=True)[0] == {"P1": "accept"}

    tampered = dict(native_report)
    tampered["candidate_hash"] = "0" * 64
    assert select_safe_pass_proposals(st, gate3_report=tampered, require_binding=True)[0] == {}

    # Persist tampered report and verify BOTH CLI and Web reject it!
    score_path = Path(st.project.project_dir) / "artifacts" / "analysis" / "per_edit_scores.json"
    score_path.parent.mkdir(parents=True, exist_ok=True)
    score_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")

    runner = CliRunner()
    cli_tampered = runner.invoke(cli_app, ["batch-decide", str(st.project.project_dir), "--accept-pass"])
    assert cli_tampered.exit_code == 0
    assert "已采纳 0 处修改" in cli_tampered.stdout

    client = TestClient(create_app(svc))
    web_tampered = client.post(
        f"/api/projects/{proj.id}/proposals/batch-decide",
        json={"accept_all_pass": True, "decisions": {}},
    )
    assert web_tampered.status_code == 200
    assert web_tampered.json()["updated_count"] == 0

    # Untouched genuine native report passes Web batch-decide!
    score_path.write_text(json.dumps(native_report, ensure_ascii=False), encoding="utf-8")
    web_valid = client.post(
        f"/api/projects/{proj.id}/proposals/batch-decide",
        json={"accept_all_pass": True, "decisions": {}},
    )
    assert web_valid.status_code == 200
    assert web_valid.json()["updated_count"] == 1

    # Accepted candidate preflight MUST report gate3_stale_count == 0 when evaluation_status == COMPLETE!
    from paperstudio.v10.orchestrator import ReconstructionOrchestrator

    orch = ReconstructionOrchestrator(svc)
    acc_pkt = orch.accepted_score_packet(proj.id, compile_pdf=False)
    acc_payload = {
        "evaluation_run_id": acc_pkt["evaluation_run_id"],
        "candidate_hash": acc_pkt["candidate_hash"],
        "manuscript_sha256": acc_pkt["manuscript_sha256"],
        "proposal_hashes": acc_pkt["proposal_hashes"],
        "required_harness_count": 1,
        "summary_zh": "ok",
        "summary_en": "ok",
        "items": [
            {
                "proposal_id": "P1",
                "scientific_fidelity_pass": True,
                "scientific_fidelity_score": 5.0,
                "curiosity_and_pull_score": 4.5,
                "coherence_fit_score": 4.5,
                "voice_naturalness_score": 4.5,
                "verdict": "strong_upgrade",
                "evidence_status": "verified",
                "rationale_zh": "ok",
                "rationale_en": "ok",
            }
        ],
    }
    orch.ingest_accepted_scores(proj.id, acc_payload)
    preflight = svc.get_export_preflight(proj.id)
    assert preflight["evaluation_status"] == "COMPLETE"
    assert preflight["gate3_stale_count"] == 0
    assert preflight["gate3_fail_count"] == 0
    assert preflight["gate3_unscored_count"] == 0
    assert not any(str(r.get("code", "")).startswith("gate3") for r in preflight.get("blocking_reasons", []))


def test_human_reader_mixed_simulation_and_flag_types_blocked() -> None:
    stats = {"transfer_total": 1, "transfer_accuracy": 1.0}
    mech = MechanicalCheckSummary()
    for hr in (
        HumanReaderEvidence(enrolled_human_readers=1, outcome="PARTIAL_WIN", by_reader_role={"INTERNAL_SIMULATION_ONLY": stats}),
        HumanReaderEvidence(enrolled_human_readers=1, outcome="PARTIAL_WIN", by_reader_role={"A": stats}, delayed_recall_notes=["INTERNAL_SIMULATION_ONLY"]),
        HumanReaderEvidence(enrolled_human_readers=1, outcome="PARTIAL_WIN", delayed_recall_notes=["INTERNAL_SIMULATION_ONLY", "Remembered main theorem"]),
        HumanReaderEvidence(enrolled_human_readers=1, outcome="PARTIAL_WIN", by_reader_role={"A": {**stats, "is_simulated": 1}}),
        HumanReaderEvidence(enrolled_human_readers=1, outcome="PARTIAL_WIN", by_reader_role={"A": {**stats, "is_simulated": "true"}}),
        HumanReaderEvidence(enrolled_human_readers=1, outcome="PARTIAL_WIN", by_reader_role={"A": {**stats, "human_verified": "false"}}),
    ):
        board = evaluate_four_channel_board(original_sha256="a" * 64, candidate_sha256="b" * 64, mechanical=mech, human_reader=hr)
        assert board.human_effect_status == "HUMAN_UNVERIFIED"
        assert board.axes.reader_outcomes == "HUMAN_UNVERIFIED"
    # Clean real human evidence with benign is_simulated=False still verifies!
    clean_hr = HumanReaderEvidence(
        enrolled_human_readers=1,
        outcome="PARTIAL_WIN",
        by_reader_role={"A": {**stats, "is_simulated": False, "human_verified": True}},
        delayed_recall_notes=["Reader independently recalled the swap intuition after 48h."],
    )
    clean_board = evaluate_four_channel_board(original_sha256="a" * 64, candidate_sha256="b" * 64, mechanical=mech, human_reader=clean_hr)
    assert clean_board.human_effect_status == "HUMAN_VERIFIED"
    assert clean_board.axes.reader_outcomes == "PARTIAL_WIN"


def test_comparison_pdf_is_isolated_from_root_diagnostics_and_rendered_ids(tmp_path: Path) -> None:
    import pymupdf as fitz
    from paperstudio.editorial.diagnostics import detect_internal_contradictions

    def _make_pdf(path: Path, text: str) -> None:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), text, fontsize=11)
        doc.save(str(path))
        doc.close()

    orig_pdf = tmp_path / "orig.pdf"
    comp_pdf = tmp_path / "comp.pdf"
    _make_pdf(orig_pdf, "1. Introduction\n\nWe find a nonsignificant effect (p = 4.2e-1).")
    _make_pdf(comp_pdf, "1. Introduction\n\nWe show that all tests yield p < 5e-2.")

    svc = PaperStudioService()
    proj = svc.open_project(orig_pdf, project_dir=tmp_path / "cmp.paperproject", compare_path=comp_pdf)
    st_raw = svc.get_state(proj.id)
    # Positive control: WITHOUT isolation, mixing root + comparison nodes DOES trigger an internal contradiction!
    assert len(detect_internal_contradictions(st_raw.nodes)) >= 1

    pipe = PaperAnalysisPipeline()
    pipe.run(svc, proj.id, AnalysisConfig(provider="offline"))
    st = svc.get_state(proj.id)
    # Comparison PDF must NEVER leak contradictions or claims into root analysis.
    assert len(st.claims) == 1
    assert all("comparison/" not in (next((f.path for f in st.files if f.id == c.anchors[0].source_file_id), "")) for c in st.claims if c.anchors)
    assert not any(p.category == "internal_contradiction" for p in st.proposals)
    # Read-only comparison PDF hits MUST NOT be marked as rendered target edits.
    assert st.rendered_proposal_ids == []
    assert st.rendered_compile_mode is None

    # API state & load return root-only word counts and exact rendered PDF digests.
    client = TestClient(create_app(svc))
    resp = client.get(f"/api/projects/{proj.id}/state")
    assert resp.status_code == 200
    body = resp.json()
    assert body["metrics"]["word_count"] <= 12  # root only, NOT root + comparison (~23w)
    digests = body["pdf_digests"]
    assert digests["before"] is not None and len(digests["before"]) == 64
    assert digests["after"] is not None and len(digests["after"]) == 64
    assert digests["before"] != digests["after"]
    assert digests["after_role"] == "comparison_reference"
    assert json.dumps(digests)  # JSON-serializable

    # CLI blind probe AND Web blind probe MUST BOTH exclude comparison PDF text!
    from typer.testing import CliRunner
    from paperstudio.cli import app as cli_app

    cli_probe_dir = tmp_path / "cli_probes"
    cli_res = CliRunner().invoke(cli_app, ["blind", "probe", str(st.project.project_dir), str(cli_probe_dir)])
    assert cli_res.exit_code == 0, cli_res.stdout
    cli_p01 = (cli_probe_dir / "inputs" / "P01_30s.txt").read_text(encoding="utf-8")
    assert "4.2e-1" in cli_p01
    assert "5e-2" not in cli_p01

    web_probe_resp = client.post(f"/api/projects/{proj.id}/probe", json={})
    assert web_probe_resp.status_code == 200
    web_p01 = web_probe_resp.json()["probes"]["P01_30s.txt"]
    assert "4.2e-1" in web_p01
    assert "5e-2" not in web_p01

    # Comparison PDF macro overrides MUST NOT overwrite primary manuscript LaTeX macros!
    from paperstudio.server.app import _extract_latex_macros

    orig_macro_pdf = tmp_path / "orig_macro.pdf"
    comp_macro_pdf = tmp_path / "comp_macro.pdf"
    _make_pdf(orig_macro_pdf, r"1. Intro. We work over $\R^d$.")
    _make_pdf(comp_macro_pdf, r"\renewcommand{\R}{FAKE} 1. Intro.")
    proj_m = svc.open_project(orig_macro_pdf, project_dir=tmp_path / "cmp_macro.paperproject", compare_path=comp_macro_pdf)
    macros = _extract_latex_macros(svc.get_state(proj_m.id))
    assert macros["\\R"] == "\\mathbb{R}"

    # Gate 3 preview AND accepted score packets MUST exclude comparison PDF from merged_manuscript_context!
    from paperstudio.v10.orchestrator import ReconstructionOrchestrator

    proj_s = svc.open_project(orig_pdf, project_dir=tmp_path / "cmp_score.paperproject", compare_path=comp_pdf)
    st_s = svc.get_state(proj_s.id)
    root_node = next(n for n in st_s.nodes if "4.2e-1" in n.text)
    idx_find = root_node.text.index("We find")
    anc_find = svc.make_anchor(proj_s.id, root_node.id, idx_find, idx_find + len("We find"))
    svc.add_proposals(
        proj_s.id,
        [
            Proposal(
                id="P_FIND",
                kind="replace",
                category="Clarity",
                severity="low",
                evidence_source="author",
                title="Tighten verb",
                why_hard_to_read="Vague",
                how_revised="Sharper",
                source_anchors=[anc_find],
                suggested_ops=[PatchOp(op="replace", anchor=anc_find, new_text="We report")],
            )
        ],
    )
    prev_pkt = pipe.export_native_packet(svc, proj_s.id, stage="score")
    assert len(prev_pkt["pairs"]) == 1
    assert "We report a nonsignificant effect (p = 4.2e-1)." in prev_pkt["merged_manuscript_context"]
    assert "5e-2" not in prev_pkt["merged_manuscript_context"]

    svc.decide_proposal(proj_s.id, "P_FIND", "accept")
    acc_pkt = ReconstructionOrchestrator(svc).accepted_score_packet(proj_s.id, compile_pdf=False)
    assert len(acc_pkt["pairs"]) == 1
    assert "We report a nonsignificant effect (p = 4.2e-1)." in acc_pkt["merged_manuscript_context"]
    assert "5e-2" not in acc_pkt["merged_manuscript_context"]

    # Web /v9-audit MUST NOT expand comparison files even if root contains literal \input{comparison/reconstruction.md}!
    orig_inc_pdf = tmp_path / "orig_inc.pdf"
    comp_inc_pdf = tmp_path / "comp_inc.pdf"
    _make_pdf(orig_inc_pdf, r"1. Intro. Literal ref \input{comparison/reconstruction.md} p = 4.2e-1.")
    _make_pdf(comp_inc_pdf, "1. Intro. Comparison secret p < 5e-2.")
    proj_inc = svc.open_project(orig_inc_pdf, project_dir=tmp_path / "cmp_inc.paperproject", compare_path=comp_inc_pdf)
    v9_resp = client.get(f"/api/projects/{proj_inc.id}/v9-audit")
    assert v9_resp.status_code == 200
    v9_body = v9_resp.json()
    assert not any("comparison/" in f for f in v9_body["baseline_before"].get("included_files", []))
    assert not any("comparison/" in f for f in v9_body["baseline_after"].get("included_files", []))
    assert "5e-2" not in json.dumps(v9_body)
