export type CheckStatus = 'PASS' | 'WARN' | 'BLOCK';
export type GuardStatus = CheckStatus | 'UNVERIFIED';
export type Decision = 'pending' | 'accept' | 'reject' | 'custom' | 'deferred';
export type ProposalKind =
  | 'replace'
  | 'insert'
  | 'delete'
  | 'move'
  | 'split'
  | 'merge'
  | 'keep'
  | 'scientific_gap';
export type ChangeClass =
  | 'EQUIVALENT'
  | 'NARROWED'
  | 'EVIDENCE_CORRECTED'
  | 'UNSUPPORTED_DRIFT';

export interface Anchor {
  source_file_id: string;
  source_sha256: string;
  byte_start: number;
  byte_end: number;
  char_start: number;
  char_end: number;
  utf16_start: number;
  utf16_end: number;
  line_start: number;
  line_end: number;
  occurrence_id: string;
  node_id: string | null;
  original_span_sha256: string;
  left_context: string;
  right_context: string;
  pdf_page: number | null;
  pdf_rects: number[][];
  pdf_match_confidence?: 'exact' | 'sentence_span' | 'approximate' | 'unmatched' | null;
}

export interface StructuralNode {
  id: string;
  type: string;
  parent_id: string | null;
  order_index: number;
  label: string | null;
  title: string | null;
  text: string;
  anchor: Anchor;
  read_only: boolean;
  metadata: Record<string, unknown>;
}

export interface PatchOp {
  op: 'replace' | 'insert' | 'delete';
  anchor: Anchor;
  new_text: string;
  target_anchor: Anchor | null;
}

export interface ValidationCheck {
  code: string;
  status: CheckStatus;
  message: string;
  source: string;
  proposal_id: string | null;
  anchor: Anchor | null;
  resolution_options: string[];
  details: Record<string, unknown>;
}

export interface ValidationReport {
  status: CheckStatus;
  checks: ValidationCheck[];
  change_class: ChangeClass;
  source: string;
}

export interface AuthorSignOff {
  pair_sha256: string;
  codes: string[];
  reason: string;
  created_at: string;
}

export interface Proposal {
  id: string;
  kind: ProposalKind;
  issue_dimension?: string;
  scientific_charm_hook?: string;
  what_changed_summary?: string;
  category: string;
  severity: string;
  evidence_source: 'computed' | 'model' | 'author' | 'human';
  section_title: string;
  title: string;
  why_hard_to_read: string;
  reader_misconception: string;
  how_revised: string;
  tradeoff_cost: string;
  guard_conditions: string[];
  exemplar_ids: string[];
  claim_ids: string[];
  source_anchors: Anchor[];
  suggested_ops: PatchOp[];
  custom_ops: PatchOp[];
  status: Decision;
  guard_status: GuardStatus;
  change_class: ChangeClass;
  guard_checks: ValidationCheck[];
  author_signoff?: AuthorSignOff | null;
  after_pdf_page?: number | null;
  after_pdf_rects?: number[][];
  after_pdf_match_confidence?: 'exact' | 'sentence_span' | 'approximate' | 'unmatched' | null;
  reader_expectation_before: string;
  reader_expectation_gap: string;
  reader_takeaway_after: string;
}

export interface Dependency {
  source_proposal_id: string;
  target_proposal_id: string;
  kind: 'requires_definition' | 'co_required' | 'conflicts_with' | 'ordering';
  reason: string;
  term: string | null;
}

export interface ClaimRelation {
  subject: string;
  baseline: string;
  metric: string;
  value: string;
  unit: string;
  condition: string;
  direction: string;
  denominator: string;
}

export interface Claim {
  id: string;
  text: string;
  relations: ClaimRelation[];
  anchors: Anchor[];
  evidence_source: string;
  verified: boolean;
}

