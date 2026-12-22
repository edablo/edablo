// SPDX-License-Identifier: AGPL-3.0-or-later
// components/excelImport/useNewFields.js -- T2440 S2/S3
//
// Everything the importer knows about columns that get a NEW field: the
// proposal per column (inferTypes), what the person changed on top of it, the
// name checks, the schema-shaped placeholders the preview coerces against, and
// -- at Import -- making the table/fields and pointing the mapping at them.
// Kept out of ExcelImportModal so the modal stays a layout of phases.
import { useState, useMemo, useCallback, useEffect, useRef } from 'react';
import { readMatrix } from '../../utils/xlsxParse';
import { proposeSpecs, retype, columnValues, pendingField, isNewKey, newKey, nameTaken,
         proposeTableName, primaryType, newTypeLabel } from './inferTypes';
import { createFields, createTableFromSpecs } from './createFields';

const EMPTY = [];

export default function useNewFields({ newTable, canCreateFields, wb, sheet, sheets, fileName, inspection, fields, mapping }) {
  const [specEdits,    setSpecEdits]    = useState({});    // { column: {name?, type?} } over the proposal
  const [newTableName, setNewTableName] = useState('');
  const [primaryIndex, setPrimaryIndex] = useState(null);   // column that becomes the primary field (S3)
  const reset = useCallback(() => { setSpecEdits({}); setNewTableName(''); setPrimaryIndex(null); }, []);

  const newColumns = useMemo(() => Object.keys(mapping).filter(i => isNewKey(mapping[i])), [mapping]);
  // The whole data span is read (not the chosen row range), so narrowing the
  // range never flips a proposed type under the person's feet. Release review:
  // an import into an existing table reads and scans NOTHING extra until a
  // column is actually turned into a new field -- then only that column.
  const wantMatrix = !!newTable || (canCreateFields && newColumns.length > 0);
  const matrix = useMemo(() => (wantMatrix && wb && sheet ? readMatrix(wb, sheet) : null), [wantMatrix, wb, sheet]);
  const cacheRef = useRef({ matrix: null, map: new Map() });
  if (cacheRef.current.matrix !== matrix) cacheRef.current = { matrix, map: new Map() };
  const onlyKey = newTable ? '*' : newColumns.join(',');
  const baseSpecs = useMemo(() => {
    if (!matrix || !inspection) return null;
    return proposeSpecs({ matrix, headers: inspection.headers, fromRow: inspection.headerRow + 1,
                          toRow: inspection.totalRows, taken: newTable ? [] : fields.map(f => f.name),
                          only: onlyKey === '*' ? null : onlyKey.split(',').filter(Boolean).map(Number),
                          cache: cacheRef.current.map });
  }, [matrix, inspection, fields, newTable, onlyKey]);
  const specs = useMemo(() => {
    if (!baseSpecs) return null;
    const out = {};
    for (const [i, b] of Object.entries(baseSpecs)) {
      const ed = specEdits[i] || {};
      let sp = { ...b, ...ed };
      if (ed.type && ed.type !== b.type) {
        sp = { ...sp, ...retype(columnValues(matrix, +i, inspection.headerRow + 1, inspection.totalRows), ed.type) };
      }
      if (newTable && +i === primaryIndex) sp.type = primaryType(sp.type);
      out[i] = sp;
    }
    return out;
  }, [baseSpecs, specEdits, matrix, inspection, newTable, primaryIndex]);
  const onSpec = useCallback((i, patch) => setSpecEdits(prev => ({ ...prev, [i]: { ...(prev[i] || {}), ...patch } })), []);

  // Table order: the primary first (Baserow makes the FIRST column primary).
  const ordered = useMemo(() => (newTable
    ? [primaryIndex, ...newColumns.map(Number).filter(i => i !== primaryIndex)]
    : newColumns.map(Number)), [newTable, primaryIndex, newColumns]);

  // A name is wrong when it is empty, reserved, already a field of the table, or
  // given to two new fields -- said on the row, and Review stays disabled.
  const nameErrors = useMemo(() => {
    const out = {};
    if (!specs) return out;
    const existing = newTable ? [] : fields.map(f => f.name);
    for (const i of newColumns) {
      const nm = (specs[i]?.name || '').trim();
      const others = newColumns.filter(j => j !== i).map(j => specs[j]?.name || '');
      if (!nm) out[i] = 'Name is required';
      else if (nm.length > 255) out[i] = 'Name is too long';
      else if (nameTaken(nm, existing)) out[i] = 'A field with this name already exists';
      else if (nameTaken(nm, others)) out[i] = 'Two new fields have this name';
    }
    return out;
  }, [specs, newColumns, fields, newTable]);

  const pendingFields = useMemo(
    () => (specs ? newColumns.map(i => pendingField(specs[i], newKey(i))) : EMPTY),
    [specs, newColumns],
  );
  const allFields = useMemo(() => (pendingFields.length ? [...fields, ...pendingFields] : fields), [fields, pendingFields]);

  useEffect(() => {
    if (newTable && inspection && !newTableName) setNewTableName(proposeTableName(fileName, sheet, sheets.length));
  }, [newTable, inspection, fileName, sheet, sheets.length, newTableName]);

  /** S3: every column becomes a field, except one with neither a title nor a
   *  single value -- an empty trailing column is nothing anybody meant to make. */
  const newTableMapping = useCallback((headers) => {
    const m = {};
    for (const h of headers) m[h.index] = (h.label || baseSpecs?.[h.index]?.reason !== 'empty column') ? newKey(h.index) : '';
    setPrimaryIndex(prev => (prev != null && headers.some(h => h.index === prev)) ? prev
      : (headers.find(h => m[h.index])?.index ?? null));
    return m;
  }, [baseSpecs]);

  const ready = Object.keys(nameErrors).length === 0
    && (!newTable || (!!newTableName.trim() && primaryIndex != null && isNewKey(mapping[primaryIndex])));

  const creates = newColumns.length ? {
    table: newTable ? newTableName.trim() : null,
    fields: ordered.map(i => ({ name: specs?.[i]?.name, label: newTypeLabel(specs?.[i]?.type) })),
  } : null;

  /**
   * At Import: make the table / fields. Nothing existed before this call.
   * @returns {{ tid, effFields, effMapping, structure, error }} -- structure is
   *   what WAS made even when error is set, so the caller can offer to remove it.
   */
  const buildStructure = useCallback(async (tableId) => {
    const structure = { table: null, fields: [] };
    if (!newColumns.length) return { tid: tableId, effFields: fields, effMapping: mapping, structure, error: null };
    const specList = ordered.map(i => ({ ...specs[i], name: specs[i].name.trim(), column: i }));
    const res = newTable
      ? await createTableFromSpecs({ name: newTableName.trim(), appId: newTable.appId, specs: specList })
      : await createFields(tableId, specList);
    structure.table = newTable ? res.table : null;
    structure.fields = (newTable ? res.fields : res.created) || [];
    const tid = structure.table ? structure.table.id : tableId;
    const byColumn = new Map(structure.fields.map(f => [f.column, f]));
    const effMapping = { ...mapping };
    for (const i of newColumns) effMapping[i] = byColumn.get(Number(i))?.field_key || '';
    return { tid, effFields: [...fields, ...structure.fields], effMapping, structure, error: res.error };
  }, [newColumns, ordered, specs, newTable, newTableName, fields, mapping]);

  return { matrix, specs, onSpec, newColumns, nameErrors, allFields, ready, creates,
           newTableName, setNewTableName, primaryIndex, setPrimaryIndex, reset, newTableMapping, buildStructure };
}
