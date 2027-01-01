"""Tests for v6.2 Whole-Manuscript Contextual Coherence Engine & Bidirectional Blind Panel."""

from __future__ import annotations

from pathlib import Path

from paperstudio.editorial.coherence import (
    RunningCoherenceLedger,
    audit_merged_manuscript_coherence,
    build_coherence_charter,
)
from paperstudio.eval.blind_lab import (
    create_bidirectional_blind_package,
    load_blind_review_report,
    save_blind_review_report,
    score_bidirectional_blind_panel,
)
from paperstudio.models import (
    Anchor,
    MergedBlock,
    MergedView,
    StructuralNode,
)


def _node(nid: str, ntype: str, text: str, title: str = "", level: int = 1, caption: str = "") -> StructuralNode:
    meta = {"level": level}
    if caption:
        meta["caption"] = caption
    raw_len = len(text.encode("utf-8"))
    return StructuralNode(
        id=nid,
        type=ntype,
        title=title,
        text=text,
        anchor=Anchor(
            source_file_id="f1",
            source_sha256="a" * 64,
            node_id=nid,
            char_start=0,
            char_end=len(text),
            byte_start=0,
            byte_end=raw_len,
            utf16_start=0,
            utf16_end=len(text),
            line_start=1,
            line_end=1,
            original_span_sha256="b" * 64,
        ),
        metadata=meta,
    )


def _merged(nodes: list[StructuralNode], overrides: dict[str, str]) -> MergedView:
    blocks = [
        MergedBlock(
            node_id=n.id,
            type=n.type,
            title=n.title,
            original_text=n.text,
            text=overrides.get(n.id, n.text),
            anchor=n.anchor,
        )
        for n in nodes
    ]
    return MergedView(mode="preview", files={"main.tex": "\n\n".join(b.text for b in blocks)}, blocks=blocks)


def test_coherence_charter_and_ledger_propagation() -> None:
    nodes = [
        _node("s1", "section", "\\section{Introduction}", title="Introduction"),
        _node("p1", "paragraph", "Deeper networks should train as easily as shallow ones, yet error increases."),
        _node("s2", "section", "\\section{Method}", title="Method"),
        _node("p2", "paragraph", "We introduce residual skip connections to resolve the degradation paradox."),
    ]
    narrative = {
        "core_scientific_question": "Why does training error rise with depth?",
        "signature_analogy_or_paradox": "Identity mapping exists, yet SGD fails to find it.",
        "lunch_retell_three_sentences": ["A.", "B.", "C."],
        "curiosity_pull_blueprint": [
            {
                "section_name": "Introduction",
                "curiosity_question_planted": "Why does depth hurt?",
                "payoff_moment": "Empirical degradation curve",
                "cliffhanger_to_next": "Can reparameterization fix optimization?",
            }
        ],
    }
    charter = build_coherence_charter(nodes, narrative, {})
    assert charter["central_question_thread"] == "Why does training error rise with depth?"
    assert charter["section_sequence"] == ["Introduction", "Method"]
    assert len(charter["section_handoff_contracts"]) == 1

    ledger = RunningCoherenceLedger(charter)
    ledger.record(
        id_hint="W1-1",
        node_id="p1",
        section_title="Introduction",
        kind="replace",
        issue_dimension="curiosity_tension",
        title="Sharpen paradox",
        what_changed="Placed identity expectation beside degradation error.",
        charm_hook="Why does adding layers worsen training error?",
        dependency_term="degradation paradox",
        takeaway_after="Optimization bottleneck, not overfitting.",
    )
    ledger.record(
        id_hint="W1-2",
        node_id="p2",
        section_title="Method",
        kind="replace",
        issue_dimension="over_defense",
        title="Trim hedge",
        what_changed="Removed 'it is worth noting that'.",
        charm_hook="",
        dependency_term="",
        takeaway_after="",
    )
    d = ledger.to_prompt_dict()
    assert len(d["active_curiosity_promises_to_pay_off"]) == 1
    assert len(d["anti_defense_voice_cleanups_keep_uniform"]) == 1
    assert d["thread_counts_so_far"]["curiosity_arc"] == 1


