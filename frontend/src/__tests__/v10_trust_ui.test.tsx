import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { I18nProvider } from '../i18n';
import { V8TournamentPanel } from '../components/V8TournamentPanel';
import { V10RationaleLedgerPanel } from '../components/V10RationaleLedgerPanel';
import { extractProposalSnippets } from '../utils/agentPrompt';
import type { MergedBlock, Proposal } from '../types';

describe('Paper Studio v10 Trust UI & Rationale Ledger', () => {
  it('never displays green Verified Release badge for synthetic or missing certificates', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V8TournamentPanel
          routes={[]}
          discoveryBlueprints={[]}
          alignmentEdges={[
            {
              edge_id: 'E-1',
              source_anchors: [],
              revised_file_id: 'f1',
              revised_char_start: 0,
              revised_char_end: 10,
              relation_type: 'replace',
              claim_ids: [],
              evidence_ids: [],
              original_pdf_page: 1,
              revised_pdf_page: 1,
              localization_confidence: 'exact',
              provenance_kind: 'inferred_fallback',
            },
          ]}
          releaseCertificate={{
            candidate_hash: 'a'.repeat(64),
            export_kind: 'verified',
            guard_status: 'PASS',
            synthetic_unverified: true,
          }}
        />
      </I18nProvider>,
    );
    expect(html).not.toMatch(/Verified Release|已签章验证版/);
    expect(html).toMatch(/Unverified Draft|未验证草稿/);
  });

  it('displays Verified Release badge only for authentic persisted release certificates', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V8TournamentPanel
          routes={[]}
          discoveryBlueprints={[]}
          releaseCertificate={{
            candidate_hash: 'c'.repeat(64),
            export_kind: 'verified',
            guard_status: 'PASS',
            synthetic_unverified: false,
          }}
        />
      </I18nProvider>,
    );
    expect(html).toMatch(/Verified Release|已签章验证版/);
  });

  it('renders V10RationaleLedgerPanel with assessment, calibration, and atomic rationales', () => {
    const html = renderToStaticMarkup(
      <I18nProvider>
        <V10RationaleLedgerPanel
          assessment={{
            candidate_hash: 'b'.repeat(64),
            mode: 'accepted',
            materialization_status: 'COMPLETE',
            guard_status: 'PASS',
            baseline_clean: true,
            claim_audit_certified: true,
            draft_eligible: true,
            verified_eligible: true,
            blocking_reasons: [],
            missing_evidence: [],
          }}
          calibration={{
            evaluator_id: 'eval-v10',
            model_families: ['codex', 'neon'],
            total_trials: 12,
            negative_decoy_false_preference_rate: 0.0,
            scientific_regression_recall: 1.0,
            aa_position_bias_rate: 0.0,
            calibration_passed: true,
            failure_reasons: [],
          }}
          ledger={{
            schema_version: '10.0',
            project_id: 'p1',
            revision_id: 'r1',
            candidate_hash: 'b'.repeat(64),
            transactions: [
              {
                transaction_id: 'TX-01',
                title: 'Promote charging inequality before Theorem 1',
                candidate_hash: 'b'.repeat(64),
                global_intent: 'Make exponent 1 - d/s derivable immediately after 4-test puzzle.',
                author_decision: 'accepted',
                atomic_edits: [
                  {
                    edit_id: 'ED-01',
                    transaction_id: 'TX-01',
                    candidate_hash: 'b'.repeat(64),
                    category: 'formula_motivation',
                    source_node_ids: ['n2'],
                    revised_node_ids: ['n2'],
                    claim_ids: ['C1'],
                    original_excerpt: 'We prove m(s) = ln s / ln ln s.',
                    revised_excerpt: 'Since (D/J)^{s-d} D^d >= 1 forces D >= J^{1-d/s}, ...',
                    original_claim_disposition: 'preserved_paraphrased',
                    rationale: {
                      observed_problem: 'Charging inequality was buried on Page 7 Fig 2.',
                      intervention: 'Surface charging inequality right after the 4-test paradox.',
                      mechanism_of_improvement: 'Readers derive exponent 1 - d/s before formal theorem.',
                      scientific_invariants: ['Preserve exact small-budget condition T <= e^{-12} R M^{1-d/s}.'],
                      falsifiable_reader_prediction: 'Cold readers predict D >= J when d=0.',
                      verification_status: 'confirmed_by_ablation',
                      counterfactual_delta: 1.35,
                    },
                  },
                ],
              },
            ],
          }}
        />
      </I18nProvider>,
    );
    expect(html).toContain('TX-01');
    expect(html).toContain('ED-01');
    expect(html).toContain('Charging inequality was buried');
    expect(html).toContain('FPR=0.0%');
  });

  it('extractProposalSnippets aggregates all source_anchors across multi-paragraph surgeries', () => {
    const mkBlock = (id: string, text: string): MergedBlock => ({
      node_id: id,
      type: 'paragraph',
      title: '',
      read_only: false,
      original_text: text,
      text,
      anchor: {
        source_file_id: 'f1',
        source_sha256: '0'.repeat(64),
        byte_start: 0,
        byte_end: text.length,
        node_id: id,
        char_start: 0,
        char_end: text.length,
        utf16_start: 0,
        utf16_end: text.length,
        line_start: 1,
        line_end: 1,
        occurrence_id: `${id}:0`,
        original_span_sha256: '0'.repeat(64),
        left_context: '',
        right_context: '',
        pdf_page: 1,
        pdf_rects: [],
      },
      segments: [],
      proposals: [],
    } as unknown as MergedBlock);
    const nodeMap = new Map<string, MergedBlock>([
      ['n1', mkBlock('n1', 'Paragraph one original.')],
      ['n2', mkBlock('n2', 'Paragraph two original.')],
    ]);
    const prop = {
      id: 'P1',
      kind: 'replace',
      status: 'pending',
      source_anchors: [nodeMap.get('n1')!.anchor, nodeMap.get('n2')!.anchor],
      suggested_ops: [
        { op: 'replace', anchor: nodeMap.get('n1')!.anchor, new_text: 'Paragraph one revised.' },
        { op: 'replace', anchor: nodeMap.get('n2')!.anchor, new_text: 'Paragraph two revised.' },
      ],
      custom_ops: [],
    } as unknown as Proposal;
    const snip = extractProposalSnippets(prop, nodeMap);
    expect(snip.original).toContain('Paragraph one original.');
    expect(snip.original).toContain('Paragraph two original.');
    expect(snip.revised).toContain('Paragraph one revised.');
    expect(snip.revised).toContain('Paragraph two revised.');
  });
});
