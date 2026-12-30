import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { MathText, prepareDisplayMathForKatex } from '../components/MathText';
import { describeGuardCheck, GUARD_GLOSSARY } from '../components/GuardGlossary';
import { alignSemanticSentenceUnits, splitSemanticSentences } from '../utils/semanticDiff';
import { buildOuterPassageFrames, buildTightLineRects, getRightSideOutcome } from '../utils/issueTaxonomy';
import {
  buildCitationFixAgentPrompt,
  buildMultiRefineAgentPrompt,
  buildSingleAgentPrompt,
  buildWholePaperAgentPrompt,
  extractProposalSnippets,
  getEffectiveOps,
} from '../utils/agentPrompt';
import { decodeBibtexLatex, safeSnippetSlice } from '../utils/latexText';
import type { CitationAuditReport, MergedBlock, ProjectState, Proposal } from '../types';

function makeProposal(overrides: Partial<Proposal> = {}): Proposal {
  const anchor = {
    source_file_id: 'f1',
    source_sha256: 'abc',
    byte_start: 0,
    byte_end: 20,
    char_start: 0,
    char_end: 20,
    utf16_start: 0,
    utf16_end: 20,
    line_start: 1,
    line_end: 1,
    occurrence_id: 'occ1',
    node_id: 'n1',
    original_span_sha256: 'span1',
    left_context: '',
    right_context: '',
    pdf_page: 1,
    pdf_rects: [[0.1, 0.2, 0.45, 0.24]],
  };
  return {
    id: 'p1',
    kind: 'replace',
    issue_dimension: 'curiosity_tension',
    category: 'curiosity_tension',
    severity: 'high',
    evidence_source: 'model',
    section_title: 'Introduction',
    title: 'Clarify degradation paradox',
    why_hard_to_read: 'Buries the central contradiction.',
    reader_misconception: 'Assumes overfitting explains degradation.',
    how_revised: 'Lead with the training-error contradiction.',
    tradeoff_cost: 'Adds one sentence.',
    guard_conditions: ['Preserve 56-layer vs 20-layer error relation'],
    exemplar_ids: [],
    claim_ids: [],
    source_anchors: [anchor],
    suggested_ops: [{ op: 'replace', anchor, new_text: 'AI suggested text.', target_anchor: null }],
    custom_ops: [{ op: 'replace', anchor, new_text: 'Author custom text.', target_anchor: null }],
    status: 'accept',
    guard_status: 'PASS',
    change_class: 'EQUIVALENT',
    guard_checks: [],
    reader_expectation_before: '',
    reader_expectation_gap: '',
    reader_takeaway_after: '',
    ...overrides,
  };
}

describe('MathText v7.1 balanced-brace scanner', () => {
  it('strips alignat column count {2} without leaking fake leading digit 2', () => {
    const tex = prepareDisplayMathForKatex('\\begin{alignat}{2}x&=1&y&=2\\end{alignat}');
    expect(tex).toBe('\\begin{aligned}x&=1&y&=2\\end{aligned}');
    const html = renderToStaticMarkup(
      React.createElement(MathText, {
        text: '\\begin{alignat}{2}x&=1&y&=2\\end{alignat}',
        renderMath: true,
        displayBlock: true,
      }),
    );
    expect(html).not.toContain('2x');
    expect(html).toContain('katex');
  });

  it('parses nested formatting inside \\citep[\\emph{see}][p. 7]{abc} without swapping cite key', () => {
    const html = renderToStaticMarkup(
      React.createElement(MathText, {
        text: 'Prior work \\citep[\\emph{see}][p. 7]{abc} proves this.',
        renderMath: true,
      }),
    );
    expect(html).toContain('[see abc, p. 7]');
    expect(html).not.toContain('[see]');
  });

  it('replaces non-breaking tie after period in Fig.~\\ref{fig:1}', () => {
    const html = renderToStaticMarkup(
      React.createElement(MathText, {
        text: 'As shown in Fig.~\\ref{fig:1}, error drops by ~50%.',
        renderMath: true,
      }),
    );
    expect(html).not.toContain('Fig.~');
    expect(html).toContain('~50%');
  });

  it('preserves <strong> and <em> wrappers around inline math in \\textbf{Strong $x_i$}', () => {
    const html = renderToStaticMarkup(
      React.createElement(MathText, {
        text: '\\textbf{Strong $x_i$} and \\emph{italic $y_j$}.',
        renderMath: true,
      }),
    );
    expect(html).toContain('<strong>');
    expect(html).toContain('<em>');
    expect(html).not.toContain('\\textbf');
    expect(html).not.toContain('\\emph');
    expect(html).toContain('katex');
  });

  it('strips \\label{eq:1} inside inline $$...$$ before KaTeX rendering', () => {
    const html = renderToStaticMarkup(
      React.createElement(MathText, {
        text: 'Consider $$x + y = 1 \\label{eq:1}$$ in the limit.',
        renderMath: true,
      }),
    );
    expect(html).toContain('katex');
    expect(html).not.toContain('math-inline-fallback');
  });

  it('preserves $p$ = 0.05 accurately and unwraps \\parbox safely without swallowing trailing text', () => {
    const html = renderToStaticMarkup(
      React.createElement(MathText, {
        text: 'We obtain $p$ = 0.05 and \\parbox{0.8\\linewidth}{boxed {inner}} followed by {tail}.',
        renderMath: true,
      }),
    );
    expect(html).toContain('= 0.05');
    expect(html).toContain('boxed {inner} followed by {tail}.');
  });
});

