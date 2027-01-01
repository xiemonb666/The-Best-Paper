import type { UiLang } from '../i18n';
import type { Proposal } from '../types';

/**
 * v7.0 Okabe-Ito colorblind-safe 6-hue diagnostic palette + non-color glyph prefix!
 * Replaces the v6 9-color palette that clustered 5 indistinguishable warm reds/oranges/browns.
 */
export type LeftFrameTone =
  | 'crimson'  // Okabe-Ito Vermilion (#b91c1c) — Curiosity / Macro Architecture
  | 'orange'   // Okabe-Ito Orange (#b45309)    — Formula & Math Hierarchy
  | 'violet'   // Okabe-Ito Purple (#6d28d9)    — Visuals & Figures
  | 'blue'     // Okabe-Ito Blue (#1d4ed8)      — Memory Anchor / Analogy
  | 'teal'     // Okabe-Ito Bluish-Green (#0f766e) — Flow / Clarity / Compression / Anti-Defense
  | 'rust'     // Deep Slate-Amber (#92400e)    — Scientific Rigor & Citations
  | 'green'    // Forest Green (#15803d)        — Preserved Strong Passage
  | 'muted';

export type RightOutcomeTone = 'emerald' | 'sage' | 'gap_dashed' | 'muted';

/** Backward-compatible alias */
export type FrameTone = LeftFrameTone;

export type CanonicalDimension =
  | 'curiosity_tension'
  | 'macro_architecture'
  | 'formula_clarity'
  | 'figure_visual'
  | 'memory_anchor'
  | 'over_defense'
  | 'repetition_bloat'
  | 'prose_clarity'
  | 'citation_rigor'
  | 'keep_strength';

export interface IssueMeta {
  dimension: CanonicalDimension;
  /** Single-char colorblind-safe prefix for margin tags (e.g. "T·01" / "悬·01") */
  glyphEn: string;
  glyphZh: string;
  label: string;       // Default ZH label (backward compatible)
  labelEn: string;
  shortLabel: string;
  shortLabelEn: string;
  subtitle: string;
  subtitleEn: string;
  tone: LeftFrameTone;
  outcomeGainLabel: string;
  outcomeGainLabelEn: string;
}

export interface RightOutcomeMeta {
  tone: RightOutcomeTone;
  badgeText: string;
  badgeTextEn: string;
  heading: string;
  headingEn: string;
}

export const ALL_DIMENSIONS: CanonicalDimension[] = [
  'curiosity_tension',
  'macro_architecture',
  'formula_clarity',
  'figure_visual',
  'memory_anchor',
  'over_defense',
  'repetition_bloat',
  'prose_clarity',
  'citation_rigor',
  'keep_strength',
];

