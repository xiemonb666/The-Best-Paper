"""Scientific order and evidence guards."""

from hashlib import sha256

import pytest

from paperstudio.guard import compare_edit, guard_change, validate_merged
from paperstudio.models import Project, ProjectState, SourceFile


def _merged(before, after):
    path = "paper.md"
    raw = before.encode()
    state = ProjectState(
        project=Project(name="Review", format="markdown", project_dir=".", entrypoint=path),
        files=[SourceFile(id=path, path=path, sha256=sha256(raw).hexdigest(), size_bytes=len(raw))],
    )
    return validate_merged(state, {path: raw}, {path: after.encode()})


@pytest.mark.parametrize("verb", [
    "set", "cut", "split", "cast", "reset", "put", "run", "fed", "drawn", "held", "built",
    "kept", "sent", "taken", "written", "read", "clipped",
])
def test_irregular_passive_operations(verb):
    first = f"The input is {verb}."
    second = "The input is reset to zero."
    before, after = f"{first} {second}", f"{second} {first}"
    assert compare_edit("caption", before, after)["status"] == "HOLD"
    assert guard_change(before, after).status != "PASS"


@pytest.mark.parametrize(("first", "second", "template"), [
    ("We halve the signal.", "We square the signal.", r"\caption{{{} {}}}"),
    ("We must freeze the weights.", "We must score the samples.", "Figure 2. {} {}"),
    ("Scale the input.", "Clip the input.", "{} {}"),
    ("x = 2", "y = x", "{};{}"),
    ("a[i] = 2", "x = a[j]", "{}\n{}"),
    ("i = i+1", "a[i] = 2", "{};\n{};"),
    ("x := 2*x", "x := x+2", "{}; {};"),
    (r"\State $x \gets 1$", r"\State $y \gets x$", "{} {}"),
    ("x := 2*x", "x := x+2", "\x60\x60\x60text\n{}\n{}\n\x60\x60\x60"),
    ("x := 2*x", "x := x+2", "{}; y := 4; {};"),
])
def test_dependencies_in_both_directions(first, second, template):
    for a, b in ((first, second), (second, first)):
        before, after = template.format(a, b), template.format(b, a)
        assert compare_edit("node", before, after)["status"] == "HOLD"
        for review in (guard_change(before, after), _merged(before, after)):
            assert review.status != "PASS"
            assert any(c.details.get("semantic_status") == "HOLD" for c in review.checks)


@pytest.mark.parametrize("template", [
    "Theorem. {}. Proof. {}.",
    "## Theorem\n\n{}.\n\n## Proof\n\n{}.",
    r"\begin{{theorem}}{}.\end{{theorem}}\begin{{proof}}{}.\end{{proof}}",
])
def test_formulas_are_bound_to_scopes(template):
    before, after = template.format("$x=1$", "$y=1$"), template.format("$y=1$", "$x=1$")
    assert compare_edit("node", before, after)["reason"] == "MATH_SCOPE"
    assert guard_change(before, after).status == _merged(before, after).status == "BLOCK"


@pytest.mark.parametrize(("before", "after"), [
    ("The map is bounded. The rank is fixed.", "The rank is fixed. The map is bounded."),
    ("The curve is blue. The line is red.", "The line is red. The curve is blue."),
    ("x = x + 1. y = 2*y.", "y = 2*y. x = x + 1."),
    ("Set the seed. A is fixed. B is bounded.", "Set the seed. B is bounded. A is fixed."),
    ("The result holds.", "The result holds. The inset is shaded."),
    ("Every sample varies. Some maps converge.", "Some maps converge. Every sample varies."),
    ("# Results\n\nModels achieve 9%\n\n# End\n\nEnd.", "# End\n\nEnd.\n\n# Results\n\nModels achieve 9%"),
    ("Some systems recorded 9%.", "Some systems achieved 9%."),
    ("An introduction. A conclusion.", "We begin here. We conclude here."),
    ("The proof is complete.", "The proof is complete. The appendix gives more details."),
])
def test_independence_and_descriptive_additions(before, after):
    assert compare_edit("node", before, after)["status"] == "PASS"
    assert guard_change(before, after).status == _merged(before, after).status == "PASS"


@pytest.mark.parametrize("added", ["The error falls.", "The map is bounded.", "X causes Y.", "$a=b$."])
def test_descriptions_do_not_license_new_claims(added):
    before = "The chart is blue."
    after = before + " " + added
    assert compare_edit("node", before, after)["status"] != "PASS"
    assert guard_change(before, after).status != "PASS"
