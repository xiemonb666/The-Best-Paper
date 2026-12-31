"""Synthetic counterexamples for manuscript boundaries, attribution and delivered layout."""

import hashlib
import json

import pytest

from paperstudio.editorial import best_paper_audit as audit
from paperstudio.editorial.diagnostics import analyze_document, compute_document_metrics
from paperstudio.editorial.pdf_metrics import measure_pdf_visuals
from paperstudio.ingest.common import SourceMap
from paperstudio.ingest.latex import ingest_latex
from paperstudio.ingest.pdf import ingest_pdf
from paperstudio.models import StructuralNode


def _node(kind, text, **metadata):
    anchor = SourceMap(text.encode()).anchor("synthetic", 0, len(text))
    return StructuralNode(type=kind, text=text, anchor=anchor, metadata=metadata)


def _intro(text):
    return [_node("section", "1. Introduction"), _node("paragraph", text)]


@pytest.mark.parametrize("boundary", [
    r"\appendix", r"\begin{appendices}", r"\EndOfMain", r"\printbibliography[title={Sources}]",
    r"\bibliography{works}", r"\begin{thebibliography}{9}",
])
def test_node_only_explicit_transitions_preserve_main_denominator(boundary):
    nodes = _intro("Two words.") + [
        _node("section", "2. Analysis"), _node("paragraph", "Two more."),
        _node("equation", r"\[x=0\]"), _node("other", boundary),
        _node("section", "Custom detours"), _node("paragraph", "off topic " * 100),
        _node("equation", r"\[x=1\]"), _node("figure", "Figure 1. Off topic."),
    ]
    profile = audit.measure_manuscript_full_profile(nodes)
    for metrics in (profile["metrics"], compute_document_metrics(nodes), analyze_document(nodes)[0]):
        assert metrics["main_body_words"] == 4
        assert metrics["intro_share_pct"] == 50
        assert metrics["equation_count_main"] == 1
        assert metrics["section_count_main"] == 2
    assert profile["metrics"]["main_body_figures"] == 0
    assert all("off topic" not in row["text"] for row in audit.build_sentence_pull_xray(nodes)["sentences"])


def test_body_mentions_and_code_are_not_section_transitions():
    nodes = _intro("Appendix E shows the plot.") + [
        _node("comment", r"% \appendix"),
        _node("code", r"\bibliography{works}"),
        _node("other", r"\newcommand{\after}{\appendix}", macro="newcommand"),
        _node("section", "References to earlier models"),
        _node("paragraph", "We test them."),
        _node("section", "Private details", tex_region="appendix"),
        _node("paragraph", "Unseen text."),
    ]
    assert compute_document_metrics(nodes)["main_body_words"] == 8


@pytest.mark.parametrize("flag", ["data_only", "inference_frozen"])
def test_quarantined_blocks_cannot_add_result_or_end_the_body(flag):
    nodes = _intro("Two words.") + [
        _node("section", "Appendix", **{flag: True}),
        _node("paragraph", "We achieve 99% accuracy.", **{flag: True}),
        _node("section", "2. Analysis"), _node("paragraph", "Two more."),
    ]
    profile = audit.measure_manuscript_full_profile(nodes)
    assert profile["metrics"]["main_body_words"] == 4
    assert profile["metrics"]["intro_share_pct"] == 50
    assert profile["intro_slots_words"]["contributions_results"] == 0