def test_coherence_detects_question_flood_caption_dup_and_dangling_anaphora() -> None:
    p_prev_orig = "Averaging three local linear fits can violate monotonicity across boundaries. Thus we do not always recover a surrogate that preserves convexity."
    p_next_orig = "To recover such a surrogate, we require a constrained spline estimator whose output always stays inside the convex cone."
    fig_orig = (
        "\\begin{figure}[t]\\caption{A synthetic calibration grid omitting one corner node with zero residual bias.}\\end{figure}"
    )
    p_after_fig = (
        "Consider piecewise linear probes on a uniform grid, and a sample containing every grid node except one corner with zero observed bias. "
        "The unique interpolating surrogate is the impulse at the missing corner, yet keeping one adjacent boundary probe suffices."
    )
    nodes = [
        _node("s1", "section", "\\section{Introduction}", title="Introduction"),
        _node("p1", "paragraph", p_prev_orig),
        _node("p2", "paragraph", p_next_orig),
        _node("f1", "figure", fig_orig, title="Grid Figure"),
        _node("p3", "paragraph", p_after_fig),
    ]

    # Inject all 3 AI regressions in merged preview!
    p1_broken = (
        "Can three local fits fail? What happens to simple averaging? Why does it break? "
        "For example, adjacent bins yield non-monotone slopes. Does that stay inside the cone? "
        "No! How many probes are needed? Why does that matter? What is the cost? "
        "Where does convexity fail? Can side constraints help? Is linear scaling possible?"
    )  # removed word 'surrogate' AND flooded 11 '?'!
    f1_dup = (
        "\\begin{figure}[t]\\caption{Consider piecewise linear probes on a uniform grid, and a sample containing every grid node except one corner with zero observed bias. "
        "The unique interpolating surrogate is the impulse at the missing corner, yet keeping one adjacent boundary probe suffices.}\\end{figure}"
    )
    mv = _merged(nodes, {"p1": p1_broken, "f1": f1_dup})
    audit = audit_merged_manuscript_coherence(nodes, mv, [], [])
    seam_types = {s["seam_type"] for s in audit["seams"]}
    assert "question_flood_ai_tone" in seam_types
    assert "dangling_anaphora" in seam_types
    assert "caption_body_duplication" in seam_types
    assert audit["coherence_score_pct"] < 80

    # Now verify clean surgical edit passes with zero of those seams!
    p1_clean = (
        "For instance, averaging three monotone linear fits over adjacent bins can bend upward at the seam. "
        "Thus we match every sample value, but not always a surrogate that preserves convexity."
    )
    f1_clean = (
        "\\begin{figure}[t]\\caption{Calibration grid counterexample: white circles are observed zero-bias nodes, dashed circle is the omitted corner, and the filled circle marks the single retained probe.}\\end{figure}"
    )
    mv_clean = _merged(nodes, {"p1": p1_clean, "f1": f1_clean})
    audit_clean = audit_merged_manuscript_coherence(nodes, mv_clean, [], [])
    clean_types = {s["seam_type"] for s in audit_clean["seams"]}
    assert "question_flood_ai_tone" not in clean_types
    assert "dangling_anaphora" not in clean_types
    assert "caption_body_duplication" not in clean_types


