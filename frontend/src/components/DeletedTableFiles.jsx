// SPDX-License-Identifier: AGPL-3.0-or-later
// components/DeletedTableFiles.jsx
// T2550: what deleted tables left behind (record layouts, forms, cards), in the Publish
// window. Publish skips them; restoring the table brings them back; Remove is for good, so
// it asks once more in the row.
import { useState } from 'react';
import { Trash2 } from 'lucide-react';
import { apiDelete } from '../api/client';
import { btnCls } from './fieldDensity';

const KIND = { layout: 'record layouts', form: 'forms', card: 'cards' };

export default function DeletedTableFiles({ tables = [], onRemoved }) {
  const [askId, setAskId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  if (!tables.length) return null;

  const remove = async (id) => {
    setBusy(true); setErr(null);
    try {
      await apiDelete(`/api/interface/deleted-tables/${encodeURIComponent(id)}`);
      setAskId(null);
      await onRemoved?.();
    } catch (e) {
      setErr(e?.message || 'Could not remove');
    } finally { setBusy(false); }
  };

  return (
    <div className="mb-5" data-deleted-tables="1">
      <div className="text-2xs font-semibold text-fg-muted uppercase tracking-wide mb-1">Left from deleted tables</div>
      <div className="text-2xs text-fg-muted mb-1.5">Not published. They come back if you restore the table.</div>
      {err && <div className="text-2xs text-danger mb-1">{err}</div>}
      {tables.map(t => (
        <div key={t.id} data-toolbar className="flex items-center gap-2 py-1 text-xs text-fg">
          <span className="flex-1 min-w-0 truncate">
            {t.name || `#${t.id}`}
            {t.kinds?.length > 0 && <span className="text-fg-muted">: {t.kinds.map(k => KIND[k] || k).join(', ')}</span>}
          </span>
          {askId === t.id ? (<>
            <button type="button" disabled={busy} onClick={() => remove(t.id)} className={btnCls('inline', 'text-danger disabled:opacity-50')}>Remove for good</button>
            <button type="button" disabled={busy} onClick={() => setAskId(null)} className={btnCls()}>Cancel</button>
          </>) : (
            <button type="button" onClick={() => setAskId(t.id)} className={btnCls()}><Trash2 size={12} />Remove</button>
          )}
        </div>
      ))}
    </div>
  );
}
