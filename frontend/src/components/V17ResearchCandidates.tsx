import { useState } from 'react';
import { GitBranch, RotateCcw } from 'lucide-react';
import { useI18n } from '../i18n';
import type { Branch, Candidate, CandidateTree } from './V17ResearchApi';

interface Props {
  tree: CandidateTree;
  projectVersion?: number;
  busy: boolean;
  onRevive: (candidate: Candidate) => void;
  onJumpNode?: (nodeId: string) => void;
}

export function ResearchCandidates({ tree, projectVersion, busy, onRevive, onJumpNode }: Props) {
  const { lang } = useI18n();
  const L = (en: string, zh: string) => lang === 'en' ? en : zh;
  const [familyId, setFamilyId] = useState('');
  const [inspectId, setInspectId] = useState('');
  const labels = {
    R0: L('Keep Original', '保留原文'),
    R1: L('Subtraction', '删减'),
    R2: L('Structural Rewrite', '结构重写'),
  };
  const families = new Map<string, Candidate[]>();
  for (const item of tree.candidates) {
    const group = families.get(item.family_id);
    if (group) group.push(item);
    else families.set(item.family_id, [item]);
  }
  const family: Candidate[] = families.get(familyId) ?? families.values().next().value ?? [];
  const rejected = tree.rejected_pool.find(c => c.candidate_id === inspectId) ?? tree.rejected_pool[0];
  const stale = tree.status === 'stale' || tree.version !== projectVersion;
  const canRevive = tree.status === 'selected' && rejected?.status === 'rejected' && rejected.revive_as_pending_child && !stale;

  function candidateText(item: Candidate) {
    return (
      <>
        <div className="v17-row">
          <span className={'pill ' + (item.status === 'selected' ? 'pill-ok' : '')}>{item.status}</span>
          {item.node_id && onJumpNode && !stale && (
            <button className="btn btn-sm btn-ghost" type="button" onClick={() => onJumpNode(item.node_id)}>
              {L('View source', '定位原文')} ↗
            </button>
          )}
        </div>
        <strong>{item.title}</strong>
        <p>{item.branch === 'R0' ? item.target_quote : item.revised_text || (
          item.branch === 'R1' && item.status !== 'unavailable' ? L('Delete passage', '删除此段') : item.rejection_reason || '—'
        )}</p>
        <details>
          <summary>{L('Source and lineage', '原文与候选关系')}</summary>
          <p>{item.target_quote}</p>
          <code>{item.parent_candidate_id && item.parent_candidate_id + ' → '}{item.candidate_id}</code>
          {item.depends_on_id_hints.length > 0 && <p>{L('Depends on', '依赖')} · {item.depends_on_id_hints.join(', ')}</p>}
        </details>
      </>
    );
  }

  return (
    <section className="v17-block" data-testid="v17-candidate-tree">
      <div className="v17-row">
        <GitBranch size={15} />
        <h3>{L('Candidate Tree', '候选树')}</h3>
        <span className="pill">{tree.status}</span>
        {families.size > 0 && (
          <select
            className="inline-input" aria-label={L('Candidate family', '候选组')}
            value={family[0]?.family_id} onChange={e => setFamilyId(e.target.value)}
          >
            {Array.from(families, ([id, group], i) => (
              <option value={id} key={id}>{i + 1} / {families.size} · {group[0].node_id || id}</option>
            ))}
          </select>
        )}
      </div>
      {stale && <p className="v17-warning">{L('This tree is out of date. Reload the project and rerun analysis before restoring candidates.', '候选树已过期。请重新载入项目并运行分析后再恢复候选。')}</p>}
      {tree.status === 'empty' && <p>{L('Run editorial analysis to compare alternatives for each passage.', '运行编辑分析后即可逐段比较备选方案。')}</p>}
      <div className="v17-branches">
        {(Object.keys(labels) as Branch[]).map(key => (
          <div key={key}>
            <strong><code>{key}</code> · {labels[key]}</strong>
            {family.filter(item => item.branch === key).map(item => (
              <article key={item.candidate_id}>{candidateText(item)}</article>
            ))}
          </div>
        ))}
      </div>
      <div className="v17-row">
        <h3>{L('Rejected Pool Inspector', '落选候选检查器')} · {tree.rejected_pool.length}</h3>
        {rejected && (
          <select
            className="inline-input" aria-label={L('Rejected candidate', '落选候选')}
            value={rejected.candidate_id} onChange={e => {
              const item = tree.rejected_pool[e.target.selectedIndex];
              setInspectId(item.candidate_id);
              setFamilyId(item.family_id);
            }}
          >
            {tree.rejected_pool.map((item, i) => (
              <option key={item.candidate_id} value={item.candidate_id}>{i + 1} · {item.branch} · {item.title || item.node_id}</option>
            ))}
          </select>
        )}
      </div>
      {rejected && (
        <div className="v17-inspect">
          <div>{candidateText(rejected)}</div>
          <div>
            <strong>{L('Rejection reason', '落选原因')}</strong>
            <p>{rejected.rejection_reason || '—'}</p>
            <strong>{L('Lost insight', '可能损失的洞见')}</strong>
            <p>{rejected.lost_insight || '—'}</p>
            <button
              type="button" className="btn btn-sm" disabled={!canRevive || busy}
              onClick={() => {
                setFamilyId(rejected.family_id);
                onRevive(rejected);
              }}
            >
              <RotateCcw size={12} /> {L('Revive as pending child', '恢复为待审核子候选')}
            </button>
            <p className="v17-meta">{L('Revival keeps the original decision and leaves the manuscript unchanged.', '恢复后保留原决定，正文不会改动。')}</p>
          </div>
        </div>
      )}
      {tree.revived_candidate && (
        <p role="status">{L('Pending child created', '已创建待审核子候选')} · <code>{tree.revived_candidate.candidate_id}</code></p>
      )}
    </section>
  );
}
