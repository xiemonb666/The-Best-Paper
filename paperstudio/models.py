"""Shared project, source, editorial, validation and provider contracts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, computed_field, field_validator, model_validator


def new_id() -> str:
    return uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Identifier = Annotated[str, Field(min_length=1)]
Offset = Annotated[int, Field(ge=0)]
Format = Literal["latex", "markdown", "pdf", "pdf_compare"]
EvidenceSource = Literal["computed", "model", "author", "human"]
ProviderTier = Literal["LOCAL_OFFLINE", "LOCAL_MODEL", "EXTERNAL_CLI", "EXTERNAL_API"]
CheckStatus = Literal["PASS", "WARN", "BLOCK"]
VerificationStatus = Literal[
    "MISSING", "RUNNING", "COMPLETE", "FAILED", "UNVERIFIABLE", "STALE", "CONTAMINATED",
    "PROVED_BY_DETERMINISTIC_CHECK", "SUPPORTED_BY_SOURCE", "SUPPORTED_BY_INDEPENDENT_REVIEW",
    "AUTHOR_CONFIRMED", "CONTRADICTED", "UNRESOLVED",
]
StructuralOpKind = Literal[
    "MOVE_SECTION_SUBTREE", "MOVE_BLOCK", "SPLIT_AT_PROPOSITION", "MERGE_WITH_DISPOSITIONS",
    "PROMOTE_RESULT", "DEMOTE_TO_APPENDIX", "INSERT_EVIDENCE_BRIDGE", "REORDER_SIBLINGS",
]
DestinationPosition = Literal[
    "BEFORE_NODE", "AFTER_NODE", "BEFORE_SECTION", "AFTER_SECTION", "FIRST_CHILD", "LAST_CHILD",
]
ChangeClass = Literal["EQUIVALENT", "NARROWED", "EVIDENCE_CORRECTED", "UNSUPPORTED_DRIFT"]
Decision = Literal["pending", "accept", "reject", "custom", "deferred"]
ReadingStatus = Literal["unread", "reviewed", "question", "discuss_external"]
MatchConfidence = Literal["exact", "approximate", "unmatched"]
ISSUE_DIMENSIONS = (
    "curiosity_tension", "clarity_expression", "formula_math", "visual_figure",
    "coherence_flow", "anti_defense", "citation_bib", "scientific_rigor",
    "keep_strength", "macro_architecture", "formula_clarity", "figure_visual",
    "memory_anchor", "over_defense", "repetition_bloat", "prose_clarity", "citation_rigor",
    "title_header", "appendix_architecture", "page_budget", "anonymity_compliance",
)
ProposalKind = Literal[
    "replace", "insert", "delete", "move", "split", "merge", "keep", "scientific_gap", "figure_upgrade",
]
NodeType = Literal[
    "title", "running_title",
    "section", "paragraph", "heading", "abstract", "theorem", "lemma", "proposition",
    "corollary", "definition", "assumption", "proof", "equation", "figure", "table",
    "algorithm", "list", "code", "comment", "other",
]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Entity(Schema):
    id: str = Field(default_factory=new_id, min_length=1)


class Project(Entity):
    name: str
    project_dir: str
    format: Format
    entrypoint: str
    version: Offset = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class SourceFile(Entity):
    path: str
    sha256: Digest
    size_bytes: Offset
    encoding: str | None = "utf-8"
    media_type: str = "text/plain"
    read_only: bool = False
    occurrence_ids: list[str] = Field(default_factory=list)


class Snapshot(Entity):
    project_id: str
    files: list[SourceFile]
    created_at: datetime = Field(default_factory=utcnow)


class Revision(Entity):
    project_id: str
    snapshot_id: str
    version: Offset
    parent_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


def _check_rects(rects: list[list[float]], pages: dict[int, list[list[float]]]) -> None:
    for group in (rects, *pages.values()):
        for rect in group:
            if len(rect) != 4 or not (0 <= rect[0] <= rect[2] <= 1 and 0 <= rect[1] <= rect[3] <= 1):
                raise ValueError("PDF rectangles must be normalized [x0, y0, x1, y1]")


class Anchor(Schema):
    """Zero-based half-open offsets. Lines and PDF pages start at one."""

    source_file_id: str
    source_sha256: Digest
    byte_start: Offset
    byte_end: Offset
    char_start: Offset
    char_end: Offset
    utf16_start: Offset
    utf16_end: Offset
    line_start: int = Field(ge=1)
    line_end: int = Field(ge=1)
    occurrence_id: str = ""
    node_id: str | None = None
    original_span_sha256: Digest
    left_context: str = ""
    right_context: str = ""
    pdf_match_confidence: Literal["exact", "sentence_span", "approximate", "unmatched"] | None = None
    pdf_page: int | None = Field(default=None, ge=1)
    pdf_rects: list[list[float]] = Field(default_factory=list)
    pdf_page_rects: dict[Annotated[int, Field(ge=1)], list[list[float]]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_ranges(self) -> Anchor:
        if self.byte_end < self.byte_start:
            raise ValueError("reversed byte range")
        if self.char_end < self.char_start:
            raise ValueError("reversed char range")
        if self.utf16_end < self.utf16_start:
            raise ValueError("reversed utf16 range")
        if self.line_end < self.line_start:
            raise ValueError("reversed line range")
        if self.pdf_rects or self.pdf_page_rects:
            _check_rects(self.pdf_rects, self.pdf_page_rects)
        return self


class StructuralNode(Entity):
    type: NodeType
    section_number: str | None = None
    parent_id: str | None = None
    order_index: Offset = 0
    label: str | None = None
    title: str | None = None
    text: str
    anchor: Anchor
    read_only: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class PdfPageInfo(Schema):
    page: int = Field(ge=1)
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    image_filename: str
    render_sha256: str = Field(default="", pattern=r"^(?:[0-9a-f]{64})?$")
    side: Literal["before", "after"] = "before"


class IngestResult(Schema):
    metadata: dict[str, Any] = Field(default_factory=dict)
    pdf_pages: list[PdfPageInfo] = Field(default_factory=list)
    format: Format
    entrypoint: str
    files: list[SourceFile]
    nodes: list[StructuralNode]
    objects: dict[str, bytes]
    warnings: list[str] = Field(default_factory=list)
    bib_keys: list[str] = Field(default_factory=list)


class ClaimRelation(Schema):
    subject: str = ""
    baseline: str = ""
    metric: str = ""
    value: str = ""
    unit: str = ""
    condition: str = ""
    direction: str = ""
    denominator: str = ""
    evidence_anchor: Anchor | None = None


class Claim(Entity):
    scope: Literal["assertion", "source_provenance"] = "assertion"
    text: str
    relations: list[ClaimRelation] = Field(default_factory=list)
    anchors: list[Anchor] = Field(default_factory=list)
    evidence_source: EvidenceSource = "computed"
    verified: bool = False


class Dependency(Schema):
    """A requires_definition edge points from the consumer to its prerequisite."""

    source_proposal_id: str
    target_proposal_id: str
    kind: Literal[
        "requires_definition", "co_required", "conflicts_with", "ordering",
        "narrative_arc", "notation_consistency", "claim_evidence",
    ] = "requires_definition"
    reason: str = ""
    term: str | None = None
    claim_id: str | None = None


class PatchOp(Schema):
    op: Literal["replace", "insert", "delete"]
    anchor: Anchor
    new_text: str = ""
    rationale: str = ""
    edit_instruction: str = ""
    target_anchor: Anchor | None = None
    op_id: str = ""
    rationale_id: str = ""
    claim_ids: list[str] = Field(default_factory=list)
    role: str = ""

    @model_validator(mode="before")
    @classmethod
    def replacement_input(cls, data):
        if isinstance(data, dict) and "actual_replacement_text" in data:
            data = dict(data)
            text = data.pop("actual_replacement_text")
            if data.setdefault("new_text", text) != text:
                raise ValueError("Conflicting replacement text fields")
        return data

    @computed_field
    @property
    def actual_replacement_text(self) -> str:
        """Keep a single source of truth for v12 operations and reverse manifests."""
        return self.new_text


class PatchSet(Entity):
    proposal_ids: list[str] = Field(default_factory=list)
    ops: list[PatchOp] = Field(default_factory=list)
    reverse_ops: list[PatchOp] = Field(default_factory=list)


class EditorialRationale(Schema):
    rationale_id: Identifier = Field(default_factory=new_id)
    why_hard_to_read: str = ""
    reader_misconception: str = ""
    how_revised: str = ""
    tradeoff_cost: str = ""
    guard_conditions: list[str] = Field(default_factory=list)
    evidence_ids: list[Identifier] = Field(default_factory=list)


class AtomicEdit(Schema):
    op_id: Identifier = Field(default_factory=new_id)
    kind: StructuralOpKind | Literal["replace", "insert", "delete", "figure_upgrade"]
    rationale_id: str = ""
    role: str = ""
    source_anchors: list[Anchor] = Field(default_factory=list)
    destination_anchor: Anchor | Identifier | None = None
    destination_position: DestinationPosition | None = None
    claim_ids: list[Identifier] = Field(default_factory=list)
    ops: list[PatchOp] = Field(default_factory=list)


class SemanticParaphraseDisposition(Schema):
    """Adjudication for an exact source and revised span pair."""

    claim_id: str = ""
    source_anchors: list[Anchor] = Field(min_length=1)
    revised_anchors: list[Anchor] = Field(min_length=1)
    verified: bool = False
    verification_status: VerificationStatus = "MISSING"
    evidence_ids: list[Identifier] = Field(default_factory=list)
    rationale: str = ""


class EditorialTransaction(Schema):
    transaction_id: Identifier = Field(default_factory=new_id)
    project_revision_id: Identifier
    proposal_ids: list[Identifier] = Field(default_factory=list)
    edits: list[AtomicEdit] = Field(min_length=1)
    rationales: list[EditorialRationale] = Field(default_factory=list)
    semantic_paraphrases: list[SemanticParaphraseDisposition] = Field(default_factory=list)
    allow_read_only_replace: bool = False

    @model_validator(mode="after")
    def _check_references(self) -> EditorialTransaction:
        ids = {r.rationale_id for r in self.rationales}
        if len(ids) != len(self.rationales) or len({e.op_id for e in self.edits}) != len(self.edits):
            raise ValueError("Duplicate edit or rationale ID in transaction")
        if any(e.rationale_id and e.rationale_id not in ids for e in self.edits):
            raise ValueError("Unknown editorial rationale")
        return self


class ValidationCheck(Schema):
    code: str
    status: CheckStatus
    message: str
    source: EvidenceSource = "computed"
    proposal_id: str | None = None
    anchor: Anchor | None = None
    resolution_options: list[str] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class ValidationReport(Schema):
    status: CheckStatus = "PASS"
    checks: list[ValidationCheck] = Field(default_factory=list)
    change_class: ChangeClass = "EQUIVALENT"
    source: EvidenceSource = "computed"

    @model_validator(mode="after")
    def check_severity(self) -> ValidationReport:
        levels = ("PASS", "WARN", "BLOCK")
        self.status = max([self.status, *(c.status for c in self.checks)], key=levels.index)
        return self


class BlockingReason(Schema):
    code: Identifier
    message: str = ""
    proposal_ids: list[Identifier] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class EvidenceRequirement(Schema):
    code: Identifier
    message: str = ""
    status: VerificationStatus = "MISSING"
    proposal_ids: list[Identifier] = Field(default_factory=list)


class CandidateAssessment(Schema):
    analysis_binding: dict[str, str] = Field(default_factory=dict)
    candidate_hash: Digest | None = None
    project_revision_id: str = ""
    mode: Literal["preview", "accepted"] = "accepted"
    materialization_status: VerificationStatus = "MISSING"
    guard_status: CheckStatus = "BLOCK"
    baseline_clean: bool = False
    claim_audit_certified: bool = False
    coherence_verdict: str = "UNRESOLVED"
    visual_status: VerificationStatus = "MISSING"
    evaluation_status: VerificationStatus = "MISSING"
    compilation_requested: bool = False
    compilation_status: VerificationStatus = "MISSING"
    draft_eligible: bool = False
    verified_eligible: bool = False
    blocking_reasons: list[BlockingReason] = Field(default_factory=list)
    missing_evidence: list[EvidenceRequirement] = Field(default_factory=list)
    evidence_digests: dict[Identifier, Digest] = Field(default_factory=dict)
    validation: ValidationReport | None = None


class AuthorSignOff(Schema):
    pair_sha256: Digest
    codes: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=utcnow)


def canonical_issue_dimension(value: str) -> str:
    return "formula_clarity" if value == "formula_intuition" else value


class Proposal(Entity):
    model_config = ConfigDict(validate_assignment=True)

    theme_id: str | None = None
    issue_id: str | None = None
    supersedes_proposal_id: str | None = None
    move_position: Literal["before", "after"] = "before"
    structural_kind: StructuralOpKind | None = None
    destination_position: DestinationPosition | None = None
    allow_read_only_replace: bool = False
    semantic_paraphrases: list[SemanticParaphraseDisposition] = Field(default_factory=list)
    bundle_id: str | None = None
    reading_status: ReadingStatus = "unread"
    approval_status: Literal["proposed", "author_approved"] = "proposed"
    guard_exempt_intent: Literal["none", "illustrative_toy_example", "global_alpha_renaming"] = "none"
    match_confidence: MatchConfidence | None = None
    rationales_i18n: dict[str, dict[str, str]] = Field(default_factory=dict)
    after_pdf_page: int | None = Field(default=None, ge=1)
    after_pdf_rects: list[list[float]] = Field(default_factory=list)
    after_pdf_page_rects: dict[Annotated[int, Field(ge=1)], list[list[float]]] = Field(default_factory=dict)
    after_pdf_match_confidence: Literal["exact", "sentence_span", "approximate", "unmatched"] | None = None
    author_signoff: AuthorSignOff | None = None
    author_decision: Literal["pending", "accepted", "rejected"] = "pending"
    verification_status: VerificationStatus = "MISSING"
    dependency_kind: Literal["typographic_only", "scientific", "unresolved"] = "unresolved"
    evidence_paths: list[str] = Field(default_factory=list)
    kind: ProposalKind = "replace"
    category: str = ""
    issue_dimension: str = ""
    what_changed_summary: str = ""
    _normalize_dimension = field_validator("issue_dimension", mode="before")(canonical_issue_dimension)
    scientific_charm_hook: str = ""
    severity: str = "medium"
    evidence_source: EvidenceSource = "computed"
    section_title: str = ""
    title: str = ""
    why_hard_to_read: str = ""
    reader_misconception: str = ""
    how_revised: str = ""
    rationale: str = ""
    edit_instruction: str = ""
    tradeoff_cost: str = ""
    guard_conditions: list[str] = Field(default_factory=list)
    exemplar_ids: list[str] = Field(default_factory=list)
    claim_ids: list[str] = Field(default_factory=list)
    source_anchors: list[Anchor] = Field(default_factory=list)
    suggested_ops: list[PatchOp] = Field(default_factory=list)
    custom_ops: list[PatchOp] = Field(default_factory=list)
    status: Decision = "pending"
    guard_status: Literal["PASS", "WARN", "BLOCK", "UNVERIFIED"] = "UNVERIFIED"
    change_class: ChangeClass = "EQUIVALENT"
    guard_checks: list[ValidationCheck] = Field(default_factory=list)
    reader_expectation_before: str = ""
    reader_expectation_gap: str = ""
    reader_takeaway_after: str = ""


    @field_validator("severity", "status")
    @classmethod
    def validate_block_decision(cls, value, info):
        severity = value if info.field_name == "severity" else info.data.get("severity", "")
        status = value if info.field_name == "status" else info.data.get("status")
        if severity.strip().casefold() == "block" and status in ("accept", "custom"):
            raise ValueError("BLOCK severity is diagnostic only")
        return value

    @property
    def is_blocking(self) -> bool:
        return self.severity.strip().casefold() == "block"

    @computed_field
    @property
    def preview_status(self) -> Literal["included", "excluded"]:
        """Preview selection is independent of who, if anyone, approved an edit."""
        return "included" if not self.is_blocking and self.status in ("accept", "custom", "pending") else "excluded"

    @model_validator(mode="before")
    @classmethod
    def migrate_review_fields(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            data.pop("preview_status", None)
            if ("author_decision" not in data and data.get("approval_status") == "author_approved"
                    and data.get("status") in {"accept", "custom"}):
                data["author_decision"] = "accepted"
        return data

    @computed_field
    @property
    def actual_replacement_text(self) -> str | None:
        """Multiple replacements retain their own text on each operation."""
        ops = self.custom_ops if self.status == "custom" else self.suggested_ops
        texts = [op.new_text for op in ops if op.op != "delete"]
        return texts[0] if len(texts) == 1 else None

    @model_validator(mode="before")
    @classmethod
    def replacement_input(cls, data):
        if not isinstance(data, dict) or "actual_replacement_text" not in data:
            return data
        data = dict(data)
        text = data.pop("actual_replacement_text")
        key = "custom_ops" if data.get("status") == "custom" else "suggested_ops"
        ops = [PatchOp.model_validate(op) for op in data.get(key, ())]
        texts = [op.new_text for op in ops if op.op != "delete"]
        if text is not None and not ops:
            anchors = data.get("source_anchors", ())
            kind = data.get("kind", "replace")
            if len(anchors) != 1 or kind not in ("replace", "insert", "split", "figure_upgrade"):
                raise ValueError("Replacement text requires one unambiguous source anchor")
            data[key] = [PatchOp(op="insert" if kind == "insert" else "replace",
                                 anchor=anchors[0], new_text=text)]
        elif text != (texts[0] if len(texts) == 1 else None):
            raise ValueError("Proposal and operation replacement text disagree")
        return data

    @model_validator(mode="after")
    def check_after_rects(self) -> Proposal:
        if self.approval_status == "author_approved" and self.status not in ("accept", "custom"):
            self.approval_status = "proposed"
        if not self.rationale and self.why_hard_to_read:
            self.rationale = self.why_hard_to_read
        if not self.edit_instruction and self.how_revised:
            self.edit_instruction = self.how_revised
        if self.after_pdf_rects or self.after_pdf_page_rects:
            _check_rects(self.after_pdf_rects, self.after_pdf_page_rects)
        return self


class DecisionEvent(Entity):
    project_id: str
    action: str
    proposal_id: str | None = None
    proposal_ids: list[str] = Field(default_factory=list)
    rationale: str = ""
    actor: str = "author"
    candidate_hash: str = ""
    version: Offset
    before_revision_id: str | None = None
    after_revision_id: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class ProviderConsent(Entity):
    provider: str
    tier: ProviderTier
    granted: bool = False
    model: str
    endpoint: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class ModelRun(Entity):
    """Provider ledger event, including requests rejected before dispatch.

    In usage, metered_tokens is null unless the provider reported a total or
    both directions. reserved_tokens is the initial budget estimate. The
    legacy total_tokens field is the amount charged against the budget,
    which can be an estimate (estimated=1). output_sha256 covers the exact
    UTF-8 model text, before schema validation. A cache hit carries the
    original completion metadata and identifies the successful source run.
    Legacy events and providers that omit model identity retain nulls.
    """

    evaluation_run_id: str | None = None
    bypass_cache: bool = False
    finish_reason: str | None = None
    returned_model: str | None = None
    output_sha256: Digest | None = None
    cache_source_run_id: Identifier | None = None
    provider: str
    tier: ProviderTier
    model: str
    task: str
    input_sha256: Digest
    prompt_version: str
    consent: str | None = None
    usage: dict[str, int | float | None] = Field(default_factory=dict)
    status: Literal["pending", "success", "cached", "failed", "cancelled",
                    "rejected_before_dispatch"] = "pending"
    error: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class EpistemicTensionStep(Schema):
    """What the reader expects and learns at one point in the argument."""

    node_id: str = ""
    question: str = ""
    expectation: str = ""
    tension: str = ""
    resolution: str = ""
    next_question: str = ""


class NotationEntry(Schema):
    symbol: str
    meaning: str = ""
    definition_node_id: str | None = None
    first_use_node_id: str | None = None
    scope: str = ""
    usage_node_ids: list[str] = Field(default_factory=list)


class ClaimEvidenceLink(Schema):
    claim_id: str
    evidence_node_ids: list[str] = Field(default_factory=list)
    citation_keys: list[str] = Field(default_factory=list)
    evidence_source: EvidenceSource = "computed"
    gap: str = ""


class FigureRoleEntry(Schema):
    node_id: str
    role: str = ""
    takeaway: str = ""
    claim_ids: list[str] = Field(default_factory=list)


class SkimStackAudit(Schema):
    """Check whether the parts a reader skims convey the same result."""

    title: str = ""
    abstract: str = ""
    headings: list[str] = Field(default_factory=list)
    captions: list[str] = Field(default_factory=list)
    takeaway: str = ""
    gaps: list[str] = Field(default_factory=list)


class PaperEpistemicModel(Schema):
    competing_hypotheses: list[dict[str, Any]] = Field(default_factory=list)
    baseline_reductions: list[dict[str, Any]] = Field(default_factory=list)
    core_question: str = ""
    central_claim: str = ""
    tension_steps: list[EpistemicTensionStep] = Field(default_factory=list)
    notation: list[NotationEntry] = Field(default_factory=list)
    claim_evidence_links: list[ClaimEvidenceLink] = Field(default_factory=list)
    figure_roles: list[FigureRoleEntry] = Field(default_factory=list)
    skim_stack: SkimStackAudit = Field(default_factory=SkimStackAudit)


class UpgradeBundle(Entity):
    title: str = ""
    rationale: str = ""
    proposal_ids: list[str] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)


class DiagnosisPlanHeader(Schema):
    manuscript_sha256: Digest
    project_version: Offset
    workflow_stage: str = Field(min_length=1)


@dataclass(frozen=True)
class CandidatePreview:
    """Local inspection cache, excluded from project equality and serialization."""

    payload: bytes | None = field(default=None, compare=False)


class ProjectState(Schema):
    _candidate_preview: CandidatePreview = PrivateAttr(default_factory=CandidatePreview)

    ingest_metadata: dict[str, Any] = Field(default_factory=dict)
    analysis_binding: dict[str, str] = Field(default_factory=dict)
    companion_assessment: dict[str, Any] = Field(default_factory=dict)
    invalidation: dict[str, Any] = Field(default_factory=dict)
    source_directories: list[str] = Field(default_factory=list)
    project_revision_id: str = ""
    evidence_pointers: dict[Identifier, Digest] = Field(default_factory=dict)
    pdf_pages: list[PdfPageInfo] = Field(default_factory=list)
    companion_pdf_sha256: Digest | None = None
    revised_pdf_sha256: Digest | None = None
    revised_pdf_stale: bool = False
    rendered_proposal_ids: list[str] = Field(default_factory=list)
    rendered_compile_mode: Literal["preview", "accepted"] | None = None
    rendered_input_sha256: Digest | None = None
    preview_mode: Literal["preview", "accepted"] | None = None
    epistemic_model: PaperEpistemicModel | None = None
    upgrade_bundles: list[UpgradeBundle] = Field(default_factory=list)
    diagnosis_plan_header: DiagnosisPlanHeader | None = None
    project: Project
    files: list[SourceFile] = Field(default_factory=list)
    nodes: list[StructuralNode] = Field(default_factory=list)
    proposals: list[Proposal] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    dependencies: list[Dependency] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    bib_keys: list[str] = Field(default_factory=list)
    validation: ValidationReport | None = None
    model_runs: list[ModelRun] = Field(default_factory=list)
    consents: list[ProviderConsent] = Field(default_factory=list)
    can_undo: bool = False
    can_redo: bool = False

    @model_validator(mode="before")
    @classmethod
    def ignore_supplied_tally(cls, data):
        if isinstance(data, dict) and ("author_signoffs" in data or "signoffs_top" in data):
            data = dict(data)
            data.pop("author_signoffs", None)
            data.pop("signoffs_top", None)
        return data

    @computed_field
    @property
    def signoffs_top(self) -> int:
        return sum(p.author_signoff is not None for p in self.proposals)

    @computed_field
    @property
    def author_signoffs(self) -> int:
        """Legacy count of approvals. Scientific waivers are counted by signoffs_top."""
        return sum(p.approval_status == "author_approved" and p.status in ("accept", "custom")
                   for p in self.proposals)


class ExportResult(Schema):
    export_mode: Literal["anonymous", "private_audit"] = "anonymous"
    analysis_binding: dict[str, str] = Field(default_factory=dict)
    export_kind: Literal["verified", "draft"] | None = None
    candidate_hash: Digest | None = None
    compiled_pdf_path: str | None = None
    compiled_pdf_sha256: str | None = None
    changed_file_count: int = 0
    effective_edit_count: int = 0
    success: bool
    output_dir: str
    diff_path: str | None = None
    reverse_path: str | None = None
    validation: ValidationReport
    compiler_status: str = "not_requested"
    compiler_log: str = ""
    files: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SweepSegment(Schema):
    """Block-relative Python character offsets. Empty segments mark deletions."""

    start: Offset
    end: Offset
    text: str
    proposal_ids: list[str] = Field(default_factory=list)
    badges: list[str] = Field(default_factory=list)


class MergedBlock(Schema):
    node_id: str
    type: str
    text: str
    original_text: str
    anchor: Anchor
    segments: list[SweepSegment] = Field(default_factory=list)
    title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class MergedView(Schema):
    mode: Literal["accepted", "preview"]
    blocks: list[MergedBlock]
    warnings: list[str] = Field(default_factory=list)
    files: dict[str, str] = Field(default_factory=dict)
    selected_ids: list[str] = Field(default_factory=list)


class Exemplar(Entity):
    title: str
    status: Literal["legacy_v3", "candidate", "verified"] = "candidate"
    evidence: list[Anchor] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ReaderStudy(Entity):
    project_id: str
    revision_id: str
    observations: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)


RevisionEvent = DecisionEvent
ValidationResult = ValidationReport


# v8 evidence belongs to a particular edition. PDF coordinates are points,
# unlike the normalized rectangles used for preview overlays in Anchor.
class WorkEditionRef(Schema):
    work_id: Identifier
    edition_id: Identifier
    edition_kind: Literal["arxiv", "conference", "journal", "biorxiv", "supplement"]
    pdf_sha256: Digest
    source_url: str = ""
    venue: str = ""
    year: int | None = Field(default=None, ge=1)
    page_count: int | None = Field(default=None, ge=1)


class EvidenceSpan(Schema):
    span_id: Identifier
    work_id: Identifier
    edition_id: Identifier
    pdf_sha256: Digest
    page: int = Field(ge=1)
    bbox_pt: tuple[float, float, float, float]
    quote: str
    location_kind: str = "text"

    @field_validator("bbox_pt")
    @classmethod
    def _rectangle(cls, box):
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 and 0 <= y0 < y1):
            raise ValueError("Expected a non-empty PDF rectangle in points")
        return box

    def matches_edition(self, edition: WorkEditionRef) -> bool:
        return (self.work_id == edition.work_id and self.edition_id == edition.edition_id
                and self.pdf_sha256 == edition.pdf_sha256
                and (edition.page_count is None or self.page <= edition.page_count))


class EvidenceAtom(Schema):
    evidence_id: Identifier
    evidence_kind: Identifier
    source_anchors: list[EvidenceSpan | Anchor] = Field(default_factory=list)
    exact_statement: Identifier
    conditions: list[str] = Field(default_factory=list)
    population_or_dataset: str = ""
    intervention: str = ""
    comparator: str = ""
    metric: str = ""
    value_and_unit: str = ""
    uncertainty: str = ""
    evidence_level: Literal["observed", "formally_proved", "theorem_statement",
                            "experimental_measurement", "author_reported", "hypothesized"]
    verification_state: Identifier = "unverified"


class ScientificRelation(Schema):
    source_id: Identifier
    target_id: Identifier
    relation_kind: Literal[
        "REQUIRES", "DEFINES", "SUPPORTS", "CONTRADICTS", "WEAKENS", "RULES_OUT_UNDER",
        "IS_CONSISTENT_WITH", "SPECIAL_CASE_OF", "MOTIVATES", "DOES_NOT_ESTABLISH",
    ]
    applicable_conditions: list[str] = Field(default_factory=list)
    justification_anchors: list[EvidenceSpan | Anchor] = Field(default_factory=list)
    verification_state: Identifier = "unverified"


class CoverageItem(Schema):
    item_id: Identifier
    kind: Identifier = "artifact"
    required: bool = True
    status: Literal["available", "delivered", "inspected", "evidence_extracted",
                    "independently_checked", "resolved", "unresolved"]
    path: str | None = None
    page: int | None = Field(default=None, ge=1)
    note: str = ""


class CoverageManifest(Schema):
    items: list[CoverageItem] = Field(default_factory=list)
    missing_required_count: Offset = 0
    complete: bool = False

    @model_validator(mode="after")
    def _coverage(self) -> CoverageManifest:
        if len({item.item_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate coverage item")
        self.missing_required_count = sum(
            item.required and item.status not in ("independently_checked", "resolved")
            for item in self.items
        )
        self.complete = bool(self.items) and self.missing_required_count == 0
        return self


class TransferableOperator(Schema):
    operator_id: Identifier
    name: Identifier
    reader_obstacle: str = ""
    preconditions: list[str] = Field(default_factory=list)
    editorial_action: str = ""
    forbidden_inferences: list[str] = Field(default_factory=list)
    failure_conditions: list[str] = Field(default_factory=list)
    reader_test: str = ""
    source_editions: list[WorkEditionRef] = Field(default_factory=list)
    transfer_validation_status: str = "untested"


class AdjudicatedDossier(Schema):
    work: dict[str, Any]
    edition: WorkEditionRef
    observed: list[EvidenceAtom] = Field(default_factory=list)
    scientifically_established: list[EvidenceAtom] = Field(default_factory=list)
    hypothesized: list[EvidenceAtom] = Field(default_factory=list)
    editorial_interpretation: list[str] = Field(default_factory=list)
    transferable_operators: list[TransferableOperator] = Field(default_factory=list)
    pass_a_model: str = ""
    pass_b_model: str = ""
    disputed_items: list[str] = Field(default_factory=list)
    adjudication_status: str = "pending"

    @model_validator(mode="after")
    def _evidence_scope(self) -> AdjudicatedDossier:
        if self.work.get("work_id", self.edition.work_id) != self.edition.work_id:
            raise ValueError("Work and edition disagree")
        for atom in (*self.observed, *self.scientifically_established, *self.hypothesized):
            for span in atom.source_anchors:
                if isinstance(span, EvidenceSpan) and not span.matches_edition(self.edition):
                    raise ValueError(f"Evidence span {span.span_id} does not match this edition")
        for atom in self.scientifically_established:
            if atom.evidence_level in {"hypothesized", "theorem_statement", "author_reported"}:
                raise ValueError("A hypothesis, statement or author report alone cannot establish a result")
        return self


class OutputBlock(Schema):
    block_id: Identifier = Field(default_factory=new_id)
    operation: StructuralOpKind | Literal[
        "KEEP", "MOVE_EXACT", "SPLIT_AT_SAFE_BOUNDARY", "MERGE_WITH_PROVENANCE", "REPHRASE",
        "PREVIEW_EXISTING_RESULT", "INSERT_VERIFIED_BRIDGE", "RETAIN_PROTECTED_SOURCE",
    ]
    source_atom_ids: list[Identifier] = Field(default_factory=list)
    claim_ids: list[Identifier] = Field(default_factory=list)
    evidence_ids: list[Identifier] = Field(default_factory=list)
    destination_anchor: Anchor | Identifier | None = None
    position: Literal["before", "after"] | DestinationPosition = "before"
    destination_position: DestinationPosition | None = None
    required_context_ids: list[Identifier] = Field(default_factory=list)
    generated_prose: str | None = None


class SectionPlan(Schema):
    section_id: Identifier = Field(default_factory=new_id)
    title: str = ""
    blocks: list[OutputBlock] = Field(default_factory=list)


class ExpositionPlan(Schema):
    plan_id: Identifier = Field(default_factory=new_id)
    sections: list[SectionPlan] = Field(default_factory=list)
    blocks: list[OutputBlock] = Field(default_factory=list)
    source_atoms: dict[Identifier, Anchor] = Field(default_factory=dict)
    semantic_paraphrases: list[SemanticParaphraseDisposition] = Field(default_factory=list)


class AlignmentEdge(Schema):
    edge_id: Identifier = Field(default_factory=new_id)
    source_anchors: list[Anchor] = Field(default_factory=list)
    revised_file_id: Identifier
    revised_char_start: Offset
    revised_char_end: Offset
    relation_type: Identifier
    claim_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    original_pdf_page: int | None = Field(default=None, ge=1)
    revised_pdf_page: int | None = Field(default=None, ge=1)
    localization_confidence: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _ordered(self) -> AlignmentEdge:
        if self.revised_char_end < self.revised_char_start:
            raise ValueError("Reversed alignment range")
        return self


class ClaimDisposition(Schema):
    claim_id: Identifier
    disposition: Literal[
        "PRESERVED_EXACT", "PRESERVED_EQUIVALENT", "RELOCATED", "SPLIT", "MERGED",
        "REDUNDANT_OCCURRENCE_REMOVED", "NARROWED", "EVIDENCE_CORRECTED",
        "CONTRADICTION_UNRESOLVED", "UNVERIFIABLE", "UNSUPPORTED_ADDITION",
    ]
    source_anchors: list[Anchor] = Field(default_factory=list)
    revised_anchors: list[Anchor] = Field(default_factory=list)
    note: str = ""


class BidirectionalClaimAudit(Schema):
    semantic_paraphrases: list[SemanticParaphraseDisposition] = Field(default_factory=list)
    original_claim_dispositions: list[ClaimDisposition] = Field(default_factory=list)
    revised_assertion_support: list[ClaimDisposition] = Field(default_factory=list)
    unresolved_count: Offset = 0
    unsupported_addition_count: Offset = 0
    certified: bool = False

    @model_validator(mode="after")
    def _fail_closed(self) -> BidirectionalClaimAudit:
        rows = self.original_claim_dispositions + self.revised_assertion_support
        self.unresolved_count = max(self.unresolved_count, sum(
            row.disposition in {"CONTRADICTION_UNRESOLVED", "UNVERIFIABLE"} for row in rows
        ))
        self.unsupported_addition_count = max(self.unsupported_addition_count, sum(
            row.disposition == "UNSUPPORTED_ADDITION" for row in rows
        ))
        if self.unresolved_count or self.unsupported_addition_count:
            self.certified = False
        return self


class StoryboardPanel(Schema):
    status: Literal["PROPOSED_NOT_MEASURED"] = "PROPOSED_NOT_MEASURED"
    title: str = ""
    description: str = ""
    x_axis: str = ""
    y_axis: str = ""
    panel_id: str = ""


class DiscoveryBlueprint(Schema):
    unresolved_question: Identifier
    competing_explanations: list[str] = Field(default_factory=list)
    minimal_discriminating_intervention: str = ""
    fixed_controls: list[str] = Field(default_factory=list)
    measurement_requirements: list[str] = Field(default_factory=list)
    outcome_decision_table: list[dict[str, str]] = Field(default_factory=list)
    plausible_failure_modes: list[str] = Field(default_factory=list)
    figure_storyboard_panels: list[StoryboardPanel] = Field(default_factory=list)
    falsifies_preferred_hypothesis_possible: bool = False


class CandidateFingerprint(Schema):
    candidate_hash: Digest
    source_manifest_hash: Digest
    patch_ops_hash: Digest
    anchors_hash: Digest
    dependency_closure_hash: Digest
    materialized_files_hash: Digest
    build_config_hash: Digest
    rendered_pdf_hash: Digest | None = None


class ReleaseCertificate(Schema):
    candidate_hash: Digest
    project_revision_id: str = ""
    mode: Literal["accepted", "preview"] = "accepted"
    issuer: str = ""
    evidence_digests: dict[Identifier, Digest] = Field(default_factory=dict)
    evidence_manifest_sha256: Digest | None = None
    export_kind: Literal["verified", "draft"]
    guard_status: CheckStatus
    semantic_verified: bool = False
    claim_audit_certified: bool = False
    gate3_fail_count: Offset = 0
    gate3_stale_count: Offset = 0
    blind_eval_run_id: str | None = None
    issued_at: datetime = Field(default_factory=utcnow)
    invalidated_reason: str | None = None