export const DIMENSION_META: Record<CanonicalDimension, IssueMeta> = {
  curiosity_tension: {
    dimension: 'curiosity_tension',
    glyphEn: 'C',
    glyphZh: '悬',
    label: '科学趣味与悬念',
    labelEn: 'Curiosity & Tension',
    shortLabel: '好奇心',
    shortLabelEn: 'Curiosity',
    subtitle: '把反直觉冲突或真实科学障碍推到台前，建立信念更新弧',
    subtitleEn: 'Surface the genuine expectation gap or obstruction early to drive epistemic pull',
    tone: 'crimson',
    outcomeGainLabel: '增强悬念与追问感',
    outcomeGainLabelEn: 'Sharper epistemic pull',
  },
  macro_architecture: {
    dimension: 'macro_architecture',
    glyphEn: 'A',
    glyphZh: '构',
    label: '宏观架构与跨节升维',
    labelEn: 'Macro Architecture',
    shortLabel: '宏观架构',
    shortLabelEn: 'Architecture',
    subtitle: '跨节叙事重排、前移最小反例、压缩冗余概念或重构竞争解释排除阶梯',
    subtitleEn: 'Cross-section re-architecture, moving buried counterexamples up, elimination ladder & conceptual compression',
    tone: 'crimson',
    outcomeGainLabel: '整体结构升维',
    outcomeGainLabelEn: 'Architectural lift',
  },
  formula_clarity: {
    dimension: 'formula_clarity',
    glyphEn: 'F',
    glyphZh: '式',
    label: '公式主次与符号',
    labelEn: 'Formulas & Notation',
    shortLabel: '公式符号',
    shortLabelEn: 'Formulas',
    subtitle: '拆清过载记号、补足式前动机与式后主导项/基线退化直觉',
    subtitleEn: 'Clarify overloaded notation, motivate key equations, and unpack dominant terms or baseline reductions',
    tone: 'orange',
    outcomeGainLabel: '明晰公式主次与直觉',
    outcomeGainLabelEn: 'Clearer math hierarchy',
  },
  figure_visual: {
    dimension: 'figure_visual',
    glyphEn: 'V',
    glyphZh: '图',
    label: '配图角色与视觉',
    labelEn: 'Figures & Visuals',
    shortLabel: '配图视觉',
    shortLabelEn: 'Visuals',
    subtitle: '审视配图认识论角色、落点、图注非重复自洽与数据可追溯性',
    subtitleEn: 'Evaluate figure epistemic role, placement, self-contained non-redundant captions & data veracity',
    tone: 'violet',
    outcomeGainLabel: '强化图表叙事与自洽',
    outcomeGainLabelEn: 'Stronger visual story',
  },
  memory_anchor: {
    dimension: 'memory_anchor',
    glyphEn: 'M',
    glyphZh: '锚',
    label: '类比与科学记忆点',
    labelEn: 'Memory Anchor',
    shortLabel: '记忆锚点',
    shortLabelEn: 'Anchor',
    subtitle: '提炼可手算最小反例或精准心智模型（标明边界），便于午饭三句话复述',
    subtitleEn: 'Crystallize a worked minimal example or faithful mental model with explicit limits for lasting recall',
    tone: 'blue',
    outcomeGainLabel: '建立长久科学记忆点',
    outcomeGainLabelEn: 'Memorable mental model',
  },
  over_defense: {
    dimension: 'over_defense',
    glyphEn: 'D',
    glyphZh: '防',
    label: '去防御与克制声线',
    labelEn: 'Anti-Defense & Voice',
    shortLabel: '去防御',
    shortLabelEn: 'Voice',
    subtitle: '删去空泛自夸与姿态免责套话，把真实成立条件紧贴主张',
    subtitleEn: 'Cut empty hype and posture disclaimers while keeping true validity conditions tight next to claims',
    tone: 'teal',
    outcomeGainLabel: '回归克制学术声线',
    outcomeGainLabelEn: 'Restrained scholarly voice',
  },
  repetition_bloat: {
    dimension: 'repetition_bloat',
    glyphEn: 'R',
    glyphZh: '简',
    label: '跨节去重与压缩',
    labelEn: 'Compression & Dedup',
    shortLabel: '去重压缩',
    shortLabelEn: 'Compress',
    subtitle: '做减法：合并重复铺垫、压缩冗余过渡，加快核心推进节奏',
    subtitleEn: 'Subtractive editing: eliminate cross-section restatement and mechanical filler',
    tone: 'teal',
    outcomeGainLabel: '消除重复、收紧节奏',
    outcomeGainLabelEn: 'Tighter pacing',
  },
  prose_clarity: {
    dimension: 'prose_clarity',
    glyphEn: 'P',
    glyphZh: '畅',
    label: '表达流畅与跨节衔接',
    labelEn: 'Clarity & Flow',
    shortLabel: '表达衔接',
    shortLabelEn: 'Flow',
    subtitle: '疏通超长难句、消除跨节断层并按分歧主轴组织相关工作',
    subtitleEn: 'Smooth dense prose, bridge section handoffs substantively, and organize Related Work by assumptions',
    tone: 'teal',
    outcomeGainLabel: '提升行文流畅与衔接',
    outcomeGainLabelEn: 'Smoother flow',
  },
  citation_rigor: {
    dimension: 'citation_rigor',
    glyphEn: 'S',
    glyphZh: '严',
    label: '引用核查与科学严谨',
    labelEn: 'Rigor & Citations',
    shortLabel: '严谨引用',
    shortLabelEn: 'Rigor',
    subtitle: '核查文献真实性、量词边界、承诺证据闭环与诚实负结果',
    subtitleEn: 'Verify citation integrity, quantifier scope, promise-evidence conservation, and honest limits',
    tone: 'rust',
    outcomeGainLabel: '校准严谨边界与引用',
    outcomeGainLabelEn: 'Tighter scientific rigor',
  },
  keep_strength: {
    dimension: 'keep_strength',
    glyphEn: 'K',
    glyphZh: '佳',
    label: '原文佳段 · 建议保留',
    labelEn: 'Strong Passage · Keep',
    shortLabel: '原文佳段',
    shortLabelEn: 'Keep',
    subtitle: '已具顶级清晰度与说服力的原稿段落，完整保留、避免过度改写',
    subtitleEn: 'Already sharp, high-clarity original passage — preserve intact without over-editing',
    tone: 'green',
    outcomeGainLabel: '原文已佳 · 完整保留',
    outcomeGainLabelEn: 'Preserved intact',
  },
};

