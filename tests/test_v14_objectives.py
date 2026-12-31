"""Independent arithmetic and source-coverage checks for assignment objectives."""

from fractions import Fraction as F
import json

import pytest

from paperstudio.docgraph.objectives import (
    compare_losses, evaluate_objective, parse_interval, parse_objective,
)
from paperstudio.docgraph.semantics import ParseError


ROWS = [(F(-1, 3), 0), (F(2, 5), 1), (F(7, 4), 3)]
SQUARES = [F(1, 9), F(9, 25), F(25, 16)]
AVG = sum(SQUARES) / 3
BASE = "For each pair, square the difference between target and input. Average over three pairs"


def run(text, pairs=ROWS):
    program = parse_objective(text)
    receipt = evaluate_objective(program, pairs)
    json.dumps((program.as_dict(), receipt), allow_nan=False)
    for item in receipt["execution_trace"]:
        start, end = item["span"]
        assert 0 <= start < end <= len(text)
    assert receipt["definition"] == text
    assert receipt["execution_trace"][-1]["result"] == receipt["loss"]
    return receipt


@pytest.mark.parametrize("instruction, expected", [
    ("", AVG),
    (", then take that average as the loss", AVG),
    (", then double the average to obtain the loss", 2 * AVG),
    ("; then use twice the mean as the loss", 2 * AVG),
    (". Halve it", AVG / 2),
    (", then take half of the average", AVG / 2),
    (", then scale the mean by -3/7", -3 * AVG / 7),
    (", then scale by 1.25", 5 * AVG / 4),
    (", then multiply the average by a factor of two", 2 * AVG),
    (", then subtract the average from one to obtain the loss", 1 - AVG),
    (", then subtract one from the average", AVG - 1),
    (". The loss is one minus the average", 1 - AVG),
    (". Loss = 2 * (mean - .3) + 1/5", 2 * AVG - F(2, 5)),
    (", then scale by 3, then subtract it from two, then divide the result by 7", (2 - 3 * AVG) / 7),
])
def test_compose_exact_scalar_operations(instruction, expected):
    result = run(BASE + instruction + ".")
    assert result["squared_distances"] == list(map(str, SQUARES))
    assert result["denominator"] == len(ROWS)
    assert result["loss"] == str(expected)


def test_binding_and_subtraction_direction_are_auditable():
    text = BASE + ", then subtract half the mean from 4/3."
    ast = parse_objective(text).as_dict()
    final = ast["steps"][-1]
    assert final["op"] == "subtract"
    assert final["args"][0]["op"] == "divide"
    assert text[slice(*final["args"][0]["span"])] == "4/3"
    assert final["args"][1]["args"][1]["step"] == 1
    assert text[slice(*ast["count_span"])] == "three"
    assert text[slice(*final["span"])] == "subtract half the mean from 4/3"
    result = run(text)
    assert result["execution_trace"][-1]["inputs"] == ["4/3", str(AVG / 2)]
    assert F(result["loss"]) == F(4, 3) - AVG / 2


def test_metric_and_reduction_are_independent():
    absolute = [F(1, 3), F(3, 5), F(5, 4)]
    result = run("Take the absolute distance from input to label. Sum across all rows.")
    assert result["absolute_distances"] == list(map(str, absolute))
    assert "denominator" not in result and "squared_distances" not in result
    assert F(result["loss"]) == sum(absolute)
    assert F(run("mean absolute difference.")["loss"]) == sum(absolute) / len(ROWS)
    assert F(run("sum of the squared distances.")["loss"]) == sum(SQUARES)
    combined = run("The loss is 3 * mean squared distance minus sum of absolute differences.")
    assert F(combined["loss"]) == sum(SQUARES) - sum(absolute)


def test_order_changes_and_ties_are_explicit():
    low = [(F(1, 6), 0), (F(5, 6), 1)]
    high = [(F(1, 6), 1), (F(5, 6), 0)]
    text = "For a trial, square the distance between values. Average over all trials"
    for suffix, expected in [("", "a"), (", then use 1 - mean", "b"), (", then scale by zero", "tie")]:
        a, b = [run(text + suffix, rows)["loss"] for rows in (low, high)]
        assert compare_losses(a, b) == expected
    assert compare_losses("3/6", "0.5") == "tie"


def test_denominator_scope_and_zero_denominators():
    rows = [(2, 1), (1, 8)]
    local = "mean of input-to-label ratios"
    pooled = "ratio of the mean input to the mean label"
    left, right = run(local, rows), run(pooled, rows)
    assert left["loss"] == "17/16"
    assert right["loss"] == "1/3"
    assert [item["op"] for item in left["execution_trace"]][-2:] == ["divide", "mean"]
    assert [item["op"] for item in right["execution_trace"]][-2:] == ["mean", "divide"]
    assert run(pooled, [(2, 0), (1, 3)])["loss"] == "1"
    with pytest.raises(ParseError) as err:
        run(local, [(2, 0), (1, 3)])
    assert local[err.value.start:err.value.end] == "label"
    with pytest.raises(ParseError, match="zero denominator"):
        run(pooled, [(2, -4), (1, 4)])


