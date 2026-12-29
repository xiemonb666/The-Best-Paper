import React, { useMemo } from 'react';
import { MathText } from './MathText';

interface DiffTextProps {
  original: string;
  revised: string;
  renderMath?: boolean;
}

interface DiffOp {
  type: 'eq' | 'del' | 'ins';
  text: string;
}

/** Tokenize prose while keeping inline math ($...$, \(...\)) and LaTeX commands intact. */
function tokenize(s: string): string[] {
  return (
    s.match(
      /\$\$[\s\S]*?\$\$|\$[^$\n]+?\$|\\\([\s\S]*?\\\)|\\\[[\s\S]*?\\\]|\\(?:cite|ref|eqref|cref|Cref|label|emph|textbf|textit)\*?(?:\[[^\]]*\])?\{[^{}]*\}|\s+|[\u4e00-\u9fff]|\\[A-Za-z]+|[A-Za-z0-9_]+|./g,
    ) || []
  );
}

/** Lightweight LCS word-level diff capped for responsiveness on long blocks. */
function computeWordDiff(aStr: string, bStr: string): DiffOp[] {
  if (aStr === bStr) return [{ type: 'eq', text: bStr }];
  const a = tokenize(aStr);
  const b = tokenize(bStr);
  if (a.length * b.length > 120000) {
    return [
      { type: 'del', text: aStr },
      { type: 'ins', text: bStr },
    ];
  }
  const m = a.length;
  const n = b.length;
  const dp: Int32Array[] = Array.from({ length: m + 1 }, () => new Int32Array(n + 1));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const ops: DiffOp[] = [];
  let i = 0;
  let j = 0;
  const push = (type: DiffOp['type'], text: string) => {
    if (ops.length && ops[ops.length - 1].type === type) ops[ops.length - 1].text += text;
    else ops.push({ type, text });
  };
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      push('eq', a[i]);
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      push('del', a[i]);
      i++;
    } else {
      push('ins', b[j]);
      j++;
    }
  }
  while (i < m) push('del', a[i++]);
  while (j < n) push('ins', b[j++]);
  return ops;
}

export const DiffText: React.FC<DiffTextProps> = ({ original, revised, renderMath = true }) => {
  const ops = useMemo(() => computeWordDiff(original, revised), [original, revised]);
  return (
    <span className="word-diff">
      {ops.map((op, idx) =>
        op.type === 'eq' ? (
          <MathText key={idx} text={op.text} renderMath={renderMath} />
        ) : op.type === 'del' ? (
          <del key={idx} className="diff-del">
            <MathText text={op.text} renderMath={renderMath} />
          </del>
        ) : (
          <ins key={idx} className="diff-ins">
            <MathText text={op.text} renderMath={renderMath} />
          </ins>
        ),
      )}
    </span>
  );
};
