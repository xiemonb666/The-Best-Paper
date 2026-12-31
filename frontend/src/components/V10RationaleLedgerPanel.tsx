import React, { useState } from 'react';
import {
  BookOpenCheck,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileCheck2,
  ShieldAlert,
  ShieldCheck,
  Target,
} from 'lucide-react';
import { useI18n } from '../i18n';
import { APP_NAME_VERSION } from '../version';
import type {
  V10CandidateAssessment,
  V10EvaluatorCalibration,
  V10RationaleLedger,
} from '../types';
import { MathText } from './MathText';

interface Props {
  assessment?: V10CandidateAssessment | null;
  ledger?: V10RationaleLedger | null;
  calibration?: V10EvaluatorCalibration | null;
  onCertifyRelease?: () => void;
  certifying?: boolean;
}

export const V10RationaleLedgerPanel: React.FC<Props> = ({
  assessment,
  ledger,
  calibration,
  onCertifyRelease,
  certifying = false,
}) => {
  const { lang } = useI18n();
  const isEn = lang === 'en';
  const [openTx, setOpenTx] = useState<Record<string, boolean>>({});

  if (!assessment && !ledger && !calibration) return null;

  const toggleTx = (id: string) =>
    setOpenTx((prev) => ({ ...prev, [id]: !prev[id] }));

  return (
    <div className="bpl-root" style={{ marginBottom: 14 }}>
      <section className="card bpl-section">
        <div className="bpl-head-row" style={{ gap: 10 }}>
          <div>
            <div className="bpl-kicker">
              <FileCheck2 size={13} />{' '}
              {isEn
                ? `${APP_NAME_VERSION} · Unified Release Evidence, Calibration Gate & Operation-Level Rationale Ledger`
                : `${APP_NAME_VERSION} · 统一签章证据链 · 评估器反作弊校准 · 操作级理由账本`}
            </div>
            <h2 className="bpl-title">
              {isEn
                ? 'Auditable Evidence Chain & Every-Edit Rationale Accountability'
                : '可审查证据闭环与每一处改稿的独立科学理由账本'}
            </h2>
          </div>

          {assessment && onCertifyRelease && (
            <button
              type="button"
              className={`btn btn-sm ${assessment.verified_eligible ? 'btn-ok' : ''}`}
              disabled={certifying || !assessment.verified_eligible}
              onClick={onCertifyRelease}
              title={
                assessment.verified_eligible
                  ? isEn
                    ? 'Issue cryptographic release_certificate.json for this exact accepted candidate'
                    : '为当前已采纳候选签发真实 release_certificate.json'
                  : isEn
                    ? 'Resolve blocking reasons and missing evidence before certifying'
                    : '需先清零阻断项与缺失证据才能签发验证版证书'
              }
            >
              <ShieldCheck size={13} />{' '}
              {certifying
                ? isEn
                  ? 'Certifying...'
                  : '签章中...'
                : isEn
                  ? 'Issue Release Certificate'
                  : '签发验证版证书'}
            </button>
          )}
        </div>

        {/* 1. Unified Candidate Assessment Strip */}
        {assessment && (
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
              gap: 10,
              marginTop: 12,
            }}
          >
            <div
              className="bpl-move-card"
              style={{ borderColor: assessment.verified_eligible ? 'var(--emerald)' : 'var(--warn)' }}
            >
              <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                {isEn ? 'Authoritative Release Eligibility' : '权威签章发布状态'}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, fontWeight: 600 }}>
                {assessment.verified_eligible ? (
                  <>
                    <ShieldCheck size={15} style={{ color: 'var(--emerald)' }} />
                    <span>{isEn ? 'Verified Release Eligible' : '满足签章验证版条件'}</span>
                  </>
                ) : (
                  <>
                    <ShieldAlert size={15} style={{ color: 'var(--warn)' }} />
                    <span>
                      {assessment.draft_eligible
                        ? isEn
                          ? 'Draft Export Only'
                          : '仅允许草稿导出'
                        : isEn
                          ? 'Blocked (Cannot Export)'
                          : '存在阻断（禁止导出）'}
                    </span>
                  </>
                )}
              </div>
              <div className="bpl-muted bpl-mono" style={{ fontSize: 11, marginTop: 4 }}>
                H_C: {assessment.candidate_hash ? assessment.candidate_hash.slice(0, 12) : '—'} · {assessment.mode}
              </div>
            </div>

            <div className="bpl-move-card">
              <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                {isEn ? 'Deterministic Guard & Claim Audit' : '确定性守卫与双向主张审计'}
              </div>
              <div style={{ marginTop: 4, fontSize: 12.5, fontWeight: 600 }}>
                Guard: <code>{assessment.guard_status}</code> · Claims:{' '}
                <code>{assessment.claim_audit_certified ? 'CERTIFIED' : 'UNCERTIFIED'}</code>
              </div>
              <div className="bpl-muted" style={{ fontSize: 11.5, marginTop: 4 }}>
                {isEn
                  ? `Baseline clean: ${assessment.baseline_clean ? 'yes' : 'no'} · Blockers: ${assessment.blocking_reasons.length}`
                  : `整稿基线清洁: ${assessment.baseline_clean ? '是' : '否'} · 阻断项: ${assessment.blocking_reasons.length}`}
              </div>
            </div>

            {calibration && (
              <div
                className="bpl-move-card"
                style={{ borderColor: calibration.calibration_passed ? 'var(--emerald)' : 'var(--crimson)' }}
              >
                <div className="bpl-muted" style={{ fontSize: 11.5 }}>
                  {isEn ? 'Gate 2 · Evaluator Decoy Calibration' : 'Gate 2 · 评估器反假提升校准'}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 4, fontWeight: 600 }}>
                  {calibration.calibration_passed ? (
                    <>
                      <Target size={14} style={{ color: 'var(--emerald)' }} />
                      <span>{isEn ? 'Calibrated (Decoys Defeated)' : '校准通过（击毙诱饵）'}</span>
                    </>
                  ) : (
                    <>
                      <ShieldAlert size={14} style={{ color: 'var(--crimson)' }} />
                      <span>{isEn ? 'Uncalibrated (Abstaining)' : '校准未过（禁止选优）'}</span>
                    </>
                  )}
                </div>
                <div className="bpl-muted bpl-mono" style={{ fontSize: 11, marginTop: 4 }}>
                  FPR={(calibration.negative_decoy_false_preference_rate * 100).toFixed(1)}% · Recall=
                  {(calibration.scientific_regression_recall * 100).toFixed(1)}% · Bias=
                  {(calibration.aa_position_bias_rate * 100).toFixed(1)}%
                </div>
              </div>
            )}
          </div>
        )}

        {/* Outstanding blockers / missing evidence */}
        {assessment && (assessment.blocking_reasons.length > 0 || assessment.missing_evidence.length > 0) && (
          <div className="bpl-move-card" style={{ marginTop: 10, borderColor: 'var(--warn)' }}>
            <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 6 }}>
              {isEn ? 'Outstanding Requirements for Verified Release' : '签发验证版仍需补齐的证据/阻断项'}
            </div>
            <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12, display: 'flex', flexDirection: 'column', gap: 4 }}>
              {assessment.blocking_reasons.map((b, i) => (
                <li key={`blk-${i}`}>
                  <span className="pill pill-red" style={{ marginRight: 6 }}>{b.code}</span>
                  {b.message}
                </li>
              ))}
              {assessment.missing_evidence.map((m, i) => (
                <li key={`mis-${i}`}>
                  <span className="pill pill-warn" style={{ marginRight: 6 }}>{m.code}</span>
                  {m.message}
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* 2. Expandable Operation-Level Rationale Ledger */}
        {ledger && ledger.transactions.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, marginBottom: 8 }}>
              <BookOpenCheck size={14} />
              {isEn
                ? `Immutable Operation-Level Rationale Ledger (${ledger.transactions.length} transactions)`
                : `不可变操作级理由账本（共 ${ledger.transactions.length} 组跨节事务）`}
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {ledger.transactions.map((tx) => {
                const expanded = openTx[tx.transaction_id] ?? true;
                return (
                  <div key={tx.transaction_id} className="bpl-move-card">
                    <div
                      className="bpl-move-top"
                      style={{ cursor: 'pointer', alignItems: 'center' }}
                      onClick={() => toggleTx(tx.transaction_id)}
                    >
                      {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      <span className="pill pill-blue">{tx.transaction_id}</span>
                      <strong style={{ fontSize: 13 }}>{tx.title}</strong>
                      <span className="pill" style={{ marginLeft: 'auto' }}>
                        {tx.atomic_edits.length} {isEn ? 'atomic edits' : '条原子改动'}
                      </span>
                      <span className={`pill ${tx.author_decision === 'accepted' ? 'pill-ok' : 'pill-warn'}`}>
                        {tx.author_decision}
                      </span>
                    </div>
                    <div className="bpl-muted" style={{ fontSize: 12, marginTop: 4 }}>
                      <b>{isEn ? 'Global Intent: ' : '全篇统筹目标：'}</b>
                      <MathText text={tx.global_intent} renderMath={true} />
                    </div>

                    {expanded && (
                      <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 8 }}>
                        {tx.atomic_edits.map((ed) => (
                          <div
                            key={ed.edit_id}
                            style={{
                              padding: '8px 10px',
                              borderRadius: 6,
                              border: '1px solid var(--border)',
                              background: 'var(--bg-subtle)',
                              fontSize: 12,
                            }}
                          >
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center', marginBottom: 4 }}>
                              <code style={{ fontWeight: 600 }}>{ed.edit_id}</code>
                              <span className="pill">{ed.category}</span>
                              <span className="pill">{ed.original_claim_disposition}</span>
                              <span
                                className={`pill ${
                                  ed.rationale.verification_status === 'confirmed_by_ablation'
                                    ? 'pill-ok'
                                    : ed.rationale.verification_status === 'measurable_harm'
                                      ? 'pill-red'
                                      : 'pill-warn'
                                }`}
                                style={{ marginLeft: 'auto' }}
                              >
                                {ed.rationale.verification_status === 'confirmed_by_ablation' && <CheckCircle2 size={10} />}{' '}
                                {ed.rationale.verification_status}
                                {ed.rationale.counterfactual_delta !== null &&
                                ed.rationale.counterfactual_delta !== undefined
                                  ? ` (Δ=${ed.rationale.counterfactual_delta > 0 ? '+' : ''}${ed.rationale.counterfactual_delta.toFixed(2)})`
                                  : ''}
                              </span>
                            </div>
                            <div>
                              <b>{isEn ? 'Observed Problem: ' : '源码问题：'}</b>
                              <MathText text={ed.rationale.observed_problem} renderMath={true} />
                            </div>
                            <div style={{ marginTop: 2 }}>
                              <b>{isEn ? 'Intervention & Mechanism: ' : '干预与改进机制：'}</b>
                              <MathText
                                text={`${ed.rationale.intervention} — ${ed.rationale.mechanism_of_improvement}`}
                                renderMath={true}
                              />
                            </div>
                            {ed.rationale.scientific_invariants.length > 0 && (
                              <div className="bpl-muted" style={{ marginTop: 2 }}>
                                <b>{isEn ? 'Preserved Invariants: ' : '必须守恒的科学边界：'}</b>
                                {ed.rationale.scientific_invariants.join(' · ')}
                              </div>
                            )}
                            {ed.rationale.falsifiable_reader_prediction && (
                              <div className="bpl-muted" style={{ marginTop: 2 }}>
                                <b>{isEn ? 'Falsifiable Prediction: ' : '可证伪读者测试：'}</b>
                                {ed.rationale.falsifiable_reader_prediction}
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>
    </div>
  );
};
