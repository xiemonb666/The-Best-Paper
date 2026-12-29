import React from 'react';
import { ShieldCheck, ShieldAlert, Scale, CheckCircle2, AlertTriangle } from 'lucide-react';
import { useI18n } from '../i18n';
import type { BidirectionalBlindReport } from '../types';
import { MathText } from './MathText';

const VERDICT_META: Record<string, { labelZh: string; labelEn: string; cls: string }> = {
  revised_consistent_win: { labelZh: '双向一致 · 改后胜', labelEn: 'Consistent Revised Win', cls: 'pill-ok' },
  revised_lean: { labelZh: '倾向改后（一胜一平）', labelEn: 'Revised Lean', cls: 'pill-blue' },
  tie_consistent: { labelZh: '双向一致 · 平局', labelEn: 'Consistent Tie', cls: '' },
  both_vetoed_neither: { labelZh: '双方否决（共享科学缺陷）', labelEn: 'Both Vetoed (Shared Flaw)', cls: 'pill-red' },
  original_lean: { labelZh: '倾向原稿（一胜一平）', labelEn: 'Original Lean', cls: 'pill-warn' },
  original_consistent_win: { labelZh: '双向一致 · 原稿胜', labelEn: 'Consistent Original Win', cls: 'pill-red' },
  position_flip_inconclusive: { labelZh: '位置翻转（存疑）', labelEn: 'Position Flip', cls: 'pill-warn' },
  incomplete_pair: { labelZh: '配对未完成', labelEn: 'Incomplete Pair', cls: '' },
};

const SIDE_ZH: Record<string, string> = { revised: '改后', original: '原稿', TIE: '平', NEITHER: '否决' };
const SIDE_EN: Record<string, string> = { revised: 'Rev', original: 'Orig', TIE: 'Tie', NEITHER: 'Veto' };

const ROLE_LABELS_EN: Record<string, string> = {
  area_chair: 'Area Chair',
  hostile_reviewer2: 'Hostile Reviewer #2',
  cross_field_reader: 'Cross-Field Reader',
  exposition_editor: 'Exposition Editor',
};

const DIM_LABELS_EN: Record<string, string> = {
  curiosity_pull: 'Curiosity & Reading Pull',
  whole_paper_coherence: 'Whole-Paper Coherence',
  intro_pacing_structure: 'Intro Pacing & Structure',
  formula_visual_clarity: 'Formula & Visual Clarity',
  anti_defense_voice: 'Restrained Author Voice',
  memorability_retell: 'Lunch-Retell Memorability',
  scientific_fidelity: 'Scientific & Math Fidelity',
};

