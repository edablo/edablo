// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/DependenciesLink.jsx — T1088 S2: a read-only way into
// the full dependency view from inside the field editor.
//
// Before this, the editor's ONLY dependency view was DeleteImpactSummary,
// which mounts after "Delete field…" is clicked — a destructive path for a
// read-only question. FieldDependenciesModal itself was reachable only from
// the grid column context menu (TableGrid onShowDependencies) and from
// TableDependenciesModal.
//
// Self-gating instead of a client-side role check: the dependencies endpoint
// is raw-browse gated server-side (_require_raw_browse), and this editor also
// opens from the record layout designer and widget config, where the user may
// be a designer WITHOUT raw browse. Any failure — 403 included — renders
// nothing, the same fail shape DeleteImpactSummary uses. One consequence worth
// stating: the summary numbers cost one GET per editor open, which is why it
// only runs in edit mode (a field being created depends on nothing).
//
// The modal stacks ON TOP of the editor; TableDependenciesModal already does
// exactly this. Esc closes the top layer only, because FieldDependenciesModal
// owns its own useEscapeKey and stops there.

import { useState, useEffect } from 'react';
import { Workflow } from 'lucide-react';
import { apiGet } from '../../api/client';
import FieldDependenciesModal from '../FieldDependenciesModal';

export default function DependenciesLink({ tableId, fieldId }) {
  const [sum,  setSum]  = useState(null);    // null = loading, false = unavailable
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (fieldId == null || tableId == null) { setSum(false); return; }
    let alive = true;
    setSum(null);
    const fid = String(fieldId).replace(/^field_/, '');
    apiGet(`/api/raw/tables/${tableId}/fields/${fid}/dependencies`)
      .then(d => {
        if (!alive) return;
        // Same union the delete confirm counts (T1088 S1): direct dependants
        // plus the cross-table closure, deduped — one number, one meaning.
        const ids = new Set();
        for (const r of (d?.data?.used_by || [])) if (r.field_id != null) ids.add(r.field_id);
        for (const r of (d?.deep || []))          if (r.field_id != null) ids.add(r.field_id);
        setSum({ fields: ids.size, places: (d?.config || []).length });
      })
      .catch(() => { if (alive) setSum(false); });
    return () => { alive = false; };
  }, [tableId, fieldId]);

  if (sum === false) return null;

  const parts = [];
  if (sum) {
    if (sum.fields) parts.push(`${sum.fields} field${sum.fields === 1 ? '' : 's'}`);
    if (sum.places) parts.push(`${sum.places} place${sum.places === 1 ? '' : 's'} in the panel`);
  }

  return (
    <div style={{ borderTop: '1px solid var(--surface-2)', paddingTop: 12,
                  display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
      <button type="button" onClick={() => setOpen(true)} className="text-xs"
        style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--accent)',
                 fontWeight: 600, padding: 0, display: 'flex', alignItems: 'center', gap: 6 }}>
        <Workflow size={14} /> Show dependencies
      </button>
      <span className="text-2xs" style={{ color: 'var(--fg-faint)' }}>
        {sum === null
          ? 'checking…'
          : (parts.length ? `used by ${parts.join(' · ')}` : 'nothing references this field')}
      </span>
      {open && (
        <FieldDependenciesModal tableId={tableId} fieldId={fieldId}
                                onClose={() => setOpen(false)} />
      )}
    </div>
  );
}
