import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileUp,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ScrollText,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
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
  getRightSideOutcome,
  type CanonicalDimension,
  type FrameTone,
  type IssueMeta,
  type RightOutcomeMeta,
} from '../utils/issueTaxonomy';
import type { ExemplarRecord, MergedBlock, PdfPageRender, Proposal } from '../types';

export type BoxLevel = FrameTone;
export const mergeLineRects = buildOuterPassageFrames;

export function getProposalBoxLevel(p: Proposal): { level: BoxLevel; label: string; meta: IssueMeta } {
  const meta = classifyProposal(p);
  return { level: meta.tone, label: meta.shortLabel, meta };
}

type MarkStyle = 'ink' | 'frame' | 'off';

interface DualPdfCompareStudioProps {
  beforePages: PdfPageRender[];
  afterPages: PdfPageRender[];
  proposals: Proposal[];
  activeProposalId: string | null;
  proposalIndexMap: Map<string, number>;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  semanticAuditByPid: Record<string, { verdict: string; explanation: string; missing_condition: string }>;
  drawerOpen: boolean;
  selectedRefineIds?: Set<string>;
  onToggleRefineSelect?: (pid: string) => void;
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
  badgeTop: number;
  zOrder: number;
  meta: IssueMeta;
  outcome: RightOutcomeMeta;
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
  drawerOpen,
  selectedRefineIds,
  onToggleRefineSelect,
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
  const [readMode, setReadMode] = useState<'flip' | 'scroll'>('flip');
  const [pageNum, setPageNum] = useState<number>(1);
  const [zoom, setZoom] = useState<number>(100);
  const [markStyle, setMarkStyle] = useState<MarkStyle>('ink');
  const [activeDimFilter, setActiveDimFilter] = useState<CanonicalDimension | 'all'>('all');
  const [hoveredPid, setHoveredPid] = useState<string | null>(null);
  const [hoverSide, setHoverSide] = useState<'before' | 'after'>('before');
  const [hoverPos, setHoverPos] = useState<{ x: number; y: number } | null>(null);
  const [copiedPid, setCopiedPid] = useState<string | null>(null);

  const unifiedScrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const hoverTimer = useRef<number | null>(null);

  const totalPages = Math.max(beforePages.length, afterPages.length, 1);
  const clampedPage = Math.max(1, Math.min(totalPages, pageNum));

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

