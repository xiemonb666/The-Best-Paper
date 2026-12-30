"""Unit & integration tests for Paper Studio v11.0 Craft (Title, Appendix, Compression, Notation, Cites, Chunking) & Visuals."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path

import pymupdf as fitz

from paperstudio.craft import (
    analyze_compression_opportunities,
    audit_title_promises,
    build_appendix_navigation_map,
    build_chunked_audit_ledger,
    build_notation_registry,
    build_title_candidate_lab,
    evaluate_citation_gate_l1_l5,
    extract_title_bundle,
    load_chunked_ledger,
    mark_chunk_stage,
    save_chunked_ledger,
    verify_compression_safety,
)
from paperstudio.ingest.latex import ingest_latex
from paperstudio.v9.claim_graph import AtomicClaim, ClaimGraph
from paperstudio.v9.visual_spec import BoundaryAssertion
from paperstudio.visuals import (
    COLORBLIND_SAFE_PALETTE,
    VisualDataLineage,
    VisualSpecV11,
    build_visual_ablation_stimulus,
    check_palette_accessibility,
    diagnose_pdf_figures,
    discover_visual_opportunities,
    verify_visual_v11,
)


def _sample_claim_graph() -> ClaimGraph:
    return ClaimGraph(
        manuscript_id="test_sync",
        track="theory",
        core_research_question="How many global batches keep worst-case sample overhead bounded?",
        core_mental_primitive="Early validation cancels unpaid delayed searches before commitment.",
        primitive_topology="paradox_then_mechanism",
        epistemic_hook_type="CONSTRUCTIVE_PARADOX",
        claims=[
            AtomicClaim(
                claim_id="C1",
                epistemic_status="proved_theorem",
                proposition="Minimax sample complexity matches the lower bound up to universal constants for finite s.",
                assumptions=["independent arms", "unit sub-Gaussian noise"],
                quantifiers=["for all H >= H_0"],
                scope="top-quantile arm identification under global batch caps",
                evidence_refs=["Theorem B", "Appendix P"],
                limitations=["requires fresh examples per visit"],
            )
        ],
    )


def test_title_lab_blocks_clickbait_header_drift_and_scope_stripping() -> None:
    tex = r"""\documentclass{article}
\icmltitle{The Sample Cost of Synchronization in Top-Quantile Arm Identification}
\icmltitlerunning{Sample Cost of Synchronization}
\begin{document}
\end{document}
"""
    bundle = extract_title_bundle(tex)
    assert bundle.plain_text_title == "The Sample Cost of Synchronization in Top-Quantile Arm Identification"
    assert bundle.running_title == "Sample Cost of Synchronization"

    cg = _sample_claim_graph()
    # 1. Clickbait unsupported causal / paradigm promise -> BLOCK
    bad_clickbait = audit_title_promises(
        "Causal Synchronization Is All You Need for Universal Machine Learning",
        claim_graph=cg,
        original_title=bundle.full_title,
    )
    assert bad_clickbait.status == "FAIL"
    assert any("UNSUPPORTED_TITLE_PROMISE" in f.code for f in bad_clickbait.findings)

    # 2. Header drift (running title adds 'Universal' absent from full title) -> BLOCK
    bad_drift = audit_title_promises(
        "The Sample Cost of Synchronization in Top-Quantile Arm Identification",
        running_title="Universal Optimal Synchronization",
        claim_graph=cg,
    )
    assert bad_drift.status == "FAIL"
    assert any(f.code == "RUNNING_HEADER_PROMISE_DRIFT" for f in bad_drift.findings)

    # 3. Scope-stripped 2-word title -> BLOCK
    bad_strip = audit_title_promises(
        "Fast Sync",
        claim_graph=cg,
        original_title=bundle.full_title,
    )
    assert bad_strip.status == "FAIL"
    assert any(f.code == "SCOPE_STRIPPED_TITLE" for f in bad_strip.findings)

    # 4. Candidate Lab builds eligible concise candidate + 3-stage blind prompts
    lab = build_title_candidate_lab(
        bundle,
        claim_graph=cg,
        candidate_proposals=[
            {
                "strategy": "mechanism_task_pair",
                "full_title": "The Sample Cost of Batch Synchronization in Top-Quantile Identification",
                "running_title": "Sample Cost of Batch Synchronization",
                "rationale": "Clarifies batch synchronization mechanism while keeping exact task scope.",
            }
        ],
    )
    assert len(lab.candidates) == 2
    assert all(c.eligible for c in lab.candidates)
    assert "stage1_title_only_prediction" in lab.blind_eval_prompts


def test_appendix_navigation_map_detects_orphans_untraced_theorems_and_unlinked_refs() -> None:
    tex = r"""
