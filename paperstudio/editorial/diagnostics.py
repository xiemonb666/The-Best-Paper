"""Offline deterministic reading-experience, structural & forensic contradiction diagnostics (v7.1).

All metrics and findings emitted by this module are strictly tagged
`evidence_source = "computed"` — transparent, reproducible, zero network calls,
and zero invented scores.

v7.1 upgrades:
- Stage 1.5 Pre-Edit Internal Contradiction Detection (p-value threshold contradictions,
  percentage vs percentage-point traps, zero-extra-parameter vs table parameter increases,
  universal "consistently outperforms" claims contradicted by table cells).
- O(P) 4-gram inverted-index cross-paragraph repetition detector shared with `coherence.py`.
- Comma-aware numeric parsing (`369,665` / `369{,}665`), precomputed O(1) table extrema,
  zero duplicate `_references`/`_introduction` scans, and module-level compiled regexes.
- Bilingual English + Chinese finding fields so EN mode never leaks Chinese.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from paperstudio.citation.verifier import citation_spans
from paperstudio.docgraph.math_check import equation_counts
from paperstudio.editorial.pdf_metrics import (
    DEFENSIVE_PHRASE_RE,
    EMPTY_SUPERLATIVE_RE as _UNIFIED_EMPTY_SUPERLATIVE_RE,
    EPISTEMIC_TENSION_RE,
    detect_min_body_heading_level,
    is_top_level_heading,
)
from paperstudio.editorial.reading_units import (
    back_matter_region, caption_needs_review, editorial_nodes, live_caption,
)
from paperstudio.models import StructuralNode

EN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_WORD_OR_CJK_RE = re.compile(r"[a-zA-Z]+|[\u4e00-\u9fff]")
_LATEX_CMD_RE = re.compile(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?")
_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_HEADING_PREFIX_RE = re.compile(
    r"^(?:#+\s*|\\(?:sub)*section\*?\s*\{|(?:\d+(?:\.\d+)*|[IVX]+)[.)、]?\s+)"
)
SENTENCE_SPLIT_RE = re.compile(r"[.!?。！？]+(?:\s+|$)|[。！？]+(?=\S)")
_ABBREVIATION = re.compile(
    r"\b(?:(?:[a-z]\.){2,}|(?:et al|vs|figs?|eqs?|secs?|thm|prop|def|no|refs?|dr|prof|cf)\.)$",
    re.I,
)

HEDGE_RE = DEFENSIVE_PHRASE_RE
EMPTY_SUPERLATIVE_RE = _UNIFIED_EMPTY_SUPERLATIVE_RE
MECHANICAL_TRANSITION_RE = re.compile(
    r"(?:^|\.\s+)(?:Moreover|Furthermore|Additionally|In addition|Besides|Next|Finally),?\s+",
    re.M,
)
PASSIVE_RE = re.compile(
    r"\b(?:is|are|was|were|be|been|being)\s+[a-z]+(?:ed|en|shown|proven|proved|given|taken|seen|made|done|known|found|used)\b",
    re.I,
)
NOMINALIZATION_RE = re.compile(
    r"\b[a-z]{5,}(?:tion|sion|ment|ness|ity|ance|ence)\b",
    re.I,
)
LATEX_SYMBOL_RE = re.compile(r"\$([^$]{1,60})\$")
SINGLE_VAR_RE = re.compile(r"(?<![\\A-Za-z])([A-Za-z](?:_\{?[A-Za-z0-9,+-]+\}?)?)(?![A-Za-z])")
COMMON_NON_VARS = {
    "a", "i", "e", "d", "O", "P", "E", "R", "N", "Z", "C", "I", "T",
    "in", "to", "of", "on", "at", "by", "if", "or", "is", "as", "an",
}
DEFINE_CUE_RE = re.compile(
    r"\b(?:let|denote[sd]?|define[sd]?|where|set|suppose|consider|assume|be the|is the|are the|represents?|stands? for|:=)\b",
    re.I,
)

_PROSE = {
    "paragraph", "abstract", "list", "theorem", "lemma", "proposition", "corollary",
    "definition", "assumption", "proof",
}
_INTRO = re.compile(r"^(?:introduction\b|intro\b|引言|绪论|前言)", re.I)
_FIRST_SECTION = re.compile(r"^(?:#+\s*)?(?:1|I)[.)、]?\s+")
_TEX_SECTION = re.compile(r"^\\section\s*[\[{]")
_RUN_IN = re.compile(r"^\\(?:sub)?paragraph\b")
_METHOD = re.compile(r"^(?:(?:our |proposed )?methods?\b|methodology\b|approach\b|方法)", re.I)
_PROSE_TOKEN = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*|[\u4e00-\u9fff]|\d+(?:[.,/]\d+)*")
_MATH = re.compile(r"(?<!\\)\$\$(.+?)\$\$|(?<!\\)\$([^$]+)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
_SYMBOL = re.compile(
    r"(?:\\(?:mathcal|mathbf|mathbb|mathsf|mathrm|mathfrak|boldsymbol|tilde|hat|bar|vec)\s*\{\s*"
    r"([A-Za-z])\s*\})|(?<![A-Za-z\\])([A-Za-z])(?![A-Za-z])|"
    r"\\(alpha|beta|gamma|delta|epsilon|theta|lambda|mu|nu|xi|pi|rho|sigma|tau|phi|psi|omega)(?![A-Za-z])",
    re.I,
)
_CLUTTER = re.compile(
    r"[_^]\s*\{[^{}]*[_^]\s*\{|[_^]\s*\{[^{}]*,[^{}]*\}\s*[_^]\s*\{[^{}]*,[^{}]*\}"
    r"|\\(?:tilde|bar|hat|vec|widehat|widetilde)\s*\{\s*\\(?:tilde|bar|hat|vec|widehat|widetilde)\b"
)
_STOP = set(
    "a an the of in on and or as for at by to from with is are has have been be was were that this these "
    "those we our it its can may which when each than then also using use not do both into such".split()
)
_RELATED = re.compile(r"^(?:related work|background|prior work)\b|^(?:相关工作|背景)", re.I)
_SYNTHESIS = re.compile(
    r"\b(?:unlike|in contrast|whereas|however|differ\w*|orthogonal|gaps?|ax[ie]s|categor\w+)\b"
    r"|不同|然而|相比|区别|差异|类别|不足",
    re.I,
)
_REF = re.compile(r"\\(?:[cC]|auto)?ref\*?\s*\{([^{}]+)\}")
_REF_CITE_STRIP = re.compile(r"\\(?:[a-zA-Z]*ref|[a-zA-Z]*cite\w*|label)\*?\s*\{[^{}]*\}")
_LABEL_STRIP = re.compile(r"\\label\{[^}]*\}")
_TABULAR_BODY_RE = re.compile(r"\\begin\{tabular\*?\}(.*?)\\end\{tabular\*?\}", re.S)
_TAB_RULE_RE = re.compile(r"\\(?:toprule|midrule|bottomrule|hline)\b")
_CELL_FMT_RE = re.compile(r"\\(?:textbf|mathbf|emph|underline)\s*\{")
_ALPHA_RE = re.compile(r"[A-Za-z]")
_ARROW_DIR_RE = re.compile(r"\\(?:up|down)arrow|[↑↓]")
_LOWER_HEADER_RE = re.compile(r"\b(?:error|latency|loss|perplexity|rmse|mae|fid|sfid|lower is better)\b", re.I)
_HIGHER_HEADER_RE = re.compile(r"\b(?:accuracy|acc|auc|throughput|f1|psnr|ssim|higher is better)\b", re.I)
# Comma/brace-aware number regex (parses 369,665 and 369{,}665 as a single number!)
_NUMBER = re.compile(
    r"(?<![\w:])[-+]?(?:\d{1,3}(?:(?:,|\{,\})\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?!\w)"
)
_BOLD = re.compile(
    r"\\(?:textbf|mathbf)\s*\{\s*\$?\s*([-+]?(?:\d{1,3}(?:(?:,|\{,\})\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+))"
)
_MATH_STRIP_ENV_RE = re.compile(r"\\(?:begin|end|label|text|operatorname|ref)\{[^{}]*\}")
_MATH_OPS_RE = re.compile(r"\\(?:sum|prod|int)(?![a-zA-Z])")
_WHITESPACE_RE = re.compile(r"\s")
_QUANT_CONTEXT_RE = re.compile(r"\d|%|O\(|\\Omega|\\Theta|vs\.|compared to|than ", re.I)
_WEAK_EQ_LEAD_RE = re.compile(
    r"(?:we (?:now )?(?:have|obtain|derive|present|define)|as follows|is given by|shown below)\s*:?\s*$",
    re.I,
)
_POST_EQ_CHECK_RE = re.compile(
    r"\b(?:when|if|where|notice|note|implies|reduces to|equals|limit|extreme|special case|"
    r"bound|term|interpret|intuitively|specifically|observe|for example|meaning)\b",
    re.I,
)
_TABLE_CHECK_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    ("units", "单位", re.compile(r"%|\b(?:ms|sec|s|hz|gb|mb|kb|fps|flops|units?|unitless|seconds?|points?|params?|parameters?)\b|单位", re.I)),
    ("uncertainty/error bars", "标准差或误差范围", re.compile(r"\\pm(?![a-zA-Z])|±|\b(?:std|sd|se|ci|variance|confidence|error bars?|standard deviation)\b|标准差", re.I)),
    ("sample size or seeds", "样本量或种子数", re.compile(r"\bn\s*=\s*\d|\d+\s*(?:runs?|samples?|seeds?|trials?)\b|样本量", re.I)),
    ("baseline comparison", "基线对照", re.compile(r"\b(?:baseline\w*|control|reference|vs)\b|\\[a-z]*cite|基线|对照", re.I)),
]

# Pre-Edit Forensic Internal Contradiction Detectors (v7.1)
_PVAL_EXACT_RE = re.compile(
    r"\bp\s*=\s*(\d+(?:\.\d+)?)\s*(?:\\times|×|x|\*)\s*10\^\{?(-?\d+)\}?|\bp\s*=\s*(\d+(?:\.\d+)?[eE][+-]?\d+)",
    re.I,
)
_PVAL_BOUND_RE = re.compile(
    r"\bp\s*[<≤]\s*(?:(\d+(?:\.\d+)?)\s*(?:\\times|×|x|\*)\s*)?10\^\{?(-?\d+)\}?|\bp\s*[<≤]\s*(\d+(?:\.\d+)?[eE][+-]?\d+)",
    re.I,
)
_PVAL_ALL_SCOPE_RE = re.compile(r"\b(?:all\s+(?:cases|comparisons|settings|tests|groups)|every\s+(?:case|comparison|setting)|consistently|across\s+all)\b", re.I)
_PCT_PAIR_CLAIM_RE = re.compile(
    r"from\s+(\d+(?:\.\d+)?)\s*\\%?\s*to\s+(\d+(?:\.\d+)?)\s*\\%?[^.]{0,60}?(\d+(?:\.\d+)?)\s*\\%(?!\s*(?:point|pp|relative))",
    re.I,
)
_NO_EXTRA_PARAMS_RE = re.compile(
    r"\b(?:no\s+(?:additional|extra|new)\s+parameters?|without\s+(?:adding|increasing)\s+(?:any\s+)?parameters?|"
    r"zero\s+parameter\s+(?:increase|overhead)|same\s+number\s+of\s+parameters?)\b",
    re.I,
)
_PARAM_NUM_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*([MBK])\b")


def _parse_num_str(raw: str) -> float:
    return float(raw.replace("{,}", "").replace(",", ""))


def _snap_span_end(text: str, limit: int) -> int:
    """Snap a highlight span end to a sentence or word boundary (never mid-word)."""
    if len(text) <= limit:
        return len(text)
    for sep in (". ", "! ", "? ", "。", "\n"):
        pos = text.rfind(sep, max(40, limit // 2), limit + 1)
        if pos != -1:
            return pos + (1 if sep != "\n" else 0)
    ws = text.rfind(" ", max(20, limit // 2), limit + 1)
    if ws != -1:
        return ws
    return limit


def _sentence_spans(text: str) -> list[tuple[int, int, str]]:
    """Locate sentences with exact raw character offsets in `text` (preserving newlines)."""
    spans: list[tuple[int, int, str]] = []
    start = 0
    for m in SENTENCE_SPLIT_RE.finditer(text):
        if m[0].rstrip() == "." and _ABBREVIATION.search(text[max(start, m.start() - 16):m.start() + 1]):
            continue
        end = m.end()
        raw = text[start:end]
        stripped = raw.strip()
        if stripped:
            lpad = len(raw) - len(raw.lstrip())
            rpad = len(raw) - len(raw.rstrip())
            spans.append((start + lpad, end - rpad, stripped))
        start = end
    if start < len(text):
        raw = text[start:]
        stripped = raw.strip()
        if stripped:
            lpad = len(raw) - len(raw.lstrip())
            rpad = len(raw) - len(raw.rstrip())
            spans.append((start + lpad, len(text) - rpad, stripped))
    return spans


def _is_preamble_node(node: StructuralNode, idx: int, first_body_idx: int) -> bool:
    if node.type in ("comment", "other") and idx < first_body_idx:
        return True
    stripped = node.text.lstrip()
    if idx < first_body_idx and (
        stripped.startswith(
            (
                "\\pdfoutput", "\\documentclass", "\\usepackage", "\\newcommand",
                "\\renewcommand", "\\DeclareMathOperator", "\\def\\", "\\makeatletter",
                "\\newtheorem", "=",
            )
        )
        or (len(stripped) < 12 and stripped.startswith(("[", "=")))
    ):
        return True
    return False


def _first_body_index(nodes: list[StructuralNode]) -> int:
    for i, n in enumerate(nodes):
        if n.type in ("abstract", "section", "heading"):
            return i
    return 0


def split_sentences(text: str) -> list[str]:
    return [s for _, _, s in _sentence_spans(text)]


def count_words(text: str) -> int:
    stripped = _LATEX_CMD_RE.sub(" ", text)
    return len(EN_WORD_RE.findall(stripped)) + len(CJK_CHAR_RE.findall(stripped))


def count_prose_words(text: str) -> int:
    """Count hyphenated words, Han characters and numeric literals once each."""
    text = re.sub(r"(?<=[^\W\d_])[-\u2010\u00ad]\s*\n\s*(?=[a-z])", "", text)
    text = _REF_CITE_STRIP.sub(" ", _MATH.sub(" ", text))
    return len(_PROSE_TOKEN.findall(_LATEX_CMD_RE.sub(" ", text)))


def _reading_spans(nodes: list[StructuralNode]) -> dict[str, list[dict[str, Any]]]:
    """Join documented column/page continuations while preserving local coordinates."""
    spans = {
        n.id: [
            {"node_id": n.id, "char_start": start, "char_end": end, "text": text}
            for start, end, text in _sentence_spans(n.text)
        ] for n in nodes if n.type in _PROSE
    }
    by_object = {n.metadata["docgraph_object_id"]: n for n in nodes
                 if n.id in spans and n.metadata.get("docgraph_object_id")}
    for source_id, n in by_object.items():
        joins = [*n.metadata.get("joined_words", ()), *n.metadata.get("column_joins", ())]
        if continuation := n.metadata.get("prose_continuation"):
            joins.append(continuation)
        for join in joins:
            if join["from_id"] != source_id or (right := by_object.get(join["to_id"])) is None:
                continue
            if not spans[n.id] or not spans[right.id]:
                continue
            a, b = spans[n.id][-1], spans[right.id][0]
            tail = re.search(r"([^\W\d_]+)[-\u2010\u00ad]$", a["text"])
            head = re.match(r"[^\W\d_]+", b["text"])
            if join.get("word"):
                if not tail or not head or tail[1] + head[0] != join["word"]:
                    continue  # A later edit can invalidate the original joining evidence.
                a["text"] = a["text"][:-1] + b["text"]
                a["join_basis"] = "hyphenated_word"
            else:
                a["text"] += " " + b["text"]
                a["join_basis"] = "column_continuation"
            a["source_spans"] = [
                {"node_id": span["node_id"], "char_start": span["char_start"], "char_end": span["char_end"],
                 "page": join[side + "_page"], "bbox": join[side + "_bbox"]}
                for span, side in ((a, "from"), (b, "to"))
            ]
            spans[right.id].pop(0)
    return spans


def _intro_evidence(intro: list[StructuralNode], *, word_counter=count_prose_words) -> list[dict[str, Any]]:
    """Use the same zero-based sentence starts in diagnostics, X-ray and the profile."""
    rows = []
    offset = 0
    for spans in _reading_spans(intro).values():
        for span in spans:
            sentence = span["text"]
            words = word_counter(sentence)
            if words:
                rows.append({
                    **span, "word_offset": offset, "word_count": words,
                    "question": sentence.endswith(("?", "？")),
                    "contrast": bool(EPISTEMIC_TENSION_RE.search(sentence)),
                })
                offset += words
    return rows


def _marker_offsets(rows: list[dict[str, Any]]) -> dict[str, int | None]:
    question = next((r["word_offset"] for r in rows if r["question"]), None)
    contrast = next((r["word_offset"] for r in rows if r["contrast"]), None)
    first = min((i for i in (question, contrast) if i is not None), default=None)
    return {
        "first_question_word_offset": question, "first_contrast_word_offset": contrast,
        "first_tension_word_offset": first, "profile_marker_offset": first,
    }


def _intro_paragraph_count(intro: list[StructuralNode], rows: list[dict[str, Any]]) -> int:
    continued = {part["node_id"] for row in rows for part in row.get("source_spans", [])[1:]}
    return sum(n.type == "paragraph" and n.id not in continued for n in intro)


def _formula_leads(nodes: list[StructuralNode]) -> set[str]:
    """Only the final span of a directly preceding prose node can introduce a display."""
    leads = set()
    prev = None
    for node in nodes:
        if node.type in ("comment", "other"):
            continue
        if node.type == "equation" and prev is not None and prev.type in _PROSE:
            leads.add(prev.id)
        prev = node
    return leads


def _fragment_reason(sentence: str) -> str | None:
    if count_words(sentence) <= 2:
        return "short_fragment"
    if (re.match(r"^(?:[+=≤≥≈×−→∑√∫]|\\(?:begin|end)\{(?:align|equation))", sentence)
            or _MATH.fullmatch(sentence.rstrip(".,;"))):
        return "formula_fragment"
    if (re.match(r"^(?:\([a-z]\)|(?:figure|fig\.?|table)\s+\d+[.:])\s+", sentence, re.I)
            or (count_words(sentence) <= 6 and not re.search(r"[.!?。！？:]$", sentence)
                and not re.search(r"\b(?:we|is|are|has|have|can|will|was|were)\b", sentence, re.I))):
        return "label_or_fragment"
    return None


def _heading(node: StructuralNode) -> str:
    title = node.title or node.text
    return _HEADING_PREFIX_RE.sub("", title.strip()).rstrip("}").strip()


def _is_run_in_heading(node: StructuralNode) -> bool:
    # Older saved projects predate the run_in metadata.
    return bool(node.metadata.get("run_in") or _RUN_IN.match(node.text.lstrip()))


def _ends_body(node: StructuralNode) -> bool:
    heading = node.type in ("section", "heading") and not _is_run_in_heading(node)
    return bool(back_matter_region(
        _heading(node) if heading else node.text, node.metadata, heading=heading,
        source=node.type in ("other", "paragraph") and not node.metadata.get("macro"),
    ))


def _main_body_nodes(nodes: list[StructuralNode]) -> list[StructuralNode]:
    """Keep abstracts for sentence review, never include them in the main prose denominator."""
    nodes = editorial_nodes(nodes)
    first = _first_body_index(nodes)
    body = []
    abstract_heading = False
    floats = set()
    for i, node in enumerate(nodes):
        if node.type in ("comment", "code"):
            continue
        if _ends_body(node):
            break
        if _is_preamble_node(node, i, first) or node.metadata.get("zone") == "frontmatter":
            continue
        if node.parent_id in floats:
            continue
        if node.type in ("figure", "table"):
            floats.add(node.id)
        if node.type in ("section", "heading"):
            abstract_heading = _heading(node).casefold() in {"abstract", "摘要"}
            if abstract_heading:
                continue
            # A single top-level Markdown title is not a numbered section.
            if (i == 0 and re.match(r"^#\s+", node.text)
                    and any(re.match(r"^##\s+", n.text) for n in nodes[1:])
                    and not any(re.match(r"^#\s+", n.text) for n in nodes[1:])):
                continue
        elif abstract_heading and node.type == "paragraph":
            node = node.model_copy(update={"type": "abstract"})
        body.append(node)
    return body


def _tex_measurement(nodes: list[StructuralNode], supplied: dict[str, Any] | None) -> dict[str, Any] | None:
    """Use the sealed tree when available. Old node-only callers get a labelled reconstruction."""
    if supplied and isinstance(((supplied.get("regions") or {}).get("main_body") or {}).get("prose_words"), int):
        return supplied
    if not any(n.type == "other" and re.match(r"^\\begin\s*\{document\}", n.text.lstrip()) for n in nodes):
        return None
    from paperstudio.ingest.tex_metrics import analyze_tex_tree

    # The ingest stream already expands static inputs in occurrence order.
    text = "\n".join(n.text for n in nodes if not n.metadata.get("include")
                     and n.metadata.get("pdf_role") != "comparison"
                     and not n.metadata.get("data_only") and not n.metadata.get("inference_frozen"))
    entry = "ordered-nodes.tex"
    result = analyze_tex_tree(Path("."), entry, files={entry: text.encode()})
    result["status"] = "REVIEW_REQUIRED"
    result["uncertainties"].append({
        "file": entry, "line": 1, "code": "NODE_RECONSTRUCTION",
        "detail": "Ordered structural spans only. Source spacing and original file offsets are unavailable.",
    })
    return result


def _word_counter(tex_metrics: dict[str, Any] | None) -> Callable[[str], int]:
    if tex_metrics:
        from paperstudio.ingest.tex_metrics import count_tex_prose_words

        # Keep the cache local to this single manuscript pass.
        return lru_cache(maxsize=4096)(count_tex_prose_words)
    return count_prose_words


def _body_measurement(
    body: list[StructuralNode], tex_metrics: dict[str, Any] | None, prose_words: int,
    heading: StructuralNode | None, intro_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Use the same source region, section and units in diagnostics and the profile."""
    counts = equation_counts(n for n in body if n.type != "abstract")
    level = detect_min_body_heading_level(body)
    sections = [n for n in body if is_top_level_heading(n, level) and not _is_run_in_heading(n)]
    intro_words = sum(row["word_count"] for row in intro_rows)
    section_count = len(sections)
    scope = {
        "region": "main_body", "word_unit": "Prose words, numeric literals and individual Han characters.",
        "exclusions": ["front_matter", "abstract", "headings", "figures", "tables", "captions",
                       "delimited_math", "citation_keys", "comments", "code", "references", "appendix"],
        "equation_unit": "display_environments", "section_unit": "top_level_sections",
        "source": "structural_nodes", "status": "COMPUTED", "uncertainties": [],
    }
    if tex_metrics:
        region = tex_metrics["regions"]["main_body"]
        scope.update(source="tex_metrics", status=tex_metrics["status"],
                     word_unit=tex_metrics["tokenization"], uncertainties=list(tex_metrics["uncertainties"]))
        prose_words = region["prose_words"]
        section_count = region["sections"]
        counts.update(display_env=region["display_environments"], derivation_lines=region["equation_lines"],
                      numbered_display=region["numbered_equations"], inline_math=region["inline_math"])
        details = [s for s in tex_metrics.get("section_details", ()) if s["region"] == "main_body"]
        if heading and heading in sections and (index := sections.index(heading)) < len(details):
            section = details[index]
            if section["prose_words"] != intro_words:
                # Macro expansion can differ between an isolated sentence and
                # the complete source. Never invent sentence-level attribution.
                scope["status"] = "REVIEW_REQUIRED"
                scope["uncertainties"].append({
                    "code": "INTRO_SPAN_COVERAGE", "file": section["file"], "line": section["line"],
                    "detail": "Section count differs from individually measurable sentence spans.",
                    "sentence_words": intro_words, "section_words": section["prose_words"],
                })
                intro_words = section["prose_words"]
    if intro_words > prose_words:
        scope["status"] = "REVIEW_REQUIRED"
        scope["uncertainties"].append({
            "code": "INTRO_SCOPE_CONFLICT",
            "detail": "The measured introduction exceeds the main-body prose denominator.",
        })
    return {
        "main_body_words": prose_words, "section_count_main": section_count,
        "intro_total_words": intro_words,
        "intro_share_pct": (round(100.0 * intro_words / prose_words, 2)
                            if heading is not None and 0 <= intro_words <= prose_words and prose_words else None),
        "equation_count_main": counts["display_env"], "equation_counts": counts, "measurement_scope": scope,
    }


