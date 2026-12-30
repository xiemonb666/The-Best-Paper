/** Bilingual (EN / 中文) human-readable explanations for all deterministic Scientific Claim Guard codes. */
import type { UiLang } from '../i18n';

export interface GuardMeta {
  titleZh: string;
  titleEn: string;
  explainZh: string;
  explainEn: string;
  structural?: boolean;
}

export const GUARD_GLOSSARY: Record<string, GuardMeta> = {
  negation_drift: {
    titleZh: '命题肯定/否定极性变化',
    titleEn: 'Negation Polarity Shift',
    explainZh: '程序检测到原文与改稿的否定表达发生变化，请核对是否无意反转了核心结论或删除了负结果。',
    explainEn: 'Negation polarity changed between original and revised text. Verify that no claim or negative result was inverted.',
  },
  negation_added_scope: {
    titleZh: '新增范围澄清性否定句',
    titleEn: 'Added Scope-Clarifying Negation',
    explainZh: '改稿保留了原文极性，并新增了一句界定边界的否定说明；请确认该限制与原稿证据一致。',
    explainEn: 'Original polarity is preserved while a boundary-clarifying negation was added; verify it matches original evidence.',
  },
  quantifier_drift: {
    titleZh: '量词范围疑似扩大',
    titleEn: 'Quantifier Scope Expansion',
    explainZh: '改稿引入了更强的全称限定词（如 every / all / any），请确认结论没有超出原证明或实验覆盖范围。',
    explainEn: 'Stronger universal quantifiers (e.g., every / all / any) appeared; verify scope does not exceed proof or experiments.',
  },
  quantifier_added_context: {
    titleZh: '说明语中新增量词表述',
    titleEn: 'Quantifier Added in Context',
    explainZh: '保留原公式或命题的前提下，在新增解释句中使用了量词词组，请确认与原命题量词一致。',
    explainEn: 'A quantifier phrase was added in surrounding prose; verify consistency with the formal statement.',
  },
  quantifier_narrowed: {
    titleZh: '量词范围合理收窄',
    titleEn: 'Quantifier Scope Narrowed',
    explainZh: '改稿将原文较宽的断言收窄为更克制的范围表述，通常有助于科学严谨性。',
    explainEn: 'Revision narrowed a broader claim into a more conservative scope, typically improving rigor.',
  },
  quantifier_order: {
    titleZh: '全称/存在量词先后顺序翻转',
    titleEn: 'Quantifier Order Reversed (∀/∃)',
    explainZh: '∀ 与 ∃ 的先后顺序决定数学命题真伪（如“对每个输入存在策略”与“存在统一策略”完全不同）。',
    explainEn: 'Swapping ∀ and ∃ changes mathematical truth (e.g., "for each input there exists a policy" vs. "one policy for every input").',
  },
  quantifier_binding: {
    titleZh: '量词绑定变量发生变化',
    titleEn: 'Quantifier Bound Variables Changed',
    explainZh: '量词所绑定的变量名称或顺序发生变更，请逐符号核对数学逻辑。',
    explainEn: 'Variables bound by quantifiers changed in name or order; verify formal equivalence symbol by symbol.',
  },
  certainty_drift: {
    titleZh: '断言确定性语气增强',
    titleEn: 'Epistemic Certainty Escalation',
    explainZh: '原文带有可能性限定（may / might / could），改稿出现了更强的确定性表述（must / guarantees / always）。',
    explainEn: 'Tentative phrasing (may/might/could) escalated to strong certainty (must/guarantees/always).',
  },
  certainty_narrowed: {
    titleZh: '断言确定性语气收窄',
    titleEn: 'Epistemic Certainty Moderated',
    explainZh: '改稿将较强的断言收窄为更谨慎的可能性表述。',
    explainEn: 'Strong certainty was moderated into a more cautious scientific claim.',
  },
  causality_drift: {
    titleZh: '相关性疑似升格为因果性',
    titleEn: 'Correlation Upgraded to Causation',
    explainZh: '原文仅描述相关或伴随现象，改稿使用了因果动词（causes / leads to / drives），请确认是否有干预证据。',
    explainEn: 'Correlational wording shifted to causal verbs (causes/leads to/drives); verify interventional evidence exists.',
  },
  causality_narrowed: {
    titleZh: '因果表述收窄为相关',
    titleEn: 'Causal Claim Moderated to Association',
    explainZh: '改稿将因果断言收窄为更稳健的关联描述。',
    explainEn: 'Causal wording was narrowed to a safer associational statement.',
  },
  condition_drift: {
    titleZh: '成立前提或假设条件丢失',
    titleEn: 'Assumptions or Preconditions Dropped',
    explainZh: '原文中的条件从句（assuming / only if / unless）在改稿中未出现，请核对前提是否保留。',
    explainEn: 'Conditional clauses (assuming / only if / unless) from the original disappeared; verify preconditions remain intact.',
  },
  condition_narrowed: {
    titleZh: '补充了额外成立条件',
    titleEn: 'Additional Conditions Stated',
    explainZh: '改稿显式写出了限定条件，缩小了结论的适用边界。',
    explainEn: 'Revision explicitly stated qualifying conditions, tightening scope.',
  },
  bound_drift: {
    titleZh: '有界/无界假设反转',
    titleEn: 'Bounded/Unbounded Assumption Flipped',
    explainZh: 'bounded 与 unbounded 的性质发生对调，属于高风险数学条件变动。',
    explainEn: 'Bounded vs. unbounded property inverted — high-risk mathematical change.',
  },
  number_drift: {
    titleZh: '关键数值发生增改',
    titleEn: 'Numerical Value Modified/Added',
    explainZh: '改稿中出现了与原文不一致或新增的数值，请与正文表格或公式逐项核对。',
    explainEn: 'Revision introduced or altered numerical figures; cross-check against original tables and equations.',
  },
  number_removed: {
    titleZh: '原文数值被省略',
    titleEn: 'Original Numerical Value Omitted',
    explainZh: '改稿省略了原文中的某项数字，请确认未丢失关键量化证据。',
    explainEn: 'A numerical value from the original was omitted; verify no quantitative evidence was lost.',
  },
  unit_drift: {
    titleZh: '物理/计算单位变化',
    titleEn: 'Unit Mismatch',
    explainZh: '数值对应的单位（如 GB / MB / ms / %）发生改变，请立即核查。',
    explainEn: 'Units attached to numbers (e.g., GB/MB/ms/%) changed; inspect immediately.',
  },
  denominator_drift: {
    titleZh: '统计分母或归一化基准变化',
    titleEn: 'Statistical Denominator Changed',
    explainZh: '比率或速率的分母（如 per token / of 278 errors）发生变化，请核对统计口径。',
    explainEn: 'Ratio or rate denominator (e.g., per token / of N samples) changed; verify normalization basis.',
  },
  metric_relation_drift: {
    titleZh: '数值对比端点或方向颠倒',
    titleEn: 'Comparison Endpoints/Direction Reversed',
    explainZh: '即使数字集合相同，基线与方法的起止方向（如 40.3 → 4.4 GB 被写成 4.4 → 40.3 GB）发生了翻转。',
    explainEn: 'Even with identical numbers, the baseline-to-method direction (e.g., 40.3 → 4.4 GB vs. 4.4 → 40.3 GB) inverted.',
  },
  metric_binding_drift: {
    titleZh: '指标与数值归属错配',
    titleEn: 'Metric-to-Value Binding Swapped',
    explainZh: '同一组数字被绑定到了不同的指标或模型名上，请核对原实验表。',
    explainEn: 'Numbers were bound to different metrics or models than in the original; verify against source tables.',
  },
  direction_drift: {
    titleZh: '升降/优劣比较方向变化',
    titleEn: 'Comparative Direction Shifted',
    explainZh: '上升/下降、提高/降低等方向词发生改变，请确认结论方向与原数据一致。',
    explainEn: 'Increase/decrease or improvement direction words shifted; confirm alignment with empirical evidence.',
  },
  operator_drift: {
    titleZh: '不等号或比较运算符边界变化',
    titleEn: 'Inequality / Operator Boundary Changed',
    explainZh: '严格不等号与非严格不等号（< vs ≤）或不等式左右操作数发生了变化。',
    explainEn: 'Strict vs. non-strict inequality (< vs ≤) or operand ordering changed.',
  },
  math_symbol_drift: {
    titleZh: '数学公式符号或结构变化',
    titleEn: 'Math Symbols / Structure Changed',
    explainZh: '公式内的变量符号、运算符或上下标与原文不完全一致。',
    explainEn: 'Variables, operators, or scripts inside math mode differ from the original.',
  },
  math_added: {
    titleZh: '新增数学表达式',
    titleEn: 'Math Expression Added',
    explainZh: '改稿新增了行内或行间数学符号，请确认与全文记号体系一致。',
    explainEn: 'New inline or display math was added; confirm notation consistency across the manuscript.',
  },
  math_removed: {
    titleZh: '移除了数学表达式',
    titleEn: 'Math Expression Removed',
    explainZh: '原文中的一处数学表达式在改稿中未保留，请确认后续推导不再引用它。',
    explainEn: 'An original math expression was removed; confirm downstream derivations do not rely on it.',
  },
  reference_change: {
    titleZh: '交叉引用或文献引用变动',
    titleEn: 'Cross-Ref or Citation Key Changed',
    explainZh: '标签（\\label）、引用（\\ref / \\cref）或文献键（\\cite）与原文不同，请核对上下文。',
    explainEn: 'Labels, cross-references, or citation keys changed; verify target integrity.',
  },
  numbered_reference_change: {
    titleZh: '编号引用变化',
    titleEn: 'Numbered Reference Changed',
    explainZh: '正文中的 Figure / Table / Section 编号引用发生变化。',
    explainEn: 'Explicit Figure/Table/Section numbering in prose changed.',
  },
  symbol_before_definition: {
    titleZh: '符号在首次定义前被使用',
    titleEn: 'Symbol Used Before Definition',
    explainZh: '全文阅读顺序中该符号首次出现早于定义位置，读者可能需要往前翻查。',
    explainEn: 'This symbol appears before its formal definition in reading order.',
  },
  undefined_symbol: {
    titleZh: '符号定义被移除但仍有使用',
    titleEn: 'Symbol Definition Removed While Still Used',
    explainZh: '改稿删除了某符号的定义，但下文仍继续引用该符号。',
    explainEn: 'Revision removed a symbol definition that is still referenced later in the manuscript.',
  },
  brace_balance: {
    titleZh: 'LaTeX 花括号不匹配（硬性拦截）',
    titleEn: 'Unbalanced LaTeX Braces (Hard Block)',
    explainZh: '改稿破坏了 { } 配对平衡，会导致 LaTeX 编译失败，必须修复后才能导出。',
    explainEn: 'Unbalanced { } braces will break LaTeX compilation and must be fixed before export.',
    structural: true,
  },
  environment_balance: {
    titleZh: 'LaTeX 环境起止不匹配（硬性拦截）',
    titleEn: 'Unbalanced LaTeX Environment (Hard Block)',
    explainZh: '\\begin{...} 与 \\end{...} 未正确闭合或嵌套错乱，必须修复。',
    explainEn: 'Mismatched \\begin{...} / \\end{...} environment nesting must be repaired.',
    structural: true,
  },
  math_delimiter_balance: {
    titleZh: '数学定界符不配对（硬性拦截）',
    titleEn: 'Unbalanced Math Delimiters (Hard Block)',
    explainZh: '$ / \\( \\) / \\[ \\] 未成对闭合，会导致公式渲染与编译损坏。',
    explainEn: 'Unclosed $ / \\( \\) / \\[ \\] math delimiters will corrupt rendering and compilation.',
    structural: true,
  },
  missing_reference: {
    titleZh: '悬空交叉引用（硬性拦截）',
    titleEn: 'Dangling Cross-Reference (Hard Block)',
    explainZh: '引用了不存在的 \\label，请修复对应标签或引用键。',
    explainEn: 'References a \\label that does not exist in the merged manuscript.',
    structural: true,
  },
  missing_citation: {
    titleZh: '缺失文献条目（硬性拦截）',
    titleEn: 'Missing Bibliography Key (Hard Block)',
    explainZh: '引用的文献键在项目 .bib 文件中不存在。',
    explainEn: 'Cited key is missing from the project .bib bibliography.',
    structural: true,
  },
  duplicate_label: {
    titleZh: '重复定义 \\label（硬性拦截）',
    titleEn: 'Duplicate \\label Definition (Hard Block)',
    explainZh: '同一标签名在合并稿中重复出现，会导致交叉引用编号错乱。',
    explainEn: 'Duplicate \\label in the merged manuscript causes ambiguous cross-reference numbering.',
    structural: true,
  },
  dependency_requires_definition: {
    titleZh: '跨段依赖未满足（硬性拦截）',
    titleEn: 'Unsatisfied Cross-Paragraph Dependency (Hard Block)',
    explainZh: '本条改写使用了前置建议引入的新概念或规则，请一并采纳前置建议或自行改写为独立可读表述。',
    explainEn: 'This edit relies on a concept introduced by an unaccepted prerequisite proposal.',
    structural: true,
  },
  dependency_co_required: {
    titleZh: '需联动采纳的关联改写（硬性拦截）',
    titleEn: 'Co-Required Coupled Edit (Hard Block)',
    explainZh: '这两条修改相互配套，单独采纳会造成上下文逻辑不一致。',
    explainEn: 'These two edits form an atomic cross-section pair; accepting only one breaks coherence.',
    structural: true,
  },
  dependency_conflicts_with: {
    titleZh: '互斥修改冲突（硬性拦截）',
    titleEn: 'Mutually Exclusive Edit Conflict (Hard Block)',
    explainZh: '这两条修改属于互斥方案，最多只能采纳其中一条。',
    explainEn: 'These two edits conflict with one another; accept at most one.',
    structural: true,
  },
  dependency_ordering: {
    titleZh: '先后顺序依赖错误（硬性拦截）',
    titleEn: 'Ordering Dependency Violation (Hard Block)',
    explainZh: '引用概念的段落出现在定义段落之前，请调整顺序。',
    explainEn: 'A section uses a concept before the section that defines it.',
    structural: true,
  },
  complexity_drift: {
    titleZh: '时间/空间复杂度阶变化',
    titleEn: 'Asymptotic Complexity Drift',
    explainZh: '渐近复杂度记号（如 O(·) / Ω(·) / Θ(·)）与原文不一致，请逐符号核对推导。',
    explainEn: 'Asymptotic complexity bounds (O(·) / Ω(·) / Θ(·)) changed between original and revised text.',
  },
  metric_qualifier_drift: {
    titleZh: '评估指标或数据集划分限定词变化',
    titleEn: 'Metric / Dataset Split Qualifier Drift',
    explainZh: '指标名称或划分限定词（如 training/test、in-distribution/OOD、Accuracy/Error）被改动或省略。',
    explainEn: 'Metric identity or dataset split qualifier (e.g., training vs. test, ID vs. OOD, Accuracy vs. Error) changed or was dropped.',
  },
  citation_binding_drift: {
    titleZh: '引用文献与具体主张绑定错位',
    titleEn: 'Citation-to-Claim Binding Drift',
    explainZh: '引用键所归属的主张、方法或对比对象在改稿中发生了变动，请核对文献归属。',
    explainEn: 'The claim or method attributed to a citation key shifted in the revision; verify attribution.',
  },
  comparison_binding_drift: {
    titleZh: '方法对比主客体归属变化',
    titleEn: 'Comparison Subject/Baseline Drift',
    explainZh: '比较语句中的主方法与对比基线（如 A faster than B）归属发生变化或翻转。',
    explainEn: 'Subject and baseline roles in a comparative claim (e.g., A faster than B) shifted or swapped.',
  },
  hidden_latex_comment_drift: {
    titleZh: 'LaTeX % 注释隐藏原文语义',
    titleEn: 'Semantics Hidden Inside LaTeX % Comment',
    explainZh: '改稿通过新增 % 注释隐藏了原本可见的条件、负结果或科学陈述。',
    explainEn: 'Revision placed substantive original text or conditions behind a LaTeX % comment.',
  },
  comment_semantics_removed: {
    titleZh: '原文关键条件被注释屏蔽',
    titleEn: 'Substantive Clause Commented Out',
    explainZh: '原文中的条件或负结果在改稿中被注释掉，编译输出中将会消失。',
    explainEn: 'An original condition or negative result was commented out and would vanish from compiled output.',
  },
  literal_section_number_mismatch: {
    titleZh: '硬编码章节编号与实际节号冲突（硬性拦截）',
    titleEn: 'Hardcoded Section Number Mismatch (Hard Block)',
    explainZh: '正文硬编码的 Section N 与 LaTeX 实际章节编号不一致，请改用 \\ref{...} 或修正编号。',
    explainEn: 'A hardcoded "Section N" reference contradicts the actual LaTeX section number; use \\ref{...} instead.',
    structural: true,
  },
  invalid_anchor: {
    titleZh: '源码锚点失效（硬性拦截）',
    titleEn: 'Invalid Source Anchor (Hard Block)',
    explainZh: '该建议绑定的源码文件位置或字节指纹已失效，请重新同步源码后再试。',
    explainEn: 'The source file offset or span SHA-256 anchor is no longer valid.',
    structural: true,
  },
  invalid_patch: {
    titleZh: '补丁操作非法（硬性拦截）',
    titleEn: 'Invalid Patch Operation (Hard Block)',
    explainZh: '补丁区间越界或结构损坏，系统已拒绝应用以保护原稿。',
    explainEn: 'Patch span is out of bounds or malformed and was rejected to protect the manuscript.',
    structural: true,
  },
  read_only: {
    titleZh: '尝试修改只读受保护区（硬性拦截）',
    titleEn: 'Read-Only Protected Region (Hard Block)',
    explainZh: '该区域（如导言宏、代码/TikZ 或 \\end{document} 之后）为只读保护区，禁止改写。',
    explainEn: 'Target lies inside a read-only protected region (preamble, TikZ/code, or post-document).',
    structural: true,
  },
  patch_conflict: {
    titleZh: '两条已采纳修改区间重叠（硬性拦截）',
    titleEn: 'Overlapping Patch Conflict (Hard Block)',
    explainZh: '两条已选中的修改覆盖了同一段源码区间，请保留其中一条或合并手改。',
    explainEn: 'Two selected edits overlap the same source span; keep only one or merge via custom edit.',
    structural: true,
  },
  shared_file_conflict: {
    titleZh: '共享 \\input 文件多处引用冲突（硬性拦截）',
    titleEn: 'Shared \\input Multi-Inclusion Conflict (Hard Block)',
    explainZh: '目标文件被多次 \\input/\\include 引入，直接修改会同时改变所有引用处。',
    explainEn: 'Target file is included multiple times via \\input/\\include; editing it affects all inclusion sites.',
    structural: true,
  },
  gate3_fidelity_fail: {
    titleZh: 'Gate 3 独立复核科学保真未通过',
    titleEn: 'Gate 3 Isolated Fidelity Check Failed',
    explainZh: '独立上下文语义复核发现本条改写存在潜在科学事实漂移，已拦截一键采纳与导出。',
    explainEn: 'Independent isolated semantic review flagged potential scientific drift; blocked from batch-accept and export.',
  },
};

