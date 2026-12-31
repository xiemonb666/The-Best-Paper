import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../i18n';
import { DualPdfCompareStudio } from '../components/DualPdfCompareStudio';
import {
  V13KnowledgeAndAuditPanel,
  type V13KnowledgeTablesPayload,
} from '../components/V13KnowledgeAndAuditPanel';
import { getRightSideOutcome } from '../utils/issueTaxonomy';
import type { Proposal } from '../types';

const SAMPLE_V13_TABLES: V13KnowledgeTablesPayload = {
  schema_version: '13.0',
  official_venue_rules: {
    table: 'official_venue_rules',
    schema_version: '13.0',
    verified_date_utc: '2026-12-31',
    policy_separation_note: 'Official venue rules only; author preferences strictly separated.',
    rows: [
      {
        id: 'OVR-ICML-2027-MAIN',
        venue: 'ICML',
        year: 2027,
        rule: 'Initial submission main body is strictly limited to 8 pages.',
        locator: 'ICML 2027 Author Instructions',
        source: 'https://icml.cc/Conferences/2027/AuthorInstructions',
      },
      {
        id: 'OVR-COLT-2027-MAIN',
        venue: 'COLT',
        year: 2027,
        rule: 'Main body is limited to 12 pages in official PMLR formatting style.',
        locator: 'COLT 2027 Call for Papers',
        source: 'https://learningtheory.org/colt2027/cfp.html',
      },
    ],
  },
  descriptive_style_stats: {
    table: 'descriptive_style_stats',
    schema_version: '13.0',
    rows: [
      {
        id: 'DSS-INTRO-PARA',
        metric: 'intro_paragraph_count',
        cohort: 'classics_134',
        unit: 'paragraphs',
        value: 7.0,
        total_n: 134,
        applicable_n: 134,
        measurable_n: 111,
        missing_breakdown: { STRUCTURALLY_NA: 0, EXTRACTION_FAILED: 23, EVIDENCE_CONFLICT: 0 },
        source: 'corpus_v13_full_reaudit.json',
      },
    ],
  },
  mechanism_hypotheses: {
    table: 'mechanism_hypotheses',
    schema_version: '13.0',
    rows: [
      {
        id: 'MH-RESNET-2016',
        hypothesis: 'Surface the nested-function paradox before proposing residual skip connections.',
        locator: 'He et al. (CVPR 2016) pp. 1-2, Fig. 1',
        counterexample: 'Purely incremental engineering notes without a genuine optimization paradox.',
        failure_mode: 'Fabricating a fake paradox when the baseline is merely under-tuned.',
        deletion_test: 'Removing Fig. 1 collapses the motivation for why identity shortcuts matter.',
        source: 'he_2016_resnet_cvpr.pdf',
      },
    ],
  },
  reader_tested_interventions: {
    table: 'reader_tested_interventions',
    schema_version: '13.0',
    status: 'HUMAN_UNVERIFIED',
    honesty_policy: 'Simulated model reviews are never recorded as human reader trials.',
    rows: [],
  },
};

describe('Paper Studio v13 UI: Separated 4-Table Knowledge Base & Explicit File Role/SHA-256 Separation', () => {
  it('renders the 4 separated v13 knowledge tables with honest HUMAN_UNVERIFIED and no composite score', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V13KnowledgeAndAuditPanel tables={SAMPLE_V13_TABLES} />
      </I18nProvider>,
    );
    expect(html).toContain('data-testid="v13-knowledge-tables-panel"');
    expect(html).toContain('HUMAN_UNVERIFIED (0)');
    expect(html).toContain('OVR-ICML-2027-MAIN');
    expect(html).toContain('OVR-COLT-2027-MAIN');
    expect(html).toMatch(/Composite Score Banned|已禁用单一总分/);
  });

  it('displays explicit file roles and SHA-256 digests on both sides of DualPdfCompareStudio', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <DualPdfCompareStudio
          beforePages={[{ page: 1, filename: 'p1.png', url: '/before/p1.png', width: 612, height: 792 }]}
          afterPages={[{ page: 1, filename: 'p1.png', url: '/after/p1.png', width: 612, height: 792 }]}
          beforeFileRole="Original Source PDF"
          beforeSha256="f9ed88180ba037aa9ccfde316a509f738977fc4b28621ca7c014774b2c7b2789"
          afterFileRole="Comparison Reference PDF (Read-Only)"
          afterSha256="b38256d726d1ab6a1234567890abcdef1234567890abcdef1234567890abcdef"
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
    expect(html).toContain('data-testid="dual-before-role-sha"');
    expect(html).toContain('data-testid="dual-after-role-sha"');
    expect(html).toContain('sha256:f9ed88180b');
    expect(html).toContain('sha256:b38256d726');
    expect(html).toContain('Comparison Reference PDF (Read-Only)');
  });

  it('keeps read-only comparison PDF labeled Comparison Ref across pending, accept, and custom states', () => {
    const base = {
      id: 'P1',
      kind: 'replace',
      category: 'Clarity',
      severity: 'low',
      evidence_source: 'author',
      section_title: 'Intro',
      title: 'Clarify',
      why_hard_to_read: 'Dense',
      reader_misconception: '',
      how_revised: 'Clearer',
      tradeoff_cost: '',
      guard_conditions: [],
      exemplar_ids: [],
      claim_ids: [],
      source_anchors: [],
      suggested_ops: [],
      custom_ops: [],
      guard_status: 'PASS',
      change_class: 'EQUIVALENT',
      guard_checks: [],
      reader_expectation_before: '',
      reader_expectation_gap: '',
      reader_takeaway_after: '',
    } as unknown as Proposal;

    for (const status of ['pending', 'accept', 'custom'] as const) {
      const outcome = getRightSideOutcome({ ...base, status }, new Set<string>(), null);
      expect(outcome.badgeTextEn).toBe('Comparison Ref');
      expect(outcome.badgeText).toBe('对照参考');
    }
  });
});
