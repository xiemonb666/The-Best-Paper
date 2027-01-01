"""A model can propose a finding, but never assign its verification state."""

from __future__ import annotations

import re
from collections.abc import Iterator
from fractions import Fraction
from typing import Literal

from paperstudio.models import Schema

from .arithmetic import check_arithmetic, strip_markdown_list_markers
from .live_evidence import Inventory, digest


class Finding(Schema):
    provenance: Literal["author_verbatim", "recomputable_corollary", "external_literature", "unverified_conjecture"]
    statement: str
    unit_id: str
    quote: str
    quote_sha256: str


_NUMBER = r"[+-−–]?(?:\d+/\d+|\d+(?:\.\d+)?|\.\d+)"
_QUANTITY = rf"({_NUMBER})\s*([A-Za-zµμ%]+(?:/[A-Za-z]+)?)?"
_EQUATION = re.compile(
    rf"(?<![\w./+−–-]){_QUANTITY}\s*([+\-−–])\s*{_QUANTITY}\s*=\s*{_QUANTITY}(?![\w/]|\.\d|\s*[-+−–*/^=])"
)
_TOKEN_INTERIOR = re.compile(r"(?<=\w)(?=\w)|(?<=\d[./])(?=\d)|(?<=\d)(?=[./]\d)")
# Only the left edge can drop a leading sign or decimal point. Both Unicode
# minus variants are interpreted as '-' by the arithmetic checker.
_CLIPPED_NUMBER_START = re.compile(r"(?<=[\w./+−–-])(?=[\d+−–-]|\.\d)")
_UNARY_SIGN_BEFORE = re.compile(r"(?:^|[(\[,=:;{\s])[+−–-]\s*$")
_TIGHT_OP_AFTER = re.compile(r"^\s*[*/^]")


def _contains_quote(text: str, quote: str) -> bool:
    """Accept any exact occurrence that does not cut through a numeric token or compound operand."""
    start = text.find(quote)
    if start < 0 or text == quote or not re.search(r"\d", quote):
        return start >= 0
    q_stripped = quote.strip()
    starts_numeric = bool(q_stripped) and (q_stripped[0].isdigit() or q_stripped.startswith("."))
    ends_numeric = bool(q_stripped) and q_stripped[-1].isdigit()
    while start >= 0:
        end = start + len(quote)
        left_clipped = bool(_CLIPPED_NUMBER_START.match(text, start)) or (
            starts_numeric and bool(_UNARY_SIGN_BEFORE.search(text[:start]))
        )
        right_clipped = bool(_TOKEN_INTERIOR.match(text, end)) or (
            ends_numeric and bool(_TIGHT_OP_AFTER.match(text[end:]))
        )
        if not (left_clipped or _TOKEN_INTERIOR.match(text, start) or right_clipped):
            return True
        start = text.find(quote, start + 1)
    return False


def _numeric_checks(text: str) -> list[dict]:
    checks = check_arithmetic(text)
    for paragraph in re.split(r"\n\s*\n", strip_markdown_list_markers(text)):
        checks.extend(_quantity_checks(paragraph))
    return checks


def _quantity_checks(text: str) -> Iterator[dict[str, str]]:
    for match in _EQUATION.finditer(text):
        a, ua, op, b, ub, c, uc = match.groups()
        # A word following a unitless result can simply start the next clause.
        if not (ua or ub) or text[:match.start()].rstrip().endswith(("+", "-", "−", "–", "/", "*", "^")):
            continue
        if not ua == ub == uc:
            code = "UNIT_MISMATCH"
        else:
            try:
                norm_a = a.replace("−", "-").replace("–", "-")
                norm_b = b.replace("−", "-").replace("–", "-")
                norm_c = c.replace("−", "-").replace("–", "-")
                result = Fraction(norm_a) + (1 if op == "+" else -1) * Fraction(norm_b)
                code = "ARITHMETIC_CONSISTENT" if result == Fraction(norm_c) else "ARITHMETIC_CONTRADICTION"
            except (ZeroDivisionError, ValueError):
                code = "ARITHMETIC_UNVERIFIABLE"
        yield {"code": code, "expression": match[0], "kind": "additive_quantities"}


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
        if not unit["active_scope"] or not quote.strip() or not _contains_quote(unit["text"], quote):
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
            if finding.statement != quote or not _contains_quote(self.inventory.originals[uid], quote):
                return "not_author_verbatim"
            return ""
        # An unrelated true equation in a quote cannot authenticate an
        # arbitrary model explanation. Only the recomputed equation qualifies.
        statement = finding.statement.strip()
        # For a derived sum/difference the author need only have written the
        # operands and operation. A bare pair of values is ambiguous.
        if not _contains_quote(quote, statement):
            equation = _EQUATION.fullmatch(statement)
            if not equation or statement.partition("=")[0].strip() != quote.strip():
                return "ungrounded_calculation"
            quote = statement
        # Percentage checks preserve the surrounding prose for diagnostics.
        # Only equation checks consume exactly the expression they prove.
        if not any(
            check["kind"] in {"rational_equality", "additive_quantities"}
            and check["code"] == "ARITHMETIC_CONSISTENT"
            and check["expression"].strip() == statement
            for check in _numeric_checks(quote)
        ):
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
