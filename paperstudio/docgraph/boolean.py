"""Controlled English for events on an ordered sequence of binary trials.

All offsets are half-open character spans in the original event text. The caller
owns the trial model, sentence boundaries and any probability calculation.
"""

from __future__ import annotations

from itertools import islice
import re
from typing import NoReturn


_NUMBERS = {word: i for i, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
)}
_NUMBERS.update({word: 10 * i for i, word in enumerate(
    "thirty forty fifty sixty seventy eighty ninety".split(), 3
)})
_ORDINALS = {word: i for i, word in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth".split(), 1
)}
_NOUNS = ("coin", "outcome", "toss", "flip", "trial")
_PLURALS = ("coins", "outcomes", "tosses", "flips", "trials")
_VERBS = ("lands on", "land on", "comes up", "come up", "is", "are", "shows", "show", "lands", "land")
_MAX_TOKENS = 256


class _Parser:
    def __init__(self, text: str, n: int):
        self.text = text
        self.n = n
        self.i = 0
        self.depth = 0
        # Tokenize every non-whitespace character, including unknown punctuation.
        self.tokens = list(islice(re.finditer(r"\w+|[^\w\s]", text), _MAX_TOKENS + 1))
        if len(self.tokens) > _MAX_TOKENS:
            self.fail("event too complex", self.tokens[_MAX_TOKENS].start())
        self.words = [m[0].lower() for m in self.tokens]

    def start(self) -> int:
        return self.tokens[self.i].start() if self.i < len(self.tokens) else len(self.text)

    def end(self) -> int:
        return self.tokens[self.i - 1].end() if self.i else 0

    def fail(self, reason: str, start: int | None = None, end: int | None = None) -> NoReturn:
        from .semantics import ParseError

        offset = self.start() if start is None else start
        raise ParseError(reason, offset, max(offset, len(self.text.rstrip())) if end is None else end)

    def peek(self) -> str:
        return self.words[self.i] if self.i < len(self.words) else ""

    def take(self, *phrases: str) -> str | None:
        for phrase in phrases:
            parts = phrase.split()
            if self.words[self.i:self.i + len(parts)] == parts:
                self.i += len(parts)
                return phrase
        return None

    def require(self, *phrases: str) -> str:
        value = self.take(*phrases)
        if not value:
            self.fail(f"expected {' or '.join(phrases)}")
        return value

    def node(self, start: int, op: str, *args: dict, **attributes) -> dict:
        result = {"op": op, "span": [start, self.end()], **attributes}
        if args:
            result["args"] = list(args)
        return result

    def event(self) -> dict:
        start = self.start()
        left = self.disjunction()
        if op := self.take("if and only if", "iff", "only if"):
            left = self.node(start, "only if" if op == "only if" else "iff", left, self.disjunction())
        # An exception applies to the entire preceding acceptance condition.
        if op := self.take("unless", "except when", ", unless", ", except when"):
            left = self.node(start, op.removeprefix(", "), left, self.disjunction())
        return left

    def disjunction(self) -> dict:
        start = self.start()
        left = self.conjunction()
        if op := self.take("or", "xor", "exclusive or"):
            right = self.conjunction()
            if op == "or" and self.take("but not both", ", but not both"):
                return self.node(start, "xor", left, right)
            if op != "or":
                return self.node(start, "xor", left, right)
            left = self.node(start, "or", left, right)
            while self.take("or"):
                left = self.node(start, "or", left, self.conjunction())
        return left

    def conjunction(self) -> dict:
        start = self.start()
        left = self.unary()
        while self.take("and"):
            left = self.node(start, "and", left, self.unary())
        return left

    def unary(self) -> dict:
        start = self.start()
        if self.take("not"):
            return self.node(start, "not", self.unary())
        if self.take("("):
            if self.depth >= 64:
                self.fail("event nesting too deep", start)
            self.depth += 1
            inner = self.event()
            self.depth -= 1
            self.require(")")
            return dict(inner, span=[start, self.end()], grouped=True)
        if self.take("neither"):
            left = self.unary()
            self.require("nor")
            return self.node(start, "neither nor", left, self.unary())
        if self.take("either"):
            left = self.unary()
            self.require("or")
            right = self.unary()
            self.require("but not both", ", but not both")
            return self.node(start, "xor", left, right)
        if self.take("both"):
            left = self.unary()
            self.require("and")
            return self.node(start, "and", left, self.unary())
        if self.peek() in {"exactly", "at", "all", "none", "no", "there", "an", "odd", "even"}:
            return self.count()
        return self.position()

    def number(self) -> int:
        word = self.peek()
        if word.isdecimal() and len(word) <= 9:
            self.i += 1
            return int(word)
        if word not in _NUMBERS:
            self.fail("expected a nonnegative integer")
        self.i += 1
        value = _NUMBERS[word]
        if value >= 20:
            if self.peek() == "-":
                start = self.start()
                adjacent = self.end() == start
                self.i += 1
                if not adjacent or self.start() != self.end() or not 1 <= _NUMBERS.get(self.peek(), 0) <= 9:
                    self.fail("expected a hyphenated number", start)
            unit = _NUMBERS.get(self.peek(), 0)
            if 1 <= unit <= 9:
                self.i += 1
                value += unit
        return value

    def face(self) -> str:
        self.take("a")
        return self.require("heads", "head", "tails", "tail").rstrip("s") + "s"

    def count(self) -> dict:
        start = self.start()
        self.take("there are", "there is")
        if self.peek() in {"an", "odd", "even"}:
            self.take("an")
            parity = self.require("odd", "even")
            self.require("number of")
            if self.take(*_PLURALS):
                self.take("that")
                self.require(*_VERBS)
            return self.node(start, "count", comparator=parity, face=self.face())
        comparator = self.require("exactly", "at least", "at most", "all", "none",
                                  "no more than", "no fewer than", "no")
        comparator = {"no more than": "at most", "no fewer than": "at least"}.get(comparator, comparator)
        if comparator in {"all", "none", "no"}:
            comparator = "all" if comparator == "all" else "none"
            k = self.n if comparator == "all" else 0
        else:
            number_start = self.start()
            k = self.number()
            if k > self.n:
                self.fail("threshold exceeds trial count", number_start, self.end())
        subset = self.take("of the", "of")
        total = self.peek().isdecimal() or self.peek() in _NUMBERS
        if total and (subset or comparator == "all"):
            number_start = self.start()
            if self.number() != self.n:
                self.fail("conflicting trial count", number_start, self.end())
        if subset or self.peek() in _NOUNS + _PLURALS:
            self.require(*_NOUNS, *_PLURALS)
            self.require(*_VERBS)
        return self.node(start, "count", comparator=comparator, k=k, face=self.face())

    def position(self) -> dict:
        start = self.start()
        self.take("the")
        number_start = self.start()
        noun_first = self.take(*_NOUNS)
        if noun_first:
            self.take("number")
            number_start = self.start()
            pos = self.number()
        else:
            if self.take("last"):
                pos = self.n
            elif self.peek() in _ORDINALS:
                pos = _ORDINALS[self.peek()]
                self.i += 1
            elif match := re.fullmatch(r"(\d{1,9})(st|nd|rd|th)", self.peek()):
                pos = int(match[1])
                suffix = "th" if 11 <= pos % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(pos % 10, "th")
                if match[2] != suffix:
                    self.fail("malformed ordinal")
                self.i += 1
            else:
                self.fail("expected a count or indexed coin event")
        if not 1 <= pos <= self.n:
            self.fail("position outside trial", number_start, self.end())
        if not noun_first:
            self.take(*_NOUNS)
        negated = self.take("is not", "does not show", "does not land on")
        if not negated:
            self.take(*_VERBS)
        atom = self.node(start, "position", index=pos - 1, face=self.face())
        return self.node(start, "not", atom) if negated else atom


