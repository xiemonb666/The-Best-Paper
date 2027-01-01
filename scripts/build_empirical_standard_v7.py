"""Build the unified v7.1 (Schema 2.1) empirical writing standard.

Key v7.1 mathematical integrity upgrades (eliminates v7.0 dual-engine drift):
1. Runs ONE unified parser (`scripts.legacy_pdf_metrics_v7.measure_pdf_visuals(..., return_cropped_text=True)`
   + `split_sentences_safe` + `extract_abstract_from_pages`) across ALL 110 verified classics AND the cleaned
   ordinary non-survey arXiv control group (43 papers after excluding contaminated CTRL16 Landscape Architecture
   and CTRL53 pure tight-binding/DFT graphene).
2. Writes the unified per-paper measurements directly into `papers[pid]` and recomputes ALL `groups`, `metrics`,
   `tracks`, `structural_laws`, `craft_laws`, `core_laws`, `format_strata`, `layout_column_strata`,
   `control_group`, and `discriminative_power` using the EXACT SAME inclusive percentile estimator
   (`statistics.quantiles(..., n=100, method="inclusive")`) — guaranteeing 100% mathematical parity:
   `groups["overall"]["metrics"][k]["median"] == discriminative_power[k]["classic_median"]` for every metric `k`!
3. Computes exact two-sided SciPy Mann–Whitney U `p_raw`, Holm–Bonferroni `p_adjusted`, deterministic 95%
   bootstrap CIs for Cliff's delta (`seed=42, B=1000`), and honest binary rates (`positive_count / n`) for
   `abstract_has_quant_result_pct` so handbooks never show `0 vs 0`.
4. Marks `format_strata["nature_science_journal"]` (`n=1`) explicitly as `case_study_only=True` and documents
   control-group confounders honestly. NEVER mutates source files or SHA pins during execution.
5. Regenerates BOTH English `BEST_PAPER_WRITING_STANDARD.md` and Chinese `BEST_PAPER_WRITING_STANDARD.zh-CN.md`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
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

try:
    from scipy.stats import mannwhitneyu as _scipy_mwu  # type: ignore
except ImportError:
    _scipy_mwu = None

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from paperstudio.corpus.benchmarks import (  # noqa: E402
    clear_benchmark_cache,
    render_handbook,
    render_handbook_en,
)
from scripts.legacy_pdf_metrics_v7 import measure_pdf_visuals  # noqa: E402
from paperstudio.editorial.pdf_metrics import (  # noqa: E402
    DEFENSIVE_PHRASE_RE,
    EPISTEMIC_TENSION_RE,
    QUANT_ABSTRACT_RE,
    count_natural_words,
    count_question_sentences,
    extract_abstract_from_pages,
    split_sentences_safe,
)

DATA = REPO / "paperstudio" / "corpus" / "data"
CACHE = Path(os.environ.get("PAPERSTUDIO_PDF_CACHE") or (REPO.parent / "_exemplar_cache_scratch"))
CONTROL_DIR = CACHE / "control_group_v7"

# Track reclassifications already reflected in exemplars_batch100_v6.json
RECLASSIFY: dict[str, str] = {
    "N08": "llm_rl_empirical",
    "N09": "llm_rl_empirical",
    "N10": "llm_rl_empirical",
    "N13": "llm_rl_empirical",
    "N14": "theory",
    "N18": "architecture_mechanism",
    "N19": "llm_rl_empirical",
    "E50": "nature_science_ai4s",
}

# Controls excluded during v7.1 forensic audit (non-AI/ML out-of-domain papers)
EXCLUDED_CONTROLS: dict[str, str] = {
    "CTRL16": "Out-of-domain landscape architecture position essay (2406.01421v1)",
    "CTRL53": "Pure tight-binding/DFT graphene physics without ML/AI (2409.10380v2)",
}

CONTROL_QUERIES: list[tuple[str, str]] = [
    ("theory", "cat:stat.ML AND submittedDate:[202405010000 TO 202405202359]"),
    ("architecture_mechanism", "cat:cs.LG AND ti:architecture AND submittedDate:[202406010000 TO 202406302359]"),
    ("generative_vision", "cat:cs.CV AND ti:diffusion AND submittedDate:[202407010000 TO 202407202359]"),
    ("llm_rl_empirical", "cat:cs.CL AND ti:language AND submittedDate:[202408010000 TO 202408202359]"),
    ("nature_science_ai4s", "(cat:q-bio.BM OR cat:physics.comp-ph) AND submittedDate:[202409010000 TO 202409302359]"),
]

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; PaperStudio/7.1; +https://github.com/xiemonb666/The-Best-Paper)"}

_INTRO_START_RE = re.compile(
    r"(?:^|\n)\s*(?:(?:1\.?|I\.?)\s+)?Introduction\b[^\n]*\n",
    re.I,
)
_SEC2_STOP_RE = re.compile(
    r"\n\s*(?:(?:2\.?|II\.?)\s+[A-Z]|"
    r"(?:Related Work|Background|Preliminaries|Problem Setup|Problem Formulation|Method|Methods|Methodology|Approach|Model|Framework)\s*\n)",
)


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
    """Load verified cached ordinary controls (filtering out contaminated IDs and checking SHA-256!)."""
    CONTROL_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = CONTROL_DIR / "control_manifest.json"
    if manifest_path.is_file():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        valid: list[dict[str, Any]] = []
        for r in existing:
            if r.get("id") in EXCLUDED_CONTROLS:
                continue
            p = Path(r["local_path"])
            if not p.is_file() or p.stat().st_size <= 15000:
                continue
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            if r.get("pdf_sha256") and sha != r["pdf_sha256"]:
                raise ValueError(f"Control PDF SHA-256 drift for {r['id']}: {p}")
            valid.append({**r, "pdf_sha256": sha})
        if valid:
            print(f"  [cache hit] Verified {len(valid)} clean ordinary control PDFs (excluded {len(EXCLUDED_CONTROLS)} out-of-domain).")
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


def _extract_intro_text(cropped_pages: list[str]) -> tuple[str, list[int]]:
    """Extract Introduction text and page numbers cleanly from cropped main-body pages."""
    if not cropped_pages:
        return "", []
    joined_offsets: list[tuple[int, int, int]] = []
    parts: list[str] = []
    pos = 0
    for pno, ptxt in enumerate(cropped_pages, 1):
        start = pos
        parts.append(ptxt)
        pos += len(ptxt) + 1
        joined_offsets.append((start, pos, pno))
    full_main = "\n".join(parts)

    m_start = _INTRO_START_RE.search(full_main)
    if not m_start:
        return "", []
    body_after = full_main[m_start.end() :]
    m_stop = _SEC2_STOP_RE.search(body_after[:20000])
    if m_stop and m_stop.start() >= 120:
        intro_text = body_after[: m_stop.start()].strip()
        abs_end = m_start.end() + m_stop.start()
    else:
        # Cap fallback window cleanly to avoid swallowing the whole paper when Sec 2 isn't matched
        intro_text = body_after[:5500].strip()
        abs_end = m_start.end() + min(len(body_after), 5500)
    intro_pages = [
        pno for s, e, pno in joined_offsets
        if e > m_start.end() and s < abs_end
    ]
    return intro_text, intro_pages


def measure_unified_pdf_record(pdf_path: Path) -> dict[str, Any]:
    """Replay archived v7/v8 denominators using `pdf_metrics.measure_pdf_visuals(..., return_cropped_text=True)`."""
    vis = measure_pdf_visuals(pdf_path, return_cropped_text=True)
    cropped_pages: list[str] = vis.get("cropped_pages_text") or []
    full_main = "\n".join(cropped_pages)

    abstract_text, abstract_status = extract_abstract_from_pages(cropped_pages)
    if abstract_status != "missing" and abstract_text:
        abs_words: int | None = count_natural_words(abstract_text)
        abs_sents: int | None = max(1, len(split_sentences_safe(abstract_text)))
        abs_has_quant: float | None = 100.0 if QUANT_ABSTRACT_RE.search(abstract_text) else 0.0
    else:
        abs_words = None
        abs_sents = None
        abs_has_quant = None

    intro_text, intro_pages = _extract_intro_text(cropped_pages)
    intro_words = count_natural_words(intro_text)
    main_words = max(1, int(vis.get("main_body_pdf_words") or count_natural_words(full_main)))
    main_pages = max(1, int(vis.get("main_body_pages") or len(cropped_pages) or 1))
    total_pages = max(main_pages, int(vis.get("total_pdf_pages") or main_pages))
    intro_share = (100.0 * intro_words / main_words) if intro_words > 0 else None

    intro_paras = [p.strip() for p in re.split(r"\n{2,}", intro_text) if count_natural_words(p) >= 12] if intro_text else []
    intro_para_count = max(1, len(intro_paras)) if intro_words > 0 else 0

    first_tension_offset: int | None = None
    first_tension_pct: float | None = None
    if intro_text and intro_words > 0:
        tm = EPISTEMIC_TENSION_RE.search(intro_text)
        if tm:
            first_tension_offset = min(intro_words - 1, count_natural_words(intro_text[: tm.start()]))
            first_tension_pct = 100.0 * first_tension_offset / intro_words

    # Compute 5-act marker counts AND total tension_per_1k_words from exact same token stream
    tokens = re.findall(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*|[\u4e00-\u9fff]", full_main)
    n_tok = max(1, len(tokens))
    act_counts = [0, 0, 0, 0, 0]
    for a in range(5):
        lo = n_tok * a // 5
        hi = n_tok * (a + 1) // 5
        seg = " ".join(tokens[lo:hi])
        act_counts[a] = len(EPISTEMIC_TENSION_RE.findall(seg))
    act_curve = [
        1000.0 * act_counts[a] / max(1, (n_tok * (a + 1) // 5 - n_tok * a // 5))
        for a in range(5)
    ]
    tension_per_1k = 1000.0 * sum(act_counts) / n_tok

    defensive_hits = len(DEFENSIVE_PHRASE_RE.findall(full_main))
    defensive_per_1k = 1000.0 * defensive_hits / n_tok
    explicit_q = count_question_sentences(full_main)

    sents = [
        s for s in split_sentences_safe(re.sub(r"\s+", " ", full_main))
        if count_natural_words(s) >= 3
    ]
    slens = [count_natural_words(s) for s in sents]
    n_s = max(1, len(slens))
    short_pct = 100.0 * sum(1 for x in slens if x <= 12) / n_s
    long_pct = 100.0 * sum(1 for x in slens if x >= 35) / n_s
    mean_s = sum(slens) / n_s
    cv_s = (st.pstdev(slens) / mean_s) if len(slens) >= 2 and mean_s > 0 else 0.0

    figs = int(vis.get("main_body_figures_pdf") or 0)
    tabs = int(vis.get("main_body_tables_pdf") or 0)
    words_per_fig = (n_tok / figs) if figs > 0 else None
    pages_per_fig = (main_pages / figs) if figs > 0 else None

    per_fig_details = vis.get("per_figure_details") or []
    figures_dict: dict[str, dict[str, Any]] = {}
    for fd in per_fig_details:
        fn = str(fd["figure_num"])
        figures_dict[fn] = {
            "page": int(fd["page"]),
            "bbox_pt": fd.get("bbox_pt"),
            "area_pct": fd.get("area_pct"),
            "width_pct": fd.get("width_pct"),
            "caption_words": int(fd.get("caption_words") or 0),
        }

    app_pages = [int(p) for p in (vis.get("appendix_page_numbers") or [])]
    has_app = bool(app_pages)
    app_ratio = 100.0 * len(app_pages) / total_pages

    return {
        "layout_columns": vis.get("layout_columns", "single"),
        "methods_at_end": bool(vis.get("methods_at_end")),
        "has_appendix": has_app,
        "has_appendix_pct": 100.0 if has_app else 0.0,
        "appendix_page_numbers": app_pages,
        "appendix_pages": len(app_pages),
        "appendix_ratio_pct": app_ratio,
        "total_pdf_pages": total_pages,
        "main_body_pages": main_pages,
        "body_page_numbers": list(range(1, main_pages + 1)),
        "main_body_words": n_tok,
        "abstract_status": abstract_status,
        "abstract_words": abs_words,
        "abstract_sentences": abs_sents,
        "abstract_has_quant_result_pct": abs_has_quant,
        "intro_total_words": intro_words if intro_words > 0 else None,
        "intro_share_pct": intro_share,
        "intro_paragraph_count": intro_para_count if intro_words > 0 else None,
        "intro_avg_para_words": (intro_words / intro_para_count) if intro_words > 0 else None,
        "intro_pages": intro_pages,
        "first_tension_word_offset": first_tension_offset,
        "first_tension_intro_pct": first_tension_pct,
        "main_body_figures": figs,
        "main_body_tables": tabs,
        "figures": figures_dict,
        "tables": vis.get("table_pages") or {},
        "words_per_figure": words_per_fig,
        "pages_per_figure": pages_per_fig,
        "fig1_page": vis.get("fig1_page"),
        "fig1_area_pct": vis.get("fig1_area_pct"),
        "fig1_width_pct": vis.get("fig1_width_pct"),
        "first_detected_figure": vis.get("first_detected_figure"),
        "fig1_in_intro": bool(vis.get("fig1_page") in intro_pages) if vis.get("fig1_page") else False,
        "intro_has_teaser_fig_pct": 100.0 if vis.get("fig1_page") in (1, 2) else 0.0,
        "avg_fig_area_pct": vis.get("avg_fig_area_pct"),
        "caption_words_median": vis.get("caption_words_median_pdf"),
        "max_visual_drought_pages": int(vis.get("max_visual_drought_pages") or 0),
        "numbered_equations_pdf": int(vis.get("numbered_equations_pdf") or 0),
        "tension_per_1k_words": tension_per_1k,
        "act_marker_counts": act_counts,
        "act_tension_curve": act_curve,
        "defensive_phrase_per_1k_words": defensive_per_1k,
        "explicit_questions_main": min(explicit_q, len(slens)),
        "sentence_count": len(slens),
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


def bootstrap_cliffs_delta_ci(
    xs: list[float], ys: list[float], *, seed: int = 42, reps: int = 1000
) -> list[float]:
    """Deterministic 95% percentile bootstrap CI for Cliff's delta."""
    if len(xs) < 2 or len(ys) < 2:
        d = cliffs_delta(xs, ys)
        return [d, d]
    rng = random.Random(seed)
    nx, ny = len(xs), len(ys)
    # Sort ys once for O(nx log ny) bisect per bootstrap draw
    import bisect

    samples: list[float] = []
    for _ in range(reps):
        bx = [xs[rng.randrange(nx)] for _ in range(nx)]
        by = sorted(ys[rng.randrange(ny)] for _ in range(ny))
        gt = 0
        lt = 0
        for x in bx:
            lo = bisect.bisect_left(by, x)
            hi = bisect.bisect_right(by, x)
            gt += lo
            lt += ny - hi
        samples.append((gt - lt) / (nx * ny))
    samples.sort()
    lo_idx = int(0.025 * (reps - 1))
    hi_idx = int(0.975 * (reps - 1))
    return [round(samples[lo_idx], 3), round(samples[hi_idx], 3)]


