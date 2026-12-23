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
import { showToast } from '../utils/toast';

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
 *  rendered by TableAccessHost in Layout (T2561: the widget setup and the Publish
 *  window open it too). `created`: the table was made a moment ago. */
export function openTableAccessDialog(table = null, tables = [], created = false) {
  // Raw Data rows carry `name`, the picker list carries `title` -- one shape here.
  const norm = (t) => (t ? { id: t.id, title: t.title || t.name || ('Table ' + t.id) } : null);
  state = { ...state, dialog: { table: norm(table), tables: (tables || []).map(norm), created } }; emit();
}
/** T2561: a table was just made and is closed (T2060). The owner is asked who may see
 *  it; anybody else cannot change that, so they are told. */
export function afterTableCreated(table, isOwner) {
  if (!table?.id) return;
  if (isOwner) openTableAccessDialog(table, [], true);
  else showToast('The new table is visible only to the owner. The owner opens it for roles in Workspace > Databases.', 'info');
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
