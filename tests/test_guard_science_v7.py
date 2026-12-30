"""Regression checks for scientific claim preservation, including equivalent rewrites."""

import pytest

from paperstudio.guard import guard_change
from paperstudio.guard._science import citation_binding_changed, negation_binding_changed
from paperstudio.models import Proposal


@pytest.mark.parametrize(("before", "after", "code"), [
    ("It has higher training error.", "It has higher test error.", "metric_qualifier_drift"),
    ("The training-set loss is lower.", "The validation loss is lower.", "metric_qualifier_drift"),
    ("We report test accuracy of 89%.", "We report training accuracy of 89%.", "metric_qualifier_drift"),
    ("Work scales quadratically.", "Work scales linearly.", "complexity_drift"),
    ("Time is exponential.", "Time is polynomial.", "complexity_drift"),
    ("At least linear in n.", "At most linear in n.", "complexity_drift"),
    ("It grows logarithmically.", "It grows exponentially.", "complexity_drift"),
    ("Model A achieved 90%.", "Model B achieved 90%.", "metric_binding_drift"),
    ("Model A accuracy is 90%. Model B accuracy is 80%.",
     "Model B accuracy is 90%. Model A accuracy is 80%.", "metric_binding_drift"),
    ("Training error is 20%, test error is 10%.",
     "Test error is 20%, training error is 10%.", "metric_binding_drift"),
    ("Method Alpha achieves 89%.", "Method Beta achieves 89%.", "metric_binding_drift"),
    ("A outperforms B.", "B outperforms A.", "comparison_binding_drift"),
    ("A is faster than B.", "A is better than B.", "comparison_binding_drift"),
    ("Model Alpha outperforms Model Beta.", "Model Beta outperforms Model Alpha.",
     "comparison_binding_drift"),
    ("A takes 5 ms less than B.", "B takes 5 ms less than A.", "comparison_binding_drift"),
    ("$a_S$ smaller than $b_S$", "$b_S$ smaller than $a_S$", "comparison_binding_drift"),
    ("$a_{S}$ is smaller than $b_{S}$", "$b_{S}$ is smaller than $a_{S}$", "comparison_binding_drift"),
    ("foo_bar < baz_q", "baz_q < foo_bar", "operator_drift"),
    ("If it is smooth, SGD converges.", "SGD converges.", "condition_drift"),
    ("Only if X holds, Y holds.", "If X holds, Y holds.", "condition_drift"),
    ("Unless X holds, Y holds.", "If X holds, Y holds.", "condition_drift"),
    ("Convergence holds when X is bounded.", "Convergence holds.", "condition_drift"),
    ("Whenever noise is bounded, SGD converges.", "SGD converges.", "condition_drift"),
    ("Under convexity and i.i.d. sampling on CIFAR-10, SGD converges.", "SGD converges.", "condition_drift"),
    ("If A then B. If C then D.", "B. If C then D.", "condition_drift"),
    ("For every fixed map, there exists a sample.", "For every sample, there exists a map.",
     "quantifier_binding"),
    ("Each function admits some witness.", "Each witness admits some function.", "quantifier_binding"),
    ("The method may work.", "The method must work.", "certainty_drift"),
    ("1 s", "100 ms", "number_drift"),
    ("1 s per image", "1000 ms per batch", "denominator_drift"),
    ("It is 1 cm long.", "It is 3 cm long.", "number_drift"),
    (r"\node[draw=blue]{Cost 4 ms};", r"\node[draw=red]{Cost 5 ms};", "number_drift"),
    (r"\node[draw=gray!70] at (0,2) {Point (1, 2)};",
     r"\node[draw=red] at (1,1) {Point (1, 3)};", "number_drift"),
    (r"\node[draw=blue]{Diameter 3mm};", r"\node[draw=green]{Diameter 4mm};", "number_drift"),
    (r"\begin{enumerate}\item $x<y$\end{enumerate}",
     r"\begin{enumerate}[label=(\alph*)]\item $x>y$\end{enumerate}", "operator_drift"),
    (r"$2^{\lceil 2^{cd}\rceil}$", r"$2^{\lceil 2^{ce}\rceil}$", "math_symbol_drift"),
    (r"2^{\lceil 2^{cd}\rceil}", r"3^{\lceil 2^{cd}\rceil}", "math_symbol_drift"),
])
def test_unsupported_changes_block(before, after, code):
    result = guard_change(before, after)
    assert result.status == "BLOCK" and result.change_class == "UNSUPPORTED_DRIFT", result
    assert code in {c.code for c in result.checks if c.status == "BLOCK"}, result


