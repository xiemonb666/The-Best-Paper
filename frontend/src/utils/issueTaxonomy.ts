import type { Proposal } from '../types';

export type LeftFrameTone =
  | 'crimson'
  | 'orange'
  | 'violet'
  | 'blue'
  | 'rose'
  | 'amber'
  | 'teal'
  | 'rust'
  | 'green'
  | 'muted';

export type RightOutcomeTone = 'emerald' | 'sage' | 'gap_dashed' | 'muted';

/** Backward-compatible alias */
export type FrameTone = LeftFrameTone;

export type CanonicalDimension =
  | 'curiosity_tension'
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
  label: string;       // Full human label
  shortLabel: string;  // Concise pill/filter label
  subtitle: string;    // Plain-language explanation
  tone: LeftFrameTone; // Left PDF (Original) diagnostic frame color
  outcomeGainLabel: string; // Concise gain label for Right PDF (Revised)
}

export interface RightOutcomeMeta {
  tone: RightOutcomeTone;
  badgeText: string;
  heading: string;
}

export const ALL_DIMENSIONS: CanonicalDimension[] = [
  'curiosity_tension',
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
    label: '科学趣味与悬念',
    shortLabel: '好奇心悬念',
    subtitle: '把藏在文中的 ResNet 式反直觉冲突或真实追问推到台前，缩短拖沓铺垫',
    tone: 'crimson',
    outcomeGainLabel: '增强悬念与追问感',
  },
  formula_clarity: {
    dimension: 'formula_clarity',
    label: '公式主次与符号',
    shortLabel: '公式主次',
    subtitle: '简化冗余符号与重度嵌套上下标，突出公式主项并补足式前动机与式后直觉',
    tone: 'orange',
    outcomeGainLabel: '明晰公式主次与直觉',
  },
  figure_visual: {
    dimension: 'figure_visual',
    label: '配图合理性与视觉',
    shortLabel: '配图与图表',
    subtitle: '评估图表存在必要性、出现位置是否合理、视觉主次、脱离正文图注自洽与数据可追溯',
    tone: 'violet',
    outcomeGainLabel: '强化图表叙事与自洽性',
  },
  memory_anchor: {
    dimension: 'memory_anchor',
    label: '类比与科学记忆点',
    shortLabel: '类比与记忆',
    subtitle: '提炼类似 GAN 假钞团伙与警察的精准心智画面或反例（并严守类比失效边界）',
    tone: 'blue',
    outcomeGainLabel: '建立长久科学记忆点',
  },
  over_defense: {
    dimension: 'over_defense',
    label: '过度表达与过度防御',
    shortLabel: '过度表达',
    subtitle: '剔除无对照空泛吹捧（novel/SOTA）与防御性免责套话，回归克制有力的学术腔调',
    tone: 'rose',
    outcomeGainLabel: '去防御/去浮夸腔调',
  },
  repetition_bloat: {
    dimension: 'repetition_bloat',
    label: '反复重复与冗余',
    shortLabel: '反复冗余',
    subtitle: '消除前文解释一遍后文又重复解释的啰嗦段落与机械过渡，加快阅读节奏',
    tone: 'amber',
    outcomeGainLabel: '消除重复、收紧节奏',
  },
  prose_clarity: {
    dimension: 'prose_clarity',
    label: '表达流畅与结构衔接',
    shortLabel: '表达衔接',
    subtitle: '疏通超长难句、消除术语堆积与段落断层，优化相关工作主轴对比',
    tone: 'teal',
    outcomeGainLabel: '提升行文流畅与衔接',
  },
  citation_rigor: {
    dimension: 'citation_rigor',
    label: '引用核查与科学严谨',
    shortLabel: '引用与严谨',
    subtitle: '核查疑似幻觉引用/元数据偏差、量词边界与缺失的实验或证明缺口',
    tone: 'rust',
    outcomeGainLabel: '校准严谨边界与引用',
  },
  keep_strength: {
    dimension: 'keep_strength',
    label: '原文佳段 · 建议保留',
    shortLabel: '原文佳段',
    subtitle: '全文点评中已具顶级清晰度与说服力的段落或图表，保留原貌、避免过度修改',
    tone: 'green',
    outcomeGainLabel: '原文已佳 · 完整保留',
  },
};

const LEGACY_DIMENSION_MAP: Record<string, CanonicalDimension> = {
  formula_intuition: 'formula_clarity',
  scientific_rigor: 'citation_rigor',
};

