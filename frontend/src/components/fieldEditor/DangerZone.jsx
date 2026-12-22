// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/DangerZone.jsx — T81-S0: the delete-field danger zone
// (D3=A: owner-only, 2-step confirm, NO undo) extracted verbatim from
// FieldEditorModal.jsx. Self-gates on isEdit && canDelete; the confirm state
// and doDelete stay in the orchestrator.
import DeleteImpactSummary from '../DeleteImpactSummary';
import { Trash2, AlertTriangle } from 'lucide-react';

// Danger zone (edit only; owner-only — D3; primary is protected by Baserow too)
export default function DangerZone({ isEdit, canDelete, fieldPrimary, tableId, fieldId,
  confirmOpen, onOpenConfirm, onCancelConfirm, deleting, onDelete }) {
  if (!(isEdit && canDelete)) return null;
  return (
    fieldPrimary ? (
      <p className="text-2xs" style={{ color: 'var(--fg-faint)', margin: 0 }}>The primary field cannot be deleted.</p>
    ) : (
      <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12 }}>
        {!confirmOpen ? (
          <button type="button" onClick={onOpenConfirm}
            className="text-xs" style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#dc2626', fontWeight: 600, padding: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
            <Trash2 size={14} /> Delete field…
          </button>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8, background: 'var(--canvas)', border: '1px solid #fecaca', borderRadius: 'calc(8px * var(--radius-factor, 1))', padding: 10 }}>
            <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
              <AlertTriangle size={14} style={{ color: '#dc2626', flexShrink: 0, marginTop: 1 }} />
              <span className="text-xs" style={{ color: 'var(--fg-2)' }}>
                {/* T1045: this used to say "cannot be undone". It can: the field goes to
                    the trash with its data and comes back via Ctrl+Z or the restore list. */}
                Deleting this field hides it and its data from the panel. You can bring it
                back with <b>Ctrl+Z</b>, or from <b>Recently deleted</b> while it is still
                in the trash.
              </span>
            </div>
            {/* EDEP: what breaks / where it's used (fail-open) */}
            <DeleteImpactSummary tableId={tableId} fieldId={fieldId} detailed />
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
              <button type="button" onClick={onCancelConfirm}
                className="text-xs" style={{ padding: '6px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', background: 'var(--canvas)', border: '1px solid var(--line)', cursor: 'pointer', color: 'var(--fg-2)' }}>
                Cancel
              </button>
              <button type="button" onClick={onDelete}
                disabled={deleting}
                className="text-xs" style={{ padding: '6px 12px', borderRadius: 'calc(8px * var(--radius-factor, 1))', border: 'none', fontWeight: 600, color: 'white',
                         background: '#dc2626',
                         cursor: deleting ? 'not-allowed' : 'pointer',
                         opacity: deleting ? 0.5 : 1 }}>
                {deleting ? 'Deleting…' : 'Delete field'}
              </button>
            </div>
          </div>
        )}
      </div>
    )
  );
}
