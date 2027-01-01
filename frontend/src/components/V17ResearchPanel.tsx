import { useEffect, useRef, useState } from 'react';
import { ListChecks, Microscope, Play, RefreshCw } from 'lucide-react';
import { useI18n } from '../i18n';
import {
  researchApi, researchProviders,
  type Candidate, type CandidateTree, type Provider, type ResearchRun, type ResearchSettings, type Trace,
} from './V17ResearchApi';
import { ResearchReport, ResearchTrace } from './V17ResearchReport';
import { ResearchCandidates } from './V17ResearchCandidates';
import './V17Research.css';

interface Props {
  projectId: string;
  projectVersion?: number;
  onProjectChanged?: () => void;
  onJumpNode?: (nodeId: string) => void;
}

const defaults: ResearchSettings = { provider: 'offline', model: '', consent: false, maxRequests: '', maxTokens: '' };

function RunForm({ disabled, onRun }: { disabled: boolean; onRun: (settings: ResearchSettings) => void }) {
  const { lang } = useI18n();
  const L = (en: string, zh: string) => lang === 'en' ? en : zh;
  const [settings, set] = useState(defaults);
  const live = settings.provider !== 'offline';
  const edit = (change: Partial<ResearchSettings>) => set({ ...settings, consent: false, ...change });
  return (
    <form
      onSubmit={event => {
        event.preventDefault();
        if (disabled || (live && !settings.consent)) return;
        edit({ consent: false });
        onRun(settings);
      }}
    >
      <fieldset disabled={disabled}>
        <div className="v17-inputs">
          <label>
            {L('Research mode', '研究模式')}
            <select
              className="inline-input" value={settings.provider}
              onChange={e => set({ ...defaults, provider: e.target.value as Provider })}
            >
              {Object.entries(researchProviders).map(([value, label]) => (
                <option key={value} value={value}>
                  {value === 'offline' ? L('Offline · rules only', '离线 · 仅规则') : L('Live · ', '模型 · ') + label}
                </option>
              ))}
            </select>
          </label>
          {live && (
            <>
              <label>
                {L('Model', '模型')}
                <input
                  className="inline-input" value={settings.model} placeholder={L('Provider default', '服务商默认值')}
                  onChange={e => edit({ model: e.target.value })}
                />
              </label>
              {(['maxRequests', 'maxTokens'] as const).map(key => (
                <label key={key}>
                  {key === 'maxRequests' ? L('Project request limit', '项目请求上限') : L('Project token limit', '项目令牌上限')}
                  <input
                    className="inline-input" type="number" min={0} step={1} max={Number.MAX_SAFE_INTEGER}
                    value={settings[key]} placeholder={L('Default', '默认值')}
                    onChange={e => edit({ [key]: e.target.value })}
                  />
                </label>
              ))}
            </>
          )}
          <button type="submit" className="btn btn-primary" disabled={disabled || (live && !settings.consent)}>
            <Play size={13} /> {live ? L('Run live research', '运行模型研究') : L('Run offline research', '运行离线研究')}
          </button>
        </div>
        {live && (
          <label className="v17-consent">
            <input type="checkbox" checked={settings.consent} onChange={e => edit({ consent: e.target.checked })} />
            <span>
              {L('For this run only, I allow the server to send manuscript evidence to ', '仅本次运行，我同意服务器将稿件证据发送至 ')}
              <strong>{researchProviders[settings.provider]}</strong>
              {L(' using its configured credentials. Multiple calls may incur charges.', '，使用服务器配置的凭据。多次调用可能产生费用。')}
            </span>
          </label>
        )}
      </fieldset>
    </form>
  );
}

type Action = 'refresh' | 'run' | 'trace' | 'revive';

