import React, { useMemo, useState } from 'react';
import { Check, Copy, Compass, Layers, Sparkles, TrendingUp, AlertTriangle, BookMarked } from 'lucide-react';
import { MathText } from './MathText';
import { copyTextToClipboard } from '../utils/agentPrompt';
import type { AnalysisArtifact, BestPaperAuditReport, BestPaperMetricComparison, CoherenceAuditReport } from '../types';

interface Props {
  audit: BestPaperAuditReport;
  coherence?: CoherenceAuditReport | null;
  analysis: AnalysisArtifact | null;
  projectName: string;
  onCopyStandardPrompt?: () => Promise<void>;
}

const SLOT_COLORS: Record<string, string> = {
  context_setup: '#64748b',
  curiosity_tension: '#be123c',
  core_idea_mechanism: '#1d4ed8',
  contributions_results: '#047857',
  roadmap_org: '#94a3b8',
  inline_related_work: '#b45309',
};

const MOVE_TYPE_LABELS: Record<string, string> = {
  add_figure: '增补配图',
  move_figure: '前移首图',
  resize_figure: '调整图幅/尺度',
  caption_upgrade: '升级自包含图注',
  intro_rebudget: '重构引言字数分配',
  add_table_or_example: '增补对照表/实例',
};

/** Clean Swiss IQR horizontal range bar showing Best-Paper [P25..P75] band + median tick + user's exact dot. */
const BenchmarkRangeBar: React.FC<{ item: BestPaperMetricComparison }> = ({ item }) => {
  if (item.target_q25 === null || item.target_q75 === null || item.target_median === null) {
    return <span className="bpl-muted">—</span>;
  }
  const vals = [
    item.target_q10 ?? item.target_q25,
    item.target_q25,
    item.target_median,
    item.target_q75,
    item.target_q90 ?? item.target_q75,
    ...(item.user_value !== null ? [item.user_value] : []),
  ];
  const lo = Math.min(0, ...vals);
  const hi = Math.max(...vals, 1);
  const span = Math.max(1e-6, hi - lo);
  const pct = (v: number) => Math.max(1, Math.min(99, ((v - lo) / span) * 100));

  const q25p = pct(item.target_q25);
  const q75p = pct(item.target_q75);
  const medp = pct(item.target_median);
  const up = item.user_value !== null ? pct(item.user_value) : null;

  const dotCls =
    item.status === 'in_band'
      ? 'bpl-dot-ok'
      : item.status === 'above_band'
      ? 'bpl-dot-warn'
      : item.status === 'below_band'
      ? 'bpl-dot-red'
      : 'bpl-dot-muted';

  return (
    <div className="bpl-range-wrap" title={`佳作区间 [${item.target_q25}, ${item.target_q75}]${item.unit} · 中位 ${item.target_median}${item.unit}`}>
      <div className="bpl-range-track">
        <div
          className="bpl-range-band"
          style={{ left: `${q25p}%`, width: `${Math.max(3, q75p - q25p)}%` }}
        />
        <div className="bpl-range-median" style={{ left: `${medp}%` }} />
        {up !== null && <div className={`bpl-range-dot ${dotCls}`} style={{ left: `${up}%` }} />}
      </div>
    </div>
  );
};

const fmtNum = (v: number | null | undefined, digits = 2): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return Number.isInteger(v) ? String(v) : Number(v.toFixed(digits)).toString();
};