def _introduction(nodes: list[StructuralNode]) -> tuple[StructuralNode | None, list[StructuralNode]]:
    top_lvl = detect_min_body_heading_level(nodes)
    heading = None
    prose = []
    for node in nodes:
        if _ends_body(node):
            break
        if node.type in ("heading", "section"):
            if _is_run_in_heading(node):
                continue
            if heading is None:
                title = _heading(node)
                number = node.section_number or node.metadata.get("section_number")
                if (
                    _INTRO.match(title)
                    or str(number).rstrip(".") in {"1", "I"}
                    or _FIRST_SECTION.match(node.text.lstrip())
                    or _FIRST_SECTION.match((node.title or "").lstrip())
                    or (is_top_level_heading(node, top_lvl) and _TEX_SECTION.match(node.text.lstrip()))
                ):
                    heading = node
            elif node.metadata.get("level", top_lvl) <= heading.metadata.get("level", top_lvl):
                break
        elif heading is not None and node.type in _PROSE and node.type != "abstract":
            prose.append(node)
    return heading, prose


def _references(nodes: list[StructuralNode]) -> set[str]:
    refs: set[str] = set()
    for node in nodes:
        if node.type in ("comment", "code"):
            continue
        text = _COMMENT_RE.sub("", node.text)
        for m in _REF.finditer(text):
            refs.update(key.strip() for key in m.group(1).split(",") if key.strip())
    return refs