export function V17ResearchPanel({ projectId, projectVersion, onProjectChanged, onJumpNode }: Props) {
  const { lang } = useI18n();
  const L = (en: string, zh: string) => lang === 'en' ? en : zh;
  const request = useRef<AbortController | null>(null);
  const [pending, setPending] = useState<Action | null>('refresh');
  const [error, setError] = useState('');
  const [run, setRun] = useState<ResearchRun | null>(null);
  const [tree, setTree] = useState<CandidateTree | null>(null);
  const [trace, setTrace] = useState<Trace | null>(null);
  const [projectTrace, setProjectTrace] = useState(false);
  const busy = pending !== null;

  async function execute(action: Action, fn: (signal: AbortSignal) => Promise<void>) {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const { signal } = controller;
    setError('');
    setPending(action);
    try {
      await fn(signal);
    } catch (e) {
      if (!signal.aborted) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (!signal.aborted) setPending(null);
    }
  }

  async function readTrace(signal: AbortSignal, report: ResearchRun | null) {
    setTrace(null);
    setProjectTrace(!report);
    const result = await researchApi.trace(projectId, report?.trace_run_id || report?.run_id, signal);
    if (!signal.aborted) setTrace(result);
  }

  function refresh() {
    void execute('refresh', async signal => {
      const [latest, candidates] = await Promise.allSettled([
        researchApi.latest(projectId, signal), researchApi.tree(projectId, signal),
      ]);
      if (signal.aborted) return;
      setTree(candidates.status === 'fulfilled' ? candidates.value : null);
      setRun(latest.status === 'fulfilled' ? latest.value : null);
      const errors: string[] = [];
      if (candidates.status === 'rejected') errors.push(String(candidates.reason));
      if (latest.status === 'rejected') errors.push(String(latest.reason));
      try {
        await readTrace(signal, latest.status === 'fulfilled' ? latest.value : null);
      } catch (e) {
        errors.push(String(e));
      }
      if (!signal.aborted) setError(errors.join(' · '));
    });
  }

  useEffect(() => {
    refresh();
    return () => request.current?.abort();
  }, [projectId, projectVersion]);

  function start(settings: ResearchSettings) {
    if (projectVersion === undefined) return;
    void execute('run', async signal => {
      const result = await researchApi.run(projectId, projectVersion, settings, signal);
      if (signal.aborted) return;
      setRun(result);
      await readTrace(signal, result);
    });
  }

  function revive(candidate: Candidate) {
    if (projectVersion === undefined || !candidate.revive_as_pending_child || candidate.status !== 'rejected'
      || tree?.status !== 'selected' || tree.version !== projectVersion) return;
    void execute('revive', async signal => {
      const result = await researchApi.revive(projectId, candidate.candidate_id, projectVersion, signal);
      if (signal.aborted) return;
      setTree(result);
      onProjectChanged?.();
    });
  }

  const progress = {
    refresh: L('Loading research history…', '正在加载研究记录…'),
    run: L('Running research. The last saved report remains visible.', '研究运行中，当前显示上次保存的报告。'),
    trace: L('Loading trace…', '正在加载证据链…'),
    revive: L('Restoring candidate…', '正在恢复候选…'),
  };

  return (
    <section className="card bpl-section v17-research" data-testid="v17-research-panel" aria-busy={busy}>
      <div className="v17-row">
        <Microscope size={17} />
        <h2>{L('Scientific review', '科学研究评审')}</h2>
        <button type="button" className="btn btn-sm" disabled={busy} onClick={refresh}>
          <RefreshCw size={12} /> {L('Refresh history', '刷新记录')}
        </button>
      </div>
      <RunForm disabled={busy || projectVersion === undefined} onRun={start} />
      {pending && <p role="status">{progress[pending]}</p>}
      {error && <p role="alert" className="v17-warning">{error}</p>}
      {run ? <ResearchReport key={run.run_id} run={run} projectVersion={projectVersion} />
        : !busy && !error && <p className="v17-meta">{L('No saved research runs for this project.', '该项目暂无已保存的研究记录。')}</p>}
      <section className="v17-block">
        <div className="v17-row">
          <ListChecks size={15} />
          <h3>{L('Seven-station trace', '七站证据链')}</h3>
          {run ? (
            <select className="inline-input" aria-label={L('Trace scope', '证据链范围')}
              value={projectTrace ? 'project' : 'run'} disabled={busy}
              onChange={event => {
                const target = event.target.value === 'run' ? run : null;
                void execute('trace', signal => readTrace(signal, target));
              }}
            >
              <option value="run">{L('Research run', '本次研究')}</option>
              <option value="project">{L('Latest project activity', '最近项目活动')}</option>
            </select>
          ) : <span className="v17-meta">{L('Latest project activity', '最近项目活动')}</span>}
        </div>
        {trace ? <ResearchTrace trace={trace} />
          : !busy && <p className="v17-meta">{L('Trace unavailable.', '证据链暂不可用。')}</p>}
      </section>
      {tree && <ResearchCandidates key={tree.tree_id} tree={tree} busy={busy} projectVersion={projectVersion}
        onJumpNode={onJumpNode} onRevive={revive} />}
    </section>
  );
}
