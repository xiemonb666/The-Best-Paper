"""Execute complete statements. All spans are half-open character intervals
in the supplied body, except AST spans, local to the recorded expression.
"""

from __future__ import annotations

from fractions import Fraction
from itertools import product
from math import comb
import re


class ParseError(ValueError):
    """A failed proof of coverage, with the offending source interval."""

    def __init__(self, reason: str, start: int, end: int | None = None):
        super().__init__(reason)
        self.reason, self.start, self.end = reason, start, end


def failure(text, start, stop, error, *, offset=0):
    left = max(start, min(stop, offset + error.start))
    right = stop if error.end is None else min(stop, offset + error.end)
    return dict(status="EXTRACTION_FAILED", reason=error.reason, abstention_reason=error.reason,
                source_span=[start, stop], consumed_span=[start, left], ast=None, execution_trace=[],
                unparsed_residual=text[left:right], unparsed_span=[left, right])


def _complete(start, stop, expression, ast):
    return dict(status="MEASURED", source_span=[start, stop], consumed_span=[start, stop],
                expression=expression, ast=ast, execution_trace=[],
                unparsed_residual="", unparsed_span=None)


_TRIAL = re.compile(
    r"(?:(?:toss|flip|throw|consider)\s+)?(?P<n>[\w-]+(?:\s+\w+)?)\s+"
    r"independent\s+fair\s+coins?\b", re.I,
)
_ACCEPT = re.compile(r"\baccept\b", re.I)
_INTRO = re.compile(r"accept\s+(if\s+and\s+only\s+if|only\s+if|iff|if|when)\b\s*", re.I)
_END = re.compile(r"(?<!\d)\.|\.(?!\d)|[!?]")
_EVENT_WORDS = re.compile(
    r"\b(?:accept|reject|toss|flip|heads?|tails?|unless|except|only\s+if|otherwise|"
    r"provided|conditional(?:ly)?|coins?\s+(?:are|is|must)|biased|unfair|dependent|"
    r"reroll|retoss|redo|override|reverse|invert|decision|veto|discard)\b", re.I,
)
_OBJECTIVE = re.compile(
    r"\b(?:squar(?:e|ed)|absolute)\s+(?:the\s+)?(?:distance|difference|error)s?\b"
    r"|\b(?:mean|average|sum)\s*(?:\(|of\s+(?:the\s+)?(?:ratios?|absolute|squared|"
    r"(?:inputs?|labels?|targets?)\s*-\s*to\s*-))"
    r"|\bratio\s+of\s+(?:the\s+)?(?:means?|averages?|sums?)\b|\bloss\s*(?:=|is\b)", re.I,
)
_TRANSFORM = re.compile(
    r"\b(?:then|instead|multiply|double|twice|halve|half|scale|subtract|divide|normalize|"
    r"square|cube|exponentiate|negate|replace|round|rescale|add|ignore|exclude|"
    r"except|unless|average|mean|sum|objective|penalty|weights?)\b", re.I,
)


def _sentences(text):
    start = 0
    for end in _END.finditer(text):
        if text[start:end.end()].strip():
            yield start, end.end()
        start = end.end()
        while start < len(text) and text[start].isspace():
            start += 1
    if text[start:].strip():
        yield start, len(text.rstrip())


def _positions(node):
    if node["op"] == "position":
        yield node["index"]
    for child in node.get("args", ()):
        yield from _positions(child)


def _execute_event(ast, n, length):
    """Collapse interchangeable coins with their exact binomial multiplicity."""
    from .boolean import evaluate_event

    positions = sorted(set(_positions(ast)))
    free = [i for i in range(n) if i not in positions]
    if (len(free) + 1) * 2 ** len(positions) > 65536:
        raise ParseError("event exceeds exact enumeration budget", 0, length)
    trace, terms = [], []
    for bits in product((0, 1), repeat=len(positions)):
        sample = [0] * n
        for i, bit in zip(positions, bits):
            sample[i] = bit
        for heads in range(len(free) + 1):
            if heads:
                sample[free[heads - 1]] = 1
            count = comb(len(free), heads)
            accepted = evaluate_event(ast, tuple(sample))
            trace.append(dict(fixed_bits=list(bits), free_heads=heads, multiplicity=count,
                              accepted=accepted))
            if accepted:
                terms.append(count)
    return dict(trials=n, threshold=ast.get("k"), terms=terms, sample_space=2**n,
                fixed_positions=positions, execution_trace=trace,
                rule=ast.get("comparator", ast["op"]))