def _orphan(node: StructuralNode, refs: set[str]) -> bool:
    labels = node.metadata.get("labels") or ([node.label] if node.label else [])
    return not any(label in refs for label in labels)


def find_cross_paragraph_repetitions(
    nodes: list[StructuralNode],
    *,
    stop_at_refs: bool = False,
    return_pair_count: bool = False,
) -> Any:
    """O(P) 4-gram inverted-index cross-paragraph repetition finder (replaces O(P^2) scans).

    Returns list of `(later_node, matched_earlier_node_id, gram_overlap, content_jaccard)`,
    or `(hits, total_pair_count)` when `return_pair_count=True`.
    """
    # Inverted index: 4-gram -> list of prior paragraph indices; plus content-token buckets for >=30w Jaccard
    gram_postings: dict[tuple[str, str, str, str], list[int]] = {}
    token_postings: dict[str, list[int]] = {}
    stored: list[tuple[str, int, set[tuple[str, str, str, str]], set[str]]] = []
    hits: list[tuple[StructuralNode, str, float, float]] = []
    total_pairs = 0

    for node in nodes:
        if stop_at_refs and _ends_body(node):
            break
        if node.type not in ("paragraph", "abstract", "list"):
            continue
        words = _WORD_OR_CJK_RE.findall(node.text.lower())
        n_words = len(words)
        if n_words < 25:
            continue
        grams = set(zip(words, words[1:], words[2:], words[3:]))
        content = set(words) - _STOP
        if not grams:
            continue

        # Candidate filtering via 4-gram postings + rare content-token postings (exact verification)
        cand_counts: dict[int, int] = {}
        for g in grams:
            for prev_idx in gram_postings.get(g, ()):
                cand_counts[prev_idx] = cand_counts.get(prev_idx, 0) + 1
        tok_counts: dict[int, int] = {}
        if n_words >= 30 and content:
            for tok in content:
                plist = token_postings.get(tok)
                if plist and len(plist) <= 24:
                    for prev_idx in plist:
                        tok_counts[prev_idx] = tok_counts.get(prev_idx, 0) + 1

        candidate_ids = set(cand_counts.keys()) | {
            pid for pid, cnt in tok_counts.items() if cnt >= 4
        }
        best: tuple[float, str, float, float] | None = None
        for prev_idx in candidate_ids:
            other_id, old_len, old_grams, old_content = stored[prev_idx]
            ov = len(grams & old_grams) / max(1, min(len(grams), len(old_grams)))
            inter = len(content & old_content)
            jac = inter / max(1, len(content) + len(old_content) - inter)
            if ov >= 0.30 or (min(old_len, n_words) >= 30 and jac >= 0.42):
                total_pairs += 1
                score = max(ov, jac)
                if best is None or score > best[0]:
                    best = (score, other_id, ov, jac)
        if best is not None:
            hits.append((node, best[1], best[2], best[3]))

        cur_idx = len(stored)
        stored.append((node.id, n_words, grams, content))
        for g in grams:
            gram_postings.setdefault(g, []).append(cur_idx)
        for tok in content:
            token_postings.setdefault(tok, []).append(cur_idx)
    if return_pair_count:
        return hits, total_pairs
    return hits


