import type { V11SnapshotPayload } from './components/V11StudioWorkbench';

export type CheckStatus = 'PASS' | 'WARN' | 'BLOCK';
export type GuardStatus = CheckStatus | 'UNVERIFIED';
export type Decision = 'pending' | 'accept' | 'reject' | 'custom' | 'deferred';
export type ReadingStatus = 'unread' | 'reviewed' | 'question' | 'discuss_external';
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
  pdf_page_rects?: Record<string, number[][]>;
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
  op_id?: string;
  rationale_id?: string;
  claim_ids?: string[];
  role?: string;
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

export interface AnalysisBinding {
  manuscript_sha256: string;
  corpus_version: string;
  denominator_definition: string;
  template_version: string;
  algorithm_version: string;
}

export interface RegionCounts {
  display_environments: number;
  equation_lines: number;
  numbered_equations: number;
  inline_math: number;
  prose_words: number;
  sections: number;
}

export interface PageBindingInfo {
  status: 'VERIFIED' | 'REVIEW_REQUIRED' | string;
  pdf_sha256?: string | null;
  page_count?: number | null;
  resolved: number;
  unresolved: number;
  reason?: string | null;
  method?: string | null;
  unmapped_glyph_pages?: number[];
}

export interface MetricsDrilldownItem {
  file: string;
  line: number;
  page?: number | null;
  kind: string;
  region: string;
  excerpt?: string;
  page_evidence?: {
    status: string;
    method?: string | null;
    reason?: string | null;
  } | null;
}

export interface V15SideMetrics {
  analysis_binding?: AnalysisBinding | null;
  page_binding?: PageBindingInfo | null;
  regions: {
    main_body: RegionCounts;
    references: RegionCounts;
    appendix: RegionCounts;
  };
  drilldown?: MetricsDrilldownItem[];
  status?: string;
  uncertainties?: Array<Record<string, unknown> | string>;
  tokenization?: Record<string, unknown> | string;
}

export interface V15ProjectMetricsPayload {
  mode: 'preview' | 'accepted';
  original: V15SideMetrics;
  revised: V15SideMetrics;
}

export interface ProjectInvalidationInfo {
  changed_files?: string[];
  affected_proposal_ids?: string[];
  removed_proposal_ids?: string[];
  invalidated_signoff_ids?: string[];
  reason?: string;
}

