import React, { useState } from 'react';
import {
  AlertOctagon,
  GitBranch,
  Link2,
  Microscope,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { APP_NAME_VERSION } from '../version';
import { V17ResearchPanel } from './V17ResearchPanel';

export interface V14ResearchAnalysisPayload {
  schema_version: string;
  manuscript_sha256: string;
  knowledge_source_version: string;
  knowledge_source_sha256: string;
  science_track: {
    problem_decision: string;
    strongest_baseline: string;
    information_and_cost_axes: string[];
    assumptions: Array<{
      assumption_id: string;
      statement: string;
      source_node_id: string;
      page?: number | null;
      scope_type: string;
      flip_if_dropped: string;
      provenance: string;
      verified_status: string;
    }>;
    symbol_conflicts: Array<{
      symbol: string;
      first_use_node_id: string;
      first_use_page?: number | null;
      definition_node_id?: string | null;
      definition_page?: number | null;
      issue_kind: string;
      evidence_snippets: string[];
    }>;
    orphaned_advice: Array<{
      node_id: string;
      page?: number | null;
      snippet: string;
      reason: string;
    }>;
    sufficiency_gate: {
      status: 'SUFFICIENT_FOR_EXPOSITION' | 'STOP_EVIDENCE_GAP' | 'CAUTION_MISSING_CONTROLS';
      blocking_gaps: string[];
      missing_controls: string[];
      should_halt_polishing: boolean;
      guidance: string;
    };
  };
  expression_track: {
    narrative_mode: string;
    narrative_mode_rationale: string;
    forward_checkpoints: Array<{
      stage: string;
      node_id?: string | null;
      page?: number | null;
      defined_symbols_so_far: string[];
      forward_undefined_symbols: string[];
      inferable_now: string;
      likely_misconception: string;
      open_question: string;
    }>;
    payoff_traces: Array<{
      foreshadow_node_id: string;
      foreshadow_page?: number | null;
      foreshadow_snippet: string;
      payoff_node_id?: string | null;
      payoff_page?: number | null;
      status: string;
      deletion_loss_hypothesis: string;
    }>;
    defensive_disclaimers: Array<{ node_id: string; page?: number | null; phrase: string; snippet: string }>;
    redundant_passages: Array<{ node_a: string; page_a?: number | null; node_b: string; page_b?: number | null; sample_phrase: string }>;
    abrupt_ending_detected: boolean;
    interventions: Array<{
      intervention_id: string;
      anchor_node_id: string;
      anchor_page?: number | null;
      recommended_strategy: string;
      alternatives_considered: string[];
      provenance: string;
      reader_distinction_needed: string;
      most_likely_misunderstanding: string;
      falsifiable_reader_test: string;
      downstream_ripple_node_ids: string[];
      evidence_source_ids: string[];
      frozen_by_upstream_conflict: boolean;
      freeze_reason: string;
    }>;
  };
}

interface Props {
  projectId?: string;
  projectVersion?: number;
  onProjectChanged?: () => void;
  bundle: V14ResearchAnalysisPayload | null;
  loading?: boolean;
  onRefresh?: () => void;
  onJumpNode?: (nodeId: string) => void;
  onSimulatePropagation?: (evidenceId: string, dryRun?: boolean) => void;
  onClearFreezes?: () => void;
  propagationSummary?: {
    trigger_table: string;
    changed_evidence_ids: string[];
    frozen_intervention_ids: string[];
    affected_prompt_blocks: string[];
  } | null;
}

export const V14ResearchAndCoherencePanel: React.FC<Props> = ({
  projectId, projectVersion, onProjectChanged, ...props
}) => (
  <>
    {projectId && (
      <V17ResearchPanel
        key={JSON.stringify([projectId, projectVersion])}
        projectId={projectId}
        projectVersion={projectVersion}
        onProjectChanged={onProjectChanged}
        onJumpNode={props.onJumpNode}
      />
    )}
    <OfflineTracks {...props} />
  </>
);

const OfflineTracks: React.FC<Props> = ({
  bundle,
  loading = false,
  onRefresh,
  onJumpNode,
  onSimulatePropagation,
  onClearFreezes,
  propagationSummary = null,
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [selectedInterventionId, setSelectedInterventionId] = useState<string | null>(null);

  if (loading) {
    return (
      <section className="card bpl-section" data-testid="v14-research-panel">
        <div className="bpl-kicker">{APP_NAME_VERSION} · Science & Expression Tracks</div>
        <p className="muted-note">{isEn ? 'Running dual-track scientific & expression analysis…' : '正在运行科学线与双遍表达分析…'}</p>
      </section>
    );
  }

  if (!bundle) {
    return null;
  }

  const sc = bundle.science_track;
  const ex = bundle.expression_track;
  const gate = sc.sufficiency_gate;
  const activeIv =
    ex.interventions.find((iv) => iv.intervention_id === selectedInterventionId) || ex.interventions[0] || null;

  return (
    <section className="card bpl-section" data-testid="v14-research-panel" style={{ marginBottom: 16 }}>
      <div className="bpl-head-row" style={{ gap: 10, flexWrap: 'wrap', marginBottom: 12 }}>
        <div>
          <div className="bpl-kicker">
            <Microscope size={13} />{' '}
            {isEn
              ? `${APP_NAME_VERSION} · Science Decision Track, Two-Pass Reader Trace & Whole-Paper Coherence`
              : `${APP_NAME_VERSION} · 科学决策重建、双遍读者轨迹与全篇证据联动`}
          </div>
          <div className="muted-note" style={{ fontSize: 12, marginTop: 4 }}>
            <span className="pill">offline_rules_only</span>{' '}
            {isEn ? 'Knowledge source' : '知识库'}{' '}
            <code>{bundle.knowledge_source_version}</code> · SHA-256{' '}
            <code data-testid="v14-knowledge-sha">{bundle.knowledge_source_sha256.slice(0, 12)}</code>
          </div>
        </div>
        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
          <span
            className={`pill ${gate.should_halt_polishing ? 'pill-danger' : 'pill-ok'}`}
            data-testid="v14-sufficiency-gate"
          >
            {gate.should_halt_polishing ? <AlertOctagon size={12} /> : <ShieldCheck size={12} />} {gate.status}
          </span>
          {onRefresh && (
            <button type="button" className="btn btn-sm" onClick={onRefresh}>
              <RefreshCw size={12} /> {isEn ? 'Refresh offline tracks' : '刷新离线分析'}
            </button>
          )}
        </div>
      </div>

      {gate.should_halt_polishing && (
        <div
          style={{
            border: '1px solid var(--crimson)',
            borderRadius: 8,
            padding: '10px 12px',
            marginBottom: 12,
            background: 'rgba(180, 35, 24, 0.06)',
          }}
          data-testid="v14-stop-gate-banner"
        >
          <strong>{isEn ? 'STOP POLISHING — Scientific Evidence Gap Detected' : '已触发科学止步门禁：先补科学证据，禁止包装掩盖'}</strong>
          <p style={{ margin: '4px 0 0', fontSize: 13 }}>{gate.guidance}</p>
          <ul style={{ margin: '6px 0 0 18px', fontSize: 12 }}>
            {gate.blocking_gaps.map((g, i) => (
              <li key={i}>{g}</li>
            ))}
          </ul>
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12, marginBottom: 12 }}>
        <div style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 10 }}>
          <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>
            <Microscope size={13} style={{ verticalAlign: 'middle' }} /> {isEn ? 'Science Track · Core Decision & Baseline' : '科学线 · 核心决策与最强基线'}
          </div>
          <p style={{ fontSize: 12, margin: '4px 0' }}>
            <strong>{isEn ? 'Decision:' : '核心问题：'}</strong> {sc.problem_decision}
          </p>
          <p style={{ fontSize: 12, margin: '4px 0' }}>
            <strong>{isEn ? 'Baseline:' : '对比基线：'}</strong> {sc.strongest_baseline}
          </p>
          <div style={{ fontSize: 11, opacity: 0.85, marginTop: 6 }}>
            {isEn ? 'Assumptions:' : '已锚定前提：'} <strong>{sc.assumptions.length}</strong> ·{' '}
            {isEn ? 'Symbol Conflicts:' : '符号冲突/未定义：'} <strong>{sc.symbol_conflicts.length}</strong> ·{' '}
            {isEn ? 'Orphaned Advice:' : '无后文支撑建议：'} <strong>{sc.orphaned_advice.length}</strong>
          </div>
        </div>

        <div style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 10 }}>
          <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 4 }}>
            <Sparkles size={13} style={{ verticalAlign: 'middle' }} /> {isEn ? 'Expression Track · Two-Pass Reader Trace' : '表达线 · 双遍读者预期与兑现追踪'}
          </div>
          <p style={{ fontSize: 12, margin: '4px 0' }}>
            <strong>{isEn ? 'Mode:' : '叙事策略：'}</strong> <code>{ex.narrative_mode}</code> — {ex.narrative_mode_rationale}
          </p>
          <div style={{ fontSize: 11, opacity: 0.85, marginTop: 6 }}>
            {isEn ? 'Checkpoints:' : '前遍锁定点：'} <strong>{ex.forward_checkpoints.length}</strong> ·{' '}
            {isEn ? 'Payoff Links:' : '后遍兑现链：'} <strong>{ex.payoff_traces.length}</strong> ·{' '}
            {isEn ? 'Defensive Phrases:' : '防御性套话：'} <strong>{ex.defensive_disclaimers.length}</strong> ·{' '}
            {isEn ? 'Redundant Pairs:' : '重复解释：'} <strong>{ex.redundant_passages.length}</strong>
            {ex.abrupt_ending_detected ? (isEn ? ' · Abrupt ending' : ' · 结尾突兀') : ''}
          </div>
        </div>
      </div>

      {ex.interventions.length > 0 && (
        <div style={{ borderTop: '1px solid var(--border)', paddingTop: 10 }}>
          <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 8 }}>
            <GitBranch size={13} style={{ verticalAlign: 'middle' }} />{' '}
            {isEn
              ? 'Whole-Paper Interventions (Click an item to inspect ripple nodes, misunderstanding risk & falsifiable test)'
              : '全篇联动干预（点击任一项查看牵连节点、误解风险与可证伪测试）'}
          </div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 10 }}>
            {ex.interventions.map((iv) => (
              <button
                key={iv.intervention_id}
                type="button"
                className={`btn btn-sm ${activeIv?.intervention_id === iv.intervention_id ? 'btn-primary' : ''}`}
                onClick={() => setSelectedInterventionId(iv.intervention_id)}
              >
                {iv.intervention_id} ({iv.recommended_strategy})
                {iv.frozen_by_upstream_conflict ? ' [FROZEN]' : ''}
              </button>
            ))}
          </div>
          {activeIv && (
            <div style={{ border: '1px solid var(--border)', borderRadius: 8, padding: 10, fontSize: 12 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 6 }}>
                <strong>
                  {activeIv.intervention_id} · <code>{activeIv.recommended_strategy}</code>
                </strong>
                <span>
                  {isEn ? 'Alternatives:' : '备选方案：'} {activeIv.alternatives_considered.join(' / ')}
                </span>
              </div>
              {activeIv.frozen_by_upstream_conflict && (
                <div style={{ color: 'var(--crimson)', fontWeight: 600, marginTop: 4 }}>
                  {isEn ? 'FROZEN BY UPSTREAM CONFLICT:' : '因上游证据冲突已冻结：'} {activeIv.freeze_reason}
                </div>
              )}
              <p style={{ margin: '6px 0 4px' }}>
                <strong>{isEn ? 'Reader distinction:' : '读者需区分：'}</strong> {activeIv.reader_distinction_needed}
              </p>
              <p style={{ margin: '4px 0' }}>
                <strong>{isEn ? 'Most likely misunderstanding:' : '最可能引发的误解：'}</strong> {activeIv.most_likely_misunderstanding}
              </p>
              <p style={{ margin: '4px 0' }}>
                <strong>{isEn ? 'Falsifiable reader test:' : '可推翻该建议的测试：'}</strong> {activeIv.falsifiable_reader_test}
              </p>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 6, alignItems: 'center' }}>
                <span>
                  <Link2 size={12} style={{ verticalAlign: 'middle' }} /> {isEn ? 'Ripple nodes:' : '全文牵连位置：'}
                </span>
                {activeIv.downstream_ripple_node_ids.map((nid) => (
                  <button
                    key={nid}
                    type="button"
                    className="btn btn-sm"
                    onClick={() => onJumpNode?.(nid)}
                  >
                    {nid}
                  </button>
                ))}
                {onSimulatePropagation && activeIv.evidence_source_ids[0] && (
                  <>
                    <button
                      type="button"
                      className="btn btn-sm"
                      data-testid="v15-dry-run-propagation"
                      onClick={() => onSimulatePropagation(activeIv.evidence_source_ids[0], true)}
                    >
                      {isEn
                        ? `Preview Dispute Impact (Dry-Run · ${activeIv.evidence_source_ids[0]})`
                        : `预演上游证据勘误 (无持久化 · ${activeIv.evidence_source_ids[0]})`}
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      data-testid="v15-apply-freeze-propagation"
                      onClick={() => onSimulatePropagation(activeIv.evidence_source_ids[0], false)}
                    >
                      {isEn ? 'Apply Freeze' : '应用冻结'}
                    </button>
                  </>
                )}
                {onClearFreezes && ex.interventions.some((iv) => iv.frozen_by_upstream_conflict) && (
                  <button
                    type="button"
                    className="btn btn-sm btn-ok"
                    data-testid="v15-clear-freezes-btn"
                    onClick={onClearFreezes}
                  >
                    {isEn ? 'Clear / Unfreeze All' : '解除全部上游冻结'}
                  </button>
                )}
              </div>
              {propagationSummary && (
                <div style={{ marginTop: 8, padding: '6px 8px', borderRadius: 6, background: 'rgba(180, 35, 24, 0.06)' }}>
                  <strong>{isEn ? 'Downstream Impact Propagation:' : '上游勘误下游影响：'}</strong>{' '}
                  {propagationSummary.changed_evidence_ids.join(', ')} →{' '}
                  {isEn ? 'Frozen interventions:' : '冻结干预：'}{' '}
                  <code>{propagationSummary.frozen_intervention_ids.join(', ') || 'none'}</code> |{' '}
                  {isEn ? 'Affected prompts:' : '受影响提示：'}{' '}
                  <code>{propagationSummary.affected_prompt_blocks.join(', ') || 'none'}</code>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
};