export const BidirectionalBlindReportPanel: React.FC<{ report: BidirectionalBlindReport }> = ({ report }) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const c = report.bidirectional_counts || {};
  const vetoCount = report.factual_vetoes?.length ?? 0;
  const modelNames = Object.keys(report.by_model || {});
  const dynamicTitle = modelNames.length
    ? isEn
      ? `${modelNames.join(' × ')} Bidirectional Blind Evaluation`
      : `${modelNames.join(' × ')} 多角色双向盲审实测报告`
    : isEn
      ? 'Multi-Role Bidirectional Blind Evaluation'
      : '多角色双向盲审实测报告';

  // Dumbbell plot truncated axis [5.0, 10.0] so +1.13 vs +0.18 vs -0.25 pops immediately!
  const AXIS_MIN = 5.0;
  const AXIS_MAX = 10.0;
  const toPct = (v: number) => Math.max(0, Math.min(100, ((v - AXIS_MIN) / (AXIS_MAX - AXIS_MIN)) * 100));

  return (
    <div className="bpl-root" style={{ marginBottom: 18 }}>
      <section className="card bpl-section">
        <div className="channel-banner ch-model">
          {isEn
            ? `Channel: Independent Bidirectional Blind Evaluation (${report.evidence_channel} · Position-Swapped · Factual-Error-First Veto)`
            : `证据通道：多角色独立双向盲审（${report.evidence_channel} · 正反双序消位置偏差 · 科学保真一票否决）`}
        </div>

        <div className="bpl-head-row" style={{ marginTop: 8 }}>
          <div>
            <h2 className="bpl-title" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <Scale size={16} /> {dynamicTitle}
            </h2>
            <p className="bpl-muted" style={{ margin: '4px 0 0' }}>
              {isEn
                ? 'Model-simulated bidirectional blind panel (forward X=Orig/Y=Rev and swapped X=Rev/Y=Orig). Does not replace human 48-72h delayed recall.'
                : report.evidence_disclosure_zh}
            </p>
          </div>
          <span className={`pill ${vetoCount === 0 ? 'pill-ok' : 'pill-red'}`}>
            {vetoCount === 0 ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
            {vetoCount === 0
              ? isEn
                ? '0 Factual Vetoes'
                : '0 项科学保真否决'
              : isEn
                ? `${vetoCount} Factual Alert(s)`
                : `${vetoCount} 项科学保真告警`}
          </span>
        </div>

        {/* Compact KPI Ribbon (balanced proportions — zero 50%-wide empty "0 pairs" waste!) */}
        <div className="grid-4" style={{ marginBottom: 14 }}>
          <div className="metric-tile">
            <small>{isEn ? 'Isolated Judgments' : '独立盲审人次'}</small>
            <strong className="num-tabular">{report.total_blind_judgments}</strong>
          </div>
          <div className="metric-tile">
            <small>{isEn ? 'Consistent Revised Wins' : '双向一致改后胜'}</small>
            <strong className="num-tabular" style={{ color: 'var(--ok)' }}>
              {c.revised_consistent_win ?? 0} / {report.total_bidirectional_pairs}
            </strong>
          </div>
          <div className="metric-tile">
            <small>{isEn ? 'Position Flips' : '位置翻转存疑'}</small>
            <strong className="num-tabular" style={{ color: (c.position_flip_inconclusive ?? 0) > 0 ? 'var(--warn)' : 'var(--ink)' }}>
              {c.position_flip_inconclusive ?? 0}
            </strong>
          </div>
          <div className="metric-tile">
            <small>{isEn ? 'Original Wins / Leans' : '原稿胜 / 倾向原稿'}</small>
            <strong className="num-tabular">{(c.original_consistent_win ?? 0) + (c.original_lean ?? 0)}</strong>
          </div>
        </div>

        {/* Per-Model Micro-Stat Grid (zero orphan character wrapping!) */}
        <div className="bpl-var-grid" style={{ marginBottom: 16 }}>
          {Object.entries(report.by_model || {}).map(([mf, stats]) => (
            <div key={mf} className="bpl-var-cell">
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6, color: 'var(--ink)' }}>{mf}</div>
              <div className="blind-model-kpis">
                <span>
                  {isEn ? 'Votes:' : '单次:'}{' '}
                  <b className="num-tabular">
                    {stats.revised_wins}R / {stats.original_wins}O / {stats.ties}T
                  </b>
                </span>
                <span>
                  {isEn ? 'Consistent Pairs:' : '双向一致胜:'}{' '}
                  <b className="num-tabular" style={{ color: 'var(--ok)' }}>
                    {stats.consistent_revised_pairs ?? 0}
                  </b>
                </span>
                <span>
                  {isEn ? 'Factual Fails:' : '保真失败:'}{' '}
                  <b className="num-tabular" style={{ color: stats.revised_factual_fails > 0 ? 'var(--danger)' : 'var(--ok)' }}>
                    {stats.revised_factual_fails}
                  </b>
                </span>
              </div>
            </div>
          ))}
        </div>

        {/* 7-Axis Dumbbell Plot (Truncated 5.0-10.0 Axis with Explicit Legend & Ticks!) */}
        <div className="bpl-head-row" style={{ marginBottom: 6 }}>
          <div className="bpl-subhead" style={{ margin: 0 }}>
            {isEn
              ? '7-Dimension Mean Comparison (Scale 5.0–10.0 · Pooled Forward + Swapped)'
              : '七维度盲审均值对照（截断轴 5.0–10.0 分 · 合并正反双序打分）'}
          </div>
          <div className="dumbbell-legend">
            <span><i className="dot-orig" /> {isEn ? 'Original' : '原稿均值'}</span>
            <span><i className="dot-rev" /> {isEn ? 'Revised' : '改后均值'}</span>
            <span><i className="dot-neg" /> {isEn ? 'Regression' : '负向回撤'}</span>
          </div>
        </div>
        <div className="table-scroll-wrap" style={{ marginBottom: 18 }}>
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: '26%' }}>{isEn ? 'Dimension' : '评审维度'}</th>
                <th className="col-num" style={{ width: '10%' }}>{isEn ? 'Orig' : '原稿'}</th>
                <th className="col-num" style={{ width: '10%' }}>{isEn ? 'Rev' : '改后'}</th>
                <th className="col-num" style={{ width: '11%' }}>{isEn ? 'Delta' : '净变化'}</th>
                <th>
                  <div className="dumbbell-axis-header">
                    <span>5.0</span>
                    <span>6.25</span>
                    <span>7.5</span>
                    <span>8.75</span>
                    <span>10.0</span>
                  </div>
                </th>
              </tr>
            </thead>
            <tbody>
              {report.dimension_summary.map((d) => {
                const pO = toPct(d.original_mean);
                const pR = toPct(d.revised_mean);
                const lo = Math.min(pO, pR);
                const span = Math.max(1, Math.abs(pR - pO));
                const isNeg = d.delta < 0;
                return (
                  <tr key={d.dimension}>
                    <td>
                      <strong>{isEn ? DIM_LABELS_EN[d.dimension] || d.label_zh : d.label_zh}</strong>
                    </td>
                    <td className="col-num bpl-mono">{d.original_mean.toFixed(2)}</td>
                    <td className="col-num bpl-mono" style={{ fontWeight: 600, color: isNeg ? 'var(--danger)' : 'var(--ok)' }}>
                      {d.revised_mean.toFixed(2)}
                    </td>
                    <td className="col-num bpl-mono">
                      <span className={`pill ${d.delta > 0 ? 'pill-ok' : d.delta < 0 ? 'pill-red' : ''}`}>
                        {d.delta >= 0 ? `+${d.delta.toFixed(2)}` : d.delta.toFixed(2)}
                      </span>
                    </td>
                    <td>
                      <div className="dumbbell-track" aria-label={`${d.original_mean.toFixed(2)} to ${d.revised_mean.toFixed(2)}`}>
                        <div className="dumbbell-grid-tick" style={{ left: '25%' }} />
                        <div className="dumbbell-grid-tick" style={{ left: '50%' }} />
                        <div className="dumbbell-grid-tick" style={{ left: '75%' }} />
                        <div
                          className={`dumbbell-bar ${isNeg ? 'is-neg' : 'is-pos'}`}
                          style={{ left: `${lo}%`, width: `${span}%` }}
                        />
                        <span className="dumbbell-dot is-orig" style={{ left: `${pO}%` }} title={`Original: ${d.original_mean.toFixed(2)}`} />
                        <span className={`dumbbell-dot ${isNeg ? 'is-neg' : 'is-rev'}`} style={{ left: `${pR}%` }} title={`Revised: ${d.revised_mean.toFixed(2)}`} />
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {/* Per-Role x Per-Model Bidirectional Matrix (48%+ wide Critique Column + <MathText>!) */}
        <div className="bpl-subhead">
          {isEn
            ? 'Per-Role × Per-Model Bidirectional Verdicts (Honest Remaining Flaws)'
            : '分角色 × 双模型正反双序裁决明细（诚实披露残余瑕疵）'}
        </div>
        <div className="table-scroll-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th style={{ width: '13%' }}>{isEn ? 'Model' : '评审模型'}</th>
                <th style={{ width: '17%' }}>{isEn ? 'Role' : '评审角色'}</th>
                <th style={{ width: '10%' }}>{isEn ? 'Fwd / Swp' : '正 / 反'}</th>
                <th style={{ width: '12%' }}>{isEn ? 'Verdict' : '双向裁决'}</th>
                <th style={{ width: '48%' }}>{isEn ? 'Core Critique & Remaining Flaws' : '核心评语与残余问题'}</th>
              </tr>
            </thead>
            <tbody>
              {report.pair_verdicts.map((pv) => {
                const meta = VERDICT_META[pv.bidirectional_verdict] ?? {
                  labelZh: pv.bidirectional_verdict,
                  labelEn: pv.bidirectional_verdict,
                  cls: '',
                };
                const sideMap = isEn ? SIDE_EN : SIDE_ZH;
                return (
                  <tr key={`${pv.model_family}-${pv.role_id}`}>
                    <td style={{ fontWeight: 600, fontSize: 12.5 }}>{pv.model_family}</td>
                    <td>
                      <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                        {isEn ? ROLE_LABELS_EN[pv.role_id] || pv.role_id : pv.role_name_zh}
                      </div>
                      <div
                        style={{
                          fontSize: 11.5,
                          color: pv.revised_factual_pass_both ? 'var(--ok)' : 'var(--danger)',
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 3,
                          marginTop: 2,
                        }}
                      >
                        {pv.revised_factual_pass_both ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />}
                        {pv.revised_factual_pass_both
                          ? isEn
                            ? 'Fidelity pass (both)'
                            : '正反保真通过'
                          : isEn
                            ? 'Fidelity flag'
                            : '存在保真争议'}
                      </div>
                    </td>
                    <td className="num-tabular" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                      {sideMap[pv.forward_winner ?? ''] ?? '—'} · {sideMap[pv.swapped_winner ?? ''] ?? '—'}
                    </td>
                    <td>
                      <span className={`pill ${meta.cls}`}>{isEn ? meta.labelEn : meta.labelZh}</span>
                    </td>
                    <td style={{ fontSize: 12.5, lineHeight: 1.6 }}>
                      <div>
                        <MathText text={pv.summary_zh} renderMath={true} />
                      </div>
                      {pv.remaining_flaws_zh && (
                        <div style={{ color: 'var(--ink-secondary)', marginTop: 4 }}>
                          <b>{isEn ? 'Remaining flaws: ' : '残余可改进处：'}</b>
                          <MathText text={pv.remaining_flaws_zh} renderMath={true} />
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
};
