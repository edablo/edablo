// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useBrMeta.js
// Shared hook: loads Baserow table list + fields for given tableId.
// fieldsByType(...uitds) returns opts filtered by UIDT (falls back to all if no match).

import { useState, useEffect, createElement } from 'react';
import { getBrTables, getBrFields } from '../api/baserow';
import { FieldTypeIcon } from '../utils/fieldTypeIcon';

export function useBrMeta(tableId) {
  const [tables, setTables] = useState([]);
  const [fields, setFields] = useState([]);

  useEffect(() => {
    getBrTables()
      .then(r => setTables((r?.tables ?? r?.list ?? []).map(t => ({ value: t.id, label: t.title ?? t.id }))))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId)
      .then(r => setFields(r?.fields ?? []))
      .catch(() => {});
  }, [tableId]);

  const EMP     = { value: '', label: '— select —' };
  const tableOpts   = [{ value: '', label: '— select table —' }, ...tables];
  const fieldIcon = (f) => createElement(FieldTypeIcon, { uidt: f.uidt, baseUidt: f.base_uidt, size: 12 });
  const allFieldOpts = [EMP, ...fields.map(f => ({ value: f.title, label: f.title, icon: fieldIcon(f) }))];

  function fieldsByType(...uitds) {
    const s       = new Set(uitds);
    const matches = fields.filter(f => s.has(f.uidt));
    const list    = matches.length ? matches : fields;
    return [EMP, ...list.map(f => ({ value: f.title, label: f.title, icon: fieldIcon(f) }))];
  }

  return { tableOpts, allFieldOpts, fieldsByType, fields };
}
