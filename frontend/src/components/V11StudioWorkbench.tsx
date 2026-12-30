import React, { useState } from 'react';
import {
  BookOpen,
  CheckCircle2,
  Eye,
  FileCheck2,
  Gauge,
  Heading,
  Layers,
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
} from 'lucide-react';
import { useI18n } from '../i18n';

export interface V11GateEvidenceItem {
  gate_id: string;
  status: 'PASS' | 'FAIL' | 'UNKNOWN' | 'NOT_APPLICABLE' | 'STALE';
  artifact_sha256?: string;
  failure_reasons?: string[];
  measurements?: Record<string, unknown>;
}

export interface V11SnapshotPayload {
  policy?: {
    policy_id: string;
    venue: string;
    year: number;
    submission_phase: string;
    main_page_limit?: number | null;
    official_sources?: string[];
    rule_strength?: string;
  } | null;
  page_budget?: {
    status: string;
    total_pages: number;
    main_page_limit?: number | null;
    last_counted_physical_page: number;
    last_counted_page_fill_frac: number;
    page_equivalent_total: number;
    column_inches_total: number;
    appendix_pages: number[];
    reference_pages: number[];
    mandatory_statement_pages: number[];
    mixed_boundary_pages: number[];
    failure_reasons: string[];
  } | null;
  appendix_guidance?: {
    matched_bucket: string;
    with_appendix_n: number;
    recommended_soft_target_pages?: number | null;
    recommended_soft_ceiling_p75?: number | null;
    recommended_upper_warning_p90?: number | null;
    low_sample_exploratory?: boolean;
  } | null;
  title_lab?: {
    original_bundle?: {
      plain_text_title: string;
      running_title: string;
    };
    original_audit?: {
      status: string;
      word_count: number;
      findings: Array<{ code: string; severity: string; message: string }>;
    };
    candidates?: Array<{
      candidate_id: string;
      strategy: string;
      full_title: string;
      running_title: string;
      eligible: boolean;
      rationale: string;
      ineligibility_reason?: string;
    }>;
  } | null;
  appendix_nav?: {
    has_appendix: boolean;
    appendix_sections: Array<{
      letter_or_id: string;
      title: string;
      word_count: number;
      proof_count: number;
      lemma_count: number;
      figure_count: number;
      table_count: number;
      referenced_from_main: boolean;
    }>;
    orphan_appendix_sections: string[];
    untraced_main_theorems: string[];
    unlinked_plain_text_appendix_refs: string[];
  } | null;
  visuals?: {
    opportunities?: Array<{
      opportunity_id: string;
      target_section: string;
      reader_difficulty: string;
      recommended_archetype: string;
      recommended_span: string;
      estimated_page_cost: number;
      funding_hint: string;
      evidence_type_required: string;
    }>;
    audits?: Array<{
      figure_id: string;
      status: string;
      evidence_type: string;
      blocking_reasons: string[];
      axes: {
        syntax_verified: boolean;
        provenance_verified: boolean;
        scientific_verified: boolean;
        geometry_verified: boolean;
        compiled_render_verified: boolean;
        reader_ablation_verified: boolean;
      };
    }>;
  } | null;
  anonymity?: {
    status: string;
    double_blind_required: boolean;
    leaks: Array<{ code: string; severity: string; location: string; snippet: string }>;
  } | null;
  typography?: {
    status: string;
    median_body_font_pt?: number | null;
    max_overfull_hbox_pt?: number;
    undefined_references?: string[];
    issues: Array<{ code: string; severity: string; message: string }>;
  } | null;
  release?: {
    delivery_identity: 'EDITORIAL_DRAFT' | 'VERIFIED_SOURCE' | 'SUBMISSION_READY';
    final_pdf_sha256?: string;
    blocking_gates?: string[];
    stale_gates?: string[];
    gates?: Record<string, V11GateEvidenceItem>;
  } | null;
}

interface Props {
  data: V11SnapshotPayload | null | undefined;
  initialTab?: 'budget' | 'title' | 'appendix' | 'visuals' | 'release';
  onJumpPage?: (page: number) => void;
}

