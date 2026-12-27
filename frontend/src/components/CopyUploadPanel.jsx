// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyUploadPanel.jsx -- T2436 stage 3: restore a copy (T2654: in three steps). First only a check and
// a preview; then the question whether to keep the present state; then the report and Undo.
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowRight, FolderOpen, Loader2, PackagePlus, Undo2 } from 'lucide-react';
import { apiDelete, apiGet, apiPost, resolveErrPayload } from '../api/client';
import { btnCls } from './fieldDensity';
import ConfirmDialog from './ConfirmDialog';
import CopyFileSteps, { CopyFilePick } from './CopyFileSteps';
import CopyUploadAutomations from './CopyUploadAutomations';
import { readKeyFile } from '../utils/copyKey';
import { uploadAttachments, uploadCopy } from '../utils/copyUpload';

const POLL_MS = 2500;
const RUNNING = ['checking', 'queued', 'running', 'undoing'];
const MAIN = 'inline-flex items-center gap-1.5 min-h-9 px-3 py-1.5 text-left text-sm font-semibold rounded-lg bg-accent text-accent-fg disabled:opacity-50';
const OTHER = btnCls('form', 'text-sm disabled:opacity-50');

/** [{what, where: [...]}]: the same kind of remark once, with its places. */
const grouped = notes => Object.entries(notes.reduce((m, n) => ({ ...m, [n.what]: [...(m[n.what] || []), n.where] }), {}));

