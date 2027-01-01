"""Ground numeric quotes without dropping signs or decimal points."""

import pytest

from paperstudio.research.live_evidence import Inventory, digest
from paperstudio.research.live_gate import Finding, VerificationGate


def _verify(text, quote, *, equation=None, original=None):
    gate = VerificationGate(Inventory(
        units={"u1": {"active_scope": True, "text": text}},
        originals={"u1": text if original is None else original},
    ))
    finding = Finding(
        unit_id="u1", quote=quote, quote_sha256=digest(quote),
        provenance="author_verbatim" if equation is None else "recomputable_corollary",
        statement=quote if equation is None else equation,
    )
    return gate, gate.verify(finding, "domain_peer", {"u1"})


@pytest.mark.parametrize(("source", "quote", "equation"), [
    ("-13 - 2 = -15", "13 - 2", "13 - 2 = 11"),
    ("−13 - 2 = −15", "13 - 2", "13 - 2 = 11"),
    ("–13 - 2 = –15", "13 - 2", "13 - 2 = 11"),
    ("+13 - 2", "13 - 2", "13 - 2 = 11"),
    (".5 - 2 = -1.5", "5 - 2", "5 - 2 = 3"),
    ("0.13 - 2", "13 - 2", "13 - 2 = 11"),
    ("a/13 - 2", "13 - 2", "13 - 2 = 11"),
    ("117/18 - 17/18", "17/18 - 17/18", "17/18 - 17/18 = 0"),
])
def test_clipping_an_operand_cannot_prove_a_different_equation(source, quote, equation):
    gate, result = _verify(source, quote, equation=equation)
    assert not gate.disputed
    assert result["reason"] == "quote_not_in_active_evidence"
    assert gate.quarantine == [result] and not gate.verified


@pytest.mark.parametrize(("source", "quote"), [
    ("α-13", "-13"), ("1+13", "+13"), ("a−13", "−13"), ("--13", "-13"),
    ("+/−13", "−13"), (".+13", "+13"), ("−.5", ".5"), ("+.5", ".5"), ("-.5", ".5"),
])
def test_signed_and_leading_decimal_quotes_must_start_at_a_complete_token(source, quote):
    _, result = _verify(source, quote)
    assert result["reason"] == "quote_not_in_active_evidence"


def test_projected_quote_must_preserve_the_sign_in_the_verbatim_source():
    _, result = _verify("Margin 13.", "13", original="Margin −13.")
    assert result["reason"] == "not_author_verbatim"


@pytest.mark.parametrize(("quote", "equation"), [
    ("-13 - 2", "-13 - 2 = -15"),
    ("+13 - 2", "+13 - 2 = 11"),
    ("0.5 ms + 1 ms", "0.5 ms + 1 ms = 1.5 ms"),
    (".5 + .25 = .75", ".5 + .25 = .75"),
])
def test_complete_operands_still_ground_exact_and_derived_arithmetic(quote, equation):
    _, result = _verify(f"Reported ({quote}).", quote, equation=equation)
    assert result["verification_state"] == "evidence_supported"


def test_later_complete_occurrence_is_valid_after_clipped_match():
    _, result = _verify("−13 - 2 = −15. Compare (13 - 2).", "13 - 2", equation="13 - 2 = 11")
    assert result["verification_state"] == "evidence_supported"


def test_complete_signed_decimal_and_speedup_prose_are_grounded_and_checked():
    text = "Margin −.5. Observed 2x speedup / 50% reduction in runtime."
    _, margin = _verify(text, "−.5")
    assert margin["verification_state"] == "verbatim_grounded"
    gate, prose = _verify(text, "2x speedup / 50% reduction in runtime")
    assert prose["verification_state"] == "verbatim_grounded"
    check, = gate.checks
    assert (check["kind"], check["code"]) == ("time_reduction", "ARITHMETIC_CONSISTENT")
    _, wrong = _verify(text.replace("50%", "40%"), "2x speedup / 40% reduction in runtime")
    assert wrong["reason"] == "arithmetic_or_unit_conflict"
