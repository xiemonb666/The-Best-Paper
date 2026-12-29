import type { Proposal } from '../types';

export type FrameTone = 'red' | 'blue' | 'violet' | 'green' | 'amber' | 'muted';

export type CanonicalDimension =
  | 'curiosity_tension'
  | 'formula_intuition'
  | 'memory_anchor'
  | 'figure_visual'
  | 'prose_clarity'
  | 'scientific_rigor'
  | 'keep_strength';

export interface IssueMeta {
  dimension: CanonicalDimension;
  label: string;       // Full clear human label, e.g. "科学趣味与好奇心"
  shortLabel: string;  // Concise tag for hover header / card, e.g. "好奇心张力"
  subtitle: string;    // Plain-language explanation of what this category addresses
  tone: FrameTone;     // Subtle editorial frame accent
}

const DIMENSION_META: Record<CanonicalDimension, IssueMeta> = {
  curiosity_tension: {
    dimension: 'curiosity_tension',
    label: '科学趣味与好奇心',
    shortLabel: '好奇心张力',
    subtitle: '把藏在文中的反直觉冲突与真实科学悬念推到台前，让同行忍不住往下读',
    tone: 'red',
  },
  formula_intuition: {
    dimension: 'formula_intuition',
    label: '公式直觉与落位',
    shortLabel: '公式与直觉',
    subtitle: '先唤起读者的疑问再落公式或定义，让读者觉得作者正好回答了自己刚想问的问题',
    tone: 'red',
  },
  memory_anchor: {
    dimension: 'memory_anchor',
    label: '科学记忆点与类比',
    shortLabel: '类比与记忆点',
    subtitle: '提炼类似 GAN 假钞团伙与警察的精准心智画面或反例，并标明类比边界',
    tone: 'blue',
  },
  figure_visual: {
    dimension: 'figure_visual',
    label: '配图与视觉叙事',
    shortLabel: '配图与图注',
    subtitle: '检查配图/表格的视觉主次、脱离正文图注自洽性、符号一致与数据可追溯',
    tone: 'violet',
  },
  prose_clarity: {
    dimension: 'prose_clarity',
    label: '表达优化与节奏',
    shortLabel: '表达优化',
    subtitle: '疏通长难句、消除术语堆砌与防御性空话，让段落衔接更顺滑耐读',
    tone: 'blue',
  },
  scientific_rigor: {
    dimension: 'scientific_rigor',
    label: '科学严谨与缺口',
    shortLabel: '科学缺口',
    subtitle: '厘清量词/适用边界或诚实指出缺失的证明与实验，绝不靠包装掩盖问题',
    tone: 'amber',
  },
  keep_strength: {
    dimension: 'keep_strength',
    label: '原文已佳 · 建议保留',
    shortLabel: '原文已佳',
    subtitle: '这段原本就写得具体有力，保留原貌、避免过度修改',
    tone: 'green',
  },
};

/** Classify any proposal (new canonical `issue_dimension` or legacy free-text `category`) into clean human taxonomy. */
export function classifyProposal(p: Proposal): IssueMeta {
  const rawDim = (p.issue_dimension || '').trim() as CanonicalDimension;
  if (rawDim && rawDim in DIMENSION_META) {
    const base = DIMENSION_META[rawDim];
    if (p.status === 'reject') return { ...base, tone: 'muted' };
    if (p.status === 'accept' || p.status === 'custom') return { ...base, tone: 'green' };
    return base;
  }

  let dim: CanonicalDimension;
  const hay = `${p.category} ${p.title} ${p.why_hard_to_read} ${p.how_revised}`.toLowerCase();

  if (p.kind === 'keep') {
    dim = 'keep_strength';
  } else if (p.kind === 'scientific_gap') {
    dim = 'scientific_rigor';
  } else if (
    /(配图|图注|图表|视觉|示意|tikz|figure|caption|table|diagram|plot|legend|visual|chart)/.test(hay)
  ) {
    dim = 'figure_visual';
  } else if (
    /(公式|方程|定理|引理|定义|符号|不变量|equation|formula|symbol|notation|theorem|lemma|definition|matrix)/.test(hay)
  ) {
    dim = 'formula_intuition';
  } else if (
    /(反例|类比|例子|比喻|画面|记忆|故事|环|counterexample|analogy|mental image|example|ring)/.test(hay)
  ) {
    dim = 'memory_anchor';
  } else if (
    /(悬念|好奇|反直觉|悖论|冲突|预期|缺口|动机|引言|开篇|摘要|paradox|curiosity|hook|opening|tension|expectation)/.test(
      hay,
    )
  ) {
    dim = 'curiosity_tension';
  } else if (
    /(量词|边界|局限|负结果|严谨|范围|证明|quantifier|boundary|limitation|proof|rigor|claim|scope)/.test(hay)
  ) {
    dim = 'scientific_rigor';
  } else {
    dim = 'prose_clarity';
  }

  const base = DIMENSION_META[dim];
  if (p.status === 'reject') return { ...base, tone: 'muted' };
  if (p.status === 'accept' || p.status === 'custom') return { ...base, tone: 'green' };
  if (dim === 'prose_clarity' && (p.severity === 'high' || p.guard_status === 'BLOCK')) {
    return { ...base, tone: 'red' };
  }
  return base;
}

/**
 * Collapse raw line-level PDF rects into sleek OUTER BOUNDING BOXES (one frame per contiguous passage block,
 * never line-by-line jail bars!). Column-aware: if a passage wraps from left column to right column on a
 * two-column paper, produces one crisp outer box per column instead of stretching across the page gutter.
 */
export function buildOuterPassageFrames(rects: number[][]): number[][] {
  if (!rects || rects.length === 0) return [];

  const valid = rects.filter((r) => r.length >= 4 && r[2] > r[0] && r[3] > r[1]);
  if (valid.length === 0) return [];

  // Detect true two-column wrap (no rect crossing center gutter, pieces strictly on left & strictly on right)
  const crossesCenter = valid.some((r) => r[0] < 0.45 && r[2] > 0.55);
  const leftCol = valid.filter((r) => r[2] <= 0.53);
  const rightCol = valid.filter((r) => r[0] >= 0.47);
  const colGroups: number[][][] =
    !crossesCenter && leftCol.length > 0 && rightCol.length > 0 && leftCol.length + rightCol.length === valid.length
      ? [leftCol, rightCol]
      : [valid];

  const out: number[][] = [];
  const PAD_X = 0.007;
  const PAD_Y = 0.0045;
  // Only split vertically if two fragments are separated by a large gap (~5+ blank lines)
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
      const minY = Math.max(0.005, Math.min(...cl.map((r) => r[1])) - PAD_Y);
      const maxX = Math.min(0.992, Math.max(...cl.map((r) => r[2])) + PAD_X);
      const maxY = Math.min(0.995, Math.max(...cl.map((r) => r[3])) + PAD_Y);
      out.push([minX, minY, maxX, maxY]);
    }
  }
  return out;
}