def _parse_pval_match(m: re.Match[str]) -> float | None:
    try:
        if m.group(1) and m.group(2):
            return float(m.group(1)) * (10.0 ** int(m.group(2)))
        if m.group(2) and not m.group(1):
            return 10.0 ** int(m.group(2))
        if m.group(3):
            return float(m.group(3))
    except (ValueError, OverflowError):
        return None
    return None


def detect_internal_contradictions(nodes: list[StructuralNode]) -> list[dict[str, Any]]:
    """Stage 1.5 Pre-Edit Forensic Internal Contradiction Check (v7.1).

    Surfaces glaring self-contradictions ALREADY present in the source manuscript BEFORE
    Gate 1 generates `guard_conditions`, so errors like `p = 2.2e-15` vs `p < 10^-15`
    or `"no extra parameters"` vs `130M -> 131M` are flagged as `scientific_gap` for
    author adjudication instead of being locked in as protected invariants!
    """
    contradictions: list[dict[str, Any]] = []
    first_body = _first_body_index(nodes)
    section_name = ""

    # 1. Scan for p-value threshold contradictions within a 6-node window
    recent_pvals: list[tuple[int, str, float, str]] = []  # (idx, node_id, val, raw)
    # 2. Check for "no additional parameters" vs parameter-count tables showing distinct M/B values
    zero_param_claims: list[tuple[StructuralNode, str, re.Match[str]]] = []
    table_param_pairs: list[tuple[str, float, float, str]] = []

    for idx, node in enumerate(nodes):
        if node.type in ("comment", "code") or _is_preamble_node(node, idx, first_body):
            continue
        if node.type in ("section", "heading"):
            section_name = _heading(node) or section_name
            continue
        text = node.text
        if not text.strip():
            continue

        # 1a. Record exact p-values
        for pm in _PVAL_EXACT_RE.finditer(text):
            val = _parse_pval_match(pm)
            if val is not None and 0.0 < val < 1.0:
                recent_pvals.append((idx, node.id, val, pm.group(0)))

        # 1b. Check sweeping "p < threshold" bounds against nearby exact p-values
        if _PVAL_ALL_SCOPE_RE.search(text):
            for bm in _PVAL_BOUND_RE.finditer(text):
                bound = _parse_pval_match(bm)
                if bound is None:
                    continue
                for p_idx, p_nid, p_val, p_raw in recent_pvals:
                    if 0 <= idx - p_idx <= 8 and p_val > bound * 1.001:
                        contradictions.append({
                            "node_id": node.id,
                            "section_title": section_name,
                            "category": "内部统计矛盾待作者核定",
                            "category_en": "Internal Statistical Contradiction (Author Adjudication Required)",
                            "bottleneck_tag": "internal_contradiction",
                            "issue_dimension": "scientific_rigor",
                            "severity": "high",
                            "char_start": bm.start(),
                            "char_end": bm.end(),
                            "matched_text": bm.group(0),
                            "why": f"正文宣称全部比较满足 {bm.group(0)}，但邻近节点 {p_nid} 报告了精确值 {p_raw}（大于该阈值）。",
                            "why_en": f"Claim states {bm.group(0)} across all cases, contradicting nearby exact value {p_raw} in node {p_nid}.",
                            "misconception": "若未经核查直接将错误阈值写入保护条件，后续润色会继续传播数学矛盾。",
                            "misconception_en": "Enshrining an unverified threshold in guard conditions causes downstream edits to propagate a factual contradiction.",
                            "suggestion_hint": "请作者核对原始统计检验结果并放宽或修正统一阈值（勿直接静默编造数字）。",
                            "suggestion_hint_en": "Flag for author verification and adjust the unified threshold bound to cover all reported p-values.",
                            "guard_hint": "Do NOT lock contradictory statistical thresholds into guard_conditions.",
                        })
                        break

        # 2. Percentage vs percentage-point ambiguity ("from 61.6% to 64.0% ... 2.4% improvement")
        if node.type in _PROSE:
            for pct_m in _PCT_PAIR_CLAIM_RE.finditer(text):
                v1, v2, claimed = float(pct_m.group(1)), float(pct_m.group(2)), float(pct_m.group(3))
                abs_diff = abs(v2 - v1)
                if v1 > 10.0 and abs_diff >= 0.5 and abs(claimed - abs_diff) <= 0.15:
                    rel_pct = 100.0 * abs_diff / v1
                    if abs(rel_pct - claimed) >= 0.4:
                        contradictions.append({
                            "node_id": node.id,
                            "section_title": section_name,
                            "category": "百分点与相对百分比混用",
                            "category_en": "Percentage Points vs. Relative % Ambiguity",
                            "bottleneck_tag": "internal_contradiction",
                            "issue_dimension": "scientific_rigor",
                            "severity": "medium",
                            "char_start": pct_m.start(),
                            "char_end": pct_m.end(),
                            "matched_text": pct_m.group(0),
                            "why": f"从 {v1:g}% 到 {v2:g}% 的绝对差为 {abs_diff:g} 个百分点（相对变化约 {rel_pct:.1f}%），不宜直接写为 {claimed:g}% 提升。",
                            "why_en": f"Change from {v1:g}% to {v2:g}% is {abs_diff:g} percentage points (~{rel_pct:.1f}% relative), not a {claimed:g}% relative gain.",
                            "misconception": "审稿人常将绝对百分点写成相对百分比视为量化表述不严谨。",
                            "misconception_en": "Reviewers flag absolute percentage-point deltas written as relative percentage improvements.",
                            "suggestion_hint": f"明确改为“{abs_diff:g} percentage points”（或同时写明绝对百分点与相对提升）。",
                            "suggestion_hint_en": f"Clarify as '{abs_diff:g} percentage points' (or state both absolute pp and relative %).",
                            "guard_hint": "Preserve exact baseline and target percentages.",
                        })

        # 3a. Collect "no additional parameters" prose claims
        if node.type in _PROSE:
            zm = _NO_EXTRA_PARAMS_RE.search(text)
            if zm:
                zero_param_claims.append((node, section_name, zm))

        # 3b. Collect parameter tables with adjacent model parameter counts (e.g., 130M vs 131M)
        if node.type == "table" and re.search(r"\bparam(?:eter)?s?\b", text, re.I):
            p_vals = [
                float(pm.group(1)) * (1e9 if pm.group(2) == "B" else (1e6 if pm.group(2) == "M" else 1e3))
                for pm in _PARAM_NUM_RE.finditer(text)
            ]
            # Look for tight pairs differing by 0.1%..5% (typical small router overhead like 130M -> 131M)
            for a_i in range(len(p_vals)):
                for b_i in range(a_i + 1, min(len(p_vals), a_i + 5)):
                    lo, hi = min(p_vals[a_i], p_vals[b_i]), max(p_vals[a_i], p_vals[b_i])
                    if lo >= 1e6 and 0.001 <= (hi - lo) / lo <= 0.05:
                        table_param_pairs.append((node.id, lo, hi, node.label or node.id))
                        break
                if table_param_pairs and table_param_pairs[-1][0] == node.id:
                    break

    if zero_param_claims and table_param_pairs:
        tbl_nid, lo, hi, tbl_lbl = table_param_pairs[0]
        for znode, zsec, zm in zero_param_claims[:2]:
            contradictions.append({
                "node_id": znode.id,
                "section_title": zsec,
                "category": "零参数增量宣称与表格参数量冲突",
                "category_en": "Zero-Parameter-Overhead Claim Conflicts with Parameter Table",
                "bottleneck_tag": "internal_contradiction",
                "issue_dimension": "scientific_rigor",
                "severity": "high",
                "char_start": zm.start(),
                "char_end": zm.end(),
                "matched_text": zm.group(0),
                "why": f"正文宣称“{zm.group(0)}”，但参数表（{tbl_lbl}）显示参数量存在细微增长（约 {lo/1e6:g}M → {hi/1e6:g}M）。",
                "why_en": f"Prose claims '{zm.group(0)}', but parameter table ({tbl_lbl}) shows a small increase (~{lo/1e6:g}M -> {hi/1e6:g}M).",
                "misconception": "若表内包含路由/投影新增参数却在正文声称零参数增加，盲审会直接判事实不通过。",
                "misconception_en": "Claiming zero parameter increase while reporting higher parameter counts in tables triggers immediate factual vetoes.",
                "suggestion_hint": "请作者核对是否为极小路由参数开销（如 <1% 额外参数），收窄绝对“零增加”表述。",
                "suggestion_hint_en": "Qualify as negligible parameter overhead (e.g., <1% router parameters) rather than literal zero increase.",
                "guard_hint": "Do NOT lock 'no additional parameters' into guard_conditions when tables report extra parameters.",
            })

    return contradictions