def test_active_tex_tree_counts_real_occurrences_and_not_abstract_or_nested_math(tmp_path):
    draft = tmp_path / "main.tex"
    draft.write_text(r"""
        \documentclass{article}
        \newcommand{\detours}{\appendix}
        \begin{document}
        \begin{abstract}A different denominator would include these words.\end{abstract}
        \section{Introduction}
        We compare $r$ under two budgets \cite{smith}.
        \section{Analysis}
        \input{calculation}
        \detours
        \section{Longer paths}
        \input{calculation}
        \end{document}
    """, encoding="utf-8")
    (tmp_path / "calculation.tex").write_text(r"""
        Common words here.
        \begin{align}a &= 1 \\ b &=2\notag\end{align}
    """, encoding="utf-8")
    doc = ingest_latex(draft)
    tex = doc.metadata["tex_metrics"]
    assert tex["regions"]["appendix"]["equation_lines"] == 2
    report = audit.audit_against_best_paper_standard(doc.nodes, tex_metrics=tex, benchmarks_data={})
    profile = report["profile"]
    assert profile["equation_counts"] == dict(display_env=1, numbered_display=1,
                                               derivation_lines=2, inline_math=1, figure_math=0)
    assert profile["equation_count_source"] == "tex_metrics"
    assert profile["measurement_scope"]["status"] == "VERIFIED"
    assert "appendix" in profile["measurement_scope"]["exclusions"]
    assert profile["measurement_scope"]["word_unit"] == tex["tokenization"]
    for m in (profile["metrics"], compute_document_metrics(doc.nodes, tex_metrics=tex),
              analyze_document(doc.nodes, tex_metrics=tex)[0]):
        assert (m["section_count_main"], m["main_body_words"], m["intro_total_words"]) == (2, 8, 5)
        assert m["intro_share_pct"] == 62.5
    assert sum(profile["intro_slots_words"].values()) == 5
    fallback = audit.measure_manuscript_full_profile(doc.nodes)
    assert fallback["metrics"]["main_body_words"] == 8
    assert fallback["measurement_scope"]["status"] == "REVIEW_REQUIRED"


def test_macro_expansion_reports_partial_sentence_coverage_instead_of_inventing_roles(tmp_path):
    draft = tmp_path / "main.tex"
    draft.write_text(r"""
        \documentclass{article}
        \newcommand{\setting}{fixed weighted sample}
        \begin{document}
        \section{Introduction}
        We use a \setting.
        \section{Model}
        Two words.
        \end{document}
    """, encoding="utf-8")
    doc = ingest_latex(draft)
    profile = audit.measure_manuscript_full_profile(doc.nodes, tex_metrics=doc.metadata["tex_metrics"])
    assert profile["metrics"]["intro_share_pct"] == 75
    assert profile["intro_slot_coverage"] == "REVIEW_REQUIRED"
    assert profile["measurement_scope"]["uncertainties"][-1]["code"] == "INTRO_SPAN_COVERAGE"
    assert profile["intro_slot_words_measured"] < profile["metrics"]["intro_total_words"]


@pytest.mark.parametrize("sentence, attribution", [
    ("94.8 vs. 91.0.", "unattributed_result"),
    ("3.7× faster.", "unattributed_result"),
    ("0.18 (baseline 0.42).", "unattributed_result"),
    ("Ours takes 3.7 ms, the control 9.6 ms.", "own_result"),
    ("Our loss fell from 1.4 to 0.7.", "own_result"),
    (r"Our error is 2.2\% against 4.0\% in \cite{smith}.", "own_result"),
    ("Previous work reports 80% versus 77%.", "prior_result"),
    (r"\cite{smith} achieved 93% accuracy.", "prior_result"),
    ("We conjecture 13.4 points versus 9.7.", "conjecture"),
    ("We could cut latency from 74 to 8 ms.", "conjecture"),
    ("本文误差由 4.2 降至 3.3。", "own_result"),
])
def test_concise_results_keep_attribution_and_anchor(sentence, attribution):
    nodes = _intro(sentence)
    profile = audit.measure_manuscript_full_profile(nodes)
    row, = profile["intro_sentence_roles"]
    assert row["result_attribution"] == attribution
    assert "context_setup" not in row["roles"]
    assert ("contributions_results" in row["roles"]) == (attribution in {"own_result", "unattributed_result"})
    entry, = audit.build_sentence_pull_xray(nodes)["sentences"]
    assert entry["result_attribution"] == attribution
    assert sentence[entry["char_start"]:entry["char_end"]] == sentence
    assert ("claim_result" in entry["roles"]) == ("contributions_results" in row["roles"])
    assert sum(profile["intro_slots_words"].values()) == row["word_count"]


