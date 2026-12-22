// SPDX-License-Identifier: AGPL-3.0-or-later
// state/rowRefresh.js
// T983: ONE announcement for "these rows changed server-side, refetch them
// authoritatively" -- the shared replacement for the ad-hoc
// `edablo:undo-data-applied` notifier, which carried exactly this meaning but was
// wired only for undo/redo replays.
//
// Why it exists: a write that changes a row's LINKS changes every field DERIVED
// from those links too -- formulas, lookups, rollups, counts. The optimistic
// update at the call site only knows about the cell it edited, so those derived
// fields keep their pre-write values. `patchCell` has always solved this by
// refetching the whole row after a PATCH; link writes go through the dedicated
// /links endpoints and had no equivalent, so a formula over a link_row field sat
// stale until an SSE echo happened to land -- or until F5, when it did not (see
// the deferral note in useTableData).
//
// Announced from the API layer (api/baserow.js), not from the call sites, for
// the same reason state/pendingLinkWrites.js counts there: every present and
// future caller of those endpoints is covered for free.
//
// COALESCING is the point of the delay. The picker fires one write per burst
// (LINK_BATCH_MS), but a `replace` is two writes and an undo replay can touch
// several rows, so listeners would otherwise refetch two or three times for one
// user action. Waiting for a quiet window collapses that into a single dispatch
// per burst, per row.
//
// WAITING OUT the write window matters just as much: a refetch fired while
// another batch for the same cell is still in flight returns the server's
// intermediate truth and repaints the cell WITHOUT the chips the user has
// already clicked -- the exact "chip appears -> disappears -> appears" that
// T292 fixed on the SSE path. hasPendingLinkWrite() already models that window
// (including its settle tail), so we simply re-arm while it is open.
import { hasPendingLinkWrite } from './pendingLinkWrites';

/** Event name. detail = { rows: [{ tableId, rowId }, ...] }. */
export const ROWS_STALE_EVENT = 'edablo:rows-stale';

// Long enough to swallow the two writes of a `replace` and any tail of a burst;
// short enough that a single deliberate edit still reads as immediate. Sits
// above pendingLinkWrites' 120 ms settle so the common case flushes on the
// first attempt.
const QUIET_MS = 150;
// Ceiling on re-arming while writes keep coming. A burst of clicks legitimately
// keeps the window open, but an infinite wait would mean a leaked counter turns
// into a permanently stale grid -- announce anyway past this point.
const MAX_WAIT_MS = 30_000;

let buf = new Map();      // "tableId:rowId" -> { tableId, rowId }
let timer = null;
let queuedAt = 0;

const _key = (tableId, rowId) => String(tableId) + ':' + String(rowId);

function _arm() {
  clearTimeout(timer);
  timer = setTimeout(_flush, QUIET_MS);
}

function _flush() {
  timer = null;
  if (!buf.size) { queuedAt = 0; return; }
  if (hasPendingLinkWrite() && Date.now() - queuedAt < MAX_WAIT_MS) { _arm(); return; }
  const rows = [...buf.values()];
  buf = new Map();
  queuedAt = 0;
  try {
    window.dispatchEvent(new CustomEvent(ROWS_STALE_EVENT, { detail: { rows } }));
  } catch (_e) { /* best-effort: the writes already landed */ }
}

/** Mark rows as stale. touched = [{ tableId, rowId }, ...].
 *  Safe to call from anywhere, including inside a write's .then(). */
export function notifyRowsStale(touched) {
  if (typeof window === 'undefined') return;
  let added = false;
  for (const t of touched || []) {
    if (!t || t.tableId == null || t.rowId == null) continue;
    buf.set(_key(t.tableId, t.rowId), { tableId: t.tableId, rowId: t.rowId });
    added = true;
  }
  if (!added) return;
  if (!queuedAt) queuedAt = Date.now();
  _arm();
}
