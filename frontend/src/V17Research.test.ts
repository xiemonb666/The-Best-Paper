import { createElement as h } from 'react';
import { renderToStaticMarkup as render } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { V14ResearchAndCoherencePanel } from './components/V14ResearchAndCoherencePanel';
import {
  researchApi, researchBody, roleNames,
  type Candidate, type CandidateTree, type ResearchRun, type ResearchSettings, type Trace,
} from './components/V17ResearchApi';
import { ResearchCandidates } from './components/V17ResearchCandidates';
import { ResearchReport, ResearchTrace } from './components/V17ResearchReport';

const settings: ResearchSettings = {
  provider: 'ollama', consent: true, model: ' reader ', maxRequests: '0', maxTokens: '25000',
};
const coverage = {
  submitted_units: ['u1', 'u2'], evaluated_units: ['u1'], uncovered_units: ['u2'],
  status: 'partial', execution_source: 'partial_incomplete',
};
const run: ResearchRun = {
  ...coverage, run_id: 'run-1', trace_run_id: 'run-1', project_id: 'project', project_version: 4,
  mode: 'live', provider: 'ollama', model: 'reader', manuscript_sha256: 'paper-hash',
  truncation_occurred: false, usage: { total_tokens: 105, metered_tokens: null, estimated: true },
  model_runs: [{ finish_reason: 'length', returned_model: 'reader-v2', cache_source_run_id: 'cached-1' }],
  roles: {}, verified_findings: [{ statement: 'author quote' }],
  research_candidate_zone: [{ statement: 'untested theory', provenance: 'unverified_conjecture' }],
};

describe('v17 research review', () => {
  it('loads independently of the legacy bundle and defaults to offline', () => {
    const html = render(h(V14ResearchAndCoherencePanel, { projectId: 'p', projectVersion: 4, bundle: null }));
    expect(html).toContain('v17-research-panel');
    expect(html).toContain('Run offline research');
    expect(html).not.toContain('type="checkbox"');
    expect(html).not.toContain('Chain verified');
  });

  it('reports truncation, missing coverage, unknown metering, provenance and stale versions', () => {
    const html = render(h(ResearchReport, { run, projectVersion: 5 }));
    for (const value of ['incomplete_truncated', 'Output truncated', 'partial_incomplete', 'u2', 'Estimated',
      'Metered · —', 'reader-v2', 'cached-1', 'author quote', 'untested theory', 'unverified_conjecture',
      'different project version']) expect(html).toContain(value);
    expect(html).not.toContain('Metered · 0');
  });

  it('does not show complete on an uncovered run even if the server status is inconsistent', () => {
    const html = render(h(ResearchReport, { run: { ...run, status: 'complete', model_runs: [] } }));
    expect(html).toContain('>partial<');
    expect(html).not.toContain('>complete<');
  });

  it('shows offline checks, assumptions and regime binding digests with no claim of model activity', () => {
    const html = render(h(ResearchReport, { run: {
      ...run, mode: 'offline', model: 'offline', provider: 'offline', execution_source: 'offline_rules_only',
      model_runs: [], science_track: {
        assumptions: [{ statement: 'Independence is assumed.' }],
        regime_bindings: [{ condition: 'NVLink', metric: 'speedup' }], regime_bindings_sha256: 'binding-digest',
        arithmetic_checks: [{ code: 'ARITHMETIC_CONTRADICTION' }],
      },
    } }));
    for (const value of ['offline_rules_only', 'Independence is assumed.', 'NVLink', 'binding-digest',
      'ARITHMETIC_CONTRADICTION', 'Contradictions 1', 'deterministic rules']) expect(html).toContain(value);
    expect(html).not.toContain('live_model_call');
  });

  it.each(roleNames)('exposes %s assessments, preserving unknowns and all checkpoint IDs', name => {
    const report = {
      ...run, roles: { [name]: {
        ...coverage, evaluation_run_ids: ['eval-1'], errors: ['role incomplete'],
        responses: Array.from({ length: 31 }, (_, i) => ({
          checkpoint_unit_id: 'checkpoint-' + i, predicted_misconception: '<unsafe>', unknown: false,
          missing_experiment: true,
        })),
      } },
    };
    const html = render(h(ResearchReport, { run: report }));
    expect(html.match(/role="tab"/g)).toHaveLength(4);
    expect(html).toContain(name);
    expect(html).toContain('eval-1');
    expect(html).toContain('checkpoint-30');
    expect(html).toContain('>false<');
    expect(html).toContain('>true<');
    expect(html).toContain('role incomplete');
    expect(html).toContain('&lt;unsafe&gt;');
  });

  it('keeps digest identities separate and never badges a missing station as verified', () => {
    const trace: Trace = {
      run_id: 'run-1', project_id: 'project', kind: 'research', status: 'complete',
      execution_source: 'offline_rules_only', main_manuscript_sha256: 'source-digest',
      comparison_sha256: 'compare-digest', compile_tree_sha256: 'compile-digest',
      verified: true, chain_sha256: 'chain-digest',
      stations: ['ingest', 'request', 'response', 'selection', 'storage', 'preview', 'export'].map(station => ({
        station, status: station === 'preview' ? 'not_requested' : 'complete',
        sha256: station + '-digest', previous_sha256: 'prev', payload_sha256: 'payload',
      })),
    };
    const html = render(h(ResearchTrace, { trace }));
    for (const value of ['Chain verified', 'not_requested', 'source-digest', 'compile-digest',
      'compare-digest', 'chain-digest', 'export-digest']) expect(html).toContain(value);
    const missing = render(h(ResearchTrace, { trace: { ...trace, stations: trace.stations.slice(1) } }));
    expect(missing).toContain('Chain unverified');
    expect(missing).toContain('Missing');
  });
});