  // Build bilateral page -> de-overlapped annotation maps (both tight line rects for Ink Tint & clean non-overlapping outer frames!)
  const { beforeByPage, afterByPage } = useMemo(() => {
    const rawBefore = new Map<number, Array<Omit<PageBoxItem, 'resolvedOuter' | 'badgeTop' | 'zOrder'>>>();
    const rawAfter = new Map<number, Array<Omit<PageBoxItem, 'resolvedOuter' | 'badgeTop' | 'zOrder'>>>();

    for (const p of visibleProposals) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      const meta = classifyProposal(p);
      const outcome = getRightSideOutcome(p);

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
        });
        rawAfter.set(p.after_pdf_page, list);
      }
    }

    const bMap = new Map<number, PageBoxItem[]>();
    const aMap = new Map<number, PageBoxItem[]>();
    for (const [pg, list] of rawBefore.entries()) {
      bMap.set(pg, deoverlapPageAnnotations(list));
    }
    for (const [pg, list] of rawAfter.entries()) {
      aMap.set(pg, deoverlapPageAnnotations(list));
    }
    return { beforeByPage: bMap, afterByPage: aMap };
  }, [visibleProposals, proposalIndexMap]);

  useEffect(() => {
    setHoveredPid(null);
    setHoverPos(null);
  }, [clampedPage, readMode, activeDimFilter, markStyle]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setHoveredPid(null);
        setHoverPos(null);
        return;
      }
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (readMode !== 'flip') return;
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        setPageNum((p) => Math.min(totalPages, p + 1));
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        setPageNum((p) => Math.max(1, p - 1));
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [readMode, totalPages]);

  useEffect(() => {
    if (!activeProposalId) return;
    const prop = proposals.find((p) => p.id === activeProposalId);
    if (!prop) return;
    const pg = prop.source_anchors.find((a) => a.pdf_page)?.pdf_page ?? prop.after_pdf_page ?? null;
    if (!pg) return;
    setPageNum(pg);
    if (readMode === 'scroll') {
      requestAnimationFrame(() => {
        const rowEl = unifiedScrollRef.current?.querySelector(`[data-spread-page="${pg}"]`) as HTMLElement | null;
        if (rowEl) rowEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }, [activeProposalId, proposals, readMode]);

  function openHover(pid: string, side: 'before' | 'after', evt: React.MouseEvent) {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    const rect = (evt.currentTarget as HTMLElement).getBoundingClientRect();
    const cardW = 432;
    const cardMaxH = Math.min(window.innerHeight - 108, 460);
    const preferRight = side === 'before' ? rect.right + 12 + cardW < window.innerWidth : rect.left - 12 - cardW < 16;
    const x = preferRight
      ? Math.min(window.innerWidth - cardW - 14, rect.right + 12)
      : Math.max(14, rect.left - cardW - 12);
    const y = Math.min(window.innerHeight - cardMaxH - 36, Math.max(52, rect.top - 10));
    setHoveredPid(pid);
    setHoverSide(side);
    setHoverPos({ x, y });
  }

  function scheduleCloseHover() {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    hoverTimer.current = window.setTimeout(() => {
      setHoveredPid(null);
      setHoverPos(null);
    }, 260);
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

  const hoveredProposal = useMemo(
    () => (hoveredPid ? proposals.find((p) => p.id === hoveredPid) ?? null : null),
    [hoveredPid, proposals],
  );

  function jumpToPage(pg: number) {
    const target = Math.max(1, Math.min(totalPages, pg));
    setPageNum(target);
    if (readMode === 'scroll') {
      const rowEl = unifiedScrollRef.current?.querySelector(`[data-spread-page="${target}"]`) as HTMLElement | null;
      if (rowEl) rowEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  // Reference page aspect ratio so an empty trailing page (e.g. Page 17 when Original has 16 pages) matches height symmetrically!
  const refAspectRatio = useMemo(() => {
    const sample = beforePages[0] ?? afterPages[0];
    return sample?.width && sample?.height ? `${sample.width} / ${sample.height}` : '612 / 792';
  }, [beforePages, afterPages]);

  function renderPdfSheet(pg: PdfPageRender | undefined, pageNumber: number, side: 'before' | 'after') {
    const items = (side === 'before' ? beforeByPage.get(pageNumber) : afterByPage.get(pageNumber)) ?? [];
    if (!pg) {
      const opp = side === 'before' ? afterPages[pageNumber - 1] : beforePages[pageNumber - 1];
      const emptyAspect = opp?.width && opp?.height ? `${opp.width} / ${opp.height}` : refAspectRatio;
      return (
        <div
          key={`${side}-empty-${pageNumber}`}
          className="dual-pdf-sheet-wrap"
          style={{ width: `${zoom}%`, maxWidth: zoom === 100 ? '100%' : undefined }}
        >
          <div className="dual-pdf-empty-page" style={{ aspectRatio: emptyAspect }}>
            {side === 'after' && afterPages.length === 0 ? (
              <div className="dual-pdf-compile-cta">
                <h3>右侧 1:1 改后对照 PDF 尚未编译</h3>
                <p>
                  {hasCompiler
                    ? '本机已就绪 LaTeX 编译引擎，点击下方即可在数秒内编译出右侧 1:1 对照版 PDF。'
                    : '未检测到本地 LaTeX 编译器。您可以直接在左侧原稿 PDF 上悬浮查看 9 维诊断并一键复制 Agent 改稿指令。'}
                </p>
                {isLatex && hasCompiler && (
                  <button
                    className="btn btn-ink"
                    disabled={compilingPdf}
                    onClick={() => onCompilePdf(compileMode)}
                  >
                    <RefreshCw size={13} className={compilingPdf ? 'spin-icon' : ''} />
                    {compilingPdf ? '正在编译右侧 PDF…' : '编译右侧 1:1 PDF'}
                  </button>
                )}
              </div>
            ) : (
              <div className="dual-pdf-compile-cta">
                <p>
                  {side === 'before'
                    ? `原稿共 ${beforePages.length} 页 · 第 ${pageNumber} 页为改后新增延展页`
                    : `改后共 ${afterPages.length} 页 · 第 ${pageNumber} 页无对应页`}
                </p>
              </div>
            )}
          </div>
          <div className="dual-pdf-page-foot">第 {pageNumber} 页 · 空白对齐占位</div>
        </div>
      );
    }

    return (
      <div
        key={`${side}-p-${pg.page}`}
        className="dual-pdf-sheet-wrap"
        style={{ width: `${zoom}%`, maxWidth: zoom === 100 ? '100%' : undefined }}
      >
        <div
          className="dual-pdf-sheet"
          style={{ aspectRatio: pg.width && pg.height ? `${pg.width} / ${pg.height}` : refAspectRatio }}
        >
          <img
            src={pg.url}
            alt={`${side === 'before' ? '原稿' : '改后对照'}第 ${pg.page} 页`}
            className="pdf-page-img"
            loading="lazy"
            draggable={false}
          />

          {/* MODE 1 (DEFAULT): COLORED-TEXT INK TINT via mix-blend-mode: screen — recolors actual PDF text ink cleanly with ZERO overlapping boxes! */}
          {markStyle === 'ink' && items.length > 0 && (
            <>
              <div className="pdf-ink-blend-layer" aria-hidden="true">
                {items.map((item) => {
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

              {/* Clean transparent hit layer + non-overlapping staggered margin numbers + gentle hover halo ONLY on active/hovered passage */}
              <div className="pdf-boxes-layer">
                {items.map((item) => {
                  const p = item.proposal;
                  const isActive = p.id === activeProposalId;
                  const isHovered = p.id === hoveredPid;
                  const haloCls =
                    side === 'before'
                      ? `ink-hit hit-tone-${item.meta.tone}`
                      : `ink-hit hit-outcome-${item.outcome.tone}`;
                  const tagCls =
                    side === 'before'
                      ? `margin-idx frame-tag-${item.meta.tone}`
                      : `margin-idx outcome-tag-${item.outcome.tone}`;
                  const tagText =
                    side === 'before'
                      ? String(item.index).padStart(2, '0')
                      : `${String(item.index).padStart(2, '0')}${item.outcome.tone === 'emerald' ? '✓' : ''}`;

                  return (
                    <React.Fragment key={`hit-${side}-${p.id}`}>
                      {item.resolvedOuter.map((r, ri) => (
                        <button
                          key={`hit-${side}-${p.id}-${ri}`}
                          type="button"
                          className={`${haloCls} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                          style={{
                            left: `${Math.max(0, r[0] * 100)}%`,
                            top: `${Math.max(0, r[1] * 100)}%`,
                            width: `${Math.max(1.2, (r[2] - r[0]) * 100)}%`,
                            height: `${Math.max(1.0, (r[3] - r[1]) * 100)}%`,
                            zIndex: isHovered || isActive ? 25 : item.zOrder,
                          }}
                          onMouseEnter={(e) => openHover(p.id, side, e)}
                          onMouseLeave={scheduleCloseHover}
                          onClick={() => onSelectProposal(p.id, true)}
                          aria-label={
                            side === 'before'
                              ? `原稿 ${String(item.index).padStart(2, '0')} ${item.meta.label}: ${p.title}`
                              : `改后 ${String(item.index).padStart(2, '0')} ${item.outcome.heading}: ${p.title}`
                          }
                        />
                      ))}
                      {/* Collision-free staggered margin index pill */}
                      <button
                        type="button"
                        className={`${tagCls} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                        style={{ top: `${item.badgeTop * 100}%`, zIndex: isHovered || isActive ? 28 : 12 }}
                        onMouseEnter={(e) => openHover(p.id, side, e)}
                        onMouseLeave={scheduleCloseHover}
                        onClick={() => onSelectProposal(p.id, true)}
                        title={`#${String(item.index).padStart(2, '0')} ${p.title}`}
                      >
                        {tagText}
                      </button>
                    </React.Fragment>
                  );
                })}
              </div>
            </>
          )}

          {/* MODE 2: DE-OVERLAPPED HAIRLINE OUTER FRAMES (zero border collisions, staggered margin badges) */}
          {markStyle === 'frame' && items.length > 0 && (
            <div className="pdf-boxes-layer">
              {items.map((item) => {
                const p = item.proposal;
                const isActive = p.id === activeProposalId;
                const isHovered = p.id === hoveredPid;
                const frameClass =
                  side === 'before'
                    ? `outer-frame frame-${item.meta.tone}`
                    : `outer-frame outcome-${item.outcome.tone}`;
                const tagClass =
                  side === 'before'
                    ? `margin-idx frame-tag-${item.meta.tone}`
                    : `margin-idx outcome-tag-${item.outcome.tone}`;
                const tagText =
                  side === 'before'
                    ? String(item.index).padStart(2, '0')
                    : `${String(item.index).padStart(2, '0')}${item.outcome.tone === 'emerald' ? '✓' : ''}`;

                return (
                  <React.Fragment key={`frm-${side}-${p.id}`}>
                    {item.resolvedOuter.map((r, ri) => (
                      <button
                        key={`frm-${side}-${p.id}-${ri}`}
                        type="button"
                        className={`${frameClass} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                        style={{
                          left: `${Math.max(0, r[0] * 100)}%`,
                          top: `${Math.max(0, r[1] * 100)}%`,
                          width: `${Math.max(1.2, (r[2] - r[0]) * 100)}%`,
                          height: `${Math.max(1.0, (r[3] - r[1]) * 100)}%`,
                          zIndex: isHovered || isActive ? 25 : item.zOrder,
                        }}
                        onMouseEnter={(e) => openHover(p.id, side, e)}
                        onMouseLeave={scheduleCloseHover}
                        onClick={() => onSelectProposal(p.id, true)}
                        aria-label={
                          side === 'before'
                            ? `原稿 ${String(item.index).padStart(2, '0')} ${item.meta.label}: ${p.title}`
                            : `改后 ${String(item.index).padStart(2, '0')} ${item.outcome.heading}: ${p.title}`
                        }
                      />
                    ))}
                    <button
                      type="button"
                      className={`${tagClass} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                      style={{ top: `${item.badgeTop * 100}%`, zIndex: isHovered || isActive ? 28 : 12 }}
                      onMouseEnter={(e) => openHover(p.id, side, e)}
                      onMouseLeave={scheduleCloseHover}
                      onClick={() => onSelectProposal(p.id, true)}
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
          第 {pg.page} 页{items.length > 0 ? ` · ${items.length} 处标注` : ''}
        </div>
      </div>
    );
  }

  const pagesToShow =
    readMode === 'flip'
      ? [clampedPage]
      : Array.from({ length: totalPages }, (_, i) => i + 1);

  const presentDimensions = ALL_DIMENSIONS.filter((d) => (dimensionCounts.get(d) ?? 0) > 0);

  return (
    <div className="dual-studio-root">
      {/* Row 1: Crisp Single-Line Controls Bar */}
      <div className="reading-bar">
        <div className="reading-group">
          <div className="seg-control">
            <button className={readMode === 'flip' ? 'active' : ''} onClick={() => setReadMode('flip')}>
              <BookOpen size={12} /> 翻页
            </button>
            <button className={readMode === 'scroll' ? 'active' : ''} onClick={() => setReadMode('scroll')}>
              <ScrollText size={12} /> 连读
            </button>
          </div>

          <span className="hairline-sep" />

          <button
            className="quiet-icon-btn"
            disabled={clampedPage <= 1}
            onClick={() => jumpToPage(clampedPage - 1)}
            title="上一页 (←)"
          >
            <ChevronLeft size={14} />
          </button>
          <select
            className="quiet-select"
            value={clampedPage}
            onChange={(e) => jumpToPage(Number(e.target.value))}
            aria-label="页码跳转"
          >
            {Array.from({ length: totalPages }, (_, i) => i + 1).map((pg) => {
              const cnt = beforeByPage.get(pg)?.length ?? 0;
              return (
                <option key={pg} value={pg}>
                  {pg} / {totalPages} 页{cnt > 0 ? ` · ${cnt}` : ''}
                </option>
              );
            })}
          </select>
          <button
            className="quiet-icon-btn"
            disabled={clampedPage >= totalPages}
            onClick={() => jumpToPage(clampedPage + 1)}
            title="下一页 (→)"
          >
            <ChevronRight size={14} />
          </button>

          <span className="hairline-sep" />

          <button className="quiet-icon-btn" onClick={() => setZoom((z) => Math.max(70, z - 10))} title="缩小">
            <ZoomOut size={13} />
          </button>
          <span className="zoom-num">{zoom}%</span>
          <button className="quiet-icon-btn" onClick={() => setZoom((z) => Math.min(150, z + 10))} title="放大">
            <ZoomIn size={13} />
          </button>
        </div>

        <div className="reading-group">
          {/* 3-way Annotation Style Switcher: Colored Text Ink (Default!) | De-overlapped Outer Frame | Hidden */}
          <div className="seg-control" title="切换 PDF 标注样式：直接把原文/改后文字变成对应颜色（零框重叠），或显示去重叠极细外框">
            <button className={markStyle === 'ink' ? 'active' : ''} onClick={() => setMarkStyle('ink')}>
              变字色
            </button>
            <button className={markStyle === 'frame' ? 'active' : ''} onClick={() => setMarkStyle('frame')}>
              细外框
            </button>
            <button className={markStyle === 'off' ? 'active' : ''} onClick={() => setMarkStyle('off')}>
              纯净
            </button>
          </div>

          {isLatex && hasCompiler && (
            <button
              className="quiet-btn"
              disabled={compilingPdf}
              onClick={() => onCompilePdf(compileMode)}
              title="使用本机 LaTeX 编译刷新右侧 1:1 对照 PDF"
            >
              <RefreshCw size={12} className={compilingPdf ? 'spin-icon' : ''} />
              <span>{compilingPdf ? '编译中…' : '刷新右侧 PDF'}</span>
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
            className="quiet-icon-btn"
            disabled={attachingPdf}
            onClick={() => fileInputRef.current?.click()}
            title="更换原版 PDF"
          >
            <FileUp size={13} />
          </button>

          <button
            className={`quiet-btn ${drawerOpen ? 'is-on' : ''}`}
            onClick={onToggleDrawer}
            title="展开或收起右侧修改思路面板"
          >
            {drawerOpen ? <PanelRightClose size={13} /> : <PanelRightOpen size={13} />}
            <span>思路总览</span>
          </button>
        </div>
      </div>

      {/* Row 2: Interactive 9-Dimension Filter Strip */}
      {presentDimensions.length > 0 && (
        <div className="reading-subbar">
          <div className="dim-filter-strip">
            <button
              type="button"
              className={`dim-chip ${activeDimFilter === 'all' ? 'active' : ''}`}
              onClick={() => setActiveDimFilter('all')}
            >
              全部 {proposals.length}
            </button>
            {presentDimensions.map((dim) => {
              const info = DIMENSION_META[dim];
              const cnt = dimensionCounts.get(dim) ?? 0;
              return (
                <button
                  key={dim}
                  type="button"
                  className={`dim-chip ${activeDimFilter === dim ? 'active' : ''}`}
                  onClick={() => setActiveDimFilter((cur) => (cur === dim ? 'all' : dim))}
                  title={info.subtitle}
                >
                  <i className={`mini-dot dot-tone-${info.tone}`} />
                  {info.shortLabel} <em>{cnt}</em>
                </button>
              );
            })}
          </div>
          <div className="outcome-legend-mini">
            <span><i className="mini-dot dot-outcome-emerald" />右侧翠绿 = 已优化</span>
          </div>
        </div>
      )}

      {/* STICKY DUAL HEADERS ABOVE UNIFIED PAGE-ROW BOOK SPREAD */}
      <div className="dual-headers-row">
        <div className="sheet-caption-bar">
          <span className="sheet-caption-title">原稿 PDF</span>
          <span className="sheet-caption-meta">
            {beforePages.length} 页 · {markStyle === 'ink' ? '9 色字色标注问题' : markStyle === 'frame' ? '9 色去重叠外框' : '纯净原版'}
          </span>
        </div>
        <div className="sheet-caption-bar dual-header-right">
          <span className="sheet-caption-title" style={{ color: '#047857' }}>改后对照 PDF</span>
          <span className="sheet-caption-meta">
            {afterPages.length > 0
              ? `${afterPages.length} 页 · ${markStyle === 'ink' ? '翠绿字色标出改后提升' : markStyle === 'frame' ? '翠绿外框标出改后提升' : '纯净改后版'}`
              : '尚未编译'}
          </span>
          {isLatex && afterPages.length > 0 && (
            <select
              className="caption-inline-select"
              value={compileMode}
              onChange={(e) => onChangeCompileMode(e.target.value as 'preview' | 'accepted')}
              title="右侧 PDF 预览范围"
            >
              <option value="preview">全部建议</option>
              <option value="accepted">仅已采纳</option>
            </select>
          )}
        </div>
      </div>

      {/* UNIFIED SINGLE-SCROLL PAGE-BY-PAGE BOOK SPREAD: Row N ALWAYS aligns Left Page N & Right Page N 100% symmetrically! */}
      <div className="dual-unified-scroll" ref={unifiedScrollRef}>
        {pagesToShow.map((pg) => (
          <div key={`spread-row-${pg}`} data-spread-page={pg} className="dual-page-row">
            <div className="dual-page-cell">
              {renderPdfSheet(beforePages.find((x) => x.page === pg), pg, 'before')}
            </div>
            <div className="dual-page-cell dual-page-cell-right">
              {renderPdfSheet(afterPages.find((x) => x.page === pg), pg, 'after')}
            </div>
          </div>
        ))}
      </div>

      {/* CONTEXT-AWARE INTERACTIVE HOVER CARD */}
      {hoveredProposal && hoverPos && (() => {
        const meta = classifyProposal(hoveredProposal);
        const outcome = getRightSideOutcome(hoveredProposal);
        const idx = proposalIndexMap.get(hoveredProposal.id) ?? 0;
        const sem = semanticAuditByPid[hoveredProposal.id];
        const firstEx = hoveredProposal.exemplar_ids.map((id) => exemplars[id]).find(Boolean);
        const isCopied = copiedPid === hoveredProposal.id;
        const guardAlerts = hoveredProposal.guard_checks.filter(
          (c) => c.status === 'BLOCK' || c.status === 'WARN',
        );
        const isRightSide = hoverSide === 'after';
        const hoverSnippets = extractProposalSnippets(hoveredProposal, nodeMap);
        const hasRealTextDiff =
          hoveredProposal.kind !== 'keep' &&
          hoveredProposal.kind !== 'scientific_gap' &&
          Boolean(hoverSnippets.revised) &&
          hoverSnippets.revised !== hoverSnippets.original;

        return (
          <div
            className={`hover-card ${isRightSide ? `hover-outcome-${outcome.tone}` : `hover-tone-${meta.tone}`}`}
            style={{ left: hoverPos.x, top: hoverPos.y }}
            onMouseEnter={keepHover}
            onMouseLeave={scheduleCloseHover}
          >
            <div className="hover-card-top">
              {isRightSide ? (
                <span className={`dim-tag outcome-text-${outcome.tone}`}>
                  <i className={`mini-dot dot-outcome-${outcome.tone}`} />
                  {String(idx).padStart(2, '0')} · {outcome.heading}
                </span>
              ) : (
                <span className={`dim-tag dim-tone-${meta.tone}`}>
                  <i className={`mini-dot dot-tone-${meta.tone}`} />
                  {String(idx).padStart(2, '0')} · {meta.label}
                </span>
              )}
              <span className="hover-card-side">
                {isRightSide ? '改后版本' : '原稿诊断'}
              </span>
              {hoveredProposal.guard_status === 'BLOCK' && (
                <span className="hover-guard-flag is-block">红线需核实</span>
              )}
              {hoveredProposal.guard_status === 'PASS' && (
                <span className="hover-guard-flag is-pass">科学等价</span>
              )}
            </div>

            <div className="hover-card-title">
              {hoveredProposal.title || hoveredProposal.category}
            </div>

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

              {isRightSide ? (
                <>
                  <div className="hover-outcome-box">
                    <div className="hover-kicker" style={{ color: '#047857' }}>
                      改了什么 · 增加了怎样的科学趣味与清晰度
                    </div>
                    {hoveredProposal.what_changed_summary && (
                      <div className="hover-prose" style={{ fontWeight: 500, color: 'var(--ink)' }}>
                        <MathText text={hoveredProposal.what_changed_summary} renderMath={true} />
                      </div>
                    )}
                    {hoveredProposal.scientific_charm_hook && (
                      <div className="hover-subnote" style={{ color: '#065f46' }}>
                        <span>趣味与记忆钩子：</span>
                        <MathText text={hoveredProposal.scientific_charm_hook} renderMath={true} />
                      </div>
                    )}
                    <div className="hover-prose" style={{ marginTop: 3 }}>
                      <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
                    </div>
                    {hoveredProposal.reader_takeaway_after && (
                      <div className="hover-takeaway">
                        <span>改后读者感受：</span>
                        <MathText text={hoveredProposal.reader_takeaway_after} renderMath={true} />
                      </div>
                    )}
                  </div>

                  <div className="hover-block">
                    <div className="hover-kicker">对应解决的原稿问题（{meta.label}）</div>
                    <div className="hover-prose">
                      <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
                    </div>
                  </div>
                </>
              ) : (
                <>
                  <div className="hover-block">
                    <div className="hover-kicker">原稿问题所在（{meta.label}）</div>
                    <div className="hover-prose">
                      <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
                    </div>
                    {hoveredProposal.reader_misconception && (
                      <div className="hover-subnote">
                        <span>审稿人/读者痛点：</span>
                        <MathText text={hoveredProposal.reader_misconception} renderMath={true} />
                      </div>
                    )}
                  </div>

                  <div className="hover-outcome-box">
                    <div className="hover-kicker" style={{ color: '#047857' }}>
                      右侧改了什么 · 趣味与清晰度提升
                    </div>
                    {hoveredProposal.what_changed_summary && (
                      <div className="hover-prose" style={{ fontWeight: 500, color: 'var(--ink)' }}>
                        <MathText text={hoveredProposal.what_changed_summary} renderMath={true} />
                      </div>
                    )}
                    {hoveredProposal.scientific_charm_hook && (
                      <div className="hover-subnote" style={{ color: '#065f46' }}>
                        <span>科学趣味钩子：</span>
                        <MathText text={hoveredProposal.scientific_charm_hook} renderMath={true} />
                      </div>
                    )}
                    <div className="hover-prose" style={{ marginTop: 2 }}>
                      <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
                    </div>
                    {hoveredProposal.reader_takeaway_after && (
                      <div className="hover-takeaway">
                        <span>改后效果：</span>
                        <MathText text={hoveredProposal.reader_takeaway_after} renderMath={true} />
                      </div>
                    )}
                  </div>
                </>
              )}

              {firstEx && (
                <div className="hover-ref-note">
                  <b>顶会原论文借鉴 · {firstEx.id}</b>（{firstEx.venue}）：
                  {firstEx.transferable_move.slice(0, 115)}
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
                          <b>科学红线 · {desc.title}：</b>
                          {desc.explain}
                        </div>
                      );
                    })
                  ) : (
                    <div>
                      <b>不可动条件：</b>
                      {hoveredProposal.guard_conditions.slice(0, 2).join('；')}
                    </div>
                  )}
                </div>
              )}

              {sem && sem.verdict !== 'EQUIVALENT' && (
                <div className="hover-subnote" style={{ marginTop: 2 }}>
                  <span>独立语义复核（{sem.verdict}）：</span>
                  {sem.explanation.slice(0, 120)}
                </div>
              )}
            </div>

            <div className="hover-card-actions">
              <button
                type="button"
                className={`btn btn-ink btn-sm ${isCopied ? 'is-copied' : ''}`}
                onClick={(e) => handleCopyClick(hoveredProposal, e)}
                title="复制给 Agent 在当前已改稿基础上继续精修这一处"
              >
                {isCopied ? <Check size={12} /> : <Copy size={12} />}
                <span>{isCopied ? '已复制精修指令' : '基于已改稿继续精修'}</span>
              </button>
              {onToggleRefineSelect && (
                <button
                  type="button"
                  className={`btn btn-sm ${selectedRefineIds?.has(hoveredProposal.id) ? 'btn-ok' : ''}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onToggleRefineSelect(hoveredProposal.id);
                  }}
                  title="勾选多处不满意的地方，在顶部一键合并复制给 Agent 联合精修"
                >
                  {selectedRefineIds?.has(hoveredProposal.id) ? <Check size={12} /> : '+'}
                  <span>{selectedRefineIds?.has(hoveredProposal.id) ? '已选待精修' : '加入多选'}</span>
                </button>
              )}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  onSelectProposal(hoveredProposal.id, true);
                  setHoveredPid(null);
                  setHoverPos(null);
                }}
              >
                完整对比
              </button>
            </div>
          </div>
        );
      })()}
    </div>
  );
};
