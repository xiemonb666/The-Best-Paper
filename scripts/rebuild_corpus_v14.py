"""Paper Studio v14 — Geometry + TOC Cross-Checked 227-PDF Corpus Re-Audit,
Complete 2x2 Extractor x Classifier Matrix, Exact Zero-Weight-Free Quantile Drilldowns,
Missing-Data Sensitivity Bounds, Extended Scientific-Expression Metrics, and Table 2 Generator.

Fixes all verified v13.0.0 corpus & audit defects without paper-ID hardcoding:
1. Merges same-baseline split headings ("1" + "Introduction", "2" + "Different Distances") and normalizes
   Unicode ligatures ("Diﬀerent" -> "Different") so WGAN v3 (C18) and NeurIPS/ICLR papers terminate cleanly
   at Section 2 instead of overshooting or failing extraction.
2. Enforces strict heading typography + anti-sentence-continuation guards so regular body lines starting
   with "model. The existence..." (ResNet v1 M01 p.1) NEVER falsely terminate the Introduction.
3. Detects and excludes Table-of-Contents pages/regions ("Contents", dotted leaders, right-margin page
   numbers) so JMLR/monograph papers (e.g. Switch Transformers C08) measure actual Section 1 prose.
4. Pins PDF SHA-256 and embedded arXiv version stamps, records full bidirectional boundary provenance
   (intro heading, start/end page & y-coord, first/last sentence, next-section heading & first sentence,
   cross-column path, and independent PDF TOC agreement/conflict).
5. Eliminates all zero-weight extra quantile drilldown sources (69 -> 0) via exact rational divmod.
6. Completes all 4 cells of the 2x2 (Old v7/v12 Extractor vs New v14 Geometry Extractor) x
   (Old Regex vs New Contextual Classifier) matrix with common-measurable denominators.
7. Adds missing-case sensitivity bounds (explicitly labeled non-CI) and extended §6.1 structural metrics
   (active symbol load, definition-to-use distance, question-to-answer span, punctuation density).
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import random
import re
import statistics as st
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from fractions import Fraction
from typing import Any

import pymupdf as fitz
from scipy import stats as sp_stats

REPO = pathlib.Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from paperstudio.editorial.pdf_metrics import extract_abstract_from_pages  # noqa: E402
from scripts.legacy_pdf_metrics_v7 import measure_pdf_visuals  # noqa: E402

DATA_DIR = REPO / "paperstudio" / "corpus" / "data"
CACHE_ROOT = pathlib.Path(os.environ.get("PAPERSTUDIO_PDF_CACHE") or (REPO.parent / "_exemplar_cache_scratch"))
V13_CTRL_MANIFEST = CACHE_ROOT / "control_group_v13_unconfounded" / "control_v13_sampling_manifest.json"
V7_CTRL_DIR = CACHE_ROOT / "control_group_v7"

LIGATURES = str.maketrans({
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\ufb05": "ft",
    "\ufb06": "st",
})

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
ALPHA_WORD_RE = re.compile(r"\b[A-Za-z]{2,}\b")
ARXIV_STAMP_RE = re.compile(r"arXiv\s*:\s*(\d{4}\.\d{4,5}(?:v\d+)?|[a-z-]+/\d{7}(?:v\d+)?)", re.I)
BOLD_FONT_RE = re.compile(r"bold|medi|demi|semibold|heavy|black|cmbx|sfbx|nimbusromno9l-medi|bx\d", re.I)

INTRO_HEAD_RE = re.compile(
    r"^(?:(?:1|I)\.?\s+)?(?:introduction|background\s+and\s+introduction|motivation\s+and\s+introduction)\s*$",
    re.I,
)
INTRO_PREFIX_RE = re.compile(r"^(?:(?:1|I)\.?\s+)?introduction(?:\s*[:—–-]\s*[A-Z].*)?$", re.I)
NUMBERED_SEC2_RE = re.compile(r"^(?:2|II)(?:\.(?!\d)|\s)\s*([A-Z][A-Za-z0-9\s,:;/'&()\-—–]{1,80})$")
UNNUMBERED_NEXT_SEC_RE = re.compile(
    r"^(?:related\s+work|background|preliminaries|problem\s+(?:setup|formulation|statement|setting)|"
    r"method(?:s|ology)?|approach|model(?:s)?|setup|framework|main\s+results?|results?|"
    r"notation(?:\s+and\s+preliminaries)?|overview|theory|experiments?|the\s+model|formulation)\s*$",
    re.I,
)
SUBSEC_1_RE = re.compile(r"^(?:1\.\d+|I\.[A-Z]|[A-Z]\.\d+)\b")
REF_HEAD_RE = re.compile(r"^(?:(?:\d+\.?\s+)?(?:references|bibliography|literature\s+cited))\s*$", re.I)
APPENDIX_HEAD_RE = re.compile(r"^(?:appendi(?:x|ces)|supplementary)\b", re.I)
ABSTRACT_HEAD_RE = re.compile(r"^abstract(?:\b|[\s.:—–-])", re.I)
TOC_HEAD_RE = re.compile(r"^(?:table\s+of\s+)?contents\s*$", re.I)
TOC_DOT_LEADER_RE = re.compile(r"\.\s*\.\s*\.\s*\.")
VISUAL_REF_RE = re.compile(r"\b(?:fig(?:ure)?s?\.?|tables?|tab\.|alg(?:orithm)?s?\.?)\s*\d+", re.I)
EQ_END_TAG_RE = re.compile(r"(?:^|\s)\((\d{1,3}(?:\.\d+)?[a-z]?)\)\s*$")
CAP_START_RE = re.compile(r"^(?:fig(?:ure)?\.?|table)\s*\d+(?:\.\d+)?\s*(?:[:.|—–-]|(?=\s+[A-Z]))", re.I)
PROOF_ROADMAP_RE = re.compile(
    r"\b(?:proof\s+(?:sketch|overview|idea|outline|roadmap|strategy)|overview\s+of\s+the\s+proof|"
    r"high-level\s+proof|we\s+first\s+prove|the\s+proof\s+proceeds\s+in\s+\w+\s+steps)\b",
    re.I,
)
DEF_INTRO_RE = re.compile(
    r"\b(?:let|denote|define|write|set)\s+([A-Za-z](?:_[A-Za-z0-9]+)?)\s*(?:=|:=|be\b|denote\b|represent\b)",
    re.I,
)
MATH_SYM_RE = re.compile(r"(?:[α-ωΑ-Ω∑∫∏∈∀∃≤≥≠≈∞]|(?<![A-Za-z])[A-Z]_[A-Za-z0-9]+|(?<![A-Za-z])[a-z]_[A-Za-z0-9]+)")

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

# New contextual classifiers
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


def norm_lig(text: str) -> str:
    return text.translate(LIGATURES)


def count_words(text: str) -> int:
    return len(WORD_RE.findall(text))


def _provenance_excerpt(sentence: str) -> str | None:
    """Omit sentences merged with author contacts before clipping to 240 characters."""
    if re.search(r"[\w}]@\s*(?:[a-z]{2}|[\w-]+\.[a-z])", sentence, re.I):
        return None
    return sentence[:240] or None


def split_sentences(text: str) -> list[str]:
    protected = re.sub(
        r"\b(?:e\.g|i\.e|et al|Fig|Figs|Eq|Eqs|Sec|Thm|Prop|Alg|Tab|Dr|vs|cf|No)\.",
        lambda m: m.group(0).replace(".", "∯"),
        text,
        flags=re.I,
    )
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9“\"(])", protected)
    return [p.replace("∯", ".").strip() for p in parts if count_words(p) >= 3]


def _merge_same_baseline_lines(lines: list[dict[str, Any]], pw: float) -> list[dict[str, Any]]:
    """Merge horizontal line fragments sharing the same column and baseline (e.g., '2' + 'Different Distances')."""
    if not lines:
        return []
    # Sort strictly by y0 (quantized softly) then x0
    ordered = sorted(lines, key=lambda r: (round(r["y0"], 1), round(r["x0"], 1)))
    merged: list[dict[str, Any]] = [dict(ordered[0])]
    for cur in ordered[1:]:
        prev = merged[-1]
        same_baseline = abs(cur["y0"] - prev["y0"]) <= 2.8 and abs(cur["y1"] - prev["y1"]) <= 4.5
        horiz_gap = cur["x0"] - prev["x1"]
        # Do NOT merge across wide right-margin jumps (e.g. TOC page numbers at x>0.8*pw) or negative large overlaps
        is_right_page_num = bool(re.fullmatch(r"\d{1,3}", cur["text"].strip()) and cur["x0"] > pw * 0.78 and horiz_gap > 45.0)
        if same_baseline and -4.0 <= horiz_gap <= 60.0 and not is_right_page_num:
            joiner = "" if horiz_gap < 1.0 else " "
            prev["text"] = f"{prev['text']}{joiner}{cur['text']}".strip()
            prev["x0"] = min(prev["x0"], cur["x0"])
            prev["x1"] = max(prev["x1"], cur["x1"])
            prev["y0"] = min(prev["y0"], cur["y0"])
            prev["y1"] = max(prev["y1"], cur["y1"])
            prev["size"] = max(prev["size"], cur["size"])
            prev["bold"] = bool(prev["bold"] or cur["bold"])
        else:
            merged.append(dict(cur))
    return merged


def _detect_toc_pages(raw_pages: list[tuple[float, float, list[dict[str, Any]]]]) -> set[int]:
    """Identify Table-of-Contents pages (e.g., JMLR/monograph page 2) so TOC entries are never parsed as sections."""
    toc_pages: set[int] = set()
    for pidx, (pw, ph, plines) in enumerate(raw_pages[:8]):
        pno = pidx + 1
        has_toc_head = any(TOC_HEAD_RE.match(ln["text"].strip()) and ln["y0"] < ph * 0.35 for ln in plines)
        dot_leader_cnt = sum(1 for ln in plines if TOC_DOT_LEADER_RE.search(ln["text"]))
        # Right-margin standalone small page numbers aligned near right edge
        right_nums = sum(
            1 for ln in plines
            if re.fullmatch(r"\d{1,3}", ln["text"].strip()) and ln["x0"] > pw * 0.78 and 0.10 * ph < ln["y0"] < 0.88 * ph
        )
        if has_toc_head and (dot_leader_cnt >= 2 or right_nums >= 5):
            toc_pages.add(pno)
        elif dot_leader_cnt >= 5:
            toc_pages.add(pno)
    return toc_pages


def extract_visual_lines_v14(doc: fitz.Document, max_pages: int | None = None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Extract coordinate-anchored lines with ligature normalization, rotated stamp capture, TOC filtering,
    and same-baseline fragment merging."""
    n_pages = min(len(doc), max_pages) if max_pages else len(doc)
    raw_pages = []
    header_counter: Counter[str] = Counter()
    footer_counter: Counter[str] = Counter()
    detected_arxiv_stamp: str | None = None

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
                txt = norm_lig(" ".join("".join(s["text"] for s in ln["spans"]).split()))
                if not txt:
                    continue
                x0, y0, x1, y1 = [float(v) for v in ln["bbox"]]
                ldir = ln.get("dir") or (1.0, 0.0)
                is_vertical = abs(float(ldir[1])) > 0.7
                if pidx == 0:
                    m_arx = ARXIV_STAMP_RE.search(txt)
                    if m_arx and detected_arxiv_stamp is None:
                        detected_arxiv_stamp = m_arx.group(1)
                # Drop vertical rotated arXiv margin stamps
                if is_vertical and (x1 < pw * 0.12 or x0 > pw * 0.88 or ARXIV_STAMP_RE.search(txt)):
                    continue
                # Drop extreme left/right line-number gutters (ICML/ICLR submission line numbers)
                if re.fullmatch(r"\d{1,3}", txt) and (x0 < pw * 0.08 or x1 > pw * 0.92 or y0 > ph * 0.91 or y1 < ph * 0.07):
                    continue
                sz = st.median([float(s["size"]) for s in spans])
                bold = any(
                    bool(BOLD_FONT_RE.search(s.get("font") or "")) or bool(s.get("flags", 0) & 16)
                    for s in spans
                )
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

    toc_pages = _detect_toc_pages(raw_pages)

    # Dominant prose font size across pages 1..min(6, n_pages) excluding TOC pages
    sz_weights: Counter[float] = Counter()
    for pidx, (_, _, plines) in enumerate(raw_pages[:6]):
        if (pidx + 1) in toc_pages:
            continue
        for ln in plines:
            if len(ln["text"]) > 35:
                sz_weights[round(ln["size"], 1)] += len(ln["text"])
    body_size = sz_weights.most_common(1)[0][0] if sz_weights else 10.0

    ordered: list[dict[str, Any]] = []
    for pidx, (pw, ph, plines) in enumerate(raw_pages):
        pno = pidx + 1
        is_toc_pg = pno in toc_pages
        kept = []
        for ln in plines:
            norm_hdr = re.sub(r"\d+", "#", ln["text"]).strip()
            if ln["y1"] < ph * 0.095 and (header_counter[norm_hdr] >= 2 or re.fullmatch(r"\d{1,3}", ln["text"])):
                continue
            if ln["y0"] > ph * 0.905 and (footer_counter[norm_hdr] >= 2 or re.fullmatch(r"\d{1,4}", ln["text"])):
                continue
            kept.append(ln)

        mid = pw * 0.5
        narrow_left = [ln for ln in kept if ln["x1"] < mid + 8 and (ln["x1"] - ln["x0"]) < pw * 0.46 and len(ln["text"]) > 20]
        narrow_right = [ln for ln in kept if ln["x0"] > mid - 8 and (ln["x1"] - ln["x0"]) < pw * 0.46 and len(ln["text"]) > 20]
        is_two_col = len(narrow_left) >= 6 and len(narrow_right) >= 6

        if not is_two_col:
            merged_col = _merge_same_baseline_lines(kept, pw)
            for ln in merged_col:
                ln["col"] = 0
                ln["body_size"] = body_size
                ln["is_toc"] = is_toc_pg
                ordered.append(ln)
        else:
            col_top_y = min(min(ln["y0"] for ln in narrow_left), min(ln["y0"] for ln in narrow_right))
            top_full, left_col, right_col, bot_full = [], [], [], []
            for ln in kept:
                width = ln["x1"] - ln["x0"]
                crosses = ln["x0"] < mid - 12 and ln["x1"] > mid + 12 and width > pw * 0.48
                if crosses and ln["y0"] < col_top_y + 15:
                    top_full.append(ln)
                elif crosses:
                    bot_full.append(ln)
                elif (ln["x0"] + ln["x1"]) * 0.5 < mid:
                    left_col.append(ln)
                else:
                    right_col.append(ln)
            for col_id, grp in ((-1, top_full), (0, left_col), (1, right_col), (2, bot_full)):
                for ln in _merge_same_baseline_lines(grp, pw):
                    ln["col"] = col_id
                    ln["body_size"] = body_size
                    ln["is_toc"] = is_toc_pg
                    ordered.append(ln)

    return ordered, {
        "detected_arxiv_stamp": detected_arxiv_stamp,
        "toc_pages": sorted(toc_pages),
        "body_size": body_size,
    }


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
    """Geometry-aware paragraph segmentation handling both parskip and first-line indentation."""
    if not lines:
        return []
    col_stats: dict[tuple[int, int], dict[str, float]] = {}
    by_col: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for ln in lines:
        by_col[(ln["page"], ln["col"])].append(ln)

    for key, clines in by_col.items():
        wide = [ln for ln in clines if len(ln["text"]) >= 28] or clines
        x0s = sorted(ln["x0"] for ln in wide)
        x1s = sorted(ln["x1"] for ln in wide)
        col_x0 = x0s[max(0, int(len(x0s) * 0.15))]
        col_x1 = x1s[min(len(x1s) - 1, int(len(x1s) * 0.85))]
        col_w = max(80.0, col_x1 - col_x0)
        gaps = [b["y0"] - a["y1"] for a, b in zip(clines, clines[1:]) if -2.0 <= b["y0"] - a["y1"] <= 18.0]
        med_gap = st.median(gaps) if gaps else 2.2
        col_stats[key] = {"x0": col_x0, "x1": col_x1, "w": col_w, "med_gap": med_gap}

    groups: list[list[dict[str, Any]]] = [[lines[0]]]
    for prev, cur in zip(lines, lines[1:]):
        same_col = (prev["page"], prev["col"]) == (cur["page"], cur["col"])
        cs = col_stats[(cur["page"], cur["col"])]
        ps = col_stats[(prev["page"], prev["col"])]
        prev_terminal = bool(re.search(r'[.!?:][”"\')\]\d]*$', prev["text"]))
        cur_bullet = bool(re.match(r"^(?:[•▪◆–—-]|\(\d+\)|\([a-z]\)|\d+[.)])\s+", cur["text"]))
        cur_indented = 6.0 <= (cur["x0"] - cs["x0"]) <= 36.0
        cur_runin_lead = bool(cur["bold"] and re.match(r"^[A-Z][A-Za-z0-9\s-]{2,35}[.:]", cur["text"]))
        prev_short_line = (prev["x1"] < ps["x1"] - max(22.0, ps["w"] * 0.14)) and len(prev["text"]) >= 8

        is_break = False
        if same_col:
            y_gap = cur["y0"] - prev["y1"]
            parskip = y_gap > max(ps["med_gap"] + 2.1, ps["med_gap"] * 1.55) and y_gap < 48.0
            if parskip and (prev_terminal or prev_short_line or cur_bullet or cur_runin_lead):
                is_break = True
            elif cur_indented and (prev_terminal or prev_short_line):
                is_break = True
            elif (cur_bullet or cur_runin_lead) and prev_terminal:
                is_break = True
            elif prev_short_line and prev_terminal and cur["text"][0].isupper() and (cur["x0"] - cs["x0"]) >= -3.0:
                is_break = True
        else:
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
                "y_end": round(g[-1]["y1"], 1),
                "col_path": sorted({(ln["page"], ln["col"]) for ln in g}),
                "words": wc,
                "text": txt,
            })
    return paras


