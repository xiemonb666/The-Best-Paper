"""Compare a deliberately small language of formulas embedded in claims.

Retain the ordered prose around every formula. Only explicit grammatical
rewrites and identities in the supported arithmetic can certify an edit.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from ._syntax import scan


# An additive expression is a sorted tuple of signed terms and an exact
# constant. Keep products ordered (they may be matrices) and never cancel a
# denominator, since that could silently change the domain of the formula.
def _parts(expr: tuple) -> tuple[tuple, Fraction]:
    if expr[0] == "sum":
        return expr[1], expr[2]
    return ((1, expr),), Fraction()


def _sum(terms: list[tuple[int, tuple]]) -> tuple:
    signed = []
    offset = Fraction()
    for sign, expr in terms:
        items, constant = _parts(expr)
        signed.extend((sign * s, term) for s, term in items)
        offset += sign * constant
    if not offset and len(signed) == 1 and signed[0][0] == 1:
        return signed[0][1]
    return "sum", tuple(sorted(signed)), offset


def _product(op: str, left: tuple, right: tuple) -> tuple:
    if op == "/" and right == ("sum", (), 0):
        raise ValueError
    if left[:2] == right[:2] == ("sum", ()):
        return "sum", (), left[2] / right[2] if op == "/" else left[2] * right[2]
    return op, left, right


_SYMBOL = r"(?:\\[A-Za-z]+|[^\W\d_]\w*)"
_NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"
_TOKEN = re.compile(rf"{_NUMBER}|{_SYMBOL}|[^\s]")


class _Parser:
    """Recursive descent without execution, macro expansion or power evaluation."""

    def __init__(self, text: str):
        tokens = _TOKEN.findall(text)
        if len(tokens) > 160 or any(len(t) > 256 for t in tokens):
            raise ValueError
        self.tokens = iter(tokens)
        self.current = next(self.tokens, "")

    def take(self) -> str:
        token = self.current
        self.current = next(self.tokens, "")
        return token

    def expression(self) -> tuple:
        terms = [(1, self.product())]
        while self.current in {"+", "-"}:
            terms.append((1 if self.take() == "+" else -1, self.product()))
        return _sum(terms)

    def product(self) -> tuple:
        result = self.factor()
        # Numeric coefficients are commonplace in affine bounds. Do not
        # infer a grouping for ambiguous forms such as 1/2x.
        if result[:2] == ("sum", ()) and (self.current == "(" or re.fullmatch(r"[^\W\d_](?:_\w+)?", self.current)):
            result = _product("*", result, self.factor())
        while self.current in {"*", "/"}:
            result = _product(self.take(), result, self.factor())
        return result

    def factor(self) -> tuple:
        if self.current in {"+", "-"}:
            return _sum([(1 if self.take() == "+" else -1, self.factor())])
        result = self.atom()
        if self.current == "^":
            self.take()
            result = ("^", result, self.factor())
        return result

    def atom(self) -> tuple:
        token = self.take()
        if token in {"(", "{"}:
            inner = self.expression()
            if self.take() != {"(": ")", "{": "}"}[token]:
                raise ValueError
            return inner
        if token in {r"\frac", r"\dfrac", r"\tfrac"}:
            if self.current != "{":
                raise ValueError
            numerator = self.atom()
            if self.current != "{":
                raise ValueError
            return _product("/", numerator, self.atom())
        if re.fullmatch(_NUMBER, token):
            return "sum", (), Fraction(token)
        if re.fullmatch(_SYMBOL, token):
            if self.current == "(":
                self.take()
                arguments = [self.expression()]
                while self.current == ",":
                    self.take()
                    arguments.append(self.expression())
                if self.take() != ")":
                    raise ValueError
                return "apply", token, tuple(arguments)
            return "symbol", token
        raise ValueError


def _parse(text: str) -> tuple:
    parser = _Parser(text)
    expr = parser.expression()
    if parser.current:
        raise ValueError
    return expr


_FLIP = {"<": ">", "<=": ">=", ">": "<", ">=": "<=", "=": "=", "!=": "!="}
_RELATION = r"(?:<=|>=|!=|[<>=])"
_OP_WORDS = {
    "<=": r"at most|no (?:more|greater|larger) than|less than or equal to",
    ">=": r"at least|no (?:less|smaller|fewer) than|greater than or equal to",
    "<": r"(?:strictly )?(?:less|fewer|smaller) than",
    ">": r"(?:strictly )?(?:more|greater|larger) than",
}
_COMMANDS = {
    r"\le": "<=", r"\leq": "<=", r"\leqslant": "<=", r"\lt": "<",
    r"\ge": ">=", r"\geq": ">=", r"\geqslant": ">=", r"\gt": ">",
    r"\ne": "!=", r"\neq": "!=", r"\forall": "∀", r"\exists": "∃",
    r"\left": "", r"\right": "", r"\cdot": "*",
}
_VARIABLE = r"(?:\\[A-Za-z]+|[^\W\d_](?:_\w+)?)"
_LITERAL = rf"(?:{_NUMBER}|{_VARIABLE})"
_BARE = re.compile(
    rf"(?<![\w\\])[-+]?(?:\(*{_LITERAL}\)*(?:\s*[+*/^-]\s*\(*{_LITERAL}\)*)+|"
    rf"{_NUMBER}|{_VARIABLE}(?=\s*{_RELATION}))(?!\w)"
)
_ALL = re.compile(r"\b(?:for (?:every|each|all|any)|each|every)\b", re.I)
_SOME = re.compile(r"\b(?:there (?:exists?|is)|exists?|admits?)\b", re.I)
_SLOT = r"\x00\d+\x00"
_QUANTITY = re.compile(
    rf"(?:(?P<lhs>{_SLOT})\s*)?(?P<op>{_RELATION})\s*(?P<rhs>{_SLOT})|(?P<value>{_SLOT})"
)


def _symbols(text: str) -> str:
    text = text.translate(str.maketrans({"≤": "<=", "≥": ">=", "≠": "!=", "−": "-"}))
    text = re.sub(r"\\[A-Za-z]+", lambda m: _COMMANDS.get(m[0], m[0]), text)
    return re.sub(r"\\[,!;: ]", " ", text)


def _tex_scripts(text: str) -> str:
    """Ensure our arithmetic tokens do not extend an unbraced TeX script."""
    for mark in re.finditer(r"[_^]", text):
        arg = _TOKEN.search(text, mark.end())
        if not arg:
            raise ValueError
        if arg[0] == "{":
            continue
        # TeX takes a single character or control sequence. The expression
        # parser would greedily consume 12, ab, k_1, unary signs and calls.
        if not re.fullmatch(r"[^\W_]|\\[A-Za-z]+", arg[0]):
            raise ValueError
        following = _TOKEN.search(text, arg.end())
        if following and (following[0] in {"(", "{", "_"} or mark[0] == following[0] == "^"):
            raise ValueError
    # A single subscript character is part of the parser's symbol token.
    return re.sub(r"_\s*\{\s*([^\W_])\s*\}(?!\w)", r"_\1", text)


def _quantifiers(text: str) -> str:
    return _SOME.sub("∃", _ALL.sub("∀", text))


def _count_form(text: str) -> str:
    """Place the counted noun after its bound, preserving the full subject."""
    match = re.fullmatch(
        rf"(?:[Tt]he )?(?:(?P<noun>[\w-]+) count of|(?:number|count) of (?P<plural>[\w-]+) (?:in|of)) "
        rf"(?P<subject>[^.!?]+?) (?:is|equals) (?P<bound>{_RELATION}\s*{_SLOT})", text,
    )
    if match:
        noun = match["plural"]
        if not noun:
            noun = match["noun"]
            if re.search(r"[^aeiou]y$", noun):
                noun = noun[:-1] + "ies"
            elif noun.endswith(("ex", "ix")):
                noun = noun[:-2] + "ices"
            elif noun.endswith(("f", "fe")):
                noun = noun.removesuffix("e")[:-1] + "ves"
            elif noun.endswith(("s", "sh", "ch", "x", "z")):
                noun += "es"
            else:
                noun += "s"
        text = f"{match['subject']} has {match['bound']} {noun}"
    if re.fullmatch(rf".+ .+ has {_RELATION}\s*{_SLOT} [\w-]+", text):
        return re.sub(r"^(?:A|An|The) ", lambda m: m[0].lower(), text)
    return text


@dataclass(frozen=True)
class _Bound:
    left: tuple | None
    op: str
    right: tuple


def _claim(text: str) -> tuple[str, list[tuple | _Bound]]:
    if "\x00" in text:
        raise ValueError
    expressions = []

    def slot(raw: str) -> str:
        expressions.append(_parse(raw))
        return f"\x00{len(expressions)-1}\x00"

    def formula(raw: str, *, tex: bool = False) -> str:
        rest = _symbols(raw).strip()
        if tex:
            rest = _tex_scripts(rest)
        prefix = ""
        while q := re.match(rf"([∀∃])\s*({_VARIABLE})\s*[,.:]?\s*", rest):
            prefix += f"{q[1]} {slot(q[2])} "
            rest = rest[q.end():]
        pieces = re.split(rf"({_RELATION})", rest)
        return prefix + " ".join(item if i % 2 else slot(item) for i, item in enumerate(pieces) if item.strip())

    def prose(raw: str, before_math: bool = False) -> str:
        raw = _quantifiers(_symbols(raw))
        for op, words in _OP_WORDS.items():
            raw = re.sub(rf"\b(?:{words})\b", op, raw, flags=re.I)
        if before_math:
            raw = re.sub(r"∃\s+an?\s+$", "∃ ", raw)
        raw = _BARE.sub(lambda m: slot(m[0]), raw)
        return re.sub(
            rf"({_RELATION}|[∀∃])\s*({_VARIABLE})(?!\w)",
            lambda m: m[1] + " " + slot(m[2]), raw,
        )

    syntax = scan(text)
    if syntax.issues:
        raise ValueError
    chunks = []
    pos = 0
    for start, stop in syntax.math_spans:
        size = 2 if text[start-2:start] in ("$$", r"\(", r"\[") else int(text[start-1] == "$")
        chunks.extend((prose(text[pos:start-size], before_math=True), formula(text[start:stop], tex=True)))
        pos = stop + size
    # A formula pasted without delimiters may still contain nested TeX
    # fractions. Avoid interpreting prose words as algebraic identifiers.
    if (not chunks and re.search(r"[<>=∀∃+*/^]|\\(?:[dt]?frac|forall|exists)", text)
            and not re.search(r"(?<![\\\w])[^\W\d_]{2}", text)):
        chunks.append(formula(text.strip().removesuffix(".")))
    else:
        chunks.append(prose(text[pos:]))
    body = " ".join(" ".join(chunks).split()).removesuffix(".").strip()
    body = _count_form(body)
    body = re.sub(rf"({_SLOT})\s+is\s+(?={_RELATION})", r"\1 ", body)
    body = re.sub(rf"({_SLOT})\s*,\s*(?=[∀∃])", r"\1 ", body)
    if "∃" in body:
        body = re.sub(rf"\b(?:with|satisfying|such that) (?={_SLOT}\s*{_RELATION})", "such that ", body)
    # In a chain the middle operand plays two roles. Preserve both, even if
    # the first comparison alone would be equivalent under reversal.
    body = re.sub(rf"({_RELATION}\s*)({_SLOT})(?=\s*{_RELATION})", r"\1\2\n\2", body)
    items = []

    def value(label: str) -> tuple:
        return expressions[int(label[1:-1])]

    def collect(m: re.Match) -> str:
        if m["value"]:
            items.append(value(m["value"]))
        else:
            items.append(_Bound(value(m["lhs"]) if m["lhs"] else None, m["op"], value(m["rhs"])))
        return "\x00"

    return _QUANTITY.sub(collect, body), items


def _compare_bound(old: _Bound, new: _Bound) -> str | None:
    # A reversal must exchange both operands *and* the direction of comparison.
    if old.left == new.right and old.right == new.left and old.op == _FLIP[new.op]:
        return None
    if old.left and new.left and _parts(old.left)[0] != _parts(new.left)[0]:
        if _parts(old.left)[0] == _parts(new.right)[0]:
            new = _Bound(new.right, _FLIP[new.op], new.left)
    if old.op != new.op and (old.op[0] != new.op[0] or old.op in {"=", "!="}):
        return "POLARITY" if {old.op[0], new.op[0]} in ({"<", ">"}, {"=", "!"}) else "CHANGED_QUANTITY"
    if bool(old.left) != bool(new.left):
        return "CHANGED_QUANTITY"
    a, b = _parts(old.right), _parts(new.right)
    if a[0] != b[0]:
        return "CHANGED_QUANTITY"
    shift = b[1] - a[1]
    if old.left and new.left:
        x, y = _parts(old.left), _parts(new.left)
        if x[0] != y[0]:
            return "CHANGED_QUANTITY"
        shift -= y[1] - x[1]
    if old.op in {"=", "!="}:
        return "CHANGED_QUANTITY" if shift else None
    if shift:
        tighter = shift < 0 if old.op[0] == "<" else shift > 0
    elif old.op != new.op:
        tighter = len(new.op) == 1
    else:
        return None
    return "STRICTER_BOUND" if tighter else "LOOSER_BOUND"


def _roles_swapped(left: str, right: str, old: list, new: list) -> bool:
    """Detect permutations of the labels on a fixed collection of quantities."""
    if len(old) < 2 or Counter(old) != Counter(new):
        return False
    for pattern in (r"\x00\s*-?(\w+)", r"(\w+)\s+(?:is\s+)?\x00"):
        a, b = (re.findall(pattern, frame) for frame in (left, right))
        if len(a) == len(old) and Counter(a) == Counter(b) and len(set(a)) > 1:
            if Counter(zip(a, old)) != Counter(zip(b, new)):
                return True
    return False


def compare_math(before: str, after: str) -> str | None:
    """Return a proven equivalence, a detected violation, or defer to the caller."""
    # Scope exchange remains visible even when the predicate itself uses
    # notation that the arithmetic parser does not understand.
    q1, q2 = (re.findall("[∀∃]", _quantifiers(_symbols(text))) for text in (before, after))
    if q1 != q2 and Counter(q1) == Counter(q2):
        return "QUANTIFIER_ORDER"
    try:
        left, old = _claim(before)
        right, new = _claim(after)
    except (ValueError, RecursionError):
        return None
    if not (old or new):
        return None
    # Don't compare values across changed units or reordered clauses. Other
    # guard passes can check conversions and resolve discourse dependencies.
    if left != right:
        return "CHANGED_QUANTITY" if _roles_swapped(left, right, old, new) else None
    if (old != new and Counter(old) == Counter(new)
            and re.fullmatch(r"[^\x00]*\x00(?:\s*(?:,|,? and|,? or)\s*\x00)+[^\x00]*", left)):
        return None
    for a, b in zip(old, new):
        if isinstance(a, _Bound) and isinstance(b, _Bound):
            if reason := _compare_bound(a, b):
                return reason
        elif a != b:
            return "CHANGED_QUANTITY"
    return "PRESERVED"
