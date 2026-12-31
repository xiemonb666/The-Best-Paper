"""Paper Studio v15 — Five-Pass Whole-Paper Reconstruction Engine (§5).

Implements the five explicitly separated reconstruction passes:
- Pass 1 (Science-Only Claims): Reduce the paper to refutable claims (object, conditions,
  visible info, actions, comparison class, cost, target, quantifiers, direction, magnitude,
  evidence, original attribution, exceptions, strongest alternative explanation) and isolate
  real scientific gaps into a separate derivation/experiment branch.
- Pass 2 (Multi-Route Competition): Compete >=3 genuinely distinct routes (including a
  restrained-edit route, an architectural-reordering route, and an explicit keep-original
  control) — each with 30-second pitch, keeper figure, driving reader question, strengths,
  most dangerous misread, and abort conditions. Bans Frankenstein splicing of flashy lines.
- Pass 3 (Objection-Driven Progression): Map reader stop-points & strongest reasonable
  objections to required next-paragraph evidence while trimming pure defensive padding.
- Pass 4 (Commitment & Payoff Audit): Verify Title/Abstract promises resolve downstream,
  first-use operational definitions appear before formulas, no double-deleted examples,
  no half-renamed symbols, no stale captions, and no forced story on already-clear drafts.
- Pass 5 (Delivered Artifact Verification): Bind official venue policy URL/date, rendered
  page dimensions, density/overflow checks, banning margin/font/proof shortcuts.
"""

from __future__ import annotations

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
    margin_or_font_cheat_detected: bool = False
    overflow_or_clip_count: int = 0
    proof_or_condition_weakened: bool = False
    passed: bool = False


class FivePassReconstructionLedger(Schema):
    """Complete auditable five-pass reconstruction artifact for any manuscript."""

    schema_version: str = "15.0"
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


def audit_five_pass_ledger(ledger: FivePassReconstructionLedger) -> dict[str, Any]:
    """Validate that a v15 five-pass reconstruction satisfies every §5 structural guardrail."""
    issues: list[str] = []
    warnings: list[str] = []

    if not ledger.pass1_claims:
        issues.append("Pass 1 missing refutable scientific claims.")
    else:
        unanchored = [c.claim_id for c in ledger.pass1_claims if not c.evidence_pointer.strip()]
        if unanchored:
            issues.append(f"Pass 1 claims lack evidence pointers: {unanchored}")
        conjectures = [
            c.claim_id
            for c in ledger.pass1_claims
            if c.original_attribution == "unproven_conjecture" and not c.scientific_gap_branch_required
        ]
        if conjectures:
            issues.append(f"Unproven conjectures must route to a separate scientific-gap branch: {conjectures}")

    # Pass 2: require >= 3 distinct routes including keep_original + restrained_edit + structural/alternative
    kinds = {r.kind for r in ledger.pass2_routes}
    if len(ledger.pass2_routes) < 3:
        issues.append(f"Pass 2 requires at least 3 competing routes (found {len(ledger.pass2_routes)}).")
    if "keep_original" not in kinds:
        issues.append("Pass 2 missing explicit `keep_original` control route.")
    if "restrained_edit" not in kinds:
        warnings.append("Pass 2 has no `restrained_edit` candidate route.")
    if not (kinds & {"structural_reordering", "alternative_hook"}):
        warnings.append("Pass 2 has no full architectural/alternative-hook candidate route.")

    pitches = [re.sub(r"\W+", " ", r.pitch_30s.lower()).strip() for r in ledger.pass2_routes]
    if len(pitches) != len(set(pitches)):
        issues.append("Pass 2 competing routes have duplicate 30-second pitches — routes must be genuinely distinct.")
    for r in ledger.pass2_routes:
        if not r.most_dangerous_misread.strip():
            issues.append(f"Route {r.route_id!r} missing `most_dangerous_misread`.")
        if not r.abort_conditions:
            issues.append(f"Route {r.route_id!r} missing `abort_conditions`.")

    # Pass 4: commitment closure & anti-drift checks
    for chk in ledger.pass4_commitments:
        if not chk.resolved:
            issues.append(f"Pass 4 unresolved promise ({chk.promise_source}): {chk.promise_text[:80]}")
        if chk.double_deleted_example_detected:
            issues.append(f"Pass 4 double-deleted example detected near: {chk.promise_text[:60]}")
        if chk.half_renamed_symbols:
            issues.append(f"Pass 4 half-renamed symbols: {chk.half_renamed_symbols}")
        if chk.stale_caption_detected:
            issues.append(f"Pass 4 stale caption detected for: {chk.promise_text[:60]}")

    # Pass 5: delivered artifact constraints
    if ledger.pass5_delivery is not None:
        d = ledger.pass5_delivery
        if d.margin_or_font_cheat_detected:
            issues.append("Pass 5 BLOCKED: illegal margin/font/spacing compression detected.")
        if d.proof_or_condition_weakened:
            issues.append("Pass 5 BLOCKED: proof or theorem condition weakened to fit budget.")
        if d.main_body_hard_limit is not None and d.main_body_pages > d.main_body_hard_limit:
            issues.append(
                f"Pass 5 BLOCKED: main_body_pages={d.main_body_pages} exceeds hard limit {d.main_body_hard_limit}."
            )
        if d.overflow_or_clip_count > 0:
            issues.append(f"Pass 5 BLOCKED: {d.overflow_or_clip_count} visual overflow/clipping defect(s).")
        if not d.official_policy_url.strip() or not d.verified_date.strip():
            warnings.append("Pass 5 missing primary-source official policy URL or verified_date.")

    return {
        "passed": len(issues) == 0,
        "issues": issues,
        "warnings": warnings,
        "route_count": len(ledger.pass2_routes),
        "keep_original_eligible": "keep_original" in kinds,
        "scientific_gaps_count": len(ledger.pass1_scientific_gaps),
        "retracted_edits_count": len(ledger.retracted_edits),
    }
