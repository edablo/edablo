// SPDX-License-Identifier: AGPL-3.0-or-later
// components/AddDatabaseModal.jsx — T38-S5
// Owner-only "add database" modal: CREATE a new empty Baserow base, or CONNECT
// an existing UNASSIGNED base by its id. POSTs to /api/provision/database
// (owner-gated; the per-tenant base limit + one-base-one-tenant rule are
// enforced server-side). Prop-controlled — RawDataPage opens it from the
// "Add database" affordance and refetches the base/table lists on success.
import { ACCENT } from '../constants';
import { useState } from 'react';
import portal from '../utils/portal';
import { X, Loader2, Database, Plus, Link2 } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import { addDatabase } from '../api/builder';

const inputCls = 'w-full px-3 py-2 text-sm rounded-lg border border-line focus:border-line-2 outline-none';

export default function AddDatabaseModal({ onClose, onAdded }) {
  const [mode, setMode] = useState('create');   // 'create' | 'connect'
  const [name, setName] = useState('');
  const [appId, setAppId] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState('');

  const close = () => { if (!busy) onClose?.(); };
  useEscapeKey(close, true);

  const submit = async () => {
    setErr('');
    if (mode === 'create') {
      if (name.trim().length < 1) { setErr('Enter a name for the new database'); return; }
    } else if (!/^\d+$/.test(appId.trim())) {
      setErr('Enter the numeric id of the base to connect'); return;
    }
    setBusy(true);
    try {
      const res = mode === 'create'
        ? await addDatabase({ name: name.trim() })
        : await addDatabase({ app_id: parseInt(appId.trim(), 10) });
      setBusy(false);
      onAdded?.(res);
    } catch (e) {
      setBusy(false);
      setErr(e?.message || 'Failed to add database');
    }
  };

  const tab = (key, icon, lbl) => (
    <button onClick={() => { setMode(key); setErr(''); }}
      className={'flex-1 flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium rounded-lg transition-colors '
        + (mode === key ? 'text-accent-fg' : 'text-fg-2 hover:bg-surface-2')}
      style={mode === key ? { background: ACCENT } : undefined}>
      {icon}{lbl}
    </button>
  );

  return portal(
    <div className="fixed inset-0 z-[100] flex items-center justify-center bg-backdrop" onMouseDown={close}>
      <div className="w-[420px] max-w-overlay rounded-2xl bg-surface shadow-modal" onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="flex items-center gap-2">
            <Database size={18} style={{ color: ACCENT }} />
            <h2 className="text-sm font-semibold text-fg">Add database</h2>
          </div>
          <button onClick={close} disabled={busy} className="text-fg-faint hover:text-fg-2 disabled:opacity-40"><X size={18} /></button>
        </div>
        <div className="px-5 py-4 space-y-3">
          <div className="flex gap-1.5 p-1 bg-surface-2 rounded-lg">
            {tab('create', <Plus size={14} />, 'Create new')}
            {tab('connect', <Link2 size={14} />, 'Connect existing')}
          </div>
          {mode === 'create' ? (
            <label className="block">
              <span className="block text-xs font-medium text-fg-2 mb-1">Database name</span>
              <input autoFocus value={name} onChange={e => setName(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') submit(); }}
                placeholder="e.g. Archive" className={inputCls} />
              <span className="block text-2xs text-fg-faint mt-1">A new empty Baserow base is created and attached to this panel.</span>
            </label>
          ) : (
            <label className="block">
              <span className="block text-xs font-medium text-fg-2 mb-1">Base ID</span>
              <input autoFocus type="number" value={appId} onChange={e => setAppId(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter') submit(); }}
                placeholder="e.g. 312" className={inputCls} />
              <span className="block text-2xs text-fg-faint mt-1">Attach an existing Baserow base by its id. It must not already belong to another panel.</span>
            </label>
          )}
          {err && <p className="text-xs text-red-600 bg-red-50 rounded-lg px-3 py-2">{err}</p>}
        </div>
        <div className="flex justify-end gap-2 px-5 py-4 border-t border-line">
          <button onClick={close} disabled={busy} className="px-3 py-1.5 text-sm rounded-lg text-fg-2 hover:bg-surface-2 disabled:opacity-40">Cancel</button>
          <button onClick={submit} disabled={busy}
            className="px-3 py-1.5 text-sm rounded-lg text-accent-fg disabled:opacity-50 flex items-center gap-1.5"
            style={{ background: ACCENT }}>
            {busy && <Loader2 size={14} className="animate-spin" />}
            {busy ? (mode === 'create' ? 'Creating…' : 'Connecting…') : (mode === 'create' ? 'Create database' : 'Connect database')}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
