import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { V8TournamentPanel } from '../components/V8TournamentPanel';
import type { AlignmentEdge, DiscoveryBlueprint, ReleaseCertificate, TournamentRouteItem } from '../types';

const SAMPLE_ROUTES: TournamentRouteItem[] = [
  {
    route_id: 'R0_original',
    label: 'Original Order (Quiet Clarity)',
    is_original: true,
    feasible: true,
    constrained_score: 8.42,
    tradeoff_summary: 'Preserves original derivation order with zero novelty inflation.',
    disposable_preview: 'Deep networks encounter optimization degradation even on training data.',
    scores: {
      understanding: 8.6,
      transfer: 8.3,
      boundary_retention: 9.1,
      lunch_retelling: 7.9,
      curiosity_pull: 7.7,
      author_voice: 9.5,
      visual_clarity: 8.2,
    },
  },
  {
    route_id: 'R2_unsafe_overclaim',
    label: 'Overclaimed Breakthrough',
    is_original: false,
    feasible: false,
    infeasibility_reasons: ['quantifier_drift', 'ungrounded_claim'],
    scores: {
      understanding: 9.5,
      transfer: 9.2,
      boundary_retention: 2.0,
      lunch_retelling: 9.1,
      curiosity_pull: 9.6,
      author_voice: 7.0,
      visual_clarity: 8.0,
    },
  },
];

const SAMPLE_DISCOVERY: DiscoveryBlueprint[] = [
  {
    discovery_id: 'DISC-01',
    unresolved_question: 'Does the accuracy jump persist when FLOPs are matched strictly?',
    competing_explanations: ['Routing sparsity', 'Effective width expansion'],
    minimal_discriminating_intervention: 'Compare sparse routing against capacity-matched dense control.',
    fixed_controls: ['Same FLOPs', 'Same seed'],
    figure_storyboard_panels: [
      {
        panel_label: 'Panel A',
        purpose: 'Training loss vs depth under matched compute',
        axes_or_encoding: 'x: FLOPs, y: train loss',
        data_status: 'PROPOSED_NOT_MEASURED',
      },
    ],
    falsifies_preferred_hypothesis_possible: true,
  },
];

const SAMPLE_EDGES: AlignmentEdge[] = [
  {
    edge_id: 'E-01',
    relation_type: 'promote_to_intro',
    source_anchors: [],
    revised_file_id: 'f1',
    revised_char_start: 0,
    revised_char_end: 50,
    claim_ids: ['c1'],
    evidence_ids: ['ev1'],
    original_pdf_page: 5,
    revised_pdf_page: 2,
    localization_confidence: 'exact',
  },
];

const VERIFIED_CERT: ReleaseCertificate = {
  export_kind: 'verified',
  candidate_hash: 'abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890',
  guard_status: 'PASS',
  semantic_verified: true,
  claim_audit_certified: true,
};

describe('V8TournamentPanel (Web Studio v8.0)', () => {
  it('renders verified release certificate, Original Baseline winner, and eliminated fidelity-risk route with zero CJK leaks in EN mode', () => {
    const html = renderToStaticMarkup(
      React.createElement(V8TournamentPanel, {
        routes: SAMPLE_ROUTES,
        recommendedRouteId: 'R0_original',
        selectedRouteId: 'R0_original',
        discoveryBlueprints: SAMPLE_DISCOVERY,
        alignmentEdges: SAMPLE_EDGES,
        releaseCertificate: VERIFIED_CERT,
      }),
    );

    expect(html).toContain('Verified Release');
    expect(html).toContain('abcdef12');
    expect(html).toContain('Original Baseline');
    expect(html).toContain('Recommended');
    expect(html).toContain('Eliminated (Fidelity Risk)');
    expect(html).toContain('quantifier_drift');
    expect(html).toContain('DISPOSABLE GATE 1 PROTOTYPE');
    expect(html).toContain('Discovery (1)');
    expect(html).toContain('Provenance (1)');
    expect(html).not.toMatch(/[\u4e00-\u9fff]/);
  });

  it('renders Unverified Draft badge when certificate export_kind is draft', () => {
    const html = renderToStaticMarkup(
      React.createElement(V8TournamentPanel, {
        routes: [],
        discoveryBlueprints: [],
        releaseCertificate: {
          ...VERIFIED_CERT,
          export_kind: 'draft',
          guard_status: 'WARN',
        },
      }),
    );

    expect(html).toContain('Unverified Draft');
    expect(html).not.toMatch(/[\u4e00-\u9fff]/);
  });
});