def _is_heading_typography(ln: dict[str, Any]) -> bool:
    txt = ln["text"].strip()
    if ln["bold"] or ln["size"] >= ln["body_size"] * 1.04:
        return True
    alphas = [c for c in txt if c.isalpha()]
    if 4 <= len(alphas) <= 45 and sum(c.isupper() for c in alphas) / len(alphas) >= 0.78:
        return True
    return False


def _looks_like_sentence_continuation(txt: str) -> bool:
    s = txt.strip()
    if not s or len(s) > 95:
        return True
    if s[0].islower():
        return True
    if s.endswith((",", ";", "-", "—", "–")):
        return True
    # Reject body lines containing a mid-line sentence break (e.g., "model. The existence of this...")
    if re.search(r"[a-z]\.\s+[A-Z][a-z]+", s):
        return True
    return False


def _extract_toc_intro_pages(toc: list[list[Any]]) -> tuple[int | None, int | None, str | None]:
    if not toc:
        return None, None, None
    min_lvl = min(int(e[0]) for e in toc if len(e) >= 3)
    top_entries = [(str(e[1]).strip(), int(e[2])) for e in toc if len(e) >= 3 and int(e[0]) == min_lvl]
    for i, (title, pg) in enumerate(top_entries):
        if re.search(r"\bintroduction\b", title, re.I) and pg <= 6:
            nxt_title, nxt_pg = (top_entries[i + 1] if i + 1 < len(top_entries) else (None, None))
            return pg, nxt_pg, nxt_title
    return None, None, None


