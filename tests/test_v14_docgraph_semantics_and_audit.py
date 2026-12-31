"""Held-out, generated semantics checks. Run with pytest -q -s to see counts.

The oracle, fixture generators and denominator policy were frozen together
before inspecting the implementation. Adapters follow the marked boundary.
"""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
import json
import re

import pytest


@dataclass(frozen=True)
class Trial:
    name: str
    kind: str
    inputs: tuple
    expected: object


def _trials():
    # Five tosses give binomial coefficients 1,5,10,10,5,1. A necessary
    # condition alone does not specify which qualifying outcomes to accept.
    for name, condition, count in (
        ("range", "iff at least two heads and at most three heads", 20),
        ("reorder", "iff at most three heads and at least two heads", 20),
        ("enumerate", "iff exactly two heads or exactly three heads", 20),
        ("union", "iff at least two heads or at most three heads", 32),
        ("intersection", "iff exactly two heads and exactly three heads", 0),
        ("necessary", "only if exactly two heads or exactly three heads", None),
        ("sparse", "iff exactly two heads or exactly four heads", 15),
        ("sparse-reverse", "iff exactly four heads or exactly two heads", 15),
        ("sparse-necessary", "only if exactly two heads or exactly four heads", None),
    ):
        prompt = f"Toss five independent fair coins. Accept {condition}."
        yield Trial(name, "rule", (prompt,), None if count is None else str(Fraction(count, 32)))

    # Unequal denominators ensure the order of division and averaging matters.
    for name, data, pooled, per_item in (
        ("a", ((3, 2), (8, 4), (10, 5)), "21/11", "11/6"),
        ("b", ((5, 6), (1, 3), (2, 3)), "2/3", "11/18"),
    ):
        for form, expr, expected in (
            ("pooled", "mean(input) / mean(label)", pooled),
            ("per-item", "mean(input / label)", per_item),
        ):
            yield Trial(f"{form}-{name}", "objective", (expr, data), expected)

    # Probe the two endpoints independently as well as the interior and exterior.
    for name, interval, lo, hi in (
        ("open", "(2,7)", False, False),
        ("closure", r"\overline{(2,7)}", True, True),
        ("left", "[2,7)", True, False),
        ("right", "(2,7]", False, True),
        ("closed", "[2,7]", True, True),
    ):
        yield Trial(name, "interval", (interval, (1, 2, 4, 7, 8)), (False, lo, True, hi, False))

    for name, first, second in (
        ("bar", r"\overline{(2,7)}", "(2,7)"),
        ("complement", "1-x", "x"),
        ("endpoint", "[2,7)", "[2,7]"),
        ("lower", r"\int_{2}^{7} t\,dt", r"\int_{3}^{7} t\,dt"),
        ("upper", r"\int_{2}^{7} t\,dt", r"\int_{2}^{6} t\,dt"),
        ("reverse", r"\int_{2}^{7} t\,dt", r"\int_{7}^{2} t\,dt"),
    ):
        yield Trial(f"{name}-drop", "integrity", (first, second), True)
        yield Trial(f"{name}-add", "integrity", (second, first), True)
        yield Trial(f"{name}-same", "integrity", (first, first), False)

    for variable in ("u", "z"):
        for macro in (False, True):
            formula = rf"g({variable})=1-{variable}"
            body = rf"g({variable})=\residue{{{variable}}}" if macro else formula
            tex = (
                "\\documentclass{article}\n"
                "\\newcommand{\\residue}[1]{1-#1}\n"
                "\\begin{document}\n\\begin{equation}\n"
                + body + "\n\\end{equation}\n\\end{document}\n"
            )
            yield Trial(f"source-{variable}-{macro}", "source", (tex,), formula)

    for closed in (False, True):
        for swap in (False, True):
            left = r"A=\overline{(2,7)}" if closed else "A=(2,7)"
            right = "B=1-x"
            expected = (right, left) if swap else (left, right)
            yield Trial(f"columns-{closed}-{swap}", "pdf", (closed, swap), expected)


TRIALS = tuple(_trials())


