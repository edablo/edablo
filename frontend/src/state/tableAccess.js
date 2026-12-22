// SPDX-License-Identifier: AGPL-3.0-or-later
// state/tableAccess.js -- T2139: "who may see this table", as the owner edits it.
//
// A store rather than page state because three places read the same answer and
// sit far apart in the tree: the lock badge on every row of the Workspace table
// list, the per-table dialog opened from that row's menu, and the "Table access"
// overview. Threading it through RawDataPage -> RawTablesSidebar -> TableListItem
// would add a prop to every layer for one icon.
//
// Owner-only on the server (GET /api/table-access answers 403 to anyone else);
// a non-owner simply never loads it, and every reader treats "not loaded" as
// "no badges" -- the badge is information for the owner, not a gate.
import { useSyncExternalStore } from 'react';
import { apiGet, apiPut } from '../api/client';

let state = { loaded: false, tables: {}, roles: [], roleLabels: {}, dialog: null };
let inflight = null;
const subs = new Set();

function emit() { for (const fn of subs) { try { fn(); } catch { /* one bad subscriber must not stop the rest */ } } }
function set(next) { state = { ...state, ...next, loaded: true }; emit(); }

/** Load (or reload) the tenant's table-access map. Safe to call repeatedly. */
export function loadTableAccess() {
  if (inflight) return inflight;
  inflight = apiGet('/api/table-access')
    .then((r) => { set({ tables: r?.tables || {}, roles: r?.roles || [], roleLabels: r?.roleLabels || {} }); return state; })
    .finally(() => { inflight = null; });
  return inflight;
}

/** Save one table's role list ([] = everyone). Resolves to the new state. */
export async function saveTableAccess(tableId, roles) {
  const r = await apiPut('/api/table-access/' + tableId, { roles });
  set({ tables: r?.tables || {}, roles: r?.roles || [], roleLabels: r?.roleLabels || {} });
  return state;
}

function getTableAccess() { return state; }

/** Open the dialog: `table` = edit that one table; null = the overview of
 *  `tables` (the list the opener already holds). One dialog for the whole page,
 *  rendered by RawDataOverlays, so the menu and the overview button share it. */
export function openTableAccessDialog(table = null, tables = []) {
  // Raw Data rows carry `name`, the picker list carries `title` -- one shape here.
  const norm = (t) => (t ? { id: t.id, title: t.title || t.name || ('Table ' + t.id) } : null);
  state = { ...state, dialog: { table: norm(table), tables: (tables || []).map(norm) } }; emit();
}
export function closeTableAccessDialog() {
  if (!state.dialog) return;
  state = { ...state, dialog: null }; emit();
}

function subscribe(fn) { subs.add(fn); return () => subs.delete(fn); }

export function useTableAccess() {
  return useSyncExternalStore(subscribe, getTableAccess, getTableAccess);
}

/** Display label of a role slot ("owner" -> "Owner"). */
export function roleLabel(st, slot) {
  if (slot === 'owner') return 'Owner';
  return (st?.roleLabels || {})[slot] || slot;
}
