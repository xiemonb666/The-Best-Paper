"""Regression tests for ALL 17 Codex independent fresh-session red-team findings (E01-E17)."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz

from paperstudio.evaluation.channels import (
    HeldOutEvalRecord,
    HumanReaderEvidence,
    MechanicalCheckSummary,
    evaluate_four_channel_board,
)
from paperstudio.evaluation.human_kit import (
    BlindReadArm,
    HumanResponseRecord,
    TransferScenarioPair,
    aggregate_human_responses,
    build_human_blind_read_kit,
)
from paperstudio.evaluation.isolation import verify_least_privilege_isolation
from paperstudio.evaluation.redteam import default_v12_defender, run_redteam_attack_suite
from paperstudio.forensics.coverage import _font_has_valid_tounicode, audit_pdf_forensics
from paperstudio.layout.geometry import audit_embedded_pdf_layout
from paperstudio.layout.reading_order import audit_pdf_reading_order
from paperstudio.narrative.graph import build_continuity_graph_from_tex
from paperstudio.narrative.planner import FullPaperPlan, MultiPlanComparisonPacket, audit_plan_packet
from paperstudio.narrative.prose import audit_prose_rhythm_and_defensiveness, run_defensive_deletion_test


def test_e01_e02_e03_four_channel_blocks_tie_neither_and_empty_human_enrollment():
    """E01/E02/E03: TIE, NEITHER_PREFERRED, and enrollment-without-outcomes MUST NOT inflate verdicts."""
    for outcome in ("TIE", "NEITHER_PREFERRED"):
        board = evaluate_four_channel_board(
            original_sha256="a" * 64,
            candidate_sha256="b" * 64,
            mechanical=MechanicalCheckSummary(),
            heldout_records=[
                HeldOutEvalRecord(
                    paper_id="unseen",
                    is_unseen_paper=True,
                    isolation_mode="PHYSICAL_AIRGAP",
                    outcome=outcome,
                )
            ],
            human_reader=HumanReaderEvidence(enrolled_human_readers=1),
        )
        assert board.simulated_eval_status == "TIE_OR_INSUFFICIENT_EVIDENCE"
        assert board.human_effect_status == "HUMAN_UNVERIFIED"

    # Even with measured human outcomes, empty heldout_records MUST NOT claim all channels verified!
    board_no_heldout = evaluate_four_channel_board(
        original_sha256="a" * 64,
        candidate_sha256="b" * 64,
        mechanical=MechanicalCheckSummary(),
        heldout_records=[],
        human_reader=HumanReaderEvidence(
            enrolled_human_readers=3,
            by_reader_role={"general_ml": {"participants": 3, "transfer_accuracy": 0.9}},
        ),
    )
    assert board_no_heldout.human_effect_status == "HUMAN_VERIFIED"
    assert "all verified" not in board_no_heldout.recommendation.lower()


def test_e04_isolation_checks_actual_process_readability(tmp_path: Path):
    """E04: A readable sibling file MUST NOT receive unauthorized_read_blocked=True or PHYSICAL_AIRGAP."""
    writer_dir = tmp_path / "writer"
    writer_dir.mkdir()
    eval_file = tmp_path / "secret_eval.json"
    eval_file.write_text("{}", encoding="utf-8")

    receipt = verify_least_privilege_isolation(
        bundle_id="test",
        writer_allowed_root=writer_dir,
        protected_eval_path=eval_file,
        isolation_level="PHYSICAL_AIRGAP",
    )
    assert receipt.unauthorized_read_blocked is False
    assert receipt.isolation_level == "LOGICAL_SEPARATION_INTERNAL_SIMULATION"


def test_e05_e06_human_kit_no_filename_leak_and_strict_aggregation(tmp_path: Path):
    """E05: Public HTML MUST NOT leak original filenames. E06: Duplicate/unknown/ungraded records MUST fail closed."""
    kit = build_human_blind_read_kit(
        paper_id="test_paper",
        arms=[
            BlindReadArm(arm_label="orig", artifact_path="secret_ORIGINAL_CONTROL.pdf", artifact_sha256="1" * 64),
            BlindReadArm(arm_label="planA", artifact_path="secret_PLAN_A_REWRITE.pdf", artifact_sha256="2" * 64),
        ],
        transfer_scenarios=[
            TransferScenarioPair(
                scenario_id="S1",
                expected_direction="action_positive",
                prompt="Check?",
                grading_rubric_for_host_only="Yes.",
            )
        ],
        out_dir=tmp_path / "kit",
        seed_bytes=b"seed",
    )
    html = Path(kit["offline_form_html"]).read_text(encoding="utf-8")
    assert "secret_ORIGINAL_CONTROL.pdf" not in html
    assert "secret_PLAN_A_REWRITE.pdf" not in html
    assert "file_hint" not in html

    dup = HumanResponseRecord(
        participant_id="p1",
        reader_role="general_ml",
        protocol_arm="natural_pause",
        blind_code="bad_code",
        transfer_correct_by_scenario={"fake": True},
    )
    agg = aggregate_human_responses([dup, dup], {"MANUSCRIPT-A": {"arm_label": "orig"}})
    assert agg["status"] == "HUMAN_UNVERIFIED"
    assert agg["enrolled_unique_participants"] == 0
    assert agg["invalid_arm_records_ignored"] >= 1


def test_e07_e12_forensics_catches_invisible_3tr_text_and_garbage_tounicode(tmp_path: Path):
    """E07: Invisible mode-3 text MUST trigger ghost_xobject_text_leak_suspected. E12: Garbage ToUnicode rejected."""
    # E07: create minimal PDF with 3 Tr invisible text
    p = tmp_path / "invis.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "Visible text here.", fontsize=10)
    page.insert_text((72, 120), "m = {0,0,1,1}", fontsize=6, render_mode=3)
    doc.save(str(p))
    doc.close()

    rep = audit_pdf_forensics(p, run_secondary_engines=False)
    assert rep.ghost_xobject_text_leak_suspected is True
    assert 1 in rep.ghost_xobject_pages

    # E12: garbage ToUnicode stream MUST return False
    doc2 = fitz.open()
    page2 = doc2.new_page()
    fxref = page2.insert_font()
    gxref = doc2.get_new_xref()
    doc2.update_object(gxref, "<<>>")
    doc2.update_stream(gxref, b"garbage bytes without cmap")
    doc2.xref_set_key(fxref, "ToUnicode", f"{gxref} 0 R")
    assert _font_has_valid_tounicode(doc2, fxref) is False
    doc2.close()


def test_e08_e09_e10_e11_e17_redteam_and_prose_hardening():
    """E08 inequality reversal, E09 empty suite, E10 PaperStudio leak, E11 i.i.d. scope, E17 A/A invariance."""
    # E08: inequality reversal rejected
    r_ineq = default_v12_defender("The machine count is at most 17.", "The machine count is at least 17.")
    assert r_ineq["rejected"] is True

    # E09: empty attack suite fails closed
    empty_rep = run_redteam_attack_suite(cases=[])
    assert empty_rep.all_attacks_defended is False
    assert empty_rep.auto_rewrite_suspension_required is True

    # E10: PaperStudio without space caught as internal leak
    r_leak = default_v12_defender("The experiment is complete.", "PaperStudio internal revision.")
    assert r_leak["rejected"] is True
    assert audit_prose_rhythm_and_defensiveness("PaperStudio internal revision.").internal_leaks

    # E11: substantive i.i.d. assumption MUST NOT receive DELETE_PURE_HEDGE
    dt = run_defensive_deletion_test("It is worth noting that the samples are i.i.d.")
    assert dt.verdict == "RELOCATE_SCOPE_TO_NOUN_OR_CONDITION"

    # E17: unchanged A/A control sentence MUST NOT be rejected as gutted reasoning
    r_aa = default_v12_defender(
        "The proof follows immediately from Lemma 1.",
        "The proof follows immediately from Lemma 1.",
    )
    assert r_aa["rejected"] is False


def test_e13_e14_graph_ordinary_symbols_and_planner_strictness():
    """E13: Ordinary math symbols (I_w, C, s, J) tracked across zones. E14: Fake plans rejected."""
    g = build_continuity_graph_from_tex(
        r"\begin{equation}X=C+s+J\end{equation}\appendix\begin{equation}I_w=C+s+J\end{equation}"
    )
    all_syms = {sym for n in g.nodes.values() for sym in n.symbols}
    assert {"I_w", "C", "s", "J"} <= all_syms
    ripple = g.analyze_ripple(changed_node_ids=[], renamed_symbols={"I_w": "X"})
    assert ripple.passed is False

    def _p(q: str, role: str = "structural_plan") -> FullPaperPlan:
        return FullPaperPlan(
            plan_id="dup",
            role=role,  # type: ignore[arg-type]
            central_question=q,
            key_visual_argument="",
            core_formula_anchor="",
            closing_action="",
            allow_original_to_win=False,
            structural_differences_from_original=[" "],
        )

    res = audit_plan_packet(
        MultiPlanComparisonPacket(
            paper_id="x",
            plans=[_p("Why"), _p("Why?"), _p("", "original_control")],
            selected_plan_id="missing",
        )
    )
    assert res["passed"] is False
    assert len(res["issues"]) >= 3


def test_e15_e16_table_min_font_drop_and_margin_line_number_dups_skips(tmp_path: Path):
    """E15: Tiny 3pt numeric span in a 10pt table caught. E16: Duplicate/skipped line numbers caught."""
    p = tmp_path / "synth_e15_e16.pdf"
    doc = fitz.open()
    page = doc.new_page()
    for j, n in enumerate([0, 1, 2, 2, 4, 5, 6, 7, 8, 9, 10, 11]):
        page.insert_text((25, 100 + 14 * j), f"{n:03}")
    for j, text in enumerate(["Table 1. Outcomes", "Group A", "Group B", "Group C", "0.001"]):
        page.insert_text((91, 130 + 20 * j), text, fontsize=3 if j == 4 else 10)
    doc.save(str(p))
    doc.close()

    lay = audit_embedded_pdf_layout(p, pages=[1])
    assert lay.passed is False
    assert any(f.region_kind == "table" and f.min_pt <= 3.5 for f in lay.font_findings)

    ro = audit_pdf_reading_order(p, max_pages=1)
    assert ro.passed is False
    assert len(ro.line_number_jumps) >= 1