describe('semanticDiff v7.1', () => {
  it('keeps w.r.t., i.i.d., and s.t. intact without splitting sentences', () => {
    const segs = splitSemanticSentences(
      'Assume samples are i.i.d. w.r.t. the measure s.t. variance is finite. Next sentence starts here.',
    );
    expect(segs.length).toBe(2);
    expect(segs[0].text).toContain('i.i.d. w.r.t.');
  });

  it('detects cross-position sentence moves cleanly instead of forcing low-similarity 1:1 rewrites', () => {
    const orig = 'Alpha gradient vanishes across deep layers. Beta residual blocks propagate signal cleanly. Gamma test accuracy rises.';
    const rev = 'Gamma test accuracy rises. Beta residual blocks propagate signal cleanly. Alpha gradient vanishes across deep layers.';
    const units = alignSemanticSentenceUnits(orig, rev);
    expect(units.some((u) => u.kind === 'move')).toBe(true);
  });

  it('handles 240x240 large paragraphs cleanly within bounded time (< 80ms)', () => {
    const base = Array.from({ length: 240 }, (_, i) => `Sentence number ${i} establishes bound ${i + 1} cleanly.`);
    const modified = [...base];
    modified[120] = 'Sentence number 120 establishes a sharper bound 999 clearly.';
    const t0 = performance.now();
    const units = alignSemanticSentenceUnits(base.join(' '), modified.join(' '));
    const dt = performance.now() - t0;
    expect(dt).toBeLessThan(80);
    expect(units.some((u) => u.kind === 'rewrite')).toBe(true);
  });

  it('never slices multi-arg LaTeX citations inside shared clause extraction', () => {
    const orig =
      'Previous studies in representation learning \\citep[see][p. 7]{abc} report slow optimization on deep networks without skip connections.';
    const rev =
      'Previous studies in representation learning \\citep[see][p. 7]{abc} report fast optimization on deep networks with skip connections.';
    const units = alignSemanticSentenceUnits(orig, rev);
    expect(units.length).toBe(1);
    const u = units[0];
    expect((u.sharedPrefix ?? '') + ' ' + (u.changedOriginal ?? '')).toContain('\\citep[see][p. 7]{abc}');
    expect(u.sharedPrefix ?? '').not.toMatch(/\\citep\[see\]$/);
  });
});

describe('issueTaxonomy v7.1', () => {
  it('partitions two-column rects disjointly without duplicating [0.48, 0.52] or collapsing columns on wide headings', () => {
    const rects = [
      [0.08, 0.1, 0.92, 0.14], // full-width heading
      [0.08, 0.2, 0.48, 0.23], // left column line
      [0.52, 0.2, 0.92, 0.23], // right column same y
      [0.48, 0.3, 0.52, 0.33], // center-straddling tiny fragment
    ];
    const tight = buildTightLineRects(rects);
    // Left and right column lines at y=0.2 must NOT merge into a single spanning box!
    expect(tight.some((r) => r[0] < 0.15 && r[2] > 0.85 && r[1] >= 0.19)).toBe(false);
    // Tiny center fragment must appear at most once (not duplicated in both columns)
    const centerMatches = tight.filter((r) => r[1] >= 0.29 && r[3] <= 0.34);
    expect(centerMatches.length).toBe(1);

    const frames = buildOuterPassageFrames(rects);
    expect(frames.length).toBeGreaterThanOrEqual(3);
  });

  it('never marks pending proposals green Elevated when accepted-mode renderedProposalIds is empty', () => {
    const pending = makeProposal({ status: 'pending' });
    const out = getRightSideOutcome(pending, new Set<string>(), 'accepted');
    expect(out.tone).toBe('muted');
    expect(out.badgeTextEn).toBe('Not Yet Accepted');
  });
});