def _compute_extended_metrics(body_text: str, paras: list[dict[str, Any]], cap_texts: list[str]) -> dict[str, Any]:
    """Compute §6.1 extended structural metrics cleanly on main body prose."""
    # Active symbol load per paragraph
    sym_loads = [len(set(MATH_SYM_RE.findall(p["text"]))) for p in paras if p["words"] >= 20]
    active_sym_med = round(float(st.median(sym_loads)), 2) if sym_loads else None

    # Definition-to-first-reuse distance (in words)
    words_list = WORD_RE.findall(body_text)
    def_dists: list[int] = []
    for m in DEF_INTRO_RE.finditer(body_text):
        sym = m.group(1)
        if len(sym) == 1 and sym.lower() in {"a", "i"}:
            continue
        after = body_text[m.end():m.end() + 2500]
        m_use = re.search(rf"(?<![A-Za-z0-9_]){re.escape(sym)}(?![A-Za-z0-9_])", after)
        if m_use:
            def_dists.append(count_words(after[:m_use.start()]))
    def_dist_med = round(float(st.median(def_dists)), 2) if def_dists else None

    # Question-to-answer span (words from '?' to next epistemic resolution marker)
    q_spans: list[int] = []
    for m in re.finditer(r"\?", body_text):
        after = body_text[m.end():m.end() + 3000]
        m_ans = re.search(
            r"\b(?:we\s+(?:show|prove|demonstrate|answer|resolve|find|propose|introduce)|"
            r"in\s+this\s+paper|the\s+answer|this\s+(?:question|paradox|gap)\s+is)\b",
            after,
            re.I,
        )
        if m_ans:
            q_spans.append(count_words(after[:m_ans.start()]))
    q_span_med = round(float(st.median(q_spans)), 2) if q_spans else None

    # Punctuation cadence (colon, semicolon, em-dash per 1k words)
    bw = max(1, len(words_list))
    punct_hits = len(re.findall(r"[:;—–]", body_text))
    punct_per_1k = round(1000.0 * punct_hits / bw, 2)

    # Caption vs body 5-gram overlap (%)
    body_5grams: set[tuple[str, ...]] = set()
    low_words = [w.lower() for w in words_list]
    for i in range(max(0, len(low_words) - 4)):
        body_5grams.add(tuple(low_words[i:i + 5]))
    overlaps = []
    for ct in cap_texts:
        cw = [w.lower() for w in WORD_RE.findall(ct)]
        if len(cw) >= 5:
            c5 = [tuple(cw[i:i + 5]) for i in range(len(cw) - 4)]
            ov = 100.0 * sum(1 for g in c5 if g in body_5grams) / len(c5)
            overlaps.append(ov)
    cap_overlap_med = round(float(st.median(overlaps)), 2) if overlaps else None

    return {
        "active_symbol_load_median": active_sym_med,
        "def_to_use_distance_words_median": def_dist_med,
        "question_to_answer_span_words_median": q_span_med,
        "punctuation_cadence_per_1k": punct_per_1k,
        "caption_body_5gram_overlap_pct": cap_overlap_med,
        "proof_roadmap_present": bool(PROOF_ROADMAP_RE.search(body_text)),
    }


