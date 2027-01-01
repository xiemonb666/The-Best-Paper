"""Keep list identity and formal scope intact across editorial changes."""

from hashlib import sha256

import pytest

from paperstudio.guard import compare_edit, guard_change, validate_merged
from paperstudio.models import Project, ProjectState, SourceFile


def _check(before, after, expected, reason=None):
    verdict = compare_edit("claim", before, after)
    assert verdict["status"] == expected, verdict
    if reason:
        assert verdict["reason"] == reason
    path = "paper.md"
    raw = before.encode()
    state = ProjectState(
        project=Project(name="Scopes", format="markdown", project_dir=".", entrypoint=path),
        files=[SourceFile(id=path, path=path, sha256=sha256(raw).hexdigest(), size_bytes=len(raw))],
    )
    merged = validate_merged(state, {path: raw}, {path: after.encode()})
    for report in (guard_change(before, after), merged):
        if expected == "HOLD":
            assert report.status != "PASS"
            assert any(c.details.get("semantic_status") == "HOLD" for c in report.checks)
        else:
            assert report.status == expected, report.checks
            if reason:
                assert any(c.details.get("reason") == reason for c in report.checks)


@pytest.mark.parametrize(("template", "write", "read"), [
    ("b = (a); {}; {}", "b[0] = 7", "z = a[0]"),
    ("a = [0]; b = ( ( a ) ); c = (b); {}; {}", "a[0] = 7", "z = c[0]"),
    ("a = [0]; b = (a); {}; {}", "b += [7]", "z = a[1]"),
    ("\x60\x60\x60python\na = [0]\nb = (a)\n{}\n{}\n\x60\x60\x60", "b[0] = 7", "z = a[0]"),
])
def test_grouped_alias_keeps_read_write_order(template, write, read):
    for first, second in ((write, read), (read, write)):
        _check(template.format(first, second), template.format(second, first), "HOLD")


@pytest.mark.parametrize(("index", "expected"), [(0, "HOLD"), (1, "PASS")])
def test_grouping_edit_keeps_distinct_cells_independent(index, expected):
    before = f"a = [0, 1]; b = (a); b[0] = 7; z = a[{index}]"
    after = f"a = [0, 1]; b = a; z = a[{index}]; b[0] = 7"
    _check(before, after, expected)
    _check(after, before, expected)


@pytest.mark.parametrize("binding", ["b = (a); b = [1]", "b = (a[:])"])
def test_rebound_and_copied_lists_are_independent(binding):
    prefix = f"a = [0]; {binding}; "
    _check(prefix + "a[0] = 4; z = b[0]", prefix + "z = b[0]; a[0] = 4", "PASS")


@pytest.mark.parametrize("template", [
    "Theorem. {}. Proof. {}.",
    "Lemma 2.1 (Stability) - {}. Proof - {}.",
    "## Theorem - Stability\n\n{}.\n\n## Proof - Details\n\n{}.",
])
def test_always_cannot_move_from_proof_to_theorem(template):
    witness, universal = "The rule holds at the origin", "The rule always holds"
    _check(template.format(witness, universal), template.format(universal, witness), "BLOCK", "QUANTIFIER_SCOPE")


@pytest.mark.parametrize(("before", "after", "reason"), [
    ("Theorem. The rule sometimes holds.", "Theorem. The rule always holds.", "QUANTIFIER_SCOPE"),
    ("Claim - Some inputs converge.", "Claim - All inputs converge.", "QUANTIFIER_SCOPE"),
    ("Lemma -\nSome inputs converge.", "Lemma -\nAll inputs converge.", "QUANTIFIER_SCOPE"),
    ("Theorem - Some maps are bounded. Proof - Every map is bounded.",
     "Theorem: Every map is bounded. Proof: Some maps are bounded.", "QUANTIFIER_SCOPE"),
    ("Theorem - $x=1$. Proof - $y=1$.", "Theorem - $y=1$. Proof - $x=1$.", "MATH_SCOPE"),
])
def test_formal_scope_changes_are_identified(before, after, reason):
    _check(before, after, "BLOCK", reason)


@pytest.mark.parametrize(("before", "after"), [
    ("Theorem - The rule $P(x)$ always holds.", "Theorem. The rule $P(x)$ always holds."),
    ("Theorem - The rule $P(x)$ always holds.", "Theorem: The rule $P(x)$ always holds."),
    ("Theorem - Every map is bounded. Some sequences converge.",
     "Theorem - Some sequences converge. Every map is bounded."),
    ("Claim - Each map is bounded.", "Claim - Every map is bounded."),
    ("Lemma - We note that the rule always holds.", "Lemma - The rule always holds."),
])
def test_same_scope_equivalents_pass(before, after):
    _check(before, after, "PASS")


@pytest.mark.parametrize("claim", [
    "The rule need not always hold.", "The rule almost always holds.", "The always-on flag is set.",
])
def test_qualified_or_compound_always_is_not_universal(claim):
    verdict = compare_edit("claim", "Theorem - The rule holds at one point.", "Theorem - " + claim)
    assert verdict["reason"] != "QUANTIFIER_SCOPE"
