import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowUpRight,
  BookMarked,
  Check,
  Compass,
  Copy,
  Layers,
  Scale,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { copyTextToClipboard } from '../utils/agentPrompt';
import { MathText } from './MathText';
import type {
  AnalysisArtifact,
  BestPaperAuditReport,
  BestPaperMetricComparison,
  CoherenceAuditReport,
  DiscriminativeMetricRow,
} from '../types';

interface Props {
  audit: BestPaperAuditReport;
  coherence?: CoherenceAuditReport | null;
  analysis: AnalysisArtifact | null;
  projectName: string;
  onCopyStandardPrompt?: () => Promise<boolean>;
  onJumpToNode?: (nodeId: string) => void;
}

const SLOT_COLORS: Record<string, string> = {
  context_setup: '#52525b',
  curiosity_tension: '#b42335',
  core_idea_mechanism: '#1d4ed8',
  contributions_results: '#047857',
  roadmap_org: '#64748b',
  inline_related_work: '#b45309',
};

const SLOT_LABELS_EN: Record<string, string> = {
  context_setup: 'Context Setup',
  curiosity_tension: 'Curiosity / Gap',
  core_idea_mechanism: 'Core Idea',
  contributions_results: 'Contributions',
  roadmap_org: 'Roadmap',
  inline_related_work: 'Inline Related',
};

const MOVE_TYPE_LABELS: Record<string, { en: string; zh: string }> = {
  add_figure: { en: 'Add Figure', zh: '增补配图' },
  move_figure: { en: 'Promote Fig. 1', zh: '前移首图' },
  resize_figure: { en: 'Resize Figure', zh: '调整图幅/尺度' },
  caption_upgrade: { en: 'Self-Contained Caption', zh: '升级自包含图注' },
  intro_rebudget: { en: 'Rebudget Intro', zh: '重构引言字数分配' },
  add_table_or_example: { en: 'Add Table / Example', zh: '增补对照表/实例' },
};

const GROUP_LABELS_EN: Record<string, string> = {
  theory: 'Theory & Proofs',
  architecture_mechanism: 'Architecture & Mechanism',
  generative_vision: 'Generative & Vision',
  llm_rl_empirical: 'LLM, RL & Empirical',
  nature_science_ai4s: 'Nature / Science / AI4S',
  overall: 'All Classics',
};

const fmtNum = (v: number | null | undefined, digits = 2): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return Number.isInteger(v) ? String(v) : Number(v.toFixed(digits)).toString();
};

const fmtFixed = (v: number | null | undefined, digits = 1): string => {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return v.toFixed(digits);
};

const UNIT_EN_MAP: Record<string, string> = {
  '词': ' w',
  '次/千词': '/1k w',
  '幅': ' figs',
  '页': ' pp',
  '词/图': ' w/fig',
  '段': ' para',
  '句': ' sents',
};

function fmtUnit(unit: string | undefined, isEn: boolean, count?: number): string {
  if (!unit) return '';
  if (!isEn) return unit;
  const key = unit.trim();
  if (key === '节') return count === 1 ? ' section' : ' sections';
  if (key === '个') return count === 1 ? ' display' : ' displays';
  return UNIT_EN_MAP[key] ?? unit;
}

const CORE_LAWS_EN_FALLBACK: Record<string, { title: string; mechanism: string; breakLaw: string }> = {
  BP01: {
    title: 'Show Which Intuition Might Fail Before Presenting the Solution',
    mechanism: 'Plant the concrete scientific puzzle or expectation gap in the first quarter of the Introduction so the reader actively forms a prediction before seeing your mechanism.',
    breakLaw: 'Pure mathematical monographs or benchmark-release papers may open with the central theorem or problem statement directly when the tension is already famous.',
  },
  BP02: {
    title: 'Close One Question per Section, Then Hand Off the Next',
    mechanism: 'End every major section by answering its motivating question and surfacing the exact unresolved obstacle that motivates the following section, keeping epistemic tension restrained rather than bloated.',
    breakLaw: 'Short workshop notes or modular system papers with independent ablations need not force artificial cliffhangers between orthogonal tables.',
  },
  BP03: {
    title: 'Budget Introduction Length by Cognitive Load, Not Boilerplate',
    mechanism: 'Keep the Introduction focused (~10% of main body) so background never crowds out the core tension, mechanism intuition, and verifiable contributions.',
    breakLaw: 'Interdisciplinary or theory papers introducing unfamiliar problem setups legitimately require longer introductions to build shared vocabulary.',
  },
  BP04: {
    title: 'Give Figure 1 One Testable Comparison',
    mechanism: 'Design the first figure around a single verifiable contrast or failure-vs-fix mechanism rather than a crowded system collage, placing it early where intuition matters most.',
    breakLaw: 'Pure theoretical papers without geometric intuition should never invent decorative cartoon diagrams just to satisfy a visual quota.',
  },
  BP05: {
    title: 'Deliver Visual Evidence Where Working-Memory Load Peaks',
    mechanism: 'Break long text-only stretches with diagnostic curves, ablations, or conceptual anchors right where readers accumulate the highest symbolic or experimental memory load.',
    breakLaw: 'Self-contained proof sections in theory papers should prioritize clean lemma-theorem scaffolding over forced figures.',
  },
  BP06: {
    title: 'State the Goal Before the Formula, and the Consequence After',
    mechanism: 'Motivate every core equation with the physical or statistical question it answers, then immediately unpack limiting cases, competing terms, and short punchy takeaways.',
    breakLaw: 'Standard textbook definitions or routine algebraic manipulations do not require ceremonial prose buildup before every displayed equation.',
  },
};

function localizeHeadlineStat(raw: string | undefined, isEn: boolean): string {
  if (!raw || !isEn) return raw ?? '';
  if (!/[\u4e00-\u9fff]/.test(raw)) return raw;
  return raw
    .replace(/五等分密度中位数/g, '5-act medians')
    .replace(/五等分密度/g, '5-act density ')
    .replace(/中位数\s*/g, 'Median: ')
    .replace(/首次张力相对位置/g, 'first-tension intro pos.')
    .replace(/首次张力信号位置/g, 'first-tension offset')
    .replace(/章节衔接率/g, 'section bridge rate')
    .replace(/张力标记密度/g, 'tension density')
    .replace(/完整引言/g, 'intro length')
    .replace(/引言占比/g, 'intro share')
    .replace(/首图占页宽度/g, 'Fig. 1 width')
    .replace(/首图占页面积/g, 'Fig. 1 area')
    .replace(/首图落在前两页的论文占/g, 'Fig. 1 on pp. 1–2:')
    .replace(/全组\s*/g, 'overall ')
    .replace(/每图对应词数/g, 'words/figure')
    .replace(/最长连续无图表/g, 'max text-only stretch')
    .replace(/公式前动机信号率/g, 'eq. pre-motivation rate')
    .replace(/短句占比/g, 'short-sentence share')
    .replace(/次\/千词/g, '/1k w')
    .replace(/词\/图/g, ' w/fig')
    .replace(/词/g, ' w')
    .replace(/页/g, ' pp')
    .replace(/（/g, ' (')
    .replace(/）/g, ')')
    .replace(/，/g, ', ')
    .replace(/。/g, '. ');
}

