"""Deterministic high-risk claim checks. A pass is not a proof of equivalence."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from paperstudio.models import Claim, Proposal, ValidationReport

from ._checks import finding, report
from ._syntax import scan, visible, without_links


_OP = {
    r"\le": "≤", r"\leq": "≤", "<=": "≤", r"\ge": "≥", r"\geq": "≥", ">=": "≥",
    r"\ne": "≠", r"\neq": "≠", "!=": "≠", r"\lt": "<", r"\gt": ">",
    r"\to": "→", r"\rightarrow": "→", "->": "→", r"\leftarrow": "←", "<-": "←",
    r"\forall": "∀", r"\exists": "∃", r"\times": "×", r"\pm": "±", "−": "-",
}
_OP_RE = re.compile(r"\\[A-Za-z]+|<=|>=|!=|->|<-|−")
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[Ee][+-]?\d+)?"
)
_UNIT = re.compile(
    r"\s*(%|‰|×|(?:[kKmMgGtTpP]?i?[bB](?:ytes?)?|[kKmMgGtTpP]?[fF][lL][oO][pP][sS]?|"
    r"(?:[munµμkMGT]?s|[kMG]?Hz|m?W|m?J|m?V|m?A|[cmk]?m|[mk]?g|ms|hours?|min|seconds?|"
    r"tokens?|samples?|images?|epochs?|steps?|parameters?|points?|pp|fps|x))(?![A-Za-z0-9_]))"
)
_DENOM = re.compile(r"\s*(?:/|\bper\s+)\s*([A-Za-z][\w-]*)", re.I)
_DIRECTION = re.compile(
    r"\b(?P<up>increas\w*|rais\w*|ris(?:e\w*|ing)|rose|grew|grow\w*|higher|more|up|faster|"
    r"improv\w*|gain\w*|exceed\w*|outperform\w*|larger|greater)\b|(?P<plus>↑|增至|增加|提高|上升)"
    r"|\b(?:decreas\w*|reduc\w*|lower\w*|drops?|dropped|fell|fall\w*|cuts?|less|down|"
    r"slower|worse|degrad\w*|declin\w*|smaller|fewer|underperform\w*)\b|↓|降至|减少|降低|下降", re.I
)
_METRIC = (
    r"(?i:model|method|group|system|variant|algorithm)\s+([A-Z][A-Za-z0-9_-]*)|"
    r"(?i:accuracy|precision|recall|latency|throughput|speed|memory|runtime|time|"
    r"cost|error|loss|perplexity|F1|AUC|FLOPs|IO|traffic|reads?|writes?|bandwidth|"
    r"baseline|ours|standard|vanilla)|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z][A-Z0-9_]*"
)
_QUANT = re.compile(
    r"(?P<all>\b(?:for\s+(?:all|each|every|any)|all|each|every|any)\b|∀|对于每个|所有|任意)"
    r"|\b(?:there\s+)?(?:exists?|some|at least one)\b|∃|存在|部分", re.I
)
_PROBABLE = re.compile(r"\b(?:may|might|possibly|perhaps|could|sometimes|potentially)\b|可能", re.I)
_CERTAIN = re.compile(r"\b(?:guarantee\w*|must|always|ensure\w*|certainly|necessarily|proves?)\b|必然|保证", re.I)
_ASSOCIATION = re.compile(r"\b(?:correlat\w*|associat\w*|linked|predict\w*|coincid\w*)\b|相关", re.I)
_CAUSE = re.compile(r"\b(?:caus(?:e\w*|al\w*|ing|ation)|leads? to|results? in|drives?|induces?|due to)\b|导致|引起", re.I)
_CONDITION = re.compile(r"\b(?:only if|provided that|assuming|under (?:the )?assumption|conditional on|unless)\b|仅当|除非", re.I)
_NEGATION = re.compile(
    r"\b(?:not(?!\s+only)|no|never|without|neither|cannot|fails? to|failed to|insignificant|"
    r"rules?\s+out|ruled\s+out|refutes?|defeats?|precludes?|impossible|"
    r"non-?significant|unable to)\b|n['’]t\b|没有|并未|未能|无法", re.I
)
_DOCUMENT_NUMBER = re.compile(
    r"\b(?:fig(?:ure)?|sec(?:tion)?|table|page|chapter|theorem|eq(?:uation)?|algorithm)\.?\s+"
    r"\d+(?:\.\d+)*[a-z]?\b", re.I
)
_BARE_FORMULA = re.compile(
    r"(?:\\[a-zA-Z]+|[a-zA-Z])(?:\s*[-+*/^_=<>≤≥≠×]\s*(?:\\[a-zA-Z]+|[a-zA-Z]|\d+(?:\.\d+)?))+"
    r"|\\[a-zA-Z]+|[α-ωΑ-Ω]"
)


def _plain(text: str) -> str:
    text = _OP_RE.sub(lambda m: _OP.get(m[0], m[0]), without_links(text))
    text = re.sub(r"\\(?:mathrm|text|mathbf|operatorname)\{([^{}]*)\}", r"\1", text)
    text = re.sub(r"\b(?:at most|up to|no more than)\s*(?=\d)", "≤ ", text, flags=re.I)
    text = re.sub(r"\b(?:at least|no less than)\s*(?=\d)", "≥ ", text, flags=re.I)
    return re.sub(r"\\(?:[,;:! ]|quad\b|qquad\b)|[~$]", " ", text.replace(r"\%", "%"))


def _metric_pattern(claims: list[Claim]) -> re.Pattern:
    # Known project terms allow matching experiment-specific names and conditions.
    terms = {term.strip() for claim in claims for r in claim.relations
             for term in (r.metric, r.subject, r.baseline, r.condition) if term.strip()}
    aliases = "|".join(map(re.escape, sorted(terms, key=lambda s: (-len(s), s))))
    choices = rf"(?i:{aliases})|{_METRIC}" if aliases else _METRIC
    return re.compile(rf"(?<!\w)(?:{choices})(?!\w)")


_LAYOUT = re.compile(
    r"(?<![\w.])(?:\d+(?:\.\d+)?|\.\d+)\s*(?:\\(?:line|text|column)width|\\textheight|pt)\b"
)
_INDEX = re.compile(r"[_^]\s*(?:\{\s*(?:[A-Za-z]+(?:\s*[+-]\s*)?)?\d+\s*\}|\d+)")


def _measurements(text: str) -> str:
    # Keep index expressions intact for the independent formula/operator checks.
    return _INDEX.sub(" ", _LAYOUT.sub(" ", text))


def _metric_data(text: str, metric_pattern: re.Pattern):
    """Bind each value to its unit, denominator, comparison role and nearby metric."""
    numbers = list(_NUMBER.finditer(text))
    values, units, denominators, ends = [], [], [], []
    for number in numbers:
        raw = number[0].replace(",", "")
        try:
            values.append(Decimal(raw))
        except InvalidOperation:
            values.append(raw)
        unit = _UNIT.match(text, number.end())
        end = unit.end() if unit else number.end()
        denominator = _DENOM.match(text, end)
        units.append(unit[1] if unit else "")
        denominators.append(denominator[1].casefold() if denominator else "")
        ends.append(denominator.end() if denominator else end)
    pairs = Counter()
    for i in range(len(numbers) - 1):
        gap = text[ends[i]:numbers[i+1].start()].strip().casefold()
        gap = re.sub(r"^(?:out\s+)?of\s+the$", "of", gap)
        if gap in ("to", "from", "→", "←", "至", "到", "vs.", "vs", "versus", "/", "out of", "of"):
            a, b = values[i:i+2]
            op = "ratio" if gap in ("/", "out of", "of") else "vs" if gap.startswith("v") else "to"
            if gap in ("←", "from"):
                a, b = b, a
            pairs[op, a, b] += 1
            if not units[i]:
                units[i] = units[i+1]
    bindings = defaultdict(Counter)
    postfix_end = 0
    for i, number in enumerate(numbers):
        prefix = text[ends[i-1] if i else 0:number.start()]
        if postfix_end:
            prefix = text[postfix_end:number.start()]
        suffix_end = numbers[i+1].start() if i+1 < len(numbers) else len(text)
        suffix = text[ends[i]:suffix_end]
        postfix_end = 0
        if re.match(r"\s*(?:for\b|by\b|\()", suffix, re.I) and (postfix := metric_pattern.search(suffix)):
            bindings[(postfix[1] or postfix[0]).casefold()][values[i]] += 1
            postfix_end = ends[i] + postfix.end()
            continue
        matches = list(metric_pattern.finditer(prefix))
        metrics = [(m[1] or m[0]).casefold() for m in matches]
        if not metrics:
            continue
        if len(metrics) >= 2 and i + 1 < len(values) and "respectively" in text[number.end():].casefold():
            pair = next((j for j in range(len(matches)-1)
                         if prefix[matches[j].end():matches[j+1].start()].strip().casefold()
                         in {"and", "vs", "vs.", "/", ","}), len(matches)-2)
            bindings[metrics[pair]][values[i]] += 1
            bindings[metrics[pair+1]][values[i+1]] += 1
        else:
            # For "to B from A" the first value is the endpoint, not the baseline.
            bound = values[i]
            if i+1 < len(values) and text[ends[i]:numbers[i+1].start()].strip().casefold() in ("from", "←"):
                bound = values[i+1]
            bindings[metrics[-1]][bound] += 1
    return (values, Counter(zip(values, units)), Counter(zip(values, denominators)), pairs, bindings)


def _directions(text: str) -> list[str]:
    return ["up" if m["up"] or m["plus"] else "down" for m in _DIRECTION.finditer(text)]


def _math_signature(formula: str) -> str:
    formula = re.sub(r"\\(?:left|right|displaystyle)\b|\\[,!;: ]", "", formula)
    return re.sub(r"\s+", "", _OP_RE.sub(lambda m: _OP.get(m[0], m[0]), without_links(formula)))


def _verified(after: str, claims: list[Claim]) -> bool:
    """Only an exact, anchored, verified assertion can license a correction."""
    for claim in claims:
        if (claim.verified and claim.evidence_source != "model" and
                (claim.anchors or any(r.evidence_anchor for r in claim.relations)) and
                " ".join(claim.text.split()) == " ".join(after.split()) and after.strip()):
            return True
    return False


_SCOPE_NEGATION = re.compile(
    r"\b(?:(?:does|do|did)\s+not\s+(?:settle|establish|estimate|imply|prove|address|resolve|"
    r"require|assume|cover|include|claim|guarantee)"
    r"|(?:is|are|was|were)\s+not(?:\s+yet)?)(?=\s|[.,;:!?]|$)", re.I
)


def _scope_change(before: str, after: str) -> tuple[str, int]:
    """Separate new limitation sentences from claims already in the source."""
    sentences = re.split(r"(?<=[.!?])\s+", after.strip())
    if len(sentences) < 2:
        # A display can follow a complete explanatory clause ending in a colon.
        if before.strip().startswith((r"\begin", r"\[")) and before.strip() in after:
            prefix, _, suffix = after.partition(before.strip())
            if _SCOPE_NEGATION.search(prefix) and not suffix.strip():
                return before, len(_NEGATION.findall(prefix))
        return after, 0
    retained, added = [], 0
    for sentence in sentences:
        caveat = _SCOPE_NEGATION.search(sentence)
        if (not caveat or len(_NEGATION.findall(sentence)) != 1
                or sentence.casefold() in before.casefold()):
            retained.append(sentence)
            continue
        # Exclude direct reversals of an existing positive predicate.
        predicate = caveat[0].split()[-1].casefold()
        if predicate in {"yet", "not"}:
            complement = sentence[caveat.end():].strip().rstrip(".!?")
            positive = r"\b(?:is|are|was|were)\s+" + re.escape(complement)
        else:
            positive = r"\b" + re.escape(predicate) + r"(?:s|d|ed)?\b"
        if re.search(positive, before, re.I):
            retained.append(sentence)
        else:
            added += 1
    return (" ".join(retained), added) if retained else (after, 0)


def _added_without(before: str, after: str) -> bool:
    """Allow an inserted qualification, never a replacement of 'with' or 'not'."""
    if len(re.findall(r"\bwithout\b", after, re.I)) <= len(re.findall(r"\bwithout\b", before, re.I)):
        return False
    if re.search(r"\bwith\s+", before, re.I) and not re.search(r"\bwith\s+", after, re.I):
        return False
    old = " ".join(before.split()).casefold().rstrip(".")
    new = " ".join(after.split()).casefold()
    if not old:
        return False
    if old in new and re.search(r"\bwithout\b", new.replace(old, "", 1)):
        return True
    return any(" ".join(re.sub(r"\s+([.,])", r"\1", new[:m.start()] + new[m.end():]).split()).rstrip(".") == old
               for m in re.finditer(r",?\s*\bwithout\b[^,.!?]+,?", new))


def _context_quantifier(before: str, after: str) -> bool:
    old, new = (" ".join(t.split()).casefold() for t in (before, after))
    if re.search(r"\beven one example\b", old) and re.search(r"\bany one example\b", new):
        reduced = re.sub(r"\bany one example\b", "even one example", new, count=1)
        if [bool(m["all"]) for m in _QUANT.finditer(old)] == [bool(m["all"]) for m in _QUANT.finditer(reduced)]:
            return True
    if not old or old not in new:
        return False
    prefix, _, suffix = new.partition(old)
    extra = prefix + " " + suffix
    return (bool(re.search(r"\b(?:each|every)\b", extra))
            and all(q["all"] and re.search(r"\b(?:each|every)\b", q[0]) for q in _QUANT.finditer(extra))
            and (not prefix.strip() or prefix.rstrip().endswith((".", "!", "?", ":"))
                 or old.startswith(("\\begin", "\\[")))
            and (not suffix.strip() or old.endswith((".", "!", "?", "}"))))


_SUMMARIES = {
    "negation_drift": "否定表达发生变化，请核对原命题是否被反转。",
    "negation_added_scope": "改稿新增了限制说明，请确认它准确描述了结论的适用范围。",
    "certainty_drift": "改稿可能把有条件或不确定的判断写成了确定结论。",
    "certainty_narrowed": "改稿将确定判断改为可能性表述，请核对证据强度。",
    "number_drift": "改稿新增或改变了数值，请与原始证据核对。",
    "number_removed": "改稿省略了部分数值，请确认剩余证据仍能支持结论。",
    "unit_drift": "相同数值对应的单位发生变化，请核对量纲。",
    "denominator_drift": "比率的分母或归一化对象发生变化，请确认统计口径一致。",
    "metric_relation_drift": "数值的比较顺序或起止关系改变，请核对基线和结果。",
    "metric_binding_drift": "指标或实验对象对应的数值改变，请核对归属。",
    "direction_drift": "升降或优劣方向发生变化，请核对比较结论。",
    "bound_drift": "有界性条件发生反转，请核对假设。",
    "causality_drift": "相关性被改写为因果关系，请检查因果证据。",
    "causality_narrowed": "因果表述已收窄为相关性，请确认符合研究设计。",
    "condition_drift": "原有前提条件被删去，请检查结论是否仍成立。",
    "condition_narrowed": "改稿增加了前提，请确认对适用范围的影响。",
    "quantifier_drift": "量词变化可能扩大结论范围，请核对适用对象。",
    "quantifier_narrowed": "量词变化可能缩小结论范围，请核对适用对象。",
    "quantifier_added_context": "解释中增加了量词，请核对它与原命题的范围是否一致。",
    "quantifier_order": "全称与存在量词顺序改变，可能改变命题含义。",
    "quantifier_binding": "量词约束的变量发生变化，请检查变量依赖关系。",
    "operator_drift": "比较符或两侧操作数改变，请核对不等式方向和边界。",
    "math_symbol_drift": "数学表达式发生替换，请核对符号和运算关系。",
    "math_added": "改稿新增了数学表达式，请核对其含义。",
    "math_removed": "改稿删除了数学表达式，请核对后文引用。",
    "reference_change": "标签、引用或文献键发生变化，请核对指向。",
    "numbered_reference_change": "文中引用的编号发生变化，请确认对应条目。",
    "unclosed_fence": "新增的代码块没有闭合，请检查结束标记。",
    "brace_balance": "改稿新增未配对的花括号，请检查分组。",
    "environment_balance": "改稿新增未配对的环境，请核对起止标记。",
    "math_delimiter_balance": "改稿中数学分隔符未配对，请核对公式边界。",
}


def _evidence(code, text, raw, syntax, math, data):
    values, units, denominators, pairs, bindings = data
    family = code.split("_")[0]
    patterns = {
        "negation": (_NEGATION,), "certainty": (_PROBABLE, _CERTAIN),
        "direction": (_DIRECTION,), "condition": (_CONDITION,), "causality": (_CAUSE, _ASSOCIATION),
        "bound": (re.compile(r"\b(?:un)?bounded\b", re.I),),
        "operator": (re.compile(r"(?:\b\w+\s*)?[<>≤≥≠=]\s*\w*"),),
    }
    if family in patterns:
        tokens = [m[0] for m in sorted((m for pat in patterns[family] for m in pat.finditer(text)),
                                        key=lambda m: m.start())]
    elif family == "quantifier":
        tokens = [m[0] + (v[0] if (v := re.match(r"\s*[a-zA-Z]\b", text[m.end():])) else "")
                  for m in _QUANT.finditer(text)]
    elif family == "number":
        tokens = [str(v) for v in values]
    elif family == "unit":
        tokens = [f"{v} {u}".strip() for v, u in units.elements()]
    elif family == "denominator":
        tokens = [f"{a}/{b}" for op, a, b in pairs.elements() if op == "ratio"]
        tokens.extend(f"{v}/{d}" if d else str(v) for v, d in denominators.elements())
    elif code == "metric_binding_drift":
        tokens = [f"{key} = {v}" for key, vals in bindings.items() for v in vals.elements()]
    elif family == "metric":
        tokens = [f"{a} {op} {b}" for op, a, b in pairs.elements()] or [str(v) for v in values]
    elif code == "reference_change":
        tokens = list(syntax.labels) + list(syntax.refs) + list(syntax.cites)
    elif family == "numbered":
        tokens = _DOCUMENT_NUMBER.findall(raw)
    elif family == "math" and code != "math_delimiter_balance":
        tokens = list(math.elements())
    else:
        tokens = re.findall(r"\\(?:begin|end)\{[^}]*\}|\\[\[\]()]|[{}$]|~~~|"+chr(96)*3, raw)
    return [token[:160] for token in tokens]


def _focus(tokens, other):
    # Keep the changed value visible even when it follows a long common prefix.
    if len(tokens) <= 8:
        return tokens
    index = next((i for i, pair in enumerate(zip(tokens, other)) if pair[0] != pair[1]),
                 min(len(tokens), len(other)))
    start = min(len(tokens) - 8, max(0, index - 3))
    return tokens[start:start+8]


def guard_change(before: str, after: str, *, proposal: Proposal | None = None,
                 claims: list[Claim] | None = None) -> ValidationReport:
    """Recompute guard results on this exact pair, without trusting cached metadata."""
    if before == after:
        return report([])
    checks = []
    narrowed = False
    linked = [c for c in claims or [] if proposal is None or c.id in proposal.claim_ids]
    corrected = _verified(after, linked)

    def risk(code, message):
        checks.append(finding(code, "WARN" if corrected else "BLOCK", message))

    def narrow(code, message):
        nonlocal narrowed
        narrowed = True
        checks.append(finding(code, "WARN", message))

    # A proposal can be only part of a command. Definitive cross-file link checks
    # and brace checks on the complete text also run during merged validation.
    markdown = not re.search(r"\\(?:begin|end|(?:sub)*section|label|[a-z]*ref|cite|text\w*)\b", before + after)
    old_text, old_fence = visible(before, markdown)
    new_text, new_fence = visible(after, markdown)
    old, new = scan(old_text, markdown), scan(new_text, markdown)
    for issue in new.issues - old.issues:
        checks.append(finding(issue, "BLOCK", "The edit introduces an unmatched delimiter or environment."))
    if new_fence and not old_fence:
        checks.append(finding("unclosed_fence", "WARN", "Check the closing Markdown code fence."))
    if old.labels != new.labels or old.refs != new.refs or old.cites != new.cites:
        checks.append(finding("reference_change", "WARN", "Recheck changed labels, references and citations in context."))

    a, b = _plain(old_text), _plain(new_text)
    if _DOCUMENT_NUMBER.findall(a) != _DOCUMENT_NUMBER.findall(b):
        checks.append(finding("numbered_reference_change", "WARN", "Check the numbered cross-reference."))
    a, b = (_DOCUMENT_NUMBER.sub(" ", t) for t in (a, b))
    metric_pattern = _metric_pattern(linked)
    old_values, old_units, old_den, old_pairs, old_metrics = _metric_data(_measurements(a), metric_pattern)
    values, units, denominators, pairs, metrics = _metric_data(_measurements(b), metric_pattern)
    if Counter(old_values) != Counter(values):
        if Counter(values) < Counter(old_values):
            narrow("number_removed", "A numerical result was omitted. Check that the claim still has support.")
        else:
            risk("number_drift", "A numerical result was added or changed. Verify it against the evidence.")
    elif values:
        if units != old_units:
            risk("unit_drift", "A value is associated with a different unit.")
        if denominators != old_den or (any(k[0] == "ratio" for k in old_pairs) and not pairs):
            risk("denominator_drift", "A rate or normalization denominator changed.")
        if pairs != old_pairs and (pairs and old_pairs or values != old_values):
            risk("metric_relation_drift", "The endpoints or roles in a numerical comparison changed.")
        elif values != old_values and not (pairs and pairs == old_pairs or metrics and metrics == old_metrics
                                           and sum(c.total() for c in metrics.values()) == len(values)):
            risk("metric_relation_drift", "The numerical order changed without preserved measurement roles.")
        if any(metrics[key] != old_metrics[key] for key in metrics.keys() & old_metrics.keys()):
            risk("metric_binding_drift", "A metric or subject now carries a different value.")

    if a.strip() and b.strip():
        core, added = _scope_change(a, b)
        prev_dir, cur_dir = _directions(a), _directions(core)
        if prev_dir and cur_dir and prev_dir != cur_dir and (
                set(prev_dir) != set(cur_dir) or len(prev_dir) == len(cur_dir) and old_values == values):
            risk("direction_drift", "Check the direction of the comparison or performance change.")
        extra_without = len(re.findall(r"\bwithout\b", core, re.I)) - len(re.findall(r"\bwithout\b", a, re.I))
        qualified = extra_without > 0 and _added_without(a, core)
        if qualified:
            core = re.sub(r"\bwithout\b", "", core, count=extra_without, flags=re.I)
        if (extra_without > 0 and not qualified) or len(_NEGATION.findall(a)) != len(_NEGATION.findall(core)):
            risk("negation_drift", "The polarity of a statement changed.")
        elif added or qualified:
            narrow("negation_added_scope", "Review the added limitation on what the result establishes.")
        bounds = [Counter(re.findall(r"\b(?:un)?bounded\b", t.casefold())) for t in (a, b)]
        added, removed = bounds[1] - bounds[0], bounds[0] - bounds[1]
        if added and removed:
            risk("bound_drift", "A boundedness assumption was reversed.")
        if _ASSOCIATION.search(a) and _CAUSE.search(b) and not _CAUSE.search(a):
            risk("causality_drift", "An association was rewritten as a causal claim.")
        elif _CAUSE.search(a) and _ASSOCIATION.search(b) and not _CAUSE.search(b):
            narrow("causality_narrowed", "The edit limits a causal assertion to an association.")
        if _CONDITION.search(a) and not _CONDITION.search(b):
            risk("condition_drift", "A condition on the result was removed.")
        elif _CONDITION.search(b) and not _CONDITION.search(a):
            narrow("condition_narrowed", "An additional condition may narrow the claim.")
        if ((_PROBABLE.search(a) and not _PROBABLE.search(b)) or
                (_CERTAIN.search(b) and not _CERTAIN.search(a))):
            risk("certainty_drift", "A qualified claim may have become unconditional.")
        elif _CERTAIN.search(a) and _PROBABLE.search(b) and not _CERTAIN.search(b):
            narrow("certainty_narrowed", "The claim now expresses a possibility.")
        # Both "no such X" and "defeats every such X" quantify over
        # the entire set. Polarity is checked separately above.
        quantified = [re.sub(r"\bno(?=\s+such\b)", "every", t, flags=re.I) for t in (a, b)]
        qa, qb = [[bool(q["all"]) for q in _QUANT.finditer(t)] for t in quantified]
        context_quantifier = qa != qb and _context_quantifier(a, b)
        if qa != qb:
            if context_quantifier:
                narrow("quantifier_added_context", "Check the scope of the explanatory quantifier.")
            elif qa and qb and Counter(qa) == Counter(qb):
                risk("quantifier_order", "The order of universal and existential quantifiers changed.")
            elif qb.count(True) > qa.count(True) or qa.count(False) > qb.count(False):
                risk("quantifier_drift", "The claim may now cover more cases than the evidence.")
            else:
                narrow("quantifier_narrowed", "The claim now has narrower scope.")
        elif len(qa) >= 2:
            variables = [[v[1] for q in _QUANT.finditer(t)
                          if (v := re.match(r"\s*([A-Za-z])\b", t[q.end():]))] for t in quantified]
            if variables[0] != variables[1] and Counter(variables[0]) == Counter(variables[1]):
                risk("quantifier_binding", "The quantifiers now bind different variables.")
        operators = r"[<>≤≥≠=]"
        compared = b
        if context_quantifier and a.strip() in b:
            # The prose may repeat an existing constraint such as j != p.
            # Ignore only exact operand/operator triples already in the display.
            prefix, original, suffix = b.partition(a.strip())
            relation = re.compile(r"\b[a-zA-Z]\s*[<>≤≥≠=]\s*[a-zA-Z]\b")
            existing = {re.sub(r"\s+", "", m[0]) for m in relation.finditer(a)}

            def repeated(match):
                return "" if re.sub(r"\s+", "", match[0]) in existing else match[0]

            compared = relation.sub(repeated, prefix) + original + relation.sub(repeated, suffix)
        if re.findall(operators, a) != re.findall(operators, compared):
            risk("operator_drift", "A comparison operator or inequality boundary changed.")
        else:
            inequalities = r"\b([a-zA-Z])\s*([<>≤≥])\s*([a-zA-Z])\b"
            if re.findall(inequalities, a) != re.findall(inequalities, compared):
                risk("operator_drift", "The operands of an inequality changed.")

    old_math = Counter(map(_math_signature, old.math))
    new_math = Counter(map(_math_signature, new.math))
    if not old_math and not new_math and all(_BARE_FORMULA.fullmatch(t.strip()) for t in (a, b)):
        old_math, new_math = (Counter([_math_signature(t)]) for t in (a, b))
    if old_math != new_math:
        if new_math < old_math:
            narrow("math_removed", "A formula was removed. Verify its remaining uses.")
        elif old_math - new_math:
            risk("math_symbol_drift", "A mathematical expression, symbol or operator changed.")
        else:
            checks.append(finding("math_added", "WARN", "Verify the new mathematical expression in context."))
    for check in checks:
        prior = _evidence(check.code, a, old_text, old, old_math,
                          (old_values, old_units, old_den, old_pairs, old_metrics))
        current = _evidence(check.code, b, new_text, new, new_math,
                            (values, units, denominators, pairs, metrics))
        check.details.update(
            summary_zh=_SUMMARIES.get(check.code, "改稿新增语法问题，请核对原文和改稿。"),
            before_tokens=_focus(prior, current), after_tokens=_focus(current, prior),
        )
    change_class = "EVIDENCE_CORRECTED" if corrected else "NARROWED" if narrowed else "EQUIVALENT"
    return report(checks, change_class, proposal)
