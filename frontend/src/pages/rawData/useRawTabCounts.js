// SPDX-License-Identifier: AGPL-3.0-or-later
// pages/rawData/useRawTabCounts.js
// The numbers on the Records / Layouts / Forms tabs of Databases.
//
// T2633: the record count was read only when the table changed, so it stayed old after
// a delete, a restore, an add or a duplicate. It now follows the same data events as
// "Recently deleted records": a change made here, by a colleague, a token or an
// automation reaches it. usePageSSE already collapses bursts, so no timer of its own.
import { useEffect, useRef, useState } from 'react';
import { apiPost } from '../../api/client';
import { getRecordLayouts, getRecordForms } from '../../api/builder';
import { usePageSSE } from '../../hooks/usePageSSE';

export function useRawTabCounts(tableId) {
  const [records, setRecords] = useState(null);   // { tableId, n }
  const [panels,  setPanels]  = useState(null);   // { tableId, layouts, forms }
  const { lastEvent } = usePageSSE('__raw', tableId ? [tableId] : []);
  const newest = useRef(0);   // an older answer must not paint over a newer one

  useEffect(() => {
    if (!tableId) return;
    const mine = ++newest.current;
    // noOfflineReport: a background count must never raise the reconnecting overlay
    apiPost(`/api/baserow/tables/${tableId}/aggregate`,
      { filters: '', aggregations: [], includeRowCount: true, pageId: '__raw' }, { noOfflineReport: true })
      .then(r => { if (mine === newest.current) setRecords({ tableId, n: r?.rowCount ?? null }); })
      .catch(() => {});   // the next event reads again
  }, [tableId, lastEvent]);

  // Layouts and forms: read again when the panel saves one.
  useEffect(() => {
    if (!tableId) return;
    let alive = true;
    const read = () => Promise.all([getRecordLayouts(tableId), getRecordForms(tableId)])
      .then(([lay, frm]) => {
        if (alive) setPanels({
          tableId,
          layouts: Array.isArray(lay?.layouts) ? lay.layouts.length : null,
          forms:   Array.isArray(frm?.forms)   ? frm.forms.length   : null,
        });
      })
      .catch(() => {});
    read();
    const onSaved = (e) => { if (e.detail?.tableId === tableId) read(); };
    window.addEventListener('edablo:record-layouts-changed', onSaved);
    window.addEventListener('edablo:record-forms-changed',   onSaved);
    return () => {
      alive = false;
      window.removeEventListener('edablo:record-layouts-changed', onSaved);
      window.removeEventListener('edablo:record-forms-changed',   onSaved);
    };
  }, [tableId]);

  // A number read for another table is never shown.
  const mine = (v) => (v && v.tableId === tableId ? v : null);
  return {
    records: mine(records)?.n ?? null,
    layouts: mine(panels)?.layouts ?? null,
    forms:   mine(panels)?.forms ?? null,
  };
}
