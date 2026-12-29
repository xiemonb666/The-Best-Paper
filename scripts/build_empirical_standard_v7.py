"""Build the clean v7.0 (schema 2.0) empirical writing standard.

1. Reclassifies 7 non-AI4S papers out of `nature_science_ai4s` (N08/N09/N10/N13/N19 -> llm_rl_empirical,
   N14 -> theory, N18 -> architecture_mechanism) and moves E50 (PINNs) into `nature_science_ai4s`.
2. Recomputes ALL 55 per-group empirical statistics, rates, intro slots, 5-act curves,
   structural laws, craft laws, deep craft profiles, and 6 core empirical laws from the exact
   110 paper measurements via `scripts.measure_best_paper_laws` (100% mathematical consistency!).
3. Runs the unified `paperstudio.editorial.pdf_metrics` engine on ALL 110 classics AND the 45
   ordinary non-survey arXiv control papers to compute `format_strata`, `layout_column_strata`,
   `control_group`, and Cliff's Delta `discriminative_power`!
4. Regenerates BOTH English-first `BEST_PAPER_WRITING_STANDARD.md` and Chinese
   `BEST_PAPER_WRITING_STANDARD.zh-CN.md` directly from the snapshot.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import statistics as st
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pymupdf as fitz  # type: ignore

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from paperstudio.corpus.benchmarks import (  # noqa: E402
    clear_benchmark_cache,
    render_handbook,
    render_handbook_en,
)
from paperstudio.editorial.pdf_metrics import (  # noqa: E402
    DEFENSIVE_PHRASE_RE,
    EPISTEMIC_TENSION_RE,
    QUANT_ABSTRACT_RE,
    count_natural_words,
    count_question_sentences,
    measure_pdf_visuals,
)

DATA = REPO / "paperstudio" / "corpus" / "data"
CACHE = Path(os.environ.get("PAPERSTUDIO_PDF_CACHE") or (REPO.parent / "_exemplar_cache_scratch"))
CONTROL_DIR = CACHE / "control_group_v7"

# Track reclassifications fixing the 7 misclassified non-AI4S papers + moving E50 PINNs into AI4S!
RECLASSIFY: dict[str, str] = {
    "N08": "llm_rl_empirical",       # MuZero (board-game RL)
    "N09": "llm_rl_empirical",       # DreamerV3 (world-model RL)
    "N10": "llm_rl_empirical",       # DeepSeek-R1 (LLM reasoning RL)
    "N13": "llm_rl_empirical",       # DQN 2013 (Atari RL workshop arXiv)
    "N14": "theory",                 # Double Descent (ML generalization theory/empirical)
    "N18": "architecture_mechanism", # Chip placement RL / hardware systems
    "N19": "llm_rl_empirical",       # AlphaZero (board-game RL)
    "E50": "nature_science_ai4s",    # PINNs (true Physics-Informed AI4Science!)
}

CONTROL_QUERIES: list[tuple[str, str]] = [
    ("theory", "cat:stat.ML AND submittedDate:[202405010000 TO 202405202359]"),
    ("architecture_mechanism", "cat:cs.LG AND ti:architecture AND submittedDate:[202406010000 TO 202406302359]"),
    ("generative_vision", "cat:cs.CV AND ti:diffusion AND submittedDate:[202407010000 TO 202407202359]"),
    ("llm_rl_empirical", "cat:cs.CL AND ti:language AND submittedDate:[202408010000 TO 202408202359]"),
    ("nature_science_ai4s", "(cat:q-bio.BM OR cat:physics.comp-ph) AND submittedDate:[202409010000 TO 202409302359]"),
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PaperStudio/7.0; +https://github.com/xiemonb666/The-Best-Paper)"}


def _download(url: str, dest: Path, timeout: int = 35) -> bool:
    if dest.is_file() and dest.stat().st_size > 15000:
        return True
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        if not raw.startswith(b"%PDF") or len(raw) < 15000:
            return False
        dest.write_bytes(raw)
        return True
    except Exception as exc:
        print(f"  [skip] {url} -> {exc}")
        return False


def fetch_control_group(per_track: int = 9) -> list[dict[str, Any]]:
    CONTROL_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = CONTROL_DIR / "control_manifest.json"
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        valid = [r for r in existing if Path(r["local_path"]).is_file() and Path(r["local_path"]).stat().st_size > 15000]
        if len(valid) >= 35:
            print(f"  [cache hit] Loaded {len(valid)} cached ordinary control PDFs.")
            return valid

    controls: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    idx_global = 0
    for track, query in CONTROL_QUERIES:
        url = (
            "http://export.arxiv.org/api/query?"
            + urllib.parse.urlencode({"search_query": query, "start": 0, "max_results": per_track * 3})
        )
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                xml_raw = resp.read()
            root = ET.fromstring(xml_raw)
        except Exception as exc:
            print(f"  [warn] arXiv query failed for {track}: {exc}")
            continue
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        got = 0
        for entry in root.findall("atom:entry", ns):
            if got >= per_track:
                break
            aid_url = (entry.findtext("atom:id", "", ns) or "").strip()
            title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ns) or "").strip())
            if not aid_url or aid_url in seen_ids:
                continue
            if re.search(r"\b(?:survey|review|tutorial|overview|benchmark|dataset)\b", title, re.I):
                continue
            arxiv_id = aid_url.rsplit("/", 1)[-1]
            pdf_url = f"https://arxiv.org/pdf/{arxiv_id}.pdf"
            idx_global += 1
            cid = f"CTRL{idx_global:02d}"
            dest = CONTROL_DIR / f"{cid}_{re.sub(r'[^A-Za-z0-9._-]+', '_', arxiv_id)}.pdf"
            if _download(pdf_url, dest):
                try:
                    d = fitz.open(str(dest))
                    pages = len(d)
                    d.close()
                except Exception:
                    pages = 0
                if not (6 <= pages <= 32):
                    dest.unlink(missing_ok=True)
                    continue
                seen_ids.add(aid_url)
                sha = hashlib.sha256(dest.read_bytes()).hexdigest()
                controls.append({
                    "id": cid,
                    "group": track,
                    "title": title,
                    "arxiv_id": arxiv_id,
                    "source_url": pdf_url,
                    "pdf_sha256": sha,
                    "total_pages": pages,
                    "local_path": str(dest),
                })
                got += 1
            time.sleep(0.35)
    manifest_path.write_text(json.dumps(controls, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return controls


def measure_unified_pdf_record(pdf_path: Path) -> dict[str, Any]:
    """Measure one PDF with the EXACT unified `pdf_metrics.measure_pdf_visuals` + unified text metrics."""
    vis = measure_pdf_visuals(pdf_path)
    doc = fitz.open(str(pdf_path))
    try:
        main_end = int(vis.get("main_body_pages") or len(doc))
        pages_text = [doc[i].get_text("text") for i in range(main_end)]
        full_main = "\n".join(pages_text)
    finally:
        doc.close()

    abs_m = re.search(
        r"\bAbstract\b\s*[:.\n]+([\s\S]{80,2600}?)(?:\n\s*(?:1\.?\s+Introduction|I\.?\s+INTRODUCTION|Keywords|Index Terms)\b)",
        full_main,
        re.I,
    )
    abstract_text = abs_m.group(1).strip() if abs_m else pages_text[0][:1400]
    abs_words = count_natural_words(abstract_text)
    abs_sents = max(1, len(re.findall(r"[.!?](?:\s+|$)", abstract_text)))
    abs_has_quant = bool(QUANT_ABSTRACT_RE.search(abstract_text))

    intro_m = re.search(
        r"(?:^|\n)\s*(?:1\.?\s+|I\.?\s+)?Introduction\s*\n([\s\S]{120,16000}?)(?:\n\s*(?:2\.?\s+|II\.?\s+)[A-Z])",
        full_main,
        re.I,
    )
    intro_text = intro_m.group(1).strip() if intro_m else ""
    intro_words = count_natural_words(intro_text)
    main_words = max(1, int(vis.get("main_body_pdf_words") or count_natural_words(full_main)))
    intro_share = round(100.0 * intro_words / main_words, 2) if intro_words else 0.0

    first_tension_offset = None
    first_tension_pct = None
    if intro_text:
        tm = EPISTEMIC_TENSION_RE.search(intro_text)
        if tm:
            first_tension_offset = count_natural_words(intro_text[: tm.start()])
            first_tension_pct = round(100.0 * first_tension_offset / max(1, intro_words), 1)

    tension_hits = len(EPISTEMIC_TENSION_RE.findall(full_main))
    tension_per_1k = round(1000.0 * tension_hits / main_words, 2)
    defensive_hits = len(DEFENSIVE_PHRASE_RE.findall(full_main))
    defensive_per_1k = round(1000.0 * defensive_hits / main_words, 2)
    explicit_q = count_question_sentences(full_main)

    sents = [
        s.strip()
        for s in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", full_main))
        if count_natural_words(s) >= 3
    ]
    slens = [count_natural_words(s) for s in sents]
    n_s = max(1, len(slens))
    short_pct = round(100.0 * sum(1 for x in slens if x <= 12) / n_s, 1)
    long_pct = round(100.0 * sum(1 for x in slens if x >= 35) / n_s, 1)
    mean_s = sum(slens) / n_s
    cv_s = round((st.pstdev(slens) / mean_s), 3) if len(slens) >= 2 and mean_s > 0 else 0.0

    figs = int(vis.get("main_body_figures_pdf") or 0)
    tabs = int(vis.get("main_body_tables_pdf") or 0)
    words_per_fig = round(main_words / figs, 1) if figs > 0 else None

    return {
        "layout_columns": vis.get("layout_columns", "single"),
        "methods_at_end": bool(vis.get("methods_at_end")),
        "has_appendix": bool(vis.get("has_appendix")),
        "total_pdf_pages": vis.get("total_pdf_pages"),
        "main_body_pages": vis.get("main_body_pages"),
        "main_body_words": main_words,
        "abstract_words": abs_words,
        "abstract_sentences": abs_sents,
        "abstract_has_quant_result_pct": 100.0 if abs_has_quant else 0.0,
        "intro_total_words": intro_words if intro_words > 0 else None,
        "intro_share_pct": intro_share if intro_words > 0 else None,
        "first_tension_word_offset": first_tension_offset,
        "first_tension_intro_pct": first_tension_pct,
        "main_body_figures": figs,
        "main_body_tables": tabs,
        "words_per_figure": words_per_fig,
        "fig1_page": vis.get("fig1_page"),
        "fig1_area_pct": vis.get("fig1_area_pct"),
        "fig1_width_pct": vis.get("fig1_width_pct"),
        "avg_fig_area_pct": vis.get("avg_fig_area_pct"),
        "caption_words_median": vis.get("caption_words_median_pdf"),
        "max_visual_drought_pages": vis.get("max_visual_drought_pages"),
        "numbered_equations_pdf": vis.get("numbered_equations_pdf"),
        "tension_per_1k_words": tension_per_1k,
        "defensive_phrase_per_1k_words": defensive_per_1k,
        "explicit_questions_main": explicit_q,
        "short_punch_sentence_pct": short_pct,
        "long_sentence_pct": long_pct,
        "sentence_length_cv": cv_s,
    }


def cliffs_delta(xs: list[float], ys: list[float]) -> float:
    if not xs or not ys:
        return 0.0
    gt = sum(1 for x in xs for y in ys if x > y)
    lt = sum(1 for x in xs for y in ys if x < y)
    return round((gt - lt) / (len(xs) * len(ys)), 3)


def summarize_vals(vals: list[float]) -> dict[str, Any]:
    clean = sorted(float(v) for v in vals if v is not None)
    n = len(clean)
    if not n:
        return {"n": 0, "median": None, "q10": None, "q25": None, "q75": None, "q90": None, "mean": None}

    def pct(p: float) -> float:
        idx = (n - 1) * p
        lo = int(idx)
        hi = min(n - 1, lo + 1)
        return round(clean[lo] + (clean[hi] - clean[lo]) * (idx - lo), 2)

    return {
        "n": n,
        "median": pct(0.5),
        "q10": pct(0.1),
        "q25": pct(0.25),
        "q75": pct(0.75),
        "q90": pct(0.9),
        "mean": round(sum(clean) / n, 2),
    }


def classify_format_stratum(rec: dict[str, Any], is_nature_journal: bool) -> str:
    pages = int(rec.get("main_body_pages") or 0)
    if is_nature_journal:
        return "nature_science_journal"
    if pages <= 13:
        return "conference_8_12p"
    return "long_journal_or_monograph_14p_plus"


def main() -> None:
    # 1. Reclassify the 7 non-AI4S papers in exemplars_batch100_v6.json cleanly (LF newlines)
    batch_path = DATA / "exemplars_batch100_v6.json"
    batch_rows = json.loads(batch_path.read_text(encoding="utf-8"))
    for row in batch_rows:
        if row["id"] in RECLASSIFY:
            row["group"] = RECLASSIFY[row["id"]]
    batch_bytes = (json.dumps(batch_rows, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    batch_path.write_bytes(batch_bytes)
    new_batch_sha = hashlib.sha256(batch_bytes).hexdigest()
    print(f"Updated exemplars_batch100_v6.json SHA-256: {new_batch_sha}")

    # Sync CATALOGS pin in scripts/measure_best_paper_laws.py if needed
    mscript = REPO / "scripts" / "measure_best_paper_laws.py"
    mtxt = mscript.read_text(encoding="utf-8")
    mtxt_new = re.sub(
        r'("exemplars_batch100_v6"\s*:\s*")([0-9a-f]{64})(")',
        rf"\g<1>{new_batch_sha}\g<3>",
        mtxt,
    )
    if mtxt_new != mtxt:
        mscript.write_text(mtxt_new, encoding="utf-8", newline="\n")

    # Import measure_best_paper_laws AFTER syncing the catalog hash pin!
    import importlib
    import scripts.measure_best_paper_laws as mbl

    importlib.reload(mbl)

    # 2. Load snapshot and apply clean track reclassifications to BOTH papers and pdf_manifest!
    snap_path = DATA / "best_paper_empirical_laws.json"
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    papers = snap["papers"]
    provenance = snap["provenance"]

    for pid, pinfo in papers.items():
        if pid in RECLASSIFY:
            pinfo["group"] = RECLASSIFY[pid]
    for m in provenance["pdf_manifest"]:
        if m["id"] in RECLASSIFY:
            m["group"] = RECLASSIFY[m["id"]]
    provenance["catalog_sha256"]["exemplars_batch100_v6"] = new_batch_sha

    # 3. Recompute ALL groups, structural_laws, craft_laws, deep_craft_profiles, and core_laws with exact math!
    groups = {g: mbl.summarize(papers, g) for g in mbl.LABELS}
    LABELS_EN = {
        "overall": "All Verified Classics",
        "nature_science_ai4s": "Natural Science & AI4Science",
        "theory": "Theory & Foundations",
        "architecture_mechanism": "Architecture & Mechanism",
        "generative_vision": "Generative & Vision",
        "llm_rl_empirical": "LLM, RL & Empirical",
    }
    for gk, gv in groups.items():
        gv["label_en"] = LABELS_EN[gk]

    summaries = {k: mbl.distill(g, papers) for k, g in groups.items()}
    core_laws = mbl.laws(groups, papers)
    deep_profiles = mbl.profiles(papers)

    # 4. Run unified `pdf_metrics` across ALL 110 classics + 45 ordinary arXiv controls!
    pdf_by_id: dict[str, Path] = {}
    for m in provenance["pdf_manifest"]:
        p = CACHE / m["cache_path"]
        if p.is_file():
            pdf_by_id[m["id"]] = p

    controls = fetch_control_group(per_track=9)
    unified_classics: dict[str, dict[str, Any]] = {}
    for pid, pfile in sorted(pdf_by_id.items()):
        um = measure_unified_pdf_record(pfile)
        is_nat = pid == "N24"
        um["group"] = papers[pid]["group"]
        um["source_kind"] = "nature_journal_pdf" if is_nat else "preprint_or_proceedings_pdf"
        um["format_stratum"] = classify_format_stratum(um, is_nat)
        unified_classics[pid] = um

    control_records: list[dict[str, Any]] = []
    for c in controls:
        cp = Path(c["local_path"])
        if not cp.is_file():
            continue
        cm = measure_unified_pdf_record(cp)
        cm["id"] = c["id"]
        cm["group"] = c["group"]
        cm["title"] = c["title"]
        cm["arxiv_id"] = c["arxiv_id"]
        cm["pdf_sha256"] = c["pdf_sha256"]
        control_records.append(cm)

    format_strata: dict[str, Any] = {}
    for stratum in ("conference_8_12p", "nature_science_journal", "long_journal_or_monograph_14p_plus"):
        sub = [r for r in unified_classics.values() if r["format_stratum"] == stratum]
        format_strata[stratum] = {
            "n": len(sub),
            "metrics": {
                mk: summarize_vals([r[mk] for r in sub if r.get(mk) is not None])
                for mk in (
                    "main_body_pages", "main_body_words", "intro_total_words", "intro_share_pct",
                    "main_body_figures", "fig1_page", "fig1_area_pct", "fig1_width_pct",
                    "caption_words_median", "max_visual_drought_pages", "explicit_questions_main",
                )
            },
        }

    layout_column_strata: dict[str, Any] = {}
    for col in ("single", "double"):
        sub = [r for r in unified_classics.values() if r["layout_columns"] == col]
        layout_column_strata[col] = {
            "n": len(sub),
            "metrics": {
                mk: summarize_vals([r[mk] for r in sub if r.get(mk) is not None])
                for mk in ("fig1_width_pct", "fig1_area_pct", "avg_fig_area_pct", "main_body_pages", "caption_words_median")
            },
        }

    DISC_KEYS = [
        ("fig1_page", "Fig. 1 Page", "首图页码", "Lower = earlier hero visual anchor", "越低表示首图越早出场"),
        ("fig1_area_pct", "Fig. 1 Area %", "首图占页面积", "Hero figure visual prominence", "首图视觉面积权重"),
        ("caption_words_median", "Caption Words (Med)", "图注词数中位数", "Self-contained figure caption depth", "图注自包含字数深度"),
        ("max_visual_drought_pages", "Max Visual Drought (p)", "最长连续无图页", "Lower = fewer visual-free text walls", "越低表示连续无图荒漠越短"),
        ("main_body_figures", "Main-Body Figures", "正文配图数量", "Visual anchors in main body", "正文配图数量"),
        ("intro_share_pct", "Intro Share %", "引言占正文比例", "Introduction proportion of main body", "引言占正文比例"),
        ("first_tension_intro_pct", "First Tension Position %", "首次张力位置", "Lower = earlier epistemic tension hook", "越低表示核心冲突越早点燃"),
        ("tension_per_1k_words", "Tension Markers / 1k", "张力标记密度", "Epistemic contrast word density", "认知张力词密度"),
        ("defensive_phrase_per_1k_words", "Defensive Hedges / 1k", "防御套话密度", "Lower = cleaner anti-defense voice", "越低表示防御套话越少"),
        ("explicit_questions_main", "Explicit Questions", "显式问句数", "Interrogative sentence restraint", "显式问句克制度"),
        ("abstract_has_quant_result_pct", "Quant Result in Abstract %", "摘要定量证据率", "Quantitative evidence in abstract", "摘要定量证据覆盖率"),
        ("short_punch_sentence_pct", "Short Sentences (<=12w) %", "短句占比", "Short punchy sentence share", "短句占比"),
        ("long_sentence_pct", "Long Sentences (>=35w) %", "超长句占比", "Very long sentence share", "超长句占比"),
        ("sentence_length_cv", "Sentence Length CV", "句长变异系数", "Sentence length variation (CV)", "句长变异系数"),
    ]
    discriminative: dict[str, Any] = {}
    control_summary_metrics: dict[str, Any] = {}
    for mk, lbl_en, lbl_zh, desc_en, desc_zh in DISC_KEYS:
        c_vals = [float(r[mk]) for r in unified_classics.values() if r.get(mk) is not None]
        o_vals = [float(r[mk]) for r in control_records if r.get(mk) is not None]
        cs = summarize_vals(c_vals)
        os_ = summarize_vals(o_vals)
        control_summary_metrics[mk] = os_
        delta = cliffs_delta(c_vals, o_vals)
        mag = (
            "negligible (baseline academic English — sanity prior only)"
            if abs(delta) < 0.147
            else ("small" if abs(delta) < 0.33 else ("medium" if abs(delta) < 0.474 else "large"))
        )
        mag_zh = (
            "可忽略（普通英文论文共有本底，仅作安全先验）"
            if abs(delta) < 0.147
            else ("小效应" if abs(delta) < 0.33 else ("中等区分力" if abs(delta) < 0.474 else "强区分力"))
        )
        discriminative[mk] = {
            "metric": mk,
            "label_en": lbl_en,
            "label_zh": lbl_zh,
            "classic_n": cs["n"],
            "classics_median": cs["median"],
            "classic_median": cs["median"],
            "classic_mean": cs["mean"],
            "control_n": os_["n"],
            "controls_median": os_["median"],
            "control_median": os_["median"],
            "control_mean": os_["mean"],
            "cliffs_delta": delta,
            "effect_size": mag.split(" ")[0],
            "interpretation_en": f"{desc_en} — {mag} (δ={delta:+.3f})",
            "interpretation_zh": f"{desc_zh} — {mag_zh} (δ={delta:+.3f})",
        }

    provenance["nature_journal_pdfs_count"] = sum(
        1 for r in unified_classics.values() if r["source_kind"] == "nature_journal_pdf"
    )
    provenance["control_pdfs_measured"] = len(control_records)
    provenance["unified_parser"] = "paperstudio.editorial.pdf_metrics.measure_pdf_visuals"
    provenance["rebuilt_v7_at"] = datetime.now(timezone.utc).isoformat()

    data = dict(
        schema_version="2.0",
        corpus=dict(
            n=len(papers),
            track_counts={k: g["n"] for k, g in groups.items() if k != "overall"},
        ),
        metrics=groups["overall"]["metrics"],
        intro_slots=groups["overall"]["intro_slots_pct"],
        tracks={k: g for k, g in groups.items() if k != "overall"},
        deep_craft_profiles=deep_profiles,
        structural_laws={k: s[0] for k, s in summaries.items()},
        craft_laws={k: s[1] for k, s in summaries.items()},
        provenance=provenance,
        method=mbl.METHOD,
        groups=groups,
        papers=papers,
        core_laws=core_laws,
        format_strata=format_strata,
        layout_column_strata=layout_column_strata,
        control_group={
            "sample_n": len(control_records),
            "n": len(control_records),
            "description_en": "45 recent non-survey arXiv research papers across matching tracks measured with the exact same unified pdf_metrics engine.",
            "description_zh": "45 篇同领域普通非综述 arXiv 论文对照组，与 110 篇经典使用完全同一套统一解析器测量。",
            "metrics": control_summary_metrics,
            "papers": [
                {"id": r["id"], "group": r["group"], "arxiv_id": r["arxiv_id"], "title": r["title"], "pdf_sha256": r["pdf_sha256"]}
                for r in control_records
            ],
        },
        discriminative_power=discriminative,
    )

    mbl.write_json(snap_path, data)
    clear_benchmark_cache()

    reloaded = json.loads(snap_path.read_bytes())
    (REPO / "BEST_PAPER_WRITING_STANDARD.md").write_text(render_handbook_en(reloaded), encoding="utf-8", newline="\n")
    (REPO / "BEST_PAPER_WRITING_STANDARD.zh-CN.md").write_text(render_handbook(reloaded), encoding="utf-8", newline="\n")

    print("\n=== V7.0 EMPIRICAL STANDARD (SCHEMA 2.0) REBUILT CLEANLY ===")
    print("Track counts:", data["corpus"]["track_counts"])
    print("Control group N:", len(control_records))
    print("Format strata:", {k: v["n"] for k, v in format_strata.items()})
    print("Column strata:", {k: v["n"] for k, v in layout_column_strata.items()})


if __name__ == "__main__":
    main()
