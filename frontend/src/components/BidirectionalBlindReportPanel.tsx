import React from 'react';
import { ShieldCheck, ShieldAlert, Scale, CheckCircle2, AlertTriangle } from 'lucide-react';
import { useI18n } from '../i18n';
import type { BidirectionalBlindReport } from '../types';
import { MathText } from './MathText';

const VERDICT_META: Record<string, { labelZh: string; labelEn: string; cls: string }> = {
  revised_consistent_win: { labelZh: '双向一致 · 改后胜', labelEn: 'Consistent Revised Win', cls: 'pill-ok' },
  revised_lean: { labelZh: '倾向改后（一胜一平）', labelEn: 'Revised Lean', cls: 'pill-blue' },
  tie_consistent: { labelZh: '双向一致 · 平局', labelEn: 'Consistent Tie', cls: '' },
  both_vetoed_neither: { labelZh: '双方否决（共享科学缺陷）', labelEn: 'Both Vetoed (NEITHER)', cls: 'pill-red' },
  mixed_veto_inconclusive: { labelZh: '单序否决（存疑）', labelEn: 'Mixed Veto (Inconclusive)', cls: 'pill-warn' },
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
  const neitherPairs = (c.both_vetoed_neither ?? 0) + (c.mixed_veto_inconclusive ?? 0);
  const deltaCounts = report.delta_fidelity_counts;
  const sharedErrata = report.shared_preexisting_errata ?? [];
  const modelNames = Object.keys(report.by_model || {});
  const dynamicTitle = modelNames.length
    ? isEn
      ? `${modelNames.join(' × ')} Bidirectional Blind Evaluation`
      : `${modelNames.join(' × ')} 多角色双向盲审实测报告`
    : isEn
      ? 'Multi-Role Bidirectional Blind Evaluation'
      : '多角色双向盲审实测报告';

  // Dynamic lower bound so scores < 5.0 (e.g. 4.78 / 4.91 / 4.93) are NEVER clipped onto the left axis!
  const allVals = (report.dimension_summary || []).flatMap((d) => [d.original_mean, d.revised_mean]);
  const minVal = allVals.length ? Math.min(...allVals) : 5.0;
  const AXIS_MIN = Math.min(5.0, Math.max(0.0, Math.floor(minVal * 2) / 2 - (minVal < 5.0 ? 0.5 : 0)));
  const AXIS_MAX = 10.0;
  const axisTicks = [0, 0.25, 0.5, 0.75, 1].map((frac) => AXIS_MIN + (AXIS_MAX - AXIS_MIN) * frac);
  const toPct = (v: number) => Math.max(0, Math.min(100, ((v - AXIS_MIN) / Math.max(0.5, AXIS_MAX - AXIS_MIN)) * 100));

  return (
    <div className="bpl-root" style={{ marginBottom: 18 }}>
      <section className="card bpl-section">
        <div className="channel-banner ch-model">
          {isEn
            ? `Channel: Independent Bidirectional Blind Evaluation (${report.evidence_channel} · Position-Swapped · 3-Track Delta-Fidelity)`
            : `证据通道：多角色独立双向盲审（${report.evidence_channel} · 正反双序消位置偏差 · 三轨解耦增量保真）`}
        </div>

        <div className="bpl-head-row" style={{ marginTop: 8 }}>
          <div>
            <h2 className="bpl-title" style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
              <Scale size={16} /> {dynamicTitle}
            </h2>
            <p className="bpl-muted" style={{ margin: '4px 0 0' }}>
              {isEn
                ? report.evidence_disclosure_en ||
                  'Model-simulated bidirectional blind panel (forward X=Orig/Y=Rev and swapped X=Rev/Y=Orig). Separates pre-existing source errata from edit-introduced drift; does not replace human 48-72h delayed recall.'
                : report.evidence_disclosure_zh}
            </p>
          </div>
          <span className={`pill ${vetoCount === 0 ? 'pill-ok' : 'pill-red'}`}>
            {vetoCount === 0 ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}
            {vetoCount === 0
              ? isEn
                ? '0 Edit-Fidelity Vetoes'
                : '0 项编辑新增保真否决'
              : isEn
                ? `${vetoCount} Factual Alert(s)`
                : `${vetoCount} 项科学保真告警`}
          </span>
        </div>

        {/* Compact KPI Ribbon (explicitly discloses BOTH Revised Wins AND NEITHER / Vetoed pairs!) */}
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
            <small>{isEn ? 'Vetoed / NEITHER Pairs' : '双否 / 单否存疑配对'}</small>
            <strong className="num-tabular" style={{ color: neitherPairs > 0 ? 'var(--danger)' : 'var(--ink)' }}>
              {neitherPairs}
            </strong>
          </div>
          <div className="metric-tile">
            <small>{isEn ? 'Orig Wins · Flips' : '原稿胜 · 位置翻转'}</small>
            <strong className="num-tabular">
              {(c.original_consistent_win ?? 0) + (c.original_lean ?? 0)} · {c.position_flip_inconclusive ?? 0}
            </strong>
          </div>
        </div>

        {/* Optional Track 2 Edit-Delta Fidelity Summary (separates pre-existing source errata from edit-introduced drift!) */}
        {deltaCounts && Object.keys(deltaCounts).length > 0 && (
          <div className="bpl-var-grid" style={{ marginBottom: 14 }}>
            <div className="bpl-var-cell">
              <div style={{ fontWeight: 600, fontSize: 12.2, marginBottom: 4 }}>
                {isEn ? 'Track 2 · Edit-Delta Fidelity Breakdown' : '轨道 2 · 编辑增量保真拆解（区分原稿固有 vs 编辑新增）'}
              </div>
              <div className="blind-model-kpis">
                <span>
                  {isEn ? 'Revised Wins (Edit-Delta):' : '增量保真改后胜:'}{' '}
                  <b className="num-tabular" style={{ color: 'var(--ok)' }}>
                    {deltaCounts.revised_consistent_win ?? 0}
                  </b>
                </span>
                <span>
                  {isEn ? 'Revised Leans:' : '倾向改后:'}{' '}
                  <b className="num-tabular">{deltaCounts.revised_lean ?? 0}</b>
                </span>
                <span>
                  {isEn ? 'Orig Wins:' : '原稿胜:'}{' '}
                  <b className="num-tabular">
                    {(deltaCounts.original_consistent_win ?? 0) + (deltaCounts.original_lean ?? 0)}
                  </b>
                </span>
                <span>
                  {isEn ? 'Edit-Introduced Vetoes:' : '编辑引入否决:'}{' '}
                  <b
                    className="num-tabular"
                    style={{
                      color: (deltaCounts.both_vetoed_neither ?? 0) + (deltaCounts.mixed_veto_inconclusive ?? 0) > 0
                        ? 'var(--danger)'
                        : 'var(--ok)',
                    }}
                  >
                    {(deltaCounts.both_vetoed_neither ?? 0) + (deltaCounts.mixed_veto_inconclusive ?? 0)}
                  </b>
                </span>
              </div>
            </div>
            {sharedErrata.length > 0 && (
              <div className="bpl-var-cell">
                <div style={{ fontWeight: 600, fontSize: 12.2, marginBottom: 4, color: 'var(--warn)' }}>
                  {isEn
                    ? `Shared Pre-Existing Source Errata (${sharedErrata.length} — not caused by edits)`
                    : `原稿固有科学瑕疵清单（${sharedErrata.length} 条，非编辑引入）`}
                </div>
                <div style={{ fontSize: 11.5, color: 'var(--ink-secondary)' }}>
                  {sharedErrata.slice(0, 3).map((e, i) => (
                    <div key={i}>• {String(e.description ?? e.summary ?? JSON.stringify(e))}</div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Per-Model Micro-Stat Grid (includes explicit NEITHER votes!) */}
        <div className="bpl-var-grid" style={{ marginBottom: 16 }}>
          {Object.entries(report.by_model || {}).map(([mf, stats]) => (
            <div key={mf} className="bpl-var-cell">
              <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6, color: 'var(--ink)' }}>{mf}</div>
              <div className="blind-model-kpis">
                <span>
                  {isEn ? 'Votes:' : '单次:'}{' '}
                  <b className="num-tabular">
                    {stats.revised_wins}R / {stats.original_wins}O / {stats.ties}T
                    {(stats.neither ?? 0) > 0 ? ` / ${stats.neither}N` : ''}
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

        {/* 7-Axis Dumbbell Plot (Dynamic Lower Bound so <5.0 values render accurately!) */}
        <div className="bpl-head-row" style={{ marginBottom: 6 }}>
          <div className="bpl-subhead" style={{ margin: 0 }}>
            {isEn
              ? `7-Dimension Mean Comparison (Scale ${AXIS_MIN.toFixed(1)}–10.0 · Pooled Forward + Swapped)`
              : `七维度盲审均值对照（动态轴 ${AXIS_MIN.toFixed(1)}–10.0 分 · 合并正反双序打分）`}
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
                    {axisTicks.map((tk, ti) => (
                      <span key={ti}>{tk.toFixed(ti === 0 || ti === 4 ? 1 : 2)}</span>
                    ))}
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
                      <strong>{isEn ? d.label_en || DIM_LABELS_EN[d.dimension] || d.label_zh : d.label_zh}</strong>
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

        {/* Per-Role x Per-Model Bidirectional Matrix */}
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
                const summaryTxt = isEn ? pv.summary_en || pv.summary_zh : pv.summary_zh;
                const flawsTxt = isEn ? pv.remaining_flaws_en || pv.remaining_flaws_zh : pv.remaining_flaws_zh;
                return (
                  <tr key={`${pv.model_family}-${pv.role_id}`}>
                    <td style={{ fontWeight: 600, fontSize: 12.5 }}>{pv.model_family}</td>
                    <td>
                      <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                        {isEn ? pv.role_name_en || ROLE_LABELS_EN[pv.role_id] || pv.role_id : pv.role_name_zh}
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
                        <MathText text={summaryTxt} renderMath={true} />
                      </div>
                      {flawsTxt && (
                        <div style={{ color: 'var(--ink-secondary)', marginTop: 4 }}>
                          <b>{isEn ? 'Remaining flaws: ' : '残余可改进处：'}</b>
                          <MathText text={flawsTxt} renderMath={true} />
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
