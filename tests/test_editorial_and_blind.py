"""Tests for offline diagnostics, 7-stage pipeline, and blind evaluation lab."""

from __future__ import annotations

import base64
import csv
from pathlib import Path
from unittest.mock import patch

from paperstudio.corpus.store import RetrievalHit, RetrievalQuery, RetrievalResult
from paperstudio.editorial.diagnostics import compute_document_metrics, detect_computed_findings
from paperstudio.editorial.pipeline import (
    AnalysisConfig, LLMProposalItem, NarrativeDiagnosis, PaperAnalysisPipeline,
    _collect_figure_images, _compact_manuscript_digest,
)
from paperstudio.eval.blind_lab import BlindEvaluator
from paperstudio.models import Proposal
from paperstudio.providers import OllamaProvider, ProviderGateway, Reply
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
        "curiosity_tension", "formula_intuition", "memory_anchor", "figure_visual",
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
    assert loaded["narrative"]["figure_audit_summary"]
    assert loaded["narrative"]["intro_pacing_diagnosis"]
    legacy = NarrativeDiagnosis.model_validate({"reader_journey_summary": "Old project"})
    assert legacy.signature_analogy_or_paradox == legacy.figure_audit_summary == legacy.intro_pacing_diagnosis == ""


def test_intro_boundaries_and_missing_diagram(tmp_path: Path):
    path = tmp_path / "draft.md"
    path.write_text("## 1. Introduction\n\n" + "setup " * 250 + "\n\n### Motivation\n\n"
                    + "however " * 400 + "\n\n## Method\n\n" + "body " * 1850, encoding="utf-8")
    svc = PaperStudioService()
    project = svc.open_project(path, project_dir=tmp_path / "long.paperproject")
    nodes = svc.get_state(project.id).nodes
    metrics = compute_document_metrics(nodes)
    assert metrics["intro_paragraph_count"] == 2 and metrics["intro_word_count"] == 650
    assert metrics["intro_share_pct"] == 26 and metrics["word_count"] == 2500
    findings = detect_computed_findings(nodes)
    assert [f["node_id"] for f in findings if f["issue_dimension"] == "figure_visual"] == [nodes[0].id]
    assert {"flat_opening", "missing_expectation_gap"} <= {f["bottleneck_tag"] for f in findings}
    nodes[1].text = "Why? " + "setup " * 799
    nodes[-1].text = "short"
    findings = detect_computed_findings(nodes)
    assert not any(f["bottleneck_tag"] == "flat_opening" or f["issue_dimension"] == "figure_visual" for f in findings)
    assert any(f["bottleneck_tag"] == "missing_expectation_gap" for f in findings)


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")


def test_full_digest_offline_visual_findings_and_assets(tmp_path: Path):
    tex = tmp_path / "main.tex"
    tex.write_text(r"""\documentclass{article}
\begin{document}
\section{Introduction}
Why does the baseline fail? See \cref{fig:a, tab:b} and \autoref{fig:c}.

\begin{figure}\includegraphics{plot.png}\caption{Overview}\label{fig:a}\end{figure}
\begin{table}\label{tab:b}\end{table}
\begin{figure}\caption{The solid line shows the measured error of the baseline and the dashed line shows our error.}\label{fig:c}\end{figure}
\begin{figure}\caption{Orphan}\label{fig:d}\end{figure}
% \ref{fig:d}
\begin{table}\caption{No label}\end{table}
\end{document}""", encoding="utf-8")
    asset = tmp_path / "plot.png"
    asset.write_bytes(PNG)
    svc = PaperStudioService()
    project = svc.open_project(tex, project_dir=tmp_path / "visual.paperproject")
    state = svc.get_state(project.id)
    asset.unlink()
    metrics = compute_document_metrics(state.nodes)
    assert metrics["figures_without_caption"] == 0
    assert metrics["unreferenced_figures_or_tables"] == 2
    visuals = [n for n in state.nodes if n.type in ("figure", "table")]
    assert len(visuals) == 5
    flags = [f for f in detect_computed_findings(state.nodes) if f["issue_dimension"] == "figure_visual"]
    assert [f["node_id"] for f in flags if f["bottleneck_tag"] == "figure_caption_self_contained"] == [
        n.id for n in visuals if n.label != "fig:c"
    ]
    assert [f["node_id"] for f in flags if f["bottleneck_tag"] == "visual_hierarchy"] == [n.id for n in visuals[-2:]]
    outcome = PaperAnalysisPipeline().run(svc, project.id, AnalysisConfig())
    assert outcome.pipeline_trace["figure_images_inspected"] == 0
    assert sum(p.issue_dimension == "figure_visual" for p in svc.get_state(project.id).proposals) == len(flags)
    assert LLMProposalItem.model_validate({**_formula_proposal().model_dump(), "issue_dimension": "figure_visual"})

    structural = [visuals[0].model_copy(update={"id": kind, "type": kind, "text": "x"})
                  for kind in ("equation", "abstract", "section", "theorem", "lemma", "corollary", "algorithm")]
    digest = _compact_manuscript_digest([*structural, *state.nodes], max_nodes=1)
    assert all(f"[{n.id}]" in digest for n in structural + visuals)
    assert digest.count("[CAPTION:") == 5 and "[CAPTION: Overview]" in digest
    assert "Why does the baseline fail?" not in digest
    assert [p.read_bytes() for p in _collect_figure_images(state, state.nodes)] == [PNG]

    render = Path(project.project_dir) / "artifacts" / "render"
    render.mkdir(parents=True, exist_ok=True)
    for i, node in enumerate(visuals, 1):
        node.anchor.pdf_page = i
        (render / f"before_p{i:03d}.png").write_bytes(PNG + bytes([i]))
    (render / "after_p001.png").write_bytes(PNG + b"after")
    assert _collect_figure_images(state, state.nodes) == [render / f"before_p{i:03d}.png" for i in range(1, 5)]
    for node in visuals:
        node.anchor.pdf_page = None
    (render.parent / "before.pdf").write_bytes(b"test companion")
    with patch("paperstudio.editorial.pipeline.locate_many_on_pdf",
               side_effect=lambda data, queries: [(2, [], "exact")] * len(queries)):
        page, source = _collect_figure_images(state, state.nodes)
    assert page.name == "before_p002.png" and source.read_bytes() == PNG


