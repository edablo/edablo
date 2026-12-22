// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/mergeChangedRows.js
// T1984: apply a row-level change to a loaded row list -- the Airtable model.
//
// Instead of re-reading the whole table on every change, the widget re-reads
// only the rows the server named (`changed`) and merges them here:
//   * a changed row that came back       -> replaced IN PLACE (position kept);
//   * a changed row that did NOT come back -> removed: it no longer passes this
//     widget's filter / row scope, or it was deleted between event and read;
//   * a returned row that was not loaded  -> appended (created, or it newly
//     matches the filter), in the server's order;
//   * every `deleted` id                  -> removed.
// Rows nobody named are returned untouched (same object), so React keeps them.
//
// Pure and dependency-free so frontend/scripts/test_merge_changed_rows.cjs runs
// the real thing.

const keyOfDefault = (r) => String(r?.Id ?? r?.id);

export function mergeChangedRows(prev, fetched, changedIds = [], deletedIds = [], keyOf = keyOfDefault) {
  const base = Array.isArray(prev) ? prev : [];
  const got = new Map();
  (Array.isArray(fetched) ? fetched : []).forEach((r) => got.set(keyOf(r), r));
  const gone = new Set((deletedIds || []).map(String));
  (changedIds || []).forEach((id) => { if (!got.has(String(id))) gone.add(String(id)); });

  const out = [];
  const placed = new Set();
  for (const r of base) {
    const k = keyOf(r);
    if (gone.has(k)) continue;
    if (got.has(k)) { out.push(got.get(k)); placed.add(k); }
    else out.push(r);
  }
  got.forEach((r, k) => { if (!placed.has(k) && !gone.has(k)) out.push(r); });
  return out;
}

// T1984: past this many changed ids a full reload is cheaper and simpler than a
// row_ids read with a 300-id URL (and the server caps frames at 500 anyway).
export const ROW_MERGE_MAX = 300;

// T1984: decide how an SSE event is answered. Returns { changed, deleted } when
// it can be applied row by row, or null = full reload (table-only event, rows
// not loaded yet, too many ids). A scoped (linked-records) widget only ever
// holds its host's rows, so a change to a row outside `scopeRowIds` is not
// ours to add -- it is dropped, not read.
export function planRowEvent(ev, loadedRows, scopeRowIds = null) {
  if (!ev || !(Array.isArray(ev.changed) || Array.isArray(ev.deleted))) return null;
  if (!Array.isArray(loadedRows)) return null;
  const scope = Array.isArray(scopeRowIds) ? new Set(scopeRowIds.map(Number)) : null;
  const changed = (ev.changed || []).map(Number).filter((id) => !scope || scope.has(id));
  if (changed.length > ROW_MERGE_MAX) return null;
  return { changed, deleted: (ev.deleted || []).map(Number) };
}

// T1984: carry a plan out. `read(idsCsv)` -> Promise<{list}> re-reads the named
// rows through the normal guarded /data route (same filters, widget gate and
// row scope); `commit(mergedRows, prevRows)` hands the result to the widget.
// Deletes alone need no read at all. A failed read changes nothing -- the next
// event or reload catches up, exactly like the full path.
export function runRowEvent(plan, prevRows, read, commit) {
  const apply = (fetched) => commit(mergeChangedRows(prevRows(), fetched, plan.changed, plan.deleted));
  if (!plan.changed.length) { apply([]); return Promise.resolve(); }
  return read(plan.changed.join(',')).then((res) => apply(res?.list ?? [])).catch(() => {});
}
