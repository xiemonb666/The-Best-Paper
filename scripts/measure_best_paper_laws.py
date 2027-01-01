"""Rebuild the benchmark and handbook from pinned local PDFs (Python 3.11+, PyMuPDF).

Run python scripts/measure_best_paper_laws.py from the checkout. Only missing
landmarks are fetched. All source PDFs stay in the sibling scratch cache.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import statistics as st
import sys
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

try:
    import pymupdf as fitz
except ImportError:
    import fitz

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "paperstudio/corpus/data"
CACHE = Path(os.environ.get("PAPERSTUDIO_PDF_CACHE") or (REPO.parent / "_exemplar_cache_scratch"))
OUT = DATA / "best_paper_empirical_laws.json"
# Catalog pins cover LF-normalized text. PDF pins always cover raw bytes.
CATALOGS = {
    "exemplars_batch100_v6": "00d8270db8242b4e36a43c2421e0cbca2e4413170ef26565e3ff1420c3d564ed",
    "exemplars_v4": "f48383f7db6bf148e052bfde9f39e7c8b2529ba65536f42112b2e8f5e313bb4b",
    "exemplars_codex_v4": "51a142d7b3a43c125b4e60b0f84bdfc434116e1d416e1c31b8ea2688d78d6e91",
    "exemplars_latest_2025_2026": "5454af9bfb7ada1cd9f06537f755ee4da8039720e2604afe61154aa942b6401d",
    "exemplars_landmarks_v5": "5c4c47f665a7cec5b8d8cac325fc1940f68234c9e1abd0c7a73455f3bd21eb63",
    "curation_rejections": "7314883812a8e228cc3537eedea986758f6f835e3fe76398d106395814b80292",
    "curation_rejections_2025_2026": "f927570a13fd2a6f3083c2289820825085755380bb6166b534d6874f28ac24c6",
}
RESNET_V1 = "1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a"
LABELS = dict(
    overall="全样本",
    nature_science_ai4s="自然科学与 AI4Science",
    theory="理论",
    architecture_mechanism="架构与机制",
    generative_vision="生成与视觉",
    llm_rl_empirical="语言模型、强化学习与实证",
)
# Primary research question, fixed before computing distributions. One vote per paper.
MEMBERS = {
    "theory": "E04 E13 E18 E20 E22 E23 E27 E28 L01 L13 L14 M13",
    "architecture_mechanism": "E01 E03 E06 E11 E12 E30 E31 E40 E42 E44 E47 E48 L08 L19 M01 M02 M08 M09",
    "generative_vision": "E02 E05 E09 E14 E15 E16 E34 E36 E41 L10 L17 L18 M03",
    "llm_rl_empirical": "E07 E08 E10 E38 E39 L03 L07 M05 M06",
    "nature_science_ai4s": "E50",
}


def verified_batch():
    path = DATA / "exemplars_batch100_v6.json"
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != CATALOGS[path.stem]:
        raise ValueError("Unreviewed batch identity or track change")
    return [r for r in json.loads(raw) if r["status"] == "dual_verified"]


GROUP = {i: g for g, ids in MEMBERS.items() for i in ids.split()}
GROUP.update({r["id"]: r["group"] for r in verified_batch()})
SLOTS = (
    "context_setup",
    "curiosity_tension",
    "core_idea_mechanism",
    "contributions_results",
    "roadmap_org",
    "inline_related_work",
)
METRICS = {
    "main_body_words": ("正文词数", "词"),
    "main_body_pages": ("正文页数", "页"),
    "intro_total_words": ("完整引言", "词"),
    "intro_share_pct": ("引言占比", "%"),
    "intro_paragraph_count": ("引言段落", "段"),
    "intro_avg_para_words": ("引言平均段长", "词"),
    "first_tension_word_offset": ("首次张力信号位置", "词"),
    "first_tension_intro_pct": ("首次张力相对位置", "%"),
    "first_visual_ref_word_offset": ("引言首次图表引用位置", "词"),
    "main_body_figures": ("正文图数", "图"),
    "main_body_tables": ("正文表数", "表"),
    "words_per_figure": ("每图对应词数", "词/图"),
    "pages_per_figure": ("每图对应页数", "页/图"),
    "fig1_page": ("首图页码", "页"),
    "fig1_area_pct": ("首图占页面积", "%"),
    "fig1_width_pct": ("首图占页宽度", "%"),
    "avg_fig_area_pct": ("平均图面积占比", "%"),
    "caption_words_median": ("图注词数中位数", "词"),
    "max_visual_drought_pages": ("最长连续无图表", "页"),
    "tension_per_1k_words": ("张力标记密度", "次/千词"),
    "explicit_questions_main": ("显式问句", "句"),
    "section_bridge_rate_pct": ("章节衔接率", "%"),
    "equation_count_main": ("编号公式", "式"),
    "equation_pre_motivation_pct": ("公式前动机信号率", "%"),
    "short_punch_sentence_pct": ("短句占比", "%"),
    "long_sentence_pct": ("长句占比", "%"),
    "sentence_length_cv": ("句长变异系数", "CV"),
}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def catalogs():
    records = {}
    for name, pin in CATALOGS.items():
        b = (DATA / (name + ".json")).read_bytes().replace(b"\r\n", b"\n")
        if digest(b) != pin:
            raise ValueError(f"Unreviewed catalog change: {name}")
        for r in json.loads(b):
            if r["id"] in records:
                raise ValueError(f"Duplicate catalog ID {r['id']}")
            records[r["id"]] = r
    if {
        i for i, r in records.items() if r.get("status") == "dual_verified"
    } != GROUP.keys():
        raise ValueError("Review group membership before regenerating")
    return records


def sources(records):
    files = {}
    missing = []
    for pat in (
        "E*.pdf",
        "latest_2025_2026/L*.pdf",
        "landmarks/*.pdf",
        "batch100/[CN]*.pdf",
    ):
        for path in sorted(CACHE.glob(pat)):
            m = re.match(r"([ELMCN]\d+)\b", path.stem.replace("_", " "))
            if not m or m[1] not in records:
                raise ValueError(f"Uncatalogued PDF: {path}")
            i = m[1]
            if i in files and digest(path.read_bytes()) != digest(
                files[i].read_bytes()
            ):
                raise ValueError(f"Conflicting PDFs for {i}")
            files[i] = path
    for i, r in records.items():
        if r.get("status") != "dual_verified":
            continue
        if i in files:
            continue
        if not i.startswith("M") and i != "N24":
            raise FileNotFoundError(r["code"])
        path = (
            CACHE
            / "landmarks"
            / ("N24_AlphaFold2_Nature2021.pdf" if i == "N24" else r["code"] + ".pdf")
        )
        path.parent.mkdir(exist_ok=True)
        try:
            with urllib.request.urlopen(r["source_url"], timeout=30) as response:
                b = response.read()
            if digest(b) != r["pdf_sha256"]:
                raise ValueError("download SHA-256 mismatch")
            path.write_bytes(b)
            files[i] = path
        except (OSError, ValueError) as e:
            missing.append(dict(id=i, source_url=r["source_url"], reason=str(e)))
    return files, missing


@dataclass
class Line:
    page: int
    block: int
    text: str
    size: float
    font: str
    box: fitz.Rect


def extract(doc, i):
    lines = []
    skipping = False
    front_notes = False
    extra = {"N09": (17, 22), "N16": (24, 31), "N19": (10, 15)}.get(i)
    for p in doc:
        if i == "N24" and p.number >= 9:
            break
        if (i == "C21" and p.number == 42) or (extra and p.number + 1 > extra[1]):
            break
        if skipping and i not in {"M13", "N24"}:
            if not extra or p.number + 1 > extra[1]:
                break
            if p.number + 1 < extra[0]:
                continue
            skipping = False
        if i == "C17" and p.number == 12:
            break
        rotated_caption = False
        for k, block in enumerate(
            p.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]
        ):
            if skipping and i not in {"M13", "N24"}:
                break
            for line in block["lines"]:
                spans = line["spans"]
                t = unicodedata.normalize(
                    "NFKC", "".join(s["text"] for s in spans)
                ).strip()
                box = fitz.Rect(line["bbox"])
                if i == "N24":
                    if t == "Online content":
                        skipping = True
                    if t == "Methods" and p.number == 7:
                        skipping = False
                    if t == "Data availability":
                        return lines
                    front_notes |= t.startswith("https://doi.org/")
                    if skipping or (p.number == 0 and front_notes):
                        continue
                if i == "N16" and line["dir"][1] < -0.95:
                    rotated_caption |= bool(CAP.match(t))
                    if rotated_caption:
                        lines.append(
                            Line(
                                p.number + 1,
                                k,
                                t,
                                spans[0]["size"],
                                spans[0]["font"],
                                box,
                            )
                        )
                    continue
                if (
                    not t
                    or line["dir"][0] < 0.95
                    or re.match(
                        r"^(?:arXiv:|Published as a conference paper|Preprint$)",
                        t,
                        re.I,
                    )
                ):
                    continue
                if (box.y0 > p.rect.height * 0.91 and len(t) < 115) or (
                    box.y1 < p.rect.height * 0.075 and t.isdigit()
                ):
                    continue
                if t.isdigit() and (
                    box.y0 > p.rect.height * 0.86
                    and abs(box.x0 - p.rect.width / 2) < 25
                    or box.y0 < 50
                ):
                    continue
                if i == "M13" and t == "PART III: MATHEMATICAL PRELIMINARIES":
                    skipping = False
                if i == "N19" and t == "Example games":
                    return lines
                if i == "C24" and t == "Appendices" and p.number == 1:
                    continue
                if (
                    i == "C08"
                    and t == "A. Switch for Attention"
                    or i == "C39"
                    and t.startswith("7. Appendix:")
                    or i == "N11"
                    and t == "Supplementary Figures"
                    or i == "N23"
                    and t == "DATA AVAILABILITY"
                    or i == "N20"
                    and t.startswith("[1] A. Koy")
                    or i == "N10"
                    and t == "7. Author List"
                ):
                    return lines
                if re.fullmatch(
                    r"(?:(?:\d+|[IVX]+)\.?\s+)?(?:references|bibliography|appendix|appendices|supplementary materials?|supplemental materials?)",
                    t,
                    re.I,
                ) and not (i in {"E33", "L13"} and p.number < 3):
                    if extra and p.number + 1 < extra[0]:
                        skipping = True
                        break
                    return lines
                if i == "M13" and t == "APPENDIX 1":
                    skipping = True
                if (
                    i == "M13"
                    and t == "APPENDIX 5"
                    or i == "E45"
                    and t == "Appendix A:"
                    or i == "E43"
                    and t.startswith("Appendix A. A Practical")
                ):
                    return lines
                if skipping:
                    continue
                lines.append(
                    Line(
                        p.number + 1,
                        k,
                        t,
                        max(s["size"] for s in spans),
                        spans[0]["font"],
                        box,
                    )
                )
    return lines


INTRO = re.compile(
    r"(?:(?:1|I)\.?\s+)?introduction(?: and (?:motivation|motivating work))?\.?", re.I
)
MAJOR = re.compile(r"^(\d{1,2}|I{1,3}|IV|V|VI{1,3}|IX|X)\.?(?:\s+([A-Z\u201c\"].*))?$")
ROMAN = "I II III IV V VI VII VIII IX X".split()


def remove_contents(lines, i):
    if i in {"C08", "C21", "C24", "C38", "L13"}:
        start = next(j for j, line in enumerate(lines) if line.text == "Contents")
        end = next(
            j
            for j, line in enumerate(lines)
            if (i == "C38" and line.page == 4)
            or (
                INTRO.fullmatch(line.text)
                and line.page >= {"C08": 3, "C21": 3, "L13": 4}.get(i, 2)
                and j > start + 5
            )
        )
        del lines[start:end]


def sections(lines, i):
    """Return half-open heading spans in PDF stream order, including split labels."""
    intro = next(
        (
            j
            for j, line in enumerate(lines)
            if INTRO.fullmatch(line.text)
            and not (i in {"E33", "L13"} and line.page < 4)
        ),
        None,
    )
    # These layouts have unnumbered headings, or narrative transitions.
    if i == "C32":
        intro = next(
            j for j, line in enumerate(lines) if line.text.startswith("1. Motivation")
        )
    if i == "C38":
        intro = next(
            j for j, line in enumerate(lines) if line.text == "Conformal Prediction"
        )
    if i == "N11":
        intro = next(j for j, line in enumerate(lines) if line.text == "Main")
    if i == "N19":
        intro = (
            next(
                j
                for j, line in enumerate(lines)
                if line.text.startswith("The study of computer chess")
            )
            - 1
        )
    if i == "N24":
        intro = (
            next(
                j
                for j, line in enumerate(lines)
                if line.text.startswith(
                    "The development of computational methods to predict"
                )
            )
            - 1
        )
    starts = {
        "N24": [
            "In CASP14, AlphaFold structures",
            "The AlphaFold network",
            "Evoformer",
            "End-to-end structure prediction",
            "Training with labelled and unlabelled data",
            "Interpreting the neural network",
            "MSA depth and cross-chain contacts",
            "Related work",
            "Discussion",
            "Methods",
        ],
        "N06": [
            "GraphCast",
            "Verification methods",
            "Forecast verification results",
            "Severe event forecasting results",
            "Effect of training data recency",
            "Conclusions",
        ],
        "N07": ["Neural general circulation models", "Results", "Discussion"],
        "N09": [
            "Learning algorithm",
            "Results",
            "Previous work",
            "Conclusion",
            "Methods",
        ],
        "N11": [
            "We construct a RoseTTAFold",
            "Unconditional protein monomer",
            "Design of higher order",
            "Functional motif scaffolding",
            "Scaffolding enzyme active sites",
            "Symmetric functional-motif scaffolding",
            "Design of de novo protein-binding",
            "Discussion",
        ],
        "N16": ["Results", "Discussion", "Online Methods"],
        "N19": [
            "The AlphaZero algorithm is a more generic",
            "We applied the AlphaZero algorithm",
            "The game of chess represented",
            "Methods",
        ],
        "N23": ["RESULTS", "DISCUSSION", "METHODS"],
    }.get(i)
    if starts:
        found = []
        cursor = intro + 1
        for title in starts:
            j = next(
                j
                for j in range(cursor, len(lines))
                if (
                    lines[j].text == title
                    or (len(title) > 16 and lines[j].text.startswith(title))
                )
                and (i != "N24" or title.startswith("In CASP14") or lines[j].size > 9.5)
            )
            width = 2 if title == "Symmetric functional-motif scaffolding" else 1
            found.append((j, j + width))
            cursor = j + width
        return intro, found
    if i == "M13":
        return intro, [
            (j, j + 1)
            for j, line in enumerate(lines)
            if re.match(r"^PART [IVX]+:", line.text)
        ]
    start = intro if intro is not None else 0
    style = lines[start] if intro is not None else None
    found = []
    expected = 2
    for j in range(start + 1, len(lines) - 1):
        line = lines[j]
        if i == "E21":
            if re.fullmatch(r"5\.[2-9]", line.text) and line.size > 13:
                found.append((j, j + 2))
            continue
        m = MAJOR.fullmatch(line.text)
        if not m or (int(m[1]) if m[1].isdigit() else ROMAN.index(m[1]) + 1) < expected:
            continue
        split = not m[2]
        title = lines[j + 1] if split else line
        if style and (abs(title.size - style.size) > 0.6 or line.font != style.font):
            continue
        if not style and (title.size < 12 or title.font != line.font):
            continue
        if split and (
            line.page != title.page
            or abs(line.box.y0 - title.box.y0) > 5
            and i != "E33"
        ):
            continue
        if i == "E23" and not line.text.isupper():
            continue
        found.append((j, j + 1 + int(split)))
        expected = (int(m[1]) if m[1].isdigit() else ROMAN.index(m[1]) + 1) + 1
    if intro is not None and not found:
        # Unnumbered journals: only accept explicit peer headings in the same style.
        found = [
            (j, j + 1)
            for j, line in enumerate(lines)
            if j > intro
            and line.font == style.font
            and abs(line.size - style.size) < 0.5
            and re.fullmatch(
                r"background|related work|preliminaries|methods?|materials and methods|results|discussion|conclusions?",
                line.text,
                re.I,
            )
        ]
    if i in {"C03", "E20"}:
        name = {"C03": "Conclusion", "E20": "Further work"}[i]
        j = next(j for j, line in enumerate(lines) if line.text == name)
        if not any(a <= j < b for a, b in found):
            found = sorted([*found, (j, j + 1)])
    return intro, found


CAP = re.compile(
    r"^(fig(?:ure)?\.?|table)\s*(\d+(?:\.\d+)?)\s*(?:[:.|—–-](?=\s|[A-Z(]|$)|$)", re.I
)


def captions(lines, i):
    seen = set()
    for j, line in enumerate(lines):
        m = CAP.match(line.text)
        if not m and i == "N20":
            m = re.match(r"^(TABLE) ([IVX]+):", line.text)
        if not m and i in {"E32", "N07"}:
            m = re.match(r"^(Fig\.|Table) (\d+) [A-Z]", line.text)
        if not m:
            continue
        kind = "table" if m[1].lower() == "table" else "figure"
        key = kind, m[2]
        if key in seen:
            continue
        seen.add(key)
        end = j + 1
        box = fitz.Rect(line.box)
        while end < len(lines):
            n = lines[end]
            if (
                i == "N16"
                and line.page in {5, 11, 13}
                and n.page == line.page
                and n.box.x0 >= line.box.x0 - 1
                and n.box.x0 < box.x1 + 8
            ):
                box |= n.box
                end += 1
                continue
            if (
                n.page != line.page
                or (
                    n.block != line.block
                    and (
                        abs(n.size - line.size) > 0.45
                        or n.box.y0 > box.y1 + 3.6
                        or abs(n.box.x0 - line.box.x0) > 10
                        and n.box.y0 > box.y1 - 4
                    )
                )
                or CAP.match(n.text)
                or n.box.y0 < box.y0 - (5 if n.block == line.block else 2)
                or n.box.y0 > box.y1 + 5
                or abs(n.size - line.size) > 1.5
            ):
                break
            if n.box.x0 > box.x1 + 22 or n.box.x1 < box.x0 - 22:
                break
            box |= n.box
            end += 1
        yield j, end, kind, m[2], box


def graphics(page):
    """Connected graphic components, in physical page coordinates (points)."""
    rect = page.rect
    images = [
        fitz.Rect(info["bbox"]) & rect for info in page.get_image_info(xrefs=True)
    ]
    paths = []
    clips = {}
    frames = []
    for d in page.get_drawings(extended=True):
        level = d["level"]
        clips = {k: v for k, v in clips.items() if k < level}
        if d["type"] == "clip":
            clips[level] = d["scissor"]
            frames.append(d["scissor"])
            continue
        if d["type"] == "group":
            continue
        r = fitz.Rect(d["rect"])
        if clips:
            r &= clips[max(clips)]
        if r.is_empty:
            continue
        if (
            r.y1 < rect.height * 0.055
            or r.y0 > rect.height * 0.94
            or (r.width < 1 and r.height < 1)
        ):
            continue
        if (
            r.height < 1.5
            and r.width > rect.width * 0.6
            or r.get_area() > rect.get_area() * 0.85
        ):
            continue
        paths.append({**d, "rect": r})
    for j, image in enumerate(images):
        matches = [
            f
            for f in frames
            if abs(f.x0 - image.x0) < 2
            and abs(f.y0 - image.y0) < 2
            and f.width > image.width * 0.3
            and f.height > image.height * 0.3
        ]
        if matches:
            images[j] = image & max(matches, key=lambda f: f.get_area())
    if paths and hasattr(page, "cluster_drawings"):
        vectors = page.cluster_drawings(drawings=paths, x_tolerance=5, y_tolerance=5)
    else:
        vectors = [p["rect"] for p in paths]
    return [
        r & rect
        for r in images + vectors
        if r.width >= 6 and r.height >= 6 and r.get_area() < rect.get_area() * 0.85
    ]


def figure_box(rect, components, caption, neighbors, prose):
    # Captions sit under their panels. Bound each search by its own column,
    # preceding captions and the last full prose line above the graphic.
    w, h = rect.width, rect.height
    left, right = 0, w
    if caption.x1 < w * 0.525 and caption.x0 < w * 0.3:
        right = 0.505 * w
    elif caption.x0 > w * 0.485:
        left = 0.49 * w
    for other in neighbors:
        if abs(other.y0 - caption.y0) < 25:
            if other.x1 < caption.x0:
                left = max(left, (other.x1 + caption.x0) / 2)
            elif other.x0 > caption.x1:
                right = min(right, (caption.x1 + other.x0) / 2)
    if left > 0 and caption.y0 < h * 0.23 and caption.height > h * 0.075:
        beside = [
            r
            for r in components
            if r.x1 <= caption.x0 + 3
            and r.y0 <= caption.y1
            and r.y1 > caption.y0
            and r.width > w * 0.24
            and r.height > h * 0.06
        ]
        if beside:
            return max(beside, key=lambda r: r.get_area())
    floor = max(
        [h * 0.04]
        + [
            b.y1
            for b in neighbors + prose
            if b.y1 < caption.y0 - 3
            and min(right, b.x1) - max(left, b.x0) > 0.45 * min(b.width, right - left)
        ]
    )
    candidates = [
        r
        for r in components
        if left < (r.x0 + r.x1) / 2 < right
        and r.y0 >= floor - 6
        and r.y1 <= caption.y0 + 5
    ]
    result = fitz.Rect()
    for r in candidates:
        if r.y1 >= caption.y0 - h * 0.14 or r.get_area() > w * h * 0.003:
            result |= r
    if (
        result.is_empty
        or caption.y0 - result.y1 > h * 0.13
        or result.width < w * 0.075
        or result.height < h * 0.025
    ):
        return None
    return result


WORD = re.compile(r"[^\W_]+(?:[-'’][^\W_]+)*", re.UNICODE)
TENSION = re.compile(
    r"\?|\b(?:however|yet|surprisingly|paradox(?:ical(?:ly)?)?|degradation|fails?|challenges?|contrary|despite|why|bottlenecks?|unfortunately|remains open|fundamental problem|in contrast|still)\b",
    re.I,
)
VISUAL = re.compile(r"\b(?:fig(?:ure)?s?\.?|tables?)\s*\d+", re.I)
MOTIVE = re.compile(
    r"\b(?:goal|aim|want|seek|wish|need|motivat\w*|intuition|intuitively|in order to|to (?:understand|show|derive|achieve|obtain|address|avoid|solve|prove|minimize|maximize|capture|ensure|estimate|explain|overcome)|our objective|because|instead|therefore|thus)\b",
    re.I,
)
BRIDGE = re.compile(
    r"\b(?:previous|so far|above|next|we (?:now|will)|in this section|recall|building on|given this|as (?:discussed|shown)|this leads|we turn|we begin|we first)\b",
    re.I,
)
EQUATION = re.compile(r"\((\d{1,3}(?:\.\d+)?[a-z]?)\)\.?$")
SLOT_RULES = [
    (
        "roadmap_org",
        re.compile(
            r"\b(?:organization of|organized as|rest of (?:the|this)|remainder of|in section \d|section \d+ (?:presents|introduces|describes|provides|discusses)|we (?:then|finally) (?:review|discuss|turn))\b",
            re.I,
        ),
    ),
    ("curiosity_tension", TENSION),
    (
        "contributions_results",
        re.compile(
            r"\b(?:contributions?|outperform\w*|achiev\w*|our results|we (?:also )?(?:show|prove|find|establish|demonstrate|evaluate|obtain|report)|state.of.the.art|experiments? (?:show|demonstrate)|improv(?:es|ements?))\b",
            re.I,
        ),
    ),
    (
        "core_idea_mechanism",
        re.compile(
            r"\b(?:we (?:propose|present|introduce|use|develop|design|consider|construct|study|derive|formulate|explore|investigate)|key (?:idea|insight)|our (?:approach|method|model|framework|algorithm)|this (?:paper|work)|instead of|in this (?:paper|work)|we call)\b",
            re.I,
        ),
    ),
    (
        "inline_related_work",
        re.compile(
            r"\[\d+|(?:19|20)\d\d[a-z]?\b|\bet al\.|\b(?:prior|previous|recent|existing|earlier) (?:work|studies|methods|approaches)",
            re.I,
        ),
    ),
]


def words(t):
    return len(WORD.findall(t))


def sentences(t):
    protected = re.sub(
        r"\b(?:e\.g|i\.e|et al|Fig|Eq|Sec|Dr|vs|cf|Thm|Prop|Figs|Eqs|No)\.",
        lambda m: m[0].replace(".", "∯"),
        t,
        flags=re.I,
    )
    return [
        s.replace("∯", ".")
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9“\"(])|(?<=\?)\s+", protected)
        if words(s)
    ]


def markers(t):
    # Ignore placeholder citations, URLs, replacement glyphs and isolated math '?'.
    for m in TENSION.finditer(t):
        if m[0] == "?" and (
            not re.search(
                r"[a-zA-Z]{2,}[^.!?]{0,75}$", t[max(0, m.start() - 110) : m.start()]
            )
            or re.search(
                r"(?:https?://\S*|\[|\()$", t[max(0, m.start() - 100) : m.start()]
            )
        ):
            continue
        yield m


def offset(t, m):
    if m is None:
        return None
    return max(0, words(t[: m.start()]) - int(m[0] == "?"))


def norm(d):
    total = sum(d.values())
    return {k: 100 * v / total for k, v in d.items()} if total else None


def slot_shares(paragraphs):
    counts = dict.fromkeys(SLOTS, 0)
    for p in paragraphs:
        for sentence in sentences(p):
            key = next((k for k, rule in SLOT_RULES if rule.search(sentence)), SLOTS[0])
            counts[key] += words(sentence)
    return norm(counts)


def join(lines):
    return re.sub(
        r"(?<=[a-z])-\n(?=[a-z])", "", "\n".join(line.text for line in lines)
    ).replace("\n", " ")


def paragraphs(lines):
    groups = []
    prev = None
    for line in lines:
        start = prev is None
        if prev:
            new_block = (line.page, line.block) != (prev.page, prev.block)
            terminal = bool(re.search(r'[.!?:][”")\]]?$', prev.text))
            indent = 6 < line.box.x0 - prev.box.x0 < 28 and line.box.y0 > prev.box.y0
            start = (new_block and (terminal or line.text.startswith(("•", "–")))) or (
                terminal and indent
            )
        if start:
            groups.append([])
        groups[-1].append(line)
        prev = line
    return [join(g) for g in groups if words(join(g))]


def pct(n, d):
    return 100 * n / d if d else None


# Hand-reviewed physical page intervals (inclusive) in the pinned editions.
# A reference page alone is not an appendix. An interval may share a boundary
# page with the main text. Omitted upper bounds extend to the last PDF page.
APPENDICES = """
C03:20 C04:10 C05:13 C07:9-12 C08:27-36 C09:16 C10:12 C12:17 C13:13
C14:16 C15:12 C16:14 C17:13-15 C18:19 C19:37 C20:13 C21:43-67 C22:12 C23:26 C24:20-27
C26:11 C27:14 C30:6 C32:10 C33:17 C34:20 C35:22 C36:46-47 C38:39 C39:11-12 C40:13
E01:13 E02:13 E03:17 E04:14 E05:13 E06:16 E07:15 E08:22 E09:37 E10:10 E11:24
E12:11 E13:15-56 E14:9 E15:13 E16:12 E18:36-37 E22:35 E23:51 E27:7 E28:11 E30:16 E31:12 E34:14
E36:11 E38:16 E39:10 E40:11 E44:11 E48:12
L01:14 L03:16 L07:15 L08:13 L10:15 L13:45 L17:11-13 L18:12 L19:21
M01:10 M05:12 M06:14 M08:12 M13:28-31,52
N01:17 N06:15-98 N07:19-90 N08:11 N09:23 N10:13-78 N11:26-49 N14:14 N16:32 N17:17 N19:15 N23:18
"""
APP_RANGES = dict(item.split(":") for item in APPENDICES.split())


def appendix_pages(i, total):
    pages = []
    for span in APP_RANGES.get(i, "").split(","):
        if span:
            start, _, end = span.partition("-")
            pages.extend(range(int(start), int(end or total) + 1))
    if pages and max(pages) > total:
        raise ValueError(f"Invalid appendix interval for {i}")
    return pages


# One role per extracted top-level heading after the opening. B is background
# or preliminaries, T a theoretical result, P proof, X non-scientific back matter.
# Split by dominant function, not by keywords such as "results" in a theorem.
ROLE_CODES = dict(
    item.split(":")
    for item in """
