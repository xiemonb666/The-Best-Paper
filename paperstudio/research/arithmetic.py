"""Deterministic, local arithmetic checks shared by offline and live research.

The grammar accepts explicit numeric equalities and simple binary expressions.
Absent operands and ambiguous comparisons are left unchecked. No manuscript text
is evaluated as code, and no rounded float is used for a decision.
"""

from __future__ import annotations

import operator
import re
from fractions import Fraction

_LIST_MARKER = re.compile(r"^[ \t]*(?:[-*+]|[0-9]{1,9}[.)])[ \t]+", re.MULTILINE)
_DECIMAL = r"(?:\d+(?:\.\d+)?|\.\d+)"
_NUMBER = rf"[+-]?{_DECIMAL}(?:\s*/\s*[+-]?\d+)?"
_SYMBOL = r"[A-Za-z]\w*"
_OPERAND = rf"(?:{_SYMBOL}|{_NUMBER})"
_EQUALITY = re.compile(
    rf"(?<![\w./])(?P<a>{_OPERAND})(?:\s*(?P<op>[-+*/])\s*(?P<b>{_OPERAND}))?"
    rf"\s*=\s*(?P<result>{_NUMBER})(?![\w%]|\.\d|\s*[-+*/^=%])"
)
_OPERATIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
_RATIO = re.compile(rf"(?<![\w.])(?P<value>{_DECIMAL})\s*[x×](?!\w)", re.I)
_PERCENT = re.compile(rf"(?<![\w.])(?P<value>[+-]?{_DECIMAL})\s*(?:%|percent\b)", re.I)
_TIME = r"(?:time|run[- ]?time|latency|duration|wall[- ]?clock(?: time)?)"
_DROP = r"(?:reduc(?:e[sd]?|tion)|decreas(?:e[sd]?)|saving[s]?|saved?|cut[s]?|less|lower|shorter|drop[s]?)"
_REDUCTION = re.compile(
    rf"\b(?:{_TIME}(?:\s+(?:is|was|by|of|a|in|has|been))*\s+{_DROP}|"
    rf"{_DROP}(?:\s+(?:in|the|of|execution|elapsed|total|inference|running|training|wall[- ]?clock))*\s+{_TIME})\b",
    re.I,
)
_GAIN = re.compile(
    r"\b(?:(?:throughput|speed|rate)\s+(?:gain|increase[ds]?|improvement)|faster|"
    r"(?:higher|greater|increased?|increases|improved?)\s+(?:throughput|speed|rate))\b", re.I,
)


def strip_markdown_list_markers(text: str) -> str:
    """Treat list items as separate paragraphs, preserving signs attached to numbers."""
    # An adjacent item can start with a sign or contain a competing speedup.
    return _LIST_MARKER.sub(lambda marker: "\n" if marker.start() else "", text)


def _normalize(text: str) -> str:
    text = re.sub(r"\\(?:d|t)?frac\s*\{\s*([+-]?\d+)\s*\}\s*\{\s*(\d+)\s*\}", r"\1/\2", text)
    text = re.sub(r"\\(?:,|;|!|quad\b|qquad\b|[()\[\]])|\$", " ", text)
    text = re.sub(r"\\(?:times\b|text\{[x×]\})", "×", text)
    text = text.replace(r"\%", "%").replace("−", "-").replace("–", "-").replace("~", " ")
    return re.sub(r"\bi\.e\.", "that is", text, flags=re.I)


def _record(kind: str, expression: str, expected: str, observed: str, ok: bool, rationale: str) -> dict[str, str]:
    return {
        "kind": kind,
        "code": "ARITHMETIC_CONSISTENT" if ok else "ARITHMETIC_CONTRADICTION",
        "expression": expression.strip(),
        "expected": expected,
        "observed": observed,
        "rationale": rationale,
    }


