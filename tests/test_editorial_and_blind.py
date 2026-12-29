"""Tests for offline diagnostics, 7-stage pipeline, and blind evaluation lab."""

from __future__ import annotations

import csv
from pathlib import Path
from unittest.mock import patch

from paperstudio.corpus.store import RetrievalHit, RetrievalQuery, RetrievalResult
from paperstudio.editorial.diagnostics import compute_document_metrics, detect_computed_findings
from paperstudio.editorial.pipeline import AnalysisConfig, LLMProposalItem, PaperAnalysisPipeline
from paperstudio.eval.blind_lab import BlindEvaluator
from paperstudio.models import Proposal
from paperstudio.providers import ProviderGateway
from paperstudio.service import PaperStudioService


SAMPLE_MD = """# Adaptive Batch Variance Under Overlap

## Abstract

We present a novel comprehensive framework for analyzing overlapping stochastic gradient batches. We do not claim that training always improves significantly in every setting.

## Introduction

It is worth noting that mini-batch sampling is widely used in stochastic optimization. We now derive the following key equation:

$$
\\operatorname{Var}((G_1 + G_2)/2) = \\frac{\\sigma^2}{2m}(1 + k/m).
$$

Next, we examine how $\\eta_{k,t}$ behaves under fixed step sizes.
"""


def test_offline_diagnostics_and_pipeline_e2e(tmp_path: Path):
    md_path = tmp_path / "draft.md"
    md_path.write_text(SAMPLE_MD, encoding="utf-8")

    svc = PaperStudioService()
    proj = svc.open_project(md_path, project_dir=tmp_path / "proj.paperproject")
    st = svc.get_state(proj.id)

    metrics = compute_document_metrics(st.nodes)
    assert metrics["evidence_source"] == "computed"
    assert metrics["word_count"] > 40
    assert metrics["hedge_or_filler_count"] >= 2
    assert metrics["vague_superlative_count"] >= 1

    findings = detect_computed_findings(st.nodes)
    cats = {f["category"] for f in findings}
    assert any("防御" in c for c in cats)
    assert any("公式" in c for c in cats)
    dimensions = {f["issue_dimension"] for f in findings}
    assert {"formula_intuition", "prose_clarity", "scientific_rigor"} <= dimensions
    assert dimensions <= {
        "curiosity_tension", "formula_intuition", "memory_anchor",
        "prose_clarity", "scientific_rigor", "keep_strength",
    }
    equation = next(f for f in findings if f["bottleneck_tag"] == "unmotivated_equation")
    assert equation["issue_dimension"] == "formula_intuition"
    assert equation["scientific_charm_hook"]

    pipe = PaperAnalysisPipeline()
    outcome = pipe.run(
        svc,
        proj.id,
        AnalysisConfig(provider="offline", model="offline", paper_type="auto", venue="COLT"),
    )
    assert outcome.provider == "offline"
    assert outcome.proposals_count >= 3
    assert outcome.claims_count >= 1
    assert len(outcome.narrative.matched_exemplars) >= 1
    assert [(p.issue_dimension, p.scientific_charm_hook) for p in svc.get_state(proj.id).proposals] == [
        (f["issue_dimension"], f["scientific_charm_hook"]) for f in findings
    ]

    # Persisted artifact survives reload
    loaded = PaperAnalysisPipeline.load_analysis_artifact(proj.project_dir)
    assert loaded is not None
    assert loaded["project_id"] == proj.id


def test_proposal_metadata_sqlite_round_trip_and_legacy_json(tmp_path: Path):
    md = tmp_path / "paper.md"
    md.write_text(SAMPLE_MD, encoding="utf-8")
    svc = PaperStudioService()
    project = svc.open_project(md, project_dir=tmp_path / "draft.paperproject")
    proposal = Proposal(
        kind="keep", issue_dimension="keep_strength", scientific_charm_hook="The two batches make overlap visible.",
        source_anchors=[svc.get_state(project.id).nodes[0].anchor],
    )
    svc.add_proposals(project.id, [proposal])
    svc.close_project(project.id)
    reopened = PaperStudioService()
    reopened.load_project(project.project_dir)
    saved, = reopened.get_state(project.id).proposals
    assert saved.issue_dimension == proposal.issue_dimension
    assert saved.scientific_charm_hook == proposal.scientific_charm_hook

    legacy = Proposal.model_validate_json('{"kind":"keep","category":"prior diagnosis"}')
    assert legacy.category == "prior diagnosis"
    assert legacy.issue_dimension == legacy.scientific_charm_hook == ""


