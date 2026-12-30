"""Computed reports share severity ordering and never rely on a stored decision."""

from paperstudio.models import Proposal, ValidationCheck, ValidationReport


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
