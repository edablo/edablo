// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/useStatValue.js — T1527: the tile's DATA layer.
//
// Everything between "what did the designer configure" and "here is the number":
// the aggregate fetch (single and multi-source), the concurrency gate, the print
// state the page PDF recomputes from, and the SSE refresh. It reads config-derived
// inputs and returns a value; it renders nothing.
//
// WHY IT IS ITS OWN FILE. StatTile sat at 408 lines against a 408 cap -- closed to
// growth -- and T1527 adds three configuration chapters (goal, comparison,
// sparkline) that all need the value this code produces. KL-594's order: find the
// seam first, in its own commit, rather than shortening comments until the feature
// fits. The seam is real: this block touches no layout, no colour rule and no
// formatting, and the render half touches no fetch.
//
// EXTRACTED VERBATIM. The only edits are the ones the move itself forces (the
// inputs arrive as an argument instead of a closure, and the results are
// returned). Behaviour is unchanged on purpose -- a refactor that also fixes
// something cannot be told apart from one that breaks something.
import { useEffect, useState, useRef, useCallback, useContext } from 'react';
import { PageIdContext } from '../../context/PageIdContext';
import { apiPost } from '../../api/client';
import { withAggregateGate } from '../../state/aggregateGate';   // T218 S1: cap concurrent aggregate fetches (multi mode)
import { batchedAggregateGet } from '../../state/aggregateBatch'; // T984 S5: single-mode tiles share one batched POST
import { registerPrintState } from '../../state/printRegistry';   // T45: publish the tile query for the page PDF
import { usePageSSE } from '../../hooks/usePageSSE';
import { toWhereString } from '../../components/FilterControl/utils';