def _formula_proposal() -> LLMProposalItem:
    return LLMProposalItem(
        id_hint="p1", node_id="n1", kind="replace", category="Equation motivation", severity="medium",
        issue_dimension="formula_intuition", scientific_charm_hook="What if both batches are identical?",
        title="Motivate the variance formula", target_quote="We now derive the following key equation:",
        revised_text="How much does averaging help when the two batches overlap?", move_target_node_id="",
        why_hard_to_read="The equation appears before the question.", reader_misconception="Always halves variance.",
        how_revised="Ask what changes with overlap.", tradeoff_cost="", guard_conditions=["Preserve the formula."],
        reader_expectation_before="Independent batches", reader_expectation_gap="Shared samples",
        reader_takeaway_after="The shared fraction matters.", depends_on_id_hints=[], dependency_term="",
    )


def test_resolve_proposal_exemplars_real_corpus():
    pipe = PaperAnalysisPipeline()
    item = _formula_proposal()
    assert item.exemplar_ids == []
    bound, = pipe._resolve_proposal_exemplars(item, "theory", "optimization")
    exemplar = pipe.corpus.get(bound)
    assert exemplar is not None and exemplar.status == "dual_verified"
    assert {"unmotivated_equation", "unmotivated_definition", "proof_intuition_sketch"} & set(exemplar.bottleneck_tags)

    item.exemplar_ids = ["bogus", "E01", "E01"]
    assert pipe._resolve_proposal_exemplars(item, "theory", "optimization") == ["E01"]
    item.exemplar_ids = ["bogus"]
    assert pipe._resolve_proposal_exemplars(item, "theory", "optimization") == [bound]
    for item.kind in ("keep", "scientific_gap"):
        assert pipe._resolve_proposal_exemplars(item, "theory", "optimization") == []


def test_resolve_proposal_exemplars_strict_threshold():
    pipe = PaperAnalysisPipeline()
    item = _formula_proposal()
    exemplar = pipe.corpus.get("E01")
    assert exemplar is not None
    with patch.object(pipe.corpus, "retrieve") as retrieve:
        for score, expected in [(None, []), (1.799, []), (1.8, ["E01"])]:
            retrieve.return_value = RetrievalResult(
                query=RetrievalQuery(), total_candidates=1,
                hits=[] if score is None else [RetrievalHit(exemplar=exemplar, score=score)],
            )
            assert pipe._resolve_proposal_exemplars(item, "theory", "optimization") == expected
        query = retrieve.call_args.args[0]
        assert "unmotivated_equation" in query.bottleneck_tags
        assert (query.paper_type, query.domain, query.limit) == ("theory", "optimization", 1)
        assert all(part in query.query_text for part in (item.title, item.why_hard_to_read, item.how_revised))