/** Classify any proposal (v5 canonical, v4.2/v4.3 legacy, or free-text) into the 9-color Left diagnostic taxonomy. */
export function classifyProposal(p: Proposal): IssueMeta {
  const raw = (p.issue_dimension || '').trim();
  const mapped = LEGACY_DIMENSION_MAP[raw] ?? (raw as CanonicalDimension);
  if (mapped && mapped in DIMENSION_META) {
    const base = DIMENSION_META[mapped];
    if (p.status === 'reject') return { ...base, tone: 'muted' };
    return base;
  }

  let dim: CanonicalDimension;
  const hay = `${p.category} ${p.title} ${p.why_hard_to_read} ${p.how_revised}`.toLowerCase();

  if (p.kind === 'keep') {
    dim = 'keep_strength';
  } else if (p.kind === 'scientific_gap') {
    dim = 'citation_rigor';
  } else if (/(引用|文献|幻觉|bibtex|\\cite|citation|reference|hallucinat)/.test(hay)) {
    dim = 'citation_rigor';
  } else if (/(配图|图注|图表|视觉|示意|tikz|figure|caption|table|diagram|plot|legend|visual|chart)/.test(hay)) {
    dim = 'figure_visual';
  } else if (/(重复|反复|啰嗦|冗余|过长|冗长|repetition|redundant|repeat|bloat)/.test(hay)) {
    dim = 'repetition_bloat';
  } else if (/(过度防御|过度表达|防御|空泛|吹捧|浮夸|hedg|defensive|overclaim|hype|superlative|novel|sota)/.test(hay)) {
    dim = 'over_defense';
  } else if (
    /(公式|方程|定理|引理|定义|符号|不变量|主次|上下标|equation|formula|symbol|notation|theorem|lemma|definition|matrix)/.test(hay)
  ) {
    dim = 'formula_clarity';
  } else if (
    /(反例|类比|例子|比喻|画面|记忆|故事|环|假钞|counterexample|analogy|mental image|example|ring)/.test(hay)
  ) {
    dim = 'memory_anchor';
  } else if (
    /(悬念|好奇|反直觉|悖论|冲突|预期|缺口|动机|引言|开篇|摘要|paradox|curiosity|hook|opening|tension|expectation)/.test(hay)
  ) {
    dim = 'curiosity_tension';
  } else if (
    /(量词|边界|局限|负结果|严谨|范围|证明|quantifier|boundary|limitation|proof|rigor|claim|scope)/.test(hay)
  ) {
    dim = 'citation_rigor';
  } else {
    dim = 'prose_clarity';
  }

  const base = DIMENSION_META[dim];
  if (p.status === 'reject') return { ...base, tone: 'muted' };
  return base;
}

/** Distinct Right-PDF (Revised) outcome styling — NEVER reuses the Left-PDF problem color! */
export function getRightSideOutcome(p: Proposal): RightOutcomeMeta {
  const meta = classifyProposal(p);
  if (p.kind === 'keep') {
    return { tone: 'sage', badgeText: '佳段保留', heading: '原文已佳 · 保持原貌' };
  }
  if (p.kind === 'scientific_gap') {
    return { tone: 'gap_dashed', badgeText: '待补证据', heading: '科学/引用缺口 · 未擅自改写' };
  }
  if (p.status === 'reject') {
    return { tone: 'muted', badgeText: '保留原文', heading: '已标记保留原文' };
  }
  return {
    tone: 'emerald',
    badgeText: '已优化',
    heading: `改后强化 · ${meta.outcomeGainLabel}`,
  };
}

/**
 * Merge same-line fragments into tight per-line spans (for Colored-Text Ink mode via `mix-blend-mode: screen`,
 * so ONLY the actual lines of text change ink color with zero bleed into adjacent paragraphs!).
 */
export function buildTightLineRects(rects: number[][]): number[][] {
  if (!rects || rects.length === 0) return [];
  const valid = rects.filter((r) => r.length >= 4 && r[2] > r[0] && r[3] > r[1]);
  if (valid.length === 0) return [];
  const sorted = [...valid].sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  const lines: number[][] = [];
  for (const r of sorted) {
    const prev = lines[lines.length - 1];
    if (prev) {
      const yOverlap = Math.min(prev[3], r[3]) - Math.max(prev[1], r[1]);
      const minH = Math.max(0.001, Math.min(prev[3] - prev[1], r[3] - r[1]));
      if (yOverlap / minH >= 0.45 && r[0] <= prev[2] + 0.045) {
        prev[0] = Math.min(prev[0], r[0]);
        prev[1] = Math.min(prev[1], r[1]);
        prev[2] = Math.max(prev[2], r[2]);
        prev[3] = Math.max(prev[3], r[3]);
        continue;
      }
    }
    lines.push([
      Math.max(0.004, r[0] - 0.002),
      Math.max(0.002, r[1] - 0.001),
      Math.min(0.996, r[2] + 0.002),
      Math.min(0.998, r[3] + 0.001),
    ]);
  }
  return lines;
}

