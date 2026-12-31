import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Layers,
  RefreshCw,
  Scissors,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';
import { api } from '../api';
import { useI18n } from '../i18n';
import { APP_NAME_VERSION } from '../version';
import type { V9AuditResponse } from '../types';

const TRACK_OPTIONS: Array<{ id: string; en: string; zh: string }> = [
  { id: 'theory', en: 'Theory (n=30)', zh: '理论基础 (30篇)' },
  { id: 'architecture_mechanism', en: 'Arch & Mech (n=30)', zh: '架构机制 (30篇)' },
  { id: 'generative_vision', en: 'Gen & Vision (n=24)', zh: '生成视觉 (24篇)' },
  { id: 'llm_rl_empirical', en: 'LLM & RL (n=30)', zh: '大模型/RL (30篇)' },
  { id: 'nature_science_ai4s', en: 'Nature / AI4S (n=20)', zh: 'Nature / AI4S (20篇)' },
];

function normalizeInitialTrack(raw?: string): string {
  const s = (raw || '').toLowerCase().trim();
  if (TRACK_OPTIONS.some((t) => t.id === s)) return s;
  if (s.includes('arch') || s.includes('mech') || s.includes('system')) return 'architecture_mechanism';
  if (s.includes('gen') || s.includes('vis') || s.includes('cv') || s.includes('diffus')) return 'generative_vision';
  if (s.includes('llm') || s.includes('rl') || s.includes('emp') || s.includes('nlp')) return 'llm_rl_empirical';
  if (s.includes('nature') || s.includes('sci') || s.includes('bio') || s.includes('ai4s')) return 'nature_science_ai4s';
  return 'theory';
}

interface Props {
  projectId: string;
  projectVersion?: number;
  initialTrack?: string;
}