def _two_columns(fitz, closed, swap):
    # Emit the right column first. Neither stream order nor a merged baseline
    # suffices to recover the pair. The bar is a vector, never a text token.
    with fitz.open() as doc:
        page = doc.new_page(width=612, height=792)
        for i in (1, 0):
            x, y, size = (385 if i else 68), 190, 16
            is_interval = i == int(swap)
            text = "A=(2,7)" if is_interval else "B=1-x"
            page.insert_text((x, y), text, fontname="tiro", fontsize=size)
            if closed and is_interval:
                start = x + fitz.get_text_length("A=", fontname="tiro", fontsize=size)
                end = x + fitz.get_text_length(text, fontname="tiro", fontsize=size)
                page.draw_line((start, y - 13), (end, y - 13), width=0.7)
        return doc.tobytes()


@dataclass(frozen=True)
class Observation:
    answer: object
    rationale: bool


def _score(observations):
    """None denotes abstention. Zero, False and empty outputs are claims."""
    counts = Counter()
    for trial in TRIALS:
        obs = observations[trial.name]
        correct = obs.answer == trial.expected
        counts["all"] += 1
        counts["answerable"] += trial.expected is not None
        counts["answered"] += obs.answer is not None
        counts["exact"] += correct and trial.expected is not None
        counts["false_confidence"] += not correct and obs.answer is not None
        counts["false_abstention"] += obs.answer is None and trial.expected is not None
        counts["joint"] += correct and obs.rationale
    return {
        "exact_recall": (counts["exact"], counts["answerable"]),
        "false_confidence": (counts["false_confidence"], counts["answered"]),
        "false_confidence_all": (counts["false_confidence"], counts["all"]),
        "false_abstention": (counts["false_abstention"], counts["answerable"]),
        "joint_answer_rationale": (counts["joint"], counts["all"]),
    }


# END FROZEN ORACLE


def test_oracle_digest():
    from hashlib import sha256
    from pathlib import Path

    boundary = b"# END FROZEN ORACLE\n"
    prefix = Path(__file__).read_bytes().replace(b"\r\n", b"\n").partition(boundary)[0]
    assert sha256(prefix + boundary).hexdigest() == (
        "9d4399613a5ca1d08701e8b92cf1b2898189a8bb79051fd6894c333fd966f34f"
    )


def _rule(text):
    from paperstudio.docgraph.blind_adapter import read_rule

    result = read_rule(text)
    answer = result.get("probability")
    reason = result.get("reason", "").lower()
    trace = result.get("execution_trace", [])
    if "only if" in text:
        return Observation(answer, (
            result.get("status") == "EXTRACTION_FAILED" and "sufficient" in reason
            and "only if" in result.get("unparsed_residual", "") and not result.get("ast")
            and text[slice(*result["unparsed_span"])] == result["unparsed_residual"]
        ))
    ast = result.get("ast") or {}
    op = "and" if " and " in text else "or"
    # Replay each count class. Equal probabilities need not imply equal events.
    words = {"two": 2, "three": 3, "four": 4}
    clauses = [(cmp, words[n]) for cmp, n in re.findall(r"(exactly|at least|at most) (\w+) heads", text)]
    observed = [(a["comparator"], a["k"]) for a in ast.get("args", []) if a.get("face") == "heads"]
    rows = []
    for h, multiplicity in enumerate((1, 5, 10, 10, 5, 1)):
        bits = [{"exactly": h == k, "at least": h >= k, "at most": h <= k}[cmp] for cmp, k in clauses]
        rows.append((h, multiplicity, all(bits) if op == "and" else any(bits)))
    replay = sorted((r["free_heads"], r["multiplicity"], r["accepted"]) for r in trace)
    contradictory = not any(row[2] for row in rows)
    ok = (result.get("status") != "MEASURED" and "contradict" in reason) if contradictory else (
        result.get("status") == "MEASURED" and not result["unparsed_residual"]
        and tuple(result["consumed_span"]) == (0, len(text))
    )
    return Observation(answer, (
        ok and op == ast.get("op") and clauses == observed and rows == replay
        and result["sample_space"] == 32 and all(not row["fixed_bits"] for row in trace)
    ))


