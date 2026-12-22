// SPDX-License-Identifier: AGPL-3.0-or-later
// state/aiFillJobs.js -- which cells an AI fill is computing RIGHT NOW (T1963).
//
// The auto-recompute runs on the server, on a thread, for 5-20 s after a file
// lands; until T1963 nothing on screen said so, and a failure said nothing at
// all. Three feeds keep this store true:
//   1. GET /api/ai/fill-jobs once per table (ensureLoaded) -- a page reloaded
//      while a job runs still shows it;
//   2. the page SSE `aifill` event (hooks/usePageSSE -> applyAiFillEvent) --
//      start / done / failed as they happen;
//   3. a poll every POLL_MS while any row of the table is running -- the safety
//      net for a page whose SSE does not subscribe to this table, and for a
//      dropped frame. It stops by itself once nothing runs.
// Same shape as state/aiProvenance.js: module-level, one subscription, read by
// the grid cell and the record field through components/AiFillOverlay.jsx.
import { getAiFillJobs } from '../api/aiFillJobs';
import { markAi } from './aiProvenance';

const POLL_MS = 4000;

const _tables = new Map();    // tableId -> Map(rowId -> {running:Set, failed:{fields:Set,error}|null})
const _loaded = new Set();
const _polls = new Map();     // tableId -> timer
const _subs = new Set();

// Same column spelling rule as aiProvenance: `field_N` everywhere.
const _col = (c) => { const s = String(c ?? ''); return /^\d+$/.test(s) ? 'field_' + s : s; };

function _emit() {
  for (const fn of _subs) { try { fn(); } catch { /* one bad subscriber must not stop the rest */ } }
}

function _row(tid, rowId, create) {
  let t = _tables.get(tid);
  if (!t) { if (!create) return null; t = new Map(); _tables.set(tid, t); }
  let r = t.get(String(rowId));
  if (!r && create) { r = { running: new Set(), failed: null }; t.set(String(rowId), r); }
  return r || null;
}

const _anyRunning = (tid) => [...(_tables.get(tid)?.values() || [])].some((r) => r.running.size);

function _schedulePoll(tid) {
  if (_polls.has(tid) || !_anyRunning(tid)) return;
  _polls.set(tid, setTimeout(() => { _polls.delete(tid); _fetch(tid); }, POLL_MS));
}

function _applySnapshot(tid, rows) {
  const t = new Map();
  for (const [rowId, st] of Object.entries(rows || {})) {
    t.set(String(rowId), {
      running: new Set((st.running || []).map(_col)),
      failed: st.failed ? { fields: new Set((st.failed.fields || []).map(_col)), error: st.failed.error || '' } : null,
    });
  }
  _tables.set(tid, t);
  _emit();
  _schedulePoll(tid);
}

function _fetch(tid) {
  getAiFillJobs(tid)
    .then((res) => _applySnapshot(tid, res?.rows))
    .catch(() => { /* cosmetic: a missing spinner never breaks a grid */ });
}

/** Ask the server once per table what is running (survives a page reload). */
export function ensureLoaded(tableId) {
  const tid = String(tableId || '');
  if (!tid || _loaded.has(tid)) return;
  _loaded.add(tid);
  _fetch(tid);
}

/** The page SSE `aifill` frame: {table,row,state:'running'|'done'|'failed',fields,written,error}. */
export function applyAiFillEvent(ev) {
  const tid = String(ev?.table || '');
  if (!tid || ev?.row == null) return;
  const fields = (ev.fields || []).map(_col);
  const r = _row(tid, ev.row, true);
  if (ev.state === 'running') {
    fields.forEach((f) => r.running.add(f));
    r.failed = null;
  } else {
    fields.forEach((f) => r.running.delete(f));
    if (ev.state === 'failed') r.failed = { fields: new Set(fields), error: ev.error || '' };
    if (ev.written?.length) markAi(tid, ev.row, ev.written);
  }
  _emit();
  _schedulePoll(tid);
}

/** Optimistic: the user just pressed Recompute -- show it before the server answers. */
export function markRunning(tableId, rowId, colIds) {
  applyAiFillEvent({ table: tableId, row: rowId, state: 'running', fields: [].concat(colIds || []) });
}

/** A local failure (the request itself was refused). */
export function markFailed(tableId, rowId, colIds, error) {
  applyAiFillEvent({ table: tableId, row: rowId, state: 'failed', fields: [].concat(colIds || []), error });
}

/** Undo an optimistic start that never became a job (e.g. the user declined to overwrite). */
export function clearRunning(tableId, rowId, colIds) {
  applyAiFillEvent({ table: tableId, row: rowId, state: 'done', fields: [].concat(colIds || []) });
}

/** null | {running:true} | {error:string} for one cell. */
export function aiFillCellState(tableId, rowId, colId) {
  const r = _row(String(tableId || ''), rowId, false);
  if (!r) return null;
  const c = _col(colId);
  if (r.running.has(c)) return { running: true };
  if (r.failed?.fields.has(c)) return { error: r.failed.error };
  return null;
}

export function subscribe(fn) {
  _subs.add(fn);
  return () => _subs.delete(fn);
}

/** Test seam. */
export function _reset() {
  _tables.clear(); _loaded.clear();
  _polls.forEach((t) => clearTimeout(t)); _polls.clear();
  _emit();
}
