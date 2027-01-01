export const researchProviders = {
  offline: 'Offline',
  ollama: 'Ollama',
  codex_cli: 'Codex CLI',
  openai_compat: 'OpenAI-compatible API',
  anthropic: 'Anthropic',
  gemini: 'Gemini',
};

export type Provider = keyof typeof researchProviders;
export const roleNames = ['domain_peer', 'general_ml_reader', 'adversarial_critic', 'original_defender'] as const;
export type RoleName = typeof roleNames[number];
export type Branch = 'R0' | 'R1' | 'R2';

type Fields = Record<string, unknown>;
export interface Coverage {
  submitted_units: string[];
  evaluated_units: string[];
  uncovered_units: string[];
  status: string;
  execution_source: string;
}

export interface RoleReport extends Coverage {
  evaluation_run_ids: string[];
  responses: Fields[];
  errors: string[];
}

interface Usage {
  total_tokens?: number;
  metered_tokens?: number | null;
  estimated?: boolean;
  usage_unknown?: boolean;
  input_tokens?: number;
  output_tokens?: number;
}

export interface ResearchRun extends Coverage {
  run_id: string;
  project_id: string;
  project_version: number;
  trace_run_id: string;
  mode: 'offline' | 'live';
  provider: string;
  model: string;
  manuscript_sha256: string;
  truncation_occurred: boolean;
  usage: Usage;
  model_runs: Array<{
    evaluation_run_id?: string | null;
    task?: string;
    status?: string;
    error?: string | null;
    finish_reason?: string | null;
    returned_model?: string | null;
    output_sha256?: string | null;
    cache_source_run_id?: string | null;
    usage?: Usage;
  }>;
  roles: Partial<Record<RoleName, RoleReport>>;
  research_candidate_zone: Fields[];
  verified_findings: Fields[];
  science_track?: {
    assumptions?: Fields[];
    regime_bindings?: Fields[];
    regime_bindings_sha256?: string;
    arithmetic_checks?: Fields[];
  };
}

export interface Trace {
  run_id: string;
  project_id: string;
  kind: string;
  status: string;
  execution_source: string;
  main_manuscript_sha256: string;
  comparison_sha256: string | null;
  compile_tree_sha256: string | null;
  chain_sha256: string;
  verified: boolean;
  stations: Array<{
    station: string;
    status: string;
    payload?: Fields;
    payload_sha256: string;
    previous_sha256: string;
    sha256: string;
  }>;
}

export interface Candidate {
  candidate_id: string;
  parent_candidate_id: string | null;
  family_id: string;
  branch: Branch;
  title: string;
  node_id: string;
  target_quote: string;
  revised_text: string;
  status: 'selected' | 'rejected' | 'pending' | 'unavailable';
  lost_insight: string;
  rejection_reason: string;
  revive_as_pending_child: boolean;
  depends_on_id_hints: string[];
}

export interface CandidateTree {
  project_id: string;
  version: number;
  status: 'empty' | 'selected' | 'pending' | 'stale';
  tree_id: string;
  candidates: Candidate[];
  rejected_pool: Candidate[];
  revived_candidate?: Candidate;
}

export interface ResearchSettings {
  provider: Provider;
  model: string;
  consent: boolean;
  maxRequests: string;
  maxTokens: string;
}

function budget(value: string) {
  if (!value.trim()) return undefined;
  const parsed = Number(value);
  if (!Number.isSafeInteger(parsed) || parsed < 0) throw new Error('Invalid budget');
  return parsed;
}

export function researchBody(settings: ResearchSettings, version: number) {
  const { provider, model, consent, maxRequests, maxTokens } = settings;
  const live = provider !== 'offline';
  if (live && !consent) throw new Error('Consent required for live research');
  return {
    mode: live ? 'live' : 'offline',
    provider,
    model: live ? model.trim() : '',
    consent_granted: live && consent,
    max_requests: live ? budget(maxRequests) : undefined,
    max_tokens: live ? budget(maxTokens) : undefined,
    expected_version: version,
  };
}

async function request<T extends { project_id: string }>(
  projectId: string, path: string, signal: AbortSignal, body?: object, allowMissing = false,
): Promise<T | null> {
  const response = await fetch('/api/projects/' + encodeURIComponent(projectId) + path, {
    signal,
    ...(body && {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  });
  if (allowMissing && response.status === 404) return null;
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const detail = data?.detail;
    const reason = typeof detail === 'string' ? detail : detail?.message ?? data?.message;
    throw new Error('HTTP ' + response.status + (reason ? ' · ' + reason : ''));
  }
  const value: T = await response.json();
  if (value.project_id !== projectId) throw new Error('Project mismatch');
  return value;
}

export const researchApi = {
  latest: (id: string, signal: AbortSignal) =>
    request<ResearchRun>(id, '/research/runs/latest', signal, undefined, true),
  run: (id: string, version: number, settings: ResearchSettings, signal: AbortSignal) =>
    request<ResearchRun>(id, '/research/runs', signal, researchBody(settings, version)),
  tree: (id: string, signal: AbortSignal) => request<CandidateTree>(id, '/candidate-tree', signal),
  revive: (id: string, candidateId: string, version: number, signal: AbortSignal) =>
    request<CandidateTree>(id, '/candidate-tree/' + encodeURIComponent(candidateId) + '/revive', signal, {
      expected_version: version,
    }),
  async trace(id: string, runId: string | undefined, signal: AbortSignal) {
    const query = runId ? '?run_id=' + encodeURIComponent(runId) : '';
    const trace = await request<Trace>(id, '/trace' + query, signal, undefined, true);
    if (trace && runId && trace.run_id !== runId) throw new Error('Trace run mismatch');
    return trace;
  },
};
