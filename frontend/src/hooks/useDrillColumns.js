// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useDrillColumns.js -- T2508: the list behind a number shows columns before a
// designer has chosen any (it used to open empty, with "No columns selected").
//
// A default, not a rule: as soon as the list has columns of its own, they win. Nothing is
// stored by opening it; the first change a designer makes stores the full set.
import { useEffect, useMemo, useState } from 'react';
import { getBrFields } from '../api/baserow';

const MAX_COLUMNS = 7;
// Read badly in a dense one-line row, or hold nothing to read.
const SKIP = new Set(['LongText', 'RichText', 'Attachment', 'Button', 'Password', 'JSON', 'UUID']);

/** Field ids a filter tree tests, in order. */
function filterFields(node, out = []) {
  (node?.conditions ?? []).forEach((c) => {
    if (Array.isArray(c?.conditions)) filterFields(c, out);
    else if (c?.field != null) out.push(String(c.field));
  });
  return out;
}

/** The name, then what the number is about (its field, its filters), then the table's own order. */
export function defaultDrillColumns(fields, { filters = null, field = '' } = {}) {
  const list = (fields ?? []).filter((f) => f && f.id != null);
  if (!list.length) return null;
  const find = (key) => list.find((f) => String(f.id) === key || String(f.id) === 'field_' + key || f.title === key);
  const ordered = [list.find((f) => f.primary), field ? find(String(field)) : null, ...filterFields(filters).map(find),
    ...list.filter((f) => !SKIP.has(f.uidt))].filter(Boolean);
  const shown = [...new Set(ordered.map((f) => f.id))].slice(0, MAX_COLUMNS);
  return {
    colOrder: [...shown, ...list.map((f) => f.id).filter((id) => !shown.includes(id))],
    columns: Object.fromEntries(list.map((f) => [f.id, { visible: shown.includes(f.id) }])),
  };
}

export const hasOwnColumns = (lt) => !!lt?.colOrder?.length || Object.keys(lt?.columns ?? {}).length > 0;

export default function useDrillColumns(lt, { tableId, filters, field }) {
  const own = hasOwnColumns(lt);
  const [got, setGot] = useState(null);   // { tableId, fields }
  useEffect(() => {
    if (own || !tableId) return undefined;
    let alive = true;
    getBrFields(tableId).then((r) => { if (alive) setGot({ tableId, fields: r?.fields ?? [] }); }).catch(() => {});
    return () => { alive = false; };
  }, [own, tableId]);
  const key = JSON.stringify(filters ?? null);
  const defaults = useMemo(
    () => (own || got?.tableId !== tableId ? null : defaultDrillColumns(got.fields, { filters: JSON.parse(key), field })),
    [own, got, tableId, key, field]);
  return defaults ? { ...lt, ...defaults } : lt;
}
