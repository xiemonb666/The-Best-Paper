import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from 'lucide-react';
import { useI18n } from '../i18n';
import { MathText } from './MathText';
import { alignSemanticSentenceUnits, type SemanticSentenceUnit } from '../utils/semanticDiff';

interface SemanticFocusDiffProps {
  original: string;
  revised: string;
  renderMath?: boolean;
  /**
   * 'hover'          -> compact single-group focus card with inline ‹ 1/N › stepper
   * 'accordion'      -> drawer inspector with collapsible unchanged runs
   * 'inline_reading' -> smooth reading-first view for Split Diff (no collapsed walls!)
   */
  variant?: 'hover' | 'accordion' | 'inline_reading';
}

const KIND_EN: Record<string, string> = {
  unchanged: 'Unchanged',
  rewrite: 'Rewrite',
  split: 'Split (1→2)',
  merge: 'Merge (2→1)',
  insert: 'Inserted',
  delete: 'Deleted',
  move: 'Moved',
  move_edit: 'Moved + Edited',
  formula_edit: 'Formula Edit',
  block_rewrite: 'Block Rewrite',
};

/** Compute lightweight atomic word-level diff marks inside a single rewritten clause (keeps $...$ and \cmd{...} intact!). */
function buildWordHighlights(
  orig: string,
  rev: string,
): { origParts: Array<{ text: string; changed: boolean }>; revParts: Array<{ text: string; changed: boolean }> } | null {
  if (orig.length > 1800 || rev.length > 1800) return null;
  const tokRe =
    /\$\$[\s\S]*?\$\$|\\\([\s\S]*?\\\)|\$\S(?:[^$\\]|\\.)*?\$|\\[a-zA-Z]+\*?(?:\[[^\]]*\]){0,2}(?:\{(?:[^{}]|\{[^{}]*\})*\})?|\S+|\s+/g;
  const a = orig.match(tokRe) ?? [];
  const b = rev.match(tokRe) ?? [];
  if (a.length < 4 || b.length < 4 || a.length * b.length > 64000) return null;

  // Classic LCS DP over non-space-aware tokens (fast on <= 120 tokens)
  const m = a.length;
  const n = b.length;
  const dp: Uint16Array[] = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
  for (let i = m - 1; i >= 0; i--) {
    for (let j = n - 1; j >= 0; j--) {
      if (a[i] === b[j]) dp[i][j] = dp[i + 1][j + 1] + 1;
      else dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
    }
  }
  const common = dp[0][0];
  // Only apply word-level micro-highlights when >= 35% of tokens are shared (avoid word confetti on full rewrites!)
  if (common / Math.max(m, n) < 0.35) return null;

  const origParts: Array<{ text: string; changed: boolean }> = [];
  const revParts: Array<{ text: string; changed: boolean }> = [];
  const push = (arr: Array<{ text: string; changed: boolean }>, text: string, changed: boolean) => {
    const last = arr[arr.length - 1];
    if (last && last.changed === changed) last.text += text;
    else arr.push({ text, changed });
  };

  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    if (a[i] === b[j]) {
      push(origParts, a[i], false);
      push(revParts, b[j], false);
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      push(origParts, a[i], true);
      i++;
    } else {
      push(revParts, b[j], true);
      j++;
    }
  }
  while (i < m) push(origParts, a[i++], true);
  while (j < n) push(revParts, b[j++], true);
  return { origParts, revParts };
}

function summarizeSentence(unit: SemanticSentenceUnit): string {
  const src =
    unit.kind === 'delete'
      ? unit.originalSentences[0] ?? ''
      : unit.revisedSentences[0] ?? unit.originalSentences[0] ?? '';
  const clean = src
    .replace(/\\(?:emph|textbf|textit|text)\{([^{}]*)\}/g, '$1')
    .replace(/\\(?:cite|ref|eqref|cref)\{[^}]*\}/g, '[…]')
    .replace(/\s+/g, ' ')
    .trim();
  return clean.length > 54 ? clean.slice(0, 54) + '…' : clean;
}

