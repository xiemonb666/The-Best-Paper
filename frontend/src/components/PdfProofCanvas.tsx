import React, { useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Eye,
  FileUp,
  Layers,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { describeGuardCheck } from './GuardGlossary';
import { mergeLineRects } from './DualPdfCompareStudio';
import { MathText } from './MathText';
import type { ExemplarRecord, PdfPageRender, Proposal } from '../types';

interface PdfProofCanvasProps {
  pages: PdfPageRender[];
  proposals: Proposal[];
  activeProposalId: string | null;
  proposalIndexMap: Map<string, number>;
  exemplars: Record<string, ExemplarRecord>;
  semanticAuditByPid: Record<string, { verdict: string; explanation: string; missing_condition: string }>;
  onSelectProposal: (pid: string) => void;
  onAttachPdfFile: (file: File) => void;
  attachingPdf?: boolean;
}

interface PageAnnotation {
  proposal: Proposal;
  index: number;
  rects: number[][];
  anchorX: number; // right-most x1 of first rect (0..1)
  anchorY: number; // vertical center of first rect (0..1)
  confidence: string | null;
}

const STATUS_ZH: Record<string, string> = {
  pending: '待审阅',
  accept: '已采纳',
  reject: '保留原文',
  custom: '已手改',
  deferred: '暂缓',
};

const KIND_ZH: Record<string, string> = {
  replace: '改写',
  insert: '增补',
  delete: '精简',
  move: '移动',
  split: '拆分',
  merge: '合并',
  keep: '原文已佳',
  scientific_gap: '科学缺口',
};

/** Compute non-overlapping margin card Y positions (in 0..1 page height ratio) while staying near each red box. */
function layoutMarginCards(items: PageAnnotation[], minGap = 0.088): number[] {
  if (!items.length) return [];
  const ys = items.map((it) => Math.max(0.025, Math.min(0.91, it.anchorY)));
  // Forward pass push-down
  for (let i = 1; i < ys.length; i++) {
    if (ys[i] < ys[i - 1] + minGap) {
      ys[i] = ys[i - 1] + minGap;
    }
  }
  // Backward pass clamp within bottom margin
  const maxY = 0.93;
  if (ys[ys.length - 1] > maxY) {
    ys[ys.length - 1] = maxY;
    for (let i = ys.length - 2; i >= 0; i--) {
      if (ys[i] > ys[i + 1] - minGap) {
        ys[i] = Math.max(0.02, ys[i + 1] - minGap);
      }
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
  onAttachPdfFile,
  attachingPdf = false,
}) => {
  const [zoom, setZoom] = useState<number>(100);
  const [showMargin, setShowMargin] = useState<boolean>(true);
  const [hoveredPid, setHoveredPid] = useState<string | null>(null);
  const [hoverAnchor, setHoverAnchor] = useState<{ x: number; y: number } | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const scrollRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const hoverCloseTimer = useRef<number | null>(null);

  // Group proposal red-box annotations by 1-indexed PDF page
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
      const rects = mergeLineRects(anchorWithPdf.pdf_rects);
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
    for (const [, list] of map) {
      list.sort((a, b) => a.anchorY - b.anchorY);
    }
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
      x: Math.min(window.innerWidth - 410, Math.max(20, rect.right + 14)),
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

  // Scroll to active proposal's PDF box when activeProposalId changes from the right panel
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
      {/* Slim Editorial PDF Toolbar */}
      <div className="pdf-toolbar">
        <div className="pdf-toolbar-group">
          <span className="pdf-toolbar-title">原版论文 PDF 圈注视图</span>
          <span className="chip-subtle">
            {pages.length} 页 · 已精准圈出 {mappedCount}/{proposals.length} 处批注
          </span>
        </div>

        <div className="pdf-toolbar-group">
          <button
            className="icon-btn"
            title="上一页"
            disabled={currentPage <= 1}
            onClick={() => scrollToPage(currentPage - 1)}
          >
            <ChevronLeft size={15} />
          </button>
          <select
            className="page-jump-select"
            value={currentPage}
            onChange={(e) => scrollToPage(Number(e.target.value))}
            aria-label="跳转到指定页"
          >
            {pages.map((pg) => {
              const cnt = byPage.get(pg.page)?.length ?? 0;
              return (
                <option key={pg.page} value={pg.page}>
                  第 {pg.page} 页{cnt > 0 ? ` (${cnt} 处批注)` : ''}
                </option>
              );
            })}
          </select>
          <button
            className="icon-btn"
            title="下一页"
            disabled={currentPage >= pages.length}
            onClick={() => scrollToPage(currentPage + 1)}
          >
            <ChevronRight size={15} />
          </button>

          <span className="toolbar-divider" />

          <button className="icon-btn" title="缩小" onClick={() => setZoom((z) => Math.max(70, z - 15))}>
            <ZoomOut size={15} />
          </button>
          <span className="zoom-readout">{zoom}%</span>
          <button className="icon-btn" title="放大" onClick={() => setZoom((z) => Math.min(160, z + 15))}>
            <ZoomIn size={15} />
          </button>

          <span className="toolbar-divider" />

          <button
            className={`btn btn-sm ${showMargin ? 'btn-soft-active' : ''}`}
            onClick={() => setShowMargin((v) => !v)}
            title="显示或隐藏页边批注卡片"
          >
            <Layers size={13} /> {showMargin ? '页边批注: 开' : '页边批注: 关'}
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
            title="重新绑定原版编译 PDF"
          >
            <FileUp size={13} /> {attachingPdf ? '定位中...' : '更换 PDF'}
          </button>
        </div>
      </div>

      {/* Quick Issue-Page Jump Strip */}
      {annotatedPages.length > 0 && (
        <div className="pdf-issue-strip">
          <span className="pdf-issue-strip-label">问题分布页：</span>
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
          <span className="pdf-hover-tip">提示：将鼠标悬浮到任意红框或页边标签上，即可预览完整诊断与改写对照</span>
        </div>
      )}

      {/* Main Warm-Stone Scrollable Proof Desk */}
      <div className="pdf-desk" ref={scrollRef}>
        {pages.map((pg) => {
          const items = byPage.get(pg.page) ?? [];
          const cardYs = layoutMarginCards(items);
          const pageWidthPx = Math.round(700 * (zoom / 100));

          return (
            <div key={pg.page} data-pdf-page={pg.page} className="pdf-spread-row">
              {/* Crisp Original PDF Sheet with Multi-Line Red Bounding Boxes */}
              <div className="pdf-paper-column" style={{ width: pageWidthPx }}>
                <div className="pdf-page-sheet">
                  <img
                    src={pg.url}
                    alt={`原版论文第 ${pg.page} 页`}
                    className="pdf-page-img"
                    loading="lazy"
                    draggable={false}
                  />

                  {/* Multi-Line Sentence Red Boxes Overlay */}
                  <div className="pdf-boxes-layer">
                    {items.map((item) => {
                      const p = item.proposal;
                      const isActive = p.id === activeProposalId;
                      const isHovered = p.id === hoveredPid;
                      const tone = boxToneClass(p);
                      return (
                        <React.Fragment key={p.id}>
                          {item.rects.map((r, ri) => (
                            <button
                              key={`${p.id}-r-${ri}`}
                              type="button"
                              data-pdf-pid={ri === 0 ? p.id : undefined}
                              className={`pdf-sentence-box ${tone} ${isActive ? 'is-active' : ''} ${isHovered ? 'is-hovered' : ''}`}
                              style={{
                                left: `${Math.max(0, r[0] * 100)}%`,
                                top: `${Math.max(0, r[1] * 100)}%`,
                                width: `${Math.max(0.8, (r[2] - r[0]) * 100)}%`,
                                height: `${Math.max(0.8, (r[3] - r[1]) * 100)}%`,
                              }}
                              onMouseEnter={(e) => openHover(p.id, e)}
                              onMouseLeave={scheduleClearHover}
                              onClick={() => onSelectProposal(p.id)}
                              aria-label={`批注 #${item.index} ${p.title}`}
                            >
                              {ri === 0 && (
                                <span className={`pdf-box-pin ${tone}`}>
                                  #{String(item.index).padStart(2, '0')}
                                </span>
                              )}
                            </button>
                          ))}
                        </React.Fragment>
                      );
                    })}
                  </div>
                </div>
                <div className="pdf-page-caption">第 {pg.page} / {pages.length} 页</div>
              </div>

              {/* Integrated SVG Connector + Right-Margin Callout Gutter */}
              {showMargin && (
                <div className="pdf-margin-gutter">
                  {/* Connector SVG bridging right edge of PDF sheet to margin cards */}
                  <svg className="pdf-connector-svg" viewBox="0 0 44 1000" preserveAspectRatio="none">
                    {items.map((item, idx) => {
                      const p = item.proposal;
                      const isActive = p.id === activeProposalId;
                      const isHovered = p.id === hoveredPid;
                      const y1 = Math.round(item.anchorY * 1000);
                      const y2 = Math.round((cardYs[idx] + 0.032) * 1000);
                      const stroke =
                        p.status === 'accept' || p.status === 'custom'
                          ? '#16a34a'
                          : p.kind === 'keep'
                            ? '#0d9488'
                            : p.kind === 'scientific_gap'
                              ? '#d97706'
                              : isActive || isHovered
                                ? '#b91c1c'
                                : 'rgba(200, 30, 30, 0.45)';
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

                  {/* Floating Margin Callout Cards aligned beside each red box */}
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
                            <span className="margin-kind">{KIND_ZH[p.kind] || p.kind}</span>
                            <span
                              className={`guard-dot dot-${p.guard_status}`}
                              title={`科学守卫：${p.guard_status}`}
                            />
                            <span className="margin-status">{STATUS_ZH[p.status] || p.status}</span>
                          </div>
                          <div className="margin-callout-title">{p.title || p.category}</div>
                          <div className="margin-callout-preview">
                            <MathText
                              text={p.why_hard_to_read.slice(0, 58) + (p.why_hard_to_read.length > 58 ? '…' : '')}
                              renderMath={true}
                            />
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

        {/* Honest notice if any proposal wasn't matched to PDF coordinates */}
        {unmatchedProposals.length > 0 && (
          <div className="pdf-unmatched-note">
            <AlertTriangle size={14} />
            <span>
              另有 {unmatchedProposals.length} 条批注（
              {unmatchedProposals.map((p) => `#${proposalIndexMap.get(p.id)}`).join('、')}
              ）因公式或跨页排版未匹配到精确 PDF 坐标，您仍可在右侧精读列表直接审阅、修改并无损回写源码。
            </span>
          </div>
        )}
      </div>

      {/* RICH HOVER POPOVER CARD (instant full diagnostic preview on mouseover!) */}
      {hoveredProposal && hoverAnchor && (
        <div
          className="pdf-hover-popover"
          style={{ left: hoverAnchor.x, top: hoverAnchor.y }}
          onMouseEnter={keepHoverOpen}
          onMouseLeave={scheduleClearHover}
        >
          <div className="popover-header">
            <span className="popover-idx">#{String(proposalIndexMap.get(hoveredProposal.id)).padStart(2, '0')}</span>
            <span className="popover-cat">{hoveredProposal.category || KIND_ZH[hoveredProposal.kind]}</span>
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
                  ? '需核对提示'
                  : hoveredProposal.guard_status === 'BLOCK'
                    ? '高风险告警'
                    : '待核验'}
            </span>
          </div>

          <div className="popover-title">{hoveredProposal.title || hoveredProposal.category}</div>

          <div className="popover-section">
            <div className="popover-label">为什么这里难读</div>
            <div className="popover-text">
              <MathText text={hoveredProposal.why_hard_to_read || '—'} renderMath={true} />
            </div>
          </div>

          {hoveredProposal.reader_misconception && (
            <div className="popover-section">
              <div className="popover-label">读者容易误解</div>
              <div className="popover-text">
                <MathText text={hoveredProposal.reader_misconception} renderMath={true} />
              </div>
            </div>
          )}

          <div className="popover-section">
            <div className="popover-label">建议如何优化</div>
            <div className="popover-text">
              <MathText text={hoveredProposal.how_revised || '—'} renderMath={true} />
            </div>
          </div>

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

          {semanticAuditByPid[hoveredProposal.id] && (
            <div className="popover-audit">
              <Sparkles size={12} />
              <span>
                独立语义复核：<b>{semanticAuditByPid[hoveredProposal.id].verdict}</b> —{' '}
                {semanticAuditByPid[hoveredProposal.id].explanation.slice(0, 90)}
              </span>
            </div>
          )}

          {hoveredProposal.exemplar_ids[0] && exemplars[hoveredProposal.exemplar_ids[0]] && (
            <div className="popover-exemplar">
              <Eye size={12} />
              <span>
                参考原论文 <b>{exemplars[hoveredProposal.exemplar_ids[0]].id}</b>（
                {exemplars[hoveredProposal.exemplar_ids[0]].venue}）：
                {exemplars[hoveredProposal.exemplar_ids[0]].transferable_move.slice(0, 82)}…
              </span>
            </div>
          )}

          <div className="popover-footer">点击红框或页边卡片，即可在右侧面板采纳、手改或签核</div>
        </div>
      )}
    </div>
  );
};
