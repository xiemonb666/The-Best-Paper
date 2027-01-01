import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, reviewDownloadUrl } from './api';
import { DualPdfCompareStudio } from './components/DualPdfCompareStudio';
import { RollbackDialog, RollbackFiles, validRollbackPreview } from './components/RollbackDialog';
import type { Proposal, RollbackPreview } from './types';
import { analysisStatus, analysisWarning } from './utils/analysisStatus';
import { getRightSideOutcome } from './utils/issueTaxonomy';

afterEach(() => vi.unstubAllGlobals());

describe('review downloads', () => {
  it.each(['diagnosis-bundle.zip', 'review-bundle.zip', 'review-brief.md', 'report.html'] as const)(
    'uses the API locale and explicit privacy on %s',
    (file) => {
      const anon = new URL(reviewDownloadUrl('a b', file, 'zh', 'preview'), 'https://example.invalid');
      expect(anon.pathname).toBe(`/api/projects/a%20b/${file}`);
      expect(anon.searchParams.get('lang')).toBe('zh-CN');
      expect(anon.searchParams.get('export_mode')).toBe('anonymous');
      expect(anon.searchParams.get('mode')).toBe(file === 'diagnosis-bundle.zip' ? null : 'preview');
      const local = reviewDownloadUrl('x', file, 'en', 'accepted', 'private_audit');
      expect(local).toContain('export_mode=private_audit');
      expect(local).toContain('lang=en');
    },
  );
});