function formatDetailContext(details: Record<string, unknown> | undefined, lang: UiLang): string {
  if (!details) return '';
  const parts: string[] = [];
  if (typeof details.key === 'string' && details.key.trim()) {
    parts.push(lang === 'en' ? `key: ${details.key}` : `键: ${details.key}`);
  }
  if (typeof details.term === 'string' && details.term.trim()) {
    parts.push(lang === 'en' ? `term: ${details.term}` : `术语: ${details.term}`);
  }
  if (details.before !== undefined && details.after !== undefined) {
    parts.push(`${String(details.before)} → ${String(details.after)}`);
  }
  if (typeof details.section === 'string' && details.section.trim()) {
    parts.push(lang === 'en' ? `section: ${details.section}` : `章节: ${details.section}`);
  }
  return parts.length > 0 ? ` (${parts.join(' · ')})` : '';
}

export function describeGuardCheck(
  code: string,
  fallbackMessage: string,
  details?: Record<string, unknown>,
  lang: UiLang = 'en',
) {
  const meta = GUARD_GLOSSARY[code];
  const summaryZh = typeof details?.summary_zh === 'string' && details.summary_zh.trim() ? details.summary_zh : null;
  const summaryEn = typeof details?.summary_en === 'string' && details.summary_en.trim() ? details.summary_en : null;
  const beforeTokens = Array.isArray(details?.before_tokens) ? details.before_tokens.map(String) : [];
  const afterTokens = Array.isArray(details?.after_tokens) ? details.after_tokens.map(String) : [];
  const baseExplain =
    lang === 'en'
      ? summaryEn ?? meta?.explainEn ?? fallbackMessage
      : summaryZh ?? meta?.explainZh ?? fallbackMessage;
  const ctx = summaryEn || summaryZh ? '' : formatDetailContext(details, lang);
  return {
    title: meta ? (lang === 'en' ? meta.titleEn : meta.titleZh) : code,
    explain: `${baseExplain}${ctx}`,
    structural: Boolean(meta?.structural),
    beforeTokens,
    afterTokens,
  };
}
