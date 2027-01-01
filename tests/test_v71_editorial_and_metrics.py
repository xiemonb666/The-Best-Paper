"""Comprehensive v7.1 regression tests closing all audit blind spots:
- pdf_metrics.py (median, EPISTEMIC_PRIORITY_RE, QUANT_ABSTRACT_RE, case-sensitive captions, sentences, abstract, LaTeX section numbers)
- 3-axis orthogonal paper router
- Stage 1.5 internal contradiction detection
- coherence.py v7.1 (PEM charter wiring, adjacent_register_seam, sibling_figure_caption_asymmetry, edit_introduced vs pre_existing)
- blind_lab.py v2 3-track delta-fidelity & strict boolean parsing
- SKILL.md CLI command contract verification
- examples/mini_residual_study full E2E pipeline
- Server v7.1 routes & security (signoff-preflight, custom->accept protection, safe ZIP traversal/symlink blocking, PDF mode gating)
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from paperstudio.cli import app as cli_app
from paperstudio.editorial.coherence import (
    audit_merged_manuscript_coherence,
    build_coherence_charter,
)
from paperstudio.editorial.diagnostics import detect_internal_contradictions
from paperstudio.editorial.pdf_metrics import (
    EPISTEMIC_PRIORITY_RE,
    QUANT_ABSTRACT_RE,
    compute_latex_section_numbers,
    extract_abstract_from_pages,
    measure_pdf_visuals,
    split_sentences_safe,
)
from paperstudio.editorial.pipeline import _guess_paper_type_and_domain
from paperstudio.eval.blind_lab import BlindEvaluator
from paperstudio.models import Anchor, MergedBlock, MergedView, StructuralNode
from paperstudio.server.app import create_app
from paperstudio.service import PaperStudioService

REPO = Path(__file__).resolve().parents[1]


def _mk_node(nid: str, ntype: str, text: str, title: str | None = None, metadata: dict | None = None) -> StructuralNode:
    anc = Anchor(
        source_file_id="f1",
        source_sha256="a" * 64,
        byte_start=0,
        byte_end=len(text.encode("utf-8")),
        char_start=0,
        char_end=len(text),
        utf16_start=0,
        utf16_end=len(text),
        line_start=1,
        line_end=1,
        occurrence_id="occ1",
        node_id=nid,
        original_span_sha256="b" * 64,
    )
    return StructuralNode(id=nid, type=ntype, text=text, title=title, anchor=anc, metadata=metadata or {})


def test_pdf_metrics_true_median_case_sensitive_captions_and_roman_numerals(tmp_path: Path):
    fitz = pytest.importorskip("pymupdf")
    pdf_path = tmp_path / "synthetic.pdf"
    doc = fitz.open()
    p1 = doc.new_page(width=612, height=792)
    # 4 figures with exact word counts: 10, 20, 30, 40 -> true median = 25.0 (NOT upper-median 30.0!)
    # Plus a lowercase prose line starting with "figure 1 shows..." that MUST be ignored!
    p1.insert_text((60, 70), "Abstract\nWe evaluate residual optimization and obtain 94.2% accuracy on ImageNet.", fontsize=11)
    p1.insert_text((60, 120), "1 Introduction\nfigure 1 shows a casual lowercase mention that is not a caption.", fontsize=11)
    c10 = "Figure 1: " + " ".join(f"w{i}" for i in range(8))  # 10 words total
    c20 = "Figure 2: " + " ".join(f"x{i}" for i in range(18))  # 20 words total
    c30 = "Figure 3: " + " ".join(f"y{i}" for i in range(28))  # 30 words total
    c40 = "Figure IV: " + " ".join(f"z{i}" for i in range(38))  # 40 words total (Roman numeral IV = 4!)
    p1.insert_textbox(fitz.Rect(60, 180, 540, 240), c10, fontsize=10)
    p1.insert_textbox(fitz.Rect(60, 260, 540, 340), c20, fontsize=10)
    p1.insert_textbox(fitz.Rect(60, 360, 540, 460), c30, fontsize=10)
    p1.insert_textbox(fitz.Rect(60, 480, 540, 620), c40, fontsize=10)
    doc.save(str(pdf_path))
    doc.close()

    vis = measure_pdf_visuals(pdf_path, return_cropped_text=True)
    assert vis["pdf_measured"] is True
    assert vis["main_body_figures_pdf"] == 4
    # Even-count median of [10, 20, 30, 40] must be 25.0 (average of 20 and 30)!
    assert vis["caption_words_median_pdf"] == pytest.approx(25.0, abs=1.0)
    assert sorted(d["figure_num"] for d in vis["per_figure_details"]) == [1, 2, 3, 4]


def test_pdf_metrics_regexes_sentence_splitter_abstract_and_latex_sec_numbers():
    # Tightened QUANT_ABSTRACT_RE: rejects architecture/hyperparam counts, accepts real empirical quant results
    assert not QUANT_ABSTRACT_RE.search("Our 12-layer model trains for 100 epochs in O(n log n) time.")
    assert QUANT_ABSTRACT_RE.search("Our method reaches 94.2% top-1 accuracy and achieves a 2.4x speedup.")

    # EPISTEMIC_PRIORITY_RE protects legitimate epistemic qualifiers (NEVER treated as posture hedges!)
    assert EPISTEMIC_PRIORITY_RE.search("To the best of our knowledge, this correlation does not necessarily imply causation.")

    # Safe sentence splitter preserves academic abbreviations
    sents = split_sentences_safe("As shown in Fig. 1, samples are i.i.d. w.r.t. the prior (He et al., 2016). Next sentence follows.")
    assert len(sents) == 2

    # Abstract extraction distinguishes exact vs missing (never dumps title+emails as abstract)
    abs_ok, st_ok = extract_abstract_from_pages([
        "Paper Title\nAlice Smith\nAbstract\nWe analyze overlapping minibatch stochastic gradients under non-convex objectives, prove tight variance bounds across all batch sizes, and achieve 3.1x lower error on standard vision benchmarks.\n1 Introduction\nBody starts here."
    ])
    assert st_ok == "exact" and "3.1x lower error" in abs_ok
    abs_miss, st_miss = extract_abstract_from_pages([
        "No Abstract Header Here\nAuthor Name <a@b.edu>\n1 Introduction\nJust body."
    ])
    assert st_miss == "missing" and abs_miss == ""

    # Exact LaTeX section numbering including \appendix reset
    nodes = [
        _mk_node("s1", "section", r"\section{Introduction}\label{sec:intro}", title="Introduction", metadata={"level": 1}),
        _mk_node("s1a", "section", r"\subsection{Motivation}", title="Motivation", metadata={"level": 2}),
        _mk_node("s2", "section", r"\section{Method}\label{sec:method}", title="Method", metadata={"level": 1}),
        _mk_node("app", "other", r"\appendix"),
        _mk_node("sa", "section", r"\section{Proofs}\label{sec:proofs}", title="Proofs", metadata={"level": 1}),
        _mk_node("sa1", "section", r"\subsection{Helper Lemma}", title="Helper Lemma", metadata={"level": 2}),
    ]
    sec_nums = compute_latex_section_numbers(nodes)
    assert sec_nums["s1"] == "1"
    assert sec_nums["s1a"] == "1.1"
    assert sec_nums["s2"] == "2"
    assert sec_nums["sa"] == "A"
    assert sec_nums["sa1"] == "A.1"


def test_three_axis_router_separates_empirical_arch_and_physical_vs_generative_diffusion():
    # Empirical architecture paper with ONE helper proposition should NOT be routed to `theory`!
    arch_nodes = [
        _mk_node("a", "abstract", "We propose a sparse routing Transformer architecture achieving 84.2% ImageNet accuracy across 5 benchmarks."),
        _mk_node("p1", "proposition", r"\begin{proposition} Routing norm is bounded. \end{proposition}"),
        _mk_node("t1", "table", r"\begin{tabular}{lc} Model & Acc \\ Ours & 84.2 \end{tabular}"),
        _mk_node("t2", "table", r"\begin{tabular}{lc} Model & Latency \\ Ours & 4.1ms \end{tabular}"),
        _mk_node("f1", "figure", r"\begin{figure}\caption{Ablation on ImageNet and CIFAR-100.}\end{figure}"),
        _mk_node("e1", "paragraph", "In our experiments on ImageNet, CIFAR-100, and ADE20K, our backbone outperforms ViT and ResNet baselines."),
    ]
    ptype, domain = _guess_paper_type_and_domain(arch_nodes)
    assert ptype != "theory", f"Empirical architecture paper misrouted to {ptype}"

    # Physical molecular diffusion paper should route to ai_for_science, NOT generative!
    phys_nodes = [
        _mk_node("a", "abstract", "We model thermal diffusion in protein folding and Navier-Stokes fluid PDE transport across molecular crystal lattices."),
        _mk_node("p", "paragraph", "Finite-element PDE solvers and molecular dynamics trajectories validate the heat diffusion coefficient."),
    ]
    _, phys_dom = _guess_paper_type_and_domain(phys_nodes)
    assert phys_dom == "ai_for_science"

    # Generative diffusion model paper should route to generative
    gen_nodes = [
        _mk_node("a", "abstract", "We train a latent diffusion model with classifier-free guidance and score matching for text-to-image synthesis (FID 2.1)."),
        _mk_node("p", "paragraph", "Denoising diffusion probabilistic models and flow matching generate photorealistic images."),
    ]
    _, gen_dom = _guess_paper_type_and_domain(gen_nodes)
    assert gen_dom == "generative"


def test_stage15_internal_contradictions_detection():
    nodes = [
        _mk_node("p0", "paragraph", "Exact statistical testing yields p = 2.2e-15 on the primary split."),
        _mk_node("p1", "paragraph", "Across all benchmarks our method achieves p < 10^{-15} while adding no additional parameters."),
        _mk_node("t1", "table", r"\begin{tabular}{lcc} Model & Params & Acc \\ Baseline & 130M & 84.8 \\ Ours & 131M & 84.7 \end{tabular}\caption{Main comparison}\label{tab:params}"),
    ]
    contras = detect_internal_contradictions(nodes)
    cats_en = {c.get("category_en", "") for c in contras}
    assert any("Statistical Contradiction" in c for c in cats_en), cats_en
    assert any("Zero-Parameter" in c for c in cats_en), cats_en
    assert all(c.get("why_en") and c.get("why") for c in contras)


def test_coherence_v71_pem_wiring_register_seam_and_sibling_caption_asymmetry():
    nodes = [
        _mk_node("s1", "section", r"\section{Introduction}", title="Introduction"),
        _mk_node("p1", "paragraph", "Our groundbreaking comprehensive framework dramatically outperforms all baselines on standard benchmarks."),
        _mk_node("p1b", "paragraph", "Our unprecedented architecture seamlessly and effortlessly solves every evaluation split."),
        _mk_node("f1", "figure", r"\begin{figure}\caption{Overview.}\end{figure}", title="Fig 1", metadata={"caption": "Overview."}),
        _mk_node("f2", "figure", r"\begin{figure}\caption{Short baseline curve.}\end{figure}", title="Fig 2", metadata={"caption": "Short baseline curve."}),
        _mk_node("s2", "section", r"\section{Method}", title="Method"),
        _mk_node("p2", "paragraph", "Each block computes a residual mapping."),
    ]
    narrative = {
        "core_scientific_question": "Why does depth degrade training accuracy?",
        "epistemic_model": {
            "central_claim": "Identity shortcuts resolve optimization degradation.",
            "competing_hypotheses": [{"hypothesis": "Overfitting causes higher error", "elimination_evidence": "Training error itself increases"}],
            "baseline_reductions": [{"baseline": "Plain CNN", "exact_limit": "When shortcut weight is zero"}],
        },
    }
    charter = build_coherence_charter(nodes, narrative, {})
    assert charter["central_claim"] == "Identity shortcuts resolve optimization degradation."
    assert len(charter["competing_hypotheses"]) == 1
    assert len(charter["baseline_reductions"]) == 1

    # De-hype p1 while leaving its immediate neighbor p1b filled with unqualified superlatives -> adjacent_register_seam!
    mv = MergedView(
        mode="preview",
        blocks=[
            MergedBlock(
                node_id=n.id,
                type=n.type,
                text=(
                    "We evaluate residual networks on standard image benchmarks with fixed depth."
                    if n.id == "p1"
                    else (
                        r"\begin{figure}\caption{" + " ".join(["detailed"] * 45) + r"}\end{figure}"
                        if n.id == "f2"
                        else n.text
                    )
                ),
                original_text=n.text,
                anchor=n.anchor,
                title=n.title,
                metadata=n.metadata,
            )
            for n in nodes
        ],
    )
    audit = audit_merged_manuscript_coherence(nodes, mv, [], [])
    seams_by_type = {s["seam_type"]: s for s in audit["seams"]}
    assert "adjacent_register_seam" in seams_by_type
    assert seams_by_type["adjacent_register_seam"]["origin"] == "edit_introduced"
    assert seams_by_type["adjacent_register_seam"].get("description_en")
    assert "sibling_figure_caption_asymmetry" in seams_by_type
    assert audit.get("summary_en")


def test_blind_lab_v2_three_track_delta_fidelity_and_strict_bools(tmp_path: Path):
    orig = tmp_path / "orig.md"
    rev = tmp_path / "rev.md"
    orig.write_text("# Draft\n\nOriginal prose with a pre-existing p-value typo.", encoding="utf-8")
    rev.write_text("# Draft\n\nSharper curiosity prose preserving the same scientific scope.", encoding="utf-8")

    pkg = BlindEvaluator.bidirectional_package(
        orig.read_text(encoding="utf-8"),
        rev.read_text(encoding="utf-8"),
        tmp_path / "blind",
    )
    judgments = [
        {
            "model_family": "ReviewerModel",
            "role_id": "area_chair",
            "direction": "forward",
            "x_factual_pass": "false",  # string "false" MUST parse to False, NOT True!
            "y_factual_pass": "false",
            "delta_fidelity_status": "pre_existing",
            "overall_winner": "Y",
            "dimension_scores": {"curiosity_pull": {"X": 6.0, "Y": 8.0}},
            "summary_zh": "改进明显，原稿存在固有笔误。",
            "summary_en": "Clear improvement; typo is pre-existing in original.",
            "shared_preexisting_errata": ["Pre-existing p-value typo in Table 1"],
        },
        {
            "model_family": "ReviewerModel",
            "role_id": "area_chair",
            "direction": "swapped",
            "x_factual_pass": False,
            "y_factual_pass": False,
            "delta_fidelity_status": "pre_existing",
            "overall_winner": "X",
            "dimension_scores": {"curiosity_pull": {"X": 8.2, "Y": 6.1}},
            "summary_zh": "反向同样改后更佳。",
            "summary_en": "Swapped direction also prefers revised.",
            "shared_preexisting_errata": ["Pre-existing p-value typo in Table 1"],
        },
    ]
    key_data = json.loads(Path(pkg["key_path"]).read_text(encoding="utf-8"))
    report = BlindEvaluator.score_bidirectional(key_data, judgments)
    # Track 1 strict absolute soundness: string "false" parsed as False -> both vetoed NEITHER!
    assert report["bidirectional_counts"]["both_vetoed_neither"] == 1
    assert report["by_model"]["ReviewerModel"]["neither"] == 2
    # Track 2 edit-delta fidelity: pre-existing shared errata does NOT falsely veto a clear revised win!
    assert report["delta_fidelity_counts"]["revised_consistent_win"] == 1
    assert report["shared_preexisting_errata"]


def test_skill_md_cli_commands_are_valid():
    skill_path = REPO / "skill" / "paper-studio" / "SKILL.md"
    text = skill_path.read_text(encoding="utf-8")
    # None of the 4 broken v7.0 commands may exist anywhere in SKILL.md!
    assert "paperstudio optimize" not in text
    assert "--report-lang" not in text
    assert "paperstudio blind-review" not in text
    assert "--approved-plan --consent" not in text

    # Verify every `paperstudio <subcommand>` listed in SKILL.md is a real Typer command!
    valid_cmds = {
        (cmd.name or (cmd.callback.__name__.replace("_", "-") if cmd.callback else ""))
        for cmd in cli_app.registered_commands
    } | {grp.name for grp in cli_app.registered_groups if grp.name}
    found = set(re.findall(r"\bpaperstudio\s+([a-z][a-z0-9-]*)", text))
    assert found, "Expected CLI commands in SKILL.md"
    unknown = found - valid_cmds
    assert not unknown, f"SKILL.md references non-existent CLI commands: {unknown}"


def test_examples_mini_residual_study_e2e(tmp_path: Path):
    example_tex = REPO / "examples" / "mini_residual_study" / "main.tex"
    assert example_tex.is_file()
    runner = CliRunner()
    proj_dir = tmp_path / "mini.paperproject"
    out_dir = tmp_path / "exported"

    for args in (
        ["open", str(example_tex), "--project", str(proj_dir), "--json"],
        ["diagnose", str(proj_dir), "--json"],
        ["approve", str(proj_dir), "--all"],
        ["analyze", str(proj_dir), "--json"],
        ["batch-decide", str(proj_dir), "--accept-pass"],
        ["export", str(proj_dir), str(out_dir), "--export-mode", "private_audit", "--json"],
    ):
        res = runner.invoke(cli_app, args)
        assert res.exit_code == 0, (args, res.output)
    assert (out_dir / "main.tex").is_file()
    assert (out_dir / "paperstudio_report.html").is_file()


def test_server_v71_security_custom_protection_signoff_preflight_and_pdf_gating(tmp_path: Path):
    app = create_app(workspace_root=tmp_path)
    client = TestClient(app)

    # 1. ZIP path traversal (`../evil.tex`) MUST be rejected with HTTP 400!
    evil_zip = io.BytesIO()
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.tex", r"\documentclass{article}\begin{document}x\end{document}")
    r_evil = client.post(
        "/api/projects/upload",
        files={"file": ("evil.zip", evil_zip.getvalue(), "application/zip")},
    )
    assert r_evil.status_code == 400

    # 2. Upload clean LaTeX project, analyze, custom edit -> plain accept MUST NOT overwrite custom text!
    tex = r"""\documentclass{article}
