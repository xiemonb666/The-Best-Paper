"""PDF measurements shared by manuscript audits and offline corpus builders.

Captions, sections and equations come from the same coordinate-anchored blocks
as editable PDF reconstructions. The legacy caption_words field counts lexical
tokens in the whole labelled block. New dual counts exclude the figure label.
"""

from __future__ import annotations

import hashlib
import re
import statistics
from pathlib import Path
from typing import Any, Literal

from paperstudio.docgraph import DocumentObject
from paperstudio.editorial.reading_units import back_matter_region
from paperstudio.models import StructuralNode

# ---------------------------------------------------------------------------
# Unified lexical detectors (zero corpus-vs-runtime double standards!)
# ---------------------------------------------------------------------------

EN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?")
_HEADING_STRIP_RE = re.compile(
    r"^(?:#+\s*|\\(?:sub)*section\*?\s*\{|(?:\d+(?:\.\d+)*|[IVX]+)[.)、]?\s+)"
)
_QUOTED_EXAMPLE_RE = re.compile(r"``[^']*''|\"[^\"]{15,}\"")
_SENTENCE_END_RE = re.compile(r"([.!?。！？]+)(?:\s+|$)")
_SENTENCE_ABBREVS = frozenset({
    "e.g.", "i.e.", "w.r.t.", "i.i.d.", "s.t.", "et al.", "al.", "ph.d.", "u.s.", "a.k.a.",
    "fig.", "figs.", "eq.", "eqs.", "sec.", "secs.", "thm.", "prop.", "def.", "lem.", "cor.",
    "alg.", "no.", "nos.", "tab.", "tabs.", "ref.", "refs.", "vs.", "dr.", "prof.", "mr.",
    "ms.", "st.", "pp.", "p.", "vol.", "ch.", "app.", "approx.", "resp.", "cf.", "etc.",
})
_SINGLE_INITIAL_RE = re.compile(r"(?:^|[\s(\[])[A-Z]\.$")
_MULTI_DOT_ABBR_RE = re.compile(r"(?:[A-Za-z]\.){2,}$")

# Genuine posture/filler defensive phrases ONLY — NEVER penalizing epistemic priority
# qualifiers ("to the best of our knowledge") or causal caveats ("does not necessarily imply").
DEFENSIVE_PHRASE_RE = re.compile(
    r"\b(?:we do not claim|beyond the scope of this (?:paper|work|study)|"
    r"we make no claim|should not be interpreted as|it is worth noting that|"
    r"it should be noted that|we cautiously note)\b",
    re.I,
)

# Protected epistemic priority & causal-scope qualifiers (NEVER strip without independent proof!)
EPISTEMIC_PRIORITY_RE = re.compile(
    r"\b(?:to the best of our knowledge|to our knowledge|as far as we know|"
    r"does not necessarily imply|for the first time to our knowledge)\b",
    re.I,
)

# Empty superlatives ONLY when unaccompanied by numbers, bounds, or explicit baselines.
EMPTY_SUPERLATIVE_RE = re.compile(
    r"\b(?:comprehensive framework|unprecedented|groundbreaking|effortlessly|seamlessly|"
    r"dramatically outperforms?|vastly superior)\b",
    re.I,
)

# Quantitative RESULT signal detector for abstracts (excludes bare architecture/training
# hyperparams like "12 layers", "100 epochs", "n=100" while catching metrics, speedups & bounds).
QUANT_ABSTRACT_RE = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:%|×|x\s+(?:faster|slower|speedup|reduction|smaller|larger|higher|lower|more|less|fewer)\b|"
    r"ms\b|s\b|GB\b|MB\b|FLOPs?\b|GFLOPs?\b|TFLOPs?\b|Å|angstrom|nm\b|kcal|dB\b|fps\b|Hz\b|fold\b|"
    r"(?:BLEU|FID|sFID|PSNR|SSIM|AUC|RMSE|MAE|F1|IoU|mAP|LDDT|RMSD)\b))"
    r"|(?:\b(?:BLEU|FID|sFID|PSNR|SSIM|AUC|RMSE|MAE|F1|IoU|mAP|top-[15]|pass@\d+|AIME|GSM8K|MMLU|MATH|"
    r"RMSD|LDDT|TM-score|perplexity|accuracy|error rate|speedup|outperforms?\b[^.]{0,25}by|"
    r"reduces?\b[^.]{0,25}by|improves?\b[^.]{0,25}by)\b[^.]{0,35}\d)"
    r"|(?:p\s*[<≤]\s*0?\.\d+|\b\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?\s*%)",
    re.I,
)

