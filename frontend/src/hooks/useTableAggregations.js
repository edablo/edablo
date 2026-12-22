// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useEffect, useRef, useCallback } from 'react';
import { readJSON, writeJSON } from '../utils/storage';
import { apiPost } from '../api/client';

const LS_KEY = (tableId) => `edablo_aggr_${tableId}`;
const EMPTY = Object.freeze({});   // stable "no choices" (KL-698: a literal mints a new value per render)

/**
 * useTableAggregations - footer aggregations (Baserow "Summarize").
 * Keyed by fieldId (rename-safe). Calls POST /api/baserow/tables/{tableId}/aggregate
 * with the SAME scope as the grid, so footer numbers match what is on screen.
 * Persists per-column choice in localStorage edablo_aggr_{tableId}.
 * MUST be called AFTER useTableData (effectiveFilters resolved).
 *
 * "Same scope" is TWO things, and until T1187 this hook only honoured the first:
 *   - effectiveFilters -- the filter tree (developer + tabs + quick + search);
 *   - scopeRowIds      -- an explicit list of row ids the grid is restricted to.
 * A chart/stat drill ships the clicked segment as row ids, not as a filter, and a
 * linked-records widget ships the host record's links the same way. Sending only
 * the filters made the footer answer for the whole filtered table while the grid
 * showed a handful of rows (Sum over 244 rows under a list of 9). Semantics match
 * useTableData: a list RESTRICTS, an empty list restricts to nothing, and absent
 * (null) means no restriction at all.
 */
// T1856: how long the inputs must hold still before /aggregate is called. The SAME
// quiet window useTableData waits before loading (its T108 coalesce, 60 ms), and for
// the same reason: a table switch is several renders, not one. In the first of them
// `tableId` is already the new table while `effectiveFilters` -- and this hook's own
// column choices, which reload from localStorage in an effect -- still belong to the
// old one. Firing on that render sent table 861 a WHERE on field_8661 of BOM 860 and
// the server answered 500 (UndefinedColumn). The grid never did, because it waits.
const SETTLE_MS = 60;

export function useTableAggregations({ tableId, effectiveFilters = '', enabled = false, pageId = null, widgetId = null, scopeRowIds = null }) {
  // T1856: the choices carry the table they were LOADED FOR. Between a switch and the
  // load effect below, the map in state is the previous table's -- field ids of
  // another table -- and must not be sent anywhere.
  const [aggSel, setAggSel] = useState({ tid: null, map: {} });
  const aggSelections = aggSel.tid === tableId ? aggSel.map : EMPTY;
  const [aggResults,    setAggResults]    = useState({});   // { [fieldId]: {type,value,...} }
  const [rowCount,      setRowCount]      = useState(null);
  const [aggLoading,    setAggLoading]    = useState(false);
  // T2162: a failed /aggregate used to reach only the console, so an empty footer
  // read as "nothing chosen". The footer now names the failure and offers a retry.
  const [aggError,      setAggError]      = useState(false);
  const debounceRef = useRef(null);
  const settleRef = useRef(null);
  const genRef = useRef(0);   // T1856: a response for a table we have left is dropped

  // Load persisted selections when the table changes
  useEffect(() => {
    if (!tableId) { setAggSel({ tid: null, map: {} }); return; }
    try {
      setAggSel({ tid: tableId, map: readJSON(LS_KEY(tableId), {}) });
    } catch { setAggSel({ tid: tableId, map: {} }); }
  }, [tableId]);

  // Update a single column's aggregation choice ('none' clears it)
  const setAggSelection = useCallback((fieldId, aggType) => {
    setAggSel(prev => {
      const key = String(fieldId);
      const next = { ...(prev.tid === tableId ? prev.map : {}) };
      if (!aggType || aggType === 'none') delete next[key];
      else next[key] = aggType;
      if (tableId) {
        writeJSON(LS_KEY(tableId), next);
      }
      return { tid: tableId, map: next };
    });
  }, [tableId]);

  // T1187: the scope is a dep by CONTENT, not by identity -- the hosting panel
  // rebuilds the array on render, so an identity dep would refetch every render.
  // It also has to stay a dep at all: since T1172 the drill panel flips
  // scopeRowIds between the whole bar and the clicked segment while it is open,
  // without remounting, so a scope captured once at mount would go stale on the
  // first toggle -- the same lie as before, only harder to spot.
  const _scoped  = Array.isArray(scopeRowIds);
  const scopeKey = _scoped ? scopeRowIds.join(',') : '';

  // Build request + fetch
  const fetchAgg = useCallback(async () => {
    if (!enabled || !tableId) { setAggResults({}); setRowCount(null); return; }
    // T1856: choices not yet loaded for THIS table -> nothing of ours to ask about.
    // The load effect flips aggSel.tid and the next settle window fetches.
    if (aggSel.tid !== tableId) return;
    const gen = ++genRef.current;
    const aggregations = Object.entries(aggSelections)
      .filter(([, t]) => t && t !== 'none')
      .map(([fieldId, aggType]) => ({ fieldId, aggType }));  // fieldId = column id e.g. 'field_8302' (backend strips prefix + echoes key)
    setAggLoading(true);
    try {
      const res = await apiPost(`/api/baserow/tables/${tableId}/aggregate`, {
        filters: effectiveFilters || '',
        aggregations,
        includeRowCount: true,
        pageId,
        widgetId,
        // Omitted entirely when this grid is not row-scoped: the backend reads
        // absent as "no restriction" and an empty list as "no rows", so the two
        // must not collapse into one another on the way out.
        ...(_scoped ? { scopeRowIds } : {}),
      });
      if (gen !== genRef.current) return;   // superseded (table switch / newer filter)
      setRowCount(res?.rowCount ?? null);
      setAggResults(res?.results ?? {});
      setAggError(false);
    } catch (e) {
      if (gen === genRef.current) { console.error('[useTableAggregations]', e); setAggError(true); }
    } finally {
      if (gen === genRef.current) setAggLoading(false);
    }
  }, [enabled, tableId, effectiveFilters, aggSel, pageId, widgetId, _scoped, scopeKey]); // eslint-disable-line

  // Keep a ref to the latest fetchAgg so deferred/SSE-triggered refetches never
  // run a stale closure. Cold-start bug: an SSE event could fire refetchAgg
  // BEFORE selections finished loading from localStorage; the debounced call
  // then fetched with empty selections and clobbered the freshly-loaded results
  // (footer looked empty until any manual change re-triggered the main effect).
  const fetchAggRef = useRef(fetchAgg);
  fetchAggRef.current = fetchAgg;   // T1856: assigned in render, so the settle timer below never reads a stale one

  // Fetch when enabled / filter / selections change -- after SETTLE_MS of quiet, and
  // through the ref, so the call that finally goes out reads the inputs as they are
  // THEN, not as they were on the render that armed the timer (T1856).
  useEffect(() => {
    clearTimeout(settleRef.current);
    settleRef.current = setTimeout(() => fetchAggRef.current(), SETTLE_MS);
    return () => clearTimeout(settleRef.current);
  }, [fetchAgg]);


  // Debounced refetch for SSE row updates (always uses the latest fetchAgg)
  const refetchAgg = useCallback(() => {
    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => fetchAggRef.current(), 500);
  }, []);
  useEffect(() => () => clearTimeout(debounceRef.current), []);

  return { aggSelections, setAggSelection, aggResults, aggLoading, aggError, rowCount, refetchAgg };
}
