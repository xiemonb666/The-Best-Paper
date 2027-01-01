import type { V13KnowledgeTablesPayload } from './components/V13KnowledgeAndAuditPanel';
import type { V14ResearchAnalysisPayload } from './components/V14ResearchAndCoherencePanel';
import type { UiLang } from './i18n';
import type {
  CitationAuditReport,
  DiagnosisPlan,
  ExportPreflight,
  FullProjectPayload,
  MergedView,
  PerEditScoreReport,
  ProjectSummary,
  ReadingStatus,
  RollbackPreview,
  SignoffPreflight,
  V15ProjectMetricsPayload,
  V9AuditResponse,
  ValidationReport,
} from './types';

export interface OpenProjectResponse {
  project: { id: string };
  resumed_existing_project?: boolean;
  existing_source_sha256?: string;
  incoming_source_sha256?: string;
  warning?: string;
}

export type ReviewDownloadFile = 'diagnosis-bundle.zip' | 'review-bundle.zip' | 'review-brief.md';

export function reviewDownloadUrl(
  id: string,
  file: ReviewDownloadFile | 'report.html',
  language: UiLang,
  mode: 'accepted' | 'preview',
  exportMode: 'anonymous' | 'private_audit' = 'anonymous',
): string {
  const query = new URLSearchParams();
  if (file !== 'diagnosis-bundle.zip') query.set('mode', mode);
  query.set('export_mode', exportMode);
  query.set('lang', language === 'zh' ? 'zh-CN' : 'en');
  return `/api/projects/${encodeURIComponent(id)}/${file}?${query}`;
}

function extractErrorMessage(rawText: string, status: number): string {
  const trimmed = rawText.trim();
  if (!trimmed) return `HTTP ${status}`;
  try {
    const body = JSON.parse(trimmed);
    if (typeof body?.detail === 'string') return body.detail;
    if (typeof body?.detail?.disclosure === 'string') return body.detail.disclosure;
    if (typeof body?.detail?.message === 'string') return body.detail.message;
    if (body?.detail !== undefined) return JSON.stringify(body.detail);
    if (typeof body?.message === 'string') return body.message;
    return trimmed;
  } catch {
    return trimmed;
  }
}

function downloadFilename(res: Response, fallback: string): string {
  const disposition = res.headers.get('Content-Disposition') ?? '';
  const encoded = /filename\*\s*=\s*UTF-8''([^;]+)/i.exec(disposition)?.[1];
  let name = /filename\s*=\s*"?([^";]+)/i.exec(disposition)?.[1];
  if (encoded) {
    try {
      name = decodeURIComponent(encoded);
    } catch {
      // Use the plain filename if the encoded parameter is malformed.
    }
  }
  return name?.split(/[\\/]/).pop()?.trim() || fallback;
}

export async function downloadReviewFile(
  id: string,
  file: ReviewDownloadFile,
  language: UiLang,
  mode: 'accepted' | 'preview',
  exportMode: 'anonymous' | 'private_audit',
): Promise<void> {
  const url = reviewDownloadUrl(id, file, language, mode, exportMode);
  const res = await fetch(url, { cache: 'no-store' });
  if (!res.ok) throw new Error(extractErrorMessage(await res.text(), res.status));
  if (res.status !== 200) throw new Error(`HTTP ${res.status}`);

  const link = document.createElement('a');
  link.download = downloadFilename(res, file);
  const objectUrl = URL.createObjectURL(await res.blob());
  try {
    link.href = objectUrl;
    document.body.appendChild(link);
    link.click();
  } finally {
    link.remove();
    // Let the browser start the download before releasing its backing data.
    setTimeout(() => URL.revokeObjectURL(objectUrl), 0);
  }
}

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  const rawText = await res.text();
  if (!res.ok) {
    throw new Error(extractErrorMessage(rawText, res.status));
  }
  if (!rawText.trim()) return {} as T;
  return JSON.parse(rawText) as T;
}