@pytest.mark.parametrize(("before", "after"), [
    ("The zero vector.", "The all-zero vector."),
    ("Zero input.", "An all‑zero input."),
    ("The proof establishes that $x$ vanishes.", "In the proof, $x$ must vanish."),
    ("Then $M$ is fixed.", "Then $M$ must be fixed."),
    ("Here is the argument.", "We prove the result."),
    ("By definition $x$ is positive.", "By definition $x$ must be positive."),
    ("Runtime is linear.", "Runtime scales linearly."),
    ("The training error is 5%.", "The train error is 5%."),
    ("A takes 5 ms less than B.", "B takes 5 ms more than A."),
    ("A performs better than B.", "B performs worse than A."),
    ("A takes 1 s less than B.", "B takes 1000 ms more than A."),
    ("$a_S$ is smaller than $b_S$.", "$b_S$ is larger than $a_S$."),
    ("1 s", "1000 ms"),
    ("It takes 0.002 seconds per token.", "It takes 2 ms per token."),
    (r"The duration is $1\,\mathrm{s}$.", r"The duration is $1000\,\mathrm{ms}$."),
    (r"\begin{enumerate}\item Result.\end{enumerate}",
     r"\begin{enumerate}[label=(\alph*)]\item Result.\end{enumerate}"),
    (r"\node[anchor=east,draw=linkblue,inner sep=0.4cm]{Cost 5 ms};",
     r"\node[anchor=west,draw=gray!70,inner sep=5mm]{Cost 5 ms};"),
    (r"\node[anchor=east] at (0.4cm,2mm) {A};", r"\node[anchor=west] at (0.6cm,3mm) {A};"),
    ("Result.", r"\draw[gray!70,draw=linkblue] (0,0) -- (2,1); Result."),
    ("Result.", "Result. anchor=east, draw=linkblue, gray!70, 0.4cm, 3mm, 1em, 1ex"),
    (r"\tikzset{box/.style={draw=gray!70,minimum width=1em}}",
     r"\tikzset{box/.style={draw=linkblue,minimum width=2ex}}"),
    (r"\vspace{0.4cm}Result.", r"\vspace{3mm}Result."),
    ("Take $M$, $K$ and $S$. The values are 8 and 3.", "Take $S$, $M$ and $K$. The values are 8 and 3."),
    ("A converges; B does not converge.", "B does not converge; A converges."),
    (r"A holds \cite{x}. B holds \cite{y}.", r"B holds \cite{y}. A holds \cite{x}."),
    (r"Two sources \cite{x,y}.", r"Two sources \cite{y,x}."),
])
def test_equivalent_expression_is_preserved(before, after):
    for source, revised in ((before, after), (after, before)):
        result = guard_change(source, revised)
        assert result.status == "PASS", result


def test_repeating_nested_exponent_is_not_an_empirical_measurement():
    expression = r"$2^{\lceil 2^{cd}\rceil}$"
    source = f"The bound is {expression}."
    result = guard_change(source, f"{source} We use {expression} below.")
    assert result.status != "BLOCK"
    assert "number_drift" not in {check.code for check in result.checks}


