import React, { useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  FileUp,
  Layers,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { buildOuterPassageFrames, classifyProposal, getDimensionGlyph, getDimensionLabel } from '../utils/issueTaxonomy';
import { safeSnippetSlice } from '../utils/latexText';
import { describeGuardCheck } from './GuardGlossary';
import { MathText } from './MathText';
import type { ExemplarRecord, MergedBlock, PdfPageRender, Proposal } from '../types';

interface PdfProofCanvasProps {
  pages: PdfPageRender[];
  proposals: Proposal[];
  activeProposalId: string | null;
  proposalIndexMap: Map<string, number>;
  nodeMap?: Map<string, MergedBlock>;
  exemplars: Record<string, ExemplarRecord>;
  semanticAuditByPid: Record<string, { verdict: string; explanation: string; missing_condition: string }>;
  onSelectProposal: (pid: string) => void;
  onCopyProposalPrompt?: (p: Proposal) => Promise<boolean>;
  onAttachPdfFile: (file: File) => void;
  attachingPdf?: boolean;
}

interface PageAnnotation {
  proposal: Proposal;
  index: number;
  rects: number[][];
  anchorX: number;
  anchorY: number;
  confidence: string | null;
}

const STATUS_LABELS: Record<string, { en: string; zh: string }> = {
  pending: { en: 'Pending', zh: '待审阅' },
  accept: { en: 'Accepted', zh: '已采纳' },
  reject: { en: 'Kept Orig', zh: '保留原文' },
  custom: { en: 'Custom', zh: '已手改' },
  deferred: { en: 'Deferred', zh: '暂缓' },
};

const KIND_LABELS: Record<string, { en: string; zh: string }> = {
  replace: { en: 'Rewrite', zh: '改写' },
  insert: { en: 'Insert', zh: '增补' },
  delete: { en: 'Trim', zh: '精简' },
  move: { en: 'Move', zh: '移动' },
  split: { en: 'Split', zh: '拆分' },
  merge: { en: 'Merge', zh: '合并' },
  keep: { en: 'Keep', zh: '原文已佳' },
  scientific_gap: { en: 'Gap', zh: '科学缺口' },
};

function layoutMarginCards(items: PageAnnotation[], minGap = 0.088): number[] {
  if (!items.length) return [];
  const ys = items.map((it) => Math.max(0.025, Math.min(0.91, it.anchorY)));
  for (let i = 1; i < ys.length; i++) {
    if (ys[i] < ys[i - 1] + minGap) ys[i] = ys[i - 1] + minGap;
  }
  const maxY = 0.93;
  if (ys[ys.length - 1] > maxY) {
    ys[ys.length - 1] = maxY;
    for (let i = ys.length - 2; i >= 0; i--) {
      if (ys[i] > ys[i + 1] - minGap) ys[i] = Math.max(0.02, ys[i + 1] - minGap);
    }
  }
  return ys;
}

export const PdfProofCanvas: React.FC<PdfProofCanvasProps> = ({
  pages,
  proposals,
  activeProposalId,
  proposalIndexMap,
  exemplars,
  semanticAuditByPid,
  onSelectProposal,
  onCopyProposalPrompt,
  onAttachPdfFile,
  attachingPdf = false,
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [zoom, setZoom] = useState<number>(100);
  const [showMargin, setShowMargin] = useState<boolean>(true);
  const [hoveredPid, setHoveredPid] = useState<string | null>(null);
  const [hoverAnchor, setHoverAnchor] = useState<{ x: number; y: number } | null>(null);
  const [copiedPid, setCopiedPid] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const scrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const hoverCloseTimer = useRef<number | null>(null);
  const [containerWidth, setContainerWidth] = useState<number>(820);

  React.useEffect(() => {
    return () => {
      if (hoverCloseTimer.current) window.clearTimeout(hoverCloseTimer.current);
    };
  }, []);

  React.useEffect(() => {
    const el = scrollRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => {
      if (el.clientWidth > 200) setContainerWidth(el.clientWidth);
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const { byPage, unmatchedProposals, annotatedPages } = useMemo(() => {
    const map = new Map<number, PageAnnotation[]>();
    const unmatched: Proposal[] = [];
    for (const p of proposals) {
      const idx = proposalIndexMap.get(p.id) ?? 0;
      const anchorWithPdf = p.source_anchors.find((a) => a.pdf_page && a.pdf_rects && a.pdf_rects.length > 0);
      if (!anchorWithPdf || !anchorWithPdf.pdf_page) {
        unmatched.push(p);
        continue;
      }
      const pg = anchorWithPdf.pdf_page;
      const rects = buildOuterPassageFrames(anchorWithPdf.pdf_rects);
      if (rects.length === 0) {
        unmatched.push(p);
        continue;
      }
      const first = rects[0];
      const anchorX = Math.max(...rects.map((r) => r[2]));
      const anchorY = (first[1] + first[3]) / 2;
      const list = map.get(pg) ?? [];
      list.push({
        proposal: p,
        index: idx,
        rects,
        anchorX,
        anchorY,
        confidence: anchorWithPdf.pdf_match_confidence ?? null,
      });
      map.set(pg, list);
    }
    for (const [, list] of map) list.sort((a, b) => a.anchorY - b.anchorY);
    const annotated = Array.from(map.keys()).sort((a, b) => a - b);
    return { byPage: map, unmatchedProposals: unmatched, annotatedPages: annotated };
  }, [proposals, proposalIndexMap]);

  const hoveredProposal = useMemo(
    () => (hoveredPid ? proposals.find((p) => p.id === hoveredPid) ?? null : null),
    [hoveredPid, proposals],
  );

  function scrollToPage(pg: number) {
    const clamped = Math.max(1, Math.min(pages.length, pg));
    setCurrentPage(clamped);
    const el = scrollRef.current?.querySelector(`[data-pdf-page="${clamped}"]`) as HTMLElement | null;
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function scheduleClearHover() {
    if (hoverCloseTimer.current) window.clearTimeout(hoverCloseTimer.current);
    hoverCloseTimer.current = window.setTimeout(() => {
      setHoveredPid(null);
      setHoverAnchor(null);
    }, 180);
  }

  function openHover(pid: string, evt: React.MouseEvent) {
    if (hoverCloseTimer.current) window.clearTimeout(hoverCloseTimer.current);
    const rect = (evt.currentTarget as HTMLElement).getBoundingClientRect();
    setHoveredPid(pid);
    setHoverAnchor({
      x: Math.min(window.innerWidth - 420, Math.max(20, rect.right + 14)),
      y: Math.min(window.innerHeight - 360, Math.max(64, rect.top - 12)),
    });
  }

  function keepHoverOpen() {
    if (hoverCloseTimer.current) window.clearTimeout(hoverCloseTimer.current);
  }

  function boxToneClass(p: Proposal): string {
    if (p.status === 'accept' || p.status === 'custom') return 'tone-accepted';
    if (p.status === 'reject') return 'tone-rejected';
    if (p.kind === 'keep') return 'tone-keep';
    if (p.kind === 'scientific_gap') return 'tone-gap';
    return 'tone-issue';
  }

  React.useEffect(() => {
    if (!activeProposalId) return;
    const el = scrollRef.current?.querySelector(`[data-pdf-pid="${activeProposalId}"]`) as HTMLElement | null;
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      const pageEl = el.closest('[data-pdf-page]') as HTMLElement | null;
      if (pageEl) {
        const pgNum = Number(pageEl.getAttribute('data-pdf-page'));
        if (pgNum) setCurrentPage(pgNum);
      }
    }
  }, [activeProposalId]);

  const mappedCount = proposals.length - unmatchedProposals.length;

  return (
    <div className="pdf-studio-wrap">
      <div className="pdf-toolbar">
        <div className="pdf-toolbar-group">
          <span className="pdf-toolbar-title">{isEn ? 'Margin Proof View' : '原版论文 PDF 圈注视图'}</span>
          <span className="chip-subtle">
            {isEn
              ? `${pages.length} pp · ${mappedCount}/${proposals.length} located`
              : `${pages.length} 页 · 已定位 ${mappedCount}/${proposals.length} 处批注`}
          </span>
        </div>

        <div className="pdf-toolbar-group">
          <button
            className="icon-btn"
            title={isEn ? 'Previous page' : '上一页'}
            disabled={currentPage <= 1}
            onClick={() => scrollToPage(currentPage - 1)}
          >
            <ChevronLeft size={15} />
          </button>
          <select
            className="page-jump-select"
            value={currentPage}
            onChange={(e) => scrollToPage(Number(e.target.value))}
            aria-label={isEn ? 'Jump to page' : '跳转到指定页'}
          >
            {pages.map((pg) => {
              const cnt = byPage.get(pg.page)?.length ?? 0;
              return (
                <option key={pg.page} value={pg.page}>
                  {isEn ? `Page ${pg.page}${cnt > 0 ? ` (${cnt})` : ''}` : `第 ${pg.page} 页${cnt > 0 ? ` (${cnt} 处)` : ''}`}
                </option>
              );
            })}
          </select>
          <button
            className="icon-btn"
            title={isEn ? 'Next page' : '下一页'}
            disabled={currentPage >= pages.length}
            onClick={() => scrollToPage(currentPage + 1)}
          >
            <ChevronRight size={15} />
          </button>

          <span className="toolbar-divider" />

          <button className="icon-btn" title={isEn ? 'Zoom out' : '缩小'} onClick={() => setZoom((z) => Math.max(70, z - 15))}>
            <ZoomOut size={15} />
          </button>
          <span className="zoom-readout">{zoom}%</span>
          <button className="icon-btn" title={isEn ? 'Zoom in' : '放大'} onClick={() => setZoom((z) => Math.min(160, z + 15))}>
            <ZoomIn size={15} />
          </button>

          <span className="toolbar-divider" />

          <button
            className={`btn btn-sm ${showMargin ? 'btn-soft-active' : ''}`}
            onClick={() => setShowMargin((v) => !v)}
          >
            <Layers size={13} /> {isEn ? (showMargin ? 'Margin: On' : 'Margin: Off') : showMargin ? '页边批注: 开' : '页边批注: 关'}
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
          <button
            className="btn btn-sm"
            disabled={attachingPdf}
            onClick={() => fileInputRef.current?.click()}
          >
            <FileUp size={13} /> {attachingPdf ? (isEn ? 'Locating…' : '定位中…') : isEn ? 'Replace PDF' : '更换 PDF'}
          </button>
        </div>
      </div>

      {annotatedPages.length > 0 && (
        <div className="pdf-issue-strip">
          <span className="pdf-issue-strip-label">{isEn ? 'Annotated pages:' : '问题分布页：'}</span>
          {annotatedPages.map((pg) => {
            const list = byPage.get(pg) ?? [];
            return (
              <button
                key={pg}
                className={`page-dot-btn ${currentPage === pg ? 'active' : ''}`}
                onClick={() => scrollToPage(pg)}
              >
                P.{pg} <span className="page-dot-count">{list.length}</span>
              </button>
            );
          })}
          <span className="pdf-hover-tip">
            {isEn ? 'Hover any highlight or margin card to preview rationale & copy Agent prompt' : '悬浮任意标注或页边卡片，预览诊断与改写对照'}
          </span>
        </div>
      )}

      <div className="pdf-desk" ref={scrollRef}>
        {pages.map((pg) => {
          const items = byPage.get(pg.page) ?? [];
          const cardYs = layoutMarginCards(items);
          const marginReserve = showMargin ? 304 : 48;
          const baseWidth = Math.min(700, Math.max(380, containerWidth - marginReserve));
          const pageWidthPx = Math.round(baseWidth * (zoom / 100));

          return (
            <div key={pg.page} data-pdf-page={pg.page} className="pdf-spread-row">
              <div className="pdf-paper-column" style={{ width: pageWidthPx }}>
                <div className="pdf-page-sheet">
                  <img
                    src={pg.url}
                    alt={isEn ? `Original page ${pg.page}` : `原版论文第 ${pg.page} 页`}
                    className="pdf-page-img"
                    loading="lazy"
                    draggable={false}
                  />

                  <div className="pdf-boxes-layer">
                    {items.map((item) => {
                      const p = item.proposal;
                      const isActive = p.id === activeProposalId;
                      const isHovered = p.id === hoveredPid;
                      const isApprox = item.confidence === 'approximate';
                      const meta = classifyProposal(p);
                      return (
                        <React.Fragment key={p.id}>
                          {item.rects.map((r, ri) => (
                            <button
                              key={`${p.id}-r-${ri}`}
                              type="button"
                              data-pdf-pid={ri === 0 ? p.id : undefined}
                              className={`outer-frame frame-${meta.tone} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''} ${isApprox ? 'is-approx' : ''}`}
                              style={{
                                left: `${Math.max(0, r[0] * 100)}%`,
                                top: `${Math.max(0, r[1] * 100)}%`,
                                width: `${Math.max(1.2, (r[2] - r[0]) * 100)}%`,
                                height: `${Math.max(1.2, (r[3] - r[1]) * 100)}%`,
                              }}
                              onMouseEnter={(e) => openHover(p.id, e)}
                              onMouseLeave={scheduleClearHover}
                              onClick={() => onSelectProposal(p.id)}
                              aria-label={`${String(item.index).padStart(2, '0')} ${getDimensionLabel(meta, lang)}: ${p.title}`}
                            >
                              {ri === 0 && (
                                <span className={`frame-tag frame-tag-${meta.tone} ${r[0] < 0.055 ? 'is-inside' : ''}`}>
                                  {getDimensionGlyph(meta, lang)}{String(item.index).padStart(2, '0')}
                                </span>
                              )}
                            </button>
                          ))}
                        </React.Fragment>
                      );
                    })}
                  </div>
                </div>
                <div className="pdf-page-caption">
                  {isEn ? `Page ${pg.page} / ${pages.length}` : `第 ${pg.page} / ${pages.length} 页`}
                </div>
              </div>

              {showMargin && (
                <div className="pdf-margin-gutter">
                  <svg className="pdf-connector-svg" viewBox="0 0 44 1000" preserveAspectRatio="none">
                    {items.map((item, idx) => {
                      const p = item.proposal;
                      const isActive = p.id === activeProposalId;
                      const isHovered = p.id === hoveredPid;
                      const y1 = Math.round(item.anchorY * 1000);
                      const y2 = Math.round((cardYs[idx] + 0.032) * 1000);
                      const stroke =
                        p.status === 'accept' || p.status === 'custom'
                          ? 'var(--emerald)'
                          : p.kind === 'keep'
                            ? 'var(--teal)'
                            : p.kind === 'scientific_gap'
                              ? 'var(--warn)'
                              : isActive || isHovered
                                ? 'var(--crimson)'
                                : 'rgba(180, 35, 53, 0.45)';
                      return (
                        <path
                          key={`conn-${p.id}`}
                          d={`M 0 ${y1} C 18 ${y1}, 24 ${y2}, 44 ${y2}`}
                          fill="none"
                          stroke={stroke}
                          strokeWidth={isActive || isHovered ? 2.4 : 1.3}
                          strokeDasharray={p.status === 'reject' ? '4 3' : undefined}
                        />
                      );
                    })}
                  </svg>

                  <div className="pdf-margin-cards">
                    {items.map((item, idx) => {
                      const p = item.proposal;
                      const isActive = p.id === activeProposalId;
                      const isHovered = p.id === hoveredPid;
                      const tone = boxToneClass(p);
                      return (
                        <button
                          key={`mc-${p.id}`}
                          type="button"
                          className={`margin-callout ${tone} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                          style={{ top: `${cardYs[idx] * 100}%` }}
                          onMouseEnter={(e) => openHover(p.id, e)}
                          onMouseLeave={scheduleClearHover}
                          onClick={() => onSelectProposal(p.id)}
                        >
                          <div className="margin-callout-top">
                            <span className={`margin-num ${tone}`}>#{String(item.index).padStart(2, '0')}</span>
                            <span className="margin-kind">
                              {isEn ? KIND_LABELS[p.kind]?.en || p.kind : KIND_LABELS[p.kind]?.zh || p.kind}
                            </span>
                            <span className={`guard-dot dot-${p.guard_status}`} title={`Guard: ${p.guard_status}`} />
                            <span className="margin-status">
                              {isEn ? STATUS_LABELS[p.status]?.en || p.status : STATUS_LABELS[p.status]?.zh || p.status}
                            </span>
                          </div>
                          <div className="margin-callout-title">{p.title || p.category}</div>
                          <div className="margin-callout-preview">
                            <MathText text={safeSnippetSlice(p.why_hard_to_read, 58)} renderMath={true} />
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          );
        })}

        {unmatchedProposals.length > 0 && (
          <div className="pdf-unmatched-note">
            <AlertTriangle size={14} />
            <span>
              {isEn
                ? `${unmatchedProposals.length} annotations (${unmatchedProposals.map((p) => `#${proposalIndexMap.get(p.id)}`).join(', ')}) did not match exact PDF coordinates due to math/cross-page layout; inspect them in the right inspector.`
                : `另有 ${unmatchedProposals.length} 条批注（${unmatchedProposals.map((p) => `#${proposalIndexMap.get(p.id)}`).join('、')}）因公式或跨页排版未匹配到精确 PDF 坐标，您仍可在右侧精读列表直接审阅与导出。`}
            </span>
          </div>
        )}
      </div>

      {hoveredProposal && hoverAnchor && (() => {
        const meta = classifyProposal(hoveredProposal);
        const firstEx = hoveredProposal.exemplar_ids.map((id) => exemplars[id]).find(Boolean);
        const isCopied = copiedPid === hoveredProposal.id;
        return (
          <div
            className={`hover-card hover-tone-${meta.tone}`}
            style={{ left: hoverAnchor.x, top: hoverAnchor.y }}
            onMouseEnter={keepHoverOpen}
            onMouseLeave={scheduleClearHover}
          >
            <div className="hover-card-top">
              <span className={`dim-tag dim-tone-${meta.tone}`}>
                <i className={`mini-dot dot-tone-${meta.tone}`} />
                {getDimensionGlyph(meta, lang)}{String(proposalIndexMap.get(hoveredProposal.id)).padStart(2, '0')} · {getDimensionLabel(meta, lang)}
              </span>
            </div>
            <div className="hover-card-title">{hoveredProposal.title || hoveredProposal.category}</div>
            <div className="hover-card-body">
              <div className="hover-block">
                <div className="hover-kicker">{isEn ? 'Issue Diagnosis' : '问题所在'}</div>
                <div className="hover-prose">
                  <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
                </div>
              </div>
              <div className="hover-block">
                <div className="hover-kicker">{isEn ? 'Revision Rationale' : '修改思路'}</div>
                <div className="hover-prose">
                  <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
                </div>
              </div>
              {firstEx && (
                <div className="hover-ref-note">
                  <b>{isEn ? `Exemplar · ${firstEx.id}` : `顶会原论文借鉴 · ${firstEx.id}`}</b> ({firstEx.venue}):{' '}
                  {safeSnippetSlice(firstEx.transferable_move, 100)}
                </div>
              )}
              {hoveredProposal.guard_checks.length > 0 && (
                <div className="hover-guard-note">
                  {hoveredProposal.guard_checks.slice(0, 2).map((c, ci) => {
                    const desc = describeGuardCheck(c.code, c.message, c.details, lang);
                    return (
                      <div key={ci}>
                        <b>{isEn ? `Guard · ${desc.title}: ` : `科学红线 · ${desc.title}：`}</b>
                        {desc.explain}
                      </div>
                    );
                  })}
                </div>
              )}
              {semanticAuditByPid[hoveredProposal.id] && (
                <div className="hover-subnote">
                  <span>{isEn ? `Semantic Audit (${semanticAuditByPid[hoveredProposal.id].verdict}): ` : `独立复核（${semanticAuditByPid[hoveredProposal.id].verdict}）：`}</span>
                  {safeSnippetSlice(semanticAuditByPid[hoveredProposal.id].explanation, 100)}
                </div>
              )}
            </div>
            <div className="hover-card-actions">
              {onCopyProposalPrompt && (
                <button
                  type="button"
                  className={`btn btn-ink btn-sm ${isCopied ? 'is-copied' : ''}`}
                  onClick={async (e) => {
                    e.stopPropagation();
                    const ok = await onCopyProposalPrompt(hoveredProposal);
                    if (ok) {
                      setCopiedPid(hoveredProposal.id);
                      window.setTimeout(() => setCopiedPid((cur) => (cur === hoveredProposal.id ? null : cur)), 2200);
                    }
                  }}
                >
                  {isCopied ? <Check size={12} /> : <Copy size={12} />}
                  <span>{isCopied ? (isEn ? 'Copied ✓' : '已复制指令 ✓') : isEn ? 'Copy Agent Prompt' : '复制给 Agent 改稿指令'}</span>
                </button>
              )}
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  onSelectProposal(hoveredProposal.id);
                  setHoveredPid(null);
                  setHoverAnchor(null);
                }}
              >
                {isEn ? 'Details' : '展开详情'}
              </button>
            </div>
          </div>
        );
      })()}
    </div>
  );
};
