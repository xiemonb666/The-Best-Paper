"""Shared project, source, editorial, validation and provider contracts."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def new_id() -> str:
    return uuid4().hex


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Offset = Annotated[int, Field(ge=0)]
Format = Literal["latex", "markdown", "pdf", "pdf_compare"]
EvidenceSource = Literal["computed", "model", "author", "human"]
ProviderTier = Literal["LOCAL_OFFLINE", "LOCAL_MODEL", "EXTERNAL_CLI", "EXTERNAL_API"]
CheckStatus = Literal["PASS", "WARN", "BLOCK"]
ChangeClass = Literal["EQUIVALENT", "NARROWED", "EVIDENCE_CORRECTED", "UNSUPPORTED_DRIFT"]
Decision = Literal["pending", "accept", "reject", "custom", "deferred"]
ReadingStatus = Literal["unread", "reviewed", "question", "discuss_external"]
MatchConfidence = Literal["exact", "approximate", "unmatched"]
ISSUE_DIMENSIONS = (
    "curiosity_tension", "clarity_expression", "formula_math", "visual_figure",
    "coherence_flow", "anti_defense", "citation_bib", "scientific_rigor",
    "keep_strength", "macro_architecture", "formula_clarity", "figure_visual",
    "memory_anchor", "over_defense", "repetition_bloat", "prose_clarity", "citation_rigor",
)
ProposalKind = Literal["replace", "insert", "delete", "move", "split", "merge", "keep", "scientific_gap"]
NodeType = Literal[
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
    side: Literal["before", "after"] = "before"


class IngestResult(Schema):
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
        "narrative_arc", "notation_consistency",
    ] = "requires_definition"
    reason: str = ""
    term: str | None = None


class PatchOp(Schema):
    op: Literal["replace", "insert", "delete"]
    anchor: Anchor
    new_text: str = ""
    target_anchor: Anchor | None = None


class PatchSet(Entity):
    proposal_ids: list[str] = Field(default_factory=list)
    ops: list[PatchOp] = Field(default_factory=list)
    reverse_ops: list[PatchOp] = Field(default_factory=list)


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


class AuthorSignOff(Schema):
    pair_sha256: Digest
    codes: list[str] = Field(min_length=1)
    reason: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=utcnow)


def canonical_issue_dimension(value: str) -> str:
    return "formula_clarity" if value == "formula_intuition" else value


class Proposal(Entity):
    theme_id: str | None = None
    issue_id: str | None = None
    supersedes_proposal_id: str | None = None
    move_position: Literal["before", "after"] = "before"
    bundle_id: str | None = None
    reading_status: ReadingStatus = "unread"
    guard_exempt_intent: Literal["none", "illustrative_toy_example", "global_alpha_renaming"] = "none"
    match_confidence: MatchConfidence | None = None
    rationales_i18n: dict[str, dict[str, str]] = Field(default_factory=dict)
    after_pdf_page: int | None = Field(default=None, ge=1)
    after_pdf_rects: list[list[float]] = Field(default_factory=list)
    after_pdf_page_rects: dict[Annotated[int, Field(ge=1)], list[list[float]]] = Field(default_factory=dict)
    after_pdf_match_confidence: Literal["exact", "sentence_span", "approximate", "unmatched"] | None = None
    author_signoff: AuthorSignOff | None = None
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


    @model_validator(mode="after")
    def check_after_rects(self) -> Proposal:
        if self.after_pdf_rects or self.after_pdf_page_rects:
            _check_rects(self.after_pdf_rects, self.after_pdf_page_rects)
        return self


class DecisionEvent(Entity):
    project_id: str
    action: str
    proposal_id: str | None = None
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
    provider: str
    tier: ProviderTier
    model: str
    task: str
    input_sha256: Digest
    prompt_version: str
    consent: str | None = None
    usage: dict[str, int | float] = Field(default_factory=dict)
    status: Literal["pending", "success", "cached", "failed", "cancelled"] = "pending"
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


class ProjectState(Schema):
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


class ExportResult(Schema):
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