/**
 * Collapse raw line-level PDF rects into sleek OUTER BOUNDING BOXES (one frame per contiguous passage block,
 * never line-by-line jail bars!). Tight vertical padding prevents adjacent paragraphs from colliding.
 */
export function buildOuterPassageFrames(rects: number[][]): number[][] {
  if (!rects || rects.length === 0) return [];

  const valid = rects.filter((r) => r.length >= 4 && r[2] > r[0] && r[3] > r[1]);
  if (valid.length === 0) return [];

  const crossesCenter = valid.some((r) => r[0] < 0.45 && r[2] > 0.55);
  const leftCol = valid.filter((r) => r[2] <= 0.53);
  const rightCol = valid.filter((r) => r[0] >= 0.47);
  const colGroups: number[][][] =
    !crossesCenter && leftCol.length > 0 && rightCol.length > 0 && leftCol.length + rightCol.length === valid.length
      ? [leftCol, rightCol]
      : [valid];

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
 * Prevent adjacent outer frames on the same PDF page from overlapping along Y, and stagger margin badge Y
 * positions so consecutive numbers (#20, #21, #22) NEVER collide or stack on top of each other.
 */
export function deoverlapPageAnnotations<T extends { outerRects: number[][] }>(
  items: T[],
): Array<T & { resolvedOuter: number[][]; badgeTop: number; zOrder: number }> {
  const cloned = items.map((it) => {
    const boxes = it.outerRects.map((r) => [...r]);
    const area = boxes.reduce((acc, r) => acc + Math.max(0, r[2] - r[0]) * Math.max(0, r[3] - r[1]), 0);
    const topY = boxes.length ? Math.min(...boxes.map((r) => r[1])) : 0;
    return { item: it, boxes, area, topY };
  });

  // Sort top-to-bottom so adjacent paragraphs cleanly yield a crisp visual seam instead of colliding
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
            // Case 1: Slight boundary graze between adjacent paragraphs -> split cleanly at midpoint!
            if (yOverlap < Math.min(aH, bH) * 0.38 && a[1] < b[1] && a[3] < b[3]) {
              const mid = (b[1] + a[3]) / 2;
              a[3] = Math.max(a[1] + 0.008, mid - GAP / 2);
              b[1] = Math.min(b[3] - 0.008, mid + GAP / 2);
            } else if (aH >= bH) {
              // Case 2a: Smaller box `b` overlaps the top or bottom portion of taller box `a` -> carve `a` disjoint!
              if (b[1] <= a[1] + aH * 0.35 && b[3] + GAP + 0.012 < a[3]) {
                a[1] = b[3] + GAP;
              } else if (b[3] >= a[3] - aH * 0.35 && b[1] - GAP - 0.012 > a[1]) {
                a[3] = b[1] - GAP;
              } else {
                // Strictly middle-nested -> inset horizontally so borders stay distinct
                b[0] = Math.min(b[2] - 0.012, b[0] + 0.006);
                b[2] = Math.max(b[0] + 0.012, b[2] - 0.006);
                b[1] = Math.min(b[3] - 0.008, b[1] + 0.003);
                b[3] = Math.max(b[1] + 0.008, b[3] - 0.003);
              }
            } else {
              // Case 2b: Smaller box `a` overlaps top or bottom of taller box `b` -> carve `b` disjoint!
              if (a[1] <= b[1] + bH * 0.35 && a[3] + GAP + 0.012 < b[3]) {
                b[1] = a[3] + GAP;
              } else if (a[3] >= b[3] - bH * 0.35 && a[1] - GAP - 0.012 > b[1]) {
                b[3] = a[1] - GAP;
              } else {
                a[0] = Math.min(a[2] - 0.012, a[0] + 0.006);
                a[2] = Math.max(a[0] + 0.012, a[2] - 0.006);
                a[1] = Math.min(a[3] - 0.008, a[1] + 0.003);
                a[3] = Math.max(a[1] + 0.008, a[3] - 0.003);
              }
            }
          }
        }
      }
    }
  }

  // Re-sort by resolved topY so margin badges stay in visual top-to-bottom order after carving
  for (const c of cloned) {
    c.topY = c.boxes.length ? Math.min(...c.boxes.map((r) => r[1])) : 0;
  }
  cloned.sort((a, b) => a.topY - b.topY);

  // Compute collision-free staggered badgeTop values (0.048 >= 18px at 380px sheet height > 15px badge height!)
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

  // Smaller area boxes get higher zOrder so nested spans stay 100% clickable!
  const byAreaDesc = [...cloned].sort((a, b) => b.area - a.area);
  const zMap = new Map(byAreaDesc.map((c, idx) => [c, idx + 2]));

  return cloned.map((c, idx) => ({
    ...c.item,
    resolvedOuter: c.boxes,
    badgeTop: badgeYs[idx],
    zOrder: zMap.get(c) ?? 2,
  }));
}
