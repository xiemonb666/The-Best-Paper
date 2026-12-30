"""Tests for Paper Studio v9.0 Layer 0 Baseline Audit, Layer 2/5 Semantic Flow & 179-Paper Laws."""

from __future__ import annotations

from paperstudio.v9.baseline_audit import audit_manuscript_baseline
from paperstudio.v9.semantic_flow import (
    audit_subtraction_and_voice,
    compute_clean_symbol_forensics,
    extract_clean_prose_from_tex,
    load_v9_three_layer_laws,
)


def test_v9_packaged_179_paper_three_layer_laws():
    laws = load_v9_three_layer_laws()
    assert laws["schema_version"] == "9.0"
    assert laws["counts"] == {"classics": 134, "controls": 45, "total_pdfs_analyzed": 179}
    assert len(laws["classic_genomes_134"]) == 134
    assert len(laws["layer3_symbol_and_rhythm_laws_42"]) == 42
    assert set(laws["five_track_profiles"].keys()) == {
        "theory",
        "architecture_mechanism",
        "generative_vision",
        "llm_rl_empirical",
        "nature_science_ai4s",
    }
    # Verify exact 0% decorative pipeline box finding in 134 classics vs 20% controls
    fig_roles = laws["layer1_semantic_genome_laws"]["categorical_tests"]["figure1_semantic_role"]
    assert fig_roles["classic_pct"]["DECORATIVE_PIPELINE_BOXES"] == 0.0
    assert fig_roles["control_pct"]["DECORATIVE_PIPELINE_BOXES"] == 20.0


def test_baseline_audit_catches_hardcoded_missing_figures_and_tabular_placeholders():
    tex = r"""
\documentclass{article}
\begin{document}
\section{Introduction}
We illustrate our protocol in Fig. 1 and evaluate empirical benchmarks in Fig. 4 and Fig. 5.
See also \ref{thm:missing}.
\begin{figure}[t]
\begin{tabular}{cc}
A & B \\
\end{tabular}
\caption{Text box pretending to be a figure.}
\end{figure}
\section{Proof Sketch}
By AL1, AL2, AL3, U1, U2, L1, L2, P1, P2, P3, P4, P8, D1, D7-D9 we conclude.
\vspace{-8pt}
\end{document}
"""
    rep = audit_manuscript_baseline(tex, appendix_tag_warn_threshold=8, appendix_tag_block_threshold=20)
    assert rep.deliverable_clean is False
    assert "thm:missing" in rep.dangling_latex_refs
    assert rep.hardcoded_missing_figures == [4, 5]
    assert rep.tabular_only_figure_count == 1
    assert rep.appendix_tag_unique_main >= 10
    codes = {d.code for d in rep.defects}
    assert {
        "dangling_latex_ref",
        "hardcoded_missing_figure_ref",
        "tabular_placeholder_figure",
        "appendix_tag_density_high",
        "layout_compression_hack",
    } <= codes


def test_baseline_audit_clean_tikz_manuscript_passes():
    tex = r"""
\documentclass{article}
\begin{document}
\section{Introduction}
Figure~\ref{fig:tree} shows the exact decision tree.
\begin{figure}[t]
\begin{tikzpicture}
\draw (0,0) -- (1,1);
\end{tikzpicture}
\caption{Decision tree.}
\label{fig:tree}
\end{figure}
\end{document}
"""
    rep = audit_manuscript_baseline(tex)
    assert rep.deliverable_clean is True
    assert rep.blocking_count == 0
    assert rep.tabular_only_figure_count == 0
    assert rep.hardcoded_missing_figures == []


def test_resnet_attention_mid_sentence_however_regression():
    """Mid-sentence ', however,' MUST NOT be miscounted as sentence-initial 'However,'."""
    tex = r"""
\begin{document}
\section{Introduction}
Recent work has achieved significant improvements in computational efficiency through factorization tricks \cite{a}.
The fundamental constraint of sequential computation, however, remains.
In all but a few cases \cite{b}, however, such attention mechanisms are used with recurrence.
This problem, however, has been largely addressed by normalized initialization.
No approximate inference or Markov chains are necessary.
\end{document}
"""
    prose = extract_clean_prose_from_tex(tex)
    sym = compute_clean_symbol_forensics(prose)
    assert sym.sent_init_however_1k == 0.0
    assert sym.mid_sent_however_1k > 0.0
    assert sym.mid_to_total_however_pct == 100.0
    assert sym.comma_free_sent_pct > 0.0