def _table_checks(node: StructuralNode, flag: Any) -> None:
    text = _COMMENT_RE.sub("", node.text)
    body = _TABULAR_BODY_RE.search(text)
    raw = body[1] if body else text
    raw = _TAB_RULE_RE.sub(" ", raw)
    rows = [row.split("&") for row in raw.split(r"\\") if "&" in row]
    if not rows:
        return
    numeric: dict[tuple[int, int], float] = {}
    col_vals: dict[int, list[float]] = {}
    row_vals: dict[int, list[float]] = {}
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            cleaned = _CELL_FMT_RE.sub("", cell)
            value = _NUMBER.search(cleaned)
            if value and not _ALPHA_RE.search(cleaned[: value.start()]):
                v = _parse_num_str(value[0])
                numeric[i, j] = v
                col_vals.setdefault(j, []).append(v)
                row_vals.setdefault(i, []).append(v)
    if not numeric:
        return
    # Precompute O(1) column/row extrema once (fixes O(R*C*B) quadratic scan!)
    col_minmax = {j: (min(vs), max(vs), len(vs)) for j, vs in col_vals.items()}
    row_minmax = {i: (min(vs), max(vs), len(vs)) for i, vs in row_vals.items()}

    for (i, j), val in numeric.items():
        match = _BOLD.search(rows[i][j])
        if not match or _parse_num_str(match[1]) != val:
            continue
        c_min, c_max, c_len = col_minmax[j]
        r_min, r_max, r_len = row_minmax[i]
        header = rows[0][j] if j < len(rows[0]) else ""
        direction = _ARROW_DIR_RE.search(header)
        lower = _LOWER_HEADER_RE.search(header)
        higher = _HIGHER_HEADER_RE.search(header)
        if (direction or lower or higher) and c_len >= 2:
            minimize = direction[0] in (r"\downarrow", "↓") if direction else bool(lower)
            target = c_min if minimize else c_max
            inconsistent = val != target
        else:
            axes = [(mn, mx) for mn, mx, ln in ((c_min, c_max, c_len), (r_min, r_max, r_len)) if ln >= 2]
            inconsistent = bool(axes) and all(mn < val < mx for mn, mx in axes)
        if inconsistent:
            flag(
                node, "citation_rigor", "honest_baseline_comparison", "表格加粗值与极值不符",
                f"第 {i+1} 行第 {j+1} 列的加粗值 {val:g} 与可见极值或优化方向不一致。",
                "读者可能误判最优方法。", "核对比较组、优化方向和并列规则，再调整加粗。",
                quote=match[0],
                category_en="Bolded Table Value Disagrees with Column/Row Extremum",
                why_en=f"Bolded cell ({i+1},{j+1}) = {val:g} disagrees with visible column/row extremum or optimization direction.",
                misconception_en="Readers may misidentify the best-performing method.",
                hint_en="Verify comparison groups, optimization direction, and tie rules before bolding.",
            )
    missing_zh = []
    missing_en = []
    for name_en, name_zh, pat in _TABLE_CHECK_PATTERNS:
        if not pat.search(text):
            missing_en.append(name_en)
            missing_zh.append(name_zh)
    if missing_zh:
        flag(
            node, "citation_rigor", "honest_baseline_comparison", "表格比较条件待核对",
            "表中未识别到" + "、".join(missing_zh) + "。",
            "读者可能无法判断差异是否可靠。",
            "检查正文是否已给出这些信息。仅补充适用且有原始记录支持的条件。",
            category_en="Table Comparison Conditions to Verify",
            why_en="Table does not explicitly display: " + ", ".join(missing_en) + ".",
            misconception_en="Readers may lack enough context to judge whether differences are reliable.",
            hint_en="Verify whether units, uncertainty, seeds, and baselines appear in surrounding text; add only verified conditions.",
        )


def _additional_checks(nodes: list[StructuralNode], flag: Any) -> dict[str, int]:
    variants: dict[str, set[str]] = {}
    section_id = ""
    related = False
    references: dict[str, list[tuple[int, str, StructuralNode, re.Match[str]]]] = {}
    totals = dict(overloaded_symbols=0, repetition_pairs=0, complex_formula_count=0)

    # Single O(P) inverted-index pass for cross-paragraph repetitions!
    rep_hits, rep_pair_count = find_cross_paragraph_repetitions(nodes, stop_at_refs=False, return_pair_count=True)
    totals["repetition_pairs"] = rep_pair_count
    for rep_node, other_id, overlap, jaccard in rep_hits:
        flag(
            rep_node, "repetition_bloat", "concept_reduction", "跨段重复解释",
            f"与前文节点 {other_id} 的连续四词重合率为 {overlap:.0%}，实词 Jaccard 相似度为 {jaccard:.0%}。",
            "读者可能反复读到同一前提。", "合并同义铺垫，保留此处新增的条件、引用和结果。",
            category_en="Cross-Paragraph Repeated Explanation",
            why_en=f"Shares {overlap:.0%} 4-gram overlap ({jaccard:.0%} content Jaccard) with earlier node {other_id}.",
            misconception_en="Readers re-read the same premise twice instead of progressing.",
            hint_en="Compress duplicated setup into a brief forward reference and retain only newly introduced conditions or results.",
        )

    for index, node in enumerate(nodes):
        if node.type in ("comment", "code"):
            continue
        if node.type in ("section", "heading"):
            section_id = node.id
            variants = {}
            related = bool(_RELATED.match(_heading(node)))
        text = node.text
        if node.type in _PROSE:
            masked = _COMMENT_RE.sub(lambda m: " " * len(m[0]), text)
            for ref in _REF.finditer(masked):
                for key in ref[1].split(","):
                    references.setdefault(key.strip(), []).append((index, section_id, node, ref))
        if node.type == "paragraph" and related and not _SYNTHESIS.search(text):
            keys = {key for _, _, group in citation_spans(text) for key in group}
            if len(keys) >= 4:
                flag(
                    node, "prose_clarity", "unify_prior_methods", "相关工作逐篇罗列",
                    f"本段引用 {len(keys)} 项工作，未见对比或归类提示。",
                    "读者难以看出研究缺口。", "按共同假设、比较轴和分歧归类，说明本研究解决的具体缺口。",
                    category_en="Chronological Related-Work Laundry List",
                    why_en=f"Cites {len(keys)} works in one paragraph without explicit comparison axes or taxonomy cues.",
                    misconception_en="Readers cannot tell which shared assumption this paper challenges.",
                    hint_en="Reorganize along 2-3 conceptual axes and state the exact gap resolved by this work.",
                )
        if node.type != "equation" and node.type not in _PROSE:
            continue
        fragments = [m[0] for m in _MATH.finditer(text)]
        math_txt = text if node.type == "equation" else " ".join(fragments)
        math_txt = _MATH_STRIP_ENV_RE.sub(" ", math_txt)
        symbols: set[str] = set()
        for match in _SYMBOL.finditer(math_txt):
            base = next(v for v in match.groups() if v).lower()
            symbol = _WHITESPACE_RE.sub("", match[0])
            symbols.add(symbol)
            seen = variants.setdefault(base, set())
            if len(seen) == 2 and symbol not in seen:
                totals["overloaded_symbols"] += 1
                glyphs = ", ".join(sorted(seen | {symbol}))
                flag(
                    node, "formula_clarity", "notation_alignment", "同节符号字形过载",
                    f"同一字母出现多种写法 {glyphs}。",
                    "读者容易混淆变量、向量和集合。", "明示字形约定，核对作用域后再考虑简化符号。",
                    quote=match[0],
                    category_en="Overloaded Symbol Variants in Same Section",
                    why_en=f"Same base letter appears in multiple glyph styles ({glyphs}) within one section.",
                    misconception_en="Readers easily confuse scalar, vector, and set variants.",
                    hint_en="State the glyph convention explicitly or unify redundant variants via global alpha-renaming.",
                )
            seen.add(symbol)
        operators = len(_MATH_OPS_RE.findall(math_txt))
        reasons_zh: list[str] = []
        reasons_en: list[str] = []
        if len(symbols) >= 9:
            reasons_zh.append(f"{len(symbols)} 种变量写法")
            reasons_en.append(f"{len(symbols)} distinct symbol variants")
        if _CLUTTER.search(math_txt):
            reasons_zh.append("嵌套上下标或叠加重音")
            reasons_en.append("nested sub/superscripts or stacked accents")
        if operators >= 3 and r"\underbrace" not in math_txt:
            reasons_zh.append(f"{operators} 个求和、乘积或积分算子缺少显式分组")
            reasons_en.append(f"{operators} sum/prod/integral operators without visual grouping")
        if reasons_zh:
            totals["complex_formula_count"] += 1
            flag(
                node, "formula_clarity", "equation_decomposition", "公式视觉层次与符号负担",
                "检测到" + "、".join(reasons_zh) + "。",
                "即使数学专家也可能难以从重复因子中看出主导项。",
                "用语义分组、局部记号或分行突出主导项，保持全部指标和运算顺序。",
                quote=max(fragments, key=len, default="") if node.type != "equation" else "",
                category_en="Dense Formula Visual Hierarchy",
                why_en="Detected " + ", ".join(reasons_en) + ".",
                misconception_en="Even domain experts struggle to isolate the dominant term at first glance.",
                hint_en="Introduce semantic grouping or line breaks to highlight the dominant term while keeping every index exact.",
            )

    # Cache sentence spans per prose node so multi-ref nodes aren't re-split per ref!
    prose_spans_cache: dict[str, list[tuple[int, int, str]]] = {}
    section_id = ""
    for index, node in enumerate(nodes):
        if node.type in ("section", "heading"):
            section_id = node.id
        if node.type not in ("figure", "table"):
            continue
        if node.type == "table":
            _table_checks(node, flag)
        labels = node.metadata.get("labels") or ([node.label] if node.label else [])
        refs = sorted((r for label in labels for r in references.get(label, [])), key=lambda r: r[0])
        if refs and (refs[0][1] != section_id or refs[0][0] - index >= 6):
            flag(
                node, "figure_visual", "figure_placement", "图表与首次引用位置脱节",
                "首次引用位于另一节或晚于图表至少六个节点。",
                "读者必须翻页寻找证据。", "复核图表必要性，将其靠近首次需要该证据的主张。",
                category_en="Figure/Table Placed Far from First Reference",
                why_en="First body reference appears in another section or >= 6 nodes away.",
                misconception_en="Readers must flip pages to locate the referenced visual evidence.",
                hint_en="Place the figure/table close to the claim that first depends on it.",
            )
        source = node.text if node.type == "table" else (node.metadata.get("caption") or "")
        source = _LABEL_STRIP.sub("", source)
        values = {_parse_num_str(x) for x in _NUMBER.findall(source)}
        for _, _, prose, ref in refs:
            spans = prose_spans_cache.get(prose.id)
            if spans is None:
                spans = _sentence_spans(prose.text)
                prose_spans_cache[prose.id] = spans
            sentence = next((s for a, b, s in spans if a <= ref.start() < b), "")
            if len(ref[1].split(",")) > 1 or len(_REF.findall(sentence)) > 1:
                continue
            clean = _REF_CITE_STRIP.sub("", sentence)
            numbers = [m[0] for m in _NUMBER.finditer(clean) if _parse_num_str(m[0]) not in values]
            if numbers:
                joined = ", ".join(numbers)
                flag(
                    prose, "citation_rigor", "proxy_vs_real_metric", "正文与图表数值待核对",
                    f"引用 {ref[1]} 的句中数值 {joined} 未在对应表格或图注中找到。",
                    "可能涉及舍入、派生差值或仅在图像中可见的读数。",
                    "逐项核对单位、分母、计算过程和原始数据。",
                    quote=sentence,
                    category_en="Prose-to-Table/Caption Number Mismatch to Verify",
                    why_en=f"Numbers ({joined}) in sentence referencing {ref[1]} do not appear verbatim in the target table/caption.",
                    misconception_en="May reflect unmarked rounding, derived deltas, or plot-only values.",
                    hint_en="Verify units, denominators, rounding markers (~), and exact source cells.",
                )
    return totals