def mann_whitney_p_two_sided(xs: list[float], ys: list[float]) -> float:
    """Exact/asymptotic two-sided Mann–Whitney U p-value (SciPy preferred, exact normal fallback)."""
    if not xs or not ys:
        return 1.0
    if _scipy_mwu is not None:
        res = _scipy_mwu(xs, ys, alternative="two-sided")
        return round(float(res.pvalue), 6)
    # Fallback tie-corrected normal approximation
    nx, ny = len(xs), len(ys)
    combined = sorted([(v, 0) for v in xs] + [(v, 1) for v in ys], key=lambda t: t[0])
    ranks_x = 0.0
    i = 0
    n_tot = nx + ny
    tie_term = 0.0
    while i < n_tot:
        j = i
        while j < n_tot and combined[j][0] == combined[i][0]:
            j += 1
        avg_rank = 0.5 * (i + 1 + j)
        t = j - i
        if t > 1:
            tie_term += t * t * t - t
        for k in range(i, j):
            if combined[k][1] == 0:
                ranks_x += avg_rank
        i = j
    u1 = ranks_x - nx * (nx + 1) / 2.0
    mu = nx * ny / 2.0
    denom = n_tot * (n_tot - 1)
    var = (nx * ny / 12.0) * ((n_tot + 1) - (tie_term / denom if denom > 0 else 0.0))
    if var <= 0:
        return 1.0
    z = abs(u1 - mu) / math.sqrt(var)
    return round(math.erfc(z / math.sqrt(2.0)), 6)


