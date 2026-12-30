"""Comprehensive unit & integration tests for Paper Studio v11.0 Venue, AST Title/Appendix, and Clean Corpus."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf as fitz

from paperstudio.ingest.latex import ingest_latex
from paperstudio.v9.baseline_audit import audit_manuscript_baseline
from paperstudio.venue import (
    SpaceTransaction,
    audit_double_blind_anonymity,
    audit_pdf_typography,
    audit_venue_compliance,
    list_venue_policies,
    measure_compiled_page_budget,
    resolve_appendix_budget_ceiling,
    resolve_venue_policy,
    verify_space_transaction,
)


def _make_synthetic_pdf(path: Path, page_specs: list[dict], *, metadata: dict | None = None, toc: list | None = None) -> Path:
    doc = fitz.open()
    for spec in page_specs:
        page = doc.new_page(width=612, height=792)
        y = spec.get("start_y", 72)
        for item in spec.get("items", []):
            text = item["text"]
            size = item.get("size", 10.0)
            x = item.get("x", 72)
            iy = item.get("y", y)
            font = "hebo" if item.get("bold") else "helv"
            page.insert_text((x, iy), text, fontsize=size, fontname=font)
            y = iy + size * 1.45
    if metadata:
        doc.set_metadata(metadata)
    if toc:
        doc.set_toc(toc)
    doc.save(str(path))
    doc.close()
    return path


def test_latex_ingest_exposes_editable_title_running_title_and_appendix_zones(tmp_path: Path) -> None:
    tex = r"""\documentclass{article}
