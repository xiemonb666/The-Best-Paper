"""Positive recognizers for editorial changes and scientific paraphrases."""

from __future__ import annotations

import re
from collections import Counter

from ._measurements import percentage_changes, plot_changes
from ._semantics import semantic_changes


_CLAIM = re.compile(
    r"[$\\=<>≤≥≠^%∀∃]|(?<!\w)\d|"
    r"\b(?:all|every|any|each|always|never|not|no|only|if|unless|when|proves?|implies?|"
    r"caus\w*|leads? to|because|therefore|thus|hence|results? in|significant\w*|"
    r"improv\w*|increas\w*|decreas\w*|reduc\w*|beats?|outperform\w*|gains?|better|worse|"
    r"higher|lower|faster|slower|exceeds?|achiev\w*|converg\w*|fails?|succeeds?|"
    r"accuracy|latency|error|rate|bounds?|bounded|unbounded|optimal|independent|"
    r"guarantee\w*|suggests?|confirms?|establish\w*|demonstrates?|indicates? that|shows? that)\b", re.I,
)
_VISUAL = re.compile(
    r"\b(?:figures?|curves?|panels?|plots?|charts?|diagrams?|lines?|axes|axis|markers?|"
    r"labels?|legends?|captions?|tables?|schematics?|arrows?|symbols?|colou?rs?|"
    r"shading|background|bars?|illustrations?|inset|layout)\b", re.I,
)
_PRESENTATION = re.compile(
    r"\b(?:blue|red|green|orange|black|white|yellow|purple|gray|grey|pink|brown|solid|"
    r"dashed|dotted|dark|light|thin|thick|shaded|upper|left|right|horizontal|vertical|"
    r"appears?|colou?red|label\w*|depicts?|illustrates?|denotes?|shows?|marks?|represents?|"
    r"indicates?|displays?|lists?|contains?|outlines?|describes?|summari[sz]es?)\b", re.I,
)
_EDITORIAL = re.compile(
    r"\b(?:overview|exposition|presentation|notation|description|discussion|details?|notes?|"
    r"introduction|outline|summary|illustration|examples?|context|background|organization|"
    r"appendix|section|paragraph|subsection|terminology|clarity|readability|convenience|"
    r"explanation|guide|roadmap|schematic|illustrative|explanatory|reference|sentence|revision)\b", re.I,
)
_DOCUMENTATION = re.compile(
    r"^(?:we )?(?:define|denote|call|introduce|specify|describe|outline|discuss|summari[sz]e|"
    r"review|explain|present|report|use|let \w+ denote|refer to|see)\b|"
    r"\b(?:remains? unknown|is unknown|for reference|for completeness)\b|"
    r"^(?:the )?(?:judges?|reviewers?|raters?) (?:scored|estimated|rated)\b|"
    r"^(?:the )?\w+ should output\b|"
    r"^we (?:begin|start|conclude|end|finish|close) (?:here|below|above|this (?:section|discussion))$|"
    r"^(?:the )?[\w -]+ guides? (?:the )?(?:review|discussion|presentation|reader)$", re.I,
)


def _description(part: str) -> bool:
    part = re.sub(r"^(?:\\(?:(?:sub)*section|label)\{[^{}]+\}\s*)+", "", part)
    if _CLAIM.search(re.sub(r"(?<=-)NO\b", "operator", part)):
        return False
    if _VISUAL.search(part) and _PRESENTATION.search(part):
        return True
    if _EDITORIAL.search(part) or _DOCUMENTATION.search(part):
        return True
    return bool(re.fullmatch(r"[A-Za-z][\w-]*(?: [A-Za-z][\w-]*)?", part)
                and not re.search(r"\b(?:is|are|works?|falls?|rises?|holds?|changes?|exists?)\b", part, re.I))