/**
 * Pure language-neutral canonical dimension map (v7.0!).
 * Classification relies ONLY on structured backend enum fields (`issue_dimension` & `kind`),
 * never breaking when UI or diagnosis reports switch between English and Chinese!
 */
const CANONICAL_ALIAS_MAP: Record<string, CanonicalDimension> = {
  curiosity_tension: 'curiosity_tension',
  macro_architecture: 'macro_architecture',
  formula_clarity: 'formula_clarity',
  formula_math: 'formula_clarity',
  formula_intuition: 'formula_clarity',
  figure_visual: 'figure_visual',
  visual_figure: 'figure_visual',
  memory_anchor: 'memory_anchor',
  over_defense: 'over_defense',
  anti_defense: 'over_defense',
  repetition_bloat: 'repetition_bloat',
  prose_clarity: 'prose_clarity',
  clarity_expression: 'prose_clarity',
  coherence_flow: 'prose_clarity',
  citation_rigor: 'citation_rigor',
  citation_bib: 'citation_rigor',
  scientific_rigor: 'citation_rigor',
  keep_strength: 'keep_strength',
};

export function getDimensionLabel(meta: IssueMeta, lang: UiLang): string {
  return lang === 'en' ? meta.labelEn : meta.label;
}

export function getDimensionShortLabel(meta: IssueMeta, lang: UiLang): string {
  return lang === 'en' ? meta.shortLabelEn : meta.shortLabel;
}

export function getDimensionGlyph(meta: IssueMeta, lang: UiLang): string {
  return lang === 'en' ? meta.glyphEn : meta.glyphZh;
}

/** Classify any proposal strictly via canonical enum keys first (zero fragile Chinese-keyword dependency!). */
export function classifyProposal(p: Proposal): IssueMeta {
  const raw = (p.issue_dimension || '').trim().toLowerCase();
  const mapped = CANONICAL_ALIAS_MAP[raw];
  if (mapped && mapped in DIMENSION_META) {
    const base = DIMENSION_META[mapped];
    if (p.status === 'reject') return { ...base, tone: 'muted' };
    return base;
  }

  // Fallback for legacy pre-v7 projects that lacked structured issue_dimension
  let dim: CanonicalDimension;
  if (p.kind === 'keep') {
    dim = 'keep_strength';
  } else if (p.kind === 'scientific_gap') {
    dim = 'citation_rigor';
  } else {
    const hay = `${p.category} ${p.title}`.toLowerCase();
    if (/(citation|reference|bibtex|hallucinat|\\cite|rigor|quantifier|boundary|scope|引用|文献|严谨)/.test(hay)) {
      dim = 'citation_rigor';
    } else if (/(figure|caption|table|diagram|plot|tikz|visual|配图|图注|图表)/.test(hay)) {
      dim = 'figure_visual';
    } else if (/(formula|equation|notation|symbol|theorem|lemma|公式|符号|定理)/.test(hay)) {
      dim = 'formula_clarity';
    } else if (/(repetition|redundant|bloat|compress|重复|冗余)/.test(hay)) {
      dim = 'repetition_bloat';
    } else if (/(defense|defensive|hedge|hype|superlative|voice|防御|浮夸)/.test(hay)) {
      dim = 'over_defense';
    } else if (/(analogy|counterexample|memory|anchor|类比|反例|记忆)/.test(hay)) {
      dim = 'memory_anchor';
    } else if (/(macro|architect|bundle|restruct|宏观|架构)/.test(hay)) {
      dim = 'macro_architecture';
    } else if (/(curiosity|tension|paradox|hook|opening|悬念|好奇|冲突)/.test(hay)) {
      dim = 'curiosity_tension';
    } else {
      dim = 'prose_clarity';
    }
  }

  const base = DIMENSION_META[dim];
  if (p.status === 'reject') return { ...base, tone: 'muted' };
  return base;
}