def _unqualified_superlatives(text: str):
    for match in EMPTY_SUPERLATIVE_RE.finditer(text):
        window = text[max(0, match.start() - 60) : match.end() + 80]
        if not _QUANT_CONTEXT_RE.search(window):
            yield match


def compute_document_metrics(nodes: list[StructuralNode], *, tex_metrics: dict[str, Any] | None = None) -> dict[str, Any]:
    tex_metrics = _tex_measurement(nodes, tex_metrics)
    nodes = _main_body_nodes(nodes)
    return {**_prose_metrics(nodes, tex_metrics=tex_metrics), **_additional_checks(nodes, lambda *a, **kw: None)}


def _prose_metrics(
    nodes: list[StructuralNode],
    *,
    intro_pair: tuple[StructuralNode | None, list[StructuralNode]] | None = None,
    refs: set[str] | None = None,
    tex_metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute transparent, reproducible structural and prose metrics."""
    first_body = _first_body_index(nodes)
    prose_nodes = [
        n for i, n in enumerate(nodes)
        if not _is_preamble_node(n, i, first_body) and n.type in _PROSE
    ]
    sentence_lengths: list[int] = []
    paragraph_lengths: list[int] = []
    hedge_hits = 0
    vague_hits = 0
    passive_hits = 0
    nominal_hits = 0
    mechanical_hits = 0
    total_words = 0
    abstract_words = 0
    word_counter = _word_counter(tex_metrics)

    leads = _formula_leads(nodes)
    by_node = _reading_spans(prose_nodes)
    for n in prose_nodes:
        spans = by_node[n.id]
        if n.type == "abstract":
            text = re.sub(r"\\(?:begin|end)\s*\{abstract\}|^\s*(?:Abstract|摘要)\s*[:.：–—-]?", "", n.text, flags=re.I)
            w = count_prose_words(text)
            abstract_words += w
        else:
            w = sum(word_counter(span["text"]) for span in spans)
            total_words += w
        if n.type in ("paragraph", "abstract"):
            paragraph_lengths.append(w)
        for i, span in enumerate(spans):
            s = span["text"]
            if n.type != "abstract" and not _fragment_reason(s) and not (n.id in leads and i == len(spans) - 1):
                sentence_lengths.append(word_counter(s))
        hedge_hits += len(HEDGE_RE.findall(n.text))
        vague_hits += sum(1 for _ in _unqualified_superlatives(n.text))
        passive_hits += len(PASSIVE_RE.findall(n.text))
        nominal_hits += len(NOMINALIZATION_RE.findall(n.text))
        mechanical_hits += len(MECHANICAL_TRANSITION_RE.findall(n.text))

    avg_sent = round(sum(sentence_lengths) / len(sentence_lengths), 2) if sentence_lengths else 0.0
    if len(sentence_lengths) >= 2:
        mean_s = sum(sentence_lengths) / len(sentence_lengths)
        std_s = math.sqrt(sum((x - mean_s) ** 2 for x in sentence_lengths) / len(sentence_lengths))
        rhythm_burstiness = round(std_s / mean_s, 3) if mean_s > 0 else 0.0
    else:
        rhythm_burstiness = 0.0

    long_sentences = sum(1 for x in sentence_lengths if x >= 30)
    very_long_paragraphs = sum(1 for x in paragraph_lengths if x >= 180)
    figure_nodes = [n for n in nodes if n.type == "figure"]
    table_nodes = [n for n in nodes if n.type == "table"]
    heading, intro = intro_pair if intro_pair is not None else _introduction(nodes)
    intro_rows = _intro_evidence(intro, word_counter=word_counter)
    measured = _body_measurement(nodes, tex_metrics, total_words, heading, intro_rows)
    total_words = measured["main_body_words"]
    ref_set = refs if refs is not None else _references(nodes)
    theorem_nodes = [n for n in nodes if n.type in ("theorem", "lemma", "proposition", "corollary")]

    return {
        "evidence_source": "computed",
        **measured,
        "word_count": total_words + abstract_words,
        "word_count_scope": "Abstract and main prose. Introduction share uses main_body_words only.",
        "abstract_words": abstract_words,
        "intro_word_count": measured["intro_total_words"],
        **_marker_offsets(intro_rows),
        "intro_paragraph_count": _intro_paragraph_count(intro, intro_rows),
        "intro_hedge_or_filler_count": sum(len(HEDGE_RE.findall(n.text)) for n in intro),
        "figures_without_caption": sum(not live_caption(n) for n in figure_nodes),
        "unreferenced_figures_or_tables": sum(_orphan(n, ref_set) for n in figure_nodes + table_nodes),
        "sentence_count": len(sentence_lengths),
        "paragraph_count": len(paragraph_lengths),
        "avg_sentence_words": avg_sent,
        "sentence_rhythm_cv": rhythm_burstiness,
        "long_sentences_30plus": long_sentences,
        "dense_paragraphs_180plus": very_long_paragraphs,
        "equation_count": measured["equation_count_main"],
        "theorem_count": len(theorem_nodes),
        "figure_count": len(figure_nodes),
        "table_count": len(table_nodes),
        "hedge_or_filler_count": hedge_hits,
        "over_defense_count": hedge_hits + vague_hits,
        "vague_superlative_count": vague_hits,
        "passive_voice_count": passive_hits,
        "nominalization_density_per_100w": round(100.0 * nominal_hits / max(1, total_words + abstract_words), 2),
        "mechanical_transition_count": mechanical_hits,
        "note_en": "All metrics are deterministically computed to highlight potential reading friction; they are not acceptance predictors.",
        "note": "所有指标均为确定性程序直接计算，仅用于定位潜在阅读摩擦，不代表科学质量或录用概率。",
    }


def _structural_findings(
    nodes: list[StructuralNode],
    metrics: dict[str, Any],
    *,
    intro_pair: tuple[StructuralNode | None, list[StructuralNode]] | None = None,
    refs: set[str] | None = None,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    ref_set = refs if refs is not None else _references(nodes)
    heading, intro = intro_pair if intro_pair is not None else _introduction(nodes)
    section = ""

    def flag(
        node: StructuralNode,
        dimension: str,
        tag: str,
        category: str,
        why: str,
        risk: str,
        hint: str,
        *,
        severity: str = "medium",
        quote: str = "",
        category_en: str = "",
        why_en: str = "",
        misconception_en: str = "",
        hint_en: str = "",
    ) -> None:
        start = node.text.find(quote) if quote else -1
        if start >= 0:
            end = start + len(quote)
        else:
            start, end = 0, _snap_span_end(node.text, 180)
        findings.append({
            "node_id": node.id,
            "section_title": sections[node.id],
            "category": category,
            "category_en": category_en or category,
            "bottleneck_tag": tag,
            "issue_dimension": dimension,
            "scientific_charm_hook": "",
            "severity": severity,
            "char_start": start,
            "char_end": end,
            "matched_text": node.text[start:end],
            "why": why,
            "why_en": why_en or why,
            "misconception": risk,
            "misconception_en": misconception_en or risk,
            "suggestion_hint": hint,
            "suggestion_hint_en": hint_en or hint,
            "guard_hint": "保留标签、交叉引用、证据边界和必要假设，不补造数据或冲突。",
            "guard_hint_en": "Preserve labels, cross-references, evidence boundaries, and assumptions; never fabricate data or conflict.",
        })

    sections: dict[str, str] = {}
    for n in nodes:
        if n.type in ("section", "heading"):
            section = _heading(n)
        sections[n.id] = section
    metrics.update(_additional_checks(nodes, flag))

    if heading and intro:
        words, share = metrics["intro_word_count"], metrics["intro_share_pct"]
        if words >= 1200 or (metrics["main_body_words"] >= 2500 and 100 * words >= 26 * metrics["main_body_words"]):
            flag(
                heading, "curiosity_tension", "missing_expectation_gap", "引言篇幅偏长",
                f"引言共 {words} 词，占全文 {share}%，核心贡献可能出现过晚。",
                "读者可能在背景和防御性限定中错过研究问题。",
                "核查是否有重复铺垫，把必要限定贴近对应主张。",
                category_en="Long Introduction Budget",
                why_en=f"Introduction spans {words} words ({share}% of body), delaying the main technical contribution.",
                misconception_en="Readers may lose focus before reaching the core discovery.",
                hint_en="Check for redundant setup and keep necessary qualifications close to each claim.",
            )
        first = next((n for n in intro if n.type == "paragraph"), None)
        marker = metrics["profile_marker_offset"]
        if first is not None and (marker is None or marker >= 250):
            flag(
                first, "curiosity_tension", "flat_opening", "引言开篇问题感偏弱",
                "引言开头约 250 词内未检出问号或常见转折信号。",
                "读者可能还不知道为何值得继续读。",
                "若问题尚不明确，可用一个真实的预期落差或具体例子引出研究问题，无需刻意设问。",
                severity="low",
                category_en="Low Epistemic Tension in Opening 250 Words",
                why_en="No explicit contrast, obstruction, or puzzle marker detected in the opening ~250 words.",
                misconception_en="Readers may not immediately see why existing approaches fall short.",
                hint_en="Juxtapose the reasonable prior expectation against the verified obstruction early without spamming '?'.",
            )

    if metrics["main_body_words"] >= 2500 and not metrics["figure_count"]:
        target = heading or next(
            (n for n in nodes if n.type in ("section", "heading") and _METHOD.match(_heading(n))),
            None,
        ) or next((n for n in nodes if n.type in _PROSE), None)
        if target:
            flag(
                target, "figure_visual", "visual_hierarchy", "长文缺少直觉示意图",
                f"全文 {metrics['word_count']} 词，未识别到插图。",
                "读者需要在脑中拼接多个步骤才能理解机制。",
                "考虑在首次提出核心困难处并排展示基线的失败情形和方法的关键变化，注明示意图的适用边界。",
                category_en="Long Manuscript Without Visual Anchor",
                why_en=f"Manuscript has {metrics['word_count']} words and 0 figures.",
                misconception_en="Readers must assemble multi-step mechanisms purely in working memory.",
                hint_en="Consider a minimal side-by-side schematic contrasting baseline failure vs. proposed change.",
            )

    for node in nodes:
        if node.type not in ("figure", "table"):
            continue
        caption = live_caption(node)
        if caption_needs_review(caption):
            flag(
                node, "figure_visual", "figure_caption_self_contained",
                "图表说明可能是占位文本" if caption else "缺少图表说明",
                "未识别到具体图表说明。请结合原页核对图示与正文的对应关系。",
                "读者可能把示意关系当成实测结果，或混淆符号和比较条件。",
                "点明图表要回答的问题、坐标与符号含义、对照条件和有证据支持的主要观察。",
                quote=caption,
                category_en="Possible Placeholder Caption" if caption else "Missing Figure/Table Caption",
                why_en="No specific caption was identified. Verify the visual against the original page.",
                misconception_en="Readers may misread encodings, baselines, or comparison scope.",
                hint_en="State visual encodings, fixed comparison conditions, and the visible conditional takeaway.",
            )
        if _orphan(node, ref_set):
            flag(
                node, "figure_visual", "visual_hierarchy", "图表缺少正文引用",
                "未找到图表标签或对应的正文交叉引用。",
                "读者难以判断图表支撑哪一步论证。",
                r"核对唯一的 \label，在相关主张首次出现处用 \ref 指向图表并解释应观察的差异。",
                category_en="Unreferenced Figure/Table",
                why_en="No body cross-reference (\\ref) found pointing to this figure/table label.",
                misconception_en="Readers cannot see which claim this visual supports.",
                hint_en=r"Verify a unique \label and cite it via \ref at the first supporting claim.",
            )
    return findings


def analyze_document(nodes: list[StructuralNode], *, tex_metrics: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Produce metrics and annotations in one shared pass over references & intro."""
    tex_metrics = _tex_measurement(nodes, tex_metrics)
    nodes = _main_body_nodes(nodes)
    intro_pair = _introduction(nodes)
    refs = _references(nodes)
    metrics = _prose_metrics(nodes, intro_pair=intro_pair, refs=refs, tex_metrics=tex_metrics)
    findings = detect_computed_findings(nodes, metrics=metrics, intro_pair=intro_pair, refs=refs)
    return metrics, findings


def detect_computed_findings(
    nodes: list[StructuralNode],
    *,
    metrics: dict[str, Any] | None = None,
    intro_pair: tuple[StructuralNode | None, list[StructuralNode]] | None = None,
    refs: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Produce deterministic, span-anchored reading-friction and internal-contradiction candidates."""
    tex_metrics = _tex_measurement(nodes, None) if metrics is None else None
    nodes = _main_body_nodes(nodes)
    findings: list[dict[str, Any]] = []
    # Stage 1.5 Pre-Edit Internal Contradictions first (highest scientific leverage!)
    findings.extend(detect_internal_contradictions(nodes))

    seen_symbols: set[str] = set()
    first_body = _first_body_index(nodes)
    section_name = ""
    for idx, node in enumerate(nodes):
        if node.type in ("code", "comment") or _is_preamble_node(node, idx, first_body):
            continue
        if node.type in ("section", "heading") and node.title:
            section_name = node.title
            continue

        text = node.text
        if not text.strip():
            continue

        # 1. Overly defensive / filler language (excludes protected epistemic priority qualifiers!)
        for m in HEDGE_RE.finditer(text):
            phrase = m.group(0)
            findings.append({
                "node_id": node.id,
                "section_title": section_name,
                "category": "过度防御 / 冗余过渡",
                "category_en": "Posture Filler / Defensive Disclaimer",
                "bottleneck_tag": "defensive_hedging",
                "issue_dimension": "over_defense",
                "scientific_charm_hook": "",
                "severity": "medium",
                "char_start": m.start(),
                "char_end": m.end(),
                "matched_text": phrase,
                "why": f"出现典型防御或空转短语“{phrase}”。读者在看到真实边界或结论前先读到姿态表述，容易稀释重点。",
                "why_en": f"Contains posture disclaimer '{phrase}', diluting focus before stating actual scope conditions.",
                "misconception": "读者难以分清这是真正决定命题真假的科学前提，还是应付假想审稿人的礼貌免责声明。",
                "misconception_en": "Readers cannot easily distinguish true validity assumptions from polite boilerplate.",
                "suggestion_hint": "若是决定定理/实验成立的硬条件，请把条件直接贴到核心主张旁；若仅是空转过渡，直接删除。",
                "suggestion_hint_en": "Remove posture filler and attach true validity conditions directly next to the claim.",
                "guard_hint": "切勿删除任何真正影响结论成立的假设、样本范围或负结果限制。",
                "guard_hint_en": "Never drop real assumptions, priority qualifiers, sample scope, or negative results.",
            })

        # 2. Unqualified superlatives / vague claims
        for m in _unqualified_superlatives(text):
            phrase = m.group(0)
            findings.append({
                "node_id": node.id,
                "section_title": section_name,
                "category": "空泛评价 / 缺少比较对象",
                "category_en": "Unqualified Superlative Without Baseline",
                "bottleneck_tag": "honest_baseline_comparison",
                "issue_dimension": "over_defense",
                "scientific_charm_hook": "",
                "severity": "medium",
                "char_start": m.start(),
                "char_end": m.end(),
                "matched_text": phrase,
                "why": f"评价词“{phrase}”邻近未见具体基线、指标、量级或可核查对象。",
                "why_en": f"Evaluative phrase '{phrase}' lacks nearby baseline, metric, or verifiable magnitude.",
                "misconception": "同行读者无法判断改进发生在哪个基准、以何种资源为分母、改变了哪个具体量。",
                "misconception_en": "Peers cannot verify which benchmark, denominator, or quantity improved.",
                "suggestion_hint": "删去空泛形容词，替换为可独立判真的具体变化量、基线和条件（或若无对应证据则主动收窄）。",
                "suggestion_hint_en": "Replace vague praise with verifiable delta, baseline, and scope (or narrow the claim).",
                "guard_hint": "严禁编造原稿没有的数值、加速比或基线对比。",
                "guard_hint_en": "Never invent unmeasured numbers, speedups, or baselines.",
            })

        # 3. Equation motivation check
        if node.type == "equation":
            prev_node = nodes[idx - 1] if idx > 0 else None
            next_node = nodes[idx + 1] if idx + 1 < len(nodes) else None
            prev_txt = prev_node.text if prev_node else ""
            next_txt = next_node.text if next_node else ""

            weak_lead = bool(_WEAK_EQ_LEAD_RE.search(prev_txt.strip()))
            missing_post_check = (
                next_node is None
                or next_node.type in ("equation", "section", "heading")
                or not _POST_EQ_CHECK_RE.search(next_txt[:260])
            )
            if weak_lead or missing_post_check:
                reasons_zh: list[str] = []
                reasons_en: list[str] = []
                if weak_lead:
                    reasons_zh.append("式前仅用空泛引导语引出公式，未在读者心中建立待回答的具体问题或比较量")
                    reasons_en.append("formula is introduced by generic boilerplate without stating the target quantity")
                if missing_post_check:
                    reasons_zh.append("式后缺少端点代入、量纲/特例检验或逐项直觉解读，读者易被公式打断")
                    reasons_en.append("missing post-equation limiting case, baseline reduction, or dominant-term interpretation")
                findings.append({
                    "node_id": node.id,
                    "section_title": section_name,
                    "category": "公式缺少动机 / 缺少式后解读",
                    "category_en": "Equation Missing Pre-Motivation or Post-Unpacking",
                    "bottleneck_tag": "unmotivated_equation",
                    "issue_dimension": "formula_clarity",
                    "scientific_charm_hook": "让读者带着一个具体问题读公式，再用原稿允许的特例看清关键项的作用。",
                    "severity": "high",
                    "char_start": 0,
                    "char_end": len(text),
                    "matched_text": text[:160],
                    "why": "；".join(reasons_zh) + "。",
                    "why_en": "; ".join(reasons_en) + ".",
                    "misconception": "读者看到公式时只知道“接下来有一个推导”，却不知道该式回答了自己刚才产生的哪个疑问，也无法通过极端特例直觉验算。",
                    "misconception_en": "Readers encounter the equation without knowing which comparison it resolves or what limiting case checks it.",
                    "suggestion_hint": "式前明确读者此刻想比较哪两个量/变量；式后补一句特例代入、极限检验或关键项直觉，而非逐符号照读公式。",
                    "suggestion_hint_en": "State the controlled quantity before the display and unpack the dominant term or limiting reduction right after.",
                    "guard_hint": "保持公式本身所有符号、量词、上下标、不等号方向与假设条件完全不变。",
                    "guard_hint_en": "Keep all formal symbols, quantifiers, indices, inequality directions, and assumptions unchanged.",
                })

        # 4. Dense wall-of-text paragraph (> 190 words) or overly long sentences (>= 45 words)
        if node.type in ("paragraph", "abstract"):
            wc = count_words(text)
            if wc >= 190:
                span_end = _snap_span_end(text, 220)
                findings.append({
                    "node_id": node.id,
                    "section_title": section_name,
                    "category": "段落过长 / 信息过载",
                    "category_en": "Dense Wall-of-Text Paragraph",
                    "bottleneck_tag": "jargon_pileup",
                    "issue_dimension": "prose_clarity",
                    "scientific_charm_hook": "把关键转折单独成句，让读者一眼看清哪条证据改变了判断。",
                    "severity": "medium",
                    "char_start": 0,
                    "char_end": span_end,
                    "matched_text": text[:span_end],
                    "why": f"该段长达约 {wc} 词，将多个逻辑判断或定义压在同一视觉块中，读者缺乏呼吸与停顿节点。",
                    "why_en": f"Paragraph spans ~{wc} words, compressing multiple turns or definitions into one dense block.",
                    "misconception": "重要转折或核心条件容易被埋在长段中段，读者跳读时极易遗漏关键前提。",
                    "misconception_en": "Key turns and conditions buried mid-paragraph are easily missed during skimming.",
                    "suggestion_hint": "按“预期建立 → 转折/证据 → 结论边界”拆分为 2 段，并用短句在转折处收束。",
                    "suggestion_hint_en": "Split into focused beats (setup -> turn/evidence -> boundary) with crisp short landing sentences.",
                    "guard_hint": "拆分段落时保持所有定义、引用和条件之间的逻辑先后顺序不断裂。",
                    "guard_hint_en": "Maintain exact ordering of definitions, citations, and conditions when splitting.",
                })
            else:
                for cs, ce, s in _sentence_spans(text):
                    sw = count_words(s)
                    if sw >= 45 and ce > cs:
                        findings.append({
                            "node_id": node.id,
                            "section_title": section_name,
                            "category": "超长难句 / 节奏僵硬",
                            "category_en": "Overly Long Sentence (>= 45 words)",
                            "bottleneck_tag": "jargon_pileup",
                            "issue_dimension": "prose_clarity",
                            "scientific_charm_hook": "",
                            "severity": "low",
                            "char_start": cs,
                            "char_end": ce,
                            "matched_text": text[cs:ce],
                            "why": f"单句约 {sw} 词，嵌套从句与名词化较重，增加工作记忆负担。",
                            "why_en": f"Sentence spans ~{sw} words with heavy subordination, increasing reader working-memory load.",
                            "misconception": "长句中限定词的作用域容易产生歧义（例如 only / under assumption 究竟修饰哪个分句）。",
                            "misconception_en": "Nested clauses blur which condition modifies which claim.",
                            "suggestion_hint": "拆为“先定主语与动作，再补条件与数值”的一长一短两句，保持长短句交替。",
                            "suggestion_hint_en": "Split cleanly without breaking quantifier or condition scope.",
                            "guard_hint": "拆句时严禁改变条件从句的作用域与量词顺序。",
                            "guard_hint_en": "Never alter conditional scope or quantifier order when splitting sentences.",
                        })
                        break

        # 5. Inline math symbol appearing before introduction
        if node.type in ("paragraph", "theorem", "lemma", "proposition", "corollary"):
            for mm in LATEX_SYMBOL_RE.finditer(text):
                expr = mm.group(1)
                vars_in_expr = [v for v in SINGLE_VAR_RE.findall(expr) if v not in COMMON_NON_VARS and len(v) >= 2]
                if not vars_in_expr:
                    continue
                context_before = text[max(0, mm.start() - 50) : mm.start()]
                context_after = text[mm.end() : min(len(text), mm.end() + 50)]
                is_defining = bool(DEFINE_CUE_RE.search(context_before) or DEFINE_CUE_RE.search(context_after))
                unseen = [v for v in vars_in_expr if v not in seen_symbols]
                if unseen and not is_defining and idx >= 2:
                    sym_str = ", ".join(unseen[:3])
                    findings.append({
                        "node_id": node.id,
                        "section_title": section_name,
                        "category": "符号未先定义 / 回查摩擦",
                        "category_en": "Symbol Used Before Explicit Definition",
                        "bottleneck_tag": "unmotivated_definition",
                        "issue_dimension": "formula_clarity",
                        "scientific_charm_hook": "先说清这个量代表什么，让读者第一次看到符号就能把它和研究对象联系起来。",
                        "severity": "low",
                        "char_start": mm.start(),
                        "char_end": mm.end(),
                        "matched_text": mm.group(0),
                        "why": f"带下标符号 {sym_str} 首次出现于正文，前后 50 字符内未检测到显式定义引导词。",
                        "why_en": f"Subscripted symbol(s) {sym_str} appear without an explicit nearby defining cue.",
                        "misconception": "读者需要中断阅读往上翻查符号含义，产生不必要的查找停顿（而非有价值的思考停顿）。",
                        "misconception_en": "Readers must backtrack to look up symbol meaning.",
                        "suggestion_hint": "在该符号首次出现处补充简短的自然语言含义、维度或作用域，或将局部符号后置到首次使用处。",
                        "suggestion_hint_en": "Add a concise inline definition at first use or defer the symbol until needed.",
                        "guard_hint": "不改动数学符号本身的命名或跨节定义一致性。",
                        "guard_hint_en": "Keep symbol naming consistent across all sections.",
                    })
                seen_symbols.update(vars_in_expr)

    findings.extend(
        _structural_findings(
            nodes,
            metrics if metrics is not None else _prose_metrics(nodes, intro_pair=intro_pair, refs=refs, tex_metrics=tex_metrics),
            intro_pair=intro_pair,
            refs=refs,
        )
    )
    return findings
