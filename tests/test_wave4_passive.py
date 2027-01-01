"""Reordering local passive steps must preserve their inputs and outputs."""

from hashlib import sha256

import pytest

from paperstudio.guard import compare_edit, guard_change, validate_merged
from paperstudio.models import Project, ProjectState, SourceFile


def _check_swap(first: str, second: str, *, safe: bool, template: str = "{} {}") -> None:
    path = "steps.tex" if template.startswith(r"\caption") else "steps.md"
    for left, right in ((first, second), (second, first)):
        before, after = template.format(left, right), template.format(right, left)
        raw = before.encode()
        state = ProjectState(
            project=Project(name="Steps", format="latex" if path.endswith(".tex") else "markdown",
                            project_dir=".", entrypoint=path),
            files=[SourceFile(id=path, path=path, sha256=sha256(raw).hexdigest(), size_bytes=len(raw))],
        )
        assert compare_edit("steps", before, after)["status"] == ("PASS" if safe else "HOLD")
        merged = validate_merged(state, {path: raw}, {path: after.encode()})
        for review in (guard_change(before, after), merged):
            if safe:
                assert review.status == "PASS", review.checks
            else:
                assert review.status != "PASS"
                assert any(c.details.get("semantic_status") == "HOLD" for c in review.checks)


@pytest.mark.parametrize("template", ["{} {}", r"\caption{{{} {}}}", "{} The rank is fixed. {}"])
def test_split_produces_the_next_subject(template):
    _check_swap("The sheet is split into strips.", "Each strip is split into squares.",
                safe=False, template=template)


@pytest.mark.parametrize(("first", "second"), [
    ("The sheet was cut into four narrow strips.", "Every strip was cut in half."),
    ("The sample is split into batches.", "Each batch is reset."),
    ("The region is split into sub-regions.", "Each sub-region is split into cells."),
    ("The sample is split into categories.", "Each category is split into groups."),
    ("The ribbon is cut into halves.", "Each half is cut into pieces."),
    ("The sheet is split into strips.", "The width is set from the strips."),
    ("The sheet is split into strips using the cutter.", "The cutter is reset."),
    ("The clock is reset to its initial value.", "The clock is set to zero."),
    ("The clock is reset to its initial value.", "The counter is reset from the clock."),
    ("The clock is reset.", "Its counter is reset."),
    ("The clock is reset.", "The counter is set from its value."),
    ("The clock is reset.", "The counter is reset from its value."),
])
def test_dependent_steps_still_require_review(first, second):
    _check_swap(first, second, safe=False)


@pytest.mark.parametrize(("first", "second"), [
    ("The width is set to 4.", "The depth is set to 8."),
    ("The rope is cut in half.", "The ribbon is cut in half."),
    ("The left sheet is split into strips.", "The right sheet is split into strips."),
    ("The index is cast to int.", "The score is cast to float."),
    ("The clock is reset to its initial state.", "The counter is reset to its default value."),
    ("The clock is reset at its start.", "The counter is reset using its own baseline."),
])
def test_independent_passive_operations_commute(first, second):
    _check_swap(first, second, safe=True)
