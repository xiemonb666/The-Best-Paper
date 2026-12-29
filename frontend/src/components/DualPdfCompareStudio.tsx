import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileUp,
  ListChecks,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { describeGuardCheck } from './GuardGlossary';
import { MathText } from './MathText';
import type { ExemplarRecord, PdfPageRender, Proposal } from '../types';

export type BoxLevel = 'red' | 'blue' | 'green' | 'amber' | 'muted';

export function mergeLineRects(rects: number[][]): number[][] {
  if (rects.length <= 1) return rects;
  const sorted = [...rects].sort((a, b) => a[1] - b[1] || a[0] - b[0]);
  const merged: number[][] = [];
  for (const r of sorted) {
    const prev = merged[merged.length - 1];
    if (prev) {
      const yOverlap = Math.min(prev[3], r[3]) - Math.max(prev[1], r[1]);
      const minH = Math.max(0.001, Math.min(prev[3] - prev[1], r[3] - r[1]));
      if (yOverlap / minH >= 0.45 && r[0] <= prev[2] + 0.04) {
        prev[0] = Math.min(prev[0], r[0]);
        prev[1] = Math.min(prev[1], r[1]);
        prev[2] = Math.max(prev[2], r[2]);
        prev[3] = Math.max(prev[3], r[3]);
        continue;
      }
    }
    merged.push([...r]);
  }
  return merged;
}

