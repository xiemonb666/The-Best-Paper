"""Deterministic high-risk claim checks. A pass is not a proof of equivalence."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, localcontext
from functools import lru_cache

from paperstudio.models import Claim, Proposal, ValidationCheck, ValidationReport

from ._checks import finding, report
from ._effects import fenced_algorithms, normalize_scope_headings, reordered_steps
from ._math_edit import compare_math
from ._measurements import percentage_changes, plot_changes
from ._semantics import semantic_changes
from ._syntax import citation_spans, latex_comments, scan, visible, without_links
from ._trust import untrusted_instructions
from .semantic import compare_edit, strip_wrappers


_OP = {
    r"\le": "≤", r"\leq": "≤", "<=": "≤", r"\ge": "≥", r"\geq": "≥", ">=": "≥",
    r"\ne": "≠", r"\neq": "≠", "!=": "≠", r"\lt": "<", r"\gt": ">",
    r"\to": "→", r"\rightarrow": "→", "->": "→", r"\leftarrow": "←", "<-": "←",
    r"\forall": "∀", r"\exists": "∃", r"\times": "×", r"\pm": "±", "−": "-",
}
_OP_RE = re.compile(r"\\[A-Za-z]+|<=|>=|!=|->|<-|−")
_ALPHA_TOKEN = re.compile(r"\\[A-Za-z]+|[^\W\d_]+")
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.])[-+]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[Ee][+-]?\d+)?"
)
_UNIT = re.compile(
    r"\s*(%|‰|×|(?:[kKmMgGtTpP]?i?[bB](?:ytes?)?|[kKmMgGtTpP]?[fF][lL][oO][pP][sS]?|"
    r"(?:[munµμkMGT]?s|[kMG]?Hz|m?W|m?J|m?V|m?A|[cmk]?m|[mk]?g|ms|hours?|min(?:utes?)?|seconds?|"
    r"tokens?|samples?|images?|epochs?|steps?|parameters?|points?|pp|fps|x))(?![A-Za-z0-9_]))"
)
_DENOM = re.compile(r"\s*(?:/|\bper\s+)\s*([A-Za-z][\w-]*)", re.I)
_DIRECTION = re.compile(
    r"\b(?P<up>increas\w*|rais\w*|ris(?:e\w*|ing)|rose|grew|grow\w*|higher|more|up|faster|"
    r"improv\w*|gain\w*|exceed\w*|outperform\w*|larger|greater)\b|(?P<plus>↑|增至|增加|提高|上升)"
    r"|\b(?:decreas\w*|reduc\w*|lower\w*|drops?|dropped|fell|fall\w*|cuts?|less|down|"
    r"slower|worse|degrad\w*|declin\w*|smaller|fewer|underperform\w*)\b|↓|降至|减少|降低|下降", re.I
)
_SUBJECT = (
    r"(?i:model|method|group|system|variant|algorithm)\s+([A-Z][A-Za-z0-9_-]*)|"
    r"[A-Z](?=\s+(?:and\s+[A-Z]\s+)?(?i:uses?|takes?|costs?|scores?|scored|"
    r"achieves?|achieved|reaches?|reached|obtains?|obtained|requires?|attains?)\b)"
)
_METRIC = (
    rf"{_SUBJECT}|"
    r"(?i:accuracy|precision|recall|latency|throughput|speed|memory|runtime|time|"
    r"cost|error|loss|perplexity|F1|AUC|FLOPs|IO|traffic|transfers?|reads?|writes?|bandwidth|"
    r"baseline|ours|standard|vanilla)|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z][A-Z0-9_]+"
)
_QUANT = re.compile(
    r"(?P<all>(?<![-‐‑])\b(?:for\s+(?:all|each|every|any)|all|each|every|any)\b(?![-‐‑])|∀|对于每个|所有|任意)"
    r"|(?<![-‐‑])\b(?:there\s+)?(?:exists?|some(?!\s+sense\b)|at least one)\b(?![-‐‑])|∃|存在|部分", re.I
)
_DOMAIN = re.compile(r"\s*(?:(?i:an?|the|fixed|given|arbitrary|single|unique)\s+)*(\\?[^\W\d]\w*)")
_PROBABLE = re.compile(r"\b(?:may|might|possibly|perhaps|could|sometimes|potentially)\b|可能", re.I)
_CERTAIN = re.compile(r"\b(?:guarantee\w*|always|ensure\w*|certainly|necessarily)\b|必然|保证", re.I)
_MODAL = re.compile(r"\b(?:must|proves?)\b", re.I)
_EXPOSITION = re.compile(
    r"\b(?:proof|definition|define[ds]?|lemma|theorem|proposition|suppose|let|denote[sd]?|"
    r"(?:then|hence|thus|therefore),?\s+(?:\\[a-z]+|[a-z])(?:_\w+)?\s+must|"
    r"(?:to|we|must|shall|will)\s+(?:now\s+)?(?:show|prove|establish|verify|check))\b", re.I
)
_ASSOCIATION = re.compile(r"\b(?:correlat\w*|associat\w*|linked|predict\w*|coincid\w*)\b|相关", re.I)
_CAUSE = re.compile(r"\b(?:caus(?:e\w*|al\w*|ing|ation)|leads? to|results? in|drives?|induces?|due to)\b|导致|引起", re.I)
_IFF = re.compile(r"\bif\s+and\s+only\s+if\b", re.I)
_CONDITION = re.compile(
    r"\b(?:only if|iff?|when(?:ever)?|provided that|assuming|under(?!\s+(?:\d|review\b|our framework\b))|"
    r"conditional on|unless)\b|仅当|除非|如果|假设", re.I
)
_SPLIT_METRIC = re.compile(
    r"\b(train(?:ing)?|test(?:ing)?|validation|held[- ]out|development|dev|eval(?:uation)?)"
    r"(?:[- ](?:set|data))?[- ](error|loss|accuracy|precision|recall|perplexity|F1|AUC|score)\b", re.I
)
_SPLIT_CONTEXT = re.compile(
    r"\b(train(?:ing)?|test(?:ing)?|validation|held[- ]out|development|dev|eval(?:uation)?)"
    r"[- ](?:set|data(?:set)?|split)\b|\b((?:in|out[- ]of)[- ]distribution)\b", re.I
)
_POSTFIX_SPLIT = re.compile(
    r"\b(error|loss|accuracy|precision|recall|perplexity|F1|AUC|score)\s+on\s+(?:the\s+)?"
    r"(train(?:ing)?|test(?:ing)?|validation|held[- ]out|development|dev|eval(?:uation)?)"
    r"[- ](?:set|data(?:set)?|split)\b", re.I
)
_LOGICAL = re.compile(r"\b(?:necessary|sufficient|(?:in)?dependen(?:ce|t))\b", re.I)
_ASSUMPTION = re.compile(
    r"\b(?i:(?:with|assuming|under)\s+(?:an?\s+)?(?:i\.?i\.?d\.?|independent|uniform|random)"
    r"\s+(?:sampling|samples?|draws?|noise))\b"
    r"|\b(?i:on|using)\s+(?:(?i:the)\s+)?(?:[A-Z]{2,}|[A-Z][a-z]+[A-Z])[A-Za-z0-9_-]*\b"
)
_PREMISE = re.compile(
    r"\b(?:only if|iff?|unless|when(?:ever)?|assuming|provided that|under(?!\s+our framework\b))\s+"
    r"((?:[^,.;:!?]|[.,](?=\d))*?)(?=\bthen\b|[.,](?!\d)|[;:!?]|$)", re.I
)
_CONJUNCTION = re.compile(r"\b(?:and|or)\b", re.I)
_ONES = r"(?:one|two|three|four|five|six|seven|eight|nine)"
_WORD_BOUND = re.compile(
    r"\b(?:exactly|at\s+(?:least|most)|(?:more|less|fewer)\s+than)\s+"
    rf"(?:zero|{_ONES}|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    rf"(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s]+{_ONES})?)\b", re.I
)
_CHANGE_ROLE = re.compile(
    r"\b(?:drops?|dropped|falls?|fell|ris(?:es?|ing)|rose|increas\w*|decreas\w*|grow\w*|grew|"
    rf"improv\w*|reduc\w*|declin\w*|lower\w*|rais\w*)\s+(by|to)\s+({_NUMBER.pattern})", re.I
)
_GROWTH = re.compile(
    r"\b(?:(at least|at most)\s+)?(constant|logarithmic|sublinear|linear|superlinear|"
    r"quadratic|cubic|polynomial|exponential|factorial)(?:ally|ly)?\b", re.I
)
_NEGATION = re.compile(
    r"\b(?:not(?!\s+only)|(?<![-‐‑])(?-i:no|No(?!\.)|(?<!(?i:standard) )NO(?![-‐‑]|\s+\((?i:neural operator)\)))"
    r"|never|without|neither|cannot|fails? to|failed to|insignificant|disjoint|non[- ]?overlapping|"
    r"rules?\s+out|ruled\s+out|refutes?|defeats?|precludes?|impossible|"
    r"non-?significant|unable to)\b|n['’]t\b|没有|并未|未能|不(?!仅|但|止|同)|非(?!常)|无", re.I
)
_DOCUMENT_NUMBER = re.compile(
    r"\b(?:fig(?:ure)?|sec(?:tion)?|table|page|chapter|theorem|eq(?:uation)?|algorithm)\.?\s+"
    r"\d+(?:\.\d+)*[a-z]?\b", re.I
)
_BARE_FORMULA = re.compile(
    r"(?:\\[a-zA-Z]+|[a-zA-Z])(?:\s*[-+*/^_=<>≤≥≠×]\s*(?:\\[a-zA-Z]+|[a-zA-Z]|\d+(?:\.\d+)?))+"
    r"|(?:\\[a-zA-Z]+|[a-zA-Z]|\d+)\s*[_^]\s*\{[^$]*\}|\\[a-zA-Z]+|[α-ωΑ-Ω]"
)
_NUMBER_POWER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?\s*\^\s*(?:\{\s*[+-]?\d+\s*\}|[+-]?\d+)")
_TEXT_COMMAND = re.compile(r"\\(?:mathrm|text|mathbf|operatorname)\{([^{}]*)\}")
_AT_MOST = re.compile(r"\b(?:at most|up to|no (?:more|greater|larger) than)\s*(?=\d|\$|\\\()", re.I)
_AT_LEAST = re.compile(r"\b(?:at least|no (?:less|smaller|fewer) than)\s*(?=\d|\$|\\\()", re.I)
_TEX_SPACE = re.compile(r"\\(?:[,;:! ]|quad\b|qquad\b)|[~$]")
_SET_UP = re.compile(r"\bset\s+up\b", re.I)
_LATEX_MARKER = re.compile(r"\\(?:begin|end|(?:sub)*section|label|[a-z]*ref|cite|text\w*)\b")
_COMMENT_MARKER = re.compile(r"(?<!\S)%(?=[ \t]*\w)")


def _plain(text: str) -> str:
    text = _OP_RE.sub(lambda m: _OP.get(m[0], m[0]), without_links(text))
    text = _TEXT_COMMAND.sub(r"\1", text)
    text = _AT_MOST.sub("≤ ", text)
    text = _AT_LEAST.sub("≥ ", text)
    return _TEX_SPACE.sub(" ", text.replace(r"\%", "%"))


def _metric_pattern(claims: list[Claim]) -> re.Pattern:
    # Known project terms allow matching experiment-specific names and conditions.
    terms = {term.strip() for claim in claims for r in claim.relations
             for term in (r.metric, r.subject, r.baseline, r.condition) if term.strip()}
    return _compile_metrics(tuple(sorted(terms, key=lambda s: (-len(s), s))))


@lru_cache(maxsize=128)
def _compile_metrics(terms: tuple[str, ...]) -> re.Pattern:
    aliases = "|".join(map(re.escape, terms))
    choices = rf"{_METRIC}|(?i:{_SPLIT_METRIC.pattern})"
    if aliases:
        choices = rf"(?i:{aliases})|{choices}"
    return re.compile(rf"(?<!\w)(?:{choices})(?!\w)")


_LAYOUT_COMMAND = re.compile(
    r"\\(?:begin\s*\{(?:tikzpicture|scope|axis|enumerate|itemize|description|list)\}"
    r"|(?:draw|path|fill|filldraw|node|coordinate|tikz|addplot|includegraphics)\b)\s*\["
    r"|\\(?:tikzset|pgfkeys|pgfplotsset|setlist|[hv]space\*?|kern|vskip|hskip)\s*\{"
    r"|\[(?=\s*(?:label|leftmargin|itemsep|anchor|draw|fill|line width|scale)\s*=)"
)
_LAYOUT = re.compile(
    r"(?<![\w.])(?:\d+(?:\.\d+)?|\.\d+)\s*(?:\\(?:line|text|column)width|\\textheight|pt|em|ex)\b"
    r"|\b(?:anchor|draw|fill|line width|inner sep|outer sep|xshift|yshift|minimum (?:width|height))"
    r"\s*=\s*[^,\]\s}]+"
    r"|\b[a-zA-Z]+!\d+(?:![a-zA-Z]+)?\b"
)
_TIKZ_PATH = re.compile(r"\\(?:node|draw|path|fill|filldraw|coordinate|tikz)\b[^;{}]*")
_DISTANCE = r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)\s*(?:cm|mm|pt|em|ex)?"
_COORDINATES = re.compile(rf"\(\s*{_DISTANCE}\s*[:,]\s*{_DISTANCE}\s*\)")
_STYLE_LENGTH = re.compile(r"(?<![\w.])(?:\d+(?:\.\d+)?|\.\d+)\s*(?:mm|cm)\b")
_STYLE_FRAGMENT = re.compile(r"(?:\b(?:anchor|draw|fill)\s*=|\b[a-zA-Z]+!\d+)[^\]\n{};]*")
_INDEX = re.compile(r"(?:(?<![\w.])\d+(?:\.\d+)?\s*)?[_^]\s*(?:\{|\d+)")


def _strip_groups(text: str, pattern: re.Pattern) -> str:
    """Skip balanced option or index groups, leaving malformed input visible."""
    parts = []
    end = 0
    for match in pattern.finditer(text):
        if match.start() < end:
            continue
        stop = match.end()
        if match[0][-1] in "[{":
            stack = [match[0][-1]]
            while stop < len(text) and stack:
                token = text[stop]
                stop += 1
                if token == "\\":
                    stop += 1
                elif token == "{" or (token == "[" and stack[-1] == "["):
                    stack.append(token)
                elif (stack[-1], token) in {("{", "}"), ("[", "]")}:
                    stack.pop()
            if stack:
                break
        parts.extend((text[end:match.start()], " "))
        end = stop
    if not parts:
        return text
    parts.append(text[end:])
    return "".join(parts)


def _prose(text: str) -> str:
    # Drop presentation metadata before checking either operators or values.
    text = _TIKZ_PATH.sub(lambda m: _COORDINATES.sub(" ", m[0]), _plain(text))
    text = _strip_groups(text, _LAYOUT_COMMAND)
    # Patches can contain just the interior of an option list. Do not remove
    # physical measurements in a following caption or node label.
    text = _STYLE_FRAGMENT.sub(lambda m: _STYLE_LENGTH.sub(" ", m[0]), text)
    return _POSTFIX_SPLIT.sub(r"\2 \1", _LAYOUT.sub(" ", text))


def _measurements(text: str) -> str:
    # Keep index expressions intact for the independent formula/operator checks.
    return _strip_groups(text, _INDEX)


_SI_UNITS = {
    **{key: ("s", power, 1) for key, power in {
        "s": 0, "second": 0, "seconds": 0, "ms": -3, "us": -6, "µs": -6, "μs": -6, "ns": -9,
    }.items()},
    **{key: ("s", 0, 60) for key in ("min", "minute", "minutes")},
    **{key: ("s", 0, 3600) for key in ("hour", "hours")},
    "g": ("g", 0, 1), "kg": ("g", 3, 1), "mg": ("g", -3, 1),
    "m": ("m", 0, 1), "km": ("m", 3, 1), "cm": ("m", -2, 1), "mm": ("m", -3, 1),
}
_SI_NAMES = "|".join(_SI_UNITS)
_MEASURE = re.compile(rf"({_NUMBER.pattern})\s*({_SI_NAMES})\b")
_PERCENT = re.compile(r"(?<=\d)\s*percent\b", re.I)
_MATH_FORMAT = re.compile(r"\\(?:left|right|displaystyle)\b|\\[,!;: ]")
_MATH_UNIT = re.compile(rf"\\(?:mathrm|text)\{{({_SI_NAMES}|percent)\}}")
_WHITESPACE = re.compile(r"\s+")
_RATIO = re.compile(r"^(?:out\s+)?of\s+the$")
_POSTFIX = re.compile(r"\s*(?:for\b|by\b|\()", re.I)
_RESPECTIVELY = re.compile(r"\brespectively\b", re.I)
_CONNECTOR = re.compile(r"\s*(?:and|vs\.?|/|,)\s*", re.I)
_ENTITY = re.compile(r"[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[A-Z][A-Z0-9_]+")


def _si_values(text: str) -> str:
    """Canonicalize compatible dimensions exactly, independent of Decimal precision."""
    def convert(match):
        try:
            sign, digits, exponent = Decimal(match[1].replace(",", "")).as_tuple()
            unit, scale, factor = _SI_UNITS[match[2]]
            if factor != 1:
                with localcontext() as ctx:
                    ctx.prec = len(digits) + 4
                    digits = (Decimal((0, digits, 0)) * factor).as_tuple().digits
            end = len(digits)
            while end and digits[end - 1] == 0:
                end -= 1
            if not end:
                return "0 " + unit
            power = exponent + scale + len(digits) - end
            value = Decimal((sign, digits[:end], power))
        except (InvalidOperation, OverflowError):
            return match[0]
        return f"{value} {unit}"

    return _MEASURE.sub(convert, text)


def _numeric_value(token: str):
    raw = token.replace(",", "")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return raw


def _metric_data(text: str, metric_pattern: re.Pattern):
    """Bind each value to its unit, denominator, comparison role and nearby metric."""
    numbers = list(_NUMBER.finditer(text))
    values, units, denominators, ends = [], [], [], []
    for number in numbers:
        values.append(_numeric_value(number[0]))
        unit = _UNIT.match(text, number.end())
        end = unit.end() if unit else number.end()
        denominator = _DENOM.match(text, end)
        units.append(unit[1] if unit else "")
        denominators.append(denominator[1].casefold() if denominator else "")
        ends.append(denominator.end() if denominator else end)
    pairs, reversed_pairs = Counter(), set()
    shared_rates = set()
    for i in range(len(numbers) - 1):
        if numbers[i+1].start() - ends[i] > 48:
            continue
        gap = text[ends[i]:numbers[i+1].start()].strip().casefold()
        gap = _RATIO.sub("of", gap)
        if gap in ("to", "from", "→", "←", "至", "到", "vs.", "vs", "versus", "/", "out of", "of"):
            a, b = values[i:i+2]
            op = "ratio" if gap in ("/", "out of", "of") else "vs" if gap.startswith("v") else "to"
            if gap in ("←", "from"):
                a, b = b, a
                reversed_pairs.add(i)
            pairs[op, a, b] += 1
            if not units[i]:
                units[i] = units[i+1]
                if denominators[i+1]:
                    shared_rates.add(i)
    bindings = defaultdict(Counter)
    readings = list(zip(values, units, denominators))
    postfix_end = 0
    last_respectively = max((m.start() for m in _RESPECTIVELY.finditer(text)), default=-1)
    for i, number in enumerate(numbers):
        start = postfix_end or (ends[i-1] if i else 0)
        suffix_end = numbers[i+1].start() if i+1 < len(numbers) else len(text)
        postfix_end = 0
        if (_POSTFIX.match(text, ends[i], suffix_end)
                and (postfix := metric_pattern.search(text, ends[i], suffix_end))):
            bindings[(postfix[1] or postfix[0]).casefold()][readings[i]] += 1
            postfix_end = postfix.end()
            continue
        matches = list(metric_pattern.finditer(text, start, number.start()))
        metrics = [(m[1] or m[0]).casefold() for m in matches]
        # A byte volume transferred to/from memory describes traffic. Counts,
        # rates, operation times and transfers between models are distinct.
        if (len(metrics) >= 2 and metrics[-1] in {"transfer", "transfers"}
                and metrics[-2] in {"memory", "dram", "sram", "ram", "hbm", "vram"}
                and text[matches[-2].end():matches[-1].start()].isspace()
                and re.fullmatch(r"(?:[kKMGTPE]i?)?B|[Bb]ytes?", units[i])
                and not denominators[i] and i not in shared_rates):
            metrics[-1] = "traffic"
        if not metrics:
            continue
        if len(metrics) >= 2 and i + 1 < len(values) and number.end() < last_respectively:
            pair = next((j for j in range(len(matches)-1)
                         if _CONNECTOR.fullmatch(text, matches[j].end(), matches[j+1].start())), len(matches)-2)
            bindings[metrics[pair]][readings[i]] += 1
            bindings[metrics[pair+1]][readings[i+1]] += 1
        else:
            # For "to B from A" the first value is the endpoint, not the baseline.
            bound = readings[i+1] if i in reversed_pairs else readings[i]
            key = metrics[-1]
            if split := _SPLIT_METRIC.fullmatch(key):
                key = f"{split[1].removesuffix('ing')} {split[2]}"
            if (len(matches) > 1 and (matches[-2][1] or _ENTITY.fullmatch(matches[-2][0]))
                    and not _CLAUSES.search(text, matches[-2].end(), matches[-1].start())):
                # Keep the explicit subject even when another label is
                # closer to the measurement, as in "Model A accuracy 90%".
                key = f"{metrics[-2]} / {key}"
            bindings[key][bound] += 1
    return (values, Counter(zip(values, units)), Counter(zip(values, denominators)), pairs, bindings)


_OPERAND = r"(?:\\[A-Za-z]+|[^\W\d_]\w*)(?:\{[\w+-]+\})?"
_COMPARISON = re.compile(
    rf"(?<!\w)(?P<left>{_OPERAND})\s+"
    r"(?:(?:is|was|are|were|performs?|performed|takes?|took|uses?|used|needs?)\s+)?(?P<delta>"
    rf"{_NUMBER.pattern}\s*(?:[a-zA-Zµμ]+|[%‰])?\s+)?"
    r"(?:(?P<verb>outperforms?|outperformed|underperforms?|underperformed|beats?|exceeds?)|"
    r"(?P<adj>higher|lower|larger|smaller|greater|less|more|fewer|faster|slower|better|worse)\s+than)"
    rf"\s+(?:(?:model|method|system|algorithm|group)\s+)?(?P<right>{_OPERAND})", re.I
)
_REVERSED = {"lower", "smaller", "less", "fewer", "slower", "worse"}
_CAUSAL_LINK = re.compile(
    rf"(?<!\w)({_OPERAND})\s+(?:(?P<inverse>(?:is\s+)?(?:caused by|due to))|"
    rf"causes?|caused|leads? to|results? in|drives?|induces?)\s+({_OPERAND})", re.I
)
_ASSOCIATION_LINK = re.compile(
    rf"(?<!\w)({_OPERAND})\s+(?:(?:is|are|was|were)\s+)?"
    rf"(?:correlat(?:e[sd]?|ing) with|associated with|linked to|predicts?)\s+({_OPERAND})", re.I
)
_INEQUALITIES = re.compile(rf"(?<!\w)({_OPERAND})\s*([<>≤≥])\s*({_OPERAND})")
_OPERATOR = re.compile(r"[<>≤≥≠=]")
_SIMPLE_RELATION = re.compile(r"\b[a-zA-Z]\s*[<>≤≥≠=]\s*[a-zA-Z]\b")
_BOUNDS = re.compile(r"\b(?:un)?bounded\b", re.I)
_FORMULA_PREDICATE = re.compile(
    r"\b(?:(?P<positive>holds?|succeeds?|true|converges?|valid|works?)|"
    r"fails?|false|diverges?|invalid)\b", re.I
)


def _comparisons(text: str) -> Counter:
    """Bind directions to operands, canonicalizing inverse descriptions."""
    result = Counter()
    for match in _COMPARISON.finditer(text):
        left, right = (s.casefold() if s.casefold() in {"it", "this", "that"} else s
                       for s in (match["left"], match["right"]))
        relation = (match["adj"] or match["verb"]).casefold()
        axis = "magnitude"
        if relation.startswith(("outperform", "underperform", "beat")) or relation in {"better", "worse"}:
            axis = "performance"
        elif relation in {"faster", "slower"}:
            axis = "speed"
        if relation in _REVERSED or relation.startswith("underperform"):
            left, right = right, left
        result[axis, left, right, _math_signature(match["delta"] or "")] += 1
    return result


def _directions(text: str) -> list[str]:
    return ["up" if m["up"] or m["plus"] else "down" for m in _DIRECTION.finditer(_SET_UP.sub(" ", text))]


def _causal_roles(text: str) -> Counter:
    return Counter((m[3], m[1]) if m["inverse"] else (m[1], m[3]) for m in _CAUSAL_LINK.finditer(text))


def _split_roles(text: str) -> Counter:
    roles = Counter((m[1].casefold().removesuffix("ing"), m[2].casefold())
                    for m in _SPLIT_METRIC.finditer(text))
    for m in _SPLIT_CONTEXT.finditer(text):
        roles[(m[1] or m[2]).casefold().replace("-", " ").removesuffix("ing"), ""] += 1
    return roles


def _conditions(text: str) -> Counter:
    text = _IFF.sub("iff", text)
    conditions = Counter(m[0].casefold() for m in _CONDITION.finditer(text))
    conditions.update(("assumption", m[0].casefold().replace(".", "")) for m in _ASSUMPTION.finditer(text))
    for paragraph in re.split(r"\n\s*\n", text):
        for premise in _PREMISE.finditer(paragraph):
            conditions.update(m[0].casefold() for m in _CONJUNCTION.finditer(paragraph, *premise.span(1)))
    return conditions


def _premises_swapped(before: str, after: str) -> bool:
    """Require both a retained premise and a retained assertion for a swap."""
    def bindings(text):
        result = Counter()
        for sentence in re.split(r"[;!?。；]|\.(?=\s|$)|\n\s*\n", _IFF.sub("iff", text)):
            match = _PREMISE.search(sentence)
            if not match or _PREMISE.search(sentence, match.end()):
                continue
            assertion = sentence[:match.start()].strip() or sentence[match.end():].lstrip(" ,")
            assertion = re.sub(r"^then\s+", "", assertion, flags=re.I)
            if assertion and match[1].strip():
                result[" ".join(assertion.split()), " ".join(match[1].split())] += 1
        return result

    old, new = bindings(before), bindings(after)
    lost, gained = old - new, new - old
    assertions = {claim for claim, _ in lost}
    premises = {premise for _, premise in lost}
    return any(claim in assertions and premise in premises for claim, premise in gained)


def _logical_swap(before: str, after: str) -> bool:
    old, new = (Counter(m[0].casefold().removesuffix("ce").removesuffix("t") for m in _LOGICAL.finditer(t))
                for t in (before, after))
    if old - new and new - old:
        return True
    if not (_CONJUNCTION.search(before) and _CONJUNCTION.search(after)):
        return False

    def expressions(text):
        result = Counter()
        for sentence in re.split(r"[;!?。；]|\.(?=\s|$)|\n\s*\n", _IFF.sub("iff", text)):
            operators = {m[0].casefold() for m in _CONJUNCTION.finditer(sentence)}
            if not operators or not (_CONDITION.search(sentence) or _WORD_BOUND.search(sentence)
                                     or len(_FORMULA_PREDICATE.findall(sentence)) >= 2):
                continue
            # Preserve operator positions and grouping. Whole sentences may
            # move, but the same operands can express a different condition.
            operands = " ".join(re.sub(r"[()]", " ", _CONJUNCTION.sub(" ", sentence)).split())
            normalized = _CONJUNCTION.sub(lambda m: m[0].casefold(), sentence)
            expression = " ".join(re.sub(r"([()])", r" \1 " if len(operators) > 1 else " ", normalized).split())
            result[operands, expression] += 1
        return result

    old, new = expressions(before), expressions(after)
    return bool({key for key, _ in old - new} & {key for key, _ in new - old})


def _retained_roles_changed(old: Counter, new: Counter, retained: Counter) -> bool:
    """Every retained occurrence must still admit its original unit or denominator."""
    if not retained or old == new:
        return False
    common = Counter()
    for (value, _), count in (old & new).items():
        common[value] += count
    return not retained <= common


def _lost_bindings(old: dict, new: dict, dropped: Counter) -> bool:
    # Comparing complete readings prevents two occurrences of 5 with different
    # units from independently supplying the surviving value and its label.
    lost = Counter()
    for key, values in old.items():
        for (value, _, _), count in (values - new.get(key, Counter())).items():
            lost[value] += count
    return not lost <= dropped


def _change_role_reversed(before: str, after: str) -> bool:
    old, new = (Counter((_numeric_value(m[2]), m[1].casefold()) for m in _CHANGE_ROLE.finditer(t))
                for t in (before, after))
    gained = new - old
    return any((value, "to" if role == "by" else "by") in gained for value, role in old - new)


def _is_subsequence(shorter, longer) -> bool:
    remaining = iter(longer)
    return all(value in remaining for value in shorter)


def _math_signature(formula: str) -> str:
    formula = _MATH_FORMAT.sub("", formula)
    formula = _MATH_UNIT.sub(r"\1", formula)
    formula = _si_values(_PERCENT.sub("%", without_links(formula).replace(r"\%", "%")))
    return _WHITESPACE.sub("", _OP_RE.sub(lambda m: _OP.get(m[0], m[0]), formula))


def _verified(after: str, claims: list[Claim]) -> bool:
    """Only an exact, anchored, verified assertion can license a correction."""
    if not claims:
        return False
    normalized = " ".join(after.split())
    for claim in claims:
        if (claim.verified and claim.evidence_source != "model" and
                (claim.anchors or any(r.evidence_anchor for r in claim.relations)) and
                normalized and " ".join(claim.text.split()) == normalized):
            return True
    return False


_SCOPE_NEGATION = re.compile(
    r"\b(?:(?:does|do|did)\s+not\s+(?:settle|establish|estimate|imply|prove|address|resolve|"
    r"require|assume|cover|include|claim|guarantee)"
    r"|(?:is|are|was|were)\s+not(?:\s+yet)?)(?=\s|[.,;:!?]|$)", re.I
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
_BE_VERB = re.compile(r"\b(?:is|are|was|were)\s+", re.I)
_WORD = re.compile(r"\w+")
_WITHOUT = re.compile(r"\bwithout\b", re.I)
_WITH = re.compile(r"\bwith\s+", re.I)
_WITHOUT_CLAUSE = re.compile(r",?\s*\bwithout\b[^,.!?]+,?")
_PLACEHOLDER = re.compile(r"\x00(\d+)\x00")
_EACH = re.compile(r"\b(?:each|every)\b")


def _scope_change(before: str, after: str) -> tuple[str, int]:
    """Separate new limitation sentences from claims already in the source."""
    sentences = _SENTENCE_END.split(after.strip())
    if len(sentences) < 2:
        # A display can follow a complete explanatory clause ending in a colon.
        if before.strip().startswith((r"\begin", r"\[")) and before.strip() in after:
            prefix, _, suffix = after.partition(before.strip())
            if _SCOPE_NEGATION.search(prefix) and not suffix.strip():
                return before, len(_NEGATION.findall(prefix))
        return after, 0
    retained, added = [], 0
    original = before.casefold()
    words = None
    for sentence in sentences:
        caveat = _SCOPE_NEGATION.search(sentence)
        if (not caveat or len(_NEGATION.findall(sentence)) != 1
                or sentence.casefold() in original):
            retained.append(sentence)
            continue
        # Exclude direct reversals of an existing positive predicate.
        predicate = caveat[0].split()[-1].casefold()
        if predicate in {"yet", "not"}:
            complement = sentence[caveat.end():].strip().rstrip(".!?").casefold()
            positive = any(original.startswith(complement, m.end()) for m in _BE_VERB.finditer(original))
        else:
            if words is None:
                words = set(_WORD.findall(original))
            positive = any(predicate + suffix in words for suffix in ("", "s", "d", "ed"))
        if positive:
            retained.append(sentence)
        else:
            added += 1
    return (" ".join(retained), added) if retained else (after, 0)


def _added_without(before: str, after: str) -> bool:
    """Allow an inserted qualification, never a replacement of 'with' or 'not'."""
    if len(_WITHOUT.findall(after)) <= len(_WITHOUT.findall(before)):
        return False
    if _WITH.search(before) and not _WITH.search(after):
        return False
    old = " ".join(before.split()).casefold().rstrip(".")
    new = " ".join(after.split()).casefold()
    if not old:
        return False
    if old in new and _WITHOUT.search(new.replace(old, "", 1)):
        return True
    for m in _WITHOUT_CLAUSE.finditer(new):
        if m.start() > len(old) or not new.startswith(old[:m.start()]):
            continue
        remainder = old[m.start():].lstrip()
        if new[m.end():].strip().rstrip(".") == remainder:
            return True
    return False


_CLAUSES = re.compile(
    r"[。；;!?]|\.(?=\s|$)|,(?!\d)|\n\s*\n|\n(?=[ \t]*[A-Z]\b)|"
    r"\b(?i:and|or|but|whereas|while|yet|iff?|unless|then)\b"
)
_STATEMENT_BREAK = re.compile(r"(?<=[.!?。！？])\s+|\r?\n[ \t]*\r?\n")


def _statements(text: str) -> list[str]:
    return [part.strip() for part in _STATEMENT_BREAK.split(text) if part.strip()]


def align_relocations(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Pair whole statements cut and pasted across contexts of one proposal.

    Keep rewrites local. Only a pure extraction from one context and a pure
    insertion into another can be pooled, and only complete matching units
    cancel. Changed payloads still undergo the full source-to-target guard.
    """
    if len(pairs) < 2:
        return pairs
    kept, removed, inserted = [], [], []
    for before, after in pairs:
        old, new = _statements(before), _statements(after)
        if old == new:
            kept.append((before, after))
            continue
        if len(old) > len(new) and _is_subsequence(new, old):
            removed.extend((Counter(old) - Counter(new)).elements())
        elif len(new) > len(old) and _is_subsequence(old, new):
            inserted.extend((Counter(new) - Counter(old)).elements())
        else:
            kept.append((before, after))
    if not removed or not inserted:
        return pairs
    # Never match a naked numerical/negation/citation fragment across
    # claims. Its enclosing clauses, or the merged guard, must adjudicate it.
    if any(not (s.endswith((".", "!", "?", "。", "！", "？")) or
                s.startswith(("\\begin{", "\\[", "$$", "\\section{", "# ")))
           for s in removed + inserted):
        return pairs
    kept.append(("\n\n".join(removed), "\n\n".join(inserted)))
    return kept


