/** Human-readable Chinese explanations for all deterministic Scientific Claim Guard codes. */

export interface GuardMeta {
  title: string;
  explain: string;
  structural?: boolean;
}

export const GUARD_GLOSSARY: Record<string, GuardMeta> = {
  negation_drift: {
    title: '命题肯定/否定极性变化',
    explain: '程序检测到原文与改稿的否定表达发生变化，请核对是否无意反转了核心结论或删除了负结果。',
  },
  negation_added_scope: {
    title: '新增范围澄清性否定句',
    explain: '改稿保留了原文极性，并新增了一句界定边界的否定说明；请确认该限制与原稿证据一致。',
  },
  quantifier_drift: {
    title: '量词范围疑似扩大',
    explain: '改稿引入了更强的全称限定词（如 every / all / any），请确认结论没有超出原证明或实验覆盖范围。',
  },
  quantifier_added_context: {
    title: '说明语中新增量词表述',
    explain: '保留原公式或命题的前提下，在新增解释句中使用了量词词组，请确认与原命题量词一致。',
  },
  quantifier_narrowed: {
    title: '量词范围合理收窄',
    explain: '改稿将原文较宽的断言收窄为更克制的范围表述，通常有助于科学严谨性。',
  },
  quantifier_order: {
    title: '全称/存在量词先后顺序翻转',
    explain: '∀ 与 ∃ 的先后顺序决定数学命题真伪（如“对每个输入存在策略”与“存在统一策略”完全不同）。',
  },
  quantifier_binding: {
    title: '量词绑定变量发生变化',
    explain: '量词所绑定的变量名称或顺序发生变更，请逐符号核对数学逻辑。',
  },
  certainty_drift: {
    title: '断言确定性语气增强',
    explain: '原文带有可能性限定（may / might / could），改稿出现了更强的确定性表述（must / guarantees / always）。',
  },
  certainty_narrowed: {
    title: '断言确定性语气收窄',
    explain: '改稿将较强的断言收窄为更谨慎的可能性表述。',
  },
  causality_drift: {
    title: '相关性疑似升格为因果性',
    explain: '原文仅描述相关或伴随现象，改稿使用了因果动词（causes / leads to / drives），请确认是否有干预证据。',
  },
  causality_narrowed: {
    title: '因果表述收窄为相关',
    explain: '改稿将因果断言收窄为更稳健的关联描述。',
  },
  condition_drift: {
    title: '成立前提或假设条件丢失',
    explain: '原文中的条件从句（assuming / only if / unless）在改稿中未出现，请核对前提是否保留。',
  },
  condition_narrowed: {
    title: '补充了额外成立条件',
    explain: '改稿显式写出了限定条件，缩小了结论的适用边界。',
  },
  bound_drift: {
    title: '有界/无界假设反转',
    explain: 'bounded 与 unbounded 的性质发生对调，属于高风险数学条件变动。',
  },
  number_drift: {
    title: '关键数值发生增改',
    explain: '改稿中出现了与原文不一致或新增的数值，请与正文表格或公式逐项核对。',
  },
  number_removed: {
    title: '原文数值被省略',
    explain: '改稿省略了原文中的某项数字，请确认未丢失关键量化证据。',
  },
  unit_drift: {
    title: '物理/计算单位变化',
    explain: '数值对应的单位（如 GB / MB / ms / %）发生改变，请立即核查。',
  },
  denominator_drift: {
    title: '统计分母或归一化基准变化',
    explain: '比率或速率的分母（如 per token / of 278 errors）发生变化，请核对统计口径。',
  },
  metric_relation_drift: {
    title: '数值对比端点或方向颠倒',
    explain: '即使数字集合相同，基线与方法的起止方向（如 40.3 → 4.4 GB 被写成 4.4 → 40.3 GB）发生了翻转。',
  },
  metric_binding_drift: {
    title: '指标与数值归属错配',
    explain: '同一组数字被绑定到了不同的指标或模型名上，请核对原实验表。',
  },
  direction_drift: {
    title: '升降/优劣比较方向变化',
    explain: '上升/下降、提高/降低等方向词发生改变，请确认结论方向与原数据一致。',
  },
  operator_drift: {
    title: '不等号或比较运算符边界变化',
    explain: '严格不等号与非严格不等号（< vs ≤）或不等式左右操作数发生了变化。',
  },
  math_symbol_drift: {
    title: '数学公式符号或结构变化',
    explain: '公式内的变量符号、运算符或上下标与原文不完全一致。',
  },
  math_added: {
    title: '新增数学表达式',
    explain: '改稿新增了行内或行间数学符号，请确认与全文记号体系一致。',
  },
  math_removed: {
    title: '移除了数学表达式',
    explain: '原文中的一处数学表达式在改稿中未保留，请确认后续推导不再引用它。',
  },
  reference_change: {
    title: '交叉引用或文献引用变动',
    explain: '标签（\\label）、引用（\\ref / \\cref）或文献键（\\cite）与原文不同，请核对上下文。',
  },
  numbered_reference_change: {
    title: '编号引用变化',
    explain: '正文中的 Figure / Table / Section 编号引用发生变化。',
  },
  symbol_before_definition: {
    title: '符号在首次定义前被使用',
    explain: '全文阅读顺序中该符号首次出现早于定义位置，读者可能需要往前翻查。',
  },
  undefined_symbol: {
    title: '符号定义被移除但仍有使用',
    explain: '改稿删除了某符号的定义，但下文仍继续引用该符号。',
  },
  brace_balance: {
    title: 'LaTeX 花括号不匹配（硬性拦截）',
    explain: '改稿破坏了 { } 配对平衡，会导致 LaTeX 编译失败，必须修复后才能导出。',
    structural: true,
  },
  environment_balance: {
    title: 'LaTeX 环境起止不匹配（硬性拦截）',
    explain: '\\begin{...} 与 \\end{...} 未正确闭合或嵌套错乱，必须修复。',
    structural: true,
  },
  math_delimiter_balance: {
    title: '数学定界符不配对（硬性拦截）',
    explain: '$ / \\( \\) / \\[ \\] 未成对闭合，会导致公式渲染与编译损坏。',
    structural: true,
  },
  missing_reference: {
    title: '悬空交叉引用（硬性拦截）',
    explain: '引用了不存在的 \\label，请修复对应标签或引用键。',
    structural: true,
  },
  missing_citation: {
    title: '缺失文献条目（硬性拦截）',
    explain: '引用的文献键在项目 .bib 文件中不存在。',
    structural: true,
  },
  duplicate_label: {
    title: '重复定义 \\label（硬性拦截）',
    explain: '同一标签名在合并稿中重复出现，会导致交叉引用编号错乱。',
    structural: true,
  },
  dependency_requires_definition: {
    title: '跨段依赖未满足（硬性拦截）',
    explain: '本条改写使用了前置建议引入的新概念或规则，请一并采纳前置建议或自行改写为独立可读表述。',
    structural: true,
  },
  dependency_co_required: {
    title: '需联动采纳的关联改写（硬性拦截）',
    explain: '这两条修改相互配套，单独采纳会造成上下文逻辑不一致。',
    structural: true,
  },
  dependency_conflicts_with: {
    title: '互斥修改冲突（硬性拦截）',
    explain: '这两条修改属于互斥方案，最多只能采纳其中一条。',
    structural: true,
  },
  dependency_ordering: {
    title: '先后顺序依赖错误（硬性拦截）',
    explain: '引用概念的段落出现在定义段落之前，请调整顺序。',
    structural: true,
  },
};

export function describeGuardCheck(code: string, fallbackMessage: string, details?: Record<string, unknown>) {
  const meta = GUARD_GLOSSARY[code];
  const summaryZh = typeof details?.summary_zh === 'string' && details.summary_zh.trim() ? details.summary_zh : null;
  const beforeTokens = Array.isArray(details?.before_tokens) ? details.before_tokens.map(String) : [];
  const afterTokens = Array.isArray(details?.after_tokens) ? details.after_tokens.map(String) : [];
  return {
    title: meta?.title ?? code,
    explain: summaryZh ?? meta?.explain ?? fallbackMessage,
    structural: Boolean(meta?.structural),
    beforeTokens,
    afterTokens,
  };
}
