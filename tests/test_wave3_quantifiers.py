"""A witness in a proof cannot license a universal theorem, or vice versa."""

from hashlib import sha256

import pytest

from paperstudio.guard import compare_edit, guard_change, validate_merged
from paperstudio.models import Project, ProjectState, SourceFile


def _merged(before, after):
    latex = r"\begin" in before
    path = "paper.tex" if latex else "paper.md"
    original = before.encode()
    state = ProjectState(
        project=Project(name="Scopes", format="latex" if latex else "markdown", project_dir=".", entrypoint=path),
        files=[SourceFile(id=path, path=path, sha256=sha256(original).hexdigest(), size_bytes=len(original))],
    )
    return validate_merged(state, {path: original}, {path: after.encode()})


def _assert_widening(before, after):
    verdict = compare_edit("claim", before, after, context="The proof appears in the appendix.")
    assert (verdict["status"], verdict["reason"]) == ("BLOCK", "QUANTIFIER_SCOPE")
    for report in (guard_change(before, after), _merged(before, after)):
        assert report.status == "BLOCK"
        assert any(c.code == "quantifier_drift" and c.details.get("reason") == "QUANTIFIER_SCOPE"
                   for c in report.checks)


@pytest.mark.parametrize("template", [
    "Theorem. {}. Proof. {}.",
    "## Theorem\n\n{}.\n\n## Proof\n\n{}.",
    r"\begin{{lemma}}{}.\end{{lemma}}\begin{{proof}}{}.\end{{proof}}",
])
def test_exchange_across_scopes_preserves_global_tokens_but_widens_claim(template):
    witness = "For one positive real $x$, $P(x)$ holds"
    universal = "For every positive real $x$, $P(x)$ holds"
    _assert_widening(template.format(witness, universal), template.format(universal, witness))


def test_relocated_universal_without_a_literal_existential():
    template = "## Theorem\n\n{}.\n\n## Proof\n\n{}."
    witness = "The estimate holds at the origin"
    universal = "The estimate holds for all points"
    _assert_widening(template.format(witness, universal), template.format(universal, witness))


@pytest.mark.parametrize(("before", "after"), [
    ("Theorem. The bound holds at $x=1$.", "Theorem. The bound holds for all positive reals."),
    ("Lemma 2 (Stability). Some inputs converge.", "Lemma 2 (Stability). All inputs converge."),
    ("Claim: There exists a suitable integer.", "Claim: Every integer is suitable."),
    ("Theorem. A bound holds. Proof. A single witness suffices.",
     "Theorem. A bound holds. Proof. Every point suffices."),
    (r"\begin{proof}$\exists i \in I : P(i)$.\end{proof}",
     r"\begin{proof}$\forall i \in I : P(i)$.\end{proof}"),
    (r"Theorem. For all $x\in\{2\}$, $P(x)$ holds.",
     r"Theorem. For all $x\in\mathbb{R}$, $P(x)$ holds."),
    (r"Proposition. The bound holds on $\{5\}$.", "Proposition. The bound holds for each integer."),
    ("Theorem. For each row, some entry vanishes.", "Theorem. For each row, every entry vanishes."),
])
def test_local_scope_widening(before, after):
    _assert_widening(before, after)


@pytest.mark.parametrize(("before", "after"), [
    ("Theorem. Each input has some witness.", "Theorem. Every input has some witness."),
    ("Theorem. Every map is bounded. Some sequences converge. Proof. The proof is complete.",
     "Theorem. Some sequences converge. Every map is bounded. Proof. The proof is complete."),
    ("Theorem. The bound holds for one input. Proof. We note that every map is bounded.",
     "Theorem. The bound holds for one input. Proof. Every map is bounded."),
    ("Theorem. Every input is bounded. Proof. Each input is bounded.",
     "Theorem. Each input is bounded. Proof. Every input is bounded."),
    ("## Theorem\n\nEvery input is bounded.\n\n## Proof\n\nEach input is bounded.",
     "## Theorem\n\nEach input is bounded.\n\n## Proof\n\nEvery input is bounded."),
])
def test_equivalences_within_the_same_scope_still_pass(before, after):
    assert compare_edit("claim", before, after)["status"] == "PASS"
    assert guard_change(before, after).status == _merged(before, after).status == "PASS"


def test_limitations_and_hypotheses_are_not_universal_conclusions():
    before = "Theorem. The bound holds at $x=1$."
    for after in ("Theorem. The bound need not hold for every real.",
                  "Theorem. Whether the bound holds for all real numbers remains open."):
        assert compare_edit("claim", before, after)["reason"] != "QUANTIFIER_SCOPE"


@pytest.mark.parametrize("prefix", [
    "## Theorem\n\nThe map is continuous.\n\n## Discussion\n\n",
    r"\begin{theorem}The map is continuous.\end{theorem}",
])
def test_formal_scope_ends_before_unrelated_material(prefix):
    verdict = compare_edit("claim", prefix + "Some inputs converge.", prefix + "All inputs converge.")
    assert verdict["reason"] != "QUANTIFIER_SCOPE"