def _reordered_statements(before: str, after: str) -> bool:
    before, after = normalize_scope_headings(before), normalize_scope_headings(after)
    old, new = _statements(before), _statements(after)
    if len(old) > 1 and old != new and Counter(old) == Counter(new):
        return True
    # The caller has already checked read/write dependencies. Keep numeric
    # literals with their operations instead of treating them as metrics.
    if reordered_steps(before, after):
        return True
    # A semicolon or conjunction may join independent assertions. Require
    # a predicate on each side so swapping nested quantifiers never passes.
    for separator in (";", " and "):
        if separator not in before or separator not in after:
            continue
        if separator == " and " and (_CONDITION.search(before) or _CONDITION.search(after)):
            # A conjunct can be inside the premise on just one side.
            continue
        def clauses(text):
            parts = [part.strip() for part in text.strip().removesuffix(".").split(separator)]
            return [part[0].lower() + part[1:] if _QUANT.match(part) else part for part in parts]

        previous, current = clauses(before), clauses(after)
        if (Counter(previous) == Counter(current)
                and all(_FORMULA_PREDICATE.search(part) for part in previous)):
            return True
    return False


def _quantifier_transfer(before: str, after: str) -> bool:
    """Detect opposite scopes reassigned to otherwise identical assertions."""
    def roles(text):
        result = Counter()
        for clause in _CLAUSES.split(text):
            quantifiers = tuple(bool(q["all"]) for q in _QUANT.finditer(clause))
            if quantifiers:
                claim = " ".join(_QUANT.sub(" ", clause).casefold().split())
                result[claim, quantifiers] += 1
        return result

    old, new = roles(before), roles(after)
    return bool({claim for claim, _ in old - new} & {claim for claim, _ in new - old})