# Real epistemic tension / contrast / puzzle markers (excluding mechanical fillers).
EPISTEMIC_TENSION_RE = re.compile(
    r"\b(?:however|yet|surprisingly|paradox(?:ical(?:ly)?)?|degradation|fails?\s+to|failing|contrary\s+to|"
    r"despite|bottlenecks?|unfortunately|remains?\s+open|in\s+contrast|violat(?:es?|ing)|"
    r"counter-?intuitive(?:ly)?|breaks?\s+down|cannot\s+(?:explain|capture|achieve|converge)|"
    r"unexpected(?:ly)?|tension\s+between|trade-?off)\b"
    r"|然而|但是|却|为何|为什么|尽管|反而|矛盾|悖论|失效|退化|瓶颈|反直觉",
    re.I,
)

# Substantive bridge cues — explicitly EXCLUDING empty mechanical fillers
# like "in this section", "we first", "we next", "above", "below".
SUBSTANTIVE_BRIDGE_RE = re.compile(
    r"\b(?:building\s+on|given\s+this|to\s+(?:answer|address|resolve|overcome|test|isolate|explain)|"
    r"this\s+(?:leads|raises|motivates|implies|leaves|rules\s+out)|"
    r"having\s+(?:established|shown|ruled\s+out)|"
    r"while\s+(?:the\s+)?(?:previous|preceding)\s+(?:section|analysis|experiment)|"
    r"why\s+(?:does|do|should|would|can)|(?:can|could)\s+(?:we|a|an|the))\b"
    r"|为了回答|为此|这引出|既然|排除.*之后|基于上述",
    re.I,
)

# Equation pre-motivation & post-unpacking markers (includes natural mathematical/physical cues!).
EQ_PRE_MOTIVATION_RE = re.compile(
    r"[?？]|\b(?:goal|aim|want|seek|wish|need|motivat\w*|intuition|intuitively|in\s+order\s+to|we\s+ask\s+how|"
    r"to\s+(?:understand|show|derive|achieve|obtain|address|avoid|solve|prove|minimize|maximize|capture|ensure|estimate|explain|overcome|measure|bound|quantify|compare|control|characterize|answer|resolve|reparameterize|test|fix|prevent|eliminate|check)|"
    r"our\s+objective|minimi[sz]e|maximi[sz]e|because|since|so\s+that|which\s+(?:pulls?|pushes?|drives?|controls?|measures?|bounds?|balances?|forces?)|"
    r"instead|therefore|thus|hence|consequently|trade-?off|balance)\b"
    r"|为何|如何|直觉|目标|衡量|刻画|权衡|比较|关键在于|为了|因此",
    re.I,
)

EQ_POST_UNPACKING_RE = re.compile(
    r"\b(?:where|here|notice|observe|intuitively|specifically|when\s+[^,]{1,40}=|reduces?\s+to|"
    r"in\s+the\s+limit|as\s+[^,]{1,20}(?:→|\\to|->)|first\s+term|second\s+term|dominat\w*|"
    r"special\s+case|for\s+example|denotes?|represents?|measures?|equals?)\b",
    re.I,
)

REF_SECTION_RE = re.compile(
    r"^(?:references|bibliography|acknowledg(?:e)?ments?|appendix|appendices|supplement(?:ary|al)?|"
    r"extended\s+data|参考文献|附录)\b",
    re.I,
)

NATURE_METHODS_RE = re.compile(r"^\s*(?:online\s+)?methods\s*$", re.I | re.M)

# Caption patterns: case-insensitive keyword ONLY, case-sensitive delimiter/capitalized start!
# Prevents matching lowercase prose like "Table 1 compares models..." or "Figure 2 reports..."
FIG_CAPTION_RE = re.compile(
    r"^\s*(?i:Figure|Fig\.?)\s+(\d+|[IVX]{1,4})\s*(?:[:.|—–\-]|\s+(?=[A-Z(]))",
    re.M,
)
EXTENDED_FIG_RE = re.compile(
    r"^\s*(?i:Extended\s+Data\s+(?:Figure|Fig\.?)|Supplementary\s+(?:Figure|Fig\.?)|Figure\s+[SA]\d+)\b",
    re.M,
)
TAB_CAPTION_RE = re.compile(
    r"^\s*(?i:Table|TABLE)\s+(\d+|[IVX]{1,4})\s*(?:[:.|—–\-]|\s+(?=[A-Z(]))",
    re.M,
)
PDF_REF_HEAD_RE = re.compile(
    r"^\s*(?:\d+\.?\s*)?(?:References|Bibliography|R\s*EFERENCES|Acknowledgements?\s*&\s*References)\s*$",
    re.I | re.M,
)
PDF_APPENDIX_HEAD_RE = re.compile(
    r"^\s*(?:[A-Z]\.?\s+)?(?:Appendix|Appendices|APPENDIX|APPENDICES|"
    r"Supplementary\s+(?:Material|Materials|Information|Methods|Note|Notes|Text)|"
    r"Extra\s+information)(?:\s+[A-Z0-9]+)?(?:\s*[:.\-—]\s*.{1,70})?\s*$",
    re.I | re.M,
)
_PDF_LETTER_APP_RE = re.compile(r"""^\s*[A-Z](?:\.\d+)*\.?\s+["'“‘]?[A-Z][\w ,:&?'“”’"\-()/]{2,72}\s*$""")
_PDF_STATEMENT_HEAD_RE = re.compile(
    r"^(?:\d+\.?\s+)?(?:Impact Statement|Broader Impact(?: Statement)?|Ethics Statement|"
    r"AI Disclosure(?: Statement)?|(?:AI|LLM) (?:Use|Usage) Statement|Reproducibility Statement)\s*:?\s*$",
    re.I,
)
_PDF_MARGIN_NUMBER_RE = re.compile(r"\d{1,4}")
_PDF_BIB_LINE_RE = re.compile(r"^(?:\[\d+\]|\d+\.\s+[A-Z]|[A-Z][a-z]+,\s+[A-Z]\.|[A-Z]\.\s+[A-Z][a-z]+(?:,|\s+and\s+))")
PDF_TOC_LINE_RE = re.compile(r"\.{4,}\s*\d+\s*$")
_PDF_TOC_HEAD_RE = re.compile(r"^\s*(?:Table\s+of\s+)?Contents\s*$", re.I | re.M)
_FIRST_SECTION = r"(?:1\.?\s+(?=\S)|I\.?\s+Introduction\b)"
_ABSTRACT_EXACT_RE = re.compile(
    rf"(?:^|\n)\s*Abstract\s*[:.\n]\s*(.+?)(?=\n\s*(?:{_FIRST_SECTION}|Introduction\b|Keywords\b|Index\s+Terms\b))",
    re.S | re.I,
)
_ROMAN_MAP = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9, "X": 10}