describe('revision binding', () => {
  it('binds decisions, custom text, sign-off and rollback to the reviewed revision, including zero', async () => {
    const requests: Array<[string, Record<string, unknown>]> = [];
    vi.stubGlobal('fetch', async (url: string, options: RequestInit) => {
      expect(options.method).toBe('POST');
      requests.push([url, JSON.parse(String(options.body))]);
      return new Response('{}');
    });
    await api.decide('x', 'p', 'accept', ['dep'], true, 0);
    await api.decide('x', 'p', 'reject', [], false, 1);
    await api.editProposal('x', 'p', 'Edited content', 'Why', 'How', 2);
    await api.acknowledgeProposal('x', 'p', 'Verified', undefined, [], 3);
    await api.resetProposal('x', 'p', 4);
    await api.rollbackGroup('x', ['p', 'q'], 5);
    await api.rollbackProject('x', 6);
    expect(requests.map(([, body]) => body.expected_version)).toEqual([0, 1, 2, 3, 4, 5, 6]);
    expect(requests[0][1]).toMatchObject({ decision: 'accept', accept_dependencies: ['dep'], revert_to_suggested: true });
    expect(requests[1][1].decision).toBe('reject');
    expect(requests[2]).toEqual(['/api/projects/x/proposals/p/edit', {
      actual_replacement_text: 'Edited content', rationale: 'Why', edit_instruction: 'How', expected_version: 2,
    }]);
    expect(requests[5]).toEqual(['/api/projects/x/rollback-group', { proposal_ids: ['p', 'q'], expected_version: 5 }]);
    expect(requests[6][0]).toBe('/api/projects/x/rollback');
  });

  it('surfaces a stale revision without silently retrying against newer text', async () => {
    const fetch = vi.fn(async () => new Response('{"detail":"version conflict"}', { status: 409 }));
    vi.stubGlobal('fetch', fetch);
    await expect(api.editProposal('x', 'p', 'My text', '', '', 8)).rejects.toThrow('version conflict');
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe('compiled PDF provenance', () => {
  const proposal = {
    id: 'p', kind: 'replace', category: 'clarity', issue_dimension: 'prose_clarity', title: 'Clarify',
    status: 'accept', source_anchors: [], after_pdf_page: 1, after_pdf_rects: [[0.1, 0.1, 0.4, 0.2]],
  } as unknown as Proposal;
  function render(ids?: string[]) {
    const page = { page: 1, width: 600, height: 840, filename: 'p.png', url: '/p.png?sha=abc' };
    return renderToStaticMarkup(createElement(DualPdfCompareStudio, {
      beforePages: [page], afterPages: [page], proposals: [proposal], activeProposalId: 'p',
      proposalIndexMap: new Map([['p', 1]]), nodeMap: new Map(), exemplars: {}, semanticAuditByPid: {},
      renderedCompileMode: 'preview', renderedProposalIds: ids, drawerOpen: false, onToggleDrawer: vi.fn(),
      onSelectProposal: vi.fn(), onCopyProposalPrompt: async () => true, onAttachPdfFile: vi.fn(),
      onCompilePdf: vi.fn(), compileMode: 'preview', onChangeCompileMode: vi.fn(), compilingPdf: false,
      attachingPdf: false, hasCompiler: true, isLatex: true,
    }));
  }
  it('distinguishes an empty manifest, a missing manifest, and an applied proposal', () => {
    const empty = render([]);
    expect(empty).toContain('Not Applied');
    expect(empty).not.toContain('Revised');
    expect(empty).toContain('src="/p.png?sha=abc"');
    expect(render()).not.toContain('pdf-not-applied');
    expect(render(['p'])).not.toContain('Not Applied');
    expect(render(['other'])).toContain('Not Applied');
    expect(getRightSideOutcome(proposal, new Set(), 'preview').badgeTextEn).toBe('Not Applied');
    expect(getRightSideOutcome(proposal, new Set(['p']), 'preview').badgeTextEn).toBe('Revised');
    expect(getRightSideOutcome(proposal, new Set(), null).badgeTextEn).toBe('Comparison Ref');
  });
});

describe('rollback preview', () => {
  const file = { path: 'figures/chart.png', is_binary: true, current_sha256: 'a'.repeat(64), original_sha256: 'b'.repeat(64) };
  const preview: RollbackPreview = { project_version: 3, files: [file] };
  it('shows both full hashes and blocks stale or corrupt previews', async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify(preview)));
    vi.stubGlobal('fetch', fetch);
    const received = await api.getRollbackPreview('x');
    expect(fetch).toHaveBeenCalledWith('/api/projects/x/rollback-preview', expect.objectContaining({ cache: 'no-store' }));
    expect(validRollbackPreview(received, 3)).toBe(true);
    expect(validRollbackPreview(received, 4)).toBe(false);
    expect(validRollbackPreview({ ...preview, files: [{ ...file, original_sha256: 'abc' }] }, 3)).toBe(false);
    const html = renderToStaticMarkup(createElement(RollbackFiles, { files: received.files }));
    for (const value of [file.path, file.current_sha256, file.original_sha256, 'Binary']) expect(html).toContain(value);
  });
  it('reports absent files and renders a stale group with confirmation disabled', () => {
    const html = renderToStaticMarkup(createElement(RollbackFiles, {
      files: [{ ...file, current_sha256: null }, { ...file, path: 'new.png', original_sha256: null }],
    }));
    expect(html).toContain('Absent');
    expect(html).toContain('Will be removed');
    const group = renderToStaticMarkup(createElement(RollbackDialog, {
      request: { version: 1, projectId: 'x', group: [{ id: 'p', title: 'Clarify premise' }] },
      version: 2, busy: false, onCancel: vi.fn(), onConfirm: vi.fn(),
    }));
    expect(group).toContain('Clarify premise');
    expect(group).toContain('disabled=""');
    expect(group).toContain('out of date');
  });
});

describe('analysis status', () => {
  it.each(['4c', '5b', '6'])('does not promote stage %s truncation to success', (stage) => {
    expect(analysisStatus({ truncated_stages: [stage] }, { event: 'complete' })).toBe('incomplete_truncated');
    expect(analysisStatus({ finish_reason: 'length', execution_status: 'complete' })).toBe('incomplete_truncated');
  });
  it('honors terminal event names, nested outcomes, and explicit coverage gaps', () => {
    expect(analysisStatus(undefined, { event: 'incomplete_truncated' })).toBe('incomplete_truncated');
    expect(analysisStatus({ execution_status: 'incomplete_truncated' }, { event: 'complete' })).toBe('incomplete_truncated');
    expect(analysisStatus({ uncovered_units: ['n1'] }, { event: 'complete' })).toBe('partial');
    expect(analysisStatus({ uncovered_units: [] }, { event: 'complete' })).toBe('complete');
    expect(analysisStatus({ execution_status: 'halted_stop_gate' }, { event: 'complete' })).toBe('halted_stop_gate');
    expect(analysisWarning('incomplete_truncated', false)).toContain('截断');
  });
  it('decodes split CRLF frames and terminal events without trailing separators', async () => {
    const stream = new ReadableStream({
      start(controller) {
        for (const part of ['data: {"event":"progress"}\r', '\n\r', '\ndata: {"event":"incomplete_truncated"}']) {
          controller.enqueue(new TextEncoder().encode(part));
        }
        controller.close();
      },
    });
    vi.stubGlobal('fetch', async () => new Response(stream));
    const events: unknown[] = [];
    await api.analyzeStream('x', {}, (event) => events.push(event.event));
    expect(events).toEqual(['progress', 'incomplete_truncated']);
  });
});