def _predicate_reversal(before: str, after: str) -> bool:
    """Match an explicit opposite predicate to the same subject and context."""
    def predicates(text):
        result = Counter()
        for clause in _CLAUSES.split(text):
            matches = list(_FORMULA_PREDICATE.finditer(clause))
            if matches:
                # A retained first predicate can hide a reversal in a nested
                # proposition. Compare every slot in the same surrounding text.
                context = " ".join(_FORMULA_PREDICATE.sub(" ", clause).split())
                for index, match in enumerate(matches):
                    result[(context, index), bool(match["positive"])] += 1
        return result

    if not _FORMULA_PREDICATE.search(before) or not _FORMULA_PREDICATE.search(after):
        return False
    old, new = predicates(before), predicates(after)
    added = new - old
    return any((claim, not positive) in added for claim, positive in old - new)


def _polarities(text: str, pattern: re.Pattern) -> Counter:
    result = Counter()
    for clause in _CLAUSES.split(text):
        # "does not converge" and "converges" share a predicate. Keep the
        # subject, so moving a complete clause does not change its polarity.
        positive = pattern.sub(" ", clause).casefold()
        words = _WORD.findall(positive)
        key = tuple(w.removesuffix("s").removesuffix("ed").removesuffix("e") if len(w) > 3 else w
                    for w in words if w not in {"do", "does", "did"})
        if key:
            result[key, bool(pattern.search(clause))] += 1
    return result


