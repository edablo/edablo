// SPDX-License-Identifier: AGPL-3.0-or-later
// state/aiProvenance.js -- which cells hold a value an AI proposed (T24 S2 / T1175).
//
// The stamp was written faithfully from the day T24 S2 shipped and shown
// NOWHERE: `getAiProvenance` had zero importers and GET /api/ai/provenance had
// no client but that dead wrapper. So the panel paid for the write, the user
// could not tell a model's guess from their own typing, and the read path
// looked alive in the source. T1175 finishes the feature rather than deleting
// it (the maintainer's call, 2026-08-27: yes, it should be visible).
//
// A module-level store rather than a prop threaded through TableBody: the cell
// renderer already carries ~40 props, and provenance is a per-table fact that
// several unrelated renderers (grid cell, record field) need to read. One fetch
// per table, one subscription, no prop soup.
//
// Deliberately memory-only, no localStorage: the marker must report what the
// SERVER holds, so a refresh has to re-ask. That is also what makes the "human
// overwrote it" case honest -- the backend deletes the row on a manual write
// (router_baserow_write._ai_prov_clear), and a cached client would keep showing
// a marker for a value the user typed themselves.
import { getAiProvenance } from '../api/builder';

const _cells = new Map();      // tableId -> Set("<rowId>:<field_N>")
const _inflight = new Map();   // tableId -> Promise
const _subs = new Set();

// One spelling for the column id, converted HERE and nowhere else. The grid says
// `field_9165`, the AI modal's checkbox set can hold either that or a bare
// number, and the backend answers in `field_N` while accepting both (_prov_fid).
// T1091 is the tax for letting two spellings meet inside a feature: a marker
// keyed one way and read the other is invisible to every gate and simply never
// appears.
function _col(colId) {
  const s = String(colId ?? '');
  return /^\d+$/.test(s) ? 'field_' + s : s;
}

const _key = (rowId, colId) => `${rowId}:${_col(colId)}`;

function _emit() {
  for (const fn of _subs) {
    try { fn(); } catch { /* a bad subscriber must not stop the others */ }
  }
}

/** Fetch this table's markers once. Repeat calls are free; failures are silent
 *  (a missing marker is cosmetic, never a reason to break a grid). */
export function ensureLoaded(tableId) {
  const tid = String(tableId || '');
  if (!tid || _cells.has(tid) || _inflight.has(tid)) return;
  _load(tid);
}

// The set is REPLACED when the answer arrives, never emptied first: a reload
// must not blink every marker off for the length of a request.
function _load(tid) {
  const p = getAiProvenance(tid)
    .then((res) => {
      const set = new Set();
      const cells = res?.cells || {};
      for (const rowId of Object.keys(cells)) {
        for (const colId of cells[rowId] || []) set.add(_key(rowId, colId));
      }
      _cells.set(tid, set);
      _emit();
    })
    .catch(() => { if (!_cells.has(tid)) _cells.set(tid, new Set()); })
    .finally(() => { _inflight.delete(tid); });
  _inflight.set(tid, p);
}

/** True when this cell currently carries an AI-computed value. */
export function isAiComputed(tableId, rowId, colId) {
  const set = _cells.get(String(tableId || ''));
  return !!set && set.has(_key(rowId, colId));
}

/** The user typed over it: drop the marker NOW rather than at the next reload.
 *  The server has already deleted the row; this only keeps the screen honest
 *  in the same beat as the keystroke. */
export function markHuman(tableId, rowId, colIds) {
  const set = _cells.get(String(tableId || ''));
  if (!set) return;
  let hit = false;
  for (const colId of [].concat(colIds || [])) {
    if (set.delete(_key(rowId, colId))) hit = true;
  }
  if (hit) _emit();
}

/** An AI fill just landed: show the markers without waiting for a reload. */
export function markAi(tableId, rowId, colIds) {
  const tid = String(tableId || '');
  const set = _cells.get(tid) || new Set();
  let hit = false;
  for (const colId of [].concat(colIds || [])) {
    const k = _key(rowId, colId);
    if (!set.has(k)) { set.add(k); hit = true; }
  }
  _cells.set(tid, set);
  if (hit) _emit();
}

/** T1963: a grid or record view MOUNTING asks again (in the background, the
 *  markers it already has stay up). ensureLoaded's "once" was once per browser
 *  session, so leaving the page and coming back -- no F5 -- kept showing the marks
 *  as they were at the first visit (the maintainer 2026-10-21). */
export function ensureFresh(tableId) {
  const tid = String(tableId || '');
  if (!tid) return;
  if (!_cells.has(tid)) { ensureLoaded(tid); return; }
  if (!_inflight.has(tid)) _load(tid);
}

// T1963: re-ask after a change to the table. ensureLoaded asks ONCE, so a mark
// set by somebody else -- an AI fill run from another screen, the auto-recompute
// after an upload, n8n -- or cleared by somebody's typing stayed invisible here
// until a reload (the maintainer 2026-10-21: the values arrived, the AI mark did not).
// Called on every page-SSE refresh of the table; debounced, and only for a table
// this screen already shows markers for.
const _reloadTimers = new Map();
export function reload(tableId) {
  const tid = String(tableId || '');
  if (!tid || !_cells.has(tid) || _reloadTimers.has(tid)) return;
  _reloadTimers.set(tid, setTimeout(() => {
    _reloadTimers.delete(tid);
    if (!_inflight.has(tid)) _load(tid);
  }, 800));
}

/** Subscribe to changes; returns the unsubscribe. */
export function subscribe(fn) {
  _subs.add(fn);
  return () => _subs.delete(fn);
}

/** Test seam / tenant switch: forget everything and re-ask on next use. */
export function _reset() {
  _cells.clear();
  _inflight.clear();
  _emit();
}
