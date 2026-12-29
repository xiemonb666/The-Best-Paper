import type {
  CitationAuditReport,
  DiagnosisPlan,
  ExportPreflight,
  FullProjectPayload,
  MergedView,
  PerEditScoreReport,
  ProjectSummary,
  ReadingStatus,
  ValidationReport,
} from './types';

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === 'string') msg = body.detail;
      else if (body.detail?.disclosure) msg = body.detail.disclosure;
      else if (body.detail?.message) msg = body.detail.message;
      else msg = JSON.stringify(body.detail || body);
    } catch {
      msg = await res.text();
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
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
    apiFetch<{ project: { id: string } }>('/api/projects/open', {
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
  getState: (id: string) => apiFetch<FullProjectPayload>(`/api/projects/${id}/state`),
  getMerged: (id: string, mode: 'accepted' | 'preview') =>
    apiFetch<MergedView>(`/api/projects/${id}/merged?mode=${mode}`),
  decide: (id: string, pid: string, decision: string, acceptDependencies: string[] = []) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/decide`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision, accept_dependencies: acceptDependencies }),
    }),
  batchDecide: (
    id: string,
    payload: { decisions?: Record<string, string>; accept_all_pass?: boolean; expected_version?: number },
  ) =>
    apiFetch<{ updated_count: number; state: FullProjectPayload['state'] }>(
      `/api/projects/${id}/proposals/batch-decide`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    ),
  setReadingStatus: (id: string, pid: string, readingStatus: ReadingStatus) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(
      `/api/projects/${id}/proposals/${pid}/reading-status`,
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reading_status: readingStatus }),
      },
    ),
  editProposal: (id: string, pid: string, newText: string) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/edit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_text: newText }),
    }),
  resetProposal: (id: string, pid: string) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/reset`, {
      method: 'POST',
    }),
  acknowledgeProposal: (id: string, pid: string, reason: string, codes?: string[]) =>
    apiFetch<{ state: FullProjectPayload['state'] }>(`/api/projects/${id}/proposals/${pid}/acknowledge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ reason, codes: codes ?? null }),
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
  exportPreflight: (id: string) => apiFetch<ExportPreflight>(`/api/projects/${id}/export-preflight`),
  exportProject: (id: string, payload: { output_dir?: string; compile_tex?: boolean; shared_policy?: string }) =>
    apiFetch<Record<string, unknown>>(`/api/projects/${id}/export`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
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
  syncSource: (id: string, file: File, relativePath?: string) => {
    const fd = new FormData();
    fd.append('file', file);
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
  analyzeStream: async (
    id: string,
    config: Record<string, unknown>,
    onEvent: (evt: Record<string, unknown>) => void,
  ) => {
    const res = await fetch(`/api/projects/${id}/analyze/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(config),
    });
    if (!res.ok || !res.body) {
      let msg = `Analysis request failed (HTTP ${res.status})`;
      try {
        const body = await res.json();
        if (typeof body.detail === 'string') msg = body.detail;
        else if (body.detail?.disclosure) msg = body.detail.disclosure;
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split('\n\n');
      buf = lines.pop() || '';
      for (const chunk of lines) {
        const line = chunk.trim();
        if (line.startsWith('data:')) {
          const parsed = JSON.parse(line.slice(5).trim());
          onEvent(parsed);
        }
      }
    }
  },
};
