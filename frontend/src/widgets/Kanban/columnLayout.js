// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/columnLayout.js
// T86 S0 -- per-view column order + visibility for the Kanban board.
//
// The board's columns are the OPTIONS of the stacking single-select plus the
// leading "Uncategorized" column for empty values. The designer can reorder and
// hide them per view; the layout lives in view.typeConfig (v2 envelope):
//
//   columnOrder    : string[]  option ids (as strings) + '__none__' sentinel
//   hiddenColumns  : string[]  same keys, explicitly hidden columns
//
// KEYED BY OPTION ID, never by title -- a rename must not drop the layout. The
// RENDERER still buckets rows by option TITLE (the stored cell value is the
// title), so this module only derives the column LIST; bucketing is untouched.
// Options without an id (a stale cached schema from before the backend started
// sending it) degrade to a title-derived key: the layout still works, it is just
// not rename-safe for those.
//
// Reconcile with the live schema (same contract as the table's colOrder, see
// useTableData / RawDataPage): ids from columnOrder that are still live keep
// their saved position; live options missing from columnOrder are APPENDED (new
// options land at the end of the board); saved ids that are gone are dropped.
// An absent Uncategorized keeps its DEFAULT LEADING placement instead of being
// appended, so enabling "Uncategorized stack" on a board that already has a
// custom order does not park it at the far right.
// No columnOrder at all -> the field's own option order == today's behaviour.

export const UNCAT_KEY = '__uncat__';  // renderer column key (row bucketing)
export const UNCAT_ID = '__none__';    // storage sentinel in columnOrder/hiddenColumns
export const UNCAT_TITLE = 'Uncategorized';

/** Storage key of one select option: its id, or a title fallback when the
 *  schema carries no id (see header). */
export const optionKey = (o) =>
  (o && o.id != null && o.id !== '') ? String(o.id) : 'title:' + String(o?.title ?? '');

/**
 * Ordered + reconciled column list for one stacking field.
 * @param {Array}  options            live stackField.options ({id,title,color})
 * @param {Object} cfg
 * @param {Array}  cfg.columnOrder    saved order (option ids / '__none__')
 * @param {Array}  cfg.hiddenColumns  saved hidden keys
 * @param {boolean} cfg.showUncategorized  board toggle (default true)
 * @returns {{all: Array, visible: Array}} columns as
 *          { id, key, title, color, uncategorized, hidden }.
 *          `all` = every column in board order (hidden ones included) -- the
 *          basis for writing a new columnOrder. `visible` = what the board and
 *          the config list render (explicit hides removed).
 */
export function stackColumnLayout(options, cfg = {}) {
  const { columnOrder = null, hiddenColumns = null, showUncategorized = true } = cfg;

  const live = [];
  if (showUncategorized !== false) {
    live.push({ id: UNCAT_ID, key: UNCAT_KEY, title: UNCAT_TITLE, color: null, uncategorized: true });
  }
  for (const o of (Array.isArray(options) ? options : [])) {
    if (!o) continue;
    live.push({
      id: optionKey(o),
      key: 'opt:' + String(o.title ?? ''),
      title: String(o.title ?? ''),
      color: o.color ?? null,
      uncategorized: false,
    });
  }

  const byId = new Map(live.map((c) => [c.id, c]));
  const saved = Array.isArray(columnOrder) ? columnOrder.map(String) : [];
  const ordered = [];
  const seen = new Set();
  for (const id of saved) {
    const c = byId.get(id);
    if (c && !seen.has(id)) { ordered.push(c); seen.add(id); }
  }
  const unseen = live.filter((c) => !seen.has(c.id));
  const all = [
    ...unseen.filter((c) => c.uncategorized),   // default placement: leading
    ...ordered,
    ...unseen.filter((c) => !c.uncategorized),  // new options: appended
  ];

  const hidden = new Set((Array.isArray(hiddenColumns) ? hiddenColumns : []).map(String));
  const withFlag = all.map((c) => ({ ...c, hidden: hidden.has(c.id) }));
  return { all: withFlag, visible: withFlag.filter((c) => !c.hidden) };
}

/** Move column `id` before/after `overId` inside `all` -> new columnOrder. */
export function moveColumn(all, id, overId, side = 'right') {
  const ids = (all || []).map((c) => c.id);
  const from = ids.indexOf(String(id));
  if (from < 0 || String(id) === String(overId)) return ids;
  const next = ids.filter((x) => x !== String(id));
  const at = next.indexOf(String(overId));
  if (at < 0) return ids;
  next.splice(at + (side === 'right' ? 1 : 0), 0, String(id));
  return next;
}

/** Toggle one column's visibility -> new hiddenColumns array. */
export function toggleHidden(hiddenColumns, id) {
  const cur = (Array.isArray(hiddenColumns) ? hiddenColumns : []).map(String);
  const key = String(id);
  return cur.includes(key) ? cur.filter((x) => x !== key) : [...cur, key];
}
