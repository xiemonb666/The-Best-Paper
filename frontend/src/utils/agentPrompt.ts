import { describeGuardCheck } from '../components/GuardGlossary';
import type { UiLang } from '../i18n';
import type { AnalysisArtifact, CitationAuditReport, ExemplarRecord, MergedBlock, ProjectState, Proposal } from '../types';
import { classifyProposal, getDimensionLabel, getDimensionShortLabel } from './issueTaxonomy';

export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall through to execCommand fallback
  }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    ta.style.top = '0';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

/**
 * Single source of truth matching backend `patch/engine.py:effective_ops`:
 * uses `custom_ops` ONLY when `proposal.status === 'custom' && custom_ops.length > 0`.
 */
export function getEffectiveOps(proposal: Proposal) {
  if (proposal.status === 'custom' && proposal.custom_ops.length > 0) {
    return proposal.custom_ops;
  }
  return proposal.suggested_ops;
}

export function extractProposalSnippets(
  proposal: Proposal,
  nodeMap: Map<string, MergedBlock>,
): { original: string; revised: string; isPureDelete: boolean; isPureInsert: boolean } {
  // v10 fix: Aggregate ALL distinct source_anchors (not just source_anchors[0]!) so multi-op
  // cross-paragraph surgeries never diff Paragraph 1 against Paragraphs 1-15 concatenated!
  const seenSpans = new Set<string>();
  const origParts: string[] = [];
  for (const anc of proposal.source_anchors) {
    const blk = anc?.node_id ? nodeMap.get(anc.node_id) : undefined;
    if (!blk || !anc) continue;
    const baseStart = blk.anchor.utf16_start ?? blk.anchor.char_start;
    const ancStart = anc.utf16_start ?? anc.char_start;
    const ancEnd = anc.utf16_end ?? anc.char_end;
    const spanKey = `${anc.node_id}:${ancStart}:${ancEnd}`;
    if (seenSpans.has(spanKey)) continue;
    seenSpans.add(spanKey);
    const lo = Math.max(0, ancStart - baseStart);
    const hi = Math.min(blk.original_text.length, Math.max(lo, ancEnd - baseStart));
    const slice = blk.original_text.slice(lo, hi) || blk.original_text;
    if (slice.trim()) origParts.push(slice.trim());
  }
  const orig = origParts.join('\n');
  // Never present rejected/deferred proposals as active revised prose!
  if (proposal.status === 'reject' || proposal.status === 'deferred') {
    return { original: orig.trim(), revised: orig.trim(), isPureDelete: false, isPureInsert: false };
  }
  const ops = getEffectiveOps(proposal);
  if (!ops.length) {
    return { original: orig.trim(), revised: orig.trim(), isPureDelete: false, isPureInsert: false };
  }
  if (proposal.kind === 'delete' || ops.every((o) => o.op === 'delete')) {
    return { original: orig.trim(), revised: '', isPureDelete: true, isPureInsert: false };
  }
  if (proposal.kind === 'insert' && ops.length === 1 && ops[0].op === 'insert') {
    const appended = ops[0].new_text;
    const spacer = orig && !orig.endsWith(' ') && appended && !appended.startsWith(' ') ? ' ' : '';
    return {
      original: orig.trim(),
      revised: `${orig.trim()}${spacer}${appended.trim()}`.trim(),
      isPureDelete: false,
      isPureInsert: true,
    };
  }
  if (proposal.kind === 'move') {
    const insOp = ops.find((o) => o.op === 'insert');
    return { original: orig.trim(), revised: (insOp?.new_text || orig).trim(), isPureDelete: false, isPureInsert: false };
  }
  const rev = ops
    .filter((o) => o.op !== 'delete')
    .map((o) => o.new_text)
    .join('\n');
  return { original: orig.trim(), revised: rev.trim(), isPureDelete: false, isPureInsert: false };
}

function resolveFileLocation(proposal: Proposal, state: ProjectState, lang: UiLang): string {
  const anc = proposal.source_anchors[0];
  if (!anc) return state.project.entrypoint;
  const file = state.files.find((f) => f.id === anc.source_file_id);
  const path = file?.path || state.project.entrypoint;
  const lines =
    anc.line_start > 0
      ? anc.line_end > anc.line_start
        ? `L${anc.line_start}–L${anc.line_end}`
        : `L${anc.line_start}`
      : '';
  const page = anc.pdf_page ? (lang === 'en' ? `PDF p.${anc.pdf_page}` : `PDF 第 ${anc.pdf_page} 页`) : '';
  return [path, lines, page].filter(Boolean).join(' · ');
}