def holm_bonferroni(pvals: dict[str, float]) -> dict[str, float]:
    """Holm-Bonferroni step-down family-wise error adjustment."""
    ordered = sorted(pvals.items(), key=lambda kv: kv[1])
    m = len(ordered)
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for idx, (key, p) in enumerate(ordered):
        cand = min(1.0, p * (m - idx))
        running_max = max(running_max, cand)
        adjusted[key] = round(running_max, 6)
    return adjusted


def summarize_inclusive(vals: list[float], *, label_zh: str = "", unit: str = "") -> dict[str, Any]:
    """EXACT same inclusive quantile definition as `measure_best_paper_laws.summarize`."""
    clean = sorted(float(v) for v in vals if v is not None)
    n = len(clean)
    if not n:
        out: dict[str, Any] = {
            "n": 0, "median": None, "q10": None, "q25": None, "q75": None, "q90": None, "iqr": None, "mean": None,
        }
    elif n == 1:
        v = round(clean[0], 4)
        out = {"n": 1, "median": v, "q10": v, "q25": v, "q75": v, "q90": v, "iqr": 0.0, "mean": v}
    else:
        q = st.quantiles(clean, n=100, method="inclusive")
        out = {
            "n": n,
            "q10": round(q[9], 4),
            "q25": round(q[24], 4),
            "median": round(q[49], 4),
            "q75": round(q[74], 4),
            "q90": round(q[89], 4),
            "iqr": round(q[74] - q[24], 4),
            "mean": round(st.mean(clean), 4),
        }
    if label_zh:
        out["label_zh"] = label_zh
    if unit:
        out["unit"] = unit
    return out


