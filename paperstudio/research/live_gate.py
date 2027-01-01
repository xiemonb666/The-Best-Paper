"""A model can propose a finding, but never assign its verification state."""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Literal

from paperstudio.models import Schema

from .live_evidence import Inventory, digest


class Finding(Schema):
    provenance: Literal["author_verbatim", "recomputable_corollary", "external_literature", "unverified_conjecture"]
    statement: str
    unit_id: str
    quote: str
    quote_sha256: str


_NUMBER = r"[+-]?(?:\d+/\d+|\d+(?:\.\d+)?)"
_QUANTITY = rf"({_NUMBER})\s*([A-Za-zµμ%]+(?:/[A-Za-z]+)?)?"
_EQUATION = re.compile(
    rf"(?<![\w./+-]){_QUANTITY}\s*([+\-−])\s*{_QUANTITY}\s*=\s*{_QUANTITY}(?![\w/]|\.\d|\s*[-+*/^=])"
)


def _numeric_checks(text: str) -> list[dict]:
    from .arithmetic import check_arithmetic

    checks = check_arithmetic(text)
    for match in _EQUATION.finditer(text):
        a, ua, op, b, ub, c, uc = match.groups()
        # A word following a unitless result can simply start the next clause.
        if not (ua or ub) or text[:match.start()].rstrip().endswith(("+", "-", "/", "*", "^")):
            continue
        if not ua == ub == uc:
            code = "UNIT_MISMATCH"
        else:
            try:
                result = Fraction(a) + (1 if op == "+" else -1) * Fraction(b)
                code = "ARITHMETIC_CONSISTENT" if result == Fraction(c) else "ARITHMETIC_CONTRADICTION"
            except (ZeroDivisionError, ValueError):
                code = "ARITHMETIC_UNVERIFIABLE"
        checks.append({"code": code, "expression": match[0], "kind": "additive_quantities"})
    return checks


class VerificationGate:
    """Ground against the exact unit shown to this role at this checkpoint."""

    def __init__(self, inventory: Inventory):
        self.inventory = inventory
        self.verified: list[dict] = []
        self.quarantine: list[dict] = []
        self.checks = [
            dict(check, unit_id=uid) for uid, unit in inventory.units.items()
            for check in _numeric_checks(unit["text"])
        ]
        self.disputed = {row["unit_id"] for row in self.checks if row["code"] != "ARITHMETIC_CONSISTENT"}

    def _reason(self, finding: Finding, available: set[str]) -> str:
        uid, quote = finding.unit_id, finding.quote
        if uid not in available or uid not in self.inventory.units:
            return "missing_or_out_of_scope_anchor"
        unit = self.inventory.units[uid]
        if not unit["active_scope"] or not quote.strip() or quote not in unit["text"]:
            return "quote_not_in_active_evidence"
        if digest(quote) != finding.quote_sha256:
            return "quote_hash_mismatch"
        if not finding.statement.strip():
            return "empty_statement"
        if finding.provenance == "external_literature":
            return "external_source_not_independently_verified"
        if finding.provenance == "unverified_conjecture":
            return "unverified_conjecture"
        if uid in self.disputed:
            return "arithmetic_or_unit_conflict"
        if finding.provenance == "author_verbatim":
            if finding.statement != quote or quote not in self.inventory.originals[uid]:
                return "not_author_verbatim"
            return ""
        # An unrelated true equation in a quote cannot authenticate an
        # arbitrary model explanation. Only the recomputed equation qualifies.
        statement = finding.statement.strip()
        # For a derived sum/difference the author need only have written the
        # operands and operation. A bare pair of values is ambiguous.
        if statement not in quote:
            equation = _EQUATION.fullmatch(statement)
            if not equation or statement.partition("=")[0].strip() != quote.strip():
                return "ungrounded_calculation"
            quote = statement
        if not any(check["code"] == "ARITHMETIC_CONSISTENT" and check["expression"].strip() == statement
                   for check in _numeric_checks(quote)):
            return "calculation_not_reproduced"
        return ""

    def verify(self, finding: Finding, role: str, available: set[str]) -> dict:
        reason = self._reason(finding, available)
        state = "quarantined_unverified" if reason else (
            "verbatim_grounded" if finding.provenance == "author_verbatim" else "evidence_supported"
        )
        item = dict(finding.model_dump(), role=role, verification_state=state, reason=reason, executable=False)
        (self.quarantine if reason else self.verified).append(item)
        return item

    def report(self) -> dict:
        return dict(
            status="needs_review" if self.disputed or self.quarantine else "checked",
            verified_count=len(self.verified), quarantined_count=len(self.quarantine),
            arithmetic_and_unit_checks=self.checks, auto_merge=False,
        )
