"""Claim preservation under additive examples, partial deletion and paraphrase."""

import pytest

from paperstudio.guard import guard_change
from paperstudio.models import Proposal


@pytest.mark.parametrize(("before", "after", "code"), [
    ("Accuracy was 90%.", "Error was 90%.", "metric_binding_drift"),
    ("ResNet 90%", "VGG 90%", "metric_binding_drift"),
    ("ResNet accuracy 90%", "VGG accuracy 90%", "metric_binding_drift"),
    ("Training accuracy improved.", "Accuracy improved.", "metric_qualifier_drift"),
    ("We evaluate on the training set.", "We evaluate on the test set.", "metric_qualifier_drift"),
    ("We test in-distribution.", "We test out-of-distribution.", "metric_qualifier_drift"),
    ("A causes B.", "B causes A.", "causality_drift"),
    ("A is sufficient for B.", "A is necessary for B.", "condition_drift"),
    ("We assume independence.", "We assume dependence.", "condition_drift"),
    ("If convex and smooth, it holds.", "If convex, it holds.", "condition_drift"),
    ("SGD with i.i.d. sampling converges.", "SGD converges.", "condition_drift"),
    ("On CIFAR-10, SGD achieves 90%.", "SGD achieves 90%.", "condition_drift"),
    ("Error drops by 5%.", "Error drops to 5%.", "metric_relation_drift"),
    ("Latency drops by 1.00 s.", "Latency drops to 1000 ms.", "metric_relation_drift"),
    ("Error drops by 5%. Cost drops to 7%.", "Error drops to 5%. Cost drops by 7%.",
     "metric_relation_drift"),
    ("A may work. B fails.", "A works. B may fail.", "certainty_drift"),
    ("A is 5 ms faster than B.", "C is 5 ms faster than B.", "comparison_binding_drift"),
    ("A takes 5 ms less than B. Accuracy 90%.", "B takes 5 ms more than A. Error 90%.",
     "metric_binding_drift"),
    ("模型不收敛。", "模型收敛。", "negation_drift"),
    ("这是非线性函数。", "这是线性函数。", "negation_drift"),
    ("效果无显著差异。", "效果有显著差异。", "negation_drift"),
    ("There is NO effect.", "There is an effect.", "negation_drift"),
    ("There are NO models.", "There are models.", "negation_drift"),
    ("It costs 10^{-5}.", "It costs 10^{-3}.", "math_symbol_drift"),
    ("It costs 10^{5} with $x$.", "It costs 10^{3} with $x$.", "math_symbol_drift"),
    ("For every map there exists a sample.", "For each sample there exists a short choice.",
     "quantifier_binding"),
    ("It holds for $x$ and fails for $y$.", "It holds for $y$ and fails for $x$.", "math_symbol_drift"),
    ("It holds for $x$ and fails for $y$.", "It fails for $x$ and holds for $y$.", "math_symbol_drift"),
    ("We do not observe an effect.", "", "negation_drift"),
    (r"A holds \cite{a}. B holds \cite{b}.", r"A still holds \cite{b}. B holds \cite{a}.",
     "citation_binding_drift"),
    ("A holds [@A]. B holds [@B].", "A still holds [@B]. B also holds [@A].", "citation_binding_drift"),
])
def test_changed_claim_with_same_tokens(before, after, code):
    result = guard_change(before, after)
    assert code in {c.code for c in result.checks if c.status == "BLOCK"}, result
    for check in result.checks:
        assert check.details["summary_en"] == check.message and check.message.isascii()
        assert check.details["summary_zh"].endswith("。")


@pytest.mark.parametrize(("before", "after", "code"), [
    ("Accuracy 90% and latency 5 ms.", "Accuracy 90 ms.", "unit_drift"),
    ("Latency 5 ms per image and accuracy 90%.", "Latency 5 ms per batch.", "denominator_drift"),
    ("Latency went from 5 to 10 ms. Accuracy 90%.", "Latency went from 10 to 5 ms.", "metric_relation_drift"),
    ("Accuracy 90% and latency 5 ms.", "Error 90%.", "metric_binding_drift"),
    ("Cost 5 ms. Latency 5 ms.", "Latency 5 kg.", "unit_drift"),
    ("Cost 5 kg. Latency 5 ms.", "Cost 5 ms.", "metric_binding_drift"),
])
def test_dropped_number_does_not_waive_retained_roles(before, after, code):
    result = guard_change(before, after)
    assert "number_removed" in {c.code for c in result.checks}, result
    assert code in {c.code for c in result.checks if c.status == "BLOCK"}, result


