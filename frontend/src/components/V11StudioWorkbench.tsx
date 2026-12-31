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
import { APP_NAME_VERSION } from '../version';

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
  v12_forensics?: {
    physical_pages?: number;
    math_text_layer_trusted?: boolean;
    silent_math_erasure_suspected?: boolean;
    missing_operator_tounicode_fonts?: string[];
    ghost_xobject_pages?: number[];
    legend_overflow_count?: number;
    color_polarity_conflicts?: string[];
    reading_order_breaks?: number;
  } | null;
  v12_four_channels?: {
    composite_total_score_banned?: boolean;
    engineering_usability_status?: string;
    simulated_eval_status?: string;
    human_effect_status?: string;
    non_compensable_blockers?: string[];
    recommendation?: string;
  } | null;
  v12_venue_layers?: {
    official_url?: string;
    verified_date?: string;
    template_status?: string;
    literature_counterexample_note?: string;
    author_preference_note?: string;
  } | null;
}

interface Props {
  data: V11SnapshotPayload | null | undefined;
  initialTab?: 'budget' | 'title' | 'appendix' | 'visuals' | 'release' | 'v12';
  onJumpPage?: (page: number) => void;
}

export const V11StudioWorkbench: React.FC<Props> = ({ data, initialTab = 'budget', onJumpPage }) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [tab, setTab] = useState<'budget' | 'title' | 'appendix' | 'visuals' | 'release' | 'v12'>(initialTab);

  if (!data) {
    return (
      <div className="bpl-root">
        <section className="card bpl-section">
          <div className="bpl-kicker">{APP_NAME_VERSION}</div>
          <h2 className="bpl-title">
            {isEn ? 'Space-Constrained Exposition & Submission Workbench' : '有限空间预算表达、配图与投稿合规工作台'}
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
                ? `${APP_NAME_VERSION} · Space-Constrained Expression, Visuals & Conservation`
                : `${APP_NAME_VERSION} · 有限空间预算表达、配图与全稿守恒工作台`}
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
          <button type="button" className={tab === 'v12' ? 'active' : ''} onClick={() => setTab('v12')}>
            <ShieldCheck size={12} /> {isEn ? 'v12 Forensics & 4-Channel' : 'v12 取证与四通道评测'}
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

      {tab === 'v12' && (
        <section className="card bpl-section" data-testid="v12-forensics-4channel-panel">
          <h3 style={{ marginTop: 0 }}>
            {isEn
              ? 'v12.0 Extraction Coverage, Embedded Forensics & Anti-Goodhart 4-Channel Board'
              : 'v12.0 抽取覆盖、嵌入版面取证与反刷分四通道评测'}
          </h3>
          <div style={{ padding: 10, borderRadius: 8, background: 'var(--bg-subtle)', marginBottom: 12, fontSize: 12 }}>
            <strong>
              {isEn
                ? 'Anti-Goodhart Governance Active: Composite total-score auto-acceptance is disabled.'
                : '反刷分治理生效：已禁用综合总分自动采纳与高分抵消科学/样式错误。'}
            </strong>{' '}
            {isEn
              ? 'Mechanical checks, dev diagnostics, isolated held-out tests, and real human first-read outcomes are reported strictly separately.'
              : '机械核验、开发诊断、隔离保留评测与真人首读结论严格分通道独立展示。'}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 10, marginBottom: 12 }}>
            <div style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
              <strong>{isEn ? '1. Mechanical Integrity' : '1. 机械核验'}</strong>
              <div style={{ fontSize: 12, marginTop: 4 }}>
                {data.v12_four_channels?.engineering_usability_status ?? 'PENDING'} ·{' '}
                {isEn ? 'Ghost XObjects:' : '幽灵全页对象：'} {data.v12_forensics?.ghost_xobject_pages?.length ?? 0} ·{' '}
                {isEn ? 'Legend Overflows:' : '图例越界：'} {data.v12_forensics?.legend_overflow_count ?? 0}
              </div>
              <div style={{ fontSize: 11, opacity: 0.85, marginTop: 4 }}>
                {isEn ? 'Math CMap Trusted:' : '数学字库映射可信：'}{' '}
                {data.v12_forensics?.math_text_layer_trusted === false ? 'NO (Isolated)' : 'YES'} ·{' '}
                {isEn ? 'Color Conflicts:' : '配色反转：'} {data.v12_forensics?.color_polarity_conflicts?.length ?? 0} ·{' '}
                {isEn ? 'Reading Breaks:' : '跨栏断句：'} {data.v12_forensics?.reading_order_breaks ?? 0}
              </div>
            </div>

            <div style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
              <strong>{isEn ? '2. Isolated Held-Out Eval' : '2. 隔离保留评测'}</strong>
              <div style={{ fontSize: 12, marginTop: 4 }}>
                {data.v12_four_channels?.simulated_eval_status ?? 'INTERNAL_SIMULATION_ONLY'}
              </div>
              <div style={{ fontSize: 11, opacity: 0.85, marginTop: 4 }}>
                {isEn
                  ? 'Original manuscript is always permitted to win; tuned cases downgrade automatically.'
                  : '明确允许原稿胜出；凡经调试/查看的样本自动降级为公开回归例。'}
              </div>
            </div>

            <div style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8 }}>
              <strong>{isEn ? '3. Real Human Reader' : '3. 真实读者首读'}</strong>
              <div style={{ fontSize: 12, marginTop: 4 }}>
                <span className="pill pill-warn">
                  {data.v12_four_channels?.human_effect_status ?? 'HUMAN_UNVERIFIED'} ·{' '}
                  {isEn ? 'Awaiting Enrolled Human Readers' : '真人效果待验证'}
                </span>
              </div>
              <div style={{ fontSize: 11, opacity: 0.85, marginTop: 4 }}>
                {isEn
                  ? 'Use the bundled Offline Blind-Read Kit for real human transfer & delayed recall.'
                  : '请使用随附离线盲读工具包收集真实读者迁移与隔日记忆。'}
              </div>
            </div>
          </div>

          {data.v12_venue_layers && (
            <div style={{ padding: 10, border: '1px solid var(--border)', borderRadius: 8, fontSize: 12 }}>
              <strong>{isEn ? '3-Layer Venue Separation (Official vs. Literature vs. Author)' : '会刊三层分离（官方规定 / 文献观察 / 作者选择）'}</strong>
              <div style={{ marginTop: 4 }}>
                <strong>{isEn ? 'Official:' : '官方规定：'}</strong> {data.v12_venue_layers.template_status ?? 'UNKNOWN'}
                {data.v12_venue_layers.verified_date ? ` (${data.v12_venue_layers.verified_date})` : ''}{' '}
                {data.v12_venue_layers.official_url ? `· ${data.v12_venue_layers.official_url}` : ''}
              </div>
              {data.v12_venue_layers.literature_counterexample_note && (
                <div style={{ marginTop: 3 }}>
                  <strong>{isEn ? 'Literature (Advisory):' : '文献观察（仅供参考）：'}</strong>{' '}
                  {data.v12_venue_layers.literature_counterexample_note}
                </div>
              )}
              {data.v12_venue_layers.author_preference_note && (
                <div style={{ marginTop: 3 }}>
                  <strong>{isEn ? 'Author Choice:' : '作者选择：'}</strong> {data.v12_venue_layers.author_preference_note}
                </div>
              )}
            </div>
          )}
        </section>
      )}
    </div>
  );
};
