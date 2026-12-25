// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/usePageSSE.js
// Opens a single SSE connection per page.
// Widgets subscribe to table-level refresh events.
//
// Usage in any widget:
//   const { lastEvent } = usePageSSE(pageId, [tableId]);
//   useEffect(() => { if (lastEvent) refetch(); }, [lastEvent]);
//
// T1018: the hook filters PER SUBSCRIBER. `lastEvent` only ever carries an
// event for a table THIS caller asked for, so the caller-side table guard
// (`Number(lastEvent.table) !== Number(tableId) -> return`) is no longer the
// thing standing between a foreign write and a full refetch. The existing
// guards stay as a redundant second line -- they are consistent with this
// rule, never in conflict with it -- but forgetting one is no longer a bug
// (that was the T1017 class: RecordDetailView remounted the whole record body,
// and TableGrid re-ran /aggregate, on every write to any OTHER table on the
// page). Subscribing to nothing (`[]`, e.g. tableId not resolved yet) means
// "no filter" and still receives everything -- narrowing an empty request to
// zero events would be a silent change of meaning, not a fix.
//
// The connection reconnects by itself (state/streamReconnect.js, T2569).
// Events originate from the Baserow WebSocket listener (backend/baserow_ws.py),
// which calls sse.broadcast(tableId). (The old NocoDB-era POST /api/webhook/noco
// push hook was removed in T139 — it was unauthenticated and unused.)
// The backend filters the `tables` list to the tenant's own tables (T139-S0), so
// subscribing to a foreign tableId simply yields no events.

import { createCoalescer, hasRowIds, mergeRowEvents, COALESCE_MS } from './coalesceByTable';   // T1450; T1984: row-level events
import { applyAiFillEvent } from '../state/aiFillJobs';   // T1963
import { reload as reloadAiProvenance } from '../state/aiProvenance';   // T1963: marks set elsewhere show here too
import { openStream } from '../state/streamReconnect';   // T2569
import { useEffect, useRef, useState, useCallback } from 'react';

// Module-level registry so multiple widgets on the same page share
// ONE EventSource connection instead of opening N connections.
// key: pageId  value: { stream, refCount, tableCounts, listeners, ... }
//
// listeners is a Map<fn, Set<string>>: the callback -> the table ids THAT
// callback subscribed to. Per-listener, not per-connection: tableCounts is
// the UNION of every widget's subscription on the page (that is what the one
// shared EventSource must ask for), so filtering on it would filter nothing.
//
// tableCounts is a Map<string, number>: table id (ALWAYS normalized to a
// string) -> how many mounted widgets currently want it. Two things this
// buys us over the old grow-only Set:
//   1. String keys — callers pass a mix of number `860` and string "860";
//      in a Set those are distinct entries, so the same table subscribed
//      twice (tables=860,860,...) and every duplicate forced a needless
//      reconnect. Normalizing collapses them.
//   2. Refcounts — release() decrements and prunes, so the subscription no
//      longer grows unbounded as widgets mount/unmount (Designer churn).
const _registry = new Map();

// Deliver one event to the listeners that asked for its table. An EMPTY
// subscription is a wildcard (see the header note), never "nothing".
//
// T1984: `pick` (optional) narrows the delivery to some listeners -- the two
// channels below each serve their own kind of listener. No pick = everyone
// (triggerRefresh, the T1018 contract).
function fanout(entry, data, pick) {
  const table = String(data?.table);
  entry.listeners.forEach((tables, fn) => {
    if (tables.size && !tables.has(table)) return;
    if (pick && !pick(fn)) return;
    fn(data);
  });
}

// T1984: TWO delivery channels per page.
//  * the ADAPTIVE channel (T1981: 250 ms -> 5 s under a sustained burst) serves
//    every listener that answers an event by re-reading its table -- charts,
//    stats, kanban... A row-merging listener gets an event here only when it is
//    table-only (schema change, too many ids): a full reload is its only answer.
//  * the ROW channel (fixed 250 ms, never widens) serves ONLY row-merging
//    listeners (useTableData via usePageSSE(..., { rowLevel: true })), and only
//    events that name their rows. Re-reading a handful of rows is cheap, so this
//    channel can stay fast: an n8n backfill shows up in an open table within a
//    quarter of a second instead of every 5 s, at a fraction of today's load.
const _isRowListener = (entry) => (fn) => entry.rowListeners.has(fn);
function deliverAdaptive(entry, data) {
  const row = hasRowIds(data);
  try { fanout(entry, data, row ? (fn) => !entry.rowListeners.has(fn) : undefined); } catch (_) {}
  try { reloadAiProvenance(data?.table); } catch (_) {}   // T1963/T1981: once per coalesced delivery
}
function deliverRows(entry, data) {
  if (!hasRowIds(data)) return;   // table-only -> the adaptive channel handles it
  try { fanout(entry, data, _isRowListener(entry)); } catch (_) {}
}

