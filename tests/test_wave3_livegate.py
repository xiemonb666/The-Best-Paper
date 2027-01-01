"""Ground quoted numbers and restrict live corollaries to proven equations."""

import pytest

from paperstudio.research.live_evidence import Inventory, digest
from paperstudio.research.live_gate import Finding, VerificationGate


def _gate(text: str, *, original: str | None = None) -> VerificationGate:
    return VerificationGate(Inventory(
        units={"u1": {"active_scope": True, "text": text}},
        originals={"u1": text if original is None else original},
    ))


def _verify(gate: VerificationGate, quote: str, *, corollary: str | None = None) -> dict:
    finding = Finding(
        unit_id="u1", quote=quote, quote_sha256=digest(quote),
        provenance="author_verbatim" if corollary is None else "recomputable_corollary",
        statement=quote if corollary is None else corollary,
    )
    return gate.verify(finding, "domain_peer", {"u1"})


@pytest.mark.parametrize("source", [
    "117/18", "17/180", "v17/18", "17/18_id", "α17/18", "17/18ms", "0.17/18", "17/18.5",
])
def test_numeric_quote_cannot_cut_a_token(source):
    result = _verify(_gate(source), "17/18")
    assert result["verification_state"] == "quarantined_unverified"
    assert result["reason"] == "quote_not_in_active_evidence"


def test_grounding_uses_any_complete_occurrence_in_active_and_original_text():
    text = "117/18 is distinct from (17/18)."
    assert _verify(_gate(text), "17/18")["verification_state"] == "verbatim_grounded"
    projected = _gate(text, original=r"117/18 is distinct from (\ratio).")
    assert _verify(projected, "17/18")["reason"] == "not_author_verbatim"


def test_partial_operand_cannot_ground_a_derived_calculation():
    gate = _gate("The difference is 117/18 - 17/18.")
    result = _verify(gate, "17/18 - 17/18", corollary="17/18 - 17/18 = 0")
    assert result["reason"] == "quote_not_in_active_evidence"
    assert not gate.verified


@pytest.mark.parametrize("claim", [
    "2x speedup means a 50% time reduction, so every model generalizes.",
    "1.44x speedup means 44% faster and the algorithm always converges.",
    "2 + 3 = 5, therefore the method is optimal for all tasks.",
    "2 ms + 3 ms = 5 ms; we conjecture universal convergence.",
])
def test_correct_arithmetic_does_not_certify_surrounding_claims(claim):
    gate = _gate(claim)
    assert gate.checks and all(check["code"] == "ARITHMETIC_CONSISTENT" for check in gate.checks)
    result = _verify(gate, claim, corollary=claim)
    assert result["reason"] == "calculation_not_reproduced"
    assert gate.quarantine == [result] and not gate.verified
    assert _verify(gate, claim)["verification_state"] == "verbatim_grounded"


@pytest.mark.parametrize(("quote", "equation"), [
    ("A=5, B=2, A-B=3", "A-B=3"),
    ("17/18 - 17/19", "17/18 - 17/19 = 17/342"),
    ("2 ms + 3 ms", "2 ms + 3 ms = 5 ms"),
    ("2 ms + 3 ms = 5 ms; we conjecture universal convergence.", "2 ms + 3 ms = 5 ms"),
])
def test_exact_and_derived_equations_still_receive_credit(quote, equation):
    result = _verify(_gate(quote), quote, corollary=equation)
    assert result["verification_state"] == "evidence_supported"


def test_list_quantity_checks_preserve_signed_values_and_reject_unit_conflicts():
    text = "- 2 ms + 3 ms = 5 ms\n* -3 ms + 1 ms = -2 ms\n+ 2 ms + 3 s = 5 ms\n1. 2 ms + 3 ms = 6 ms"
    gate = _gate(text)
    assert [check["code"] for check in gate.checks] == [
        "ARITHMETIC_CONSISTENT", "ARITHMETIC_CONSISTENT", "UNIT_MISMATCH", "ARITHMETIC_CONTRADICTION",
    ]
    assert _verify(gate, text)["reason"] == "arithmetic_or_unit_conflict"