export const V11StudioWorkbench: React.FC<Props> = ({ data, initialTab = 'budget', onJumpPage }) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [tab, setTab] = useState<'budget' | 'title' | 'appendix' | 'visuals' | 'release'>(initialTab);

  if (!data) {
    return (
      <div className="bpl-root">
        <section className="card bpl-section">
          <div className="bpl-kicker">Paper Studio v11.0</div>
          <h2 className="bpl-title">
            {isEn ? 'Space-Constrained Exposition & Submission Workbench' : '有限空间预算表达、配图与投稿合规工作台 (v11.0)'}
          </h2>
          <p className="muted-note">
            {isEn
              ? 'Run a v11 venue & conservation check to populate Budget Thermometer, Title Lab, Appendix Explorer, Visual Lab, and G0–G12 Release Inspector.'
              : '运行 v11 会场与完整性核查后，此处将显示正文页数温度计、标题工坊、附录导航 DAG、六维验图台与 G0–G12 发布门禁。'}
          </p>
        </section>
      </div>
    );
  }

  const budget = data.page_budget;
  const limit = budget?.main_page_limit ?? data.policy?.main_page_limit ?? null;
  const usedPhysical = budget?.last_counted_physical_page ?? 0;
  const fillFrac = budget?.last_counted_page_fill_frac ?? 0;
  const effectiveMain = usedPhysical > 0 ? Math.max(0, usedPhysical - 1 + fillFrac) : 0;
  const pct = limit ? Math.min(130, Math.round((effectiveMain / limit) * 100)) : 0;
  const overLimit = limit !== null && usedPhysical > limit;
  const deliveryId = data.release?.delivery_identity ?? 'EDITORIAL_DRAFT';

  const badgeClass =
    deliveryId === 'SUBMISSION_READY'
      ? 'pill pill-ok'
      : deliveryId === 'VERIFIED_SOURCE'
        ? 'pill pill-info'
        : 'pill pill-warn';

  return (
    <div className="bpl-root">
      <section className="card bpl-section">
        <div className="bpl-head-row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div>
            <div className="bpl-kicker">
              <Gauge size={13} />{' '}
              {isEn
                ? 'Paper Studio v11.0 · Space-Constrained Expression, Visuals & Conservation'
                : 'Paper Studio v11.0 · 有限空间预算表达、配图与全稿守恒工作台'}
            </div>
            <h2 className="bpl-title">
              {data.policy ? `${data.policy.venue} ${data.policy.year} (${data.policy.submission_phase})` : isEn ? 'Manuscript Compliance & Craft' : '投稿合规与精修总控台'}
            </h2>
          </div>

          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className={badgeClass}>
              {deliveryId === 'SUBMISSION_READY' ? <ShieldCheck size={12} /> : <ShieldAlert size={12} />}{' '}
              {deliveryId}
            </span>
            {budget && (
              <span className={`pill ${overLimit ? 'pill-danger' : 'pill-ok'}`}>
                {isEn ? 'Main' : '正文'} {effectiveMain.toFixed(2)} / {limit ?? '∞'}p
              </span>
            )}
            {budget && (
              <span className="pill">
                {isEn ? 'Appendix' : '附录'} {budget.appendix_pages.length}p · {isEn ? 'Total' : '总计'} {budget.total_pages}p
              </span>
            )}
          </div>
        </div>

        <div className="seg-control" style={{ marginTop: 12, flexWrap: 'wrap' }}>
          <button type="button" className={tab === 'budget' ? 'active' : ''} onClick={() => setTab('budget')}>
            <Gauge size={12} /> {isEn ? 'Budget Thermometer' : '页数预算温度计'}
          </button>
          <button type="button" className={tab === 'title' ? 'active' : ''} onClick={() => setTab('title')}>
            <Heading size={12} /> {isEn ? 'Title Lab' : '标题与页眉工坊'}
          </button>
          <button type="button" className={tab === 'appendix' ? 'active' : ''} onClick={() => setTab('appendix')}>
            <Layers size={12} /> {isEn ? 'Appendix Explorer' : '附录与证明导航'}
          </button>
          <button type="button" className={tab === 'visuals' ? 'active' : ''} onClick={() => setTab('visuals')}>
            <Eye size={12} /> {isEn ? 'Visual Lab' : '配图与六维验图'}
          </button>
          <button type="button" className={tab === 'release' ? 'active' : ''} onClick={() => setTab('release')}>
            <FileCheck2 size={12} /> {isEn ? 'G0–G12 Release' : 'G0–G12 发布门禁'}
          </button>
        </div>
      </section>

      {tab === 'budget' && (
        <section className="card bpl-section">
          <h3 style={{ marginTop: 0 }}>{isEn ? 'Compiled Main-Body Physical Limit & Empirical Appendix Ceiling' : '实编译正文硬上限与经典论文附录统计上限'}</h3>
          {budget ? (
            <>
              <div style={{ margin: '10px 0 14px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 6 }}>
                  <span>
                    {isEn ? 'Last counted physical page' : '最后计费物理页'}: <strong>p.{usedPhysical}</strong> ({Math.round(fillFrac * 100)}%)
                    {' · '}
                    {isEn ? 'Soft page-equivalent' : '等效版面占用'}: <strong>{budget.page_equivalent_total.toFixed(2)}p</strong> ({budget.column_inches_total.toFixed(1)} col-in)
                  </span>
                  <strong style={{ color: overLimit ? 'var(--danger)' : 'var(--ok)' }}>
                    {budget.status}
                  </strong>
                </div>
                {limit !== null && (
                  <div style={{ height: 10, borderRadius: 6, background: 'var(--bg-subtle)', overflow: 'hidden', border: '1px solid var(--border)' }}>
                    <div
                      style={{
                        width: `${Math.min(100, pct)}%`,
                        height: '100%',
                        background: overLimit ? 'var(--danger)' : pct > 94 ? 'var(--warn)' : 'var(--ok)',
                      }}
                    />
                  </div>
                )}
              </div>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 10 }}>
                <div className="metric-card">
                  <div className="metric-label">{isEn ? 'Mandatory Statements' : '必填免计声明页'}</div>
                  <div className="metric-val">{budget.mandatory_statement_pages.length ? `p.${budget.mandatory_statement_pages.join(', ')}` : '—'}</div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">{isEn ? 'References' : '参考文献页'}</div>
                  <div className="metric-val">{budget.reference_pages.length}p</div>
                </div>
                <div className="metric-card">
                  <div className="metric-label">{isEn ? 'Appendix Pages' : '附录页数'}</div>
                  <div className="metric-val">{budget.appendix_pages.length}p</div>
                </div>
                {data.appendix_guidance && (
                  <div className="metric-card">
                    <div className="metric-label">
                      {isEn ? `Venue Appendix Stats (${data.appendix_guidance.matched_bucket})` : `该会议经典附录统计 (${data.appendix_guidance.matched_bucket})`}
                    </div>
                    <div className="metric-val" style={{ fontSize: 14 }}>
                      p50: {data.appendix_guidance.recommended_soft_target_pages ?? '—'}p · p75: {data.appendix_guidance.recommended_soft_ceiling_p75 ?? '—'}p · p90: {data.appendix_guidance.recommended_upper_warning_p90 ?? '—'}p
                    </div>
                  </div>
                )}
              </div>

              {budget.failure_reasons.length > 0 && (
                <div className="alert-box alert-danger" style={{ marginTop: 12 }}>
                  {budget.failure_reasons.map((r, i) => (
                    <div key={i}>{r}</div>
                  ))}
                </div>
              )}
              {budget.appendix_pages.length > 0 && onJumpPage && (
                <div style={{ marginTop: 10, display: 'flex', gap: 8 }}>
                  <button type="button" className="btn btn-sm" onClick={() => onJumpPage(1)}>
                    <BookOpen size={12} /> {isEn ? 'Jump to Main p.1' : '跳至正文第 1 页'}
                  </button>
                  <button type="button" className="btn btn-sm" onClick={() => onJumpPage(budget.appendix_pages[0])}>
                    <Layers size={12} /> {isEn ? `Jump to Appendix p.${budget.appendix_pages[0]}` : `跳至附录起点 p.${budget.appendix_pages[0]}`}
                  </button>
                </div>
              )}
            </>
          ) : (
            <p className="muted-note">{isEn ? 'No compiled PDF page budget measured yet.' : '尚未测量实编译 PDF 页数预算。'}</p>
          )}
        </section>
      )}

      {tab === 'title' && (
        <section className="card bpl-section">
          <h3 style={{ marginTop: 0 }}>{isEn ? 'Title & Running Header Candidate Lab' : '标题与页眉多策略候选工坊'}</h3>
          {data.title_lab?.original_bundle ? (
            <>
              <div style={{ marginBottom: 12, padding: 10, borderRadius: 8, background: 'var(--bg-subtle)' }}>
                <div><strong>{isEn ? 'Current Title:' : '当前标题：'}</strong> {data.title_lab.original_bundle.plain_text_title}</div>
                <div style={{ fontSize: 12, opacity: 0.85, marginTop: 4 }}>
                  <strong>{isEn ? 'Running Header:' : '页眉短标题：'}</strong> {data.title_lab.original_bundle.running_title || '—'}
                </div>
              </div>
              {(data.title_lab.candidates || []).map((cand) => (
                <div key={cand.candidate_id} style={{ padding: 10, marginBottom: 8, border: '1px solid var(--border)', borderRadius: 8 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                    <strong>{cand.full_title}</strong>
                    <span className={`pill ${cand.eligible ? 'pill-ok' : 'pill-danger'}`}>
                      {cand.strategy} · {cand.eligible ? 'PASS' : 'BLOCK'}
                    </span>
                  </div>
                  <div style={{ fontSize: 12, marginTop: 4, opacity: 0.85 }}>
                    {isEn ? 'Header' : '页眉'}: <code>{cand.running_title}</code> · {cand.rationale}
                  </div>
                  {cand.ineligibility_reason && (
                    <div style={{ fontSize: 12, color: 'var(--danger)', marginTop: 4 }}>{cand.ineligibility_reason}</div>
                  )}
                </div>
              ))}
            </>
          ) : (
            <p className="muted-note">{isEn ? 'No Title Lab report attached yet.' : '尚未生成标题候选分析。'}</p>
          )}
        </section>
      )}

      {tab === 'appendix' && (
        <section className="card bpl-section">
          <h3 style={{ marginTop: 0 }}>{isEn ? 'Appendix Navigation Map & Theorem-to-Proof Traceability' : '附录导航地图与定理-证明追踪'}</h3>
          {data.appendix_nav && data.appendix_nav.appendix_sections.length > 0 ? (
            <table className="data-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', padding: 6 }}>ID</th>
                  <th style={{ textAlign: 'left', padding: 6 }}>{isEn ? 'Section' : '附录章节'}</th>
                  <th style={{ textAlign: 'right', padding: 6 }}>{isEn ? 'Proofs / Lemmas' : '证明 / 引理'}</th>
                  <th style={{ textAlign: 'right', padding: 6 }}>{isEn ? 'Figs / Tabs' : '图 / 表'}</th>
                  <th style={{ textAlign: 'right', padding: 6 }}>{isEn ? 'Words' : '词数'}</th>
                  <th style={{ textAlign: 'center', padding: 6 }}>{isEn ? 'Linked' : '正文引用'}</th>
                </tr>
              </thead>
              <tbody>
                {data.appendix_nav.appendix_sections.map((sec) => (
                  <tr key={`${sec.letter_or_id}-${sec.title}`} style={{ borderTop: '1px solid var(--border)' }}>
                    <td style={{ padding: 6 }}><strong>{sec.letter_or_id}</strong></td>
                    <td style={{ padding: 6 }}>{sec.title}</td>
                    <td style={{ padding: 6, textAlign: 'right' }}>{sec.proof_count} / {sec.lemma_count}</td>
                    <td style={{ padding: 6, textAlign: 'right' }}>{sec.figure_count} / {sec.table_count}</td>
                    <td style={{ padding: 6, textAlign: 'right' }}>{sec.word_count}</td>
                    <td style={{ padding: 6, textAlign: 'center' }}>{sec.referenced_from_main ? '✓' : '⚠'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="muted-note">{isEn ? 'No appendix sections indexed yet.' : '当前未索引到附录章节。'}</p>
          )}
        </section>
      )}

      {tab === 'visuals' && (
        <section className="card bpl-section">
          <h3 style={{ marginTop: 0 }}>{isEn ? '6-Axis Visual Verification & Missing-Visual Opportunities' : '六维验图清单与高杠杆补图机会'}</h3>
          {(data.visuals?.audits || []).map((v) => (
            <div key={v.figure_id} style={{ padding: 10, marginBottom: 8, border: '1px solid var(--border)', borderRadius: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <strong>{v.figure_id}</strong>
                <span className={`pill ${v.status === 'PASS' ? 'pill-ok' : 'pill-danger'}`}>
                  {v.evidence_type} · {v.status}
                </span>
              </div>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', fontSize: 12, marginTop: 6 }}>
                <span>Syntax {v.axes.syntax_verified ? '✓' : '✗'}</span>
                <span>Provenance {v.axes.provenance_verified ? '✓' : '✗'}</span>
                <span>Scientific {v.axes.scientific_verified ? '✓' : '✗'}</span>
                <span>Geometry {v.axes.geometry_verified ? '✓' : '✗'}</span>
                <span>Compiled Render {v.axes.compiled_render_verified ? '✓' : '✗'}</span>
                <span>Reader Ablation {v.axes.reader_ablation_verified ? '✓' : '—'}</span>
              </div>
            </div>
          ))}
          {(data.visuals?.opportunities || []).map((op) => (
            <div key={op.opportunity_id} style={{ padding: 10, marginBottom: 8, background: 'var(--bg-subtle)', borderRadius: 8 }}>
              <strong>{op.opportunity_id} · {op.target_section}</strong> ({op.recommended_archetype}, ~{op.estimated_page_cost}p)
              <div style={{ fontSize: 12, marginTop: 4 }}>{op.reader_difficulty}</div>
              <div style={{ fontSize: 12, opacity: 0.85, marginTop: 2 }}>{isEn ? 'Space funding:' : '空间筹措：'} {op.funding_hint}</div>
            </div>
          ))}
        </section>
      )}

      {tab === 'release' && (
        <section className="card bpl-section">
          <h3 style={{ marginTop: 0 }}>{isEn ? 'Unified G0–G12 Release Gate Evidence' : 'G0–G12 统一发布门禁证据面板'}</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(175px, 1fr))', gap: 8 }}>
            {Object.entries(data.release?.gates || {}).map(([gid, ev]) => (
              <div key={gid} style={{ padding: 8, borderRadius: 8, border: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong>{gid}</strong>
                  <span
                    className={`pill ${
                      ev.status === 'PASS'
                        ? 'pill-ok'
                        : ev.status === 'NOT_APPLICABLE'
                          ? ''
                          : ev.status === 'STALE' || ev.status === 'UNKNOWN'
                            ? 'pill-warn'
                            : 'pill-danger'
                    }`}
                  >
                    {ev.status === 'PASS' ? <CheckCircle2 size={11} /> : <AlertTriangle size={11} />} {ev.status}
                  </span>
                </div>
                {ev.failure_reasons && ev.failure_reasons.length > 0 && (
                  <div style={{ fontSize: 11, color: 'var(--danger)', marginTop: 4 }}>{ev.failure_reasons[0]}</div>
                )}
              </div>
            ))}
          </div>
          {data.anonymity && (
            <div style={{ marginTop: 12, fontSize: 12 }}>
              <strong>{isEn ? 'Double-Blind Anonymity:' : '双盲匿名检查：'}</strong> {data.anonymity.status} ({data.anonymity.leaks.length} findings)
            </div>
          )}
          {data.typography && (
            <div style={{ marginTop: 6, fontSize: 12 }}>
              <strong>{isEn ? 'PDF Typography:' : 'PDF 排版质量：'}</strong> {data.typography.status}
              {data.typography.median_body_font_pt ? ` · Body ${data.typography.median_body_font_pt}pt` : ''}
            </div>
          )}
        </section>
      )}
    </div>
  );
};