// T1450: bursts are collapsed per table by hooks/coalesceByTable.js -- extracted
// there so the behaviour (leading edge, re-arm, teardown) is exercised by a real
// test instead of described by an assertion over this file's text.
function getOrCreate(pageId, tableIds) {
  const norm = tableIds.map(String);
  if (_registry.has(pageId)) {
    const entry = _registry.get(pageId);
    entry.refCount++;
    const sizeBefore = entry.tableCounts.size;
    norm.forEach(t => entry.tableCounts.set(t, (entry.tableCounts.get(t) || 0) + 1));
    // A genuinely NEW table appeared — reconnect with updated URL (debounced
    // 50ms). Re-subscribing an already-tracked table only bumps its count and
    // never reconnects, which is what kills the storm.
    if (entry.tableCounts.size > sizeBefore) {
      clearTimeout(entry.reconnectTimer);
      entry.reconnectTimer = setTimeout(() => entry.reconnect(), 50);
    }
    return entry;
  }

  const entry = {
    refCount: 1,
    tableCounts: new Map(norm.map(t => [t, 1])),
    listeners: new Map(),
    rowListeners: new Set(),   // T1984: listeners that merge rows (usePageSSE(..., { rowLevel: true }))
    coalescer: null,   // T1450: set right after the entry exists (it closes over it)
    rowCoalescer: null,   // T1984: the fast row channel

    stream: null,   // T2569: state/streamReconnect.js keeps it open
    reconnectTimer: null,   // debounces the reconnect a new table asks for
    reconnect() {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
      if (this.stream) { this.stream.restart(); return; }
      this.stream = openStream({
        url: () => `/api/sse/${pageId}?tables=${encodeURIComponent([...entry.tableCounts.keys()].join(','))}`,
        baseMs: 3000,
        listen: (es) => {
          es.addEventListener('refresh', (e) => {
            try {
              const data = JSON.parse(e.data);
              // T1450: the SERVER stream is where the storm is -- one edit reaches every
              // widget on the table, and an import multiplies that by the changed rows.
              // A LOCAL trigger (triggerRefresh, below) stays direct: it is the user's own
              // save, its rate is bounded by a human, and delaying it would slow down the
              // one person who is waiting.
              // T1981: the AI-provenance reload rides the SAME coalesced delivery
              // (see deliverAdaptive) -- it used to fire on every raw event, i.e.
              // once per row an n8n backfill wrote.
              entry.coalescer.push(data);
              // T1984: the same event also enters the fast row channel; it reaches
              // row-merging listeners only if it names its rows.
              if (entry.rowCoalescer && entry.rowListeners.size && hasRowIds(data)) entry.rowCoalescer.push(data);
            } catch (_) {}
          });
          // T1963: an AI fill started / finished / failed on a row. Not a data change
          // (the write itself arrives as a normal refresh), so it bypasses the
          // coalescer and the widget listeners and goes straight to its store.
          // A finished fill that WROTE something also refreshes its table here: the
          // write went straight to Baserow, and its own refresh depends on the WS
          // listener watching that table (a table it does not watch yet would show the
          // new value only after a reload). Coalesced, so a double never costs twice.
          es.addEventListener('aifill', (e) => {
            try {
              const data = JSON.parse(e.data);
              applyAiFillEvent(data);
              if (data?.state === 'done' && data.written?.length) entry.coalescer.push({ table: data.table, ts: data.ts });
            } catch (_) {}
          });
        },
      });
    },
  };

  entry.reconnect();
  // T1450: the coalescer delivers INTO this entry, so it is built once the entry
  // exists and lives as long as it does.
  entry.coalescer = createCoalescer((data) => deliverOrDefer(entry, data, 'adaptive'));
  // T1984: fixed window -- base == max, so it never widens.
  entry.rowCoalescer = createCoalescer((data) => deliverOrDefer(entry, data, 'rows'),
    COALESCE_MS, undefined, COALESCE_MS);
  // T1981: a tab in the background does not refetch -- it remembers which tables
  // changed and refreshes each ONCE when it becomes visible again. Forgotten tabs
  // were half of the full-table loads during the n8n backfill, for nobody.
  // T1984: kept per channel and MERGED (union of row ids), so a tab coming back
  // re-reads exactly the rows that changed while it was away.
  entry.staleWhileHidden = { adaptive: new Map(), rows: new Map() };   // channel -> table -> merged event
  entry.onVisible = () => {
    if (typeof document !== 'undefined' && document.hidden) return;
    const a = [...entry.staleWhileHidden.adaptive.values()];
    const r = [...entry.staleWhileHidden.rows.values()];
    entry.staleWhileHidden.adaptive.clear();
    entry.staleWhileHidden.rows.clear();
    a.forEach(d => deliverAdaptive(entry, d));
    r.forEach(d => deliverRows(entry, d));
  };
  if (typeof document !== 'undefined') document.addEventListener('visibilitychange', entry.onVisible);
  _registry.set(pageId, entry);
  return entry;
}