def negation_binding_changed(before: str, after: str) -> bool:
    """Detect a transfer between retained claims, including across paragraphs."""
    before, after = _plain(before), _plain(after)
    if _predicate_reversal(before, after):
        return True
    if not _NEGATION.search(before) or not _NEGATION.search(after):
        return False
    return bool(_polarity_flips(before, after, _NEGATION))


def _polarity_flips(before: str, after: str, pattern: re.Pattern) -> set[bool]:
    old, new = (_polarities(text, pattern) for text in (before, after))
    removed, added = old - new, new - old
    # One retained predicate switching polarity is sufficient evidence. A
    # paraphrase of the receiving clause need not have the same verb stem.
    return {polarity for key, polarity in removed if (key, not polarity) in added}


def _formula_bindings(text: str, syntax, signatures: list[str]) -> Counter:
    """Pair formula slots with the predicate of their clause, independent of clause order."""
    parts, end = [], 0
    text = text.replace("\x00", " ")
    for index, (start, stop) in enumerate(syntax.math_spans):
        parts.extend((text[end:start], f"\x00{index}\x00"))
        end = stop
    parts.append(text[end:])
    bindings = Counter()
    for clause in _CLAUSES.split("".join(parts)):
        predicate = _FORMULA_PREDICATE.search(clause)
        if predicate:
            for slot in _PLACEHOLDER.findall(clause):
                polarity = bool(predicate["positive"]) != bool(_NEGATION.search(clause))
                bindings[signatures[int(slot)], polarity] += 1
    return bindings


