// SPDX-License-Identifier: AGPL-3.0-or-later
// components/RecordDeleteHost.jsx
// T775: performs the "Delete record" action button (kind 'delete'), decoupled
// from the trigger -- exact mirror of RecordFormHost for the create side.
//
// Why a host and not a delete inside router_actions: the row-delete endpoint
// already carries the permission gate, the audit entry and the SSE fan-out that
// every other delete in the app goes through. Deleting server-side from the
// action runner would be a SECOND write path with none of that, and invisible to
// the session undo stack. So the server only resolves the target (role gate +
// tableId read from the record layout) and this host does the ordinary delete.
//
// Listens for `edablo:delete-record` (detail: {tableId, rowId, label?}). Fires
// `edablo:record-deleted` IMMEDIATELY -- optimistically, before the write -- which
// RecordHostStack uses to close the overlay of the record on its way out and
// useTableData uses to drop the row from every list showing it. If the write
// then fails, `edablo:record-delete-failed` puts the row back.
//
// eslint.config.js allowlists this file for the restricted write import BECAUSE
// of the undoStore.recordAction below (T136 S6) -- the two belong together.
import { useEffect, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import { deleteBrRow } from '../api/baserow';
import { apiPost } from '../api/client';
import { showToast } from '../utils/toast';
import { undoStore } from '../state/undoStore';

export default function RecordDeleteHost() {
  const { t } = useTranslation('table');
  // One delete per (table,row) in flight: the confirm dialog can be double-fired
  // (Enter + click) and a second DELETE on an already-trashed row 404s.
  const inFlight = useRef(new Set());

  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      const tableId = d.tableId;
      const rowId   = d.rowId;
      if (!tableId || !rowId) return;
      const key = `${tableId}:${rowId}`;
      if (inFlight.current.has(key)) return;
      inFlight.current.add(key);

      // T775b: announce the delete BEFORE running it. The DELETE round-trip is
      // not fast -- link/formula cascades push it into seconds -- and awaiting it
      // left the record overlay open and the row visible in its source list the
      // whole time, which reads as a frozen UI after a confirmed action. Every
      // other delete in the app is optimistic (useRowOps.execDelete removes the
      // row, then writes); this makes the action button behave the same way.
      // Listeners: RecordHostStack closes the overlay, useTableData drops the row
      // from every list showing it -- and puts it back on the failure event.
      window.dispatchEvent(new CustomEvent('edablo:record-deleted', { detail: { tableId, rowId } }));

      // T1269: forward the origin the action button put on the event. Absent,
      // the DELETE arrived anonymous and `_require_widget_op` returned early --
      // measured on sandbox: the same role, row and widget got 403 with the
      // context and 200 without it.
      const doDelete = () => deleteBrRow(tableId, rowId, d.pageId ?? null, d.widgetId ?? null, d.recordTableId ?? null);   // T1958: host table of a record-card button
      doDelete()
        .then(() => {
          // Same inverse pair as useRowOps.execDelete: undo restores from the
          // Baserow trash, redo deletes again. Lists re-render off SSE.
          undoStore.recordAction({
            label: 'Delete record',
            undo: () => apiPost('/api/trash/restore', { table_id: tableId, row_id: rowId }),
            redo: () => doDelete(),
          });
        })
        .catch(() => {
          // Roll the optimistic removal back and say so. No success toast on the
          // happy path: the row disappearing IS the feedback, exactly as in the
          // grid delete.
          window.dispatchEvent(new CustomEvent('edablo:record-delete-failed', { detail: { tableId, rowId } }));
          showToast(t('toast.rowDeleteFailed'));
        })
        .finally(() => { inFlight.current.delete(key); });
    };
    window.addEventListener('edablo:delete-record', h);
    return () => window.removeEventListener('edablo:delete-record', h);
  }, [t]);

  return null;
}
