"""An exact, closed grammar for assignment objectives and scalar intervals.

Each instruction is an expression tree. References point only to earlier
instructions, so both the source of a value and the order of reduction are
visible in the receipt. The input is a complete definition, not a document
to search for a recognizable prefix. All spans are half-open source offsets.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import islice
import operator
import re
from typing import NoReturn

from .semantics import ParseError


_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty"
).split()
_MAX_TOKENS = 192
_NUMBER = re.compile(r"[0-9]*\.[0-9]+|[0-9]+")
_TOKEN = re.compile(rf"{_NUMBER.pattern}|<=|>=|[^\W\d](?:(?!²)\w)*|\S")
_COLUMNS = {
    "input": "input", "inputs": "input", "x": "input",
    "label": "target", "labels": "target", "target": "target", "targets": "target", "y": "target",
}
_REDUCE = {"average": "mean", "mean": "mean", "sum": "sum"}
_METRICS = {
    "square the distance": "squared_distance", "square the difference": "squared_distance",
    "square the error": "squared_distance", "square distance": "squared_distance",
    "square of the distance": "squared_distance", "squared distance": "squared_distance",
    "squared distances": "squared_distance", "squared difference": "squared_distance",
    "squared differences": "squared_distance", "squared error": "squared_distance",
    "squared errors": "squared_distance",
    "absolute distance": "absolute_distance", "absolute distances": "absolute_distance",
    "absolute difference": "absolute_distance", "absolute differences": "absolute_distance",
    "absolute error": "absolute_distance", "absolute errors": "absolute_distance",
    "absolute value of the difference": "absolute_distance",
}


class _Tokens:
    def __init__(self, text: str):
        self.text = text
        self.tokens = list(islice(_TOKEN.finditer(text), _MAX_TOKENS + 1))
        if len(self.tokens) > _MAX_TOKENS:
            raise ParseError("expression exceeds supported complexity", self.tokens[-1].start(), len(text))
        self.words = [m[0].lower().replace("−", "-") for m in self.tokens]
        self.i = 0

    @property
    def word(self) -> str:
        return self.words[self.i] if self.i < len(self.words) else ""

    @property
    def raw(self) -> str:
        return self.tokens[self.i][0] if self.word else ""

    @property
    def start(self) -> int:
        return self.tokens[self.i].start() if self.word else len(self.text)

    @property
    def end(self) -> int:
        return self.tokens[self.i - 1].end() if self.i else 0

    def fail(self, reason: str) -> NoReturn:
        raise ParseError(reason, self.start, self.tokens[self.i].end() if self.word else self.start)

    def take(self, *phrases: str) -> str | None:
        for phrase in phrases:
            parts = phrase.split()
            if self.words[self.i:self.i + len(parts)] == parts:
                self.i += len(parts)
                return phrase
        return None

    def expect(self, *phrases: str) -> str:
        result = self.take(*phrases)
        if not result:
            self.fail("expected " + " or ".join(phrases))
        return result

    def number(self, *, fraction: bool = True) -> Fraction:
        start = self.start
        sign = -1 if self.take("-", "negative") else 1
        if sign == 1:
            self.take("+", "positive")
        if self.take("one half", "half"):
            return Fraction(sign, 2)
        if self.word in _WORDS:
            value = Fraction(_WORDS.index(self.word))
        elif _NUMBER.fullmatch(self.word):
            if len(self.word) > 80:
                self.fail("numeric literal too long")
            value = Fraction(self.word)
        elif self.raw.isidentifier():
            self.fail(f"unsupported operation or unbound identifier {self.raw!r}")
        else:
            self.fail("expected a rational number")
        self.i += 1
        # Inside an arithmetic expression the term parser owns every slash,
        # so a/b/c has the same left-associative meaning at any spacing.
        if fraction and self.take("/"):
            denominator = self.number(fraction=False)
            if not denominator:
                raise ParseError("zero denominator in literal", start, self.end)
            value /= denominator
        return sign * value


@dataclass(frozen=True)
class Interval:
    lower: Fraction | None
    upper: Fraction | None
    lower_closed: bool
    upper_closed: bool
    closure_of: Interval | None = None
    variable: str | None = None

    def contains(self, value: Fraction) -> bool:
        x = Fraction(value)
        return ((self.lower is None or x > self.lower or self.lower_closed and x == self.lower)
                and (self.upper is None or x < self.upper or self.upper_closed and x == self.upper))

    def as_dict(self) -> dict:
        out = {"lower": str(self.lower) if self.lower is not None else None,
               "upper": str(self.upper) if self.upper is not None else None,
               "lower_closed": self.lower_closed, "upper_closed": self.upper_closed}
        if self.closure_of:
            out["closure_of"] = self.closure_of.as_dict()
        if self.variable is not None:
            out["variable"] = self.variable
        return out


def _inequality(p: _Tokens) -> Interval:
    first = p.number()
    ascending, descending = ("<", "<=", "≤"), (">", ">=", "≥")
    left = p.expect(*ascending, *descending)
    if not p.raw.isidentifier() or p.word in _WORDS:
        p.fail("expected a single variable between interval endpoints")
    variable = p.raw
    p.i += 1
    right = p.expect(*(ascending if left in ascending else descending))
    start = p.start
    second = p.number()
    if p.word:
        p.fail("unsupported interval qualifier")
    if left in descending:
        first, second, left, right = second, first, right, left
    if second < first:
        raise ParseError("reversed interval", start, p.end)
    return Interval(first, second, left not in ("<", ">"), right not in ("<", ">"), variable=variable)


def parse_interval(text: str) -> Interval:
    """Read a complete interval, preserving open/closed endpoints and infinities."""
    p = _Tokens(text)
    wrapper = p.take(r"\ overline {", r"\ bar {", "closure of", "closure (", "cl (")
    if not wrapper and p.word not in ("[", "("):
        return _inequality(p)
    left = p.expect("[", "(")
    lower = None if p.take("- ∞", "- inf", "- infinity", r"- \ infty") else p.number()
    if lower is None and left == "[":
        bracket = next(t for t in p.tokens if t[0] == "[")
        raise ParseError("infinity must be open", bracket.start(), bracket.end())
    p.expect(",")
    start = p.start
    upper = None if p.take("∞", "inf", "infinity", r"\ infty",
                           "+ ∞", "+ inf", "+ infinity", r"+ \ infty") else p.number()
    if lower is not None and upper is not None and upper < lower:
        raise ParseError("reversed interval", start, p.end)
    if upper is None and p.word == "]":
        p.fail("infinity must be open")
    right = p.expect("]", ")")
    if wrapper and wrapper != "closure of":
        p.expect("}" if wrapper.endswith("{") else ")")
    if p.word:
        p.fail("unsupported interval qualifier")
    original = Interval(lower, upper, left == "[", right == "]")
    if not wrapper:
        return original
    # A degenerate open or half-open interval is empty. Its closure stays empty.
    empty = lower is not None and lower == upper and not (left == "[" and right == "]")
    return Interval(lower, upper, lower is not None and not empty, upper is not None and not empty, original)


@dataclass(frozen=True)
class _Expr:
    op: str
    start: int
    end: int
    args: tuple[_Expr, ...] = ()
    value: Fraction | int | None = None

    def as_dict(self) -> dict:
        out = {"op": self.op, "span": [self.start, self.end]}
        if self.args:
            out["args"] = [arg.as_dict() for arg in self.args]
        if self.value is not None:
            out["step" if self.op == "ref" else "value"] = (
                self.value if self.op == "ref" else str(self.value)
            )
        return out

    def depends_on(self, step: int) -> bool:
        return (self.op == "ref" and self.value == step) or any(a.depends_on(step) for a in self.args)

    def is_constant(self) -> bool:
        return self.op == "constant" or (self.op in _ARITHMETIC and all(a.is_constant() for a in self.args))


@dataclass(frozen=True)
class Objective:
    text: str
    steps: tuple[_Expr, ...]
    row_count: int | None
    count_span: tuple[int, int] | None
    columns: tuple[str, str]
    bindings: tuple[_Expr, ...]
    direction: str | None

    def binding_evidence(self) -> dict:
        return {"columns": {"input": self.columns[0], "target": self.columns[1]},
                "bindings": [{"role": n.op, "symbol": self.text[n.start:n.end], "span": [n.start, n.end]}
                             for n in self.bindings],
                "direction": self.direction}

    def as_dict(self) -> dict:
        return {**self.binding_evidence(), "steps": [node.as_dict() for node in self.steps], "row_count": self.row_count,
                "count_span": list(self.count_span) if self.count_span else None}


class _Parser(_Tokens):
    def __init__(self, text: str, columns: tuple[str, str]):
        super().__init__(text)
        if (not isinstance(columns, (tuple, list)) or len(columns) != 2
                or not all(isinstance(s, str) and s.isidentifier() for s in columns)
                or columns[0] == columns[1]):
            raise ParseError("expected two distinct column identifiers", 0, 0)
        self.columns = tuple(columns)
        self.declared = dict(zip(columns, ("input", "target"), strict=True))
        self.bindings: list[_Expr] = []
        self.steps: list[_Expr] = []
        self.row_count = self.count_span = None

    @property
    def column_role(self) -> str | None:
        # Declared identifiers are case sensitive. English aliases are not.
        return self.declared.get(self.raw, _COLUMNS.get(self.word))

    def column(self) -> _Expr:
        if not self.column_role:
            self.take("the")
        start = self.start
        op = self.column_role
        if not op:
            self.fail("expected input or target column")
        self.i += 1
        node = _Expr(op, start, self.end)
        self.bindings.append(node)
        return node

    def metric(self) -> _Expr | None:
        start = self.start
        name = self.take(*_METRICS)
        if not name:
            return None
        link = self.take("between", "from")
        if link and not (link == "between" and self.take("the values", "values")):
            left = self.column()
            self.expect("and" if link == "between" else "to")
            right = self.column()
            if left.op == right.op:
                raise ParseError("expected distinct columns", right.start, right.end)
        return _Expr(_METRICS[name], start, self.end)

    def scope(self) -> None:
        if not self.take("over", "across"):
            return
        self.take("all the", "all", "the")
        if self.word not in {"rows", "trials", "pairs", "examples", "values"}:
            start = self.start
            n = 2 if self.take("both") else self.number()
            if int(n) != n or n <= 0 or self.row_count not in (None, n):
                raise ParseError("invalid or conflicting row count", start, self.end)
            self.row_count, self.count_span = int(n), (start, self.end)
        self.expect("rows", "trials", "pairs", "examples", "values")

    def row_atom(self) -> _Expr:
        """An explicitly grouped row expression cannot reference scalar steps."""
        start = self.start
        if self.column_role:
            node = self.column()
        elif self.take("("):
            node = self.expression(row=True)
            self.expect(")")
        elif opening := self.take("|", "abs ("):
            arg = self.expression(row=True)
            self.expect("|" if opening == "|" else ")")
            node = _Expr("absolute", start, self.end, (arg,))
        else:
            value = self.number(fraction=False)
            node = _Expr("constant", start, self.end, value=value)
        if power := self.take("^", "²"):
            if power == "^":
                self.expect("2")
            if any(child.op == "square" for child in _walk(node)):
                raise ParseError("nested powers are unsupported", start, self.end)
            node = _Expr("square", start, self.end, (node,))
        return node

    def row_expression(self, *, grouped=False) -> _Expr:
        if not self.column_role:
            self.take("the")
        start = self.start
        metric = self.metric()
        if metric:
            return metric
        if self.take("ratios of", "ratio of"):
            left = self.column()
            self.expect("to")
            right = self.column()
        elif not self.column_role and self.take("ratios", "ratio"):
            grouped_ratio = self.take("(")
            left = self.column()
            self.expect("/", "divided by")
            right = self.column()
            if grouped_ratio:
                self.expect(")")
        elif grouped:
            node = self.expression(row=True)
            if not any(n.op in ("input", "target") for n in _walk(node)):
                raise ParseError("row expression has no bound column", start, self.end)
            return node
        else:
            left = self.column()
            if self.take("- to -"):
                right = self.column()
                self.expect("ratios", "ratio")
            else:
                return left
        return _Expr("divide", start, self.end, (left, right))

    def aggregate(self, start: int) -> _Expr:
        op = _REDUCE[self.word]
        self.i += 1
        of = self.take("of")
        if self.take("("):
            rows = self.row_expression(grouped=True)
            self.expect(")")
        elif of or self.column_role or self.word in {"absolute", "squared", "ratio", "ratios"} or (
            self.word == "the" and self.i + 1 < len(self.words) and self.words[self.i + 1] in {"absolute", "squared"}
        ):
            rows = self.row_expression()
        elif self.steps and self.steps[-1].op == op:
            return _Expr("ref", start, self.end, value=len(self.steps) - 1)
        elif self.steps and self.steps[0].op in _METRICS.values():
            if len(self.steps) > 1:
                raise ParseError("unbound reduction", start, self.end)
            self.take("them", "these values", "the results")
            rows = _Expr("ref", start, self.end, value=0)
        else:
            self.fail("missing row expression for reduction")
        if len(self.steps) == 1 and rows.op == self.steps[0].op and rows.op in _METRICS.values():
            rows = _Expr("ref", rows.start, rows.end, value=0)
        self.scope()
        return _Expr(op, start, self.end, (rows,))

    def atom(self) -> _Expr:
        start = self.start
        self.take("the", "that", "this")
        if self.take("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.word in _REDUCE:
            return self.aggregate(start)
        if self.take("ratio of"):
            self.take("the")
            if self.take("means", "averages"):
                self.take("of")
                numerator = self.column()
                self.expect("/", "to", "divided by")
                denominator = self.column()
                means = tuple(_Expr("mean", n.start, n.end, (n,)) for n in (numerator, denominator))
                return _Expr("divide", start, self.end, means)
            if self.word not in _REDUCE:
                self.fail("expected a numerator reduction")
            left = self.aggregate(self.start)
            self.expect("to")
            self.take("the")
            if self.word not in _REDUCE:
                self.fail("expected a denominator reduction")
            right = self.aggregate(self.start)
            return _Expr("divide", start, self.end, (left, right))
        if self.steps and self.take("it", "result", "value"):
            return _Expr("ref", start, self.end, value=len(self.steps) - 1)
        scale = self.take("double", "twice", "halve", "half", "one half")
        if scale:
            factor = 2 if scale in ("double", "twice") else Fraction(1, 2)
            coefficient = _Expr("constant", start, self.end, value=Fraction(factor))
            if factor != 2:
                self.take("of")
            operand = self.atom()
            return _Expr("multiply", start, self.end, (coefficient, operand))
        number = self.number(fraction=False)
        return _Expr("constant", start, self.end, value=number)

    def term(self, *, row=False) -> _Expr:
        start = self.start
        atom = self.row_atom if row else self.atom
        left = atom()
        while token := self.take("times", "*", "×", "/", "divided by"):
            right = atom()
            op = "divide" if token in ("/", "divided by") else "multiply"
            if op == "multiply" and not (left.is_constant() or right.is_constant()):
                raise ParseError("nonlinear product", right.start, right.end)
            ratio = (right.op in {"input", "target"} if row else
                     left.op in {"mean", "sum"} and right.op in {"mean", "sum"})
            if op == "divide" and not right.is_constant() and not ratio:
                raise ParseError("expected a constant divisor or ratio of reductions", right.start, right.end)
            left = _Expr(op, start, self.end, (left, right))
        return left

    def expression(self, *, row=False) -> _Expr:
        start = self.start
        left = self.term(row=row)
        while token := self.take("plus", "+", "minus", "-"):
            right = self.term(row=row)
            op = "add" if token in ("+", "plus") else "subtract"
            left = _Expr(op, start, self.end, (left, right))
        return left

    def instruction(self) -> _Expr:
        start = self.start
        if action := self.take("subtract", "add"):
            first = self.expression()
            self.expect("from" if action == "subtract" else "to")
            second = self.expression()
            return _Expr(action, start, self.end, (second, first))
        if action := self.take("scale", "multiply", "divide"):
            if self.word == "by" and self.steps:
                operand = _Expr("ref", start, self.end, value=len(self.steps) - 1)
            else:
                operand = self.expression()
            self.expect("by")
            self.take("a factor of")
            pos = self.start
            value = self.number()
            factor = _Expr("constant", pos, self.end, value=value)
            op = "divide" if action == "divide" else "multiply"
            return _Expr(op, start, self.end, (operand, factor))
        return self.expression()

    def parse(self) -> Objective:
        direction = self.take("minimize", "minimise")
        if direction:
            self.take(":")
        if self.take("for each row", "for each trial", "for each pair", "for a trial", "for each example"):
            self.take(",")
        while True:
            final = self.take("the loss is", "loss is", "the loss =", "loss =", "define the loss as")
            self.take("take", "use", "compute", "calculate", "report")
            before = self.i
            self.take("the")
            node = self.metric() if not self.steps and not final else None
            if node is None:
                self.i = before
                node = self.instruction()
                if self.steps and not node.depends_on(len(self.steps) - 1):
                    raise ParseError("unused or competing objective instruction", node.start, node.end)
            self.steps.append(node)
            final = self.take("as the loss", "to obtain the loss", "to get the loss", "for the loss") or final
            if self.take("."):
                if not self.word:
                    break
            elif not self.word:
                break
            elif not self.take(",", ";") and self.word not in ("and", "then"):
                self.fail("unparsed objective qualifier")
            if final:
                self.fail("additional instruction after final loss")
            self.take("and then", "then", "and")
        if self.steps[-1].op in _METRICS.values():
            self.fail("missing reduction over rows")
        if not any(n.op in {"mean", "sum"} for step in self.steps for n in _walk(step)):
            raise ParseError("objective does not use any rows", self.steps[-1].start, self.steps[-1].end)
        return Objective(self.text, tuple(self.steps), self.row_count, self.count_span,
                         self.columns, tuple(self.bindings), "minimize" if direction else None)


def _walk(expr: _Expr):
    yield expr
    for child in expr.args:
        yield from _walk(child)


def parse_objective(text: str, *, columns: tuple[str, str] = ("input", "label")) -> Objective:
    """Compile a complete definition with explicit names for the two columns of each pair.

    Names bind in declared pair order, never in order of appearance. Explicit
    names take precedence over the built-in input/x and label/target/y aliases.
    """
    return _Parser(text, columns).parse()


def compare_losses(a: Fraction | str, b: Fraction | str) -> str:
    left, right = Fraction(a), Fraction(b)
    return "tie" if left == right else "a" if left < right else "b"


_Value = Fraction | tuple[Fraction, ...]
_ARITHMETIC = {"add": operator.add, "subtract": operator.sub,
               "multiply": operator.mul, "divide": operator.truediv}


def _render(value: _Value) -> str | list[str]:
    return list(map(str, value)) if isinstance(value, tuple) else str(value)


def evaluate_objective(objective: Objective, pairs: Sequence[tuple[Fraction, Fraction]]) -> dict:
    """Execute the parsed instructions, recording exact input and output values."""
    if not pairs:
        raise ParseError("no rows to evaluate", 0, len(objective.text))
    if objective.count_span and len(pairs) != objective.row_count:
        raise ParseError("stated row count disagrees with observed rows", *objective.count_span)
    inputs, targets = zip(*((Fraction(x), Fraction(y)) for x, y in pairs), strict=True)
    values: list[_Value] = []
    trace = []
    receipt = {"definition": objective.text, **objective.binding_evidence(), "execution_trace": trace}

    def execute(node: _Expr, *, row=False) -> _Value:
        op = node.op
        args = [execute(arg, row=row or op in ("mean", "sum")) for arg in node.args]
        if op == "ref":
            result = values[node.value]
            args = [result]
        elif op == "constant":
            result = node.value
        elif op in ("input", "target"):
            result = inputs if op == "input" else targets
        elif op in _METRICS.values():
            args = [inputs, targets]
            power = 2 if op == "squared_distance" else 1
            result = tuple(abs(x - y) ** power for x, y in zip(inputs, targets, strict=True))
            receipt[op + "s"] = _render(result)
        elif op in ("square", "absolute"):
            operand, = args
            if not isinstance(operand, tuple):
                raise ParseError("expected a row expression", node.start, node.end)
            result = tuple(x * x if op == "square" else abs(x) for x in operand)
            arg = node.args[0]
            if arg.op == "subtract" and {a.op for a in arg.args} == {"input", "target"}:
                receipt["squared_distances" if op == "square" else "absolute_distances"] = _render(result)
        elif op in ("mean", "sum"):
            rows, = args
            if not isinstance(rows, tuple):
                raise ParseError("reduction requires row values", node.start, node.end)
            result = sum(rows, Fraction())
            if op == "mean":
                result /= len(rows)
                receipt["denominator"] = len(rows)
        else:
            left, right = args
            try:
                if isinstance(left, tuple) or isinstance(right, tuple):
                    if not row:
                        raise ParseError("reduce rows before scalar arithmetic", node.start, node.end)
                    xs = left if isinstance(left, tuple) else (left,) * len(inputs)
                    ys = right if isinstance(right, tuple) else (right,) * len(inputs)
                    result = tuple(_ARITHMETIC[op](x, y) for x, y in zip(xs, ys, strict=True))
                else:
                    result = _ARITHMETIC[op](left, right)
            except ZeroDivisionError as exc:
                divisor = node.args[1]
                raise ParseError("zero denominator", divisor.start, divisor.end) from exc
        trace.append({"step": len(values), "op": op, "span": [node.start, node.end],
                      "inputs": [_render(arg) for arg in args], "result": _render(result)})
        return result

    for step in objective.steps:
        values.append(execute(step))
    if not isinstance(values[-1], Fraction):
        last = objective.steps[-1]
        raise ParseError("missing scalar reduction", last.start, last.end)
    return dict(receipt, loss=str(values[-1]))
