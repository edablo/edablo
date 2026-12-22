// SPDX-License-Identifier: AGPL-3.0-or-later
// components/SelectOptionsManager.jsx
// T101-S2: in-context "manage options" for single/multiple-select pickers
// (record-detail / form). Opens a small modal modelled on the field editor's
// OPTIONS section -- drag to REORDER, recolour, rename, and ADD new options with
// a colour -- but with NO delete (deletion stays owner-only via the field editor
// / Raw Data, and is refused server-side too). Persists via PATCH
// /api/fields/{id}/options (role-gated like add; existing option ids may not be
// dropped). The "+" trigger and the modal are separate components on purpose:
// the trigger lives inside the picker dropdown (which can close), while the modal
// is mounted at the picker-CONTROL level so it survives the dropdown closing.
import { useState, useRef, useEffect } from 'react';
import portal from '../utils/portal';
import { Plus, GripVertical, X, Loader2 } from 'lucide-react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../hooks/useDndSensors';
import { SortableContext, useSortable, verticalListSortingStrategy, arrayMove } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import useEscapeKey from '../hooks/useEscapeKey';
import SmartPortal from './SmartPortal';
import { apiGet, apiPatch, schemaMutationHeaders } from '../api/client';
import { registerSchemaUndo } from '../state/schemaUndo';
import { showToast } from '../utils/toast';
import { BR_HEX_TG, brHex } from './table/columnHelpers';
import { ACCENT } from '../constants';

// Baserow's standard option palette, in the same order as FieldEditorModal.
const OPTION_COLORS = [
  'blue', 'darker-blue', 'cyan', 'darker-cyan', 'green', 'darker-green',
  'yellow', 'darker-yellow', 'orange', 'darker-orange', 'red', 'darker-red',
  'brown', 'darker-brown', 'purple', 'darker-purple', 'pink', 'darker-pink',
  'gray', 'darker-gray',
];
// The /options route declares field_id: int; panel schema carries "field_8833".
const toApiId = (fid) => String(fid ?? '').replace(/^field_/, '');
let _seq = 0;
const newKey = () => 'newopt_' + (++_seq);

// "+" trigger -- rendered in the picker dropdown header (top-right).
export function ManageOptionsButton({ onClick }) {
  return (
    <button type="button" title="Manage options" aria-label="Manage options"
      onMouseDown={e => e.stopPropagation()}
      onClick={e => { e.stopPropagation(); onClick?.(); }}
      style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 22, height: 22,
               borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', cursor: 'pointer', color: 'var(--accent-strong, #f47c20)', background: 'transparent' }}>
      <Plus size={14} strokeWidth={2.4} />
    </button>
  );
}

// Option colour swatch with a popover palette (mirrors FieldEditorModal.ColorDot).
function ColorDot({ color, onChange }) {
  const [open, setOpen] = useState(false);
  const btnRef = useRef(null);
  useEscapeKey(() => setOpen(false), open);
  return (
    <>
      <button ref={btnRef} type="button" title="Option colour" onClick={() => setOpen(o => !o)}
        style={{ width: 18, height: 18, borderRadius: '50%', background: BR_HEX_TG[color] || '#dae4fd',
                 border: '1px solid var(--line)', cursor: 'pointer', padding: 0, flexShrink: 0 }} />
      {open && (
        <SmartPortal anchor={btnRef} placement="bottom-start" onClose={() => setOpen(false)} zIndex={10020}>
          <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 'calc(8px * var(--radius-factor, 1))',
                        boxShadow: 'var(--shadow-menu)', padding: 8,
                        display: 'grid', gridTemplateColumns: 'repeat(10, 18px)', gap: 5 }}>
            {OPTION_COLORS.map(c => (
              <button key={c} type="button" title={c} onClick={() => { onChange(c); setOpen(false); }}
                style={{ width: 18, height: 18, borderRadius: '50%', background: BR_HEX_TG[c] || '#eee', // edablo-lint-allow-literal (Baserow chip colour fallback)
                         cursor: 'pointer', padding: 0,
                         border: c === color ? '2px solid ' + ACCENT : '1px solid var(--line)' }} />
            ))}
          </div>
        </SmartPortal>
      )}
    </>
  );
}

// Sortable option row (mirrors FieldEditorModal.OptionRow, minus the trash button).
function OptionRow({ opt, onChange }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id: opt._key });
  return (
    <div ref={setNodeRef}
      style={{ transform: CSS.Transform.toString(transform), transition, opacity: isDragging ? 0.6 : 1,
               display: 'flex', alignItems: 'center', gap: 6 }}>
      <span {...attributes} {...listeners} style={{ cursor: 'grab', color: 'var(--fg-faint)', lineHeight: 0, flexShrink: 0, touchAction: 'none' }}>
        <GripVertical size={14} />
      </span>
      <ColorDot color={opt.color} onChange={c => onChange({ ...opt, color: c })} />
      <input value={opt.value} onChange={e => onChange({ ...opt, value: e.target.value })} placeholder="Option name"
        className="flex-1 text-xs border border-line rounded-lg px-2 py-1.5 bg-surface text-fg outline-none focus:border-accent" />
    </div>
  );
}