const HighlightedClause: React.FC<{
  text: string;
  parts?: Array<{ text: string; changed: boolean }>;
  tone: 'orig' | 'rev';
  renderMath: boolean;
}> = ({ text, parts, tone, renderMath }) => {
  if (!parts) return <MathText text={text} renderMath={renderMath} />;
  return (
    <>
      {parts.map((p, idx) =>
        p.changed && p.text.trim() ? (
          <mark key={idx} className={tone === 'orig' ? 'sfd-word-del' : 'sfd-word-ins'}>
            <MathText text={p.text} renderMath={renderMath} />
          </mark>
        ) : (
          <React.Fragment key={idx}>
            <MathText text={p.text} renderMath={renderMath} />
          </React.Fragment>
        ),
      )}
    </>
  );
};

const UnitDetailBody: React.FC<{ unit: SemanticSentenceUnit; renderMath: boolean; isEn: boolean }> = ({
  unit,
  renderMath,
  isEn,
}) => {
  if (unit.kind === 'move') {
    return (
      <div className="sfd-body">
        <div className="sfd-move-note">
          {isEn
            ? `Reordered: sentence ${unit.moveFrom} → ${unit.moveTo} (unchanged)`
            : `语序调整：原第 ${unit.moveFrom} 句 → 现第 ${unit.moveTo} 句（内容不变）`}
        </div>
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">{isEn ? 'MV' : '移'}</span>
          <div className="sfd-text sfd-text-rev">
            <MathText text={unit.revisedSentences[0] ?? ''} renderMath={renderMath} />
          </div>
        </div>
      </div>
    );
  }

  if (unit.kind === 'rewrite' && unit.changedOriginal && unit.changedRevised) {
    const wordDiff = buildWordHighlights(unit.changedOriginal, unit.changedRevised);
    return (
      <div className="sfd-body">
        {unit.sharedPrefix && (
          <div className="sfd-context-text">
            <MathText text={unit.sharedPrefix} renderMath={renderMath} />
          </div>
        )}
        <div className="sfd-line sfd-line-orig">
          <span className="sfd-gutter sfd-g-orig">{isEn ? '−' : '原'}</span>
          <div className="sfd-text sfd-text-orig">
            <HighlightedClause
              text={unit.changedOriginal}
              parts={wordDiff?.origParts}
              tone="orig"
              renderMath={renderMath}
            />
          </div>
        </div>
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">{isEn ? '+' : '改'}</span>
          <div className="sfd-text sfd-text-rev">
            <HighlightedClause
              text={unit.changedRevised}
              parts={wordDiff?.revParts}
              tone="rev"
              renderMath={renderMath}
            />
          </div>
        </div>
        {unit.sharedSuffix && (
          <div className="sfd-context-text">
            <MathText text={unit.sharedSuffix} renderMath={renderMath} />
          </div>
        )}
      </div>
    );
  }

  if (unit.kind === 'formula_edit') {
    return (
      <div className="sfd-body">
        <div className="sfd-line sfd-line-orig">
          <span className="sfd-gutter sfd-g-orig">{isEn ? 'Eq−' : '原式'}</span>
          <div className="sfd-text sfd-text-orig sfd-math-scroll">
            <MathText text={unit.originalSentences.join('\n')} renderMath={renderMath} displayBlock={true} />
          </div>
        </div>
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">{isEn ? 'Eq+' : '改式'}</span>
          <div className="sfd-text sfd-text-rev sfd-math-scroll">
            <MathText text={unit.revisedSentences.join('\n')} renderMath={renderMath} displayBlock={true} />
          </div>
        </div>
      </div>
    );
  }

  const singleWordDiff =
    unit.originalSentences.length === 1 && unit.revisedSentences.length === 1
      ? buildWordHighlights(unit.originalSentences[0], unit.revisedSentences[0])
      : null;

  return (
    <div className="sfd-body">
      {unit.kind === 'move_edit' && (
        <div className="sfd-move-note">
          {isEn
            ? `Moved & edited: sentence ${unit.moveFrom} → ${unit.moveTo}`
            : `移位并改写：原第 ${unit.moveFrom} 句 → 现第 ${unit.moveTo} 句`}
        </div>
      )}
      {unit.originalSentences.length > 0 && (
        <div className="sfd-line sfd-line-orig">
          <span className="sfd-gutter sfd-g-orig">
            {unit.kind === 'delete' ? (isEn ? 'DEL' : '删') : isEn ? '−' : '原'}
          </span>
          <div className="sfd-text sfd-text-orig">
            {singleWordDiff ? (
              <HighlightedClause
                text={unit.originalSentences[0]}
                parts={singleWordDiff.origParts}
                tone="orig"
                renderMath={renderMath}
              />
            ) : (
              unit.originalSentences.map((s, si) => (
                <div key={si} className={si > 0 ? 'sfd-subsent' : undefined}>
                  <MathText text={s} renderMath={renderMath} />
                </div>
              ))
            )}
          </div>
        </div>
      )}
      {unit.revisedSentences.length > 0 && (
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">
            {unit.kind === 'insert' ? (isEn ? 'ADD' : '增') : isEn ? '+' : '改'}
          </span>
          <div className="sfd-text sfd-text-rev">
            {singleWordDiff ? (
              <HighlightedClause
                text={unit.revisedSentences[0]}
                parts={singleWordDiff.revParts}
                tone="rev"
                renderMath={renderMath}
              />
            ) : (
              unit.revisedSentences.map((s, si) => (
                <div key={si} className={si > 0 ? 'sfd-subsent' : undefined}>
                  <MathText text={s} renderMath={renderMath} />
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export const SemanticFocusDiff: React.FC<SemanticFocusDiffProps> = ({
  original,
  revised,
  renderMath = true,
  variant = 'accordion',
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const units = useMemo(() => alignSemanticSentenceUnits(original, revised), [original, revised]);

  const changedUnits = useMemo(() => units.filter((u) => u.kind !== 'unchanged'), [units]);
  const [activeIdx, setActiveIdx] = useState<number>(0);
  const [expandAll, setExpandAll] = useState<boolean>(variant === 'inline_reading');
  const [expandedUnchanged, setExpandedUnchanged] = useState<Record<string, boolean>>({});

  const safeIdx = changedUnits.length > 0 ? Math.min(activeIdx, changedUnits.length - 1) : 0;

  if (changedUnits.length === 0) {
    return (
      <div className="sfd-empty">
        <MathText text={revised || original} renderMath={renderMath} />
      </div>
    );
  }

  // VARIANT C: Smooth reading-first flow for Split Diff (shows unchanged context inline without accordion walls!)
  if (variant === 'inline_reading') {
    return (
      <div className="sfd-inline-stream" onClick={(e) => e.stopPropagation()}>
        {units.map((u) =>
          u.kind === 'unchanged' ? (
            <div key={u.id} className="sfd-context-text" style={{ marginBottom: 4 }}>
              <MathText text={u.revisedSentences[0] ?? ''} renderMath={renderMath} displayBlock={u.isFormula} />
            </div>
          ) : (
            <div key={u.id} style={{ margin: '4px 0' }}>
              <UnitDetailBody unit={u} renderMath={renderMath} isEn={isEn} />
            </div>
          ),
        )}
      </div>
    );
  }

  // VARIANT A: Ultra-compact single-group focus stepper for Floating Hover/Pinned Cards!
  if (variant === 'hover') {
    const cur = changedUnits[safeIdx];
    const kindLbl = isEn ? KIND_EN[cur.kind] || cur.kindLabel : cur.kindLabel;
    return (
      <div className="sfd-hover-box" onClick={(e) => e.stopPropagation()}>
        <div className="sfd-hover-head">
          <span className="sfd-hover-label">
            {isEn ? 'Sentence Diff (Original → Revised)' : '逐句对照（红原句 → 绿改后）'}
          </span>
          <span className="sfd-kind-badge">{kindLbl}</span>
          {changedUnits.length > 1 && (
            <div className="sfd-stepper">
              <button
                type="button"
                className="sfd-step-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setActiveIdx((i) => (i - 1 + changedUnits.length) % changedUnits.length);
                }}
                title={isEn ? 'Previous changed sentence' : '上一处改动句'}
              >
                <ChevronLeft size={12} />
              </button>
              <span className="sfd-step-num num-tabular">
                {safeIdx + 1}/{changedUnits.length}
              </span>
              <button
                type="button"
                className="sfd-step-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setActiveIdx((i) => (i + 1) % changedUnits.length);
                }}
                title={isEn ? 'Next changed sentence' : '下一处改动句'}
              >
                <ChevronRight size={12} />
              </button>
            </div>
          )}
        </div>
        <UnitDetailBody unit={cur} renderMath={renderMath} isEn={isEn} />
      </div>
    );
  }

  // VARIANT B: Compact Accordion Stream for Right Drawer / Inspector (all buttons stopPropagation!)
  type DisplayEntry =
    | { type: 'changed'; unit: SemanticSentenceUnit; changedIndex: number }
    | { type: 'unchanged_run'; key: string; units: SemanticSentenceUnit[] };

  const entries: DisplayEntry[] = [];
  let changedCounter = 0;
  for (const u of units) {
    if (u.kind === 'unchanged') {
      const prev = entries[entries.length - 1];
      if (prev && prev.type === 'unchanged_run') prev.units.push(u);
      else entries.push({ type: 'unchanged_run', key: u.id, units: [u] });
    } else {
      entries.push({ type: 'changed', unit: u, changedIndex: changedCounter++ });
    }
  }

  return (
    <div className="sfd-accordion" onClick={(e) => e.stopPropagation()}>
      <div className="sfd-acc-toolbar">
        <span className="sfd-acc-meta">
          {isEn
            ? `${changedUnits.length} changed sentence(s) · Orig → Rev`
            : `共 ${changedUnits.length} 处语义句改写 · 红原句 → 绿改后`}
        </span>
        {changedUnits.length > 1 && (
          <div className="sfd-acc-controls">
            <button
              type="button"
              className="sfd-step-btn"
              onClick={(e) => {
                e.stopPropagation();
                setActiveIdx((i) => (i - 1 + changedUnits.length) % changedUnits.length);
              }}
              title={isEn ? 'Previous' : '上一句'}
            >
              <ChevronLeft size={12} />
            </button>
            <span className="sfd-step-num num-tabular">
              {safeIdx + 1}/{changedUnits.length}
            </span>
            <button
              type="button"
              className="sfd-step-btn"
              onClick={(e) => {
                e.stopPropagation();
                setActiveIdx((i) => (i + 1) % changedUnits.length);
              }}
              title={isEn ? 'Next' : '下一句'}
            >
              <ChevronRight size={12} />
            </button>
            <button
              type="button"
              className="sfd-expand-toggle"
              onClick={(e) => {
                e.stopPropagation();
                setExpandAll((v) => !v);
              }}
            >
              {expandAll ? (isEn ? 'Focus' : '仅看焦点') : isEn ? 'Expand all' : '全部展开'}
            </button>
          </div>
        )}
      </div>

      {entries.map((entry) => {
        if (entry.type === 'unchanged_run') {
          const open = Boolean(expandedUnchanged[entry.key]);
          return (
            <div key={entry.key} className="sfd-unchanged-run">
              <button
                type="button"
                className="sfd-unchanged-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setExpandedUnchanged((prev) => ({ ...prev, [entry.key]: !prev[entry.key] }));
                }}
              >
                <span>
                  {isEn
                    ? `··· ${entry.units.length} unchanged sentence(s) (${open ? 'collapse' : 'expand'}) ···`
                    : `··· ${entry.units.length} 句未改动${open ? '（收起）' : '（点击展开上下文）'} ···`}
                </span>
              </button>
              {open && (
                <div className="sfd-unchanged-body">
                  {entry.units.map((uu) => (
                    <div key={uu.id} style={{ marginBottom: 4 }}>
                      <MathText text={uu.revisedSentences[0] ?? ''} renderMath={renderMath} displayBlock={uu.isFormula} />
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        }

        const isOpen = expandAll || entry.changedIndex === safeIdx;
        const kindLbl = isEn ? KIND_EN[entry.unit.kind] || entry.unit.kindLabel : entry.unit.kindLabel;
        return (
          <div key={entry.unit.id} className={`sfd-group ${isOpen ? 'is-open' : ''}`}>
            <button
              type="button"
              className="sfd-group-head"
              onClick={(e) => {
                e.stopPropagation();
                setActiveIdx(entry.changedIndex);
              }}
            >
              <span className="sfd-group-num num-tabular">{String(entry.changedIndex + 1).padStart(2, '0')}</span>
              <span className="sfd-kind-badge">{kindLbl}</span>
              <span className="sfd-group-summary">{summarizeSentence(entry.unit)}</span>
              <span className="sfd-group-chev">{isOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}</span>
            </button>
            {isOpen && <UnitDetailBody unit={entry.unit} renderMath={renderMath} isEn={isEn} />}
          </div>
        );
      })}
    </div>
  );
};
