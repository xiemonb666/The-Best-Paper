import type { AnalysisArtifact } from '../types';

type Result = Pick<AnalysisArtifact, 'execution_status' | 'finish_reason' | 'truncated_stages' | 'uncovered_units' | 'truncation_occurred'>;

// The pipeline can return a terminal status as the SSE event name, in an
// envelope, or on the persisted outcome. A success envelope cannot erase gaps.
export function analysisStatus(result?: Result | null, event?: Record<string, unknown>): string | undefined {
  const states = [result?.execution_status, event?.execution_status, event?.event]
    .filter((value): value is string => typeof value === 'string' && Boolean(value));
  if (states.includes('incomplete_truncated') || result?.truncation_occurred || result?.truncated_stages?.length
    || result?.finish_reason === 'length' || event?.finish_reason === 'length') return 'incomplete_truncated';
  const halted = states.find((status) => ['halted_stop_gate', 'hold', 'blocked', 'error'].includes(status));
  if (halted) return halted;
  if (states.includes('partial') || result?.uncovered_units?.length) return 'partial';
  return states.find((status) => status !== 'complete') ?? states[0];
}

export function analysisWarning(status: string, en: boolean) {
  if (status === 'incomplete_truncated') {
    return en ? 'Model output was truncated. Some checks are incomplete.' : '模型输出被截断，部分检查尚未完成。';
  }
  if (status === 'partial') {
    return en ? 'Analysis covered only part of the manuscript. Review the uncovered units.' : '仅完成部分分析，请核对未覆盖的内容。';
  }
  return en ? 'Analysis stopped. Review the reported issues before editing.' : '分析已停止，请先检查报告中的问题。';
}
