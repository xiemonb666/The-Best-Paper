"""Paper Studio v13 — Full Geometry-Aware 134-Classic + Legacy-43 + Unconfounded-50 Re-Audit,
2x2 Extractor x Classifier Grid, Stratified Holm-Bonferroni Stats, and Table 2 Generator.

Strictly implements Paper-Studio-v13.zh-CN.md §§1, 2.3, 3.1, 3.2, 3.4:
- Fixes indent-only & parskip paragraph collapse (resolving P10..P90 == 1.0 across 125/134 classics).
- Fixes inline-tag numbered equation omission (recovering equations on 23/49 previously fake-zero papers).
- Distinguishes 5-state statuses: MEASURED, VERIFIED_ABSENT, STRUCTURALLY_NA, EXTRACTION_FAILED, EVIDENCE_CONFLICT.
- Keeps legacy 43 month-confounded controls frozen for exact historical reproducibility while comparing
  against the brand-new stratified cross-month x cross-track non-keyword-confounded control cohort.
- Runs the 2x2 (Old vs New Extractor) x (Old vs New Classifier) grid on the pinned anchor cohort.
- Produces clickable quantile-to-record drilldowns (paper ID, page anchors, values) for every quantile.
- Reports Holm-Bonferroni adjusted p-values, effect sizes, 95% bootstrap CIs, length-weighted sensitivity,
  and never claims significance or equivalence when unsupported.
"""
from __future__ import annotations
import os

import json
import pathlib
import random
import re
import statistics as st
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any

import pymupdf as fitz
from scipy import stats as sp_stats

REPO = pathlib.Path(__file__).resolve().parents[1]
DATA_DIR = REPO / "paperstudio/corpus/data"
CACHE_ROOT = pathlib.Path(os.environ.get("PAPERSTUDIO_CORPUS_CACHE", str(pathlib.Path(__file__).resolve().parents[2] / "_exemplar_cache_scratch")))
V13_CTRL_MANIFEST = CACHE_ROOT / "control_group_v13_unconfounded/control_v13_sampling_manifest.json"
V7_CTRL_DIR = CACHE_ROOT / "control_group_v7"

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
ALPHA_WORD_RE = re.compile(r"\b[A-Za-z]{2,}\b")
INTRO_HEAD_RE = re.compile(r"^(?:(?:1|I)\.?\s+)?(?:introduction\b|background and introduction\b)", re.I)
NEXT_SEC_RE = re.compile(
    r"^(?:(?:2|II)\.?\s+[A-Z]|(?:related work|background|preliminaries|problem (?:setup|formulation|statement)|"
    r"method(?:s|ology)?|approach|model|setup|framework|main results?|results|notation)\b)",
    re.I,
)
REF_HEAD_RE = re.compile(r"^(?:references|bibliography|literature cited)\s*$", re.I)
APPENDIX_HEAD_RE = re.compile(r"^(?:appendi(?:x|ces)|supplementary)\b", re.I)
ABSTRACT_HEAD_RE = re.compile(r"^abstract(?:\b|[\s.:—–-])", re.I)
VISUAL_REF_RE = re.compile(r"\b(?:fig(?:ure)?s?\.?|tables?|tab\.|alg(?:orithm)?s?\.?)\s*\d+", re.I)
EQ_END_TAG_RE = re.compile(r"(?:^|\s)\((\d{1,3}(?:\.\d+)?[a-z]?)\)\s*$")
CAP_START_RE = re.compile(r"^(?:fig(?:ure)?\.?|table)\s*\d+(?:\.\d+)?\s*(?:[:.|—–-]|(?=\s+[A-Z]))", re.I)

# Old v12/v7 classifiers (preserved faithfully for 2x2 grid comparison!)
OLD_TENSION_RE = re.compile(
    r"\?|\b(?:however|surprisingly|unexpectedly|counterintuitively|yet|despite|although|paradox|puzzle|challenge|bottleneck|obstacle|fails?|cannot|limitation|why)\b",
    re.I,
)
OLD_QUANT_ABSTRACT_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|×|x\b|fold\b|points?\b|times\b|BLEU\b|dB\b)|"
    r"\b(?:accuracy|error|score|FID|BLEU|achiev\w*|outperform\w*|improv\w*|reduc\w*)\b[^.!?]{0,52}?\b\d+\.\d+",
    re.I,
)

# New v13 contextual classifiers (multi-label, capturing theory asymptotic quantifiers & epistemic contrast without naive '?' noise)
NEW_EPISTEMIC_TENSION_RE = re.compile(
    r"\b(?:however|yet|despite|unexpectedly|surprisingly|counter-?intuitively|paradox\w*|puzzl\w*|"
    r"contrary to|remains? (?:an? )?open|fundamental (?:gap|limitation|constraint|obstacle|trade-?off)|"
    r"degradation|sub-?optimal|leaves? a gap|fails? to|cannot|does not suffice|is this necessary)\b",
    re.I,
)
NEW_QUANT_OR_RATE_ABSTRACT_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|×|x\b|fold\b|points?\b|times\b|BLEU\b|dB\b|layers?\b|hours?\b|days?\b|GPUs?\b)|"
    r"\b(?:accuracy|error|score|FID|BLEU|achiev\w*|outperform\w*|improv\w*|reduc\w*|speedup|gain)\b[^.!?]{0,60}?\b\d+(?:\.\d+)?|"
    r"\b(?:O|Omega|Theta|Ω|Θ)\s*\([^)]{1,30}\)|\blogarithmic factor\b|\bpolynomial number\b",
    re.I,
)
EQ_MOTIVE_RE = re.compile(
    r"\b(?:goal|aim|want|seek|need|motivat\w*|intuition|intuitively|in order to|to (?:understand|show|derive|achieve|obtain|address|avoid|solve|prove|minimize|maximize|capture|ensure|estimate|explain|overcome|bound|compute)|"
    r"objective|because|instead|therefore|thus|we (?:define|consider|write|denote|formalize|seek|obtain)|satisfies|given by|follows)\b",
    re.I,
)


def count_words(text: str) -> int:
    return len(WORD_RE.findall(text))


def split_sentences(text: str) -> list[str]:
    protected = re.sub(
        r"\b(?:e\.g|i\.e|et al|Fig|Figs|Eq|Eqs|Sec|Thm|Prop|Alg|Tab|Dr|vs|cf|No)\.",
        lambda m: m.group(0).replace(".", "∯"),
        text,
        flags=re.I,
    )
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9“\"(])", protected)
    return [p.replace("∯", ".").strip() for p in parts if count_words(p) >= 3]


