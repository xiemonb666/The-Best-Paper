"""Rebuild the benchmark and handbook from pinned local PDFs (Python 3.11+, PyMuPDF).

Run python scripts/measure_best_paper_laws.py from the checkout. Only missing
landmarks are fetched. Non-curated measurements stay in the sibling scratch cache.
"""

from __future__ import annotations

import hashlib
import json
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
CACHE = REPO.parent / "_exemplar_cache_scratch"
OUT = DATA / "best_paper_empirical_laws.json"
CATALOGS = {
    "exemplars_v4": "e1c4e4f2bf83789b7fdfa8dea9e7cb14a29fb7c0508d466a09c62aca2e9852ed",
    "exemplars_codex_v4": "e3759744edd534ab498cca2260777c594585e88ebc2af9c415bf51dae0cf1656",
    "exemplars_latest_2025_2026": "7ab2ad45a6afdc85b50de21fbabeeb23a0aab7d9ebc3a82ba06abc85ce84aadd",
    "exemplars_landmarks_v5": "a638700c598560ab6620f4654d0819c8208e61ddaad9c99d467d5d28c378fe98",
    "curation_rejections": "7314883812a8e228cc3537eedea986758f6f835e3fe76398d106395814b80292",
    "curation_rejections_2025_2026": "f927570a13fd2a6f3083c2289820825085755380bb6166b534d6874f28ac24c6",
}
RESNET_V1 = "1e0651b6810ecba34a3dbc5b5b0209226f889004607c1f203540a48d64e5a93a"
LABELS = dict(
    overall="全样本",
    theory="理论",
    architecture_mechanism="架构与机制",
    generative_vision="生成与视觉",
    llm_rl_empirical="语言模型、强化学习与实证",
)
# Primary research question, fixed before computing distributions. One vote per paper.
MEMBERS = {
    "theory": "E04 E13 E18 E20 E22 E23 E27 E28 L01 L13 L14 M13",
    "architecture_mechanism": "E01 E03 E06 E11 E12 E30 E31 E40 E42 E44 E47 E48 E50 L08 L19 M01 M02 M08 M09",
    "generative_vision": "E02 E05 E09 E14 E15 E16 E34 E36 E41 L10 L17 L18 M03",
    "llm_rl_empirical": "E07 E08 E10 E38 E39 L03 L07 M05 M06",
}
GROUP = {i: g for g, ids in MEMBERS.items() for i in ids.split()}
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
        b = (DATA / (name + ".json")).read_bytes()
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
    for pat in ("E*.pdf", "latest_2025_2026/L*.pdf", "landmarks/*.pdf"):
        for path in sorted(CACHE.glob(pat)):
            m = re.match(r"([ELM]\d+)\b", path.stem.replace("_", " "))
            if not m or m[1] not in records:
                raise ValueError(f"Uncatalogued PDF: {path}")
            i = m[1]
            if i in files and digest(path.read_bytes()) != digest(
                files[i].read_bytes()
            ):
                raise ValueError(f"Conflicting PDFs for {i}")
            files[i] = path
    for i, r in records.items():
        if i in files:
            continue
        if not i.startswith("M"):
            raise FileNotFoundError(r["code"])
        path = CACHE / "landmarks" / (r["code"] + ".pdf")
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
    for p in doc:
        for k, block in enumerate(
            p.get_text("dict", flags=fitz.TEXTFLAGS_TEXT)["blocks"]
        ):
            for line in block["lines"]:
                spans = line["spans"]
                t = unicodedata.normalize(
                    "NFKC", "".join(s["text"] for s in spans)
                ).strip()
                box = fitz.Rect(line["bbox"])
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
                if re.fullmatch(
                    r"(?:(?:\d+|[IVX]+)\.?\s+)?(?:references|bibliography|appendix|appendices|supplementary materials?|supplemental materials?)",
                    t,
                    re.I,
                ) and not (i in {"E33", "L13"} and p.number < 3):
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
    return intro, found


CAP = re.compile(
    r"^(fig(?:ure)?\.?|table)\s*(\d+(?:\.\d+)?)\s*(?:[:.|—–-](?=\s|[A-Z(]|$)|$)", re.I
)


