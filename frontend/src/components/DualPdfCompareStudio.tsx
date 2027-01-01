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
import { safeSnippetSlice } from '../utils/latexText';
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
  /** Unfiltered proposals keep the PDF state independent of annotation filters. */
  projectProposals?: Proposal[];
  activeProposalId: string | null;
  proposalIndexMap: Map<string, number>;
  nodeMap: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  semanticAuditByPid: Record<string, { verdict: string; explanation: string; missing_condition: string }>;
  perEditScoresByPid?: Record<string, PerEditScoreRecord>;
  renderedProposalIds?: string[];
  renderedCompileMode?: 'preview' | 'accepted' | null;
  revisedPdfStale?: boolean;
  beforeFileRole?: string;
  beforeSha256?: string | null;
  afterFileRole?: string;
  afterSha256?: string | null;
  onRollbackProposal?: (pid: string) => void;
  activeDimFilter?: CanonicalDimension | 'all';
  onChangeDimFilter?: (dim: CanonicalDimension | 'all') => void;
  jumpTargetPage?: { origPage: number; revPage: number; seq: number } | null;
  onVisiblePageChange?: (page: number, rightPage: number) => void;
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
  projectProposals = proposals,
  activeProposalId,
  proposalIndexMap,
  nodeMap,
  exemplars,
  semanticAuditByPid,
  perEditScoresByPid,
  renderedProposalIds,
  renderedCompileMode,
  revisedPdfStale,
  beforeFileRole,
  beforeSha256,
  afterFileRole,
  afterSha256,
  onRollbackProposal,
  activeDimFilter: externalDimFilter,
  onChangeDimFilter,
  jumpTargetPage,
  onVisiblePageChange,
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
  const [cleanContinuousRead, setCleanContinuousRead] = useState<boolean>(false);
  const prevReadRef = useRef<{ mode: 'flip' | 'scroll'; mark: MarkStyle }>({ mode: 'flip', mark: 'accent' });
  const [localDimFilter, setLocalDimFilter] = useState<CanonicalDimension | 'all'>('all');
  const [hoveredPid, setHoveredPid] = useState<string | null>(null);
  const [pinnedPid, setPinnedPid] = useState<string | null>(null);
  const [hoverSide, setHoverSide] = useState<'before' | 'after'>('before');
  const [hoverPos, setHoverPos] = useState<{ x: number; top?: number; bottom?: number } | null>(null);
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
  const hoverIntentTimer = useRef<number | null>(null);
  const suppressHoverUntil = useRef<number>(0);
  const proposalsRef = useRef<Proposal[]>(proposals);
  proposalsRef.current = proposals;
  const handledJumpSeqRef = useRef<number>(0);
  const [fitPageWidth, setFitPageWidth] = useState<number>(580);

  // Cleanup pending hover timers on unmount
  useEffect(() => {
    return () => {
      if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    };
  }, []);

  // Measure actual scroll container width so 100% -> 110% zoom ALWAYS expands cleanly!
  useEffect(() => {
    const el = unifiedScrollRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => {
      const w = el.clientWidth;
      if (w > 200) {
        setFitPageWidth(Math.max(420, Math.floor((w - 136) / 2)));
      }
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [drawerOpen]);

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

  const beforePageMap = useMemo(() => {
    const m = new Map<number, PdfPageRender>();
    for (const p of beforePages) m.set(p.page, p);
    return m;
  }, [beforePages]);

  const afterPageMap = useMemo(() => {
    const m = new Map<number, PdfPageRender>();
    for (const p of afterPages) m.set(p.page, p);
    return m;
  }, [afterPages]);

  const totalPages = allPageNumbers.length;
  const clampedPage = Math.max(1, Math.min(totalPages, pageNum));
  const rightClampedPage = Math.max(1, Math.min(totalPages, clampedPage + rightPageOffset));

  useEffect(() => {
    onVisiblePageChange?.(clampedPage, rightClampedPage);
  }, [clampedPage, rightClampedPage, onVisiblePageChange]);

  // An absent manifest is unknown. An empty manifest proves that no edits were rendered.
  const renderedIdSet = useMemo(
    () => renderedProposalIds == null ? null : new Set(renderedProposalIds),
    [renderedProposalIds],
  );
  const noEditsApplied = renderedIdSet?.size === 0 && renderedCompileMode !== null;
  const hasRevisedEdits = projectProposals.some(
    (p) => p.kind !== 'keep' && p.kind !== 'scientific_gap'
      && p.status !== 'reject' && p.status !== 'deferred' && p.preview_status !== 'excluded',
  );
  const afterPageLabel = renderedCompileMode === null
    ? (isEn ? 'Comparison Ref' : '对照参考')
    : noEditsApplied ? (isEn ? 'Not Applied' : '未应用') : (isEn ? 'Revised' : '改后');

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
      const beforeApprox = p.match_confidence === 'approximate';
      const afterApprox = (p.after_pdf_match_confidence ?? p.match_confidence) === 'approximate';

      // v10 fix: Render ALL source anchors across pages (not just source_anchors.find() first anchor!)
      const beforeRectsByPage = new Map<number, number[][]>();
      for (const anc of p.source_anchors) {
        if (anc.pdf_page_rects && Object.keys(anc.pdf_page_rects).length > 0) {
          for (const [pgKey, rects] of Object.entries(anc.pdf_page_rects)) {
            const pgNum = Number(pgKey);
            if (pgNum > 0 && Array.isArray(rects) && rects.length > 0) {
              const bucket = beforeRectsByPage.get(pgNum) ?? [];
              bucket.push(...rects);
              beforeRectsByPage.set(pgNum, bucket);
            }
          }
        } else if (anc.pdf_page && anc.pdf_rects && anc.pdf_rects.length > 0) {
          const bucket = beforeRectsByPage.get(anc.pdf_page) ?? [];
          bucket.push(...anc.pdf_rects);
          beforeRectsByPage.set(anc.pdf_page, bucket);
        }
      }
      for (const [pgNum, rects] of beforeRectsByPage.entries()) {
        const list = rawBefore.get(pgNum) ?? [];
        list.push({
          proposal: p,
          index: idx,
          lineRects: buildTightLineRects(rects),
          outerRects: buildOuterPassageFrames(rects),
          meta,
          outcome,
          isApprox: beforeApprox,
        });
        rawBefore.set(pgNum, list);
      }

      // v10 fix: Render ALL after_pdf_page_rects pages (not only min page!) with after_pdf_match_confidence!
      if (p.after_pdf_page_rects && Object.keys(p.after_pdf_page_rects).length > 0) {
        for (const [pgKey, rects] of Object.entries(p.after_pdf_page_rects)) {
          const pgNum = Number(pgKey);
          if (pgNum > 0 && Array.isArray(rects) && rects.length > 0) {
            const list = rawAfter.get(pgNum) ?? [];
            list.push({
              proposal: p,
              index: idx,
              lineRects: buildTightLineRects(rects),
              outerRects: buildOuterPassageFrames(rects),
              meta,
              outcome,
              isApprox: afterApprox,
            });
            rawAfter.set(pgNum, list);
          }
        }
      } else if (p.after_pdf_page && p.after_pdf_rects && p.after_pdf_rects.length > 0) {
        const list = rawAfter.get(p.after_pdf_page) ?? [];
        list.push({
          proposal: p,
          index: idx,
          lineRects: buildTightLineRects(p.after_pdf_rects),
          outerRects: buildOuterPassageFrames(p.after_pdf_rects),
          meta,
          outcome,
          isApprox: afterApprox,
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
          if (pg) setPageNum((cur) => (cur === pg ? cur : pg));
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
      if (e.altKey || e.ctrlKey || e.metaKey) return;
      if (document.querySelector('.modal-backdrop')) return;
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

  // Cross-page aware auto-align ONLY when activeProposalId or readMode changes (NEVER reset rightPageOffset on Accept/Reject!)
  useEffect(() => {
    if (!activeProposalId) return;
    const prop = proposalsRef.current.find((p) => p.id === activeProposalId);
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
  }, [activeProposalId, readMode]);

  // Explicit provenance/page jump (runs AFTER activeProposalId effect so page jumps win cleanly!)
  useEffect(() => {
    if (!jumpTargetPage || jumpTargetPage.seq === handledJumpSeqRef.current) return;
    handledJumpSeqRef.current = jumpTargetPage.seq;
    const left = Math.max(1, Math.min(totalPages, jumpTargetPage.origPage));
    const right = Math.max(1, Math.min(totalPages, jumpTargetPage.revPage));
    setPageNum(left);
    setRightPageOffset(right - left);
    if (readMode === 'scroll') {
      requestAnimationFrame(() => {
        const rowEl = unifiedScrollRef.current?.querySelector(`[data-spread-page="${left}"]`) as HTMLElement | null;
        if (rowEl) rowEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    }
  }, [jumpTargetPage, totalPages, readMode]);

  function openHover(pid: string, side: 'before' | 'after', evt: React.MouseEvent | React.FocusEvent) {
    if (Date.now() < suppressHoverUntil.current) return;
    if (drawerOpen && activeProposalId === pid) return; // Already shown in the open right inspector drawer!
    if (pinnedPid && pinnedPid !== pid) return; // Don't hijack a pinned card while user is comparing!
    if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
    if (hoverIntentTimer.current) window.clearTimeout(hoverIntentTimer.current);
    const rect = (evt.currentTarget as HTMLElement).getBoundingClientRect();
    const rightBound = window.innerWidth - (drawerOpen ? 416 : 16);
    const cardW = Math.min(440, Math.max(300, rightBound - 28));
    const spaceBelow = window.innerHeight - rect.bottom - 24;
    const spaceAbove = rect.top - 56;
    // Anchor bottom edge cleanly above pill when placed above so taller cards NEVER spill down onto the pill!
    let pos: { x: number; top?: number; bottom?: number };
    if (spaceBelow >= 300 || spaceBelow >= spaceAbove) {
      const x = Math.max(14, Math.min(rightBound - cardW, rect.left));
      pos = { x, top: Math.min(window.innerHeight - 240, rect.bottom + 12) };
    } else if (spaceAbove >= 260) {
      const x = Math.max(14, Math.min(rightBound - cardW, rect.left));
      pos = { x, bottom: Math.max(24, window.innerHeight - rect.top + 12) };
    } else {
      const x = side === 'before' ? Math.max(16, rightBound - cardW) : 16;
      pos = { x, top: Math.max(54, Math.min(window.innerHeight - 360, rect.top - 20)) };
    }
    const show = () => {
      if (Date.now() < suppressHoverUntil.current) return;
      setHoveredPid(pid);
      setHoverSide(side);
      setHoverPos(pos);
    };
    if (hoveredPid) {
      show();
    } else {
      hoverIntentTimer.current = window.setTimeout(show, 180);
    }
  }

  function scheduleCloseHover() {
    if (hoverIntentTimer.current) window.clearTimeout(hoverIntentTimer.current);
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

  function renderPdfSheet(pg: PdfPageRender | undefined, pageNumber: number, side: 'before' | 'after', virtualPlaceholder = false) {
    const items = (side === 'before' ? beforeByPage.get(pageNumber) : afterByPage.get(pageNumber)) ?? [];
    // Zoom anchored to measured fitPageWidth so 100% -> 110% ALWAYS grows smoothly!
    const zoomedStyle: React.CSSProperties =
      zoom > 100
        ? { width: `${Math.round(fitPageWidth * (zoom / 100))}px`, flexShrink: 0 }
        : { width: `${zoom}%`, maxWidth: '100%' };

    if (virtualPlaceholder && pg) {
      return (
        <div key={`${side}-virt-${pg.page}`} className="dual-pdf-sheet-wrap" style={zoomedStyle}>
          <div
            className="dual-pdf-sheet dual-pdf-virtual-placeholder"
            style={{ aspectRatio: pg.width && pg.height ? `${pg.width} / ${pg.height}` : refAspectRatio }}
          />
          <div className="dual-pdf-page-foot">{isEn ? `Page ${pg.page}` : `第 ${pg.page} 页`}</div>
        </div>
      );
    }

    if (!pg) {
      const opp = side === 'before' ? afterPageMap.get(pageNumber) : beforePageMap.get(pageNumber);
      const emptyAspect = opp?.width && opp?.height ? `${opp.width} / ${opp.height}` : refAspectRatio;
      return (
        <div key={`${side}-empty-${pageNumber}`} className="dual-pdf-sheet-wrap" style={zoomedStyle}>
          <div className="dual-pdf-empty-page" style={{ aspectRatio: emptyAspect }}>
            {side === 'after' && afterPages.length === 0 ? (
              <div className="dual-pdf-compile-cta">
                <h3>
                  {hasRevisedEdits
                    ? (isEn ? 'Revised 1:1 PDF Not Yet Compiled' : '右侧 1:1 改后对照 PDF 尚未编译')
                    : (isEn ? 'No Revised Edits Yet' : '尚无改后编辑')}
                </h3>
                <p>
                  {!hasRevisedEdits
                    ? isEn
                      ? 'Once you have edits, you can compare the revised PDF with the original here.'
                      : '有修改建议后，即可在这里对照改后 PDF 与原稿。'
                    : hasCompiler
                      ? isEn
                        ? 'Local LaTeX compiler is ready. Click below to compile the side-by-side revised PDF.'
                        : '本机已就绪 LaTeX 编译引擎，点击下方即可在数秒内编译出右侧 1:1 对照版 PDF。'
                      : isEn
                        ? 'No local LaTeX compiler detected. You can still inspect every issue on the original PDF and copy refinement prompts.'
                        : '未检测到本地 LaTeX 编译器。您仍可在左侧原稿 PDF 上查看全维度诊断并一键复制 Agent 改稿指令。'}
                </p>
                {hasRevisedEdits && isLatex && hasCompiler && (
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
                      ? `Right PDF has ${afterPages.length} pages · no matching p.${pageNumber}`
                      : `右侧 PDF 共 ${afterPages.length} 页 · 第 ${pageNumber} 页无对应页`}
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
            alt={`${side === 'before' ? (isEn ? 'Original' : '原稿') : afterPageLabel} p.${pg.page}`}
            className="pdf-page-img"
            loading="lazy"
            decoding="async"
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
          {!cleanContinuousRead && markStyle !== 'off' && items.length > 0 && (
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
                          if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
                          if (hoverIntentTimer.current) window.clearTimeout(hoverIntentTimer.current);
                          if (drawerOpen) {
                            suppressHoverUntil.current = Date.now() + 450;
                            setPinnedPid(null);
                            setHoveredPid(null);
                            setHoverPos(null);
                            onSelectProposal(p.id, true);
                          } else {
                            onSelectProposal(p.id, false);
                            setPinnedPid((cur) => (cur === p.id ? null : p.id));
                          }
                        }}
                        aria-label={`#${numStr} ${side === 'before' ? getDimensionLabel(item.meta, lang) : isEn ? item.outcome.badgeTextEn : item.outcome.badgeText}: ${p.title}`}
                      />
                    ))}
                    <button
                      type="button"
                      className={`${tagCls} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''} ${isMultiSelected ? 'is-multi-selected' : ''}`}
                      style={{ top: `${item.badgeTop * 100}%`, zIndex: isHovered || isActive ? 28 : 12 }}
                      onMouseEnter={(e) => openHover(p.id, side, e)}
                      onMouseLeave={scheduleCloseHover}
                      onClick={() => {
                        if (hoverTimer.current) window.clearTimeout(hoverTimer.current);
                        if (hoverIntentTimer.current) window.clearTimeout(hoverIntentTimer.current);
                        suppressHoverUntil.current = Date.now() + 450;
                        setPinnedPid(null);
                        setHoveredPid(null);
                        setHoverPos(null);
                        onSelectProposal(p.id, true);
                      }}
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
          {!cleanContinuousRead && items.length > 0 ? (isEn ? ` · ${items.length} mark(s)` : ` · ${items.length} 处标注`) : ''}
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
            <button
              type="button"
              className={!cleanContinuousRead && readMode === 'flip' ? 'active' : ''}
              onClick={() => {
                setCleanContinuousRead(false);
                setReadMode('flip');
              }}
            >
              <BookOpen size={12} /> {t('pdfFlip')}
            </button>
            <button
              type="button"
              className={!cleanContinuousRead && readMode === 'scroll' ? 'active' : ''}
              onClick={() => {
                setCleanContinuousRead(false);
                setReadMode('scroll');
              }}
            >
              <ScrollText size={12} /> {t('pdfScroll')}
            </button>
            <button
              type="button"
              data-testid="clean-continuous-read-btn"
              className={cleanContinuousRead ? 'active' : ''}
              title={
                isEn
                  ? 'Distraction-free continuous reading mode: hides all highlights, badges, and scores'
                  : '无高亮、无评分的连续通读模式'
              }
              onClick={() => {
                if (!cleanContinuousRead) {
                  prevReadRef.current = { mode: readMode, mark: markStyle };
                  setCleanContinuousRead(true);
                  setReadMode('scroll');
                  setMarkStyle('off');
                  setHoveredPid(null);
                  setPinnedPid(null);
                  if (drawerOpen) onToggleDrawer();
                } else {
                  setCleanContinuousRead(false);
                  setReadMode(prevReadRef.current.mode);
                  setMarkStyle(prevReadRef.current.mark);
                }
              }}
            >
              {isEn ? 'Clean Read' : '无干扰通读'}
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
              title={revisedPdfStale ? t('pdfStaleBadge') : isEn ? 'Recompile PDF' : '重新编译 PDF'}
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

      {/* STICKY DUAL HEADERS WITH EXPLICIT FILE ROLE + SHA-256 & INDEPENDENT RIGHT-PAGE SHIFT OFFSET */}
      <div className="dual-headers-row">
        <div className="sheet-caption-bar" data-testid="dual-before-role-sha">
          <span className="sheet-caption-title">
            {beforeFileRole || (isEn ? 'Original Source PDF' : '原稿 PDF')}
          </span>
          {beforeSha256 && (
            <span className="pill bpl-mono" style={{ fontSize: 10.5 }} title={`SHA-256: ${beforeSha256}`}>
              sha256:{beforeSha256.slice(0, 10)}
            </span>
          )}
          <span className="sheet-caption-meta num-tabular">
            {beforePages.length} {isEn ? 'pages' : '页'} · p.{clampedPage}
          </span>
        </div>
        <div className="sheet-caption-bar dual-header-right" data-testid="dual-after-role-sha">
          <span className="sheet-caption-title" style={{ color: 'var(--ok)' }}>
            {afterFileRole ||
              (compileMode === 'accepted'
                ? isEn
                  ? 'Compiled Approved PDF'
                  : '已采纳编译 PDF'
                : isEn
                  ? 'Compiled Preview PDF'
                  : '候选预览 PDF')}
          </span>
          {afterPages.length > 0 && noEditsApplied && (
            <span className="pill" data-testid="pdf-not-applied">{isEn ? 'Not Applied' : '未应用'}</span>
          )}
          {afterSha256 && (
            <span className="pill bpl-mono" style={{ fontSize: 10.5 }} title={`SHA-256: ${afterSha256}`}>
              sha256:{afterSha256.slice(0, 10)}
            </span>
          )}
          <span className="sheet-caption-meta num-tabular">
            {afterPages.length > 0
              ? `${afterPages.length} ${isEn ? 'pages' : '页'} · p.${rightClampedPage}`
              : hasRevisedEdits
                ? (isEn ? 'Not compiled' : '尚未编译')
                : (isEn ? '0 edits' : '0 处修改')}
          </span>
          {afterPages.length > 0 && (
            <div className="offset-stepper" title={isEn ? 'Shift right page offset when edits change pagination (supports 45-100p papers)' : '改稿导致换页偏移时可独立微调右页页码（支持 45–100 页长稿）'}>
              <button
                type="button"
                className="quiet-icon-btn"
                onClick={() => setRightPageOffset((o) => Math.max(-Math.max(25, totalPages), o - 1))}
              >
                −
              </button>
              <button
                type="button"
                className="quiet-icon-btn num-tabular"
                style={{ fontSize: 11, color: rightPageOffset !== 0 ? 'var(--cobalt)' : 'var(--ink-secondary)', minWidth: 28 }}
                onClick={() => setRightPageOffset(0)}
                title={isEn ? 'Reset page offset to ±0' : '重置页码偏移为 ±0'}
              >
                {rightPageOffset === 0 ? '±0' : rightPageOffset > 0 ? `+${rightPageOffset}` : rightPageOffset}
              </button>
              <button
                type="button"
                className="quiet-icon-btn"
                onClick={() => setRightPageOffset((o) => Math.min(Math.max(25, totalPages), o + 1))}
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
              title={isEn ? 'PDF scope (recompiles automatically on switch)' : '右侧 PDF 预览范围（切换自动重编）'}
            >
              <option value="preview">{t('pdfPreviewAll')}</option>
              <option value="accepted">{t('pdfAcceptedOnly')}</option>
            </select>
          )}
        </div>
      </div>

      {/* UNIFIED SINGLE-SCROLL PAGE-BY-PAGE BOOK SPREAD (virtualizes distant pages > ±4 in Scroll mode!) */}
      <div className="dual-unified-scroll" ref={unifiedScrollRef}>
        {pagesToShow.map((pg) => {
          const rightMax = afterPages.length > 0 ? afterPages.length : totalPages;
          const rightPg = Math.max(1, Math.min(rightMax, pg + rightPageOffset));
          const isDistant = readMode === 'scroll' && totalPages > 10 && Math.abs(pg - clampedPage) > 4;
          return (
            <div key={`spread-row-${pg}`} data-spread-page={pg} className={`dual-page-row ${zoom > 100 ? 'is-zoomed' : ''}`}>
              <div className="dual-page-cell">{renderPdfSheet(beforePageMap.get(pg), pg, 'before', isDistant)}</div>
              <div className="dual-page-cell dual-page-cell-right">
                {renderPdfSheet(afterPageMap.get(rightPg), rightPg, 'after', isDistant)}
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
            style={{
              left: hoverPos.x,
              ...(hoverPos.top !== undefined ? { top: hoverPos.top } : {}),
              ...(hoverPos.bottom !== undefined ? { bottom: hoverPos.bottom } : {}),
            }}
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
                  className={`hover-guard-flag ${
                    hoveredProposal.status === 'custom'
                      ? 'is-warn'
                      : scoreRec.scientific_fidelity_pass_all
                        ? 'is-pass'
                        : 'is-block'
                  } num-tabular`}
                  title={
                    hoveredProposal.status === 'custom'
                      ? isEn
                        ? 'Custom edit modified text after prior Gate 3 review — re-verify before accepting'
                        : '已手改文本，原有 Gate 3 评审结果已过期，需重新核验'
                      : isEn
                        ? 'Separate non-compensable scientific fidelity check (composite total score disabled in v13)'
                        : '独立非抵消科学保真核查（v13 已禁用单一综合总分）'
                  }
                >
                  {hoveredProposal.status === 'custom'
                    ? isEn
                      ? 'Custom · Re-check'
                      : '手改待重核'
                    : scoreRec.scientific_fidelity_pass_all
                      ? isEn
                        ? 'Fidelity PASS'
                        : '保真通过'
                      : isEn
                        ? 'Fidelity FAIL'
                        : '保真阻断'}
                </span>
              )}
              {(hoveredProposal.guard_status === 'BLOCK' || hoveredProposal.severity.toLowerCase() === 'block') && (
                <span
                  className="hover-guard-flag is-block"
                  title={
                    isEn
                      ? 'Blocked from auto-apply: requires manual author verification'
                      : '已禁止自动应用：存在红线阻断，须作者人工核验'
                  }
                >
                  {isEn ? 'Not Auto-Applied · BLOCK' : '未自动应用 · 红线阻断'}
                </span>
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
                    ? `Pagination shifted: Original p.${srcPg} → Right PDF p.${hoveredProposal.after_pdf_page}`
                    : `跨页对齐提示：原稿第 ${srcPg} 页 → 右侧 PDF 第 ${hoveredProposal.after_pdf_page} 页`}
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
                  ({firstEx.venue}): {safeSnippetSlice(firstEx.transferable_move, 115)}
                </div>
              )}

              {(guardAlerts.length > 0 || hoveredProposal.guard_conditions.length > 0) && (
                <div className="hover-guard-note">
                  {guardAlerts.length > 0 ? (
                    guardAlerts.slice(0, 2).map((c, ci) => {
                      const desc = describeGuardCheck(c.code, c.message, c.details, lang);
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
                  {safeSnippetSlice(sem.explanation, 120)}
                </div>
              )}
            </div>

            {/* 1-CLICK DECISION + REFINEMENT ACTIONS RIGHT INSIDE THE POPOVER! */}
            <div className="hover-card-actions">
              {onDecideProposal && hoveredProposal.kind !== 'keep' && hoveredProposal.kind !== 'scientific_gap' && (
                <>
                  {hoveredProposal.status === 'custom' ? (
                    <button
                      type="button"
                      className="btn btn-sm btn-ok"
                      disabled
                      title={isEn ? 'Custom edit is already saved & accepted; open Inspector to modify or restore AI suggestion.' : '已采纳您的手改版本；如需恢复 AI 建议请打开右侧精读面板'}
                    >
                      <Check size={12} /> {t('btnCustomSaved')}
                    </button>
                  ) : (
                    <button
                      type="button"
                      className={`btn btn-sm ${hoveredProposal.status === 'accept' ? 'btn-ok' : ''}`}
                      onClick={() => onDecideProposal(hoveredProposal.id, hoveredProposal.status === 'accept' ? 'pending' : 'accept')}
                    >
                      <Check size={12} /> {t('btnAccept')}
                    </button>
                  )}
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
                  {onRollbackProposal && hoveredProposal.status !== 'pending' && (
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => onRollbackProposal(hoveredProposal.id)}
                      title={isEn ? 'Rollback this single item to original state' : '单条回滚至未修改原态'}
                    >
                      {isEn ? 'Rollback' : '单条回滚'}
                    </button>
                  )}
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
                  aria-pressed={Boolean(selectedRefineIds?.has(hoveredProposal.id))}
                  aria-label={isEn ? 'Select for group rollback or refinement' : '选择本条以整组回退或联合精修'}
                  title={isEn ? 'Select for group rollback or refinement' : '选择本条以整组回退或联合精修'}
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