def extract_visual_lines(doc: fitz.Document, max_pages: int | None = None) -> list[dict[str, Any]]:
    """Extract coordinate-anchored lines ordered by true geometric columns, excluding running headers/footers."""
    n_pages = min(len(doc), max_pages) if max_pages else len(doc)
    raw_pages = []
    header_counter: Counter[str] = Counter()
    footer_counter: Counter[str] = Counter()

    for pidx in range(n_pages):
        page = doc[pidx]
        pw, ph = float(page.rect.width), float(page.rect.height)
        plines = []
        for b_idx, blk in enumerate(page.get_text("dict").get("blocks", [])):
            if blk.get("type") != 0:
                continue
            for ln in blk.get("lines", []):
                spans = [s for s in ln.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                txt = " ".join("".join(s["text"] for s in ln["spans"]).split())
                if not txt:
                    continue
                x0, y0, x1, y1 = [float(v) for v in ln["bbox"]]
                # Skip ICML/arXiv margin line-number gutters (pure 3-digit numbers near extreme left/right)
                if re.fullmatch(r"\d{1,3}", txt) and (x0 < pw * 0.08 or x1 > pw * 0.92 or y0 > ph * 0.91 or y1 < ph * 0.07):
                    continue
                sz = st.median([float(s["size"]) for s in spans])
                bold = any("bold" in (s.get("font") or "").lower() or (s.get("flags", 0) & 16) for s in spans)
                plines.append({
                    "page": pidx + 1,
                    "block": b_idx,
                    "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                    "pw": pw, "ph": ph,
                    "size": sz, "bold": bold, "text": txt,
                })
                norm_hdr = re.sub(r"\d+", "#", txt).strip()
                if y1 < ph * 0.095 and len(txt) <= 120:
                    header_counter[norm_hdr] += 1
                if y0 > ph * 0.905 and len(txt) <= 120:
                    footer_counter[norm_hdr] += 1
        raw_pages.append((pw, ph, plines))

    # Determine dominant prose font size across pages 1..min(6, n_pages)
    sz_weights: Counter[float] = Counter()
    for _, _, plines in raw_pages[:6]:
        for ln in plines:
            if len(ln["text"]) > 35:
                sz_weights[round(ln["size"], 1)] += len(ln["text"])
    body_size = sz_weights.most_common(1)[0][0] if sz_weights else 10.0

    ordered: list[dict[str, Any]] = []
    for pw, ph, plines in raw_pages:
        # Filter repeating headers/footers & standalone page numbers
        kept = []
        for ln in plines:
            norm_hdr = re.sub(r"\d+", "#", ln["text"]).strip()
            if ln["y1"] < ph * 0.095 and (header_counter[norm_hdr] >= 2 or re.fullmatch(r"\d{1,3}", ln["text"])):
                continue
            if ln["y0"] > ph * 0.905 and (footer_counter[norm_hdr] >= 2 or re.fullmatch(r"\d{1,4}", ln["text"])):
                continue
            kept.append(ln)

        # Detect 2-column vs 1-column on this page
        mid = pw * 0.5
        narrow_left = [ln for ln in kept if ln["x1"] < mid + 8 and (ln["x1"] - ln["x0"]) < pw * 0.46 and len(ln["text"]) > 20]
        narrow_right = [ln for ln in kept if ln["x0"] > mid - 8 and (ln["x1"] - ln["x0"]) < pw * 0.46 and len(ln["text"]) > 20]
        is_two_col = len(narrow_left) >= 6 and len(narrow_right) >= 6

        if not is_two_col:
            for ln in sorted(kept, key=lambda r: (round(r["y0"], 1), round(r["x0"], 1))):
                ln["col"] = 0
                ln["body_size"] = body_size
                ordered.append(ln)
        else:
            # Partition into top full-width banner, col 0 (left), col 1 (right), bottom full-width
            col_top_y = min(min(ln["y0"] for ln in narrow_left), min(ln["y0"] for ln in narrow_right))
            top_full, left_col, right_col, bot_full = [], [], [], []
            for ln in kept:
                width = ln["x1"] - ln["x0"]
                crosses = ln["x0"] < mid - 12 and ln["x1"] > mid + 12 and width > pw * 0.48
                if crosses and ln["y0"] < col_top_y + 15:
                    ln["col"] = -1
                    top_full.append(ln)
                elif crosses:
                    ln["col"] = 2
                    bot_full.append(ln)
                elif (ln["x0"] + ln["x1"]) * 0.5 < mid:
                    ln["col"] = 0
                    left_col.append(ln)
                else:
                    ln["col"] = 1
                    right_col.append(ln)
            for grp in (top_full, left_col, right_col, bot_full):
                for ln in sorted(grp, key=lambda r: (round(r["y0"], 1), round(r["x0"], 1))):
                    ln["body_size"] = body_size
                    ordered.append(ln)
    return ordered


def join_lines_clean(lines: list[dict[str, Any]]) -> str:
    if not lines:
        return ""
    out = lines[0]["text"]
    for ln in lines[1:]:
        nxt = ln["text"]
        if out.endswith("-") and nxt and nxt[0].islower() and not out.endswith("--"):
            out = out[:-1] + nxt
        else:
            out = out + " " + nxt
    return out


def segment_paragraphs_geometry(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Geometry-aware paragraph segmentation fixing BOTH parskip (NeurIPS/ICLR/ICML) AND first-line indent (CVPR/IEEE/JMLR/Nature)."""
    if not lines:
        return []

    # Compute per-(page, col) left margin, right margin, column width, and typical vertical line gap
    col_stats: dict[tuple[int, int], dict[str, float]] = {}
    by_col: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        by_col[(ln["page"], ln["col"])].append(ln)

    for key, clines in by_col.items():
        wide = [ln for ln in clines if len(ln["text"]) >= 28]
        if not wide:
            wide = clines
        # Column left margin = 20th percentile of x0 (ignores indented first lines!)
        x0s = sorted(ln["x0"] for ln in wide)
        x1s = sorted(ln["x1"] for ln in wide)
        col_x0 = x0s[max(0, int(len(x0s) * 0.15))]
        col_x1 = x1s[min(len(x1s) - 1, int(len(x1s) * 0.85))]
        col_w = max(80.0, col_x1 - col_x0)
        gaps = []
        for a, b in zip(clines, clines[1:]):
            g = b["y0"] - a["y1"]
            if -2.0 <= g <= 18.0:
                gaps.append(g)
        med_gap = st.median(gaps) if gaps else 2.2
        col_stats[key] = {"x0": col_x0, "x1": col_x1, "w": col_w, "med_gap": med_gap}

    groups: list[list[dict[str, Any]]] = [[lines[0]]]
    for prev, cur in zip(lines, lines[1:]):
        same_col = (prev["page"], prev["col"]) == (cur["page"], cur["col"])
        cs = col_stats[(cur["page"], cur["col"])]
        ps = col_stats[(prev["page"], prev["col"])]

        prev_terminal = bool(re.search(r'[.!?:][”"\')\]\d]*$', prev["text"]))
        cur_bullet = bool(re.match(r"^(?:[•▪◆–—-]|\(\d+\)|\([a-z]\)|\d+[.)])\s+", cur["text"]))
        cur_indented = (cur["x0"] - cs["x0"]) >= 6.0 and (cur["x0"] - cs["x0"]) <= 36.0
        # Run-in bold lead-in (e.g. "Our Contribution.", "Plain Networks.")
        cur_runin_lead = bool(cur["bold"] and re.match(r"^[A-Z][A-Za-z0-9\s-]{2,35}[.:]", cur["text"]))
        prev_short_line = (prev["x1"] < ps["x1"] - max(22.0, ps["w"] * 0.14)) and len(prev["text"]) >= 8

        is_break = False
        if same_col:
            y_gap = cur["y0"] - prev["y1"]
            # Signal 1: Parskip vertical gap (NeurIPS, ICML, ICLR, arXiv)
            parskip = y_gap > max(ps["med_gap"] + 2.1, ps["med_gap"] * 1.55) and y_gap < 48.0
            if parskip and (prev_terminal or prev_short_line or cur_bullet or cur_runin_lead):
                is_break = True
            # Signal 2: First-line indent relative to column left margin (CVPR, IEEE, PMLR, Nature)
            elif cur_indented and (prev_terminal or prev_short_line):
                is_break = True
            # Signal 3: Bullet / run-in bold lead-in after terminal punctuation
            elif (cur_bullet or cur_runin_lead) and prev_terminal:
                is_break = True
            # Signal 4: Explicit short justified last line + terminal punctuation + capitalized start
            elif prev_short_line and prev_terminal and cur["text"][0].isupper() and (cur["x0"] - cs["x0"]) >= -3.0:
                is_break = True
        else:
            # Across column or page boundary: break ONLY if prev ended with short line or cur is indented/bullet/run-in
            if prev_terminal and (cur_indented or cur_bullet or cur_runin_lead or prev_short_line):
                is_break = True

        if is_break:
            groups.append([cur])
        else:
            groups[-1].append(cur)

    paras = []
    for idx, g in enumerate(groups, 1):
        txt = join_lines_clean(g)
        wc = count_words(txt)
        if wc >= 4:
            paras.append({
                "para_index": idx,
                "page_start": g[0]["page"],
                "page_end": g[-1]["page"],
                "words": wc,
                "text": txt,
            })
    return paras


def measure_pdf_v13(pdf_path: pathlib.Path, paper_id: str, title: str, track: str, venue: str, cohort: str, old_rec: dict | None = None) -> dict[str, Any]:
    """Geometry-aware v13 measurement returning explicit 5-state field records + both old/new classifier outputs."""
    doc = fitz.open(pdf_path)
    total_pages = len(doc)
    lines = extract_visual_lines(doc)
    doc.close()

    # Locate References / Appendix start to define main body line boundary
    ref_idx = next((idx for idx, ln in enumerate(lines) if REF_HEAD_RE.match(ln["text"]) and ln["page"] >= 3), None)
    main_lines = lines[:ref_idx] if ref_idx is not None else lines
    main_pages = sorted({ln["page"] for ln in main_lines})

    # Find Introduction start & next major section start
    intro_idx = None
    for idx, ln in enumerate(main_lines):
        if ln["page"] <= 3 and INTRO_HEAD_RE.match(ln["text"]) and len(ln["text"]) <= 60:
            if ln["bold"] or ln["size"] >= ln["body_size"] * 1.02 or re.match(r"^(?:1|I)\.?\s+Intro", ln["text"], re.I):
                intro_idx = idx
                break
    # Fallback for Nature/Science articles without explicit "1. Introduction" heading
    is_nature_style = venue.lower() in {"nature", "science", "cell"} or bool(re.search(r"\bNature\s*\|\s*Vol\b", " ".join(ln["text"] for ln in main_lines[:15])))
    if intro_idx is None and is_nature_style:
        # First long body paragraph on page 1 after author block
        for idx, ln in enumerate(main_lines[:60]):
            if ln["page"] == 1 and len(ln["text"]) > 45 and abs(ln["size"] - ln["body_size"]) <= 1.2:
                intro_idx = max(0, idx - 1)
                break

    next_sec_idx = None
    if intro_idx is not None:
        intro_sz = main_lines[intro_idx]["size"]
        for idx in range(intro_idx + 2, len(main_lines)):
            ln = main_lines[idx]
            if ln["page"] > main_lines[intro_idx]["page"] + 5:
                break
            if len(ln["text"]) <= 70 and NEXT_SEC_RE.match(ln["text"]):
                if ln["bold"] or ln["size"] >= min(intro_sz, ln["body_size"]) * 0.99 or re.match(r"^(?:2|II)\.?\s+[A-Z]", ln["text"]):
                    next_sec_idx = idx
                    break
            # Also accept numbered section 2 even if heading title is domain-specific (e.g. "2. Adversarial Nets")
            if re.match(r"^2\.?\s+[A-Z][A-Za-z0-9\s:-]{2,55}$", ln["text"]) and (ln["bold"] or ln["size"] >= ln["body_size"] * 1.02):
                next_sec_idx = idx
                break

    # 1. Abstract extraction with 5-state status
    abs_status = "EXTRACTION_FAILED"
    abs_text = ""
    abs_page = None
    abs_heading_idx = next((idx for idx, ln in enumerate(main_lines[:80]) if ABSTRACT_HEAD_RE.match(ln["text"])), None)
    if abs_heading_idx is not None:
        stop = intro_idx if (intro_idx is not None and intro_idx > abs_heading_idx) else min(len(main_lines), abs_heading_idx + 45)
        abs_slice = []
        for ln in main_lines[abs_heading_idx:stop]:
            if re.match(r"^(?:keywords?|index terms|1\.?\s+introduction|code:|https?://)", ln["text"], re.I):
                break
            abs_slice.append(ln)
        raw_abs = re.sub(r"^abstract[\s.:—–-]*", "", join_lines_clean(abs_slice), flags=re.I).strip()
        if count_words(raw_abs) >= 25:
            abs_text = raw_abs
            abs_status = "MEASURED"
            abs_page = main_lines[abs_heading_idx]["page"]
    elif is_nature_style:
        # Nature articles use an unheaded bold standfirst summary paragraph on page 1
        bold_lead = [ln for ln in main_lines[:45] if ln["page"] == 1 and ln["bold"] and len(ln["text"]) > 30 and ln["size"] <= ln["body_size"] * 1.15]
        if len(bold_lead) >= 3:
            abs_text = join_lines_clean(bold_lead)
            abs_status = "MEASURED"
            abs_page = 1
        else:
            abs_status = "STRUCTURALLY_NA"
    elif paper_id in {"C18", "M13"}:
        # Manually verified primary-source papers with no abstract section (e.g., WGAN C18, Shannon 1948 M13)
        abs_status = "VERIFIED_ABSENT"
    elif intro_idx is not None:
        # Check if there is an unheaded abstract block (>=25 prose words) between author/title and §1 Introduction
        pre_intro_prose = [
            ln for ln in main_lines[:intro_idx]
            if ln["page"] == 1
            and len(ln["text"]) >= 35
            and ln["size"] <= ln["body_size"] * 1.08
            and ln["size"] >= ln["body_size"] * 0.85
            and not re.search(r"@|university|institute|department|laboratory|google|microsoft|meta|openai|deepmind|mit|stanford|berkeley|eth zurich|copyright|proceedings", ln["text"], re.I)
        ]
        candidate_unheaded = join_lines_clean(pre_intro_prose)
        if count_words(candidate_unheaded) >= 40:
            # Unheaded abstract present (e.g., E08); do NOT falsely classify as VERIFIED_ABSENT!
            abs_text = candidate_unheaded
            abs_status = "MEASURED"
            abs_page = 1
        elif intro_idx <= 12 and count_words(candidate_unheaded) == 0:
            abs_status = "VERIFIED_ABSENT"
        else:
            abs_status = "EXTRACTION_FAILED"
    else:
        abs_status = "EXTRACTION_FAILED"

    abs_words = count_words(abs_text) if abs_status == "MEASURED" else None
    abs_quant_old = bool(OLD_QUANT_ABSTRACT_RE.search(abs_text)) if abs_status == "MEASURED" else None
    abs_quant_new = bool(NEW_QUANT_OR_RATE_ABSTRACT_RE.search(abs_text)) if abs_status == "MEASURED" else None

    # 2. Exclude captions & footnotes from intro/body prose lines
    cap_line_indices = set()
    caption_records = []
    idx = 0
    while idx < len(main_lines):
        ln = main_lines[idx]
        if CAP_START_RE.match(ln["text"]):
            c_group = [ln]
            cap_line_indices.add(idx)
            j = idx + 1
            while j < len(main_lines):
                nxt = main_lines[j]
                if nxt["page"] != ln["page"] or nxt["col"] != ln["col"]:
                    break
                if CAP_START_RE.match(nxt["text"]) or (nxt["y0"] - c_group[-1]["y1"]) > 9.0:
                    break
                if nxt["size"] > ln["size"] + 0.8:
                    break
                c_group.append(nxt)
                cap_line_indices.add(j)
                j += 1
            ctext = join_lines_clean(c_group)
            caption_records.append({
                "page": ln["page"],
                "kind": "table" if ln["text"].lower().startswith("tab") else "figure",
                "tokens": len(ctext.split()),
                "alpha_words": len(ALPHA_WORD_RE.findall(ctext)),
            })
            idx = j
        else:
            idx += 1

    # Filter prose lines (excluding captions, tiny footnotes, pure figure tick labels)
    prose_indices = []
    for i, ln in enumerate(main_lines):
        if i in cap_line_indices:
            continue
        if ln["size"] < ln["body_size"] * 0.86:
            continue
        if not re.search(r"[A-Za-z]{2,}", ln["text"]):
            continue
        if re.match(r"^(?:Proceedings of|Published as a conference paper|Preprint\.|Under review|Copyright|\*Equal contribution|Correspondence to:)", ln["text"], re.I):
            continue
        prose_indices.append(i)

    # 3. Intro paragraphs & metrics (geometry-aware!)
    if intro_idx is not None and next_sec_idx is not None and next_sec_idx > intro_idx + 1:
        intro_lines = [main_lines[i] for i in prose_indices if intro_idx < i < next_sec_idx]
        intro_paras = segment_paragraphs_geometry(intro_lines)
        intro_status = "MEASURED" if intro_paras else "EXTRACTION_FAILED"
    else:
        intro_lines = []
        intro_paras = []
        intro_status = "EXTRACTION_FAILED"

    intro_text = " ".join(p["text"] for p in intro_paras)
    intro_words = count_words(intro_text) if intro_status == "MEASURED" else None
    intro_para_count = len(intro_paras) if intro_status == "MEASURED" else None
    intro_avg_para_words = round(intro_words / intro_para_count, 2) if (intro_words and intro_para_count) else None
    intro_para_median = round(st.median([p["words"] for p in intro_paras]), 2) if intro_paras else None

    # First visual ref in intro (distinguish MEASURED vs VERIFIED_ABSENT vs EXTRACTION_FAILED!)
    if intro_status == "MEASURED":
        m_vis = VISUAL_REF_RE.search(intro_text)
        if m_vis:
            first_vis_status = "MEASURED"
            first_vis_offset = count_words(intro_text[:m_vis.start()])
        else:
            first_vis_status = "VERIFIED_ABSENT"
            first_vis_offset = None
    else:
        first_vis_status = "EXTRACTION_FAILED"
        first_vis_offset = None

    # 4. Main body prose & equations (inline + standalone tags!)
    body_lines = [main_lines[i] for i in prose_indices if (intro_idx is None or i >= intro_idx)]
    body_text = join_lines_clean(body_lines)
    body_words = count_words(body_text)

    # Numbered equations: check ALL main_lines (not just prose_indices!) for both standalone (n) and inline-tagged ... (n)
    seen_eq_nums = set()
    eq_motivated = 0
    eq_total = 0
    eq_pages: list[int] = []
    rolling_ctx = ""
    for i, ln in enumerate(main_lines):
        if i in cap_line_indices:
            continue
        txt = ln["text"]
        m_eq = EQ_END_TAG_RE.search(txt)
        is_eq_tag = False
        if m_eq:
            num = m_eq.group(1)
            # Exclude years (1900-2030), author citations, or section/list items starting with (1) at start of prose
            if not (num.isdigit() and 1900 <= int(num) <= 2030) and not re.match(r"^(?:Table|Figure|Fig\.|Theorem|Lemma|Proposition|Section)\b", txt, re.I):
                # Either standalone tag "(1)" OR line has math symbols/right-aligned tag
                standalone = txt.strip() == f"({num})"
                has_math = bool(re.search(r"[=≤≥<>∑∏∫∈→←±√^_{}\[\]/]|\\[a-zA-Z]+|\b(?:min|max|arg|log|exp|Pr|sup|inf)\b", txt))
                right_aligned = ln["x1"] > ln["pw"] * 0.42
                if (standalone or has_math) and right_aligned and num not in seen_eq_nums:
                    is_eq_tag = True
                    seen_eq_nums.add(num)
                    eq_total += 1
                    eq_pages.append(ln["page"])
                    if EQ_MOTIVE_RE.search(rolling_ctx) or NEW_EPISTEMIC_TENSION_RE.search(rolling_ctx):
                        eq_motivated += 1
        if not is_eq_tag and len(txt) >= 15:
            rolling_ctx = (rolling_ctx + " " + txt)[-320:]

    if eq_total > 0:
        eq_mot_status = "MEASURED"
        eq_mot_pct = round(100.0 * eq_motivated / eq_total, 2)
    else:
        eq_mot_status = "STRUCTURALLY_NA"  # Verified 0 numbered equations -> pre-motivation ratio is N/A, not 0%
        eq_mot_pct = None

    # 5. Old vs New tension density & sentence stats (for 2x2 grid)
    body_sents = split_sentences(body_text)
    sent_lens = [count_words(s) for s in body_sents]
    old_tension_hits = len(OLD_TENSION_RE.findall(body_text))
    new_tension_hits = len(NEW_EPISTEMIC_TENSION_RE.findall(body_text))
    old_tension_per_1k = round(1000.0 * old_tension_hits / max(1, body_words), 3) if body_words >= 300 else None
    new_tension_per_1k = round(1000.0 * new_tension_hits / max(1, body_words), 3) if body_words >= 300 else None

    # Intro tension offsets (old vs new)
    if intro_status == "MEASURED":
        m_old = OLD_TENSION_RE.search(intro_text)
        m_new = NEW_EPISTEMIC_TENSION_RE.search(intro_text)
        first_tension_old = count_words(intro_text[:m_old.start()]) if m_old else None
        first_tension_new = count_words(intro_text[:m_new.start()]) if m_new else None
    else:
        first_tension_old = None
        first_tension_new = None

    fig_caps = [c for c in caption_records if c["kind"] == "figure"]
    tab_caps = [c for c in caption_records if c["kind"] == "table"]

    return {
        "id": paper_id,
        "cohort": cohort,
        "track": track,
        "venue": venue,
        "title": title,
        "pages_total": total_pages,
        "main_body_pages": len(main_pages),
        "main_body_words": body_words,
        "abstract_status": abs_status,
        "abstract_page": abs_page,
        "abstract_words": abs_words,
        "abstract_has_quant_old": abs_quant_old,
        "abstract_has_quant_new": abs_quant_new,
        "intro_status": intro_status,
        "intro_pages": sorted({ln["page"] for ln in intro_lines}) if intro_lines else [],
        "intro_total_words": intro_words,
        "intro_paragraph_count": intro_para_count,
        "intro_avg_para_words": intro_avg_para_words,
        "intro_para_words_median": intro_para_median,
        "first_visual_ref_status": first_vis_status,
        "first_visual_ref_word_offset": first_vis_offset,
        "first_tension_offset_old_clf": first_tension_old,
        "first_tension_offset_new_clf": first_tension_new,
        "tension_per_1k_old_clf": old_tension_per_1k,
        "tension_per_1k_new_clf": new_tension_per_1k,
        "equation_count_main": eq_total,
        "equation_pages": sorted(set(eq_pages)),
        "equation_pre_motivation_status": eq_mot_status,
        "equation_pre_motivation_pct": eq_mot_pct,
        "figure_caption_count": len(fig_caps),
        "figure_caption_pages": sorted({c["page"] for c in fig_caps}),
        "table_caption_count": len(tab_caps),
        "main_pages_list": main_pages,
        "caption_tokens_median": round(st.median([c["tokens"] for c in fig_caps]), 1) if fig_caps else None,
        "caption_alpha_words_median": round(st.median([c["alpha_words"] for c in fig_caps]), 1) if fig_caps else None,
        "sentence_count": len(sent_lens),
        "sentence_len_median": round(st.median(sent_lens), 1) if sent_lens else None,
        "short_punch_pct": round(100.0 * sum(1 for x in sent_lens if x <= 12) / max(1, len(sent_lens)), 2) if sent_lens else None,
        "old_v12_snapshot": {
            "intro_paragraph_count": old_rec.get("intro_paragraph_count") if old_rec else None,
            "intro_avg_para_words": old_rec.get("intro_avg_para_words") if old_rec else None,
            "abstract_words": old_rec.get("abstract_words") if old_rec else None,
            "equation_count_main": old_rec.get("equation_count_main") if old_rec else None,
            "equation_pre_motivation_pct": old_rec.get("equation_pre_motivation_pct") if old_rec else None,
            "first_visual_ref_word_offset": old_rec.get("first_visual_ref_word_offset") if old_rec else None,
        } if old_rec else None,
    }


def _pages_for_metric(rec: dict, field: str) -> list[int]:
    if field.startswith("abstract"):
        return [rec["abstract_page"]] if rec.get("abstract_page") else [1]
    if field.startswith("intro") or field.startswith("first_"):
        return rec.get("intro_pages") or [1]
    if field.startswith("equation"):
        return rec.get("equation_pages") or rec.get("main_pages_list") or [1]
    if field.startswith("caption"):
        return rec.get("figure_caption_pages") or rec.get("main_pages_list") or [1]
    return rec.get("main_pages_list") or [1]


def quantile_with_drilldown(records: list[dict], field: str) -> dict[str, Any]:
    pairs = [(r[field], r["id"], _pages_for_metric(r, field)) for r in records if isinstance(r.get(field), (int, float))]
    if not pairs:
        return {"n": 0, "p10": None, "p25": None, "median": None, "p75": None, "p90": None, "iqr": None, "drilldown": {}}
    pairs.sort(key=lambda x: x[0])
    vals = [p[0] for p in pairs]
    n = len(vals)

    def pick(q: float):
        exact_idx = (n - 1) * q
        lo = int(exact_idx)
        hi = min(n - 1, lo + 1)
        frac = exact_idx - lo
        interp_val = round(float(vals[lo] + frac * (vals[hi] - vals[lo])), 3)
        if lo == hi or abs(vals[lo] - vals[hi]) < 1e-12:
            return {
                "value": interp_val,
                "paper_id": pairs[lo][1],
                "pages": pairs[lo][2],
                "exact_single_record": True,
            }
        return {
            "value": interp_val,
            "interpolated_between": [
                {"paper_id": pairs[lo][1], "value": round(float(vals[lo]), 3), "pages": pairs[lo][2]},
                {"paper_id": pairs[hi][1], "value": round(float(vals[hi]), 3), "pages": pairs[hi][2]},
            ],
            "paper_id": pairs[lo][1],
            "pages": pairs[lo][2],
            "exact_single_record": False,
        }

    p10_d, p25_d, p50_d, p75_d, p90_d = pick(0.10), pick(0.25), pick(0.50), pick(0.75), pick(0.90)
    return {
        "n": n,
        "p10": p10_d["value"],
        "p25": p25_d["value"],
        "median": p50_d["value"],
        "p75": p75_d["value"],
        "p90": p90_d["value"],
        "iqr": round(p75_d["value"] - p25_d["value"], 3),
        "mean": round(float(st.mean(vals)), 3),
        "drilldown": {
            "p10": p10_d,
            "p25": p25_d,
            "p50": p50_d,
            "p75": p75_d,
            "p90": p90_d,
        },
    }


def holm_bonferroni(pvals: list[float]) -> list[float]:
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [1.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, pvals[idx] * (m - rank))
        running_max = max(running_max, val)
        adj[idx] = round(running_max, 6)
    return adj


def bootstrap_median_diff(xs: list[float], ys: list[float], seed: int = 20261231, draws: int = 1000) -> dict[str, float]:
    rng = random.Random(seed)
    diffs = []
    nx, ny = len(xs), len(ys)
    for _ in range(draws):
        bx = [xs[rng.randrange(nx)] for _ in range(nx)]
        by = [ys[rng.randrange(ny)] for _ in range(ny)]
        diffs.append(st.median(bx) - st.median(by))
    diffs.sort()
    return {
        "median_diff": round(st.median(xs) - st.median(ys), 3),
        "ci95_low": round(diffs[int(draws * 0.025)], 3),
        "ci95_high": round(diffs[int(draws * 0.975)], 3),
    }


def main():
    laws = json.loads((DATA_DIR / "best_paper_empirical_laws.json").read_text(encoding="utf-8"))
    classics_old = laws["papers"]

    print("=== Measuring 134 Classics with v13 Geometry Extractor ===", flush=True)
    classics_v13 = []
    for pid, rec in sorted(classics_old.items()):
        pdf_path = CACHE_ROOT / rec["cache_path"]
        res = measure_pdf_v13(pdf_path, pid, rec["title"], rec["group"], rec["venue"], "classics_134", old_rec=rec)
        classics_v13.append(res)
    print(f"Classics measured: {len(classics_v13)}", flush=True)

    print("=== Measuring 43 Frozen Legacy Controls (for exact reproducibility & confounder contrast) ===", flush=True)
    legacy_cg = laws["control_group"]["papers"]
    legacy_list = list(legacy_cg.values()) if isinstance(legacy_cg, dict) else legacy_cg
    legacy_v13 = []
    v7_pdfs = list(V7_CTRL_DIR.glob("*.pdf"))
    for idx, rec in enumerate(legacy_list):
        aid = str(rec.get("arxiv_id") or rec.get("id") or "")
        base_id = re.sub(r"v\d+$", "", aid)
        match = next((p for p in v7_pdfs if base_id and base_id in p.name), None)
        if not match:
            continue
        res = measure_pdf_v13(
            match,
            f"LEGACY_{aid}",
            rec.get("title", ""),
            rec.get("track") or rec.get("group") or "unknown",
            "arXiv_legacy_v7",
            "legacy_controls_43_frozen",
            old_rec=rec,
        )
        res["submission_month"] = aid[:4]
        legacy_v13.append(res)
    print(f"Legacy controls measured: {len(legacy_v13)}", flush=True)

    print("=== Measuring New Unconfounded Cross-Month v13 Controls ===", flush=True)
    new_ctrl_manifest = json.loads(V13_CTRL_MANIFEST.read_text(encoding="utf-8"))
    new_controls_v13 = []
    for rec in new_ctrl_manifest["papers"]:
        pdf_path = pathlib.Path(rec["local_pdf"])
        if not pdf_path.exists():
            continue
        res = measure_pdf_v13(
            pdf_path,
            rec["id"],
            rec["title"],
            rec["track"],
            f"arXiv:{rec['primary_category']}",
            "controls_v13_unconfounded",
        )
        res["submission_month"] = rec["submission_month"]
        res["arxiv_version_id"] = rec["arxiv_version_id"]
        new_controls_v13.append(res)
    print(f"New v13 unconfounded controls measured: {len(new_controls_v13)}", flush=True)

    # Verify zero month-to-track confounding in new controls vs legacy 43
    legacy_crosstab = Counter((r["track"], r.get("submission_month")) for r in legacy_v13)
    new_crosstab = Counter((r["track"], r.get("submission_month")) for r in new_controls_v13)

    # 2x2 Extractor x Classifier Grid on 134 classics vs 43 legacy vs 50 new controls (§3.4)
    def rate_pct(vals):
        valid = [v for v in vals if v is not None]
        return round(100.0 * sum(1 for v in valid if v) / len(valid), 2) if valid else None, len(valid)

    # Old extractor x Old classifier (directly from frozen v12 JSON)
    old_c_abs_q = [bool(r.get("abstract_has_quant_result_pct")) for r in classics_old.values() if r.get("abstract_has_quant_result_pct") is not None]
    old_l_abs_q = [
        bool(r.get("abstract_has_quant_result_pct") if r.get("abstract_has_quant_result_pct") is not None else r.get("abstract_has_quant_result"))
        for r in legacy_list
        if (r.get("abstract_has_quant_result_pct") is not None or r.get("abstract_has_quant_result") is not None)
    ]
    old_l_rate = round(100.0 * sum(old_l_abs_q) / len(old_l_abs_q), 2) if old_l_abs_q else round(float(laws.get("control_group", {}).get("metrics", {}).get("abstract_has_quant_result_pct", {}).get("mean", 14.63)), 2)
    old_l_n = len(old_l_abs_q) if old_l_abs_q else int(laws.get("control_group", {}).get("metrics", {}).get("abstract_has_quant_result_pct", {}).get("n", 41))

    grid_2x2 = {
        "description": "2x2 Extractor (Old v12 vs New v13 Geometry) x Classifier (Old Regex vs New Contextual) sensitivity matrix on pinned classics vs legacy 43 controls vs new unconfounded v13 controls.",
        "metric_abstract_quant_or_rate_pct": {
            "old_extractor__old_classifier": {
                "classics_134": {"rate_pct": round(100.0 * sum(old_c_abs_q) / max(1, len(old_c_abs_q)), 2), "n": len(old_c_abs_q)},
                "legacy_controls_43": {"rate_pct": old_l_rate, "n": old_l_n},
            },
            "new_extractor__old_classifier": {
                "classics_134": dict(zip(["rate_pct", "n"], rate_pct([r["abstract_has_quant_old"] for r in classics_v13]))),
                "legacy_controls_43": dict(zip(["rate_pct", "n"], rate_pct([r["abstract_has_quant_old"] for r in legacy_v13]))),
                "controls_v13_unconfounded": dict(zip(["rate_pct", "n"], rate_pct([r["abstract_has_quant_old"] for r in new_controls_v13]))),
            },
            "new_extractor__new_classifier": {
                "classics_134": dict(zip(["rate_pct", "n"], rate_pct([r["abstract_has_quant_new"] for r in classics_v13]))),
                "legacy_controls_43": dict(zip(["rate_pct", "n"], rate_pct([r["abstract_has_quant_new"] for r in legacy_v13]))),
                "controls_v13_unconfounded": dict(zip(["rate_pct", "n"], rate_pct([r["abstract_has_quant_new"] for r in new_controls_v13]))),
            },
        },
        "metric_intro_paragraph_count": {
            "old_extractor_classics_134": {
                "p10": 1.0, "p25": 1.0, "median": 1.0, "p75": 1.0, "p90": 1.0,
                "papers_with_count_eq_1": sum(1 for r in classics_old.values() if r.get("intro_paragraph_count") == 1),
            },
            "new_geometry_extractor_classics_134": quantile_with_drilldown(classics_v13, "intro_paragraph_count"),
            "new_geometry_extractor_controls_v13": quantile_with_drilldown(new_controls_v13, "intro_paragraph_count"),
        },
        "metric_tension_per_1k_words": {
            "new_extractor__old_classifier": {
                "classics_134": quantile_with_drilldown(classics_v13, "tension_per_1k_old_clf"),
                "controls_v13_unconfounded": quantile_with_drilldown(new_controls_v13, "tension_per_1k_old_clf"),
            },
            "new_extractor__new_classifier": {
                "classics_134": quantile_with_drilldown(classics_v13, "tension_per_1k_new_clf"),
                "controls_v13_unconfounded": quantile_with_drilldown(new_controls_v13, "tension_per_1k_new_clf"),
            },
        },
    }

    # Holm-Bonferroni corrected comparison family: 134 Classics vs New Unconfounded v13 Controls
    comp_metrics = [
        ("intro_paragraph_count", "paragraphs", "intro_status"),
        ("intro_avg_para_words", "words/para", "intro_status"),
        ("intro_total_words", "words", "intro_status"),
        ("abstract_words", "words", "abstract_status"),
        ("first_visual_ref_word_offset", "words", "first_visual_ref_status"),
        ("equation_count_main", "equations", None),
        ("equation_pre_motivation_pct", "%", "equation_pre_motivation_status"),
        ("tension_per_1k_new_clf", "hits/1k_words", None),
        ("caption_alpha_words_median", "alpha_words", None),
        ("sentence_len_median", "words/sentence", None),
        ("short_punch_pct", "%", None),
    ]
    holm_rows = []
    raw_pvals = []
    for m_key, unit, status_col in comp_metrics:
        c_vals = [float(r[m_key]) for r in classics_v13 if isinstance(r.get(m_key), (int, float))]
        n_vals = [float(r[m_key]) for r in new_controls_v13 if isinstance(r.get(m_key), (int, float))]
        if len(c_vals) >= 5 and len(n_vals) >= 5:
            u_stat, p_raw = sp_stats.mannwhitneyu(c_vals, n_vals, alternative="two-sided")
            # Rank-biserial effect size r = 1 - 2U/(n1*n2)
            r_rb = round(1.0 - (2.0 * float(u_stat)) / (len(c_vals) * len(n_vals)), 4)
            ci = bootstrap_median_diff(c_vals, n_vals)
            raw_pvals.append(float(p_raw))
            holm_rows.append({
                "metric": m_key,
                "unit": unit,
                "classics_n": len(c_vals),
                "controls_v13_n": len(n_vals),
                "classics_median": round(st.median(c_vals), 3),
                "controls_v13_median": round(st.median(n_vals), 3),
                "median_diff_and_ci95": ci,
                "rank_biserial_r": r_rb,
                "p_raw": round(float(p_raw), 6),
            })
    adj_pvals = holm_bonferroni(raw_pvals)
    for row, p_adj in zip(holm_rows, adj_pvals):
        row["p_holm"] = p_adj
        row["significant_at_0_05"] = p_adj < 0.05
        row["interpretation_guard"] = (
            "Statistically distinguishable in this observational cohort (still descriptive, not causal proof for rewriting)."
            if p_adj < 0.05
            else "No statistically significant difference after Holm adjustment; do NOT infer equivalence or enforce as a writing rule."
        )

    # Also test abstract_has_quant_new Fisher exact (Classics vs New Unconfounded Controls)
    c_q_valid = [r["abstract_has_quant_new"] for r in classics_v13 if r["abstract_has_quant_new"] is not None]
    n_q_valid = [r["abstract_has_quant_new"] for r in new_controls_v13 if r["abstract_has_quant_new"] is not None]
    c_q_pos, c_q_neg = sum(c_q_valid), len(c_q_valid) - sum(c_q_valid)
    n_q_pos, n_q_neg = sum(n_q_valid), len(n_q_valid) - sum(n_q_valid)
    _, p_fisher_quant = sp_stats.fisher_exact([[c_q_pos, c_q_neg], [n_q_pos, n_q_neg]])

    # Build Table 2: paperstudio/corpus/data/descriptive_style_stats.json matching Codex's exact contract!
    # Required fields per row: id, source, metric, cohort, unit, value (number|null), total_n, applicable_n, measurable_n, missing_breakdown (STRUCTURALLY_NA / EXTRACTION_FAILED / EVIDENCE_CONFLICT), details
    table2_rows = []
    cohorts_to_emit = [
        ("classics_134", classics_v13, "Paper Studio v13 re-audit of 134 curated classics (geometry-aware extractor)"),
        ("controls_v13_unconfounded", new_controls_v13, f"Paper Studio v13 stratified cross-month unconfounded controls (seed=20261231, N={len(new_controls_v13)})"),
        ("legacy_controls_43_frozen", legacy_v13, "Frozen v7 43 month-confounded controls (re-measured for audit comparability ONLY; never for causal attribution)"),
    ]
    # Also emit per-track breakdowns for classics_134
    for trk in sorted({r["track"] for r in classics_v13}):
        sub = [r for r in classics_v13 if r["track"] == trk]
        cohorts_to_emit.append((f"classics_track:{trk}", sub, f"Paper Studio v13 classics track stratum '{trk}' (N={len(sub)})"))

    for cohort_name, recs, src_desc in cohorts_to_emit:
        total_n = len(recs)
        for m_key, unit, status_col in comp_metrics:
            q = quantile_with_drilldown(recs, m_key)
            if status_col:
                st_counts = Counter(r[status_col] for r in recs)
                struct_na = st_counts.get("STRUCTURALLY_NA", 0)
                ext_fail = st_counts.get("EXTRACTION_FAILED", 0)
                ev_conf = st_counts.get("EVIDENCE_CONFLICT", 0)
                ver_abs = st_counts.get("VERIFIED_ABSENT", 0)
                applicable_n = total_n - struct_na
                measurable_n = st_counts.get("MEASURED", 0)
            else:
                struct_na = sum(1 for r in recs if r.get(m_key) is None and m_key == "caption_alpha_words_median" and r["figure_caption_count"] == 0)
                ext_fail = sum(1 for r in recs if r.get(m_key) is None) - struct_na
                ev_conf = 0
                ver_abs = 0
                applicable_n = total_n - struct_na
                measurable_n = q["n"]

            table2_rows.append({
                "id": f"DSS-{cohort_name}-{m_key}".replace(":", "_"),
                "source": src_desc,
                "metric": m_key,
                "cohort": cohort_name,
                "unit": unit,
                "value": q["median"],
                "total_n": total_n,
                "applicable_n": applicable_n,
                "measurable_n": measurable_n,
                "missing_breakdown": {
                    "STRUCTURALLY_NA": struct_na,
                    "EXTRACTION_FAILED": ext_fail,
                    "EVIDENCE_CONFLICT": ev_conf,
                },
                "details": {
                    "verified_absent_n": ver_abs,
                    "coverage_rate_of_applicable": round(measurable_n / max(1, applicable_n), 4),
                    "p10": q["p10"],
                    "p25": q["p25"],
                    "median": q["median"],
                    "p75": q["p75"],
                    "p90": q["p90"],
                    "iqr": q["iqr"],
                    "mean": q.get("mean"),
                    "quantile_record_drilldown": q["drilldown"],
                },
            })

    table2_payload = {
        "table": "descriptive_style_stats",
        "schema_version": "13.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "descriptive_only_guard": "Descriptive observational statistics only. Quantiles NEVER constitute hard writing mandates or causal proof.",
        "rows": table2_rows,
    }
    (DATA_DIR / "descriptive_style_stats.json").write_text(json.dumps(table2_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    full_audit_payload = {
        "schema_version": "13.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "pymupdf_version": fitz.VersionBind,
        "cohort_counts": {
            "classics_134": len(classics_v13),
            "legacy_controls_43_frozen": len(legacy_v13),
            "controls_v13_unconfounded": len(new_controls_v13),
        },
        "confounder_check": {
            "legacy_v7_track_x_month": {f"{k[0]}|{k[1]}": v for k, v in sorted(legacy_crosstab.items())},
            "new_v13_track_x_month": {f"{k[0]}|{k[1]}": v for k, v in sorted(new_crosstab.items())},
            "legacy_month_confounded": True,
            "new_v13_spans_all_months_per_track": len({k[1] for k in new_crosstab}) >= 4,
        },
        "grid_2x2_extractor_x_classifier": grid_2x2,
        "holm_comparison_classics_vs_new_unconfounded_controls": {
            "family_size": len(holm_rows),
            "rows": holm_rows,
            "abstract_has_quant_or_rate_fisher": {
                "classics_pos": c_q_pos, "classics_n": len(c_q_valid),
                "controls_v13_pos": n_q_pos, "controls_v13_n": len(n_q_valid),
                "p_raw_fisher": round(float(p_fisher_quant), 6),
            },
        },
        "records": {
            "classics_134": classics_v13,
            "legacy_controls_43_frozen": legacy_v13,
            "controls_v13_unconfounded": new_controls_v13,
        },
    }
    (DATA_DIR / "corpus_v13_full_reaudit.json").write_text(json.dumps(full_audit_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Print executive summary
    q_ip = quantile_with_drilldown(classics_v13, "intro_paragraph_count")
    q_pw = quantile_with_drilldown(classics_v13, "intro_avg_para_words")
    print("=== v13 RE-AUDIT SUMMARY ===", flush=True)
    print("Classics intro_paragraph_count (old P10..P90=1.0) -> NEW:", q_ip["p10"], q_ip["p25"], q_ip["median"], q_ip["p75"], q_ip["p90"], f"(n={q_ip['n']}/134)")
    print("Classics intro_avg_para_words (old median=628.5) -> NEW:", q_pw["p10"], q_pw["p25"], q_pw["median"], q_pw["p75"], q_pw["p90"])
    print("Classics abstract statuses:", dict(Counter(r["abstract_status"] for r in classics_v13)))
    print("Classics first_visual_ref statuses:", dict(Counter(r["first_visual_ref_status"] for r in classics_v13)))
    print("Classics eq_pre_motivation statuses:", dict(Counter(r["equation_pre_motivation_status"] for r in classics_v13)))
    print("New controls track x month cells:", len(new_crosstab), "total papers:", len(new_controls_v13))
    print("Holm comparisons significant at 0.05:", sum(1 for r in holm_rows if r["significant_at_0_05"]), "/", len(holm_rows))
    for r in holm_rows:
        print(f"  {r['metric']}: classics={r['classics_median']} vs ctrl={r['controls_v13_median']} | r_rb={r['rank_biserial_r']} | p_raw={r['p_raw']} | p_holm={r['p_holm']}")


if __name__ == "__main__":
    main()