\section{Main Results}\label{sec:main}
\begin{theorem}\label{thm:a}
Every schedule satisfies bound A (see Appendix Sync and \ref{app:proofs}).
\end{theorem}
\begin{theorem}\label{thm:untraced}
An unproved theorem with no proof anywhere.
\end{theorem}
\appendix
\section{Main Proofs}\label{app:proofs}
\begin{proof}
Proof of Theorem~\ref{thm:a}.
\end{proof}
\section{Forgotten Dump}\label{app:orphan}
\begin{assumption}
Hidden assumption never stated in main text.
\end{assumption}
"""
    nav = build_appendix_navigation_map(tex)
    assert nav.has_appendix is True
    assert len(nav.appendix_sections) == 2
    assert any("Forgotten Dump" in x for x in nav.orphan_appendix_sections)
    assert "thm:untraced" in nav.untraced_main_theorems
    assert "thm:a" not in nav.untraced_main_theorems
    assert "Appendix Sync" in nav.unlinked_plain_text_appendix_refs
    assert any("Forgotten Dump" in x for x in nav.hidden_appendix_assumptions)


def test_compression_engine_blocks_fake_compression_and_finds_real_opportunities() -> None:
    before = (
        "It is important to note that the minimax bound holds when the covariance matrix is nonsingular "
        "and arms are independent (accuracy 99.94% vs baseline 98.12%). However, this guarantee fails "
        "when validation examples are reused across visits."
    )
    # Fake compression: drops condition ("covariance matrix is nonsingular") and limitation ("fails when validation examples are reused")!
    fake_after = "The minimax bound holds at 99.94% accuracy."
    chk_fake = verify_compression_safety(before, fake_after)
    assert chk_fake.status == "BLOCK_FAKE_COMPRESSION"
    assert len(chk_fake.dropped_protected_clauses) >= 1

    # Honest compression: trims boilerplate filler while preserving condition, numbers & limitation!
    honest_after = (
        "When the covariance matrix is nonsingular and arms are independent, the minimax bound holds "
        "(99.94% vs. 98.12% baseline); it fails if validation examples are reused across visits."
    )
    chk_honest = verify_compression_safety(before, honest_after)
    assert chk_honest.status == "PASS"
    assert chk_honest.net_word_delta < 0

    opp_rep = analyze_compression_opportunities(before)
    assert any(o.code == "FILLER_INTRO_PHRASE" for o in opp_rep.opportunities)


def test_notation_registry_catches_cross_zone_symbol_overloading() -> None:
    tex = r"""