export const api = {
  health: () => apiFetch<Record<string, unknown>>('/api/health'),
  listProjects: () => apiFetch<{ projects: ProjectSummary[] }>('/api/projects'),
  openProject: (payload: {
    path: string;
    project_dir?: string;
    compare_path?: string;
    companion_pdf?: string;
    name?: string;
  }) =>
    apiFetch<OpenProjectResponse>('/api/projects/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  uploadProject: (
    file: File,
    compareFile?: File | null,
    name?: string,
    companionPdf?: File | null,
    entrypoint?: string,
  ) => {
    const fd = new FormData();
    fd.append('file', file);
    if (compareFile) fd.append('compare_file', compareFile);
    if (companionPdf) fd.append('companion_pdf', companionPdf);
    if (name) fd.append('name', name);
    if (entrypoint) fd.append('entrypoint', entrypoint);
    return apiFetch<{ project: { id: string } }>('/api/projects/upload', {
      method: 'POST',
      body: fd,
    });
  },
  attachPdfUpload: (id: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/attach-pdf`, {
      method: 'POST',
      body: fd,
    });
  },
  attachPdfPath: (id: string, path: string) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/attach-pdf-path`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    }),
  compilePdf: (id: string, mode: 'preview' | 'accepted' = 'preview') =>
    apiFetch<{ status: string; log: string; state: FullProjectPayload['state'] }>(
      `/api/projects/${id}/compile-pdf?mode=${mode}`,
      { method: 'POST' },
    ),
  getState: (id: string, signal?: AbortSignal) =>
    apiFetch<FullProjectPayload>(`/api/projects/${id}/state`, signal ? { signal } : undefined),
  getMerged: (id: string, mode: 'accepted' | 'preview', signal?: AbortSignal) =>
    apiFetch<MergedView>(`/api/projects/${id}/merged?mode=${mode}`, signal ? { signal } : undefined),
  decide: (
    id: string,
    pid: string,
    decision: string,
    acceptDependencies: string[] = [],
    revertToSuggested = false,
    expectedVersion: number,
  ) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/decide`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        decision,
        expected_version: expectedVersion,
        accept_dependencies: acceptDependencies,
        revert_to_suggested: revertToSuggested,
      }),
    }),
  batchDecide: (
    id: string,
    payload: { decisions?: Record<string, string>; accept_all_pass?: boolean; expected_version?: number },
  ) =>
    apiFetch<{
      updated_count: number;
      skipped?: Array<{ proposal_id?: string; id?: string; reason?: string }>;
      state: FullProjectPayload['state'];
    }>(
      `/api/projects/${id}/proposals/batch-decide`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),
  acceptGroup: (id: string, proposalIds: string[], expectedVersion?: number | null) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/accept-group`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ proposal_ids: proposalIds, expected_version: expectedVersion ?? null }),
    }),
  rollbackGroup: (id: string, proposalIds: string[], expectedVersion: number) =>
    apiFetch<FullProjectPayload['state']>(`/api/projects/${id}/rollback-group`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ proposal_ids: proposalIds, expected_version: expectedVersion }),
    }),
  getRollbackPreview: (id: string, signal?: AbortSignal) =>
    apiFetch<RollbackPreview>(`/api/projects/${id}/rollback-preview`, { signal, cache: 'no-store' }),
  rollbackProject: (id: string, expectedVersion: number) =>
    apiFetch<FullProjectPayload['state']>(`/api/projects/${id}/rollback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ expected_version: expectedVersion }),
    }),
  getProjectMetrics: (id: string, mode: 'preview' | 'accepted' = 'preview') =>
    apiFetch<V15ProjectMetricsPayload>(`/api/projects/${id}/metrics?mode=${encodeURIComponent(mode)}`),
  setReadingStatus: (id: string, pid: string, readingStatus: ReadingStatus) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(
      `/api/projects/${id}/proposals/${pid}/reading-status`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reading_status: readingStatus }),
      },
    ),
  editProposal: (
    id: string,
    pid: string,
    actualReplacementText: string,
    rationale = '',
    editInstruction = '',
    expectedVersion: number,
  ) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/edit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        actual_replacement_text: actualReplacementText,
        expected_version: expectedVersion,
        rationale,
        edit_instruction: editInstruction,
      }),
    }),
  resetProposal: (id: string, pid: string, expectedVersion: number) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/reset`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ expected_version: expectedVersion }),
    }),
  signoffPreflight: (id: string, pid: string) =>
    apiFetch<SignoffPreflight>(`/api/projects/${id}/proposals/${pid}/signoff-preflight`),
  acknowledgeProposal: (
    id: string,
    pid: string,
    reason: string,
    codes: string[] | undefined,
    acceptDependencies: string[] = [],
    expectedVersion: number,
  ) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/acknowledge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        reason,
        expected_version: expectedVersion,
        codes: codes ?? null,
        accept_dependencies: acceptDependencies,
      }),
    }),
  regenerateProposal: (id: string, pid: string, instruction: string, config: Record<string, unknown>) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/regenerate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ instruction, config }),
    }),
  undo: (id: string) => apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/undo`, { method: 'POST' }),
  redo: (id: string) => apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/redo`, { method: 'POST' }),
  restore: (id: string) => apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/restore`, { method: 'POST' }),
  validate: (id: string, mode: 'accepted' | 'preview') =>
    apiFetch<ValidationReport>(`/api/projects/${id}/validate?mode=${mode}`, { method: 'POST' }),
  exportPreflight: (id: string, exportKind: 'auto' | 'draft' | 'verified' = 'auto') =>
    apiFetch<ExportPreflight>(`/api/projects/${id}/export-preflight?export_kind=${encodeURIComponent(exportKind)}`),
  exportProject: (
    id: string,
    payload: {
      output_dir?: string;
      compile_tex?: boolean;
      shared_policy?: string;
      export_kind?: 'draft' | 'verified';
      export_mode?: 'anonymous' | 'private_audit';
    },
  ) =>
    apiFetch<Record<string, unknown>>(`/api/projects/${id}/export`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ export_mode: 'anonymous', ...payload }),
    }),
  getAssessment: (id: string, mode: 'preview' | 'accepted' = 'accepted') =>
    apiFetch<Record<string, unknown>>(`/api/projects/${id}/v10/assessment?mode=${mode}`),
  certifyRelease: (id: string, expectedHash?: string) =>
    apiFetch<Record<string, unknown>>(`/api/projects/${id}/v10/certify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ expected_hash: expectedHash ?? null }),
    }),
  getRationaleLedger: (id: string) =>
    apiFetch<Record<string, unknown>>(`/api/projects/${id}/v10/ledger`),
  getHistory: (id: string) =>
    apiFetch<{ events: Array<Record<string, unknown>> }>(`/api/projects/${id}/history`),
  // Gate 1 Diagnosis & Approval endpoints
  diagnose: (id: string, config: Record<string, unknown>) =>
    apiFetch<{ diagnosis_plan: DiagnosisPlan; state: FullProjectPayload['state'] }>(`/api/projects/${id}/diagnose`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    }),
  updateDiagnosisPlan: (id: string, plan: Partial<DiagnosisPlan>) =>
    apiFetch<{ diagnosis_plan: DiagnosisPlan }>(`/api/projects/${id}/diagnosis-plan`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(plan),
    }),
  importDiagnosisPlan: (id: string, file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return apiFetch<{ diagnosis_plan: DiagnosisPlan }>(`/api/projects/${id}/diagnosis-plan/import`, {
      method: 'POST',
      body: fd,
    });
  },
  // Gate 3 Isolated Per-Edit Scoring
  scoreEdits: (id: string, config: Record<string, unknown>) =>
    apiFetch<{ per_edit_scores: PerEditScoreReport }>(`/api/projects/${id}/score-edits`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    }),
  // External Source Re-Sync (after agent edits local .tex)
  syncSource: (id: string, file: File, relativePath: string | undefined, expectedVersion: number) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('expected_version', String(expectedVersion));
    if (relativePath) fd.append('relative_path', relativePath);
    return apiFetch<{ synced_path: string; state: FullProjectPayload['state'] }>(
      `/api/projects/${id}/sync-source`,
      {
        method: 'POST',
        body: fd,
      },
    );
  },
  corpusSearch: (params: Record<string, string>) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v)).toString();
    return apiFetch<{ hits: Array<{ exemplar: Record<string, unknown>; score: number; matched_reasons: string[] }>; empty_reason: string | null }>(
      `/api/corpus/search?${qs}`,
    );
  },
  corpusStats: () => apiFetch<Record<string, unknown>>('/api/corpus/stats'),
  getV13KnowledgeTables: async () => {
    try {
      return await apiFetch<V13KnowledgeTablesPayload>('/api/v14/knowledge-tables');
    } catch {
      return apiFetch<V13KnowledgeTablesPayload>('/api/v13/knowledge-tables');
    }
  },
  getResearchAnalysis: (id: string) =>
    apiFetch<V14ResearchAnalysisPayload>(`/api/projects/${id}/research-analysis`),
  runResearchPropagation: (
    id: string,
    payload: {
      trigger_table: string;
      changed_evidence_ids: string[];
      freeze_on_conflict?: boolean;
      dry_run?: boolean;
      clear?: boolean;
    },
  ) =>
    apiFetch<{
      bundle: V14ResearchAnalysisPayload;
      impact: {
        trigger_table: string;
        changed_evidence_ids: string[];
        frozen_intervention_ids: string[];
        affected_prompt_blocks: string[];
      };
    }>(`/api/projects/${id}/research-propagation`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  clearResearchFreezes: (id: string) =>
    apiFetch<{ bundle?: V14ResearchAnalysisPayload; cleared?: boolean }>(
      `/api/projects/${id}/research-propagation/clear`,
      { method: 'POST' },
    ),
  corpusSynthesis: () => apiFetch<Record<string, unknown>>('/api/corpus/synthesis'),
  corpusStandard: (paperType = 'overall') =>
    apiFetch<{
      standard: Record<string, unknown>;
      prompt_constitution: string;
      provenance: Record<string, unknown>;
      groups: Record<string, unknown>;
      core_laws: Array<Record<string, unknown>>;
    }>(`/api/corpus/standard?paper_type=${encodeURIComponent(paperType)}`),
  getCitations: (id: string) => apiFetch<CitationAuditReport>(`/api/projects/${id}/citations`),
  getV9Audit: (
    id: string,
    track = 'theory',
    mode: 'preview' | 'accepted' = 'preview',
    signal?: AbortSignal,
  ) =>
    apiFetch<V9AuditResponse>(
      `/api/projects/${id}/v9-audit?track=${encodeURIComponent(track)}&mode=${mode}`,
      signal ? { signal } : undefined,
    ),
  verifyCitations: (id: string, online = true) =>
    apiFetch<CitationAuditReport>(`/api/projects/${id}/citations/verify`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ online }),
    }),
  generateProbe: (id: string, targetNodeId?: string) =>
    apiFetch<{ probes: Record<string, string>; rubric: Array<Record<string, unknown>>; warnings: string[]; saved_dir: string }>(
      `/api/projects/${id}/probe`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target_node_id: targetNodeId || null }),
      },
    ),
  runV11Audit: (
    id: string,
    payload: {
      venue?: string;
      year?: number;
      phase?: string;
      track?: string;
      save_snapshot?: boolean;
    } = {},
  ) =>
    apiFetch<Record<string, unknown>>(`/api/projects/${id}/v11-audit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        venue: payload.venue ?? 'ICML',
        year: payload.year ?? 2027,
        phase: payload.phase ?? 'initial',
        track: payload.track ?? 'theory',
        save_snapshot: payload.save_snapshot ?? true,
      }),
    }),
  analyzeStream: async (
    id: string,
    config: Record<string, unknown>,
    onEvent: (evt: Record<string, unknown>) => void,
    signal?: AbortSignal,
  ) => {
    const res = await fetch(`/api/projects/${id}/analyze/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
      signal,
    });
    if (!res.ok || !res.body) {
      const rawText = await res.text().catch(() => '');
      throw new Error(extractErrorMessage(rawText, res.status));
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    const emitBlock = (block: string) => {
      const dataLines = block
        .split('\n')
        .map((ln) => ln.trim())
        .filter((ln) => ln.startsWith('data:'))
        .map((ln) => ln.slice(5).trim());
      if (dataLines.length === 0) return;
      const joined = dataLines.join('\n');
      if (!joined) return;
      let event: Record<string, unknown>;
      try {
        event = JSON.parse(joined);
      } catch {
        return;
      }
      onEvent(event);
    };

    while (true) {
      const { value, done } = await reader.read();
      if (done) {
        buf += decoder.decode();
        break;
      }
      buf = (buf + decoder.decode(value, { stream: true })).replace(/\r\n/g, '\n');
      const chunks = buf.split('\n\n');
      buf = chunks.pop() || '';
      for (const chunk of chunks) emitBlock(chunk);
    }
    // Flush any final SSE event that lacked a trailing double newline
    if (buf.trim()) emitBlock(buf.replace(/\r\n/g, '\n'));
  },
};
