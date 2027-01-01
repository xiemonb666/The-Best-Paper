"""Paper Studio v10.0 — Immutable Fine-Grained Editorial Rationale Ledger & Coverage Verifier.

Guarantees that EVERY substantive manuscript modification carries an independently
inspectable, structured editorial argument connected to global manuscript context,
scientific invariants, source evidence anchors, and verification status — eliminating
opaque mega-section blobs ("Improved clarity") and ensuring complete byte-to-rationale
accountability.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Sequence
import hashlib
import re
from typing import Any, Literal
import unicodedata

from pydantic import Field

from paperstudio.models import Anchor, Claim, Schema, StructuralNode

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
    evidence_links_verified: bool = False
    ledger_sha256: str = ""
    violations: list[LedgerViolation] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_generic_or_empty(text: str, *, min_len: int = 12) -> bool:
    s = text.strip()
    if len(s) < min_len:
        return True
    return any(p.match(s) for p in _GENERIC_RATIONALE_PATTERNS)


def _nonblank(text: str) -> bool:
    return any(not ch.isspace() and unicodedata.category(ch) not in {"Cf", "Cc"} for ch in text)


def _claim_anchor_matches(anchor: Anchor, node: StructuralNode, quotes: list[tuple[int, int]]) -> bool:
    """Bind a full-node or narrower claim span to the same occurrence and source bytes."""
    origin = node.anchor
    if (
        (anchor.node_id and anchor.node_id != node.id)
        or anchor.source_file_id != origin.source_file_id or anchor.source_sha256 != origin.source_sha256
        or (anchor.occurrence_id and anchor.occurrence_id != origin.occurrence_id)
        or not origin.char_start <= anchor.char_start < anchor.char_end <= origin.char_end
    ):
        return False
    start, end = anchor.char_start - origin.char_start, anchor.char_end - origin.char_start
    span = node.text[start:end]
    return (
        _nonblank(span) and any(left < end and start < right for left, right in quotes)
        and anchor.byte_start == origin.byte_start + len(node.text[:start].encode("utf-8"))
        and anchor.byte_end == anchor.byte_start + len(span.encode("utf-8"))
        and anchor.original_span_sha256 == _sha(span)
    )


class _EvidenceIndex:
    """Resolve each typed reference against the ingested manuscript, never the edited text."""

    def __init__(self, nodes: Sequence[StructuralNode], claims: Sequence[Claim]):
        self.nodes: dict[str, StructuralNode] = {}
        self.refs: dict[tuple[str, str], set[str]] = defaultdict(set)
        self.claims: dict[str, list[Claim]] = defaultdict(list)
        for claim in claims:
            self.claims[claim.id].append(claim)
        counts = Counter(node.id for node in nodes)
        for node in nodes:
            if (node.type == "comment" or counts[node.id] != 1
                    or (node.anchor.node_id and node.anchor.node_id != node.id)):
                continue
            self.nodes[node.id] = node
            self.refs["source_node", node.id].add(node.id)
            labels = {node.id, *node.metadata.get("labels", [])}
            if node.label:
                labels.add(node.label)
            for label in labels:
                if node.type in {"equation", "figure", "table"}:
                    self.refs[node.type, label].add(node.id)
                if node.metadata.get("zone") == "appendix":
                    self.refs["appendix", label].add(node.id)
            if node.metadata.get("cites"):
                self.refs["citation", node.id].add(node.id)
            for key in node.metadata.get("cites", []):
                self.refs["citation", key].add(node.id)

    def resolve(self, ref: RationaleEvidenceRef) -> dict[str, list[tuple[int, int]]]:
        # Ignore line wrapping while retaining exact character ranges for claim checks.
        pattern = re.compile(r"\s+".join(re.escape(token) for token in ref.quote.split()))
        matches = {}
        for key in self.refs.get((ref.ref_kind, ref.ref_id), ()):
            node = self.nodes[key]
            visible = node.metadata.get("visible_text", node.text)
            if node.anchor.original_span_sha256 != _sha(node.text) or len(visible) != len(node.text):
                continue
            if spans := [m.span() for m in pattern.finditer(visible)]:
                matches[key] = spans
        return matches

    def claim_matches(self, claim_id: str, quotes: dict[str, list[tuple[int, int]]]) -> bool:
        claims = self.claims.get(claim_id, [])
        if len(claims) != 1 or not _nonblank(claims[0].text):
            return False
        claim = claims[0]
        anchors = [*claim.anchors, *(r.evidence_anchor for r in claim.relations if r.evidence_anchor)]
        return any(_claim_anchor_matches(anchor, self.nodes[key], spans)
                   for anchor in anchors for key, spans in quotes.items())


def _check_evidence(
    edit: AtomicRationaleRecord, index: _EvidenceIndex | None,
) -> list[LedgerViolation]:
    problems: list[LedgerViolation] = []

    def block(code: str, message: str) -> None:
        problems.append(LedgerViolation(
            code=code, severity="BLOCK", transaction_id=edit.transaction_id, edit_id=edit.edit_id, message=message,
        ))

    rationale = edit.rationale
    if edit.category != "mechanical_formatting":
        if not _nonblank(rationale.likely_misinterpretation):
            block("missing_likely_misinterpretation", "Describe the reader's likely misconception.")
        if not rationale.source_evidence:
            block("missing_source_evidence", "Substantive edits require quoted manuscript evidence.")
    if not edit.source_node_ids or any(not _nonblank(key) for key in edit.source_node_ids):
        block("missing_source_node", "Identify the manuscript node(s) affected by the edit.")
    elif index is not None and not set(edit.source_node_ids) <= index.nodes.keys():
        block("unknown_source_node", "An edited source node is absent from the manuscript.")

    quotes: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for ref in rationale.source_evidence:
        if not _nonblank(ref.ref_id):
            block("missing_evidence_anchor", "Source evidence requires a non-blank reference ID.")
        elif (index is not None or ref.ref_kind == "source_node") and not _nonblank(ref.quote):
            block("missing_evidence_quote", "Source evidence requires a non-blank quotation.")
        elif index is not None:
            if (ref.ref_kind, ref.ref_id) not in index.refs:
                block("unknown_evidence_anchor", f"Unknown {ref.ref_kind} reference {ref.ref_id!r}.")
            elif not (matches := index.resolve(ref)):
                block("evidence_quote_mismatch", f"Quotation not found at {ref.ref_id!r}.")
            else:
                for key, spans in matches.items():
                    quotes[key].extend(spans)

    linked_nodes = set(quotes) if index is not None else {
        ref.ref_id for ref in rationale.source_evidence if ref.ref_kind == "source_node"
    }
    # A paragraph can use a separately ingested equation or figure as evidence
    # when the source paragraph itself refers to that label.
    cross_reference = index is not None and any(
        ref.ref_id in index.nodes[key].metadata.get("refs", [])
        for key in edit.source_node_ids if key in index.nodes
        for ref in rationale.source_evidence if ref.ref_kind in {"equation", "figure", "table", "appendix"}
    )
    if linked_nodes and linked_nodes.isdisjoint(edit.source_node_ids) and not cross_reference:
        block("unrelated_source_evidence", "No quotation is linked to a source node of this edit.")
    for key in edit.claim_ids:
        if not _nonblank(key) or (index is not None and key not in index.claims):
            block("unknown_claim_id", f"Claim {key!r} is absent from the project's claim ledger.")
        elif index is not None and not index.claim_matches(key, quotes):
            block("claim_evidence_mismatch", f"Claim {key!r} lacks an anchor in the quoted evidence.")
    return problems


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
    source_nodes: Sequence[StructuralNode] | None = None,
    claims: Sequence[Claim] | None = None,
    max_words_per_atomic_edit: int = 350,
    require_falsifiable_prediction: bool = True,
) -> LedgerVerificationReport:
    """Check structure and coverage. Only a manuscript-bound check can verify evidence links."""
    violations: list[LedgerViolation] = []
    index = _EvidenceIndex(source_nodes, claims or ()) if source_nodes is not None else None
    if index is None and ledger.transactions:
        violations.append(LedgerViolation(
            code="unverified_evidence_context", severity="WARN",
            message="Structural check only. Supply source nodes and the claim ledger to verify evidence links.",
        ))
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
            violations.extend(_check_evidence(edit, index))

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
        evidence_links_verified=bool(index is not None and not blockers and substantive_edits),
        ledger_sha256=_sha(ledger.model_dump_json()),
        violations=violations,
        metrics={
            "confirmed_by_ablation_count": confirmed_edits,
            "missing_node_count": len(missing_nodes),
            "blocking_violation_count": len(blockers),
            "warning_violation_count": sum(1 for v in violations if v.severity == "WARN"),
        },
    )
