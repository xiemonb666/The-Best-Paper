import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Eye,
  EyeOff,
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
import {
  buildOuterPassageFrames,
  classifyProposal,
  type FrameTone,
  type IssueMeta,
} from '../utils/issueTaxonomy';
import type { ExemplarRecord, PdfPageRender, Proposal } from '../types';

export type BoxLevel = FrameTone;

/** Backward-compatible export for any caller expecting `mergeLineRects` — now returns sleek outer frames. */
export const mergeLineRects = buildOuterPassageFrames;

export function getProposalBoxLevel(p: Proposal): { level: BoxLevel; label: string; meta: IssueMeta } {
  const meta = classifyProposal(p);
  return { level: meta.tone, label: meta.shortLabel, meta };
}

interface DualPdfCompareStudioProps {
  beforePages: PdfPageRender[];
  afterPages: PdfPageRender[];
  proposals: Proposal[];
  activeProposalId: string | null;
  proposalIndexMap: Map<string, number>;
  exemplars: Record<string, ExemplarRecord>;
  semanticAuditByPid: Record<string, { verdict: string; explanation: string; missing_condition: string }>;
  drawerOpen: boolean;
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
  rects: number[][];
  level: BoxLevel;
  meta: IssueMeta;
}

export const DualPdfCompareStudio: React.FC<DualPdfCompareStudioProps> = ({
  beforePages,
  afterPages,
  proposals,
  activeProposalId,
  proposalIndexMap,
  exemplars,
  semanticAuditByPid,
  drawerOpen,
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
  const [showBoxes, setShowBoxes] = useState<boolean>(true);
  const [hoveredPid, setHoveredPid] = useState<string | null>(null);
  const [hoverSide, setHoverSide] = useState<'before' | 'after'>('before');
  const [hoverPos, setHoverPos] = useState<{ x: number; y: number } | null>(null);
  const [copiedPid, setCopiedPid] = useState<string | null>(null);

  const leftScrollRef = useRef<HTMLDivElement>(null);
  const rightScrollRef = useRef<HTMLDivElement>(null);
  const syncingScroll = useRef<boolean>(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const hoverTimer = useRef<number | null>(null);

  const totalPages = Math.max(beforePages.length, afterPages.length, 1);
  const clampedPage = Math.max(1, Math.min(totalPages, pageNum));

  // Build bilateral page -> sleek OUTER frame maps
  const { beforeByPage, afterByPage, pageSummary } = useMemo(() => {
    const bMap = new Map<number, PageBoxItem[]>();
    const aMap = new Map<number, PageBoxItem[]>();
    const summary = new Map<number, { tones: Set<FrameTone>; count: number }>();

    for (const p of proposals) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      const meta = classifyProposal(p);
      const level = meta.tone;

      const srcAnc = p.source_anchors.find((a) => a.pdf_page && a.pdf_rects && a.pdf_rects.length > 0);
      if (srcAnc && srcAnc.pdf_page) {
        const list = bMap.get(srcAnc.pdf_page) ?? [];
        list.push({
          proposal: p,
          index: idx,
          rects: buildOuterPassageFrames(srcAnc.pdf_rects),
          level,
          meta,
        });
        bMap.set(srcAnc.pdf_page, list);
        const s = summary.get(srcAnc.pdf_page) ?? { tones: new Set<FrameTone>(), count: 0 };
        s.tones.add(level);
        s.count += 1;
        summary.set(srcAnc.pdf_page, s);
      }

      if (p.after_pdf_page && p.after_pdf_rects && p.after_pdf_rects.length > 0) {
        const list = aMap.get(p.after_pdf_page) ?? [];
        list.push({
          proposal: p,
          index: idx,
          rects: buildOuterPassageFrames(p.after_pdf_rects),
          level,
          meta,
        });
        aMap.set(p.after_pdf_page, list);
      }
    }
    return { beforeByPage: bMap, afterByPage: aMap, pageSummary: summary };
  }, [proposals, proposalIndexMap]);

  const issuePages = useMemo(
    () => Array.from(pageSummary.keys()).sort((a, b) => a - b),
    [pageSummary],
  );

  // Close hover card cleanly on page flip, mode switch, or Esc
  useEffect(() => {
    setHoveredPid(null);
    setHoverPos(null);
  }, [clampedPage, readMode]);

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

  // Flip / scroll to active proposal's page when picked from drawer
  useEffect(() => {
    if (!activeProposalId) return;
    const prop = proposals.find((p) => p.id === activeProposalId);
    if (!prop) return;
    const pg = prop.source_anchors.find((a) => a.pdf_page)?.pdf_page ?? prop.after_pdf_page ?? null;
    if (!pg) return;
    setPageNum(pg);
    if (readMode === 'scroll') {
      requestAnimationFrame(() => {
        const lEl = leftScrollRef.current?.querySelector(`[data-pdf-page="${pg}"]`) as HTMLElement | null;
        const rEl = rightScrollRef.current?.querySelector(`[data-pdf-page="${pg}"]`) as HTMLElement | null;
        if (lEl) lEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
        if (rEl) rEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }, [activeProposalId, proposals, readMode]);

  function syncScroll(from: 'left' | 'right') {
    if (syncingScroll.current) return;
    const src = from === 'left' ? leftScrollRef.current : rightScrollRef.current;
    const dst = from === 'left' ? rightScrollRef.current : leftScrollRef.current;
    if (!src || !dst) return;
    const maxSrc = Math.max(1, src.scrollHeight - src.clientHeight);
    const ratio = src.scrollTop / maxSrc;
    syncingScroll.current = true;
    dst.scrollTop = ratio * Math.max(0, dst.scrollHeight - dst.clientHeight);
    window.requestAnimationFrame(() => {
      syncingScroll.current = false;
    });
  }

  function openHover(pid: string, side: 'before' | 'after', evt: React.MouseEvent) {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    const rect = (evt.currentTarget as HTMLElement).getBoundingClientRect();
    const cardW = 412;
    const cardMaxH = Math.min(window.innerHeight * 0.72, 480);
    // Prefer opening toward the opposite half so the hovered passage remains unobstructed
    const preferRight = side === 'before' ? rect.right + 12 + cardW < window.innerWidth : rect.left - 12 - cardW < 16;
    const x = preferRight
      ? Math.min(window.innerWidth - cardW - 14, rect.right + 12)
      : Math.max(14, rect.left - cardW - 12);
    const y = Math.min(window.innerHeight - cardMaxH - 16, Math.max(54, rect.top - 10));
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
      const lEl = leftScrollRef.current?.querySelector(`[data-pdf-page="${target}"]`) as HTMLElement | null;
      const rEl = rightScrollRef.current?.querySelector(`[data-pdf-page="${target}"]`) as HTMLElement | null;
      if (lEl) lEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (rEl) rEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function renderPdfSheet(pg: PdfPageRender | undefined, pageNumber: number, side: 'before' | 'after') {
    const items = (side === 'before' ? beforeByPage.get(pageNumber) : afterByPage.get(pageNumber)) ?? [];
    if (!pg) {
      return (
        <div key={`${side}-empty-${pageNumber}`} className="dual-pdf-empty-page">
          {side === 'after' ? (
            <div className="dual-pdf-compile-cta">
              <h3>右侧 1:1 改后对照 PDF 尚未编译</h3>
              <p>
                {hasCompiler
                  ? '本机已就绪 LaTeX 编译引擎，点击下方即可在数秒内编译出右侧 1:1 对照版 PDF 并同步定位外框。'
                  : '未检测到本地 LaTeX 编译器。您可以直接在左侧原稿 PDF 上悬浮查看诊断并一键复制 Agent 改稿指令。'}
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
              <p>第 {pageNumber} 页暂无对应页面</p>
            </div>
          )}
        </div>
      );
    }

    return (
      <div
        key={`${side}-p-${pg.page}`}
        data-pdf-page={pg.page}
        className="dual-pdf-sheet-wrap"
        style={{ width: `${zoom}%`, maxWidth: zoom === 100 ? '100%' : undefined }}
      >
        <div
          className="dual-pdf-sheet"
          style={{ aspectRatio: pg.width && pg.height ? `${pg.width} / ${pg.height}` : undefined }}
        >
          <img
            src={pg.url}
            alt={`${side === 'before' ? '原稿' : '改后对照'}第 ${pg.page} 页`}
            className="pdf-page-img"
            loading="lazy"
            draggable={false}
          />
          {showBoxes && items.length > 0 && (
            <div className="pdf-boxes-layer">
              {items.map((item) => {
                const p = item.proposal;
                const isActive = p.id === activeProposalId;
                const isHovered = p.id === hoveredPid;
                return (
                  <React.Fragment key={`${side}-${p.id}`}>
                    {item.rects.map((r, ri) => {
                      const nearLeftEdge = r[0] < 0.055;
                      return (
                        <button
                          key={`${side}-${p.id}-${ri}`}
                          type="button"
                          className={`outer-frame frame-${item.level} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                          style={{
                            left: `${Math.max(0, r[0] * 100)}%`,
                            top: `${Math.max(0, r[1] * 100)}%`,
                            width: `${Math.max(1.2, (r[2] - r[0]) * 100)}%`,
                            height: `${Math.max(1.2, (r[3] - r[1]) * 100)}%`,
                          }}
                          onMouseEnter={(e) => openHover(p.id, side, e)}
                          onMouseLeave={scheduleCloseHover}
                          onClick={() => onSelectProposal(p.id, true)}
                          aria-label={`${String(item.index).padStart(2, '0')} ${item.meta.label}: ${p.title}`}
                        >
                          {ri === 0 && (
                            <span
                              className={`frame-tag frame-tag-${item.level} ${nearLeftEdge ? 'is-inside' : ''}`}
                            >
                              {String(item.index).padStart(2, '0')}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>
        <div className="dual-pdf-page-foot">
          第 {pg.page} 页{items.length > 0 ? ` · ${items.length} 处批注` : ''}
        </div>
      </div>
    );
  }

  const pagesToShow =
    readMode === 'flip'
      ? [clampedPage]
      : Array.from({ length: totalPages }, (_, i) => i + 1);

  return (
    <div className="dual-studio-root">
      {/* TWO CRISP ALIGNED STRIPS (Controls Row + Compact Page-Index & Legend Row) */}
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
          <button
            className={`quiet-btn ${showBoxes ? 'is-on' : ''}`}
            onClick={() => setShowBoxes((v) => !v)}
            title="显示或隐藏 PDF 外框标注"
          >
            {showBoxes ? <Eye size={13} /> : <EyeOff size={13} />}
            <span>{showBoxes ? '外框' : '已隐藏'}</span>
          </button>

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

      {issuePages.length > 0 && (
        <div className="reading-subbar">
          <div className="page-jump-dots" title="快速跳转到有批注的页码">
            {issuePages.map((pg) => {
              const info = pageSummary.get(pg)!;
              const leadTone: FrameTone = info.tones.has('red')
                ? 'red'
                : info.tones.has('violet')
                  ? 'violet'
                  : info.tones.has('amber')
                    ? 'amber'
                    : info.tones.has('blue')
                      ? 'blue'
                      : 'green';
              return (
                <button
                  key={pg}
                  type="button"
                  className={`pg-index-btn ${clampedPage === pg ? 'active' : ''}`}
                  onClick={() => jumpToPage(pg)}
                >
                  <i className={`mini-dot dot-tone-${leadTone}`} />
                  P{pg}
                </button>
              );
            })}
          </div>
          <div className="quiet-legend" title="外框色彩含义">
            <span><i className="mini-dot dot-tone-red" />好奇心 / 公式</span>
            <span><i className="mini-dot dot-tone-violet" />配图 / 视觉</span>
            <span><i className="mini-dot dot-tone-blue" />类比 / 表达</span>
            <span><i className="mini-dot dot-tone-amber" />科学缺口</span>
            <span><i className="mini-dot dot-tone-green" />原文已佳</span>
          </div>
        </div>
      )}

      {/* TRUE 1:1 FULL-PAPER SIDE-BY-SIDE SPREAD */}
      <div className="dual-spread-grid">
        <section className="dual-half-col">
          <div className="sheet-caption-bar">
            <span className="sheet-caption-title">原稿 PDF</span>
            <span className="sheet-caption-meta">
              {beforePages.length} 页 · 悬浮外框查看诊断并复制指令
            </span>
          </div>
          <div
            className="dual-half-scroll"
            ref={leftScrollRef}
            onScroll={() => readMode === 'scroll' && syncScroll('left')}
          >
            {pagesToShow.map((pg) =>
              renderPdfSheet(beforePages.find((x) => x.page === pg), pg, 'before'),
            )}
          </div>
        </section>

        <section className="dual-half-col dual-half-right">
          <div className="sheet-caption-bar">
            <span className="sheet-caption-title">改后对照 PDF</span>
            <span className="sheet-caption-meta">
              {afterPages.length > 0 ? `${afterPages.length} 页 · 1:1 实时排版对照` : '尚未编译'}
            </span>
            {isLatex && afterPages.length > 0 && (
              <select
                className="caption-inline-select"
                value={compileMode}
                onChange={(e) => onChangeCompileMode(e.target.value as 'preview' | 'accepted')}
                title="右侧 PDF 预览范围"
              >
                <option value="preview">显示全部建议</option>
                <option value="accepted">仅显示已采纳</option>
              </select>
            )}
          </div>
          <div
            className="dual-half-scroll"
            ref={rightScrollRef}
            onScroll={() => readMode === 'scroll' && syncScroll('right')}
          >
            {afterPages.length > 0
              ? pagesToShow.map((pg) =>
                  renderPdfSheet(afterPages.find((x) => x.page === pg), pg, 'after'),
                )
              : renderPdfSheet(undefined, clampedPage, 'after')}
          </div>
        </section>
      </div>

      {/* CLEAN INTERACTIVE HOVER POPOVER — Clear Taxonomy + Full Rationale + One-Click Copy Agent Prompt */}
      {hoveredProposal && hoverPos && (() => {
        const meta = classifyProposal(hoveredProposal);
        const idx = proposalIndexMap.get(hoveredProposal.id) ?? 0;
        const sem = semanticAuditByPid[hoveredProposal.id];
        const firstEx = hoveredProposal.exemplar_ids.map((id) => exemplars[id]).find(Boolean);
        const isCopied = copiedPid === hoveredProposal.id;
        const guardAlerts = hoveredProposal.guard_checks.filter(
          (c) => c.status === 'BLOCK' || c.status === 'WARN',
        );

        return (
          <div
            className={`hover-card hover-tone-${meta.tone}`}
            style={{ left: hoverPos.x, top: hoverPos.y }}
            onMouseEnter={keepHover}
            onMouseLeave={scheduleCloseHover}
          >
            <div className="hover-card-top">
              <span className={`dim-tag dim-tone-${meta.tone}`}>
                <i className={`mini-dot dot-tone-${meta.tone}`} />
                {String(idx).padStart(2, '0')} · {meta.label}
              </span>
              <span className="hover-card-side">
                {hoverSide === 'before' ? '原稿位置' : '改后对照'}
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
              <div className="hover-block">
                <div className="hover-kicker">问题所在</div>
                <div className="hover-prose">
                  <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
                </div>
                {hoveredProposal.reader_misconception && (
                  <div className="hover-subnote">
                    <span>读者误解：</span>
                    <MathText text={hoveredProposal.reader_misconception} renderMath={true} />
                  </div>
                )}
              </div>

              {hoveredProposal.scientific_charm_hook && (
                <div className="hover-charm-line">
                  <div className="hover-kicker">科学趣味与记忆点</div>
                  <div className="hover-prose">
                    <MathText text={hoveredProposal.scientific_charm_hook} renderMath={true} />
                  </div>
                </div>
              )}

              <div className="hover-block">
                <div className="hover-kicker">修改思路</div>
                <div className="hover-prose">
                  <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
                </div>
                {hoveredProposal.reader_takeaway_after && (
                  <div className="hover-takeaway">
                    <span>改后预期：</span>
                    <MathText text={hoveredProposal.reader_takeaway_after} renderMath={true} />
                  </div>
                )}
              </div>

              {firstEx && (
                <div className="hover-ref-note">
                  <b>顶会原论文借鉴 · {firstEx.id}</b>（{firstEx.venue}）：
                  {firstEx.transferable_move.slice(0, 110)}
                  {firstEx.transferable_move.length > 110 ? '…' : ''}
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
                <div className="hover-subnote" style={{ marginTop: 4 }}>
                  <span>独立复核（{sem.verdict}）：</span>
                  {sem.explanation.slice(0, 110)}
                </div>
              )}
            </div>

            <div className="hover-card-actions">
              <button
                type="button"
                className={`btn btn-ink btn-sm ${isCopied ? 'is-copied' : ''}`}
                onClick={(e) => handleCopyClick(hoveredProposal, e)}
              >
                {isCopied ? <Check size={12} /> : <Copy size={12} />}
                <span>{isCopied ? '已复制，可交给 Agent 执行' : '复制给 Agent 改稿指令'}</span>
              </button>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  onSelectProposal(hoveredProposal.id, true);
                  setHoveredPid(null);
                  setHoverPos(null);
                }}
              >
                查看完整对比
              </button>
            </div>
          </div>
        );
      })()}
    </div>
  );
};