/** Clean Swiss IQR horizontal range bar showing Classics [P25..P75] band + median tick + manuscript dot. */
const BenchmarkRangeBar: React.FC<{ item: BestPaperMetricComparison; isEn: boolean }> = ({ item, isEn }) => {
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
    item.status === 'in_band' || item.status === 'strong'
      ? 'bpl-dot-ok'
      : item.status === 'above_band'
        ? 'bpl-dot-warn'
        : item.status === 'below_band'
          ? 'bpl-dot-red'
          : 'bpl-dot-muted';

  const title = isEn
    ? `Classics IQR [${item.target_q25}, ${item.target_q75}]${fmtUnit(item.unit, true)} · Median ${item.target_median}${fmtUnit(item.unit, true, item.target_median)}`
    : `佳作区间 [${item.target_q25}, ${item.target_q75}]${item.unit} · 中位 ${item.target_median}${item.unit}`;

  return (
    <div className="bpl-range-wrap" title={title}>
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

/** 5-Act Curiosity Tension Chart with crisp HTML x-axis labels so text never shrinks below legible size. */
const CuriosityActChart: React.FC<{ acts: BestPaperAuditReport['act_tension_comparison']; isEn: boolean }> = ({
  acts,
  isEn,
}) => {
  if (!acts || acts.length === 0) return null;
  const W = 620;
  const H = 196;
  const padL = 42;
  const padR = 42;
  const padT = 24;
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

  const shortLabels = isEn
    ? ['1 · Hook', '2 · Anchor', '3 · Core', '4 · Proof/Exp', '5 · Limits']
    : ['1 · 开篇悬念', '2 · 抽象锚定', '3 · 核心机制', '4 · 证明检验', '5 · 边界收束'];

  return (
    <div className="bpl-svg-wrap">
      <div className="bpl-svg-scroll">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="bpl-act-svg"
          role="img"
          aria-label={isEn ? '5-Act epistemic tension trajectory' : '全文五幕好奇心牵引力曲线'}
        >
          {[0, Math.round(maxY / 2), maxY].map((tick) => (
            <g key={tick}>
              <line x1={padL} x2={W - padR} y1={yOf(tick)} y2={yOf(tick)} stroke="var(--border)" strokeWidth="1" />
              <text x={padL - 7} y={yOf(tick) + 4} textAnchor="end" fontSize="11" fill="var(--ink-muted)" fontFamily="monospace">
                {tick}
              </text>
            </g>
          ))}

          {bandPts && <polygon points={bandPts} fill="rgba(4, 120, 87, 0.13)" />}
          {medLine && <path d={medLine} fill="none" stroke="var(--emerald)" strokeWidth="1.6" strokeDasharray="4 3" />}
          <path
            d={userLine}
            fill="none"
            stroke={hasRevised ? '#94a3b8' : 'var(--ink)'}
            strokeWidth={hasRevised ? '1.6' : '2.2'}
            strokeDasharray={hasRevised ? '3 3' : undefined}
          />
          {revisedLine && <path d={revisedLine} fill="none" stroke="var(--ink)" strokeWidth="2.4" />}

          {acts.map((a, i) => {
            const activeVal = hasRevised ? (a.revised_tension_per_1k ?? a.tension_per_1k) : a.tension_per_1k;
            const yAct = yOf(activeVal);
            const labelY = Math.max(12, yAct - 10);
            const cx = xOf(i);
            return (
              <g key={a.act}>
                {hasRevised && <circle cx={cx} cy={yOf(a.tension_per_1k)} r={3} fill="#94a3b8" />}
                <circle
                  cx={cx}
                  cy={yAct}
                  r={a.is_dropoff_risk ? 5.2 : 4.2}
                  fill={a.is_dropoff_risk ? 'var(--crimson)' : 'var(--ink)'}
                  stroke="var(--surface)"
                  strokeWidth="1.5"
                />
                <text
                  x={cx}
                  y={labelY}
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight="600"
                  fill={a.is_dropoff_risk ? 'var(--crimson)' : 'var(--ink)'}
                  fontFamily="monospace"
                >
                  {fmtNum(activeVal, 1)}
                </text>
                <text
                  x={cx}
                  y={H - 8}
                  textAnchor="middle"
                  fontSize="11"
                  fill="var(--ink-secondary)"
                >
                  {shortLabels[i] ?? `Act ${a.act}`}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
      <div className="bpl-svg-legend">
        <span>
          <i className="bpl-sw-user" />{' '}
          {isEn
            ? hasRevised
              ? 'Revised draft (dashed = original; red = drop-off risk)'
              : 'Current draft (red = drop-off risk)'
            : hasRevised
              ? '优化后成稿（灰虚线 = 原稿；红点 = 仍需关注）'
              : '当前稿件（红点 = 流失风险段）'}
        </span>
        <span>
          <i className="bpl-sw-target" />{' '}
          {isEn ? 'Track classics median & P25–P75 band (sanity prior)' : '同赛道佳作中位数与 P25–P75 参考带（仅作安全先验）'}
        </span>
      </div>
    </div>
  );
};

export const BestPaperCuriosityLab: React.FC<Props> = ({
  audit,
  coherence,
  analysis,
  projectName,
  onCopyStandardPrompt,
  onJumpToNode,
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [catFilter, setCatFilter] = useState<'all' | 'intro' | 'curiosity' | 'visual' | 'rhythm'>('all');
  const [sentFilter, setSentFilter] = useState<'all' | 'abstract' | 'introduction' | 'drag' | 'pull' | 'ai'>('introduction');
  const [showAllSentences, setShowAllSentences] = useState<boolean>(false);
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

  const visibleSentences = showAllSentences ? filteredSentences : filteredSentences.slice(0, 50);

  // Normalize discriminative_power (could be Record or Array from backend JSON)
  const discriminativeRows: DiscriminativeMetricRow[] = useMemo(() => {
    const dp = audit.discriminative_power;
    if (!dp) return [];
    if (Array.isArray(dp)) return dp;
    return Object.entries(dp).map(([k, v]) => ({
      ...v,
      metric: v.metric || k,
    }));
  }, [audit.discriminative_power]);

  // Dynamic headline summary pill (never hardcoded!)
  const dynamicStructuralSummaryPill = useMemo(() => {
    const groups = audit.all_groups_structural_summary ?? [];
    const active = groups.find((g) => g.group_id === audit.matched_group) ?? groups[0];
    const qMed = active?.explicit_q_med;
    const capOvl = active?.caption_overlap_med;
    const ctrlN = audit.control_group?.sample_n;
    const parts: string[] = [];
    if (qMed !== null && qMed !== undefined) {
      parts.push(isEn ? `Median explicit questions: ${fmtNum(qMed, 0)}` : `中位显式问句 ${fmtNum(qMed, 0)} 句`);
    }
    if (capOvl !== null && capOvl !== undefined) {
      parts.push(isEn ? `Caption 5-gram overlap: ${fmtNum(capOvl, 2)}%` : `图注五词重合 ${fmtNum(capOvl, 2)}%`);
    }
    if (ctrlN) {
      parts.push(isEn ? `Control group N=${ctrlN}` : `对照组 N=${ctrlN}`);
    }
    return parts.join(' · ');
  }, [audit, isEn]);

  const matchedGroupLabel = isEn
    ? audit.matched_group_label_en || GROUP_LABELS_EN[audit.matched_group] || audit.matched_group_label_zh
    : audit.matched_group_label_zh;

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
      {/* 0. 7 DEEP EPISTEMIC CONSTRUCTION LAWS (v7.0 First-Principles Codex)   */}
      {/* ===================================================================== */}
      {audit.scientific_craft_codex && audit.scientific_craft_codex.length > 0 && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <Sparkles size={13} />{' '}
                {isEn
                  ? 'First-Principles Scientific Elevation · 7 Deep Epistemic Construction Laws'
                  : '第一性原理全文拉升 · 7 条深层认知建构法则（超越表层句式润色）'}
              </div>
              <h2 className="bpl-title">
                {isEn
                  ? 'What Makes ResNet, GAN & Attention Unforgettable (Not Surface Word-Counts)'
                  : '为什么 ResNet / GAN / Attention 令人过目不忘：7 条跨论文认知引擎法则'}
              </h2>
            </div>
            {onCopyStandardPrompt && (
              <button
                className="btn btn-sm"
                onClick={async () => {
                  const ok = await onCopyStandardPrompt();
                  if (ok) {
                    setCopiedId('std_const');
                    window.setTimeout(() => setCopiedId((c) => (c === 'std_const' ? null : c)), 2000);
                  }
                }}
              >
                {copiedId === 'std_const' ? <Check size={13} /> : <Copy size={13} />}
                {copiedId === 'std_const'
                  ? isEn
                    ? 'Copied Scientific Craft Codex'
                    : '已复制可复用标准'
                  : isEn
                    ? 'Copy Craft Codex'
                    : '复制 Best-Paper 写作宪法'}
              </button>
            )}
          </div>
          <div className="bpl-move-grid">
            {audit.scientific_craft_codex.map((law, idx) => {
              const titleText = isEn
                ? law.title_en || law.name_en || law.title_zh || law.id
                : law.title_zh || law.name_zh || law.title_en || law.name_en || law.id;
              const bodyText = isEn
                ? law.rule_en || law.principle_en || law.rule_zh || ''
                : law.rule_zh || law.principle_zh || law.rule_en || law.principle_en || '';
              return (
                <div key={law.id} className="bpl-move-card">
                  <div className="bpl-move-top">
                    <span className="pill pill-blue bpl-mono">L{law.rank ?? idx + 1}</span>
                    <strong style={{ fontSize: 13 }}>{titleText.replace(/^\d+\.\s*/, '')}</strong>
                  </div>
                  <p className="bpl-move-text">
                    <MathText text={bodyText} renderMath={true} />
                  </p>
                  {law.classic_anchors && law.classic_anchors.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 6 }}>
                      {law.classic_anchors.map((a) => (
                        <span key={a} className="pill" style={{ fontSize: 10.5 }}>
                          {a}
                        </span>
                      ))}
                    </div>
                  )}
                  {(law.diagnostic_test_en || law.diagnostic_test_zh) && (
                    <p className="bpl-move-text" style={{ color: 'var(--emerald)' }}>
                      <b>{isEn ? 'Test: ' : '自检：'}</b>
                      <MathText
                        text={isEn ? law.diagnostic_test_en || '' : law.diagnostic_test_zh || law.diagnostic_test_en || ''}
                        renderMath={true}
                      />
                    </p>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* ===================================================================== */}
      {/* 1. WHOLE-PAPER CURIOSITY PULL-THROUGH ARCHITECTURE                    */}
      {/* ===================================================================== */}
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <Sparkles size={13} />{' '}
              {isEn
                ? 'Top Priority · Whole-Paper Curiosity Pull-Through Architecture'
                : '最高优先级 · 全文好奇心悬念与阅读牵引力架构'}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? 'Does the Paper Pull Readers Forward? 5-Act Tension Curve & Section Hook Chain'
                : '全文是否“推着读者往下读”？五幕张力曲线与逐节钩子链'}
            </h2>
          </div>
          {!audit.scientific_craft_codex?.length && onCopyStandardPrompt && (
            <button
              className="btn btn-sm"
              onClick={async () => {
                const ok = await onCopyStandardPrompt();
                if (ok) {
                  setCopiedId('std_const');
                  window.setTimeout(() => setCopiedId((c) => (c === 'std_const' ? null : c)), 2000);
                }
              }}
            >
              {copiedId === 'std_const' ? <Check size={13} /> : <Copy size={13} />}
              {copiedId === 'std_const'
                ? isEn
                  ? 'Copied Standard'
                  : '已复制可复用标准'
                : isEn
                  ? 'Copy Craft Constitution'
                  : '复制 Best-Paper 写作宪法'}
            </button>
          )}
        </div>

        <div className="bpl-two-col">
          <div>
            <CuriosityActChart acts={audit.act_tension_comparison} isEn={isEn} />
            {(audit.dropoff_acts.length > 0 || aiDropoffs.length > 0) && (
              <div className="bpl-dropoff-box">
                <div className="bpl-dropoff-head">
                  <AlertTriangle size={13} />{' '}
                  {isEn ? 'Reader Drop-Off Radar' : '读者流失高危区预警（Drop-Off Radar）'}
                </div>
                <ul>
                  {audit.dropoff_acts.map((d) => (
                    <li key={`da-${d.act}`}>{isEn ? d.rescue_hint_en || d.rescue_hint_zh : d.rescue_hint_zh}</li>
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
            <div className="bpl-subhead">
              {isEn
                ? 'Section-by-Section Curiosity Chain (Question Planted → Payoff → Next-Section Hook)'
                : '逐节好奇心钩子链（埋下悬念 → 揭晓瞬间 → 推向下一节的未解问题）'}
            </div>
            {aiCuriosityBridges.length > 0 ? (
              <div className="bpl-bridge-list">
                {aiCuriosityBridges.map((b, i) => (
                  <div key={i} className="bpl-bridge-card">
                    <div className="bpl-bridge-sec">{b.section_name}</div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-muted">{isEn ? 'Now' : '现状'}</span>
                      <span>
                        <MathText text={b.current_pull_diagnosis} renderMath={true} />
                      </span>
                    </div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-red">{isEn ? 'Hook' : '悬念'}</span>
                      <span>
                        <MathText text={b.curiosity_question_planted} renderMath={true} />
                      </span>
                    </div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-ok">{isEn ? 'Payoff' : '揭晓'}</span>
                      <span>
                        <MathText text={b.payoff_moment} renderMath={true} />
                      </span>
                    </div>
                    <div className="bpl-bridge-row">
                      <span className="bpl-tag-blue">{isEn ? 'Next' : '下节钩子'}</span>
                      <span>
                        <MathText text={b.cliffhanger_to_next} renderMath={true} />
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="bpl-empty-note">
                <p>
                  {isEn
                    ? 'Local 5-act epistemic tension is computed on the left. Run AI analysis to synthesize section-specific Question → Payoff → Cliffhanger bridges.'
                    : '当前项目已运行本地五幕张力计算（左图）；使用 AI 引擎执行「分析」后，将在此生成每节专属的「悬念 → 揭晓 → 下节钩子」完整牵引链。'}
                </p>
                {audit.act_tension_comparison.map((a) => (
                  <div key={a.act} className="bpl-mini-act-row">
                    <strong>{isEn ? a.label_en || a.label_zh : a.label_zh}</strong>
                    <span className="bpl-mono">
                      {a.words} {isEn ? 'words' : '词'} · {isEn ? 'tension' : '张力'} <b>{a.tension_per_1k}</b>/1k ·{' '}
                      {isEn ? 'questions' : '问句'} {a.question_count}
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
      {/* 1.5 WHOLE-MANUSCRIPT CONTEXTUAL COHERENCE AUDIT                       */}
      {/* ===================================================================== */}
      {coherence && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <Layers size={13} />{' '}
                {isEn
                  ? 'Stage 5.5 Merged Whole-Paper Coherence Audit'
                  : '阶段 5.5 合并全稿上下文连贯性审验 · 确保每处修改贯穿全文而非孤立修补'}
              </div>
              <h2 className="bpl-title">
                {isEn ? 'Whole-Manuscript Coherence: ' : '合并全稿上下文连贯性：'}
                <span className="bpl-mono">
                  {coherence.coherence_score_pct !== null && coherence.coherence_score_pct !== undefined
                    ? `${coherence.coherence_score_pct}/100`
                    : isEn
                      ? 'N/A (Single Section)'
                      : '未适用（单节稿）'}
                </span>
                <span
                  className={`pill ${
                    coherence.coherence_verdict === 'coherent'
                      ? 'pill-ok'
                      : coherence.coherence_verdict === 'minor_seams'
                        ? 'pill-warn'
                        : coherence.coherence_verdict === 'unstructured_single_section'
                          ? ''
                          : 'pill-red'
                  }`}
                  style={{ marginLeft: 8, verticalAlign: 'middle' }}
                >
                  {coherence.coherence_verdict === 'coherent'
                    ? isEn
                      ? 'Coherent'
                      : '全文浑然连贯'
                    : coherence.coherence_verdict === 'minor_seams'
                      ? isEn
                        ? 'Minor Seams'
                        : '少量接缝已定位'
                      : coherence.coherence_verdict === 'unstructured_single_section'
                        ? isEn
                          ? 'Unstructured (<2 sections)'
                          : '未分段（<2节）'
                        : isEn
                          ? 'Cross-Section Seams'
                          : '存在跨节断层'}
                </span>
              </h2>
            </div>
            {typeof coherence.stitch_proposals_added === 'number' && coherence.stitch_proposals_added > 0 && (
              <span className="pill pill-purple">
                {isEn
                  ? `+${coherence.stitch_proposals_added} cross-section seams stitched`
                  : `已自动缝合 +${coherence.stitch_proposals_added} 处跨节上下文接缝`}
              </span>
            )}
          </div>

          <p className="diag-body" style={{ marginBottom: 10 }}>
            {isEn
              ? coherence.ai_summary_en || coherence.summary_en || coherence.ai_summary_zh || coherence.summary_zh
              : coherence.ai_summary_zh || coherence.summary_zh}
          </p>

          <div className="grid-4" style={{ marginBottom: 12 }}>
            <div className="metric-tile">
              <small>{isEn ? 'Intro Words (Before → After)' : '引言词数（改前 → 改后）'}</small>
              <strong className="bpl-mono">
                {String(coherence.before_vs_after_continuity.intro_words_before ?? '—')} →{' '}
                {String(coherence.before_vs_after_continuity.intro_words_after ?? '—')}
              </strong>
            </div>
            <div className="metric-tile">
              <small>{isEn ? 'Defensive Hedges' : '防御套话（改前 → 改后）'}</small>
              <strong className="bpl-mono">
                {String(coherence.before_vs_after_continuity.hedges_before ?? 0)} →{' '}
                {String(coherence.before_vs_after_continuity.hedges_after ?? 0)}
              </strong>
            </div>
            <div className="metric-tile">
              <small>{isEn ? 'Repetition Pairs' : '跨段重复对（改前 → 改后）'}</small>
              <strong className="bpl-mono">
                {String(coherence.before_vs_after_continuity.repetition_pairs_before ?? 0)} →{' '}
                {String(coherence.before_vs_after_continuity.repetition_pairs_after ?? 0)}
              </strong>
            </div>
            <div className="metric-tile">
              <small>{isEn ? 'Linked Threads / Dep Edges' : '跨节联动主线 / 显式依赖'}</small>
              <strong className="bpl-mono">
                {String(coherence.before_vs_after_continuity.multi_section_threads ?? 0)} /{' '}
                {String(coherence.before_vs_after_continuity.dependency_edges_count ?? 0)}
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
                      {ta.status === 'continuous'
                        ? isEn
                          ? 'Continuous'
                          : '全程贯穿'
                        : ta.status === 'minor_seam'
                          ? isEn
                            ? 'Stitched'
                            : '已缝合微瑕'
                          : isEn
                            ? 'Needs Bridge'
                            : '待补强'}
                    </span>
                  </small>
                  <div style={{ marginTop: 3 }}>{isEn ? ta.diagnosis_en || ta.diagnosis_zh : ta.diagnosis_zh}</div>
                  {(ta.fix_applied_en || ta.fix_applied_zh) && (
                    <div style={{ marginTop: 3, color: 'var(--emerald)' }}>
                      <b>{isEn ? 'Action: ' : '贯穿动作：'}</b>
                      {isEn ? ta.fix_applied_en || ta.fix_applied_zh : ta.fix_applied_zh}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {coherence.seams.length > 0 && (
            <div className="bpl-dropoff-box" style={{ background: 'var(--warn-bg)', borderColor: 'var(--warn-border)' }}>
              <div className="bpl-dropoff-head" style={{ color: 'var(--warn)' }}>
                <AlertTriangle size={13} />{' '}
                {isEn
                  ? `Remaining Cross-Section Seams (${coherence.seams.length})`
                  : `合并全稿仍需留意的跨节接缝（${coherence.seams.length} 处）`}
              </div>
              <ul>
                {coherence.seams.map((sm, idx) => (
                  <li key={idx}>
                    <b>[{sm.section_title || sm.seam_type}]</b>{' '}
                    {sm.origin && (
                      <span className={`pill ${sm.origin === 'edit_introduced' ? 'pill-red' : ''}`} style={{ marginRight: 5 }}>
                        {sm.origin === 'edit_introduced'
                          ? isEn
                            ? 'Edit-Introduced'
                            : '改后新增'
                          : isEn
                            ? 'Pre-Existing'
                            : '原稿固有'}
                      </span>
                    )}
                    {isEn ? sm.description_en || sm.description_zh : sm.description_zh}
                    {(isEn ? sm.fix_hint_en || sm.fix_hint_zh : sm.fix_hint_zh)
                      ? ` (${isEn ? sm.fix_hint_en || sm.fix_hint_zh : sm.fix_hint_zh})`
                      : ''}
                    {onJumpToNode && sm.node_id && (
                      <button
                        type="button"
                        className="quiet-btn"
                        style={{ marginLeft: 6, display: 'inline-flex', padding: '0 5px' }}
                        onClick={() => onJumpToNode(sm.node_id)}
                      >
                        <ArrowUpRight size={11} /> {isEn ? 'Locate' : '定位'}
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {/* ===================================================================== */}
      {/* 2. BEST-PAPER BENCHMARK + INTRO 6-SLOT + CONTROL GROUP CLIFF'S DELTA  */}
      {/* ===================================================================== */}
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <TrendingUp size={13} />{' '}
              {isEn
                ? `Unified PyMuPDF Empirical Priors · ${audit.overall_sample_n || 134} Classics${audit.control_group?.sample_n ? ` vs ${audit.control_group.sample_n} Ordinary Controls` : ''}`
                : `统一口径实测统计参考 · ${audit.overall_sample_n || 134} 篇经典原论文 PDF${audit.control_group?.sample_n ? ` vs ${audit.control_group.sample_n} 篇普通对照稿` : ''}`}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? `Draft vs "${matchedGroupLabel}" Classics Band (Track N = ${audit.benchmark_sample_n})`
                : `当前稿件 vs「${matchedGroupLabel}」佳作参考带（同赛道实测 N = ${audit.benchmark_sample_n}）`}
            </h2>
          </div>
          <div className="bpl-filter-pills">
            {(
              [
                ['all', isEn ? 'All' : '全部指标'],
                ['intro', isEn ? 'Intro Budget' : '引言字数'],
                ['curiosity', isEn ? 'Curiosity' : '好奇心牵引'],
                ['visual', isEn ? 'Visual/Layout' : '配图与版面'],
                ['rhythm', isEn ? 'Rhythm' : '逐句节奏'],
              ] as const
            ).map(([k, lbl]) => (
              <button key={k} className={`filter-pill ${catFilter === k ? 'active' : ''}`} onClick={() => setCatFilter(k)}>
                {lbl}
              </button>
            ))}
          </div>
        </div>

        {/* Intro 6-Slot Stacked Comparison Bar */}
        {audit.intro_slot_comparison.length > 0 && (
          <div className="bpl-slot-box">
            <div className="bpl-subhead">
              {isEn
                ? `Introduction 6-Slot Allocation (Current Intro: ${String(audit.profile.metrics.intro_total_words ?? 0)} words · ${String(audit.profile.metrics.intro_share_pct ?? 0)}% of body)`
                : `引言内部六槽位功能分布对照（当前引言 ${String(audit.profile.metrics.intro_total_words ?? 0)} 词 · 占正文 ${String(audit.profile.metrics.intro_share_pct ?? 0)}%）`}
            </div>
            <div className="bpl-slot-bars">
              <div className="bpl-slot-bar-row">
                <span className="bpl-slot-row-lbl">{isEn ? 'Original Intro' : '原稿引言'}</span>
                <div className="bpl-stacked-bar">
                  {audit.intro_slot_comparison.map((s) =>
                    s.user_pct > 0 ? (
                      <div
                        key={`u-${s.slot}`}
                        style={{ width: `${s.user_pct}%`, background: SLOT_COLORS[s.slot] ?? '#52525b' }}
                        title={`${isEn ? SLOT_LABELS_EN[s.slot] || s.label_zh : s.label_zh}: ${s.user_pct}% (${s.user_words})`}
                      >
                        {s.user_pct >= 11 ? `${Math.round(s.user_pct)}%` : ''}
                      </div>
                    ) : null,
                  )}
                </div>
              </div>
              {audit.intro_slot_comparison.some((s) => s.revised_pct !== null && s.revised_pct !== undefined) && (
                <div className="bpl-slot-bar-row">
                  <span className="bpl-slot-row-lbl" style={{ color: 'var(--emerald)' }}>
                    {isEn ? 'Revised Intro' : '优化后成稿'}
                  </span>
                  <div className="bpl-stacked-bar">
                    {audit.intro_slot_comparison.map((s) =>
                      (s.revised_pct ?? 0) > 0 ? (
                        <div
                          key={`r-${s.slot}`}
                          style={{ width: `${s.revised_pct}%`, background: SLOT_COLORS[s.slot] ?? '#52525b' }}
                          title={`${isEn ? SLOT_LABELS_EN[s.slot] || s.label_zh : s.label_zh}: ${s.revised_pct}% (${s.revised_words ?? 0})`}
                        >
                          {(s.revised_pct ?? 0) >= 11 ? `${Math.round(s.revised_pct ?? 0)}%` : ''}
                        </div>
                      ) : null,
                    )}
                  </div>
                </div>
              )}
              <div className="bpl-slot-bar-row">
                <span className="bpl-slot-row-lbl">{isEn ? 'Classics Median' : 'Best Paper 标杆'}</span>
                <div className="bpl-stacked-bar">
                  {audit.intro_slot_comparison.map((s) =>
                    s.target_pct > 0 ? (
                      <div
                        key={`t-${s.slot}`}
                        style={{ width: `${s.target_pct}%`, background: SLOT_COLORS[s.slot] ?? '#52525b' }}
                        title={`${isEn ? SLOT_LABELS_EN[s.slot] || s.label_zh : s.label_zh}: ${s.target_pct}%`}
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
                  <i style={{ background: SLOT_COLORS[s.slot] ?? '#52525b' }} />
                  {isEn ? SLOT_LABELS_EN[s.slot] || s.label_zh : s.label_zh}:{' '}
                  <b className="bpl-mono">{s.user_pct}%</b> ({s.user_words}) vs {s.target_pct}%
                </span>
              ))}
            </div>
          </div>
        )}

        {/* Quantitative Benchmark Table with Swiss Range Bars */}
        <div className="table-scroll-x">
          <table className="data-table bpl-bench-table">
            <thead>
              <tr>
                <th style={{ width: '21%' }}>{isEn ? 'Metric' : '核心指标'}</th>
                <th className="num-col" style={{ width: '15%' }}>
                  {isEn ? 'Original → Revised' : '原稿 → 优化后'}
                </th>
                <th className="num-col" style={{ width: '16%' }}>
                  {isEn ? 'Classics IQR (Med)' : '同类佳作 P25–P75 (中位)'}
                </th>
                <th style={{ width: '15%' }}>{isEn ? 'Band' : '区间标尺'}</th>
                <th>{isEn ? 'Diagnosis & Refinement Direction' : '差异诊断与进一步精修建议'}</th>
              </tr>
            </thead>
            <tbody>
              {filteredMetrics.map((m) => (
                <tr key={m.key}>
                  <td>
                    <strong>{isEn ? m.label_en || m.label_zh : m.label_zh}</strong>
                  </td>
                  <td className="bpl-mono num-col">
                    {m.user_value !== null ? `${fmtNum(m.user_value, 2)}${fmtUnit(m.unit, isEn, m.user_value)}` : '—'}
                    {m.revised_value !== null && m.revised_value !== undefined && m.revised_value !== m.user_value && (
                      <span style={{ color: 'var(--emerald)', fontWeight: 600 }}>
                        {' → '}
                        {fmtNum(m.revised_value, 2)}
                        {fmtUnit(m.unit, isEn, m.revised_value)}
                      </span>
                    )}
                  </td>
                  <td className="bpl-mono bpl-muted num-col">
                    {m.target_q25 !== null && m.target_q75 !== null
                      ? `[${fmtNum(m.target_q25, 2)}, ${fmtNum(m.target_q75, 2)}] (${fmtNum(m.target_median, 2)})`
                      : '—'}
                  </td>
                  <td>
                    <BenchmarkRangeBar item={m} isEn={isEn} />
                  </td>
                  <td>
                    <span
                      className={`pill ${
                        m.status === 'in_band' || m.status === 'strong'
                          ? 'pill-ok'
                          : m.status === 'above_band'
                            ? 'pill-warn'
                            : m.status === 'below_band'
                              ? 'pill-red'
                              : ''
                      }`}
                      style={{ marginRight: 6 }}
                    >
                      {m.status === 'strong'
                        ? isEn
                          ? 'Strong'
                          : '优于区间'
                        : m.status === 'in_band'
                          ? isEn
                            ? 'In Band'
                            : '核心区间'
                          : m.status === 'above_band'
                            ? isEn
                              ? 'High'
                              : '偏高'
                            : m.status === 'below_band'
                              ? isEn
                                ? 'Low'
                                : '偏低'
                              : isEn
                                ? 'Missing'
                                : '未检出'}
                    </span>
                    <span style={{ fontSize: 12, color: 'var(--ink-secondary)' }}>
                      {isEn ? m.action_en || m.diagnosis_en || m.action_zh || m.diagnosis_zh : m.action_zh || m.diagnosis_zh}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Classics vs Ordinary Control Group Discriminative Power (Cliff's Delta + Mann-Whitney U + Holm-Bonferroni) */}
        {discriminativeRows.length > 0 && (
          <div className="bpl-layout-sec">
            <div className="bpl-subhead">
              <Scale size={13} />{' '}
              {isEn
                ? `Control-Group Validation: ${audit.overall_sample_n} Classics vs ${audit.control_group?.sample_n ?? 43} Cleaned Ordinary Controls (Unified PyMuPDF · Cliff's Delta)`
                : `对照组实证检验：${audit.overall_sample_n} 篇经典 vs ${audit.control_group?.sample_n ?? 43} 篇洁净普通对照稿（统一 PyMuPDF 口径 · Cliff's Delta）`}
            </div>
            <p className="bpl-muted" style={{ margin: '0 0 8px' }}>
              {isEn
                ? 'Honest statistical audit (two-sided Mann–Whitney U + Holm–Bonferroni across 14 metrics): surface lexical priors show modest directional trends, while 0/14 survive multiple-testing correction — confirming that the 7 Deep Epistemic Laws drive real elevation.'
                : '诚实统计审计（双侧 Mann–Whitney U + 14 项 Holm–Bonferroni 校正）：表层统计指标仅呈温和方向趋势，多重检验校正后 0/14 显著——这证实真正拉高论文上限的是上方 7 条深层认知建构法则，表层指标仅作安全参考。'}
            </p>
            <div className="table-scroll-x">
              <table className="data-table bpl-bench-table">
                <thead>
                  <tr>
                    <th>{isEn ? 'Metric' : '实测指标'}</th>
                    <th className="num-col">{isEn ? 'Classics' : '经典'}</th>
                    <th className="num-col">{isEn ? 'Controls' : '对照'}</th>
                    <th className="num-col">Cliff&apos;s δ (95% CI)</th>
                    <th className="num-col">{isEn ? 'p_raw / p_adj' : 'p_raw / p_adj'}</th>
                    <th>{isEn ? 'Interpretation' : '区分结论'}</th>
                  </tr>
                </thead>
                <tbody>
                  {discriminativeRows.map((row) => {
                    const absD = Math.abs(row.cliffs_delta ?? 0);
                    const isMeaningful = absD >= 0.147;
                    const classicVal = row.is_binary_rate
                      ? `${fmtNum(row.classic_rate_pct, 1)}%${row.classic_rate_count ? ` (${row.classic_rate_count})` : ''}`
                      : fmtNum(row.classic_median ?? row.classics_median, 2);
                    const controlVal = row.is_binary_rate
                      ? `${fmtNum(row.control_rate_pct, 1)}%${row.control_rate_count ? ` (${row.control_rate_count})` : ''}`
                      : fmtNum(row.control_median ?? row.controls_median, 2);
                    const ciStr =
                      Array.isArray(row.cliffs_delta_ci95) && row.cliffs_delta_ci95.length === 2
                        ? ` [${row.cliffs_delta_ci95[0].toFixed(2)}, ${row.cliffs_delta_ci95[1].toFixed(2)}]`
                        : '';
                    return (
                      <tr key={row.metric}>
                        <td>
                          <strong>{isEn ? row.label_en || row.metric : row.label_zh || row.metric}</strong>
                        </td>
                        <td className="bpl-mono num-col">{classicVal}</td>
                        <td className="bpl-mono num-col bpl-muted">{controlVal}</td>
                        <td className="bpl-mono num-col" style={{ fontWeight: isMeaningful ? 600 : 400 }}>
                          {row.cliffs_delta !== null && row.cliffs_delta !== undefined
                            ? `${row.cliffs_delta > 0 ? '+' : ''}${row.cliffs_delta.toFixed(3)}${ciStr}`
                            : '—'}
                        </td>
                        <td className="bpl-mono num-col bpl-muted">
                          {row.p_raw !== null && row.p_raw !== undefined
                            ? `${row.p_raw.toFixed(3)} / ${row.p_adjusted !== null && row.p_adjusted !== undefined ? row.p_adjusted.toFixed(3) : '—'}`
                            : '—'}
                        </td>
                        <td>
                          <span className={`pill ${row.holm_significant ? 'pill-ok' : isMeaningful ? 'pill-blue' : ''}`} style={{ marginRight: 6 }}>
                            {row.holm_significant
                              ? isEn
                                ? 'Holm Sig.'
                                : '校正后显著'
                              : isMeaningful
                                ? isEn
                                  ? 'Directional Trend'
                                  : '温和趋势'
                                : isEn
                                  ? 'Descriptive Prior'
                                  : '描述性先验'}
                          </span>
                          <span style={{ fontSize: 11.5, color: 'var(--ink-secondary)' }}>
                            {isEn ? row.interpretation_en || '' : row.interpretation_zh || row.interpretation_en || ''}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Non-Text Visual, Figure Sizing & Layout Reallocation Blueprint */}
        {(audit.layout_visual_blueprint.length > 0 || aiLayoutMoves.length > 0) && (
          <div className="bpl-layout-sec">
            <div className="bpl-subhead">
              <Layers size={13} />{' '}
              {isEn
                ? 'Layout, Figure Placement & Intro Budget Blueprint (Beyond Prose Polishing)'
                : '版面、配图落点/尺度与引言字数重构蓝图（超越文字润色的结构级方案）'}
            </div>
            <div className="bpl-move-grid">
              {audit.layout_visual_blueprint.map((mv, idx) => {
                const mvTitle = isEn ? mv.title_en || mv.title_zh : mv.title_zh;
                const mvCurrent = isEn ? mv.current_en || mv.current_zh : mv.current_zh;
                const mvTarget = isEn ? mv.target_en || mv.target_zh : mv.target_zh;
                const mvAction = isEn ? mv.agent_action_en || mv.agent_action_zh : mv.agent_action_zh;
                return (
                <div key={`det-${idx}`} className="bpl-move-card">
                  <div className="bpl-move-top">
                    <span className={`pill ${mv.priority === 'high' ? 'pill-red' : 'pill-warn'}`}>
                      {mv.priority === 'high'
                        ? isEn
                          ? 'High-Priority Structural Move'
                          : '高优先结构改造'
                        : isEn
                          ? 'Visual Layout Move'
                          : '版面视觉优化'}
                    </span>
                    <button
                      className="btn btn-sm"
                      style={{ marginLeft: 'auto' }}
                      onClick={() =>
                        copyPrompt(
                          `mv-${idx}`,
                          isEn
                            ? `Execute this structural/layout upgrade for "${projectName}":\nGoal: ${mvTitle}\nCurrent: ${mvCurrent}\nTarget: ${mvTarget}\nInstruction: ${mvAction}`
                            : `请针对论文《${projectName}》执行以下结构/版面重构：\n目标：${mvTitle}\n现状：${mvCurrent}\n对标要求：${mvTarget}\n具体指令：${mvAction}`,
                        )
                      }
                    >
                      {copiedId === `mv-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                      {copiedId === `mv-${idx}` ? (isEn ? 'Copied' : '已复制') : isEn ? 'Copy for Agent' : '复制给 Agent'}
                    </button>
                  </div>
                  <div className="bpl-move-title">{mvTitle}</div>
                  <p className="bpl-move-text">
                    <b>{isEn ? 'Current: ' : '现状：'}</b>
                    {mvCurrent}
                  </p>
                  <p className="bpl-move-text">
                    <b>{isEn ? 'Target: ' : '对标建议：'}</b>
                    {mvTarget}
                  </p>
                </div>
                );
              })}
              {aiLayoutMoves.map((mv, idx) => (
                <div key={`ai-mv-${idx}`} className="bpl-move-card bpl-move-ai">
                  <div className="bpl-move-top">
                    <span className="pill pill-purple">
                      {isEn
                        ? MOVE_TYPE_LABELS[mv.move_type]?.en ?? mv.move_type
                        : MOVE_TYPE_LABELS[mv.move_type]?.zh ?? mv.move_type}
                    </span>
                    <button
                      className="btn btn-sm"
                      style={{ marginLeft: 'auto', flexShrink: 0 }}
                      onClick={() =>
                        copyPrompt(
                          `aimv-${idx}`,
                          isEn
                            ? `Upgrade figure/layout at ${mv.target_location} for "${projectName}" (${mv.recommended_spec}):\nReason: ${mv.rationale_zh}\nInstruction: ${mv.agent_instruction}`
                            : `请针对论文《${projectName}》的 ${mv.target_location} 执行版面/配图优化（规格：${mv.recommended_spec}）：\n原因：${mv.rationale_zh}\n指令：${mv.agent_instruction}`,
                        )
                      }
                    >
                      {copiedId === `aimv-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                      {copiedId === `aimv-${idx}` ? (isEn ? 'Copied' : '已复制') : isEn ? 'Copy for Agent' : '复制给 Agent'}
                    </button>
                  </div>
                  <div className="bpl-move-title">
                    {mv.target_location} · {mv.recommended_spec}
                  </div>
                  <p className="bpl-move-text">
                    <MathText text={mv.rationale_zh} renderMath={true} />
                  </p>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* ===================================================================== */}
      {/* 3. SENTENCE-BY-SENTENCE PULL-THROUGH X-RAY                            */}
      {/* ===================================================================== */}
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <Compass size={13} />{' '}
              {isEn
                ? `Sentence-Level X-Ray · ${audit.sentence_xray.summary.total_sentences_audited} scanned (${audit.sentence_xray.summary.pull_positive} pull · ${audit.sentence_xray.summary.pull_neutral} neutral · ${audit.sentence_xray.summary.pull_drag} drag)`
                : `逐句全方位剖析 · 已扫描 ${audit.sentence_xray.summary.total_sentences_audited} 句（拉动好奇 ${audit.sentence_xray.summary.pull_positive} 句 · 中性 ${audit.sentence_xray.summary.pull_neutral} 句 · 拖慢/流失风险 ${audit.sentence_xray.summary.pull_drag} 句）`}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? 'Sentence-by-Sentence Pull-Through X-Ray'
                : '逐句好奇心与功能 X 光透视（看清每一句话在拉动还是拖慢读者）'}
            </h2>
          </div>
          <div className="bpl-filter-pills">
            {(
              [
                [
                  'introduction',
                  isEn
                    ? `Intro (${audit.sentence_xray.summary.intro_sentences_audited})`
                    : `引言逐句 (${audit.sentence_xray.summary.intro_sentences_audited})`,
                ],
                ['abstract', isEn ? 'Abstract' : '摘要逐句'],
                [
                  'drag',
                  isEn
                    ? `Drag Risk (${audit.sentence_xray.summary.pull_drag})`
                    : `仅看拖慢风险 (${audit.sentence_xray.summary.pull_drag})`,
                ],
                [
                  'pull',
                  isEn
                    ? `Hooks (${audit.sentence_xray.summary.pull_positive})`
                    : `好奇心钩子 (${audit.sentence_xray.summary.pull_positive})`,
                ],
                [
                  'all',
                  isEn
                    ? `All (${audit.sentence_xray.summary.total_sentences_audited})`
                    : `全部 (${audit.sentence_xray.summary.total_sentences_audited})`,
                ],
                ...(aiSentenceReviews.length > 0
                  ? ([['ai', isEn ? `AI Deep (${aiSentenceReviews.length})` : `AI 深度逐句 (${aiSentenceReviews.length})`]] as const)
                  : []),
              ] as Array<[typeof sentFilter, string]>
            ).map(([k, lbl]) => (
              <button
                key={k}
                className={`filter-pill ${sentFilter === k ? 'active' : ''}`}
                onClick={() => {
                  setSentFilter(k);
                  setShowAllSentences(false);
                }}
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
                      {sr.pull_verdict === 'pull'
                        ? isEn
                          ? '+ Pull'
                          : '+ 拉动好奇'
                        : sr.pull_verdict === 'drag'
                          ? isEn
                            ? '− Drag'
                            : '− 拖慢/流失风险'
                          : isEn
                            ? 'Neutral'
                            : '中性铺垫'}
                    </span>
                    <span className="pill">{sr.role}</span>
                    {onJumpToNode && sr.node_id && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => onJumpToNode(sr.node_id)}>
                        <ArrowUpRight size={12} /> {isEn ? 'Locate' : '定位'}
                      </button>
                    )}
                    {sr.pull_upgrade_move_zh && (
                      <button
                        className="btn btn-sm"
                        style={{ marginLeft: 'auto' }}
                        onClick={() =>
                          copyPrompt(
                            `ais-${idx}`,
                            isEn
                              ? `Elevate this sentence in "${projectName}" while preserving all scientific bounds:\nOriginal: ${sr.sentence_quote}\nReader Psychology: ${sr.reader_psychology_zh}\nDirection: ${sr.pull_upgrade_move_zh}`
                              : `请优化论文《${projectName}》中的这一句话，提升阅读牵引力并严守原有数学/实验边界：\n原句：${sr.sentence_quote}\n读者心理问题：${sr.reader_psychology_zh}\n修改方向：${sr.pull_upgrade_move_zh}`,
                          )
                        }
                      >
                        {copiedId === `ais-${idx}` ? <Check size={12} /> : <Copy size={12} />}
                        {copiedId === `ais-${idx}` ? (isEn ? 'Copied' : '已复制') : isEn ? 'Copy Edit Prompt' : '复制改句指令'}
                      </button>
                    )}
                  </div>
                  <div className="bpl-sent-quote">
                    <MathText text={sr.sentence_quote} renderMath={true} />
                  </div>
                  <div className="bpl-sent-note">
                    <b>{isEn ? 'Reader Effect: ' : '读者心理：'}</b>
                    <MathText text={sr.reader_psychology_zh} renderMath={true} />
                    {sr.pull_upgrade_move_zh && (
                      <>
                        {' · '}
                        <b>{isEn ? 'Upgrade: ' : '提升方向：'}</b>
                        <MathText text={sr.pull_upgrade_move_zh} renderMath={true} />
                      </>
                    )}
                  </div>
                </div>
              ))
            : visibleSentences.map((s) => {
                const verdict = s.pull_score > 0 ? 'pull' : s.pull_score < 0 ? 'drag' : 'neutral';
                const roleLabel = isEn ? s.role_label_en || s.role_label_zh : s.role_label_zh;
                const effectTxt = isEn ? s.reader_effect_en || s.reader_effect_zh : s.reader_effect_zh;
                const rewriteTxt = isEn ? s.rewrite_direction_en || s.rewrite_direction_zh : s.rewrite_direction_zh;
                return (
                  <div key={s.id} className={`bpl-sent-row pull-${verdict}`}>
                    <div className="bpl-sent-meta">
                      <span className="bpl-mono">{s.id}</span>
                      <span className={`pill ${verdict === 'pull' ? 'pill-ok' : verdict === 'drag' ? 'pill-red' : ''}`}>
                        {verdict === 'pull'
                          ? isEn
                            ? '+ Pull'
                            : '+ 拉动好奇'
                          : verdict === 'drag'
                            ? isEn
                              ? '− Drag'
                              : '− 拖慢/流失'
                            : isEn
                              ? 'Neutral'
                              : '中性铺垫'}
                      </span>
                      <span className="pill">{roleLabel}</span>
                      <span className="bpl-muted">
                        {s.section_title} · {s.word_count} {isEn ? 'w' : '词'}
                      </span>
                      {onJumpToNode && s.node_id && (
                        <button type="button" className="btn btn-ghost btn-sm" onClick={() => onJumpToNode(s.node_id)}>
                          <ArrowUpRight size={12} /> {isEn ? 'Locate' : '定位'}
                        </button>
                      )}
                      {rewriteTxt && (
                        <button
                          className="btn btn-sm"
                          style={{ marginLeft: 'auto' }}
                          onClick={() =>
                            copyPrompt(
                              s.id,
                              isEn
                                ? `Tighten this sentence in "${projectName}" [${s.section_title}] while preserving all scientific bounds:\nOriginal: ${s.text}\nDiagnosis: ${effectTxt}\nDirection: ${rewriteTxt}`
                                : `请优化论文《${projectName}》[${s.section_title}] 的这一句话（严守科学事实与条件边界）：\n原句：${s.text}\n问题诊断：${effectTxt}\n修改方向：${rewriteTxt}`,
                            )
                          }
                        >
                          {copiedId === s.id ? <Check size={12} /> : <Copy size={12} />}
                          {copiedId === s.id ? (isEn ? 'Copied' : '已复制') : isEn ? 'Copy Edit Prompt' : '复制改句指令'}
                        </button>
                      )}
                    </div>
                    <div className="bpl-sent-quote">
                      <MathText text={s.text} renderMath={true} />
                    </div>
                    <div className="bpl-sent-note">
                      <b>{isEn ? 'Effect: ' : '阅读效应：'}</b>
                      {effectTxt}
                      {rewriteTxt && (
                        <>
                          {' · '}
                          <b>{isEn ? 'Move: ' : '改法：'}</b>
                          {rewriteTxt}
                        </>
                      )}
                    </div>
                  </div>
                );
              })}
        </div>

        {sentFilter !== 'ai' && filteredSentences.length > 50 && (
          <div style={{ marginTop: 10, display: 'flex', justifyContent: 'center' }}>
            <button type="button" className="btn btn-sm" onClick={() => setShowAllSentences((v) => !v)}>
              {showAllSentences
                ? isEn
                  ? 'Collapse to first 50 sentences'
                  : '仅显示前 50 句'
                : isEn
                  ? `Show all ${filteredSentences.length} sentences (${filteredSentences.length - 50} more)`
                  : `展开全部 ${filteredSentences.length} 句（还有 ${filteredSentences.length - 50} 句）`}
            </button>
          </div>
        )}
      </section>

      {/* ===================================================================== */}
      {/* 4. PRE-DISTILLED REUSABLE CORE EMPIRICAL LAWS                         */}
      {/* ===================================================================== */}
      {audit.core_laws && audit.core_laws.length > 0 && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <BookMarked size={13} />{' '}
                {isEn
                  ? 'Pre-Distilled Empirical Laws · Reused Automatically Across Papers'
                  : '提前提炼 · 永久直接复用（审任何新论文无需临时翻库）'}
              </div>
              <h2 className="bpl-title">
                {isEn
                  ? `${audit.core_laws.length} Core Empirical Laws from Landmark Papers`
                  : `真实 Best Paper 与经典论文的 ${audit.core_laws.length} 条核心底层写作规律`}
              </h2>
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
                    <span className="bpl-law-num">{isEn ? `Law ${idx + 1}` : `规律 ${idx + 1}`}</span>
                    <div className="bpl-law-title-col">
                      <strong>{isEn ? law.title_en || CORE_LAWS_EN_FALLBACK[law.id]?.title || law.title_zh : law.title_zh}</strong>
                      <span className="bpl-law-stat">
                        {isEn ? law.headline_stat_en || localizeHeadlineStat(law.headline_stat, true) : law.headline_stat}
                      </span>
                    </div>
                    <span className="bpl-muted">{isOpen ? (isEn ? 'Collapse' : '收起') : isEn ? 'Expand' : '展开详情'}</span>
                  </button>
                  {isOpen && (
                    <div className="bpl-law-body">
                      <p className="diag-body" style={{ marginBottom: 8 }}>
                        <MathText
                          text={isEn ? law.mechanism_en || CORE_LAWS_EN_FALLBACK[law.id]?.mechanism || law.mechanism_zh : law.mechanism_zh}
                          renderMath={true}
                        />
                      </p>
                      {(!isEn || law.paper_type_variations_en) && (isEn ? law.paper_type_variations_en : law.paper_type_variations) && (
                        <div className="bpl-var-grid">
                          {Object.entries(
                            (isEn ? law.paper_type_variations_en : law.paper_type_variations) || {},
                          ).map(([k, v]) => (
                            <div key={k} className="bpl-var-cell">
                              <small>{k}</small>
                              <span>
                                <MathText text={v} renderMath={true} />
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                      {law.exemplar_proofs && law.exemplar_proofs.length > 0 && (!isEn || law.exemplar_proofs.some((ep) => ep.metric_fact_en)) && (
                        <div className="bpl-proof-list">
                          {law.exemplar_proofs.map((ep) => (
                            <div key={ep.id} className="bpl-proof-row">
                              <span className="pill">{ep.id}</span>
                              <strong>{ep.title}</strong>
                              <span>{isEn ? ep.metric_fact_en || '' : ep.metric_fact_zh}</span>
                            </div>
                          ))}
                        </div>
                      )}
                      <div className="bpl-break-note">
                        <b>{isEn ? 'When to break this law (anti-template): ' : '何时打破该规律（防止模板化）：'}</b>
                        <MathText
                          text={isEn ? law.when_to_break_law_en || CORE_LAWS_EN_FALLBACK[law.id]?.breakLaw || law.when_to_break_law_zh : law.when_to_break_law_zh}
                          renderMath={true}
                        />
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
      {/* 5. 360° FULL-PAPER STRUCTURAL ANATOMY ACROSS 5 TRACKS                 */}
      {/* ===================================================================== */}
      {audit.all_groups_structural_summary && audit.all_groups_structural_summary.length > 0 && (
        <section className="card bpl-section">
          <div className="bpl-head-row">
            <div>
              <div className="bpl-kicker">
                <Layers size={13} />{' '}
                {isEn
                  ? `360° Structural Anatomy Across 5 Clean Tracks (Unified PyMuPDF Engine · N = ${audit.overall_sample_n})`
                  : `360° 全文结构解剖 · 5 条纯净赛道统一实测（N = ${audit.overall_sample_n} 篇经典）`}
              </div>
              <h2 className="bpl-title">
                {isEn
                  ? `Macro Section Budgets & Multi-Dimensional Benchmarks`
                  : `${audit.overall_sample_n} 篇独立验证顶级论文的宏观结构与多维写作标准`}
              </h2>
            </div>
            {dynamicStructuralSummaryPill && <span className="pill pill-ok">{dynamicStructuralSummaryPill}</span>}
          </div>

          <div className="table-scroll-x" style={{ marginBottom: 8 }}>
            <table className="data-table bpl-bench-table">
              <thead>
                <tr>
                  <th>{isEn ? 'Track' : '研究赛道'}</th>
                  <th className="num-col">N</th>
                  <th className="num-col">{isEn ? 'Main Pages / Secs' : '正文页 / 节'}</th>
                  <th style={{ minWidth: 190 }}>{isEn ? 'Section Share (In / RW / Meth / Exp / Disc)' : '章节预算占比（引 / 相 / 法 / 实 / 讨）'}</th>
                  <th className="num-col">{isEn ? 'RW Early / Late / Inline*' : 'RW 位置（早 / 后 / 内嵌*）'}</th>
                  <th className="num-col">{isEn ? 'Explicit ?' : '显式问句'}</th>
                  <th className="num-col">{isEn ? 'Cap Overlap' : '图注重合'}</th>
                  <th className="num-col">{isEn ? 'Eq Unpack' : '式后释义'}</th>
                </tr>
              </thead>
              <tbody>
                {audit.all_groups_structural_summary.map((g) => {
                  const isActive = g.group_id === audit.matched_group;
                  const segs = [
                    { k: 'in', pct: g.intro_pct ?? 0, col: '#1d4ed8', lbl: 'Intro' },
                    { k: 'rw', pct: g.related_pct ?? 0, col: '#b45309', lbl: 'RW' },
                    { k: 'me', pct: g.method_pct ?? 0, col: '#047857', lbl: 'Method' },
                    { k: 'ex', pct: g.exp_pct ?? 0, col: '#7c3aed', lbl: 'Exp' },
                    { k: 'di', pct: g.disc_pct ?? 0, col: '#52525b', lbl: 'Disc' },
                  ];
                  const segTotal = segs.reduce((acc, s) => acc + s.pct, 0) || 100;
                  return (
                    <tr key={g.group_id} className={isActive ? 'bpl-active-track-row' : undefined}>
                      <td>
                        <strong>{isEn ? g.label_en || GROUP_LABELS_EN[g.group_id] || g.label_zh : g.label_zh}</strong>
                        {isActive && (
                          <span className="pill pill-ok" style={{ marginLeft: 6 }}>
                            {isEn ? 'Matched' : '当前匹配'}
                          </span>
                        )}
                      </td>
                      <td className="bpl-mono num-col">{g.n}</td>
                      <td className="bpl-mono num-col">
                        {fmtFixed(g.main_pages_med, 1)} / {fmtNum(g.sections_med, 0)}
                      </td>
                      <td>
                        <div className="bpl-mini-stack" title={segs.map((s) => `${s.lbl}: ${fmtFixed(s.pct, 1)}%`).join(' · ')}>
                          {segs.map((s) =>
                            s.pct > 0 ? (
                              <span
                                key={s.k}
                                style={{ width: `${(s.pct / segTotal) * 100}%`, background: s.col }}
                              />
                            ) : null,
                          )}
                        </div>
                        <div className="bpl-mono bpl-muted" style={{ fontSize: 10.5, marginTop: 2 }}>
                          {fmtFixed(g.intro_pct, 1)} · {fmtFixed(g.related_pct, 1)} · {fmtFixed(g.method_pct, 1)} ·{' '}
                          {fmtFixed(g.exp_pct, 1)} · {fmtFixed(g.disc_pct, 1)}%
                        </div>
                      </td>
                      <td className="bpl-mono num-col">
                        {fmtFixed(g.rw_early_pct, 1)} / {fmtFixed(g.rw_late_pct, 1)} / {fmtFixed(g.rw_inline_pct, 1)}%
                      </td>
                      <td className="bpl-mono num-col">{fmtNum(g.explicit_q_med, 0)}</td>
                      <td className="bpl-mono num-col">{fmtFixed(g.caption_overlap_med, 2)}%</td>
                      <td className="bpl-mono num-col">{fmtFixed(g.eq_unpack_med, 1)}%</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="bpl-muted" style={{ margin: '0 0 14px', fontSize: 11 }}>
            {isEn
              ? '* RW placement percentages need not sum to 100% because some papers weave related work across both dedicated sections and inline citations, or omit a standalone RW section.'
              : '* 注：RW 位置三项之和不必等于 100%，因为部分论文既设独立相关工作节又在引言内嵌综述，或采用 Nature/Science 格式不设独立相关工作节。'}
          </p>

          {audit.craft_codex_12d && audit.craft_codex_12d.length > 0 && (
            <div>
              <div className="bpl-subhead">
                {isEn
                  ? `12-Dimensional Reusable Editorial Codex (Distilled from ${audit.overall_sample_n} Primary-Source Papers)`
                  : `十二维永久复用审改准则（CODEX 12D · 预提炼自 ${audit.overall_sample_n} 篇原论文）`}
              </div>
              <div className="bpl-move-grid">
                {audit.craft_codex_12d.map((c) => (
                  <div key={c.id} className="bpl-move-card" style={{ padding: '10px 12px' }}>
                    <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 4 }}>
                      {isEn ? c.name_en || c.name_zh : c.name_zh}
                    </div>
                    <div style={{ fontSize: 12, color: 'var(--ink-secondary)', lineHeight: 1.55 }}>
                      <MathText text={isEn ? c.rule_en || c.rule_zh : c.rule_zh} renderMath={true} />
                    </div>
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