C01:RMEDD C02:RMED C03:RMEDX C04:MMED C05:BMRMED C06:RMED C07:MEERD C08:MEEMRDDD
C09:BMED C10:MEMED C11:RMED C12:RMMMED C13:RMMMMED C14:MMMMDED C15:RMEED C16:RMEDD
C17:RMMEEEDD C18:BMERD C19:MTRE C20:MEDX C21:MEEDDRD C22:RMEED C23:RMED C24:MEEEERD
C25:MEMEED C26:RBMED C27:MEERD C28:MTMED C29:MERD C30:MED C31:MMMEDDD C32:MMTMERD
C33:RMED C34:BTTPD C35:BEMMEEEMRD C36:BTMMPED C37:MTMED C38:MEMEMR C39:BMMED C40:MEED
E01:MMMEDRDX E02:BMMED E03:BMED E04:BTMTRED E05:RMED E06:BBMERED E07:RBMTED
E08:RMEDX E09:MEEEDDRD E10:BMMMEDX E11:BMEDD E12:BMRED E13:TTTD E14:MMREDD
E15:BMERD E16:MEEEERD E18:MPPED E20:BMD E22:RMMTEPD E23:MTTTE E27:RMMEDX
E28:BMTMED E30:BMTTRED E31:MMEDX E34:BMMREDD E36:RMEED E38:MEEEDRD E39:BTMMMRED
E40:MMREEDD E41:MMED E42:MMEDD E44:BRMTMMEDD E47:MME E48:BMEERD E50:MMD
L01:BTTTD L03:EEERD L07:BMMERD L08:MEERD L10:MTD L13:MDXBTTT L14:RMPPX
L17:RMEDD L18:MRED L19:BMEEDRD M01:RME M02:BMMMED M03:RMTEDD M05:EETED
M06:EEEDDR M08:MMTREMDX M09:MMED M13:TTBTT
N01:MREDX N06:MMEEED N07:MED N08:RMEDX N09:MERDM N10:MMEDD N11:MEEEEEED N13:BRMED
N14:EED N15:BMED N16:EDM N17:EEERDX N18:RMMEDX N19:MEDM N20:MED N23:EDM N24:EMMMMEERDM
""".split()
)
ROLE_NAMES = dict(
    I="intro",
    R="related_work",
    B="preliminaries",
    M="method",
    T="theorems",
    P="proofs",
    E="experiments_results",
    D="discussion_conclusion",
    X="other",
)
BUDGET_ROLES = (
    "intro",
    "related_work",
    "method_theory",
    "experiments_results",
    "discussion_conclusion",
)
BUDGET_KEYS = tuple(role + "_share_pct" for role in BUDGET_ROLES)
PLACEMENTS = ("early", "late", "mid", "integrated_inline", "none_methods")
STRUCT_KEYS = (
    "main_body_pages",
    "main_body_words",
    "appendix_pages",
    "appendix_ratio_pct",
    "has_appendix_pct",
    "section_count_main",
    "first_core_contribution_page_frac",
    "explicit_limitations_pct",
    "has_algorithm_box_pct",
    "theorem_env_count_main",
)
FLAGS = {
    "has_appendix_pct": "有附录或补充材料",
    "explicit_limitations_pct": "显式边界或局限信号",
    "has_algorithm_box_pct": "有编号算法",
    "abstract_has_quant_result_pct": "摘要有定量结果信号",
    "abstract_has_contrast_turn_pct": "摘要有转折",
    "intro_has_teaser_fig_pct": "前两页有图一",
    "intro_has_contribution_bullets_pct": "引言有贡献列表信号",
    "intro_has_roadmap_pct": "引言有导览信号",
    "concrete_example_or_analogy_rate_pct": "有举例或类比标记",
    "paradox_or_puzzle_rate_pct": "有悖论或谜题标记",
}
VOICE = {
    "hedging": (
        "审慎限定",
        r"may|might|could|perhaps|possibly|likely|suggests?|appears?|seems?|arguably",
    ),
    "defensive_phrase": (
        "防御性套语",
        r"it (?:is|should be) (?:worth noting|important to note|noted)|we (?:do not|make no) claim|we do not intend|to avoid (?:any )?confusion|we would like to (?:stress|emphasize)",
    ),
    "hype_claim": (
        "强势宣传词",
        r"unprecedented|revolutionary|groundbreaking|breakthrough|remarkabl[ey]|dramatic(?:ally)?|state[- ]of[- ]the[- ]art|novel",
    ),
    "active_we": (
        "第一人称主动式",
        r"we (?:also |then |first |finally )?(?:show|find|present|report|obtain|construct|consider|study|can|will|apply|introduce|propose|observe|demonstrate|use|test|compare|train|develop|build|focus|aim|investigate|discuss|analyze|perform|provide|address|examine|design|seek|explore|establish|evaluate|argue|extend|derive|set|add|give|refer|prove|compute|illustrate|define|describe|start|achieve|follow|adopt|employ|expect|predict|assume|perform|measure|run|make|see|want|choose|turn|note|conclude)",
    ),
    "passive_voice": (
        "被动式",
        r"(?:is|are|was|were|be|been|being) (?:[a-z]+ly )?(?:[a-z]{3,}ed|shown|given|known|seen|found|made|taken|written|built|chosen|drawn|done|held|computed|obtained|set|used)",
    ),
}
METRICS.update(
    {
        "appendix_pages": ("附录页数", "页"),
        "appendix_ratio_pct": ("附录占全 PDF", "%"),
        "section_count_main": ("正文顶级标题", "节"),
        "first_core_contribution_page_frac": ("核心节起页相对位置", "比例"),
        "theorem_env_count_main": ("定理类陈述", "个"),
        "abstract_words": ("摘要长度", "词"),
        "abstract_sentences": ("摘要句数", "句"),
        "multipanel_figure_pct": ("多面板图注比例", "%"),
        "caption_takeaway_rate_pct": ("图注含解读信号", "%"),
        "caption_body_overlap_pct": ("图注五词串在正文中重现", "%"),
        "equations_per_1k_words": ("编号公式密度", "式/千词"),
        "equation_post_unpacking_pct": ("公式后释义信号率", "%"),
        "para_words_median": ("篇内段长中位数", "词"),
        **{k: (label, "%") for k, label in FLAGS.items()},
        **{
            k + "_per_1k_words": (label + "密度", "次/千词")
            for k, (label, _) in VOICE.items()
        },
        **{
            k: (label + "占比", "%")
            for k, label in zip(
                BUDGET_KEYS[1:],
                ["独立相关工作", "方法与理论", "实验与结果", "讨论与结论"],
                strict=True,
            )
        },
    }
)


def verify_identity(doc, r):
    def compact(text):
        return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKC", text).lower())

    page = doc[0].get_text()
    version = r["source_version"]
    if len(doc) != r["pdf_pages"] or compact(r["title"]) not in compact(page):
        raise ValueError(f"First-page mismatch {r['id']}")
    if doi := r.get("doi"):
        if doi not in page or doc.metadata["title"] != r["title"]:
            raise ValueError(f"Journal identity mismatch {r['id']}")
    if r["venue"] == "arXiv" and (
        "arXiv:" + version not in page or version.split("v")[0] not in r["source_url"]
    ):
        raise ValueError(f"Version mismatch {r['id']}")
    if r["venue"] == "bioRxiv" and version.split("v")[0] not in page:
        raise ValueError(f"DOI mismatch {r['id']}")


# Bounds in the extracted line stream of the pinned editions. Use the named
# abstract heading and next section when available. Exclude author notes, ToC,
# teaser examples, and version stamps which are easily confused with prose.
ABSTRACT_START = {
    "N24": 11,
    "C13": 21,
    "E08": 6,
    "E20": 12,
    "E23": 16,
    "L07": 16,
    "N01": 8,
    "N06": 7,
    "N20": 6,
    "N23": 12,
}
ABSTRACT_END = {
    "N24": 31,
    "C08": 29,
    "C13": 40,
    "C17": 34,
    "C21": 53,
    "C24": 41,
    "C40": 37,
    "E22": 23,
    "E23": 47,
    "E38": 26,
    "L07": 29,
    "N06": 17,
    "N09": 17,
    "N14": 25,
    "N16": 38,
    "N17": 38,
    "N19": 20,
}


def abstract_text(lines, i, intro):
    if i in {"C18", "M13"}:
        return ""
    start = ABSTRACT_START.get(i)
    if start is None:
        start = next(
            j
            for j, line in enumerate(lines[:intro])
            if re.match(r"^abstract\b", line.text, re.I)
        )
    part = lines[start : ABSTRACT_END.get(i, intro)]
    if i == "N11":
        part = lines[start:37] + lines[47:intro]
    stop = next(
        (
            j
            for j, line in enumerate(part)
            if re.match(
                r"^(?:keywords?|index terms|code:|webpage:|https?://|Figure \d+[:.])",
                line.text,
                re.I,
            )
        ),
        len(part),
    )
    return re.sub(
        r"\s+1$", "", re.sub(r"^abstract[.—:\s]*", "", join(part[:stop]), flags=re.I)
    )


def flag(value):
    return 100 if value else 0


def anatomy(i, lines, intro, heads, visible, pages, total, n, ni, intro_text):
    codes = ROLE_CODES[i]
    if len(codes) != len(heads):
        raise ValueError(
            f"Check section alignment {i}: {codes} {[join(lines[a:b]) for a, b in heads]}"
        )
    app = appendix_pages(i, total)
    boundaries = [(intro, intro + 1), *heads]
    sequence = []
    budget = dict.fromkeys(BUDGET_ROLES, 0)
    core = None
    for (a, b), end, code in zip(
        boundaries, [x for x, _ in heads] + [len(lines)], "I" + codes, strict=True
    ):
        title = join(lines[a:b])
        inferred = i == "N19" and title != "Methods" or i == "N11" and code == "M"
        if i == "N24" and (code == "I" or title.startswith("In CASP14,")):
            inferred = True
        if inferred:
            title = "[" + ROLE_NAMES[code] + "]"
        if code in "MTEP" and core is None:
            core = lines[a].page
        count = (
            ni
            if code == "I"
            else words(join(line for j, line in visible if a <= j < end))
        )
        role = "method_theory" if code in "BMTP" else ROLE_NAMES[code]
        if role in budget:
            budget[role] += count
        sequence.append(
            dict(
                role=ROLE_NAMES[code],
                heading=title,
                page=lines[a].page,
                words=count,
                inferred=inferred,
            )
        )
    # An opening section may already state the principal theorem. These
    # page anchors were checked against the pinned versions, excluding cited lemmas.
    early_result = {
        "C36": "Theorem 1.1 Let M",
        "E18": "Main Results",
        "L13": "Main Result",
        "L14": "Theorem 1. Let F",
    }.get(i)
    if early_result:
        core = next(line.page for line in lines if line.text.startswith(early_result))
    shares = {k + "_share_pct": pct(v, n) for k, v in budget.items()}
    if "R" in codes:
        placement = (
            "early"
            if codes[0] == "R"
            else "late"
            if re.fullmatch("D+M?X*", codes.split("R")[1])
            else "mid"
        )
    else:
        placement = (
            "integrated_inline"
            if SLOT_RULES[-1][1].search(intro_text)
            else "none_methods"
        )
    compressed = re.sub(
        r"(.)\1+", r"\1", codes.translate(str.maketrans("BTP", "MMM")).replace("X", "")
    )
    if compressed == "EDM":
        kind = "nature_narrative_results_discussion_methods"
    elif re.search("B.*T.*P", codes):
        kind = "theory_intro_prelim_theorems_proofs"
    elif compressed == "MED":
        kind = "intro_method_exp_conc_no_separate_rw"
    else:
        kind = "intro_" + "_".join(
            dict(M="method", E="exp", D="conc", R="related")[x] for x in compressed
        )
    return dict(
        appendix_page_numbers=app,
        appendix_pages=len(app),
        appendix_ratio_pct=pct(len(app), total),
        has_appendix_pct=flag(app),
        section_count_main=sum(
            not s["inferred"] and s["role"] != "other" for s in sequence
        ),
        section_sequence=sequence,
        structure_archetype=kind,
        related_work_placement=placement,
        first_core_contribution_page=core,
        first_core_contribution_page_frac=(pages.index(core) + 1) / len(pages)
        if core in pages
        else None,
        section_budget_pct=shares,
        **shares,
    )


def fivegrams(t):
    tokens = WORD.findall(t.casefold())
    return [tuple(tokens[k : k + 5]) for k in range(len(tokens) - 4)]


def caption_metrics(texts, body):
    grams = set(fivegrams(body))
    capgrams = [g for t in texts for g in fivegrams(t)]
    hits = sum(g in grams for g in capgrams)
    panels = sum(
        bool(re.search(r"\(a\).*\(b\)|\bleft\b.*\bright\b|\ba, .*\bb, ", t, re.I))
        for t in texts
    )
    takeaways = sum(
        bool(
            re.search(
                r"\b(?:show(?:s|ing)?|suggests?|indicat(?:e|es|ing)|demonstrates?|illustrates?|reveals?|outperforms?|improv\w*|decreas\w*|increas\w*|higher|lower|better|worse|faster|achieves?|observe|notice|note that|compared (?:to|with)|whereas|unlike|leads? to)\b",
                t,
                re.I,
            )
        )
        for t in texts
    )
    return dict(
        multipanel_figure_pct=pct(panels, len(texts)),
        caption_takeaway_rate_pct=pct(takeaways, len(texts)),
        caption_5gram_matches=hits,
        caption_5gram_total=len(capgrams),
        caption_body_overlap_pct=pct(hits, len(capgrams)),
    )


def rhetoric(body, abstract, intro, lines, n):
    quantitative = re.search(
        r"\b\d+(?:[.,]\d+)?\s*(?:%|×|x\b|fold\b|points?\b|times\b|BLEU\b|dB\b)|\b(?:accuracy|error|score|FID|BLEU|achiev\w*|outperform\w*|improv\w*|reduc\w*)\b[^.!?]{0,52}?\b\d+\.\d+",
        abstract,
        re.I,
    )
    contrast = re.search(
        r"\b(?:however|yet|but|despite|unlike|while)\b", abstract, re.I
    )
    raw = "\n".join(line.text for line in lines)
    return dict(
        abstract_words=words(abstract) or None,
        abstract_sentences=len(sentences(abstract)) or None,
        abstract_has_quant_result_pct=flag(quantitative) if abstract else None,
        abstract_has_contrast_turn_pct=flag(contrast) if abstract else None,
        intro_has_roadmap_pct=flag(SLOT_RULES[0][1].search(intro)),
        intro_has_contribution_bullets_pct=flag(
            re.search(
                r"(?:contributions?|we (?:make|summarize)|our (?:results|findings)|as follows)[^•]{0,280}(?:•|▪|◆|\([1i]\)|\b1\.\s+[A-Z])",
                intro,
                re.I,
            )
        ),
        explicit_limitations_pct=flag(
            re.search(
                r"\b(?:limitations?|limitations and future work|failure modes?|caveats?|limited to|beyond the scope|does not generalize|remains unclear|we leave .{1,55} future work)\b",
                body,
                re.I,
            )
            or re.search(r"^(?:\d+\.?\s+)?Scope\b", raw, re.M)
        ),
        has_algorithm_box_pct=flag(
            re.search(
                r"^Algorithm\s*\d+\b(?!\s+(?:is|shows|gives|describes|presents|in|and|can|of|for)\b)",
                raw,
                re.M | re.I,
            )
        ),
        theorem_env_count_main=len(
            set(
                re.findall(
                    r"^(Theorem|Lemma|Proposition|Corollary)\s+(\d+(?:\.\d+)*[a-z]?)\b(?=[.:(\s]|$)",
                    raw,
                    re.M,
                )
            )
        ),
        concrete_example_or_analogy_rate_pct=flag(
            re.search(
                r"\b(?:for example|for instance|as an example|consider (?:the following|a simple)|toy (?:example|problem)|analog(?:y|ous)|counterexample|imagine)\b",
                body,
                re.I,
            )
        ),
        paradox_or_puzzle_rate_pct=flag(
            re.search(
                r"\b(?:paradox\w*|puzzl\w*|counterintuitive\w*|counter-intuitive\w*|contrary to|unexpected\w*|surprisingly)\b",
                body,
                re.I,
            )
        ),
        **{
            k + "_per_1k_words": 1000
            * len(re.findall(r"\b(?:" + pattern + r")\b", body, re.I))
            / n
            for k, (_, pattern) in VOICE.items()
        },
    )


def analyze(doc, i):
    lines = extract(doc, i)
    remove_contents(lines, i)
    intro, heads = sections(lines, i)
    end = heads[0][0] if heads else None
    if intro is None or not end:
        raise ValueError(f"Missing section after Introduction in {i}")
    caps = list(captions(lines, i))
    excluded = {j for a, b, *_ in caps for j in range(a, b)}
    indexed = defaultdict(list)
    for j, line in enumerate(lines):
        indexed[line.page].append((j, line))
    figures = {}
    tables = {}
    boxes = defaultdict(list)
    components = {}
    for a, b, kind, num, cap in caps:
        pg = lines[a].page
        if kind == "table":
            tables[num] = pg
            continue
        page = doc[pg - 1]
        if pg not in components:
            components[pg] = graphics(page)
        others = [box for x, _, _, _, box in caps if x != a and lines[x].page == pg]
        prose = [
            line.box
            for j, line in indexed[pg]
            if j not in excluded
            and len(line.text) > 48
            and words(line.text) >= 8
            and line.size >= 9.4
        ]
        box = figure_box(page.rect, components[pg], cap, others, prose)
        if i == "N16" and pg in {5, 11, 13}:
            box = (
                None  # Vertical caption. Do not infer geometry from horizontal layout.
            )
        if i == "N11" and num in {"2", "3", "4", "5"}:
            # Full-page plate immediately before the corresponding legend.
            pg -= 1
            page = doc[pg - 1]
            box = max(
                (fitz.Rect(im["bbox"]) & page.rect for im in page.get_image_info()),
                key=lambda r: r.get_area(),
            )
        if box:
            boxes[pg].append(box)
        figures[num] = dict(
            page=pg,
            caption_page=lines[a].page,
            caption_words=words(CAP.sub("", join(lines[a:b]))),
            bbox_pt=list(box) if box else None,
            area_pct=pct(box.get_area(), page.rect.get_area()) if box else None,
            width_pct=pct(box.width, page.rect.width) if box else None,
        )
    # Estimate prose font from alphabetic content, not ticks or equation fragments.
    sizes = Counter()
    for line in lines:
        if len(line.text) > 35:
            sizes[round(line.size)] += len(line.text)
    base = (
        sizes.most_common(1)[0][0] if sizes else st.median(line.size for line in lines)
    )
    running = Counter(
        line.text for line in lines if line.box.y0 < 92 and len(line.text) > 5
    )
    visible = []
    eq = {}
    positions = {}
    context = ""
    for j, line in enumerate(lines):
        if (
            (line.box.y0 < 92 and running[line.text] >= 3)
            or j in excluded
            or any(
                b.contains(
                    fitz.Point(
                        (line.box.x0 + line.box.x1) / 2, (line.box.y0 + line.box.y1) / 2
                    )
                )
                for b in boxes[line.page]
            )
        ):
            continue
        m = EQUATION.fullmatch(line.text)
        if m and (
            line.box.x0 > doc[line.page - 1].rect.width * 0.28 or line.box.x0 < 115
        ):
            positions[m[1]] = len(visible)
            eq[m[1]] = bool(MOTIVE.search(context) or next(markers(context), None))
            continue
        if (
            line.size < base * 0.925
            or not re.search("[a-zA-Z]{2,}", line.text)
            or re.match(r"^(?:https?://|\d+(?:st|th|nd|rd) Conference on)", line.text)
        ):
            continue
        visible.append((j, line))
        context = (context + " " + line.text)[-250:]
    body = join(line for _, line in visible)
    n = words(body)
    intro_lines = [line for j, line in visible if intro is not None and intro < j < end]
    paras = paragraphs(intro_lines)
    intro_text = " ".join(paras)
    ni = words(intro_text)
    first = offset(intro_text, next(markers(intro_text), None))
    visual = offset(intro_text, VISUAL.search(intro_text))
    intro_pages = sorted({line.page for line in intro_lines})
    f1 = figures.get("1", figures.get("1.1", {}))
    areas = [f["area_pct"] for f in figures.values() if f["area_pct"] is not None]
    nf = len(figures)
    drought = run = 0
    occupied = {f["page"] for f in figures.values()} | set(tables.values())
    # Ignore running titles on an otherwise reference-only page.
    pages = sorted(
        occupied
        | {line.page for _, line in visible}
        | {f["caption_page"] for f in figures.values()}
    )
    for pg in pages:
        run = 0 if pg in occupied else run + 1
        drought = max(run, drought)
    bridges = []
    for (start, a), (b, _) in zip(heads, heads[1:] + [(len(lines), 0)]):
        if re.search(r"acknowledg(e)?ments?", join(lines[start:a]), re.I):
            continue
        opening = " ".join(
            sentences(join(line for j, line in visible if a <= j < b))[:2]
        )
        if opening:
            bridges.append(
                bool(
                    next(markers(opening), None)
                    or MOTIVE.search(opening)
                    or BRIDGE.search(opening)
                )
            )
    sentences_main = sentences(body)
    lengths = [words(s) for s in sentences_main]
    events = list(markers(body))
    # Bucket by the word bearing the marker. Do not lose a phrase across a cut.
    cuts = [n * k // 5 for k in range(6)]
    counts = [0] * 5
    for m in events:
        pos = offset(body, m)
        counts[next(k for k in range(5) if pos < cuts[k + 1])] += 1
    curve = [1000 * c / (cuts[k + 1] - cuts[k]) for k, c in enumerate(counts)]
    abstract = abstract_text(lines, i, intro)
    captions_text = [
        CAP.sub("", join(lines[a:b])) for a, b, kind, _, _ in caps if kind == "figure"
    ]
    unpacked = sum(
        bool(
            re.search(
                r"\b(?:where|intuitively|measures?|denotes?|means?|captures?|represents?|corresponds? to)\b",
                join(line for _, line in visible[k : k + 8])[:250],
                re.I,
            )
        )
        for k in positions.values()
    )
    return dict(
        **anatomy(i, lines, intro, heads, visible, pages, len(doc), n, ni, intro_text),
        **rhetoric(body, abstract, intro_text, lines, n),
        **caption_metrics(captions_text, body),
        intro_has_teaser_fig_pct=flag(f1.get("page") in (1, 2)),
        equations_per_1k_words=1000 * len(eq) / n,
        equation_post_unpacking_pct=pct(unpacked, len(eq)),
        para_words_median=st.median(
            words(p) for p in paragraphs(line for _, line in visible)
        ),
        main_body_words=n,
        main_body_pages=len(pages),
        body_page_numbers=pages,
        intro_pages=intro_pages,
        intro_total_words=ni or None,
        intro_paragraph_count=len(paras) or None,
        intro_avg_para_words=ni / len(paras) if paras else None,
        first_tension_word_offset=first,
        first_tension_intro_pct=pct(first, ni) if first is not None else None,
        first_visual_ref_word_offset=visual,
        intro_slots_pct=slot_shares(paras),
        main_body_figures=nf,
        main_body_tables=len(tables),
        fig1_page=f1.get("page"),
        fig1_in_intro=bool(
            f1
            and (
                f1["page"] in intro_pages
                or re.search(r"\bfig(?:ure)?s?\.?\s*1\b", intro_text, re.I)
            )
        ),
        fig1_area_pct=f1.get("area_pct"),
        fig1_width_pct=f1.get("width_pct"),
        avg_fig_area_pct=st.mean(areas) if areas else None,
        figures=figures,
        tables=tables,
        caption_words_median=st.median(f["caption_words"] for f in figures.values())
        if nf
        else None,
        words_per_figure=n / nf if nf else None,
        pages_per_figure=len(pages) / nf if nf else None,
        max_visual_drought_pages=drought,
        tension_per_1k_words=1000 * len(events) / n,
        explicit_questions_main=sum(
            any(m[0] == "?" for m in markers(s)) for s in sentences_main
        ),
        section_bridge_rate_pct=pct(sum(bridges), len(bridges)),
        section_openings=len(bridges),
        equation_count_main=len(eq),
        equation_pre_motivation_pct=pct(sum(eq.values()), len(eq)),
        short_punch_sentence_pct=pct(sum(x <= 12 for x in lengths), len(lengths)),
        long_sentence_pct=pct(sum(x >= 35 for x in lengths), len(lengths)),
        sentence_length_cv=st.pstdev(lengths) / st.mean(lengths),
        act_tension_curve=curve,
        act_marker_counts=counts,
        sentence_count=len(lengths),
    )


def write_json(path, data):
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def measure():
    records = catalogs()
    batch_manifest = CACHE / "batch100" / "manifest_batch100.json"
    pin = "eccc57f98ac24a743414e7075be4a1b0137a408cf9567ac9667782d21bade36b"
    raw = batch_manifest.read_bytes()
    if digest(raw) != pin:
        raise ValueError("Unexpected batch manifest")
    rows = json.loads(raw)
    # The manifest contains one exact duplicate of E50. Retain it in the
    # audit trail, then add the independent Nature source from the local library.
    alias = next(item for item in rows if item["id"] == "N21")
    records["N21"] = dict(
        records["E50"],
        id="N21",
        source_url=alias["source_url"],
        group=alias["group"],
        duplicate_of="E50",
        status="duplicate",
        source_version="1711.10561v1",
        venue="arXiv",
    )
    if len(rows) != 57 or {r["id"] for r in rows} != {
        i for i in records if i.startswith(("C", "N")) and i != "N24"
    }:
        raise ValueError("Batch membership mismatch")
    for item in rows:
        r = records[item["id"]]
        if (
            item["sha256"] != r["pdf_sha256"]
            or item["group"] != r["group"]
            or item["source_url"] != r["source_url"]
        ):
            raise ValueError(f"Source drift: {r['id']}")
    files, missing = sources(records)
    if "N21" not in files:
        raise FileNotFoundError("N21 is required to verify the duplicate alias")
    papers = {}
    manifest = []
    seen = set()
    for i, path in sorted(files.items()):
        r = records[i]
        b = path.read_bytes()
        sha = digest(b)
        alternate = i == "M01" and sha == RESNET_V1
        if r.get("status") != "dual_verified":
            if r.get("duplicate_of") and (
                sha != r["pdf_sha256"]
                or sha != records[r["duplicate_of"]]["pdf_sha256"]
            ):
                raise ValueError(f"Unconfirmed duplicate: {i}")
            if r.get("duplicate_of"):
                with fitz.open(stream=b, filetype="pdf") as doc:
                    verify_identity(doc, r)
            continue
        if sha in seen or (not alternate and sha != r["pdf_sha256"]):
            raise ValueError(f"Duplicate or unverified PDF {i}: {sha}")
        seen.add(sha)
        with fitz.open(stream=b, filetype="pdf") as doc:
            if "source_version" in r:
                verify_identity(doc, r)
            check_profile(doc, i)
            result = analyze(doc, i)
            meta = {
                k: r[k]
                for k in ("id", "title", "venue", "year", "status", "source_url")
            }
            if "source_version" in r:
                meta.update(source_version=r["source_version"], code=r["code"])
            if alternate:
                meta.update(
                    source_url="https://arxiv.org/pdf/1512.03385v1",
                    version_note="arXiv:1512.03385v1 (not CVF proceedings)",
                    catalog_sha256=r["pdf_sha256"],
                )
            meta.update(
                group=GROUP[i],
                sha256=sha,
                pages_total=len(doc),
                main_body_pages=result["main_body_pages"],
                cache_path=path.relative_to(CACHE).as_posix(),
            )
            manifest.append(meta)
            papers[i] = {**meta, **result}
            print(
                i,
                len(doc),
                result["intro_total_words"],
                result["main_body_figures"],
                flush=True,
            )
    if papers.keys() != GROUP.keys():
        raise ValueError(f"Missing benchmark PDFs: {GROUP.keys() - papers.keys()}")
    excluded = records.keys() - papers.keys() - {"N21"}
    provenance = dict(
        duplicate_aliases={
            i: r["duplicate_of"] for i, r in records.items() if "duplicate_of" in r
        },
        batch_manifest_sha256=pin,
        duplicate_evidence=dict(
            id="N21", sha256=alias["sha256"], source_url=alias["source_url"], kept="E50"
        ),
        supplemental_source=dict(
            id="N24",
            library_record=records["N24"]["library_record"],
            library_catalog_sha256=records["N24"]["library_catalog_sha256"],
        ),
        measured_at=datetime.now(timezone.utc).isoformat(),
        total_pdfs_measured=len(papers),
        pymupdf_version=fitz.VersionBind,
        pdf_manifest=manifest,
        excluded_non_curated_ids=sorted(excluded),
        unavailable_pdfs=missing,
        catalog_sha256=CATALOGS,
    )
    return papers, provenance


def quantile(values, q):
    if not values:
        return None
    a = sorted(values)
    pos = (len(a) - 1) * q
    lo = int(pos)
    return a[lo] + (a[min(lo + 1, len(a) - 1)] - a[lo]) * (pos - lo)


def summarize(papers, group):
    selected = {
        i: r for i, r in papers.items() if group == "overall" or r["group"] == group
    }
    rows = list(selected.values())
    n = len(rows)
    stats = {}
    for k, (label, unit) in METRICS.items():
        v = [r[k] for r in rows if r[k] is not None]
        q10, q25, med, q75, q90 = [quantile(v, x) for x in (0.1, 0.25, 0.5, 0.75, 0.9)]
        stats[k] = dict(
            n=len(v),
            q10=q10,
            q25=q25,
            median=med,
            q75=q75,
            q90=q90,
            iqr=q75 - q25 if v else None,
            mean=st.mean(v) if v else None,
            unit=unit,
            label_zh=label,
        )
    rates = dict(
        pct_fig1_page1=pct(sum(r["fig1_page"] == 1 for r in rows), n),
        pct_fig1_page1_or_2=pct(sum(r["fig1_page"] in (1, 2) for r in rows), n),
        pct_fig1_in_intro=pct(sum(r["fig1_in_intro"] for r in rows), n),
    )
    slots = norm(
        {
            k: st.median(r["intro_slots_pct"][k] for r in rows if r["intro_slots_pct"])
            for k in SLOTS
        }
    )
    curve = []
    for a in range(5):
        v = [r["act_tension_curve"][a] for r in rows]
        curve.append(
            dict(
                act=a + 1,
                label_zh=f"第{a + 1}段（{20 * a}–{20 * (a + 1)}%）",
                median_tension_per_1k=st.median(v),
                q25=quantile(v, 0.25),
                q75=quantile(v, 0.75),
            )
        )
    return dict(
        label_zh=LABELS[group],
        n=n,
        paper_ids=list(selected),
        metrics=stats,
        rates=rates,
        intro_slots_pct=slots,
        act_tension_curve=curve,
    )


# Interpretation and falsifiable editorial interventions are kept separate from
# the measurements. All numeric evidence, including examples, is interpolated.
LAW_SPECS = [
    (
        "curiosity",
        "先让读者知道哪个判断可能出错",
        "first_tension_intro_pct",
        "first_tension_word_offset",
        "E20 E42 M01",
        "先写合理预期，再给它解释不了的观察。让读者在看到方法前就能说出需要区分的两种解释。删去转折词再读一遍，若矛盾也消失，就补事实或反例。",
        "问题本身已构成明确挑战时，可直接定义对象。没有直接证据时，把冲突写成待检验的问题。",
    ),
    (
        "pull_through",
        "每节答完一个问题，再交出下一个",
        "section_bridge_rate_pct",
        "tension_per_1k_words",
        "E03 M02 L01",
        "把上节结论改写成下一节的输入。节首两句指出它尚不能排除什么，再说明本节哪项结果能排除它。五段密度用于定位值得复读的区间。",
        "连续推导由等式或引理自然衔接时，保留推导的连续性。结论已充分时直接收束。",
    ),
    (
        "introduction",
        "按理解成本分配引言篇幅",
        "intro_total_words",
        "intro_share_pct",
        "M02 E18 E03",
        "用一句话串起对象、障碍、办法和可验证结果。逐段标出删除后读者会失去的判断。相关工作只保留能改变这个判断的比较。",
        "跨领域定义、非标准假设或反例需要更多空间时，先给最小实例，再引入记号。独立综述可承接历史脉络。",
    ),
    (
        "visual_layout",
        "首图只承担一个可检验的比较",
        "fig1_width_pct",
        "fig1_area_pct",
        "M01 M02 L17",
        "先写图注的结论，再决定并排还是上下排。固定可比尺度，指出横纵轴、对照和最关键的差异。按最终版面缩放，检查读者能否辨认差异及不确定性。",
        "量词或极端情形决定结论时，用反例或精确命题。投影会掩盖假设时可完全省图。",
    ),
    (
        "visual_rhythm",
        "让读者在记忆负担最高处看到证据",
        "words_per_figure",
        "max_visual_drought_pages",
        "E09 E13 L17",
        "圈出最长无图表区间，找出需要跨页记住的变量和对照。需要比较精确值就放表，需要看趋势就画图，只需一次代入就写算例。",
        "单条证明可保持无图。图表不能减少回读时，删掉重复面板，保留精确的交叉引用。",
    ),
    (
        "formula_rhythm",
        "把推导目标放在符号之前，把推论放在符号之后",
        "equation_pre_motivation_pct",
        "short_punch_sentence_pct",
        "E02 E13 M02",
        "先说明需要控制的量及原因，再给式子。式后用一句话指出哪一项改变了判断。长句容纳不可分割的条件，短句落下可复述的结论。",
        "同一目的下连续变形只需在开头交代一次。拆句会改变否定范围、量词或概率条件时保留完整句。",
    ),
]


def laws(groups, papers):
    def fact(k, v):
        label, unit = METRICS[k]
        return f"{label} {v:.2f} {unit}" if v is not None else f"{label}缺测"

    def med(g, k):
        m = g["metrics"][k]
        return fact(k, m["median"]) + f"（n={m['n']}）"

    out = []
    for num, (dim, title, x, y, examples, why, exception) in enumerate(LAW_SPECS, 1):
        overall = groups["overall"]
        headline = "中位数 " + "，".join(med(overall, k) for k in (x, y))
        if dim == "pull_through":
            headline += (
                "。五等分密度中位数 "
                + " / ".join(
                    f"{a['median_tension_per_1k']:.2f}"
                    for a in overall["act_tension_curve"]
                )
                + " 次/千词"
            )
        if dim == "visual_layout":
            headline += f"。首图落在前两页的论文占 {overall['rates']['pct_fig1_page1_or_2']:.2f}%（全组 n={overall['n']}）"
        variations = {
            g: "中位数 " + med(d, x) + "，" + med(d, y)
            for g, d in groups.items()
            if g != "overall"
        }
        proofs = [
            dict(
                id=i,
                title=papers[i]["title"],
                metric_fact_zh="，".join(fact(k, papers[i][k]) for k in (x, y)),
            )
            for i in examples.split()
            if i in papers and all(papers[i][k] is not None for k in (x, y))
        ]
        out.append(
            dict(
                id=f"BP{num:02d}",
                dimension=dim,
                title_zh=title,
                headline_stat=headline,
                mechanism_zh=why,
                paper_type_variations=variations,
                exemplar_proofs=proofs,
                when_to_break_law_zh=exception,
            )
        )
    return out


METHOD = {
    "summary_zh": "逐篇核对 SHA-256，按 PDF 内容流顺序提取英文文本与几何信息。每篇等权，按主要研究问题分入一个组。分位数在排序后以 (n−1)p 线性插值，缺测不补零。每项 n 为实际有效篇数。",
    "caveats_zh": [
        "版本以实际 PDF 为准。新增样本的 dual_verified 表示源文件指纹和首页身份两项核验，不代表两位独立审稿人。期刊关联组包含预印本、前身工作和技术报告，不能用来估计期刊排版偏好。",
        "附录按人工核对的物理页区间计入文内附录及补充材料，分母为文件总页数。仅列文献的尾页不计。共享边界页可同时含正文和附录。独立的文后 Methods 在 N09、N16、N19 接回正文。",
        "逐篇按同级标题主导功能标注。预备、证明、定理计入方法与理论。核心位置取首个方法、定理、证明或结果节在正文页序列中的一基页次除以正文页数。C36、E18、L13、L14 按引言中更早的主结果定位。独立标题数排除致谢等和推断出的段落转折。摘要、题名及未分配内容使五项份额之和可低于 100%。",
        "比例事件按篇记 0 或 100，汇总用有效篇均值。摘要定量标记匹配百分比、倍数、分值或结果词附近的小数。C18、M13 无独立摘要。举例、悖论、局限、导览及贡献列表均按词法线索估计。",
        "多面板按图注的成对标记，解读按比较或趋势动词。重合率以去除编号的图注连续五词串次数为分母，统计在去图注正文出现的比例，忽略大小写和标点。式后在随后最多八行、250 字符内找释义词。无相应分母记缺测。",
        "算法以编号标签近似，定理类计独立编号的定理、引理、命题及推论。语态和措辞用英语词表及句式估计，无法判定语法、动机、证据质量或抄袭。",
        "仅 dual_verified 进入标准，包括经典与获奖作品。策展样本没有普通论文对照，不能推断获奖因果、最优值或录用概率。M01 若用 arXiv v1，清单另列该版本哈希。",
        "正文从首页至参考文献、附录或补充材料标题前，含题名、摘要和致谢。按含正文的物理页计数。Shannon 两期合刊跳过中间附录，从 Part III 接续。引言按标题或核查过的开场段界定，N11、N19、N24 的隐含转折另有标记。N24 在期刊文献后接回 Methods，排除数据与代码声明及报告表。",
        "NFKC 规范化，合并跨行断词，按字母数字词计数。滤除图表标题块、已定位图内标签、小字号及独立数学碎片。PDF 分栏、脚注、表格单元、公式、图内文字和跨页断段仍会引入误差。",
        "引言偏移从 0 开始，问号计在前一词。按文本块、缩进和句末标点估段。各句依次匹配路线、张力、贡献、机制、相关工作，其余归背景。按词加权后逐槽取各篇中位数，再归一化。零中位数不表示无人使用。",
        "图表按不同编号的图注、表题计，正文提及不计为落图。N11 跨页图版按图像所在页计，图注页另记。图一在引言指图注与引言同页或引言提及图一。三项首图比例均以全组为分母。图注词数不含编号标签。",
        "将栅格图与经裁剪的矢量绘图簇在图注上方或侧边合并，按外接矩形占整页宽度和面积计算，含面板间空隙。多栏、多面板与重叠图可能错配。无法定位记缺测，均值仅用可测图。",
        "张力为词表命中次数，问句按带问号的文本句估计。五段按正文词数均分。节首两句匹配问题、动机、转折或前指。独立括号编号估算公式，向前查找 250 个正文字符的动机或转折。词法信号不能判定真实读者体验。",
        "短句≤12词，长句≥35词，CV 为句长总体标准差除以均值。缩写、引用和公式会影响分句。中文稿应对照功能与相对位置，不能直接套用英文词数。",
    ],
}


# Interpretations are authored here. Re-check both cited page anchors on replay.
PROFILE_NOTES = {
    "N24": (
        "AlphaFold 2",
        2,
        "In CASP14, AlphaFold structures",
        5,
        "Ablation results",
        "Nature 正文先用 CASP14 盲测与较新的 PDB 样本检查精度，再展开网络、消融和适用边界。讨论之后列方法。",
        "图 1 与图 2 分别处理竞争与外推，图 4a 追问哪些部件有贡献，图 5 检查输入条件。把一个总判断拆成四种证据。",
    ),
    "M01": (
        "ResNet",
        1,
        "training error",
        8,
        "1202",
        "先把深网训练误差更高的反常结果放在首页，再引出残差路径。",
        "末尾回看超深模型，把优化可行与测试泛化分开。写失败例时沿用首图的比较轴。",
    ),
    "M02": (
        "Attention",
        2,
        "sequential",
        6,
        "maximum path length",
        "引言将顺序依赖写成并行化的具体障碍，架构图之后才集中比较代价。",
        "表 1 分列路径、串行步骤和单层复杂度。每一种更快都应有自己的成本单位。",
    ),
    "M03": (
        "GAN",
        1,
        "counterfeit",
        5,
        "global minimum",
        "用造假者与鉴别者建立动机，接着用双人目标和算法固定双方动作。",
        "定理给出理想准则的极小值。类比到目标函数为止，训练是否收敛要另给证据。",
    ),
    "C11": (
        "ControlNet",
        1,
        "zero convolution",
        3,
        "locked",
        "首图先让读者看同一条件如何约束输出，随后把网络拆成冻结与可训练两支。",
        "图 2 让读者沿箭头检查初始化时新增路径的作用。用初始状态解释设计，再问训练改变了什么。",
    ),
    "C12": (
        "NeRF",
        1,
        "ray",
        5,
        "rendering",
        "从一个视点的一条光线切入，把场的输入输出接到渲染过程。",
        "图 2 沿采样、查询、合成组织操作。写公式时让每个被积量对应图里一个可指认的对象。",
    ),
    "C17": (
        "VAR",
        2,
        "next-scale",
        11,
        "ablation study",
        "先在图 2 并排改变预测单位，再进入多尺度表示和训练方案。",
        "消融表把整套系统拆回可检验的选择。用同一术语贯穿示意图、方法和比较行。",
    ),
    "C21": (
        "GPT-3",
        4,
        "few-shot",
        29,
        "contamination",
        "先按示例数定义测试协议，跨任务报告成绩之后再单列测试集污染。",
        "污染会改变少样本成绩的解释。给替代解释独立篇幅，定义、结果与威胁互相指回。",
    ),
    "C34": (
        "Benign Overfitting",
        1,
        "effective rank",
        5,
        "Theorem 4",
        "把插值为何可能无害转写成协方差谱问题，定义风险和两类有效秩后给主定理。",
        "先让读者知道哪段谱控制判断，再进入证明。保留最小范数与线性回归条件。",
    ),
    "N01": (
        "AlphaFold-Multimer",
        1,
        "stoichiometry",
        7,
        "stoichiometry",
        "开篇把复合物的已知化学计量写进问题定义，再区分不同界面。",
        "讨论回到输入假设可能失准的情形。借鉴这条首尾呼应，勿混同单链 AlphaFold 2。",
    ),
    "N06": (
        "GraphCast",
        1,
        "05:45",
        8,
        "cyclone",
        "用博洛尼亚清晨一次业务预报引入时间约束。写完验证协议和总体技巧评分，再切到极端事件。",
        "图 3 把平均分拆成有实际后果的事件。场景引出的决策，结尾要用同尺度证据回答。",
    ),
    "N07": (
        "NeuralGCM",
        8,
        "physical consistency",
        11,
        "decadal",
        "训练之后分别追问天气精度、物理一致性和气候模拟。",
        "从个例到年代际模拟时重述评价尺度。短期准确不能自行推出长期稳定。",
    ),
    "N08": (
        "MuZero",
        1,
        "reward",
        4,
        "policy, value",
        "摘要先列规划所需的预测量，再展开算法与跨领域结果。",
        "在树搜索节点重新点名这些量。把抽象模块的职责写成下游操作实际要读的输入。",
    ),
    "N09": (
        "DreamerV3",
        1,
        "single configuration",
        2,
        "diamonds",
        "用共同配置界定跨任务承诺，首页总览之后给出钻石收集这一可复述目标。",
        "具体里程碑让长时程难度可感。用汇总图约束个例的代表性，并交代任务细节。",
    ),
    "N10": (
        "DeepSeek-R1",
        2,
        "readability",
        6,
        "cold-start",
        "先展示 R1-Zero，再用可读性与语言混杂解释后续训练为什么增加冷启动阶段。",
        "把上一阶段留下的可观察问题放到下一节开头。多阶段结果须按实际对照解释。",
    ),
    "N11": (
        "RFdiffusion",
        5,
        "experimental characterization",
        7,
        "motif scaffolding",
        "从无条件任务推到更受约束的功能任务，讨论之后集中列图。",
        "区分计算筛选与实验表征。每次任务升级时说明上一项证据还不能回答什么。",
    ),
    "N14": (
        "Double Descent",
        3,
        "interpolation threshold",
        7,
        "decision trees",
        "图 1 把两个看似矛盾的风险趋势放回插值阈值两侧，再跨模型族核查。",
        "转入树模型时重新提出曲线是否保持。读者先有可被下一组数据推翻的预测。",
    ),
    "N19": (
        "AlphaZero",
        4,
        "second per move",
        15,
        "minute per move",
        "从棋类专用知识引到共享算法。学习曲线和比赛表回答不同问题，方法置于文献之后。",
        "图 1 每步一秒，对局评测每步一分钟，各游戏分别训练。将这些条件前移，避免把共享程序误读成共享权重。",
    ),
}


def check_profile(doc, i):
    if i not in PROFILE_NOTES:
        return
    _, p, a, q, b, *_ = PROFILE_NOTES[i]
    for page, term in ((p, a), (q, b)):
        text = " ".join(
            unicodedata.normalize("NFKC", doc[page - 1].get_text()).split()
        ).replace("- ", "")
        if term.lower() not in text.lower():
            raise ValueError(f"Missing close-read anchor {i} p.{page}: {term}")


def profiles(papers):
    result = {}
    for i, (name, p, a, q, b, structure, craft) in PROFILE_NOTES.items():
        r = papers[i]
        result[i] = dict(
            name=name,
            group=r["group"],
            title=r["title"],
            in_pdf_sample=True,
            source_url=r["source_url"],
            anchors=[dict(page=p, term=a), dict(page=q, term=b)],
            structure_zh=structure,
            craft_zh=craft,
            archetype=r["structure_archetype"],
        )
    return result


def distill(g, papers):
    rows = [papers[i] for i in g["paper_ids"]]

    def distribution(key, labels=()):
        counts = Counter(r[key] for r in rows)
        return {
            label: pct(counts[label], len(rows))
            for label in sorted(set(counts) | set(labels))
        }

    m = g["metrics"]
    rates = {k: m[k]["mean"] for k in FLAGS}
    structural = dict(
        n=len(rows),
        **{k: rates[k] if k in FLAGS else m[k] for k in STRUCT_KEYS},
        section_budget_pct={k: m[k] for k in BUDGET_KEYS},
        structure_archetypes=distribution("structure_archetype"),
        related_work_placement=distribution("related_work_placement", PLACEMENTS),
    )
    craft = dict(
        n=len(rows),
        **{k: rates.get(k, m[k]) for k in m if k not in STRUCT_KEYS},
        valid_n={k: v["n"] for k, v in m.items()},
        intro_slots=g["intro_slots_pct"],
        act_tension_curve=g["act_tension_curve"],
    )
    return structural, craft


def build():
    papers, provenance = measure()
    groups = {g: summarize(papers, g) for g in LABELS}
    summaries = {k: distill(g, papers) for k, g in groups.items()}
    data = dict(
        corpus=dict(
            n=len(papers),
            track_counts={k: g["n"] for k, g in groups.items() if k != "overall"},
        ),
        metrics=groups["overall"]["metrics"],
        intro_slots=groups["overall"]["intro_slots_pct"],
        tracks={k: g for k, g in groups.items() if k != "overall"},
        deep_craft_profiles=profiles(papers),
        structural_laws={k: s[0] for k, s in summaries.items()},
        craft_laws={k: s[1] for k, s in summaries.items()},
        schema_version="1.0",
        provenance=provenance,
        method=METHOD,
        groups=groups,
        papers=papers,
        core_laws=laws(groups, papers),
    )
    write_json(OUT, data)
    sys.path.insert(0, str(REPO))
    from paperstudio.corpus.benchmarks import render_handbook

    (REPO / "BEST_PAPER_WRITING_STANDARD.zh-CN.md").write_text(
        render_handbook(json.loads(OUT.read_bytes())), encoding="utf8", newline="\n"
    )


if __name__ == "__main__":
    # Delegate cleanly to the unified Schema 2.1 builder so running this script never downgrades to Schema 1.0
    from scripts.build_empirical_standard_v7 import main as _build_unified_v71

    _build_unified_v71()
