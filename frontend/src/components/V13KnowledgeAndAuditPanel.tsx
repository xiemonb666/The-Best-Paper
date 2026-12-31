import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Database,
  FileCheck2,
  FlaskConical,
  Scale,
  ShieldAlert,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { APP_NAME_VERSION } from '../version';

export interface V13OfficialVenueRuleRow {
  id: string;
  venue: string;
  year: number;
  rule: string;
  locator: string;
  source: string;
  details?: Record<string, unknown>;
}

export interface V13DescriptiveStyleStatRow {
  id: string;
  metric: string;
  cohort: string;
  unit: string;
  value: number | null;
  total_n: number;
  applicable_n: number;
  measurable_n: number;
  missing_breakdown: {
    STRUCTURALLY_NA?: number;
    EXTRACTION_FAILED?: number;
    EVIDENCE_CONFLICT?: number;
  };
  source: string;
  details?: Record<string, unknown>;
}

export interface V13MechanismHypothesisRow {
  id: string;
  hypothesis: string;
  locator: string;
  counterexample: string;
  failure_mode: string;
  deletion_test: string;
  source: string;
  details?: Record<string, unknown>;
}

export interface V13ReaderTestedInterventionRow {
  id: string;
  intervention: string;
  reader_group: string;
  readers_n: number;
  status: 'HUMAN_VERIFIED';
  outcome: string;
  evidence: string;
  source: string;
  details?: Record<string, unknown>;
}

export interface V13KnowledgeTablesPayload {
  schema_version: string;
  source_sha256?: string;
  reaudit_sha256?: string;
  v13_to_v14_correction_diff_count?: number;
  missing_case_sensitivity_bounds?: {
    warning?: string;
    intro_paragraph_count?: {
      median_difference_bounds?: [number, number] | null;
      classics_134?: { measured?: number; missing_applicable?: number; median_measured?: number; median_lower?: number; median_upper?: number };
      controls_v13_unconfounded?: { measured?: number; missing_applicable?: number; median_measured?: number; median_lower?: number; median_upper?: number };
    };
  };
  grid_2x2_extractor_x_classifier?: Record<string, unknown>;
  official_venue_rules: {
    table: string;
    schema_version: string;
    verified_date_utc?: string | null;
    policy_separation_note?: string | null;
    rows: V13OfficialVenueRuleRow[];
  };
  descriptive_style_stats: {
    table: string;
    schema_version: string;
    generated_utc?: string | null;
    descriptive_only_guard?: string | null;
    rows: V13DescriptiveStyleStatRow[];
  };
  mechanism_hypotheses: {
    table: string;
    schema_version: string;
    evidence_level?: string | null;
    promotion_guard?: string | null;
    rows: V13MechanismHypothesisRow[];
  };
  reader_tested_interventions: {
    table: string;
    schema_version: string;
    status?: 'HUMAN_UNVERIFIED' | 'HUMAN_VERIFIED' | null;
    honesty_policy?: string | null;
    rows: V13ReaderTestedInterventionRow[];
  };
}

interface Props {
  tables: V13KnowledgeTablesPayload | null;
  loading?: boolean;
  error?: string | null;
}

type TableTab = 'venue' | 'stats' | 'mechanisms' | 'human';

