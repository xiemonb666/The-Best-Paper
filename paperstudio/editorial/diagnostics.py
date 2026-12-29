"""Offline deterministic reading-experience & structural diagnostics.

All metrics and findings emitted by this module are strictly tagged
`evidence_source = "computed"` — transparent, reproducible, zero network calls,
and zero invented scores.
"""

from __future__ import annotations

import math
import re
from typing import Any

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


def compute_document_metrics(nodes: list[StructuralNode]) -> dict[str, Any]:
    """Compute transparent, reproducible structural and prose metrics."""
    first_body = _first_body_index(nodes)
    prose_nodes = [
        n for i, n in enumerate(nodes)
        if not _is_preamble_node(n, i, first_body)
        and n.type in ("paragraph", "abstract", "theorem", "lemma", "proposition", "corollary", "definition", "assumption", "proof")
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
        vague_hits += len(EMPTY_SUPERLATIVE_RE.findall(n.text))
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
    theorem_nodes = [n for n in nodes if n.type in ("theorem", "lemma", "proposition", "corollary")]

    return {
        "evidence_source": "computed",
        "word_count": total_words,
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
        "vague_superlative_count": vague_hits,
        "passive_voice_count": passive_hits,
        "nominalization_density_per_100w": round(100.0 * nominal_hits / max(1, total_words), 2),
        "mechanical_transition_count": mechanical_hits,
        "note": "所有指标均为确定性程序直接计算，仅用于定位潜在阅读摩擦，不代表科学质量或录用概率。",
    }


def detect_computed_findings(nodes: list[StructuralNode]) -> list[dict[str, Any]]:
    """Produce deterministic, span-anchored reading-friction candidates.

    These feed BOTH offline mode (immediately usable with zero LLM) AND Stage 1
    context for the AI editorial pipeline.
    """
    findings: list[dict[str, Any]] = []
    seen_symbols: set[str] = set()
    prev_ngrams: list[tuple[str, set[str]]] = []

    first_body = _first_body_index(nodes)
    section_name = ""
    for idx, node in enumerate(nodes):
        if _is_preamble_node(node, idx, first_body):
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
                "issue_dimension": "prose_clarity",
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
        for m in EMPTY_SUPERLATIVE_RE.finditer(text):
            phrase = m.group(0)
            # Check if a number or concrete comparator appears nearby (+/- 80 chars)
            window = text[max(0, m.start() - 60): min(len(text), m.end() + 80)]
            if not re.search(r"\d|%|O\(|\\Omega|\\Theta|vs\.|compared to|than ", window, re.I):
                findings.append({
                    "node_id": node.id,
                    "section_title": section_name,
                    "category": "空泛评价 / 缺少比较对象",
                    "bottleneck_tag": "honest_baseline_comparison",
                    "issue_dimension": "scientific_rigor",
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
                    "issue_dimension": "formula_intuition",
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
                        "issue_dimension": "formula_intuition",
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

        # 6. Cross-paragraph repetition detector (high 4-gram overlap)
        if node.type == "paragraph" and count_words(text) >= 25:
            words = [w.lower() for w in EN_WORD_RE.findall(text)]
            if len(words) >= 10:
                ngrams = {" ".join(words[i: i + 4]) for i in range(len(words) - 3)}
                for prev_id, p_ngrams in prev_ngrams[-8:]:
                    if not p_ngrams:
                        continue
                    overlap = len(ngrams & p_ngrams) / max(1, min(len(ngrams), len(p_ngrams)))
                    if overlap >= 0.35:
                        span_end = _snap_span_end(text, 180)
                        findings.append({
                            "node_id": node.id,
                            "section_title": section_name,
                            "category": "跨段重复解释",
                            "bottleneck_tag": "jargon_pileup",
                            "issue_dimension": "prose_clarity",
                            "scientific_charm_hook": "",
                            "severity": "medium",
                            "char_start": 0,
                            "char_end": span_end,
                            "matched_text": text[:span_end],
                            "why": f"本段与前文节点 {prev_id} 存在较高措辞重复（4-gram 重合率约 {overlap:.0%}），可能重复解释了同一前提或结论。",
                            "misconception": "重复解释会让读者误以为作者试图掩饰论证薄弱，同时拖慢到达真正科学转折的节奏。",
                            "suggestion_hint": "检查是否可以删除重复铺垫，或将两处合并为一处更精炼的表述。",
                            "guard_hint": "删除重复句时确认不丢失首次出现的限定条件或引用。",
                        })
                        break
                prev_ngrams.append((node.id, ngrams))

    return findings
