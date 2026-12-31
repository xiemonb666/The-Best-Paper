"""Independent truth tables for the controlled event language."""

import itertools
import json

import pytest

from paperstudio.docgraph.boolean import evaluate_event, parse_event, parse_number


@pytest.mark.parametrize(("expression", "predicate"), [
    ("exactly two outcomes are heads", lambda x: sum(x) == 2),
    ("at least 2 coins show tails", lambda x: sum(x) <= 1),
    ("at most one toss lands on a head", lambda x: sum(x) <= 1),
    ("exactly zero heads", lambda x: not any(x)),
    ("all three outcomes are heads", lambda x: all(x)),
    ("all tails", lambda x: not any(x)),
    ("none of the three coins show tails", lambda x: all(x)),
    ("no heads", lambda x: not any(x)),
    ("no more than one head", lambda x: sum(x) <= 1),
    ("no fewer than 2 outcomes are tails", lambda x: sum(x) <= 1),
    ("an odd number of heads", lambda x: sum(x) in {1, 3}),
    ("even number of tails", lambda x: x.count(0) in {0, 2}),
    ("there is an even number of coins that show heads", lambda x: sum(x) in {0, 2}),
    ("odd number of tails and no more than one head", lambda x: x.count(0) in {1, 3} and sum(x) <= 1),
    ("exactly 1 of the 3 coins is a tail", lambda x: sum(x) == 2),
    ("the 2nd coin is not a tail", lambda x: x[1]),
    ("coin number 3 shows tails", lambda x: not x[2]),
    ("the first toss is heads and the last coin is a tail", lambda x: x[0] and not x[-1]),
    ("not (first heads or second heads)", lambda x: not (x[0] or x[1])),
    ("neither the first is tails nor the third is heads", lambda x: x[0] and not x[2]),
    ("the first is a head xor the last is a head", lambda x: x[0] != x[-1]),
    ("either first heads or second heads, but not both", lambda x: x[0] != x[1]),
    ("first heads iff second tails", lambda x: x[0] != x[1]),
    ("first heads if and only if second heads", lambda x: x[0] == x[1]),
    ("first tails only if second heads", lambda x: x[0] or x[1]),
    ("at least one head unless the third coin shows tails", lambda x: sum(x) >= 1 and x[2]),
    ("at most 2 tails, except when second heads", lambda x: sum(x) >= 1 and not x[1]),
    ("first heads or second tails and not third heads", lambda x: x[0] or (not x[1] and not x[2])),
    ("(first heads or second tails) and not third heads", lambda x: (x[0] or not x[1]) and not x[2]),
    ("(exactly one head or all tails) unless (first tails and third heads)",
     lambda x: sum(x) <= 1 and not (not x[0] and x[2])),
])
def test_all_outcomes(expression, predicate):
    tree = json.loads(json.dumps(parse_event(expression, 3)))
    assert tree["span"] == [0, len(expression)]
    for outcomes in itertools.product((0, 1), repeat=3):
        assert evaluate_event(tree, outcomes) is bool(predicate(outcomes))


def test_spans_reference_original_multiline_text():
    expression = "  Exactly TWO outcomes are heads\n  or ALL three outcomes are HEADS  "
    tree = parse_event(expression, 3)
    assert tree["op"] == "or"
    assert expression[slice(*tree["span"])] == expression.strip()
    assert [expression[slice(*arg["span"])] for arg in tree["args"]] == [
        "Exactly TWO outcomes are heads", "ALL three outcomes are HEADS",
    ]
    assert sum(evaluate_event(tree, x) for x in itertools.product((1, 0), repeat=3)) == 4


def test_positional_restriction_changes_the_event():
    tree = parse_event("at least two outcomes are heads\nand the first coin is a tail", 3)
    assert [x for x in itertools.product((1, 0), repeat=3) if evaluate_event(tree, x)] == [(0, 1, 1)]


def test_explicit_parentheses_visible_on_exact_subexpressions():
    text = "(first tails only if second heads) unless (an even number of heads)"
    tree = parse_event(text, 3)
    assert "grouped" not in tree
    left, right = tree["args"]
    assert left["grouped"] is right["grouped"] is True
    assert text[slice(*left["span"])] == "(first tails only if second heads)"
    assert text[slice(*right["span"])] == "(an even number of heads)"
    assert all("grouped" not in child for child in left["args"])
    assert "grouped" not in parse_event("first tails only if second heads", 3)


@pytest.mark.parametrize(("expression", "residual"), [
    ("at most two heads conditional on noise  ", "conditional on noise"),
    ("all heads and the fourth coin is tails", "fourth"),
    ("first heads or third tails except on Fridays", "except on Fridays"),
    ("the first coin is heads  @  second tails", "@  second tails"),
    ("exactly two heads and a duplicate occurs", "a duplicate occurs"),
    ("exactly four heads", "four"),
    ("all five outcomes are heads", "five"),
    ("at least twoheads", "twoheads"),
    ("no fewer than several heads", "several heads"),
    ("an odd number of heads modulo three", "modulo three"),
    ("exactly 2.5 heads", ".5 heads"),
    ("first heads only if second tails only if third heads", "only if third heads"),
    ("first heads or second heads xor third tails", "xor third tails"),
    ("the 3nd coin is heads", "3nd coin is heads"),
    ("neither first heads or second tails", "or second tails"),
    ("exactly one head or   ", ""),
    ("(all tails", ""),
    ("  ", ""),
])
def test_rejects_partial_events_at_original_offsets(expression, residual):
    from paperstudio.docgraph.semantics import ParseError

    with pytest.raises(ParseError) as caught:
        parse_event(expression, 3)
    start = expression.index(residual) if residual else len(expression)
    assert (caught.value.start, caught.value.end) == (start, start + len(residual))


def test_counts_and_malformed_depth():
    from paperstudio.docgraph.semantics import ParseError

    assert parse_number("  NINETY-nine ") == 99
    assert parse_number("twenty one") == 21
    assert parse_number("04") == 4
    tree = parse_event("exactly twenty-one tails", 22)
    assert evaluate_event(tree, (1,) + (0,) * 21)
    with pytest.raises(ParseError):
        parse_event("not " * 300 + "first heads", 3)
    with pytest.raises(ParseError):
        parse_event("(" * 256, 3)
    for invalid in ("four or five", "-3", "1.5", "2nd", "all", "twenty - one"):
        with pytest.raises(ParseError):
            parse_number(invalid)