/** T2601: a change made in THIS tab with no server behind it (the public demo
 *  page keeps its rows in memory): tell every open page that the table changed,
 *  through the same fanout and the same per-subscriber filter as a server event. */
export function broadcastLocalChange(tableId) {
  const event = { table: tableId, ts: Date.now() };
  _registry.forEach((entry) => { try { fanout(entry, event); } catch (_) {} });
}

function deliverOrDefer(entry, data, channel) {
  if (typeof document !== 'undefined' && document.hidden) {
    const m = entry.staleWhileHidden[channel];
    const key = String(data?.table);
    m.set(key, mergeRowEvents(m.get(key), data));   // T1984: union of row ids, one per table
    return;
  }
  if (channel === 'rows') deliverRows(entry, data);
  else deliverAdaptive(entry, data);
}

function release(pageId, listener, tableIds = []) {
  const entry = _registry.get(pageId);
  if (!entry) return;
  entry.listeners.delete(listener);
  entry.rowListeners?.delete(listener);   // T1984
  entry.refCount--;
  // Decrement/prune this listener's tables so the subscription set stays
  // bounded. We deliberately do NOT reconnect on shrink: an over-broad
  // subscription is harmless (extra refresh events for tables whose widgets
  // are already gone), and reconnecting here would re-introduce churn during
  // rapid mount/unmount. The narrower set applies on the next real reconnect.
  tableIds.map(String).forEach(t => {
    const c = entry.tableCounts.get(t);
    if (c == null) return;
    if (c <= 1) entry.tableCounts.delete(t);
    else entry.tableCounts.set(t, c - 1);
  });
  if (entry.refCount <= 0) {
    clearTimeout(entry.reconnectTimer);
    entry.coalescer?.clear();   // T1450: a pending window would fire into listeners already gone
    entry.rowCoalescer?.clear();   // T1984
    if (typeof document !== 'undefined' && entry.onVisible) document.removeEventListener('visibilitychange', entry.onVisible);   // T1981
    entry.staleWhileHidden?.adaptive?.clear();
    entry.staleWhileHidden?.rows?.clear();
    entry.stream?.close();
    _registry.delete(pageId);
  }
}


// T1984: opts.rowLevel = this caller MERGES rows (useTableData). It then receives
// row-level events on the fast channel (`changed` / `deleted` set) and only the
// table-only events on the adaptive one. Leave it off unless the consumer
// actually reads `changed` / `deleted` -- otherwise a row event would never reach it.
export function usePageSSE(pageId, tableIds = [], opts = {}) {
  const rowLevel = !!opts?.rowLevel;
  const [lastEvent, setLastEvent] = useState(null);
  const listenerRef = useRef(null);

  // Normalize to strings + dedupe so the effect key is stable regardless of
  // whether the caller passed number or string ids (and identical across
  // re-renders that produce a fresh array with the same contents).
  const tableKey = [...new Set(tableIds.map(String))].sort().join(',');

  useEffect(() => {
    if (!pageId) return;

    const listener = (data) => setLastEvent(data);
    listenerRef.current = listener;

    const tables = tableKey ? tableKey.split(',') : [];
    const entry = getOrCreate(pageId, tables);
    // The listener carries its OWN table set -- this is what makes the filter
    // per subscriber rather than per shared connection.
    entry.listeners.set(listener, new Set(tables));
    if (rowLevel) entry.rowListeners.add(listener);   // T1984

    return () => {
      release(pageId, listener, tables);
    };

  }, [pageId, tableKey, rowLevel]);

  // Manual trigger — useful for optimistic UI after local save
  const triggerRefresh = useCallback((tableId) => {
    const event = { table: tableId, ts: Date.now() };
    // Same fanout, same filter as a real SSE event: the widgets bound to THIS
    // table refresh, the rest of the page stays put. A manual trigger is a
    // claim about one table, so exempting it would re-open exactly the hole
    // this hook now closes.
    const entry = _registry.get(pageId);
    if (entry) {
      fanout(entry, event);
    } else {
      setLastEvent(event);
    }
  }, [pageId]);

  return { lastEvent, triggerRefresh };
}
