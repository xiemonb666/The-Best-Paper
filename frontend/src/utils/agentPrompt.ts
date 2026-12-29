import { describeGuardCheck } from '../components/GuardGlossary';
import type { AnalysisArtifact, CitationAuditReport, ExemplarRecord, MergedBlock, ProjectState, Proposal } from '../types';
import { classifyProposal } from './issueTaxonomy';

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

export function extractProposalSnippets(
  proposal: Proposal,
  nodeMap: Map<string, MergedBlock>,
): { original: string; revised: string } {
  const anc = proposal.source_anchors[0];
  const blk = anc?.node_id ? nodeMap.get(anc.node_id) : undefined;
  let orig = '';
  if (blk && anc) {
    const lo = Math.max(0, anc.char_start - blk.anchor.char_start);
    const hi = Math.min(blk.original_text.length, Math.max(lo, anc.char_end - blk.anchor.char_start));
    orig = blk.original_text.slice(lo, hi) || blk.original_text;
  }
  const ops = proposal.custom_ops.length ? proposal.custom_ops : proposal.suggested_ops;
  const rev = ops.length > 0 ? ops.map((o) => o.new_text).join('\n') : orig;
  return { original: orig.trim(), revised: rev.trim() };
}

function resolveFileLocation(proposal: Proposal, state: ProjectState): string {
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
  const page = anc.pdf_page ? `PDF 第 ${anc.pdf_page} 页` : '';
  return [path, lines, page].filter(Boolean).join(' · ');
}