// `pageId` is NOT an argument: it comes from context, and every use of it is in
// here -- the SSE subscription and the aggregate payload. Passing it in would
// have made the caller responsible for a value it no longer needs.
export default function useStatValue({
  tableId, field, aggregation, where, multiAgg, recordScope, widgetId, effFilters,
}) {
  const [value,     setValue]    = useState(null);
  const [fieldMeta, setFieldMeta] = useState(null);
  const [, setPartials] = useState({});
  const [loading, setLoading] = useState(false);
  const [error,   setError]   = useState(null);
  const pageId = useContext(PageIdContext);

  // T218 S1: route every aggregate fetch through the browser-wide concurrency
  // gate, with per-tile trailing coalescing: while one fetch is queued or in
  // flight, later triggers (20s poll / visibilitychange / SSE) collapse into a
  // single follow-up (latest wins) instead of piling more requests into the
  // gate queue. Prevents unbounded queue growth when the backend is slow.
  const gateBusyRef = useRef(false);
  const gatePendingRef = useRef(null);
  const runGated = useCallback(function runGated(doFetch) {
    if (gateBusyRef.current) { gatePendingRef.current = doFetch; return; }
    gateBusyRef.current = true;
    withAggregateGate(doFetch).catch(() => {}).finally(() => {
      gateBusyRef.current = false;
      const next = gatePendingRef.current;
      gatePendingRef.current = null;
      if (next) runGated(next);
    });
  }, []);




  function _srcWhere(s) {
    // Nowy styl: filters object (FilterControl format)
    if (s.filters?.conditions?.length) return toWhereString(s.filters);
    // Legacy: prosty filter obiekt
    const f = s.filter;
    if (f?.field && f?.value) return `(${f.field},${f.op ?? 'eq'},${f.value})`;
    return s.where ?? '';
  }

  // T1032 S3: ONE source-payload builder for all three multi call sites (poll,
  // printState, SSE). A source with hostLinkFieldId opts into the record scope
  // of the hosting record detail; without it (or outside a record context) the
  // source keeps aggregating globally.
  function _srcPayload(s) {
    const p = { tableId: s.tableId, field: s.field, fn: s.fn, where: _srcWhere(s), filters: s.filters || null };
    if (recordScope?.hostTable != null && recordScope?.hostRow != null && s.hostLinkFieldId) {
      p.hostTable = recordScope.hostTable; p.hostRow = recordScope.hostRow; p.linkField = s.hostLinkFieldId;
    }
    return p;
  }

  useEffect(() => {
    if (multiAgg) {
      const srcs = multiAgg.sources ?? {};
      if (!Object.keys(srcs).length) return;
      setError(null);
      function fetchMulti(isInitial) {
        if (document.visibilityState === 'hidden') return;
        if (isInitial) setLoading(true);
        const sources = {};
        for (const [k, s] of Object.entries(srcs)) {
          sources[k] = _srcPayload(s);
        }
        runGated(() => apiPost('/api/widget-aggregate/multi', { sources, formula: multiAgg.formula || 'A', pageId, widgetId })
          .then(r => { setError(null); setValue(r?.value ?? null); setPartials(r?.partials ?? {}); })
          .catch(e => { if (!e?.isDbError) setError(e.message); })
          .finally(() => { if (isInitial) setLoading(false); }));
      }
      const t = setTimeout(() => fetchMulti(true), 250 + Math.floor(Math.random() * 750));
      const poll = setInterval(() => fetchMulti(false), 20000);
      const onVisible = () => fetchMulti(false);
      document.addEventListener('visibilitychange', onVisible);
      return () => { clearTimeout(t); clearInterval(poll); document.removeEventListener('visibilitychange', onVisible); };
    }
    if (!tableId) return;
    setError(null);
    function fetchValue(isInitial = false) {
      if (document.visibilityState === 'hidden') return;
      if (isInitial) setLoading(true);
      const q = { tableId, aggregation };
      if (field) q.field = field;
      if (where) q.where = where;
      if (effFilters) q.filters = JSON.stringify(effFilters);
      if (pageId) q.pageId = pageId;
      if (widgetId) q.widgetId = widgetId;
      // T1032: record scope — the master filter is the record being viewed;
      // the backend resolves the linked ids itself (junction walk).
      if (recordScope?.hostTable != null && recordScope?.hostRow != null && recordScope?.linkField) {
        q.hostTable = recordScope.hostTable; q.hostRow = recordScope.hostRow; q.linkField = recordScope.linkField;
      }
      // T984 S5: single-mode tiles skip runGated/withAggregateGate on purpose.
      // The batcher is the stronger backpressure: all tiles landing in one
      // flush window ride ONE POST /batch, identical queries share a slot
      // (poll + SSE + visibilitychange bursts coalesce), and at most one
      // batch is in flight browser-wide.
      batchedAggregateGet(q)
        .then(r => { setError(null); setValue(r?.value ?? null); setFieldMeta(r?.fieldMeta ?? null); })
        .catch(e => { if (!e?.isDbError) setError(e.message); })
        .finally(() => { if (isInitial) setLoading(false); });
    }
    const t = setTimeout(() => fetchValue(true), 250 + Math.floor(Math.random() * 750));
    const poll = setInterval(() => fetchValue(false), 20000);
    const onVisible = () => fetchValue(false);
    document.addEventListener('visibilitychange', onVisible);
    return () => { clearTimeout(t); clearInterval(poll); document.removeEventListener('visibilitychange', onVisible); };
  }, [tableId, field, aggregation, where, multiAgg, recordScope?.hostTable, recordScope?.hostRow, recordScope?.linkField]);

  // T45: publish the tile's aggregate QUERY (never the computed value) so a page /
  // section PDF recomputes it server-side -- the same query this widget posts above,
  // including the section-filter merge (effFilters/where). Ref-held so the getter
  // always reads the CURRENT filter rather than a closure frozen at registration.
  const printStateRef = useRef(null);
  printStateRef.current = () => {
    if (multiAgg) {
      const srcs = multiAgg.sources ?? {};
      if (!Object.keys(srcs).length) return null;
      const sources = {};
      for (const [k, s] of Object.entries(srcs)) {
        sources[k] = _srcPayload(s);
      }
      return { kind: 'stat', mode: 'multi', query: { sources, formula: multiAgg.formula || 'A' } };
    }
    if (!tableId) return null;
    return {
      kind: 'stat', mode: 'single',
      query: {
        tableId, aggregation,
        field: field || '',
        where: where || '',
        filters: effFilters ? JSON.stringify(effFilters) : '',
        ...(recordScope?.hostTable != null
          ? { hostTable: recordScope.hostTable, hostRow: recordScope.hostRow, linkField: recordScope.linkField }
          : {}),
      },
    };
  };
  useEffect(() => {
    if (!widgetId) return undefined;
    return registerPrintState(widgetId, () => printStateRef.current && printStateRef.current());
  }, [widgetId]);

  const watchIds  = multiAgg
    ? [...Object.values(multiAgg.sources ?? {}).map(s => s.tableId), recordScope?.hostTable].filter(v => v != null && v !== '')
    : [tableId, recordScope?.hostTable].filter(v => v != null && v !== '');
  const { lastEvent } = usePageSSE(pageId, watchIds);
  useEffect(() => {
    if (!lastEvent) return;
    if (multiAgg) {
      if (!watchIds.some(t => String(t) === String(lastEvent.table))) return;
      const srcs = multiAgg.sources ?? {};
      const sources = {};
      for (const [k, s] of Object.entries(srcs)) {
        sources[k] = _srcPayload(s);
      }
      runGated(() => apiPost('/api/widget-aggregate/multi', { sources, formula: multiAgg.formula || 'A', pageId, widgetId })
        .then(r => { setError(null); setValue(r?.value ?? null); setPartials(r?.partials ?? {}); }).catch(() => {}));
    } else {
      // T1032: a record-scoped tile refreshes on BOTH tables — target rows
      // change the aggregate, host-row edits change the link set. String():
      // SSE table ids arrive as number or string (same trap as the T1017 guard).
      const _hit = watchIds.some(t => String(t) === String(lastEvent.table));
      if (!tableId || !_hit) return;
      const q = { tableId, aggregation };
      if (field) q.field = field;
      if (where) q.where = where;
      if (effFilters) q.filters = JSON.stringify(effFilters);
      if (pageId) q.pageId = pageId;
      if (widgetId) q.widgetId = widgetId;
      if (recordScope?.hostTable != null && recordScope?.hostRow != null && recordScope?.linkField) {
        q.hostTable = recordScope.hostTable; q.hostRow = recordScope.hostRow; q.linkField = recordScope.linkField;
      }
      // T984 S5: batched like the poll path above -- an SSE fan-out to many
      // tiles watching the same table collapses into one POST /batch.
      batchedAggregateGet(q).then(r => { setError(null); setValue(r?.value ?? null); setFieldMeta(r?.fieldMeta ?? null); }).catch(() => {});
    }
  }, [lastEvent]);
  return { value, fieldMeta, loading, error };
}