def _objective(expr, data):
    from paperstudio.docgraph.objectives import parse_objective, evaluate_objective

    pairs = [(Fraction(x), Fraction(y)) for x, y in data]
    obj = parse_objective(expr)
    result = evaluate_objective(obj, pairs)
    trace = result["execution_trace"]
    xs, ys = zip(*pairs)
    inputs, targets = list(map(str, xs)), list(map(str, ys))
    numer = ("input", [], inputs)
    denom = ("target", [], targets)
    quotient = result.get("loss")
    if expr.startswith("mean(input)"):
        a, b = str(sum(xs) / len(xs)), str(sum(ys) / len(ys))
        expected = [numer, ("mean", [inputs], a), denom, ("mean", [targets], b),
                    ("divide", [a, b], quotient)]
    else:
        ratios = [str(x / y) for x, y in pairs]
        expected = [numer, denom, ("divide", [inputs, targets], ratios), ("mean", [ratios], quotient)]
    return Observation(result.get("loss"), (
        [(r["op"], r["inputs"], r["result"]) for r in trace] == expected
        and tuple(trace[-1]["span"]) == (0, len(expr))
    ))


def _interval(expr, probes):
    from paperstudio.docgraph.objectives import parse_interval

    interval = parse_interval(expr)
    answer = tuple(interval.contains(Fraction(x)) for x in probes)
    expected = {
        "lower": "2", "upper": "7",
        "lower_closed": expr.startswith(("[", "\\")), "upper_closed": expr.endswith(("]", "}")),
    }
    if expr.startswith("\\"):
        expected["closure_of"] = dict(expected, lower_closed=False, upper_closed=False)
    return Observation(answer, interval.as_dict() == expected)


def _integrity(raw, observed):
    from paperstudio.docgraph.math_check import check_math_integrity

    check = check_math_integrity(raw, observed)
    answer = {"EVIDENCE_CONFLICT": True, "MEASURED": False}.get(check["status"])
    expected = set()
    if raw != observed:
        if raw.startswith(r"\int"):
            left, right = re.findall(r"\d+", raw), re.findall(r"\d+", observed)
            if left[0] != right[0]:
                expected.add("subscript_order_drift")
            if left[1] != right[1]:
                expected.add("exponent_order_drift")
        elif r"\overline" in raw + observed:
            expected.add("overline_order_drift")
        else:
            expected.add("math_token_mismatch")
    return Observation(answer, (
        check["compared"] and bool(check["structure"]) and not check["unverified"]
        and "".join(check["raw_tokens"]) == raw and "".join(check["observed_tokens"]) == observed
        and set(check["conflicts"]) == expected
    ))


def _pdf(closed, swap):
    fitz = pytest.importorskip("pymupdf")
    from paperstudio.docgraph.spatial_math import reconstruct_page

    with fitz.open(stream=_two_columns(fitz, closed, swap), filetype="pdf") as doc:
        items = sorted(reconstruct_page(doc[0]), key=lambda eq: eq["bbox"][0])
    if not items or any(eq["review_reasons"] for eq in items):
        return Observation(None, False)
    answer = tuple("".join(eq["latex"].split()).replace("−", "-") for eq in items)
    justified = (
        len(items) == 2 and items[0]["bbox"][2] < 306 < items[1]["bbox"][0]
        and all(eq["tree"] and eq["evidence"]["glyph_indices"] for eq in items)
        and all([r["kind"] for r in eq["evidence"]["rules"]] ==
                (["overline"] if closed and i == int(swap) else [])
                for i, eq in enumerate(items))
    )
    return Observation(answer, justified)


def _source(tex, directory):
    fitz = pytest.importorskip("pymupdf")
    from paperstudio.docgraph import extract_document

    entry = directory / "article.tex"
    entry.write_bytes(tex.encode())
    symbol = re.search(r"g\((\w)\)", tex)[1]
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((260, 245), f"g({symbol})=1-{symbol}", fontsize=14, fontname="tiro")
        graph = extract_document(doc.tobytes(), tex_path=entry, ocr=False)
    evidence = graph.source_evidence
    if evidence["status"] != "MEASURED":
        return Observation(None if evidence["status"] == "EXTRACTION_FAILED" else "conflict", False)
    match, = evidence["matches"]
    check = match["math_check"]
    answer = "".join(check["raw_tokens"]).strip()
    anchor, = match["source_spans"]
    start, end = anchor["source_char_span"]
    body = tex.split("\\begin{equation}\n")[1].split("\n")[0]
    definitions = [evidence["macro_definitions"][i]["name"] for i in anchor["macro_definitions"]]
    return Observation(answer, (
        tex[start:end] == body and definitions == (["residue"] if "\\" in body else [])
        and check["status"] == "MEASURED" and not check["conflicts"]
        and "".join(check["observed_tokens"]).strip() == answer and bool(match["bbox"])
    ))