/** Clean 5-Act Curiosity Tension SVG plotting User Draft vs Real Best-Paper Target Band. */
const CuriosityActChart: React.FC<{ acts: BestPaperAuditReport['act_tension_comparison'] }> = ({ acts }) => {
  if (!acts || acts.length === 0) return null;
  const W = 640;
  const H = 192;
  const padL = 42;
  const padR = 52;
  const padT = 22;
  const padB = 34;
  const innerW = W - padL - padR;
  const innerH = H - padT - padB;

  const allY = [
    ...acts.map((a) => a.tension_per_1k),
    ...acts.map((a) => a.revised_tension_per_1k ?? 0),
    ...acts.map((a) => a.target_q75 ?? 0),
    ...acts.map((a) => a.target_median_tension_per_1k ?? 0),
  ];
  const maxY = Math.max(5, Math.ceil(Math.max(...allY, 4) * 1.25));
  const xOf = (i: number) => padL + (acts.length > 1 ? (i / (acts.length - 1)) * innerW : innerW / 2);
  const yOf = (v: number) => padT + innerH - (Math.max(0, v) / maxY) * innerH;

  const hasTarget = acts.some((a) => a.target_q25 !== null && a.target_q75 !== null);
  const hasRevised = acts.some((a) => a.revised_tension_per_1k !== null && a.revised_tension_per_1k !== undefined);
  const bandPts = hasTarget
    ? [
        ...acts.map((a, i) => `${xOf(i).toFixed(1)},${yOf(a.target_q75 ?? a.target_median_tension_per_1k ?? 0).toFixed(1)}`),
        ...[...acts]
          .reverse()
          .map((a, ri) => {
            const idx = acts.length - 1 - ri;
            return `${xOf(idx).toFixed(1)},${yOf(a.target_q25 ?? a.target_median_tension_per_1k ?? 0).toFixed(1)}`;
          }),
      ].join(' ')
    : '';

  const medLine = hasTarget
    ? acts
        .map((a, i) => `${i === 0 ? 'M' : 'L'} ${xOf(i).toFixed(1)} ${yOf(a.target_median_tension_per_1k ?? 0).toFixed(1)}`)
        .join(' ')
    : '';

  const userLine = acts
    .map((a, i) => `${i === 0 ? 'M' : 'L'} ${xOf(i).toFixed(1)} ${yOf(a.tension_per_1k).toFixed(1)}`)
    .join(' ');

  const revisedLine = hasRevised
    ? acts
        .map((a, i) => `${i === 0 ? 'M' : 'L'} ${xOf(i).toFixed(1)} ${yOf(a.revised_tension_per_1k ?? a.tension_per_1k).toFixed(1)}`)
        .join(' ')
    : '';

  const shortLabels = ['1 · 开篇悬念', '2 · 抽象锚定', '3 · 核心机制', '4 · 证明检验', '5 · 边界收束'];

  return (
    <div className="bpl-svg-wrap">
      <svg viewBox={`0 0 ${W} ${H}`} className="bpl-act-svg" role="img" aria-label="全文五幕好奇心牵引力曲线">
        {[0, Math.round(maxY / 2), maxY].map((tick) => (
          <g key={tick}>
            <line x1={padL} x2={W - padR} y1={yOf(tick)} y2={yOf(tick)} stroke="#e4e4e7" strokeWidth="1" />
            <text x={padL - 6} y={yOf(tick) + 3.5} textAnchor="end" fontSize="10" fill="#71717a" fontFamily="monospace">
              {tick}
            </text>
          </g>
        ))}

        {bandPts && <polygon points={bandPts} fill="rgba(4, 120, 87, 0.11)" />}
        {medLine && <path d={medLine} fill="none" stroke="#047857" strokeWidth="1.4" strokeDasharray="4 3" />}
        <path
          d={userLine}
          fill="none"
          stroke={hasRevised ? '#94a3b8' : '#18181b'}
          strokeWidth={hasRevised ? '1.6' : '2.2'}
          strokeDasharray={hasRevised ? '3 3' : undefined}
        />
        {revisedLine && <path d={revisedLine} fill="none" stroke="#18181b" strokeWidth="2.3" />}

        {acts.map((a, i) => {
          const activeVal = hasRevised ? (a.revised_tension_per_1k ?? a.tension_per_1k) : a.tension_per_1k;
          return (
            <g key={a.act}>
              {hasRevised && (
                <circle cx={xOf(i)} cy={yOf(a.tension_per_1k)} r={2.8} fill="#94a3b8" />
              )}
              <circle
                cx={xOf(i)}
                cy={yOf(activeVal)}
                r={a.is_dropoff_risk ? 5.2 : 4}
                fill={a.is_dropoff_risk ? '#be123c' : '#18181b'}
                stroke="#ffffff"
                strokeWidth="1.5"
              />
              <text
                x={xOf(i)}
                y={yOf(activeVal) - 9}
                textAnchor="middle"
                fontSize="10"
                fontWeight="600"
                fill={a.is_dropoff_risk ? '#be123c' : '#18181b'}
                fontFamily="monospace"
              >
                {activeVal}
              </text>
              <text x={xOf(i)} y={H - 12} textAnchor="middle" fontSize="10.5" fill="#52525b">
                {shortLabels[i] ?? `Act ${a.act}`}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="bpl-svg-legend">
        <span><i className="bpl-sw-user" /> {hasRevised ? '优化后成稿（灰虚线 = 原稿；红点 = 仍需关注）' : '当前稿件（红点 = 流失风险段）'}</span>
        <span><i className="bpl-sw-target" /> 同类型 Best Paper 中位数与 P25–P75 核心带</span>
      </div>
    </div>
  );
};

export const BestPaperCuriosityLab: React.FC<Props> = ({ audit, coherence, analysis, projectName, onCopyStandardPrompt }) => {
  const [catFilter, setCatFilter] = useState<'all' | 'intro' | 'curiosity' | 'visual' | 'rhythm'>('all');
  const [sentFilter, setSentFilter] = useState<'all' | 'abstract' | 'introduction' | 'drag' | 'pull' | 'ai'>('introduction');
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedLawId, setExpandedLawId] = useState<string | null>(audit.core_laws?.[0]?.id ?? null);

  const filteredMetrics = useMemo(
    () =>
      catFilter === 'all'
        ? audit.metric_comparisons
        : audit.metric_comparisons.filter((m) => m.category === catFilter),
    [audit.metric_comparisons, catFilter],
  );

  const aiSentenceReviews = analysis?.narrative.sentence_pull_reviews ?? [];
  const aiCuriosityBridges = analysis?.narrative.curiosity_pull_blueprint ?? [];
  const aiDropoffs = analysis?.narrative.dropoff_danger_zones ?? [];
  const aiLayoutMoves = analysis?.narrative.layout_and_visual_moves ?? [];

  const filteredSentences = useMemo(() => {
    const all = audit.sentence_xray?.sentences ?? [];
    if (sentFilter === 'abstract') return all.filter((s) => s.section_bucket === 'abstract');
    if (sentFilter === 'introduction') return all.filter((s) => s.section_bucket === 'introduction');
    if (sentFilter === 'drag') return all.filter((s) => s.pull_score < 0);
    if (sentFilter === 'pull') return all.filter((s) => s.pull_score > 0);
    return all;
  }, [audit.sentence_xray, sentFilter]);

  async function copyPrompt(key: string, text: string) {
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedId(key);
      window.setTimeout(() => setCopiedId((cur) => (cur === key ? null : cur)), 2000);
    }
  }

  return (
    <div className="bpl-root">
      {/* ===================================================================== */}
      {/* 1. WHOLE-PAPER CURIOSITY PULL-THROUGH ARCHITECTURE (#1 USER PRIORITY) */}
      {/* ===================================================================== */}
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <Sparkles size={13} /> 最高优先级 · 全文好奇心悬念与阅读牵引力架构
            </div>
            <h2 className="bpl-title">全文是否“推着读者往下读”？五幕张力曲线与逐节钩子链</h2>
          </div>
          {onCopyStandardPrompt && (
            <button
              className="btn btn-sm"
              onClick={async () => {
                await onCopyStandardPrompt();
                setCopiedId('std_const');
                window.setTimeout(() => setCopiedId((c) => (c === 'std_const' ? null : c)), 2000);
              }}
            >
              {copiedId === 'std_const' ? <Check size={13} /> : <Copy size={13} />}
              {copiedId === 'std_const' ? '已复制可复用标准' : '复制 Best-Paper 写作宪法'}
            </button>
          )}
        </div>

        <div className="bpl-two-col">
          <div>
            <CuriosityActChart acts={audit.act_tension_comparison} />
            {(audit.dropoff_acts.length > 0 || aiDropoffs.length > 0) && (
              <div className="bpl-dropoff-box">
                <div className="bpl-dropoff-head">
                  <AlertTriangle size={13} /> 读者流失高危区预警（Drop-Off Radar）
                </div>
                <ul>
                  {audit.dropoff_acts.map((d) => (
                    <li key={`da-${d.act}`}>{d.rescue_hint_zh}</li>
                  ))}
                  {aiDropoffs.map((dz, i) => (
                    <li key={`aid-${i}`}>
                      <MathText text={dz} renderMath={true} />
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="bpl-bridges-panel">
            <div className="bpl-subhead">逐节好奇心钩子链（埋下悬念 → 揭晓瞬间 → 推向下一节的未解问题）</div>
            {aiCuriosityBridges.length > 0 ? (
              <div className="bpl-bridge-list">
                {aiCuriosityBridges.map((b, i) => (
                  <div key={i} className="bpl-bridge-card">
                    <div className="bpl-bridge-sec">{b.section_name}</div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-muted">现状</span>
                      <span><MathText text={b.current_pull_diagnosis} renderMath={true} /></span>
                    </div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-red">悬念</span>
                      <span><MathText text={b.curiosity_question_planted} renderMath={true} /></span>
                    </div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-ok">揭晓</span>
                      <span><MathText text={b.payoff_moment} renderMath={true} /></span>
                    </div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-blue">下节钩子</span>
                      <span><MathText text={b.cliffhanger_to_next} renderMath={true} /></span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="bpl-empty-note">
                <p>当前项目已运行本地五幕张力计算（左图）；使用最新 v6.0 引擎重新执行「分析」后，AI 将在此为每一节生成专属的「节首悬念 → 揭晓时刻 → 推向下一节钩子」完整牵引链。</p>
                {audit.act_tension_comparison.map((a) => (
                  <div key={a.act} className="bpl-mini-act-row">
                    <strong>{a.label_zh}</strong>
                    <span>
                      {a.words} 词 · 悬念密度 <b>{a.tension_per_1k}</b>/千词 · 显式问句 {a.question_count}
                      {a.sections.length > 0 ? ` · ${a.sections.join(' / ')}` : ''}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </section>

      {/* ===================================================================== */}
      {/* 1.5 WHOLE-MANUSCRIPT CONTEXTUAL COHERENCE AUDIT (全文上下文贯穿审验)  */}
      {/* ===================================================================== */}
      {coherence && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <Layers size={13} /> 阶段 5.5 合并全稿上下文连贯性审验 · 确保每处修改贯穿全文而非孤立修补
              </div>
              <h2 className="bpl-title">
                合并全稿上下文连贯性：{coherence.coherence_score_pct}/100
                <span
                  className={`pill ${
                    coherence.coherence_verdict === 'coherent'
                      ? 'pill-ok'
                      : coherence.coherence_verdict === 'minor_seams'
                      ? 'pill-warn'
                      : 'pill-red'
                  }`}
                  style={{ marginLeft: 8, verticalAlign: 'middle' }}
                >
                  {coherence.coherence_verdict === 'coherent'
                    ? '全文浑然连贯'
                    : coherence.coherence_verdict === 'minor_seams'
                    ? '少量接缝已定位'
                    : '存在跨节断层'}
                </span>
              </h2>
            </div>
            {typeof coherence.stitch_proposals_added === 'number' && coherence.stitch_proposals_added > 0 && (
              <span className="pill pill-purple">已自动缝合 +{coherence.stitch_proposals_added} 处跨节上下文接缝</span>
            )}
          </div>

          <p className="diag-body" style={{ marginBottom: 10 }}>
            {coherence.ai_summary_zh || coherence.summary_zh}
          </p>

          <div className="grid-4" style={{ marginBottom: 12 }}>
            <div className="metric-tile">
              <small>引言词数（改前 → 改后）</small>
              <strong>
                {String(coherence.before_vs_after_continuity.intro_words_before ?? '—')} →{' '}
                {String(coherence.before_vs_after_continuity.intro_words_after ?? '—')}
              </strong>
            </div>
            <div className="metric-tile">
              <small>防御套话（改前 → 改后）</small>
              <strong>
                {String(coherence.before_vs_after_continuity.hedges_before ?? 0)} →{' '}
                {String(coherence.before_vs_after_continuity.hedges_after ?? 0)}
              </strong>
            </div>
            <div className="metric-tile">
              <small>跨段重复对（改前 → 改后）</small>
              <strong>
                {String(coherence.before_vs_after_continuity.repetition_pairs_before ?? 0)} →{' '}
                {String(coherence.before_vs_after_continuity.repetition_pairs_after ?? 0)}
              </strong>
            </div>
            <div className="metric-tile">
              <small>跨节联动主线 / 显式依赖</small>
              <strong>
                {String(coherence.before_vs_after_continuity.multi_section_threads ?? 0)} 条 /{' '}
                {String(coherence.before_vs_after_continuity.dependency_edges_count ?? 0)} 边
              </strong>
            </div>
          </div>

          {coherence.ai_thread_audits && coherence.ai_thread_audits.length > 0 && (
            <div className="bpl-var-grid" style={{ marginBottom: 10 }}>
              {coherence.ai_thread_audits.map((ta, i) => (
                <div key={i} className="bpl-var-cell">
                  <small style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
                    <span>{ta.thread_name}</span>
                    <span className={`pill ${ta.status === 'continuous' ? 'pill-ok' : ta.status === 'minor_seam' ? 'pill-warn' : 'pill-red'}`}>
                      {ta.status === 'continuous' ? '全程贯穿' : ta.status === 'minor_seam' ? '已缝合微瑕' : '待补强'}
                    </span>
                  </small>
                  <div style={{ marginTop: 3 }}>{ta.diagnosis_zh}</div>
                  {ta.fix_applied_zh && (
                    <div style={{ marginTop: 3, color: '#047857' }}><b>贯穿动作：</b>{ta.fix_applied_zh}</div>
                  )}
                </div>
              ))}
            </div>
          )}

          {coherence.seams.length > 0 && (
            <div className="bpl-dropoff-box" style={{ background: 'var(--warn-bg)', borderColor: 'var(--warn-border)' }}>
              <div className="bpl-dropoff-head" style={{ color: '#92400e' }}>
                <AlertTriangle size={13} /> 合并全稿仍需留意的跨节接缝（{coherence.seams.length} 处）
              </div>
              <ul>
                {coherence.seams.map((sm, idx) => (
                  <li key={idx}>
                    <b>[{sm.section_title || sm.seam_type}]</b> {sm.description_zh}（建议：{sm.fix_hint_zh}）
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {/* ===================================================================== */}
      {/* 2. BEST-PAPER QUANTITATIVE BENCHMARK + INTRO 6-SLOT + VISUAL LAYOUT   */}
      {/* ===================================================================== */}
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <TrendingUp size={13} /> 预提炼可复用统计标准 · 基于 {audit.overall_sample_n || '50+'} 篇真实顶会 Best Paper 与经典原文 PDF 实测
            </div>
            <h2 className="bpl-title">
              当前稿件 vs「{audit.matched_group_label_zh}」佳作对标体检（同组实测 N = {audit.benchmark_sample_n}）
            </h2>
          </div>
          <div className="bpl-filter-pills">
            {([
              ['all', '全部指标'],
              ['intro', '引言字数'],
              ['curiosity', '好奇心牵引'],
              ['visual', '配图与版面'],
              ['rhythm', '逐句节奏'],
            ] as const).map(([k, lbl]) => (
              <button
                key={k}
                className={`filter-pill ${catFilter === k ? 'active' : ''}`}
                onClick={() => setCatFilter(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        {/* Intro 6-Slot Stacked Comparison Bar */}
        {audit.intro_slot_comparison.length > 0 && (
          <div className="bpl-slot-box">
            <div className="bpl-subhead">
              引言内部六槽位功能分布对照（当前引言 {String(audit.profile.metrics.intro_total_words ?? 0)} 词 · 占正文{' '}
              {String(audit.profile.metrics.intro_share_pct ?? 0)}%）
            </div>
            <div className="bpl-slot-bars">
              <div className="bpl-slot-bar-row">
                <span className="bpl-slot-row-lbl">原稿引言</span>
                <div className="bpl-stacked-bar">
                  {audit.intro_slot_comparison.map((s) =>
                    s.user_pct > 0 ? (
                      <div
                        key={`u-${s.slot}`}
                        style={{ width: `${s.user_pct}%`, background: SLOT_COLORS[s.slot] ?? '#94a3b8', opacity: 0.72 }}
                        title={`原稿 ${s.label_zh}: ${s.user_pct}% (${s.user_words} 词)`}
                      >
                        {s.user_pct >= 11 ? `${Math.round(s.user_pct)}%` : ''}
                      </div>
                    ) : null,
                  )}
                </div>
              </div>
              {audit.intro_slot_comparison.some((s) => s.revised_pct !== null && s.revised_pct !== undefined) && (
                <div className="bpl-slot-bar-row">
                  <span className="bpl-slot-row-lbl" style={{ color: '#047857' }}>优化后成稿</span>
                  <div className="bpl-stacked-bar">
                    {audit.intro_slot_comparison.map((s) =>
                      (s.revised_pct ?? 0) > 0 ? (
                        <div
                          key={`r-${s.slot}`}
                          style={{ width: `${s.revised_pct}%`, background: SLOT_COLORS[s.slot] ?? '#94a3b8' }}
                          title={`优化后 ${s.label_zh}: ${s.revised_pct}% (${s.revised_words ?? 0} 词)`}
                        >
                          {(s.revised_pct ?? 0) >= 11 ? `${Math.round(s.revised_pct ?? 0)}%` : ''}
                        </div>
                      ) : null,
                    )}
                  </div>
                </div>
              )}
              <div className="bpl-slot-bar-row">
                <span className="bpl-slot-row-lbl">Best Paper 标杆</span>
                <div className="bpl-stacked-bar">
                  {audit.intro_slot_comparison.map((s) =>
                    s.target_pct > 0 ? (
                      <div
                        key={`t-${s.slot}`}
                        style={{ width: `${s.target_pct}%`, background: SLOT_COLORS[s.slot] ?? '#94a3b8', opacity: 0.82 }}
                        title={`佳作 ${s.label_zh}: ${s.target_pct}%`}
                      >
                        {s.target_pct >= 11 ? `${Math.round(s.target_pct)}%` : ''}
                      </div>
                    ) : null,
                  )}
                </div>
              </div>
            </div>
            <div className="bpl-slot-legend">
              {audit.intro_slot_comparison.map((s) => (
                <span key={s.slot} className="bpl-slot-leg-item">
                  <i style={{ background: SLOT_COLORS[s.slot] ?? '#94a3b8' }} />
                  {s.label_zh}：<b>{s.user_pct}%</b> ({s.user_words}词) vs 佳作 {s.target_pct}%
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Quantitative Benchmark Table with Swiss Range Bars */}
        <table className="data-table bpl-bench-table">
          <thead>
            <tr>
              <th style={{ width: '21%' }}>核心指标</th>
              <th style={{ width: '15%' }}>原稿 → 优化后</th>
              <th style={{ width: '16%' }}>同类佳作 P25–P75 (中位)</th>
              <th style={{ width: '15%' }}>区间标尺</th>
              <th>差异诊断与进一步精修建议</th>
            </tr>
          </thead>
          <tbody>
            {filteredMetrics.map((m) => (
              <tr key={m.key}>
                <td><strong>{m.label_zh}</strong></td>
                <td className="bpl-mono">
                  {m.user_value !== null ? `${fmtNum(m.user_value, 2)}${m.unit}` : '—'}
                  {m.revised_value !== null && m.revised_value !== undefined && m.revised_value !== m.user_value && (
                    <span style={{ color: '#047857', fontWeight: 650 }}>
                      {' → '}
                      {fmtNum(m.revised_value, 2)}
                      {m.unit}
                    </span>
                  )}
                </td>
                <td className="bpl-mono bpl-muted">
                  {m.target_q25 !== null && m.target_q75 !== null
                    ? `[${fmtNum(m.target_q25, 2)}, ${fmtNum(m.target_q75, 2)}] (${fmtNum(m.target_median, 2)})`
                    : '—'}
                </td>
                <td><BenchmarkRangeBar item={m} /></td>
                <td>
                  <span
                    className={`pill ${
                      m.status === 'in_band'
                        ? 'pill-ok'
                        : m.status === 'above_band'
                        ? 'pill-warn'
                        : m.status === 'below_band'
                        ? 'pill-red'
                        : ''
                    }`}
                    style={{ marginRight: 6 }}
                  >
                    {m.status === 'in_band' ? '核心区间' : m.status === 'above_band' ? '偏高' : m.status === 'below_band' ? '偏低' : '未检出'}
                  </span>
                  <span style={{ fontSize: 12, color: 'var(--ink-secondary)' }}>
                    {m.action_zh || m.diagnosis_zh}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {/* Non-Text Visual, Figure Sizing & Layout Reallocation Blueprint */}
        {(audit.layout_visual_blueprint.length > 0 || aiLayoutMoves.length > 0) && (
          <div className="bpl-layout-sec">
            <div className="bpl-subhead">
              <Layers size={13} /> 版面、配图落点/尺度与引言字数重构蓝图（超越文字润色的结构级方案）
            </div>
            <div className="bpl-move-grid">
              {audit.layout_visual_blueprint.map((mv, idx) => (
                <div key={`det-${idx}`} className="bpl-move-card">
                  <div className="bpl-move-top">
                    <span className={`pill ${mv.priority === 'high' ? 'pill-red' : 'pill-warn'}`}>
                      {mv.priority === 'high' ? '高优先结构改造' : '版面视觉优化'}
                    </span>
                    <button
                      className="btn btn-sm"
                      style={{ marginLeft: 'auto' }}
                      onClick={() =>
                        copyPrompt(
                          `mv-${idx}`,
                          `请针对论文《${projectName}》执行以下结构/版面重构：\n目标：${mv.title_zh}\n现状：${mv.current_zh}\n对标要求：${mv.target_zh}\n具体指令：${mv.agent_action_zh}`,
                        )
                      }
                    >
                      {copiedId === `mv-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                      {copiedId === `mv-${idx}` ? '已复制' : '复制给 Agent'}
                    </button>
                  </div>
                  <div className="bpl-move-title">{mv.title_zh}</div>
                  <p className="bpl-move-text"><b>现状：</b>{mv.current_zh}</p>
                  <p className="bpl-move-text"><b>对标建议：</b>{mv.target_zh}</p>
                </div>
              ))}
              {aiLayoutMoves.map((mv, idx) => (
                <div key={`ai-mv-${idx}`} className="bpl-move-card bpl-move-ai">
                  <div className="bpl-move-top">
                    <span className="pill pill-purple">{MOVE_TYPE_LABELS[mv.move_type] ?? mv.move_type}</span>
                    <button
                      className="btn btn-sm"
                      style={{ marginLeft: 'auto', flexShrink: 0 }}
                      onClick={() =>
                        copyPrompt(
                          `aimv-${idx}`,
                          `请针对论文《${projectName}》的 ${mv.target_location} 执行版面/配图优化（规格：${mv.recommended_spec}）：\n原因：${mv.rationale_zh}\n指令：${mv.agent_instruction}`,
                        )
                      }
                    >
                      {copiedId === `aimv-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                      {copiedId === `aimv-${idx}` ? '已复制' : '复制给 Agent'}
                    </button>
                  </div>
                  <div className="bpl-move-title">{mv.target_location} · {mv.recommended_spec}</div>
                  <p className="bpl-move-text"><MathText text={mv.rationale_zh} renderMath={true} /></p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* ===================================================================== */}
      {/* 3. SENTENCE-BY-SENTENCE PULL-THROUGH X-RAY (逐句好奇心与功能透视)     */}
      {/* ===================================================================== */}
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <Compass size={13} /> 逐句全方位剖析 · 已扫描 {audit.sentence_xray.summary.total_sentences_audited} 句（拉动好奇 {audit.sentence_xray.summary.pull_positive} 句 · 中性 {audit.sentence_xray.summary.pull_neutral} 句 · 拖慢/流失风险 {audit.sentence_xray.summary.pull_drag} 句）
            </div>
            <h2 className="bpl-title">逐句好奇心与功能 X 光透视（看清每一句话在拉动还是拖慢读者）</h2>
          </div>
          <div className="bpl-filter-pills">
            {([
              ['introduction', `引言逐句 (${audit.sentence_xray.summary.intro_sentences_audited})`],
              ['abstract', '摘要逐句'],
              ['drag', `仅看拖慢风险 (${audit.sentence_xray.summary.pull_drag})`],
              ['pull', `好奇心钩子 (${audit.sentence_xray.summary.pull_positive})`],
              ['all', `全部 (${audit.sentence_xray.summary.total_sentences_audited})`],
              ...(aiSentenceReviews.length > 0 ? ([['ai', `AI 深度逐句 (${aiSentenceReviews.length})`]] as const) : []),
            ] as Array<[typeof sentFilter, string]>).map(([k, lbl]) => (
              <button
                key={k}
                className={`filter-pill ${sentFilter === k ? 'active' : ''}`}
                onClick={() => setSentFilter(k)}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="bpl-sent-list">
          {sentFilter === 'ai'
            ? aiSentenceReviews.map((sr, idx) => (
                <div key={`ais-${idx}`} className={`bpl-sent-row pull-${sr.pull_verdict}`}>
                  <div className="bpl-sent-meta">
                    <span className="bpl-mono">AI-{String(idx + 1).padStart(2, '0')}</span>
                    <span className={`pill ${sr.pull_verdict === 'pull' ? 'pill-ok' : sr.pull_verdict === 'drag' ? 'pill-red' : ''}`}>
                      {sr.pull_verdict === 'pull' ? '+ 拉动好奇' : sr.pull_verdict === 'drag' ? '− 拖慢/流失风险' : '中性铺垫'}
                    </span>
                    <span className="pill">{sr.role}</span>
                    {sr.pull_upgrade_move_zh && (
                      <button
                        className="btn btn-sm"
                        style={{ marginLeft: 'auto' }}
                        onClick={() =>
                          copyPrompt(
                            `ais-${idx}`,
                            `请优化论文《${projectName}》中的这一句话，提升阅读牵引力并严守原有数学/实验边界：\n原句：${sr.sentence_quote}\n读者心理问题：${sr.reader_psychology_zh}\n修改方向：${sr.pull_upgrade_move_zh}`,
                          )
                        }
                      >
                        {copiedId === `ais-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                        {copiedId === `ais-${idx}` ? '已复制' : '复制改句指令'}
                      </button>
                    )}
                  </div>
                  <div className="bpl-sent-quote"><MathText text={sr.sentence_quote} renderMath={true} /></div>
                  <div className="bpl-sent-note">
                    <b>读者心理：</b><MathText text={sr.reader_psychology_zh} renderMath={true} />
                    {sr.pull_upgrade_move_zh && (
                      <>
                        {' · '}<b>提升方向：</b><MathText text={sr.pull_upgrade_move_zh} renderMath={true} />
                      </>
                    )}
                  </div>
                </div>
              ))
            : filteredSentences.slice(0, 80).map((s) => {
                const verdict = s.pull_score > 0 ? 'pull' : s.pull_score < 0 ? 'drag' : 'neutral';
                return (
                  <div key={s.id} className={`bpl-sent-row pull-${verdict}`}>
                    <div className="bpl-sent-meta">
                      <span className="bpl-mono">{s.id}</span>
                      <span className={`pill ${verdict === 'pull' ? 'pill-ok' : verdict === 'drag' ? 'pill-red' : ''}`}>
                        {verdict === 'pull' ? '+ 拉动好奇' : verdict === 'drag' ? '− 拖慢/流失' : '中性铺垫'}
                      </span>
                      <span className="pill">{s.role_label_zh}</span>
                      <span className="bpl-muted">{s.section_title} · {s.word_count} 词</span>
                      {s.rewrite_direction_zh && (
                        <button
                          className="btn btn-sm"
                          style={{ marginLeft: 'auto' }}
                          onClick={() =>
                            copyPrompt(
                              s.id,
                              `请优化论文《${projectName}》[${s.section_title}] 的这一句话（严守科学事实与条件边界）：\n原句：${s.text}\n问题诊断：${s.reader_effect_zh}\n修改方向：${s.rewrite_direction_zh}`,
                            )
                          }
                        >
                          {copiedId === s.id ? <Check size={12} /> : <Copy size={12} />}
                          {copiedId === s.id ? '已复制' : '复制改句指令'}
                        </button>
                      )}
                    </div>
                    <div className="bpl-sent-quote"><MathText text={s.text} renderMath={true} /></div>
                    <div className="bpl-sent-note">
                      <b>阅读效应：</b>{s.reader_effect_zh}
                      {s.rewrite_direction_zh && (
                        <>
                          {' · '}<b>改法：</b>{s.rewrite_direction_zh}
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
        </div>
      </section>

      {/* ===================================================================== */}
      {/* 4. PRE-DISTILLED REUSABLE CORE EMPIRICAL LAWS (顶会佳作核心底层规律)   */}
      {/* ===================================================================== */}
      {audit.core_laws && audit.core_laws.length > 0 && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <BookMarked size={13} /> 提前提炼 · 永久直接复用（审任何新论文无需临时翻库）
              </div>
              <h2 className="bpl-title">真实 Best Paper 与经典论文的 {audit.core_laws.length} 条核心底层写作规律</h2>
            </div>
          </div>

          <div className="bpl-laws-grid">
            {audit.core_laws.map((law, idx) => {
              const isOpen = expandedLawId === law.id;
              return (
                <div key={law.id} className={`bpl-law-card ${isOpen ? 'is-open' : ''}`}>
                  <button
                    type="button"
                    className="bpl-law-head"
                    onClick={() => setExpandedLawId(isOpen ? null : law.id)}
                  >
                    <span className="bpl-law-num">规律 {idx + 1}</span>
                    <div className="bpl-law-title-col">
                      <strong>{law.title_zh}</strong>
                      <span className="bpl-law-stat">{law.headline_stat}</span>
                    </div>
                    <span className="bpl-muted">{isOpen ? '收起' : '展开详情'}</span>
                  </button>
                  {isOpen && (
                    <div className="bpl-law-body">
                      <p className="diag-body" style={{ marginBottom: 8 }}>{law.mechanism_zh}</p>
                      {law.paper_type_variations && (
                        <div className="bpl-var-grid">
                          {Object.entries(law.paper_type_variations).map(([k, v]) => (
                            <div key={k} className="bpl-var-cell">
                              <small>{k}</small>
                              <span>{v}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      {law.exemplar_proofs && law.exemplar_proofs.length > 0 && (
                        <div className="bpl-proof-list">
                          {law.exemplar_proofs.map((ep) => (
                            <div key={ep.id} className="bpl-proof-row">
                              <span className="pill">{ep.id}</span>
                              <strong>{ep.title}</strong>
                              <span>{ep.metric_fact_zh}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="bpl-break-note">
                        <b>何时打破该规律（防止模板化）：</b>{law.when_to_break_law_zh}
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* ===================================================================== */}
      {/* 5. 360° FULL-PAPER STRUCTURAL ANATOMY ACROSS 110 ELITE PAPERS (5 TRACKS) */}
      {/* ===================================================================== */}
      {audit.all_groups_structural_summary && audit.all_groups_structural_summary.length > 0 && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <Layers size={13} /> 360° 全文结构解剖 · 5 赛道对照（含 17 篇 Nature / Science / AI4Science 经典）
              </div>
              <h2 className="bpl-title">
                {audit.overall_sample_n} 篇独立验证顶级论文的宏观结构与多维写作标准
              </h2>
            </div>
            <span className="pill pill-ok">中位显式问句 0 句 · 图注五词重合 2.21%</span>
          </div>

          <div style={{ overflowX: 'auto', marginBottom: 14 }}>
            <table className="data-table bpl-bench-table">
              <thead>
                <tr>
                  <th>研究赛道</th>
                  <th>篇数</th>
                  <th>正文页 / 节</th>
                  <th>引言 / 相关 / 方法 / 实验 / 讨论 (%)</th>
                  <th>RW 位置（第2节 / 后置 / 引言内嵌）</th>
                  <th>显式问句</th>
                  <th>图注重合</th>
                  <th>式后释义</th>
                </tr>
              </thead>
              <tbody>
                {audit.all_groups_structural_summary.map((g) => {
                  const isActive = g.group_id === audit.matched_group;
                  return (
                    <tr key={g.group_id} style={isActive ? { background: '#f0fdf4' } : undefined}>
                      <td>
                        <strong>{g.label_zh}</strong>
                        {isActive && <span className="pill pill-ok" style={{ marginLeft: 6 }}>当前匹配</span>}
                      </td>
                      <td className="bpl-mono">{g.n}</td>
                      <td className="bpl-mono">
                        {fmtNum(g.main_pages_med, 1)}页 / {fmtNum(g.sections_med, 0)}节
                      </td>
                      <td className="bpl-mono">
                        {fmtNum(g.intro_pct, 1)} / {fmtNum(g.related_pct, 1)} / {fmtNum(g.method_pct, 1)} / {fmtNum(g.exp_pct, 1)} / {fmtNum(g.disc_pct, 1)}
                      </td>
                      <td className="bpl-mono">
                        {fmtNum(g.rw_early_pct, 1)}% / {fmtNum(g.rw_late_pct, 1)}% / {fmtNum(g.rw_inline_pct, 1)}%
                      </td>
                      <td className="bpl-mono">{fmtNum(g.explicit_q_med, 0)} 句</td>
                      <td className="bpl-mono">{fmtNum(g.caption_overlap_med, 2)}%</td>
                      <td className="bpl-mono">{fmtNum(g.eq_unpack_med, 1)}%</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          {audit.craft_codex_12d && audit.craft_codex_12d.length > 0 && (
            <div>
              <div className="bpl-subhead">十二维永久复用审改准则（CODEX 12D · 预提炼自 110 篇原论文）</div>
              <div className="bpl-move-grid">
                {audit.craft_codex_12d.map((c) => (
                  <div key={c.id} className="bpl-move-card" style={{ padding: '10px 12px' }}>
                    <div style={{ fontWeight: 650, fontSize: 12.5, marginBottom: 4 }}>{c.name_zh}</div>
                    <div style={{ fontSize: 12, color: 'var(--ink-secondary)', lineHeight: 1.55 }}>{c.rule_zh}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
};