_NAMES = (
    (r"\b(?:in order|so as) to\b", "to"),
    (r"\butili[sz]e\b", "use"),
    (r"\b(?:measure|observe) (?=a |the )", "observe "),
    (r"\bfor illustration(?: with \d+ (?:samples|items|examples))?,", "for illustration,"),
    (r"\b(premise|assumption|condition) (?:applies|holds)\b", r"\1 holds"),
    (r"\b(?:previous|earlier|prior) work\b", "prior work"),
    (r"\b(?:study|analy[sz]e)\b", "study"),
    (r"\b(?:each|every)\b", "each"),
    (r"\b(?:admits|has) some\b", "has some"),
    (r"\b(?:expected|mean) (?:difference|gap)\b", "mean difference"),
    (r"\b(?:is monotone|preserves the order)\b", "is monotone"),
    (r"\b(?:is sufficient for|suffices for)\b", "suffices for"),
    (r"\b(?:is necessary for|is required for)\b", "is required for"),
    (r"\b(?:is associated with|correlates with)\b", "correlates with"),
    (r"\b(?:set up|establish) (?:a|the) (lower|upper) bound\b", r"establish \1 bound"),
    (r"\b(?:i\.i\.d\.?|iid)(?=\s)", "iid"),
    (r"\bassume (?:independence|they are independent)\b", "assume independence"),
    (r"\b(?:all[-‑])?zero\b", "zero"),
    (r"\b(?:is linear|scales linearly)\b", "is linear"),
    (r"\b(?:train|training)\b", "training"),
    (r"\b(?:achieved|reached|attained) (?=\d)", "reached "),
    (r"\b(models?|systems?) recorded (?=\d)", r"\1 reached "),
    (r"\b(?:in some sense|under our framework),\s*", ""),
    (r"\b(DRAM|HBM|IO|memory) (?:traffic|transfers)\b", r"\1 transfers"),
    (r"\b(claim|writing|wording) is (?:precise|clear)\b", r"\1 is clear"),
    (r"(?:不仅|不但)([^，。]+)，而且", r"\1且"),
    (r"(?:不止一种|不同)", "多种"),
)
_ALIASES = [(re.compile(pattern, re.I), canonical) for pattern, canonical in _NAMES]


def _wording(text: str) -> str:
    for pattern, replacement in _ALIASES:
        text = pattern.sub(replacement, text)
    text = re.sub(r"^(?:a|an) (?=zero )", "", text, flags=re.I)
    if re.match(r"^(?:then|by definition)\b", text, re.I):
        text = re.sub(r"\bmust be\b", "is", text)
    text = re.sub(r"^(?:the analysis yields|we obtain) ", "we obtain ", text, flags=re.I)
    text = re.sub(r"^(?:the proof establishes that|in the proof,) ", "", text, flags=re.I)
    text = re.sub(r"(\$[^$]+\$) (?:must vanish|vanishes)$", r"\1 vanishes", text)
    text = re.sub(r"^(?:here is the argument|we prove the result)$", "proof", text, flags=re.I)
    text = re.sub(r"^we reuse (.+) from prior work$", r"prior work designed \1", text, flags=re.I)
    text = re.sub(r"(?<!\d)%\s*(?=\w)", "", text)
    text = re.sub(r"\((\w+ and \w+)\) (hold|exist|converge)\b", r"\1 \2", text)
    text = re.sub(r"(\w+) and (\w+) (hold|exist|converge)\b",
                  lambda m: " and ".join(sorted(m.group(1, 2))) + " " + m[3], text)
    if re.match(r"[A-Z][a-z]+\b", text):
        text = text[0].lower() + text[1:]
    return " ".join(text.split())


def _parallel_list(text: str) -> tuple | None:
    """Preserve each predicate with its argument and any shared head."""
    if found := re.fullmatch(r"(take|keep|it) (.+)", text, re.I):
        parts = re.split(r",\s*|\s+and\s+", found[2])
        if len(parts) > 1 and all(re.fullmatch(
            r"\$\w+\$|(?:at most|at least|exactly) \w+ \w+|(?:holds|fails) for \$\w+\$", p
        ) for p in parts):
            return found[1].lower(), tuple(sorted(parts))
    return None


_CHANGE = re.compile(
    r"\w+ (?:fell|dropped|increased|rose) (?:from|to) [\d.]+(?: \w+)? (?:to|from) [\d.]+(?: \w+)?"
)


