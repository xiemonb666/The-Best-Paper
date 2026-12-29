import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  FileUp,
  Filter,
  PanelRightClose,
  PanelRightOpen,
  Pin,
  PinOff,
  RefreshCw,
  ScrollText,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { describeGuardCheck } from './GuardGlossary';
import { MathText } from './MathText';
import { SemanticFocusDiff } from './SemanticFocusDiff';
import { extractProposalSnippets } from '../utils/agentPrompt';
import {
  ALL_DIMENSIONS,
  DIMENSION_META,
  buildOuterPassageFrames,
  buildTightLineRects,
  classifyProposal,
  deoverlapPageAnnotations,
  getDimensionGlyph,
  getDimensionLabel,
  getDimensionShortLabel,
  getRightSideOutcome,
  type CanonicalDimension,
  type FrameTone,
  type IssueMeta,
  type RightOutcomeMeta,
} from '../utils/issueTaxonomy';
import type { ExemplarRecord, MergedBlock, PdfPageRender, PerEditScoreRecord, Proposal } from '../types';

export type BoxLevel = FrameTone;
export const mergeLineRects = buildOuterPassageFrames;

export function getProposalBoxLevel(p: Proposal): { level: BoxLevel; label: string; meta: IssueMeta } {
  const meta = classifyProposal(p);
  return { level: meta.tone, label: meta.shortLabel, meta };
}

/** v7.0 default = 'accent' (left color bar + hairline underline: zero serif blur, zero Safari blend bugs, zero figure bleaching!). */
type MarkStyle = 'accent' | 'frame' | 'ink' | 'off';

interface DualPdfCompareStudioProps {
  beforePages: PdfPageRender[];
  afterPages: PdfPageRender[];
  proposals: Proposal[];
  activeProposalId: string | null;
  proposalIndexMap: Map<string, number>;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  semanticAuditByPid: Record<string, { verdict: string; explanation: string; missing_condition: string }>;
  perEditScoresByPid?: Record<string, PerEditScoreRecord>;
  renderedProposalIds?: string[];
  renderedCompileMode?: 'preview' | 'accepted' | null;
  revisedPdfStale?: boolean;
  activeDimFilter?: CanonicalDimension | 'all';
  onChangeDimFilter?: (dim: CanonicalDimension | 'all') => void;
  drawerOpen: boolean;
  selectedRefineIds?: Set<string>;
  onToggleRefineSelect?: (pid: string) => void;
  onDecideProposal?: (pid: string, decision: 'accept' | 'reject' | 'deferred' | 'pending') => void;
  onToggleDrawer: () => void;
  onSelectProposal: (pid: string, openDrawer?: boolean) => void;
  onCopyProposalPrompt: (p: Proposal) => Promise<boolean>;
  onAttachPdfFile: (file: File) => void;
  onCompilePdf: (mode: 'preview' | 'accepted') => void;
  compileMode: 'preview' | 'accepted';
  onChangeCompileMode: (mode: 'preview' | 'accepted') => void;
  compilingPdf: boolean;
  attachingPdf: boolean;
  hasCompiler: boolean;
  isLatex: boolean;
}

interface PageBoxItem {
  proposal: Proposal;
  index: number;
  lineRects: number[][];
  outerRects: number[][];
  resolvedOuter: number[][];
  hitRects: number[][];
  badgeTop: number;
  zOrder: number;
  meta: IssueMeta;
  outcome: RightOutcomeMeta;
  isApprox: boolean;
}

