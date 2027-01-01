"""Offline reconstruction, exact arithmetic and regime counterfactuals."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from paperstudio.research.arithmetic import check_arithmetic
from paperstudio.research.models import ResearchCoverage
from paperstudio.research.regimes import bindings_digest, extract_regime_bindings
from paperstudio.research.science_track import (
    check_claim_against_evidence,
    check_scientific_sufficiency,
    reconstruct_scientific_decision,
)
from paperstudio.service import PaperStudioService


def _state(tmp_path: Path, text: str, name: str = "audit.md"):
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / (name + ".paperproject"))
    return service.get_state(project.id)


def test_uncapped_passives_embedded_footnote_and_math(tmp_path: Path) -> None:
    long_context = "A background sentence. " * 45
    equation = "a + " * 150 + "u_{missing}"
    state = _state(
        tmp_path,
        "# Evaluation\n\n"
        + "\n\n".join(f"Boundary {n} is assumed." for n in range(40))
        + "\n\nIndependence is assumed.\n\n"
        + long_context + "Measurement note: failed requests count toward the denominator.\n\n"
        + "The $$" + equation + "$$ term is not defined.\n",
    )
    decision = reconstruct_scientific_decision(state)
    assert decision.status == "complete"
    assert decision.execution_source == "offline_rules_only"
    assert decision.submitted_units == decision.evaluated_units == [n.id for n in state.nodes]
    assert not decision.uncovered_units and not decision.truncation_occurred
    assert sum(" is assumed." in a.statement for a in decision.assumptions) == 41
    assert all(a.statement == a.display_preview and not a.truncated for a in decision.assumptions)
    assert any(long_context in item["verbatim_text"] for item in decision.evidence_tables_and_notes)
    assert any(c.symbol == "u_{missing}" and equation in c.evidence_snippets[0] for c in decision.symbol_conflicts)


def test_condition_swap_changes_the_correspondence_digest(tmp_path: Path) -> None:
    a = "On PCIe, latency is 8 ms. On NVLink, latency is 3 ms."
    b = "On NVLink, latency is 8 ms. On PCIe, latency is 3 ms."
    first = reconstruct_scientific_decision(_state(tmp_path, a, "first.md"))
    second = reconstruct_scientific_decision(_state(tmp_path, b, "second.md"))
    assert [(r["condition"], r["metric"], r["value"], r["unit"]) for r in first.regime_bindings] == [
        ("PCIe", "latency", "8", "ms"), ("NVLink", "latency", "3", "ms"),
    ]
    assert first.regime_bindings_sha256 != second.regime_bindings_sha256
    reordered = extract_regime_bindings("On NVLink, latency is 3 ms. On PCIe, latency is 8 ms.", "different")
    assert first.regime_bindings_sha256 == bindings_digest(reordered)
    for record in first.regime_bindings:
        assert record["quote"] in a
        assert record["quote_sha256"] == hashlib.sha256(record["quote"].encode()).hexdigest()


@pytest.mark.parametrize("text", [
    "Under Orion, speedup is 1.59x, whereas under Lyra, it is 1.08x.",
    "We see 1.59x on Orion and 1.08x on Lyra.",
    "Orion gives 1.59x and Lyra gives 1.08x.",
    "On Orion and Lyra, speedups are 1.59x and 1.08x, respectively.",
    "| Regime | Speedup (x) |\n| --- | --- |\n| Orion | 1.59 |\n| Lyra | 1.08 |",
    r"Regime & Speedup (x) \\ Orion & 1.59 \\ Lyra & 1.08 \\",
])
def test_binding_forms(text: str) -> None:
    assert [(r["condition"], r["value"], r["unit"]) for r in extract_regime_bindings(text, "e")] == [
        ("Orion", "1.59", "x"), ("Lyra", "1.08", "x"),
    ]


@pytest.mark.parametrize(("text", "valid", "expected"), [
    ("A=17/18, B=17/18, A-B=17/342", False, "0"),
    ("A=17/18, B=17/19, A-B=17/342", True, "17/342"),
    (r"$R=\frac{2}{3}, S=\frac{3}{4}, R-S=-1/12$", True, "-1/12"),
    ("X=0.1, Y=0.2, X+Y=0.3", True, "3/10"),
    ("X=1, Y=0, X/Y=0", False, "undefined"),
    ("1.44x speedup means a 44% reduction in runtime.", False, "30.56%"),
    ("1.44× speedup means a 30.56% time reduction.", True, "30.56%"),
    (r"A $1.44\times$ speedup reduces execution time by $30.55\%$.", False, "30.56%"),
    ("A 1.44x speedup means 44% faster.", True, "44.00%"),
    ("The time is reduced by 60% at 2.5x speedup.", True, "60.00%"),
])
def test_local_exact_arithmetic(text: str, valid: bool, expected: str) -> None:
    result, = check_arithmetic(text)
    assert result["code"] == ("ARITHMETIC_CONSISTENT" if valid else "ARITHMETIC_CONTRADICTION")
    assert result["expected"] == expected


def test_arithmetic_abstains_on_missing_unrelated_or_ambiguous_evidence() -> None:
    for text in (
        "1.44x speedup and 44% fewer errors.",
        "1.44x speedup. Network latency dropped by 44%.",
        "A=2, B=1.\n\nA-B=3", "A-B=3", "C+A-B=0", "A=1, B=2, A-B=0+X",
    ):
        assert not check_arithmetic(text)


def test_time_reduction_has_a_different_denominator_from_rate_increase() -> None:
    records = check_arithmetic("1.44x speedup means 44% higher throughput and 30.56% less time.")
    assert [r["kind"] for r in records] == ["rate_increase", "time_reduction"]
    assert [r["code"] for r in records] == ["ARITHMETIC_CONSISTENT"] * 2
    assert not check_arithmetic("A 1.44x speedup is not a 44% time reduction.")


def test_inactive_arithmetic_does_not_block_a_visible_premise(tmp_path: Path) -> None:
    text = (
        "\\documentclass{article}\n\\begin{document}\n"
        "\\iffalse A=1, B=1, A-B=2. \\else Independence is assumed. \\fi\n"
        "On Orion, the speedup is $1.44\\times$, a $30.56\\%$ time reduction.\n"
        "\\end{document}\n"
    )
    decision = reconstruct_scientific_decision(_state(tmp_path, text, "premise.tex"))
    assert any("Independence is assumed." in a.statement for a in decision.assumptions)
    assert [r["code"] for r in decision.arithmetic_checks] == ["ARITHMETIC_CONSISTENT"]
    assert not decision.sufficiency_gate.should_halt_polishing


def test_disagreement_blocks_polish_and_correction_reopens_gate(tmp_path: Path) -> None:
    bad = "A=17/18, B=17/18, A-B=17/342.\n\nSpeedup is 1.44x, a 44% time reduction."
    state = _state(tmp_path, bad)
    decision = reconstruct_scientific_decision(state)
    assert [c["reason"] for c in decision.claim_evidence_checks] == ["ARITHMETIC_CONTRADICTION"] * 2
    assert all(c["source_node_id"] in decision.evaluated_units for c in decision.arithmetic_checks)
    assert decision.sufficiency_gate == check_scientific_sufficiency(state)
    assert decision.sufficiency_gate.should_halt_polishing
    assert check_claim_against_evidence("c1", bad, "sec")["reason"] == "ARITHMETIC_CONTRADICTION"
    good = bad.replace("B=17/18", "B=17/19").replace("a 44%", "a 30.56%")
    fixed = reconstruct_scientific_decision(_state(tmp_path, good, "fixed.md"))
    assert not fixed.sufficiency_gate.should_halt_polishing
    assert [c["status"] for c in fixed.claim_evidence_checks] == ["PASS", "PASS"]


def test_exact_rate_comparison_beyond_float_precision_and_missing_denominator() -> None:
    rows = [["Alpha", 2**54, 2**54 + 1], ["Beta", 1, 1]]
    tables = {"t": {"columns": ["model", "errors", "trials"], "rows": rows}}
    claim = "Alpha has a lower error rate than Beta."
    assert check_claim_against_evidence("c", claim, "t", tables=tables)["status"] == "PASS"
    rows[0].pop()
    assert check_claim_against_evidence("c", claim, "t", tables=tables)["status"] == "HOLD"


def test_partial_coverage_reconciles_missing_units() -> None:
    record = ResearchCoverage(submitted_units=["a", "b"], evaluated_units=["b"], execution_source="partial_incomplete")
    assert record.status == "partial" and record.uncovered_units == ["a"]
    assert ResearchCoverage(execution_source="mixed_live_and_cache").execution_source == "mixed_live_and_cache"