/** Build a clean, immediately executable Agent prompt for ONE highlighted issue on the PDF (strictly localized EN/ZH). */
export function buildSingleAgentPrompt(params: {
  proposal: Proposal;
  index: number;
  state: ProjectState;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  analysis?: AnalysisArtifact | null;
  lang?: UiLang;
}): string {
  const { proposal, index, state, nodeMap, exemplars, analysis, lang = 'en' } = params;
  const isEn = lang === 'en';
  const meta = classifyProposal(proposal);
  const dimLabel = getDimensionLabel(meta, lang);
  const dimShort = getDimensionShortLabel(meta, lang);
  const loc = resolveFileLocation(proposal, state, lang);
  const { original, revised, isPureDelete } = extractProposalSnippets(proposal, nodeMap);
  const isLatex = state.project.format === 'latex';
  const fence = isLatex ? '```latex' : '```markdown';
  const numStr = String(index).padStart(2, '0');

  const lines: string[] = [];
  if (isEn) {
    lines.push(`# Follow-Up Refinement Brief #${numStr} (${dimLabel})`);
    lines.push('');
    lines.push(
      "> **Source-File Sync Note**: If you have not yet exported Paper Studio's preview edits to disk, your local file still holds the **Original Snippet** below; if you already exported, locate the **Current Revised Draft** below and refine it while preserving whole-paper coherence.",
    );
    lines.push('');
    lines.push(`- **Project**: \`${state.project.name}\` (format: ${state.project.format})`);
    lines.push(`- **Target Location**: \`${loc}\`${proposal.section_title ? ` (Section: ${proposal.section_title})` : ''}`);
    lines.push(`- **Dimension**: ${dimLabel} (${dimShort}) — ${proposal.title || proposal.category}`);
    if (analysis?.narrative.core_scientific_question) {
      lines.push(`- **Core Scientific Question**: ${analysis.narrative.core_scientific_question}`);
    }
    lines.push('');

    if (proposal.kind === 'keep') {
      lines.push('## Recommendation: Preserve Original Passage');
      lines.push(`- **Why keep intact**: ${proposal.why_hard_to_read}`);
      if (original) {
        lines.push('', '### Original Snippet', fence, original, '```');
      }
      return lines.join('\n');
    }

    if (proposal.kind === 'scientific_gap') {
      lines.push('## Scientific Evidence Gap (Do Not Mask with Prose)');
      lines.push(`- **Gap Diagnosis**: ${proposal.why_hard_to_read}`);
      lines.push(`- **Recommended Action**: ${proposal.how_revised}`);
      lines.push(
        '- **Hard Rule**: Never fabricate derivations, experiments, or stronger claims; verify with the author and either add real evidence or scope the claim honestly.',
      );
      if (original) {
        lines.push('', '### Linked Original Snippet', fence, original, '```');
      }
      return lines.join('\n');
    }

    lines.push('## 1. Diagnosis');
    lines.push(`- **Issue**: ${proposal.why_hard_to_read || 'Needs elevation'}`);
    if (proposal.reader_misconception) lines.push(`- **Likely Reader Misconception**: ${proposal.reader_misconception}`);
    if (proposal.reader_expectation_before || proposal.reader_expectation_gap) {
      lines.push(
        `- **Expectation Gap**: ${[proposal.reader_expectation_before, proposal.reader_expectation_gap].filter(Boolean).join(' -> ')}`,
      );
    }
    lines.push('');

    lines.push('## 2. Revision Rationale & Curiosity Payoff');
    if (proposal.what_changed_summary) lines.push(`- **What Changed**: ${proposal.what_changed_summary}`);
    if (proposal.scientific_charm_hook) lines.push(`- **Curiosity / Memory Target**: ${proposal.scientific_charm_hook}`);
    lines.push(
      `- **How to Revise**: ${proposal.how_revised || 'Rewrite with clearer motivation and tighter prose while preserving every scientific invariant.'}`,
    );
    if (proposal.reader_takeaway_after) lines.push(`- **Intended Reader Takeaway**: ${proposal.reader_takeaway_after}`);
    if (proposal.tradeoff_cost) lines.push(`- **Tradeoff / Cost**: ${proposal.tradeoff_cost}`);

    const linkedEx = proposal.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);
    if (linkedEx.length > 0) {
      lines.push('', '## 3. Primary-Source Exemplars (With Failure Boundaries)');
      for (const ex of linkedEx) {
        lines.push(`- **${ex.id} · ${ex.title}** (${ex.venue}): ${ex.transferable_move}`);
        if (ex.when_it_fails) lines.push(`  - *When NOT to copy*: ${ex.when_it_fails}`);
      }
    }

    lines.push('', '## 4. Scientific Guard Invariants (Non-Negotiable)');
    lines.push(
      '- Never alter mathematical conditions, quantifier order (for all / exists), numerical values, units, denominators, inequality direction, or negative-result bounds.',
    );
    if (isLatex) {
      lines.push('- Never delete or mutate existing `\\label{...}`, `\\ref{...}`, `\\eqref{...}`, `\\cite{...}`, or author macros.');
    }
    for (const cond of proposal.guard_conditions) lines.push(`- ${cond}`);
    for (const chk of proposal.guard_checks) {
      if (chk.status === 'BLOCK' || chk.status === 'WARN') {
        const desc = describeGuardCheck(chk.code, chk.message, chk.details, 'en');
        lines.push(`- **Guard Alert [${desc.title}]**: ${desc.explain}`);
      }
    }

    if (original) {
      lines.push('', '## 5. Original Snippet', fence, original, '```');
    }
    if (isPureDelete) {
      lines.push('', '## 6. Current Revised Action', '- Pure deletion of redundant span above (verify surrounding transitions stay grammatical).');
    } else if (revised && revised !== original) {
      lines.push('', '## 6. Current Revised Draft (Refine Incrementally From Here)', fence, revised, '```');
    }

    lines.push('', '## Execution Instructions');
    if (meta.dimension === 'figure_visual') {
      lines.push(
        'Refine this figure/table or caption incrementally: verify its epistemic necessity, placement, proportions, and self-contained caption so every symbol and number stays 100% consistent with body prose and equations.',
      );
    } else if (meta.dimension === 'formula_clarity') {
      lines.push(
        'Refine this equation passage while preserving 100% mathematical equivalence and consistent notation: motivate before the equation, highlight the dominant term or baseline reduction afterward, and check neighboring sections for seamless handoff.',
      );
    } else {
      lines.push(
        isLatex
          ? 'Locate the target passage, refine it on top of the current draft to heighten scientific clarity, epistemic pull, and cross-section continuity, keep all math bounds and LaTeX references intact, and summarize the changes.'
          : 'Locate the target passage, refine it on top of the current draft for cross-section continuity, curiosity pull, and restrained scholarly voice while keeping all scientific facts intact.',
      );
    }
    return lines.join('\n');
  }

  // Chinese prompt
  lines.push(`# 基于当前已改稿继续精修指令 #${numStr}（${dimLabel}）`);
  lines.push('');
  lines.push(
    '> **源码同步提示**：若尚未把 Paper Studio 的预览修改导出到本地磁盘，本地 `.tex`/`.md` 仍为下方的**原稿定位片段**；若已导出，请直接定位下方的**当前已改稿片段**并在此基础上继续精修，保持全篇上下文连贯。',
  );
  lines.push('');
  lines.push(`- **论文项目**：\`${state.project.name}\`（格式：${state.project.format}）`);
  lines.push(`- **目标位置**：\`${loc}\`${proposal.section_title ? `（章节：${proposal.section_title}）` : ''}`);
  lines.push(`- **问题类型**：${dimLabel}（${dimShort}）— ${proposal.title || proposal.category}`);
  if (analysis?.narrative.core_scientific_question) {
    lines.push(`- **全文核心科学问题**：${analysis.narrative.core_scientific_question}`);
  }
  lines.push('');

  if (proposal.kind === 'keep') {
    lines.push('## 处理建议：保留原文（不要过度修改）');
    lines.push(`- **保留理由**：${proposal.why_hard_to_read}`);
    if (original) lines.push('', '### 原文片段', fence, original, '```');
    return lines.join('\n');
  }

  if (proposal.kind === 'scientific_gap') {
    lines.push('## 科学证据缺口提示（严禁靠润色掩盖）');
    lines.push(`- **缺口诊断**：${proposal.why_hard_to_read}`);
    lines.push(`- **建议动作**：${proposal.how_revised}`);
    lines.push('- **红线**：请勿伪造推导、实验数据或强行拔高结论；请先与作者核实并补充真实证明/实验，或在文中诚实限定适用范围。');
    if (original) lines.push('', '### 关联原文片段', fence, original, '```');
    return lines.join('\n');
  }

  lines.push('## 1. 当前问题诊断');
  lines.push(`- **问题所在**：${proposal.why_hard_to_read || '待优化'}`);
  if (proposal.reader_misconception) lines.push(`- **读者容易产生的误解**：${proposal.reader_misconception}`);
  if (proposal.reader_expectation_before || proposal.reader_expectation_gap) {
    lines.push(
      `- **读者认知断层**：${[proposal.reader_expectation_before, proposal.reader_expectation_gap].filter(Boolean).join(' → ')}`,
    );
  }
  lines.push('');

  lines.push('## 2. 改稿思路、具体变化与科学趣味目标');
  if (proposal.what_changed_summary) lines.push(`- **改后核心变化与增益**：${proposal.what_changed_summary}`);
  if (proposal.scientific_charm_hook) lines.push(`- **科学趣味与记忆点目标**：${proposal.scientific_charm_hook}`);
  lines.push(`- **具体改法**：${proposal.how_revised || '在不改变任何科学条件的前提下重写得更清晰有张力。'}`);
  if (proposal.reader_takeaway_after) lines.push(`- **期望改后读者感受**：${proposal.reader_takeaway_after}`);
  if (proposal.tradeoff_cost) lines.push(`- **修改权衡**：${proposal.tradeoff_cost}`);

  const linkedEx = proposal.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);
  if (linkedEx.length > 0) {
    lines.push('', '## 3. 顶会原论文写法参考（注意适用边界）');
    for (const ex of linkedEx) {
      lines.push(`- **${ex.id} · ${ex.title}**（${ex.venue}）：${ex.transferable_move}`);
      if (ex.when_it_fails) lines.push(`  - *何时不要照搬*：${ex.when_it_fails}`);
    }
  }

  lines.push('', '## 4. 不可破坏的科学红线（必须严格遵守）');
  lines.push('- 严禁改动任何数学条件、量词顺序（for all / exists）、数值、单位、分母、不等号方向或负结果边界。');
  if (isLatex) {
    lines.push('- 严禁删除或修改现有的 `\\label{...}`、`\\ref{...}`、`\\eqref{...}`、`\\cite{...}` 与自定义宏命令。');
  }
  for (const cond of proposal.guard_conditions) lines.push(`- ${cond}`);
  for (const chk of proposal.guard_checks) {
    if (chk.status === 'BLOCK' || chk.status === 'WARN') {
      const desc = describeGuardCheck(chk.code, chk.message, chk.details, 'zh');
      lines.push(`- **守卫提醒 [${desc.title}]**：${desc.explain}`);
    }
  }

  if (original) lines.push('', '## 5. 原稿精准定位片段', fence, original, '```');
  if (isPureDelete) {
    lines.push('', '## 6. 当前已改操作', '- 删去上述冗余片段（请核对删除后前后句衔接自然）。');
  } else if (revised && revised !== original) {
    lines.push('', '## 6. 当前已改稿片段（请直接在此版基础上继续精修改良，并同步核查前后文衔接）', fence, revised, '```');
  }

  lines.push('', '## 执行要求（贯穿上下文精修）');
  if (meta.dimension === 'figure_visual') {
    lines.push(
      '请在当前已改稿的基础上进一步精修上述图表或图注：核对图表存在必要性、落点页码、尺幅比例与自包含图注（10 秒看懂论点与对比基线），并确保图内符号、数值与正文公式、前文悬念 100% 贯通。',
    );
  } else if (meta.dimension === 'formula_clarity') {
    lines.push(
      '请在当前已改稿的基础上进一步打磨上述公式或符号段落：100% 保持数学等价与全文符号统一，凸显主导项并在式前发问、式后给直觉/特例检验，同时检查与前后节符号及推导主线的连贯性。',
    );
  } else {
    lines.push(
      isLatex
        ? '请直接定位当前已改稿中的对应片段，在已有改写基础上进一步提升科学趣味、表达自然度与上下文流畅衔接（避免局部孤立修补导致前后声线或术语割裂）；保持所有数学条件、\\cite/\\ref/\\label 与 LaTeX 语法完整不变，完成后汇报改良要点。'
        : '请直接定位当前已改稿中的对应片段继续精修，确保与全文上下文、好奇心主线和去防御声线完全一致，并保持科学事实不变。',
    );
  }
  return lines.join('\n');
}