def test_bidirectional_blind_package_position_flip_and_factual_veto(tmp_path: Path) -> None:
    orig = "% paperstudio original draft\n\\section{Intro}\nWe prove $k \\ge 2^{cd}$."
    rev = "% paperstudio revised draft\n\\section{Intro}\nWe prove $k \\ge 2^{cd}$ with a concrete interval example."
    pkg = create_bidirectional_blind_package(orig, rev, tmp_path / "blind", manuscript_label="TestPaper")

    fwd_x = (tmp_path / "blind" / "forward" / "Manuscript_X.tex").read_text(encoding="utf-8")
    fwd_y = (tmp_path / "blind" / "forward" / "Manuscript_Y.tex").read_text(encoding="utf-8")
    swp_x = (tmp_path / "blind" / "swapped" / "Manuscript_X.tex").read_text(encoding="utf-8")
    swp_y = (tmp_path / "blind" / "swapped" / "Manuscript_Y.tex").read_text(encoding="utf-8")
    assert fwd_x == swp_y
    assert fwd_y == swp_x
    assert "paperstudio" not in fwd_x.lower()
    assert "paperstudio" not in fwd_y.lower()

    import json

    key = json.loads(Path(pkg["key_path"]).read_text(encoding="utf-8"))

    def _scores(x: float, y: float) -> dict:
        return {
            "curiosity_pull": {"X": x, "Y": y},
            "whole_paper_coherence": {"X": x, "Y": y},
            "intro_pacing_structure": {"X": x, "Y": y},
            "formula_visual_clarity": {"X": x, "Y": y},
            "anti_defense_voice": {"X": x, "Y": y},
            "memorability_retell": {"X": x, "Y": y},
            "scientific_fidelity": {"X": 9.5, "Y": 9.5},
        }

    judgments = [
        # Pair 1: Consistent revised win (forward -> Y, swapped -> X)
        {
            "model_family": "Harness Model A",
            "role_id": "area_chair",
            "role_name_zh": "AC",
            "direction": "forward",
            "x_factual_pass": True,
            "y_factual_pass": True,
            "overall_winner": "Y",
            "dimension_scores": _scores(8.0, 9.0),
        },
        {
            "model_family": "Harness Model A",
            "role_id": "area_chair",
            "role_name_zh": "AC",
            "direction": "swapped",
            "x_factual_pass": True,
            "y_factual_pass": True,
            "overall_winner": "X",
            "dimension_scores": _scores(9.0, 8.0),
        },
        # Pair 2: Position flip (picks X both times -> original in fwd, revised in swp)
        {
            "model_family": "Harness Model B",
            "role_id": "cross_field_reader",
            "role_name_zh": "Reader",
            "direction": "forward",
            "x_factual_pass": True,
            "y_factual_pass": True,
            "overall_winner": "X",
            "dimension_scores": _scores(8.5, 8.0),
        },
        {
            "model_family": "Harness Model B",
            "role_id": "cross_field_reader",
            "role_name_zh": "Reader",
            "direction": "swapped",
            "x_factual_pass": True,
            "y_factual_pass": True,
            "overall_winner": "X",
            "dimension_scores": _scores(8.5, 8.0),
        },
        # Pair 3: Factual veto overrides raw_winner="Y" (revised in fwd) & raw_winner="X" (revised in swp)
        {
            "model_family": "Harness Model A",
            "role_id": "hostile_reviewer2",
            "role_name_zh": "Rev2",
            "direction": "forward",
            "x_factual_pass": True,
            "y_factual_pass": False,
            "factual_issue_note": "Dropped assumption",
            "overall_winner": "Y",
            "dimension_scores": _scores(8.0, 8.8),
        },
        {
            "model_family": "Harness Model A",
            "role_id": "hostile_reviewer2",
            "role_name_zh": "Rev2",
            "direction": "swapped",
            "x_factual_pass": False,
            "y_factual_pass": True,
            "factual_issue_note": "Dropped assumption",
            "overall_winner": "X",
            "dimension_scores": _scores(8.8, 8.0),
        },
    ]

    report = score_bidirectional_blind_panel(key, judgments)
    assert report["bidirectional_counts"]["revised_consistent_win"] == 1
    assert report["bidirectional_counts"]["position_flip_inconclusive"] == 1
    assert report["bidirectional_counts"]["original_consistent_win"] == 1  # enforced by factual veto!
    assert len(report["factual_vetoes"]) == 2
    assert report["by_model"]["Harness Model A"]["revised_factual_fails"] == 2

    save_blind_review_report(tmp_path / "proj", report)
    loaded = load_blind_review_report(tmp_path / "proj")
    assert loaded is not None
    assert loaded["total_blind_judgments"] == 6


