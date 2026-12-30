"""Tests for curated exemplar corpus, SQLite FTS5 retrieval, and editorial profiles."""

from __future__ import annotations

from paperstudio.corpus.profiles import get_editorial_brief
from paperstudio.corpus.store import ExemplarCorpus, RetrievalQuery


def test_corpus_loads_curated_and_legacy_tiers_separately():
    corpus = ExemplarCorpus()
    stats = corpus.stats()
    # v8.0: All 134 verified classics (110 prior + 24 new 2025-2026 Awards & Nature/Science AI4S)
    # completed independent 4-pass dual-model close-reading adjudication -> tier curated_v4 / dual_verified!
    assert stats["by_tier"]["curated_v4"] == 134
    assert stats["by_tier"].get("curated_v7_batch", 0) == 0
    assert stats["by_tier"]["legacy_v3_reading"] == 15
    assert stats["by_tier"]["legacy_v3_award"] == 45
    assert stats["total"] == 194

    # Verify latest 2025-2026 award winners, Nature/Science landmarks, AND Mount Rushmore landmarks are loaded cleanly
    l01 = corpus.get("L01")
    assert l01 is not None and l01.tier == "curated_v4" and "Succinct" in l01.title
    assert corpus.get("V3_L01") is not None and corpus.get("V3_L01").tier == "legacy_v3_award"
    for latest_id in ("L01", "L03", "L07", "L08", "L10", "L13", "L14", "L17", "L18", "L19", "A01", "A04", "A15", "S01", "S04"):
        rec = corpus.get(latest_id)
        assert rec is not None and rec.status == "dual_verified"
    for landmark_id in ("M01", "M02", "M03", "M05", "M06", "M08", "M09", "M13"):
        rec = corpus.get(landmark_id)
        assert rec is not None and rec.status == "dual_verified"

    # Check primary-source provenance on ALL 134 curated_v4 records
    for rec in corpus.list_all(tier="curated_v4"):
        assert rec.status == "dual_verified"
        assert len(rec.pdf_sha256) == 64
        assert rec.source_url.startswith("http")
        assert rec.verified_quote
        assert rec.transferable_move
        assert rec.when_it_fails


def test_problem_driven_retrieval_and_honest_empty_result():
    corpus = ExemplarCorpus()
    res = corpus.retrieve(
        RetrievalQuery(
            bottleneck_tags=["proxy_vs_real_metric"],
            paper_type="systems",
            domain="systems",
            limit=5,
        )
    )
    ids = [h.exemplar.id for h in res.hits]
    assert "E03" in ids  # FlashAttention

    # Unmatched niche query returns empty honestly rather than forcing ResNet/GAN
    empty = corpus.retrieve(
        RetrievalQuery(
            bottleneck_tags=["nonexistent_synthetic_tag_xyz"],
            query_text="zzzzqzxv_impossible_token",
            limit=5,
            min_score=0.5,
        )
    )
    assert empty.hits == []
    assert empty.empty_reason is not None


def test_editorial_profiles_differentiate_types_domains_and_venues():
    b_theory = get_editorial_brief("theory", "optimization", "COLT")
    b_arch = get_editorial_brief("architecture", "vision", "CVPR")
    b_mech = get_editorial_brief("mechanism", "generative", "ICLR")
    b_unknown = get_editorial_brief("theory", "general", "UNKNOWN_CONF")

    assert b_theory["type_guidance"]["entry"] != b_arch["type_guidance"]["entry"]
    assert b_arch["domain_focus"] != b_mech["domain_focus"]
    assert b_theory["venue_guidance"] != b_arch["venue_guidance"]
    assert b_unknown["fallbacks"]["venue"] is True
    assert b_theory["fallbacks"]["venue"] is False
