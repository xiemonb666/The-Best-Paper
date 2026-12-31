"""Bind explicit plot scales and percentage deltas to their local observations."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction

from paperstudio.models import ValidationCheck

from ._checks import finding


_VALUE = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?"
_UNITS = {"ms": -3, "millisecond": -3, "milliseconds": -3, "s": 0, "second": 0, "seconds": 0,
          "us": -6, "μs": -6, "µs": -6, "ns": -9}
_UNIT = re.compile(r"\b(" + "|".join(_UNITS) + r")\b")
_AXIS = re.compile(r"\\begin\s*\{axis\}.*?\\end\s*\{axis\}", re.S)
_LABEL = re.compile(r"\b([xy])label\s*=\s*(\{(?:[^{}]|\{[^{}]*\})*\}|[^,\n\]]+)")
_COORDINATES = re.compile(r"\bcoordinates\s*\{([^{}]*)\}", re.S)
_POINT = re.compile(rf"\(\s*({_VALUE})\s*,\s*({_VALUE})\s*\)")
_TICKS = re.compile(rf"\b([xy])(?:min|max|tick)\s*=\s*(\{{[\d., eE+\-]+\}}|{_VALUE})")
_PLAIN = re.compile(
    r"\b(?P<name>(?i:latency|delay|duration|runtime|(?:response |elapsed )?time|[xy][ -]?axis))"
    r"\s*(?:(?i:axis|label|ticks?|values?)\s*)?(?:[=:]\s*)?(?:[\[(]|\bin\b|/)\s*"
    r"(?P<unit>" + "|".join(_UNITS) + r")\b\s*[\])]?"
    r"(?:(?:\s*[:,=|.]\s*|\s+)(?:(?i:ticks?|values?)\s*(?:[:,=]|at|are)?\s*)?"
    rf"(?P<values>\[?{_VALUE}(?:(?:[ \t]*(?:,|;|\||\band\b|\bto\b)[ \t]*|[ \t]+){_VALUE})*\]?))?"
)


@dataclass
class _Scale:
    axis: str
    unit: str
    seconds: list[Decimal] = field(default_factory=list)

    def convert(self, match: re.Match) -> str:
        try:
            sign, digits, exponent = Decimal(match[0]).as_tuple()
            value = Decimal((sign, digits, exponent + _UNITS[self.unit]))
        except (InvalidOperation, OverflowError):
            return match[0]
        self.seconds.append(value)
        return f"{value} s"


def _plot(text: str) -> tuple[str, list[_Scale]]:
    scales = []

    def pgfplot(match):
        raw = match[0]
        axes = {}
        for label in _LABEL.finditer(raw):
            if unit := _UNIT.search(label[2]):
                axes[label[1]] = _Scale(label[1], unit[1])
        scales.extend(axes.values())
        if not axes:
            return raw

        def ticks(setting):
            scale = axes.get(setting[1])
            return re.sub(_VALUE, scale.convert, setting[0]) if scale else setting[0]

        def point(pair):
            coordinates = [re.sub(_VALUE, axes[key].convert, value) if key in axes else value
                           for key, value in zip("xy", pair.groups())]
            return "(" + ", ".join(coordinates) + ")"

        raw = _TICKS.sub(ticks, raw)
        return _COORDINATES.sub(lambda m: _POINT.sub(point, m[0]), raw)

    def plain(match):
        scale = _Scale(match["name"].casefold(), match["unit"])
        scales.append(scale)
        if not match["values"]:
            return match[0]
        prefix = match[0][:match.start("values") - match.start()]
        return prefix + re.sub(_VALUE, scale.convert, match["values"])

    # Project only bare observations in the named axis. A caption's separate
    # numerical claims must never inherit a factor from a PGFPlots option.
    parts, end = [], 0
    for match in _AXIS.finditer(text):
        parts.extend((_PLAIN.sub(plain, text[end:match.start()]), pgfplot(match)))
        end = match.end()
    parts.append(_PLAIN.sub(plain, text[end:]))
    return "".join(parts), scales


_BASIS = re.compile(r"(?<=\d)\s*(?:percentage[- ]points?|percent[- ]points?|pp|%\s+absolute)\b", re.I)
_DECIMAL = r"(?:\d{1,30}(?:\.\d{1,30})?|\.\d{1,30})"
_ENDPOINTS = re.compile(rf"(?<![\d.+\-])({_DECIMAL})\s*%\s*(?:to|→|->)\s*({_DECIMAL})\s*%", re.I)
_DELTA = re.compile(rf"(?<![\d.])([+\-]?{_DECIMAL})\s*(%|pp\b)", re.I)


def percentage_changes(text: str) -> str:
    """Normalize a relative delta only with a unique, nonzero baseline in the same sentence."""
    text = _BASIS.sub(" pp", text)
    if "%" not in text:
        return text

    def normalize(sentence):
        endpoints = list(_ENDPOINTS.finditer(sentence))
        if len(endpoints) != 1:
            return sentence
        pair = endpoints[0]
        first, last = map(Fraction, pair.groups())
        if not first or first > 100 or last > 100:
            return sentence
        delta = last - first

        def convert(match):
            if pair.start() <= match.start() < pair.end():
                return match[0]
            value, basis = match.groups()
            if basis == "%":
                prefix = sentence[max(0, match.start()-36):match.start()]
                suffix = sentence[match.end():match.end()+32]
                if not (re.search(r"\brelative(?:\s+\w+){0,3}\s*$", prefix, re.I)
                        or re.match(r"\s*(?:relative\b|in relative terms\b)", suffix, re.I)):
                    return match[0]
            expected = delta if value.startswith(("-", "+")) else abs(delta)
            if Fraction(value) != (expected * 100 / first if basis == "%" else expected):
                return match[0]
            # Keep a single measurement token and leave the endpoints visible.
            with localcontext() as context:
                context.prec = 64
                return f"{Decimal(delta.numerator) / delta.denominator} pp"

        return _DELTA.sub(convert, sentence)

    return "".join(normalize(part) for part in re.split(r"((?<=\.)\s+|\n\s*\n|[!?。])", text))


def percentage_basis_checks(before: str, after: str) -> list[ValidationCheck]:
    """Check conversions in the assembled document as well as individual edits."""
    def readings(text):
        readings = percentage_changes(text.replace(r"\%", "%"))
        return [m[0] for m in _DELTA.finditer(readings)]

    old, new = readings(before), readings(after)
    points = sum(x.endswith("pp") for x in new) - sum(x.endswith("pp") for x in old)
    percent = sum(x.endswith("%") for x in new) - sum(x.endswith("%") for x in old)
    if points * percent >= 0:
        return []
    return [finding(
        "percentage_basis_drift", "BLOCK",
        "An absolute point change and a relative percentage require the same verified baseline and endpoints.",
        details={"before_tokens": old[-8:], "after_tokens": new[-8:],
                 "summary_zh": "百分点与相对百分比的转换缺少一致的基线和终值。"},
    )]


def plot_changes(before: str, after: str) -> tuple[str, str, list[ValidationCheck]]:
    """Return projected observations plus evidence for unverified scale changes."""
    left, old = _plot(before)
    right, new = _plot(after)
    checks = []
    for source, edited in zip(old, new):
        if (_UNITS[source.unit] == _UNITS[edited.unit]
                or source.axis == edited.axis and source.seconds and source.seconds == edited.seconds):
            continue
        checks.append(finding(
            "plot_unit_drift", "BLOCK",
            "A plot scale changed without a matching conversion of its observations.",
            details={"axis": source.axis, "summary_zh": "图轴单位已改变，缺少对应的数据换算。",
                     "before_tokens": [source.unit, *map(str, source.seconds[:7])],
                     "after_tokens": [edited.unit, *map(str, edited.seconds[:7])]},
        ))
    return left, right, checks