/** Build a unified WHOLE-PAPER-COHERENT Agent continuation prompt for MULTIPLE user-selected passages (EN/ZH). */
export function buildMultiRefineAgentPrompt(params: {
  selectedProposals: Proposal[];
  proposalIndexMap: Map<string, number>;
  state: ProjectState;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  analysis?: AnalysisArtifact | null;
  lang?: UiLang;
}): string {
  const { selectedProposals, proposalIndexMap, state, nodeMap, exemplars, analysis, lang = 'en' } = params;
  const isEn = lang === 'en';
  const isLatex = state.project.format === 'latex';
  const fence = isLatex ? '```latex' : '```markdown';
  const lines: string[] = [];

  if (isEn) {
    lines.push(`# Joint Multi-Passage Refinement Brief (${selectedProposals.length} Selected Locations)`);
    lines.push('');
    lines.push(
      `> **Core Instruction**: Paper Studio has already completed a full first-pass elevation. The author inspected the manuscript and selected **${selectedProposals.length} passages** below for cohesive follow-up refinement. Refine them **jointly on top of the current revised draft**, keeping terminology, curiosity pull, and scholarly voice seamless across sections.`,
    );
    lines.push('');
    lines.push(`- **Project**: \`${state.project.name}\` (entrypoint: \`${state.project.entrypoint}\`, format: ${state.project.format})`);
    if (analysis?.narrative.core_scientific_question) {
      lines.push(`- **Core Scientific Question**: ${analysis.narrative.core_scientific_question}`);
    }
    if (analysis?.narrative.signature_analogy_or_paradox) {
      lines.push(`- **Signature Mental Model / Tension (keep unified)**: ${analysis.narrative.signature_analogy_or_paradox}`);
    }
    lines.push('');
    lines.push('## Global Guardrails & Continuity Requirements');
    lines.push('1. **Refine incrementally**: Edit on top of the current revised draft without reverting valid improvements elsewhere.');
    lines.push('2. **Cross-section coherence**: When tightening hooks, notation, or captions in one selected span, check neighboring transitions and the other selected spans.');
    lines.push('3. **Scientific fidelity veto**: Never alter math conditions, quantifier order, numbers/units/denominators, negative results, or LaTeX `\\label`/`\\ref`/`\\cite`.');
    lines.push('');

    selectedProposals.forEach((p, order) => {
      const idx = proposalIndexMap.get(p.id) ?? order + 1;
      const meta = classifyProposal(p);
      const loc = resolveFileLocation(p, state, 'en');
      const { original, revised, isPureDelete } = extractProposalSnippets(p, nodeMap);
      lines.push('---');
      lines.push(`## Item ${order + 1}/${selectedProposals.length} · #${String(idx).padStart(2, '0')} [${getDimensionLabel(meta, 'en')}] ${p.title || p.category}`);
      lines.push(`- **Location**: \`${loc}\`${p.section_title ? ` (${p.section_title})` : ''}`);
      lines.push(`- **Diagnosis**: ${p.why_hard_to_read || '—'}`);
      if (p.what_changed_summary) lines.push(`- **First-Pass Change**: ${p.what_changed_summary}`);
      if (p.scientific_charm_hook) lines.push(`- **Curiosity / Memory Target**: ${p.scientific_charm_hook}`);
      if (p.how_revised) lines.push(`- **First-Pass Strategy**: ${p.how_revised}`);
      if (p.guard_conditions.length > 0) lines.push(`- **Invariants**: ${p.guard_conditions.join('; ')}`);
      const linkedEx = p.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);
      if (linkedEx.length > 0) {
        lines.push(`- **Exemplars**: ${linkedEx.map((ex) => `${ex.id} "${ex.title}" (${ex.venue})`).join('; ')}`);
      }
      if (original) lines.push('', '**Original Snippet:**', fence, original, '```');
      if (isPureDelete) lines.push('', '**Current Action:** Delete redundant span above.');
      else if (revised && revised !== original) lines.push('', '**Current Revised Draft (refine from here):**', fence, revised, '```');
      lines.push('');
    });

    lines.push('---');
    lines.push('## Verification Checklist');
    lines.push('After refining all selected passages, report changes item by item and verify: (1) unbroken curiosity arc, (2) consistent notation and scholarly voice across sections, and (3) 100% lossless LaTeX compilation and mathematical equivalence.');
    return lines.join('\n');
  }

  lines.push(`# 多点联动精修指令（共选中 ${selectedProposals.length} 处 · 基于当前已改稿继续改良）`);
  lines.push('');
  lines.push(
    `> **核心指令**：Paper Studio 已按 Best-Paper 底层标准完成了整篇论文的首轮全盘优化。作者逐页审阅改后成稿后，勾选了下方 **${selectedProposals.length} 处**需要进一步精修的位置。请你在**当前已改稿的基础上**联合精修这 ${selectedProposals.length} 处，并确保每一处改动都**贯穿全文上下文**（好奇心主线前后呼应、术语/类比/去防御声线全篇一致、严禁孤立修补造成跨节割裂）。`,
  );
  lines.push('');
  lines.push(`- **论文项目**：\`${state.project.name}\`（主入口：\`${state.project.entrypoint}\`，格式：${state.project.format}）`);
  if (analysis?.narrative.core_scientific_question) {
    lines.push(`- **全文核心科学问题主线**：${analysis.narrative.core_scientific_question}`);
  }
  if (analysis?.narrative.signature_analogy_or_paradox) {
    lines.push(`- **全篇核心心智锚点（须前后统一）**：${analysis.narrative.signature_analogy_or_paradox}`);
  }
  lines.push('');
  lines.push('## 全局不可破坏红线与全稿贯通要求');
  lines.push('1. **基于已改稿增量精修**：直接修改当前优化版文稿中的对应片段，不要回退其他段落已完成的合理优化。');
  lines.push('2. **全稿上下文贯穿**：若某处调整了悬念设问、核心称谓、去防御措辞或图表表述，请同步检查其余选中处及相邻章节衔接是否完全连贯。');
  lines.push('3. **科学保真一票否决**：严禁改动任何数学条件、量词顺序、数值/单位/分母、负结果边界及 LaTeX `\\label`/`\\ref`/`\\cite`。');
  lines.push('');

  selectedProposals.forEach((p, order) => {
    const idx = proposalIndexMap.get(p.id) ?? order + 1;
    const meta = classifyProposal(p);
    const loc = resolveFileLocation(p, state, 'zh');
    const { original, revised, isPureDelete } = extractProposalSnippets(p, nodeMap);
    lines.push('---');
    lines.push(`## 待精修项 ${order + 1}/${selectedProposals.length} · #${String(idx).padStart(2, '0')} [${meta.label}] ${p.title || p.category}`);
    lines.push(`- **位置**：\`${loc}\`${p.section_title ? `（${p.section_title}）` : ''}`);
    lines.push(`- **原稿诊断**：${p.why_hard_to_read || '—'}`);
    if (p.what_changed_summary) lines.push(`- **首轮已做优化**：${p.what_changed_summary}`);
    if (p.scientific_charm_hook) lines.push(`- **好奇心/记忆点目标**：${p.scientific_charm_hook}`);
    if (p.how_revised) lines.push(`- **首轮修改思路**：${p.how_revised}`);
    if (p.guard_conditions.length > 0) lines.push(`- **不可动科学条件**：${p.guard_conditions.join('；')}`);
    const linkedEx = p.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);
    if (linkedEx.length > 0) {
      lines.push(`- **佳作参考**：${linkedEx.map((ex) => `${ex.id}《${ex.title}》(${ex.venue})`).join('；')}`);
    }
    if (original) lines.push('', '**原稿对照：**', fence, original, '```');
    if (isPureDelete) lines.push('', '**当前已改动作：** 删除上述冗余片段。');
    else if (revised && revised !== original) lines.push('', '**当前已改稿（请在此基础上继续精修）：**', fence, revised, '```');
    lines.push('');
  });

  lines.push('---');
  lines.push('## 联合精修验收标准');
  lines.push('完成全部精修后，请逐项汇报修改要点，并通读修改涉及的章节首尾，确认：1) 好奇心主线前后呼应；2) 术语与声线全篇一致；3) LaTeX 编译与数学条件 100% 无损。');
  return lines.join('\n');
}