// Controlled modal. Loads authoritative options (Baserow colour NAMES) on open,
// works entirely in names like the field editor, and on save reports the updated
// list back with hex colours (brHex) so the picker can refresh without a reload.
export function SelectOptionsModal({ open, onClose, fieldId, fieldLabel = 'options', onSaved }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const sensors = useDndSensors();
  useEscapeKey(() => { if (!saving) onClose?.(); }, open);

  useEffect(() => {
    if (!open) return undefined;
    const apiId = toApiId(fieldId);
    if (!apiId) { onClose?.(); return undefined; }
    let alive = true;
    setLoading(true);
    apiGet(`/api/fields/${apiId}/options`)
      .then(r => { if (alive) setRows((r?.options || []).map(o => ({ _key: 'opt_id_' + o.id, id: o.id, value: o.value ?? '', color: o.color || 'blue' }))); })
      .catch(e => { if (alive) { showToast(e?.message || 'Could not load options'); onClose?.(); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [open, fieldId]);

  const onDragEnd = (e) => {
    const { active, over } = e;
    if (!over || active.id === over.id) return;
    setRows(prev => {
      const from = prev.findIndex(p => p._key === active.id);
      const to = prev.findIndex(p => p._key === over.id);
      if (from < 0 || to < 0) return prev;
      return arrayMove(prev, from, to);
    });
  };

  const save = async () => {
    const apiId = toApiId(fieldId);
    const clean = rows.filter(r => String(r.value || '').trim());
    if (!clean.length) { showToast('At least one option is required'); return; }
    setSaving(true);
    try {
      const r = await apiPatch(`/api/fields/${apiId}/options`, {
        options: clean.map(o => ({ id: o.id, value: String(o.value).trim(), color: o.color })),
      }, { noOfflineReport: true, headers: schemaMutationHeaders() });
      // T136 S5 tail: one tagged update_field per save -> one native undo step
      // (table_id rides the response; the field id alone cannot scope the proxy).
      registerSchemaUndo(r?.table_id, `Edit options "${fieldLabel}"`);
      onSaved?.((r?.options || []).map(o => ({ title: o.value, color: brHex(o.color) ?? null, id: o.id })));
      onClose?.();
    } catch (e) {
      showToast(e?.message || 'Could not save options');
    } finally {
      setSaving(false);
    }
  };

  if (!open) return null;
  return portal(
    <div data-portal="" data-dropdown-keep="" onMouseDown={e => e.stopPropagation()}
      onClick={e => { if (e.target === e.currentTarget && !saving) onClose?.(); }}
      style={{ position: 'fixed', inset: 0, zIndex: 10010, display: 'flex', alignItems: 'center', justifyContent: 'center', background: 'var(--backdrop)', padding: 16 }}>
      <div onMouseDown={e => e.stopPropagation()} onClick={e => e.stopPropagation()}
        style={{ width: 'min(420px, var(--overlay-max-w))', maxHeight: '86vh', display: 'flex', flexDirection: 'column', background: 'var(--canvas, #fff)', borderRadius: 'calc(16px * var(--radius-factor, 1))', boxShadow: 'var(--shadow-modal)', overflow: 'hidden' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '12px 16px', borderBottom: '1px solid var(--surface-2)' }}>
          <div className="text-sm" style={{ fontWeight: 600, color: 'var(--fg)' }}>
            Manage options <span style={{ color: 'var(--fg-faint)', fontWeight: 400 }}>&middot; {fieldLabel}</span>
          </div>
          <button type="button" onClick={() => !saving && onClose?.()} title="Close"
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--fg-faint)', lineHeight: 0, padding: 2 }}>
            <X size={18} />
          </button>
        </div>
        <div style={{ padding: 14, overflow: 'auto', display: 'flex', flexDirection: 'column', gap: 7 }}>
          {loading ? (
            <div className="text-xs" style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--fg-faint)', padding: '8px 0' }}>
              <Loader2 size={14} className="animate-spin" /> Loading&hellip;
            </div>
          ) : (
            <>
              <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={onDragEnd}>
                <SortableContext items={rows.map(r => r._key)} strategy={verticalListSortingStrategy}>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                    {rows.map(r => (
                      <OptionRow key={r._key} opt={r}
                        onChange={next => setRows(prev => prev.map(p => p._key === r._key ? next : p))} />
                    ))}
                  </div>
                </SortableContext>
              </DndContext>
              <button type="button"
                onClick={() => setRows(prev => [...prev, { _key: newKey(), value: '', color: OPTION_COLORS[(prev.length * 2) % OPTION_COLORS.length] }])}
                className="text-xs" style={{ display: 'inline-flex', alignItems: 'center', gap: 5, alignSelf: 'flex-start', marginTop: 2, fontWeight: 500, color: 'var(--accent-strong, #f47c20)', background: 'none', border: 'none', cursor: 'pointer', padding: '2px 0' }}>
                <Plus size={14} /> Add option
              </button>
            </>
          )}
        </div>
        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, padding: '10px 16px', borderTop: '1px solid var(--surface-2)' }}>
          <button type="button" onClick={() => !saving && onClose?.()}
            className="text-sm" style={{ padding: '6px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: '1px solid var(--surface-2)', background: 'transparent', color: 'var(--fg-2)', cursor: 'pointer' }}>
            Cancel
          </button>
          <button type="button" onClick={save} disabled={saving || loading}
            className="text-sm" style={{ fontWeight: 600, padding: '6px 14px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', background: ACCENT, color: 'var(--accent-fg)', cursor: (saving || loading) ? 'wait' : 'pointer', opacity: (saving || loading) ? 0.7 : 1 }}>
            {saving ? 'Saving\u2026' : 'Save'}
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