/** Build a clean, immediately executable Agent prompt for ONE highlighted issue on the PDF. */
export function buildSingleAgentPrompt(params: {
  proposal: Proposal;
  index: number;
  state: ProjectState;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  analysis?: AnalysisArtifact | null;
}): string {
  const { proposal, index, state, nodeMap, exemplars, analysis } = params;
  const meta = classifyProposal(proposal);
  const loc = resolveFileLocation(proposal, state);
  const { original, revised } = extractProposalSnippets(proposal, nodeMap);
  const isLatex = state.project.format === 'latex';

  const lines: string[] = [];
  lines.push(`# 论文精准改稿指令 #${String(index).padStart(2, '0')}（${meta.label}）`);
  lines.push('');
  lines.push(`- **论文项目**：\`${state.project.name}\`（格式：${state.project.format}）`);
  lines.push(`- **目标位置**：\`${loc}\`${proposal.section_title ? `（章节：${proposal.section_title}）` : ''}`);
  lines.push(`- **问题类型**：${meta.label}（${meta.shortLabel}）— ${proposal.title || proposal.category}`);

  if (analysis?.narrative.core_scientific_question) {
    lines.push(`- **全文核心科学问题**：${analysis.narrative.core_scientific_question}`);
  }
  lines.push('');

  if (proposal.kind === 'keep') {
    lines.push('## 处理建议：保留原文（不要过度修改）');
    lines.push(`- **保留理由**：${proposal.why_hard_to_read}`);
    if (original) {
      lines.push('');
      lines.push('### 原文片段');
      lines.push(isLatex ? '```latex' : '```markdown');
      lines.push(original);
      lines.push('```');
    }
    return lines.join('\n');
  }

  if (proposal.kind === 'scientific_gap') {
    lines.push('## 科学证据缺口提示（严禁靠润色掩盖）');
    lines.push(`- **缺口诊断**：${proposal.why_hard_to_read}`);
    lines.push(`- **建议动作**：${proposal.how_revised}`);
    lines.push('- **红线**：请勿伪造推导、实验数据或强行拔高结论；请先与作者核实并补充真实证明/实验，或在文中诚实限定适用范围。');
    if (original) {
      lines.push('');
      lines.push('### 关联原文片段');
      lines.push(isLatex ? '```latex' : '```markdown');
      lines.push(original);
      lines.push('```');
    }
    return lines.join('\n');
  }

  lines.push('## 1. 当前问题诊断');
  lines.push(`- **问题所在**：${proposal.why_hard_to_read || '待优化'}`);
  if (proposal.reader_misconception) {
    lines.push(`- **读者容易产生的误解**：${proposal.reader_misconception}`);
  }
  if (proposal.reader_expectation_before || proposal.reader_expectation_gap) {
    lines.push(
      `- **读者认知断层**：${[proposal.reader_expectation_before, proposal.reader_expectation_gap].filter(Boolean).join(' → ')}`,
    );
  }
  lines.push('');

  lines.push('## 2. 改稿思路、具体变化与科学趣味目标');
  if (proposal.what_changed_summary) {
    lines.push(`- **改后核心变化与增益**：${proposal.what_changed_summary}`);
  }
  if (proposal.scientific_charm_hook) {
    lines.push(`- **科学趣味与记忆点目标**：${proposal.scientific_charm_hook}`);
  }
  lines.push(`- **具体改法**：${proposal.how_revised || '在不改变任何科学条件的前提下重写得更清晰有张力。'}`);
  if (proposal.reader_takeaway_after) {
    lines.push(`- **期望改后读者感受**：${proposal.reader_takeaway_after}`);
  }
  if (proposal.tradeoff_cost) {
    lines.push(`- **修改权衡**：${proposal.tradeoff_cost}`);
  }

  const linkedEx = proposal.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);
  if (linkedEx.length > 0) {
    lines.push('');
    lines.push('## 3. 顶会原论文写法参考（注意适用边界）');
    for (const ex of linkedEx) {
      lines.push(`- **${ex.id} · ${ex.title}**（${ex.venue}）：${ex.transferable_move}`);
      if (ex.when_it_fails) {
        lines.push(`  - *何时不要照搬*：${ex.when_it_fails}`);
      }
    }
  }

  lines.push('');
  lines.push('## 4. 不可破坏的科学红线（必须严格遵守）');
  lines.push('- 严禁改动任何数学条件、量词顺序（for all / exists）、数值、单位、分母、不等号方向或负结果边界。');
  if (isLatex) {
    lines.push('- 严禁删除或修改现有的 `\\label{...}`、`\\ref{...}`、`\\eqref{...}`、`\\cite{...}` 与自定义宏命令。');
  }
  for (const cond of proposal.guard_conditions) {
    lines.push(`- ${cond}`);
  }
  for (const chk of proposal.guard_checks) {
    if (chk.status === 'BLOCK' || chk.status === 'WARN') {
      const desc = describeGuardCheck(chk.code, chk.message, chk.details);
      lines.push(`- **守卫提醒 [${desc.title}]**：${desc.explain}`);
    }
  }

  if (original) {
    lines.push('');
    lines.push('## 5. 原稿精准定位片段');
    lines.push(isLatex ? '```latex' : '```markdown');
    lines.push(original);
    lines.push('```');
  }

  if (revised && revised !== original) {
    lines.push('');
    lines.push('## 6. 参考改写稿（可直接应用，或在遵守红线前提下进一步打磨）');
    lines.push(isLatex ? '```latex' : '```markdown');
    lines.push(revised);
    lines.push('```');
  }

  lines.push('');
  lines.push('## 执行要求');
  if (meta.dimension === 'figure_visual') {
    lines.push(
      '请定位上述图表或图注位置：首先审视该图表存在是否必要、出现位置是否合理；若问题在图注，请将其改写为“脱离正文也能在 10 秒内看懂核心论点、变量符号与对比基线”的自洽图注；若涉及 TikZ 源码或绘图脚本，请优化视觉层次、字体大小、图例与主次对比，并确保所有数值、误差棒与正文公式符号 100% 一致、可复现。',
    );
  } else if (meta.dimension === 'formula_clarity') {
    lines.push(
      '请定位上述公式或符号段落：在 100% 保持数学等价的前提下，优化公式主次层次（例如提炼中间记号、用对齐或 \\underbrace 凸显核心项、消除无必要的多重上下标或同字母多变体冲突），并在式前补 1 句追问、式后补 1 句直觉或特例说明，保证精通数学的审稿人也能一眼看清主次。',
    );
  } else {
    lines.push(
      isLatex
        ? '请定位上述原始片段，仅修改该处文字以达成改稿与科学趣味目标；保持其余段落与所有 LaTeX 命令/公式完整不变，改完后检查编译或括号引用平衡，并简要汇报修改要点。'
        : '请定位上述原始片段并完成修改，保持其余段落与科学事实完整不变，改完后简要汇报修改要点。',
    );
  }

  return lines.join('\n');
}

