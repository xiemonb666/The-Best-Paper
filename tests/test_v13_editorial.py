"""Regression tests for editorial measurements and conflicting evidence."""

import pytest

from paperstudio.editorial import best_paper_audit as audit
from paperstudio.editorial.diagnostics import analyze_document, count_prose_words
from paperstudio.ingest.common import SourceMap
from paperstudio.models import StructuralNode


def _node(kind, text, *, page=None, **metadata):
    anchor = SourceMap(text.encode()).anchor("draft", 0, len(text))
    anchor.pdf_page = page
    return StructuralNode(type=kind, text=text, anchor=anchor, metadata=metadata)


def _opening(text):
    return [_node("section", "1. Introduction"), _node("paragraph", text)]


def _benchmark():
    stat = {"q25": 5, "median": 8, "q75": 10}
    return {"groups": {"overall": {
        "metrics": {k: stat for k in ("first_tension_word_offset", "caption_words_median", "tension_per_1k_words")},
        "act_tension_curve": [stat] * 5,
    }}}


@pytest.mark.parametrize("gap", [" ", "\n", "\n\n", "\n \n\n"])
def test_caption_keeps_full_object_and_separates_math_from_words(gap):
    caption = r"The blue points show $x_i$." + gap + r"Compare the two panels in \ref{fig:other}."
    n = _node("figure", r"\begin{figure}\caption{" + caption + r"}\end{figure}", caption="Old.")
    profile = audit.measure_manuscript_full_profile([n])
    detail, = profile["per_figure_details"]
    assert detail["caption"] == caption
    assert detail["pdf_tokens"] == len(caption.split())
    assert detail["literal_alpha_words"] == 9
    assert profile["metrics"]["caption_literal_alpha_words_median"] == 9
    xray = audit.build_sentence_pull_xray([n])
    assert xray["sentences"][0]["text"] == caption
    assert xray["summary"]["total_sentences_audited"] == 0
    assert xray["summary"]["pull_drag"] == 0
    assert not any(f["bottleneck_tag"] == "figure_caption_self_contained" for f in analyze_document([n])[1])


def test_reconstructed_caption_keeps_blank_lines_and_flags_radical_reordering():
    original = "The root √x is stable.\n\nBlue denotes the baseline."
    shifted = original.replace("√x", "x√")
    n = _node("figure", "Figure 7. " + shifted, page=2, caption=original)
    detail, = audit.measure_manuscript_full_profile([n])["per_figure_details"]
    assert detail["caption"] == shifted
    assert detail["pdf_tokens"] == len(original.split())
    assert "radical_order_drift" in detail["math_conflicts"]


def test_no_length_or_quantile_driven_rewrite_or_reader_prediction():
    nodes = _opening("We compare two sampling schedules.") + [
        _node("figure", "![Blue denotes controls.](plot.png)"),
    ]
    result = audit.audit_against_best_paper_standard(nodes, benchmarks_data=_benchmark())
    for comparison in result["metric_comparisons"]:
        if comparison["key"] in {"caption_words_median", "tension_per_1k_words"}:
            assert comparison["status"] == "below_band"
            assert not comparison["action_en"] and not comparison["action_zh"]
    assert result["dropoff_acts"] == []
    assert all(a["reader_outcome_status"] == "HUMAN_UNVERIFIED" for a in result["act_tension_comparison"])
    assert not any(f["bottleneck_tag"] == "figure_caption_self_contained" for f in analyze_document(nodes)[1])


def test_intro_markers_prose_and_offsets_survive_line_breaks_and_metadata():
    prefix = "The ran-\ndom samples cost 0.5 and 2.1. " + "context " * 20 + "ends."
    assert count_prose_words(prefix) == 28
    question = "Which schedule should we use?"
    text = "001\n" + prefix + "\n" + question + "\nCorrespondence to: authors@example.org\n002"
    nodes = _opening(text)
    nodes.extend([
        _node("paragraph", "Department of Statistics, University of Example"),
        _node("paragraph", "Secret venue and administrative text.", docgraph_role="footer"),
        _node("paragraph", "Not part of this draft.", pdf_role="comparison"),
        _node("section", "2. Experiment"),
        _node("paragraph", "The treatment improves precision."),
    ])
    result = audit.audit_against_best_paper_standard(nodes, benchmarks_data=_benchmark())
    m = result["profile"]["metrics"]
    diagnostic, findings = analyze_document(nodes)
    assert m["intro_total_words"] == diagnostic["intro_word_count"] == 33
    assert m["intro_paragraph_count"] == 1
    assert m["first_question_word_offset"] == diagnostic["profile_marker_offset"] == 28
    assert m["first_contrast_word_offset"] is None
    assert m["first_tension_word_offset"] == result["sentence_xray"]["summary"]["profile_marker_offset"] == 28
    entry = next(e for e in result["sentence_xray"]["sentences"] if e.get("question"))
    assert entry["intro_word_offset"] == 28
    assert nodes[1].text[entry["char_start"]:entry["char_end"]] == question
    assert not any(f["bottleneck_tag"] == "flat_opening" for f in findings)
    assert not any(a["kind"] == "pull_hook_forward" for a in result["layout_visual_blueprint"])
    assert result["consistency_diagnostics"][0]["code"] == "INTRO_MARKER_PRESENT"


