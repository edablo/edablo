// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/MyCopyPage.jsx -- Workspace > My copy (T2436). The owner downloads everything the
// company has in edablo as one encrypted file. Owner only, like /api/copies: the file
// goes around roles, hidden fields and row rules.
import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useTranslation } from 'react-i18next';
import { Download, HardDriveDownload, Loader2, RefreshCw, Trash2 } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { apiDelete, apiGet, apiPost } from '../api/client';
import { fmtDate } from '../components/recoveryFormat';
import { btnCls } from '../components/fieldDensity';
import ConfirmDialog from '../components/ConfirmDialog';
import CopyDailyPanel from '../components/CopyDailyPanel';
import CopyKeyPanel from '../components/CopyKeyPanel';
import CopyOpenPanel from '../components/CopyOpenPanel';
import CopyUploadPanel from '../components/CopyUploadPanel';
import { realRolesOf } from '../utils/roles';

const POLL_MS = 3000;
const CARD = 'rounded-xl shadow-sm p-5 bg-surface border border-line';
const working = c => c.status === 'queued' || c.status === 'running';

export default function MyCopyPage() {
  const { t, i18n } = useTranslation('copies');
  const { user } = useAuth();
  const owner = realRolesOf(user).includes('owner');
  const snapshot = useLocation().state?.snapshot || null;    // "Download" next to a snapshot
  const [data, setData] = useState(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [replacing, setReplacing] = useState(false);
  const [removing, setRemoving] = useState(null);
  const list = data?.list || [];
  const active = list.some(working);
  const byHand = list.some(c => working(c) && c.with_files);

  const when = fmtDate;    // T2636: the same dates as on the Snapshots page
  const size = b => new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 })
    .format(b >= 1073741824 ? b / 1073741824 : b / 1048576) + (b >= 1073741824 ? ' GB' : ' MB');

  async function load(quiet) {
    try { setData(await apiGet('/api/copies', quiet ? { noOfflineReport: true } : {})); }
    catch (e) { if (!quiet) setErr(e?.message || t('failed')); }
  }
  useEffect(() => { if (owner) load(false); }, [owner]);     // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!active) return undefined;
    const timer = setInterval(() => load(true), POLL_MS);
    return () => clearInterval(timer);
  }, [active]);                                              // eslint-disable-line react-hooks/exhaustive-deps

  async function act(fn) {
    setBusy(true); setErr('');
    try { await fn(); await load(false); }
    catch (e) { setErr(e?.message || t('failed')); }
    finally { setBusy(false); }
  }

  if (!owner) {
    return (
      <div className="flex flex-col items-center justify-center h-full gap-3 px-6 text-center text-fg-faint">
        <HardDriveDownload size={36} style={{ opacity: 0.3 }} />
        <p className="text-sm">{t('ownersOnly')}</p>
      </div>
    );
  }

  const state = c => {
    if (c.status === 'queued') return t('state.queued');
    if (c.status === 'running') return t(`state.${c.stage || 'snapshot'}`, { done: c.done, total: c.total });
    if (c.status === 'failed') return t('state.failed', { reason: c.error });
    if (c.status === 'expired') return t('state.expired');
    const s = c.summary || {};
    return t(c.with_files ? 'state.ready' : 'state.readyDaily', { tables: s.tables, rows: s.rows, files: s.attachments, size: size(c.size_bytes || 0) });
  };

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="max-w-3xl mx-auto space-y-4">
        <div className="flex items-center gap-2">
          <HardDriveDownload size={20} className="text-accent" />
          <h1 className="text-xl font-semibold text-fg">{t('title')}</h1>
        </div>
        <div className={`${CARD} space-y-3`}>
          <p className="text-sm text-fg-2">{t('intro')}</p>
          <p className="text-2xs text-fg-muted">{t('notIncluded')}</p>
        </div>
        {err && <p role="alert" className="text-sm text-danger">{err}</p>}
        {!data ? (!err && <Loader2 size={20} className="animate-spin text-fg-muted" />) : (
          <>
            {(!data.key || replacing) && (
              <div className={CARD}>
                <CopyKeyPanel tenant={user.tenant_id} needsCode={data.needs_code} replacing={!!data.key}
                  onCancel={data.key ? () => setReplacing(false) : null}
                  onDone={() => { setReplacing(false); load(false); }} />
              </div>
            )}
            {data.key && (
              <div className={`${CARD} space-y-4`}>
                <div className="flex flex-wrap items-center gap-3">
                  <button type="button" data-tap disabled={busy || active} data-testid="copy-make"
                    onClick={() => act(() => apiPost('/api/copies', { snapshot_id: snapshot?.id ?? null }))}
                    className="inline-flex items-center gap-1.5 h-9 px-3 text-sm font-semibold rounded-lg bg-accent text-accent-fg disabled:opacity-50">
                    {active ? <Loader2 size={16} className="animate-spin" /> : <HardDriveDownload size={16} />}
                    {snapshot ? t('makeFrom', { at: when(snapshot.created_at) }) : t('make')}
                  </button>
                  {!replacing && (
                    <button type="button" data-tap className={btnCls('form', 'text-sm')} onClick={() => setReplacing(true)}>
                      <RefreshCw size={16} /> {t('key.replace')}
                    </button>
                  )}
                  <span className="text-2xs text-fg-muted">{t('key.since', { at: when(data.key.confirmed_at), who: data.key.confirmed_by })}</span>
                </div>
                {byHand && (
                  <p role="status" data-testid="copy-making" className="rounded-lg p-3 text-sm text-fg-2 bg-surface-2 break-words">
                    {data.mail_to ? t('makingMail', { who: data.mail_to }) : t('making')}
                  </p>
                )}
                {list.length === 0 ? <p className="text-sm text-fg-muted">{t('empty')}</p> : (
                  <ul className="divide-y divide-line">
                    {list.map(c => (
                      <li key={c.id} data-testid="copy-row" data-status={c.status} className="flex items-center gap-3 py-2.5">
                        <div className="flex-1 min-w-0">
                          <div className="text-sm text-fg">{when(c.summary?.snapshot_at || c.created_at)}</div>
                          <div className={`text-2xs ${c.status === 'failed' ? 'text-danger' : 'text-fg-muted'}`}>{state(c)}</div>
                          {c.status === 'ready' && c.recipient !== data.key.recipient && <div className="text-2xs text-warn">{t('oldKey')}</div>}
                          {c.status === 'ready' && c.summary?.interfaces === false && <div className="text-2xs text-warn">{t('dataOnly')}</div>}
                          {c.status === 'ready' && c.summary && c.summary.interfaces !== false && c.summary.automations !== true && <div className="text-2xs text-warn" data-testid="copy-no-automations">{t('noAutomations')}</div>}
                          {c.status === 'ready' && c.summary?.missing > 0 && <div className="text-2xs text-warn">{t('missing', { count: c.summary.missing })}</div>}
                          {c.downloaded_at && <div className="text-2xs text-fg-muted">{t('downloaded', { at: when(c.downloaded_at), who: c.downloaded_by })}</div>}
                        </div>
                        {c.status === 'ready' && (
                          <a href={`/api/copies/${c.id}/file`} download data-tap data-testid="copy-download" className={btnCls('form', 'text-sm')}>
                            <Download size={16} /> {t('download')}
                          </a>
                        )}
                        {!working(c) && (
                          <button type="button" data-tap className={btnCls('form')} title={t('delete')} aria-label={t('delete')} onClick={() => setRemoving(c)}>
                            <Trash2 size={16} />
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
                <p className="text-2xs text-fg-muted">{t('keep')}</p>
              </div>
            )}
            {data.key && (
              <div className={CARD}>
                <CopyDailyPanel tenant={user.tenant_id} daily={data.daily} computers={data.computers} busy={busy} act={act} when={when} needsCode={data.needs_code} />
              </div>
            )}
            <div className={CARD}><CopyOpenPanel /></div>
            <div className={CARD}><CopyUploadPanel when={when} /></div>
          </>
        )}
      </div>
      {removing && (
        <ConfirmDialog message={t('deleteAsk', { at: when(removing.created_at) })} confirmLabel={t('delete')}
          onConfirm={() => { const { id } = removing; setRemoving(null); act(() => apiDelete(`/api/copies/${id}`)); }}
          onCancel={() => setRemoving(null)} />
      )}
    </div>
  );
}