@pytest.mark.parametrize(("before", "after"), [
    ("Accuracy 90% and latency 5 ms.", "Accuracy 90%."),
    ("Cost 5 ms. Latency 5 ms.", "Latency 5 ms."),
    ("Latency 1000 ms. Accuracy 90%.", "Latency 1 s."),
])
def test_only_omitting_a_measurement_warns(before, after):
    result = guard_change(before, after)
    assert result.status == "WARN" and {c.code for c in result.checks} == {"number_removed"}, result


@pytest.mark.parametrize(("before", "after"), [
    ("Accuracy 90%.", "Accuracy 99%."),
    ("Accuracy 90%.", "Accuracy 90 ms. Cost 2 ms."),
    ("Accuracy 90%.", "Error 90%. Cost 2 ms."),
    ("Cost 5 ms per image.", "Cost 5 ms per batch. Take 2."),
    ("Cost 5 ms.", "Cost 6 ms. For example, take 5 ms."),
    ("$x+y$", "$x-y$"),
    ("$x+y$", "$x-y$ and $z=2$."),
    ("Take $x=2$.", "Take $z=3$."),
    ("Take $x$ twice, $x$.", "Take $x$ and $z$."),
])
def test_illustration_cannot_replace_measurements_or_formulas(before, after):
    proposal = Proposal(guard_exempt_intent="illustrative_toy_example")
    assert guard_change(before, after, proposal=proposal).status == "BLOCK"


def test_illustration_may_add_an_independent_example():
    proposal = Proposal(guard_exempt_intent="illustrative_toy_example")
    before = "Accuracy is 90%. Consider $x+y$."
    after = before + " For example, take $x=2$ and $y=3$."
    assert guard_change(before, after, proposal=proposal).status == "PASS"
    assert guard_change(before, after).status == "BLOCK"


@pytest.mark.parametrize(("before", "after"), [
    ("We did not replicate it.", "% We did not replicate it."),
    ("It works only if X holds.", "It works %only if X holds."),
    ("We found an effect.", "%We found an effect."),
    ("A holds.\nB fails.", "A holds.\n% B fails."),
    ("Claim % note\nClaim", "Claim % note\n%Claim"),
    ("Claim. % note", "% Claim. % note"),
])
def test_latex_comments_can_hide_claims_without_commands(before, after):
    result = guard_change(before, after, is_latex=True)
    assert "latex_comment_drift" in {c.code for c in result.checks if c.status == "BLOCK"}, result
    assert guard_change(before, after, is_latex=False).status == "PASS"


def test_unambiguous_comment_insertion_is_detected_in_auto_mode():
    assert guard_change("It works only if X holds.", "It works %only if X holds.").status == "BLOCK"


@pytest.mark.parametrize(("before", "after"), [
    ("Claim.", "Claim. % new editorial note"),
    ("A\nB", "A%\nB"),
    (r"Accuracy 90\%.", r"Accuracy was 90\%."),
    (r"\url{a%20b} Claim.", r"\url{c%20d} Claim."),
    (r"A. % old note", "A. % different note"),
])
def test_latex_comments_do_not_include_escaped_or_unrelated_text(before, after):
    assert guard_change(before, after, is_latex=True).status == "PASS"


@pytest.mark.parametrize(("before", "after"), [
    ("1 kg", "1000 g"), ("10 mm", "1 cm"), ("1 min", "60 s"), ("95%", "95 percent"),
    ("1.000000000000000000000000000001 min", "60.00000000000000000000000000006 s"),
    (r"$1\,\mathrm{kg}$", r"$1000\,\mathrm{g}$"),
    ("Under our framework, the method works.", "The method works."),
    ("We set up a lower bound.", "We establish a lower bound."),
    ("In some sense, it works.", "It works."),
    ("A is 5 ms faster than B.", "B is 5 ms slower than A."),
    ("A causes B.", "B is caused by A."),
    ("Training accuracy was 90%.", "Accuracy on the training set was 90%."),
    ("SGD with i.i.d. sampling.", "SGD with iid sampling."),
    ("We assume independence.", "We assume they are independent."),
    ("A may work. B fails.", "B fails. A may work."),
    ("It holds for $x$ and fails for $y$.", "It fails for $y$ and holds for $x$."),
    ("We use SS-NO.", "We use neural operators."),
    ("不仅有效，而且更快。", "有效且更快。"),
    ("不但有效，而且更快。", "有效且更快。"),
    ("不止一种情况。", "多种情况。"),
    ("不同方法。", "多种方法。"),
])
def test_unchanged_meaning_in_both_directions(before, after):
    for source, revision in ((before, after), (after, before)):
        result = guard_change(source, revision)
        assert result.status == "PASS", result