def _equations(text: str) -> list[dict[str, str]]:
    checks = []
    values: dict[str, Fraction] = {}
    for match in _EQUALITY.finditer(text):
        # Do not verify just the suffix of a longer, unsupported expression.
        pos = match.start() - 1
        while pos >= 0 and text[pos].isspace():
            pos -= 1
        if pos >= 0 and text[pos] in "+-/*^":
            continue
        a, op, b, result = match.groups()
        try:
            observed = Fraction(re.sub(r"\s+", "", result))
            if not op and a.isidentifier():
                values[a] = observed
                continue
            left = values[a] if a.isidentifier() else Fraction(re.sub(r"\s+", "", a))
            expected = left
            if op:
                right = values[b] if b.isidentifier() else Fraction(re.sub(r"\s+", "", b))
                expected = _OPERATIONS[op](left, right)
            checks.append(_record(
                "rational_equality", match[0], str(expected), result, expected == observed,
                f"Exact substitution gives {expected}. The stated result is {observed}.",
            ))
        except ZeroDivisionError:
            if not op:
                values.pop(a, None)
            checks.append(_record(
                "rational_equality", match[0], "undefined", result, False, "Division by zero is undefined.",
            ))
        except (KeyError, ValueError):
            # Unresolved variables or numbers outside the runtime's safe conversion range.
            continue
    return checks


def _display_percent(value: Fraction, digits: int) -> str:
    """Round half away from zero, in percentage points, using integer arithmetic."""
    scale = 10**digits
    scaled = abs(value) * scale
    whole = (2 * scaled.numerator + scaled.denominator) // (2 * scaled.denominator)
    sign = "-" if value < 0 else ""
    return f"{sign}{whole // scale}.{whole % scale:0{digits}d}%"


def _comparisons(text: str):
    """Yield locally associated pairs. Never match across competing speedups."""
    for clause in re.split(
        r"(?<=[.?!])\s+(?!(?:this|that|thus|hence|equivalently|therefore)\b)|"
        r";\s*(?=(?:on|under|in|with|for)\b)|\b(?:whereas|while|but)\b", text, flags=re.I,
    ):
        ratios = list(_RATIO.finditer(clause))
        percentages = list(_PERCENT.finditer(clause))
        if len(ratios) != 1 or not percentages:
            continue
        if len(percentages) == 1:
            yield clause, ratios[0], percentages[0]
            continue
        # A ratio may be restated as both a rate gain and a time saving.
        for part in re.split(r"[;,()]|\band\b", clause, flags=re.I):
            local = list(_PERCENT.finditer(part))
            if len(local) == 1:
                yield clause, ratios[0], local[0]


def _percentages(text: str) -> list[dict[str, str]]:
    checks = []
    for clause, ratio, pct in _comparisons(text):
        context = pct.string[:pct.start()] + " " + pct.string[pct.end():]
        if re.search(r"\b(?:not|incorrect(?:ly)?|mistaken(?:ly)?|wrong(?:ly)?|false)\b", context, re.I):
            continue
        if _REDUCTION.search(context):
            kind = "time_reduction"
        elif _GAIN.search(context):
            kind = "rate_increase"
        else:
            continue
        try:
            speed = Fraction(ratio["value"])
            observed = Fraction(pct["value"])
            if speed <= 0:
                checks.append(_record(kind, clause, "undefined", pct[0], False, "Speedup must be positive."))
                continue
            if kind == "time_reduction":
                expected = 100 * (1 - 1 / speed)
                formula = f"100 × (1 − 1/{ratio['value']})"
            else:
                expected = 100 * (speed - 1)
                formula = f"100 × ({speed} − 1)"
            digits = len(pct["value"].partition(".")[2])
            rounded = _display_percent(expected, max(2, digits))
            # Compare directly against half a unit in the last reported place.
            ok = abs(expected - observed) <= Fraction(1, 2 * 10**digits)
            checks.append(_record(
                kind, clause, rounded, pct[0], ok,
                f"{formula} = {expected} percentage points (approximately {rounded}).",
            ))
        except ValueError:
            continue
    return checks


def check_arithmetic(text: str) -> list[dict[str, str]]:
    """Check each paragraph independently so local symbol definitions cannot leak."""
    checks = []
    for paragraph in re.split(r"\n\s*\n", _normalize(strip_markdown_list_markers(text))):
        checks.extend(_equations(paragraph))
        checks.extend(_percentages(paragraph))
    return checks