def test_subtraction_and_voice_auditor_catches_bloat_parens_adverbs_and_title_dup():
    base_tex = r"""
\begin{document}
\section{Introduction}
Batch schedules commit to samples before feedback arrives. Extra batches unlock cancellation.
\end{document}
"""
    revised_tex = r"""
\begin{document}
\section{Introduction}
Surprisingly, batch schedules commit to samples before feedback arrives (assuming that $s \ge \ln R$ and all arms are independent).
Remarkably, extra batches unlock cancellation across all requests.
Crucially, this changes worst-case sample complexity.

\paragraph{Which searches should continue?}
Which searches should continue when the deadline arrives?

Extra padding paragraph to ensure expansion bloat exceeds five percent easily in this unit test case.
More words describing the exact same known request and unknown request rate separation again and again.
\end{document}
"""
    audit = audit_subtraction_and_voice(revised_tex, track="theory", baseline_source_tex=base_tex)
    codes = {f.code for f in audit.subtraction_findings}
    assert "load_bearing_condition_in_parens" in codes
    assert "evaluative_adverb_inflation" in codes
    assert "title_duplicate_question" in codes
    assert "uncompensated_expansion_bloat" in codes
    assert audit.net_word_delta_pct is not None and audit.net_word_delta_pct > 5.0


def test_appendix_qualified_figure_refs_are_not_false_positives():
    tex = r"""
\begin{document}
\section{Experiments}
See Figure~\ref{fig:main} for the timeline and Appendix~Figure~4 and Supplementary Figure 5 for curves.
\begin{figure}[t]
\begin{tikzpicture}\draw (0,0)--(1,0);\end{tikzpicture}
\caption{Main diagram.}
\label{fig:main}
\end{figure}
\end{document}
"""
    rep = audit_manuscript_baseline(tex)
    assert rep.deliverable_clean is True
    assert rep.hardcoded_missing_figures == []