def parse_number(text: str) -> int:
    """Parse a nonnegative integer in digits or English words through ninety-nine."""
    parser = _Parser(text, 0)
    value = parser.number()
    if parser.peek():
        parser.fail("unconsumed number text")
    return value


def parse_event(text: str, n: int) -> dict:
    """Parse a complete event, with NOT binding more tightly than AND, then OR."""
    parser = _Parser(text, n)
    if type(n) is not int or n < 1:
        parser.fail("invalid trial count", 0, len(text))
    result = parser.event()
    if parser.peek():
        parser.fail("unconsumed event text")
    return result


def evaluate_event(ast: dict, outcomes: tuple[int, ...]) -> bool:
    """Evaluate a parsed event. A head is 1 and a tail is 0."""
    op = ast["op"]
    if op == "position":
        return outcomes[ast["index"]] == (1 if ast["face"] == "heads" else 0)
    if op == "count":
        count = outcomes.count(1 if ast["face"] == "heads" else 0)
        match ast["comparator"]:
            case "at least":
                return count >= ast["k"]
            case "at most":
                return count <= ast["k"]
            case "exactly" | "all" | "none":
                return count == ast["k"]
            case "odd":
                return count % 2 == 1
            case "even":
                return count % 2 == 0
            case _:
                raise ValueError("unknown count comparator")
    left = evaluate_event(ast["args"][0], outcomes)
    if op == "not":
        return not left
    right = ast["args"][1]
    match op:
        case "and":
            return left and evaluate_event(right, outcomes)
        case "or":
            return left or evaluate_event(right, outcomes)
        case "xor":
            return left != evaluate_event(right, outcomes)
        case "neither nor":
            return not (left or evaluate_event(right, outcomes))
        case "iff":
            return left == evaluate_event(right, outcomes)
        case "only if":
            return not left or evaluate_event(right, outcomes)
        case "unless" | "except when":
            return left and not evaluate_event(right, outcomes)
        case _:
            raise ValueError("unknown event operator")
