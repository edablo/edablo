// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PublicLinkList.jsx -- the links that exist, under both windows that make
// them (table/PublicLinkModal, StandingFormLinkModal). One list since T2638: it was
// written twice, and the ceiling per day would have been a third thing to keep equal.
import { useState } from 'react';
import { Copy, Check, Ban } from 'lucide-react';
import { revokePublicLink, setLinkMaxPerDay } from '../api/publicLinks';
import { DENSITY } from './fieldDensity';

const _d = DENSITY.form;
const box = `${_d.box} ${_d.text} ${_d.px} border border-line bg-surface text-fg rounded-lg focus:outline-none focus:border-edablo`;
export const DEFAULT_PER_DAY = 200;   // backend/public_form_uses.py

export function CopyBtn({ text }) {
  const [ok, setOk] = useState(false);
  return (
    <button type="button" title="Copy link"
      onClick={() => { navigator.clipboard?.writeText(text).then(() => { setOk(true); setTimeout(() => setOk(false), 1500); }); }}
      className="inline-flex items-center gap-1 text-xs text-fg-2 hover:text-fg border border-line rounded-lg px-2 py-1">
      {ok ? <Check size={12} className="text-success" /> : <Copy size={12} />}{ok ? 'Copied' : 'Copy'}
    </button>
  );
}

// T2638: the ceiling per link and day, for a link being made.
export function PerDayInput({ value, onChange }) {
  return (
    <label className="text-xs text-fg-2" title="When a day is full, visitors are asked to come back tomorrow and the owner gets one message.">
      Max per day
      <input type="number" min={1} placeholder={String(DEFAULT_PER_DAY)} value={value}
             onChange={e => onChange(e.target.value)} className={`${box} ml-2 w-20`} />
    </label>
  );
}

// ... and for one that exists: saved on Enter or when the box is left.
function PerDay({ link, onChanged, onError }) {
  const [v, setV] = useState(String(link.maxPerDay));
  const save = async () => {
    if (v === String(link.maxPerDay)) return;
    onError('');
    try { setV(String((await setLinkMaxPerDay(link.id, v)).maxPerDay)); onChanged(); }
    catch (err) { setV(String(link.maxPerDay)); onError(err?.message || 'Could not change the link.'); }
  };
  return (
    <label className="inline-flex items-center gap-1 text-2xs text-fg-faint shrink-0">
      Max per day
      <input type="number" min={1} value={v} onChange={e => setV(e.target.value)} onBlur={save}
             onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }} className={`${box} w-20`} />
    </label>
  );
}

export default function PublicLinkList({ title, links, nameOf, onChanged }) {
  const [error, setError] = useState('');
  const revoke = async (id) => {
    setError('');
    try { await revokePublicLink(id); onChanged(); }
    catch (err) { setError(err?.message || 'Could not change the link.'); }
  };
  return (
    <div>
      <div className="text-xs font-medium text-fg-2 mb-1.5">{title}</div>
      {!links.length && <div className="text-xs text-fg-faint">None yet.</div>}
      {error && <div className="text-xs text-danger mb-1.5">{error}</div>}
      <div className="space-y-1.5">
        {links.map(l => (
          <div key={l.id} className="flex flex-wrap items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
            <div className="min-w-0 flex-1 basis-40">
              <div className="text-xs text-fg truncate">{nameOf(l)}</div>
              <div className="text-2xs text-fg-faint">
                {l.state}{l.singleUse ? ' · single use' : ''}{l.requireLogin ? ' · sign-in' : ''}{l.allowUpsert ? ' · matches' : ''}
                {l.maxUses != null ? ` · ${l.useCount}/${l.maxUses} used` : ` · used ${l.useCount}×`}
                {' · exp '}{l.expiresAt ? new Date(l.expiresAt).toLocaleString() : ''}
              </div>
            </div>
            {l.state === 'active' && !l.singleUse && <PerDay link={l} onChanged={onChanged} onError={setError} />}
            {l.state === 'active' && l.url && <CopyBtn text={l.url} />}
            {l.state === 'active' && (
              <button type="button" title="Revoke" onClick={() => revoke(l.id)}
                      className="inline-flex items-center gap-1 text-xs text-danger border border-line rounded-lg px-2 py-1 hover:bg-danger-bg">
                <Ban size={12} /> Revoke
              </button>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}
