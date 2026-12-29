import React from 'react';
import { ShieldCheck, ShieldAlert, Scale, CheckCircle2, AlertTriangle } from 'lucide-react';
import type { BidirectionalBlindReport } from '../types';

const VERDICT_META: Record<string, { label: string; cls: string }> = {
  revised_consistent_win: { label: '双向一致 · 改后胜出', cls: 'pill-ok' },
  revised_lean: { label: '倾向改后（一胜一平）', cls: 'pill-blue' },
  tie_consistent: { label: '双向一致 · 平局', cls: '' },
  original_lean: { label: '倾向原稿（一胜一平）', cls: 'pill-warn' },
  original_consistent_win: { label: '双向一致 · 原稿胜出', cls: 'pill-red' },
  position_flip_inconclusive: { label: '正反位置翻转（存疑）', cls: 'pill-warn' },
  incomplete_pair: { label: '配对未完成', cls: '' },
};

const SIDE_ZH: Record<string, string> = {
  revised: '改后版',
  original: '原稿版',
  TIE: '平局',
  NEITHER: '均否决',
};

export const BidirectionalBlindReportPanel: React.FC<{ report: BidirectionalBlindReport }> = ({ report }) => {
  const c = report.bidirectional_counts || {};
  const vetoCount = report.factual_vetoes?.length ?? 0;

  return (
    <div className="bpl-root" style={{ marginBottom: 18 }}>
      <section className="card bpl-section">
        <div className="channel-banner ch-model">
          通道：多角色双模型独立双向盲审（{report.evidence_channel} · 正反双序消位置偏差 · 严守科学保真一票否决）
        </div>
        <div className="bpl-head-row" style={{ marginTop: 6 }}>
          <div>
            <h2 className="bpl-title" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <Scale size={16} /> Astra 6.3 × Neon 多角色双模型双向盲审实测报告
            </h2>
            <p className="bpl-muted" style={{ margin: '4px 0 0' }}>{report.evidence_disclosure_zh}</p>
          </div>
          <span className={`pill ${vetoCount === 0 ? 'pill-ok' : 'pill-red'}`}>
            {vetoCount === 0 ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
            {vetoCount === 0 ? '0 项科学保真否决' : `${vetoCount} 项科学保真告警`}
          </span>
        </div>

        {/* Summary KPI Grid */}
        <div className="grid-4" style={{ marginBottom: 14 }}>
          <div className="metric-tile">
            <small>独立隔离盲审总人次</small>
            <strong>{report.total_blind_judgments} 次</strong>
          </div>
          <div className="metric-tile">
            <small>双向一致 · 改后胜出</small>
            <strong style={{ color: '#047857' }}>
              {c.revised_consistent_win ?? 0} / {report.total_bidirectional_pairs} 对
            </strong>
          </div>
          <div className="metric-tile">
            <small>位置翻转 / 存疑配对</small>
            <strong style={{ color: (c.position_flip_inconclusive ?? 0) > 0 ? '#b45309' : 'var(--ink)' }}>
              {c.position_flip_inconclusive ?? 0} 对
            </strong>
          </div>
          <div className="metric-tile">
            <small>原稿胜出 / 倾向原稿</small>
            <strong>{(c.original_consistent_win ?? 0) + (c.original_lean ?? 0)} 对</strong>
          </div>
        </div>

        {/* Dual-Model Comparison Strip */}
        <div className="bpl-var-grid" style={{ marginBottom: 14 }}>
          {Object.entries(report.by_model || {}).map(([mf, stats]) => (
            <div key={mf} className="bpl-var-cell">
              <small style={{ fontSize: 12 }}>{mf}</small>
              <div>
                单次评判：改后胜 <b>{stats.revised_wins}</b> / 原稿胜 <b>{stats.original_wins}</b> / 平局 <b>{stats.ties}</b>（共 {stats.total_judgments} 次）
                {' · '}双向一致改后胜 <b>{stats.consistent_revised_pairs ?? 0}</b> 对
                {' · '}改后保真失败 <b>{stats.revised_factual_fails}</b> 次
              </div>
            </div>
          ))}
        </div>

        {/* 7-Axis Blind Dimension Score Table */}
        <div className="bpl-subhead">七维度盲审均值对照（1–10 分 · 合并双模型正反全部独立打分）</div>
        <table className="data-table" style={{ marginBottom: 16 }}>
          <thead>
            <tr>
              <th style={{ width: '28%' }}>评审维度</th>
              <th style={{ width: '12%' }}>原稿均值</th>
              <th style={{ width: '12%' }}>改后均值</th>
              <th style={{ width: '12%' }}>净提升 (Δ)</th>
              <th>双版本直观对比条</th>
            </tr>
          </thead>
          <tbody>
            {report.dimension_summary.map((d) => (
              <tr key={d.dimension}>
                <td><strong>{d.label_zh}</strong></td>
                <td className="bpl-mono">{d.original_mean.toFixed(2)}</td>
                <td className="bpl-mono" style={{ fontWeight: 650, color: '#047857' }}>{d.revised_mean.toFixed(2)}</td>
                <td className="bpl-mono">
                  <span className={`pill ${d.delta > 0 ? 'pill-ok' : d.delta < 0 ? 'pill-red' : ''}`}>
                    {d.delta >= 0 ? `+${d.delta.toFixed(2)}` : d.delta.toFixed(2)}
                  </span>
                </td>
                <td>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                    <div style={{ height: 6, background: 'var(--desk-soft)', borderRadius: 3, overflow: 'hidden' }}>
                      <div style={{ width: `${Math.min(100, d.original_mean * 10)}%`, height: '100%', background: '#94a3b8' }} />
                    </div>
                    <div style={{ height: 6, background: 'var(--desk-soft)', borderRadius: 3, overflow: 'hidden' }}>
                      <div style={{ width: `${Math.min(100, d.revised_mean * 10)}%`, height: '100%', background: '#047857' }} />
                    </div>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        {/* Per-Role x Per-Model Bidirectional Matrix */}
        <div className="bpl-subhead">分角色 × 双模型正反双序裁决明细（诚实披露残余瑕疵）</div>
        <table className="data-table">
          <thead>
            <tr>
              <th style={{ width: '15%' }}>评审模型</th>
              <th style={{ width: '21%' }}>评审角色</th>
              <th style={{ width: '11%' }}>正向 (X原/Y改)</th>
              <th style={{ width: '11%' }}>换位 (X改/Y原)</th>
              <th style={{ width: '15%' }}>双向裁决</th>
              <th>核心评语与残余问题</th>
            </tr>
          </thead>
          <tbody>
            {report.pair_verdicts.map((pv) => {
              const meta = VERDICT_META[pv.bidirectional_verdict] ?? { label: pv.bidirectional_verdict, cls: '' };
              return (
                <tr key={`${pv.model_family}-${pv.role_id}`}>
                  <td className="bpl-mono"><strong>{pv.model_family}</strong></td>
                  <td>
                    <div style={{ fontWeight: 600, fontSize: 12.2 }}>{pv.role_name_zh}</div>
                    <div style={{ fontSize: 11, color: pv.revised_factual_pass_both ? '#047857' : '#be123c', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                      {pv.revised_factual_pass_both ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
                      {pv.revised_factual_pass_both ? '正反保真均通过' : '存在保真争议'}
                    </div>
                  </td>
                  <td className="bpl-mono">{SIDE_ZH[pv.forward_winner ?? ''] ?? '—'}</td>
                  <td className="bpl-mono">{SIDE_ZH[pv.swapped_winner ?? ''] ?? '—'}</td>
                  <td><span className={`pill ${meta.cls}`}>{meta.label}</span></td>
                  <td style={{ fontSize: 12, lineHeight: 1.5 }}>
                    <div>{pv.summary_zh}</div>
                    {pv.remaining_flaws_zh && (
                      <div style={{ color: 'var(--ink-muted)', marginTop: 3 }}>
                        <b>残余可改进处：</b>{pv.remaining_flaws_zh}
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
};