describe('GuardGlossary & LaTeX utils v7.1', () => {
  it('covers all 12 newly registered backend guard codes and interpolates context', () => {
    const newCodes = [
      'complexity_drift',
      'metric_qualifier_drift',
      'citation_binding_drift',
      'comparison_binding_drift',
      'hidden_latex_comment_drift',
      'comment_semantics_removed',
      'literal_section_number_mismatch',
      'invalid_anchor',
      'invalid_patch',
      'read_only',
      'patch_conflict',
      'shared_file_conflict',
    ];
    for (const c of newCodes) {
      expect(GUARD_GLOSSARY[c]).toBeDefined();
    }
    const desc = describeGuardCheck('missing_citation', 'fallback', { key: 'he2016deep' }, 'en');
    expect(desc.explain).toContain('he2016deep');
  });

  it('decodes BibTeX diacritics cleanly and avoids mid-math truncation', () => {
    expect(decodeBibtexLatex("B{\\'e}zenac and M{\\\"u}ller and Fran{\\c{c}}ois")).toBe('Bézenac and Müller and François');
    const sliced = safeSnippetSlice('Let $x_1 + x_2 + x_3 = 0$ hold for every layer.', 15);
    // Should never cut inside `$x_1 + x_2 + x_3 = 0$`
    const dollarCount = (sliced.match(/\$/g) || []).length;
    expect(dollarCount % 2).toBe(0);
  });
});

describe('agentPrompt v7.1 effective_ops & strict EN i18n', () => {
  const state: ProjectState = {
    project: {
      id: 'proj1',
      name: 'Residual Learning Study',
      project_dir: '/tmp/proj1',
      format: 'latex',
      entrypoint: 'main.tex',
      version: 1,
      created_at: '',
      updated_at: '',
    },
    files: [{ id: 'f1', path: 'main.tex', sha256: 'abc', size_bytes: 100, read_only: false, occurrence_ids: ['occ1'] }],
    nodes: [],
    proposals: [],
    claims: [],
    dependencies: [],
    warnings: [],
    bib_keys: [],
    validation: null,
    can_undo: false,
    can_redo: false,
  };

  it('uses suggested_ops when status is accept (even if stale custom_ops exists) and custom_ops only when status is custom', () => {
    const acceptedWithStaleCustom = makeProposal({ status: 'accept' });
    expect(getEffectiveOps(acceptedWithStaleCustom)[0].new_text).toBe('AI suggested text.');

    const customActive = makeProposal({ status: 'custom' });
    expect(getEffectiveOps(customActive)[0].new_text).toBe('Author custom text.');

    const nodeMap = new Map<string, MergedBlock>();
    expect(extractProposalSnippets(acceptedWithStaleCustom, nodeMap).revised).toBe('AI suggested text.');
    expect(extractProposalSnippets(customActive, nodeMap).revised).toBe('Author custom text.');
  });

  it('produces zero Chinese characters across all 4 prompt builders when lang="en"', () => {
    const p = makeProposal({ status: 'pending' });
    const idxMap = new Map([[p.id, 1]]);
    const nodeMap = new Map<string, MergedBlock>();
    const citAudit: CitationAuditReport = {
      mode: 'online',
      total_bib_entries: 1,
      total_cited_keys: 1,
      undefined_keys: [],
      unused_keys: [],
      duplicate_keys: [],
      verified_count: 0,
      mismatch_count: 1,
      suspect_hallucination_count: 0,
      unverified_count: 0,
      entries: [
        {
          key: 'he2016',
          entry_type: 'inproceedings',
          raw_title: 'Deep Residual Learning',
          raw_authors: 'He et al.',
          raw_year: '2015',
          raw_venue: 'CVPR',
          raw_doi: '',
          raw_arxiv: '',
          cited_in_body: true,
          cite_count: 1,
          local_issues: [],
          verification_status: 'METADATA_MISMATCH',
          matched_source: 'crossref',
          matched_title: 'Deep Residual Learning for Image Recognition',
          matched_authors: 'He et al.',
          matched_year: '2016',
          matched_url: 'https://doi.org/10.1109/CVPR.2016.90',
          title_similarity: 0.92,
          mismatches: ['Year mismatch: 2015 vs 2016'],
          explanation: 'Year differs by 1.',
        },
      ],
      warnings: [],
    };

    const single = buildSingleAgentPrompt({ proposal: p, index: 1, state, nodeMap, exemplars: {}, lang: 'en' });
    const multi = buildMultiRefineAgentPrompt({ selectedProposals: [p], proposalIndexMap: idxMap, state, nodeMap, exemplars: {}, lang: 'en' });
    const whole = buildWholePaperAgentPrompt({ proposals: [p], proposalIndexMap: idxMap, state, nodeMap, exemplars: {}, lang: 'en' });
    const cite = buildCitationFixAgentPrompt(citAudit, state, 'en');

    for (const out of [single, multi, whole, cite]) {
      expect(out).not.toMatch(/[\u4e00-\u9fff]/);
    }
  });
});
