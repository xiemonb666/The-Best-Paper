import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../i18n';
import { V11StudioWorkbench, type V11SnapshotPayload } from '../components/V11StudioWorkbench';
import { V8TournamentPanel } from '../components/V8TournamentPanel';

const SAMPLE_V11: V11SnapshotPayload = {
  policy: {
    policy_id: 'icml_2026_initial',
    venue: 'ICML',
    year: 2026,
    submission_phase: 'initial',
    main_page_limit: 8,
    official_sources: ['https://icml.cc/Conferences/2026/CallForPapers'],
  },
  page_budget: {
    status: 'PASS',
    total_pages: 45,
    main_page_limit: 8,
    last_counted_physical_page: 8,
    last_counted_page_fill_frac: 0.92,
    page_equivalent_total: 7.75,
    column_inches_total: 124.2,
    appendix_pages: Array.from({ length: 35 }, (_, i) => i + 11),
    reference_pages: [9, 10],
    mandatory_statement_pages: [9],
    mixed_boundary_pages: [],
    failure_reasons: [],
  },
  appendix_guidance: {
    matched_bucket: 'ICML',
    with_appendix_n: 15,
    recommended_soft_target_pages: 11.0,
    recommended_soft_ceiling_p75: 12.5,
    recommended_upper_warning_p90: 26.0,
  },
  title_lab: {
    original_bundle: {
      plain_text_title: 'The Sample Cost of Synchronization in Top-Quantile Arm Identification',
      running_title: 'Sample Cost of Synchronization',
    },
    candidates: [
      {
        candidate_id: 'T0_original',
        strategy: 'original',
        full_title: 'The Sample Cost of Synchronization in Top-Quantile Arm Identification',
        running_title: 'Sample Cost of Synchronization',
        eligible: true,
        rationale: 'Original baseline title.',
      },
      {
        candidate_id: 'T1_clickbait',
        strategy: 'paradigm_replacement',
        full_title: 'Universal Synchronization Is All You Need',
        running_title: 'Universal Sync',
        eligible: false,
        rationale: 'Rejected oversell.',
        ineligibility_reason: 'Unsupported universal claim.',
      },
    ],
  },
  appendix_nav: {
    has_appendix: true,
    appendix_sections: [
      {
        letter_or_id: 'A',
        title: 'Benchmarks and Proofs',
        word_count: 4200,
        proof_count: 6,
        lemma_count: 4,
        figure_count: 1,
        table_count: 2,
        referenced_from_main: true,
      },
    ],
    orphan_appendix_sections: [],
    untraced_main_theorems: [],
    unlinked_plain_text_appendix_refs: [],
  },
  visuals: {
    audits: [
      {
        figure_id: 'fig:four-tests',
        status: 'PASS',
        evidence_type: 'ANALYTICAL',
        blocking_reasons: [],
        axes: {
          syntax_verified: true,
          provenance_verified: true,
          scientific_verified: true,
          geometry_verified: true,
          compiled_render_verified: true,
          reader_ablation_verified: false,
        },
      },
    ],
    opportunities: [],
  },
  anonymity: { status: 'PASS', double_blind_required: true, leaks: [] },
  typography: { status: 'PASS', median_body_font_pt: 9.8, max_overfull_hbox_pt: 1.2, issues: [] },
  release: {
    delivery_identity: 'SUBMISSION_READY',
    final_pdf_sha256: 'a'.repeat(64),
    blocking_gates: [],
    stale_gates: [],
    gates: {
      G0: { gate_id: 'G0', status: 'PASS' },
      G1: { gate_id: 'G1', status: 'PASS' },
      G7: { gate_id: 'G7', status: 'PASS' },
    },
  },
};

describe('V11StudioWorkbench & stale certificate guard', () => {
  it('renders Budget Thermometer, Title Lab, Appendix Explorer, Visual Lab, and G0-G12 Release Inspector', () => {
    const htmlBudget = renderToStaticMarkup(
      <I18nProvider><V11StudioWorkbench data={SAMPLE_V11} initialTab="budget" /></I18nProvider>,
    );
    expect(htmlBudget).toContain('SUBMISSION_READY');
    expect(htmlBudget).toContain('7.92');
    expect(htmlBudget).toContain('35p');
    expect(htmlBudget).toContain('11p');

    const htmlTitle = renderToStaticMarkup(
      <I18nProvider><V11StudioWorkbench data={SAMPLE_V11} initialTab="title" /></I18nProvider>,
    );
    expect(htmlTitle).toContain('Universal Synchronization Is All You Need');

    const htmlApp = renderToStaticMarkup(
      <I18nProvider><V11StudioWorkbench data={SAMPLE_V11} initialTab="appendix" /></I18nProvider>,
    );
    expect(htmlApp).toContain('Benchmarks and Proofs');

    const htmlVis = renderToStaticMarkup(
      <I18nProvider><V11StudioWorkbench data={SAMPLE_V11} initialTab="visuals" /></I18nProvider>,
    );
    expect(htmlVis).toContain('fig:four-tests');

    const htmlRel = renderToStaticMarkup(
      <I18nProvider><V11StudioWorkbench data={SAMPLE_V11} initialTab="release" /></I18nProvider>,
    );
    expect(htmlRel).toContain('G7');
  });

  it('refuses green Verified Release badge when certificate hash is stale vs current candidate', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V8TournamentPanel
          routes={[]}
          discoveryBlueprints={[]}
          releaseCertificate={{
            candidate_hash: 'aaaa1111bbbb2222',
            export_kind: 'verified',
            guard_status: 'PASS',
            synthetic_unverified: false,
          }}
          currentCandidateHash="cccc3333dddd4444"
        />
      </I18nProvider>,
    );
    expect(html).not.toMatch(/Verified Release|已签章验证版/);
    expect(html).toMatch(/Unverified Draft|未验证草稿/);
  });
});