def test_two_gate_diagnose_only_dual_bundles_and_configurable_harness_scoring(tmp_path: Path) -> None:
    import io
    import zipfile
    from unittest.mock import patch
    from fastapi.testclient import TestClient
    from paperstudio.editorial.pipeline import AnalysisConfig, PaperAnalysisPipeline
    from paperstudio.providers import ProviderGateway
    from paperstudio.server.app import create_app
    from paperstudio.service import PaperStudioService

    md = tmp_path / "draft.md"
    md.write_text("# Test Paper\n\n## Introduction\n\nWe prove a tight lower bound.\n\n## Method\n\nHere is our proof.", encoding="utf-8")
    svc = PaperStudioService()
    proj = svc.open_project(md, project_dir=tmp_path / "p.paperproject")
    nodes = svc.get_state(proj.id).nodes
    intro_node = next(n for n in nodes if "tight lower bound" in n.text)

    # 1. Test Gate 1: diagnose_only WITH Two-Session (1-Harness) Peer Review (lists issues WITHOUT emitting rewrite ops!)
    diag_tasks = []

    def fake_gate1(provider, *, task, schema, **kwargs):
        diag_tasks.append((provider.model, task))
        if task == "stage2_claims":
            return schema(detected_paper_type="theory", detected_domain="general", core_scientific_question="Why?", claims=[], scientific_gaps=[])
        if task == "stage3_narrative":
            return schema(
                reader_journey_summary="Flat opening.", signature_analogy_or_paradox="", figure_audit_summary="",
                intro_pacing_diagnosis="Short.", lunch_retell_three_sentences=["A", "B", "C"], next_day_lab_question="",
                bottleneck_tags=["flat_opening"], checkpoints=[], narrative_routes=[], good_paragraphs_to_keep=[],
            )
        if task == "stage4b_diagnosis_plan":
            return schema(
                executive_summary_zh="共发现 1 处开篇张力不足。",
                issues=[{
                    "issue_id": "ISS-01", "node_id": intro_node.id, "section_title": "Introduction",
                    "issue_dimension": "curiosity_tension", "severity": "high", "title": "开篇缺少反直觉冲突",
                    "target_quote": "We prove a tight lower bound.", "why_problem_zh": "直接宣布结论缺少悬念。",
                    "proposed_direction_zh": "先给出直觉预期再转折。", "guard_conditions": ["保留原定理条件"],
                }],
            )
        assert task == "stage4c_diagnosis_peer_review"
        return schema(
            peer_summary_zh="独立第二会话确认 ISS-01 成立，并补充 1 处方法衔接问题。",
            issue_reviews=[{
                "issue_id": "ISS-01", "peer_verdict": "agree",
                "peer_comment_zh": "确实缺少预期冲突。", "refined_direction_zh": "",
            }],
            missed_issues=[],
            key_disagreements_zh=[],
        )

    pipe = PaperAnalysisPipeline()
    cfg_diag = AnalysisConfig(workflow_stage="diagnose_only", provider="ollama", model="m1", consent_granted=True)
    with patch.object(ProviderGateway, "run", side_effect=fake_gate1):
        out_diag = pipe.run(svc, proj.id, cfg_diag)
    assert out_diag.pipeline_trace["awaiting_user_approval"] is True
    assert ("m1", "stage4c_diagnosis_peer_review") in diag_tasks
    st_diag = svc.get_state(proj.id)
    assert len(st_diag.proposals) == 1
    assert st_diag.proposals[0].suggested_ops == []  # ZERO edits applied before user approval!
    saved_plan = pipe.load_diagnosis_plan(proj.project_dir)
    assert saved_plan is not None and saved_plan["collaboration_mode"] == "single_harness_two_session"

    # 2. Test Configurable Independent-Context Per-Edit Scoring: 1-Harness default vs 2-Harness explicit!
    pid_0 = st_diag.proposals[0].id
    calls_score = []

    def fake_score(provider, *, task, schema, **kwargs):
        calls_score.append((provider.model, task))
        sc = 9.0 if provider.model == "m1" else 7.0
        return schema(
            summary_zh="独立评审完成。",
            items=[{
                "proposal_id": pid_0, "scientific_fidelity_pass": True,
                "scientific_fidelity_score": 9.5, "curiosity_and_pull_score": sc,
                "coherence_fit_score": 8.5, "voice_naturalness_score": 8.8,
                "overall_edit_score": sc, "verdict": "strong_upgrade", "rationale_zh": "清晰克制。",
            }],
        )

    # Single-harness isolated (default)
    cfg_s1 = AnalysisConfig(provider="ollama", model="m1", peer_provider="none", consent_granted=True)
    with patch.object(ProviderGateway, "run", side_effect=fake_score):
        rep1 = pipe.score_edits_independently(svc, proj.id, cfg_s1, dual_harness=False)
    assert rep1["review_harness_mode"] == "single_harness_isolated"
    assert rep1["harness_count"] == 1
    assert rep1["overall_mean_score"] == 9.0

    # Dual-harness isolated (ONLY when explicitly configured!)
    calls_score.clear()
    cfg_s2 = AnalysisConfig(provider="ollama", model="m1", peer_provider="ollama", peer_model="m2", consent_granted=True)
    with patch.object(ProviderGateway, "run", side_effect=fake_score):
        rep2 = pipe.score_edits_independently(svc, proj.id, cfg_s2, dual_harness=True)
    assert rep2["review_harness_mode"] == "dual_harness_isolated"
    assert rep2["harness_count"] == 2
    assert rep2["overall_mean_score"] == 8.0
    assert rep2["edits"][0]["harness_score_gap"] == 2.0
    assert len(rep2["disagreements_or_flags"]) == 1

    # 3. Test Dual Export Bundles via FastAPI endpoints (diagnosis-bundle.zip & review-bundle.zip)
    app = create_app(service=svc, workspace_root=tmp_path / "ws", initial_project_dirs=[Path(proj.project_dir)])
    client = TestClient(app)
    r_diag = client.get(f"/api/projects/{proj.id}/diagnosis-bundle.zip?export_mode=private_audit")
    assert r_diag.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_diag.content)) as zf:
        names = set(zf.namelist())
        assert "00_DIAGNOSIS_PLAN_FOR_APPROVAL.md" in names
        assert "01_APPROVAL_PLAN.json" in names
        assert "original_manuscript/draft.md" in names

    r_rev = client.get(f"/api/projects/{proj.id}/review-bundle.zip?export_mode=private_audit")
    assert r_rev.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_rev.content)) as zf:
        names = set(zf.namelist())
        assert "REVIEW_FOR_CHATGPT_AND_PEERS.md" in names
        assert "original_manuscript/draft.md" in names
        assert "revised_manuscript/draft.md" in names
        assert "per_edit_independent_scores.json" in names