def captions(lines, i):
    seen = set()
    for j, line in enumerate(lines):
        m = CAP.match(line.text)
        if not m and i == "E32":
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
                or n.box.y0 < box.y0 - 2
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


def analyze(doc, i):
    lines = extract(doc, i)
    intro, heads = sections(lines, i)
    end = heads[0][0] if heads else None
    if intro is not None and not end:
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
        if box:
            boxes[pg].append(box)
        figures[num] = dict(
            page=pg,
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
    f1 = figures.get("1", {})
    areas = [f["area_pct"] for f in figures.values() if f["area_pct"] is not None]
    nf = len(figures)
    drought = run = 0
    occupied = {f["page"] for f in figures.values()} | set(tables.values())
    # Ignore running titles on an otherwise reference-only page.
    pages = sorted(occupied | {line.page for _, line in visible})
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
    return dict(
        main_body_words=n,
        main_body_pages=len(pages),
        body_page_numbers=pages,
        intro_pages=intro_pages,
        intro_total_words=ni or None,
        intro_share_pct=pct(ni, n) if ni else None,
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
    files, missing = sources(records)
    papers = {}
    excluded = {}
    manifest = []
    seen = set()
    for i, path in sorted(files.items()):
        r = records[i]
        b = path.read_bytes()
        sha = digest(b)
        alternate = i == "M01" and sha == RESNET_V1
        if sha in seen or (not alternate and sha != r["pdf_sha256"]):
            raise ValueError(f"Duplicate or unverified PDF {i}: {sha}")
        seen.add(sha)
        with fitz.open(stream=b, filetype="pdf") as doc:
            result = analyze(doc, i)
            if r.get("status") != "dual_verified":
                excluded[i] = dict(sha256=sha, decision=r["decision"], **result)
                continue
            meta = {
                k: r[k]
                for k in ("id", "title", "venue", "year", "status", "source_url")
            }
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
    write_json(CACHE / "non_curated_measurements.json", excluded)
    provenance = dict(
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
        "仅 dual_verified 进入标准，包括经典与获奖作品。策展样本没有普通论文对照，不能推断获奖因果、最优值或录用概率。M01 若用 arXiv v1，清单另列该版本哈希。",
        "正文从首页至参考文献、附录或补充材料标题前，含题名、摘要和致谢。按含正文的物理页计数。Shannon 两期合刊跳过中间附录，从 Part III 接续。引言取明示标题至下一同级标题，缺少明示引言则缺测。",
        "NFKC 规范化，合并跨行断词，按字母数字词计数。滤除图表标题块、已定位图内标签、小字号及独立数学碎片。PDF 分栏、脚注、表格单元、公式、图内文字和跨页断段仍会引入误差。",
        "引言偏移从 0 开始，问号计在前一词。按文本块、缩进和句末标点估段。各句依次匹配路线、张力、贡献、机制、相关工作，其余归背景。按词加权后逐槽取各篇中位数，再归一化。零中位数不表示无人使用。",
        "图表按不同编号的图注、表题计，正文提及不计为落图。图一在引言指图注与引言同页或引言提及图一。三项首图比例均以全组为分母。图注词数不含编号标签。",
        "将栅格图与经裁剪的矢量绘图簇在图注上方或侧边合并，按外接矩形占整页宽度和面积计算，含面板间空隙。多栏、多面板与重叠图可能错配。无法定位记缺测，均值仅用可测图。",
        "张力为词表命中次数，问句按带问号的文本句估计。五段按正文词数均分。节首两句匹配问题、动机、转折或前指。独立括号编号估算公式，向前查找 250 个正文字符的动机或转折。词法信号不能判定真实读者体验。",
        "短句≤12词，长句≥35词，CV 为句长总体标准差除以均值。缩写、引用和公式会影响分句。中文稿应对照功能与相对位置，不能直接套用英文词数。",
    ],
}


def build():
    papers, provenance = measure()
    groups = {g: summarize(papers, g) for g in LABELS}
    data = dict(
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
    build()