def _parse_fig_or_tab_num(raw: str) -> int | None:
    s = raw.strip().upper()
    if s.isdigit():
        return int(s)
    return _ROMAN_MAP.get(s)


def count_natural_words(text: str) -> int:
    stripped = _LATEX_CMD_RE.sub(" ", text)
    return len(EN_WORD_RE.findall(stripped)) + len(CJK_CHAR_RE.findall(stripped))


def split_sentences_safe(text: str) -> list[str]:
    """Abbreviation-safe sentence splitter shared across PDF corpus & AST runtime."""
    out: list[str] = []
    start = 0
    for m in _SENTENCE_END_RE.finditer(text):
        punct = m.group(1)
        if punct == ".":
            prefix = text[max(start, m.start() - 24) : m.end(1)]
            # Extract trailing token(s) to check known academic abbreviations & initials
            tail_tok = prefix.rsplit(None, 1)[-1].lstrip("([{\"'`")
            tail_low = tail_tok.lower()
            if (
                tail_low in _SENTENCE_ABBREVS
                or _MULTI_DOT_ABBR_RE.search(tail_low)
                or _SINGLE_INITIAL_RE.search(prefix)
            ):
                continue
        seg = text[start : m.end()].strip()
        if seg:
            out.append(seg)
        start = m.end()
    if start < len(text):
        tail = text[start:].strip()
        if tail:
            out.append(tail)
    return out


def extract_abstract_from_pages(pages_text: list[str]) -> tuple[str, Literal["exact", "inferred", "missing"]]:
    """Extract abstract with explicit confidence status (never silently treat page 1 as exact!)."""
    if not pages_text:
        return "", "missing"
    head = "\n".join(pages_text[:2])
    m = _ABSTRACT_EXACT_RE.search(head)
    if m:
        txt = m.group(1).strip()
        if 20 <= count_natural_words(txt) <= 800:
            return txt, "exact"
    # Nature/Science style bold lead paragraph before Introduction without explicit "Abstract" heading
    p0 = pages_text[0]
    intro_m = re.search(rf"\n\s*{_FIRST_SECTION}", p0, re.I)
    if intro_m and intro_m.start() > 200:
        candidate = p0[: intro_m.start()].strip()
        paras = [p.strip() for p in re.split(r"\n{2,}", candidate) if count_natural_words(p) >= 45]
        if paras:
            return paras[-1], "inferred"
    return "", "missing"


def heading_plain_text(node: StructuralNode) -> str:
    title = node.title or node.text
    return _HEADING_STRIP_RE.sub("", title.strip()).rstrip("}").strip()


def detect_min_body_heading_level(nodes: list[StructuralNode]) -> int:
    """Dynamically determine the top-level section heading depth for this manuscript."""
    levels: list[int] = []
    for n in nodes:
        if n.type in ("section", "heading"):
            title = heading_plain_text(n)
            if not title or REF_SECTION_RE.match(title):
                continue
            lvl = n.metadata.get("level")
            if isinstance(lvl, int) and lvl >= 0:
                levels.append(lvl)
    if not levels:
        return 2
    return min(levels)