def test_multilabel_roles_conserve_words_and_separate_question_from_contrast():
    nodes = _opening(
        "How much can we save? However, we show our method cuts 12% under fixed conditions. "
        "The adaptive sampler in Section 4 selects more points near the boundary. "
        "It averages 1.8 trials at every threshold. Its gain exceeds 5% if the support is finite."
    )
    profile = audit.measure_manuscript_full_profile(nodes)
    m = profile["metrics"]
    assert m["first_question_word_offset"] == 0
    assert m["first_contrast_word_offset"] == 5
    rows = profile["intro_sentence_roles"]
    assert {"curiosity_tension", "core_idea_mechanism", "contributions_results", "conditions"} <= set(rows[1]["roles"])
    assert "core_idea_mechanism" in rows[2]["roles"]
    assert all({"contributions_results", "conditions"} <= set(r["roles"]) for r in rows[3:])
    assert sum(profile["intro_slots_words"].values()) == m["intro_total_words"]
    xray = audit.build_sentence_pull_xray(nodes)
    assert {"core_idea", "claim_result", "conditions", "curiosity_hook"} <= set(xray["sentences"][1]["roles"])


def test_revised_intro_never_borrows_original_cue_and_conflict_blocks_advice(monkeypatch):
    original = _opening("The benchmark measures precision.")
    revised = _opening("How does this method work?")
    measure = audit.measure_manuscript_full_profile

    def faulty_profile(*args, **kwargs):
        result = measure(*args, **kwargs)
        result["metrics"]["first_tension_word_offset"] = None
        return result

    monkeypatch.setattr(audit, "measure_manuscript_full_profile", faulty_profile)
    result = audit.audit_against_best_paper_standard(original, revised_nodes=revised, benchmarks_data=_benchmark())
    assert result["profile"]["metrics"]["profile_marker_offset"] is None
    assert result["revised_profile"]["metrics"]["first_tension_word_offset"] == 0
    conflict, = result["consistency_diagnostics"]
    assert conflict["version"] == result["sentence_xray"]["version"] == "revised"
    assert conflict["status"] == "EVIDENCE_CONFLICT"
    assert not any(item["kind"] == "pull_hook_forward" for item in result["layout_visual_blueprint"])


@pytest.mark.parametrize("field,end_page", [("joined_words", 2), ("column_joins", 1)])
def test_continued_question_retains_two_anchors_without_reusing_stale_join(field, end_page):
    join = {
        "word": "consistent", "from_id": "p1", "to_id": "p2",
        "from_page": 1, "to_page": end_page, "from_bbox": [10, 80, 90, 92], "to_bbox": [13, 8, 70, 30],
    }
    nodes = [
        _node("section", "1. Introduction", page=1),
        _node("paragraph", "Are these consis-", page=1, docgraph_object_id="p1", **{field: [join]}),
        _node("paragraph", "Some conference title", page=end_page, docgraph_role="running_header"),
        _node("paragraph", "tent across all tasks?", page=end_page, docgraph_object_id="p2", **{field: [join]}),
    ]
    result = audit.audit_against_best_paper_standard(nodes, benchmarks_data=_benchmark())
    question, = result["profile"]["intro_sentence_roles"]
    assert question["text"] == "Are these consistent across all tasks?"
    assert question["word_offset"] == 0
    assert [part["page"] for part in question["source_spans"]] == [1, end_page]
    assert question["word_count"] == result["profile"]["metrics"]["main_body_words"] == 6
    assert analyze_document(nodes)[0]["intro_word_count"] == 6
    assert result["sentence_xray"]["sentences"][0]["source_spans"] == question["source_spans"]
    nodes[-1].text = "different across all tasks?"
    assert len(audit.measure_manuscript_full_profile(nodes)["intro_sentence_roles"]) == 2


def test_abbreviations_do_not_split_an_intro_sentence_and_cjk_needs_no_space():
    text = "We examine Fig. 3, i.e. the baseline on both tasks. 成本为何增加？我们提出新方法。"
    rows = audit.measure_manuscript_full_profile(_opening(text))["intro_sentence_roles"]
    assert [r["text"] for r in rows] == [
        "We examine Fig. 3, i.e. the baseline on both tasks.", "成本为何增加？", "我们提出新方法。",
    ]


