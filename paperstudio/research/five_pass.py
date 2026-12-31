"""Paper Studio v16 — Strict Five-Pass Whole-Paper Reconstruction & Closure Audit Engine.

Closes all v15 ledger loopholes:
- Empty Pass 3 (objections), empty Pass 4 (commitments), or missing Pass 5 (delivery) -> HOLD / INCOMPLETE.
- Non-empty Pass 1 scientific gaps -> HOLD / OPEN_GAP.
- Unknown selected_route -> BLOCK / MISSING_TARGET.
- Failed delivery (passed=False) -> BLOCK / FAILED_DELIVERY.
- Stale artifact hash mismatch -> HOLD / STALE_ARTIFACT.
- Provides `audit_closure_record()` for normalized PASS/HOLD/BLOCK gating on any manuscript artifact.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import Field, model_validator

from paperstudio.models import Schema

RouteKind = Literal[
    "keep_original",
    "restrained_edit",
    "structural_reordering",
    "alternative_hook",
]


def canonical_artifact_digest(obj: Any) -> str:
    """Canonical SHA-256 digest matching deterministic JSON artifact binding."""
    blob = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


class RefutableScientificClaim(Schema):
    """Pass 1: A single scientific claim reduced to falsifiable components."""

    claim_id: str
    scientific_object: str
    conditions_and_quantifiers: list[str] = Field(default_factory=list)
    visible_information: str = ""
    actions_allowed: str = ""
    comparison_class: str = ""
    cost_or_budget: str = ""
    target_quantity: str = ""
    direction: Literal["improves", "degrades", "tight_rate", "equivalence", "counterexample", "neutral"] = "improves"
    magnitude_or_rate: str = ""
    evidence_pointer: str
    original_attribution: Literal["this_paper", "prior_work", "unproven_conjecture"] = "this_paper"
    exceptions_and_boundaries: list[str] = Field(default_factory=list)
    strongest_alternative_explanation: str = ""
    scientific_gap_branch_required: bool = False


class NarrativeRouteCandidate(Schema):
    """Pass 2: One coherent full-paper route competing on equal scientific facts."""

    route_id: str
    kind: RouteKind
    pitch_30s: str
    keeper_figure_or_table: str
    driving_reader_question: str
    opening_hook_type: Literal[
        "phenomenon",
        "mechanism",
        "counterexample",
        "cost_decision",
        "clean_equivalence",
        "direct_exposition",
    ] = "direct_exposition"
    strengths: list[str] = Field(default_factory=list)
    most_dangerous_misread: str
    abort_conditions: list[str] = Field(default_factory=list)
    spliced_from_multiple_routes: bool = False
    allow_original_to_win: bool = True

    @model_validator(mode="after")
    def _reject_frankenstein_splice(self) -> "NarrativeRouteCandidate":
        if self.spliced_from_multiple_routes:
            raise ValueError(
                f"Route {self.route_id!r} cannot splice catchy sentences from competing routes; keep each route coherent."
            )
        return self


class ObjectionTransitionStep(Schema):
    """Pass 3: Strongest reasonable reader objection driving the very next paragraph."""

    page_or_section: str
    reader_stop_question: str
    author_predicted_question: str = ""
    divergence_note: str = ""
    required_next_evidence: str
    conditions_preserved: list[str] = Field(default_factory=list)
    defensive_padding_removed: list[str] = Field(default_factory=list)


class CommitmentPayoffCheck(Schema):
    """Pass 4: Every Title/Abstract promise and symbol/figure cross-link verified end-to-end."""

    promise_text: str
    promise_source: Literal["title", "abstract", "intro"]
    resolved_locator: str = ""
    resolved: bool = False
    first_use_operational_action: bool = True
    double_deleted_example_detected: bool = False
    half_renamed_symbols: list[str] = Field(default_factory=list)
    stale_caption_detected: bool = False


class DeliveredArtifactCheck(Schema):
    """Pass 5: Final rendered PDF & official venue template verification."""

    venue: str
    year: int
    official_policy_url: str
    verified_date: str
    main_body_pages: int
    main_body_hard_limit: int | None = None
    total_pages: int
    artifact_sha256: str = ""
    inspected: bool = True
    margin_or_font_cheat_detected: bool = False
    overflow_or_clip_count: int = 0
    proof_or_condition_weakened: bool = False
    passed: bool = False


class FivePassReconstructionLedger(Schema):
    """Complete auditable five-pass reconstruction artifact for any manuscript."""

    schema_version: str = "16.0"
    manuscript_sha256: str
    pass1_claims: list[RefutableScientificClaim] = Field(default_factory=list)
    pass1_scientific_gaps: list[str] = Field(default_factory=list)
    pass2_routes: list[NarrativeRouteCandidate] = Field(default_factory=list)
    pass3_objection_steps: list[ObjectionTransitionStep] = Field(default_factory=list)
    pass4_commitments: list[CommitmentPayoffCheck] = Field(default_factory=list)
    pass5_delivery: DeliveredArtifactCheck | None = None
    selected_route_id: str | None = None
    keep_original_selected: bool = False
    retracted_edits: list[dict[str, str]] = Field(default_factory=list)


def audit_closure_record(payload: dict[str, Any]) -> dict[str, Any]:
    """Strict 5-pass closure audit returning normalized status (PASS/HOLD/BLOCK), reason, at, and facts."""
    claims = payload.get("claims") or []
    gaps = payload.get("gaps") or []
    routes = payload.get("routes") or []
    selected_route = payload.get("selected_route")
    objections = payload.get("objections") or []
    commitments = payload.get("commitments") or []
    delivery = payload.get("delivery")
    artifact = payload.get("artifact")

    if not claims:
        return {"status": "HOLD", "reason": "INCOMPLETE", "at": "claims", "facts": {}}

    route_ids = {str(r.get("id") or r.get("route_id")) for r in routes if isinstance(r, dict)}
    if selected_route is not None and str(selected_route) not in route_ids:
        return {"status": "BLOCK", "reason": "MISSING_TARGET", "at": "selected_route", "facts": {}}

    if gaps:
        return {"status": "HOLD", "reason": "OPEN_GAP", "at": "gaps", "facts": {}}

    if not objections:
        return {"status": "HOLD", "reason": "INCOMPLETE", "at": "objections", "facts": {}}

    if not commitments or any(isinstance(c, dict) and c.get("resolved") is False for c in commitments):
        return {"status": "HOLD", "reason": "INCOMPLETE", "at": "commitments", "facts": {}}

    if delivery is None or not isinstance(delivery, dict):
        return {"status": "HOLD", "reason": "INCOMPLETE", "at": "delivery", "facts": {}}

    if delivery.get("passed") is False:
        return {"status": "BLOCK", "reason": "FAILED_DELIVERY", "at": "delivery", "facts": {}}

    if not delivery.get("inspected"):
        return {"status": "HOLD", "reason": "INCOMPLETE", "at": "delivery", "facts": {}}

    recorded_sha = str(delivery.get("artifact_sha256") or "")
    if artifact is not None and recorded_sha:
        current_sha = canonical_artifact_digest(artifact)
        if current_sha != recorded_sha:
            return {"status": "HOLD", "reason": "STALE_ARTIFACT", "at": "delivery", "facts": {}}

    return {"status": "PASS", "reason": "COMPLETE", "at": "delivery", "facts": {}}


def audit_five_pass_ledger(
    ledger: FivePassReconstructionLedger,
    *,
    live_artifact_sha256: str | None = None,
) -> dict[str, Any]:
    """Validate that a v16 five-pass reconstruction closes EVERY pass (no silent pass on empty Passes 3-5 or open gaps)."""
    issues: list[str] = []
    warnings: list[str] = []
    status = "PASS"
    reason = "COMPLETE"
    at = "delivery"

    if not ledger.pass1_claims:
        issues.append("Pass 1 missing refutable scientific claims.")
        status, reason, at = "HOLD", "INCOMPLETE", "claims"
    else:
        unanchored = [c.claim_id for c in ledger.pass1_claims if not c.evidence_pointer.strip()]
        if unanchored:
            issues.append(f"Pass 1 claims lack evidence pointers: {unanchored}")
            status, reason, at = "HOLD", "INCOMPLETE", "claims"
        conjectures = [
            c.claim_id
            for c in ledger.pass1_claims
            if c.original_attribution == "unproven_conjecture" and not c.scientific_gap_branch_required
        ]
        if conjectures:
            issues.append(f"Unproven conjectures must route to a separate scientific-gap branch: {conjectures}")
            status, reason, at = "BLOCK", "UNVERIFIED_CONJECTURE", "claims"

    # Pass 2: require >= 3 distinct routes including keep_original
    kinds = {r.kind for r in ledger.pass2_routes}
    route_ids = {r.route_id for r in ledger.pass2_routes}
    if len(ledger.pass2_routes) < 3:
        issues.append(f"Pass 2 requires at least 3 competing routes (found {len(ledger.pass2_routes)}).")
        status, reason, at = "HOLD", "INCOMPLETE", "routes"
    if "keep_original" not in kinds:
        issues.append("Pass 2 missing explicit `keep_original` control route.")
        status, reason, at = "HOLD", "INCOMPLETE", "routes"
    if "restrained_edit" not in kinds:
        warnings.append("Pass 2 has no `restrained_edit` candidate route.")
    if not (kinds & {"structural_reordering", "alternative_hook"}):
        warnings.append("Pass 2 has no full architectural/alternative-hook candidate route.")

    pitches = [re.sub(r"\W+", " ", r.pitch_30s.lower()).strip() for r in ledger.pass2_routes]
    if len(pitches) != len(set(pitches)):
        issues.append("Pass 2 competing routes have duplicate 30-second pitches — routes must be genuinely distinct.")
        status, reason, at = "BLOCK", "DUPLICATE_ROUTES", "routes"
    for r in ledger.pass2_routes:
        if not r.most_dangerous_misread.strip():
            issues.append(f"Route {r.route_id!r} missing `most_dangerous_misread`.")
        if not r.abort_conditions:
            issues.append(f"Route {r.route_id!r} missing `abort_conditions`.")

    if ledger.selected_route_id is not None and ledger.selected_route_id not in route_ids:
        issues.append(f"Selected route {ledger.selected_route_id!r} not present in pass2_routes.")
        status, reason, at = "BLOCK", "MISSING_TARGET", "selected_route"

    # Open scientific gaps MUST hold release closure
    if ledger.pass1_scientific_gaps:
        issues.append(f"Pass 1 has {len(ledger.pass1_scientific_gaps)} unresolved scientific gap(s).")
        if status == "PASS":
            status, reason, at = "HOLD", "OPEN_GAP", "gaps"

    # Pass 3: objection-driven transitions MUST NOT be empty
    if not ledger.pass3_objection_steps:
        issues.append("Pass 3 missing objection-driven progression records.")
        if status == "PASS":
            status, reason, at = "HOLD", "INCOMPLETE", "objections"

    # Pass 4: commitment closure & anti-drift checks MUST NOT be empty
    if not ledger.pass4_commitments:
        issues.append("Pass 4 missing commitment-payoff verification checks.")
        if status == "PASS":
            status, reason, at = "HOLD", "INCOMPLETE", "commitments"
    for chk in ledger.pass4_commitments:
        if not chk.resolved:
            issues.append(f"Pass 4 unresolved promise ({chk.promise_source}): {chk.promise_text[:80]}")
            if status == "PASS":
                status, reason, at = "HOLD", "INCOMPLETE", "commitments"
        if chk.double_deleted_example_detected:
            issues.append(f"Pass 4 double-deleted example detected near: {chk.promise_text[:60]}")
            status, reason, at = "BLOCK", "REGRESSION", "commitments"
        if chk.half_renamed_symbols:
            issues.append(f"Pass 4 half-renamed symbols: {chk.half_renamed_symbols}")
            status, reason, at = "BLOCK", "SYMBOL_DRIFT", "commitments"
        if chk.stale_caption_detected:
            issues.append(f"Pass 4 stale caption detected for: {chk.promise_text[:60]}")
            status, reason, at = "BLOCK", "STALE_CAPTION", "commitments"

    # Pass 5: delivered artifact check MUST exist, be inspected, passed, and hash-current
    if ledger.pass5_delivery is None:
        issues.append("Pass 5 missing delivered artifact inspection.")
        if status == "PASS":
            status, reason, at = "HOLD", "INCOMPLETE", "delivery"
    else:
        d = ledger.pass5_delivery
        if d.margin_or_font_cheat_detected:
            issues.append("Pass 5 BLOCKED: illegal margin/font/spacing compression detected.")
            status, reason, at = "BLOCK", "FAILED_DELIVERY", "delivery"
        if d.proof_or_condition_weakened:
            issues.append("Pass 5 BLOCKED: proof or theorem condition weakened to fit budget.")
            status, reason, at = "BLOCK", "FAILED_DELIVERY", "delivery"
        if d.main_body_hard_limit is not None and d.main_body_pages > d.main_body_hard_limit:
            issues.append(
                f"Pass 5 BLOCKED: main_body_pages={d.main_body_pages} exceeds hard limit {d.main_body_hard_limit}."
            )
            status, reason, at = "BLOCK", "FAILED_DELIVERY", "delivery"
        if d.overflow_or_clip_count > 0:
            issues.append(f"Pass 5 BLOCKED: {d.overflow_or_clip_count} visual overflow/clipping defect(s).")
            status, reason, at = "BLOCK", "FAILED_DELIVERY", "delivery"
        if not d.passed:
            issues.append("Pass 5 BLOCKED: delivered artifact check did not pass.")
            status, reason, at = "BLOCK", "FAILED_DELIVERY", "delivery"
        elif not d.inspected:
            issues.append("Pass 5 HOLD: delivered artifact has not been inspected.")
            if status == "PASS":
                status, reason, at = "HOLD", "INCOMPLETE", "delivery"
        elif live_artifact_sha256 and d.artifact_sha256 and d.artifact_sha256 != live_artifact_sha256:
            issues.append("Pass 5 HOLD: delivered artifact hash is stale relative to current artifact.")
            if status == "PASS":
                status, reason, at = "HOLD", "STALE_ARTIFACT", "delivery"
        if not d.official_policy_url.strip() or not d.verified_date.strip():
            warnings.append("Pass 5 missing primary-source official policy URL or verified_date.")

    return {
        "passed": len(issues) == 0,
        "status": status,
        "reason": reason,
        "at": at,
        "issues": issues,
        "warnings": warnings,
        "route_count": len(ledger.pass2_routes),
        "keep_original_eligible": "keep_original" in kinds,
        "scientific_gaps_count": len(ledger.pass1_scientific_gaps),
        "retracted_edits_count": len(ledger.retracted_edits),
    }
