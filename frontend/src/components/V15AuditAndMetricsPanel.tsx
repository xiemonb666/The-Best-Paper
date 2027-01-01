import React, { useState } from 'react';
import { AlertTriangle, FileSearch, Layers, RefreshCw, RotateCcw, ShieldCheck } from 'lucide-react';
import { useI18n } from '../i18n';
import { APP_NAME_VERSION } from '../version';
import type {
  AnalysisBinding,
  ProjectInvalidationInfo,
  V15ProjectMetricsPayload,
} from '../types';

interface Props {
  metrics: V15ProjectMetricsPayload | null;
  loading?: boolean;
  analysisBinding?: AnalysisBinding | null;
  signoffsTop?: number;
  invalidation?: ProjectInvalidationInfo | null;
  onRefreshMetrics?: () => void;
  onRollbackAll?: () => void;
  rollingBack?: boolean;
  onJumpPage?: (page: number) => void;
}

export const V15AuditAndMetricsPanel: React.FC<Props> = ({
  metrics,
  loading = false,
  analysisBinding = null,
  signoffsTop,
  invalidation = null,
  onRefreshMetrics,
  onRollbackAll,
  rollingBack = false,
  onJumpPage,
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [drillFilter, setDrillFilter] = useState<'all' | 'main_body' | 'appendix'>('all');

  const binding = analysisBinding || metrics?.revised?.analysis_binding || metrics?.original?.analysis_binding || null;
  const rev = metrics?.revised || null;
  const orig = metrics?.original || null;
  const drilldown = (rev?.drilldown || orig?.drilldown || []).filter(
    (item) => drillFilter === 'all' || item.region === drillFilter,
  );
  const hasInvalidation = Boolean(
    invalidation &&
      ((invalidation.changed_files && invalidation.changed_files.length > 0) ||
        (invalidation.invalidated_signoff_ids && invalidation.invalidated_signoff_ids.length > 0) ||
        (invalidation.affected_proposal_ids && invalidation.affected_proposal_ids.length > 0)),
  );

  return (
    <section className="card bpl-section" data-testid="v15-audit-metrics-panel" style={{ marginBottom: 16 }}>
      <div className="bpl-head-row" style={{ gap: 10, flexWrap: 'wrap', marginBottom: 10 }}>
        <div>
          <div className="bpl-kicker">
            <Layers size={13} />{' '}
            {isEn
              ? `${APP_NAME_VERSION} · Stratified Equation/Word Drilldown, Version Binding & Atomic Rollback`
              : `${APP_NAME_VERSION} · 主文/文献/附录分层核计、版本绑定与一键全树回退`}
          </div>
          {binding && (
            <div className="muted-note" style={{ fontSize: 11.5, marginTop: 4 }} data-testid="v15-version-binding">
              {isEn ? 'Source SHA:' : '源码指纹：'} <code>{binding.manuscript_sha256.slice(0, 12)}</code> ·{' '}
              {isEn ? 'Corpus:' : '语料版本：'} <code>{binding.corpus_version}</code> ·{' '}
              {isEn ? 'Algo:' : '算法：'} <code>{binding.algorithm_version}</code>
              {typeof signoffsTop === 'number' && (
                <>
                  {' · '}
                  {isEn ? 'Verified Sign-offs:' : '已落盘签核：'} <strong data-testid="v15-signoffs-top">{signoffsTop}</strong>
                </>
              )}
            </div>
          )}
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          {onRefreshMetrics && (
            <button type="button" className="btn btn-sm" onClick={onRefreshMetrics} disabled={loading}>
              <RefreshCw size={12} /> {loading ? (isEn ? 'Measuring…' : '核计中…') : isEn ? 'Refresh Metrics' : '刷新分层核计'}
            </button>
          )}
          {onRollbackAll && (
            <button
              type="button"
              className="btn btn-sm"
              data-testid="v15-full-rollback-btn"
              disabled={rollingBack}
              onClick={onRollbackAll}
              title={
                isEn
                  ? 'Atomically restore original .tex, binary figures, figure scripts, .bib, and layout state'
                  : '一键原子回退原始 .tex、二进制配图、绘图脚本、.bib 与版面状态'
              }
            >
              <RotateCcw size={12} />{' '}
              {rollingBack
                ? isEn
                  ? 'Rolling back…'
                  : '回退中…'
                : isEn
                  ? 'Preview full rollback and file hashes'
                  : '预览全量回退与文件哈希'}
            </button>
          )}
        </div>
      </div>

      {hasInvalidation && invalidation && (
        <div
          data-testid="v15-invalidation-banner"
          style={{
            border: '1px solid var(--amber)',
            background: 'rgba(180, 83, 9, 0.08)',
            borderRadius: 8,
            padding: '8px 12px',
            marginBottom: 12,
            fontSize: 12,
          }}
        >
          <strong>
            <AlertTriangle size={13} style={{ verticalAlign: 'middle' }} />{' '}
            {isEn ? 'Scoped Invalidation Active (Unaffected Sections Remain Workable)' : '局部失效已触发（未受影响章节可继续审阅）'}
          </strong>
          {invalidation.reason && <div style={{ marginTop: 3 }}>{invalidation.reason}</div>}
          <div style={{ marginTop: 4, opacity: 0.9 }}>
            {invalidation.changed_files && invalidation.changed_files.length > 0 && (
              <span>
                {isEn ? 'Changed files:' : '变更文件：'} <code>{invalidation.changed_files.join(', ')}</code> ·{' '}
              </span>
            )}
            {invalidation.invalidated_signoff_ids && invalidation.invalidated_signoff_ids.length > 0 && (
              <span>
                {isEn ? 'Revoked sign-offs:' : '已撤销受波及签核：'}{' '}
                <code>{invalidation.invalidated_signoff_ids.length}</code>
              </span>
            )}
          </div>
        </div>
      )}

      {rev && (
        <>
          <div className="table-scroll-x" style={{ marginBottom: 10 }}>
            <table className="data-table" style={{ fontSize: 12 }}>
              <thead>
                <tr>
                  <th>{isEn ? 'Region' : '文档分区'}</th>
                  <th>{isEn ? 'Prose Words (Orig → Rev)' : '正文词数（原 → 改）'}</th>
                  <th>{isEn ? 'Display Envs' : '展示公式环境'}</th>
                  <th>{isEn ? 'Eq Lines' : '公式行'}</th>
                  <th>{isEn ? 'Numbered Eqs' : '编号公式'}</th>
                  <th>{isEn ? 'Inline Math' : '行内公式'}</th>
                  <th>{isEn ? 'Sections' : '章节数'}</th>
                </tr>
              </thead>
              <tbody>
                {(['main_body', 'references', 'appendix'] as const).map((regionKey) => {
                  const o = orig?.regions?.[regionKey];
                  const r = rev.regions?.[regionKey];
                  if (!r) return null;
                  const label =
                    regionKey === 'main_body'
                      ? isEn
                        ? 'Main Body'
                        : '正文 (Main)'
                      : regionKey === 'references'
                        ? isEn
                          ? 'References'
                          : '参考文献'
                        : isEn
                          ? 'Appendix'
                          : '附录';
                  return (
                    <tr key={regionKey} data-testid={`v15-region-row-${regionKey}`}>
                      <td><strong>{label}</strong></td>
                      <td>{o ? `${o.prose_words} → ${r.prose_words}` : r.prose_words}</td>
                      <td>{o ? `${o.display_environments} → ${r.display_environments}` : r.display_environments}</td>
                      <td>{o ? `${o.equation_lines} → ${r.equation_lines}` : r.equation_lines}</td>
                      <td>{o ? `${o.numbered_equations} → ${r.numbered_equations}` : r.numbered_equations}</td>
                      <td>{o ? `${o.inline_math} → ${r.inline_math}` : r.inline_math}</td>
                      <td>{o ? `${o.sections} → ${r.sections}` : r.sections}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {rev.page_binding && (
            <div
              data-testid="v15-page-binding"
              style={{
                fontSize: 11.5,
                marginBottom: 8,
                color: rev.page_binding.status === 'VERIFIED' ? 'var(--emerald)' : 'var(--amber)',
              }}
            >
              <ShieldCheck size={12} style={{ verticalAlign: 'middle' }} />{' '}
              {isEn ? 'PDF Page Binding:' : 'PDF 页码绑定：'}{' '}
              <strong>{rev.page_binding.status}</strong>
              {` (${rev.page_binding.resolved}/${rev.page_binding.resolved + rev.page_binding.unresolved})`}
              {rev.page_binding.pdf_sha256 ? ` · pdf ${rev.page_binding.pdf_sha256.slice(0, 10)}` : ''}
              {rev.page_binding.reason ? ` · ${rev.page_binding.reason}` : ''}
            </div>
          )}

          {rev.uncertainties && rev.uncertainties.length > 0 && (
            <div style={{ fontSize: 11.5, color: 'var(--amber)', marginBottom: 8 }}>
              <AlertTriangle size={12} style={{ verticalAlign: 'middle' }} />{' '}
              {isEn ? 'Parser uncertainty / REVIEW_REQUIRED:' : '解析不确定项（需人工复核）：'}{' '}
              {rev.uncertainties.length}
            </div>
          )}

          {drilldown.length > 0 && (
            <div style={{ borderTop: '1px solid var(--border)', paddingTop: 8 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6, flexWrap: 'wrap', gap: 6 }}>
                <span style={{ fontWeight: 600, fontSize: 12 }}>
                  <FileSearch size={12} style={{ verticalAlign: 'middle' }} />{' '}
                  {isEn ? `Source & Page Drilldown (${drilldown.length})` : `公式与结构原页下钻 (${drilldown.length})`}
                </span>
                <div style={{ display: 'flex', gap: 4 }}>
                  {(['all', 'main_body', 'appendix'] as const).map((rk) => (
                    <button
                      key={rk}
                      type="button"
                      className={`btn btn-sm ${drillFilter === rk ? 'btn-primary' : ''}`}
                      onClick={() => setDrillFilter(rk)}
                    >
                      {rk}
                    </button>
                  ))}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', maxHeight: 110, overflowY: 'auto' }}>
                {drilldown.slice(0, 24).map((d, i) => (
                  <button
                    key={`${d.file}-${d.line}-${i}`}
                    type="button"
                    className="btn btn-sm"
                    style={{ fontSize: 11 }}
                    onClick={() => d.page && onJumpPage?.(d.page)}
                    title={d.excerpt || `${d.file}:${d.line}`}
                  >
                    {d.kind} · {d.file}:{d.line}
                    {d.page ? ` (p.${d.page})` : ''}
                  </button>
                ))}
              </div>
            </div>
          )}
        </>
      )}

      {!rev && !loading && (
        <div className="muted-note" style={{ fontSize: 12 }}>
          <ShieldCheck size={12} style={{ verticalAlign: 'middle' }} />{' '}
          {isEn
            ? 'Click "Refresh Metrics" to inspect main-body vs appendix counts with exact file/line/page drilldown.'
            : '点击「刷新分层核计」即可查看主文、参考文献与附录的精确公式与词数下钻。'}
        </div>
      )}
    </section>
  );
};
