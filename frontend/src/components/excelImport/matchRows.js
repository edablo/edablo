// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/matchRows.js -- T2433
// What the import does with rows that already exist: the chosen mode and key
// column, and the question "which rows of this file are already in the table".
// The server answers it with the same checks the import itself runs
// (backend/import_match.py), so a file the preview accepts is not refused later.
import { useState, useEffect, useCallback } from 'react';
import { canBeKey } from './coerce';
import { matchImportRows } from '../../api/importPresets';

// 'add' is the panel's own word for "no key": the server is then not asked to
// match anything. The other three are its importMode values.
export const MATCH_MODES = [
  { value: 'add',    label: 'Add every row as new' },
  { value: 'upsert', label: 'Update existing, add new' },
  { value: 'update', label: 'Only update existing' },
  { value: 'create', label: 'Only add new' },
];

/** Mode + key column. `load(preset)` takes them from a saved preset; load(null)
 *  goes back to adding every row, which stays the default: writing into records
 *  the file did not create is chosen, never assumed. */
export function useMatchSettings(open) {
  const [mode, setMode] = useState('add');
  const [key,  setKey]  = useState('');
  const [matchCase, setMatchCase] = useState(false);   // off: ABC-1 and abc-1 are the same record
  const load = useCallback((preset) => {
    const m = preset?.match_mode;
    setMode(MATCH_MODES.some(x => x.value === m) ? m : 'add');
    setKey(preset?.key_field || '');
    setMatchCase(preset?.match_case === true);
  }, []);
  useEffect(() => { if (!open) load(null); }, [open, load]);
  return { mode, setMode, key, setKey, matchCase, setMatchCase, load };
}

/** The key column in force, '' when there is none. Only MAPPED columns qualify
 *  -- a key the file does not carry could never match. With nothing chosen yet
 *  the only candidate is taken; a chosen key that is no longer mapped is NOT
 *  swapped for another one. */
export function activeKey({ mode, key }, mappedFields) {
  if (mode === 'add') return '';
  const c = mappedFields.filter(canBeKey);
  if (key) return c.some(f => f.field_key === key) ? key : '';
  return c.length === 1 ? c[0].field_key : '';
}

export function rowState(mode, matchedId) {
  if (matchedId != null) return mode === 'create' ? 'skip' : 'update';
  return mode === 'update' ? 'skip' : 'new';
}

/** Ask which of `rows` exist. Returns { ids, before, states }: ids by position
 *  in `rows`, states by sheet row, before = { rowId: { title: value } } when
 *  `snapshot` is set. Throws with the server's reason when the file cannot be
 *  imported with this key. */
export async function lookupRows({ tableId, pageId, widgetId, mode, keyField, matchCase, fields, rows, snapshot = false }) {
  const title = fields.find(f => f.field_key === keyField)?.name;
  const written = new Set();
  if (snapshot) for (const r of rows) for (const k of [...Object.keys(r.payload), ...(r.later || []).map(l => l.field)]) written.add(k);   // T2626: links written after the rows too
  const res = await matchImportRows(tableId, {
    keyFieldId: keyField, mode, ignoreCase: !matchCase,
    keys: rows.map(r => r.payload[title] ?? null),
    rowNumbers: rows.map(r => r.sheetRow),
    ...(snapshot ? { snapshotFields: [...written] } : {}),
  }, pageId, widgetId);
  const ids = res?.rows || [];
  return { ids, title, before: res?.before || {}, states: new Map(rows.map((r, i) => [r.sheetRow, rowState(mode, ids[i])])) };
}

/** What undo needs for the records this run really updated: the written fields
 *  only, old and new, without the key itself (it did not change). A record without a snapshot is left out, and the summary
 *  says how many that is. `linked` (T2626) = the links written after the rows, by
 *  record id: they overwrote a value as well. */
export function undoableUpdates(found, rows, updatedIds, linked = new Map()) {
  if (!found) return [];
  const done = new Set(updatedIds);
  const out = [];
  rows.forEach((r, i) => {
    const id = found.ids[i];
    const old = id != null && done.has(id) ? found.before[id] : null;
    if (!old) return;
    const after = { ...r.payload, ...linked.get(id) };
    const keys = Object.keys(after).filter(k => k !== found.title);
    if (!keys.length || keys.some(k => !(k in old))) return;
    const pick = (src) => Object.fromEntries(keys.map(k => [k, src[k]]));
    out.push({ id, before: pick(old), after: pick(after) });
  });
  return out;
}