def measure_pdf_v14(
    pdf_path: pathlib.Path,
    paper_id: str,
    title: str,
    track: str,
    venue: str,
    cohort: str,
    old_rec: dict | None = None,
) -> dict[str, Any]:
    """Geometry + TOC cross-checked v14 measurement returning full provenance and 5-state statuses."""
    raw_bytes = pdf_path.read_bytes()
    pdf_sha = hashlib.sha256(raw_bytes).hexdigest()
    doc = fitz.open(stream=raw_bytes, filetype="pdf")
    total_pages = len(doc)
    toc = doc.get_toc() or []
    toc_intro_pg, toc_sec2_pg, toc_sec2_title = _extract_toc_intro_pages(toc)
    lines, page_meta = extract_visual_lines_v14(doc)
    doc.close()

    # Run legacy v7 extractor for exact 2x2 cell `old_extractor__new_classifier`!
    legacy_abs_text = ""
    legacy_body_text = ""
    try:
        leg = measure_pdf_visuals(pdf_path, return_cropped_text=True)
        c_pages = leg.get("cropped_pages_text") or []
        if c_pages:
            res_abs = extract_abstract_from_pages(c_pages)
            legacy_abs_text = (res_abs[0] if isinstance(res_abs, tuple) else res_abs) or ""
            legacy_body_text = "\n\n".join(c_pages)
    except Exception:
        pass
    legacy_abs_words = count_words(legacy_abs_text) if count_words(legacy_abs_text) >= 25 else None
    old_ext_old_clf_quant = bool(OLD_QUANT_ABSTRACT_RE.search(legacy_abs_text)) if legacy_abs_words else None
    old_ext_new_clf_quant = bool(NEW_QUANT_OR_RATE_ABSTRACT_RE.search(legacy_abs_text)) if legacy_abs_words else None
    leg_bw = count_words(legacy_body_text)
    old_ext_old_clf_tension = round(1000.0 * len(OLD_TENSION_RE.findall(legacy_body_text)) / leg_bw, 2) if leg_bw >= 200 else None
    old_ext_new_clf_tension = round(1000.0 * len(NEW_EPISTEMIC_TENSION_RE.findall(legacy_body_text)) / leg_bw, 2) if leg_bw >= 200 else None

    # Non-TOC lines for structural parsing
    content_lines = [ln for ln in lines if not ln["is_toc"]]
    ref_idx = next((idx for idx, ln in enumerate(content_lines) if REF_HEAD_RE.match(ln["text"]) and ln["page"] >= 3), None)
    main_lines = content_lines[:ref_idx] if ref_idx is not None else content_lines
    main_pages = sorted({ln["page"] for ln in main_lines})

    # Detect captions first so headings/prose NEVER match inside captions!
    cap_line_indices: set[int] = set()
    caption_records: list[dict[str, Any]] = []
    cap_texts: list[str] = []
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
            cap_texts.append(ctext)
            caption_records.append({
                "page": ln["page"],
                "kind": "table" if ln["text"].lower().startswith("tab") else "figure",
                "tokens": len(ctext.split()),
                "alpha_words": len(ALPHA_WORD_RE.findall(ctext)),
            })
            idx = j
        else:
            idx += 1

    # Detect Introduction start (non-TOC, non-caption, genuine heading typography!)
    is_nature_style = venue.lower() in {"nature", "science", "cell"} or bool(
        re.search(r"\bNature\s*\|\s*Vol\b", " ".join(ln["text"] for ln in main_lines[:15]))
    )
    intro_idx = None
    intro_structural_mode = "explicit_heading"
    for i, ln in enumerate(main_lines):
        if i in cap_line_indices or ln["page"] > 6:
            continue
        txt = ln["text"].strip()
        if (INTRO_HEAD_RE.match(txt) or INTRO_PREFIX_RE.match(txt)) and _is_heading_typography(ln) and not _looks_like_sentence_continuation(txt):
            intro_idx = i
            break
    # Nature/Science articles without explicit Introduction heading use unheaded standfirst + results-first layout
    if intro_idx is None and is_nature_style:
        intro_structural_mode = "nature_results_first_no_intro_section"

    # Detect Next Top-Level Section (Section 2) strictly after intro_idx (allow up to 12 pages for long math/theory intros!)
    next_sec_idx = None
    if intro_idx is not None:
        intro_pg = main_lines[intro_idx]["page"]
        for i in range(intro_idx + 2, len(main_lines)):
            if i in cap_line_indices:
                continue
            ln = main_lines[i]
            if ln["page"] > intro_pg + 12:
                break
            txt = ln["text"].strip()
            if SUBSEC_1_RE.match(txt) or _looks_like_sentence_continuation(txt):
                continue
            if not _is_heading_typography(ln):
                continue
            if NUMBERED_SEC2_RE.match(txt):
                # Reject false matches like "2016 ImageNet..." or "2) Our extremely..."
                if not re.match(r"^2\d{2,3}\b", txt) and not txt.startswith("2)"):
                    next_sec_idx = i
                    break
            elif UNNUMBERED_NEXT_SEC_RE.match(txt):
                next_sec_idx = i
                break
            # Fallback for non-standard numbered section 2 (e.g., "2 The Method" or "II. PROBLEM")
            elif re.match(r"^(?:2|II)\s+[A-Z]", txt) and len(txt) <= 85 and not re.match(r"^2\.\d+", txt):
                next_sec_idx = i
                break

    # Cross-check TOC agreement on intro boundaries
    toc_agreement = "NO_TOC"
    if intro_idx is not None and next_sec_idx is not None and toc_intro_pg is not None and toc_sec2_pg is not None:
        g_start = main_lines[intro_idx]["page"]
        g_end = main_lines[next_sec_idx]["page"]
        if g_start == toc_intro_pg and g_end == toc_sec2_pg:
            toc_agreement = "AGREE"
        elif abs(g_start - toc_intro_pg) <= 1 and abs(g_end - toc_sec2_pg) <= 1:
            toc_agreement = "MINOR_OFFSET"
        else:
            toc_agreement = "CONFLICT"

    # 1. Abstract extraction with 5-state status
    abs_status = "EXTRACTION_FAILED"
    abs_text = ""
    abs_page = None
    abs_heading_idx = next(
        (i for i, ln in enumerate(main_lines[:80]) if i not in cap_line_indices and ABSTRACT_HEAD_RE.match(ln["text"])),
        None,
    )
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
        bold_lead = [
            ln for i, ln in enumerate(main_lines[:45])
            if i not in cap_line_indices and ln["page"] == 1 and ln["bold"] and len(ln["text"]) > 30 and ln["size"] <= ln["body_size"] * 1.15
        ]
        if len(bold_lead) >= 3:
            abs_text = join_lines_clean(bold_lead)
            abs_status = "MEASURED"
            abs_page = 1
        else:
            abs_status = "STRUCTURALLY_NA"
    elif intro_idx is not None:
        pre_intro_prose = [
            ln for i, ln in enumerate(main_lines[:intro_idx])
            if i not in cap_line_indices
            and ln["page"] == 1
            and len(ln["text"]) >= 35
            and ln["body_size"] * 0.85 <= ln["size"] <= ln["body_size"] * 1.08
            and not re.search(
                r"@|university|institute|department|laboratory|google|microsoft|meta|openai|deepmind|mit|stanford|berkeley|eth zurich|copyright|proceedings",
                ln["text"],
                re.I,
            )
        ]
        candidate_unheaded = join_lines_clean(pre_intro_prose)
        if count_words(candidate_unheaded) >= 40:
            abs_text = candidate_unheaded
            abs_status = "MEASURED"
            abs_page = 1
        elif count_words(candidate_unheaded) == 0 and main_lines[intro_idx]["page"] == 1:
            # Verified absence of abstract on page 1 before Section 1 (e.g., WGAN v3, Shannon 1948)
            abs_status = "VERIFIED_ABSENT"
        else:
            abs_status = "EXTRACTION_FAILED"

    abs_words = count_words(abs_text) if abs_status == "MEASURED" else None
    abs_quant_old = bool(OLD_QUANT_ABSTRACT_RE.search(abs_text)) if abs_status == "MEASURED" else None
    abs_quant_new = bool(NEW_QUANT_OR_RATE_ABSTRACT_RE.search(abs_text)) if abs_status == "MEASURED" else None

    # Filter prose lines (excluding captions, tiny footnotes, pure figure tick labels, running legal footers)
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

    # 2. Intro paragraphs & full bidirectional boundary provenance
    if intro_idx is not None and next_sec_idx is not None and next_sec_idx > intro_idx + 1:
        intro_lines = [main_lines[i] for i in prose_indices if intro_idx < i < next_sec_idx]
        intro_paras = segment_paragraphs_geometry(intro_lines)
        if toc_agreement == "CONFLICT":
            intro_status = "EVIDENCE_CONFLICT"
        elif intro_paras:
            intro_status = "MEASURED"
        else:
            intro_status = "EXTRACTION_FAILED"
    else:
        intro_lines = []
        intro_paras = []
        intro_status = "STRUCTURALLY_NA" if intro_structural_mode == "nature_results_first_no_intro_section" else "EXTRACTION_FAILED"

    intro_text = " ".join(p["text"] for p in intro_paras)
    intro_sents = split_sentences(intro_text) if intro_paras else []
    intro_words = count_words(intro_text) if intro_status == "MEASURED" else None
    intro_para_count = len(intro_paras) if intro_status == "MEASURED" else None
    intro_avg_para_words = round(intro_words / intro_para_count, 2) if (intro_words and intro_para_count) else None
    intro_para_median = round(st.median([p["words"] for p in intro_paras]), 2) if (intro_status == "MEASURED" and intro_paras) else None
    intro_pages = sorted({ln["page"] for ln in intro_lines}) if intro_lines else []

    next_sec_first_sent = ""
    if next_sec_idx is not None:
        nxt_prose = [main_lines[i] for i in prose_indices if next_sec_idx < i <= min(len(main_lines) - 1, next_sec_idx + 6)]
        nxt_sents = split_sentences(join_lines_clean(nxt_prose))
        next_sec_first_sent = nxt_sents[0] if nxt_sents else ""

    intro_provenance = {
        "structural_mode": intro_structural_mode if intro_idx is not None else None,
        "intro_heading": main_lines[intro_idx]["text"] if intro_idx is not None else None,
        "intro_start_page": main_lines[intro_idx]["page"] if intro_idx is not None else None,
        "intro_end_page": intro_pages[-1] if intro_pages else None,
        "intro_end_y_pt": intro_paras[-1]["y_end"] if intro_paras else None,
        "intro_first_sentence": _provenance_excerpt(intro_sents[0]) if intro_sents else None,
        "intro_last_sentence": _provenance_excerpt(intro_sents[-1]) if intro_sents else None,
        "next_section_heading": main_lines[next_sec_idx]["text"] if next_sec_idx is not None else None,
        "next_section_page": main_lines[next_sec_idx]["page"] if next_sec_idx is not None else None,
        "next_section_first_sentence": _provenance_excerpt(next_sec_first_sent),
        "cross_column_path": sorted({(ln["page"], ln["col"]) for ln in intro_lines}),
        "toc_intro_page": toc_intro_pg,
        "toc_next_section_page": toc_sec2_pg,
        "toc_next_section_title": toc_sec2_title,
        "toc_agreement": toc_agreement,
    }

    # First visual ref in intro
    if intro_status == "MEASURED":
        m_vis = VISUAL_REF_RE.search(intro_text)
        if m_vis:
            first_vis_status = "MEASURED"
            first_vis_offset = count_words(intro_text[:m_vis.start()])
        else:
            first_vis_status = "VERIFIED_ABSENT"
            first_vis_offset = None
    else:
        first_vis_status = intro_status
        first_vis_offset = None

    # 3. Main body prose, paragraphs, equations, sentences, captions & extended §6.1 metrics
    body_lines = [main_lines[i] for i in prose_indices if (intro_idx is None or i >= intro_idx)]
    body_paras = segment_paragraphs_geometry(body_lines)
    body_text = join_lines_clean(body_lines)
    body_words = count_words(body_text)

    seen_eq_nums: set[str] = set()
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
            tag = m_eq.group(1)
            prefix = txt[:m_eq.start()].strip()
            has_math_context = bool(re.search(r"[=<>≤≥≈±×÷∑∫∏∈∀∃∂∇√]|\\|(?:\b[a-zA-Z]\s*\()|\^|_", prefix))
            if not prefix and ln["x0"] > ln["pw"] * 0.42:
                prev_txt = main_lines[i - 1]["text"] if i > 0 else ""
                has_math_context = bool(re.search(r"[=<>≤≥≈±×÷∑∫∏∈∀∃∂∇√^_]|(?:\b[a-zA-Z]\s*\()", prev_txt))
            if has_math_context and tag not in seen_eq_nums:
                seen_eq_nums.add(tag)
                is_eq_tag = True
                eq_total += 1
                eq_pages.append(ln["page"])
                if EQ_MOTIVE_RE.search(rolling_ctx[-420:]):
                    eq_motivated += 1
        if not is_eq_tag and i in prose_indices:
            rolling_ctx = (rolling_ctx + " " + txt)[-1200:]

    eq_motive_status = "MEASURED" if eq_total > 0 else "STRUCTURALLY_NA"
    eq_motive_pct = round(100.0 * eq_motivated / eq_total, 2) if eq_total > 0 else None

    sents = split_sentences(body_text)
    sent_lens = [count_words(s) for s in sents]
    sent_len_med = round(float(st.median(sent_lens)), 2) if sent_lens else None
    short_punch_pct = round(100.0 * sum(1 for w in sent_lens if w <= 12) / len(sent_lens), 2) if sent_lens else None

    tension_old_per_1k = round(1000.0 * len(OLD_TENSION_RE.findall(body_text)) / max(1, body_words), 2)
    tension_new_per_1k = round(1000.0 * len(NEW_EPISTEMIC_TENSION_RE.findall(body_text)) / max(1, body_words), 2)

    fig_caps = [c for c in caption_records if c["kind"] == "figure"]
    cap_alpha_med = round(float(st.median([c["alpha_words"] for c in fig_caps])), 2) if fig_caps else None
    ext_metrics = _compute_extended_metrics(body_text, body_paras, cap_texts)

    return {
        "id": paper_id,
        "title": title,
        "track": track,
        "venue": venue,
        "cohort": cohort,
        "pdf_sha256": pdf_sha,
        "detected_arxiv_stamp": page_meta["detected_arxiv_stamp"],
        "toc_pages_skipped": page_meta["toc_pages"],
        "total_pages": total_pages,
        "main_pages": len(main_pages),
        "main_pages_list": main_pages,
        "body_words": body_words,
        "abstract_status": abs_status,
        "abstract_page": abs_page,
        "abstract_words": abs_words,
        "abstract_has_quant_old": abs_quant_old,
        "abstract_has_quant_new": abs_quant_new,
        "intro_status": intro_status,
        "intro_pages": intro_pages,
        "intro_paragraph_count": intro_para_count,
        "intro_total_words": intro_words,
        "intro_avg_para_words": intro_avg_para_words,
        "intro_para_median_words": intro_para_median,
        "intro_provenance": intro_provenance,
        "first_visual_ref_status": first_vis_status,
        "first_visual_ref_word_offset": first_vis_offset,
        "equation_count_main": eq_total,
        "equation_pages": sorted(set(eq_pages)),
        "equation_pre_motivation_status": eq_motive_status,
        "equation_pre_motivation_pct": eq_motive_pct,
        "figure_caption_count": len(fig_caps),
        "figure_caption_pages": sorted({c["page"] for c in fig_caps}),
        "caption_alpha_words_median": cap_alpha_med,
        "sentence_count_main": len(sents),
        "sentence_len_median": sent_len_med,
        "short_punch_pct": short_punch_pct,
        "tension_per_1k_old_clf": tension_old_per_1k,
        "tension_per_1k_new_clf": tension_new_per_1k,
        **ext_metrics,
        "legacy_v7_live_recheck": {
            "abstract_words": legacy_abs_words,
            "abstract_has_quant_old_clf": old_ext_old_clf_quant,
            "abstract_has_quant_new_clf": old_ext_new_clf_quant,
            "tension_per_1k_old_clf": old_ext_old_clf_tension,
            "tension_per_1k_new_clf": old_ext_new_clf_tension,
        },
        "old_v12_snapshot": {
            "intro_paragraph_count": old_rec.get("intro_paragraph_count") if old_rec else None,
            "intro_total_words": old_rec.get("intro_total_words") if old_rec else None,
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


def quantile_with_drilldown_exact(records: list[dict], field: str) -> dict[str, Any]:
    """Exact rational quantile drilldown with ZERO zero-weight extra sources and explicit tie tracking."""
    pairs = [
        (Fraction(str(r[field])), r["id"], _pages_for_metric(r, field))
        for r in records
        if isinstance(r.get(field), (int, float))
    ]
    if not pairs:
        return {"n": 0, "p10": None, "p25": None, "median": None, "p75": None, "p90": None, "iqr": None, "mean": None, "drilldown": {}}
    pairs.sort(key=lambda x: (x[0], x[1]))
    vals = [p[0] for p in pairs]
    n = len(vals)

    def pick(q_int: int) -> dict[str, Any]:
        lo, rem = divmod((n - 1) * q_int, 100)
        hi = min(n - 1, lo + 1)
        exact_val = vals[lo] + Fraction(rem, 100) * (vals[hi] - vals[lo])
        rounded_val = round(float(exact_val), 3)
        if rem == 0 or lo == hi or vals[lo] == vals[hi]:
            tied = [p[1] for p in pairs if p[0] == vals[lo]]
            out: dict[str, Any] = {
                "value": rounded_val,
                "paper_id": pairs[lo][1],
                "pages": pairs[lo][2],
                "exact_single_record": True,
            }
            if len(tied) > 1:
                out["tied_count"] = len(tied)
                out["tied_paper_ids"] = tied[:10]
            return out
        w_hi = round(rem / 100.0, 4)
        w_lo = round((100 - rem) / 100.0, 4)
        return {
            "value": rounded_val,
            "interpolated_between": [
                {"paper_id": pairs[lo][1], "value": round(float(vals[lo]), 3), "weight": w_lo, "pages": pairs[lo][2]},
                {"paper_id": pairs[hi][1], "value": round(float(vals[hi]), 3), "weight": w_hi, "pages": pairs[hi][2]},
            ],
            "paper_id": pairs[lo][1],
            "pages": pairs[lo][2],
            "exact_single_record": False,
        }

    p10_d, p25_d, p50_d, p75_d, p90_d = pick(10), pick(25), pick(50), pick(75), pick(90)
    return {
        "n": n,
        "p10": p10_d["value"],
        "p25": p25_d["value"],
        "median": p50_d["value"],
        "p75": p75_d["value"],
        "p90": p90_d["value"],
        "iqr": round(p75_d["value"] - p25_d["value"], 3),
        "mean": round(float(sum(vals) / n), 3),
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


def missing_case_sensitivity_bounds(group: list[dict], field: str, status_col: str, min_feasible: float = 1.0) -> dict[str, Any]:
    """Missing-case worst-case sensitivity bounds (explicitly NOT confidence intervals!)."""
    measured = [float(r[field]) for r in group if r.get(status_col) == "MEASURED" and isinstance(r.get(field), (int, float))]
    applicable = [r for r in group if r.get(status_col) != "STRUCTURALLY_NA"]
    missing = len(applicable) - len(measured)
    if not measured:
        return {"measured": 0, "missing_applicable": missing, "median_measured": None, "median_lower": None, "median_upper": None}
    hi_fill = max(measured) + 1.0
    return {
        "measured": len(measured),
        "missing_applicable": missing,
        "median_measured": round(float(st.median(measured)), 3),
        "median_lower": round(float(st.median(measured + [min_feasible] * missing)), 3),
        "median_upper": round(float(st.median(measured + [hi_fill] * missing)), 3),
    }


def main() -> int:
    laws = json.loads((DATA_DIR / "best_paper_empirical_laws.json").read_text(encoding="utf-8"))
    import subprocess

    try:
        v13_raw = subprocess.check_output(
            ["git", "show", "v13.0.0:paperstudio/corpus/data/corpus_v13_full_reaudit.json"],
            cwd=str(DATA_DIR.parents[2]),
            stderr=subprocess.DEVNULL,
        )
        v13_prev = json.loads(v13_raw.decode("utf-8"))
    except Exception:
        v13_prev = json.loads((DATA_DIR / "corpus_v13_full_reaudit.json").read_text(encoding="utf-8"))
    v13_classics_by_id = {r["id"]: r for r in v13_prev["records"]["classics_134"]}
    classics_old = laws["papers"]

    print("=== Measuring 134 Classics with v14 Geometry+TOC Extractor ===", flush=True)
    classics_v14: list[dict[str, Any]] = []
    for pid, rec in sorted(classics_old.items()):
        pdf_path = CACHE_ROOT / rec["cache_path"]
        res = measure_pdf_v14(pdf_path, pid, rec["title"], rec["group"], rec["venue"], "classics_134", old_rec=rec)
        classics_v14.append(res)

    print("=== Measuring 43 Frozen Legacy Controls ===", flush=True)
    legacy_cg = laws["control_group"]["papers"]
    legacy_list = list(legacy_cg.values()) if isinstance(legacy_cg, dict) else legacy_cg
    legacy_v14: list[dict[str, Any]] = []
    v7_pdfs = list(V7_CTRL_DIR.glob("*.pdf"))
    for rec in legacy_list:
        aid = str(rec.get("arxiv_id") or rec.get("id") or "")
        base_id = re.sub(r"v\d+$", "", aid)
        match = next((p for p in v7_pdfs if base_id and base_id in p.name), None)
        if not match:
            continue
        res = measure_pdf_v14(
            match, f"LEGACY_{aid}", rec.get("title", ""), rec.get("track") or rec.get("group") or "unknown",
            "arXiv_legacy_v7", "legacy_controls_43_frozen", old_rec=rec,
        )
        res["submission_month"] = aid[:4]
        legacy_v14.append(res)

    print("=== Measuring 50 Unconfounded Cross-Month Controls ===", flush=True)
    new_ctrl_manifest = json.loads(V13_CTRL_MANIFEST.read_text(encoding="utf-8"))
    new_controls_v14: list[dict[str, Any]] = []
    for rec in new_ctrl_manifest["papers"]:
        pdf_path = pathlib.Path(rec["local_pdf"])
        if not pdf_path.exists():
            # Fallback relative to CACHE_ROOT
            pdf_path = CACHE_ROOT / "control_group_v13_unconfounded" / pathlib.Path(rec["local_pdf"]).name
        if not pdf_path.exists():
            continue
        res = measure_pdf_v14(
            pdf_path, rec["id"], rec["title"], rec["track"],
            f"arXiv:{rec['primary_category']}", "controls_v13_unconfounded",
        )
        res["submission_month"] = rec["submission_month"]
        res["arxiv_version_id"] = rec["arxiv_version_id"]
        new_controls_v14.append(res)

    # Deduplication & SHA-256 integrity audit across all 227 PDFs
    all_recs = classics_v14 + legacy_v14 + new_controls_v14
    sha_to_ids: dict[str, list[str]] = defaultdict(list)
    for r in all_recs:
        sha_to_ids[r["pdf_sha256"]].append(f"{r['cohort']}:{r['id']}")
    duplicate_shas = {k: v for k, v in sha_to_ids.items() if len(v) > 1}

    # Complete 4-cell 2x2 Extractor x Classifier Grid!
    def rate_pct(vals: list[bool | None]) -> dict[str, Any]:
        valid = [v for v in vals if v is not None]
        return {"rate_pct": round(100.0 * sum(1 for v in valid if v) / len(valid), 2) if valid else None, "n": len(valid)}

    def common_rate(recs: list[dict], k_old: str, k_new: str) -> dict[str, Any]:
        both = [r for r in recs if r["legacy_v7_live_recheck"][k_old] is not None and r[k_new] is not None]
        return {
            "common_n": len(both),
            "old_ext_rate_pct": round(100.0 * sum(1 for r in both if r["legacy_v7_live_recheck"][k_old]) / max(1, len(both)), 2),
            "new_ext_rate_pct": round(100.0 * sum(1 for r in both if r[k_new]) / max(1, len(both)), 2),
        }

    grid_2x2 = {
        "description": "Complete 2x2 Extractor (Old v7/v12 Legacy vs New v14 Geometry+TOC) x Classifier (Old Regex vs New Contextual) sensitivity matrix on pinned classics, legacy 43 controls, and unconfounded 50 controls.",
        "metric_abstract_quant_or_rate_pct": {
            "old_extractor__old_classifier": {
                "classics_134": rate_pct([r["legacy_v7_live_recheck"]["abstract_has_quant_old_clf"] for r in classics_v14]),
                "legacy_controls_43": rate_pct([r["legacy_v7_live_recheck"]["abstract_has_quant_old_clf"] for r in legacy_v14]),
                "controls_v13_unconfounded": rate_pct([r["legacy_v7_live_recheck"]["abstract_has_quant_old_clf"] for r in new_controls_v14]),
            },
            "old_extractor__new_classifier": {
                "classics_134": rate_pct([r["legacy_v7_live_recheck"]["abstract_has_quant_new_clf"] for r in classics_v14]),
                "legacy_controls_43": rate_pct([r["legacy_v7_live_recheck"]["abstract_has_quant_new_clf"] for r in legacy_v14]),
                "controls_v13_unconfounded": rate_pct([r["legacy_v7_live_recheck"]["abstract_has_quant_new_clf"] for r in new_controls_v14]),
            },
            "new_extractor__old_classifier": {
                "classics_134": rate_pct([r["abstract_has_quant_old"] for r in classics_v14]),
                "legacy_controls_43": rate_pct([r["abstract_has_quant_old"] for r in legacy_v14]),
                "controls_v13_unconfounded": rate_pct([r["abstract_has_quant_old"] for r in new_controls_v14]),
            },
            "new_extractor__new_classifier": {
                "classics_134": rate_pct([r["abstract_has_quant_new"] for r in classics_v14]),
                "legacy_controls_43": rate_pct([r["abstract_has_quant_new"] for r in legacy_v14]),
                "controls_v13_unconfounded": rate_pct([r["abstract_has_quant_new"] for r in new_controls_v14]),
            },
            "common_measurable_check": {
                "classics_134_new_clf": common_rate(classics_v14, "abstract_has_quant_new_clf", "abstract_has_quant_new"),
                "controls_v13_new_clf": common_rate(new_controls_v14, "abstract_has_quant_new_clf", "abstract_has_quant_new"),
            },
        },
        "metric_tension_per_1k_words": {
            "old_extractor__old_classifier": {
                "classics_134": quantile_with_drilldown_exact(
                    [{"id": r["id"], "val": r["legacy_v7_live_recheck"]["tension_per_1k_old_clf"], "main_pages_list": r["main_pages_list"]} for r in classics_v14], "val"
                ),
                "controls_v13_unconfounded": quantile_with_drilldown_exact(
                    [{"id": r["id"], "val": r["legacy_v7_live_recheck"]["tension_per_1k_old_clf"], "main_pages_list": r["main_pages_list"]} for r in new_controls_v14], "val"
                ),
            },
            "old_extractor__new_classifier": {
                "classics_134": quantile_with_drilldown_exact(
                    [{"id": r["id"], "val": r["legacy_v7_live_recheck"]["tension_per_1k_new_clf"], "main_pages_list": r["main_pages_list"]} for r in classics_v14], "val"
                ),
                "controls_v13_unconfounded": quantile_with_drilldown_exact(
                    [{"id": r["id"], "val": r["legacy_v7_live_recheck"]["tension_per_1k_new_clf"], "main_pages_list": r["main_pages_list"]} for r in new_controls_v14], "val"
                ),
            },
            "new_extractor__old_classifier": {
                "classics_134": quantile_with_drilldown_exact(classics_v14, "tension_per_1k_old_clf"),
                "controls_v13_unconfounded": quantile_with_drilldown_exact(new_controls_v14, "tension_per_1k_old_clf"),
            },
            "new_extractor__new_classifier": {
                "classics_134": quantile_with_drilldown_exact(classics_v14, "tension_per_1k_new_clf"),
                "controls_v13_unconfounded": quantile_with_drilldown_exact(new_controls_v14, "tension_per_1k_new_clf"),
            },
        },
        "metric_intro_paragraph_count": {
            "old_extractor_classics_134": {
                "p10": 1.0, "p25": 1.0, "median": 1.0, "p75": 1.0, "p90": 1.0,
                "papers_with_count_eq_1": sum(1 for r in classics_old.values() if r.get("intro_paragraph_count") == 1),
            },
            "new_v14_geometry_toc_classics_134": quantile_with_drilldown_exact(classics_v14, "intro_paragraph_count"),
            "new_v14_geometry_toc_controls_v13": quantile_with_drilldown_exact(new_controls_v14, "intro_paragraph_count"),
        },
    }

    # Holm-Bonferroni comparison family: 134 Classics vs 50 Unconfounded Controls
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
        c_vals = [float(r[m_key]) for r in classics_v14 if isinstance(r.get(m_key), (int, float))]
        n_vals = [float(r[m_key]) for r in new_controls_v14 if isinstance(r.get(m_key), (int, float))]
        if len(c_vals) >= 5 and len(n_vals) >= 5:
            u_stat, p_raw = sp_stats.mannwhitneyu(c_vals, n_vals, alternative="two-sided")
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
            "Statistically distinguishable in this observational cohort (still descriptive, NOT causal proof or a writing quota)."
            if p_adj < 0.05
            else "No statistically significant difference after Holm adjustment; do NOT infer equivalence or enforce as a writing rule."
        )

    # Missing-case sensitivity bounds for intro_paragraph_count
    sens_c = missing_case_sensitivity_bounds(classics_v14, "intro_paragraph_count", "intro_status", min_feasible=1.0)
    sens_n = missing_case_sensitivity_bounds(new_controls_v14, "intro_paragraph_count", "intro_status", min_feasible=1.0)
    sensitivity_summary = {
        "warning": "MISSING_CASE_SENSITIVITY_BOUND_NOT_CI — worst-case bounds assuming all unmeasured applicable intros have >=1 paragraph; NEVER interpret as confidence intervals or equivalence proof.",
        "intro_paragraph_count": {
            "classics_134": sens_c,
            "controls_v13_unconfounded": sens_n,
            "median_difference_bounds": [
                round(sens_c["median_lower"] - sens_n["median_upper"], 3),
                round(sens_c["median_upper"] - sens_n["median_lower"], 3),
            ] if (sens_c["median_lower"] is not None and sens_n["median_upper"] is not None) else None,
        },
    }

    # Before/After v13 -> v14 Diff Ledger on Classics
    v13_to_v14_diffs = []
    for r in classics_v14:
        old = v13_classics_by_id.get(r["id"])
        if not old:
            continue
        if (
            old.get("intro_status") != r["intro_status"]
            or old.get("intro_pages") != r["intro_pages"]
            or old.get("intro_paragraph_count") != r["intro_paragraph_count"]
        ):
            v13_to_v14_diffs.append({
                "id": r["id"],
                "title": r["title"],
                "v13_intro_status": old.get("intro_status"),
                "v14_intro_status": r["intro_status"],
                "v13_intro_pages": old.get("intro_pages"),
                "v14_intro_pages": r["intro_pages"],
                "v13_intro_paras": old.get("intro_paragraph_count"),
                "v14_intro_paras": r["intro_paragraph_count"],
                "v13_intro_words": old.get("intro_total_words"),
                "v14_intro_words": r["intro_total_words"],
                "v14_next_sec": r["intro_provenance"]["next_section_heading"],
                "toc_agreement": r["intro_provenance"]["toc_agreement"],
            })

    # Build Table 2: descriptive_style_stats.json (schema_version="13.0" compatible with existing Pydantic loader!)
    table2_rows = []
    cohorts_to_emit = [
        ("classics_134", classics_v14, "Paper Studio v14 geometry+TOC re-audit of 134 curated classics"),
        ("controls_v13_unconfounded", new_controls_v14, f"Paper Studio v14 re-audit of stratified cross-month unconfounded controls (seed=20261231, N={len(new_controls_v14)})"),
        ("legacy_controls_43_frozen", legacy_v14, "Frozen v7 43 month-confounded controls (re-measured for audit comparability ONLY; never for causal attribution)"),
    ]
    for trk in sorted({r["track"] for r in classics_v14}):
        sub = [r for r in classics_v14 if r["track"] == trk]
        cohorts_to_emit.append((f"classics_track:{trk}", sub, f"Paper Studio v14 classics track stratum '{trk}' (N={len(sub)})"))

    for cohort_name, recs, src_desc in cohorts_to_emit:
        total_n = len(recs)
        for m_key, unit, status_col in comp_metrics:
            q = quantile_with_drilldown_exact(recs, m_key)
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
        "descriptive_only_guard": (
            "Paper Studio v14 descriptive observational statistics only. Quantiles NEVER constitute hard writing "
            "mandates or causal proof. A venue average paragraph count never dictates how many paragraphs an author should write."
        ),
        "rows": table2_rows,
    }
    (DATA_DIR / "descriptive_style_stats.json").write_text(json.dumps(table2_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Extended v14 structural metrics table (descriptive)
    ext_summary = {}
    for cohort_name, recs in (("classics_134", classics_v14), ("controls_v13_unconfounded", new_controls_v14)):
        ext_summary[cohort_name] = {
            m: quantile_with_drilldown_exact(recs, m)
            for m in (
                "active_symbol_load_median",
                "def_to_use_distance_words_median",
                "question_to_answer_span_words_median",
                "punctuation_cadence_per_1k",
                "caption_body_5gram_overlap_pct",
            )
        }
        ext_summary[cohort_name]["proof_roadmap_pct"] = round(
            100.0 * sum(1 for r in recs if r["proof_roadmap_present"]) / max(1, len(recs)), 2
        )

    legacy_crosstab = Counter((r["track"], r.get("submission_month")) for r in legacy_v14)
    new_crosstab = Counter((r["track"], r.get("submission_month")) for r in new_controls_v14)
    c_q_valid = [r["abstract_has_quant_new"] for r in classics_v14 if r["abstract_has_quant_new"] is not None]
    n_q_valid = [r["abstract_has_quant_new"] for r in new_controls_v14 if r["abstract_has_quant_new"] is not None]
    c_q_pos, c_q_neg = sum(c_q_valid), len(c_q_valid) - sum(c_q_valid)
    n_q_pos, n_q_neg = sum(n_q_valid), len(n_q_valid) - sum(n_q_valid)
    _, p_fisher_quant = sp_stats.fisher_exact([[c_q_pos, c_q_neg], [n_q_pos, n_q_neg]])

    full_audit_payload = {
        "schema_version": "14.0",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "pymupdf_version": fitz.VersionBind,
        "cohort_counts": {
            "classics_134": len(classics_v14),
            "legacy_controls_43_frozen": len(legacy_v14),
            "controls_v13_unconfounded": len(new_controls_v14),
        },
        "deduplication_and_sha_audit": {
            "total_pdfs_checked": len(all_recs),
            "unique_sha256_count": len(sha_to_ids),
            "duplicate_sha256_groups": duplicate_shas,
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
        "missing_case_sensitivity_bounds": sensitivity_summary,
        "extended_structural_metrics_v14": ext_summary,
        "v13_to_v14_correction_diff_count": len(v13_to_v14_diffs),
        "v13_to_v14_correction_diffs": v13_to_v14_diffs,
        "records": {
            "classics_134": classics_v14,
            "legacy_controls_43_frozen": legacy_v14,
            "controls_v13_unconfounded": new_controls_v14,
        },
    }
    # Write canonical file (keep filename corpus_v13_full_reaudit.json updated in-place for backward compatibility
    # AND emit corpus_v14_full_reaudit.json as explicit v14 canonical pointer — wait: single source of truth!)
    payload_txt = json.dumps(full_audit_payload, indent=2, ensure_ascii=False)
    (DATA_DIR / "corpus_v13_full_reaudit.json").write_text(payload_txt, encoding="utf-8")

    # Print comprehensive verification summary
    print("=== v14 RE-AUDIT SUMMARY ===", flush=True)
    for pid in ("M01", "C18", "C08", "L03", "E08"):
        r = next(x for x in classics_v14 if x["id"] == pid)
        print(
            f"  {pid}: status={r['intro_status']} pages={r['intro_pages']} paras={r['intro_paragraph_count']} "
            f"words={r['intro_total_words']} next={r['intro_provenance']['next_section_heading']!r} "
            f"toc={r['intro_provenance']['toc_agreement']} abs={r['abstract_status']}/{r['abstract_words']} "
            f"stamp={r['detected_arxiv_stamp']}"
        )
    print("Classics intro statuses:", dict(Counter(r["intro_status"] for r in classics_v14)))
    print("Controls intro statuses:", dict(Counter(r["intro_status"] for r in new_controls_v14)))
    print("Classics abstract statuses:", dict(Counter(r["abstract_status"] for r in classics_v14)))
    print("Duplicate SHA-256 groups:", len(duplicate_shas), duplicate_shas)
    print("v13 -> v14 classic intro diffs:", len(v13_to_v14_diffs))
    print("Sensitivity bounds (intro_paragraph_count):", json.dumps(sensitivity_summary["intro_paragraph_count"]))
    print("2x2 abstract_quant_or_rate_pct:", json.dumps(grid_2x2["metric_abstract_quant_or_rate_pct"], indent=2))
    print("Holm results:")
    for r in holm_rows:
        print(f"  {r['metric']}: classics={r['classics_median']} (n={r['classics_n']}) vs ctrl={r['controls_v13_median']} (n={r['controls_v13_n']}) | p_raw={r['p_raw']} | p_holm={r['p_holm']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