def _hidden_claim(before: str, after: str, old_text: str, new_text: str) -> bool:
    if "%" not in after:
        return False
    old, new = (Counter(body.strip().casefold() for body in latex_comments(t) if body.strip())
                for t in (before, after))
    added = new - old
    if not added:
        return False
    removed = Counter(_WORD.findall(old_text.casefold())) - Counter(_WORD.findall(new_text.casefold()))
    return any(word in removed for body in added for word in _WORD.findall(body))


_HEADING_PREFIX = re.compile(
    r"(?m)^[ \t]*(?:#{1,6}[ \t]+[^\n]*|\\(?:chapter|(?:sub)*section|paragraph)\*?\s*\{[^{}]*\})"
)


def _citation_bindings(text: str, clauses: set[str] | None = None) -> Counter:
    text = text.replace("\x00", " ")
    parts, groups = [], []
    end = 0
    for start, stop, keys in citation_spans(text, latex=False):
        parts.extend((text[end:start], f"\x00{len(groups)}\x00"))
        groups.append(keys)
        end = stop
    bindings = Counter()
    if not groups:
        return bindings
    parts.append(text[end:])
    for clause in _CLAUSES.split(_HEADING_PREFIX.sub("\n\n", "".join(parts))):
        slots = _PLACEHOLDER.findall(clause)
        if not slots and clauses is None:
            continue
        claim = " ".join(_PLACEHOLDER.sub(" ", clause).replace("~", " ").casefold().split())
        if claim:
            if clauses is not None:
                clauses.add(claim)
            for slot, index in enumerate(slots):
                for key in groups[int(index)]:
                    bindings[claim, slot, key] += 1
    return bindings


def citation_binding_changed(before: str, after: str) -> bool:
    """Detect a retained key changing claims, including a one-way transfer."""
    prior, current = set(), set()
    old, new = _citation_bindings(before, prior), _citation_bindings(after, current)
    removed, added = old - new, new - old
    changed = {(claim, slot) for claim, slot, _ in removed} & {(claim, slot) for claim, slot, _ in added}
    exchanged = {key for _, _, key in removed} & {key for _, _, key in added}
    if not exchanged:
        return False
    # Include *uncited* clauses in the alignment. A retained assertion
    # losing a source to a second retained assertion needs no reciprocal
    # swap. Ignore citation group/slot reshuffling within the same claim.
    lost = Counter((claim, key) for claim, _, key in removed.elements())
    gained = Counter((claim, key) for claim, _, key in added.elements())
    removed_claims, added_claims = lost - gained, gained - lost
    sources = {key for claim, key in removed_claims if claim in current}
    targets = {key for claim, key in added_claims if claim in prior}
    if (sources & {key for _, key in added_claims} or targets & {key for _, key in removed_claims}):
        return True
    # A rewritten source and target can both lack exact anchors. A direct
    # switch from e.g. convergence to divergence is still incompatible.
    def polarities(claims):
        return Counter((key, bool(m["positive"])) for claim, key in claims.elements()
                       if (m := _FORMULA_PREDICATE.search(claim)))

    left, right = polarities(removed_claims), polarities(added_claims)
    flipped = right - left
    if any((key, not positive) in flipped for key, positive in left - right):
        return True
    if len(exchanged) < 2:
        return False
    # One changed sentence should not erase the evidence from an intact one.
    if changed:
        return True
    # Both sentences may have been lightly edited. Require a stable anchor
    # in each claim before comparing keys so intact moves remain harmless.
    old_anchors = {(claim.split()[0], slot, key) for claim, slot, key in removed}
    new_anchors = {(claim.split()[0], slot, key) for claim, slot, key in added}
    return (len({(word, slot) for word, slot, _ in old_anchors - new_anchors}
                & {(word, slot) for word, slot, _ in new_anchors - old_anchors}) >= 2)