/**
 * Distinct Right-PDF (Revised) outcome styling.
 * v7.0 P1 FIX: Checks whether `p.id` is ACTUALLY baked into the compiled revised PDF (`renderedProposalIds`)
 * so unaccepted `pending` proposals in `accepted` mode NEVER falsely display a green "Optimized" badge!
 */
export function getRightSideOutcome(
  p: Proposal,
  renderedProposalIds?: Set<string> | null,
  renderedCompileMode?: 'preview' | 'accepted' | null,
): RightOutcomeMeta {
  const meta = classifyProposal(p);
  if (p.kind === 'keep') {
    return {
      tone: 'sage',
      badgeText: '佳段保留',
      badgeTextEn: 'Kept',
      heading: '原文已佳 · 保持原貌',
      headingEn: 'Strong passage · preserved intact',
    };
  }
  if (p.kind === 'scientific_gap') {
    return {
      tone: 'gap_dashed',
      badgeText: '待补证据',
      badgeTextEn: 'Evidence Gap',
      heading: '科学/引用缺口 · 未擅自改写',
      headingEn: 'Scientific/citation gap · not silently rewritten',
    };
  }
  if (p.status === 'reject') {
    return {
      tone: 'muted',
      badgeText: '保留原文',
      badgeTextEn: 'Original Kept',
      heading: '已标记保留原文',
      headingEn: 'Rejected · original kept',
    };
  }
  if (p.status === 'deferred') {
    return {
      tone: 'muted',
      badgeText: '暂缓待议',
      badgeTextEn: 'Deferred',
      heading: '已标为暂缓讨论',
      headingEn: 'Deferred for discussion',
    };
  }
  if (renderedCompileMode === null && renderedProposalIds !== undefined && renderedProposalIds !== null && !renderedProposalIds.has(p.id)) {
    return {
      tone: 'muted',
      badgeText: '对照参考',
      badgeTextEn: 'Comparison Ref',
      heading: '只读对照参考（未直接改动根稿）',
      headingEn: 'Read-only comparison reference (separate from root edits)',
    };
  }
  if (renderedCompileMode === 'accepted' && p.status === 'pending') {
    return {
      tone: 'muted',
      badgeText: '尚未采纳',
      badgeTextEn: 'Not Yet Accepted',
      heading: '当前仅展示原稿（采纳后生效）',
      headingEn: 'Pending · not included in accepted-only PDF',
    };
  }
  if (renderedProposalIds != null && !renderedProposalIds.has(p.id)) {
    return {
      tone: 'muted',
      badgeText: '未应用',
      badgeTextEn: 'Not Applied',
      heading: '未应用 · 当前 PDF 未包含此修改',
      headingEn: 'Not Applied · edit absent from this PDF',
    };
  }
  return {
    tone: 'emerald',
    badgeText: '已优化',
    badgeTextEn: 'Revised',
    heading: `改后强化 · ${meta.outcomeGainLabel}`,
    headingEn: `Elevated · ${meta.outcomeGainLabelEn}`,
  };
}

/**
 * Merge same-line fragments into tight per-line spans.
 * v7.0 P1 FIX: Bidirectional horizontal distance + strict column separation so two-column PDFs
 * NEVER bleed across the center gutter and tint unrelated text in the opposite column!
 */