def test_model_proposal_grounding_and_regeneration(tmp_path: Path):
    md = tmp_path / "paper.md"
    md.write_text(SAMPLE_MD, encoding="utf-8")
    svc = PaperStudioService()
    project = svc.open_project(md, project_dir=tmp_path / "draft.paperproject")
    item = _formula_proposal()
    item.node_id = next(n.id for n in svc.get_state(project.id).nodes if item.target_quote in n.text)
    pipe = PaperAnalysisPipeline()
    cfg = AnalysisConfig(provider="ollama", run_semantic_audit=False)

    def model_response(provider, *, task, schema, prompt, prompt_version, **kwargs):
        if task == "stage2_claims":
            return schema(detected_paper_type="theory", detected_domain="optimization",
                          core_scientific_question=item.revised_text, claims=[], scientific_gaps=[])
        if task == "stage3_narrative":
            assert prompt_version == "v4.2"
            return schema(
                reader_journey_summary="From overlap to variance.", bottleneck_tags=["unmotivated_equation"],
                lunch_retell_three_sentences=[
                    item.revised_text, "Picture counting the same sample twice.",
                    "In this model, averaging identical batches buys you nothing.",
                ],
                next_day_lab_question="", checkpoints=[], narrative_routes=[], good_paragraphs_to_keep=[],
            )
        if task == "stage5_proposals":
            assert prompt_version == "v4.2"
            return schema(proposals=[item.model_dump(exclude={"exemplar_ids"})])
        assert task.startswith("regen_")
        assert item.issue_dimension in prompt and item.scientific_charm_hook in prompt
        return schema(revised_text="What does averaging buy us if batches overlap?", how_revised="",
                      tradeoff_cost="", guard_conditions=[], reader_takeaway_after=item.reader_takeaway_after)

    with patch.object(ProviderGateway, "run", side_effect=model_response):
        pipe.run(svc, project.id, cfg)
        original, = svc.get_state(project.id).proposals
        assert original.exemplar_ids
        regenerated, = pipe.regenerate_single(svc, project.id, original.id, "Shorten the question.", cfg).proposals
    assert regenerated.status == "custom"
    assert regenerated.exemplar_ids == original.exemplar_ids
    for proposal in (original, regenerated):
        assert proposal.issue_dimension == item.issue_dimension
        assert proposal.scientific_charm_hook == item.scientific_charm_hook


def test_blind_probe_pairing_and_factual_first_enforcement(tmp_path: Path):
    nodes = [
        {"id": "n1", "type": "abstract", "text": "We analyze overlapping batches of size m sharing k indices."},
        {"id": "n2", "type": "paragraph", "text": "Disjoint batches halve variance. What happens when k indices overlap?"},
        {"id": "n3", "type": "equation", "text": "$$\\mathrm{Var} = \\frac{\\sigma^2}{2m}(1 + k/m)$$"},
        {"id": "n4", "type": "paragraph", "text": "When k=0 variance halves; when k=m no reduction occurs."},
    ]
    probe_dir = tmp_path / "probe_out"
    bundle = BlindEvaluator.probe("Overlap Study", nodes, out_dir=probe_dir)
    assert "P04_formula_mask.txt" in bundle.probes
    assert (probe_dir / "inputs" / "P04_formula_mask.txt").is_file()
    assert (probe_dir / "private" / "key.json").is_file()
    assert (probe_dir / "private" / "human_blind_study.csv").is_file()
    # Target equation MUST NOT leak into formula mask prompt!
    assert "1 + k/m" not in bundle.probes["P04_formula_mask.txt"]

    # Pairing & leakage check + factual-error-first + non-human delay prohibition
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    (left / "Q01.txt").write_text("Clean original answer A", encoding="utf-8")
    (right / "Q01.txt").write_text("Revised answer mentioning paperstudio leak", encoding="utf-8")
    (left / "Q02.txt").write_text("Original Q02", encoding="utf-8")
    (right / "Q02.txt").write_text("Revised Q02", encoding="utf-8")

    review_dir = tmp_path / "review"
    paired = BlindEvaluator.pair(left, right, review_dir, seed=42)
    assert paired["items"] == 2
    assert len(paired["leakage_warnings"]) == 1  # caught "paperstudio" leak!

    # Write 1 valid human row + 1 invalid factual-fail-winning row + 1 invalid model-delayed-recall row
    scores_csv = review_dir / "judge" / "scores.csv"
    with scores_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["item_id", "reader_type", "reader_id", "A_factual", "B_factual", "choice", "quoted_evidence", "reason", "delay_hours"])
        w.writerow(["Q01", "human", "H01", "pass", "pass", "B", "quote", "clearer", "48"])
        w.writerow(["Q02", "model", "M01", "fail", "pass", "A", "quote", "bad win", ""])
        w.writerow(["Q02", "model", "M02", "pass", "pass", "B", "quote", "fake delay", "72"])

    scored = BlindEvaluator.score(review_dir)
    assert scored["by_evidence_channel"]["human"]["total_judgments"] == 1
    assert len(scored["hard_rule_violations"]) == 2