def read_rule(body: str, *, document: bool = False) -> dict:
    """Bind a trial to one decision. Never guess the converse of a necessary condition."""
    from .boolean import parse_event, parse_number

    trials = list(_TRIAL.finditer(body))
    commands = list(_ACCEPT.finditer(body))
    if len(trials) != 1 or len(commands) != 1:
        extra = trials[1:] + commands[1:]
        pos = min(m.start() for m in extra) if extra else 0
        return failure(body, 0, len(body), ParseError("missing or competing trial or decision", pos))
    trial, command = trials[0], commands[0]
    sentences = list(_sentences(body))
    start = next(a for a, b in sentences if a <= trial.start() < b)
    stop = next(b for a, b in sentences if a <= command.start() < b)
    if command.start() < trial.end():
        return failure(body, 0, len(body), ParseError("trial must precede decision", 0))
    if body[start:trial.start()].strip():
        return failure(body, start, stop, ParseError("qualified or negated trial", start, trial.start()))
    sep = body[trial.end():command.start()]
    if not re.fullmatch(r"\s*(?:[.;,:]\s*)?(?:and\s+)?", sep, re.I):
        return failure(body, start, stop, ParseError("unparsed trial qualifier", trial.end(), command.start()))
    intro = _INTRO.match(body, command.start())
    if not intro or re.fullmatch(r"only\s+if", intro[1], re.I):
        return failure(body, start, stop, ParseError(
            "acceptance requires a sufficient decision rule", command.start(), stop))
    for a, b in sentences:
        if a >= stop or b <= start:
            clause = body[a:b]
            qualifier = re.match(r"(?:and|or|but|then|if|when|only|except|otherwise|subject to)\b", clause, re.I)
            adjustment = _TRANSFORM.search(clause) and re.search(r"\b(?:probability|acceptance)\b", clause, re.I)
            if not document or _EVENT_WORDS.search(clause) or adjustment or (
                qualifier and not re.search(r"\b(?:inputs?|targets?|labels?|loss)\b", clause, re.I)
            ):
                return failure(body, min(start, a), max(stop, b),
                               ParseError("unbound condition outside decision", a, b))
    try:
        n = parse_number(trial["n"])
        if not 1 <= n <= 1024:
            raise ParseError("unsupported number of trials", 0, len(trial["n"]))
    except ParseError as exc:
        return failure(body, start, stop, exc, offset=trial.start("n"))
    left = intro.end()
    right = stop - int(body[stop - 1] in ".!")
    expression = body[left:right]
    try:
        ast = parse_event(expression, n)
        # In "accept iff A unless B" the exception can suspend the
        # biconditional itself, leaving acceptance on B unspecified. A
        # grouped event, or an imperative "accept when A unless B", has
        # explicit scope in this controlled language.
        if not ast.get("grouped"):
            if ast["op"] in {"only if", "iff"}:
                raise ParseError("unscoped nested if condition", ast["args"][0]["span"][1], len(expression))
            if ast["op"] in {"unless", "except when"} and intro[1].lower() not in {"when", "if"}:
                raise ParseError("ambiguous exception to biconditional", ast["args"][0]["span"][1],
                                 len(expression))
        result = _execute_event(ast, n, len(expression))
    except ParseError as exc:
        return failure(body, start, stop, exc, offset=left)
    receipt = _complete(start, stop, expression, ast)
    receipt.update(trial=trial[0], condition=body[command.start():right], expression_span=[left, right],
                   connective=intro[1], **result)
    if not result["terms"]:
        receipt.update(failure(body, start, stop, ParseError("contradictory acceptance condition", left, right)))
        receipt.update(ast=ast, execution_trace=result["execution_trace"])
        receipt.pop("rule")
    else:
        receipt["probability"] = str(Fraction(sum(result["terms"]), result["sample_space"]))
    return receipt


def read_objective(body: str, *, document: bool = False, columns=("input", "label")):
    """Return the executable objective and a JSON-safe coverage receipt."""
    from .objectives import parse_objective

    start, stop = 0, len(body)
    if document:
        anchor = _OBJECTIVE.search(body)
        if not anchor:
            return None, failure(body, 0, len(body), ParseError("missing objective definition", 0))
        sentences = list(_sentences(body))
        start = next(a for a, b in sentences if a <= anchor.start() < b)
        stop = next((a for a, b in sentences if a > start and
                     (_TRIAL.search(body[a:b]) or _ACCEPT.search(body[a:b]))), len(body))
        stop = len(body[:stop].rstrip())
        for a, b in sentences:
            if a >= stop or b <= start:
                clause = body[a:b]
                if _ACCEPT.search(clause) or _TRIAL.search(clause):
                    continue
                if _OBJECTIVE.search(clause) or _TRANSFORM.search(clause):
                    return None, failure(body, min(start, a), max(b, stop),
                                         ParseError("disjoint objective instruction", a, b))
    expression = body[start:stop]
    try:
        obj = parse_objective(expression, columns=columns)
    except ParseError as exc:
        # The syntax diagnostic can point to a single token. Everything after
        # it is unconsumed too, even when a later word is a known operation.
        bad = failure(body, start, stop, exc, offset=start)
        bad["error_span"] = bad["unparsed_span"]
        bad["unparsed_span"] = [bad["error_span"][0], stop]
        bad["unparsed_residual"] = body[slice(*bad["unparsed_span"])]
        return None, bad
    return obj, _complete(start, stop, expression, obj.as_dict())


def detached_instruction(objects, *, objective=False):
    """Find qualifiers separated from the body by layout, e.g. a figure caption."""
    for obj in objects:
        if obj.metadata.get("data_only") or obj.metadata.get("inference_frozen"):
            continue
        if obj.role == "body" and not obj.metadata.get("in_references"):
            continue
        if obj.role in {"page_number", "line_number", "duplicate_layer"}:
            continue
        text = obj.raw_text
        if objective:
            relevant = _OBJECTIVE.search(text) or _TRANSFORM.search(text)
        else:
            relevant = _EVENT_WORDS.search(text) or re.search(
                r"\b(?:acceptance|probability)\b.{0,80}\b(?:if|when|only|requires?)\b", text, re.I | re.S
            )
        if relevant:
            error = ParseError("unbound instruction outside body", 0, len(text))
            return dict(failure(text, 0, len(text), error), object_id=obj.object_id,
                        page=obj.page, source="object.raw_text")
    return None