\title[Short Sync]{The Sample Cost of Synchronization}
\icmltitlerunning{Sample Cost of Synchronization}
\author{Jane Doe}
\thanks{Supported by NSF Grant 123456.}
\begin{document}
\maketitle
\begin{abstract}
Short abstract.
\end{abstract}
\section{Introduction}
Main body paragraph.
\appendix
\section{Proof of Theorem A}
Appendix proof paragraph.
\begin{appendices}
\section{Additional Experiments}
More appendix material.
\end{appendices}
\end{document}
"""
    src = tmp_path / "main.tex"
    src.write_text(tex, encoding="utf-8")
    res = ingest_latex(src)

    title_nodes = [n for n in res.nodes if n.type == "title"]
    running_nodes = [n for n in res.nodes if n.type == "running_title"]
    author_nodes = [n for n in res.nodes if n.metadata.get("command") in {"author", "thanks"}]
    assert len(title_nodes) == 1
    assert title_nodes[0].read_only is False
    assert title_nodes[0].title == "The Sample Cost of Synchronization"
    assert title_nodes[0].metadata["short_title_arg"] == "Short Sync"
    assert title_nodes[0].metadata["zone"] == "frontmatter"

    assert len(running_nodes) == 1
    assert running_nodes[0].read_only is False
    assert running_nodes[0].title == "Sample Cost of Synchronization"

    # Author and thanks MUST remain strictly read-only!
    assert len(author_nodes) == 2
    assert all(n.read_only is True for n in author_nodes)

    # Persistent zone transitions across \appendix and \begin{appendices}
    intro = next(n for n in res.nodes if n.type == "section" and n.title == "Introduction")
    app_a = next(n for n in res.nodes if n.type == "section" and n.title == "Proof of Theorem A")
    app_b = next(n for n in res.nodes if n.type == "section" and n.title == "Additional Experiments")
    assert intro.metadata["zone"] == "main"
    assert app_a.metadata["zone"] == "appendix"
    assert app_b.metadata["zone"] == "appendix"


def test_baseline_audit_does_not_mistruncate_short_main_body_with_huge_appendix() -> None:
    main = "\\begin{document}\n\\section{Introduction}\nShort main body with Fig.~\\ref{fig:ok}.\n\\begin{figure}\\begin{tikzpicture}\\draw (0,0)--(1,1);\\end{tikzpicture}\\caption{Ok}\\label{fig:ok}\\end{figure}\n"
    huge_app = "\\appendix\n\\section{Proofs}\n" + ("Proof detail line with equation and lemma. " * 1200) + "\n\\end{document}\n"
    rep = audit_manuscript_baseline(main + huge_app)
    assert rep.deliverable_clean is True


def test_venue_registry_2025_2027_and_unknown_venue_fail_closed() -> None:
    policies = list_venue_policies()
    assert len(policies) >= 20
    icml26 = resolve_venue_policy("ICML", year=2026, phase="initial")
    icml27 = resolve_venue_policy("ICML", year=2027, phase="initial")
    iclr27 = resolve_venue_policy("ICLR", year=2027, phase="initial")
    cvpr27 = resolve_venue_policy("CVPR", year=2027, phase="initial")
    ieee_init = resolve_venue_policy("ieee_tit_initial")
    ieee_final = resolve_venue_policy("ieee_tit_final")

    assert icml26 is not None and icml26.main_page_limit == 8
    assert icml27 is not None and icml27.ai_disclosure_required is True
    assert iclr27 is not None and iclr27.ai_disclosure_required is True
    assert cvpr27 is not None and cvpr27.supplement_delivery == "separate_zip_or_pdf"
    assert ieee_init is not None and ieee_init.total_page_hard_limit == 50
    assert ieee_final is not None and ieee_final.total_page_hard_limit == 25

    # Unknown venue MUST return None / UNKNOWN (never silently PASS!)
    assert resolve_venue_policy("FictionalConf", year=2099) is None
    unknown_rep = audit_venue_compliance(None, "\\section{Intro} Hello")
    assert unknown_rep.status == "UNKNOWN"


def test_venue_compliance_blocks_missing_or_stub_impact_statement_and_cvpr_appendix() -> None:
    icml26 = resolve_venue_policy("icml_2026_initial")
    assert icml26 is not None

    # Missing Impact Statement -> BLOCK
    r_missing = audit_venue_compliance(icml26, "\\section{Introduction} Hello.\n\\bibliography{refs}")
    assert r_missing.status == "FAIL"
    assert any("MISSING_MANDATORY_IMPACT_STATEMENT" in f.code for f in r_missing.findings)

    # Stub Impact Statement (heading only, <15 words) -> BLOCK
    r_stub = audit_venue_compliance(icml26, "\\section*{Impact Statement}\nNone.\n\\bibliography{refs}")
    assert r_stub.status == "FAIL"
    assert any("STUB_MANDATORY_IMPACT_STATEMENT" in f.code for f in r_stub.findings)

    # Substantive Impact Statement before References -> PASS
    r_ok = audit_venue_compliance(
        icml26,
        "\\section{Introduction}\nBody.\n\\section*{Impact Statement}\n"
        "This paper advances theoretical understanding of adaptive sample complexity in machine learning evaluation, "
        "with no direct negative societal impacts anticipated beyond standard statistical decision-making risks.\n"
        "\\bibliography{refs}",
    )
    assert r_ok.status == "PASS"

    # CVPR forbids appendix in main PDF
    cvpr26 = resolve_venue_policy("cvpr_2026_initial")
    r_cvpr = audit_venue_compliance(cvpr26, "\\section{Intro} Body.", has_appendix_in_main_pdf=True)
    assert r_cvpr.status == "FAIL"
    assert any(f.code == "APPENDIX_IN_MAIN_PDF_FORBIDDEN" for f in r_cvpr.findings)


def test_compiled_page_budget_catches_floating_table_on_page_9_and_passes_valid_8p_icml(tmp_path: Path) -> None:
    icml26 = resolve_venue_policy("icml_2026_initial")
    assert icml26 is not None

    # Case 1: Valid 8p main + p.9 Impact Statement & References + p.10-12 Appendix A
    good_pages = [
        {"items": [{"text": "Title of Paper", "size": 16, "bold": True}, {"text": "Abstract", "size": 11, "bold": True}, {"text": "Main prose line " * 8}]},
    ] + [
        {"items": [{"text": f"Section {i} Main body content paragraph text " * 6, "size": 10}]}
        for i in range(2, 9)
    ] + [
        {"items": [
            {"text": "Impact Statement", "size": 11, "bold": True},
            {"text": "This theoretical work studies minimax sample complexity with no direct societal harm.", "size": 10},
            {"text": "References", "size": 11, "bold": True, "y": 240},
            {"text": "[1] Author A. Classic Paper. ICML, 2024.", "size": 9, "y": 265},
        ]},
        {"items": [
            {"text": "A. Proof of Main Theorem", "size": 12, "bold": True},
            {"text": "Full proof details in appendix.", "size": 10},
        ]},
    ]
    good_pdf = _make_synthetic_pdf(tmp_path / "good_icml.pdf", good_pages)
    rep_good = measure_compiled_page_budget(good_pdf, icml26)
    assert rep_good.status == "PASS"
    assert rep_good.last_counted_physical_page == 8
    assert rep_good.appendix_pages == [10]
    assert rep_good.reference_pages == [9]

    # Case 2: Main-body Table 2 floats onto page 9 (inside References page!) -> HARD FAIL!
    bad_pages = list(good_pages)
    bad_pages[8] = {
        "items": [
            {"text": "Impact Statement", "size": 11, "bold": True},
            {"text": "Substantive societal impact statement paragraph here.", "size": 10},
            {"text": "References", "size": 11, "bold": True, "y": 200},
            {"text": "[1] Author A. Classic Paper. ICML, 2024.", "size": 9, "y": 225},
            {"text": "Table 2: Main benchmark comparison across all 57 subjects.", "size": 9, "y": 420},
        ]
    }
    bad_pdf = _make_synthetic_pdf(tmp_path / "float_escape.pdf", bad_pages)
    rep_bad = measure_compiled_page_budget(bad_pdf, icml26)
    assert rep_bad.status == "FAIL"
    assert rep_bad.last_counted_physical_page == 9
    assert any(r.region_kind == "MAIN_TABLE" for r in rep_bad.overflow_regions)

    # SpaceTransaction reconciliation marks regression when target overflows
    tx = SpaceTransaction(transaction_id="TX-1", reader_problem="Add main table", estimated_cost_pages=0.25)
    tx_bad = verify_space_transaction(tx, rep_good, rep_bad)
    assert tx_bad.status == "BUDGET_REGRESSION" and not tx_bad.boundary_check_passed


def test_anonymity_auditor_catches_source_and_pdf_metadata_leaks(tmp_path: Path) -> None:
    icml26 = resolve_venue_policy("icml_2026_initial")
    leaked_pdf = _make_synthetic_pdf(
        tmp_path / "leaked.pdf",
        [{"items": [{"text": "Contact jane.doe@stanford.edu or NSF Grant IIS-2024999."}]}],
        metadata={"author": "Jane Doe"},
    )
    rep = audit_double_blind_anonymity(
        policy=icml26,
        source_texts={
            "main.tex": r"\author{Jane Doe} Code at https://github.com/janedoe/secretrepo. In our previous work \cite{doe2024}.",
        },
        pdf_path=leaked_pdf,
    )
    assert rep.status == "FAIL"
    codes = {lk.code for lk in rep.leaks}
    assert {
        "NON_ANONYMOUS_AUTHOR_COMMAND",
        "IDENTIFYING_CODE_URL",
        "PDF_AUTHOR_METADATA_LEAK",
        "PDF_TEXT_EMAIL_LEAK",
        "PDF_TEXT_GRANT_LEAK",
    } <= codes

    # Clean anonymous submission (including official ICML placeholder anon.email@domain.com) -> PASS
    clean_pdf = _make_synthetic_pdf(
        tmp_path / "clean.pdf",
        [{"items": [{"text": "Anonymous Authors. Correspondence: <anon.email@domain.com>. Code at https://anonymous.4open.science/r/demo-1234."}]}],
        metadata={"author": "Anonymous Authors"},
    )
    rep_clean = audit_double_blind_anonymity(
        policy=icml26,
        source_texts={"main.tex": r"\author{Anonymous Authors}"},
        pdf_path=clean_pdf,
    )
    assert rep_clean.status == "PASS"

    # Wrapped author-initial line ("N. Learning with...") inside References must NOT trigger false appendix start
    from paperstudio.manuscript.inventory import build_pdf_page_inventory

    ref_wrap_pdf = _make_synthetic_pdf(
        tmp_path / "ref_wrap.pdf",
        [
            {"items": [{"text": "1. Introduction", "size": 12, "bold": True}, {"text": "Main prose.", "size": 10}]},
            {"items": [
                {"text": "References", "size": 11, "bold": True},
                {"text": "Fatras, K., Zine, Y., and Courty,", "size": 9},
                {"text": "N. Learning with minibatch Wasserstein: Asymptotic and", "size": 9},
                {"text": "gradient properties. In AISTATS, pp. 2131-2141, 2020.", "size": 9},
            ]},
            {"items": [{"text": "A. Scalar sampling and proofs", "size": 12, "bold": True}, {"text": "Proof details.", "size": 10}]},
        ],
    )
    inv_wrap = build_pdf_page_inventory(ref_wrap_pdf)
    assert inv_wrap.appendix_start_page == 3
    assert inv_wrap.mixed_boundary_pages == ()

    # Camera-ready (double_blind_required=False) -> NOT_APPLICABLE
    icml_cr = resolve_venue_policy("icml_2026_camera_ready")
    assert audit_double_blind_anonymity(policy=icml_cr, pdf_path=leaked_pdf).status == "NOT_APPLICABLE"


def test_typography_auditor_catches_overfull_undefined_refs_and_spacing_cheats(tmp_path: Path) -> None:
    icml26 = resolve_venue_policy("icml_2026_initial")
    rep = audit_pdf_typography(
        compile_log="Overfull \\hbox (24.5pt too wide) in paragraph\nLaTeX Warning: Reference `thm:missing' on page 3 undefined\n",
        source_texts={"main.tex": "\\linespread{0.85}\n\\vspace{-18pt}\nBody text."},
        policy=icml26,
    )
    assert rep.status == "FAIL"
    codes = {i.code for i in rep.issues}
    assert {"SEVERE_OVERFULL_HBOX", "UNDEFINED_LATEX_REFERENCES", "ILLEGAL_LINE_SPACING_COMPRESSION", "NEGATIVE_VSPACE_CHEAT"} <= codes


def test_clean_v11_corpus_and_venue_appendix_budget_guidance() -> None:
    stats_path = Path(__file__).resolve().parents[1] / "paperstudio" / "corpus" / "data" / "appendix_budget_stats_v11.json"
    if not stats_path.is_file():
        return
    data = json.loads(stats_path.read_text(encoding="utf-8"))
    assert data["schema_version"] == "11.0"
    assert data["overall_classics"]["total_papers_n"] == 134
    # Must fix the old buggy 37/134 (27%) undercount!
    assert data["overall_classics"]["with_appendix_n"] >= 70
    g_icml = resolve_appendix_budget_ceiling("ICML", track="theory")
    assert g_icml.recommended_soft_target_pages is not None
    assert g_icml.recommended_upper_warning_p90 is not None


def test_official_venue_template_kits_resolve_and_stage_for_all_bundled_conferences(tmp_path: Path) -> None:
    from paperstudio.venue import resolve_venue_template_kit, stage_venue_template_files

    expected = {
        "icml_2027_initial": "icml2027.sty",
        "iclr_2027_initial": "iclr2027_conference.sty",
        "neurips_2026_initial": "neurips_2025.sty",
        "cvpr_2027_initial": "cvpr.sty",
        "acl_2026_long_initial": "acl.sty",
    }
    for policy_id, sty_name in expected.items():
        kit = resolve_venue_template_kit(policy_id)
        assert kit is not None, f"Missing template kit for {policy_id}"
        assert kit.requires_line_numbers is True
        assert sty_name in kit.style_files
        staged = stage_venue_template_files(policy_id, tmp_path / policy_id)
        assert any(p.name == sty_name and p.stat().st_size > 1000 for p in staged)


def test_g10_blocks_non_official_template_and_missing_submission_line_numbers(tmp_path: Path) -> None:
    icml27 = resolve_venue_policy("icml_2027_initial")
    assert icml27 is not None

    # 1. Generic article.cls without icml2027.sty AND full PDF without margin line numbers -> both BLOCK!
    unnumbered_items = [
        {"text": f"Line {i}: Standard body prose sentence with enough length to count cleanly.", "x": 100, "y": 80 + i * 20}
        for i in range(25)
    ]
    unnumbered_pdf = _make_synthetic_pdf(tmp_path / "unnumbered_icml.pdf", [{"items": unnumbered_items}])
    rep_bad = audit_pdf_typography(
        pdf_path=unnumbered_pdf,
        source_texts={"main.tex": r"\documentclass[twocolumn]{article}\begin{document}Hello.\end{document}"},
        policy=icml27,
    )
    assert rep_bad.status == "FAIL"
    bad_codes = {i.code for i in rep_bad.issues}
    assert "NON_OFFICIAL_VENUE_TEMPLATE" in bad_codes
    assert "MISSING_SUBMISSION_LINE_NUMBERS" in bad_codes
    assert rep_bad.official_template_detected is False
    assert rep_bad.submission_line_numbers_detected is False

    # 2. Official \usepackage{icml2027} + sequential left-margin line numbers 000..024 -> PASS!
    numbered_items = []
    for i in range(25):
        numbered_items.append({"text": f"{i:03d}", "x": 42, "y": 80 + i * 20, "size": 7.5})
        numbered_items.append(
            {"text": f"Line {i}: Standard body prose sentence with enough length to count cleanly.", "x": 100, "y": 80 + i * 20}
        )
    numbered_pdf = _make_synthetic_pdf(tmp_path / "numbered_icml.pdf", [{"items": numbered_items}])
    rep_good = audit_pdf_typography(
        pdf_path=numbered_pdf,
        source_texts={"main.tex": r"\documentclass{article}\usepackage{icml2027}\begin{document}Hello.\end{document}"},
        policy=icml27,
    )
    assert rep_good.status == "PASS", rep_good.issues
    assert rep_good.official_template_detected is True
    assert rep_good.submission_line_numbers_detected is True
