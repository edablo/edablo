// SPDX-License-Identifier: AGPL-3.0-or-later
// components/CopyDailyPanel.jsx -- T2436: "Every day": the hour, the program for the
// computer, and which computers have one.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { CalendarClock, Download, Trash2 } from 'lucide-react';
import { apiPost, apiPut } from '../api/client';
import { revokePersonalToken } from '../api/personalTokens';
import { btnCls } from './fieldDensity';
import ConfirmDialog from './ConfirmDialog';
import useOwnerProof from './OwnerProofDialog';
import { programText } from '../utils/copyProgram';
import { saveBlob } from '../utils/saveBlob';

export default function CopyDailyPanel({ tenant, daily, computers, busy, act, when, needsCode }) {
  const { t } = useTranslation('copies');
  const [hour, setHour] = useState(daily.hour);
  const [made, setMade] = useState(false);
  const [removing, setRemoving] = useState(null);
  const tz = daily.enabled ? daily.tz : Intl.DateTimeFormat().resolvedOptions().timeZone;
  const save = (enabled, h) => act(() => apiPut('/api/copies/daily', { enabled, hour: h, tz }));

  const [prove, proofDialog] = useOwnerProof(needsCode);
  const program = () => prove(true, t('daily.program'), p => apiPost('/api/copies/daily/token', p)).then(({ token }) => {
    const text = programText({ server: window.location.origin, company: tenant, token, hour: daily.hour });
    saveBlob(new Blob([text], { type: 'application/octet-stream' }), `edablo-copy-${tenant}.cmd`);
    setMade(true);
    return act(async () => {});   // T2741: the new computer is in the list at once
  }).catch(() => {});   // cancelled: the window has shown every other error

  return (
    <div className="space-y-3">
      <h2 className="flex items-center gap-2 text-sm font-semibold text-fg"><CalendarClock size={16} /> {t('daily.title')}</h2>
      <p className="text-sm text-fg-2">{t('daily.text')}</p>
      <div className="flex flex-wrap items-center gap-3 text-sm text-fg">
        <label className="inline-flex items-center gap-2">
          <input type="checkbox" data-testid="copy-daily-on" className="accent-[var(--accent)]" checked={daily.enabled} disabled={busy}
            onChange={e => save(e.target.checked, hour)} />
          {t('daily.on')}
        </label>
        <select data-tap aria-label={t('daily.hour')} data-testid="copy-daily-hour" value={hour} disabled={busy}
          className={btnCls('form', 'text-sm')}
          onChange={e => { const h = Number(e.target.value); setHour(h); if (daily.enabled) save(true, h); }}>
          {Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{`${String(h).padStart(2, '0')}:00`}</option>)}
        </select>
        <span className="text-2xs text-fg-muted">{tz}</span>
      </div>
      {daily.enabled && (
        <>
          <button type="button" data-tap disabled={busy} data-testid="copy-program" onClick={program} className={btnCls('form', 'text-sm')}>
            <Download size={16} /> {t('daily.program')}
          </button>
          <p className="text-2xs text-fg-muted">{made ? t('daily.made') : t('daily.programText')}</p>
        </>
      )}
      {computers.length > 0 && (
        <ul className="divide-y divide-line">
          {computers.map(c => (
            <li key={c.id} data-testid="copy-computer" className="flex items-center gap-3 py-2">
              <span className="flex-1 min-w-0 text-sm text-fg">
                {t('daily.computer', { at: when(c.created_at) })}
                <span className="block text-2xs text-fg-muted">{c.last_used_at ? t('daily.seen', { at: when(c.last_used_at) }) : t('daily.neverSeen')}</span>
              </span>
              <button type="button" data-tap className={btnCls('form')} title={t('daily.remove')} aria-label={t('daily.remove')} onClick={() => setRemoving(c)}>
                <Trash2 size={16} />
              </button>
            </li>
          ))}
        </ul>
      )}
      {proofDialog}
      {removing && (
        <ConfirmDialog message={t('daily.removeAsk', { at: when(removing.created_at) })} confirmLabel={t('daily.remove')}
          onConfirm={() => { const { id } = removing; setRemoving(null); act(() => revokePersonalToken(id)); }}
          onCancel={() => setRemoving(null)} />
      )}
    </div>
  );
}