export function buildTightLineRects(rects: number[][]): number[][] {
  if (!rects || rects.length === 0) return [];
  const valid = rects.filter((r) => r.length >= 4 && r[2] > r[0] && r[3] > r[1]);
  if (valid.length === 0) return [];

  // Strictly disjoint 3-way column partition (left, right, spanning) so [0.48, 0.52] is NEVER duplicated
  // and a single full-width heading NEVER collapses left/right separation for the rest of the passage!
  const leftCol: number[][] = [];
  const rightCol: number[][] = [];
  const wideSpan: number[][] = [];
  for (const r of valid) {
    if (r[0] < 0.44 && r[2] > 0.56) {
      wideSpan.push(r);
    } else if (r[2] <= 0.505) {
      leftCol.push(r);
    } else if (r[0] >= 0.495) {
      rightCol.push(r);
    } else {
      wideSpan.push(r);
    }
  }
  const groups: number[][][] = [leftCol, rightCol, wideSpan].filter((g) => g.length > 0);

  const out: number[][] = [];
  for (const grp of groups) {
    const sorted = [...grp].sort((a, b) => a[1] - b[1] || a[0] - b[0]);
    const lines: number[][] = [];
    for (const r of sorted) {
      let merged = false;
      for (let i = lines.length - 1; i >= Math.max(0, lines.length - 3); i--) {
        const prev = lines[i];
        const yOverlap = Math.min(prev[3], r[3]) - Math.max(prev[1], r[1]);
        const minH = Math.max(0.001, Math.min(prev[3] - prev[1], r[3] - r[1]));
        // Bidirectional horizontal gap check (prevents right-col slightly-higher from merging with left-col!)
        const xGap = Math.max(0, r[0] - prev[2], prev[0] - r[2]);
        if (yOverlap / minH >= 0.45 && xGap <= 0.045) {
          prev[0] = Math.min(prev[0], r[0]);
          prev[1] = Math.min(prev[1], r[1]);
          prev[2] = Math.max(prev[2], r[2]);
          prev[3] = Math.max(prev[3], r[3]);
          merged = true;
          break;
        }
      }
      if (!merged) {
        lines.push([
          Math.max(0.004, r[0] - 0.002),
          Math.max(0.002, r[1] - 0.001),
          Math.min(0.996, r[2] + 0.002),
          Math.min(0.998, r[3] + 0.001),
        ]);
      }
    }
    out.push(...lines);
  }
  return out;
}

/**
 * Collapse raw line-level PDF rects into sleek OUTER BOUNDING BOXES (one frame per contiguous passage block).
 */
export function buildOuterPassageFrames(rects: number[][]): number[][] {
  if (!rects || rects.length === 0) return [];

  const valid = rects.filter((r) => r.length >= 4 && r[2] > r[0] && r[3] > r[1]);
  if (valid.length === 0) return [];

  const leftCol: number[][] = [];
  const rightCol: number[][] = [];
  const wideSpan: number[][] = [];
  for (const r of valid) {
    if (r[0] < 0.44 && r[2] > 0.56) {
      wideSpan.push(r);
    } else if (r[2] <= 0.505) {
      leftCol.push(r);
    } else if (r[0] >= 0.495) {
      rightCol.push(r);
    } else {
      wideSpan.push(r);
    }
  }
  const colGroups: number[][][] = [leftCol, rightCol, wideSpan].filter((g) => g.length > 0);

  const out: number[][] = [];
  const PAD_X = 0.005;
  const PAD_Y = 0.0015;
  const MAX_CONTIGUOUS_VGAP = 0.055;

  for (const group of colGroups) {
    const sorted = [...group].sort((a, b) => a[1] - b[1] || a[0] - b[0]);
    const clusters: number[][][] = [];
    for (const r of sorted) {
      const lastCluster = clusters[clusters.length - 1];
      if (lastCluster) {
        const clusterMaxY = Math.max(...lastCluster.map((x) => x[3]));
        if (r[1] - clusterMaxY <= MAX_CONTIGUOUS_VGAP) {
          lastCluster.push(r);
          continue;
        }
      }
      clusters.push([r]);
    }
    for (const cl of clusters) {
      const minX = Math.max(0.008, Math.min(...cl.map((r) => r[0])) - PAD_X);
      const minY = Math.max(0.004, Math.min(...cl.map((r) => r[1])) - PAD_Y);
      const maxX = Math.min(0.992, Math.max(...cl.map((r) => r[2])) + PAD_X);
      const maxY = Math.min(0.996, Math.max(...cl.map((r) => r[3])) + PAD_Y);
      out.push([minX, minY, maxX, maxY]);
    }
  }
  return out;
}

/**
 * De-overlap visual outer borders while preserving FULL clickable hitboxes!
 * v7.0 P1 FIX: Returns BOTH `resolvedOuter` (de-overlapped visual border) AND `hitRects`
 * (uncut original passage regions with higher zOrder for nested smaller boxes) so clicking
 * the upper portion of a parent highlight NEVER becomes a dead unclickable zone!
 */