def classify_format_stratum(rec: dict[str, Any], is_nature_journal: bool) -> str:
    pages = int(rec.get("main_body_pages") or 0)
    if is_nature_journal:
        return "nature_science_journal"
    if pages <= 13:
        return "conference_8_12p"
    return "long_journal_or_monograph_14p_plus"


def main() -> None:
    import scripts.measure_best_paper_laws as mbl

    snap_path = DATA / "best_paper_empirical_laws.json"
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    papers: dict[str, dict[str, Any]] = snap["papers"]
    provenance: dict[str, Any] = snap["provenance"]

    # Verify catalog hashes without ever mutating source files
    batch_path = DATA / "exemplars_batch100_v6.json"
    batch_sha = hashlib.sha256(batch_path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    provenance["catalog_sha256"]["exemplars_batch100_v6"] = batch_sha

    for pid, pinfo in papers.items():
        if pid in RECLASSIFY:
            pinfo["group"] = RECLASSIFY[pid]
    for m in provenance["pdf_manifest"]:
        if m["id"] in RECLASSIFY:
            m["group"] = RECLASSIFY[m["id"]]

    # Locate all 110 pinned classic PDFs and verify exact SHA-256 bytes!
    pdf_by_id: dict[str, Path] = {}
    for m in provenance["pdf_manifest"]:
        p = CACHE / m["cache_path"]
        if not p.is_file():
            raise FileNotFoundError(f"Missing classic PDF in cache: {p}")
        actual_sha = hashlib.sha256(p.read_bytes()).hexdigest()
        if actual_sha != m["sha256"]:
            raise ValueError(f"Classic PDF SHA-256 mismatch for {m['id']}: {p}")
        pdf_by_id[m["id"]] = p

    controls = fetch_control_group(per_track=9)

    # 1. Measure ALL 110 classics with the SINGLE unified `pdf_metrics` engine and merge directly into `papers`!
    UNIFIED_OVERLAY_KEYS = (
        "layout_columns", "methods_at_end", "has_appendix", "has_appendix_pct",
        "appendix_page_numbers", "appendix_pages", "appendix_ratio_pct",
        "main_body_pages", "body_page_numbers", "main_body_words",
        "abstract_status", "abstract_words", "abstract_sentences", "abstract_has_quant_result_pct",
        "main_body_figures", "main_body_tables", "figures", "tables",
        "words_per_figure", "pages_per_figure",
        "fig1_page", "fig1_area_pct", "fig1_width_pct", "first_detected_figure",
        "intro_has_teaser_fig_pct", "avg_fig_area_pct",
        "caption_words_median", "max_visual_drought_pages",
        "tension_per_1k_words", "act_marker_counts", "act_tension_curve",
        "defensive_phrase_per_1k_words", "explicit_questions_main",
        "sentence_count", "short_punch_sentence_pct", "long_sentence_pct", "sentence_length_cv",
        "numbered_equations_pdf",
    )
    unified_classics: dict[str, dict[str, Any]] = {}
    for pid, pfile in sorted(pdf_by_id.items()):
        um = measure_unified_pdf_record(pfile)
        is_nat = pid == "N24"
        um["group"] = papers[pid]["group"]
        um["source_kind"] = "nature_journal_pdf" if is_nat else "preprint_or_proceedings_pdf"
        um["format_stratum"] = classify_format_stratum(um, is_nat)
        unified_classics[pid] = um

        # Write unified measurements directly onto `papers[pid]` so EVERY table uses the EXACT SAME source!
        rec = papers[pid]
        for k in UNIFIED_OVERLAY_KEYS:
            rec[k] = um[k]
        # Keep Intro fields unified when the unified extractor detects Introduction; otherwise retain font-detected intro
        # while recomputing exact intro_share_pct against the unified `main_body_words`!
        if um["intro_total_words"] is not None and um["intro_total_words"] < um["main_body_words"]:
            rec["intro_total_words"] = um["intro_total_words"]
            rec["intro_share_pct"] = 100.0 * um["intro_total_words"] / um["main_body_words"]
            rec["intro_paragraph_count"] = um["intro_paragraph_count"]
            rec["intro_avg_para_words"] = um["intro_avg_para_words"]
            rec["intro_pages"] = [pg for pg in um["intro_pages"] if pg in rec["body_page_numbers"]] or [1]
            rec["first_tension_word_offset"] = um["first_tension_word_offset"]
            rec["first_tension_intro_pct"] = um["first_tension_intro_pct"]
            if rec.get("first_visual_ref_word_offset") is not None and rec["first_visual_ref_word_offset"] >= rec["intro_total_words"]:
                rec["first_visual_ref_word_offset"] = None
        else:
            if rec.get("intro_total_words") and rec["intro_total_words"] >= rec["main_body_words"]:
                rec["intro_total_words"] = max(1, rec["main_body_words"] - 1)
            if rec.get("intro_total_words"):
                rec["intro_share_pct"] = 100.0 * rec["intro_total_words"] / rec["main_body_words"]
                rec["intro_avg_para_words"] = rec["intro_total_words"] / max(1, rec.get("intro_paragraph_count") or 1)
            rec["intro_pages"] = [pg for pg in (rec.get("intro_pages") or [1]) if pg in rec["body_page_numbers"]] or [1]
            if rec.get("first_tension_word_offset") is not None and rec.get("intro_total_words"):
                if rec["first_tension_word_offset"] >= rec["intro_total_words"]:
                    rec["first_tension_word_offset"] = None
                    rec["first_tension_intro_pct"] = None
                else:
                    rec["first_tension_intro_pct"] = 100.0 * rec["first_tension_word_offset"] / rec["intro_total_words"]
            if rec.get("first_visual_ref_word_offset") is not None and rec.get("intro_total_words"):
                if rec["first_visual_ref_word_offset"] >= rec["intro_total_words"]:
                    rec["first_visual_ref_word_offset"] = None
        # Sync all derived ratios against unified denominators
        rec["fig1_in_intro"] = bool(rec["fig1_page"] in rec["intro_pages"]) if rec["fig1_page"] else False
        rec["intro_has_teaser_fig_pct"] = 100.0 if rec["fig1_page"] in (1, 2) else 0.0
        rec["equations_per_1k_words"] = 1000.0 * (rec.get("equation_count_main") or 0) / rec["main_body_words"]
        rec["appendix_ratio_pct"] = 100.0 * rec["appendix_pages"] / max(1, rec["pages_total"])
        # Keep section_budget_pct synchronized with unified intro_share_pct & bounded to <= 100%
        budget = rec.get("section_budget_pct")
        if isinstance(budget, dict) and "intro_share_pct" in budget and rec.get("intro_share_pct") is not None:
            new_intro_pct = float(rec["intro_share_pct"])
            budget["intro_share_pct"] = new_intro_pct
            other_keys = [k for k in budget if k != "intro_share_pct"]
            other_sum = sum(float(budget[k]) for k in other_keys)
            if new_intro_pct + other_sum > 100.0 and other_sum > 0:
                scale = max(0.0, 100.0 - new_intro_pct) / other_sum
                for k in other_keys:
                    budget[k] = float(budget[k]) * scale
            for k, v in budget.items():
                rec[k] = v
        # Sync unified_classics intro metrics to exact same `papers[pid]` values for 100% cross-table parity!
        for sync_k in ("intro_total_words", "intro_share_pct", "first_tension_word_offset", "first_tension_intro_pct"):
            um[sync_k] = rec[sync_k]

    # Sync provenance pdf_manifest main_body_pages to unified measurements
    for m in provenance["pdf_manifest"]:
        m["main_body_pages"] = papers[m["id"]]["main_body_pages"]

    # 2. Measure ALL cleaned ordinary controls with the exact same unified engine!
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

    # 3. Recompute ALL groups, structural_laws, craft_laws, deep_craft_profiles, and core_laws from unified `papers`!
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

    # 4. Compute Format & Column Strata using the EXACT same inclusive quantile definition!
    format_strata: dict[str, Any] = {}
    for stratum in ("conference_8_12p", "nature_science_journal", "long_journal_or_monograph_14p_plus"):
        sub = [r for r in unified_classics.values() if r["format_stratum"] == stratum]
        entry: dict[str, Any] = {
            "n": len(sub),
            "case_study_only": len(sub) < 5,
            "metrics": {
                mk: summarize_inclusive([r[mk] for r in sub if r.get(mk) is not None])
                for mk in (
                    "main_body_pages", "main_body_words", "intro_total_words", "intro_share_pct",
                    "main_body_figures", "fig1_page", "fig1_area_pct", "fig1_width_pct",
                    "caption_words_median", "max_visual_drought_pages", "explicit_questions_main",
                )
            },
        }
        if stratum == "nature_science_journal":
            entry["note_en"] = (
                f"n={len(sub)} (AlphaFold 2 Nature PDF); illustrative single-case reference only, not a population distribution."
            )
            entry["note_zh"] = (
                f"n={len(sub)}（仅 AlphaFold 2 Nature 正刊 PDF）；仅作单篇个案参照，不构成统计分布。"
            )
        format_strata[stratum] = entry

    layout_column_strata: dict[str, Any] = {}
    for col in ("single", "double"):
        sub = [r for r in unified_classics.values() if r["layout_columns"] == col]
        layout_column_strata[col] = {
            "n": len(sub),
            "metrics": {
                mk: summarize_inclusive([r[mk] for r in sub if r.get(mk) is not None])
                for mk in ("fig1_width_pct", "fig1_area_pct", "avg_fig_area_pct", "main_body_pages", "caption_words_median")
            },
        }

    # 5. Compute Classics vs Controls Discriminative Power with exact Mann-Whitney U, Holm-Bonferroni, and 95% CI!
    DISC_KEYS = [
        ("fig1_page", "Fig. 1 Page", "首图页码", "Lower = earlier hero visual anchor", "越低表示首图越早出场", False),
        ("fig1_area_pct", "Fig. 1 Area %", "首图占页面积", "Hero figure visual prominence", "首图视觉面积权重", False),
        ("caption_words_median", "Caption Words (Med)", "图注词数中位数", "Self-contained figure caption depth", "图注自包含字数深度", False),
        ("max_visual_drought_pages", "Max Visual Drought (p)", "最长连续无图页", "Lower = fewer visual-free text walls", "越低表示连续无图荒漠越短", False),
        ("main_body_figures", "Main-Body Figures", "正文配图数量", "Visual anchors in main body", "正文配图数量", False),
        ("intro_share_pct", "Intro Share %", "引言占正文比例", "Introduction proportion of main body", "引言占正文比例", False),
        ("first_tension_intro_pct", "First Tension Position %", "首次张力位置", "Lower = earlier epistemic tension hook", "越低表示核心冲突越早点燃", False),
        ("tension_per_1k_words", "Tension Markers / 1k", "张力标记密度", "Epistemic contrast word density", "认知张力词密度", False),
        ("defensive_phrase_per_1k_words", "Defensive Hedges / 1k", "防御套话密度", "Lower = cleaner anti-defense voice", "越低表示防御套话越少", False),
        ("explicit_questions_main", "Explicit Questions", "显式问句数", "Explicit interrogative sentences in main body", "正文显式问句数", False),
        ("abstract_has_quant_result_pct", "Quant Result in Abstract %", "摘要定量证据率", "Quantitative evidence rate in parsed abstracts", "已识别摘要中的定量结果覆盖率", True),
        ("short_punch_sentence_pct", "Short Sentences (<=12w) %", "短句占比", "Short punchy sentence share", "短句占比", False),
        ("long_sentence_pct", "Long Sentences (>=35w) %", "超长句占比", "Very long sentence share", "超长句占比", False),
        ("sentence_length_cv", "Sentence Length CV", "句长变异系数", "Sentence length variation (CV)", "句长变异系数", False),
    ]
    raw_pvals: dict[str, float] = {}
    temp_rows: list[tuple[str, str, str, str, str, bool, list[float], list[float], dict[str, Any], dict[str, Any], float, list[float]]] = []
    control_summary_metrics: dict[str, Any] = {}

    for mk, lbl_en, lbl_zh, desc_en, desc_zh, is_binary in DISC_KEYS:
        # Read classics values directly from `papers` (IDENTICAL to groups["overall"]["metrics"][mk]!)
        c_vals = [float(papers[pid][mk]) for pid in sorted(papers) if papers[pid].get(mk) is not None]
        o_vals = [float(r[mk]) for r in control_records if r.get(mk) is not None]
        cs = summarize_inclusive(c_vals)
        os_ = summarize_inclusive(o_vals)
        control_summary_metrics[mk] = os_
        delta = cliffs_delta(c_vals, o_vals)
        ci95 = bootstrap_cliffs_delta_ci(c_vals, o_vals, seed=42, reps=1000)
        p_raw = mann_whitney_p_two_sided(c_vals, o_vals)
        raw_pvals[mk] = p_raw
        temp_rows.append((mk, lbl_en, lbl_zh, desc_en, desc_zh, is_binary, c_vals, o_vals, cs, os_, delta, ci95))

    adj_pvals = holm_bonferroni(raw_pvals)
    discriminative: dict[str, Any] = {}
    for mk, lbl_en, lbl_zh, desc_en, desc_zh, is_binary, c_vals, o_vals, cs, os_, delta, ci95 in temp_rows:
        p_raw = raw_pvals[mk]
        p_adj = adj_pvals[mk]
        mag = (
            "negligible"
            if abs(delta) < 0.147
            else ("small" if abs(delta) < 0.33 else ("medium" if abs(delta) < 0.474 else "large"))
        )
        mag_zh = (
            "可忽略"
            if abs(delta) < 0.147
            else ("小效应" if abs(delta) < 0.33 else ("中等效应" if abs(delta) < 0.474 else "强效应"))
        )
        sig_en = "Holm-Bonferroni significant" if p_adj < 0.05 else (
            "exploratory (p_raw<0.05, not significant after Holm-Bonferroni)" if p_raw < 0.05 else "not statistically significant"
        )
        sig_zh = "通过 Holm-Bonferroni 校正显著" if p_adj < 0.05 else (
            "探索性差异（未校正 p<0.05，未通过多重比较校正）" if p_raw < 0.05 else "无统计显著差异"
        )
        row: dict[str, Any] = {
            "metric": mk,
            "label_en": lbl_en,
            "label_zh": lbl_zh,
            "is_binary_rate": is_binary,
            "classic_n": cs["n"],
            "classics_median": cs["median"],
            "classic_median": cs["median"],
            "classic_mean": cs["mean"],
            "control_n": os_["n"],
            "controls_median": os_["median"],
            "control_median": os_["median"],
            "control_mean": os_["mean"],
            "cliffs_delta": delta,
            "cliffs_delta_ci95": ci95,
            "p_raw": p_raw,
            "p_adjusted": p_adj,
            "effect_size": mag,
            "interpretation_en": f"{desc_en} — {mag} (δ={delta:+.3f}, 95% CI [{ci95[0]:+.3f}, {ci95[1]:+.3f}], p_adj={p_adj:.4f}; {sig_en})",
            "interpretation_zh": f"{desc_zh} — {mag_zh}（δ={delta:+.3f}，95% CI [{ci95[0]:+.3f}, {ci95[1]:+.3f}]，p_adj={p_adj:.4f}；{sig_zh}）",
        }
        if is_binary:
            c_pos = sum(1 for v in c_vals if v > 0)
            o_pos = sum(1 for v in o_vals if v > 0)
            row["classic_positive_count"] = c_pos
            row["classic_rate_pct"] = round(100.0 * c_pos / max(1, len(c_vals)), 1)
            row["control_positive_count"] = o_pos
            row["control_rate_pct"] = round(100.0 * o_pos / max(1, len(o_vals)), 1)
        discriminative[mk] = row

    # Exact parity sanity guard: every metric in discriminative_power MUST match groups["overall"]["metrics"]!
    for mk, stat in discriminative.items():
        g_m = groups["overall"]["metrics"].get(mk)
        if g_m is not None:
            assert g_m["n"] == stat["classic_n"], f"Parity mismatch n for {mk}: {g_m['n']} vs {stat['classic_n']}"
            assert abs(float(g_m["median"]) - float(stat["classic_median"])) < 1e-3, (
                f"Parity mismatch median for {mk}: {g_m['median']} vs {stat['classic_median']}"
            )

    n_ctrl = len(control_records)
    provenance["nature_journal_pdfs_count"] = sum(
        1 for r in unified_classics.values() if r["source_kind"] == "nature_journal_pdf"
    )
    provenance["control_pdfs_measured"] = n_ctrl
    provenance["excluded_control_ids"] = EXCLUDED_CONTROLS
    provenance["abstract_status_counts_classics"] = {
        s: sum(1 for r in unified_classics.values() if r["abstract_status"] == s)
        for s in ("exact", "inferred", "missing")
    }
    provenance["abstract_status_counts_controls"] = {
        s: sum(1 for r in control_records if r["abstract_status"] == s)
        for s in ("exact", "inferred", "missing")
    }
    provenance["unified_parser"] = "scripts.legacy_pdf_metrics_v7.measure_pdf_visuals"
    provenance["rebuilt_v71_at"] = datetime.now(timezone.utc).isoformat()

    data = dict(
        schema_version="2.1",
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
            "sample_n": n_ctrl,
            "n": n_ctrl,
            "excluded_ids": EXCLUDED_CONTROLS,
            "description_en": (
                f"{n_ctrl} recent (2024) non-survey arXiv ML/AI/AI4S control papers measured with the exact same "
                "unified pdf_metrics engine (2 out-of-domain controls CTRL16/CTRL53 excluded)."
            ),
            "description_zh": (
                f"{n_ctrl} 篇 2024 年同领域普通非综述 arXiv 论文对照组（已剔除 2 篇跨界污染 CTRL16/CTRL53），"
                "与 110 篇经典使用完全同一套统一解析器测量。"
            ),
            "confounders_note_en": (
                "Important confounders: classics span 1948–2026 (28% double-column; 31 papers >32pp) whereas controls "
                "are 2024 arXiv preprints capped at 6–32pp (58% double-column). Treat all comparisons as exploratory priors, not causal predictors."
            ),
            "confounders_note_zh": (
                "混杂说明：110 篇经典跨度 1948–2026 年（双栏占 28%，31 篇超过 32 页），对照组为 2024 年 6–32 页 arXiv 预印本（双栏占 58%）。"
                "所有对照差异仅作探索性结构先验，不可当作因果律或录用预测器。"
            ),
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

    print("\n=== V7.1 EMPIRICAL STANDARD (SCHEMA 2.1 — SINGLE-ENGINE UNIFIED) REBUILT CLEANLY ===")
    print("Track counts:", data["corpus"]["track_counts"])
    print("Control group N:", n_ctrl)
    print("Abstract parse status (classics):", provenance["abstract_status_counts_classics"])
    print("Abstract parse status (controls):", provenance["abstract_status_counts_controls"])
    print("Format strata:", {k: v["n"] for k, v in format_strata.items()})
    print("Column strata:", {k: v["n"] for k, v in layout_column_strata.items()})
    print("\nDiscriminative power summary (100% parity with groups.overall):")
    for mk, s in discriminative.items():
        if s.get("is_binary_rate"):
            print(f"  {mk:32s}: {s['classic_rate_pct']:5.1f}% vs {s['control_rate_pct']:5.1f}%  d={s['cliffs_delta']:+.3f}  p_raw={s['p_raw']:.4f}  p_adj={s['p_adjusted']:.4f}")
        else:
            print(f"  {mk:32s}: {str(s['classic_median']):>7s} vs {str(s['control_median']):>7s}  d={s['cliffs_delta']:+.3f}  CI={s['cliffs_delta_ci95']}  p_raw={s['p_raw']:.4f}  p_adj={s['p_adjusted']:.4f}")


if __name__ == "__main__":
    main()