def test_stage5_sends_imported_image_only_for_visual_review(tmp_path: Path):
    tex = tmp_path / "main.tex"
    tex.write_text(r"""\documentclass{article}
\begin{document}
\section{Introduction}
Why does averaging stop helping?
\begin{figure}\includegraphics{sample.png}\caption{Batch overlap}\label{fig:a}\end{figure}
\end{document}""", encoding="utf-8")
    (tmp_path / "sample.png").write_bytes(PNG)
    svc = PaperStudioService()
    project = svc.open_project(tex, project_dir=tmp_path / "visual.paperproject")
    (tmp_path / "sample.png").unlink()
    figure = next(n for n in svc.get_state(project.id).nodes if n.type == "figure")
    paths = []

    async def generate(provider, prompt, schema, timeout, *, images=()):
        if schema["title"] == "LLMStage2Claims":
            assert not images
            return Reply('{"detected_paper_type":"theory","detected_domain":"optimization",'
                         '"core_scientific_question":"Why?","claims":[],"scientific_gaps":[]}')
        if schema["title"] == "LLMStage3Narrative":
            assert not images
            return Reply('{"reader_journey_summary":"Overlap","lunch_retell_three_sentences":["A","B","C"],'
                         '"next_day_lab_question":"Why?","bottleneck_tags":["visual_hierarchy"],"checkpoints":[],'
                         '"narrative_routes":[],"good_paragraphs_to_keep":[],"signature_analogy_or_paradox":"",'
                         '"figure_audit_summary":"Explain overlap.","intro_pacing_diagnosis":"Direct."}')
        assert schema["title"] == "LLMStage5Proposals"
        assert "[CAPTION: Batch overlap]" in prompt
        image, = images
        assert image.suffix == ".png" and image.read_bytes() == PNG
        paths.append(image)
        item = _formula_proposal().model_copy(update={
            "issue_dimension": "figure_visual", "kind": "keep", "node_id": figure.id,
            "target_quote": "Batch overlap", "revised_text": "Batch overlap",
        })
        return Reply('{"proposals":[' + item.model_dump_json() + ']}')

    cfg = AnalysisConfig(provider="ollama", consent_granted=True, run_semantic_audit=False)
    with patch.object(OllamaProvider, "_generate", generate):
        result = PaperAnalysisPipeline().run(svc, project.id, cfg)
    assert result.pipeline_trace["figure_images_inspected"] == 1
    assert len(paths) == 1 and not paths[0].exists()
    assert svc.get_state(project.id).proposals[0].issue_dimension == "figure_visual"


def test_digest_distributes_paragraphs_across_sections(tmp_path: Path):
    md = tmp_path / "paper.md"
    md.write_text("\n\n".join(f"## Section {i}\n\n" + "\n\n".join(f"Body {i}.{j}" for j in range(10))
                              for i in range(4)), encoding="utf-8")
    svc = PaperStudioService()
    project = svc.open_project(md, project_dir=tmp_path / "long.paperproject")
    digest = _compact_manuscript_digest(svc.get_state(project.id).nodes, max_nodes=12)
    assert digest.count("(paragraph") == 8
    assert all(f"Body {i}.{j}" in digest for i in range(4) for j in (0, 9))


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
            assert prompt_version == "v4.3"
            return schema(
                reader_journey_summary="From overlap to variance.", bottleneck_tags=["unmotivated_equation"],
                signature_analogy_or_paradox="Counting twice only models overlap, not optimization.",
                figure_audit_summary="A paired batch diagram could show the overlap.",
                intro_pacing_diagnosis="Introduce overlap earlier.",
                lunch_retell_three_sentences=[
                    item.revised_text, "Picture counting the same sample twice.",
                    "In this model, averaging identical batches buys you nothing.",
                ],
                next_day_lab_question="", checkpoints=[], narrative_routes=[], good_paragraphs_to_keep=[],
            )
        if task == "stage5_proposals":
            assert prompt_version == "v4.3" and "figure_visual" in prompt
            assert "8 to 18" in prompt and kwargs["images"] == []
            return schema(proposals=[item.model_dump(exclude={"exemplar_ids"})])
        assert task.startswith("regen_")
        assert item.issue_dimension in prompt and item.scientific_charm_hook in prompt
        return schema(revised_text="What does averaging buy us if batches overlap?", how_revised="",
                      tradeoff_cost="", guard_conditions=[], reader_takeaway_after=item.reader_takeaway_after)

    with patch.object(ProviderGateway, "run", side_effect=model_response):
        outcome = pipe.run(svc, project.id, cfg)
        loaded = pipe.load_analysis_artifact(project.project_dir)
        assert NarrativeDiagnosis.model_validate(loaded["narrative"]) == outcome.narrative
        assert outcome.narrative.signature_analogy_or_paradox.startswith("Counting twice")
        assert outcome.narrative.figure_audit_summary.startswith("A paired")
        assert outcome.narrative.intro_pacing_diagnosis == "Introduce overlap earlier."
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