export interface ProjectInfo {
  id: string;
  name: string;
  project_dir: string;
  format: 'latex' | 'markdown' | 'pdf' | 'pdf_compare';
  entrypoint: string;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface ProjectState {
  project: ProjectInfo;
  files: Array<{
    id: string;
    path: string;
    sha256: string;
    size_bytes: number;
    read_only: boolean;
    occurrence_ids: string[];
  }>;
  nodes: StructuralNode[];
  proposals: Proposal[];
  claims: Claim[];
  dependencies: Dependency[];
  warnings: string[];
  bib_keys: string[];
  validation: ValidationReport | null;
  can_undo: boolean;
  can_redo: boolean;
}

export interface SweepSegment {
  start: number;
  end: number;
  text: string;
  proposal_ids: string[];
  badges: string[];
}

export interface MergedBlock {
  node_id: string;
  type: string;
  text: string;
  original_text: string;
  anchor: Anchor;
  segments: SweepSegment[];
  title: string | null;
  metadata: Record<string, unknown>;
}

export interface MergedView {
  mode: 'accepted' | 'preview';
  blocks: MergedBlock[];
  warnings: string[];
  files: Record<string, string>;
  selected_ids: string[];
}

export interface ExemplarRecord {
  id: string;
  code: string;
  tier: 'curated_v4' | 'legacy_v3_reading' | 'legacy_v3_award';
  status: string;
  title: string;
  authors: string;
  venue: string;
  year: number | null;
  award_status: string;
  paper_types: string[];
  domains: string[];
  bottleneck_tags: string[];
  source_url: string;
  pdf_sha256: string;
  verified_quote: string;
  quote_page: number | null;
  opening_move: string;
  turning_point: string;
  formula_craft: string;
  figure_craft: string;
  limitations_and_honesty: string;
  transferable_move: string;
  when_it_fails: string;
}

export interface PdfPageRender {
  page: number;
  width: number;
  height: number;
  filename: string;
  url: string;
}

export interface PipelineStageTrace {
  stage: string;
  label: string;
  duration_sec: number;
  summary: string;
}

export interface AnalysisArtifact {
  provider: string;
  model: string;
  provider_tier: string;
  metrics: Record<string, unknown>;
  narrative: {
    evidence_source: string;
    detected_paper_type: string;
    detected_domain: string;
    target_venue: string;
    core_scientific_question: string;
    signature_analogy_or_paradox?: string;
    figure_audit_summary?: string;
    intro_pacing_diagnosis?: string;
    promise_consistency_check?: string;
    reviewer_objection_radar?: string[];
    reader_journey_summary: string;
    lunch_retell_three_sentences: string[];
    next_day_lab_question: string;
    narrative_routes: string[];
    checkpoints: Array<{
      node_id: string;
      section: string;
      reader_knows_now: string;
      reader_expects_next: string;
      expectation_break_or_gap: string;
      recommended_move: string;
    }>;
    scientific_gaps: string[];
    good_paragraphs_to_keep: string[];
    matched_exemplars: Array<Record<string, unknown>>;
    semantic_audit?: {
      overall_scientific_fidelity: string;
      summary: string;
      items: Array<{
        proposal_id: string;
        verdict: string;
        explanation: string;
        missing_condition: string;
      }>;
    } | null;
  };
  stages_completed: string[];
  pipeline_trace?: {
    total_duration_sec?: number;
    stages?: PipelineStageTrace[];
    retrieval_bottlenecks?: string[];
    figure_images_inspected?: number;
    semantic_audit_by_proposal?: Record<
      string,
      { proposal_id: string; verdict: string; explanation: string; missing_condition: string }
    >;
  };
  warnings: string[];
}

export interface ProjectSummary {
  id: string;
  name: string;
  format: string;
  entrypoint: string;
  project_dir: string;
  version: number;
  proposals_count: number;
  claims_count: number;
  updated_at: string;
}

export interface CitationEntryAudit {
  key: string;
  entry_type: string;
  raw_title: string;
  raw_authors: string;
  raw_year: string;
  raw_venue: string;
  raw_doi: string;
  raw_arxiv: string;
  cited_in_body: boolean;
  cite_count: number;
  local_issues: string[];
  verification_status:
    | 'VERIFIED'
    | 'METADATA_MISMATCH'
    | 'SUSPECT_HALLUCINATION'
    | 'UNVERIFIED_OFFLINE'
    | 'LOOKUP_ERROR'
    | 'UNDEFINED_KEY';
  matched_source: string;
  matched_title: string;
  matched_authors: string;
  matched_year: string;
  matched_url: string;
  title_similarity: number;
  mismatches: string[];
  explanation: string;
}

export interface CitationAuditReport {
  mode: 'offline' | 'online';
  total_bib_entries: number;
  total_cited_keys: number;
  undefined_keys: string[];
  unused_keys: string[];
  duplicate_keys: string[][];
  verified_count: number;
  mismatch_count: number;
  suspect_hallucination_count: number;
  unverified_count: number;
  entries: CitationEntryAudit[];
  warnings: string[];
}

export interface FullProjectPayload {
  state: ProjectState;
  metrics: Record<string, number | string>;
  analysis: AnalysisArtifact | null;
  citation_audit?: CitationAuditReport | null;
  exemplars: Record<string, ExemplarRecord>;
  pdf_renders: {
    before: PdfPageRender[];
    after: PdfPageRender[];
  };
  latex_macros?: Record<string, string>;
}
