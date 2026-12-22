// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ManualOrdersManager.jsx
// T195 S2 -- owner-only MODAL manager for a table's MANUAL ROW ORDERS.
// Opened via the `edablo:open-manual-orders` CustomEvent (ManualOrdersManagerHost),
// fired by the WCP Table "Manage manual orders" button (S3).
//
// A "manual order" is a named entry bound to a VISIBLE decimal Baserow field
// that holds per-row drag positions. Creating an entry provisions the field on
// save; deleting an entry deletes that Baserow field server-side (reconcile-on-
// PUT, LIVE-guarded) -- which also breaks any n8n workflow reading it, hence the
// delete confirm. Exactly one entry is the default. The actual drag lives in the
// grid (S4); this is only the registry manager.

import { useState, useEffect, useCallback, useRef } from 'react';
import portal from '../utils/portal';
import { Plus, Trash2, X } from 'lucide-react';
import { getManualOrders, putManualOrders } from '../api/builder';
import useEscapeKey from '../hooks/useEscapeKey';

export default function ManualOrdersManager({ tableId, tableName = null, linkFieldId = null, linkFieldName = null, onClose }) {
  // Context scoping (T195 v2): opened from a plain table widget -> manage the
  // table's kind='field' orders; opened from a linked-records widget -> manage
  // the kind='list' orders of ONE link field. `orders` always holds the FULL
  // registry; only the scoped subset is shown/edited, the rest is passed
  // through on save untouched (a PUT reconciles fields, so dropping them here
  // would delete their Baserow columns).
  const kind = linkFieldId ? 'list' : 'field';
  const inScope = (o) => (kind === 'list' ? (o.kind === 'list' && o.linkFieldId === linkFieldId) : (o.kind !== 'list'));
  const [orders, setOrders] = useState(null);   // null = loading
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState(null);
  const dirtyRef = useRef(false);

  useEffect(() => {
    let alive = true;
    getManualOrders(tableId)
      .then(res => { if (alive) setOrders(Array.isArray(res?.orders) ? res.orders : []); })
      .catch(() => { if (alive) { setOrders([]); setErr('Could not load manual orders'); } });
    return () => { alive = false; };
  }, [tableId]);

  const markDirty = () => { dirtyRef.current = true; };
  const setName = (i, name) => { markDirty(); setOrders(os => os.map((o, j) => j === i ? { ...o, name } : o)); };
  const setDefault = (i) => { markDirty(); setOrders(os => os.map((o, j) => (inScope(o) ? { ...o, default: j === i } : o))); };
  const addOrder = () => {
    markDirty();
    setOrders(os => { const cur = os || []; const scoped = cur.filter(inScope); return [...cur, { orderId: null, name: linkFieldName ? `${linkFieldName} manual order` : 'Manual order', default: scoped.length === 0, fieldId: null, kind, linkFieldId: linkFieldId || undefined }]; });
  };
  const removeOrder = (i) => {
    const o = orders[i];
    const msg = o?.fieldId
      ? `Delete manual order "${o?.name || ''}"? This also deletes its Baserow field ${o.fieldId} and breaks any n8n workflow that reads it.`
      : `Delete manual order "${o?.name || ''}"?`;
    if (!window.confirm(msg)) return;
    markDirty();
    setOrders(os => {
      let next = os.filter((_, j) => j !== i);
      const scoped = next.filter(inScope);
      if (scoped.length && !scoped.some(x => x.default)) {
        const firstId = scoped[0];
        next = next.map(x => (x === firstId ? { ...x, default: true } : x));
      }
      return next;
    });
  };

  const save = useCallback(async () => {
    setSaving(true); setErr(null);
    try {
      const prevIds = new Set((orders || []).filter(o => o.orderId).map(o => o.orderId));
      const res = await putManualOrders(tableId, { orders });
      const next = Array.isArray(res?.orders) ? res.orders : orders;
      setOrders(next);
      // T195 UX: tell the picker which entries are NEW so it can auto-select
      // them -- without this the user creates an order, lands back in the
      // setup panel and still has to open the dropdown and pick it by hand.
      const created = next.filter(o => o.orderId && !prevIds.has(o.orderId) && inScope(o)).map(o => o.orderId);
      if (created.length) window.dispatchEvent(new CustomEvent('edablo:manual-order-created', { detail: { tableId, orderIds: created } }));
      dirtyRef.current = false;
      onClose?.();
    } catch (e) {
      setErr(e?.message || 'Save failed');
    } finally {
      setSaving(false);
    }
  }, [tableId, orders, onClose]);

  const requestClose = useCallback(() => {
    if (dirtyRef.current && !window.confirm('Discard unsaved changes?')) return;
    onClose?.();
  }, [onClose]);

  // T1345: on the shared escape stack, not a private window listener -- otherwise a
  // picker opened on top of this modal and one Escape closed both.
  useEscapeKey(requestClose);

  return portal(
    <div className="fixed inset-0 z-[9998] flex items-center justify-center bg-backdrop" onMouseDown={requestClose}>
      <div className="w-[min(560px,var(--overlay-max-w))] max-h-[85vh] flex flex-col rounded-lg bg-surface shadow-modal" onMouseDown={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3 border-b">
          <div>
            <div className="text-sm font-medium text-fg">Manual orders</div>
            {(tableName || linkFieldName) && <div className="text-xs text-fg-faint">{[tableName, linkFieldName].filter(Boolean).join(' \u00b7 ')}</div>}
          </div>
          <button onClick={requestClose} className="text-fg-faint hover:text-fg-2"><X size={18} /></button>
        </div>

        <div className="flex-1 overflow-auto px-5 py-3">
          {orders === null ? (
            <div className="py-8 text-center text-sm text-fg-faint">Loading...</div>
          ) : orders.filter(inScope).length === 0 ? (
            <div className="py-8 text-center text-sm text-fg-faint">
              No manual orders yet. Add one to let users drag-reorder rows; the order is saved in a Baserow field and readable by n8n.
            </div>
          ) : (
            <ul className="space-y-2">
              {orders.map((o, i) => ({ o, i })).filter(({ o }) => inScope(o)).map(({ o, i }) => (
                <li key={o.orderId || `new-${i}`} className="flex items-center gap-3 rounded-lg border px-3 py-2">
                  <input type="radio" name="mo-default" checked={!!o.default} onChange={() => setDefault(i)} title="Default manual order" className="accent-accent" />
                  <input value={o.name || ''} onChange={e => setName(i, e.target.value)} placeholder="Order name" className="flex-1 min-w-0 text-sm outline-none border-b border-transparent focus:border-line-2 py-0.5" />
                  <span className="text-2xs text-fg-faint whitespace-nowrap">{o.fieldId ? o.fieldId : 'field on save'}</span>
                  <button onClick={() => removeOrder(i)} className="text-fg-faint hover:text-red-600" title="Delete manual order"><Trash2 size={14} /></button>
                </li>
              ))}
            </ul>
          )}
          <button onClick={addOrder} className="mt-3 inline-flex items-center gap-1 text-sm text-accent hover:text-accent-strong"><Plus size={14} /> Add manual order</button>
        </div>

        <div className="flex items-center justify-between gap-3 px-5 py-3 border-t">
          <span className="text-xs text-red-600">{err || ''}</span>
          <div className="flex items-center gap-2">
            <button onClick={requestClose} className="text-sm text-fg-faint hover:text-fg-2 px-3 py-1.5">Cancel</button>
            <button onClick={save} disabled={saving || orders === null} className="text-sm rounded-lg bg-accent hover:bg-accent-strong text-accent-fg px-4 py-1.5 disabled:opacity-50">{saving ? 'Saving...' : 'Save'}</button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
}