export function getProposalBoxLevel(p: Proposal): { level: BoxLevel; label: string } {
  if (p.status === 'reject') return { level: 'muted', label: '已保留原文' };
  if (p.status === 'accept' || p.status === 'custom') return { level: 'green', label: '已采纳优化' };
  if (p.kind === 'keep') return { level: 'green', label: '原文已佳' };
  if (p.kind === 'scientific_gap') return { level: 'amber', label: '科学缺口' };
  if (p.severity === 'high' || p.guard_status === 'BLOCK') return { level: 'red', label: '核心问题' };
  return { level: 'blue', label: '表达优化' };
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
  levelLabel: string;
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

  const leftScrollRef = useRef<HTMLDivElement>(null);
  const rightScrollRef = useRef<HTMLDivElement>(null);
  const syncingScroll = useRef<boolean>(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const hoverTimer = useRef<number | null>(null);

  const totalPages = Math.max(beforePages.length, afterPages.length, 1);
  const clampedPage = Math.max(1, Math.min(totalPages, pageNum));

  // Build bilateral page -> box maps
  const { beforeByPage, afterByPage, pageSummary } = useMemo(() => {
    const bMap = new Map<number, PageBoxItem[]>();
    const aMap = new Map<number, PageBoxItem[]>();
    const summary = new Map<number, { red: number; blue: number; green: number; amber: number }>();

    for (const p of proposals) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      const { level, label } = getProposalBoxLevel(p);

      // Left (Original PDF) rects
      const srcAnc = p.source_anchors.find((a) => a.pdf_page && a.pdf_rects && a.pdf_rects.length > 0);
      if (srcAnc && srcAnc.pdf_page) {
        const list = bMap.get(srcAnc.pdf_page) ?? [];
        list.push({ proposal: p, index: idx, rects: mergeLineRects(srcAnc.pdf_rects), level, levelLabel: label });
        bMap.set(srcAnc.pdf_page, list);
        const s = summary.get(srcAnc.pdf_page) ?? { red: 0, blue: 0, green: 0, amber: 0 };
        if (level === 'red') s.red++;
        else if (level === 'blue') s.blue++;
        else if (level === 'green') s.green++;
        else if (level === 'amber') s.amber++;
        summary.set(srcAnc.pdf_page, s);
      }

      // Right (Revised PDF) rects
      if (p.after_pdf_page && p.after_pdf_rects && p.after_pdf_rects.length > 0) {
        const list = aMap.get(p.after_pdf_page) ?? [];
        list.push({ proposal: p, index: idx, rects: mergeLineRects(p.after_pdf_rects), level, levelLabel: label });
        aMap.set(p.after_pdf_page, list);
      }
    }
    return { beforeByPage: bMap, afterByPage: aMap, pageSummary: summary };
  }, [proposals, proposalIndexMap]);

  const issuePages = useMemo(
    () => Array.from(pageSummary.keys()).sort((a, b) => a - b),
    [pageSummary],
  );

  // Auto-clear floating hover popover on page flip or mode switch so it never sticks
  useEffect(() => {
    setHoveredPid(null);
    setHoverPos(null);
  }, [clampedPage, readMode]);

  // Flip / scroll to the active proposal's PDF page automatically when selected from drawer/list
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

  // Keyboard arrow keys for effortless book page flipping!
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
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

  // Synchronized smooth scrolling between Left Original PDF and Right Revised PDF in Continuous Scroll mode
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
    const cardW = 400;
    const cardMaxH = Math.min(window.innerHeight * 0.66, 440);
    const placeRight = rect.right + 16 + cardW < window.innerWidth;
    const x = placeRight ? rect.right + 14 : Math.max(16, rect.left - cardW - 14);
    const y = Math.min(window.innerHeight - cardMaxH - 18, Math.max(58, rect.top - 24));
    setHoveredPid(pid);
    setHoverSide(side);
    setHoverPos({ x, y });
  }

  function scheduleCloseHover() {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    hoverTimer.current = window.setTimeout(() => {
      setHoveredPid(null);
      setHoverPos(null);
    }, 180);
  }

  function keepHover() {
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
  }

  const hoveredProposal = useMemo(
    () => (hoveredPid ? proposals.find((p) => p.id === hoveredPid) ?? null : null),
    [hoveredPid, proposals],
  );

  function renderPdfSheet(pg: PdfPageRender | undefined, pageNumber: number, side: 'before' | 'after') {
    const items = (side === 'before' ? beforeByPage.get(pageNumber) : afterByPage.get(pageNumber)) ?? [];
    if (!pg) {
      return (
        <div key={`${side}-empty-${pageNumber}`} className="dual-pdf-empty-page">
          {side === 'after' ? (
            <div className="dual-pdf-compile-cta">
              <Sparkles size={26} style={{ color: 'var(--accent)' }} />
              <h3>右侧 1:1 优化版交付 PDF 尚未编译</h3>
              <p>
                {hasCompiler
                  ? '已检测到本机 LaTeX 编译引擎（Tectonic），点击下方按钮即可在几秒内实时编译出 1:1 真实交付版新版 PDF，并在原位置自动圈出全部改写对照！'
                  : '当前环境未检测到本机 LaTeX 编译器（Tectonic / pdflatex / latexmk）。您可在左侧原版 PDF 上直接悬浮查看全部红/蓝/绿圈注与修改思路，或切换至「三栏精读对照」查看改写前后对比。'}
              </p>
              {isLatex && hasCompiler && (
                <button
                  className="btn btn-primary"
                  disabled={compilingPdf}
                  onClick={() => onCompilePdf(compileMode)}
                >
                  <RefreshCw size={14} className={compilingPdf ? 'spin-icon' : ''} />
                  {compilingPdf ? '正在实时编译 1:1 新版 PDF...' : '立即 1:1 编译右侧优化版 PDF'}
                </button>
              )}
            </div>
          ) : (
            <div className="dual-pdf-compile-cta">
              <FileUp size={24} style={{ color: 'var(--ink-muted)' }} />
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
            alt={`${side === 'before' ? '原版' : '优化版'}论文第 ${pg.page} 页`}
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
                    {item.rects.map((r, ri) => (
                      <button
                        key={`${side}-${p.id}-${ri}`}
                        type="button"
                        className={`lvl-box lvl-${item.level} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                        style={{
                          left: `${Math.max(0, r[0] * 100)}%`,
                          top: `${Math.max(0, r[1] * 100)}%`,
                          width: `${Math.max(0.8, (r[2] - r[0]) * 100)}%`,
                          height: `${Math.max(0.8, (r[3] - r[1]) * 100)}%`,
                        }}
                        onMouseEnter={(e) => openHover(p.id, side, e)}
                        onMouseLeave={scheduleCloseHover}
                        onClick={() => onSelectProposal(p.id, true)}
                        aria-label={`#${item.index} ${item.levelLabel}: ${p.title}`}
                      >
                        {ri === 0 && (
                          <span className={`lvl-pin lvl-${item.level}`}>
                            #{String(item.index).padStart(2, '0')}
                            {side === 'after' && p.kind !== 'keep' && p.kind !== 'scientific_gap' ? ' 新' : ''}
                          </span>
                        )}
                      </button>
                    ))}
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>
        <div className="dual-pdf-page-foot">
          {side === 'before' ? '原版交付 PDF' : `优化新版 PDF (${compileMode === 'preview' ? '含全部建议' : '仅已采纳'})`} · 第 {pg.page} / {side === 'before' ? beforePages.length : afterPages.length} 页
          {items.length > 0 ? ` · 本页 ${items.length} 处圈注` : ''}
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
      {/* Top Book/Compare Control Bar */}
      <div className="dual-toolbar">
        {/* Reading Mode Switch */}
        <div className="mode-switch">
          <button className={`mode-btn ${readMode === 'flip' ? 'active' : ''}`} onClick={() => setReadMode('flip')}>
            <BookOpen size={13} /> 翻页对照
          </button>
          <button className={`mode-btn ${readMode === 'scroll' ? 'active' : ''}`} onClick={() => setReadMode('scroll')}>
            <ScrollText size={13} /> 整篇连读
          </button>
        </div>

        {/* Page Flip Controls */}
        <div className="dual-toolbar-group">
          <button
            className="icon-btn"
            disabled={clampedPage <= 1}
            onClick={() => setPageNum((p) => Math.max(1, p - 1))}
            title="上一页 (←)"
          >
            <ChevronLeft size={15} />
          </button>
          <select
            className="page-jump-select"
            value={clampedPage}
            onChange={(e) => {
              const target = Number(e.target.value);
              setPageNum(target);
              if (readMode === 'scroll') {
                const lEl = leftScrollRef.current?.querySelector(`[data-pdf-page="${target}"]`) as HTMLElement | null;
                const rEl = rightScrollRef.current?.querySelector(`[data-pdf-page="${target}"]`) as HTMLElement | null;
                if (lEl) lEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
                if (rEl) rEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
              }
            }}
          >
            {Array.from({ length: totalPages }, (_, i) => i + 1).map((pg) => {
              const cnt = beforeByPage.get(pg)?.length ?? 0;
              return (
                <option key={pg} value={pg}>
                  第 {pg} / {totalPages} 页{cnt > 0 ? ` (${cnt} 处圈注)` : ''}
                </option>
              );
            })}
          </select>
          <button
            className="icon-btn"
            disabled={clampedPage >= totalPages}
            onClick={() => setPageNum((p) => Math.min(totalPages, p + 1))}
            title="下一页 (→)"
          >
            <ChevronRight size={15} />
          </button>
        </div>

        <span className="toolbar-divider" />

        {/* Zoom */}
        <div className="dual-toolbar-group">
          <button className="icon-btn" onClick={() => setZoom((z) => Math.max(70, z - 10))} title="缩小">
            <ZoomOut size={14} />
          </button>
          <span className="zoom-readout">{zoom}%</span>
          <button className="icon-btn" onClick={() => setZoom((z) => Math.min(150, z + 10))} title="放大">
            <ZoomIn size={14} />
          </button>
        </div>

        <span className="toolbar-divider" />

        {/* Color Level Legend */}
        <div className="level-legend">
          <span className="legend-item"><i className="legend-swatch sw-red" />红框·核心问题</span>
          <span className="legend-item"><i className="legend-swatch sw-blue" />蓝框·表达优化</span>
          <span className="legend-item"><i className="legend-swatch sw-green" />绿框·已采纳/佳段</span>
          <span className="legend-item"><i className="legend-swatch sw-amber" />橙框·科学缺口</span>
        </div>

        <div className="spacer" />

        {/* Compile / Refresh Right 1:1 Revised PDF */}
        {isLatex && (
          <div className="dual-toolbar-group">
            <select
              className="page-jump-select"
              value={compileMode}
              onChange={(e) => onChangeCompileMode(e.target.value as 'preview' | 'accepted')}
              title="选择右侧 1:1 PDF 包含的修改范围"
            >
              <option value="preview">右侧预览：全部建议</option>
              <option value="accepted">右侧预览：仅已采纳</option>
            </select>
            <button
              className="btn btn-sm btn-primary"
              disabled={compilingPdf || !hasCompiler}
              onClick={() => onCompilePdf(compileMode)}
              title={hasCompiler ? '使用本机 LaTeX 引擎 1:1 编译右侧新版 PDF 并定位所有红/蓝/绿框' : '未检测到本地 TeX 编译器'}
            >
              <RefreshCw size={13} className={compilingPdf ? 'spin-icon' : ''} />
              {compilingPdf ? '编译中...' : afterPages.length > 0 ? '刷新右侧 1:1 PDF' : '编译右侧 1:1 PDF'}
            </button>
          </div>
        )}

        <button className={`btn btn-sm ${showBoxes ? 'btn-soft-active' : ''}`} onClick={() => setShowBoxes((v) => !v)}>
          <Eye size={13} /> {showBoxes ? '圈注: 开' : '圈注: 关'}
        </button>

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
        <button className="btn btn-sm" disabled={attachingPdf} onClick={() => fileInputRef.current?.click()} title="更换原版 PDF">
          <FileUp size={13} />
        </button>

        <button className={`btn btn-sm ${drawerOpen ? 'btn-soft-active' : ''}`} onClick={onToggleDrawer}>
          {drawerOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
          <ListChecks size={13} /> 修改思路与精读
        </button>
      </div>

      {/* Issue-Page Quick Jump Strip */}
      {issuePages.length > 0 && (
        <div className="pdf-issue-strip">
          <span className="pdf-issue-strip-label">问题分布页：</span>
          {issuePages.map((pg) => {
            const s = pageSummary.get(pg)!;
            return (
              <button
                key={pg}
                className={`page-dot-btn ${clampedPage === pg ? 'active' : ''}`}
                onClick={() => {
                  setPageNum(pg);
                  if (readMode === 'scroll') {
                    const lEl = leftScrollRef.current?.querySelector(`[data-pdf-page="${pg}"]`) as HTMLElement | null;
                    const rEl = rightScrollRef.current?.querySelector(`[data-pdf-page="${pg}"]`) as HTMLElement | null;
                    if (lEl) lEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    if (rEl) rEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
                  }
                }}
              >
                <span>P.{pg}</span>
                {s.red > 0 && <span className="dot-badge db-red">{s.red}</span>}
                {s.blue > 0 && <span className="dot-badge db-blue">{s.blue}</span>}
                {s.green > 0 && <span className="dot-badge db-green">{s.green}</span>}
                {s.amber > 0 && <span className="dot-badge db-amber">{s.amber}</span>}
              </button>
            );
          })}
          <span className="pdf-hover-tip">
            悬浮任意红/蓝/绿框立即查看问题所在与完整修改思路 · 点击框打开右侧审阅操作
          </span>
        </div>
      )}

      {/* TRUE 1:1 SIDE-BY-SIDE DUAL PDF SPREAD */}
      <div className="dual-spread-grid">
        {/* LEFT HALF: FULL 1:1 ORIGINAL PDF */}
        <section className="dual-half-col">
          <div className="dual-half-header">
            <span className="dual-half-badge badge-orig">原版 PDF</span>
            <span className="dual-half-meta">{beforePages.length} 页 · 原稿不可变锁定</span>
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

        {/* RIGHT HALF: FULL 1:1 REVISED PDF */}
        <section className="dual-half-col dual-half-right">
          <div className="dual-half-header">
            <span className="dual-half-badge badge-rev">优化新版 PDF</span>
            <span className="dual-half-meta">
              {afterPages.length > 0
                ? `${afterPages.length} 页 · 1:1 实时排版（同步原位圈注）`
                : '点击上方「编译右侧 1:1 PDF」生成新版对照'}
            </span>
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

      {/* FLOATING RICH HOVER CARD (shows full Problem + Modification Rationale + Guard + Exemplar on hover!) */}
      {hoveredProposal && hoverPos && (() => {
        const { level, label } = getProposalBoxLevel(hoveredProposal);
        const sem = semanticAuditByPid[hoveredProposal.id];
        return (
          <div
            className={`pdf-hover-popover popover-lvl-${level}`}
            style={{ left: hoverPos.x, top: hoverPos.y }}
            onMouseEnter={keepHover}
            onMouseLeave={scheduleCloseHover}
          >
            <div className="popover-header">
              <span className={`lvl-pin-inline lvl-${level}`}>
                #{String(proposalIndexMap.get(hoveredProposal.id)).padStart(2, '0')} · {label}
              </span>
              <span className="popover-cat">{hoverSide === 'before' ? '原版位置' : '新版对应位置'}</span>
              <span className={`pill-mini guard-pill-${hoveredProposal.guard_status}`}>
                {hoveredProposal.guard_status === 'BLOCK' ? (
                  <ShieldAlert size={11} />
                ) : hoveredProposal.guard_status === 'PASS' ? (
                  <CheckCircle2 size={11} />
                ) : (
                  <ShieldCheck size={11} />
                )}
                {hoveredProposal.guard_status === 'PASS'
                  ? '科学等价'
                  : hoveredProposal.guard_status === 'WARN'
                    ? '需核对'
                    : hoveredProposal.guard_status === 'BLOCK'
                      ? '科学拦截'
                      : '待核验'}
              </span>
            </div>

            <div className="popover-title">{hoveredProposal.title || hoveredProposal.category}</div>

            <div className="popover-section">
              <div className="popover-label">问题所在（为什么读者会卡住）</div>
              <div className="popover-text">
                <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
              </div>
            </div>

            {hoveredProposal.reader_misconception && (
              <div className="popover-section">
                <div className="popover-label">读者容易产生的误解</div>
                <div className="popover-text">
                  <MathText text={hoveredProposal.reader_misconception} renderMath={true} />
                </div>
              </div>
            )}

            <div className="popover-section">
              <div className="popover-label">完整修改思路与原因</div>
              <div className="popover-text">
                <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
              </div>
            </div>

            {hoveredProposal.reader_takeaway_after && (
              <div className="popover-section">
                <div className="popover-label">改后读者收获</div>
                <div className="popover-text" style={{ color: 'var(--ok)' }}>
                  <MathText text={hoveredProposal.reader_takeaway_after} renderMath={true} />
                </div>
              </div>
            )}

            {hoveredProposal.guard_checks.length > 0 && (
              <div className="popover-guard">
                {hoveredProposal.guard_checks.slice(0, 2).map((c, ci) => {
                  const desc = describeGuardCheck(c.code, c.message, c.details);
                  return (
                    <div key={ci} className="popover-guard-row">
                      <b>[{c.status === 'BLOCK' ? '拦截' : '提示'}] {desc.title}</b>：{desc.explain}
                    </div>
                  );
                })}
              </div>
            )}

            {sem && (
              <div className="popover-audit">
                <Sparkles size={12} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>
                  独立语义复核 <b>{sem.verdict}</b>：{sem.explanation.slice(0, 100)}
                </span>
              </div>
            )}

            {hoveredProposal.exemplar_ids[0] && exemplars[hoveredProposal.exemplar_ids[0]] && (
              <div className="popover-exemplar">
                <AlertTriangle size={12} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>
                  参考顶会原论文 <b>{exemplars[hoveredProposal.exemplar_ids[0]].id}</b>（
                  {exemplars[hoveredProposal.exemplar_ids[0]].venue}）：
                  {exemplars[hoveredProposal.exemplar_ids[0]].transferable_move.slice(0, 88)}…
                </span>
              </div>
            )}

            <div className="popover-footer">点击此框即可在右侧抽屉采纳、手改、签核或查看完整修改思路</div>
          </div>
        );
      })()}
    </div>
  );
};