/** Build a complete Whole-Paper Agent Revision Brief bundling narrative arc + all actionable issues (EN/ZH). */
export function buildWholePaperAgentPrompt(params: {
  proposals: Proposal[];
  proposalIndexMap: Map<string, number>;
  state: ProjectState;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  analysis?: AnalysisArtifact | null;
  lang?: UiLang;
}): string {
  const { proposals, proposalIndexMap, state, nodeMap, exemplars, analysis, lang = 'en' } = params;
  const isEn = lang === 'en';
  const actionable = proposals.filter(
    (p) => p.kind !== 'keep' && p.kind !== 'scientific_gap' && p.status !== 'reject' && p.status !== 'deferred',
  );
  const keeps = proposals.filter((p) => p.kind === 'keep');
  const gaps = proposals.filter((p) => p.kind === 'scientific_gap');
  const lines: string[] = [];

  if (isEn) {
    lines.push(`# Whole-Paper Scientific Reading & Revision Brief: ${state.project.name}`);
    lines.push('');
    lines.push(`- **Entrypoint**: \`${state.project.entrypoint}\` (${state.files.length} source file(s), format: ${state.project.format})`);
    lines.push('- **Core Objective**: Elevate epistemic pull, structural clarity, equation intuition, and lasting scientific memorability without sacrificing a single mathematical or empirical invariant.');

    if (analysis?.narrative) {
      const nar = analysis.narrative;
      lines.push('', '## Whole-Paper Narrative Anchors');
      if (nar.core_scientific_question) lines.push(`- **Core Scientific Question**: ${nar.core_scientific_question}`);
      if (nar.signature_analogy_or_paradox) lines.push(`- **Mental Model / Counterintuitive Tension**: ${nar.signature_analogy_or_paradox}`);
      if (nar.intro_pacing_diagnosis) lines.push(`- **Intro Pacing & Anti-Defense Audit**: ${nar.intro_pacing_diagnosis}`);
      if (nar.figure_audit_summary) lines.push(`- **Visual & Figure Narrative Audit**: ${nar.figure_audit_summary}`);
      if (nar.lunch_retell_three_sentences.length > 0) {
        lines.push('- **Target 3-Sentence Lunch Retell**:');
        nar.lunch_retell_three_sentences.forEach((s, i) => lines.push(`  ${i + 1}. ${s}`));
      }
      if (nar.next_day_lab_question) lines.push(`- **Next-Day Lab Follow-Up Question**: ${nar.next_day_lab_question}`);
    }

    lines.push('', '## Global Scientific Guard Rules');
    lines.push('1. Never alter theorem conditions, assumption scopes, quantifier order, numbers, units, denominators, inequality direction, or negative-result boundaries.');
    lines.push('2. Never delete or corrupt existing `\\label`, `\\ref`, `\\eqref`, `\\cite`, or symbol definitions.');
    lines.push('3. Never mask missing proofs or missing experiments with rhetoric.');

    lines.push('', `## Actionable Revision Checklist (${actionable.length} items)`);
    for (const p of actionable) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      const meta = classifyProposal(p);
      const loc = resolveFileLocation(p, state, 'en');
      const { original, revised, isPureDelete } = extractProposalSnippets(p, nodeMap);
      const exIds = p.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);

      lines.push('', `### #${String(idx).padStart(2, '0')} [${getDimensionLabel(meta, 'en')}] ${p.title || p.category}`);
      lines.push(`- **Location**: \`${loc}\``);
      lines.push(`- **Issue**: ${p.why_hard_to_read}`);
      if (p.scientific_charm_hook) lines.push(`- **Curiosity Goal**: ${p.scientific_charm_hook}`);
      lines.push(`- **Revision Strategy**: ${p.how_revised}`);
      if (exIds.length > 0) {
        lines.push(`- **Exemplars**: ${exIds.map((e) => `${e.id}(${e.venue}): ${e.transferable_move}`).join('; ')}`);
      }
      if (p.guard_conditions.length > 0) lines.push(`- **Invariants**: ${p.guard_conditions.join('; ')}`);
      if (original) {
        lines.push(`- **Original Anchor**: \`${original.replace(/\s+/g, ' ').slice(0, 260)}${original.length > 260 ? '…' : ''}\``);
      }
      if (isPureDelete) {
        lines.push('- **Proposed Action**: Delete this redundant span.');
      } else if (revised && revised !== original) {
        lines.push('- **Proposed Revision**:', '```text', revised, '```');
      }
    }

    if (keeps.length > 0) {
      lines.push('', '## Strong Original Passages to Keep Intact');
      for (const p of keeps) {
        const idx = proposalIndexMap.get(p.id) ?? 0;
        lines.push(`- #${String(idx).padStart(2, '0')} (${resolveFileLocation(p, state, 'en')}): ${p.title} — ${p.why_hard_to_read}`);
      }
    }
    if (gaps.length > 0) {
      lines.push('', '## Honest Scientific Evidence Gaps (Verify With Author, Never Fabricate)');
      for (const p of gaps) {
        const idx = proposalIndexMap.get(p.id) ?? 0;
        lines.push(`- #${String(idx).padStart(2, '0')} (${resolveFileLocation(p, state, 'en')}): ${p.title} — ${p.why_hard_to_read}`);
      }
    }

    lines.push('', 'Apply each item carefully, verify LaTeX syntax and cross-reference integrity after each group, and summarize all completed edits.');
    return lines.join('\n');
  }

  lines.push(`# 整篇论文科学阅读体验与改稿任务包：${state.project.name}`);
  lines.push('');
  lines.push(`- **主入口文件**：\`${state.project.entrypoint}\`（共 ${state.files.length} 个源文件，格式：${state.project.format}）`);
  lines.push('- **核心目标**：在不牺牲一丝科学严谨性的前提下，增强论文的科学趣味、好奇心张力、公式直觉落位与长期科学记忆点。');

  if (analysis?.narrative) {
    const nar = analysis.narrative;
    lines.push('', '## 全文科学叙事锚点');
    if (nar.core_scientific_question) lines.push(`- **核心科学问题**：${nar.core_scientific_question}`);
    if (nar.signature_analogy_or_paradox) lines.push(`- **核心心智类比 / 反直觉张力（含适用边界）**：${nar.signature_analogy_or_paradox}`);
    if (nar.intro_pacing_diagnosis) lines.push(`- **引言节奏与过度防御体检**：${nar.intro_pacing_diagnosis}`);
    if (nar.figure_audit_summary) lines.push(`- **全篇配图与视觉体检**：${nar.figure_audit_summary}`);
    if (nar.lunch_retell_three_sentences.length > 0) {
      lines.push('- **期望读者读完后能在午饭时讲给朋友听的三句话**：');
      nar.lunch_retell_three_sentences.forEach((s, i) => lines.push(`  ${i + 1}. ${s}`));
    }
    if (nar.next_day_lab_question) lines.push(`- **期望激发读者回实验室继续思考的问题**：${nar.next_day_lab_question}`);
  }

  lines.push('', '## 全局科学守卫红线');
  lines.push('1. 绝不改变任何定理条件、假设范围、量词顺序、数值、单位、分母、不等式方向或负结果边界。');
  lines.push('2. 绝不删除或改动已有 `\\label`/`\\ref`/`\\eqref`/`\\cite` 与数学符号含义。');
  lines.push('3. 绝不靠修辞包装掩盖真实的证明缺口或实验缺失。');

  lines.push('', `## 待修改项清单（共 ${actionable.length} 处，按页码与原文顺序排列）`);
  for (const p of actionable) {
    const idx = proposalIndexMap.get(p.id) ?? 0;
    const meta = classifyProposal(p);
    const loc = resolveFileLocation(p, state, 'zh');
    const { original, revised, isPureDelete } = extractProposalSnippets(p, nodeMap);
    const exIds = p.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);

    lines.push('', `### #${String(idx).padStart(2, '0')} [${meta.label}] ${p.title || p.category}`);
    lines.push(`- **位置**：\`${loc}\``);
    lines.push(`- **问题**：${p.why_hard_to_read}`);
    if (p.scientific_charm_hook) lines.push(`- **科学趣味目标**：${p.scientific_charm_hook}`);
    lines.push(`- **改法思路**：${p.how_revised}`);
    if (exIds.length > 0) {
      lines.push(`- **参考顶会范例**：${exIds.map((e) => `${e.id}(${e.venue}): ${e.transferable_move}`).join('；')}`);
    }
    if (p.guard_conditions.length > 0) lines.push(`- **本处不可动条件**：${p.guard_conditions.join('；')}`);
    if (original) {
      lines.push(`- **原文定位**：\`${original.replace(/\s+/g, ' ').slice(0, 260)}${original.length > 260 ? '…' : ''}\``);
    }
    if (isPureDelete) {
      lines.push('- **参考动作**：删除上述冗余片段。');
    } else if (revised && revised !== original) {
      lines.push('- **参考改写**：', '```text', revised, '```');
    }
  }

  if (keeps.length > 0) {
    lines.push('', '## 明确保留的原文佳段（请勿过度修改）');
    for (const p of keeps) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      lines.push(`- #${String(idx).padStart(2, '0')}（${resolveFileLocation(p, state, 'zh')}）：${p.title} — ${p.why_hard_to_read}`);
    }
  }
  if (gaps.length > 0) {
    lines.push('', '## 科学证据缺口（需与作者核实，禁止编造）');
    for (const p of gaps) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      lines.push(`- #${String(idx).padStart(2, '0')}（${resolveFileLocation(p, state, 'zh')}）：${p.title} — ${p.why_hard_to_read}`);
    }
  }

  lines.push('', '请逐项完成修改，每改完一组即检查 LaTeX 语法与引用完整性，并在完成后给出修改汇总。');
  return lines.join('\n');
}