def is_top_level_heading(node: StructuralNode, top_level: int) -> bool:
    if node.type not in ("section", "heading"):
        return False
    lvl = node.metadata.get("level", top_level)
    return isinstance(lvl, int) and lvl <= top_level


def compute_latex_section_numbers(nodes: list[StructuralNode]) -> dict[str, str]:
    """Deterministically compute exact LaTeX/Markdown section numbers (`1`, `1.1`, `2`, `A`, `A.1`).

    Prevents Gate 1/2 agents from miscounting sections (e.g. writing `Section 3` for `Section 4`)
    and lets Claim Guard / Native Packets verify literal section references against AST ground truth.
    """
    top_lvl = detect_min_body_heading_level(nodes)
    in_appendix = False
    sec_num = 0
    sub_num = 0
    subsub_num = 0
    mapping: dict[str, str] = {}

    for n in nodes:
        if n.type == "comment":
            continue
        txt = n.text.strip()
        if "\\appendix" in txt.lower():
            in_appendix = True
            sec_num = 0
            sub_num = 0
            subsub_num = 0
        if n.type not in ("section", "heading"):
            continue
        # Starred headings (\section*{...}) are unnumbered in LaTeX
        if re.match(r"^\s*\\(?:sub)*section\*", txt):
            continue
        plain = heading_plain_text(n)
        if not plain or re.match(r"^(?:references|bibliography|acknowledg(?:e)?ments?)\b", plain, re.I):
            continue
        if not in_appendix and re.match(r"^(?:appendix|appendices)\b", plain, re.I):
            in_appendix = True
            sec_num = 0
            sub_num = 0
            subsub_num = 0
        lvl = n.metadata.get("level", top_lvl)
        if not isinstance(lvl, int):
            lvl = top_lvl
        rel = max(0, lvl - top_lvl)
        if rel == 0:
            sec_num += 1
            sub_num = 0
            subsub_num = 0
            prefix = chr(ord("A") + ((sec_num - 1) % 26)) if in_appendix else str(sec_num)
            mapping[n.id] = prefix
        elif rel == 1:
            if sec_num == 0:
                sec_num = 1
            sub_num += 1
            subsub_num = 0
            prefix = chr(ord("A") + ((sec_num - 1) % 26)) if in_appendix else str(sec_num)
            mapping[n.id] = f"{prefix}.{sub_num}"
        else:
            if sec_num == 0:
                sec_num = 1
            if sub_num == 0:
                sub_num = 1
            subsub_num += 1
            prefix = chr(ord("A") + ((sec_num - 1) % 26)) if in_appendix else str(sec_num)
            mapping[n.id] = f"{prefix}.{sub_num}.{subsub_num}"
    return mapping


def count_question_sentences(text: str) -> int:
    """Count genuine interrogative sentences (1 per sentence ending with ?, ignoring quoted prompt examples)."""
    cleaned = _QUOTED_EXAMPLE_RE.sub(" ", text)
    parts = split_sentences_safe(cleaned)
    return sum(1 for p in parts if p.strip().endswith(("?", "？")) and count_natural_words(p) >= 4)


def detect_pdf_column_layout(doc: Any, main_end_page: int, page_dicts: dict[int, dict[str, Any]] | None = None) -> Literal["single", "double"]:
    """Estimate single- vs double-column body layout from mid-page line span widths."""
    sample_start = min(1, max(0, main_end_page - 1))
    sample_end = min(main_end_page, sample_start + 5)
    narrow_lines = 0
    wide_lines = 0
    for pno in range(sample_start, sample_end):
        page = doc[pno]
        pw = float(page.rect.width) or 612.0
        ph = float(page.rect.height) or 792.0
        d = page_dicts[pno] if (page_dicts and pno in page_dicts) else page.get_text("dict")
        for blk in d.get("blocks", []):
            if blk.get("type") != 0:
                continue
            bbox = blk.get("bbox")
            if not bbox or bbox[1] < ph * 0.12 or bbox[3] > ph * 0.90:
                continue
            for ln in blk.get("lines", []):
                lb = ln.get("bbox")
                if not lb:
                    continue
                ltxt = "".join(sp.get("text", "") for sp in ln.get("spans", [])).strip()
                if len(ltxt) < 28:
                    continue
                frac = (lb[2] - lb[0]) / pw
                if 0.25 <= frac <= 0.48:
                    narrow_lines += 1
                elif frac >= 0.58:
                    wide_lines += 1
    if narrow_lines >= 18 and narrow_lines > wide_lines * 1.4:
        return "double"
    return "single"


def _is_toc_page(text: str) -> bool:
    toc_lines = sum(1 for ln in text.splitlines() if PDF_TOC_LINE_RE.search(ln))
    return toc_lines >= 4 or (bool(_PDF_TOC_HEAD_RE.search(text)) and toc_lines >= 2)