@pytest.mark.parametrize("separator", ["; ", ". ", ", but ", " and ", "\n", "\n\n"])
@pytest.mark.parametrize("kind", ["replace", "move"])
def test_moving_negation_between_claims(separator, kind):
    before = f"A does not converge{separator}B converges."
    after = f"A converges{separator}B does not converge."
    assert negation_binding_changed(before, after)
    result = guard_change(before, after, proposal=Proposal(kind=kind))
    assert any(c.code == "negation_drift" and c.status == "BLOCK" for c in result.checks)


def test_moving_auxiliary_and_negation_preserves_tense_but_changes_polarity():
    assert negation_binding_changed("A did not improve. B improved.", "A improved. B did not improve.")


@pytest.mark.parametrize(("before", "after"), [
    (r"A holds \cite{a}. B holds \cite{b}.", r"A holds \cite{b}. B holds \cite{a}."),
    (r"X \citep[see]{aa} and Y \citet{bb}.", r"X \citep[see]{bb} and Y \citet{aa}."),
    ("A holds [@First]. B holds [@Second].", "A holds [@Second]. B holds [@First]."),
    (r"A \cite{a,b}; B \cite{c}.", r"A \cite{a,c}; B \cite{b}."),
])
def test_exchanged_supporting_references(before, after):
    assert citation_binding_changed(before, after)
    result = guard_change(before, after)
    assert any(c.code == "citation_binding_drift" and c.status == "BLOCK" for c in result.checks)


def test_scope_of_example_exemption():
    example = Proposal(guard_exempt_intent="illustrative_toy_example")
    before = "For illustration, take $x=2$."
    after = "For illustration, take $z=3$."
    assert guard_change(before, after).status == "BLOCK"
    assert guard_change(before, after, proposal=example).status == "BLOCK"
    assert guard_change(before, before + " Also take $z=3$.", proposal=example).status == "PASS"
    assert guard_change("Consider $x$.", "Consider $x$. For example, $x=3$.", proposal=example).status == "PASS"
    for unsafe in ["Now $z>3$.", "Now $z=3.", "Now $z=3$ does not hold."]:
        assert guard_change(before, unsafe, proposal=example).status == "BLOCK"


def test_only_globally_verified_substitutions_are_exempt():
    marked = Proposal(guard_exempt_intent="global_alpha_renaming")
    old, new = r"Let $x$ vary. Use $x_S$.", r"Let $z$ vary. Use $z_S$."
    assert guard_change(old, new, proposal=marked).status == "BLOCK"
    assert guard_change(old, new, verified_alpha={"x": "z"}).status == "BLOCK"
    assert guard_change(old, new, proposal=marked, verified_alpha={"x": "z"}).status == "PASS"
    # The other occurrence may be covered by a second proposal in the same node.
    partial = r"Let $z$ vary. Use $x_S$."
    assert guard_change(old, partial, proposal=marked, verified_alpha={"x": "z"}).status == "PASS"
    for unsafe in [r"Let $y$ vary. Use $z_S$.", r"Let $z$ vary. Use $z_{S+1}$.", new + " Cost: 3 GB."]:
        assert guard_change(old, unsafe, proposal=marked, verified_alpha={"x": "z"}).status == "BLOCK"


def test_uppercase_acronym_no_does_not_trigger_negation_drift() -> None:
    """Acronyms like SS-NO / NO (Neural Operator) must not trigger false negation_drift."""
    old = "SS-NO improves PDE accuracy compared to FNO and other neural operators."
    new = "The SS-NO model improves PDE accuracy compared to FNO and standard NO baselines."
    rep = guard_change(old, new)
    assert not any(c.code == "negation_drift" for c in rep.checks)
    # Genuine lowercase or sentence-initial negation still triggers BLOCK
    flipped = "There is no improvement from SS-NO over FNO."
    rep_flip = guard_change(old, flipped)
    assert any(c.code == "negation_drift" and c.status == "BLOCK" for c in rep_flip.checks)