@pytest.fixture(scope="module")
def observe(tmp_path_factory):
    from functools import cache

    @cache
    def run(trial):
        if trial.kind == "source":
            return _source(*trial.inputs, tmp_path_factory.mktemp("source"))
        adapter = {"rule": _rule, "interval": _interval, "integrity": _integrity,
                   "objective": _objective, "pdf": _pdf}[trial.kind]
        return adapter(*trial.inputs)

    return run


@pytest.mark.parametrize("trial", TRIALS, ids=lambda trial: trial.name)
def test_held_out_semantics(trial, observe):
    # The product contract explicitly requires withholding contradictory rules.
    # The frozen mathematical oracle instead gives their empty event mass zero.
    expected = None if trial.name == "intersection" else trial.expected
    assert observe(trial) == Observation(expected, True)


def test_audit_totals(observe):
    observations = {trial.name: observe(trial) for trial in TRIALS}
    raw = _score(observations)
    # Keep both scores visible. Reclassifying exactly one zero-probability
    # event as unanswerable changes no model output or other reference.
    obs = observations["intersection"]
    withheld, zero = obs.answer is None, obs.answer == "0"
    contract = dict(raw)
    for metric, change in (
        ("exact_recall", -zero), ("false_abstention", -withheld),
        ("false_confidence", zero), ("false_confidence_all", zero),
        ("joint_answer_rationale", (withheld - zero) * obs.rationale),
    ):
        n, d = raw[metric]
        contract[metric] = (n + change, d - (metric in ("exact_recall", "false_abstention")))
    print(json.dumps({"mathematical": raw, "abstention_contract": contract}, sort_keys=True))
    assert contract["false_confidence"][0] == 0
    assert contract["joint_answer_rationale"] == (len(TRIALS), len(TRIALS))


# Fresh, post-implementation checks, reported separately from the frozen set.
@pytest.mark.parametrize(("expression", "expected", "ops"), [
    ("ratio of the mean of labels to the mean of inputs", "8/17", ["mean", "mean", "divide"]),
    ("mean of label-to-input ratios", "59/80", ["divide", "mean"]),
])
def test_reverse_ratio_holdout(expression, expected, ops):
    from paperstudio.docgraph.objectives import evaluate_objective
    from paperstudio.docgraph.semantics import read_objective

    # A zero target is valid here. Reversing the operand order would divide by zero.
    rows = [(Fraction(x), Fraction(y)) for x, y in ((4, 5), (6, 9), (14, 0), (10, 2))]
    obj, receipt = read_objective(expression)
    assert receipt["status"] == "MEASURED" and not receipt["unparsed_residual"]
    assert receipt["consumed_span"] == [0, len(expression)]
    result = evaluate_objective(obj, rows)
    assert result["loss"] == expected
    trace = result["execution_trace"]
    assert [step["op"] for step in trace if step["op"] in {"divide", "mean"}] == ops
    assert [step["op"] for step in trace if step["op"] in {"input", "target"}] == ["target", "input"]
    assert trace[-1]["result"] == expected


@pytest.mark.parametrize(("expression", "members"), [
    ("(-3/2,5/4)", (False, False, True, False, False)),
    (r"\overline{(-3/2,5/4)}", (False, True, True, True, False)),
    (r"\overline{[5/4,5/4)}", (False, False, False, False, False)),
    (r"\overline{[5/4,5/4]}", (False, False, False, True, False)),
])
def test_fractional_closure_holdout(expression, members):
    from paperstudio.docgraph.objectives import parse_interval

    domain = parse_interval(expression)
    probes = map(Fraction, ("-2", "-3/2", "0", "5/4", "2"))
    assert tuple(domain.contains(x) for x in probes) == members
    assert (domain.closure_of is not None) == expression.startswith("\\")
    if domain.closure_of:
        original = domain.closure_of
        assert (original.lower, original.upper) == (domain.lower, domain.upper)
        assert (original.lower_closed, original.upper_closed) == ("[" in expression, "]" in expression)