export const V13KnowledgeAndAuditPanel: React.FC<Props> = ({ tables, loading = false, error = null }) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [activeTab, setActiveTab] = useState<TableTab>('venue');
  const [cohortFilter, setCohortFilter] = useState<string>('all');
  const [expandedStatId, setExpandedStatId] = useState<string | null>(null);

  const cohorts = useMemo(() => {
    if (!tables) return [];
    const set = new Set<string>();
    for (const r of tables.descriptive_style_stats.rows) set.add(r.cohort);
    return Array.from(set);
  }, [tables]);

  const filteredStats = useMemo(() => {
    if (!tables) return [];
    const rows = tables.descriptive_style_stats.rows;
    return cohortFilter === 'all' ? rows : rows.filter((r) => r.cohort === cohortFilter);
  }, [tables, cohortFilter]);

  if (loading) {
    return (
      <section className="card bpl-section" data-testid="v13-knowledge-tables-panel">
        <div className="bpl-kicker">{APP_NAME_VERSION} · Knowledge Separation</div>
        <p className="muted-note">{isEn ? 'Loading separated 4-table knowledge base…' : '正在加载四张分离知识表…'}</p>
      </section>
    );
  }

  if (error || !tables) {
    return (
      <section className="card bpl-section" data-testid="v13-knowledge-tables-panel">
        <div className="bpl-kicker">{APP_NAME_VERSION} · Knowledge Separation</div>
        <p className="muted-note" style={{ color: error ? 'var(--crimson)' : undefined }}>
          {error || (isEn ? 'Separated knowledge tables unavailable.' : '尚未加载知识表。')}
        </p>
      </section>
    );
  }

  const humanRows = tables.reader_tested_interventions.rows || [];
  const humanVerified = humanRows.length > 0;

  return (
    <div className="bpl-root" data-testid="v13-knowledge-tables-panel" style={{ marginBottom: 16 }}>
      <section className="card bpl-section">
        <div className="bpl-head-row" style={{ gap: 12, flexWrap: 'wrap' }}>
          <div>
            <div className="bpl-kicker">
              <Database size={13} />{' '}
              {isEn
                ? `${APP_NAME_VERSION} · Strictly Separated 4-Table Evidence Architecture (schema v${tables.schema_version || '13.0'}, No Composite Score)`
                : `${APP_NAME_VERSION} · 严格分离四表知识库（表架构 v${tables.schema_version || '13.0'} · 禁用单一总分）`}
            </div>
            <h2 className="bpl-title">
              {isEn ? 'Four-Table Scientific Writing Knowledge Base' : '科研写作四表分离证据库'}
            </h2>
            {tables.source_sha256 && (
              <div className="muted-note" style={{ fontSize: 11, marginTop: 2 }}>
                {isEn ? 'Single-Source SHA-256:' : '同源数据指纹：'}{' '}
                <code data-testid="v14-tables-sha256">{tables.source_sha256.slice(0, 12)}</code>
                {tables.missing_case_sensitivity_bounds?.intro_paragraph_count?.median_difference_bounds && (
                  <>
                    {' · '}
                    {isEn ? 'Intro-Para Missing Sensitivity Bound (NOT CI):' : '引言段数缺失敏感性界（非置信区间）：'}{' '}
                    <code>
                      [{tables.missing_case_sensitivity_bounds.intro_paragraph_count.median_difference_bounds[0]},{' '}
                      {tables.missing_case_sensitivity_bounds.intro_paragraph_count.median_difference_bounds[1]}]
                    </code>
                  </>
                )}
              </div>
            )}
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
            <span className="pill pill-ok">
              <ShieldCheck size={11} /> {isEn ? 'Composite Score Banned' : '已禁用单一总分'}
            </span>
            <span className="pill">
              {tables.official_venue_rules.rows.length} {isEn ? 'Official Rules' : '条官方规则'}
            </span>
            <span className="pill">
              {tables.descriptive_style_stats.rows.length} {isEn ? 'Style Stats' : '条描述统计'}
            </span>
            <span className="pill">
              {tables.mechanism_hypotheses.rows.length} {isEn ? 'Primary Mechanisms' : '篇一手经典机制'}
            </span>
            <span className={`pill ${humanVerified ? 'pill-ok' : 'pill-warn'}`}>
              <Users size={11} /> {humanVerified ? `HUMAN_VERIFIED (${humanRows.length})` : 'HUMAN_UNVERIFIED (0)'}
            </span>
          </div>
        </div>

        <div className="seg-control" style={{ marginTop: 12, flexWrap: 'wrap' }}>
          <button
            type="button"
            className={activeTab === 'venue' ? 'active' : ''}
            onClick={() => setActiveTab('venue')}
          >
            <Scale size={12} /> {isEn ? '1. Official Venue Rules' : '1. 官方会刊硬规则'} ({tables.official_venue_rules.rows.length})
          </button>
          <button
            type="button"
            className={activeTab === 'stats' ? 'active' : ''}
            onClick={() => setActiveTab('stats')}
          >
            <Database size={12} /> {isEn ? '2. Descriptive Style Stats' : '2. 描述性文风统计'} ({tables.descriptive_style_stats.rows.length})
          </button>
          <button
            type="button"
            className={activeTab === 'mechanisms' ? 'active' : ''}
            onClick={() => setActiveTab('mechanisms')}
          >
            <FlaskConical size={12} /> {isEn ? '3. Mechanism Hypotheses' : '3. 一手经典机制假设'} ({tables.mechanism_hypotheses.rows.length})
          </button>
          <button
            type="button"
            className={activeTab === 'human' ? 'active' : ''}
            onClick={() => setActiveTab('human')}
          >
            <Users size={12} /> {isEn ? '4. Reader-Tested Interventions' : '4. 真实读者验证记录'} ({humanRows.length})
          </button>
        </div>
      </section>

      {activeTab === 'venue' && (
        <section className="card bpl-section" data-testid="v13-table-official-venue-rules">
          <div style={{ fontSize: 12, marginBottom: 10, padding: 10, borderRadius: 8, background: 'var(--bg-subtle)' }}>
            <strong>{isEn ? 'Authority Scope:' : '权威边界：'}</strong>{' '}
            {tables.official_venue_rules.policy_separation_note ||
              (isEn
                ? 'Only official venue rules carry normative compliance authority. Author preferences and descriptive stats are strictly separated.'
                : '仅本表承载规范性硬约束；作者偏好与语料描述统计严格隔离。')}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {tables.official_venue_rules.rows.map((row) => (
              <div key={row.id} style={{ padding: 12, borderRadius: 8, border: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6 }}>
                  <span className="pill pill-blue bpl-mono">{row.id}</span>
                  <strong>
                    {row.venue} {row.year}
                  </strong>
                  <span className="pill pill-ok" style={{ marginLeft: 'auto' }}>
                    <FileCheck2 size={11} /> {isEn ? 'Official Policy' : '官方条文'}
                  </span>
                </div>
                <div style={{ fontSize: 13, lineHeight: 1.55 }}>{row.rule}</div>
                <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 6 }}>
                  <b>{isEn ? 'Locator:' : '条款定位：'}</b> {row.locator} ·{' '}
                  <a href={row.source} target="_blank" rel="noreferrer" style={{ color: 'var(--cobalt, #60a5fa)', textDecoration: 'underline' }}>
                    {row.source}
                  </a>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {activeTab === 'stats' && (
        <section className="card bpl-section" data-testid="v13-table-descriptive-style-stats">
          <div style={{ fontSize: 12, marginBottom: 10, padding: 10, borderRadius: 8, background: 'var(--bg-subtle)' }}>
            <strong>{isEn ? 'Descriptive Only (Non-Causal):' : '仅作描述统计（非因果硬标准）：'}</strong>{' '}
            {tables.descriptive_style_stats.descriptive_only_guard ||
              (isEn
                ? 'Every row reports total_n, applicable_n, measurable_n, verified_absent_n, and missing_breakdown so missing values never distort medians or denominators.'
                : '每行完整披露总样本、适用样本、可测数值样本、确认缺失样本与五态缺失拆分，严禁缺测污染分母或触发自动改写。')}
          </div>

          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
            <button
              type="button"
              className={`filter-pill ${cohortFilter === 'all' ? 'active' : ''}`}
              onClick={() => setCohortFilter('all')}
            >
              {isEn ? 'All cohorts' : '全部队列'} ({tables.descriptive_style_stats.rows.length})
            </button>
            {cohorts.map((c) => (
              <button
                key={c}
                type="button"
                className={`filter-pill ${cohortFilter === c ? 'active' : ''}`}
                onClick={() => setCohortFilter(c)}
              >
                {c}
              </button>
            ))}
          </div>

          <div style={{ overflowX: 'auto', width: '100%' }}>
            <table className="data-table" style={{ width: '100%', tableLayout: 'fixed', borderCollapse: 'collapse', fontSize: 12 }}>
              <thead>
                <tr>
                  <th style={{ textAlign: 'left', padding: 6, width: '28%' }}>{isEn ? 'Metric' : '指标'}</th>
                  <th style={{ textAlign: 'left', padding: 6, width: '17%' }}>{isEn ? 'Cohort' : '样本队列'}</th>
                  <th style={{ textAlign: 'right', padding: 6, width: '15%' }}>{isEn ? 'Value' : '数值'}</th>
                  <th style={{ textAlign: 'right', padding: 6, width: '14%' }}>{isEn ? 'Meas / App / Total' : '可测 / 适用 / 总计'}</th>
                  <th style={{ textAlign: 'left', padding: 6, width: '18%' }}>{isEn ? '5-State Breakdown' : '五态缺失拆分'}</th>
                  <th style={{ textAlign: 'center', padding: 6, width: '8%' }}>{isEn ? 'Drilldown' : '钻取'}</th>
                </tr>
              </thead>
              <tbody>
                {filteredStats.map((row) => {
                  const absentN = typeof row.details?.verified_absent_n === 'number' ? row.details.verified_absent_n : 0;
                  const naN = row.missing_breakdown?.STRUCTURALLY_NA ?? 0;
                  const failN = row.missing_breakdown?.EXTRACTION_FAILED ?? 0;
                  const confN = row.missing_breakdown?.EVIDENCE_CONFLICT ?? 0;
                  const isOpen = expandedStatId === row.id;
                  return (
                    <React.Fragment key={row.id}>
                      <tr style={{ borderTop: '1px solid var(--border)' }}>
                        <td style={{ padding: 6 }}>
                          <strong className="bpl-mono">{row.metric}</strong>
                          <div className="bpl-muted" style={{ fontSize: 11 }}>{row.id}</div>
                        </td>
                        <td style={{ padding: 6 }}>{row.cohort}</td>
                        <td style={{ padding: 6, textAlign: 'right' }} className="bpl-mono">
                          {row.value === null ? 'null' : Number(row.value).toFixed(3)} {row.unit}
                        </td>
                        <td style={{ padding: 6, textAlign: 'right' }} className="bpl-mono">
                          {row.measurable_n} / {row.applicable_n} / {row.total_n}
                        </td>
                        <td style={{ padding: 6, fontSize: 11 }}>
                          <span className="pill" style={{ marginRight: 4 }}>NA:{naN}</span>
                          {absentN > 0 && <span className="pill" style={{ marginRight: 4 }}>ABS:{absentN}</span>}
                          {failN > 0 && <span className="pill pill-warn" style={{ marginRight: 4 }}>FAIL:{failN}</span>}
                          {confN > 0 && <span className="pill pill-red">CONF:{confN}</span>}
                          {failN === 0 && confN === 0 && absentN === 0 && naN === 0 && (
                            <span className="pill pill-ok">CLEAN</span>
                          )}
                        </td>
                        <td style={{ padding: 6, textAlign: 'center' }}>
                          <button
                            type="button"
                            className="quiet-btn"
                            onClick={() => setExpandedStatId(isOpen ? null : row.id)}
                          >
                            {isOpen ? (isEn ? 'Hide' : '收起') : (isEn ? 'Inspect' : '回溯')}
                          </button>
                        </td>
                      </tr>
                      {isOpen && (
                        <tr style={{ background: 'var(--bg-subtle)' }}>
                          <td colSpan={6} style={{ padding: 10, fontSize: 11.5 }}>
                            <div style={{ marginBottom: 4 }}>
                              <b>{isEn ? 'Source:' : '来源：'}</b> <code>{row.source}</code>
                            </div>
                            <pre style={{ margin: 0, whiteSpace: 'pre-wrap', fontSize: 11, maxHeight: 220, overflow: 'auto' }}>
                              {JSON.stringify(row.details || {}, null, 2)}
                            </pre>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {activeTab === 'mechanisms' && (
        <section className="card bpl-section" data-testid="v13-table-mechanism-hypotheses">
          <div style={{ fontSize: 12, marginBottom: 10, padding: 10, borderRadius: 8, background: 'var(--bg-subtle)' }}>
            <strong>{isEn ? 'Falsifiable Primary-Source Hypotheses:' : '可证伪一手原页机制假设：'}</strong>{' '}
            {tables.mechanism_hypotheses.promotion_guard ||
              (isEn
                ? 'Anchored to verified primary PDF pages with explicit counterexamples, failure modes, and minimal deletion tests. Cannot be promoted to human-verified without human reader trials.'
                : '每条均锚定至一手原论文页码，附反例、失效条件与最小删除测试；未经真人首读验证不得升格。')}
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {tables.mechanism_hypotheses.rows.map((row) => (
              <div key={row.id} style={{ padding: 12, borderRadius: 8, border: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6 }}>
                  <span className="pill pill-blue bpl-mono">{row.id}</span>
                  <span className="pill">
                    <BookOpen size={11} /> {row.locator}
                  </span>
                </div>
                <div style={{ fontSize: 13.5, fontWeight: 600, marginBottom: 8 }}>{row.hypothesis}</div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 8, fontSize: 12 }}>
                  <div style={{ padding: 8, borderRadius: 6, background: 'var(--bg-subtle)' }}>
                    <div style={{ fontWeight: 600, marginBottom: 3 }}>{isEn ? 'Counterexample' : '反例 / 反叙事'}</div>
                    <div>{row.counterexample}</div>
                  </div>
                  <div style={{ padding: 8, borderRadius: 6, background: 'var(--bg-subtle)' }}>
                    <div style={{ fontWeight: 600, marginBottom: 3, color: 'var(--crimson)' }}>
                      {isEn ? 'Failure Mode / Non-Imitable Hazard' : '失效边界 / 不可模仿风险'}
                    </div>
                    <div>{row.failure_mode}</div>
                  </div>
                  <div style={{ padding: 8, borderRadius: 6, background: 'var(--bg-subtle)' }}>
                    <div style={{ fontWeight: 600, marginBottom: 3, color: 'var(--emerald)' }}>
                      {isEn ? 'Minimal Deletion Test' : '最小删除测试'}
                    </div>
                    <div>{row.deletion_test}</div>
                  </div>
                </div>
                <div className="bpl-muted" style={{ fontSize: 11, marginTop: 6 }}>
                  <b>{isEn ? 'Primary Source:' : '一手来源：'}</b> {row.source}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {activeTab === 'human' && (
        <section className="card bpl-section" data-testid="v13-table-reader-tested-interventions">
          {humanRows.length === 0 ? (
            <div style={{ padding: 14, borderRadius: 8, border: '1px solid var(--warn)', background: 'var(--bg-subtle)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, marginBottom: 6 }}>
                <ShieldAlert size={16} style={{ color: 'var(--warn)' }} />
                <span>
                  {isEn
                    ? 'HUMAN_UNVERIFIED — 0 Real Human Reader Trials Recorded'
                    : 'HUMAN_UNVERIFIED — 当前尚无真实人类读者首读实验记录（0 行）'}
                </span>
              </div>
              <p style={{ margin: 0, fontSize: 12.5, lineHeight: 1.6 }}>
                {tables.reader_tested_interventions.honesty_policy ||
                  (isEn
                    ? 'Model-simulated blind cold-reads are strictly isolated as INTERNAL_SIMULATION_ONLY and are NEVER inserted into this table. Real human transfer and delayed-recall evidence is required to populate rows here.'
                    : '模型隔离盲读严格归类为 INTERNAL_SIMULATION_ONLY，绝不混入本表。仅在完成真实人类读者的首读迁移与隔日回忆实验后方可写入 HUMAN_VERIFIED 记录。')}
              </p>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {humanRows.map((row) => (
                <div key={row.id} style={{ padding: 12, borderRadius: 8, border: '1px solid var(--emerald)' }}>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 6 }}>
                    <span className="pill pill-ok">
                      <CheckCircle2 size={11} /> {row.status} · n={row.readers_n} ({row.reader_group})
                    </span>
                    <span className="pill">{row.outcome}</span>
                  </div>
                  <div style={{ fontWeight: 600 }}>{row.intervention}</div>
                  <div style={{ fontSize: 12.5, marginTop: 4 }}>{row.evidence}</div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
};