/** Build a complete Whole-Paper Agent Revision Brief bundling narrative arc + all actionable issues. */
export function buildWholePaperAgentPrompt(params: {
  proposals: Proposal[];
  proposalIndexMap: Map<string, number>;
  state: ProjectState;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  analysis?: AnalysisArtifact | null;
}): string {
  const { proposals, proposalIndexMap, state, nodeMap, exemplars, analysis } = params;
  const actionable = proposals.filter((p) => p.kind !== 'keep' && p.kind !== 'scientific_gap' && p.status !== 'reject');
  const keeps = proposals.filter((p) => p.kind === 'keep');
  const gaps = proposals.filter((p) => p.kind === 'scientific_gap');

  const lines: string[] = [];
  lines.push(`# 整篇论文科学阅读体验与改稿任务包：${state.project.name}`);
  lines.push('');
  lines.push(`- **主入口文件**：\`${state.project.entrypoint}\`（共 ${state.files.length} 个源文件，格式：${state.project.format}）`);
  lines.push(`- **核心目标**：在不牺牲一丝科学严谨性的前提下，增强论文的科学趣味、好奇心张力、公式直觉落位与长期科学记忆点。`);

  if (analysis?.narrative) {
    const nar = analysis.narrative;
    lines.push('');
    lines.push('## 全文科学叙事锚点');
    if (nar.core_scientific_question) {
      lines.push(`- **核心科学问题**：${nar.core_scientific_question}`);
    }
    if (nar.signature_analogy_or_paradox) {
      lines.push(`- **核心心智类比 / 反直觉张力（含适用边界）**：${nar.signature_analogy_or_paradox}`);
    }
    if (nar.intro_pacing_diagnosis) {
      lines.push(`- **引言节奏与过度防御体检**：${nar.intro_pacing_diagnosis}`);
    }
    if (nar.figure_audit_summary) {
      lines.push(`- **全篇配图与视觉体检**：${nar.figure_audit_summary}`);
    }
    if (nar.lunch_retell_three_sentences.length > 0) {
      lines.push('- **期望读者读完后能在午饭时讲给朋友听的三句话**：');
      nar.lunch_retell_three_sentences.forEach((s, i) => lines.push(`  ${i + 1}. ${s}`));
    }
    if (nar.next_day_lab_question) {
      lines.push(`- **期望激发读者回实验室继续思考的问题**：${nar.next_day_lab_question}`);
    }
  }

  lines.push('');
  lines.push('## 全局科学守卫红线');
  lines.push('1. 绝不改变任何定理条件、假设范围、量词顺序、数值、单位、分母、不等式方向或负结果边界。');
  lines.push('2. 绝不删除或改动已有 `\\label`/`\\ref`/`\\eqref`/`\\cite` 与数学符号含义。');
  lines.push('3. 绝不靠修辞包装掩盖真实的证明缺口或实验缺失。');

  lines.push('');
  lines.push(`## 待修改项清单（共 ${actionable.length} 处，按页码与原文顺序排列）`);
  for (const p of actionable) {
    const idx = proposalIndexMap.get(p.id) ?? 0;
    const meta = classifyProposal(p);
    const loc = resolveFileLocation(p, state);
    const { original, revised } = extractProposalSnippets(p, nodeMap);
    const exIds = p.exemplar_ids.map((id) => exemplars[id]).filter(Boolean);

    lines.push('');
    lines.push(`### #${String(idx).padStart(2, '0')} [${meta.label}] ${p.title || p.category}`);
    lines.push(`- **位置**：\`${loc}\``);
    lines.push(`- **问题**：${p.why_hard_to_read}`);
    if (p.scientific_charm_hook) {
      lines.push(`- **科学趣味目标**：${p.scientific_charm_hook}`);
    }
    lines.push(`- **改法思路**：${p.how_revised}`);
    if (exIds.length > 0) {
      lines.push(`- **参考顶会范例**：${exIds.map((e) => `${e.id}(${e.venue}): ${e.transferable_move}`).join('；')}`);
    }
    if (p.guard_conditions.length > 0) {
      lines.push(`- **本处不可动条件**：${p.guard_conditions.join('；')}`);
    }
    if (original) {
      lines.push(`- **原文定位**：\`${original.replace(/\s+/g, ' ').slice(0, 260)}${original.length > 260 ? '…' : ''}\``);
    }
    if (revised && revised !== original) {
      lines.push('- **参考改写**：');
      lines.push('```text');
      lines.push(revised);
      lines.push('```');
    }
  }

  if (keeps.length > 0) {
    lines.push('');
    lines.push('## 明确保留的原文佳段（请勿过度修改）');
    for (const p of keeps) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      lines.push(`- #${String(idx).padStart(2, '0')}（${resolveFileLocation(p, state)}）：${p.title} — ${p.why_hard_to_read}`);
    }
  }

  if (gaps.length > 0) {
    lines.push('');
    lines.push('## 科学证据缺口（需与作者核实，禁止编造）');
    for (const p of gaps) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      lines.push(`- #${String(idx).padStart(2, '0')}（${resolveFileLocation(p, state)}）：${p.title} — ${p.why_hard_to_read}`);
    }
  }

  lines.push('');
  lines.push('请逐项完成修改，每改完一组即检查 LaTeX 语法与引用完整性，并在完成后给出修改汇总。');
  return lines.join('\n');
}

