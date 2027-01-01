import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../i18n';
import { V14ResearchAndCoherencePanel, type V14ResearchAnalysisPayload } from '../components/V14ResearchAndCoherencePanel';
import { V15AuditAndMetricsPanel } from '../components/V15AuditAndMetricsPanel';
import { V11StudioWorkbench } from '../components/V11StudioWorkbench';
import { APP_NAME_VERSION, APP_VERSION } from '../version';
import type { V15ProjectMetricsPayload } from '../types';

const sampleMetrics: V15ProjectMetricsPayload = {
  mode: 'preview',
  original: {
    analysis_binding: {
      manuscript_sha256: 'abc1234567890def',
      corpus_version: 'v15.0-live-13.0',
      denominator_definition: 'measurable_n / applicable_n',
      template_version: 'icml2027',
      algorithm_version: 'v15.0',
    },
    regions: {
      main_body: { display_environments: 22, equation_lines: 26, numbered_equations: 18, inline_math: 140, prose_words: 6650, sections: 6 },
      references: { display_environments: 0, equation_lines: 0, numbered_equations: 0, inline_math: 0, prose_words: 980, sections: 1 },
      appendix: { display_environments: 129, equation_lines: 180, numbered_equations: 94, inline_math: 610, prose_words: 19200, sections: 9 },
    },
    drilldown: [
      { file: 'text/sec02.tex', line: 42, page: 2, kind: 'equation', region: 'main_body', excerpt: 'E[X] <= B' },
      { file: 'appendix/proofs.tex', line: 118, page: 14, kind: 'align', region: 'appendix', excerpt: 'P_0 = 0.9707' },
    ],
  },
  revised: {
    analysis_binding: {
      manuscript_sha256: 'def9876543210abc',
      corpus_version: 'v15.0-live-13.0',
      denominator_definition: 'measurable_n / applicable_n',
      template_version: 'icml2027',
      algorithm_version: 'v15.0',
    },
    regions: {
      main_body: { display_environments: 21, equation_lines: 25, numbered_equations: 18, inline_math: 138, prose_words: 6580, sections: 6 },
      references: { display_environments: 0, equation_lines: 0, numbered_equations: 0, inline_math: 0, prose_words: 1020, sections: 1 },
      appendix: { display_environments: 133, equation_lines: 185, numbered_equations: 96, inline_math: 615, prose_words: 19400, sections: 9 },
    },
    drilldown: [
      { file: 'text/sec02.tex', line: 42, page: 2, kind: 'equation', region: 'main_body', excerpt: 'E[X] <= B' },
      { file: 'appendix/proofs.tex', line: 118, page: 14, kind: 'align', region: 'appendix', excerpt: 'P_0 = 0.9707' },
    ],
  },
};

const frozenBundle: V14ResearchAnalysisPayload = {
  schema_version: '15.0',
  manuscript_sha256: 'abc1234567890def',
  knowledge_source_version: 'v15.0-live-13.0',
  knowledge_source_sha256: '9988776655443322',
  science_track: {
    problem_decision: 'Choose between static and two-stage allocation.',
    strongest_baseline: 'Calibrated one-batch estimator.',
    information_and_cost_axes: ['sample_or_query_budget'],
    assumptions: [],
    symbol_conflicts: [],
    orphaned_advice: [],
    sufficiency_gate: {
      status: 'SUFFICIENT_FOR_EXPOSITION',
      blocking_gaps: [],
      missing_controls: [],
      should_halt_polishing: false,
      guidance: 'Ready.',
    },
  },
  expression_track: {
    narrative_mode: 'simplification_or_decision',
    narrative_mode_rationale: 'Decision-driven exposition.',
    forward_checkpoints: [],
    payoff_traces: [],
    defensive_disclaimers: [],
    redundant_passages: [],
    abrupt_ending_detected: false,
    interventions: [
      {
        intervention_id: 'INT-01',
        anchor_node_id: 'n1',
        anchor_page: 1,
        recommended_strategy: 'reorder_or_reexample',
        alternatives_considered: ['keep_original', 'reorder_or_reexample'],
        provenance: 'editorial_suggestion',
        reader_distinction_needed: 'Distinguish mean budget from hard cap.',
        most_likely_misunderstanding: 'Assuming fixed batch size.',
        falsifiable_reader_test: 'Ask reader to predict cap behavior.',
        downstream_ripple_node_ids: ['n1'],
        evidence_source_ids: ['DSS-classics_134-intro_total_words'],
        frozen_by_upstream_conflict: true,
        freeze_reason: 'Upstream test freeze',
      },
    ],
  },
};

describe('Paper Studio v15 Web Studio UI', () => {
  it('renders stratified main_body vs appendix metrics, version binding, scoped invalidation, drilldown & 1-click rollback', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V15AuditAndMetricsPanel
          metrics={sampleMetrics}
          signoffsTop={3}
          invalidation={{
            changed_files: ['figs/fig1.pdf'],
            affected_proposal_ids: ['p1'],
            invalidated_signoff_ids: ['p1'],
            reason: 'Binary figure updated without prose change',
          }}
          onRollbackAll={() => {}}
          onJumpPage={() => {}}
        />
      </I18nProvider>,
    );

    expect(html).toContain('v15-audit-metrics-panel');
    expect(html).toContain('v15.0-live-13.0');
    expect(html).toContain('v15-signoffs-top');
    expect(html).toContain('figs/fig1.pdf');
    expect(html).toContain('22 → 21');
    expect(html).toContain('129 → 133');
    expect(html).toContain('text/sec02.tex:42');
    expect(html).toContain('v15-full-rollback-btn');
  });

  it('prevents permanent freeze dead-end by rendering dry-run preview, Apply Freeze, and Clear/Unfreeze buttons', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V14ResearchAndCoherencePanel
          bundle={frozenBundle}
          onSimulatePropagation={() => {}}
          onClearFreezes={() => {}}
        />
      </I18nProvider>,
    );

    expect(html).toContain('v15-dry-run-propagation');
    expect(html).toContain('v15-apply-freeze-propagation');
    expect(html).toContain('v15-clear-freezes-btn');
  });

  it('uses unified Paper Studio v17.0.1 branding across panels without stale headers', () => {
    expect(APP_VERSION).toBe('v17.0.1');
    expect(APP_NAME_VERSION).toBe('Paper Studio v17.0.1');
    const htmlWorkbench = renderToStaticMarkup(
      <I18nProvider>
        <V11StudioWorkbench data={null} />
      </I18nProvider>,
    );
    const htmlResearch = renderToStaticMarkup(
      <I18nProvider>
        <V14ResearchAndCoherencePanel bundle={frozenBundle} />
      </I18nProvider>,
    );
    for (const html of [htmlWorkbench, htmlResearch]) {
      expect(html).toContain('Paper Studio v17.0.1');
      expect(html).not.toContain('Paper Studio v16.0');
      expect(html).not.toContain('Paper Studio v15.0');
      expect(html).not.toContain('Paper Studio v14.0');
      expect(html).not.toContain('Paper Studio v11.0');
    }
  });
});