/** Build an Agent prompt to verify & fix problematic or hallucinated BibTeX citations (EN/ZH). */
export function buildCitationFixAgentPrompt(audit: CitationAuditReport, state: ProjectState, lang: UiLang = 'en'): string {
  const isEn = lang === 'en';
  const flagged = audit.entries.filter(
    (e) =>
      e.verification_status === 'SUSPECT_HALLUCINATION' ||
      e.verification_status === 'METADATA_MISMATCH' ||
      e.verification_status === 'UNDEFINED_KEY' ||
      e.verification_status === 'NO_CONFIDENT_MATCH' ||
      e.local_issues.length > 0,
  );
  const lines: string[] = [];

  if (isEn) {
    lines.push(`# Bibliography Verification & Citation Fix Brief: ${state.project.name}`);
    lines.push('');
    lines.push(
      `- **Verification Mode**: ${audit.mode === 'online' ? 'Online authoritative lookup (CrossRef + OpenAlex + arXiv)' : 'Local offline BibTeX structure check'}`,
    );
    lines.push(
      `- **Summary**: ${audit.total_bib_entries} entries · ${audit.total_cited_keys} cited · ${audit.verified_count} verified · ${audit.mismatch_count} mismatches · ${audit.suspect_hallucination_count} suspect · ${audit.undefined_keys.length} undefined keys`,
    );
    lines.push('', '## Flagged Entries to Verify & Repair');
    for (const e of flagged) {
      lines.push(`### \`${e.key}\` [${e.verification_status}]`);
      if (e.raw_title) lines.push(`- **BibTeX Title**: ${e.raw_title} (${e.raw_year || 'missing year'})`);
      if (e.raw_authors) lines.push(`- **BibTeX Authors**: ${e.raw_authors}`);
      const locIssues = e.local_issues_en?.length ? e.local_issues_en : e.local_issues;
      if (locIssues.length) lines.push(`- **Local Issues**: ${locIssues.join(', ')}`);
      const mis = e.mismatches_en?.length ? e.mismatches_en : e.mismatches;
      if (mis.length) lines.push(`- **Registry Mismatches**: ${mis.join('; ')}`);
      if (e.matched_title) {
        lines.push(`- **Registry Hit (${e.matched_source})**: ${e.matched_title} (${e.matched_year}) ${e.matched_url}`);
      }
      const expl = e.explanation_en || e.explanation;
      if (expl) lines.push(`- **Notes**: ${expl}`);
      lines.push('');
    }
    lines.push('## Strict Rules');
    lines.push('1. For `SUSPECT_HALLUCINATION` or `NO_CONFIDENT_MATCH`, never invent a replacement from memory — verify via primary sources or ask the author to replace/remove the entry.');
    lines.push('2. For `METADATA_MISMATCH`, update the `.bib` title, authors, year, venue, or DOI to match the authoritative record while preserving the existing `\\cite{key}` key.');
    return lines.join('\n');
  }

  lines.push(`# 论文参考文献核查与修复指令：${state.project.name}`);
  lines.push('');
  lines.push(`- **核查模式**：${audit.mode === 'online' ? 'CrossRef + OpenAlex + arXiv 权威在线反查' : '本地 BibTeX 结构核查（尚未联网反查）'}`);
  lines.push(
    `- **统计**：总条目 ${audit.total_bib_entries} · 正文引用 ${audit.total_cited_keys} · 已核实 ${audit.verified_count} · 字段偏差 ${audit.mismatch_count} · 疑似幻觉 ${audit.suspect_hallucination_count} · 未定义引用键 ${audit.undefined_keys.length}`,
  );
  lines.push('', '## 待核实与修复条目');
  for (const e of flagged) {
    lines.push(`### \`${e.key}\` [${e.verification_status}]`);
    if (e.raw_title) lines.push(`- **原 BibTeX 标题**：${e.raw_title} (${e.raw_year || '缺年份'})`);
    if (e.raw_authors) lines.push(`- **原 BibTeX 作者**：${e.raw_authors}`);
    if (e.local_issues.length) lines.push(`- **本地结构问题**：${e.local_issues.join('、')}`);
    if (e.mismatches.length) lines.push(`- **权威库比对差异**：${e.mismatches.join('；')}`);
    if (e.matched_title) {
      lines.push(`- **权威检索命中 (${e.matched_source})**：${e.matched_title} (${e.matched_year}) ${e.matched_url}`);
    }
    if (e.explanation) lines.push(`- **说明**：${e.explanation}`);
    lines.push('');
  }
  lines.push('## 严格红线');
  lines.push('1. 对 `SUSPECT_HALLUCINATION` 或 `NO_CONFIDENT_MATCH` 条目，严禁凭记忆瞎编替换文献；请通过权威数据库核实真实文献或提醒作者删除/替换。');
  lines.push('2. 对 `METADATA_MISMATCH` 条目，请按权威链接更新 `.bib` 中的作者、标题、年份、会议或 DOI，保持原有 `\\cite{key}` 不破坏正文引用。');
  return lines.join('\n');
}