\section{Model}
Let $\lambda$ denote the right-continuous accuracy quantile curve.
\begin{equation}\label{eq:unused}
a = b + c
\end{equation}
\appendix
\section{Additional Proofs}
Where $\lambda$ is the spectral regularization penalty weight.
"""
    rep = build_notation_registry(tex)
    assert rep.status == "FAIL"
    assert any(c.code == "CROSS_ZONE_SYMBOL_OVERLOADING" and c.symbol == r"\lambda" for c in rep.conflicts)
    assert rep.unreferenced_numbered_equations == 1


def test_citation_gate_l1_l5_distinguishes_fabricated_from_network_unavailable() -> None:
    tex = r"Prior work \cite{real2024,offline2023} established baselines."
    bib = "@article{real2024, title={Real}}\n@article{offline2023, title={Offline}}\n"
    # Network outage on non-load-bearing key -> PASS with warning (NOT falsely flagged as fabricated!)
    rep_net = evaluate_citation_gate_l1_l5(
        tex,
        bib_text=bib,
        metadata_results={"real2024": "VERIFIED_REAL", "offline2023": "NETWORK_UNAVAILABLE"},
        support_results={"real2024": "SUPPORTED"},
    )
    assert rep_net.status == "PASS"
    assert rep_net.network_unavailable_keys == ["offline2023"]

    # Confirmed fabrication or missing required baseline -> FAIL!
    rep_bad = evaluate_citation_gate_l1_l5(
        tex,
        bib_text=bib,
        metadata_results={"real2024": "CONFIRMED_FABRICATED"},
        required_baseline_keys={"resnet2016"},
    )
    assert rep_bad.status == "FAIL"
    assert "real2024" in rep_bad.confirmed_fabricated_keys
    assert "resnet2016" in rep_bad.missing_required_baselines


def test_chunked_audit_ledger_tracks_full_long_manuscript_and_resumes(tmp_path: Path) -> None:
    tex_path = tmp_path / "long.tex"
    sections = "\n".join(
        f"\\section{{Sec {i}}}\n" + ("Detailed scientific paragraph text. " * 60)
        for i in range(1, 15)
    )
    tex_path.write_text(f"\\documentclass{{article}}\\begin{{document}}\n{sections}\n\\appendix\n\\section{{App A}}\nProof text.\n\\end{{document}}", encoding="utf-8")
    res = ingest_latex(tex_path)
    ledger = build_chunked_audit_ledger(res.nodes, manuscript_sha256="a" * 64, max_words_per_chunk=400)
    assert len(ledger.chunks) >= 4
    assert not ledger.full_manuscript_verified
    for ch in ledger.chunks:
        ledger = mark_chunk_stage(ledger, ch.chunk_id, "verified")
    assert ledger.full_manuscript_verified
    out = tmp_path / "ledger.json"
    save_chunked_ledger(ledger, out)
    reloaded = load_chunked_ledger(out)
    assert reloaded.full_manuscript_verified and reloaded.total_nodes == ledger.total_nodes


def test_visuals_v11_blocks_fabrication_stale_crop_and_unapproved_ai_media(tmp_path: Path) -> None:
    # 1. Colorblind accessibility check on official palette
    ratio, _ = check_palette_accessibility([COLORBLIND_SAFE_PALETTE["ink"], COLORBLIND_SAFE_PALETTE["teal"], COLORBLIND_SAFE_PALETTE["amber"]])
    assert ratio == 1.0

    # 2. Fabricated empirical chart (no source_file_sha256) -> FAIL
    fab_spec = VisualSpecV11(
        figure_id="fig:fake",
        claim_ids=["C1"],
        question_answered="Does method beat baseline?",
        grammar_archetype="paradox_dual_curve_resnet",
        backend="tikz",
        tikz_source=r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}",
        lineage=VisualDataLineage(evidence_type="EMPIRICAL", source_description="made up curve"),
    )
    rep_fab = verify_visual_v11(fab_spec)
    assert rep_fab.status == "FAIL"
    assert not rep_fab.axes.provenance_verified

    # 3. PROPOSED_NOT_MEASURED cannot enter submission -> FAIL
    prop_spec = fab_spec.model_copy(
        update={"lineage": VisualDataLineage(evidence_type="PROPOSED_NOT_MEASURED", source_description="future exp")}
    )
    assert verify_visual_v11(prop_spec).status == "FAIL"

    # 4. Real compiled PDF figure crop diagnosis + stale-crop hash guard
    pdf_path = tmp_path / "vis.pdf"
    doc = fitz.open()
    page = doc.new_page(width=612, height=792)
    page.draw_rect(fitz.Rect(72, 100, 300, 220), color=(0, 0.46, 0.43), width=1.5)
    page.insert_text((72, 240), "Figure 1: Paradox curve showing training error degradation.", fontsize=9)
    doc.save(str(pdf_path))
    doc.close()

    crops = diagnose_pdf_figures(pdf_path, crop_out_dir=tmp_path / "crops")
    assert len(crops) == 1
    crop_file = Path(crops[0]["crop_path"])
    assert crop_file.is_file()
    crop_hash = sha256(crop_file.read_bytes()).hexdigest()

    # Valid analytical visual with matching crop hash + verified assertion -> PASS all 5 technical axes!
    ok_spec = VisualSpecV11(
        figure_id="fig:ok",
        claim_ids=["C1"],
        question_answered="Does 2-batch beat 1-batch?",
        grammar_archetype="paradox_dual_curve_resnet",
        backend="tikz",
        tikz_source=r"\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}",
        lineage=VisualDataLineage(
            evidence_type="ANALYTICAL",
            source_description="sum_two = 1.7704704 > threshold = 1.769",
            rendered_crop_sha256=crop_hash,
        ),
        boundary_assertions=[
            BoundaryAssertion(
                case_id="c1",
                description="2-batch exceeds threshold",
                params={"sum_two": 1.7704704, "threshold": 1.769},
                expression="sum_two > threshold",
            )
        ],
    )
    rep_ok = verify_visual_v11(
        ok_spec,
        out_pdf_path=pdf_path,
        rendered_crop_path=crop_file,
        vision_render_inspected=True,
        require_compiled_render=True,
    )
    assert rep_ok.status == "PASS"
    assert rep_ok.axes.compiled_render_verified is True

    # Stale crop hash mismatch -> FAIL!
    stale_spec = ok_spec.model_copy(
        update={"lineage": ok_spec.lineage.model_copy(update={"rendered_crop_sha256": "0" * 64})}
    )
    assert verify_visual_v11(stale_spec, out_pdf_path=pdf_path, rendered_crop_path=crop_file, vision_render_inspected=True).status == "FAIL"

    # Visual opportunity discovery & ablation stimulus builder
    opps = discover_visual_opportunities("A counter-intuitive paradox occurs in the high-price regime.", _sample_claim_graph())
    assert len(opps) >= 2
    stim = build_visual_ablation_stimulus(
        "fig:ok",
        original_crop_path=crop_file,
        revised_crop_path=crop_file,
        text_only_excerpt="Text excerpt explaining paradox.",
        figure_plus_text_excerpt="Figure 1 + text excerpt.",
        frozen_reader_tasks=["Predict outcome when d=0."],
    )
    assert stim.blind_ready is True