@pytest.mark.parametrize("sentence", [
    "Training used 80% of the available data.", "A transform uses 8 to 12 layers.",
    "We trained for 70 epochs with 4 seeds.", "See Figure 2 and Section 8.",
])
def test_numbers_alone_do_not_create_results(sentence):
    row, = audit.measure_manuscript_full_profile(_intro(sentence))["intro_sentence_roles"]
    assert "result_attribution" not in row
    assert "contributions_results" not in row["roles"]


def _pdf(path, pages):
    fitz = pytest.importorskip("pymupdf")
    with fitz.open() as document:
        for lines in pages:
            page = document.new_page()
            for i, line in enumerate(lines):
                page.insert_text((60, 95 + 54 * i), line, fontsize=12)
        document.save(path)
    return path


@pytest.mark.parametrize("heading", ["Appendix A: More paths", "A. Longer walks", "Supplementary Information"])
def test_mixed_first_page_pdf_stops_on_back_matter_object(tmp_path, heading):
    path = _pdf(tmp_path / "mixed.pdf", [[
        "1 Introduction", "Appendix C lists our supporting figures.", "a = 1   (1)",
        heading, "Excluded words here.", "Figure 1: Extra example.", "b = 2   (2)",
    ]])
    metrics = measure_pdf_visuals(path, return_cropped_text=True)
    assert metrics["main_body_pages"] == 1
    assert metrics["appendix_page_numbers"] == [1]
    assert metrics["main_body_boundary"]["region"] == "appendix"
    assert metrics["equation_counts"]["display_env"] == 1
    assert metrics["main_body_figures_pdf"] == 0
    assert "supporting figures" in metrics["cropped_pages_text"][0]
    assert "Excluded words" not in metrics["cropped_pages_text"][0]
    m = audit.measure_manuscript_full_profile(ingest_pdf(path).nodes, pdf_path=path)["metrics"]
    assert m["section_count_main"] == 1 and m["main_body_figures"] == 0


def test_layout_tracks_only_the_delivered_pdf_in_both_directions(tmp_path):
    intro = _intro("Table 2 explains the comparison.")
    intro.append(_node("figure", r"\begin{figure}\caption{Cost.}\end{figure}"))
    intro[-1].anchor.pdf_page = 9
    pages = [["1 Introduction", "Long walks need careful accounting."], ["2 Analysis"], ["3 Results"]]
    def with_fig(page):
        return [row + (["Figure 1. Comparison by path."] if i == page else []) for i, row in enumerate(pages, 1)]

    early = _pdf(tmp_path / "early.pdf", with_fig(1))
    late = _pdf(tmp_path / "late.pdf", with_fig(3))
    bm = {"groups": {"overall": {"metrics": {"fig1_page": {"q25": 1, "median": 1, "q75": 2}}}}}
    for before, after, expected in [(late, early, 1), (early, late, 3), (late, None, None)]:
        result = audit.audit_against_best_paper_standard(
            intro, pdf_path=before, revised_nodes=intro, revised_pdf_path=after, benchmarks_data=bm,
        )
        evidence = result["figure_placement"]
        assert evidence["page"] == expected
        assert evidence["pdf_sha256"] == (hashlib.sha256(after.read_bytes()).hexdigest() if after else None)
        moves = [item for item in result["layout_visual_blueprint"] if item["kind"] == "reposition_resize_fig1"]
        assert bool(moves) == (expected == 3)
        if moves:
            assert moves[0]["figure_placement"]["page"] == 3 and moves[0]["version"] == "revised"
        row = next(row for row in result["metric_comparisons"] if row["key"] == "fig1_page")
        assert bool(row["action_en"]) == (expected == 3)


def test_early_caption_under_methods_is_not_an_intro_figure(tmp_path):
    path = _pdf(tmp_path / "methods.pdf", [
        ["1 Introduction", "Figure 1 compares the protocols."],
        ["2 Methods", "Figure 1. Quantiles by approach."],
    ])
    result = audit.measure_manuscript_full_profile(ingest_pdf(path).nodes, pdf_path=path)
    assert result["metrics"]["fig1_on_first_two_pages"] is True
    assert result["metrics"]["fig1_in_intro"] is False