const rejected: Candidate = {
  candidate_id: 'R:2', parent_candidate_id: null, family_id: 'family', branch: 'R2', title: 'Alternative',
  node_id: 'n1', target_quote: 'Original', revised_text: 'Revised', status: 'rejected',
  lost_insight: 'Scope qualifier', rejection_reason: 'Unsupported claim',
  revive_as_pending_child: true, depends_on_id_hints: [],
};
const tree: CandidateTree = {
  project_id: 'project', version: 4, status: 'selected', tree_id: 'tree-1',
  candidates: [rejected, { ...rejected, candidate_id: 'R:0', branch: 'R0', status: 'selected' }],
  rejected_pool: [rejected],
};

describe('candidate inspection', () => {
  it('shows branches, costs and refusal reason and only revives current eligible candidates', () => {
    const props = { tree, projectVersion: 4, busy: false, onRevive: vi.fn() };
    const html = render(h(ResearchCandidates, props));
    for (const value of ['Keep Original', 'Subtraction', 'Structural Rewrite', 'Scope qualifier',
      'Unsupported claim', 'Revive as pending child']) expect(html).toContain(value);
    expect(html).not.toContain('disabled=""');
    expect(render(h(ResearchCandidates, { ...props, projectVersion: 5 }))).toContain('disabled=""');
    expect(render(h(ResearchCandidates, { ...props, tree: {
      ...tree, rejected_pool: [{ ...rejected, revive_as_pending_child: false }],
    } }))).toContain('disabled=""');
  });
});

describe('research transport', () => {
  afterEach(() => vi.unstubAllGlobals());
  const signal = new AbortController().signal;
  it('refuses missing consent and invalid budgets, and strips live settings offline', () => {
    expect(() => researchBody({ ...settings, consent: false }, 3)).toThrow(/Consent/);
    for (const value of ['-1', '2.2', 'NaN', '1e100']) {
      expect(() => researchBody({ ...settings, maxTokens: value }, 3)).toThrow(/budget/);
    }
    expect(JSON.parse(JSON.stringify(researchBody({ ...settings, provider: 'offline' }, 3)))).toEqual({
      provider: 'offline', mode: 'offline', model: '', consent_granted: false, expected_version: 3,
    });
  });

  it('posts versioned runs and revives only to the escaped candidate path', async () => {
    const fetch = vi.fn().mockResolvedValueOnce(Response.json(run)).mockResolvedValueOnce(Response.json(tree));
    vi.stubGlobal('fetch', fetch);
    await researchApi.run('project', 4, settings, signal);
    expect(fetch.mock.calls[0][0]).toBe('/api/projects/project/research/runs');
    expect(fetch.mock.calls[0][1].method).toBe('POST');
    expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({
      mode: 'live', provider: 'ollama', consent_granted: true, model: 'reader',
      max_requests: 0, max_tokens: 25000, expected_version: 4,
    });
    await researchApi.revive('project', 'R:2', 4, signal);
    expect(fetch.mock.calls[1][0]).toBe('/api/projects/project/candidate-tree/R%3A2/revive');
    expect(JSON.parse(fetch.mock.calls[1][1].body)).toEqual({ expected_version: 4 });
  });

  it('distinguishes missing history from stale revisions and mismatched run or project', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(new Response(null, { status: 404 }))
      .mockResolvedValueOnce(Response.json({ detail: 'stale revision' }, { status: 409 }))
      .mockResolvedValueOnce(Response.json({ project_id: 'project', run_id: 'unrelated' }))
      .mockResolvedValueOnce(Response.json({ project_id: 'other' }));
    vi.stubGlobal('fetch', fetch);
    await expect(researchApi.latest('project', signal)).resolves.toBeNull();
    await expect(researchApi.revive('project', 'r2', 4, signal)).rejects.toThrow('409 · stale revision');
    await expect(researchApi.trace('project', 'x & y', signal)).rejects.toThrow('Trace run mismatch');
    expect(fetch.mock.calls[2][0]).toBe('/api/projects/project/trace?run_id=x%20%26%20y');
    await expect(researchApi.tree('project', signal)).rejects.toThrow('Project mismatch');
  });
});