\begin{document}
\section{Introduction}
It is worth noting that we present a novel framework achieving 85\% accuracy.
\end{document}
"""
    r_up = client.post(
        "/api/projects/upload",
        files={"file": ("paper.tex", tex.encode("utf-8"), "text/plain")},
    )
    assert r_up.status_code == 200
    pid = r_up.json()["project"]["id"]

    # Add an actionable proposal via service helper on the same project dir
    svc = PaperStudioService()
    proj = svc.load_project(r_up.json()["project"]["project_dir"])
    st = svc.get_state(proj.id)
    p_node = next(n for n in st.nodes if "worth noting" in n.text)
    from paperstudio.models import PatchOp, Proposal
    prop = Proposal(
        kind="replace",
        issue_dimension="over_defense",
        title="Trim hedge",
        why_hard_to_read="Filler hedge.",
        how_revised="Remove hedge.",
        source_anchors=[p_node.anchor],
        suggested_ops=[PatchOp(op="replace", anchor=p_node.anchor, new_text="We present a framework achieving 85\\% accuracy.")],
    )
    svc.add_proposals(st.project.id, [prop])
    prop_id = svc.get_state(st.project.id).proposals[0].id

    # Custom edit via API
    r_edit = client.post(
        f"/api/projects/{pid}/proposals/{prop_id}/edit",
        json={"new_text": "Our custom phrasing achieves 85\\% accuracy."},
    )
    assert r_edit.status_code == 200
    assert r_edit.json()["state"]["proposals"][0]["status"] == "custom"

    # Plain decide("accept") MUST fail closed (HTTP 400) rather than silently reverting custom text to AI!
    r_acc = client.post(
        f"/api/projects/{pid}/proposals/{prop_id}/decide",
        json={"decision": "accept"},
    )
    assert r_acc.status_code == 400
    assert client.get(f"/api/projects/{pid}/state").json()["state"]["proposals"][0]["status"] == "custom"

    # Explicit revert_to_suggested=True transitions to accept (AI suggestion)
    r_rev = client.post(
        f"/api/projects/{pid}/proposals/{prop_id}/decide",
        json={"decision": "accept", "revert_to_suggested": True},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["state"]["proposals"][0]["status"] == "accept"

    # 3. Signoff-preflight endpoint works cleanly
    r_pf = client.get(f"/api/projects/{pid}/proposals/{prop_id}/signoff-preflight")
    assert r_pf.status_code == 200
    pf_body = r_pf.json()
    assert pf_body["proposal_id"] == prop_id
    assert {"can_sign", "can_sign_with_dependencies", "hard_blockers", "signable_codes", "missing_dependencies"} <= set(pf_body)

    # 4. review-bundle.zip?mode=accepted NEVER falsifies a preview PDF as revised_accepted.pdf
    proj_dir = Path(r_up.json()["project"]["project_dir"])
    (proj_dir / "artifacts").mkdir(parents=True, exist_ok=True)
    (proj_dir / "artifacts" / "revised.pdf").write_bytes(b"%PDF-1.4 preview-only")
    r_zip = client.get(f"/api/projects/{pid}/review-bundle.zip?mode=accepted")
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
        assert "pdfs/revised_accepted.pdf" not in zf.namelist()
