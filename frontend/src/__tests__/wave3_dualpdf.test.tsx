import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { DualPdfCompareStudio } from '../components/DualPdfCompareStudio';
import { I18nProvider, type UiLang } from '../i18n';
import type { Anchor, Proposal } from '../types';

const page = { page: 1, filename: 'p1.png', url: '/before/p1.png', width: 612, height: 792 };
const anchor: Anchor = {
  source_file_id: 'source', source_sha256: 'a'.repeat(64), original_span_sha256: 'b'.repeat(64),
  byte_start: 0, byte_end: 9, char_start: 0, char_end: 9, utf16_start: 0, utf16_end: 9,
  line_start: 1, line_end: 1, occurrence_id: 'occ', node_id: 'node',
  left_context: '', right_context: '', pdf_page: null, pdf_rects: [],
};
const edit: Proposal = {
  id: 'p1', kind: 'replace', status: 'pending', category: 'clarity', title: 'Clarify',
  source_anchors: [anchor], suggested_ops: [{ op: 'replace', anchor, new_text: 'Revised text.', target_anchor: null }],
  custom_ops: [], severity: 'low', evidence_source: 'author', section_title: 'Introduction',
  guard_conditions: [], exemplar_ids: [], claim_ids: [], guard_status: 'PASS', guard_checks: [],
  change_class: 'EQUIVALENT', why_hard_to_read: '', reader_misconception: '', how_revised: '', tradeoff_cost: '',
  reader_expectation_before: '', reader_expectation_gap: '', reader_takeaway_after: '',
};

function renderStudio(lang: UiLang, overrides: Partial<React.ComponentProps<typeof DualPdfCompareStudio>> = {}) {
  vi.stubGlobal('localStorage', { getItem: (key: string) => key === 'paperstudio_ui_lang' ? lang : null });
  return renderToStaticMarkup(
    <I18nProvider>
      <DualPdfCompareStudio
        beforePages={[page]} afterPages={[]} proposals={[]} activeProposalId={null}
        proposalIndexMap={new Map()} nodeMap={new Map()} exemplars={{}} semanticAuditByPid={{}}
        drawerOpen={false} onToggleDrawer={vi.fn()} onSelectProposal={vi.fn()}
        onCopyProposalPrompt={async () => true} onAttachPdfFile={vi.fn()} onCompilePdf={vi.fn()}
        compileMode="preview" onChangeCompileMode={vi.fn()} compilingPdf={false} attachingPdf={false}
        hasCompiler isLatex {...overrides}
      />
    </I18nProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe('Dual PDF revised pane', () => {
  it.each([
    ['en', 'No Revised Edits Yet', 'Revised 1:1 PDF Not Yet Compiled', 'Compile Revised PDF'],
    ['zh', '尚无改后编辑', '右侧 1:1 改后对照 PDF 尚未编译', '编译右侧 1:1 PDF'],
  ] as const)('distinguishes an empty project from edits awaiting compilation in %s', (lang, empty, waiting, compile) => {
    const initial = renderStudio(lang);
    expect(initial).toContain(`<h3>${empty}</h3>`);
    expect(initial).not.toMatch(/Not (Yet )?Compiled|尚未编译/i);
    expect(initial).not.toContain(compile);

    const pending = renderStudio(lang, { proposals: [edit], renderedProposalIds: [] });
    expect(pending).toContain(`<h3>${waiting}</h3>`);
    expect(pending).not.toContain(empty);
    expect(pending).toContain(compile);
  });

  it('uses the whole project when the current filter hides the edits', () => {
    const html = renderStudio('en', { projectProposals: [edit], hasCompiler: false });
    expect(html).toContain('Revised 1:1 PDF Not Yet Compiled');
    expect(html).toContain('No local LaTeX compiler detected');
    expect(html).not.toContain('Compile Revised PDF');
  });

  it('does not count diagnostics or excluded proposals as revised edits', () => {
    const html = renderStudio('en', {
      proposals: [
        { ...edit, id: 'keep', kind: 'keep', suggested_ops: [] },
        { ...edit, id: 'gap', kind: 'scientific_gap', suggested_ops: [] },
        { ...edit, id: 'reject', status: 'reject' }, { ...edit, id: 'later', status: 'deferred' },
        { ...edit, id: 'blocked', severity: 'block', preview_status: 'excluded' },
      ],
    });
    expect(html).toContain('No Revised Edits Yet');
  });

  it('keeps the rendered PDF and its empty-manifest label when no edits were applied', () => {
    const html = renderStudio('en', {
      afterPages: [{ ...page, url: '/after/p1.png' }], renderedCompileMode: 'preview', renderedProposalIds: [],
    });
    expect(html).toContain('src="/after/p1.png"');
    expect(html).toContain('Not Applied');
    expect(html).not.toContain('No Revised Edits Yet');
  });
});
