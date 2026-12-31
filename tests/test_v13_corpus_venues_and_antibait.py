"""Paper Studio v13 integration tests for the 4 separated knowledge tables, COLT/ICML/NeurIPS/JMLR venue rules, and anti-bait governance."""

from __future__ import annotations

from fastapi.testclient import TestClient

from paperstudio import __version__
from paperstudio.corpus.knowledge import load_knowledge_tables
from paperstudio.evaluation.channels import (
    HeldOutEvalRecord,
    HumanReaderEvidence,
    MechanicalCheckSummary,
    ScientificFidelityEvidence,
    evaluate_four_channel_board,
)
from paperstudio.server.app import create_app
from paperstudio.venue.registry import resolve_venue_policy


def test_version_is_v13() -> None:
    assert __version__ == "13.0.0"


def test_shipped_v13_four_knowledge_tables_validate_strictly() -> None:
    tables = load_knowledge_tables()
    assert len(tables.official_venue_rules.rows) == 7
    assert len(tables.descriptive_style_stats.rows) == 88
    assert len(tables.mechanism_hypotheses.rows) == 5
    # No real human trials have been enrolled yet -> MUST stay empty & HUMAN_UNVERIFIED.
    assert tables.reader_tested_interventions.rows == []
    assert tables.reader_tested_interventions.human_status == "HUMAN_UNVERIFIED"

    venues_present = {(r.venue, r.year) for r in tables.official_venue_rules.rows}
    assert ("ICML", 2027) in venues_present
    assert ("COLT", 2027) in venues_present
    assert ("NeurIPS", 2026) in venues_present
    assert ("JMLR", 2026) in venues_present

    # Every descriptive stat reconciles total_n / applicable_n / measurable_n + verified_absent_n + missing_breakdown.
    for row in tables.descriptive_style_stats.rows:
        na = row.missing_breakdown.get("STRUCTURALLY_NA", 0)
        fail = row.missing_breakdown.get("EXTRACTION_FAILED", 0)
        conf = row.missing_breakdown.get("EVIDENCE_CONFLICT", 0)
        assert row.total_n == row.applicable_n + na
        assert row.applicable_n == row.resolved_n + fail + conf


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
    assert len(body["mechanism_hypotheses"]["rows"]) == 5
    assert body["reader_tested_interventions"]["rows"] == []
    assert body["reader_tested_interventions"]["status"] == "HUMAN_UNVERIFIED"


def test_anti_bait_four_channel_board_forbids_composite_and_allows_original_wins() -> None:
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
        human_reader=HumanReaderEvidence(enrolled_human_readers=0),
    )
    assert board.composite_total_score_banned is True
    assert board.human_effect_status == "HUMAN_UNVERIFIED"
    assert board.axes.reader_outcomes == "HUMAN_UNVERIFIED"
    assert board.simulated_eval_status == "ORIGINAL_WINS"
    assert "KEEP ORIGINAL" in board.recommendation