/** Build an Agent prompt to verify & fix problematic or hallucinated BibTeX citations. */
export function buildCitationFixAgentPrompt(audit: CitationAuditReport, state: ProjectState): string {
  const flagged = audit.entries.filter(
    (e) =>
      e.verification_status === 'SUSPECT_HALLUCINATION' ||
      e.verification_status === 'METADATA_MISMATCH' ||
      e.verification_status === 'UNDEFINED_KEY' ||
      e.local_issues.length > 0,
  );
  const lines: string[] = [];
  lines.push(`# 论文参考文献核查与修复指令：${state.project.name}`);
  lines.push('');
  lines.push(`- **核查模式**：${audit.mode === 'online' ? 'CrossRef + OpenAlex + arXiv 权威在线反查' : '本地 BibTeX 结构核查（尚未联网反查）'}`);
  lines.push(`- **统计**：总条目 ${audit.total_bib_entries} · 正文引用 ${audit.total_cited_keys} · 已核实 ${audit.verified_count} · 字段偏差 ${audit.mismatch_count} · 疑似幻觉 ${audit.suspect_hallucination_count} · 未定义引用键 ${audit.undefined_keys.length}`);
  lines.push('');
  lines.push('## 待核实与修复条目');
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
  lines.push('1. 对 `SUSPECT_HALLUCINATION` 条目，严禁凭记忆瞎编替换文献；请通过权威数据库核实真实文献或提醒作者删除/替换。');
  lines.push('2. 对 `METADATA_MISMATCH` 条目，请按权威链接更新 `.bib` 中的作者、标题、年份、会议或 DOI，保持原有 `\\cite{key}` 不破坏正文引用。');
  return lines.join('\n');
}
