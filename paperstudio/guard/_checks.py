"""Computed reports share severity ordering and never rely on a stored decision."""

from paperstudio.models import Proposal, ValidationCheck, ValidationReport


def attribute(check: ValidationCheck, owners: list[Proposal]) -> None:
    """A joint finding must never be signable as an individual proposal."""
    check.details["proposal_ids"] = sorted(p.id for p in owners)
    if len(owners) == 1:
        owner = owners[0]
        check.proposal_id = owner.id
        if owner.source_anchors:
            check.anchor = owner.source_anchors[0]


def report(checks: list[ValidationCheck], change_class: str = "EQUIVALENT",
           proposal: Proposal | None = None) -> ValidationReport:
    status = max((c.status for c in checks), key=("PASS", "WARN", "BLOCK").index, default="PASS")
    for check in checks:
        check.details.setdefault("summary_en", check.message)
        if proposal:
            check.proposal_id = proposal.id
            if proposal.source_anchors:
                check.anchor = proposal.source_anchors[0]
    return ValidationReport(
        source="computed", status=status, checks=checks,
        change_class="UNSUPPORTED_DRIFT" if status == "BLOCK" else change_class,
    )


def finding(code: str, status: str, message: str, **kwargs) -> ValidationCheck:
    return ValidationCheck(code=code, status=status, message=message, source="computed", **kwargs)