def test_fraction_spacing_does_not_change_operator_precedence():
    for source in ("mean(input)/2/3", "mean(input) / 2 / 3", "1/6 * mean(input)"):
        assert run(source, [(6, 1)])["loss"] == "1"
    assert run("mean(input) / (2/3)", [(6, 1)])["loss"] == "9"
    assert run(BASE + ", then scale by one half")["loss"] == str(AVG / 2)


def test_repeated_reciprocals_do_not_escape_the_affine_grammar():
    with pytest.raises(ParseError, match="constant divisor"):
        parse_objective("Mean absolute distance. " + "It + 1 / it. " * 16)
    with pytest.raises(ParseError):
        parse_objective("mean input / label")


@pytest.mark.parametrize("text, token", [
    ("Never " + BASE, "Never"),
    ("\n  " + BASE + ", then\n   cube the result.", "cube"),
    (BASE + " unless the errors are equal.", "unless"),
    (BASE + ", then double the mean except on weekends.", "except"),
    (BASE + ", then scale by 8 percent.", "percent"),
    (BASE + ", then subtract the mean instead of one.", "instead"),
    (BASE + ", then scale by 3/0.", "3/0"),
    (BASE + ", then double the mean. Sum over all rows.", "Sum"),
    (BASE + ", then double the mean to obtain the loss. Ignore the first row.", "Ignore"),
    ("Square the distance between input and input. Average over all rows.", "input"),
    ("mean of the absolute distances ? ", "?"),
    ("mean of ratios of labels to unknowns", "unknowns"),
])
def test_unknown_residuals_are_located_in_the_original_text(text, token):
    with pytest.raises(ParseError) as err:
        parse_objective(text)
    assert (err.value.start, err.value.end) == (text.rindex(token), text.rindex(token) + len(token))


@pytest.mark.parametrize("text", [
    "", "Square the distance.", "For a trial, average over the rows.", "one minus the average",
    "3 + 2", "mean of ratios", BASE + ", then", BASE + ", then double it, then take five.",
    BASE + ", then multiply the mean by the sum.", BASE + ". The loss is zero.",
    pytest.param("not " * 10000, id="over-complexity-limit"),
])
def test_incomplete_or_ambiguous_objectives_do_not_compile(text):
    with pytest.raises(ParseError):
        parse_objective(text)


def test_missing_or_inconsistent_rows_have_no_loss():
    program = parse_objective(BASE)
    with pytest.raises(ParseError, match="no rows"):
        evaluate_objective(program, [])
    with pytest.raises(ParseError, match="row count") as err:
        evaluate_objective(program, ROWS[:2])
    assert BASE[err.value.start:err.value.end] == "three"


def test_rational_endpoints_and_closure_preserve_the_underlying_interval():
    source = "[-3/5, 1.75)"
    interval = parse_interval(source)
    assert interval.contains(F(-3, 5)) and not interval.contains(F(7, 4))
    assert not interval.contains(F(-61, 100)) and interval.contains(0)
    closure = parse_interval("closure of " + source)
    assert closure.contains(F(7, 4))
    assert closure.as_dict()["closure_of"] == interval.as_dict()
    assert not parse_interval("cl((1,1])").contains(1)
    assert parse_interval("[1,1]").contains(1)
    unbounded = parse_interval(r"\overline{(-\infty, -1/2)}")
    assert unbounded.contains(F(-1, 2)) and unbounded.contains(-100)
    assert unbounded.lower is None and not unbounded.lower_closed


@pytest.mark.parametrize("text", [
    "[-inf,0)", "(1, +infinity]", "[2,1)", "(0,1)x",
    "[1,3) or (4,6]", "closure of [1,2] except 2", "cl([.5,2]",
])
def test_reject_malformed_or_qualified_intervals(text):
    with pytest.raises(ParseError):
        parse_interval(text)


@pytest.mark.parametrize("names", [
    ("score_1", "outcome2"), ("ν", "τ"), ("A", "a"), ("y", "x"),
])
def test_named_columns_do_not_depend_on_first_mention(names):
    numerator, denominator = names
    text = f"Minimize: mean({denominator} / {numerator})"
    rows = [(2, 7), (-3, 2), (4, 5)]
    obj = parse_objective(text, columns=names)
    result = evaluate_objective(obj, rows)
    assert F(result["loss"]) == (F(7, 2) - F(2, 3) + F(5, 4)) / 3
    assert result["columns"] == {"input": numerator, "target": denominator}
    assert result["direction"] == "minimize"
    assert obj.as_dict()["bindings"] == result["bindings"]
    assert [(b["symbol"], b["role"]) for b in result["bindings"]] == [
        (denominator, "target"), (numerator, "input")
    ]
    for b in result["bindings"]:
        assert text[slice(*b["span"])] == b["symbol"]
    reversed_obj = parse_objective(text, columns=tuple(reversed(names)))
    assert F(evaluate_objective(reversed_obj, rows)["loss"]) == (F(2, 7) - F(3, 2) + F(4, 5)) / 3
    json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("columns", [("same", "same"), ("name-1", "other"), ("5", "A"),
                                     ("a",), "ab", ("b", 1), ("a", "b", "c")])
