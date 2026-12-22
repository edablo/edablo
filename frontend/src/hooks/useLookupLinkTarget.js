// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useLookupLinkTarget.js -- T1266 (lifted out of LinkedViewWidget, T134).
//
// A lookup-of-link field does not name its target table in the schema: the host
// record links to an intermediate table, and the field looks a link up THROUGH
// it. Only the server can walk that two-hop relation, and only for one host row
// at a time -- so the target table and its row ids arrive asynchronously, unlike
// every other embed, which reads link_row_table_id straight off the field.
//
// Lives on its own because it is a FETCH, and because the widget it came from had
// drifted past the size gate. Nothing about it is widget-specific: give it the
// host row and the field, get back {tableId, rowIds, loading, err}.
//
// READ-ONLY by nature: you cannot link or unlink through a lookup, which is why
// the caller suppresses every mutation affordance when it is in play.
import { useEffect, useState } from 'react';
import { apiGet } from '../api/client';

const IDLE = { tableId: null, rowIds: [], loading: false, err: null };

export default function useLookupLinkTarget({ enabled, tableId, rowId, fieldId, recordWidgetId }) {
  const [ll, setLl] = useState(IDLE);
  useEffect(() => {
    if (!enabled || !fieldId || tableId == null || rowId == null) { setLl(IDLE); return; }
    let cancelled = false;
    setLl((s) => ({ ...s, loading: true, err: null }));
    // T1141 S7: name the asking widget so the record layout's Access chips are
    // enforced server-side, not just by the browser hiding the section. Ids only
    // -- the allowlist is read from the stored layout. No layoutId is in scope
    // here, which is the SAFE direction: with none named, every layout carrying
    // this widget id is consulted and any denial denies (T937).
    apiGet(`/api/raw/tables/${tableId}/rows/${rowId}/lookup-link/${fieldId}/target-rows`
      + (recordWidgetId ? `?recordWidgetId=${encodeURIComponent(recordWidgetId)}` : ''))
      .then((r) => {
        if (cancelled) return;
        setLl({
          tableId: r?.target_table_id ?? null,
          rowIds: Array.isArray(r?.row_ids) ? r.row_ids : [],
          loading: false,
          err: r?.kind == null ? (r?.reason || 'Not a lookup of a linked-record field') : null,
        });
      })
      .catch(() => { if (!cancelled) setLl({ tableId: null, rowIds: [], loading: false, err: 'Could not load related records' }); });
    return () => { cancelled = true; };
  }, [enabled, fieldId, tableId, rowId, recordWidgetId]);
  return ll;
}
