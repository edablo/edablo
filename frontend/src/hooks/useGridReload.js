// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useGridReload.js -- T2028.
//
// "Re-read the rows this grid shows NOW", plus the native row move that needs it.
//
// The manual-order paths used to call `loadBrData()` with no arguments. That set
// brSourceId to undefined and threw on the missing column config inside loadBrData's
// own catch: the grid kept the OLD order on screen, and because every write path
// checks brSourceId, cell edits typed afterwards were dropped until a page reload.
// One function with nothing to pass, so there is nothing to forget.
//
// Everything is read through refs: an undo step holds on to this function long after
// the render it came from, when the grid may show another table, scope or column set.
import { useRef, useEffect, useCallback } from 'react';
import { moveBrRow } from '../api/baserow';

export function useGridReload({ tableId, widgetColConfigRef, loadBrData, pendingPatchRef, pageId, widgetId }) {
  const now = useRef(null);
  useEffect(() => { now.current = { tableId, loadBrData }; });
  useEffect(() => () => { now.current = null; }, []);   // a dead grid must not start a load (T108)

  const reloadBrData = useCallback(async () => {
    if (!now.current?.tableId) return;
    const cfg = widgetColConfigRef.current ?? {};
    await now.current.loadBrData(cfg.sourceTableId || now.current.tableId, cfg);
  }, [widgetColConfigRef]);

  // T195 kind=native: reorder a row in Baserow's own global row order. There is
  // no carrier field -- the backend proxies Baserow's row `move` endpoint and
  // Baserow recomputes `order`, which every read here already sorts by. beforeId
  // = the row it should land in FRONT of (null = to the end). Refetches after,
  // and counts as an in-flight write so SSE does not fight the reload.
  const moveRowNative = (tid, rowId, beforeId = null) => {
    pendingPatchRef.current++;
    return moveBrRow(tid, rowId, beforeId, pageId, widgetId)
      .then(reloadBrData, reloadBrData)
      .finally(() => { pendingPatchRef.current = Math.max(0, pendingPatchRef.current - 1); });
  };

  return { reloadBrData, moveRowNative };
}