def _caption_details(obj: DocumentObject) -> dict[str, Any]:
    """Keep the full unlabelled caption and its evidence alongside the short preview."""
    meta = obj.metadata
    return {
        "caption": meta["caption"],
        "caption_bbox_pt": list(obj.bbox),
        "caption_href": obj.anchor().href,
        "caption_object_id": obj.object_id,
        "pdf_tokens": meta["pdf_tokens"],
        "literal_alpha_words": meta["literal_alpha_words"],
        "math_conflicts": meta.get("math_conflicts", []),
    }


def _reading_text(blocks: list[DocumentObject], joins: list[dict]) -> dict[str, str]:
    """Attribute a wrapped word to the page it begins on, keeping the original graph intact."""
    text = {obj.object_id: obj.normalized_text if obj.metadata.get("folio_recovery") else obj.raw_text
            for obj in blocks}
    for join in joins:
        left, right = join["from_id"], join["to_id"]
        suffix = re.match(r"[^\W\d_]+", text[right])
        if suffix and text[left].endswith(("-", "\u2010", "\u00ad")):
            text[left] = text[left][:-1] + suffix[0]
            text[right] = text[right][suffix.end():].lstrip()
    return text


def measure_pdf_visuals(pdf_path: Path | None, *, return_cropped_text: bool = False) -> dict[str, Any]:
    """Measure the main body in geometric reading order, including mixed/OCR pages."""
    if not pdf_path or not pdf_path.is_file():
        return {"pdf_measured": False, "pdf_status": "MISSING"}
    try:
        import pymupdf as fitz  # type: ignore
    except Exception:
        try:
            import fitz  # type: ignore
        except Exception:
            return {"pdf_measured": False, "pdf_status": "READER_UNAVAILABLE"}

    from paperstudio.docgraph.extractor import extract_document
    from paperstudio.docgraph.math_check import EQUATION_DEFINITIONS, equation_counts

    try:
        data = pdf_path.read_bytes()
    except OSError:
        return {"pdf_measured": False, "pdf_status": "UNREADABLE"}
    try:
        graph = extract_document(data)
        doc = fitz.open(stream=data, filetype="pdf")
    except (ValueError, OSError, RuntimeError) as exc:
        return {"pdf_measured": False, "pdf_status": "EXTRACTION_FAILED",
                "pdf_sha256": hashlib.sha256(data).hexdigest(), "error_type": type(exc).__name__}
    try:
        total_pages = len(doc)
        methods_at_end = False
        boundary = None
        main_pages = []
        appendix_start_page: int | None = None
        found_refs = False
        page_blocks = [[] for _ in range(total_pages)]
        excluded = []
        for obj in graph.objects:
            if obj.metadata.get("data_only") or obj.metadata.get("inference_frozen"):
                excluded.append(obj.object_id)
                continue
            page_blocks[obj.page - 1].append(obj)

        toc = doc.get_toc() or []
        appendix_titles = {
            (int(entry[2]), str(entry[1]).strip().casefold())
            for entry in toc if len(entry) >= 3 and (
                PDF_APPENDIX_HEAD_RE.fullmatch(str(entry[1]).strip())
                or re.fullmatch(r"A\.?\s+(?:Additional|Supplementary|Further|Proofs?|Derivations?)\b.*",
                                str(entry[1]).strip())
            )
        }
        toc_app_pages = {
            int(entry[2])
            for entry in toc
            if len(entry) >= 3
            and int(entry[2]) >= 4
            and (
                PDF_APPENDIX_HEAD_RE.match(str(entry[1]).strip())
                or re.match(r"^[A-Z](?:\.\d+)?\s+[A-Za-z]", str(entry[1]).strip())
            )
        }

        # A heading can share a page with the last paragraph, even on page one.
        # Cut at its reading-order index, not its y-coordinate or a minimum page.
        for pno, blocks in enumerate(page_blocks):
            lines = [obj.normalized_text.strip() if obj.metadata.get("folio_recovery")
                     else obj.raw_text.strip() for obj in blocks]
            text = "\n".join(lines)
            if pno <= 2 and _is_toc_page(text):
                if boundary is None:
                    main_pages.append(blocks)
                continue
            if pno >= 3 and NATURE_METHODS_RE.search(text):
                methods_at_end = True
            cut = None
            for index, (obj, line) in enumerate(zip(blocks, lines)):
                if obj.role not in {"heading", "body"}:
                    continue
                # Explicit boundaries may be on an otherwise unrecognizable
                # heading. Ignore inherited flags after a table of contents.
                metadata = {"boundary": obj.metadata.get("boundary")}
                region = back_matter_region(obj.metadata.get("title") or line, metadata,
                                            heading=obj.role == "heading")
                if not region and PDF_REF_HEAD_RE.fullmatch(line):
                    region = "references"
                if not region and PDF_APPENDIX_HEAD_RE.fullmatch(line) and len(line) <= 75:
                    region = "appendix"
                if not region and (pno + 1, line.casefold()) in appendix_titles:
                    region = "appendix"
                if not region and pno and index == 0 and _PDF_STATEMENT_HEAD_RE.fullmatch(line):
                    region = "statement"
                if not region:
                    continue
                if region == "references":
                    found_refs = True
                if region == "appendix" and appendix_start_page is None:
                    appendix_start_page = pno + 1
                if boundary is None:
                    cut = index
                    boundary = {"region": region, "page": pno + 1, "object_id": obj.object_id,
                                "bbox_pt": list(obj.bbox)}
            if boundary is None:
                main_pages.append(blocks)
            elif cut:
                main_pages.append(blocks[:cut])

            # Lettered headings without a period need corroboration. A capital
            # article in an ordinary title must not end the main body.
            if found_refs and appendix_start_page is None:
                clean = [s for ln in text.splitlines()
                         if (s := ln.strip()) and not _PDF_MARGIN_NUMBER_RE.fullmatch(s)]
                is_app = bool(clean and pno + 1 in toc_app_pages and not _PDF_BIB_LINE_RE.match(clean[0]))
                for index, line in enumerate(clean[:12]):
                    if _PDF_BIB_LINE_RE.match(line):
                        continue
                    if _PDF_LETTER_APP_RE.fullmatch(line) and not line.endswith((".", ",", ";")):
                        is_app = True
                    if re.fullmatch(r"[A-Z]", line) and index + 1 < len(clean):
                        nxt = clean[index + 1]
                        if 3 <= len(nxt) <= 65 and nxt[0].isupper() and not _PDF_BIB_LINE_RE.match(nxt):
                            is_app = True
                if is_app:
                    appendix_start_page = pno + 1

        main_end_page = len(main_pages)
        has_appendix = appendix_start_page is not None
        appendix_page_numbers = list(range(appendix_start_page, total_pages + 1)) if has_appendix else []
        # Reuse column assignments for OCR pages and short papers where
        # native line-width sampling alone cannot establish a second column.
        body_columns = [o.column for blocks in main_pages for o in blocks if o.role == "body"]
        if 2 in body_columns and sum(c > 0 for c in body_columns) > len(body_columns) / 2:
            layout_columns = "double"
        else:
            layout_columns = detect_pdf_column_layout(doc, main_end_page)

        fig_pages: dict[int, int] = {}
        fig_captions: dict[int, str] = {}
        fig_details: dict[int, dict[str, Any]] = {}
        tab_details: dict[int, dict[str, Any]] = {}
        fig_areas: dict[int, float] = {}
        fig_widths: dict[int, float] = {}
        fig_bboxes: dict[int, list[float]] = {}
        tab_pages: dict[int, int] = {}
        extended_figs = 0
        main_objects = [obj for blocks in main_pages for obj in blocks]
        main_ids = {obj.object_id for obj in main_objects}
        joins = [j for j in graph.joined_words if j["from_id"] in main_ids and j["to_id"] in main_ids]
        readings = _reading_text(main_objects, joins)
        cropped_pages = [
            "\n\n".join(readings[obj.object_id] for obj in blocks
                        if obj.role not in {"author", "affiliation", "figure_label", "table_cell"})
            for blocks in main_pages
        ]
        from paperstudio.editorial.diagnostics import count_prose_words

        main_body_pdf_words = sum(count_prose_words(readings[obj.object_id]) for obj in main_objects
                                  if obj.role == "body")
        for pno, blocks in enumerate(main_pages):
            page = doc[pno]
            pw = float(page.rect.width) or 612.0
            ph = float(page.rect.height) or 792.0
            parea = pw * ph
            page_fig_nums: list[tuple[int, Any, str]] = []
            for obj in blocks:
                btxt = readings[obj.object_id].strip()
                if EXTENDED_FIG_RE.match(btxt):
                    extended_figs += 1
                    continue
                kind = obj.metadata.get("kind")
                if kind not in {"figure", "table"}:
                    continue
                num = _parse_fig_or_tab_num(str(obj.metadata.get("number", "")))
                if num is None:
                    continue
                if kind == "figure":
                    if num not in fig_pages:
                        fig_pages[num] = pno + 1
                        fig_captions[num] = " ".join(btxt.split())
                        fig_details[num] = _caption_details(obj)
                    page_fig_nums.append((num, fitz.Rect(obj.bbox), btxt))
                elif num not in tab_pages:
                    tab_pages[num] = pno + 1
                    tab_details[num] = _caption_details(obj)

            if page_fig_nums:
                graphic_rects: list[Any] = []
                for img_info in page.get_image_info(xrefs=False):
                    bbox = img_info.get("bbox")
                    if bbox:
                        r = fitz.Rect(bbox)
                        if r.width > 16 and r.height > 16 and r.get_area() < parea * 0.88:
                            graphic_rects.append(r)
                # Prefer PyMuPDF's native clustered drawings (avoids O(F*G) on 50k matplotlib paths)
                clustered: list[Any] = []
                if hasattr(page, "cluster_drawings"):
                    try:
                        clustered = list(page.cluster_drawings())
                    except Exception:
                        clustered = []
                if clustered:
                    for r in clustered:
                        fr = fitz.Rect(r)
                        if fr.width < 12 or fr.height < 12:
                            continue
                        if fr.get_area() > parea * 0.85:
                            continue
                        if fr.y0 < ph * 0.04 or fr.y1 > ph * 0.96:
                            continue
                        graphic_rects.append(fr)
                else:
                    for drw in page.get_drawings():
                        r = drw.get("rect")
                        if r is None:
                            continue
                        fr = fitz.Rect(r)
                        if fr.height < 1.5 and fr.width > pw * 0.45:
                            continue
                        if fr.width < 1.5 and fr.height > ph * 0.45:
                            continue
                        if fr.get_area() > parea * 0.85:
                            continue
                        if fr.y0 < ph * 0.04 or fr.y1 > ph * 0.96:
                            continue
                        graphic_rects.append(fr)

                page_fig_nums.sort(key=lambda item: (item[1].y0, item[1].x0))
                for idx_c, (fnum, cap_rect, _) in enumerate(page_fig_nums):
                    if fnum in fig_areas:
                        continue
                    prev_y_fence = 0.0
                    for _, prev_cr, _ in page_fig_nums[:idx_c]:
                        if prev_cr.y1 <= cap_rect.y0:
                            if min(prev_cr.x1, cap_rect.x1) - max(prev_cr.x0, cap_rect.x0) > 20:
                                prev_y_fence = max(prev_y_fence, prev_cr.y1)

                    above = [
                        r for r in graphic_rects
                        if r.y1 <= cap_rect.y0 + 18 and r.y0 >= max(prev_y_fence, cap_rect.y0 - ph * 0.58)
                    ]
                    below = [
                        r for r in graphic_rects
                        if r.y0 >= cap_rect.y1 - 8 and r.y1 <= min(ph, cap_rect.y1 + ph * 0.48)
                    ]
                    nearby = above if above else below

                    is_single_col_cap = layout_columns == "double" and cap_rect.width < pw * 0.48
                    if is_single_col_cap and nearby:
                        col_nearby = [
                            r for r in nearby
                            if min(r.x1, cap_rect.x1 + 36) - max(r.x0, cap_rect.x0 - 36) > 8
                        ]
                        if col_nearby:
                            cy0 = min(r.y0 for r in col_nearby)
                            cy1 = max(r.y1 for r in col_nearby)
                            twin_band = [
                                r for r in nearby
                                if r.y0 >= cy0 - 15 and r.y1 <= cy1 + 15
                            ]
                            other_cap_same_band = any(
                                abs(oc.y0 - cap_rect.y0) < 40 and ofn != fnum
                                for ofn, oc, _ in page_fig_nums
                            )
                            nearby = (
                                col_nearby
                                if other_cap_same_band
                                else (twin_band if len(twin_band) > len(col_nearby) and cap_rect.y0 < ph * 0.45 else col_nearby)
                            )

                    if nearby:
                        ux0 = min(r.x0 for r in nearby)
                        uy0 = min(r.y0 for r in nearby)
                        ux1 = max(r.x1 for r in nearby)
                        uy1 = max(r.y1 for r in nearby)
                        w_pct = round(100.0 * max(0.0, ux1 - ux0) / pw, 1)
                        a_pct = round(100.0 * max(0.0, (ux1 - ux0) * (uy1 - uy0)) / parea, 1)
                        if 1.0 <= a_pct <= 88.0:
                            fig_areas[fnum] = a_pct
                            fig_widths[fnum] = min(100.0, w_pct)
                            fig_bboxes[fnum] = [
                                round(max(0.0, ux0), 2),
                                round(max(0.0, uy0), 2),
                                round(ux1, 2),
                                round(uy1, 2),
                            ]

        # Derive visual_pages strictly from the canonical first-occurrence figure & table page maps!
        visual_pages = set(fig_pages.values()) | set(tab_pages.values())
        max_drought = 0
        cur_drought = 0
        drought_spans: list[tuple[int, int]] = []
        d_start: int | None = None
        for p in range(1, main_end_page + 1):
            if p in visual_pages:
                if cur_drought >= 3 and d_start is not None:
                    drought_spans.append((d_start, p - 1))
                cur_drought = 0
                d_start = None
            else:
                if d_start is None:
                    d_start = p
                cur_drought += 1
                max_drought = max(max_drought, cur_drought)
        if cur_drought >= 3 and d_start is not None:
            drought_spans.append((d_start, main_end_page))

        # Standard statistical median (fixes v7.0 upper-median bias across 69/155 PDFs!)
        cap_wcs = [count_natural_words(c) for c in fig_captions.values() if c.strip()]
        cap_median = float(statistics.median(cap_wcs)) if cap_wcs else None

        # Only populate fig1_* when Figure 1 actually exists; report first_detected_figure separately
        fig1_num: int | None = 1 if 1 in fig_pages else None
        first_det_fig: int | None = min(fig_pages.keys()) if fig_pages else None

        per_fig = [
            {
                "figure_num": fn,
                "page": fig_pages[fn],
                "bbox_pt": fig_bboxes.get(fn),
                "area_pct": fig_areas.get(fn),
                "width_pct": fig_widths.get(fn),
                "caption_words": count_natural_words(fig_captions.get(fn, "")),
                "caption_preview": fig_captions.get(fn, "")[:140],
                **fig_details[fn],
            }
            for fn in sorted(fig_pages.keys())
        ]

        equations = equation_counts(obj for obj in main_objects if obj.role != "abstract")
        sections = [obj for obj in main_objects if obj.role == "heading"]
        top_level = min((obj.metadata.get("level", 2) for obj in sections), default=2)
        # Determine actual membership by reading order, not a two-page proxy.
        intro_active = None
        fig1_in_intro = None
        for obj in main_objects:
            if obj.role == "heading" and obj.metadata.get("level", 2) == top_level:
                title = obj.metadata.get("title") or obj.normalized_text
                if intro_active is None and (re.match(r"^(?:intro(?:duction)?\b|引言|绪论)", title, re.I)
                                             or obj.metadata.get("section_number") in {"1", "I"}):
                    intro_active = True
                elif intro_active:
                    intro_active = False
            if obj.object_id == fig_details.get(1, {}).get("caption_object_id"):
                fig1_in_intro = intro_active
                break
        caption_counts = {}
        for key in ("pdf_tokens", "literal_alpha_words"):
            values = [row[key] for row in per_fig]
            caption_counts[key] = {
                "total": sum(values),
                "median": statistics.median(values) if values else None,
                "n": len(values),
            }
        out: dict[str, Any] = {
            "pdf_measured": True,
            "pdf_status": "REVIEW_REQUIRED" if excluded else "MEASURED",
            "pdf_sha256": graph.identity.artifact_sha256,
            "main_body_boundary": boundary,
            "excluded_object_ids": excluded,
            "main_body_pdf_words_unit": "Prose tokens in body blocks before back matter. Excludes abstract, headings, floats and displays.",
            "layout_columns": layout_columns,
            "methods_at_end": methods_at_end,
            "has_appendix": has_appendix,
            "appendix_page_numbers": appendix_page_numbers,
            "total_pdf_pages": total_pages,
            "main_body_pages": main_end_page,
            "section_count_main": sum(obj.metadata.get("level", 2) == top_level for obj in sections),
            "main_body_pdf_words": main_body_pdf_words,
            "main_body_figures_pdf": len(fig_pages),
            "extended_data_figures_pdf": extended_figs,
            "main_body_tables_pdf": len(tab_pages),
            "table_pages": {str(k): v for k, v in sorted(tab_pages.items())},
            "main_body_headings_pdf": [
                obj.metadata.get("title") or obj.normalized_text for obj in main_objects
                if obj.role == "heading"
            ],
            "numbered_equations_pdf": equations["numbered_display"],
            "equation_counts": equations,
            "equation_definitions": EQUATION_DEFINITIONS.copy(),
            "display_candidates": [
                {
                    "anchor": obj.anchor(graph.identity.artifact_sha256).model_dump(mode="json"),
                    "number": obj.metadata.get("number"),
                    "derivation_lines": obj.metadata.get("derivation_lines"),
                    "math_conflicts": obj.conflict_evidence,
                }
                for obj in main_objects if obj.role == "equation"
            ],
            "fig1_page": fig_pages.get(fig1_num) if fig1_num is not None else None,
            "fig1_in_intro": fig1_in_intro,
            "fig1_area_pct": fig_areas.get(fig1_num) if fig1_num is not None else None,
            "fig1_width_pct": fig_widths.get(fig1_num) if fig1_num is not None else None,
            "first_detected_figure": first_det_fig,
            "avg_fig_area_pct": (sum(fig_areas.values()) / len(fig_areas)) if fig_areas else None,
            "caption_words_median_pdf": cap_median,
            "max_visual_drought_pages": max_drought,
            "visual_drought_spans": drought_spans,
            "per_figure_details": per_fig,
            "per_table_details": [
                {"table_num": num, "page": tab_pages[num], **tab_details[num]}
                for num in sorted(tab_pages)
            ],
            "caption_counts": caption_counts,
            "joined_words": joins,
            "page_line_coverage": graph.measurements["page_lines"].model_dump(mode="json"),
            "extraction_diagnostics": list(graph.diagnostics),
        }
        if return_cropped_text:
            out["cropped_pages_text"] = cropped_pages
        return out
    finally:
        doc.close()
