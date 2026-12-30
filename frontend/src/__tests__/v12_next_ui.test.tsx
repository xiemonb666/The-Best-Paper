import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../i18n';
import { V11StudioWorkbench, type V11SnapshotPayload } from '../components/V11StudioWorkbench';
import { DualPdfCompareStudio } from '../components/DualPdfCompareStudio';

const SAMPLE_V12_SNAPSHOT: V11SnapshotPayload = {
  policy: {
    policy_id: 'icml_2027_initial',
    venue: 'ICML',
    year: 2027,
    submission_phase: 'initial',
    main_page_limit: 8,
    official_sources: ['https://icml.cc/Conferences/2027/CallForPapers'],
  },
  page_budget: {
    status: 'PASS',
    total_pages: 46,
    main_page_limit: 8,
    last_counted_physical_page: 8,
    last_counted_page_fill_frac: 0.94,
    page_equivalent_total: 7.94,
    column_inches_total: 126.4,
    appendix_pages: Array.from({ length: 36 }, (_, i) => i + 11),
    reference_pages: [9, 10],
    mandatory_statement_pages: [9],
    mixed_boundary_pages: [],
    failure_reasons: [],
  },
  v12_forensics: {
    physical_pages: 46,
    math_text_layer_trusted: true,
    silent_math_erasure_suspected: false,
    missing_operator_tounicode_fonts: [],
    ghost_xobject_pages: [],
    legend_overflow_count: 0,
    color_polarity_conflicts: [],
    reading_order_breaks: 0,
  },
  v12_four_channels: {
    composite_total_score_banned: true,
    engineering_usability_status: 'PASS',
    simulated_eval_status: 'INTERNAL_SIMULATION_ONLY',
    human_effect_status: 'HUMAN_UNVERIFIED',
    non_compensable_blockers: [],
    recommendation: 'CANDIDATE_READY_FOR_HUMAN_BLIND_READ',
  },
  v12_venue_layers: {
    official_url: 'https://icml.cc/Conferences/2027/CallForPapers',
    verified_date: '2026-12-31',
    template_status: 'TEMPLATE_VERIFIED',
    literature_counterexample_note:
      'Observed literature medians are non-binding descriptive statistics; classic papers include counterexamples outside IQR.',
    author_preference_note:
      'Optional 50-page project envelope is an author/project constraint, never an ICML venue rule.',
  },
};

describe('Paper Studio v12 UI: Forensics, 4-Channel Anti-Goodhart Board, and Clean Continuous Read', () => {
  it('renders the v12 Forensics & 4-Channel Anti-Goodhart tab with honest HUMAN_UNVERIFIED labeling', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V11StudioWorkbench data={SAMPLE_V12_SNAPSHOT} initialTab="v12" />
      </I18nProvider>,
    );
    expect(html).toContain('HUMAN_UNVERIFIED');
    expect(html).toContain('INTERNAL_SIMULATION_ONLY');
    expect(html).toContain('TEMPLATE_VERIFIED');
    expect(html).toContain('icml.cc/Conferences/2027/CallForPapers');
    expect(html).toContain('46');
  });

  it('exposes the distraction-free Clean Read continuous reading mode button in DualPdfCompareStudio', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <DualPdfCompareStudio
          beforePages={[{ page: 1, filename: 'p1.png', url: '/before/p1.png', width: 612, height: 792 }]}
          afterPages={[{ page: 1, filename: 'p1.png', url: '/after/p1.png', width: 612, height: 792 }]}
          proposals={[]}
          activeProposalId={null}
          proposalIndexMap={new Map()}
          nodeMap={new Map()}
          exemplars={{}}
          semanticAuditByPid={{}}
          drawerOpen={false}
          onToggleDrawer={() => {}}
          onSelectProposal={() => {}}
          onCopyProposalPrompt={async () => true}
          onAttachPdfFile={() => {}}
          onCompilePdf={() => {}}
          compileMode="preview"
          onChangeCompileMode={() => {}}
          compilingPdf={false}
          attachingPdf={false}
          hasCompiler={true}
          isLatex={true}
        />
      </I18nProvider>,
    );
    expect(html).toContain('data-testid="clean-continuous-read-btn"');
  });
});
