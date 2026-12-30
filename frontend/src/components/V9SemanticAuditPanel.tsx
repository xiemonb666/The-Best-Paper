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
import type { V9AuditResponse } from '../types';

const TRACK_OPTIONS: Array<{ id: string; en: string; zh: string }> = [
  { id: 'theory', en: 'Theory (n=30)', zh: '理论基础 (30篇)' },
  { id: 'architecture_mechanism', en: 'Arch & Mech (n=30)', zh: '架构机制 (30篇)' },
  { id: 'generative_vision', en: 'Gen & Vision (n=24)', zh: '生成视觉 (24篇)' },
  { id: 'llm_rl_empirical', en: 'LLM & RL (n=30)', zh: '大模型/RL (30篇)' },
  { id: 'nature_science_ai4s', en: 'Nature / AI4S (n=20)', zh: 'Nature / AI4S (20篇)' },
];

interface Props {
  projectId: string;
  initialTrack?: string;
}

export const V9SemanticAuditPanel: React.FC<Props> = ({
  projectId,
  initialTrack = 'theory',
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [track, setTrack] = useState<string>(
    TRACK_OPTIONS.some((t) => t.id === initialTrack) ? initialTrack : 'theory',
  );
  const [mode, setMode] = useState<'preview' | 'accepted'>('preview');
  const [data, setData] = useState<V9AuditResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = async (trk: string, md: 'preview' | 'accepted') => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.getV9Audit(projectId, trk, md);
      setData(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load(track, mode);
  }, [projectId, track, mode]);

  const b0 = data?.baseline_before;
  const b1 = data?.baseline_after;
  const f0 = data?.semantic_flow_before;
  const f1 = data?.semantic_flow_after;

  return (
    <div className="bpl-root" style={{ marginBottom: 14 }}>
      <section className="card bpl-section">
        <div className="bpl-head-row" style={{ gap: 10 }}>
          <div>
            <div className="bpl-kicker">
              <Layers size={13} />{' '}
              {isEn
                ? 'Paper Studio v9.0 · 179-Paper 3-Layer Semantic Flow, Baseline Deliverability & Subtraction Audit'
                : 'Paper Studio v9.0 · 179 篇三层语义流、整稿交付硬错与全稿减法审计'}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? 'Proposition-Level Deliverability, Semantic Escalation & Clean Symbol Forensics'
                : '整稿基线交付门控 · 分布语义流 · 标点分层与减法体检'}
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
              onClick={() => void load(track, mode)}
            >
              <RefreshCw size={12} /> {isEn ? 'Refresh' : '刷新'}
            </button>
          </div>
        </div>

        {error && (
          <div className="bpl-empty-note" style={{ color: 'var(--crimson)', marginTop: 10 }}>
            {error}
          </div>
        )}

        {data && b0 && b1 && f0 && f1 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 12 }}>
            {/* Top summary strip */}
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
                gap: 10,
              }}
            >
              <div className="bpl-move-card" style={{ borderColor: b1.deliverable_clean ? 'var(--emerald)' : 'var(--crimson)' }}>
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Layer 0 · Whole-Paper Deliverability' : 'Layer 0 · 整稿硬错交付状态'}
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
                    ? `Tabular-only figs: ${b0.tabular_only_figure_count} → ${b1.tabular_only_figure_count} · Appendix tags: ${b0.appendix_tag_unique_main} → ${b1.appendix_tag_unique_main}`
                    : `纯文字假图: ${b0.tabular_only_figure_count} → ${b1.tabular_only_figure_count} · 附录标签: ${b0.appendix_tag_unique_main} → ${b1.appendix_tag_unique_main}`}
                </div>
              </div>

              <div className="bpl-move-card">
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Layer 2 · Q1→Q4 Primitive Persistence' : 'Layer 2 · 首尾核心原语贯穿率'}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4 }}>
                  <strong className="bpl-mono" style={{ fontSize: 17 }}>
                    {f0.flow.q1_to_q4_primitive_persistence_pct.toFixed(1)}% →{' '}
                    {f1.flow.q1_to_q4_primitive_persistence_pct.toFixed(1)}%
                  </strong>
                </div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  {isEn
                    ? '134-Classic 5-track invariant: 32.4% (Controls: 27.7%)'
                    : '134 篇经典跨赛道不变中位: 32.4%（对照: 27.7%）'}
                </div>
              </div>

              <div className="bpl-move-card">
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Layer 2 · Semantic Escalation Ratio' : 'Layer 2 · 语义阶梯递进比'}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 6, marginTop: 4 }}>
                  <strong className="bpl-mono" style={{ fontSize: 17 }}>
                    {f0.flow.escalation_ratio.toFixed(2)} → {f1.flow.escalation_ratio.toFixed(2)}
                  </strong>
                </div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                  {isEn
                    ? '134-Classic median: 1.44 (Controls: 1.37; higher = less distant repetition)'
                    : '134 篇经典中位: 1.44（对照: 1.37，越高越不跨节原地重复）'}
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
                    ? `Eval adverbs: ${f1.symbols.eval_adverbs_1k}/1k · Init However: ${f1.symbols.sent_init_however_1k}/1k · Comma-free: ${f1.symbols.comma_free_sent_pct}%`
                    : `评价副词: ${f1.symbols.eval_adverbs_1k}/1k · 句首However: ${f1.symbols.sent_init_however_1k}/1k · 无逗号句: ${f1.symbols.comma_free_sent_pct}%`}
                </div>
              </div>
            </div>

            {/* Baseline defects & Subtraction findings side-by-side */}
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
                    {isEn ? 'Zero inherited baseline blockers or fake tabular figures.' : '整稿无断链图号、无纯文字假图、无附录断崖。'}
                  </div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 16, display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12.5 }}>
                    {b1.defects.map((d) => (
                      <li key={d.defect_id}>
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
                    ? `Layer 5 · Subtraction & Voice Findings (${f1.subtraction_findings.length})`
                    : `Layer 5 · 全稿减法、冗余与声线体检 (${f1.subtraction_findings.length})`}
                </div>
                {f1.subtraction_findings.length === 0 ? (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--emerald)' }}>
                    <CheckCircle2 size={14} />
                    {isEn
                      ? 'Clean subtraction discipline: no bloat, evaluative-adverb inflation, or title-duplicate questions.'
                      : '全稿减法与克制声线全部通过：无膨胀、无评价副词堆砌、无标题重复设问。'}
                  </div>
                ) : (
                  <ul style={{ margin: 0, paddingLeft: 16, display: 'flex', flexDirection: 'column', gap: 6, fontSize: 12.5 }}>
                    {f1.subtraction_findings.map((sf, idx) => (
                      <li key={`${sf.code}-${idx}`}>
                        <span className="pill pill-warn" style={{ marginRight: 6 }}>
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
