import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../i18n';
import {
  V14ResearchAndCoherencePanel,
  type V14ResearchAnalysisPayload,
} from '../components/V14ResearchAndCoherencePanel';

const SAMPLE_BUNDLE: V14ResearchAnalysisPayload = {
  schema_version: '14.0',
  manuscript_sha256: 'a'.repeat(64),
  knowledge_source_version: 'v14.0-live-13.0',
  knowledge_source_sha256: 'abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890',
  science_track: {
    problem_decision: 'Decide whether two-stage adaptive sketching beats static Count-Min.',
    strongest_baseline: 'Static Count-Min sketch with equal total memory.',
    information_and_cost_axes: ['sample_or_query_budget', 'statistical_error_or_risk'],
    assumptions: [
      {
        assumption_id: 'ASM-001',
        statement: 'Assume Zipfian skew alpha > 1.2.',
        source_node_id: 'n_method_1',
        page: 2,
        scope_type: 'hypothesis',
        flip_if_dropped: 'Uniform streams eliminate the second-stage gain.',
        provenance: 'author_verbatim',
        verified_status: 'grounded',
      },
    ],
    symbol_conflicts: [],
    orphaned_advice: [],
    sufficiency_gate: {
      status: 'SUFFICIENT_FOR_EXPOSITION',
      blocking_gaps: [],
      missing_controls: [],
      should_halt_polishing: false,
      guidance: 'Eligible for exposition analysis.',
    },
  },
  expression_track: {
    narrative_mode: 'simplification_or_decision',
    narrative_mode_rationale: 'Resolves a memory allocation decision.',
    forward_checkpoints: [],
    payoff_traces: [],
    defensive_disclaimers: [],
    redundant_passages: [],
    abrupt_ending_detected: false,
    interventions: [
      {
        intervention_id: 'INT-REDUND-01',
        anchor_node_id: 'n_intro_1',
        anchor_page: 1,
        recommended_strategy: 'reorder_or_reexample',
        alternatives_considered: ['keep_original', 'reorder_or_reexample'],
        provenance: 'editorial_suggestion',
        reader_distinction_needed: 'Separate static vs adaptive memory accounting.',
        most_likely_misunderstanding: 'Trimming could drop the skew condition.',
        falsifiable_reader_test: 'Ask isolated reader to identify the skew crossover alpha > 1.2.',
        downstream_ripple_node_ids: ['n_intro_1', 'n_method_1'],
        evidence_source_ids: ['DSS-classics_134-intro_total_words'],
        frozen_by_upstream_conflict: false,
        freeze_reason: '',
      },
    ],
  },
};

describe('V14ResearchAndCoherencePanel', () => {
  it('renders live knowledge SHA-256, sufficiency gate, ripple nodes, falsifiable test, and propagation summary', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V14ResearchAndCoherencePanel
          bundle={SAMPLE_BUNDLE}
          propagationSummary={{
            trigger_table: 'descriptive_style_stats',
            changed_evidence_ids: ['DSS-classics_134-intro_total_words'],
            frozen_intervention_ids: ['INT-REDUND-01'],
            affected_prompt_blocks: ['format_360_benchmark_prompt_block'],
          }}
        />
      </I18nProvider>,
    );

    expect(html).toContain('abcdef123456');
    expect(html).toContain('SUFFICIENT_FOR_EXPOSITION');
    expect(html).toContain('Ask isolated reader to identify the skew crossover');
    expect(html).toContain('n_method_1');
    expect(html).toContain('INT-REDUND-01');
    expect(html).toContain('format_360_benchmark_prompt_block');
  });

  it('renders STOP_EVIDENCE_GAP banner when sufficiency gate halts polishing', () => {
    const flawed: V14ResearchAnalysisPayload = {
      ...SAMPLE_BUNDLE,
      science_track: {
        ...SAMPLE_BUNDLE.science_track,
        sufficiency_gate: {
          status: 'STOP_EVIDENCE_GAP',
          blocking_gaps: ['TODO: insert baseline table'],
          missing_controls: [],
          should_halt_polishing: true,
          guidance: 'STOP POLISHING until core proofs and baselines are present.',
        },
      },
    };
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V14ResearchAndCoherencePanel bundle={flawed} />
      </I18nProvider>,
    );
    expect(html).toContain('v14-stop-gate-banner');
    expect(html).toContain('TODO: insert baseline table');
  });
});
