"""Strict schemas for scientific reconstruction, expression and evidence propagation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field, model_validator

from paperstudio.models import Schema

ProvenanceTag = Literal[
    "author_verbatim",
    "recomputable_corollary",
    "external_literature",
    "unverified_conjecture",
    "editorial_suggestion",
]

ExecutionSourceTag = Literal[
    "offline_rules_only",
    "live_model_call",
    "cached_response",
    "mixed_live_and_cache",
    "partial_incomplete",
    "external_agent_import",
]

VerificationStateTag = Literal[
    "verbatim_grounded",
    "condition_equivalent",
    "evidence_supported",
    "refuted_or_drifted",
    "missing_target",
    "scope_unsupported",
    "quarantined_unverified",
]

NarrativeMode = Literal[
    "paradox_or_anomaly",
    "construction_or_unification",
    "simplification_or_decision",
    "direct_clear_exposition",
    "no_story_needed",
]

InterventionStrategy = Literal[
    "keep_original",
    "fix_fact_only",
    "reorder_or_reexample",
    "figure_carries_explanation",
    "structural_rewrite",
]


class AssumptionCheck(Schema):
    assumption_id: str
    statement: str  # FULL untruncated statement (v16 zero-truncation invariant)
    source_node_id: str
    source_file: str = ""
    page: int | None = None
    full_statement_sha256: str = ""
    display_preview: str = ""
    truncated: bool = False
    scope_type: Literal["quantifier", "hypothesis", "budget_or_cost", "boundary_condition", "general"] = "general"
    flip_if_dropped: str
    provenance: ProvenanceTag = "author_verbatim"
    verified_status: Literal["grounded", "needs_verification", "contradicted"] = "grounded"


class SymbolConflictRecord(Schema):
    symbol: str
    first_use_node_id: str
    first_use_page: int | None = None
    definition_node_id: str | None = None
    definition_page: int | None = None
    issue_kind: Literal["used_before_definition", "redefined_with_different_role", "undefined_symbol"]
    evidence_snippets: list[str] = Field(default_factory=list)


class OrphanedAdviceRecord(Schema):
    node_id: str
    page: int | None = None
    snippet: str
    reason: str
    provenance: ProvenanceTag = "editorial_suggestion"


class FalsificationVerdict(Schema):
    target_id: str
    target_kind: Literal["assumption", "equivalence", "counterexample", "missing_control", "intervention", "claim"]
    provenance: ProvenanceTag
    verdict: Literal["confirmed", "refuted", "needs_review", "quarantined_unverified"]
    verification_state: VerificationStateTag = "verbatim_grounded"
    evidence_pointer: str
    rationale: str


class ScientificSufficiencyGate(Schema):
    status: Literal["SUFFICIENT_FOR_EXPOSITION", "STOP_EVIDENCE_GAP", "CAUTION_MISSING_CONTROLS"]
    blocking_gaps: list[str] = Field(default_factory=list)
    missing_controls: list[str] = Field(default_factory=list)
    should_halt_polishing: bool = False
    guidance: str = ""


class ResearchCoverage(Schema):
    """Coverage of in-scope evidence units. A unit ID denotes a manuscript node offline."""

    schema_version: str = "17.0"
    execution_source: ExecutionSourceTag = "offline_rules_only"
    status: Literal["complete", "partial", "incomplete_truncated"] = "complete"
    submitted_units: list[str] = Field(default_factory=list)
    evaluated_units: list[str] = Field(default_factory=list)
    uncovered_units: list[str] = Field(default_factory=list)
    truncation_occurred: bool = False

    @model_validator(mode="after")
    def _record_gaps(self) -> "ResearchCoverage":
        covered = set(self.evaluated_units)
        missing = (key for key in self.submitted_units if key not in covered)
        self.uncovered_units = list(dict.fromkeys([*self.uncovered_units, *missing]))
        if self.status == "complete" and (self.uncovered_units or self.truncation_occurred):
            self.status = "partial"
        return self


class DecisionReconstruction(ResearchCoverage):
    """Science Track output: lossless reconstruction of decision, baselines, full assumptions & falsification verdicts."""

    manuscript_sha256: str
    total_nodes_scanned: int = 0
    problem_decision: str
    strongest_baseline: str
    information_and_cost_axes: list[str] = Field(default_factory=list)
    contribution_types: list[str] = Field(default_factory=list)
    detected_domains: list[str] = Field(default_factory=list)
    domain_review_guidance: list[dict[str, Any]] = Field(default_factory=list)
    assumptions: list[AssumptionCheck] = Field(default_factory=list)
    regime_bindings: list[dict[str, str]] = Field(default_factory=list)
    regime_bindings_sha256: str = ""
    arithmetic_checks: list[dict[str, str]] = Field(default_factory=list)
    evidence_tables_and_notes: list[dict[str, Any]] = Field(default_factory=list)
    symbol_conflicts: list[SymbolConflictRecord] = Field(default_factory=list)
    orphaned_advice: list[OrphanedAdviceRecord] = Field(default_factory=list)
    unverified_conjectures_quarantined: list[dict[str, Any]] = Field(default_factory=list)
    falsification_verdicts: list[FalsificationVerdict] = Field(default_factory=list)
    claim_evidence_checks: list[dict[str, Any]] = Field(default_factory=list)
    sufficiency_gate: ScientificSufficiencyGate


class ReaderStateCheckpoint(Schema):
    """Pass 1 (Forward Reader-Order Lock): exact state of reader belief at each structural milestone."""

    stage: Literal["title", "abstract", "first_figure", "intro_end", "pre_core_result", "ending"]
    node_id: str | None = None
    page: int | None = None
    defined_symbols_so_far: list[str] = Field(default_factory=list)
    forward_undefined_symbols: list[str] = Field(default_factory=list)
    inferable_now: str
    likely_misconception: str
    open_question: str


class PayoffTraceItem(Schema):
    """Pass 2 (Backward Payoff & Deletion Trace): maps early promise/foreshadow to actual downstream resolution."""

    foreshadow_node_id: str
    foreshadow_page: int | None = None
    foreshadow_snippet: str
    payoff_node_id: str | None = None
    payoff_page: int | None = None
    status: Literal["resolved", "late_definition", "unpaid_promise", "redundant_repetition"]
    deletion_loss_hypothesis: str


class WholePaperCoherenceLink(Schema):
    """Couples a reader-expectation chain with independent scientific dependencies across the full manuscript."""

    link_id: str
    anchor_node_id: str
    anchor_page: int | None = None
    reader_question: str
    prior_judgment: str
    key_evidence: str
    inference: str
    next_decision: str
    upstream_definition_nodes: list[str] = Field(default_factory=list)
    downstream_impact_nodes: list[str] = Field(default_factory=list)
    preserved_invariants: list[str] = Field(default_factory=list)


class EditorialInterventionRecord(Schema):
    """Actionable, non-prescriptive, falsifiable intervention record with explicit failure risk."""

    intervention_id: str
    anchor_node_id: str
    anchor_page: int | None = None
    recommended_strategy: InterventionStrategy
    alternatives_considered: list[InterventionStrategy] = Field(default_factory=list)
    provenance: ProvenanceTag = "editorial_suggestion"
    reader_distinction_needed: str
    most_likely_misunderstanding: str
    falsifiable_reader_test: str
    downstream_ripple_node_ids: list[str] = Field(default_factory=list)
    evidence_source_ids: list[str] = Field(default_factory=list)
    frozen_by_upstream_conflict: bool = False
    freeze_reason: str = ""

    @model_validator(mode="after")
    def _ban_unverified_conjecture_as_executable(self) -> "EditorialInterventionRecord":
        if self.provenance == "unverified_conjecture" and self.recommended_strategy != "keep_original":
            raise ValueError("Unverified conjectures must be quarantined and cannot become executable manuscript edits.")
        return self


class ExpressionTrace(ResearchCoverage):
    """Expression Track output: Pass 1 forward lock + Pass 2 backward payoff + whole-paper coherence."""

    manuscript_sha256: str
    narrative_mode: NarrativeMode
    narrative_mode_rationale: str
    forward_checkpoints: list[ReaderStateCheckpoint] = Field(default_factory=list)
    payoff_traces: list[PayoffTraceItem] = Field(default_factory=list)
    defensive_disclaimers: list[dict[str, Any]] = Field(default_factory=list)
    redundant_passages: list[dict[str, Any]] = Field(default_factory=list)
    abrupt_ending_detected: bool = False
    coherence_links: list[WholePaperCoherenceLink] = Field(default_factory=list)
    interventions: list[EditorialInterventionRecord] = Field(default_factory=list)


class DownstreamImpactReport(Schema):
    """Deterministic propagation report when an upstream evidence item or knowledge row changes."""

    schema_version: str = "16.0"
    trigger_table: str
    changed_evidence_ids: list[str]
    source_version_sha256: str
    affected_intervention_ids: list[str] = Field(default_factory=list)
    frozen_intervention_ids: list[str] = Field(default_factory=list)
    affected_prompt_blocks: list[str] = Field(default_factory=list)
    before_after_summary: dict[str, Any] = Field(default_factory=dict)


class ResearchAnalysisBundle(ResearchCoverage):
    """Unified Science, Expression and source-versioned Knowledge bundle."""

    manuscript_sha256: str
    knowledge_source_version: str
    knowledge_source_sha256: str
    science_track: DecisionReconstruction
    expression_track: ExpressionTrace
    five_pass_ledger: Any = None
    five_pass_audit: dict[str, Any] | None = None
