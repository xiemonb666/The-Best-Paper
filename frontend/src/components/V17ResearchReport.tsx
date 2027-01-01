import { useId, useState, type ReactNode } from 'react';
import { useI18n } from '../i18n';
import { roleNames, type Coverage, type ResearchRun, type RoleName, type RoleReport, type Trace } from './V17ResearchApi';

function useLabel() {
  const { lang } = useI18n();
  return (en: string, zh: string) => lang === 'en' ? en : zh;
}

function renderField(value: unknown): ReactNode {
  if (value === null || value === undefined || value === '') return '—';
  if (Array.isArray(value)) {
    return value.length ? <ol>{value.map((item, i) => <li key={i}>{renderField(item)}</li>)}</ol> : '—';
  }
  if (typeof value !== 'object') return String(value);
  return (
    <dl className="v17-fields">
      {Object.entries(value).map(([name, item]) => (
        <div key={name}>
          <dt>{name.replaceAll('_', ' ')}</dt>
          <dd>{name === 'evaluated_units' && Array.isArray(item)
            ? <details><summary>{item.length}</summary><code>{item.join(' · ')}</code></details>
            : renderField(item)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Assessments({ role, reader }: { role: RoleReport; reader: boolean }) {
  const L = useLabel();
  const [index, setIndex] = useState(0);
  const response = role.responses[index];
  const label = reader ? L('Checkpoint', '阅读检查点') : L('Assessment', '评估');
  if (!response) return <p>{L('No assessment returned.', '未返回评估。')}</p>;
  return (
    <article className="v17-answer">
      <div className="v17-row">
        <strong>{label}</strong>
        {role.responses.length > 1 && (
          <>
            <button className="btn btn-sm" type="button" disabled={index === 0} onClick={() => setIndex(index - 1)}>
              {L('Previous', '上一项')}
            </button>
            <select className="inline-input" aria-label={label} value={index} onChange={e => setIndex(Number(e.target.value))}>
              {role.responses.map((item, i) => (
                <option value={i} key={i}>{i + 1} / {role.responses.length} · {String(item.checkpoint_unit_id ?? role.evaluation_run_ids[i] ?? '')}</option>
              ))}
            </select>
            <button className="btn btn-sm" type="button" disabled={index === role.responses.length - 1} onClick={() => setIndex(index + 1)}>
              {L('Next', '下一项')}
            </button>
          </>
        )}
      </div>
      {renderField(response)}
    </article>
  );
}

function CoverageSummary({ result }: { result: Coverage }) {
  const L = useLabel();
  const counts = [
    [L('Submitted', '已提交'), result.submitted_units],
    [L('Evaluated', '已评估'), result.evaluated_units],
    [L('Uncovered', '未覆盖'), result.uncovered_units],
  ] as const;
  return (
    <div className="v17-coverage">
      {counts.map(([label, ids], index) => (
        <details key={index} className={index === 2 && ids.length > 0 ? 'v17-warning' : ''}>
          <summary>{label} · <strong>{ids.length}</strong></summary>
          <code>{ids.join(' · ') || '—'}</code>
        </details>
      ))}
    </div>
  );
}

export function RoleTabs({ run }: { run: ResearchRun }) {
  const L = useLabel();
  const id = useId();
  const [active, select] = useState<RoleName>(roleNames.find(key => run.roles[key]) ?? 'domain_peer');
  const names: Record<RoleName, string> = {
    domain_peer: L('Domain peer', '领域同行'),
    general_ml_reader: L('General ML reader', '通用机器学习读者'),
    adversarial_critic: L('Adversarial critic', '对抗评审'),
    original_defender: L('Original defender', '原文辩护者'),
  };
  const role = run.roles[active];
  return (
    <section>
      <div className="v17-tabs" role="tablist" aria-label={L('Reader perspectives', '阅读视角')}>
        {roleNames.map((key, index) => (
          <button
            type="button" role="tab" key={key} id={id + key}
            aria-controls={id + 'panel-' + key} aria-selected={key === active}
            tabIndex={key === active ? 0 : -1}
            onClick={() => select(key)}
            onKeyDown={event => {
              const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: roleNames.length - 1 };
              if (!Object.hasOwn(next, event.key)) return;
              event.preventDefault();
              const name = roleNames[(next[event.key as keyof typeof next] + roleNames.length) % roleNames.length];
              select(name);
              document.getElementById(id + name)?.focus();
            }}
          >
            {names[key]}
          </button>
        ))}
      </div>
      {roleNames.map(key => (
        <div role="tabpanel" key={key} id={id + 'panel-' + key} aria-labelledby={id + key} hidden={key !== active}>
          {key === active && (role ? (
            <>
              <div className="v17-row">
                <code>{key}</code>
                <span className="pill">{role.execution_source}</span>
                <span className={'pill ' + (role.status === 'complete' ? 'pill-ok' : 'pill-warn')}>{role.status}</span>
              </div>
              <CoverageSummary result={role} />
              <details>
                <summary>{L('Evaluation runs', '评估记录')} · {role.evaluation_run_ids.length}</summary>
                <code>{role.evaluation_run_ids.join(' · ') || '—'}</code>
              </details>
              {role.errors.map((error, i) => <p key={i} className="v17-warning">{error}</p>)}
              <Assessments role={role} reader={key === 'general_ml_reader'} />
            </>
          ) : (
            <p>{run.mode === 'offline'
              ? L('Offline analysis uses deterministic rules. Run live research to collect reader assessments.', '离线分析使用确定性规则。运行模型研究可获取四个角色的评估。')
              : L('No assessment was recorded for this role.', '该角色暂无评估记录。')}</p>
          ))}
        </div>
      ))}
    </section>
  );
}

export function ResearchReport({ run, projectVersion }: { run: ResearchRun; projectVersion?: number }) {
  const L = useLabel();
  const truncated = run.truncation_occurred || run.status === 'incomplete_truncated'
    || run.model_runs.some(m => m.finish_reason === 'length' || m.error === 'TRUNCATED_LENGTH');
  const status = truncated ? 'incomplete_truncated'
    : run.uncovered_units.length && run.status === 'complete' ? 'partial' : run.status;
  const { usage, science_track: science } = run;
  const contradictions = science?.arithmetic_checks?.filter(item => item.code === 'ARITHMETIC_CONTRADICTION').length;
  return (
    <section data-testid="v17-research-report">
      <div className="v17-row">
        <span className="pill pill-blue" data-testid="v17-execution-source">{run.execution_source}</span>
        <span className={'pill ' + (status === 'complete' ? 'pill-ok' : 'pill-warn')}>{status}</span>
        <strong>{run.provider} {run.model !== run.provider && run.model}</strong>
        <span className="v17-meta">{L('Run', '运行')} <code>{run.run_id}</code> · v{run.project_version}</span>
      </div>
      {projectVersion !== undefined && projectVersion !== run.project_version && (
        <p className="v17-warning">{L('This report covers a different project version.', '本报告对应其他项目版本。')}</p>
      )}
      <CoverageSummary result={run} />
      <div className="v17-row">
        <strong>{L('Tokens', '令牌')} · {usage.usage_unknown ? '—' : usage.total_tokens ?? '—'}</strong>
        {usage.estimated && <span>{L('Estimated', '估算')}</span>}
        <span>{L('Metered', '实际计量')} · {usage.metered_tokens ?? '—'}</span>
        <span className={truncated ? 'v17-warning' : 'v17-meta'}>
          {truncated ? L('Output truncated', '输出已截断') : L('No truncation reported', '未报告截断')}
        </span>
      </div>
      <details>
        <summary>{L('Model calls and manuscript digest', '模型调用及稿件摘要')} · {run.model_runs.length}</summary>
        <code>SHA-256 · {run.manuscript_sha256}</code>
        {run.model_runs.map((model, i) => (
          <div className="v17-answer" key={i}>
            <strong>#{i + 1} {model.returned_model || run.model}</strong> · {model.finish_reason ?? '—'}
            {renderField({
              task: model.task, evaluation_run_id: model.evaluation_run_id, status: model.status, error: model.error,
              usage: model.usage, cache_source_run_id: model.cache_source_run_id, output_sha256: model.output_sha256,
            })}
          </div>
        ))}
      </details>
      {run.mode === 'offline' && science && (
        <section>
          <details>
            <summary>{L('Assumptions', '科学前提')} · {science.assumptions?.length ?? '—'}</summary>
            {renderField(science.assumptions)}
          </details>
          <details>
            <summary>{L('Conditions and metrics', '实验条件与指标绑定')} · {science.regime_bindings?.length ?? '—'}</summary>
            {science.regime_bindings_sha256 && <code>SHA-256 · {science.regime_bindings_sha256}</code>}
            {renderField(science.regime_bindings)}
          </details>
          <details>
            <summary>
              {L('Arithmetic checks', '算术核验')} · {science.arithmetic_checks?.length ?? '—'}
              {!!contradictions && <span className="v17-warning"> · {L('Contradictions', '矛盾')} {contradictions}</span>}
            </summary>
            {renderField(science.arithmetic_checks)}
          </details>
        </section>
      )}
      <RoleTabs run={run} />
      <details>
        <summary>{L('Verified findings', '已核验发现')} · {run.verified_findings.length}</summary>
        {renderField(run.verified_findings)}
      </details>
      <details>
        <summary>{L('Quarantined research candidates', '隔离待核验的研究候选')} · {run.research_candidate_zone.length}</summary>
        <p>{L('These findings require verification and cannot change the manuscript.', '这些发现仍需核验，不会写入正文。')}</p>
        {renderField(run.research_candidate_zone)}
      </details>
    </section>
  );
}

const stations = ['ingest', 'request', 'response', 'selection', 'storage', 'preview', 'export'];
const stationLabels = ['导入', '请求', '响应', '筛选', '存储', '预览', '导出'];

export function ResearchTrace({ trace }: { trace: Trace }) {
  const L = useLabel();
  const verified = trace.verified && trace.stations.length === stations.length
    && stations.every((name, index) => trace.stations[index]?.station === name);
  return (
    <section data-testid="v17-research-trace">
      <div className="v17-row">
        <span className={'pill ' + (verified ? 'pill-ok' : 'pill-warn')}>
          {verified ? L('Chain verified', '链已核验') : L('Chain unverified', '链未核验')}
        </span>
        <span>{trace.kind} · <code>{trace.run_id}</code></span>
        <span className="pill pill-blue">{trace.execution_source}</span>
        <span className={trace.status === 'incomplete_truncated' ? 'v17-warning' : 'v17-meta'}>{trace.status}</span>
      </div>
      <ol className="v17-trace">
        {stations.map((name, i) => {
          const station = trace.stations.find(item => item.station === name);
          return (
            <li key={name}>
              <strong>{i + 1} · {L(name, stationLabels[i])}</strong>
              <span>{station?.status ?? L('Missing', '缺失')}</span>
            </li>
          );
        })}
      </ol>
      <details>
        <summary>{L('SHA-256 digests', 'SHA-256 摘要')}</summary>
        {renderField({
          main_manuscript_sha256: trace.main_manuscript_sha256,
          comparison_sha256: trace.comparison_sha256,
          compile_tree_sha256: trace.compile_tree_sha256,
          chain_sha256: trace.chain_sha256,
        })}
        {trace.stations.map((station, i) => (
          <details key={i}>
            <summary>{station.station}</summary>
            {renderField({ payload_sha256: station.payload_sha256, previous_sha256: station.previous_sha256, sha256: station.sha256 })}
            {station.payload && <details>
              <summary>{L('Station evidence', '本环节证据')}</summary>
              <pre>{JSON.stringify(station.payload, null, 2)}</pre>
            </details>}
          </details>
        ))}
      </details>
    </section>
  );
}
