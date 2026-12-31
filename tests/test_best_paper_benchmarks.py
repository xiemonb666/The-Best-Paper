"""Independent checks of the published snapshot, plus offline PDF replay if present."""

from __future__ import annotations

import hashlib
import json
import math
import statistics as st
from datetime import datetime
from pathlib import Path

import pytest

from paperstudio.corpus.benchmarks import (
    format_benchmark_prompt_brief,
    format_reusable_standard_prompt,
    get_archived_empirical_core_laws,
    get_benchmark_for_paper_type,
    get_benchmark_group,
    get_empirical_core_laws,
    get_360_craft_laws,
    get_reusable_writing_standard,
    load_empirical_benchmarks,
    map_paper_type_to_group,
    render_handbook,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "paperstudio/corpus/data"
CACHE = ROOT.parent / "_exemplar_cache_scratch"
SNAP = load_empirical_benchmarks()
PAPERS = SNAP["papers"]
PROV = SNAP["provenance"]
MANIFEST = PROV["pdf_manifest"]
GROUPS = SNAP["groups"]
SLOTS = set(
    "context_setup curiosity_tension core_idea_mechanism contributions_results roadmap_org inline_related_work".split()
)
METRICS = set(
    """main_body_words main_body_pages intro_total_words intro_share_pct intro_paragraph_count
intro_avg_para_words first_tension_word_offset first_tension_intro_pct first_visual_ref_word_offset
main_body_figures main_body_tables words_per_figure pages_per_figure fig1_page fig1_area_pct
fig1_width_pct avg_fig_area_pct caption_words_median max_visual_drought_pages tension_per_1k_words
explicit_questions_main section_bridge_rate_pct equation_count_main equation_pre_motivation_pct
short_punch_sentence_pct long_sentence_pct sentence_length_cv
appendix_pages appendix_ratio_pct section_count_main first_core_contribution_page_frac theorem_env_count_main
abstract_words abstract_sentences multipanel_figure_pct caption_takeaway_rate_pct caption_body_overlap_pct
equations_per_1k_words equation_post_unpacking_pct para_words_median has_appendix_pct explicit_limitations_pct
has_algorithm_box_pct abstract_has_quant_result_pct abstract_has_contrast_turn_pct intro_has_teaser_fig_pct
intro_has_contribution_bullets_pct intro_has_roadmap_pct concrete_example_or_analogy_rate_pct paradox_or_puzzle_rate_pct
hedging_per_1k_words defensive_phrase_per_1k_words hype_claim_per_1k_words active_we_per_1k_words passive_voice_per_1k_words
related_work_share_pct method_theory_share_pct experiments_results_share_pct discussion_conclusion_share_pct""".split()
)


def test_snapshot_is_finite_and_matches_pinned_catalogs():
    assert SNAP["schema_version"] == "2.2"
    assert SNAP["control_group"]["sample_n"] == 43
    assert set(SNAP["control_group"].get("excluded_ids", {})) == {"CTRL16", "CTRL53"}
    assert "discriminative_power" in SNAP and "intro_share_pct" in SNAP["discriminative_power"]
    # Hard cross-table parity: EVERY metric in discriminative_power MUST match groups["overall"]["metrics"]!
    for mk, row in SNAP["discriminative_power"].items():
        g_m = GROUPS["overall"]["metrics"].get(mk)
        assert g_m is not None, f"Missing overall metric {mk}"
        assert g_m["n"] == row["classic_n"], f"n mismatch on {mk}"
        assert g_m["median"] == pytest.approx(row["classic_median"], abs=1e-3), f"median drift on {mk}"
        assert "p_raw" in row and "p_adjusted" in row and len(row["cliffs_delta_ci95"]) == 2
        assert 0.0 <= row["p_raw"] <= row["p_adjusted"] <= 1.0
    assert SNAP["format_strata"]["nature_science_journal"]["n"] == 6
    assert SNAP["format_strata"]["nature_science_journal"]["case_study_only"] is False
    assert set(SNAP["format_strata"]) == {
        "conference_8_12p",
        "nature_science_journal",
        "long_journal_or_monograph_14p_plus",
    }
    assert set(SNAP["layout_column_strata"]) == {"single", "double"}
    assert datetime.fromisoformat(PROV["measured_at"]).tzinfo
    assert PROV["pymupdf_version"]
    assert SNAP["method"]["summary_zh"] and SNAP["method"]["caveats_zh"]
    json.dumps(SNAP, allow_nan=False)
    approved = {}
    rejected = set()
    for name, sha in PROV["catalog_sha256"].items():
        raw = (DATA / f"{name}.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sha
        for rec in json.loads(raw):
            if rec.get("status") == "dual_verified":
                approved[rec["id"]] = rec
            else:
                rejected.add(rec["id"])
    assert len(rejected) == 19
    assert set(PROV["excluded_non_curated_ids"]) == rejected
    assert len(PAPERS) == len(MANIFEST) == PROV["total_pdfs_measured"] == 134
    assert not PROV["unavailable_pdfs"]
    assert len({m["sha256"] for m in MANIFEST}) == 134
    assert approved.keys() == PAPERS.keys() == {m["id"] for m in MANIFEST}
    assert rejected.isdisjoint(PAPERS)
    for m in MANIFEST:
        key = m["id"]
        r = approved[key]
        assert m.items() <= PAPERS[key].items()
        assert all(r[k] == m[k] for k in ("title", "year", "venue", "status"))
        if key == "M01":
            assert (
                m["sha256"]
                == "1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a"
            )
            assert m["catalog_sha256"] == r["pdf_sha256"] != m["sha256"]
            assert m["source_url"].endswith("1512.03385v1")
            assert m["pages_total"] == 12
        else:
            assert m["sha256"] == r["pdf_sha256"]
            assert m["source_url"] == r["source_url"]
            assert m["pages_total"] == r["pdf_pages"]


@pytest.mark.skipif(
    not CACHE.is_dir(), reason="Primary PDFs are intentionally not distributed"
)
def test_source_bytes_all_match():
    for m in MANIFEST:
        path = (CACHE / m["cache_path"]).resolve()
        assert path.is_relative_to(CACHE.resolve())
        assert path.name.startswith(m["id"])
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == m["sha256"]
        assert b"%PDF-" in raw[:1024]


def test_disjoint_groups():
    assert set(GROUPS) == {
        "overall",
        "theory",
        "architecture_mechanism",
        "generative_vision",
        "llm_rl_empirical",
        "nature_science_ai4s",
    }
    assert set(GROUPS["overall"]["paper_ids"]) == PAPERS.keys()
    assigned = [i for k, g in GROUPS.items() if k != "overall" for i in g["paper_ids"]]
    assert len(assigned) == len(set(assigned)) == len(PAPERS)
    for i, r in PAPERS.items():
        assert i in GROUPS[r["group"]]["paper_ids"] and r["group"] != "overall"


@pytest.mark.parametrize("i", sorted(PAPERS))
def test_paper_arithmetic_and_missingness(i):
    p = PAPERS[i]
    for k in METRICS:
        value = p[k]
        if value is not None:
            assert type(value) in (int, float) and math.isfinite(value) and value >= 0
            if k.endswith("_pct"):
                assert value <= 100
    n = p["main_body_words"]
    pages = p["body_page_numbers"]
    assert n > 0 and pages == sorted(set(pages)) and pages[0] == 1
    assert len(pages) == p["main_body_pages"] <= p["pages_total"]
    intro = p["intro_total_words"]
    assert 0 < intro < n and set(p["intro_pages"]) <= set(pages)
    assert p["intro_share_pct"] == pytest.approx(100 * intro / n)
    assert p["intro_avg_para_words"] == pytest.approx(
        intro / p["intro_paragraph_count"]
    )
    for k in ("first_tension_word_offset", "first_visual_ref_word_offset"):
        assert p[k] is None or 0 <= p[k] < intro
    t = p["first_tension_word_offset"]
    assert p["first_tension_intro_pct"] == (
        None if t is None else pytest.approx(100 * t / intro)
    )
    slots = p["intro_slots_pct"]
    assert (
        set(slots) == SLOTS
        and min(slots.values()) >= 0
        and sum(slots.values()) == pytest.approx(100)
    )
    figures = p["figures"]
    assert (
        len(figures) == p["main_body_figures"]
        and len(p["tables"]) == p["main_body_tables"]
    )
    first = figures.get("1", figures.get("1.1", {}))
    assert p["fig1_page"] == first.get("page")
    assert p["fig1_width_pct"] == first.get("width_pct")
    assert p["fig1_area_pct"] == first.get("area_pct")
    assert isinstance(p["fig1_in_intro"], bool)
    if p["fig1_page"] in p["intro_pages"]:
        assert p["fig1_in_intro"]
    areas = []
    occupied = set(p["tables"].values())
    for f in figures.values():
        occupied.add(f["page"])
        if f["bbox_pt"] is None:
            assert f["area_pct"] is f["width_pct"] is None
        else:
            x, y, x1, y1 = f["bbox_pt"]
            assert x1 > x >= 0 and y1 > y >= 0
            assert 0 < f["area_pct"] <= f["width_pct"] <= 100
            areas.append(f["area_pct"])
    assert occupied <= set(pages)
    runs = "".join("1" if pg in occupied else "0" for pg in pages).split("1")
    assert p["max_visual_drought_pages"] == max(map(len, runs))
    assert p["avg_fig_area_pct"] == (pytest.approx(st.mean(areas)) if areas else None)
    if figures:
        assert p["caption_words_median"] == st.median(
            f["caption_words"] for f in figures.values()
        )
        assert p["words_per_figure"] == pytest.approx(n / len(figures))
        assert p["pages_per_figure"] == pytest.approx(len(pages) / len(figures))
    else:
        assert not p["fig1_in_intro"]
        assert (
            p["words_per_figure"]
            is p["pages_per_figure"]
            is p["caption_words_median"]
            is None
        )
    assert (p["equation_pre_motivation_pct"] is None) == (p["equation_count_main"] == 0)
    assert (p["section_bridge_rate_pct"] is None) == (p["section_openings"] == 0)
    assert p["short_punch_sentence_pct"] + p["long_sentence_pct"] <= 100
    assert p["explicit_questions_main"] <= p["sentence_count"]
    counts = p["act_marker_counts"]
    assert len(p["act_tension_curve"]) == len(counts) == 5
    for a, value in enumerate(p["act_tension_curve"]):
        assert value == pytest.approx(
            1000 * counts[a] / (n * (a + 1) // 5 - n * a // 5)
        )
    assert p["tension_per_1k_words"] == pytest.approx(1000 * sum(counts) / n)


@pytest.mark.parametrize("key", GROUPS)
def test_all_statistics_recomputed_independently(key):
    g = GROUPS[key]
    rows = [PAPERS[i] for i in g["paper_ids"]]
    n = len(rows)
    assert g["n"] == len(set(g["paper_ids"])) == n and g["label_zh"]
    assert set(g["metrics"]) == METRICS
    for k, m in g["metrics"].items():
        values = [r[k] for r in rows if r[k] is not None]
        assert m["n"] == len(values) and m["label_zh"] and m["unit"]
        q = st.quantiles(values, n=100, method="inclusive")
        for name, index in [
            ("q10", 9),
            ("q25", 24),
            ("median", 49),
            ("q75", 74),
            ("q90", 89),
        ]:
            assert m[name] == pytest.approx(q[index])
        assert m["iqr"] == pytest.approx(q[74] - q[24])
        assert m["mean"] == pytest.approx(st.mean(values))
    assert g["rates"] == pytest.approx(
        {
            "pct_fig1_page1": 100 * sum(r["fig1_page"] == 1 for r in rows) / n,
            "pct_fig1_page1_or_2": 100
            * sum(r["fig1_page"] in (1, 2) for r in rows)
            / n,
            "pct_fig1_in_intro": 100 * sum(r["fig1_in_intro"] for r in rows) / n,
        }
    )
    med = {k: st.median(r["intro_slots_pct"][k] for r in rows) for k in SLOTS}
    assert g["intro_slots_pct"] == pytest.approx(
        {k: 100 * v / sum(med.values()) for k, v in med.items()}
    )
    assert len(g["act_tension_curve"]) == 5
    for a, act in enumerate(g["act_tension_curve"]):
        assert act["act"] == a + 1 and act["label_zh"]
        q = st.quantiles([r["act_tension_curve"][a] for r in rows], method="inclusive")
        assert [act["q25"], act["median_tension_per_1k"], act["q75"]] == pytest.approx(
            q
        )


def test_real_section_and_caption_boundaries():
    assert PAPERS["M02"]["intro_pages"] == [1, 2]
    assert PAPERS["M02"]["fig1_page"] == 3
    assert PAPERS["E03"]["main_body_figures"] >= 3
    assert PAPERS["E13"]["main_body_pages"] >= 10
    assert PAPERS["M09"]["main_body_pages"] in (8, 9)
    assert PAPERS["M01"]["fig1_page"] == 1
    assert 35 < PAPERS["M01"]["fig1_width_pct"] < 46
    assert 70 < PAPERS["L17"]["fig1_width_pct"] < 95
    assert PAPERS["L01"]["main_body_figures"] == 0


@pytest.mark.parametrize(
    ("alias", "key"),
    [
        ("math", "theory"),
        ("Theory", "theory"),
        ("information_theory", "theory"),
        (" architecture ", "architecture_mechanism"),
        ("systems", "architecture_mechanism"),
        ("mechanism", "architecture_mechanism"),
        ("cv", "generative_vision"),
        ("vision", "generative_vision"),
        ("generative", "generative_vision"),
        ("empirical", "llm_rl_empirical"),
        ("algorithm", "llm_rl_empirical"),
        ("LLM", "llm_rl_empirical"),
        ("rl", "llm_rl_empirical"),
        *(
            (alias, "nature_science_ai4s")
            for alias in (
                "nature",
                "science",
                "nature_science",
                "ai_for_science",
                "AI4Science",
            )
        ),
        ("auto", "overall"),
        ("unknown", "overall"),
        ("", "overall"),
    ],
)
def test_aliases(alias, key):
    assert map_paper_type_to_group(alias) == key
    resolved = get_benchmark_group(alias)
    assert resolved == get_benchmark_for_paper_type(key)
    assert resolved["paper_ids"] == GROUPS[key]["paper_ids"]
    assert resolved["n"] == GROUPS[key]["n"]
    assert resolved.get("corpus_binding", {}).get("corpus_version")


def test_laws_trace_to_headlines_and_papers():
    laws = get_archived_empirical_core_laws()
    assert len({law["id"] for law in laws}) == len(laws) == 6
    for law, (a, b) in zip(
        laws,
        [
            ("first_tension_intro_pct", "first_tension_word_offset"),
            ("section_bridge_rate_pct", "tension_per_1k_words"),
            ("intro_total_words", "intro_share_pct"),
            ("fig1_width_pct", "fig1_area_pct"),
            ("words_per_figure", "max_visual_drought_pages"),
            ("equation_pre_motivation_pct", "short_punch_sentence_pct"),
        ],
        strict=True,
    ):
        assert all(
            law[k]
            for k in ("dimension", "title_zh", "mechanism_zh", "when_to_break_law_zh")
        )
        assert set(law["paper_type_variations"]) == GROUPS.keys() - {"overall"}
        assert len(law["exemplar_proofs"]) >= 2
        for k in (a, b):
            for key, g in GROUPS.items():
                s = (
                    law["headline_stat"]
                    if key == "overall"
                    else law["paper_type_variations"][key]
                )
                m = g["metrics"][k]
                assert f"{m['median']:.2f} {m['unit']}（n={m['n']}）" in s
            for proof in law["exemplar_proofs"]:
                r = PAPERS[proof["id"]]
                assert proof["title"] == r["title"]
                assert f"{r[k]:.2f} " in proof["metric_fact_zh"]


@pytest.mark.parametrize("key", GROUPS)
def test_standard_reuses_snapshot_without_per_paper_retrieval(key):
    s = get_reusable_writing_standard(key)
    g = GROUPS[key]
    assert s["sample_summary"]["total_pdfs_measured"] == len(PAPERS)
    assert s["sample_summary"]["discipline_breakdown"] == {
        k: v["n"] for k, v in GROUPS.items() if k != "overall"
    }
    assert s["sample_summary"]["n"] == g["n"]
    assert s["curiosity_pull_playbook"]["act_tension_curve"] == g["act_tension_curve"]
    assert s["intro_architecture_standard"]["intro_slots_pct"] == g["intro_slots_pct"]
    assert s["visual_layout_standard"]["rates"] == g["rates"]
    assert (
        s["formula_and_sentence_standard"]["sentence_length_cv"]
        == g["metrics"]["sentence_length_cv"]
    )
    assert (
        s["discipline_calibration"]["group"] == key
        and len(s["core_laws"]) == len(SNAP["core_laws"])
        and "680.00 词（n=117" in s["core_laws"][2]["headline_stat"]
    )
    prompt = format_reusable_standard_prompt(key)
    assert 1800 < len(prompt) < 6000
    assert "SCIENTIFIC CRAFT CODEX" in prompt
    assert all(
        word in prompt
        for word in (
            "Abstract",
            "Intro",
            "Caption",
            "quantifier",
            "Promise",
        )
    )
    assert f"{g['rates']['pct_fig1_page1_or_2']:.1f}%" in prompt
    assert g.get("label_en", g["label_zh"]) in format_benchmark_prompt_brief(key)
    assert "None" not in prompt and "nan" not in prompt.lower()
    s["core_laws"].clear()
    # Live core laws must remain intact (immutability) and match live reconciled BP03 (680.00, n=117),
    # while explicit archived accessor preserves raw schema_version 2.2 snapshot entries.
    live_laws = get_empirical_core_laws()
    assert live_laws and len(live_laws) == len(SNAP["core_laws"])
    assert "680.00" in live_laws[2]["headline_stat"] and "n=117" in live_laws[2]["headline_stat"]
    assert "657.50" not in live_laws[2]["headline_stat"]
    archived_laws = get_archived_empirical_core_laws()
    assert [
        {k: v for k, v in law.items() if k != "source"} for law in archived_laws
    ] == SNAP["core_laws"]


def test_v15_bp03_core_laws_single_source_of_truth():
    """Cross-interface regression (P1-B): BP03 intro median (680.00, n=117 measurable) agrees across ALL public accessors."""
    core_laws = get_empirical_core_laws()
    bp03 = next(law for law in core_laws if law.get("id") == "BP03")
    grp = get_benchmark_group("overall")
    std = get_reusable_writing_standard("overall")
    craft = get_360_craft_laws("overall")
    prompt = format_reusable_standard_prompt("overall", lang="en")

    assert bp03["source"] == "v15_live_descriptive_style_stats"
    assert bp03["reconciled_metric"]["median"] == pytest.approx(680.0, abs=1e-6)
    assert bp03["reconciled_metric"]["measurable_n"] == 117
    assert bp03["reconciled_metric"]["applicable_n"] == 128
    assert bp03["reconciled_metric"]["total_n"] == 134
    assert "657.5" not in bp03["headline_stat"]

    assert grp["metrics"]["intro_total_words"]["median"] == pytest.approx(680.0, abs=1e-6)
    assert grp["metrics"]["intro_total_words"]["n"] == 117
    assert std["intro_architecture_standard"]["intro_total_words"]["median"] == pytest.approx(680.0, abs=1e-6)
    assert std["intro_architecture_standard"]["intro_total_words"]["n"] == 117
    assert std["core_laws"][2]["headline_stat"] == bp03["headline_stat"]
    assert craft["intro_total_words"]["median"] == pytest.approx(680.0, abs=1e-6)
    assert craft["intro_total_words"]["n"] == 117
    assert "657.5" not in prompt and "680" in prompt


def test_handbook_is_generated_from_snapshot():
    from paperstudio.corpus.benchmarks import render_handbook_en

    text_zh = (ROOT / "BEST_PAPER_WRITING_STANDARD.zh-CN.md").read_text(encoding="utf8")
    assert text_zh == render_handbook(SNAP)
    text_en = (ROOT / "BEST_PAPER_WRITING_STANDARD.md").read_text(encoding="utf8")
    assert text_en == render_handbook_en(SNAP)
    assert "Promise–Evidence Conservation" in text_en
    assert all(
        k not in text_zh
        for k in PROV["excluded_non_curated_ids"]
        if k not in PROV["duplicate_aliases"]
    )


def test_extractor_handles_split_roman_unnumbered_and_missing_intros():
    pytest.importorskip("fitz")
    from scripts.measure_best_paper_laws import Line, fitz, sections

    for titles in [
        ["1 Introduction", "2 Methods"],
        ["I. INTRODUCTION", "II. MODEL"],
        ["Introduction", "Background"],
        ["Introduction", "2", "Method"],
    ]:
        lines = [
            Line(1, j, t, 12, "bold", fitz.Rect(60, 100, 210, 115))
            for j, t in enumerate([titles[0], "Some text.", *titles[1:], "Other text."])
        ]
        assert sections(lines, "test") == (0, [(2, len(lines) - 1)])
        lines[0].text = "Overview"
        assert sections(lines, "test")[0] is None


@pytest.mark.skipif(not CACHE.is_dir(), reason="External PDF cache required for replay")
def test_replay_real_source_measurements():
    pytest.importorskip("pymupdf")
    from scripts.build_empirical_standard_v7 import measure_unified_pdf_record

    # Replay a representative subset across all 5 tracks (including new v8 classics) through unified pdf_metrics
    for pid in ("C01", "M01", "N24", "L01", "A04", "S01"):
        m = next(x for x in MANIFEST if x["id"] == pid)
        path = CACHE / m["cache_path"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == m["sha256"]
        replay = measure_unified_pdf_record(path)
        for key in ("main_body_pages", "main_body_words", "main_body_figures", "caption_words_median", "tension_per_1k_words"):
            assert PAPERS[pid][key] == pytest.approx(replay[key])


TRACKS = {
    "theory": 30,
    "architecture_mechanism": 30,
    "generative_vision": 24,
    "llm_rl_empirical": 30,
    "nature_science_ai4s": 20,
}


def test_catalog_identity_and_deduplication():
    rows = json.loads((DATA / "exemplars_batch100_v6.json").read_bytes())
    assert len(rows) == len({r["pdf_sha256"] for r in rows}) == 57
    assert SNAP["corpus"]["track_counts"] == TRACKS
    assert SNAP["metrics"] == GROUPS["overall"]["metrics"]
    assert SNAP["intro_slots"] == GROUPS["overall"]["intro_slots_pct"]
    assert SNAP["tracks"] == {k: GROUPS[k] for k in TRACKS}
    assert PROV["duplicate_aliases"] == {"N21": "E50"}
    for r in rows:
        assert r["source_version"] and r["selection_rationale"]
        assert r["status"] == "dual_verified" and r["id"] != "N21"
        assert r["group"] == PAPERS[r["id"]]["group"]
    assert PROV["duplicate_evidence"]["sha256"] == PAPERS["E50"]["sha256"]
    assert PAPERS["N24"]["venue"] == "Nature" and PAPERS["N24"]["year"] == 2021
    assert (
        PAPERS["N24"]["sha256"]
        == "6eae057a9faf4f671c3101e0745ed704460c6d3dec77243dfd3a9f2d2ab68970"
    )
    assert PAPERS["N24"]["main_body_figures"] == 5
    assert PAPERS["N24"]["section_sequence"][-1]["page"] == 8
    assert (
        next(
            sec["page"]
            for sec in PAPERS["N24"]["section_sequence"]
            if sec["heading"] == "Evoformer"
        )
        == 3
    )
    assert PAPERS["N01"]["title"].endswith("AlphaFold-Multimer")
    assert PAPERS["N01"]["venue"] == "bioRxiv"
    assert PAPERS["C34"]["group"] == "theory"
    assert PAPERS["C11"]["group"] == "generative_vision"
    assert PAPERS["C21"]["group"] == "llm_rl_empirical"
    assert PAPERS["C01"]["group"] == "architecture_mechanism"


def test_page_and_role_annotations():
    assert PAPERS["C08"]["intro_pages"][0] in (2, 3)
    assert PAPERS["C21"]["intro_pages"][0] in (2, 3)
    assert max(PAPERS["C21"]["body_page_numbers"]) >= 35
    assert PAPERS["N16"]["main_body_figures"] >= 5
    for i in ("N16", "N23"):
        assert (
            PAPERS[i]["structure_archetype"]
            == "nature_narrative_results_discussion_methods"
        )
    assert PAPERS["C34"]["structure_archetype"] == "theory_intro_prelim_theorems_proofs"
    assert PAPERS["M03"]["related_work_placement"] == "early"
    assert PAPERS["C21"]["related_work_placement"] == "late"
    assert PAPERS["C18"]["abstract_words"] is None
    for p in PAPERS.values():
        budget = p["section_budget_pct"]
        assert len(budget) == 5 and 0 < sum(budget.values()) <= 100.001
        assert budget.items() <= p.items()
        assert p["section_count_main"] == sum(
            not sec["inferred"] and sec["role"] != "other"
            for sec in p["section_sequence"]
        )
        assert 0 < p["first_core_contribution_page_frac"] <= 1
        assert len(set(p["appendix_page_numbers"])) == p["appendix_pages"]
        assert p["appendix_ratio_pct"] == pytest.approx(
            100 * p["appendix_pages"] / p["pages_total"]
        )
        assert p["equations_per_1k_words"] == pytest.approx(
            1000 * p["equation_count_main"] / p["main_body_words"]
        )
        assert (p["equation_post_unpacking_pct"] is None) == (
            p["equation_count_main"] == 0
        )
        d = p["caption_5gram_total"]
        assert p["caption_body_overlap_pct"] == (
            pytest.approx(100 * p["caption_5gram_matches"] / d) if d else None
        )


@pytest.mark.parametrize("key", GROUPS)
def test_blueprints_and_craft_are_empirical_and_isolated(key):
    from collections import Counter
    from paperstudio.corpus.benchmarks import (
        get_structural_blueprint,
        get_360_craft_laws,
        format_360_benchmark_prompt_block,
        CRAFT_CODEX_12D,
    )

    group = GROUPS[key]
    rows = [PAPERS[i] for i in group["paper_ids"]]
    s = get_structural_blueprint(key)
    c = get_360_craft_laws(key)
    for dist, field in (
        ("related_work_placement", "related_work_placement"),
        ("structure_archetypes", "structure_archetype"),
    ):
        counts = Counter(r[field] for r in rows)
        assert sum(s[dist].values()) == pytest.approx(100)
        assert s[dist] == pytest.approx(
            {k: 100 * counts[k] / len(rows) for k in s[dist]}
        )
    for k, v in s["section_budget_pct"].items():
        assert v == group["metrics"][k]
    assert s["has_appendix_pct"] == pytest.approx(
        100 * sum(bool(r["appendix_pages"]) for r in rows) / len(rows)
    )
    for k in (
        "intro_has_roadmap_pct",
        "intro_has_teaser_fig_pct",
        "abstract_has_quant_result_pct",
        "abstract_has_contrast_turn_pct",
        "paradox_or_puzzle_rate_pct",
    ):
        values = [r[k] for r in rows if r[k] is not None]
        assert set(values) <= {0, 100} and c[k] == pytest.approx(st.mean(values))
        assert c["valid_n"][k] == len(values)
    assert (
        len(CRAFT_CODEX_12D) == 12 and str(len(PAPERS)) in CRAFT_CODEX_12D[3]["rule_zh"]
    )
    prompt = format_360_benchmark_prompt_block(key)
    assert key in prompt and all(
        t in prompt for t in ("Related Work", "Abstract", "Explicit questions", "caption-body")
    )
    stnd = get_reusable_writing_standard(key)
    assert (
        stnd["structural_laws"] == s
        and stnd["craft_laws"] == c
        and stnd["deep_craft_profiles"]
    )
    s.clear()
    c.clear()
    assert get_structural_blueprint(key) and get_360_craft_laws(key)


def test_profiles_and_overlap_denominators():
    profiles = SNAP["deep_craft_profiles"]
    assert profiles["N24"]["name"] == "AlphaFold 2" and profiles["N24"]["in_pdf_sample"]
    assert {
        p["group"] for p in profiles.values() if p["in_pdf_sample"]
    } == TRACKS.keys()
    for i, p in profiles.items():
        if p["in_pdf_sample"]:
            assert p["title"] == PAPERS[i]["title"]
            assert all(0 < a["page"] <= PAPERS[i]["pages_total"] for a in p["anchors"])
    pytest.importorskip("pymupdf")
    from scripts.measure_best_paper_laws import caption_metrics

    assert (
        caption_metrics(["a b c d e f"], "A b c d e g")["caption_body_overlap_pct"]
        == 50
    )
    assert (
        caption_metrics(["a b c", "d e"], "a b c d e")["caption_body_overlap_pct"]
        is None
    )
    assert caption_metrics(["(a) left (b) right"], "")["multipanel_figure_pct"] == 100


def test_no_source_pdfs_in_project():
    source_hashes = {m["sha256"] for m in MANIFEST}
    for path in ROOT.rglob("*.pdf"):
        # Collision tests create a directory with this suffix. Its children
        # are still visited by rglob and every actual PDF must be checked.
        if path.is_dir():
            continue
        assert hashlib.sha256(path.read_bytes()).hexdigest() not in source_hashes
        assert ".pytest_cache" in path.parts or "tests" in path.parts