export const V9SemanticAuditPanel: React.FC<Props> = ({
  projectId,
  projectVersion = 0,
  initialTrack = 'theory',
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [track, setTrack] = useState<string>(() => normalizeInitialTrack(initialTrack));
  const [mode, setMode] = useState<'preview' | 'accepted'>('preview');
  const [data, setData] = useState<V9AuditResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [refreshTick, setRefreshTick] = useState(0);

  useEffect(() => {
    setTrack(normalizeInitialTrack(initialTrack));
  }, [initialTrack, projectId]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getV9Audit(projectId, track, mode, controller.signal)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((e) => {
        if (!active || (e instanceof DOMException && e.name === 'AbortError')) return;
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [projectId, projectVersion, track, mode, refreshTick]);

  const b0 = data?.baseline_before;
  const b1 = data?.baseline_after;
  const f0 = data?.semantic_flow_before;
  const f1 = data?.semantic_flow_after;
  const isInvalidDecoy = f1?.validity_status === 'low_entropy_repetition';

  return (
    <div className="bpl-root" style={{ marginBottom: 14 }}>
      <section className="card bpl-section">
        <div className="bpl-head-row" style={{ gap: 10 }}>
          <div>
            <div className="bpl-kicker">
              <Layers size={13} />{' '}
              {isEn
                ? `${APP_NAME_VERSION} · Whole-Manuscript Deliverability & Exploratory Lexical Diagnostics`
                : `${APP_NAME_VERSION} · 全多文件交付硬错检查与探索性词法/减法诊断`}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? 'Multi-File Baseline Deliverability & Anti-Gaming Exploratory Diagnostics'
                : '全多文件基线交付门控 · 反作弊探索性诊断（非主质量评分）'}
            </h2>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <select
              className="btn btn-sm"
              aria-label={isEn ? 'Research Track' : '研究赛道'}
              value={track}
              onChange={(e) => setTrack(e.target.value)}
            >
              {TRACK_OPTIONS.map((t) => (
                <option key={t.id} value={t.id}>
                  {isEn ? t.en : t.zh}
                </option>
              ))}
            </select>
            <div className="seg-control">
              <button
                type="button"
                className={mode === 'preview' ? 'active' : ''}
                onClick={() => setMode('preview')}
              >
                {isEn ? 'Preview' : '预览全改'}
              </button>
              <button
                type="button"
                className={mode === 'accepted' ? 'active' : ''}
                onClick={() => setMode('accepted')}
              >
                {isEn ? 'Accepted' : '已采纳'}
              </button>
            </div>
            <button
              type="button"
              className="btn btn-sm"
              disabled={loading}
              onClick={() => setRefreshTick((v) => v + 1)}
            >
              <RefreshCw size={12} /> {isEn ? 'Refresh' : '刷新'}
            </button>
          </div>
        </div>

        <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 6 }}>
          {isEn
            ? 'Epistemic disclosure: Layer 2/3 lexical & punctuation distributions below are exploratory diagnostics ONLY and earn zero direct credit in v10 candidate selection.'
            : '认识论说明：下方 Layer 2/3 词法与标点统计仅作探索性诊断探针，在 v10.0 候选举荐中权重为 0，绝不冒充认知理解质量。'}
        </div>

        {error && (
          <div className="bpl-empty-note" style={{ color: 'var(--crimson)', marginTop: 10 }}>
            {error}
          </div>
        )}

        {data?.materialization_error && (
          <div className="bpl-empty-note" style={{ color: 'var(--crimson)', marginTop: 10 }}>
            <ShieldAlert size={13} />{' '}
            {isEn
              ? `Materialization failed (NOT falling back to original): ${data.materialization_error}`
              : `改后手稿物化失败（已禁止静默回退原稿）：${data.materialization_error}`}
          </div>
        )}

        {isInvalidDecoy && (
          <div className="bpl-empty-note" style={{ color: 'var(--crimson)', marginTop: 10 }}>
            <AlertTriangle size={13} />{' '}
            {isEn
              ? 'Anti-Goodhart alert: severe low-entropy repetition detected. Lexical flow diagnostics invalidated.'
              : '反作弊告警：检测到严重低熵重复文本，词法流指标已作废。'}
          </div>
        )}

        {data && b0 && b1 && f0 && f1 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 12 }}>
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
                gap: 10,
              }}
            >
              <div className="bpl-move-card" style={{ borderColor: b1.deliverable_clean ? 'var(--emerald)' : 'var(--crimson)' }}>
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Layer 0 · Whole-Paper Deliverability' : 'Layer 0 · 全多文件硬错交付状态'}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, fontWeight: 600 }}>
                  {b1.deliverable_clean ? (
                    <>
                      <ShieldCheck size={15} style={{ color: 'var(--emerald)' }} />
                      <span>{isEn ? 'Clean Deliverable' : '无阻断硬错'}</span>
                    </>
                  ) : (
                    <>
                      <ShieldAlert size={15} style={{ color: 'var(--crimson)' }} />
                      <span>
                        {isEn
                          ? `${b1.blocking_count} BLOCK · ${b1.warning_count} WARN`
                          : `${b1.blocking_count} 项阻断 · ${b1.warning_count} 项警告`}
                      </span>
                    </>
                  )}
                </div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  {isEn
                    ? `Coverage: ${b1.coverage_status ?? 'complete'} · Tabular figs: ${b0.tabular_only_figure_count} → ${b1.tabular_only_figure_count} · Missing assets: ${b1.missing_graphic_assets?.length ?? 0}`
                    : `覆盖: ${b1.coverage_status ?? 'complete'} · 假图: ${b0.tabular_only_figure_count} → ${b1.tabular_only_figure_count} · 缺图文件: ${b1.missing_graphic_assets?.length ?? 0}`}
                </div>
              </div>

              <div className="bpl-move-card">
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Exploratory · Q1→Q4 Lexical Overlap' : '探索诊断 · 首尾词法重合率'}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4 }}>
                  <strong className="bpl-mono" style={{ fontSize: 17 }}>
                    {f0.flow.q1_to_q4_primitive_persistence_pct.toFixed(1)}% →{' '}
                    {f1.flow.q1_to_q4_primitive_persistence_pct.toFixed(1)}%
                  </strong>
                </div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  {isEn
                    ? 'Diagnostic ref: 32.4% classics vs 27.7% controls (verify semantic identity!)'
                    : '参考中位: 经典 32.4% / 对照 27.7%（须以语义推演连续性为准）'}
                </div>
              </div>

              <div className="bpl-move-card">
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Exploratory · Escalation Ratio' : '探索诊断 · 局部/远距递进比'}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4 }}>
                  <strong className="bpl-mono" style={{ fontSize: 17 }}>
                    {f0.flow.escalation_ratio.toFixed(2)} → {f1.flow.escalation_ratio.toFixed(2)}
                  </strong>
                </div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  {isEn
                    ? `Validity: ${f1.validity_status ?? 'valid'} · Distant pairs: ${f1.flow.distant_pair_count ?? 0}`
                    : `有效性: ${f1.validity_status ?? 'valid'} · 远距段对: ${f1.flow.distant_pair_count ?? 0}`}
                </div>
              </div>

              <div className="bpl-move-card">
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Layer 5 · Subtraction & Voice Delta' : 'Layer 5 · 全稿减法与克制声线'}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4 }}>
                  <strong className="bpl-mono" style={{ fontSize: 17 }}>
                    {f1.net_word_delta_pct !== null
                      ? `${f1.net_word_delta_pct > 0 ? '+' : ''}${f1.net_word_delta_pct.toFixed(1)}%`
                      : '—'}
                  </strong>
                  <span className="bpl-muted" style={{ fontSize: 12 }}>
                    ({f0.flow.word_count} → {f1.flow.word_count}w)
                  </span>
                </div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  {isEn
                    ? `Eval adverbs: ${f1.symbols.eval_adverbs_1k}/1k · Pivot openers: ${f1.symbols.sent_init_pivot_family_1k ?? f1.symbols.sent_init_however_1k}/1k · Comma-free: ${f1.symbols.comma_free_sent_pct}%`
                    : `评价副词: ${f1.symbols.eval_adverbs_1k}/1k · 句首转折族: ${f1.symbols.sent_init_pivot_family_1k ?? f1.symbols.sent_init_however_1k}/1k · 无逗号句: ${f1.symbols.comma_free_sent_pct}%`}
                </div>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 12 }}>
              <div className="bpl-move-card">
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, marginBottom: 8 }}>
                  <Activity size={14} />
                  {isEn
                    ? `Layer 0 · Active Baseline Defects (${b1.defects.length})`
                    : `Layer 0 · 当前整稿硬错与结构缺口 (${b1.defects.length})`}
                </div>
                {b1.defects.length === 0 ? (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--emerald)' }}>
                    <CheckCircle2 size={14} />
                    {isEn
                      ? 'Zero inherited baseline blockers, missing assets, or fake tabular figures.'
                      : '全多文件无断链图号、无缺图附件、无纯文字假图、无附录断崖。'}
                  </div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 16, display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12.5 }}>
                    {b1.defects.map((d) => (
                      <li key={d.stable_key || d.defect_id}>
                        <span className={`pill ${d.severity === 'BLOCK' ? 'pill-red' : 'pill-warn'}`} style={{ marginRight: 6 }}>
                          {d.severity}
                        </span>
                        <strong>{d.title}</strong>
                        <div className="bpl-muted" style={{ marginTop: 2 }}>{d.detail}</div>
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div className="bpl-move-card">
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, marginBottom: 8 }}>
                  <Scissors size={14} />
                  {isEn
                    ? `Layer 5 · Subtraction & Anti-Gaming Findings (${f1.subtraction_findings.length})`
                    : `Layer 5 · 减法、冗余与反作弊诊断 (${f1.subtraction_findings.length})`}
                </div>
                {f1.subtraction_findings.length === 0 ? (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--emerald)' }}>
                    <CheckCircle2 size={14} />
                    {isEn
                      ? 'No expansion bloat, evaluative-adverb inflation, or anti-gaming flags.'
                      : '无膨胀、无评价副词堆砌、无反作弊告警。'}
                  </div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 16, display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12.5 }}>
                    {f1.subtraction_findings.map((sf, idx) => (
                      <li key={`${sf.code}-${idx}`}>
                        <span className={`pill ${sf.severity === 'BLOCK' ? 'pill-red' : 'pill-warn'}`} style={{ marginRight: 6 }}>
                          <AlertTriangle size={10} /> {sf.code}
                        </span>
                        <span>{sf.message}</span>
                        {sf.excerpt && (
                          <div className="bpl-mono bpl-muted" style={{ fontSize: 11.5, marginTop: 2 }}>
                            {sf.excerpt}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