def test_small_first_page_figure_can_prompt_legibility_review_but_never_a_move(tmp_path):
    fitz = pytest.importorskip("pymupdf")
    path = tmp_path / "small.pdf"
    with fitz.open() as document:
        page = document.new_page(width=600, height=800)
        page.insert_text((60, 80), "1 Introduction")
        page.draw_rect((60, 124, 180, 192))
        page.insert_text((60, 210), "Figure 1. Response by policy.")
        document.save(path)
    result = audit.audit_against_best_paper_standard(
        _intro("We compare two policies."), pdf_path=path,
        benchmarks_data={"groups": {"overall": {"metrics": {"fig1_area_pct": {"q25": 15}}}}},
    )
    assert result["figure_placement"]["page"] == 1
    item, = result["layout_visual_blueprint"]
    assert item["kind"] == "review_fig1_scale"
    assert "move" not in item["agent_action_en"].lower() and "前移" not in item["agent_action_zh"]


def test_unreadable_revised_pdf_never_borrows_original_placement(tmp_path):
    original = _pdf(tmp_path / "original.pdf", [["1 Introduction"], ["2 Analysis"], ["Figure 1. Method."]])
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.7 incomplete test document")
    nodes = _intro("We compare two protocols.")
    result = audit.audit_against_best_paper_standard(
        nodes, pdf_path=original, revised_pdf_path=broken, revised_nodes=nodes, benchmarks_data={},
    )
    assert result["profile"]["metrics"]["fig1_page"] == 3
    assert result["revised_profile"]["pdf_status"] == "EXTRACTION_FAILED"
    assert result["figure_placement"]["page"] is None
    assert result["layout_visual_blueprint"] == []


def test_measurement_binding_detects_changed_data_without_reusing_old_quantiles(tmp_path, monkeypatch):
    archive = {
        "groups": {k: {"n": 31, "metrics": {"intro_total_words": {"median": 800, "q25": 500, "q75": 900}}}
                   for k in ("overall", "theory")},
        "craft_laws": {k: {"valid_n": {}} for k in ("overall", "theory")},
        "core_laws": [{"id": "BP03", "headline_stat": "800"}], "discriminative_power": {},
    }
    (tmp_path / "best_paper_empirical_laws.json").write_text(json.dumps(archive), encoding="utf-8")
    (tmp_path / "corpus_v13_full_reaudit.json").write_text("{}", encoding="utf-8")
    stats = {"rows": [
        {"metric": key, "cohort": cohort, "measurable_n": 25, "applicable_n": 28, "total_n": 31,
         "value": 810, "unit": "words" if key == "intro_total_words" else "displays",
         "details": {"p25": 600, "p75": 1000}}
        for key in ("intro_total_words", "equation_count_main")
        for cohort in ("classics_134", "classics_track:theory")
    ]}
    style_path = tmp_path / "descriptive_style_stats.json"
    style_path.write_text(json.dumps(stats), encoding="utf-8")
    monkeypatch.setattr(audit, "_CORPUS_DIR", tmp_path)
    nodes = _intro("We compare samples.")
    before = audit.benchmark_binding()
    target = next(r for r in stats["rows"] if r["cohort"] == "classics_track:theory" and r["metric"] == "intro_total_words")
    target["value"], target["measurable_n"], target["details"]["p25"] = 943.5, 23, 628.0
    style_path.write_text(json.dumps(stats), encoding="utf-8")
    result = audit.audit_against_best_paper_standard(nodes, paper_type="theory")
    assert result["benchmark_binding"]["corpus_version"] != before["corpus_version"]
    assert result["craft_laws"]["intro_total_words"]["median"] == 943.5
    assert "943.5" in result["core_laws"][0]["paper_type_variations"]["theory"]
    assert "810" in result["core_laws"][0]["headline_stat"]
    row = next(c for c in result["metric_comparisons"] if c["key"] == "intro_total_words")
    assert (row["target_median"], row["target_n"], row["target_q25"]) == (943.5, 23, 628.0)
    assert row["target_cohort"] == "classics_track:theory"
    equation = next(c for c in result["metric_comparisons"] if c["key"] == "equation_count_main")
    assert equation["comparison_status"] == "NONCOMPARABLE" and not equation["action_en"]
