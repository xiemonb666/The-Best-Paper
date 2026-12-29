"""Unit tests for deterministic Best-Paper Benchmark Audit, Layout Profiler & Sentence Pull-Through X-Ray."""

from __future__ import annotations

from pathlib import Path

from paperstudio.editorial.best_paper_audit import (
    audit_against_best_paper_standard,
    build_sentence_pull_xray,
    measure_manuscript_full_profile,
)
from paperstudio.models import Anchor, StructuralNode


def _mk_node(nid: str, ntype: str, text: str, title: str | None = None, level: int = 1, caption: str = "") -> StructuralNode:
    meta = {"level": level}
    if caption:
        meta["caption"] = caption
    h = "0" * 64
    return StructuralNode(
        id=nid,
        type=ntype,
        text=text,
        title=title,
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
        metadata=meta,
    )


def _sample_nodes() -> list[StructuralNode]:
    return [
        _mk_node(
            "n_abs",
            "abstract",
            "Deeper neural networks can strictly represent shallower ones. Yet why do deeper plain networks suffer higher training error? We resolve this paradox with residual connections.",
        ),
        _mk_node("n_s1", "section", "\\section{Introduction}", title="Introduction", level=1),
        _mk_node(
            "n_p1",
            "paragraph",
            "Deep networks have achieved strong empirical performance across vision benchmarks. Prior work studied initialization and normalization in depth (Smith, 2020; Jones, 2021). It is worth noting that we make no claim about every architecture.",
        ),
        _mk_node(
            "n_p2",
            "paragraph",
            "However, a surprising degradation paradox emerges when stacking layers: a 56-layer network has higher training error than a 20-layer one, even though a solution by construction exists. In this paper, we propose residual shortcuts to directly target the residual mapping. Figure 1 illustrates this contrast.",
        ),
        _mk_node(
            "n_p3",
            "paragraph",
            "Our main contributions are threefold: first, we diagnose the optimization bottleneck; second, we evaluate deep residual blocks on ImageNet. The rest of this paper is organized as follows: Section 2 reviews related work and Section 3 presents our method.",
        ),
        _mk_node(
            "n_fig1",
            "figure",
            "\\begin{figure}\\caption{Training and test error of 20-layer vs 56-layer plain networks on CIFAR-10, revealing that the deeper network has higher training error rather than overfitting.}\\end{figure}",
            caption="Training and test error of 20-layer vs 56-layer plain networks on CIFAR-10, revealing that the deeper network has higher training error rather than overfitting.",
        ),
        _mk_node("n_s2", "section", "\\section{Method}", title="Method", level=1),
        _mk_node(
            "n_m1",
            "paragraph",
            "To answer why optimization struggles to approximate the identity mapping, we ask how to reparameterize each block so zero weights recover the identity.",
        ),
        _mk_node("n_eq1", "equation", "y = F(x, W) + x"),
        _mk_node(
            "n_m2",
            "paragraph",
            "Notice that setting F=0 immediately recovers the identity map, letting gradient descent start near the shallower solution.",
        ),
        _mk_node("n_ref", "section", "\\section{References}", title="References", level=1),
        _mk_node("n_ref_body", "paragraph", "He et al., 2016. Vaswani et al., 2017."),
    ]


def test_manuscript_profile_intro_slots_and_acts() -> None:
    nodes = _sample_nodes()
    prof = measure_manuscript_full_profile(nodes, pdf_path=None)
    m = prof["metrics"]
    assert m["main_body_words"] > 120
    assert m["intro_total_words"] > 80
    assert m["intro_paragraph_count"] == 3
    assert m["first_tension_word_offset"] is not None
    assert m["first_visual_ref_word_offset"] is not None
    assert m["equation_pre_motivation_pct"] == 100.0
    assert m["section_bridge_rate_pct"] == 100.0
    slot_sum = sum(prof["intro_slots_pct"].values())
    assert 99.0 <= slot_sum <= 101.0
    assert prof["intro_slots_pct"]["curiosity_tension"] > 0
    assert prof["intro_slots_pct"]["roadmap_org"] > 0
    assert len(prof["act_tension_curve"]) == 5


def test_sentence_pull_xray_detects_hooks_and_drag() -> None:
    nodes = _sample_nodes()
    xray = build_sentence_pull_xray(nodes)
    summary = xray["summary"]
    assert summary["total_sentences_audited"] >= 10
    assert summary["pull_positive"] >= 3
    assert summary["pull_drag"] >= 1  # defensive hedging sentence in n_p1
    roles = {s["role"] for s in xray["sentences"]}
    assert "curiosity_hook" in roles
    assert "over_defense" in roles
    assert "visual_anchor" in roles


def test_audit_against_mock_benchmark_produces_comparisons_and_blueprint() -> None:
    nodes = _sample_nodes()
    fake_bm = {
        "groups": {
            "overall": {
                "label_zh": "全部顶会佳作",
                "n": 50,
                "metrics": {
                    "intro_total_words": {"q10": 600, "q25": 800, "median": 1000, "q75": 1300, "q90": 1600},
                    "intro_share_pct": {"q10": 10, "q25": 14, "median": 18, "q75": 24, "q90": 30},
                    "first_tension_word_offset": {"q10": 20, "q25": 40, "median": 85, "q75": 140, "q90": 220},
                    "main_body_figures": {"q10": 2, "q25": 4, "median": 6, "q75": 8, "q90": 12},
                    "fig1_area_pct": {"q10": 12, "q25": 18, "median": 24, "q75": 32, "q90": 42},
                    "fig1_width_pct": {"q10": 45, "q25": 70, "median": 82, "q75": 90, "q90": 95},
                    "caption_words_median": {"q10": 25, "q25": 40, "median": 55, "q75": 78, "q90": 110},
                },
                "rates": {"pct_fig1_page1": 52.0, "pct_fig1_page1_or_2": 84.0, "pct_fig1_in_intro": 76.0},
                "intro_slots_pct": {
                    "context_setup": 24.0,
                    "curiosity_tension": 22.0,
                    "core_idea_mechanism": 26.0,
                    "contributions_results": 18.0,
                    "roadmap_org": 5.0,
                    "inline_related_work": 5.0,
                },
                "act_tension_curve": [
                    {"act": i, "label_zh": f"Act {i}", "median_tension_per_1k": 14.0, "q25": 9.0, "q75": 20.0}
                    for i in range(1, 6)
                ],
            }
        },
        "core_laws": [{"id": "law1", "dimension": "curiosity", "title_zh": "测试规律", "headline_stat": "N=50", "mechanism_zh": "m", "when_to_break_law_zh": "b"}],
    }
    res = audit_against_best_paper_standard(nodes, paper_type="architecture", pdf_path=None, benchmarks_data=fake_bm)
    assert res["benchmark_available"] is True
    assert res["benchmark_sample_n"] == 50
    assert len(res["metric_comparisons"]) >= 15
    assert len(res["intro_slot_comparison"]) == 6
    assert len(res["act_tension_comparison"]) == 5
    assert len(res["core_laws"]) == 1


def test_real_pdf_measurement_if_available() -> None:
    import os

    raw = os.environ.get("PAPERSTUDIO_HOLDOUT_PDF", "").strip()
    if not raw:
        return
    pdf_cand = Path(raw)
    if not pdf_cand.is_file():
        return
    prof = measure_manuscript_full_profile(_sample_nodes(), pdf_path=pdf_cand)
    assert prof["measurement_source"] == "pdf"
    assert prof["metrics"]["main_body_pages"] >= 8
    assert prof["metrics"]["fig1_page"] is not None