def test_column_continuation_across_float_preserves_the_scope_of_the_result():
    nodes = [
        _node("section", "1. Introduction", page=1),
        _node("paragraph", "We show a gain of 5% if both", page=1, column=1,
              bbox_pt=[10, 80, 90, 92], docgraph_role="body", docgraph_object_id="left"),
        _node("figure", "Figure 1. Sample comparison.", page=1),
        _node("paragraph", "methods have the same budget.", page=1, column=2,
              bbox_pt=[110, 10, 180, 20], docgraph_role="body", docgraph_object_id="right"),
    ]
    profile = audit.measure_manuscript_full_profile(nodes)
    row, = profile["intro_sentence_roles"]
    assert row["text"] == "We show a gain of 5% if both methods have the same budget."
    assert row["join_basis"] == "column_continuation"
    assert profile["metrics"]["intro_paragraph_count"] == 1
    assert "prose_continuation" not in nodes[1].metadata
    nodes[2] = _node("section", "2. Methods", page=1)
    assert len(audit.measure_manuscript_full_profile(nodes)["intro_sentence_roles"]) == 1
    assert "source_spans" not in audit.measure_manuscript_full_profile(nodes)["intro_sentence_roles"][0]


def test_prose_excludes_fragments_formula_leads_and_graph_labels():
    nodes = _opening("Fixed. Two labels. The comparison measures held-out error. We now obtain:")
    nodes += [
        _node("equation", r"\begin{equation}x=2\end{equation}"),
        _node("paragraph", "This label inside the figure is not prose.", docgraph_role="figure_label"),
        _node("paragraph", "+ x + y + z,"),
        _node("paragraph", "Mean cost per bin"),
    ]
    xray = audit.build_sentence_pull_xray(nodes)
    assert [e["text"] for e in xray["sentences"] if e["unit"] == "prose"] == [
        "The comparison measures held-out error."
    ]
    assert xray["summary"]["total_sentences_audited"] == 1
    assert xray["summary"]["pull_drag"] == 0
    assert xray["summary"]["excluded"]["formula_lead"] == 1
    assert analyze_document(nodes)[0]["sentence_count"] == 1
    assert audit.measure_manuscript_full_profile(nodes)["metrics"]["sentence_count"] == 1


def test_act_slots_only_contain_heading_events_in_order():
    nodes = [
        _node("section", "Author Name", page=1, docgraph_role="author"),
        _node("section", "1. A scientific puzzle", page=1),
        _node("paragraph", "Which conditions make the rates different?", page=1),
        _node("section", "Mean calibration per bin", page=1, docgraph_role="figure_label"),
        _node("section", "X fixed", page=1),
        _node("section", "0", page=1),
        _node("section", "+ x(1),", page=1),
        _node("paragraph", "We test this prediction.", page=1),
        _node("section", "2. Method", page=1),
        _node("section", "2.1. Objective", page=1),
        _node("paragraph", "We minimize variance at a fixed cost.", page=1),
        _node("section", "References", page=2),
        _node("section", "3. Outside scope", page=3),
    ]
    profile = audit.measure_manuscript_full_profile(nodes)
    assert [s for act in profile["act_tension_curve"] for s in act["sections"]] == [
        "A scientific puzzle", "Method", "Objective",
    ]
    assert profile["metrics"]["intro_paragraph_count"] == 2


def test_profile_separates_equation_units_and_citation_layers():
    nodes = _opening(r"We study the quantity $x$ following \cite{smith}.")
    nodes += [
        _node("equation", r"\begin{align}a&=1\\b&=2\end{align}"),
        _node("equation", r"\[c=3\]"),
        _node("figure", r"\begin{figure}$y_i$\caption{A point.}\end{figure}", caption="A point."),
        _node("section", "References"), _node("paragraph", r"\bibitem{smith} Smith, J. A reference."),
        _node("equation", r"\[z=4\]"),
    ]
    profile = audit.measure_manuscript_full_profile(nodes)
    counts = profile["equation_counts"]
    assert counts == {"display_env": 2, "numbered_display": 2, "derivation_lines": 3, "inline_math": 1, "figure_math": 1}
    assert set(counts) == set(profile["equation_definitions"])
    assert profile["metrics"]["equation_count_main"] == 2
    layers = profile["citation_layers"]
    assert set(layers) == {"in_text_links", "bibliography", "external_metadata", "text_support"}
    assert layers["in_text_links"]["value"]["commands"] == 1
    assert layers["bibliography"]["value"]["entries"] == 1
    assert layers["text_support"]["value"] is None
