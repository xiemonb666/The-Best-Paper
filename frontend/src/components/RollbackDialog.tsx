import { useEffect, useRef, useState } from 'react';
import { api } from '../api';
import { useI18n } from '../i18n';
import type { RollbackPreview } from '../types';
import { useModalFocusTrap } from '../utils/useModalFocusTrap';

export type RollbackRequest = {
  projectId: string;
  version: number;
  group?: Array<{ id: string; title: string }>;
};

export function validRollbackPreview(preview: RollbackPreview, version: number) {
  const validHash = (hash: string | null) => hash === null || (typeof hash === 'string' && /^[a-f\d]{64}$/i.test(hash));
  return preview.project_version === version && Array.isArray(preview.files)
    && preview.files.every((f) => f && typeof f.path === 'string' && f.path.trim()
      && typeof f.is_binary === 'boolean' && (f.current_sha256 || f.original_sha256)
      && validHash(f.current_sha256) && validHash(f.original_sha256));
}

export function RollbackFiles({ files }: Pick<RollbackPreview, 'files'>) {
  const { lang } = useI18n();
  const en = lang === 'en';
  const changed = files.filter((file) => file.current_sha256 !== file.original_sha256);
  const unchanged = files.filter((file) => file.is_binary && file.current_sha256 === file.original_sha256);
  function renderFile(file: RollbackPreview['files'][number]) {
    return (
      <div className="rollback-file" key={file.path}>
        <strong>{file.path}</strong>{' '}
        {file.is_binary && <span className="pill">{en ? 'Binary' : '二进制'}</span>}
        <dl>
          <dt>{en ? 'Current SHA-256' : '当前 SHA-256'}</dt>
          <dd><code>{file.current_sha256 ?? (en ? 'Absent' : '当前不存在')}</code></dd>
          <dt>{en ? 'Original SHA-256' : '原始 SHA-256'}</dt>
          <dd><code>{file.original_sha256 ?? (en ? 'Will be removed' : '将移除')}</code></dd>
        </dl>
      </div>
    );
  }
  return (
    <div data-testid="rollback-file-hashes">
      <strong>{en ? 'Files to restore or remove' : '将恢复或移除的文件'} · {changed.length}</strong>
      {changed.map(renderFile)}
      {unchanged.length > 0 && (
        <details>
          <summary>{en ? 'Unchanged binary files' : '未变动的二进制文件'} · {unchanged.length}</summary>
          {unchanged.map(renderFile)}
        </details>
      )}
    </div>
  );
}

export function RollbackDialog({ request, version, busy, onCancel, onConfirm }: {
  request: RollbackRequest;
  version: number;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const { lang } = useI18n();
  const en = lang === 'en';
  const ref = useRef<HTMLDivElement>(null);
  const [preview, setPreview] = useState<RollbackPreview | null>(null);
  const [error, setError] = useState('');
  const { projectId, group } = request;
  useModalFocusTrap(true, () => { if (!busy) onCancel(); }, ref);

  useEffect(() => {
    if (group) return;
    const controller = new AbortController();
    api.getRollbackPreview(projectId, controller.signal)
      .then((result) => { if (!controller.signal.aborted) setPreview(result); })
      .catch((e: Error) => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [projectId, group]);

  const stale = request.version !== version || (preview !== null && !validRollbackPreview(preview, version));
  const ready = !stale && !error && (group ? group.length > 0 : preview !== null);
  return (
    <div className="modal-backdrop">
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="rollback-title" className="modal-box modal-wide">
        <h2 id="rollback-title">
          {group ? (en ? 'Roll back selected edits' : '回退选中修改') : (en ? 'Restore original project' : '恢复原始项目')}
          {' · v'}{request.version}
        </h2>
        {group ? (
          <>
            <p className="disclosure-box">
              {en ? 'Selected edits and accepted edits that depend on them will return to pending. Custom text and sign-offs will be cleared.'
                : '所选修改及依赖它们的已采纳修改将回到待定状态，手改文本和签核将被清除。'}
            </p>
            <ul>{group.map((item) => <li key={item.id}>{item.title || item.id}</li>)}</ul>
          </>
        ) : (
          <>
            <p className="disclosure-box">
              {en ? 'Restore the entire import snapshot, including sources, binary figures, scripts, bibliography and layout. This resets project edits. External files stay unchanged.'
                : '将恢复整个导入快照，包含源码、二进制配图、脚本、书目和版面，同时重置项目内的修改。外部文件保持原样。'}
            </p>
            {preview && !stale && <RollbackFiles files={preview.files} />}
            {!preview && !error && !stale && <p role="status">{en ? 'Checking file hashes…' : '正在核对文件哈希…'}</p>}
          </>
        )}
        {error && <p role="alert">{error}</p>}
        {stale && <p role="alert">{en ? 'Preview invalid or out of date. Reload the project before restoring.' : '预览无效或已过期，请刷新项目后再恢复。'}</p>}
        <div className="action-row">
          <button type="button" className="btn" disabled={busy} onClick={onCancel}>{en ? 'Cancel' : '取消'}</button>
          <button type="button" className="btn btn-danger" disabled={!ready || busy} onClick={onConfirm}>
            {busy ? (en ? 'Restoring…' : '恢复中…') : group ? (en ? 'Roll back group' : '整组回退') : (en ? 'Restore entire project' : '恢复整个项目')}
          </button>
        </div>
      </div>
    </div>
  );
}
