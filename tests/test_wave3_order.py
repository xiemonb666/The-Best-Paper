"""Order-sensitive edits must agree in local, paragraph and merged review."""

from hashlib import sha256

import pytest

from paperstudio.guard import compare_edit, guard_change, validate_merged
from paperstudio.models import Project, ProjectState, SourceFile


def _check_swap(first: str, second: str, template: str, *, safe: bool) -> None:
    for a, b in ((first, second), (second, first)):
        before, after = template.format(a, b), template.format(b, a)
        latex = r"\caption" in before
        path = "algorithm.tex" if latex else "algorithm.md"
        content = before.encode()
        state = ProjectState(
            project=Project(name="Algorithm", format="latex" if latex else "markdown", project_dir=".", entrypoint=path),
            files=[SourceFile(id=path, path=path, sha256=sha256(content).hexdigest(), size_bytes=len(content))],
        )
        verdict = compare_edit("step", before, after)
        assert verdict["status"] == ("PASS" if safe else "HOLD"), verdict
        merged = validate_merged(state, {path: content}, {path: after.encode()})
        for report in (guard_change(before, after), merged):
            if safe:
                assert report.status == "PASS", report.checks
            else:
                assert report.status != "PASS"
                assert any(c.details.get("semantic_status") == "HOLD" for c in report.checks)


@pytest.mark.parametrize("operation", ["set to zero", "cut in half", "split into two", "cast to float", "reset"])
def test_independent_passives_have_distinct_targets(operation):
    _check_swap(f"The left buffer is {operation}.", f"The right buffer is {operation}.", "{} {}", safe=True)


def test_caption_preserves_each_operation_and_its_value():
    _check_swap("The width is set to 20.", "The depth is set to 10.", r"\caption{{{} {}}}", safe=True)


@pytest.mark.parametrize(("first", "second"), [
    ("The input is cut in half.", "The input is set to one."),
    ("The red channel is reset.", "The green channel is set from the red channel."),
    ("The initial signal is split.", "It is cast to float."),
    ("The counter must now double.", "The counter must now increase by one."),
    ("The buffer is set.", "The output depends on the preceding result."),
    ("The signal is set.", "The filter is reset after the signal stabilizes."),
])
def test_explicit_sequence_and_passive_dependencies(first, second):
    _check_swap(first, second, "{} {}", safe=False)


@pytest.mark.parametrize("template", [
    "{}; {}; total = a[0] + a[1]",
    "{}\n{}\ntotal = a[0] + a[1]",
    "\x60\x60\x60python\n{}\n{}\ntotal = sum(a)\n\x60\x60\x60",
])
def test_disjoint_indexed_writes_before_sum(template):
    _check_swap("a[0] = 7", "a[1] = 3", template, safe=True)


@pytest.mark.parametrize(("first", "second", "template"), [
    ("Array[2] = x", "z = Array[2]", "{}; {}"),
    ("Array[2] = x", "z = Array[2]", "\x60{}\x60; \x60{}\x60"),
    ("b[0] = 7", "z = a[0]", "\x60b = a; {}; {}\x60"),
    ("a[0] = 7", "a[1] = a[0]", "{}\n{}"),
    ("a[1] += 3", "a[1] *= 2", "{}; {}"),
    ("a[0] = 7", "z = a", "{}; {}"),
    ("a[0] = 7", "z = a[i]", "{}; {}"),
    ("a[i] = 7", "z = a[0]", "{}; {}"),
    ("a[-1] = 7", "z = a[3]", "{}; {}"),
    ("a[0] = 7", "z = b[0]", "a = [0]; b = a; {}; {}"),
    ("c[0] = 7", "z = a[0]", "b = a; c = b; {}; {}"),
    ("alias += [7]", "z = data[1]", "data = [1]; alias = data; {}; {}"),
    ("b[0] = 7", "z = a[0]", "\x60\x60\x60python\na = [0]\nb = a\n{}\n{}\n\x60\x60\x60"),
])
def test_indexed_and_aliased_conflicts(first, second, template):
    _check_swap(first, second, template, safe=False)


def test_rebinding_or_disjoint_indices_are_independent():
    _check_swap("a[0] = 4", "z = b[0]", "a = [0]; b = a; b = [1]; {}; {}", safe=True)
    _check_swap("a[0] = 4", "b[1] += 3", "a = [0, 0]; b = a; {}; {}; z = a[0] + a[1]", safe=True)


def test_whitespace_edit_cannot_hide_the_alias_binding():
    before = "b = a; b[0] = 5; z = a[0]"
    after = "b=a; z = a[0]; b[0] = 5"
    assert compare_edit("step", before, after)["status"] == "HOLD"
    assert guard_change(before, after).status != "PASS"


def test_assignment_permutation_does_not_hide_changed_values():
    before = "a[0] = 7; a[1] = 3; z = a[0] + a[1]"
    after = "a[1] = 7; a[0] = 3; z = a[0] + a[1]"
    assert compare_edit("step", before, after)["status"] != "PASS"
    assert guard_change(before, after).status != "PASS"