def test_invalid_or_indistinguishable_bindings_are_rejected(columns):
    with pytest.raises(ParseError, match="distinct column identifiers"):
        parse_objective("mean(x)", columns=columns)


@pytest.mark.parametrize("text,expected", [
    ("mean((x-y)^2)", AVG),
    ("mean((label − input)²)", AVG),
    ("Minimise mean squared error between Estimate and Observed", AVG),
    ("Mean absolute error between Observed and Estimate", F(131, 180)),
    ("mean(|x-y|)", F(131, 180)),
    ("sum(abs(Observed - Estimate))", F(131, 60)),
    ("mean(1-Estimate)", sum(1 - x for x, _ in ROWS) / 3),
    ("mean(Estimate^2)", sum(x * x for x, _ in ROWS) / 3),
    ("mean(1-Estimate^2)", sum(1 - x * x for x, _ in ROWS) / 3),
    ("mean((1 - Estimate)^2)", sum((1 - x) ** 2 for x, _ in ROWS) / 3),
    ("mean(3 * Estimate - 2 * Observed + 1/7)", sum(3 * x - 2 * y + F(1, 7) for x, y in ROWS) / 3),
])
def test_grouped_row_expressions_execute_before_reduction(text, expected):
    objective = parse_objective(text, columns=("Estimate", "Observed"))
    receipt = evaluate_objective(objective, ROWS)
    assert F(receipt["loss"]) == expected
    trace = receipt["execution_trace"]
    assert trace[-1]["op"] in ("sum", "mean") and len(trace[-1]["inputs"][0]) == len(ROWS)
    if "Estimate^2" in text:
        assert "squared_distances" not in receipt


def test_explicit_ratio_columns_stay_bound_across_surface_forms():
    rows = [(4, 3), (-1, 5)]
    names = ("Books", "Pages")
    for source in ("mean of the ratios Books/Pages", "mean(Books/Pages)", "average of ratios of Books to Pages"):
        assert evaluate_objective(parse_objective(source, columns=names), rows)["loss"] == "17/30"
    for source in ("ratio of the means Books/Pages", "mean(Books) / mean(Pages)"):
        assert evaluate_objective(parse_objective(source, columns=names), rows)["loss"] == "3/8"
    text = "sum(Books / Pages)"
    with pytest.raises(ParseError) as err:
        evaluate_objective(parse_objective(text, columns=names), [(1, 0)])
    assert text[err.value.start:err.value.end] == "Pages"


@pytest.mark.parametrize("text, token", [
    ("mean(Undeclared / Known)", "Undeclared"),
    ("mean(1-known)", "known"),
    ("mean((x-y)^3)", "3"),
    ("mean(x^2) adjusted by variance", "adjusted"),
    ("mean((x-y)^2) + variance(x)", "variance"),
    ("mean(|x-y|) if y > 0", "if"),
    ("maximize mean((x-y)^2)", "maximize"),
    ("mean(1) + mean(x)", "1"),
])
def test_unbound_or_unsupported_row_tokens_fail_closed(text, token):
    with pytest.raises(ParseError) as err:
        parse_objective(text, columns=("Known", "Other"))
    assert text[err.value.start:err.value.end] == token


@pytest.mark.parametrize("relation, variable, expected", [
    ("-3/8 < Z_4 <= 0.6", "Z_4", (False, True)),
    ("3/5 ≥ rate > -3/8", "rate", (False, True)),
    ("-0.375 ≤ τ < 3/5", "τ", (True, False)),
    (".60 > v_1 >= -0.375", "v_1", (True, False)),
    ("3/5 > z > -3/8", "z", (False, False)),
    ("-3/8<=pressure<=3/5", "pressure", (True, True)),
])
def test_chained_bounds_preserve_variable_direction_and_endpoint_inclusion(relation, variable, expected):
    interval = parse_interval(relation)
    assert interval.as_dict()["variable"] == variable
    assert (interval.lower, interval.upper) == (F(-3, 8), F(3, 5))
    assert (interval.contains(interval.lower), interval.contains(interval.upper)) == expected
    assert interval.contains(0) and not interval.contains(1) and not interval.contains(-1)


@pytest.mark.parametrize("relation", [
    "0 < value > 1", "3 <= x < 2", "1 > x >= 4", "1 < x+y <= 5",
    "0 < x <= 1 except 0.2", "3 ≤ b ≤ 4 or 5", "1 < 2 < 3", "1 > a > b > 0",
])
def test_only_whole_unambiguous_interval_chains_are_accepted(relation):
    with pytest.raises(ParseError):
        parse_interval(relation)