export const DualPdfCompareStudio: React.FC<DualPdfCompareStudioProps> = ({
  beforePages,
  afterPages,
  proposals,
  activeProposalId,
  proposalIndexMap,
  nodeMap,
  exemplars,
  semanticAuditByPid,
  perEditScoresByPid,
  renderedProposalIds,
  renderedCompileMode,
  revisedPdfStale,
  activeDimFilter: externalDimFilter,
  onChangeDimFilter,
  drawerOpen,
  selectedRefineIds,
  onToggleRefineSelect,
  onDecideProposal,
  onToggleDrawer,
  onSelectProposal,
  onCopyProposalPrompt,
  onAttachPdfFile,
  onCompilePdf,
  compileMode,
  onChangeCompileMode,
  compilingPdf,
  attachingPdf,
  hasCompiler,
  isLatex,
}) => {
  const { lang, t } = useI18n();
  const isEn = lang === 'en';

  const [readMode, setReadMode] = useState<'flip' | 'scroll'>('flip');
  const [pageNum, setPageNum] = useState<number>(1);
  /** Independent right-side page offset so when edits push content from p.4 -> p.5 both pages align! */
  const [rightPageOffset, setRightPageOffset] = useState<number>(0);
  const [zoom, setZoom] = useState<number>(100);
  const [markStyle, setMarkStyle] = useState<MarkStyle>('accent');
  const [localDimFilter, setLocalDimFilter] = useState<CanonicalDimension | 'all'>('all');
  const [hoveredPid, setHoveredPid] = useState<string | null>(null);
  const [pinnedPid, setPinnedPid] = useState<string | null>(null);
  const [hoverSide, setHoverSide] = useState<'before' | 'after'>('before');
  const [hoverPos, setHoverPos] = useState<{ x: number; y: number } | null>(null);
  const [copiedPid, setCopiedPid] = useState<string | null>(null);
  const [showUnmatchedList, setShowUnmatchedList] = useState<boolean>(false);

  const activeDimFilter = externalDimFilter ?? localDimFilter;
  const setActiveDimFilter = (dim: CanonicalDimension | 'all') => {
    setLocalDimFilter(dim);
    onChangeDimFilter?.(dim);
  };

  const unifiedScrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const hoverTimer = useRef<number | null>(null);

  // Use actual union of real page numbers (fixes non-contiguous [1,3] page gaps!)
  const allPageNumbers = useMemo(() => {
    const maxPg = Math.max(
      1,
      ...beforePages.map((p) => p.page),
      ...afterPages.map((p) => p.page),
      beforePages.length,
      afterPages.length,
    );
    return Array.from({ length: maxPg }, (_, i) => i + 1);
  }, [beforePages, afterPages]);

  const totalPages = allPageNumbers.length;
  const clampedPage = Math.max(1, Math.min(totalPages, pageNum));
  const rightClampedPage = Math.max(1, Math.min(totalPages, clampedPage + rightPageOffset));

  const renderedIdSet = useMemo(
    () => (renderedProposalIds && renderedProposalIds.length > 0 ? new Set(renderedProposalIds) : null),
    [renderedProposalIds],
  );

  const dimensionCounts = useMemo(() => {
    const counts = new Map<CanonicalDimension, number>();
    for (const p of proposals) {
      const dim = classifyProposal(p).dimension;
      counts.set(dim, (counts.get(dim) ?? 0) + 1);
    }
    return counts;
  }, [proposals]);

  const visibleProposals = useMemo(
    () =>
      activeDimFilter === 'all'
        ? proposals
        : proposals.filter((p) => classifyProposal(p).dimension === activeDimFilter),
    [proposals, activeDimFilter],
  );

  const unmatchedProposals = useMemo(
    () =>
      visibleProposals.filter(
        (p) => !p.source_anchors.some((a) => a.pdf_page && a.pdf_rects && a.pdf_rects.length > 0) && !p.after_pdf_page,
      ),
    [visibleProposals],
  );

  const { beforeByPage, afterByPage } = useMemo(() => {
    const rawBefore = new Map<number, Array<Omit<PageBoxItem, 'resolvedOuter' | 'hitRects' | 'badgeTop' | 'zOrder'>>>();
    const rawAfter = new Map<number, Array<Omit<PageBoxItem, 'resolvedOuter' | 'hitRects' | 'badgeTop' | 'zOrder'>>>();

    for (const p of visibleProposals) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      const meta = classifyProposal(p);
      const outcome = getRightSideOutcome(p, renderedIdSet, renderedCompileMode);
      const isApprox = p.match_confidence === 'approximate';

      const srcAnc = p.source_anchors.find((a) => a.pdf_page && a.pdf_rects && a.pdf_rects.length > 0);
      if (srcAnc && srcAnc.pdf_page) {
        const list = rawBefore.get(srcAnc.pdf_page) ?? [];
        list.push({
          proposal: p,
          index: idx,
          lineRects: buildTightLineRects(srcAnc.pdf_rects),
          outerRects: buildOuterPassageFrames(srcAnc.pdf_rects),
          meta,
          outcome,
          isApprox,
        });
        rawBefore.set(srcAnc.pdf_page, list);
      }

      if (p.after_pdf_page && p.after_pdf_rects && p.after_pdf_rects.length > 0) {
        const list = rawAfter.get(p.after_pdf_page) ?? [];
        list.push({
          proposal: p,
          index: idx,
          lineRects: buildTightLineRects(p.after_pdf_rects),
          outerRects: buildOuterPassageFrames(p.after_pdf_rects),
          meta,
          outcome,
          isApprox,
        });
        rawAfter.set(p.after_pdf_page, list);
      }
    }

    const bMap = new Map<number, PageBoxItem[]>();
    const aMap = new Map<number, PageBoxItem[]>();
    for (const [pg, list] of rawBefore.entries()) bMap.set(pg, deoverlapPageAnnotations(list));
    for (const [pg, list] of rawAfter.entries()) aMap.set(pg, deoverlapPageAnnotations(list));
    return { beforeByPage: bMap, afterByPage: aMap };
  }, [visibleProposals, proposalIndexMap, renderedIdSet, renderedCompileMode]);

  // Hide unpinned hover card on page/mode/scroll changes (fixes floating unanchored card bug!)
  useEffect(() => {
    if (!pinnedPid) {
      setHoveredPid(null);
      setHoverPos(null);
    }
  }, [clampedPage, readMode, activeDimFilter, markStyle, pinnedPid]);

  useEffect(() => {
    const el = unifiedScrollRef.current;
    if (!el) return;
    const onScroll = () => {
      if (!pinnedPid) {
        setHoveredPid(null);
        setHoverPos(null);
      }
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => el.removeEventListener('scroll', onScroll);
  }, [pinnedPid]);

  // IntersectionObserver in Scroll Mode: keeps top page selector 100% synced as user scrolls from p.1 to p.12!
  useEffect(() => {
    if (readMode !== 'scroll') return;
    const root = unifiedScrollRef.current;
    if (!root) return;
    const rows = Array.from(root.querySelectorAll('[data-spread-page]'));
    if (rows.length === 0) return;

    const obs = new IntersectionObserver(
      (entries) => {
        const best = entries
          .filter((e) => e.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (best) {
          const pg = Number((best.target as HTMLElement).dataset.spreadPage);
          if (pg && pg !== pageNum) setPageNum(pg);
        }
      },
      { root, threshold: [0.2, 0.5, 0.75] },
    );
    rows.forEach((r) => obs.observe(r));
    return () => obs.disconnect();
  }, [readMode, allPageNumbers.length]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setHoveredPid(null);
        setPinnedPid(null);
        setHoverPos(null);
        return;
      }
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        jumpToPage(clampedPage + 1);
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        jumpToPage(clampedPage - 1);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [clampedPage, totalPages, readMode]);

  // Cross-page aware auto-align when user selects a proposal (auto-sets rightPageOffset if revised shifted pages!)
  useEffect(() => {
    if (!activeProposalId) return;
    const prop = proposals.find((p) => p.id === activeProposalId);
    if (!prop) return;
    const srcPg = prop.source_anchors.find((a) => a.pdf_page)?.pdf_page ?? null;
    const aftPg = prop.after_pdf_page ?? null;
    const targetPg = srcPg ?? aftPg;
    if (!targetPg) return;
    setPageNum(targetPg);
    if (srcPg && aftPg && aftPg !== srcPg) {
      setRightPageOffset(aftPg - srcPg);
    } else {
      setRightPageOffset(0);
    }
    if (readMode === 'scroll') {
      requestAnimationFrame(() => {
        const rowEl = unifiedScrollRef.current?.querySelector(`[data-spread-page="${targetPg}"]`) as HTMLElement | null;
        if (rowEl) rowEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }, [activeProposalId, proposals, readMode]);

  function openHover(pid: string, side: 'before' | 'after', evt: React.MouseEvent | React.FocusEvent) {
    if (pinnedPid && pinnedPid !== pid) return; // Don't hijack a pinned card while user is comparing!
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    const rect = (evt.currentTarget as HTMLElement).getBoundingClientRect();
    const cardW = Math.min(440, window.innerWidth - 32);
    const cardMaxH = Math.min(window.innerHeight - 108, 480);
    // Smart non-occluding dock: prefer placing popover BELOW/ABOVE or near outer viewport edge instead of covering the opposite PDF!
    let x: number;
    let y: number;
    if (rect.bottom + 14 + 280 < window.innerHeight) {
      x = Math.max(14, Math.min(window.innerWidth - cardW - 14, rect.left));
      y = Math.min(window.innerHeight - cardMaxH - 28, rect.bottom + 10);
    } else if (rect.top - 14 - 280 > 54) {
      x = Math.max(14, Math.min(window.innerWidth - cardW - 14, rect.left));
      y = Math.max(54, rect.top - Math.min(cardMaxH, 360) - 10);
    } else {
      x = side === 'before' ? 16 : Math.max(16, window.innerWidth - cardW - 16);
      y = Math.min(window.innerHeight - cardMaxH - 28, Math.max(56, rect.top - 10));
    }
    setHoveredPid(pid);
    setHoverSide(side);
    setHoverPos({ x, y });
  }

  function scheduleCloseHover() {
    if (pinnedPid) return;
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    hoverTimer.current = window.setTimeout(() => {
      setHoveredPid(null);
      setHoverPos(null);
    }, 320);
  }

  function keepHover() {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
  }

  async function handleCopyClick(p: Proposal, e?: React.MouseEvent) {
    if (e) e.stopPropagation();
    const ok = await onCopyProposalPrompt(p);
    if (ok) {
      setCopiedPid(p.id);
      window.setTimeout(() => setCopiedPid((cur) => (cur === p.id ? null : cur)), 2200);
    }
  }

  const activeCardPid = pinnedPid ?? hoveredPid;
  const hoveredProposal = useMemo(
    () => (activeCardPid ? proposals.find((p) => p.id === activeCardPid) ?? null : null),
    [activeCardPid, proposals],
  );

  function jumpToPage(pg: number) {
    const target = Math.max(1, Math.min(totalPages, pg));
    setPageNum(target);
    if (readMode === 'scroll') {
      const rowEl = unifiedScrollRef.current?.querySelector(`[data-spread-page="${target}"]`) as HTMLElement | null;
      if (rowEl) rowEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  const refAspectRatio = useMemo(() => {
    const sample = beforePages[0] ?? afterPages[0];
    return sample?.width && sample?.height ? `${sample.width} / ${sample.height}` : '612 / 792';
  }, [beforePages, afterPages]);

  function renderPdfSheet(pg: PdfPageRender | undefined, pageNumber: number, side: 'before' | 'after') {
    const items = (side === 'before' ? beforeByPage.get(pageNumber) : afterByPage.get(pageNumber)) ?? [];
    // Compute crisp base pixel width when zoom > 100 so horizontal scrolling works cleanly with ZERO page collision!
    const zoomedStyle: React.CSSProperties =
      zoom > 100
        ? { width: `${Math.round(540 * (zoom / 100))}px`, flexShrink: 0 }
        : { width: `${zoom}%`, maxWidth: '100%' };

    if (!pg) {
      const opp = side === 'before' ? afterPages.find((p) => p.page === pageNumber) : beforePages.find((p) => p.page === pageNumber);
      const emptyAspect = opp?.width && opp?.height ? `${opp.width} / ${opp.height}` : refAspectRatio;
      return (
        <div key={`${side}-empty-${pageNumber}`} className="dual-pdf-sheet-wrap" style={zoomedStyle}>
          <div className="dual-pdf-empty-page" style={{ aspectRatio: emptyAspect }}>
            {side === 'after' && afterPages.length === 0 ? (
              <div className="dual-pdf-compile-cta">
                <h3>{isEn ? 'Revised 1:1 PDF Not Yet Compiled' : '右侧 1:1 改后对照 PDF 尚未编译'}</h3>
                <p>
                  {hasCompiler
                    ? isEn
                      ? 'Local LaTeX compiler is ready. Click below to compile the side-by-side revised PDF.'
                      : '本机已就绪 LaTeX 编译引擎，点击下方即可在数秒内编译出右侧 1:1 对照版 PDF。'
                    : isEn
                      ? 'No local LaTeX compiler detected. You can still inspect every issue on the original PDF and copy refinement prompts.'
                      : '未检测到本地 LaTeX 编译器。您仍可在左侧原稿 PDF 上查看全维度诊断并一键复制 Agent 改稿指令。'}
                </p>
                {isLatex && hasCompiler && (
                  <button className="btn btn-ink" disabled={compilingPdf} onClick={() => onCompilePdf(compileMode)}>
                    <RefreshCw size={13} className={compilingPdf ? 'spin-icon' : ''} />
                    {compilingPdf ? (isEn ? 'Compiling…' : '正在编译右侧 PDF…') : isEn ? 'Compile Revised PDF' : '编译右侧 1:1 PDF'}
                  </button>
                )}
              </div>
            ) : (
              <div className="dual-pdf-compile-cta">
                <p>
                  {side === 'before'
                    ? isEn
                      ? `Original has ${beforePages.length} pages · p.${pageNumber} is revised overflow`
                      : `原稿共 ${beforePages.length} 页 · 第 ${pageNumber} 页为改后新增延展页`
                    : isEn
                      ? `Revised has ${afterPages.length} pages · no matching p.${pageNumber}`
                      : `改后共 ${afterPages.length} 页 · 第 ${pageNumber} 页无对应页`}
                </p>
              </div>
            )}
          </div>
          <div className="dual-pdf-page-foot">
            {isEn ? `Page ${pageNumber} · alignment spacer` : `第 ${pageNumber} 页 · 空白对齐占位`}
          </div>
        </div>
      );
    }

    return (
      <div key={`${side}-p-${pg.page}`} className="dual-pdf-sheet-wrap" style={zoomedStyle}>
        <div
          className="dual-pdf-sheet"
          style={{ aspectRatio: pg.width && pg.height ? `${pg.width} / ${pg.height}` : refAspectRatio }}
        >
          <img
            src={pg.url}
            alt={`${side === 'before' ? (isEn ? 'Original' : '原稿') : isEn ? 'Revised' : '改后'} p.${pg.page}`}
            className="pdf-page-img"
            loading="lazy"
            draggable={false}
          />

          {/* OPTIONAL INK TINT LAYER (only when user explicitly selects 'ink' AND only on exact matches!) */}
          {markStyle === 'ink' && items.length > 0 && (
            <div className="pdf-ink-blend-layer" aria-hidden="true">
              {items.map((item) => {
                if (item.isApprox) return null; // Never ink-bleed approximate matches!
                const p = item.proposal;
                const inkCls =
                  side === 'before'
                    ? `ink-tint ink-tone-${item.meta.tone}`
                    : `ink-tint ink-outcome-${item.outcome.tone}`;
                return (
                  <React.Fragment key={`ink-${side}-${p.id}`}>
                    {item.lineRects.map((r, ri) => (
                      <span
                        key={`ink-${side}-${p.id}-${ri}`}
                        className={inkCls}
                        style={{
                          left: `${r[0] * 100}%`,
                          top: `${r[1] * 100}%`,
                          width: `${Math.max(0.5, (r[2] - r[0]) * 100)}%`,
                          height: `${Math.max(0.5, (r[3] - r[1]) * 100)}%`,
                        }}
                      />
                    ))}
                  </React.Fragment>
                );
              })}
            </div>
          )}

          {/* INTERACTIVE OVERLAY LAYER (Accent Bar [default], Hairline Outer Frame, or Ink Hitboxes) */}
          {markStyle !== 'off' && items.length > 0 && (
            <div className="pdf-boxes-layer">
              {items.map((item) => {
                const p = item.proposal;
                const isActive = p.id === activeProposalId;
                const isHovered = p.id === activeCardPid;
                const isMultiSelected = Boolean(selectedRefineIds?.has(p.id));
                const glyph = getDimensionGlyph(item.meta, lang);
                const approxCls = item.isApprox ? 'is-approx' : '';

                const boxCls =
                  markStyle === 'accent'
                    ? side === 'before'
                      ? `accent-bar-hit accent-tone-${item.meta.tone} ${approxCls}`
                      : `accent-bar-hit accent-outcome-${item.outcome.tone} ${approxCls}`
                    : markStyle === 'frame'
                      ? side === 'before'
                        ? `outer-frame frame-${item.meta.tone} ${approxCls}`
                        : `outer-frame outcome-${item.outcome.tone} ${approxCls}`
                      : side === 'before'
                        ? `ink-hit hit-tone-${item.meta.tone} ${approxCls}`
                        : `ink-hit hit-outcome-${item.outcome.tone} ${approxCls}`;

                const tagCls =
                  side === 'before'
                    ? `margin-idx frame-tag-${item.meta.tone}`
                    : `margin-idx outcome-tag-${item.outcome.tone}`;
                const numStr = String(item.index).padStart(2, '0');
                const tagText =
                  side === 'before'
                    ? `${glyph}${numStr}`
                    : `${numStr}${item.outcome.tone === 'emerald' ? '✓' : ''}`;

                // Use uncut `hitRects` for clickable hit areas so nested/carved passages are 100% clickable!
                const rectsToDraw = markStyle === 'frame' ? item.resolvedOuter : item.hitRects;

                return (
                  <React.Fragment key={`ov-${side}-${p.id}`}>
                    {rectsToDraw.map((r, ri) => (
                      <button
                        key={`ov-${side}-${p.id}-${ri}`}
                        type="button"
                        className={`${boxCls} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''} ${isMultiSelected ? 'is-multi-selected' : ''}`}
                        style={{
                          left: `${Math.max(0, r[0] * 100)}%`,
                          top: `${Math.max(0, r[1] * 100)}%`,
                          width: `${Math.max(1.2, (r[2] - r[0]) * 100)}%`,
                          height: `${Math.max(1.0, (r[3] - r[1]) * 100)}%`,
                          zIndex: isHovered || isActive ? 25 : item.zOrder,
                        }}
                        onMouseEnter={(e) => openHover(p.id, side, e)}
                        onFocus={(e) => openHover(p.id, side, e)}
                        onMouseLeave={scheduleCloseHover}
                        onClick={() => {
                          onSelectProposal(p.id, false);
                          setPinnedPid((cur) => (cur === p.id ? null : p.id));
                        }}
                        aria-label={`#${numStr} ${getDimensionLabel(item.meta, lang)}: ${p.title}`}
                      />
                    ))}
                    <button
                      type="button"
                      className={`${tagCls} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''} ${isMultiSelected ? 'is-multi-selected' : ''}`}
                      style={{ top: `${item.badgeTop * 100}%`, zIndex: isHovered || isActive ? 28 : 12 }}
                      onMouseEnter={(e) => openHover(p.id, side, e)}
                      onFocus={(e) => openHover(p.id, side, e)}
                      onMouseLeave={scheduleCloseHover}
                      onClick={() => onSelectProposal(p.id, true)}
                      title={`#${numStr} ${p.title}${item.isApprox ? ` (${t('approxMatchNote')})` : ''}`}
                    >
                      {tagText}
                    </button>
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>
        <div className="dual-pdf-page-foot">
          {isEn ? `Page ${pg.page}` : `第 ${pg.page} 页`}
          {items.length > 0 ? (isEn ? ` · ${items.length} mark(s)` : ` · ${items.length} 处标注`) : ''}
        </div>
      </div>
    );
  }

  const pagesToShow = readMode === 'flip' ? [clampedPage] : allPageNumbers;
  const presentDimensions = ALL_DIMENSIONS.filter((d) => (dimensionCounts.get(d) ?? 0) > 0);

  return (
    <div className="dual-studio-root">
      {/* COMPACT ROW 1: Single-line responsive controls bar (overflow-x safe at 1280px & 125% DPI — NEVER clips!) */}
      <div className="reading-bar">
        <div className="reading-group">
          <div className="seg-control">
            <button type="button" className={readMode === 'flip' ? 'active' : ''} onClick={() => setReadMode('flip')}>
              <BookOpen size={12} /> {t('pdfFlip')}
            </button>
            <button type="button" className={readMode === 'scroll' ? 'active' : ''} onClick={() => setReadMode('scroll')}>
              <ScrollText size={12} /> {t('pdfScroll')}
            </button>
          </div>

          <span className="hairline-sep" />

          <button
            type="button"
            className="quiet-icon-btn"
            disabled={clampedPage <= 1}
            onClick={() => jumpToPage(clampedPage - 1)}
            title="←"
          >
            <ChevronLeft size={14} />
          </button>
          <select
            className="quiet-select num-tabular"
            value={clampedPage}
            onChange={(e) => jumpToPage(Number(e.target.value))}
            aria-label="Page"
          >
            {allPageNumbers.map((pg) => {
              const cnt = beforeByPage.get(pg)?.length ?? 0;
              return (
                <option key={pg} value={pg}>
                  {pg}/{totalPages}
                  {cnt > 0 ? ` · ${cnt}` : ''}
                </option>
              );
            })}
          </select>
          <button
            type="button"
            className="quiet-icon-btn"
            disabled={clampedPage >= totalPages}
            onClick={() => jumpToPage(clampedPage + 1)}
            title="→"
          >
            <ChevronRight size={14} />
          </button>

          {/* Compact Dimension Filter Dropdown right in Row 1 (eliminates the 52px wrapping subbar!) */}
          {presentDimensions.length > 0 && (
            <>
              <span className="hairline-sep" />
              <label className="dim-select-wrap" title={isEn ? 'Filter annotations by dimension' : '按维度筛选批注'}>
                <Filter size={12} />
                <select
                  className="quiet-select"
                  value={activeDimFilter}
                  onChange={(e) => setActiveDimFilter(e.target.value as CanonicalDimension | 'all')}
                >
                  <option value="all">
                    {isEn ? `All (${proposals.length})` : `全部维度 (${proposals.length})`}
                  </option>
                  {presentDimensions.map((dim) => (
                    <option key={dim} value={dim}>
                      {getDimensionShortLabel(DIMENSION_META[dim], lang)} ({dimensionCounts.get(dim) ?? 0})
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}

          <span className="hairline-sep" />

          <button type="button" className="quiet-icon-btn" onClick={() => setZoom((z) => Math.max(70, z - 10))} title="-">
            <ZoomOut size={13} />
          </button>
          <span className="zoom-num num-tabular">{zoom}%</span>
          <button type="button" className="quiet-icon-btn" onClick={() => setZoom((z) => Math.min(160, z + 10))} title="+">
            <ZoomIn size={13} />
          </button>
        </div>

        <div className="reading-group">
          <div className="seg-control">
            <button type="button" className={markStyle === 'accent' ? 'active' : ''} onClick={() => setMarkStyle('accent')}>
              {t('pdfAccentMode')}
            </button>
            <button type="button" className={markStyle === 'frame' ? 'active' : ''} onClick={() => setMarkStyle('frame')}>
              {t('pdfFrameMode')}
            </button>
            <button type="button" className={markStyle === 'ink' ? 'active' : ''} onClick={() => setMarkStyle('ink')}>
              {t('pdfInkMode')}
            </button>
            <button type="button" className={markStyle === 'off' ? 'active' : ''} onClick={() => setMarkStyle('off')}>
              {t('pdfCleanMode')}
            </button>
          </div>

          {unmatchedProposals.length > 0 && (
            <button
              type="button"
              className="quiet-btn is-warn"
              onClick={() => setShowUnmatchedList((v) => !v)}
              title={`${unmatchedProposals.length} ${t('pdfUnmatchedBanner')}`}
            >
              <AlertCircle size={12} />
              <span>
                {isEn ? `${unmatchedProposals.length} unboxed` : `${unmatchedProposals.length} 处未定位`}
              </span>
            </button>
          )}

          {isLatex && hasCompiler && (
            <button
              type="button"
              className={`quiet-btn ${revisedPdfStale ? 'is-warn' : ''}`}
              disabled={compilingPdf}
              onClick={() => onCompilePdf(compileMode)}
              title={revisedPdfStale ? t('pdfStaleBadge') : t('btnRefreshPdf')}
            >
              <RefreshCw size={12} className={compilingPdf ? 'spin-icon' : ''} />
              <span>
                {compilingPdf
                  ? isEn
                    ? 'Compiling…'
                    : '编译中…'
                  : revisedPdfStale
                    ? isEn
                      ? 'Recompile'
                      : '已过期·重编'
                    : isEn
                      ? 'Recompile'
                      : '刷新 PDF'}
              </span>
            </button>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf"
            style={{ display: 'none' }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onAttachPdfFile(f);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            className="quiet-icon-btn"
            disabled={attachingPdf}
            onClick={() => fileInputRef.current?.click()}
            title={isEn ? 'Attach original PDF' : '更换原版 PDF'}
          >
            <FileUp size={13} />
          </button>

          <button
            type="button"
            className={`quiet-btn ${drawerOpen ? 'is-on' : ''}`}
            onClick={onToggleDrawer}
            title={isEn ? 'Toggle right inspector drawer' : '展开或收起右侧修改思路面板'}
          >
            {drawerOpen ? <PanelRightClose size={13} /> : <PanelRightOpen size={13} />}
            <span>{isEn ? 'Inspector' : '思路面板'}</span>
          </button>
        </div>
      </div>

      {/* Explicit Unmatched Annotations Drawer Strip (never silently drops unboxed edits!) */}
      {showUnmatchedList && unmatchedProposals.length > 0 && (
        <div className="unmatched-strip">
          <div className="unmatched-strip-head">
            <span>
              {unmatchedProposals.length} {t('pdfUnmatchedBanner')}
            </span>
            <button type="button" className="quiet-icon-btn" onClick={() => setShowUnmatchedList(false)}>
              <X size={13} />
            </button>
          </div>
          <div className="unmatched-strip-chips">
            {unmatchedProposals.map((p) => {
              const idx = proposalIndexMap.get(p.id) ?? 0;
              return (
                <button
                  key={p.id}
                  type="button"
                  className="dim-chip"
                  onClick={() => {
                    onSelectProposal(p.id, true);
                    setShowUnmatchedList(false);
                  }}
                >
                  #{String(idx).padStart(2, '0')} {p.title.slice(0, 38)}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* STICKY DUAL HEADERS WITH INDEPENDENT RIGHT-PAGE SHIFT OFFSET CONTROL */}
      <div className="dual-headers-row">
        <div className="sheet-caption-bar">
          <span className="sheet-caption-title">{isEn ? 'Original PDF' : '原稿 PDF'}</span>
          <span className="sheet-caption-meta num-tabular">
            {beforePages.length} {isEn ? 'pages' : '页'} · p.{clampedPage}
          </span>
        </div>
        <div className="sheet-caption-bar dual-header-right">
          <span className="sheet-caption-title" style={{ color: 'var(--ok)' }}>
            {isEn ? 'Revised PDF' : '改后对照 PDF'}
          </span>
          <span className="sheet-caption-meta num-tabular">
            {afterPages.length > 0
              ? `${afterPages.length} ${isEn ? 'pages' : '页'} · p.${rightClampedPage}`
              : isEn
                ? 'Not compiled'
                : '尚未编译'}
          </span>
          {readMode === 'flip' && afterPages.length > 0 && (
            <div className="offset-stepper" title={isEn ? 'Shift right page offset when edits change pagination' : '改稿导致换页偏移时可独立微调右页页码'}>
              <button
                type="button"
                className="quiet-icon-btn"
                onClick={() => setRightPageOffset((o) => Math.max(-5, o - 1))}
              >
                −
              </button>
              <span className="num-tabular" style={{ fontSize: 11, color: rightPageOffset !== 0 ? 'var(--cobalt)' : 'var(--ink-secondary)' }}>
                {rightPageOffset === 0 ? '±0' : rightPageOffset > 0 ? `+${rightPageOffset}` : rightPageOffset}
              </span>
              <button
                type="button"
                className="quiet-icon-btn"
                onClick={() => setRightPageOffset((o) => Math.min(5, o + 1))}
              >
                +
              </button>
            </div>
          )}
          {isLatex && afterPages.length > 0 && (
            <select
              className="caption-inline-select"
              value={compileMode}
              onChange={(e) => {
                const next = e.target.value as 'preview' | 'accepted';
                onChangeCompileMode(next);
                if (hasCompiler && !compilingPdf) onCompilePdf(next);
              }}
              title={isEn ? 'Revised PDF scope (recompiles automatically on switch)' : '右侧 PDF 预览范围（切换自动重编）'}
            >
              <option value="preview">{t('pdfPreviewAll')}</option>
              <option value="accepted">{t('pdfAcceptedOnly')}</option>
            </select>
          )}
        </div>
      </div>

      {/* UNIFIED SINGLE-SCROLL PAGE-BY-PAGE BOOK SPREAD */}
      <div className="dual-unified-scroll" ref={unifiedScrollRef}>
        {pagesToShow.map((pg) => {
          const rightPg = readMode === 'flip' ? Math.max(1, Math.min(totalPages, pg + rightPageOffset)) : pg;
          return (
            <div key={`spread-row-${pg}`} data-spread-page={pg} className={`dual-page-row ${zoom > 100 ? 'is-zoomed' : ''}`}>
              <div className="dual-page-cell">{renderPdfSheet(beforePages.find((x) => x.page === pg), pg, 'before')}</div>
              <div className="dual-page-cell dual-page-cell-right">
                {renderPdfSheet(afterPages.find((x) => x.page === rightPg), rightPg, 'after')}
              </div>
            </div>
          );
        })}
      </div>

      {/* NON-OCCLUDING PINNABLE SMART POPOVER CARD (WITH INLINE SCORE & 1-CLICK ACCEPT/REJECT/DEFER!) */}
      {hoveredProposal && hoverPos && (() => {
        const meta = classifyProposal(hoveredProposal);
        const outcome = getRightSideOutcome(hoveredProposal, renderedIdSet, renderedCompileMode);
        const idx = proposalIndexMap.get(hoveredProposal.id) ?? 0;
        const sem = semanticAuditByPid[hoveredProposal.id];
        const scoreRec = perEditScoresByPid?.[hoveredProposal.id];
        const firstEx = hoveredProposal.exemplar_ids.map((id) => exemplars[id]).find(Boolean);
        const isCopied = copiedPid === hoveredProposal.id;
        const isPinned = pinnedPid === hoveredProposal.id;
        const guardAlerts = hoveredProposal.guard_checks.filter((c) => c.status === 'BLOCK' || c.status === 'WARN');
        const isRightSide = hoverSide === 'after';
        const hoverSnippets = extractProposalSnippets(hoveredProposal, nodeMap);
        const hasRealTextDiff =
          hoveredProposal.kind !== 'keep' &&
          hoveredProposal.kind !== 'scientific_gap' &&
          (hoverSnippets.isPureDelete || (Boolean(hoverSnippets.revised) && hoverSnippets.revised !== hoverSnippets.original));
        const srcPg = hoveredProposal.source_anchors.find((a) => a.pdf_page)?.pdf_page;
        const pageShifted = Boolean(srcPg && hoveredProposal.after_pdf_page && hoveredProposal.after_pdf_page !== srcPg);

        return (
          <div
            className={`hover-card ${isPinned ? 'is-pinned' : ''} ${isRightSide ? `hover-outcome-${outcome.tone}` : `hover-tone-${meta.tone}`}`}
            style={{ left: hoverPos.x, top: hoverPos.y }}
            onMouseEnter={keepHover}
            onMouseLeave={scheduleCloseHover}
          >
            <div className="hover-card-top">
              {isRightSide ? (
                <span className={`dim-tag outcome-text-${outcome.tone}`}>
                  <i className={`mini-dot dot-outcome-${outcome.tone}`} />
                  {String(idx).padStart(2, '0')} · {isEn ? outcome.headingEn : outcome.heading}
                </span>
              ) : (
                <span className={`dim-tag dim-tone-${meta.tone}`}>
                  <i className={`mini-dot dot-tone-${meta.tone}`} />
                  {getDimensionGlyph(meta, lang)}·{String(idx).padStart(2, '0')} · {getDimensionLabel(meta, lang)}
                </span>
              )}
              {scoreRec && (
                <span
                  className={`hover-guard-flag ${scoreRec.scientific_fidelity_pass_all ? 'is-pass' : 'is-block'} num-tabular`}
                  title={isEn ? 'Independent isolated per-edit score' : '独立上下文逐条评审均分'}
                >
                  {scoreRec.consensus_overall_score.toFixed(1)}/10
                </span>
              )}
              {hoveredProposal.guard_status === 'BLOCK' && (
                <span className="hover-guard-flag is-block">{isEn ? 'Guard BLOCK' : '红线需核实'}</span>
              )}
              <button
                type="button"
                className="quiet-icon-btn"
                style={{ marginLeft: 'auto' }}
                onClick={() => setPinnedPid((cur) => (cur === hoveredProposal.id ? null : hoveredProposal.id))}
                title={isPinned ? t('btnUnpin') : t('btnPin')}
              >
                {isPinned ? <PinOff size={13} /> : <Pin size={13} />}
              </button>
              <button
                type="button"
                className="quiet-icon-btn"
                onClick={() => {
                  setPinnedPid(null);
                  setHoveredPid(null);
                  setHoverPos(null);
                }}
                title={t('btnClose')}
              >
                <X size={13} />
              </button>
            </div>

            <div className="hover-card-title">{hoveredProposal.title || hoveredProposal.category}</div>

            {pageShifted && (
              <div className="hover-shift-banner">
                <span>
                  {isEn
                    ? `Pagination shifted: Original p.${srcPg} → Revised p.${hoveredProposal.after_pdf_page}`
                    : `跨页对齐提示：原稿第 ${srcPg} 页 → 改后移至第 ${hoveredProposal.after_pdf_page} 页`}
                </span>
                <button
                  type="button"
                  className="quiet-btn"
                  onClick={() => {
                    if (srcPg && hoveredProposal.after_pdf_page) {
                      setPageNum(srcPg);
                      setRightPageOffset(hoveredProposal.after_pdf_page - srcPg);
                    }
                  }}
                >
                  {isEn ? 'Align side-by-side' : '左右对齐此页'}
                </button>
              </div>
            )}

            <div className="hover-card-body">
              {hasRealTextDiff && (
                <SemanticFocusDiff
                  key={hoveredProposal.id}
                  original={hoverSnippets.original}
                  revised={hoverSnippets.revised}
                  renderMath={true}
                  variant="hover"
                />
              )}

              <div className="hover-block">
                <div className="hover-kicker">
                  {isEn ? `Diagnosis (${getDimensionLabel(meta, lang)})` : `原稿问题所在（${meta.label}）`}
                </div>
                <div className="hover-prose">
                  <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
                </div>
              </div>

              <div className="hover-outcome-box">
                <div className="hover-kicker" style={{ color: 'var(--ok)' }}>
                  {isEn ? 'What Changed & Scientific Payoff' : '改了什么 · 科学趣味与清晰度提升'}
                </div>
                {hoveredProposal.what_changed_summary && (
                  <div className="hover-prose" style={{ fontWeight: 500, color: 'var(--ink)' }}>
                    <MathText text={hoveredProposal.what_changed_summary} renderMath={true} />
                  </div>
                )}
                {hoveredProposal.scientific_charm_hook && (
                  <div className="hover-subnote" style={{ color: 'var(--ok)' }}>
                    <span>{isEn ? 'Curiosity / Memory Hook: ' : '科学趣味钩子：'}</span>
                    <MathText text={hoveredProposal.scientific_charm_hook} renderMath={true} />
                  </div>
                )}
                <div className="hover-prose" style={{ marginTop: 2 }}>
                  <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
                </div>
              </div>

              {firstEx && (
                <div className="hover-ref-note">
                  <b>
                    {isEn ? 'Classic Reference' : '经典借鉴'} · {firstEx.id}
                  </b>{' '}
                  ({firstEx.venue}): {firstEx.transferable_move.slice(0, 115)}
                  {firstEx.transferable_move.length > 115 ? '…' : ''}
                </div>
              )}

              {(guardAlerts.length > 0 || hoveredProposal.guard_conditions.length > 0) && (
                <div className="hover-guard-note">
                  {guardAlerts.length > 0 ? (
                    guardAlerts.slice(0, 2).map((c, ci) => {
                      const desc = describeGuardCheck(c.code, c.message, c.details);
                      return (
                        <div key={ci}>
                          <b>{desc.title}: </b>
                          {desc.explain}
                        </div>
                      );
                    })
                  ) : (
                    <div>
                      <b>{isEn ? 'Invariants: ' : '不可动条件：'}</b>
                      {hoveredProposal.guard_conditions.slice(0, 2).join('; ')}
                    </div>
                  )}
                </div>
              )}

              {sem && sem.verdict !== 'EQUIVALENT' && (
                <div className="hover-subnote">
                  <span>{isEn ? `Semantic Review (${sem.verdict}): ` : `独立语义复核（${sem.verdict}）：`}</span>
                  {sem.explanation.slice(0, 120)}
                </div>
              )}
            </div>

            {/* 1-CLICK DECISION + REFINEMENT ACTIONS RIGHT INSIDE THE POPOVER! */}
            <div className="hover-card-actions">
              {onDecideProposal && hoveredProposal.kind !== 'keep' && hoveredProposal.kind !== 'scientific_gap' && (
                <>
                  <button
                    type="button"
                    className={`btn btn-sm ${hoveredProposal.status === 'accept' ? 'btn-ok' : ''}`}
                    onClick={() => onDecideProposal(hoveredProposal.id, hoveredProposal.status === 'accept' ? 'pending' : 'accept')}
                  >
                    <Check size={12} /> {t('btnAccept')}
                  </button>
                  <button
                    type="button"
                    className={`btn btn-sm ${hoveredProposal.status === 'reject' ? 'btn-danger' : ''}`}
                    onClick={() => onDecideProposal(hoveredProposal.id, hoveredProposal.status === 'reject' ? 'pending' : 'reject')}
                  >
                    {t('btnReject')}
                  </button>
                  <button
                    type="button"
                    className={`btn btn-sm ${hoveredProposal.status === 'deferred' ? 'is-on' : ''}`}
                    onClick={() => onDecideProposal(hoveredProposal.id, hoveredProposal.status === 'deferred' ? 'pending' : 'deferred')}
                    title={t('btnDefer')}
                  >
                    <Clock size={12} />
                  </button>
                </>
              )}
              <button
                type="button"
                className={`btn btn-ink btn-sm ${isCopied ? 'is-copied' : ''}`}
                onClick={(e) => handleCopyClick(hoveredProposal, e)}
              >
                {isCopied ? <Check size={12} /> : <Copy size={12} />}
                <span>{isCopied ? t('btnCopied') : isEn ? 'Refine' : '精修指令'}</span>
              </button>
              {onToggleRefineSelect && (
                <button
                  type="button"
                  className={`btn btn-sm ${selectedRefineIds?.has(hoveredProposal.id) ? 'btn-ok' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onToggleRefineSelect(hoveredProposal.id);
                  }}
                >
                  {selectedRefineIds?.has(hoveredProposal.id) ? '✓' : '+'}
                </button>
              )}
            </div>
          </div>
        );
      })()}
    </div>
  );
};
