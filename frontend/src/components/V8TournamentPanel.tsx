import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Compass,
  FlaskConical,
  GitBranch,
  Layers,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { APP_NAME_VERSION } from '../version';
import { MathText } from './MathText';
import type {
  AlignmentEdge,
  DiscoveryBlueprint,
  ReleaseCertificate,
  TournamentRouteItem,
} from '../types';

interface Props {
  routes: TournamentRouteItem[];
  recommendedRouteId?: string | null;
  selectedRouteId?: string | null;
  onSelectRoute?: (routeId: string) => void;
  discoveryBlueprints: DiscoveryBlueprint[];
  alignmentEdges?: AlignmentEdge[];
  releaseCertificate?: ReleaseCertificate | null;
  currentCandidateHash?: string | null;
  onJumpToPage?: (beforePage?: number | null, afterPage?: number | null) => void;
}

export const V8TournamentPanel: React.FC<Props> = ({
  routes,
  recommendedRouteId,
  selectedRouteId,
  onSelectRoute,
  discoveryBlueprints,
  alignmentEdges = [],
  releaseCertificate,
  currentCandidateHash,
  onJumpToPage,
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [subTab, setSubTab] = useState<'tournament' | 'discovery' | 'provenance'>('tournament');
  const [expandedRoute, setExpandedRoute] = useState<string | null>(
    recommendedRouteId ?? routes[0]?.route_id ?? null,
  );

  return (
    <div className="bpl-root">
      <section className="card bpl-section">
        <div className="bpl-head-row">
          <div>
            <div className="bpl-kicker">
              <GitBranch size={13} />{' '}
              {isEn
                ? `${APP_NAME_VERSION} · Whole-Paper Architecture Compiler & Discovery Workbench`
                : `${APP_NAME_VERSION} · 全稿结构事务编译器与导师级科学共创台`}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? 'Whole-Paper Architecture Tournament, Isolated Discovery & Many-to-Many Provenance'
                : '全稿架构竞技场、独立科学共创台与多对多溯源证明'}
            </h2>
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            {releaseCertificate &&
            releaseCertificate.export_kind === 'verified' &&
            !releaseCertificate.synthetic_unverified &&
            (!currentCandidateHash || releaseCertificate.candidate_hash === currentCandidateHash) ? (
              <span
                className="pill pill-ok"
                title={`Verified Release Certificate H_C: ${releaseCertificate.candidate_hash}`}
              >
                <ShieldCheck size={12} /> {isEn ? 'Verified Release' : '已签章验证版'}{' '}
                <code>{releaseCertificate.candidate_hash.slice(0, 8)}</code>
              </span>
            ) : (
              <span
                className="pill pill-warn"
                title={
                  releaseCertificate?.missing_evidence?.join(' · ') ||
                  'No persisted release_certificate.json issued for accepted candidate'
                }
              >
                <ShieldAlert size={12} />{' '}
                {isEn ? 'Unverified Draft (No Certificate)' : '未验证草稿（未签章）'}
                {releaseCertificate?.candidate_hash ? (
                  <>
                    {' '}
                    <code>{releaseCertificate.candidate_hash.slice(0, 8)}</code>
                  </>
                ) : null}
              </span>
            )}
            <div className="seg-control">
              <button
                type="button"
                className={subTab === 'tournament' ? 'active' : ''}
                onClick={() => setSubTab('tournament')}
              >
                <Sparkles size={12} /> {isEn ? `Routes (${routes.length})` : `多路线对比 (${routes.length})`}
              </button>
              <button
                type="button"
                className={subTab === 'discovery' ? 'active' : ''}
                onClick={() => setSubTab('discovery')}
              >
                <FlaskConical size={12} />{' '}
                {isEn ? `Discovery (${discoveryBlueprints.length})` : `科学共创 (${discoveryBlueprints.length})`}
              </button>
              <button
                type="button"
                className={subTab === 'provenance' ? 'active' : ''}
                onClick={() => setSubTab('provenance')}
              >
                <Layers size={12} />{' '}
                {isEn ? `Provenance (${alignmentEdges.length})` : `多对多溯源 (${alignmentEdges.length})`}
              </button>
            </div>
          </div>
        </div>

        {/* 1. GATE 1 MULTI-ROUTE TOURNAMENT & END-TO-END PROTOTYPE ARENA */}
        {subTab === 'tournament' && (
          <div>
            <p className="bpl-muted" style={{ marginBottom: 12 }}>
              {isEn
                ? 'Constrained optimization: scientifically unsafe routes are eliminated first. Among admissible routes (including Original Order), compare full end-to-end prototypes across comprehension, held-out transfer, boundary retention, and lunch-table retelling before authorizing drafting.'
                : '约束优化排序：先硬淘汰任何存在科学保真风险的路线；在安全路线（含原序对照）中显式对比理解正确率、迁移力、边界保持与午饭三句话复述，最终拍板权归作者。'}
            </p>
            {routes.length === 0 ? (
              <div className="bpl-empty-note">
                {isEn
                  ? 'No materialized Architecture Tournament results persisted yet. Export a packet via `paperstudio v8-tournament <project>` or run the v10 orchestrator to materialize and evaluate competing routes.'
                  : '当前项目尚未持久化多架构竞选结果。可通过 `paperstudio v8-tournament <project>` 导出任务包或运行 v10 编排器物化并盲评竞争路线。'}
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                {routes.map((r) => {
                  const isRec = r.route_id === recommendedRouteId;
                  const isSel = r.route_id === selectedRouteId;
                  const isOpen = expandedRoute === r.route_id;
                  return (
                    <div
                      key={r.route_id}
                      className="bpl-move-card"
                      style={{
                        borderColor: isSel
                          ? 'var(--emerald)'
                          : !r.feasible
                            ? 'var(--crimson)'
                            : isRec
                              ? 'var(--blue)'
                              : undefined,
                      }}
                    >
                      <div className="bpl-move-top" style={{ alignItems: 'center' }}>
                        <span className={`pill ${!r.feasible ? 'pill-red' : isRec ? 'pill-ok' : 'pill-blue'}`}>
                          {r.route_id}
                        </span>
                        <strong style={{ fontSize: 13.5 }}>{r.label}</strong>
                        {r.is_original && (
                          <span className="pill">{isEn ? 'Original Baseline' : '原稿对照'}</span>
                        )}
                        {isRec && r.feasible && (
                          <span className="pill pill-ok">
                            <CheckCircle2 size={11} /> {isEn ? 'Recommended' : '约束最优推荐'}
                          </span>
                        )}
                        {!r.feasible && (
                          <span className="pill pill-red">
                            <AlertTriangle size={11} /> {isEn ? 'Eliminated (Fidelity Risk)' : '已淘汰（保真风险）'}
                          </span>
                        )}
                        {r.constrained_score !== undefined && r.feasible && (
                          <span className="bpl-mono" style={{ marginLeft: 'auto', fontWeight: 600 }}>
                            {r.constrained_score.toFixed(2)}/10
                          </span>
                        )}
                        <button
                          type="button"
                          className="btn btn-sm"
                          style={{ marginLeft: r.constrained_score !== undefined && r.feasible ? 8 : 'auto' }}
                          onClick={() => setExpandedRoute(isOpen ? null : r.route_id)}
                        >
                          {isOpen ? (isEn ? 'Collapse' : '收起') : isEn ? 'Inspect Prototype' : '查看端到端原型'}
                        </button>
                        {onSelectRoute && r.feasible && (
                          <button
                            type="button"
                            className={`btn btn-sm ${isSel ? 'btn-ok' : 'btn-primary'}`}
                            onClick={() => onSelectRoute(r.route_id)}
                          >
                            {isSel
                              ? isEn
                                ? 'Authorized'
                                : '已选定路线'
                              : isEn
                                ? 'Authorize Route'
                                : '授权此路线'}
                          </button>
                        )}
                      </div>

                      {r.infeasibility_reasons && r.infeasibility_reasons.length > 0 && (
                        <div style={{ fontSize: 12, color: 'var(--crimson)', marginTop: 6 }}>
                          {r.infeasibility_reasons.join(' · ')}
                        </div>
                      )}

                      {r.scores && (
                        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 8, fontSize: 11.5 }}>
                          <span>
                            {isEn ? 'Understand' : '理解'}: <b className="bpl-mono">{r.scores.understanding?.toFixed(1) ?? '—'}</b>
                          </span>
                          <span>
                            {isEn ? 'Transfer' : '迁移'}: <b className="bpl-mono">{r.scores.transfer?.toFixed(1) ?? '—'}</b>
                          </span>
                          <span>
                            {isEn ? 'Boundary' : '边界'}: <b className="bpl-mono">{r.scores.boundary_retention?.toFixed(1) ?? '—'}</b>
                          </span>
                          <span>
                            {isEn ? 'Lunch Retell' : '午饭复述'}: <b className="bpl-mono">{r.scores.lunch_retelling?.toFixed(1) ?? '—'}</b>
                          </span>
                          <span>
                            {isEn ? 'Pull' : '好奇牵引'}: <b className="bpl-mono">{r.scores.curiosity_pull?.toFixed(1) ?? '—'}</b>
                          </span>
                          <span>
                            {isEn ? 'Voice' : '声线'}: <b className="bpl-mono">{r.scores.author_voice?.toFixed(1) ?? '—'}</b>
                          </span>
                        </div>
                      )}

                      {isOpen && (
                        <div style={{ marginTop: 10, paddingTop: 10, borderTop: '1px solid var(--border)' }}>
                          {r.tradeoff_summary && (
                            <p className="bpl-move-text">
                              <b>{isEn ? 'Principal Trade-Off: ' : '核心取舍：'}</b>
                              <MathText text={r.tradeoff_summary} renderMath={true} />
                            </p>
                          )}
                          {r.disposable_preview && (
                            <div
                              style={{
                                marginTop: 8,
                                padding: '10px 12px',
                                borderRadius: 8,
                                background: 'var(--bg-subtle)',
                                border: '1px dashed var(--border)',
                              }}
                            >
                              <div className="bpl-kicker" style={{ marginBottom: 4 }}>
                                {isEn
                                  ? 'DISPOSABLE GATE 1 PROTOTYPE (NOT A MANUSCRIPT EDIT · ~180 WORDS)'
                                  : 'Gate 1 一次性试读样稿（非正文修改 · 约 180 词开篇与公式转折）'}
                              </div>
                              <div style={{ fontSize: 12.5, lineHeight: 1.65 }}>
                                <MathText text={r.disposable_preview} renderMath={true} />
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* 2. ISOLATED AUTHOR DISCOVERY WORKBENCH */}
        {subTab === 'discovery' && (
          <div>
            <div
              style={{
                padding: '8px 12px',
                borderRadius: 8,
                background: 'var(--warn-bg)',
                color: 'var(--ink)',
                fontSize: 12,
                marginBottom: 12,
                border: '1px solid var(--border)',
              }}
            >
              <b>{isEn ? 'Strictly Isolated Scientific Co-Creation: ' : '严格隔离的导师级科学共创台：'}</b>
              {isEn
                ? 'Proposed experiments, falsification controls, and blank-panel Figure 1 storyboards are NEVER inserted into manuscript prose until actually executed.'
                : '此处输出的补充诊断实验、可能证伪自身假说的对照与空白面板图 1 分镜均标注 PROPOSED_NOT_MEASURED，在您实测前绝不写入论文正文。'}
            </div>
            {discoveryBlueprints.length === 0 ? (
              <div className="bpl-empty-note">
                {isEn
                  ? 'No missing scientific anchors detected — existing manuscript evidence supports the core argument.'
                  : '未发现必须补做新实验才能成立的科学缺口；当前稿件已有证据已足以支撑重构论证。'}
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                {discoveryBlueprints.map((bp, i) => (
                  <div key={bp.discovery_id || i} className="bpl-move-card">
                    <div className="bpl-move-top">
                      <span className="pill pill-warn">{bp.discovery_id || `DISC-${i + 1}`}</span>
                      <strong>{bp.unresolved_question}</strong>
                      {bp.falsifies_preferred_hypothesis_possible && (
                        <span className="pill pill-purple" style={{ marginLeft: 'auto' }}>
                          {isEn ? 'Can Falsify Preferred Hypothesis' : '可证伪当前偏好假说'}
                        </span>
                      )}
                    </div>
                    <p className="bpl-move-text">
                      <b>{isEn ? 'Minimal Discriminating Intervention: ' : '最小可区分实验/推导：'}</b>
                      <MathText text={bp.minimal_discriminating_intervention} renderMath={true} />
                    </p>
                    {bp.competing_explanations.length > 0 && (
                      <p className="bpl-move-text">
                        <b>{isEn ? 'Competing Explanations: ' : '竞争解释：'}</b>
                        {bp.competing_explanations.join(' vs. ')}
                      </p>
                    )}
                    {bp.fixed_controls.length > 0 && (
                      <p className="bpl-move-text">
                        <b>{isEn ? 'Fixed Controls: ' : '固定变量与对照：'}</b>
                        {bp.fixed_controls.join(' · ')}
                      </p>
                    )}
                    {bp.figure_storyboard_panels && bp.figure_storyboard_panels.length > 0 && (
                      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8, marginTop: 8 }}>
                        {bp.figure_storyboard_panels.map((pan, pi) => (
                          <div
                            key={pi}
                            style={{
                              padding: '8px 10px',
                              borderRadius: 6,
                              border: '1px dashed var(--border)',
                              background: 'var(--bg-subtle)',
                              fontSize: 11.5,
                            }}
                          >
                            <div style={{ fontWeight: 600, marginBottom: 2 }}>
                              {pan.panel_label || `Panel ${String.fromCharCode(65 + pi)}`} ·{' '}
                              <span style={{ color: 'var(--warn)' }}>PROPOSED_NOT_MEASURED</span>
                            </div>
                            <div>{pan.purpose}</div>
                            {pan.axes_or_encoding && (
                              <div className="bpl-muted" style={{ marginTop: 2 }}>
                                {pan.axes_or_encoding}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* 3. MANY-TO-MANY BILATERAL PDF SEMANTIC PROVENANCE */}
        {subTab === 'provenance' && (
          <div>
            <p className="bpl-muted" style={{ marginBottom: 10 }}>
              {isEn
                ? 'Every reconstructed split, merge, or cross-section relocation tracks explicit many-to-many semantic provenance across nonadjacent original and revised PDF pages.'
                : '每一次整节重构、拆分、合并或跨节移位均保留完整多对多语义溯源边，点击即可在双边 PDF 中跨页同步定位。'}
            </p>
            {alignmentEdges.length === 0 ? (
              <div className="bpl-empty-note">
                {isEn
                  ? 'No many-to-many structural reconstruction edges yet (current draft uses standard span proposals).'
                  : '当前草稿尚未包含跨段/整节结构编译边（当前为常规段落修改）。'}
              </div>
            ) : (
              <div className="table-scroll-x">
                <table className="data-table bpl-bench-table">
                  <thead>
                    <tr>
                      <th>{isEn ? 'Edge' : '溯源边'}</th>
                      <th>{isEn ? 'Relation' : '变换类型'}</th>
                      <th>{isEn ? 'Original → Revised Page' : '原稿页 → 改后页'}</th>
                      <th>{isEn ? 'Confidence' : '定位置信度'}</th>
                      <th>{isEn ? 'Jump' : '定位'}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {alignmentEdges.map((ed) => (
                      <tr key={ed.edge_id}>
                        <td className="bpl-mono">{ed.edge_id}</td>
                        <td>
                          <span className="pill pill-blue">{ed.relation_type}</span>
                          {ed.provenance_kind === 'inferred_fallback' && (
                            <span className="pill pill-warn" style={{ marginLeft: 4 }}>
                              {isEn ? 'Inferred (uncompiled)' : '推断映射（未经编译）'}
                            </span>
                          )}
                        </td>
                        <td className="bpl-mono">
                          p.{ed.original_pdf_page ?? '—'} → p.{ed.revised_pdf_page ?? '—'}
                        </td>
                        <td>{ed.localization_confidence}</td>
                        <td>
                          {onJumpToPage && (ed.original_pdf_page || ed.revised_pdf_page) ? (
                            <button
                              type="button"
                              className="btn btn-sm"
                              onClick={() => onJumpToPage(ed.original_pdf_page, ed.revised_pdf_page)}
                            >
                              <Compass size={12} /> {isEn ? 'Jump' : '跨页跳转'}
                            </button>
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
};
