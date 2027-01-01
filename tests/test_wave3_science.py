"""Visible appendix targets and section-level quantitative grounding."""

from pathlib import Path

import pytest

from paperstudio.research.science_track import (
    check_claim_against_evidence,
    check_scientific_sufficiency,
    reconstruct_scientific_decision,
)
from paperstudio.service import PaperStudioService


def _paper(tmp_path: Path, supplement: str):
    source = tmp_path / "main.tex"
    source.write_text(
        "\\documentclass{article}\n\\begin{document}\n"
        "\\section{Main result}\nSee Appendix A for the derivation.\n"
        f"{supplement}\n\\end{{document}}\n",
        encoding="utf-8",
    )
    service = PaperStudioService()
    project = service.open_project(source, project_dir=tmp_path / "project.paperproject")
    return service.get_state(project.id)


@pytest.mark.parametrize("supplement", [
    "\\appendix\n\\section{Proofs}\nThe result follows by induction.",
    "\\begin{appendices}\n\\section{Proofs}\nThe result follows by induction.\n\\end{appendices}",
])
def test_visible_appendix_is_a_target_even_when_control_is_filtered(tmp_path: Path, supplement: str) -> None:
    state = _paper(tmp_path, supplement)
    decision = reconstruct_scientific_decision(state)
    assert decision.sufficiency_gate == check_scientific_sufficiency(state)
    assert not decision.sufficiency_gate.should_halt_polishing
    # The command remains structural evidence without inflating prose coverage.
    for node in state.nodes:
        if node.text.strip() == r"\appendix":
            assert node.id not in decision.evaluated_units

    # Both explicit source and the parser's zone metadata can independently identify a target.
    unzoned = [n.model_copy(update={"metadata": {}}) for n in state.nodes]
    assert not check_scientific_sufficiency(state, root_nodes=unzoned).should_halt_polishing
    without_transition = [n for n in state.nodes if n.type in ("section", "paragraph")]
    assert not check_scientific_sufficiency(state, root_nodes=without_transition).should_halt_polishing


@pytest.mark.parametrize("supplement", [
    "",
    r"% \appendix",
    r"\iffalse\appendix\section{Proofs}\fi",
    r"\newcommand{\supplement}{\appendix}",
])
def test_missing_or_inactive_appendix_still_stops(tmp_path: Path, supplement: str) -> None:
    state = _paper(tmp_path, supplement)
    decision = reconstruct_scientific_decision(state)
    gate = decision.sufficiency_gate
    assert gate == check_scientific_sufficiency(state, root_nodes=state.nodes)
    assert gate.should_halt_polishing
    assert any("Dangling" in gap and "Appendix" in gap for gap in gate.blocking_gaps)


def _check(claim: str, evidence: str) -> str:
    return check_claim_against_evidence("claim", claim, "sec", sections={"sec": evidence})["status"]


@pytest.mark.parametrize(("claim", "supported", "swapped"), [
    ("X 8 ms, Y 3 ms", "Y 3 ms, X 8 ms", "Y 8 ms, X 3 ms"),
    ("X=8, Y=3", "Y=3, X=8", "Y=8, X=3"),
    ("Latency is 8 ms.", "Thus latency is 8 ms.", "Thus latency is 18 ms."),
    ("X has latency 8 ms, Y has latency 3 ms.",
     "Thus Y has latency 3 ms, X has latency 8 ms.",
     "Thus Y has latency 8 ms, X has latency 3 ms."),
    ("On Orion, latency is 8 ms. On Lyra, latency is 3 ms.",
     "Hence on Lyra, latency is 3 ms. On Orion, latency is 8 ms.",
     "Hence on Lyra, latency is 8 ms. On Orion, latency is 3 ms."),
    ("Model Atlas achieves 97.5% accuracy and model Nova achieves 86% accuracy.",
     "Thus model Nova achieves 86% accuracy and model Atlas achieves 97.5% accuracy.",
     "Thus model Nova achieves 97.5% accuracy and model Atlas achieves 86% accuracy."),
    ("The latency is 8 ms for X and 3 ms for Y.",
     "Thus the latency is 3 ms for Y and 8 ms for X.",
     "Thus the latency is 8 ms for Y and 3 ms for X."),
    ("X and Y have latencies of 8 ms and 3 ms, respectively.",
     "Thus Y and X have latencies of 3 ms and 8 ms, respectively.",
     "Thus Y and X have latencies of 8 ms and 3 ms, respectively."),
    ("Latency on X is 8 ms, and latency on Y is 3 ms.",
     "Hence latency on Y is 3 ms, and latency on X is 8 ms.",
     "Hence latency on Y is 8 ms, and latency on X is 3 ms."),
    ("We measured latency for X (8 ms), Y (3 ms).",
     "Thus we measured latency for Y (3 ms), X (8 ms).",
     "Thus we measured latency for Y (8 ms), X (3 ms)."),
    ("Equality occurs precisely at x=0.",
     "Proof. Equality occurs precisely at x=0.",
     "Proof. Equality occurs precisely at x=1."),
])
def test_section_support_preserves_entity_value_bindings(claim: str, supported: str, swapped: str) -> None:
    assert _check(claim, supported) == "PASS"
    assert _check(claim, swapped) in {"BLOCK", "HOLD"}


@pytest.mark.parametrize("evidence", [
    "Thus X has latency 8 ms.",
    "Thus X has latency 8 ms, Y has latency 3 s.",
    "Thus X has latency 8 ms, Z has latency 3 ms.",
    "Thus X has latency 18 ms, Y has latency 3 ms.",
    "Thus X has latency 8 ms, Y has latency 3 ms. X has latency 3 ms, Y has latency 8 ms.",
])
def test_section_requires_every_binding_with_its_unit(evidence: str) -> None:
    assert _check("X has latency 8 ms, Y has latency 3 ms.", evidence) in {"BLOCK", "HOLD"}


def test_equal_values_do_not_make_a_second_entity_optional() -> None:
    claim = "X has latency 8 ms, Y has latency 8 ms."
    assert _check(claim, "Thus Y has latency 8 ms, X has latency 8 ms.") == "PASS"
    assert _check(claim, "Thus X has latency 8 ms.") == "HOLD"


def test_nonnumeric_claim_still_requires_inference() -> None:
    claim = "The sum of two even integers is even."
    assert _check(claim, "Proof. Each even integer contributes an even summand.") == "PASS"
    assert _check(claim, "The integers appear in the input.") == "HOLD"
