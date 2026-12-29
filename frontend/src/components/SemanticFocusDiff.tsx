import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronLeft, ChevronRight, ChevronUp } from 'lucide-react';
import { MathText } from './MathText';
import { alignSemanticSentenceUnits, type SemanticSentenceUnit } from '../utils/semanticDiff';

interface SemanticFocusDiffProps {
  original: string;
  revised: string;
  renderMath?: boolean;
  /**
   * 'hover'    -> ultra-compact single-group focus card with inline ‹ 1/N › stepper (for PDF hover popovers!)
   * 'accordion'-> compact drawer accordion: only active sentence group expanded, unchanged collapsed (for Right Panel!)
   */
  variant?: 'hover' | 'accordion';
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

const UnitDetailBody: React.FC<{ unit: SemanticSentenceUnit; renderMath: boolean }> = ({ unit, renderMath }) => {
  // 1. Move unchanged: display ONCE with clean move pill (no redundant red+green duplicate!)
  if (unit.kind === 'move') {
    return (
      <div className="sfd-body">
        <div className="sfd-move-note">
          语序调整：原第 {unit.moveFrom} 句 → 现第 {unit.moveTo} 句（内容不变）
        </div>
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">移</span>
          <div className="sfd-text sfd-text-rev">
            <MathText text={unit.revisedSentences[0] ?? ''} renderMath={renderMath} />
          </div>
        </div>
      </div>
    );
  }

  // 2. Local clause replacement: shared prefix/suffix shown ONCE in neutral ink, changed clause Red -> Green!
  if (unit.kind === 'rewrite' && unit.changedOriginal && unit.changedRevised) {
    return (
      <div className="sfd-body">
        {unit.sharedPrefix && (
          <div className="sfd-context-text">
            <MathText text={unit.sharedPrefix} renderMath={renderMath} />
          </div>
        )}
        <div className="sfd-line sfd-line-orig">
          <span className="sfd-gutter sfd-g-orig">原</span>
          <div className="sfd-text sfd-text-orig">
            <MathText text={unit.changedOriginal} renderMath={renderMath} />
          </div>
        </div>
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">改</span>
          <div className="sfd-text sfd-text-rev">
            <MathText text={unit.changedRevised} renderMath={renderMath} />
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

  // 3. Dedicated formula edit: render intact original & revised math blocks (never chop inside formulas!)
  if (unit.kind === 'formula_edit') {
    return (
      <div className="sfd-body">
        <div className="sfd-line sfd-line-orig">
          <span className="sfd-gutter sfd-g-orig">原式</span>
          <div className="sfd-text sfd-text-orig sfd-math-scroll">
            <MathText text={unit.originalSentences.join('\n')} renderMath={renderMath} displayBlock={true} />
          </div>
        </div>
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">改式</span>
          <div className="sfd-text sfd-text-rev sfd-math-scroll">
            <MathText text={unit.revisedSentences.join('\n')} renderMath={renderMath} displayBlock={true} />
          </div>
        </div>
      </div>
    );
  }

  // 4. Full semantic pair (rewrite, 1->2 split, 2->1 merge, move_edit, insert, delete, block_rewrite)
  return (
    <div className="sfd-body">
      {unit.kind === 'move_edit' && (
        <div className="sfd-move-note">
          移位并改写：原第 {unit.moveFrom} 句 → 现第 {unit.moveTo} 句
        </div>
      )}
      {unit.originalSentences.length > 0 && (
        <div className="sfd-line sfd-line-orig">
          <span className="sfd-gutter sfd-g-orig">{unit.kind === 'delete' ? '删' : '原'}</span>
          <div className="sfd-text sfd-text-orig">
            {unit.originalSentences.map((s, si) => (
              <div key={si} className={si > 0 ? 'sfd-subsent' : undefined}>
                <MathText text={s} renderMath={renderMath} />
              </div>
            ))}
          </div>
        </div>
      )}
      {unit.revisedSentences.length > 0 && (
        <div className="sfd-line sfd-line-rev">
          <span className="sfd-gutter sfd-g-rev">{unit.kind === 'insert' ? '增' : '改'}</span>
          <div className="sfd-text sfd-text-rev">
            {unit.revisedSentences.map((s, si) => (
              <div key={si} className={si > 0 ? 'sfd-subsent' : undefined}>
                <MathText text={s} renderMath={renderMath} />
              </div>
            ))}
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
  const units = useMemo(() => alignSemanticSentenceUnits(original, revised), [original, revised]);

  const changedUnits = useMemo(() => units.filter((u) => u.kind !== 'unchanged'), [units]);
  const [activeIdx, setActiveIdx] = useState<number>(0);
  const [expandAll, setExpandAll] = useState<boolean>(false);
  const [expandedUnchanged, setExpandedUnchanged] = useState<Record<string, boolean>>({});

  // Clamp activeIdx safely whenever proposal changes
  const safeIdx = changedUnits.length > 0 ? Math.min(activeIdx, changedUnits.length - 1) : 0;

  if (changedUnits.length === 0) {
    return (
      <div className="sfd-empty">
        <MathText text={revised || original} renderMath={renderMath} />
      </div>
    );
  }

  // VARIANT A: Ultra-compact single-group focus stepper for Floating Hover Cards!
  if (variant === 'hover') {
    const cur = changedUnits[safeIdx];
    return (
      <div className="sfd-hover-box">
        <div className="sfd-hover-head">
          <span className="sfd-hover-label">逐句对照（红原句 → 绿改后）</span>
          <span className="sfd-kind-badge">{cur.kindLabel}</span>
          {changedUnits.length > 1 && (
            <div className="sfd-stepper">
              <button
                type="button"
                className="sfd-step-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setActiveIdx((i) => (i - 1 + changedUnits.length) % changedUnits.length);
                }}
                title="上一处改动句"
              >
                <ChevronLeft size={12} />
              </button>
              <span className="sfd-step-num">
                {safeIdx + 1}/{changedUnits.length}
              </span>
              <button
                type="button"
                className="sfd-step-btn"
                onClick={(e) => {
                  e.stopPropagation();
                  setActiveIdx((i) => (i + 1) % changedUnits.length);
                }}
                title="下一处改动句"
              >
                <ChevronRight size={12} />
              </button>
            </div>
          )}
        </div>
        <UnitDetailBody unit={cur} renderMath={renderMath} />
      </div>
    );
  }

  // VARIANT B: Compact Accordion Stream for Right Drawer / Inspector (collapses unchanged & inactive groups!)
  // Group consecutive unchanged units into a single quiet fold row
  type DisplayEntry =
    | { type: 'changed'; unit: SemanticSentenceUnit; changedIndex: number }
    | { type: 'unchanged_run'; key: string; units: SemanticSentenceUnit[] };

  const entries: DisplayEntry[] = [];
  let changedCounter = 0;
  for (const u of units) {
    if (u.kind === 'unchanged') {
      const prev = entries[entries.length - 1];
      if (prev && prev.type === 'unchanged_run') {
        prev.units.push(u);
      } else {
        entries.push({ type: 'unchanged_run', key: u.id, units: [u] });
      }
    } else {
      entries.push({ type: 'changed', unit: u, changedIndex: changedCounter++ });
    }
  }

  return (
    <div className="sfd-accordion">
      <div className="sfd-acc-toolbar">
        <span className="sfd-acc-meta">
          共 {changedUnits.length} 处语义句改写 · 红原句 → 绿改后
        </span>
        {changedUnits.length > 1 && (
          <div className="sfd-acc-controls">
            <button
              type="button"
              className="sfd-step-btn"
              onClick={() => setActiveIdx((i) => (i - 1 + changedUnits.length) % changedUnits.length)}
              title="上一句"
            >
              <ChevronLeft size={12} />
            </button>
            <span className="sfd-step-num">
              {safeIdx + 1}/{changedUnits.length}
            </span>
            <button
              type="button"
              className="sfd-step-btn"
              onClick={() => setActiveIdx((i) => (i + 1) % changedUnits.length)}
              title="下一句"
            >
              <ChevronRight size={12} />
            </button>
            <button
              type="button"
              className="sfd-expand-toggle"
              onClick={() => setExpandAll((v) => !v)}
            >
              {expandAll ? '仅看焦点' : '全部展开'}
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
                onClick={() => setExpandedUnchanged((prev) => ({ ...prev, [entry.key]: !prev[entry.key] }))}
              >
                <span>··· {entry.units.length} 句未改动{open ? '（收起）' : '（点击展开上下文）'} ···</span>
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
        return (
          <div key={entry.unit.id} className={`sfd-group ${isOpen ? 'is-open' : ''}`}>
            <button
              type="button"
              className="sfd-group-head"
              onClick={() => setActiveIdx(entry.changedIndex)}
            >
              <span className="sfd-group-num">{String(entry.changedIndex + 1).padStart(2, '0')}</span>
              <span className="sfd-kind-badge">{entry.unit.kindLabel}</span>
              <span className="sfd-group-summary">{summarizeSentence(entry.unit)}</span>
              <span className="sfd-group-chev">
                {isOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
              </span>
            </button>
            {isOpen && <UnitDetailBody unit={entry.unit} renderMath={renderMath} />}
          </div>
        );
      })}
    </div>
  );
};