export interface Proposal {
  id: string;
  kind: ProposalKind;
  issue_dimension?: string;
  scientific_charm_hook?: string;
  what_changed_summary?: string;
  bundle_id?: string | null;
  theme_id?: string | null;
  issue_id?: string | null;
  supersedes_proposal_id?: string | null;
  move_position?: string | null;
  reading_status?: ReadingStatus;
  match_confidence?: 'exact' | 'approximate' | 'unmatched' | null;
  preview_status?: 'included' | 'excluded';
  author_decision?: 'pending' | 'accepted' | 'rejected';
  verification_status?: string;
  dependency_kind?: 'typographic_only' | 'scientific' | 'unresolved';
  evidence_paths?: string[];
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
  after_pdf_page_rects?: Record<string, number[][]>;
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

export interface RollbackPreview {
  project_version: number;
  files: Array<{
    path: string;
    current_sha256: string | null;
    original_sha256: string | null;
    is_binary: boolean;
  }>;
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
  revised_pdf_stale?: boolean;
  rendered_proposal_ids?: string[];
  rendered_compile_mode?: 'preview' | 'accepted' | null;
  analysis_binding?: AnalysisBinding | null;
  signoffs_top?: number;
  invalidation?: ProjectInvalidationInfo | null;
  companion_assessment?: Record<string, unknown> | null;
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
  execution_status?: string;
  finish_reason?: string | null;
  truncated_stages?: string[];
  submitted_units?: string[];
  evaluated_units?: string[];
  uncovered_units?: string[];
  truncation_occurred?: boolean;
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
    curiosity_pull_blueprint?: Array<{
      section_name: string;
      current_pull_diagnosis: string;
      curiosity_question_planted: string;
      payoff_moment: string;
      cliffhanger_to_next: string;
    }>;
    dropoff_danger_zones?: string[];
    layout_and_visual_moves?: Array<{
      target_location: string;
      move_type: string;
      recommended_spec: string;
      rationale_zh: string;
      agent_instruction: string;
    }>;
    sentence_pull_reviews?: Array<{
      node_id: string;
      sentence_quote: string;
      role: string;
      pull_verdict: 'pull' | 'neutral' | 'drag';
      reader_psychology_zh: string;
      pull_upgrade_move_zh: string;
    }>;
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
      { proposal_id: string; verdict: string; explanation: string; missing_condition: string; overall_edit_score?: number }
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
    | 'NO_CONFIDENT_MATCH'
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
  explanation_en?: string;
  local_issues_en?: string[];
  mismatches_en?: string[];
  cited_node_ids?: string[];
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

export interface ScientificCraftLaw {
  id: string;
  rank?: number;
  title_en?: string;
  title_zh?: string;
  rule_en?: string;
  rule_zh?: string;
  classic_anchors?: string[];
  name_en?: string;
  name_zh?: string;
  principle_en?: string;
  principle_zh?: string;
  diagnostic_test_en?: string;
  diagnostic_test_zh?: string;
  counter_example_en?: string;
  when_to_break_en?: string;
  when_to_break_zh?: string;
}

export interface DiscriminativeMetricRow {
  metric: string;
  label_en?: string;
  label_zh?: string;
  classics_median?: number | null;
  controls_median?: number | null;
  classic_median?: number | null;
  control_median?: number | null;
  cliffs_delta: number | null;
  cliffs_delta_ci95?: [number, number] | null;
  p_raw?: number | null;
  p_adjusted?: number | null;
  holm_significant?: boolean;
  is_binary_rate?: boolean;
  classic_rate_pct?: number | null;
  control_rate_pct?: number | null;
  classic_rate_count?: string | null;
  control_rate_count?: string | null;
  effect_size?: string;
  direction?: string;
  interpretation_en?: string;
  interpretation_zh?: string;
}

export interface BestPaperMetricComparison {
  key: string;
  label_zh: string;
  label_en?: string;
  category: 'intro' | 'curiosity' | 'visual' | 'rhythm' | string;
  unit: string;
  polarity: string;
  user_value: number | null;
  revised_value?: number | null;
  revised_status?: 'strong' | 'in_band' | 'above_band' | 'below_band' | 'missing' | null;
  target_q10: number | null;
  target_q25: number | null;
  target_median: number | null;
  target_q75: number | null;
  target_q90: number | null;
  status: 'strong' | 'in_band' | 'above_band' | 'below_band' | 'missing';
  diagnosis_zh: string;
  diagnosis_en?: string;
  action_zh: string;
  action_en?: string;
}

export interface BestPaperAuditReport {
  evidence_source: string;
  matched_group: string;
  matched_group_label_zh: string;
  matched_group_label_en?: string;
  benchmark_sample_n: number;
  overall_sample_n: number;
  benchmark_available: boolean;
  profile: {
    measurement_source: string;
    metrics: Record<string, number | boolean | null>;
    intro_slots_pct: Record<string, number>;
    intro_slots_words: Record<string, number>;
    intro_found: boolean;
    visual_drought_spans: Array<[number, number]>;
    per_figure_details: Array<{
      figure_num: number;
      page: number | null;
      area_pct: number | null;
      width_pct: number | null;
      caption_words: number;
      caption_preview: string;
    }>;
  };
  metric_comparisons: BestPaperMetricComparison[];
  intro_slot_comparison: Array<{
    slot: string;
    label_zh: string;
    label_en?: string;
    user_pct: number;
    user_words: number;
    revised_pct?: number | null;
    revised_words?: number | null;
    target_pct: number;
    target_words_at_median: number;
    delta_pct: number;
  }>;
  act_tension_comparison: Array<{
    act: number;
    label_zh: string;
    label_en?: string;
    words: number;
    tension_per_1k: number;
    revised_tension_per_1k?: number | null;
    question_count: number;
    sections: string[];
    target_median_tension_per_1k: number | null;
    target_q25: number | null;
    target_q75: number | null;
    is_dropoff_risk: boolean;
  }>;
  dropoff_acts: Array<{
    act: number;
    label_zh: string;
    label_en?: string;
    sections: string[];
    user_tension_per_1k: number;
    target_median: number | null;
    rescue_hint_zh: string;
    rescue_hint_en?: string;
  }>;
  layout_visual_blueprint: Array<{
    kind: string;
    priority: string;
    title_zh: string;
    title_en?: string;
    current_zh: string;
    current_en?: string;
    target_zh: string;
    target_en?: string;
    agent_action_zh: string;
    agent_action_en?: string;
  }>;
  sentence_xray: {
    summary: {
      total_sentences_audited: number;
      pull_positive: number;
      pull_neutral: number;
      pull_drag: number;
      pull_ratio_pct: number;
      drag_ratio_pct: number;
      intro_sentences_audited: number;
      intro_pull_count: number;
      intro_drag_count: number;
    };
    sentences: Array<{
      id: string;
      node_id: string;
      section_title: string;
      section_bucket: string;
      char_start: number;
      char_end: number;
      text: string;
      word_count: number;
      role: string;
      role_label_zh: string;
      role_label_en?: string;
      pull_score: number;
      reader_effect_zh: string;
      reader_effect_en?: string;
      rewrite_direction_zh: string;
      rewrite_direction_en?: string;
      evidence_source: string;
    }>;
  };
  core_laws: Array<{
    id: string;
    dimension: string;
    title_zh: string;
    title_en?: string;
    headline_stat: string;
    headline_stat_en?: string;
    mechanism_zh: string;
    mechanism_en?: string;
    paper_type_variations?: Record<string, string>;
    paper_type_variations_en?: Record<string, string>;
    exemplar_proofs?: Array<{ id: string; title: string; metric_fact_zh: string; metric_fact_en?: string }>;
    when_to_break_law_zh: string;
    when_to_break_law_en?: string;
  }>;
  scientific_craft_codex?: ScientificCraftLaw[];
  control_group?: {
    sample_n?: number;
    description_en?: string;
    description_zh?: string;
    metrics?: Record<string, Record<string, number | null>>;
  };
  discriminative_power?: Record<string, DiscriminativeMetricRow> | DiscriminativeMetricRow[];
  format_strata?: Record<string, Record<string, unknown>>;
  layout_column_strata?: Record<string, Record<string, unknown>>;
  benchmark_rates?: Record<string, number | null>;
  structural_laws?: Record<string, unknown>;
  craft_laws?: Record<string, unknown>;
  all_groups_structural_summary?: Array<{
    group_id: string;
    label_zh: string;
    label_en?: string;
    n: number;
    main_pages_med: number | null;
    sections_med: number | null;
    intro_pct: number | null;
    related_pct: number | null;
    method_pct: number | null;
    exp_pct: number | null;
    disc_pct: number | null;
    rw_early_pct: number | null;
    rw_late_pct: number | null;
    rw_inline_pct: number | null;
    explicit_q_med: number | null;
    caption_overlap_med: number | null;
    eq_unpack_med: number | null;
    limitations_pct: number | null;
    abstract_words_med: number | null;
    fig1_p12_pct: number | null;
  }>;
  craft_codex_12d?: Array<{
    id: string;
    name_zh: string;
    name_en?: string;
    rule_zh: string;
    rule_en?: string;
  }>;
}

export interface CoherenceAuditReport {
  evidence_source: string;
  coherence_verdict: 'coherent' | 'minor_seams' | 'fragmented' | 'unstructured_single_section' | string;
  coherence_score_pct: number | null;
  summary_zh: string;
  summary_en?: string;
  ai_summary_zh?: string;
  ai_summary_en?: string;
  stitch_proposals_added?: number;
  before_vs_after_continuity: Record<string, number | number[] | null>;
  threads: Array<{
    thread_id: string;
    label_zh: string;
    label_en?: string;
    proposal_count: number;
    sections: string[];
  }>;
  seams: Array<{
    seam_type: string;
    severity: string;
    section_title: string;
    node_id: string;
    origin?: 'edit_introduced' | 'pre_existing' | string;
    description_zh: string;
    description_en?: string;
    fix_hint_zh: string;
    fix_hint_en?: string;
  }>;
  ai_thread_audits?: Array<{
    thread_name: string;
    status: 'continuous' | 'minor_seam' | 'broken' | string;
    diagnosis_zh: string;
    diagnosis_en?: string;
    fix_applied_zh: string;
    fix_applied_en?: string;
  }>;
}

export interface BidirectionalBlindReport {
  evidence_channel: string;
  evidence_disclosure_zh: string;
  evidence_disclosure_en?: string;
  manuscript_label: string;
  evaluated_at: string;
  total_blind_judgments: number;
  total_bidirectional_pairs: number;
  bidirectional_counts: Record<string, number>;
  delta_fidelity_counts?: Record<string, number>;
  shared_preexisting_errata?: Array<Record<string, unknown>>;
  by_model: Record<
    string,
    {
      total_judgments: number;
      revised_wins: number;
      original_wins: number;
      ties: number;
      neither?: number;
      revised_factual_fails: number;
      consistent_revised_pairs?: number;
      position_flip_pairs?: number;
    }
  >;
  dimension_summary: Array<{
    dimension: string;
    label_zh: string;
    label_en?: string;
    n: number;
    original_mean: number;
    revised_mean: number;
    delta: number;
  }>;
  pair_verdicts: Array<{
    model_family: string;
    role_id: string;
    role_name_zh: string;
    role_name_en?: string;
    forward_winner: string | null;
    swapped_winner: string | null;
    bidirectional_verdict: string;
    revised_factual_pass_both: boolean;
    delta_fidelity_status?: string;
    summary_zh: string;
    summary_en?: string;
    remaining_flaws_zh: string;
    remaining_flaws_en?: string;
  }>;
  factual_vetoes: Array<Record<string, unknown>>;
  leakage_warnings: Array<Record<string, unknown>>;
}

export interface PerEditScoreRecord {
  proposal_id: string;
  title: string;
  kind: string;
  section_title: string;
  scientific_fidelity_pass_all: boolean;
  consensus_overall_score: number;
  consensus_dimensions: {
    scientific_fidelity: number;
    curiosity_and_pull: number;
    coherence_fit: number;
    voice_naturalness: number;
  };
  harness_score_gap: number;
  verdicts: Record<string, string>;
  scores_by_harness: Record<
    string,
    {
      scientific_fidelity_pass: boolean;
      scientific_fidelity_score: number;
      curiosity_and_pull_score: number;
      coherence_fit_score: number;
      voice_naturalness_score: number;
      overall_edit_score: number;
      verdict: string;
      rationale_zh?: string;
      rationale?: string;
    }
  >;
}

export interface PerEditScoreReport {
  execution_status?: string;
  uncovered_units?: string[];
  evidence_channel: string;
  review_harness_mode: 'single_harness_isolated' | 'dual_harness_isolated' | string;
  harness_count: number;
  harnesses: Array<{
    harness_label: string;
    summary_zh: string;
    scored_count: number;
    mean_overall: number;
    factual_fails: number;
  }>;
  total_edits_scored: number;
  overall_mean_score: number;
  factual_fail_count: number;
  disagreements_or_flags: string[];
  by_proposal_id: Record<string, PerEditScoreRecord>;
  edits: PerEditScoreRecord[];
}

export interface DiagnosisIssueItem {
  issue_id: string;
  node_id?: string;
  section_title?: string;
  dimension?: string;
  severity?: string;
  title?: string;
  why_hard_to_read?: string;
  proposed_strategy?: string;
  approved: boolean;
  author_note?: string;
}

export interface DiagnosisPlan {
  stage?: string;
  manuscript_sha256?: string;
  approved_at?: string | null;
  approved_issue_ids?: string[];
  issues?: DiagnosisIssueItem[];
  narrative_summary?: string;
  [key: string]: unknown;
}

export interface SignoffPreflight {
  proposal_id: string;
  project_version: number;
  dependency_ids: string[];
  missing_dependencies: string[];
  signable_codes: string[];
  hard_blockers: string[];
  can_sign: boolean;
  can_sign_with_dependencies: boolean;
}

export interface ExportPreflight {
  total_proposals: number;
  actionable_count: number;
  accepted_count: number;
  pending_count: number;
  rejected_count: number;
  deferred_count: number;
  blocked_accepted_count: number;
  changed_file_count?: number;
  effective_edit_count?: number;
  gate3_fail_count?: number;
  gate3_stale_count?: number;
  can_export?: boolean;
  has_changes: boolean;
  validation_status: CheckStatus;
}

export interface AlignmentEdge {
  edge_id: string;
  source_anchors: Anchor[];
  revised_file_id: string;
  revised_char_start: number;
  revised_char_end: number;
  relation_type: string;
  claim_ids: string[];
  evidence_ids: string[];
  original_pdf_page?: number | null;
  revised_pdf_page?: number | null;
  localization_confidence: string;
  provenance_kind?: 'compiled' | 'inferred_fallback';
}

export interface TournamentRouteItem {
  route_id: string;
  label: string;
  is_original?: boolean;
  feasible: boolean;
  infeasibility_reasons?: string[];
  constrained_score?: number;
  tradeoff_summary?: string;
  disposable_preview?: string;
  scores?: {
    understanding?: number;
    transfer?: number;
    boundary_retention?: number;
    lunch_retelling?: number;
    curiosity_pull?: number;
    author_voice?: number;
    visual_clarity?: number;
  };
}

export interface DiscoveryBlueprint {
  discovery_id?: string;
  unresolved_question: string;
  competing_explanations: string[];
  minimal_discriminating_intervention: string;
  fixed_controls: string[];
  measurement_requirements?: string[];
  plausible_failure_modes?: string[];
  falsifies_preferred_hypothesis_possible?: boolean;
  figure_storyboard_panels?: Array<{
    panel_label?: string;
    purpose: string;
    axes_or_encoding?: string;
    data_status?: string;
  }>;
}

export interface ReleaseCertificate {
  candidate_hash: string;
  export_kind: 'verified' | 'draft';
  guard_status: CheckStatus;
  semantic_verified?: boolean;
  claim_audit_certified?: boolean;
  blind_eval_run_id?: string | null;
  issued_at?: string;
  invalidated_reason?: string | null;
  synthetic_unverified?: boolean;
  missing_evidence?: string[];
}

export interface V10CandidateAssessment {
  candidate_hash: string;
  project_revision_id?: string;
  mode: 'preview' | 'accepted';
  materialization_status: string;
  guard_status: CheckStatus;
  baseline_clean: boolean;
  claim_audit_certified: boolean;
  coherence_verdict?: string;
  compilation_status?: string;
  draft_eligible: boolean;
  verified_eligible: boolean;
  blocking_reasons: Array<{ code: string; message: string; proposal_id?: string | null }>;
  missing_evidence: Array<{ code: string; message: string }>;
}

export interface V10AtomicRationaleRecord {
  edit_id: string;
  transaction_id: string;
  candidate_hash: string;
  category: string;
  source_node_ids: string[];
  revised_node_ids: string[];
  claim_ids: string[];
  original_excerpt: string;
  revised_excerpt: string;
  original_claim_disposition: string;
  rationale: {
    observed_problem: string;
    source_evidence?: Array<{ ref_kind: string; ref_id: string; page_or_section?: string; quote?: string }>;
    reader_knowledge_before?: string;
    likely_misinterpretation?: string;
    intervention: string;
    mechanism_of_improvement: string;
    expected_reader_knowledge_after?: string;
    upstream_dependencies?: string[];
    downstream_obligations?: string[];
    scientific_invariants: string[];
    alternative_considered?: string;
    reason_for_rejecting_alternative?: string;
    cost_and_risk?: string;
    falsifiable_reader_prediction?: string;
    verification_status: string;
    counterfactual_delta?: number | null;
  };
}

export interface V10EditorialTransaction {
  transaction_id: string;
  title: string;
  route_id?: string;
  candidate_hash: string;
  global_intent: string;
  atomic_edits: V10AtomicRationaleRecord[];
  global_consistency_obligations?: string[];
  author_decision: string;
  author_decision_reason?: string;
}

export interface V10RationaleLedger {
  schema_version: string;
  project_id: string;
  revision_id: string;
  candidate_hash: string;
  transactions: V10EditorialTransaction[];
}

export interface V10EvaluatorCalibration {
  evaluator_id: string;
  model_families: string[];
  total_trials: number;
  negative_decoy_false_preference_rate: number;
  scientific_regression_recall: number;
  positive_control_pass_rate?: number | null;
  aa_position_bias_rate: number;
  calibration_passed: boolean;
  failure_reasons: string[];
}

export interface FullProjectPayload {
  state: ProjectState;
  metrics: Record<string, number | string>;
  analysis: AnalysisArtifact | null;
  best_paper_audit?: BestPaperAuditReport | null;
  coherence_audit?: CoherenceAuditReport | null;
  blind_review_report?: BidirectionalBlindReport | null;
  diagnosis_plan?: DiagnosisPlan | null;
  per_edit_scores?: PerEditScoreReport | null;
  citation_audit?: CitationAuditReport | null;
  v8_tournament?: {
    recommended_route_id?: string | null;
    selected_route_id?: string | null;
    routes?: TournamentRouteItem[];
    admissible_routes?: TournamentRouteItem[];
    eliminated_routes?: TournamentRouteItem[];
  } | null;
  v8_discovery_workbench?: {
    blueprints: DiscoveryBlueprint[];
  } | null;
  v8_alignment_edges?: AlignmentEdge[];
  v8_release_certificate?: ReleaseCertificate | null;
  v10_assessment?: V10CandidateAssessment | null;
  v10_rationale_ledger?: V10RationaleLedger | null;
  v10_calibration?: V10EvaluatorCalibration | null;
  v11_snapshot?: V11SnapshotPayload | null;
  exemplars: Record<string, ExemplarRecord>;
  pdf_renders: {
    before: PdfPageRender[];
    after: PdfPageRender[];
  };
  pdf_digests?: {
    before: string | null;
    after: string | null;
    after_role: 'compiled_preview' | 'compiled_accepted' | 'comparison_reference' | null;
  };
  latex_macros?: Record<string, string>;
  revised_pdf_stale?: boolean;
  rendered_proposal_ids?: string[];
  rendered_compile_mode?: 'preview' | 'accepted' | null;
}

export interface V9BaselineDefect {
  defect_id: string;
  stable_key?: string;
  code: string;
  severity: 'BLOCK' | 'WARN' | 'INFO';
  category: string;
  title: string;
  detail: string;
  location_node_ids?: string[];
}

export interface V9BaselineAudit {
  schema_version: string;
  deliverable_clean: boolean;
  blocking_count: number;
  warning_count: number;
  figure_env_count: number;
  table_env_count: number;
  tabular_only_figure_count: number;
  appendix_tag_occurrences_main: number;
  appendix_tag_unique_main: number;
  dangling_latex_refs: string[];
  hardcoded_missing_figures: number[];
  hardcoded_missing_tables: number[];
  missing_graphic_assets?: string[];
  unresolved_citations?: string[];
  coverage_status?: 'complete' | 'partial_missing_includes' | 'entrypoint_only';
  included_files?: string[];
  missing_included_files?: string[];
  defects: V9BaselineDefect[];
}

export interface V9SemanticFlowAudit {
  schema_version: string;
  measurement_role?: 'exploratory_diagnostic';
  validity_status?: 'valid' | 'insufficient_evidence' | 'unsupported_language' | 'low_entropy_repetition';
  track: string;
  net_word_delta_pct: number | null;
  flow: {
    word_count: number;
    paragraph_count: number;
    distant_pair_count?: number;
    unique_sentence_ratio?: number;
    q1_to_q4_primitive_persistence_pct: number;
    escalation_ratio: number;
    para_local_cohesion: number;
    distant_redundancy_mean: number;
    high_redundancy_pairs_pct: number;
    given_new_sent_chain: number;
    zero_chain_breaks_pct: number;
  };
  symbols: {
    word_count: number;
    sentence_count: number;
    sent_init_however_1k: number;
    sent_init_pivot_family_1k?: number;
    mid_sent_however_1k: number;
    mid_to_total_however_pct: number | null;
    semantic_parens_1k: number;
    em_dashes_1k: number;
    questions_total: number;
    comma_free_sent_pct: number;
    ultra_short_le8_pct: number;
    brake_long_to_short_1k: number;
    eval_adverbs_1k: number;
    we_conjecture_1k: number;
    we_prove_show_1k: number;
    defensive_1k: number;
  };
  subtraction_findings: Array<{
    code: string;
    severity: string;
    message: string;
    excerpt?: string;
  }>;
  track_budget_signals: Array<{
    metric: string;
    observed: number;
    classic_p50?: number;
    track_classic_p50?: number;
    control_p50: number;
    advisory_only?: boolean;
    not_a_quality_score?: boolean;
    status: string;
  }>;
}

export interface V9AuditResponse {
  schema_version: string;
  project_id: string;
  mode: string;
  track: string;
  candidate_hash: string;
  materialization_error?: string | null;
  baseline_before: V9BaselineAudit;
  baseline_after: V9BaselineAudit;
  semantic_flow_before: V9SemanticFlowAudit;
  semantic_flow_after: V9SemanticFlowAudit;
}