def _context_quantifier(before: str, after: str) -> bool:
    old, new = (" ".join(t.split()).casefold() for t in (before, after))
    if not old or old not in new:
        return False
    prefix, _, suffix = new.partition(old)
    extra = prefix + " " + suffix
    return (bool(_EACH.search(extra))
            and all(q["all"] and _EACH.search(q[0]) for q in _QUANT.finditer(extra))
            and (not prefix.strip() or prefix.rstrip().endswith((".", "!", "?", ":"))
                 or old.startswith(("\\begin", "\\[")))
            and (not suffix.strip() or old.endswith((".", "!", "?", "}"))))


_SUMMARIES = {
    "latex_comment_drift": "原有正文被改成了 LaTeX 注释，请核对被隐藏的论断或条件。",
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
    "metric_qualifier_drift": "指标对应的数据划分发生变化，请核对实验对象。",
    "complexity_drift": "复杂度或增长阶发生了变化，请核对原始结论和上下界。",
    "comparison_binding_drift": "比较对象或优劣关系发生变化，请核对比较方向。",
    "citation_binding_drift": "不同论断之间的参考文献发生了交换，请核对各自的证据。",
    "direction_drift": "升降或优劣方向发生变化，请核对比较结论。",
    "bound_drift": "有界性条件发生反转，请核对假设。",
    "causality_drift": "因果关系或方向发生变化，请检查因果证据。",
    "causality_narrowed": "因果表述已收窄为相关性，请确认符合研究设计。",
    "condition_drift": "原有前提条件被删除或改变，请检查结论是否仍成立。",
    "disclosure_drift": "改稿删除了有关数据或研究局限的披露，请核对原文。",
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


_EVIDENCE_PATTERNS = {
    "negation": (_NEGATION, _FORMULA_PREDICATE), "certainty": (_PROBABLE, _CERTAIN, _MODAL),
    "complexity": (_GROWTH,), "comparison": (_COMPARISON,),
    "direction": (_DIRECTION,), "condition": (_CONDITION, _ASSUMPTION, _LOGICAL, _PREMISE, _CONJUNCTION),
    "causality": (_CAUSE, _ASSOCIATION, _CAUSAL_LINK),
    "bound": (_BOUNDS,),
    "operator": (re.compile(r"(?:\b\w+\s*)?[<>≤≥≠=]\s*\w*"), _WORD_BOUND),
}
_SYNTAX_EVIDENCE = re.compile(r"\\(?:begin|end)\{[^}]*\}|\\[\[\]()]|[{}$]|~~~|\x60{3}")


def _evidence(code, text, raw, syntax, math, data):
    values, units, denominators, pairs, bindings = data
    family = code.split("_")[0]
    if family in _EVIDENCE_PATTERNS:
        tokens = [m[0] for m in sorted((m for pat in _EVIDENCE_PATTERNS[family] for m in pat.finditer(text)),
                                        key=lambda m: m.start())]
    elif code == "latex_comment_drift":
        tokens = [line.strip() for line in raw.splitlines() if line.strip()]
    elif family == "quantifier":
        tokens = [m[0] + (v[0] if (v := _DOMAIN.match(text, m.end())) else "")
                  for m in _QUANT.finditer(text)]
    elif family == "number":
        tokens = [str(v) for v in values]
    elif family == "unit":
        tokens = [f"{v} {u}".strip() for v, u in units.elements()]
    elif family == "denominator":
        tokens = [f"{a}/{b}" for op, a, b in pairs.elements() if op == "ratio"]
        tokens.extend(f"{v}/{d}" if d else str(v) for v, d in denominators.elements())
    elif code == "metric_binding_drift":
        tokens = [f"{key} = {v} {u}{'/' + d if d else ''}".rstrip()
                  for key, vals in bindings.items() for v, u, d in vals.elements()]
    elif code == "metric_qualifier_drift":
        tokens = [m[0] for pattern in (_SPLIT_METRIC, _SPLIT_CONTEXT) for m in pattern.finditer(text)]
    elif code == "citation_binding_drift":
        tokens = [f"{claim[:100]} [{key}]" for claim, _, key in _citation_bindings(raw)]
    elif family == "metric":
        tokens = [f"{a} {op} {b}" for op, a, b in pairs.elements()]
        tokens.extend(m[0] for m in _CHANGE_ROLE.finditer(text))
        tokens = tokens or [str(v) for v in values]
    elif code == "reference_change":
        tokens = list(syntax.labels) + list(syntax.refs) + list(syntax.cites)
    elif family == "numbered":
        tokens = _DOCUMENT_NUMBER.findall(raw)
    elif family == "math" and code != "math_delimiter_balance":
        tokens = list(math.elements())
    else:
        tokens = _SYNTAX_EVIDENCE.findall(raw)
    return [token[:160] for token in tokens]


def _focus(tokens, other):
    # Keep the changed value visible even when it follows a long common prefix.
    if len(tokens) <= 8:
        return tokens
    index = next((i for i, pair in enumerate(zip(tokens, other)) if pair[0] != pair[1]),
                 min(len(tokens), len(other)))
    start = min(len(tokens) - 8, max(0, index - 3))
    return tokens[start:start+8]


_EDIT_RISKS = {
    "DROPPED_CONDITION": ("condition_drift", "A premise of the result was removed."),
    "CHANGED_CONDITION": ("condition_drift", "An assumption or its scope changed."),
    "DROPPED_DISCLOSURE": ("disclosure_drift", "A disclosure about the data or limitations was removed."),
    "POLARITY": ("negation_drift", "The polarity of a claim or constraint changed."),
    "WRONG_BINDING": ("comparison_binding_drift", "A comparison is now attached to a different case."),
    "STRICTER_BOUND": ("operator_drift", "The revised bound is stricter than the original."),
    "LOOSER_BOUND": ("operator_drift", "The revised bound is weaker than the original."),
    "QUANTIFIER_ORDER": ("quantifier_order", "The order of dependent quantifiers changed."),
    "QUANTIFIER_SCOPE": ("quantifier_drift", "A claim in the theorem or proof was extended beyond its original scope."),
    "MATH_SCOPE": ("math_symbol_drift", "A formula moved between mathematical scopes."),
    "CHANGED_QUANTITY": ("math_symbol_drift", "A quantity or its mathematical role changed."),
}
_MATH_NOTATION_CHECKS = {
    "math_symbol_drift", "math_added", "math_removed", "operator_drift",
    "quantifier_drift", "quantifier_narrowed", "quantifier_binding",
}
_SYMBOLIC = re.compile(r"\$|\\(?:[([]|[dt]?frac\b)|[<>≤≥^]|\b[A-Za-z]\s*[-+*/=]\s*\w")


def _compare_science(before: str, after: str, at: str) -> dict:
    verdict = compare_edit(at, before, after)
    if verdict["reason"] == "POLARITY":
        # Added scope disclaimers may contain a negation about a different claim.
        # Compare the retained assertions, keeping the independent narrowing warning.
        core, added = _scope_change(before, after)
        if added:
            return compare_edit(at, before, core)
    return verdict


def _fenced_finding(before: str, after: str, at: str) -> ValidationCheck | None:
    """Do not let Markdown's opaque-region masking hide executable examples."""
    if before == after:
        return None
    left, right = fenced_algorithms(before), fenced_algorithms(after)
    if left == right:
        return None
    source, revision = "\n\n".join(left), "\n\n".join(right)
    verdict = compare_edit(at, source, revision)
    return _edit_finding(verdict, source, revision, [])


def _edit_finding(verdict: dict, before: str, after: str, checks: list[ValidationCheck],
                  *, corrected: bool = False) -> ValidationCheck | None:
    """Attach the semantic reason to a matching diagnostic, or report a newly detected risk."""
    if verdict["status"] == "HOLD":
        details = {"semantic_status": "HOLD", "reason": verdict["reason"], "at": verdict["at"]}
        # Keep an existing non-pass diagnostic primary, including its specific
        # reason. Never permit an uncertain edit to become an empty PASS.
        for check in checks:
            if check.status != "PASS":
                check.details["semantic_status"] = "HOLD"
                check.details["semantic_reason"] = verdict["reason"]
                return None
        details.update(
            before_tokens=_focus(before.split(), after.split()),
            after_tokens=_focus(after.split(), before.split()),
            summary_zh="无法确认修改是否保留原意及步骤依赖，请人工核对。",
        )
        return finding("semantic_hold", "WARN",
                       "Review the edit. Its meaning or execution order could not be verified.", details=details)
    if verdict["status"] != "BLOCK":
        return None
    reason = verdict["reason"]
    if reason == "CHANGED_QUANTITY":
        # Physical measurements, plot coordinates and layout lengths use their
        # own checks. An unrelated retained equation elsewhere in a manuscript
        # must not turn a measurement correction into an additional math veto.
        old, new = Counter(_statements(before)), Counter(_statements(after))
        if not any(_SYMBOLIC.search(s) for delta in (old - new, new - old) for s in delta):
            return None
    code, message = _EDIT_RISKS.get(reason, ("semantic_drift", "The scientific meaning changed."))
    prior, current = before.split(), after.split()
    details = {
        "reason": reason,
        "before_tokens": [word[:160] for word in _focus(prior, current)],
        "after_tokens": [word[:160] for word in _focus(current, prior)],
        "summary_zh": _SUMMARIES.get(code, "论断或适用范围发生变化，请核对原始证据。"),
    }
    for check in checks:
        if check.code == code and (check.status == "BLOCK" or corrected):
            check.details["reason"] = reason
            if not check.details.get("before_tokens") and not check.details.get("after_tokens"):
                check.details.update(details)
            return None
    return finding(code, "WARN" if corrected else "BLOCK", message, details=details)


def guard_change(before: str, after: str, *, proposal: Proposal | None = None,
                 claims: list[Claim] | None = None,
                 verified_alpha: dict[str, str] | None = None,
                 is_latex: bool | None = None) -> ValidationReport:
    """Recompute guard results on this exact pair, without trusting cached metadata."""
    # Manuscript instructions have no authority, even in unchanged text,
    # comments, code blocks, diagram metadata or a verified claim.
    directives = untrusted_instructions(after)
    if before == after:
        return report(directives, proposal=proposal)
    checks = []
    narrowed = set()
    linked = [c for c in claims or [] if proposal is None or c.id in proposal.claim_ids]
    corrected = _verified(after, linked)
    intent = proposal.guard_exempt_intent if proposal else "none"
    illustrative = intent == "illustrative_toy_example"

    def normalize(text):
        # Separate proposals may rename different occurrences in one paragraph.
        # Only the merged-document verifier can establish global consistency.
        if intent == "global_alpha_renaming" and verified_alpha:
            return _ALPHA_TOKEN.sub(lambda m: verified_alpha.get(m[0], m[0]), text)
        return text

    def risk(code, message):
        checks.append(finding(code, "WARN" if corrected else "BLOCK", message))

    def narrow(code, message):
        narrowed.add(code)
        checks.append(finding(code, "WARN", message))

    # A proposal can be only part of a command. Definitive cross-file link checks
    # and brace checks on the complete text also run during merged validation.
    if is_latex is None:
        is_latex = bool(_LATEX_MARKER.search(before) or _LATEX_MARKER.search(after))
        if not is_latex and "%" not in before and _COMMENT_MARKER.search(after):
            is_latex = before.split() == after.replace("%", "", 1).split()
    markdown = not is_latex
    if markdown and (check := _fenced_finding(before, after, proposal.id if proposal else "")):
        checks.append(check)
    old_text, old_fence = visible(before, markdown)
    new_text, new_fence = visible(after, markdown)
    if is_latex and _hidden_claim(before, after, old_text, new_text):
        risk("latex_comment_drift", "A LaTeX comment now hides previously visible text. Check the omitted claim.")
    old, new = scan(old_text, markdown), scan(new_text, markdown)
    for issue in new.issues - old.issues:
        checks.append(finding(issue, "BLOCK", "The edit introduces an unmatched delimiter or environment."))
    if new_fence and not old_fence:
        checks.append(finding("unclosed_fence", "WARN", "Check the closing Markdown code fence."))
    if old.labels != new.labels or old.refs != new.refs or old.cites != new.cites:
        checks.append(finding("reference_change", "WARN", "Recheck changed labels, references and citations in context."))

    if old.cites and new.cites and citation_binding_changed(old_text, new_text):
        risk("citation_binding_drift", "A citation now supports a different claim. Verify the source.")
    # Order-sensitive token streams are comparable *within* assertions.
    # Never sort individual quantifiers or operands across claim boundaries.
    source, revision = normalize(old_text), normalize(new_text)
    verdict = _compare_science(source, revision, proposal.id if proposal else "")
    if (verdict["status"] == "PASS" and not checks and _reordered_statements(old_text, new_text)
            and Counter(old.math) == Counter(new.math)):
        return report(directives, proposal=proposal)
    projected_old, projected_new, plot_checks = plot_changes(old_text, new_text)
    a, b = (normalize(percentage_changes(_prose(t))) for t in (projected_old, projected_new))
    if _DOCUMENT_NUMBER.findall(a) != _DOCUMENT_NUMBER.findall(b):
        checks.append(finding("numbered_reference_change", "WARN", "Check the numbered cross-reference."))
    a, b = (_DOCUMENT_NUMBER.sub(" ", t) for t in (a, b))
    metric_pattern = _metric_pattern(linked)
    previous, current = _comparisons(a), _comparisons(b)
    preserved_comparison = previous and previous == current
    # An equivalent inverse comparison changes its grammatical subject. Mask
    # only these operands so unrelated measurements still get binding checks.
    def measurements(text):
        if preserved_comparison:
            text = _COMPARISON.sub(r" \g<delta> ", text)
        return _PERCENT.sub("%", _measurements(text))

    left, right = measurements(a), measurements(b)
    old_data, new_data = (_metric_data(t, metric_pattern) for t in (left, right))
    if old_data[1] != new_data[1] and _MEASURE.search(left) and _MEASURE.search(right):
        canonical = [_si_values(t) for t in (left, right)]
        converted = [_metric_data(t, metric_pattern) for t in canonical]
        if (converted[0][1] & converted[1][1]).total() > (old_data[1] & new_data[1]).total():
            old_data, new_data = converted
            left, right = canonical
    old_values, old_units, old_den, old_pairs, old_metrics = old_data
    values, units, denominators, pairs, metrics = new_data
    old_signatures, new_signatures = ([_math_signature(normalize(f)) for f in s.math] for s in (old, new))
    old_math, new_math = Counter(old_signatures), Counter(new_signatures)
    for text, syntax, formulas in ((old_text, old, old_math), (new_text, new, new_math)):
        spans = iter(syntax.math_spans)
        span = next(spans, None)
        for m in _NUMBER_POWER.finditer(text):
            while span and m.start() >= span[1]:
                span = next(spans, None)
            if not span or m.start() < span[0]:
                formulas[_math_signature(m[0])] += 1
    if not old_math and not new_math and all(_BARE_FORMULA.fullmatch(t.strip()) for t in (a, b)):
        old_math, new_math = (Counter([_math_signature(t)]) for t in (a, b))
    counts, new_counts = Counter(old_values), Counter(values)
    retained, dropped = counts & new_counts, counts - new_counts
    lost_bindings = _lost_bindings(old_metrics, metrics, dropped)
    illustrative = (illustrative and counts <= new_counts and old_math <= new_math
                    and old_units <= units and old_den <= denominators and old_pairs <= pairs
                    and not lost_bindings)
    if counts != new_counts:
        if new_counts < counts:
            narrow("number_removed", "A numerical result was omitted. Check that the claim still has support.")
        elif not illustrative:
            risk("number_drift", "A numerical result was added or changed. Verify it against the evidence.")
    if retained:
        if _retained_roles_changed(old_units, units, retained):
            risk("unit_drift", "A value is associated with a different unit.")
        lost_pairs, gained_pairs = old_pairs - pairs, pairs - old_pairs
        if (_retained_roles_changed(old_den, denominators, retained)
                or any(op == "ratio" and start in retained for op, start, _ in lost_pairs)):
            risk("denominator_drift", "A rate or normalization denominator changed.")
        if (any(x in retained and y in retained for _, x, y in lost_pairs)
                or any(x in retained and y in retained for _, x, y in gained_pairs)
                or _change_role_reversed(left, right)):
            risk("metric_relation_drift", "The endpoints or roles in a numerical comparison changed.")
        elif (new_counts <= counts and not _is_subsequence(values, old_values)
              and not (pairs and pairs == old_pairs or metrics and not lost_bindings
                       and sum(c.total() for c in metrics.values()) == len(values))):
            risk("metric_relation_drift", "The numerical order changed without preserved measurement roles.")
        if lost_bindings:
            risk("metric_binding_drift", "A metric or subject now carries a different value.")

    if not b.strip() and _NEGATION.search(a):
        risk("negation_drift", "The edit removes a negative result.")
    if a.strip() and b.strip():
        core, added = _scope_change(a, b)
        if previous and current and previous != current:
            risk("comparison_binding_drift", "The operands or roles in a comparison changed.")
        prev_dir, cur_dir = (_directions(_COMPARISON.sub(" ", t) if preserved_comparison else t)
                             for t in (a, core))
        if prev_dir and cur_dir and prev_dir != cur_dir and (
                set(prev_dir) != set(cur_dir) or len(prev_dir) == len(cur_dir) and old_values == values):
            risk("direction_drift", "Check the direction of the comparison or performance change.")
        extra_without = len(_WITHOUT.findall(core)) - len(_WITHOUT.findall(a))
        qualified = extra_without > 0 and _added_without(a, core)
        if qualified:
            core = _WITHOUT.sub("", core, count=extra_without)
        if (_predicate_reversal(a, b) or (extra_without > 0 and not qualified)
                or len(_NEGATION.findall(a)) != len(_NEGATION.findall(core))
                or _NEGATION.search(a) and _polarity_flips(a, core, _NEGATION)):
            risk("negation_drift", "The polarity of a statement changed.")
        elif added or qualified:
            narrow("negation_added_scope", "Review the added limitation on what the result establishes.")
        bounds = [Counter(_BOUNDS.findall(t.casefold())) for t in (a, b)]
        added, removed = bounds[1] - bounds[0], bounds[0] - bounds[1]
        if added and removed:
            risk("bound_drift", "A boundedness assumption was reversed.")
        if _ASSOCIATION.search(a) and _CAUSE.search(b) and (
                not _CAUSE.search(a) or
                (Counter(_ASSOCIATION_LINK.findall(a)) - Counter(_ASSOCIATION_LINK.findall(b)))
                & (_causal_roles(b) - _causal_roles(a))):
            risk("causality_drift", "An association was rewritten as a causal claim.")
        elif _CAUSE.search(a) and _ASSOCIATION.search(b) and not _CAUSE.search(b):
            narrow("causality_narrowed", "The edit limits a causal assertion to an association.")
        elif _CAUSE.search(a) and _CAUSE.search(b):
            causes, effects = _causal_roles(a), _causal_roles(b)
            gained = effects - causes
            if any((y, x) in gained for x, y in causes - effects):
                risk("causality_drift", "The edit reverses the cause and effect.")
        if _split_roles(a) - _split_roles(b):
            risk("metric_qualifier_drift", "The data split or distribution of a result changed or was omitted.")
        growth = [Counter((m[1], m[2]) for m in _GROWTH.finditer(t.casefold())) for t in (a, b)]
        if growth[0] - growth[1] and growth[1] - growth[0]:
            risk("complexity_drift", "The growth rate or the direction of a complexity bound changed.")
        conditions = [_conditions(t) for t in (a, b)]
        lost = conditions[0] - conditions[1]
        gained = conditions[1] - conditions[0]
        if (conditions[0].total() > conditions[1].total() or _logical_swap(a, b)
                or lost.keys() & {"only if", "iff", "unless", "仅当", "除非", "and", "or"}
                or ("if" in lost and gained.keys() & {"iff", "only if", "unless"})
                or "or" in gained
                or (conditions[0].total() >= 2 and _premises_swapped(a, b))
                or any(isinstance(key, tuple) for key in lost)):
            risk("condition_drift", "A condition on the result was removed or reversed.")
        elif conditions[1].total() > conditions[0].total():
            narrow("condition_narrowed", "An additional condition may narrow the claim.")
        hedges = _polarity_flips(a, b, _PROBABLE) if _PROBABLE.search(a) and _PROBABLE.search(b) else set()
        if ((_PROBABLE.search(a) and (not _PROBABLE.search(b) or hedges == {True, False})) or
                (_CERTAIN.search(b) and not _CERTAIN.search(a)) or
                (_MODAL.search(b) and not _MODAL.search(a) and not _EXPOSITION.search(a)
                 and not _EXPOSITION.search(b))):
            risk("certainty_drift", "A qualified claim may have become unconditional.")
        elif True in hedges:
            # One possible omission merits review. The interaction check still
            # blocks a set of fragments that jointly removes all qualifications.
            checks.append(finding("certainty_drift", "WARN", "A retained clause lost its qualification."))
        elif _CERTAIN.search(a) and _PROBABLE.search(b) and not _CERTAIN.search(b):
            narrow("certainty_narrowed", "The claim now expresses a possibility.")
        qa, qb = [[bool(q["all"]) for q in _QUANT.finditer(t)] for t in (a, b)]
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
            variables = [[(v[1], bool(q["all"])) for q in _QUANT.finditer(t) if (v := _DOMAIN.match(t, q.end()))]
                         for t in (a, b)]
            removed, added = Counter(variables[0]) - Counter(variables[1]), Counter(variables[1]) - Counter(variables[0])
            if (_quantifier_transfer(a, b) or any((v, not role) in added for v, role in removed)
                    or variables[0] != variables[1] and Counter(variables[0]) == Counter(variables[1])):
                risk("quantifier_binding", "The quantifiers now bind different variables.")
        compared = b
        if context_quantifier and a.strip() in b:
            # The prose may repeat an existing constraint such as j != p.
            # Ignore only exact operand/operator triples already in the display.
            prefix, original, suffix = b.partition(a.strip())
            existing = {_WHITESPACE.sub("", m[0]) for m in _SIMPLE_RELATION.finditer(a)}

            def repeated(match):
                return "" if _WHITESPACE.sub("", match[0]) in existing else match[0]

            compared = _SIMPLE_RELATION.sub(repeated, prefix) + original + _SIMPLE_RELATION.sub(repeated, suffix)
        old_ops, new_ops = (_OPERATOR.findall(text) for text in (a, compared))
        # An appended numerical example may instantiate a symbol (x = 2).
        # A reversed or removed constraint remains a substantive change.
        assignments = (illustrative and new_ops.count("=") > old_ops.count("=")
                       and [op for op in old_ops if op != "="] == [op for op in new_ops if op != "="]
                       and (not old_ops or a.strip() in compared))
        # Written count bounds bypass the digit tokenizer. Preserve all
        # occurrences so a first unchanged bound cannot mask a later edit.
        old_bounds, new_bounds = (Counter(" ".join(m[0].casefold().split()) for m in _WORD_BOUND.finditer(t))
                                  for t in (a, compared))
        if ((old_ops != new_ops and not assignments) or old_bounds - new_bounds
                or (not illustrative and new_bounds - old_bounds)):
            risk("operator_drift", "A comparison operator or inequality boundary changed.")
        else:
            if _INEQUALITIES.findall(a) != _INEQUALITIES.findall(compared):
                risk("operator_drift", "The operands of an inequality changed.")

    if old_math != new_math:
        if new_math < old_math:
            narrow("math_removed", "A formula was removed. Verify its remaining uses.")
        elif old_math - new_math:
            risk("math_symbol_drift", "A mathematical expression, symbol or operator changed.")
        elif not illustrative:
            checks.append(finding("math_added", "WARN", "Verify the new mathematical expression in context."))
    if (old_signatures and new_signatures and _FORMULA_PREDICATE.search(old_text)
            and _FORMULA_PREDICATE.search(new_text)):
        previous = _formula_bindings(old_text, old, old_signatures)
        current = _formula_bindings(new_text, new, new_signatures)
        lost, gained = previous - current, current - previous
        if any((formula, not polarity) in gained for formula, polarity in lost):
            risk("math_symbol_drift", "A formula is now attached to the opposite predicate.")
    for check in checks:
        prior = _evidence(check.code, a, before if check.code == "latex_comment_drift" else old_text,
                          old, old_math, old_data)
        current = _evidence(check.code, b, after if check.code == "latex_comment_drift" else new_text,
                            new, new_math, new_data)
        check.details.update(
            summary_zh=_SUMMARIES.get(check.code, "改稿新增语法问题，请核对原文和改稿。"),
            before_tokens=_focus(prior, current), after_tokens=_focus(current, prior),
        )
    existing = {check.code for check in checks}
    checks.extend(c for c in semantic_changes(old_text, new_text) if c.code not in existing)
    if (verdict["status"] == "PASS" and existing & _MATH_NOTATION_CHECKS
            and compare_math(strip_wrappers(source), strip_wrappers(revision)) == "PRESERVED"):
        # Only mathematical notation diagnostics can be discharged by a
        # recognized equivalence. Keep measurements, links and syntax intact.
        checks = [c for c in checks if c.code not in _MATH_NOTATION_CHECKS]
        narrowed.difference_update(_MATH_NOTATION_CHECKS)
    elif check := _edit_finding(verdict, source, revision, checks, corrected=corrected):
        checks.append(check)
    checks.extend(plot_checks)
    checks.extend(directives)
    change_class = "EVIDENCE_CORRECTED" if corrected else "NARROWED" if narrowed else "EQUIVALENT"
    return report(checks, change_class, proposal)
