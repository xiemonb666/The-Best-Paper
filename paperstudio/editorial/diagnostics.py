"""Offline deterministic reading-experience & structural diagnostics.

All metrics and findings emitted by this module are strictly tagged
`evidence_source = "computed"` — transparent, reproducible, zero network calls,
and zero invented scores.
"""

from __future__ import annotations

import math
import re
from typing import Any

from paperstudio.citation.verifier import citation_spans
from paperstudio.models import StructuralNode

EN_WORD_RE = re.compile(r"[A-Za-z]+(?:[-'’][A-Za-z]+)*")
CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
SENTENCE_SPLIT_RE = re.compile(r"(?<![A-Z][a-z]\.)(?<!e\.g\.)(?<!i\.e\.)(?<!et al\.)(?<!Fig\.)(?<!Eq\.)(?<!Sec\.)(?<!Thm\.)[.!?。！？]+(?:\s+|$)")

HEDGE_RE = re.compile(
    r"\b(?:we do not claim|does not necessarily imply|beyond the scope of this (?:paper|work)|"
    r"we make no claim|should not be interpreted as|it is worth noting that|it should be noted that|"
    r"to the best of our knowledge|we cautiously|interestingly|importantly|notably)\b",
    re.I,
)
EMPTY_SUPERLATIVE_RE = re.compile(
    r"\b(?:novel|state[- ]of[- ]the[- ]art|sota|comprehensive framework|significantly (?:improves?|outperforms?|tighter)|"
    r"superior|powerful|unprecedented|groundbreaking|breakthrough|dramatically|vastly|effortlessly|seamlessly)\b",
    re.I,
)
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


