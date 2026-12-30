"""Paper Studio v10.0 — Immutable Fine-Grained Editorial Rationale Ledger & Coverage Verifier.

Guarantees that EVERY substantive manuscript modification carries an independently
inspectable, structured editorial argument connected to global manuscript context,
scientific invariants, source evidence anchors, and verification status — eliminating
opaque mega-section blobs ("Improved clarity") and ensuring complete byte-to-rationale
accountability.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal

from pydantic import Field

from paperstudio.models import Schema

EditCategory = Literal[
    "scientific_clarification",
    "structural_relocation",
    "explanatory_addition",
    "material_deletion",
    "formula_motivation",
    "visual_upgrade",
    "citation_correction",
    "mechanical_formatting",
    "author_manual_edit",
]

BenefitVerificationStatus = Literal[
    "proposed_unverified",
    "confirmed_by_ablation",
    "supported_indirectly",
    "no_detectable_benefit",
    "measurable_harm",
    "insufficient_evidence",
    "mechanical_correctness",
]

_GENERIC_RATIONALE_PATTERNS = (
    re.compile(r"^(?:improved?|enhanced?|better)\s+(?:clarity|flow|readability|coherence|narrative)\.?$", re.I),
    re.compile(r"^(?:polish(?:ed)?|cleanup|cleaned up|refined|tightened)\.?$", re.I),
    re.compile(r"^(?:n/?a|none|todo|tbd|\.+|-+)$", re.I),
)


class RationaleEvidenceRef(Schema):
    ref_kind: Literal["source_node", "equation", "figure", "table", "appendix", "citation", "ablation_trial"]
    ref_id: str
    page_or_section: str = ""
    quote: str = ""


class StructuredEditorialRationale(Schema):
    """Structured editorial argument required for every substantive atomic edit."""

    observed_problem: str
    source_evidence: list[RationaleEvidenceRef] = Field(default_factory=list)

    reader_knowledge_before: str = ""
    likely_misinterpretation: str = ""

    intervention: str
    mechanism_of_improvement: str
    expected_reader_knowledge_after: str = ""

    upstream_dependencies: list[str] = Field(default_factory=list)
    downstream_obligations: list[str] = Field(default_factory=list)
    scientific_invariants: list[str] = Field(default_factory=list)

    alternative_considered: str = ""
    reason_for_rejecting_alternative: str = ""
    cost_and_risk: str = ""

    falsifiable_reader_prediction: str = ""
    verification_status: BenefitVerificationStatus = "proposed_unverified"
    counterfactual_delta: float | None = None


class AtomicRationaleRecord(Schema):
    """One individually inspectable, hash-bound editorial operation inside a transaction."""

    edit_id: str
    transaction_id: str
    candidate_hash: str
    category: EditCategory
    source_node_ids: list[str] = Field(default_factory=list)
    revised_node_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    original_excerpt: str
    revised_excerpt: str
    original_sha256: str = ""
    revised_sha256: str = ""
    rationale: StructuredEditorialRationale
    original_claim_disposition: Literal[
        "preserved_verbatim",
        "preserved_paraphrased",
        "relocated_conserved",
        "narrowed_to_evidence",
        "deleted_redundant_duplicate",
        "added_explanatory_bridge",
        "mechanical_only",
    ] = "preserved_paraphrased"


class EditorialTransactionRecord(Schema):
    """A coherent global reorganization composed of individually inspectable AtomicRationaleRecords."""

    transaction_id: str
    title: str
    route_id: str = ""
    candidate_hash: str
    global_intent: str
    atomic_edits: list[AtomicRationaleRecord] = Field(default_factory=list)
    global_consistency_obligations: list[str] = Field(default_factory=list)
    author_decision: Literal["pending", "accepted", "rejected", "customized"] = "pending"
    author_decision_reason: str = ""


class RationaleLedger(Schema):
    """Immutable revision-bound ledger accounting for every edit in a candidate."""

    schema_version: str = "10.0"
    project_id: str
    revision_id: str
    candidate_hash: str
    transactions: list[EditorialTransactionRecord] = Field(default_factory=list)


class LedgerViolation(Schema):
    code: str
    severity: Literal["BLOCK", "WARN"]
    transaction_id: str = ""
    edit_id: str = ""
    message: str


class LedgerVerificationReport(Schema):
    passed: bool
    candidate_hash: str
    transaction_count: int
    atomic_edit_count: int
    substantive_edit_count: int
    complete_coverage: bool
    violations: list[LedgerViolation] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_generic_or_empty(text: str, *, min_len: int = 12) -> bool:
    s = text.strip()
    if len(s) < min_len:
        return True
    return any(p.match(s) for p in _GENERIC_RATIONALE_PATTERNS)


def build_atomic_record(
    *,
    edit_id: str,
    transaction_id: str,
    candidate_hash: str,
    category: EditCategory,
    original_excerpt: str,
    revised_excerpt: str,
    rationale: StructuredEditorialRationale,
    source_node_ids: list[str] | None = None,
    revised_node_ids: list[str] | None = None,
    claim_ids: list[str] | None = None,
    original_claim_disposition: Literal[
        "preserved_verbatim",
        "preserved_paraphrased",
        "relocated_conserved",
        "narrowed_to_evidence",
        "deleted_redundant_duplicate",
        "added_explanatory_bridge",
        "mechanical_only",
    ] = "preserved_paraphrased",
) -> AtomicRationaleRecord:
    """Create a hash-bound AtomicRationaleRecord."""
    return AtomicRationaleRecord(
        edit_id=edit_id,
        transaction_id=transaction_id,
        candidate_hash=candidate_hash,
        category=category,
        source_node_ids=list(source_node_ids or []),
        revised_node_ids=list(revised_node_ids or []),
        claim_ids=list(claim_ids or []),
        original_excerpt=original_excerpt,
        revised_excerpt=revised_excerpt,
        original_sha256=_sha(original_excerpt),
        revised_sha256=_sha(revised_excerpt),
        rationale=rationale,
        original_claim_disposition=original_claim_disposition,
    )


def verify_rationale_ledger(
    ledger: RationaleLedger,
    *,
    expected_candidate_hash: str | None = None,
    changed_node_ids: set[str] | None = None,
    max_words_per_atomic_edit: int = 350,
    require_falsifiable_prediction: bool = True,
) -> LedgerVerificationReport:
    """Verify complete, non-generic, hash-bound rationale coverage across all transactions."""
    violations: list[LedgerViolation] = []
    if expected_candidate_hash and ledger.candidate_hash != expected_candidate_hash:
        violations.append(
            LedgerViolation(
                code="ledger_candidate_hash_mismatch",
                severity="BLOCK",
                message=(
                    f"Ledger candidate_hash {ledger.candidate_hash!r} does not match "
                    f"expected {expected_candidate_hash!r}."
                ),
            )
        )

    seen_tx: set[str] = set()
    seen_edits: set[str] = set()
    covered_nodes: set[str] = set()
    total_edits = 0
    substantive_edits = 0
    confirmed_edits = 0

    for tx in ledger.transactions:
        if tx.transaction_id in seen_tx:
            violations.append(
                LedgerViolation(
                    code="duplicate_transaction_id",
                    severity="BLOCK",
                    transaction_id=tx.transaction_id,
                    message=f"Duplicate transaction_id {tx.transaction_id!r}.",
                )
            )
        seen_tx.add(tx.transaction_id)
        if tx.candidate_hash != ledger.candidate_hash:
            violations.append(
                LedgerViolation(
                    code="transaction_candidate_hash_mismatch",
                    severity="BLOCK",
                    transaction_id=tx.transaction_id,
                    message="Transaction candidate_hash diverges from ledger candidate_hash.",
                )
            )
        if not tx.atomic_edits:
            violations.append(
                LedgerViolation(
                    code="empty_transaction",
                    severity="BLOCK",
                    transaction_id=tx.transaction_id,
                    message="EditorialTransaction contains zero AtomicRationaleRecords.",
                )
            )

        for edit in tx.atomic_edits:
            total_edits += 1
            if edit.edit_id in seen_edits:
                violations.append(
                    LedgerViolation(
                        code="duplicate_edit_id",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message=f"Duplicate edit_id {edit.edit_id!r}.",
                    )
                )
            seen_edits.add(edit.edit_id)
            covered_nodes.update(edit.source_node_ids)

            if edit.candidate_hash != ledger.candidate_hash:
                violations.append(
                    LedgerViolation(
                        code="edit_candidate_hash_mismatch",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="Atomic edit candidate_hash diverges from ledger candidate_hash.",
                    )
                )

            # Verify stored content hashes if populated
            if edit.original_sha256 and edit.original_sha256 != _sha(edit.original_excerpt):
                violations.append(
                    LedgerViolation(
                        code="original_excerpt_hash_tampered",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="original_excerpt does not match recorded original_sha256.",
                    )
                )
            if edit.revised_sha256 and edit.revised_sha256 != _sha(edit.revised_excerpt):
                violations.append(
                    LedgerViolation(
                        code="revised_excerpt_hash_tampered",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="revised_excerpt does not match recorded revised_sha256.",
                    )
                )

            if edit.rationale.verification_status == "confirmed_by_ablation":
                confirmed_edits += 1

            is_mechanical = edit.category == "mechanical_formatting"
            if is_mechanical:
                continue

            substantive_edits += 1
            r = edit.rationale
            # Reject empty or generic "Improved clarity" rationales!
            if _is_generic_or_empty(r.observed_problem):
                violations.append(
                    LedgerViolation(
                        code="generic_or_empty_observed_problem",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="Substantive edit lacks a concrete, non-generic observed_problem.",
                    )
                )
            if _is_generic_or_empty(r.intervention):
                violations.append(
                    LedgerViolation(
                        code="generic_or_empty_intervention",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="Substantive edit lacks a specific intervention description.",
                    )
                )
            if _is_generic_or_empty(r.mechanism_of_improvement):
                violations.append(
                    LedgerViolation(
                        code="generic_or_empty_mechanism",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="Substantive edit lacks a non-generic mechanism_of_improvement.",
                    )
                )
            if not r.scientific_invariants:
                violations.append(
                    LedgerViolation(
                        code="missing_scientific_invariants",
                        severity="BLOCK",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="Substantive edit must explicitly declare preserved scientific_invariants.",
                    )
                )
            if require_falsifiable_prediction and _is_generic_or_empty(r.falsifiable_reader_prediction):
                violations.append(
                    LedgerViolation(
                        code="missing_falsifiable_reader_prediction",
                        severity="WARN",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message="Add a falsifiable_reader_prediction so counterfactual ablations can test this edit.",
                    )
                )

            # Anti-opaque-mega-blob guard: flag >350-word undivided replacements!
            rev_words = len(re.findall(r"\S+", edit.revised_excerpt))
            if rev_words > max_words_per_atomic_edit and edit.category != "structural_relocation":
                violations.append(
                    LedgerViolation(
                        code="opaque_mega_blob_edit",
                        severity="WARN",
                        transaction_id=tx.transaction_id,
                        edit_id=edit.edit_id,
                        message=(
                            f"Atomic edit spans {rev_words} words (>{max_words_per_atomic_edit}); decompose "
                            "into smaller proposition-level AtomicRationaleRecords so each change has its own rationale."
                        ),
                    )
                )

    missing_nodes: list[str] = []
    if changed_node_ids is not None:
        missing_nodes = sorted(changed_node_ids - covered_nodes)
        if missing_nodes:
            violations.append(
                LedgerViolation(
                    code="unaccounted_changed_nodes",
                    severity="BLOCK",
                    message=(
                        "Changed manuscript node(s) have no ledger rationale coverage: "
                        + ", ".join(missing_nodes[:12])
                    ),
                )
            )

    blockers = [v for v in violations if v.severity == "BLOCK"]
    return LedgerVerificationReport(
        passed=not blockers,
        candidate_hash=ledger.candidate_hash,
        transaction_count=len(ledger.transactions),
        atomic_edit_count=total_edits,
        substantive_edit_count=substantive_edits,
        complete_coverage=not missing_nodes,
        violations=violations,
        metrics={
            "confirmed_by_ablation_count": confirmed_edits,
            "missing_node_count": len(missing_nodes),
            "blocking_violation_count": len(blockers),
            "warning_violation_count": sum(1 for v in violations if v.severity == "WARN"),
        },
    )