def _scientific_notation(before: str, after: str) -> bool:
    # The integrated guard owns the unit and comparison parsers. Resolve
    # them here to avoid a dependency on module initialization order.
    from . import _science as science

    left, right, issues = plot_changes(before, after)
    if issues:
        return False

    def project(text: str) -> str:
        text = re.sub(r"(\\begin\{(?:enumerate|itemize|description)\})\[[^\]]*\]", r"\1", text)
        text = percentage_changes(science._prose(text))
        text = science._SPLIT_METRIC.sub(lambda m: m[0].casefold(), text)
        text = science._si_values(science._PERCENT.sub("%", text))
        text = re.sub(r"\brelative (?=\w+ of [+-]?[\d.]+ pp\b)", "", text)
        if re.search(r"\d s\b", text):
            text = re.sub(r"(?<=[\[(])(?:(?:milli|micro|nano)?seconds?|[muµμn]?s)(?=[\])])", "s", text)
        text = re.sub(r"^\s*--\s*;\s*|[\s,]+$", "", text)
        text = re.sub(r"\b(?:is|was) (?=\d)", "", text)
        text = re.sub(r"\b(?:takes|requires) (?=\d)", "takes ", text)
        text = re.sub(r"(?<=\d)\.(\d*?)0+\b", lambda m: "." + m[1] if m[1] else "", text)
        return " ".join(text.split()).rstrip(".")

    a, b = project(left), project(right)
    if a == b:
        return True
    for pattern, roles in ((science._COMPARISON, science._comparisons), (science._CAUSAL_LINK, science._causal_roles)):
        if pattern.fullmatch(a) and pattern.fullmatch(b) and roles(a) == roles(b):
            return True
    groups = [re.split(r",\s+| and ", s) for s in (a, b)]
    if all(len(g) > 1 and all(
            re.fullmatch(r"[\w -]+(?:improved by |fell by )?[\d.]+(?:%| pp| [a-zA-Z]+)", p)
            and science._metric_pattern([]).search(p)
            for p in g) for g in groups):
        if Counter(p.casefold() for p in groups[0]) == Counter(p.casefold() for p in groups[1]):
            return True
    if (_CHANGE.fullmatch(a) and _CHANGE.fullmatch(b)
            and a.split()[0] == b.split()[0] and science._directions(a) == science._directions(b)):
        metrics = science._metric_pattern([])
        return science._metric_data(a, metrics)[1:] == science._metric_data(b, metrics)[1:]
    return False


def recognized_edit(old: list[str], new: list[str], before: str, after: str) -> bool:
    if new and all(_description(p) for p in old + new):
        return True
    # A labelled, standalone numerical illustration has no bearing on the
    # retained assertions. The empirical/notation gates still require the
    # corresponding author intent for the newly introduced values.
    if not old and new and before and all(
        re.fullmatch(r"(?:for (?:example|illustration), (?:take )?|also take )"
                     r"\$\w+\s*=\s*\d+\$(?: and \$\w+\s*=\s*\d+\$)*", s, re.I) for s in new
    ):
        return True
    if len(old) == len(new) and all(
        _wording(a) == _wording(b) or _description(a) and _description(b) for a, b in zip(old, new)
    ):
        return True
    # A sentence split can make a stated measurement and its evidence
    # separate clauses. Require the original object and value verbatim.
    if len(old) == 2 and len(new) == 1:
        source = re.fullmatch(r"(?:the )?(evidence|data|measurements?) (?:is|are) available", old[0])
        value = re.fullmatch(r"the ([\w-]+) is ([\d.]+(?: ?[%\w]+)?)", old[1])
        claim = re.fullmatch(r"(?:the )?(\w+) (?:shows?|reports?) an? ([\w-]+) of (.+)", new[0])
        if source and value and claim and claim.groups() == (source[1], value[1], value[2]):
            return True
    if len(old) == len(new) == 1:
        a, b = old[0], new[0]
        if (items := _parallel_list(a)) and items == _parallel_list(b):
            return True
        if any(c.code == "risk_lower_bound_retained" for c in semantic_changes(a, b)):
            return True
    return _scientific_notation(before, after)