export default function CopyUploadPanel({ when }) {
  const { t } = useTranslation('copies');
  const [state, setState] = useState(null);       // {upload, part} from the server
  const [copy, setCopy] = useState(null);         // [File], like the key
  const [key, setKey] = useState(null);
  const [sending, setSending] = useState(null);   // 0..1 while this browser sends
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState(null);           // 'bare' | 'undo'
  const [err, setErr] = useState('');
  const dirRef = useRef(null);
  const up = state?.upload;
  const running = !!up && RUNNING.includes(up.status);

  async function load(quiet) {
    try { setState(await apiGet('/api/copy-uploads', quiet ? { noOfflineReport: true } : {})); }
    catch (e) { if (!quiet) setErr(e?.message || t('failed')); }
  }
  useEffect(() => { load(false); }, []);          // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(() => load(true), POLL_MS);
    return () => clearInterval(timer);
  }, [running]);                                  // eslint-disable-line react-hooks/exhaustive-deps

  async function act(fn) {
    setBusy(true); setErr('');
    try { await fn(); }
    catch (e) { setErr(e?.name === 'DecryptError' ? t('open.failed') : e?.message || t('failed')); }
    finally { setBusy(false); setSending(null); await load(true); }
  }
  async function identity() {
    const found = key && readKeyFile(await key[0].text());
    if (!found) throw new Error(t('open.noKey'));
    return found;
  }
  const send = () => act(async () => { const id = await identity(); setSending(0); await uploadCopy(id, copy[0], setSending); });
  const folder = files => act(async () => {
    const id = await identity();
    setSending(0);
    if (!await uploadAttachments(id, up.id, state.part, up.preview.attachments_missing, files, setSending)) throw new Error(t('put.noneFound'));
    await apiPost(`/api/copy-uploads/${up.id}/recheck`, {});
  });
  const start = (backup, confirmed) => act(() => apiPost(`/api/copy-uploads/${up.id}/start`, { backup, confirmed }));

  const p = up?.preview, missing = p?.attachments_missing?.length || 0;
  const choose = set => files => { set(files); setErr(''); };
  const step = () => {
    if (up.status === 'running' && up.stage === 'backup') return t('put.stage.backup');
    const name = up.stage || up.status;
    return t([`put.stage.${name}`, 'put.stage.queued'], { done: up.done, total: up.total });
  };

  return (
    <div className="space-y-3" data-testid="copy-put" data-status={up?.status || ''}>
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fg"><PackagePlus size={16} /> {t('put.title')}</h2>
      <p className="text-sm text-fg-2">{t('put.text')}</p>

      {sending !== null && (
        <p className="flex items-center gap-2 text-sm text-fg"><Loader2 size={16} className="animate-spin" /> {t('put.sending', { percent: Math.floor(sending * 100) })}</p>
      )}
      {running && <p className="flex items-center gap-2 text-sm text-fg" data-testid="copy-put-step"><Loader2 size={16} className="animate-spin" /> {step()}</p>}

      {up?.status === 'checked' && sending === null && (
        <div className="space-y-3">
          <p className="text-sm font-semibold text-fg">{t('put.checked')}</p>
          <p className="text-sm text-fg" data-testid="copy-put-preview">
            {t('put.preview', { company: p.company, at: when(p.made_at), tables: p.tables, rows: p.rows, pages: p.pages, files: p.attachments })}
          </p>
          <p className="text-sm text-fg-2" data-testid="copy-put-preview-automations">
            {p.automations == null ? t('put.previewNoAutos') : t('put.previewAutos', { count: p.automations })}
          </p>
          <p className="text-sm text-fg-2">{t('put.adds')}</p>
          {missing > 0 && (
            <div className="space-y-2">
              <p className="text-sm text-warn">{t('put.missing', { count: missing })}</p>
              <div className="flex flex-wrap items-center gap-2">
                {!key && <CopyFilePick kind="key" files={key} onPick={choose(setKey)} testId="copy-put-key" />}
                <input ref={dirRef} type="file" multiple webkitdirectory="" className="hidden" data-testid="copy-put-folder"
                  onChange={e => { const files = [...(e.target.files || [])]; e.target.value = ''; if (files.length) folder(files); }} />
                <button type="button" data-tap disabled={busy || !key} className={OTHER} onClick={() => dirRef.current?.click()}>
                  <FolderOpen size={16} /> {t('put.pickFolder')}
                </button>
              </div>
            </div>
          )}
          {p.has_data && <p className="text-sm font-semibold text-fg">{t('put.question')}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" data-tap disabled={busy} data-testid="copy-put-safe" className={MAIN} onClick={() => start(true, false)}>{t(p.has_data ? 'put.yes' : 'put.go')}</button>
            {p.has_data && <button type="button" data-tap disabled={busy} data-testid="copy-put-bare" className={OTHER} onClick={() => setAsk('bare')}>{t('put.no')}</button>}
            <button type="button" data-tap disabled={busy} className={OTHER} onClick={() => act(() => apiDelete(`/api/copy-uploads/${up.id}`))}>{t('cancel')}</button>
          </div>
        </div>
      )}

      {up?.status === 'done' && up.report && (
        <div className="space-y-2" data-testid="copy-put-report">
          <p className="text-sm text-success">{t('put.done', { at: when(up.finished_at), tables: up.report.tables, rows: up.report.rows, pages: up.report.pages, files: up.report.attachments })}</p>
          <p className="text-sm text-fg-2">{t('put.next')}</p>
          <CopyUploadAutomations items={up.report.automations} />
          {up.snapshot_id && <p className="text-2xs text-fg-muted">{t('put.kept')}</p>}
          {up.report.notes.length > 0 && (
            <details className="text-sm text-fg">
              <summary data-tap className="cursor-pointer">{t('put.notes', { count: up.report.notes.length + up.report.more })}</summary>
              <ul className="mt-2 space-y-2">
                {grouped(up.report.notes).map(([what, where]) => (
                  <li key={what}>
                    {t(`put.note.${what}`)}
                    <span className="block text-2xs text-fg-muted break-words">{[...new Set(where.filter(Boolean))].join(', ')}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}
          <button type="button" data-tap disabled={busy} data-testid="copy-put-undo" className={OTHER} onClick={() => setAsk('undo')}><Undo2 size={16} /> {t('put.undo')}</button>
        </div>
      )}
      {up?.status === 'undone' && <p className="text-sm text-fg">{t('put.undone')}</p>}
      {(up?.status === 'failed' || up?.status === 'leftover') && <p role="alert" className="text-sm text-danger" data-testid="copy-put-error">{up.error_parts?.map(resolveErrPayload).join(' ') || up.error}</p>}
      {up?.status === 'leftover' && (
        <button type="button" data-tap disabled={busy} className={OTHER} onClick={() => act(() => apiPost(`/api/copy-uploads/${up.id}/undo`, {}))}><Undo2 size={16} /> {t('put.again')}</button>
      )}

      {state && !running && up?.status !== 'checked' && up?.status !== 'leftover' && sending === null && (
        <div className={up?.status === 'done' || up?.status === 'failed' ? 'pt-4 border-t border-line' : undefined}>
          <CopyFileSteps copies={copy} copyKey={key} onCopies={choose(setCopy)} onKey={choose(setKey)}
            ids={{ copy: 'copy-put-file', key: 'copy-put-key' }}
            last={{ title: t('put.step'), hint: t('put.checkHint'), button: (
              <button type="button" data-tap disabled={!copy || !key || busy} data-testid="copy-put-check" onClick={send} className={MAIN}>
                {t('put.check')} <ArrowRight size={16} />
              </button>
            ) }} />
        </div>
      )}
      {err && <p role="alert" className="text-sm text-danger">{err}</p>}
      {ask && (
        <ConfirmDialog message={t(ask === 'undo' ? 'put.undoAsk' : 'put.bareAsk')} confirmLabel={t(ask === 'undo' ? 'put.undo' : 'put.no')}
          onConfirm={() => { const what = ask; setAsk(null); if (what === 'undo') act(() => apiPost(`/api/copy-uploads/${up.id}/undo`, {})); else start(false, true); }}
          onCancel={() => setAsk(null)} />
      )}
    </div>
  );
}