def test_icml_fig2_exact_formula_counterexample_and_fixed_spec(tmp_path):
    """Verify exact ICML Fig. 2 formula w_i = max(0, min(s - k_i, t_i - d)) across d=0, d=s, w_i<s-d."""
    import shutil

    from paperstudio.v9 import BoundaryAssertion, MathVisualSpec, verify_visual_spec

    # Naive broken original Fig. 2 claimed s - w_i fits in d slots (fails at d=0!)
    broken_spec = MathVisualSpec(
        figure_id="fig2-broken",
        claim_ids=["C2-high"],
        question_answered="Do remaining slots fit into d calendar slots?",
        semantic_role="PRIMITIVE_BLUEPRINT",
        visual_kind="timeline",
        source_data_or_formula="w_i = max(0, min(s - k_i, t_i - d)); naive remainder <= d",
        boundary_assertions=[
            BoundaryAssertion(
                case_id="d_zero_overflow",
                description="At d=0, s - w_i >= k_i > 0 overflows d=0 slots",
                params={"s": 8, "d": 0, "k_i": 4, "t_i": 6},
                expression="s - max(0, min(s - k_i, t_i - d)) <= d",
            ),
        ],
    )
    broken_report = verify_visual_spec(broken_spec)
    assert broken_report.passed is False
    assert len(broken_report.failed_assertions) == 1

    # Fixed Fig. 2 verifies exact slot conservation & menu exponent D_J = J**(1 - d/s) across all boundaries
    tikz = r"\begin{tikzpicture}\draw (0,0) -- (2,0); \node at (1,0.3) {$D_J = J^{1-d/s}$};\end{tikzpicture}"
    fixed_spec = MathVisualSpec(
        figure_id="fig2-fixed",
        claim_ids=["C2-high"],
        question_answered="How do delayed full runs yield D_J = J^{1-d/s}?",
        semantic_role="PRIMITIVE_BLUEPRINT",
        visual_kind="tikz_timeline",
        source_data_or_formula="w_i = max(0, min(s - k_i, t_i - d)); D_J = J**(1 - d/s)",
        boundary_assertions=[
            BoundaryAssertion(
                case_id="interior_s8_d2",
                description="Interior case s=8, d=2, k_i=4, t_i=6",
                params={"s": 8, "d": 2, "k_i": 4, "t_i": 6, "J": 16},
                expression=(
                    "max(0, min(s - k_i, t_i - d)) == 4 "
                    "and max(0, min(s - k_i, t_i - d)) + (s - max(0, min(s - k_i, t_i - d))) == s "
                    "and (J**(1 - d/s))**s / (J**max(0, min(s - k_i, t_i - d))) >= 1"
                ),
            ),
            BoundaryAssertion(
                case_id="boundary_d0",
                description="Boundary d=0: remaining slots s - w_i >= k_i > 0, no overflow",
                params={"s": 8, "d": 0, "k_i": 4, "t_i": 6, "J": 16},
                expression=(
                    "max(0, min(s - k_i, t_i - d)) <= s - d "
                    "and s - max(0, min(s - k_i, t_i - d)) >= k_i "
                    "and isclose(J**(1 - d/s), J)"
                ),
            ),
            BoundaryAssertion(
                case_id="boundary_ds",
                description="Boundary d=s: t_i <= d forces w_i == 0 and D_J == 1",
                params={"s": 8, "d": 8, "k_i": 4, "t_i": 6, "J": 16},
                expression="max(0, min(s - k_i, t_i - d)) == 0 and isclose(J**(1 - d/s), 1.0)",
            ),
        ],
        tikz_source=tikz,
    )
    has_compiler = bool(shutil.which("pdflatex") or shutil.which("tectonic"))
    out_pdf = tmp_path / "fig2_fixed.pdf"
    report = verify_visual_spec(fixed_spec, compile_tikz=has_compiler, out_pdf_path=out_pdf)
    assert report.passed is True
    assert len(report.passed_assertions) == 3
    if has_compiler:
        assert report.compile_status == "compiled"
        assert out_pdf.is_file() and out_pdf.stat().st_size > 0


def test_v9_cli_and_server_endpoints(tmp_path):
    from fastapi.testclient import TestClient
    from typer.testing import CliRunner

    from paperstudio.cli import app as cli_app
    from paperstudio.server.app import create_app

    tex_path = tmp_path / "paper.tex"
    tex_path.write_text(
        r"""\documentclass{article}
\begin{document}
\section{Introduction}
Prepaying tests commits before feedback arrives.
\begin{figure}[t]
\begin{tikzpicture}\draw (0,0)--(1,1);\end{tikzpicture}
\caption{Exact timeline.}
\label{fig:1}
\end{figure}
\end{document}
""",
        encoding="utf-8",
    )
    proj_path = tmp_path / "test.paperproject"
    runner = CliRunner()
    res_open = runner.invoke(cli_app, ["open", str(tex_path), "--project", str(proj_path)])
    assert res_open.exit_code == 0, res_open.output

    res_audit = runner.invoke(cli_app, ["v9-audit", str(proj_path), "--track", "theory", "--json"])
    assert res_audit.exit_code == 0, res_audit.output
    assert '"deliverable_clean": true' in res_audit.output

    res_std = runner.invoke(cli_app, ["standard", "--v9", "--type", "theory"])
    assert res_std.exit_code == 0, res_std.output
    assert "THREE-LAYER" in res_std.output.upper()

    client = TestClient(create_app(initial_project_dirs=[proj_path]))
    laws_resp = client.get("/api/v9/laws")
    assert laws_resp.status_code == 200
    assert laws_resp.json()["counts"]["total_pdfs_analyzed"] == 179

    proj_id = client.get("/api/projects").json()["projects"][0]["id"]
    audit_resp = client.get(f"/api/projects/{proj_id}/v9-audit?track=theory")
    assert audit_resp.status_code == 200
    payload = audit_resp.json()
    assert payload["baseline_before"]["deliverable_clean"] is True
    assert payload["baseline_after"]["deliverable_clean"] is True
    assert payload["semantic_flow_after"]["track"] == "theory"
