// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/DeleteFieldsModal.jsx — T1091 S6: delete SEVERAL fields in
// one confirmed pass, from the header multi-selection.
//
// The single-field path (FieldEditorModal's danger zone) stays exactly as it
// was; this is the group version and it keeps the same promises: the fields go
// to the Baserow trash, each one registers its own undo step, and the impact of
// every field is shown BEFORE the confirm rather than discovered mid-run.
//
// Deletes run sequentially, not Promise.all: a field that other fields depend on
// changes what the next delete means, and a partial failure has to name exactly
// which fields survived. The run never stops on the first error - it collects
// per-field outcomes and reports them.
import { useState } from 'react';
import { AlertTriangle, X } from 'lucide-react';
import portal from '../../utils/portal';
import { apiDelete } from '../../api/client';
import { registerFieldDeleteUndo } from '../../state/schemaUndo';
import DeleteImpactSummary from '../DeleteImpactSummary';

export default function DeleteFieldsModal({ tableId, fields, onClose, onDone }) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(null);   // [{label, message}] after a partial run

  if (!fields?.length) return null;

  const run = async () => {
    setBusy(true);
    const bad = [];
    let okCount = 0;
    for (const f of fields) {
      try {
        await apiDelete(`/api/raw/tables/${tableId}/fields/${f.id}`);
        // Registered per field, so Ctrl+Z walks the deletions back one at a
        // time in reverse order - same stack the single-field delete uses.
        registerFieldDeleteUndo(tableId, f.id, f.label);
        okCount += 1;
      } catch (e) {
        // FastAPI's 422 detail is an ARRAY of validation objects, and the client's
        // generic unwrapper turns that into the literal string "[object Object]".
        // Falling back to the status code keeps a useless message from being the
        // only thing the user gets.
        const raw = typeof e?.message === 'string' ? e.message : '';
        const msg = (!raw || raw === '[object Object]')
          ? (e?.status ? `HTTP ${e.status}` : 'Delete failed')
          : raw;
        bad.push({ label: f.label, message: msg });
      }
    }
    setBusy(false);
    if (okCount) window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId } }));
    if (bad.length) {
      // Partial failure: keep the dialog open and name the survivors. Closing
      // here would leave the user guessing which fields are still in the table.
      setFailed(bad);
      return;
    }
    window.dispatchEvent(new CustomEvent('edablo:toast', {
      detail: { message: `Deleted ${okCount} field${okCount !== 1 ? 's' : ''}`, type: 'info' },
    }));
    onDone?.();
    onClose?.();
  };

  return portal(
    <div style={{ position:'fixed', inset:0, zIndex:10200, background:'rgb(0 0 0 / 0.35)',
                  display:'flex', alignItems:'center', justifyContent:'center', padding:16 }}
      onMouseDown={e => { if (e.target === e.currentTarget && !busy) onClose?.(); }}>
      <div className="bg-popover border border-line rounded-xl shadow-modal"
        style={{ width:420, maxWidth:'100%', maxHeight:'80vh', display:'flex', flexDirection:'column' }}>
        <div style={{ display:'flex', alignItems:'center', gap:8, padding:'12px 14px', borderBottom:'1px solid var(--line)' }}>
          <AlertTriangle size={14} style={{ color:'#dc2626', flexShrink:0 }} />
          <span className="text-xs" style={{ fontWeight:600, color:'var(--fg)' }}>
            Delete {fields.length} field{fields.length !== 1 ? 's' : ''}?
          </span>
          <button type="button" onClick={() => !busy && onClose?.()}
            style={{ marginLeft:'auto', background:'none', border:'none', cursor: busy ? 'not-allowed' : 'pointer', padding:2, lineHeight:0, color:'var(--fg-faint)' }}>
            <X size={14} />
          </button>
        </div>

        <div style={{ overflowY:'auto', padding:'12px 14px', display:'flex', flexDirection:'column', gap:10 }}>
          {!failed && (
            <span className="text-xs" style={{ color:'var(--fg-2)' }}>
              These fields and their data leave the panel for every view of this table.
              You can bring them back one at a time with <b>Ctrl+Z</b>, or from{' '}
              <b>Recently deleted</b> while they are still in the trash.
            </span>
          )}
          {failed ? (
            <div style={{ display:'flex', flexDirection:'column', gap:6 }}>
              <span className="text-xs" style={{ color:'#dc2626', fontWeight:600 }}>
                {failed.length} field{failed.length !== 1 ? 's' : ''} could not be deleted and{' '}
                {failed.length !== 1 ? 'are' : 'is'} still in the table:
              </span>
              {failed.map(f => (
                <div key={f.label} className="text-xs" style={{ color:'var(--fg-2)' }}>
                  <b>{f.label}</b> — {f.message}
                </div>
              ))}
            </div>
          ) : fields.map(f => (
            <div key={f.id} style={{ borderTop:'1px solid var(--surface-2)', paddingTop:8 }}>
              <div className="text-xs" style={{ color:'var(--fg)', fontWeight:600, marginBottom:4 }}>{f.label}</div>
              <DeleteImpactSummary tableId={tableId} fieldId={f.id} detailed />
            </div>
          ))}
        </div>

        <div style={{ display:'flex', gap:8, justifyContent:'flex-end', padding:'10px 14px', borderTop:'1px solid var(--line)' }}>
          <button type="button" onClick={() => onClose?.()} disabled={busy}
            className="text-xs" style={{ padding:'6px 12px', borderRadius:'calc(8px * var(--radius-factor, 1))', background:'var(--canvas)', border:'1px solid var(--line)', cursor: busy ? 'not-allowed' : 'pointer', color:'var(--fg-2)' }}>
            {failed ? 'Close' : 'Cancel'}
          </button>
          {!failed && (
            <button type="button" onClick={run} disabled={busy}
              className="text-xs" style={{ padding:'6px 12px', borderRadius:'calc(8px * var(--radius-factor, 1))', border:'none', fontWeight:600, color:'white',
                       background:'#dc2626', cursor: busy ? 'not-allowed' : 'pointer', opacity: busy ? 0.5 : 1 }}>
              {busy ? 'Deleting…' : `Delete ${fields.length} field${fields.length !== 1 ? 's' : ''}`}
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
}