def _snap_span_end(text: str, limit: int) -> int:
    """Snap a highlight span end to a sentence or word boundary (never mid-word)."""
    if len(text) <= limit:
        return len(text)
    # Prefer ending cleanly at a sentence boundary near `limit`
    for sep in (". ", "! ", "? ", "。", "\n"):
        pos = text.rfind(sep, max(40, limit // 2), limit + 1)
        if pos != -1:
            return pos + (1 if sep != "\n" else 0)
    # Otherwise back up to whitespace so we never split a word or LaTeX macro
    ws = text.rfind(" ", max(20, limit // 2), limit + 1)
    if ws != -1:
        return ws
    return limit


def _sentence_spans(text: str) -> list[tuple[int, int, str]]:
    """Locate sentences with exact raw character offsets in `text` (preserving newlines)."""
    spans: list[tuple[int, int, str]] = []
    start = 0
    for m in SENTENCE_SPLIT_RE.finditer(text):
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
        stripped.startswith(("\\pdfoutput", "\\documentclass", "\\usepackage", "\\newcommand", "\\renewcommand", "\\DeclareMathOperator", "\\def\\", "\\makeatletter", "\\newtheorem", "="))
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
    # Remove LaTeX commands before counting natural words
    stripped = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text)
    en = len(EN_WORD_RE.findall(stripped))
    cjk = len(CJK_CHAR_RE.findall(stripped))
    return en + cjk


_PROSE = {"paragraph", "abstract", "theorem", "lemma", "proposition", "corollary",
          "definition", "assumption", "proof"}
_INTRO = re.compile(r"^(?:introduction\b|intro\b|引言|绪论|前言)", re.I)
_METHOD = re.compile(r"^(?:(?:our |proposed )?methods?\b|methodology\b|approach\b|方法)", re.I)
_TENSION = re.compile(
    r"[?？]|\b(?:however|yet|surprisingly|paradox\w*|why|despite|contrary|challenge\w*|gaps?|fail\w*|degrad\w*)\b"
    r"|然而|为何|为什么|尽管|反而|矛盾|悖论|挑战|失效|退化", re.I,
)


def _heading(node: StructuralNode) -> str:
    title = node.title or node.text
    return re.sub(r"^(?:#+\s*|\\(?:sub)*section\*?\s*\{|(?:\d+(?:\.\d+)*|[IVX]+)[.)、]?\s+)",
                  "", title.strip()).strip()


def _introduction(nodes: list[StructuralNode]) -> tuple[StructuralNode | None, list[StructuralNode]]:
    heading = None
    prose = []
    for node in nodes:
        if node.type in ("heading", "section"):
            if heading is None:
                if _INTRO.match(_heading(node)):
                    heading = node
            elif node.metadata.get("level", 1) <= heading.metadata.get("level", 1):
                break
        elif heading is not None and node.type in _PROSE and node.type != "abstract":
            prose.append(node)
    return heading, prose


def _references(nodes: list[StructuralNode]) -> set[str]:
    refs = set()
    for node in nodes:
        if node.type in ("comment", "code"):
            continue
        text = re.sub(r"(?<!\\)%[^\n]*", "", node.text)
        for group in re.findall(r"\\(?:[cC]|auto)?ref\*?\s*\{([^{}]+)\}", text):
            refs.update(key.strip() for key in group.split(",") if key.strip())
    return refs


def _orphan(node: StructuralNode, refs: set[str]) -> bool:
    labels = node.metadata.get("labels") or ([node.label] if node.label else [])
    return not any(label in refs for label in labels)


_MATH = re.compile(r"(?<!\\)\$\$(.+?)\$\$|(?<!\\)\$([^$]+)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
_SYMBOL = re.compile(
    r"(?:\\(?:mathcal|mathbf|mathbb|mathsf|mathrm|mathfrak|boldsymbol|tilde|hat|bar|vec)\s*\{\s*"
    r"([A-Za-z])\s*\})|(?<![A-Za-z\\])([A-Za-z])(?![A-Za-z])|"
    r"\\(alpha|beta|gamma|delta|epsilon|theta|lambda|mu|nu|xi|pi|rho|sigma|tau|phi|psi|omega)(?![A-Za-z])", re.I
)
_CLUTTER = re.compile(
    r"[_^]\s*\{[^{}]*[_^]\s*\{|[_^]\s*\{[^{}]*,[^{}]*\}\s*[_^]\s*\{[^{}]*,[^{}]*\}"
    r"|\\(?:tilde|bar|hat|vec|widehat|widetilde)\s*\{\s*\\(?:tilde|bar|hat|vec|widehat|widetilde)\b"
)
_STOP = set("a an the of in on and or as for at by to from with is are has have been be was were that this these "
            "those we our it its can may which when each than then also using use not do both into such".split())
_RELATED = re.compile(r"^(?:related work|background|prior work)\b|^(?:相关工作|背景)", re.I)
_SYNTHESIS = re.compile(r"\b(?:unlike|in contrast|whereas|however|differ\w*|orthogonal|gaps?|ax[ie]s|categor\w+)\b"
                        r"|不同|然而|相比|区别|差异|类别|不足", re.I)
_REF = re.compile(r"\\(?:[cC]|auto)?ref\*?\s*\{([^{}]+)\}")
_NUMBER = re.compile(r"(?<![\w:])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?!\w)")
_BOLD = re.compile(r"\\(?:textbf|mathbf)\s*\{\s*\$?\s*([-+]?(?:\d+(?:\.\d+)?|\.\d+))")


def _table_checks(node, flag):
    text = re.sub(r"(?<!\\)%[^\n]*", "", node.text)
    body = re.search(r"\\begin\{tabular\*?\}(.*?)\\end\{tabular\*?\}", text, re.S)
    raw = body[1] if body else text
    raw = re.sub(r"\\(?:toprule|midrule|bottomrule|hline)\b", " ", raw)
    rows = [row.split("&") for row in re.split(r"\\\\", raw) if "&" in row]
    if not rows:
        return
    numeric = {}
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            cleaned = re.sub(r"\\(?:textbf|mathbf|emph|underline)\s*\{", "", cell)
            value = _NUMBER.search(cleaned)
            if value and not re.search(r"[A-Za-z]", cleaned[:value.start()]):
                numeric[i, j] = float(value[0])
    if not numeric:
        return
    for (i, j), val in numeric.items():
        match = _BOLD.search(rows[i][j])
        if not match or float(match[1]) != val:
            continue
        col = [v for (r, c), v in numeric.items() if c == j]
        row = [v for (r, c), v in numeric.items() if r == i]
        header = rows[0][j] if j < len(rows[0]) else ""
        direction = re.search(r"\\(?:up|down)arrow|[↑↓]", header)
        lower = re.search(r"\b(?:error|latency|loss|perplexity|rmse|mae|lower is better)\b", header, re.I)
        higher = re.search(r"\b(?:accuracy|acc|auc|throughput|higher is better)\b", header, re.I)
        if (direction or lower or higher) and len(col) >= 2:
            minimize = direction[0] in (r"\downarrow", "↓") if direction else bool(lower)
            target = min(col) if minimize else max(col)
            inconsistent = val != target
        else:
            axes = [values for values in (col, row) if len(values) >= 2]
            inconsistent = axes and all(min(values) < val < max(values) for values in axes)
        if inconsistent:
            flag(node, "citation_rigor", "honest_baseline_comparison", "表格加粗值与极值不符",
                 f"第 {i+1} 行第 {j+1} 列的加粗值 {val:g} 与可见极值或优化方向不一致。",
                 "读者可能误判最优方法。", "核对比较组、优化方向和并列规则，再调整加粗。", quote=match[0])
    checks = {
        "单位": r"%|\b(?:ms|sec|s|hz|gb|mb|kb|fps|flops|units?|unitless|seconds?|points?)\b|单位",
        "标准差或误差范围": r"\\pm(?![a-zA-Z])|±|\b(?:std|sd|se|ci|variance|confidence|error bars?|standard deviation)\b|标准差",
        "样本量或种子数": r"\bn\s*=\s*\d|\d+\s*(?:runs?|samples?|seeds?|trials?)\b|样本量",
        "基线对照": r"\b(?:baseline\w*|control|reference|vs)\b|\\[a-z]*cite|基线|对照",
    }
    missing = [name for name, pattern in checks.items() if not re.search(pattern, text, re.I)]
    if missing:
        flag(node, "citation_rigor", "honest_baseline_comparison", "表格比较条件待核对",
             "表中未识别到" + "、".join(missing) + "。", "读者可能无法判断差异是否可靠。",
             "检查正文是否已给出这些信息。仅补充适用且有原始记录支持的条件。")


def _additional_checks(nodes, flag):
    previous = []
    variants = {}
    section_id = ""
    related = False
    references = {}
    totals = dict(overloaded_symbols=0, repetition_pairs=0, complex_formula_count=0)
    for index, node in enumerate(nodes):
        if node.type in ("comment", "code"):
            continue
        if node.type in ("section", "heading"):
            section_id = node.id
            variants = {}
            related = bool(_RELATED.match(_heading(node)))
        text = node.text
        if node.type in _PROSE:
            for ref in _REF.finditer(re.sub(r"(?<!\\)%[^\n]*", lambda m: " " * len(m[0]), text)):
                for key in ref[1].split(","):
                    references.setdefault(key.strip(), []).append((index, section_id, node, ref))
        if node.type == "paragraph" and related and not _SYNTHESIS.search(text):
            keys = {key for _, _, group in citation_spans(text) for key in group}
            if len(keys) >= 4:
                flag(node, "prose_clarity", "unify_prior_methods", "相关工作逐篇罗列",
                     f"本段引用 {len(keys)} 项工作，未见对比或归类提示。", "读者难以看出研究缺口。",
                     "按共同假设、比较轴和分歧归类，说明本研究解决的具体缺口。")
        if node.type in ("paragraph", "abstract"):
            words = re.findall(r"[a-zA-Z]+|[\u4e00-\u9fff]", text.lower())
            if len(words) >= 25:
                grams = set(zip(words, words[1:], words[2:], words[3:]))
                content = set(words) - _STOP
                best = None
                for other, size, old_grams, old_content in previous:
                    overlap = len(grams & old_grams) / min(len(grams), len(old_grams))
                    common = len(content & old_content)
                    jaccard = common / max(1, len(content) + len(old_content) - common)
                    if overlap >= .30 or (min(size, len(words)) >= 30 and jaccard >= .42):
                        totals["repetition_pairs"] += 1
                        if best is None or max(overlap, jaccard) > best[0]:
                            best = max(overlap, jaccard), other, overlap, jaccard
                if best:
                    _, other, overlap, jaccard = best
                    flag(node, "repetition_bloat", "concept_reduction", "跨段重复解释",
                         f"与前文节点 {other} 的连续四词重合率为 {overlap:.0%}，实词 Jaccard 相似度为 {jaccard:.0%}。",
                         "读者可能反复读到同一前提。", "合并同义铺垫，保留此处新增的条件、引用和结果。")
                previous.append((node.id, len(words), grams, content))
        if node.type != "equation" and node.type not in _PROSE:
            continue
        fragments = [m[0] for m in _MATH.finditer(text)]
        math = text if node.type == "equation" else " ".join(fragments)
        math = re.sub(r"\\(?:begin|end|label|text|operatorname|ref)\{[^{}]*\}", " ", math)
        symbols = set()
        for match in _SYMBOL.finditer(math):
            base = next(v for v in match.groups() if v).lower()
            symbol = re.sub(r"\s", "", match[0])
            symbols.add(symbol)
            seen = variants.setdefault(base, set())
            if len(seen) == 2 and symbol not in seen:
                totals["overloaded_symbols"] += 1
                flag(node, "formula_clarity", "notation_alignment", "同节符号字形过载",
                     "同一字母出现多种写法 " + "、".join(sorted(seen | {symbol})) + "。",
                     "读者容易混淆变量、向量和集合。", "明示字形约定，核对作用域后再考虑简化符号。", quote=match[0])
            seen.add(symbol)
        operators = len(re.findall(r"\\(?:sum|prod|int)(?![a-zA-Z])", math))
        reasons = []
        if len(symbols) >= 9:
            reasons.append(f"{len(symbols)} 种变量写法")
        if _CLUTTER.search(math):
            reasons.append("嵌套上下标或叠加重音")
        if operators >= 3 and r"\underbrace" not in math:
            reasons.append(f"{operators} 个求和、乘积或积分算子缺少显式分组")
        if reasons:
            totals["complex_formula_count"] += 1
            flag(node, "formula_clarity", "equation_decomposition", "公式视觉层次与符号负担",
                 "检测到" + "、".join(reasons) + "。",
                 "即使数学专家也可能难以从重复因子中看出主导项。",
                 "用语义分组、局部记号或分行突出主导项，保持全部指标和运算顺序。",
                 quote=max(fragments, key=len, default="") if node.type != "equation" else "")
    section_id = ""
    for index, node in enumerate(nodes):
        if node.type in ("section", "heading"):
            section_id = node.id
        if node.type not in ("figure", "table"):
            continue
        if node.type == "table":
            _table_checks(node, flag)
        labels = node.metadata.get("labels") or [node.label]
        refs = sorted((r for label in labels for r in references.get(label, [])), key=lambda r: r[0])
        if refs and (refs[0][1] != section_id or refs[0][0] - index >= 6):
            flag(node, "figure_visual", "figure_placement", "图表与首次引用位置脱节",
                 "首次引用位于另一节或晚于图表至少六个节点。", "读者必须翻页寻找证据。",
                 "复核图表必要性，将其靠近首次需要该证据的主张。")
        source = node.text if node.type == "table" else node.metadata.get("caption") or ""
        source = re.sub(r"\\label\{[^}]*\}", "", source)
        values = {float(x) for x in _NUMBER.findall(source)}
        for _, _, prose, ref in refs:
            sentence = next((s for a, b, s in _sentence_spans(prose.text) if a <= ref.start() < b), "")
            if len(ref[1].split(",")) > 1 or len(_REF.findall(sentence)) > 1:
                continue
            clean = re.sub(r"\\(?:[a-zA-Z]*ref|[a-zA-Z]*cite\w*|label)\*?\s*\{[^{}]*\}", "", sentence)
            numbers = [m[0] for m in _NUMBER.finditer(clean) if float(m[0]) not in values]
            if numbers:
                flag(prose, "citation_rigor", "proxy_vs_real_metric", "正文与图表数值待核对",
                     f"引用 {ref[1]} 的句中数值 {', '.join(numbers)} 未在对应表格或图注中找到。",
                     "可能涉及舍入、派生差值或仅在图像中可见的读数。", "逐项核对单位、分母、计算过程和原始数据。", quote=sentence)
    return totals


def _unqualified_superlatives(text: str):
    for match in EMPTY_SUPERLATIVE_RE.finditer(text):
        window = text[max(0, match.start() - 60):match.end() + 80]
        if not re.search(r"\d|%|O\(|\\Omega|\\Theta|vs\.|compared to|than ", window, re.I):
            yield match


def compute_document_metrics(nodes: list[StructuralNode]) -> dict[str, Any]:
    return {**_prose_metrics(nodes), **_additional_checks(nodes, lambda *a, **kw: None)}


def _prose_metrics(nodes: list[StructuralNode]) -> dict[str, Any]:
    """Compute transparent, reproducible structural and prose metrics."""
    first_body = _first_body_index(nodes)
    prose_nodes = [
        n for i, n in enumerate(nodes)
        if not _is_preamble_node(n, i, first_body)
        and n.type in _PROSE
    ]
    sentence_lengths: list[int] = []
    paragraph_lengths: list[int] = []
    hedge_hits = 0
    vague_hits = 0
    passive_hits = 0
    nominal_hits = 0
    mechanical_hits = 0
    total_words = 0

    for n in prose_nodes:
        w = count_words(n.text)
        total_words += w
        if n.type in ("paragraph", "abstract"):
            paragraph_lengths.append(w)
        sents = split_sentences(n.text)
        for s in sents:
            sw = count_words(s)
            if sw > 0:
                sentence_lengths.append(sw)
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
    equation_nodes = [n for n in nodes if n.type == "equation"]
    figure_nodes = [n for n in nodes if n.type == "figure"]
    table_nodes = [n for n in nodes if n.type == "table"]
    _, intro = _introduction(nodes)
    intro_words = sum(count_words(n.text) for n in intro)
    refs = _references(nodes)
    theorem_nodes = [n for n in nodes if n.type in ("theorem", "lemma", "proposition", "corollary")]

    return {
        "evidence_source": "computed",
        "word_count": total_words,
        "intro_word_count": intro_words,
        "intro_share_pct": round(100 * intro_words / max(1, total_words), 2),
        "intro_paragraph_count": sum(n.type == "paragraph" for n in intro),
        "intro_hedge_or_filler_count": sum(len(HEDGE_RE.findall(n.text)) for n in intro),
        "figures_without_caption": sum(not (n.metadata.get("caption") or "").strip() for n in figure_nodes),
        "unreferenced_figures_or_tables": sum(_orphan(n, refs) for n in figure_nodes + table_nodes),
        "sentence_count": len(sentence_lengths),
        "paragraph_count": len(paragraph_lengths),
        "avg_sentence_words": avg_sent,
        "sentence_rhythm_cv": rhythm_burstiness,
        "long_sentences_30plus": long_sentences,
        "dense_paragraphs_180plus": very_long_paragraphs,
        "equation_count": len(equation_nodes),
        "theorem_count": len(theorem_nodes),
        "figure_count": len(figure_nodes),
        "table_count": len(table_nodes),
        "hedge_or_filler_count": hedge_hits,
        "over_defense_count": hedge_hits + vague_hits,
        "vague_superlative_count": vague_hits,
        "passive_voice_count": passive_hits,
        "nominalization_density_per_100w": round(100.0 * nominal_hits / max(1, total_words), 2),
        "mechanical_transition_count": mechanical_hits,
        "note": "所有指标均为确定性程序直接计算，仅用于定位潜在阅读摩擦，不代表科学质量或录用概率。",
    }


def _structural_findings(nodes: list[StructuralNode], metrics: dict[str, Any]) -> list[dict[str, Any]]:
    findings = []
    refs = _references(nodes)
    heading, intro = _introduction(nodes)
    section = ""

    def flag(node, dimension, tag, category, why, risk, hint, *, severity="medium", quote=""):
        start = node.text.find(quote) if quote else -1
        if start >= 0:
            end = start + len(quote)
        else:
            start, end = 0, _snap_span_end(node.text, 180)
        findings.append({
            "node_id": node.id, "section_title": sections[node.id], "category": category,
            "bottleneck_tag": tag, "issue_dimension": dimension, "scientific_charm_hook": "",
            "severity": severity, "char_start": start, "char_end": end, "matched_text": node.text[start:end],
            "why": why, "misconception": risk, "suggestion_hint": hint,
            "guard_hint": "保留标签、交叉引用、证据边界和必要假设，不补造数据或冲突。",
        })

    sections = {}
    for n in nodes:
        if n.type in ("section", "heading"):
            section = _heading(n)
        sections[n.id] = section
    metrics.update(_additional_checks(nodes, flag))

    if heading and intro:
        section = _heading(heading)
        words, share = metrics["intro_word_count"], metrics["intro_share_pct"]
        if words >= 1200 or (metrics["word_count"] >= 2500 and 100 * words >= 26 * metrics["word_count"]):
            flag(heading, "curiosity_tension", "missing_expectation_gap", "引言篇幅偏长",
                 f"引言共 {words} 词，占全文 {share}%，核心贡献可能出现过晚。",
                 "读者可能在背景和防御性限定中错过研究问题。",
                 "把问题和关键发现前移，合并重复铺垫，把必要限定贴近对应主张。")
        opening = " ".join(n.text for n in intro if n.type == "paragraph")
        opening = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", opening)
        tokens = re.finditer(f"{EN_WORD_RE.pattern}|{CJK_CHAR_RE.pattern}", opening)
        stop = next((m.start() for i, m in enumerate(tokens) if i == 250), len(opening))
        if opening.strip() and not _TENSION.search(opening[:stop]):
            first = next(n for n in intro if n.type == "paragraph")
            flag(first, "curiosity_tension", "flat_opening", "引言开篇问题感偏弱",
                 "引言开头约 250 词内未检出问号或常见转折信号。", "读者可能还不知道为何值得继续读。",
                 "若问题尚不明确，可用一个真实的预期落差或具体例子引出研究问题，无需刻意设问。", severity="low")

    if metrics["word_count"] >= 2500 and not metrics["figure_count"]:
        target = next((n for n in nodes if n.type in ("section", "heading")
                       and (_INTRO.match(_heading(n)) or _METHOD.match(_heading(n)))), None)
        target = target or next((n for n in nodes if n.type in _PROSE), None)
        if target:
            section = _heading(target) if target.type in ("section", "heading") else ""
            flag(target, "figure_visual", "visual_hierarchy", "长文缺少直觉示意图",
                 f"全文 {metrics['word_count']} 词，未识别到插图。", "读者需要在脑中拼接多个步骤才能理解机制。",
                 "考虑在首次提出核心困难处并排展示基线的失败情形和方法的关键变化，注明示意图的适用边界。")

    section = ""
    for node in nodes:
        if node.type in ("heading", "section"):
            section = _heading(node)
        if node.type not in ("figure", "table"):
            continue
        caption = (node.metadata.get("caption") or "").strip()
        caption_words = count_words(caption)
        if caption_words < 14:
            flag(node, "figure_visual", "figure_caption_self_contained", "图表说明过短" if caption else "缺少图表说明",
                 f"图表说明仅 {caption_words} 词。只读图表和说明的同行可能看不出要比较什么、得到什么结论。",
                 "读者可能把示意关系当成实测结果，或混淆符号和比较条件。",
                 "点明图表要回答的问题、坐标与符号含义、对照条件和有证据支持的主要观察。", quote=caption)
        if _orphan(node, refs):
            flag(node, "figure_visual", "visual_hierarchy", "图表缺少正文引用",
                 "未找到图表标签或对应的正文交叉引用。", "读者难以判断图表支撑哪一步论证。",
                 r"核对唯一的 \label，在相关主张首次出现处用 \ref 指向图表并解释应观察的差异。")
    return findings


def analyze_document(nodes: list[StructuralNode]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Produce metrics and annotations in one pass over all paragraph pairs."""
    metrics = _prose_metrics(nodes)
    findings = detect_computed_findings(nodes, metrics=metrics)
    return metrics, findings


def detect_computed_findings(nodes: list[StructuralNode], *, metrics: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Produce deterministic, span-anchored reading-friction candidates.

    These feed BOTH offline mode (immediately usable with zero LLM) AND Stage 1
    context for the AI editorial pipeline.
    """
    findings: list[dict[str, Any]] = []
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

        # 1. Overly defensive / filler language
        for m in HEDGE_RE.finditer(text):
            phrase = m.group(0)
            findings.append({
                "node_id": node.id,
                "section_title": section_name,
                "category": "过度防御 / 冗余过渡",
                "bottleneck_tag": "defensive_hedging",
                "issue_dimension": "over_defense",
                "scientific_charm_hook": "",
                "severity": "medium",
                "char_start": m.start(),
                "char_end": m.end(),
                "matched_text": phrase,
                "why": f"出现典型防御或空转短语“{phrase}”。读者在看到真实边界或结论前先读到姿态表述，容易稀释重点。",
                "misconception": "读者难以分清这是真正决定命题真假的科学前提，还是应付假想审稿人的礼貌免责声明。",
                "suggestion_hint": "若是决定定理/实验成立的硬条件，请把条件直接贴到核心主张旁；若仅是空转过渡，直接删除。",
                "guard_hint": "切勿删除任何真正影响结论成立的假设、样本范围或负结果限制。",
            })

        # 2. Unqualified superlatives / vague claims
        for m in _unqualified_superlatives(text):
            phrase = m.group(0)
            findings.append({
                "node_id": node.id,
                "section_title": section_name,
                "category": "空泛评价 / 缺少比较对象",
                "bottleneck_tag": "honest_baseline_comparison",
                "issue_dimension": "over_defense",
                "scientific_charm_hook": "",
                "severity": "medium",
                "char_start": m.start(),
                "char_end": m.end(),
                "matched_text": phrase,
                "why": f"评价词“{phrase}”邻近未见具体基线、指标、量级或可核查对象。",
                "misconception": "同行读者无法判断改进发生在哪个基准、以何种资源为分母、改变了哪个具体量。",
                "suggestion_hint": "删去空泛形容词，替换为可独立判真的具体变化量、基线和条件（或若无对应证据则主动收窄）。",
                "guard_hint": "严禁编造原稿没有的数值、加速比或基线对比。",
            })

        # 3. Equation motivation check (display equation without explicit pre-question / post-check)
        if node.type == "equation":
            prev_node = nodes[idx - 1] if idx > 0 else None
            next_node = nodes[idx + 1] if idx + 1 < len(nodes) else None
            prev_txt = prev_node.text if prev_node else ""
            next_txt = next_node.text if next_node else ""

            weak_lead = bool(
                re.search(r"(?:we (?:now )?(?:have|obtain|derive|present|define)|as follows|is given by|shown below)\s*:?\s*$", prev_txt.strip(), re.I)
            )
            missing_post_check = (
                next_node is None
                or next_node.type in ("equation", "section", "heading")
                or not re.search(
                    r"\b(?:when|if|where|notice|note|implies|reduces to|equals|limit|extreme|special case|bound|term|interpret|intuitively|specifically|observe|for example|meaning)\b",
                    next_txt[:260],
                    re.I,
                )
            )
            if weak_lead or missing_post_check:
                reasons = []
                if weak_lead:
                    reasons.append("式前仅用空泛引导语引出公式，未在读者心中建立待回答的具体问题或比较量")
                if missing_post_check:
                    reasons.append("式后缺少端点代入、量纲/特例检验或逐项直觉解读，读者易被公式打断")
                findings.append({
                    "node_id": node.id,
                    "section_title": section_name,
                    "category": "公式缺少动机 / 缺少式后解读",
                    "bottleneck_tag": "unmotivated_equation",
                    "issue_dimension": "formula_clarity",
                    "scientific_charm_hook": "让读者带着一个具体问题读公式，再用原稿允许的特例看清关键项的作用。",
                    "severity": "high",
                    "char_start": 0,
                    "char_end": len(text),
                    "matched_text": text[:160],
                    "why": "；".join(reasons) + "。",
                    "misconception": "读者看到公式时只知道“接下来有一个推导”，却不知道该式回答了自己刚才产生的哪个疑问，也无法通过极端特例直觉验算。",
                    "suggestion_hint": "式前明确读者此刻想比较哪两个量/变量；式后补一句特例代入、极限检验或关键项直觉，而非逐符号照读公式。",
                    "guard_hint": "保持公式本身所有符号、量词、上下标、不等号方向与假设条件完全不变。",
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
                    "bottleneck_tag": "jargon_pileup",
                    "issue_dimension": "prose_clarity",
                    "scientific_charm_hook": "把关键转折单独成句，让读者一眼看清哪条证据改变了判断。",
                    "severity": "medium",
                    "char_start": 0,
                    "char_end": span_end,
                    "matched_text": text[:span_end],
                    "why": f"该段长达约 {wc} 词，将多个逻辑判断或定义压在同一视觉块中，读者缺乏呼吸与停顿节点。",
                    "misconception": "重要转折或核心条件容易被埋在长段中段，读者跳读时极易遗漏关键前提。",
                    "suggestion_hint": "按“预期建立 → 转折/证据 → 结论边界”拆分为 2 段，并用短句在转折处收束。",
                    "guard_hint": "拆分段落时保持所有定义、引用和条件之间的逻辑先后顺序不断裂。",
                })
            else:
                for cs, ce, s in _sentence_spans(text):
                    sw = count_words(s)
                    if sw >= 45 and ce > cs:
                        findings.append({
                            "node_id": node.id,
                            "section_title": section_name,
                            "category": "超长难句 / 节奏僵硬",
                            "bottleneck_tag": "jargon_pileup",
                            "issue_dimension": "prose_clarity",
                            "scientific_charm_hook": "",
                            "severity": "low",
                            "char_start": cs,
                            "char_end": ce,
                            "matched_text": text[cs:ce],
                            "why": f"单句约 {sw} 词，嵌套从句与名词化较重，增加工作记忆负担。",
                            "misconception": "长句中限定词的作用域容易产生歧义（例如 only / under assumption 究竟修饰哪个分句）。",
                            "suggestion_hint": "拆为“先定主语与动作，再补条件与数值”的一长一短两句，保持长短句交替。",
                            "guard_hint": "拆句时严禁改变条件从句的作用域与量词顺序。",
                        })
                        break  # at most 1 long-sentence flag per paragraph

        # 5. Inline math symbol appearing before introduction
        if node.type in ("paragraph", "theorem", "lemma", "proposition", "corollary"):
            for mm in LATEX_SYMBOL_RE.finditer(text):
                expr = mm.group(1)
                vars_in_expr = [v for v in SINGLE_VAR_RE.findall(expr) if v not in COMMON_NON_VARS and len(v) >= 2]
                if not vars_in_expr:
                    continue
                context_before = text[max(0, mm.start() - 50): mm.start()]
                context_after = text[mm.end(): min(len(text), mm.end() + 50)]
                is_defining = bool(DEFINE_CUE_RE.search(context_before) or DEFINE_CUE_RE.search(context_after))
                unseen = [v for v in vars_in_expr if v not in seen_symbols]
                if unseen and not is_defining and idx >= 2:
                    findings.append({
                        "node_id": node.id,
                        "section_title": section_name,
                        "category": "符号未先定义 / 回查摩擦",
                        "bottleneck_tag": "unmotivated_definition",
                        "issue_dimension": "formula_clarity",
                        "scientific_charm_hook": "先说清这个量代表什么，让读者第一次看到符号就能把它和研究对象联系起来。",
                        "severity": "low",
                        "char_start": mm.start(),
                        "char_end": mm.end(),
                        "matched_text": mm.group(0),
                        "why": f"带下标符号 {', '.join(unseen[:3])} 首次出现于正文，前后 50 字符内未检测到显式定义引导词。",
                        "misconception": "读者需要中断阅读往上翻查符号含义，产生不必要的查找停顿（而非有价值的思考停顿）。",
                        "suggestion_hint": "在该符号首次出现处补充简短的自然语言含义、维度或作用域，或将局部符号后置到首次使用处。",
                        "guard_hint": "不改动数学符号本身的命名或跨节定义一致性。",
                    })
                seen_symbols.update(vars_in_expr)

    findings.extend(_structural_findings(nodes, metrics if metrics is not None else _prose_metrics(nodes)))
    return findings