export function deoverlapPageAnnotations<T extends { outerRects: number[][] }>(
  items: T[],
): Array<T & { resolvedOuter: number[][]; hitRects: number[][]; badgeTop: number; zOrder: number }> {
  const cloned = items.map((it) => {
    const boxes = it.outerRects.map((r) => [...r]);
    const origBoxes = it.outerRects.map((r) => [...r]);
    const area = boxes.reduce((acc, r) => acc + Math.max(0, r[2] - r[0]) * Math.max(0, r[3] - r[1]), 0);
    const topY = boxes.length ? Math.min(...boxes.map((r) => r[1])) : 0;
    return { item: it, boxes, origBoxes, area, topY };
  });

  cloned.sort((a, b) => a.topY - b.topY);

  const GAP = 0.004;
  for (let pass = 0; pass < 2; pass += 1) {
    for (let i = 0; i < cloned.length; i++) {
      for (let j = i + 1; j < cloned.length; j++) {
        for (const a of cloned[i].boxes) {
          for (const b of cloned[j].boxes) {
            const xOverlap = Math.min(a[2], b[2]) - Math.max(a[0], b[0]);
            if (xOverlap <= 0.03) continue;
            const yOverlap = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
            if (yOverlap <= 0) continue;

            const aH = a[3] - a[1];
            const bH = b[3] - b[1];
            if (yOverlap < Math.min(aH, bH) * 0.38 && a[1] < b[1] && a[3] < b[3]) {
              const mid = (b[1] + a[3]) / 2;
              a[3] = Math.max(a[1] + 0.008, mid - GAP / 2);
              b[1] = Math.min(b[3] - 0.008, mid + GAP / 2);
            } else if (aH >= bH) {
              // Inset nested inner box slightly instead of discarding half of outer box!
              b[0] = Math.min(b[2] - 0.012, b[0] + 0.005);
              b[2] = Math.max(b[0] + 0.012, b[2] - 0.005);
              b[1] = Math.min(b[3] - 0.008, b[1] + 0.002);
              b[3] = Math.max(b[1] + 0.008, b[3] - 0.002);
            } else {
              a[0] = Math.min(a[2] - 0.012, a[0] + 0.005);
              a[2] = Math.max(a[0] + 0.012, a[2] - 0.005);
              a[1] = Math.min(a[3] - 0.008, a[1] + 0.002);
              a[3] = Math.max(a[1] + 0.008, a[3] - 0.002);
            }
          }
        }
      }
    }
  }

  for (const c of cloned) {
    c.topY = c.origBoxes.length ? Math.min(...c.origBoxes.map((r) => r[1])) : 0;
  }
  cloned.sort((a, b) => a.topY - b.topY);

  const MIN_BADGE_GAP = cloned.length > 1 ? Math.min(0.048, 0.90 / (cloned.length - 1)) : 0.048;
  const badgeYs = cloned.map((c) => Math.max(0.008, Math.min(0.955, c.topY)));
  for (let i = 1; i < badgeYs.length; i++) {
    if (badgeYs[i] < badgeYs[i - 1] + MIN_BADGE_GAP) {
      badgeYs[i] = badgeYs[i - 1] + MIN_BADGE_GAP;
    }
  }
  if (badgeYs.length > 0 && badgeYs[badgeYs.length - 1] > 0.96) {
    badgeYs[badgeYs.length - 1] = 0.96;
    for (let i = badgeYs.length - 2; i >= 0; i--) {
      if (badgeYs[i] > badgeYs[i + 1] - MIN_BADGE_GAP) {
        badgeYs[i] = Math.max(0.006, badgeYs[i + 1] - MIN_BADGE_GAP);
      }
    }
  }

  // Smaller area boxes get higher zOrder so inner annotations always stay clickable over larger ones!
  const byAreaDesc = [...cloned].sort((a, b) => b.area - a.area);
  const zMap = new Map(byAreaDesc.map((c, idx) => [c, idx + 2]));

  return cloned.map((c, idx) => ({
    ...c.item,
    resolvedOuter: c.boxes,
    hitRects: c.origBoxes,
    badgeTop: badgeYs[idx],
    zOrder: zMap.get(c) ?? 2,
  }));
}
