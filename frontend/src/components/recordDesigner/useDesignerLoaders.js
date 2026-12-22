// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/useDesignerLoaders.js -- everything the designer
// FETCHES before it can draw anything (T1179 S5).
//
// The table schema, the sample record the preview renders against, and the
// synthetic record a FORM previews with when there is no row yet. One concern
// answering one question -- "where does the designer's data come from?" -- which
// previously meant reading four effects and two memos spread across 80 lines of
// a 1673-line component.
//
// Note the shape it keeps: field refs are `field_XXXX`, which is what makes a
// rename safe, and the reload is deliberately a full re-fetch rather than a
// patch, so labels / options / formats land in place after a field edit.
import { useCallback, useEffect, useMemo } from 'react';

import { getBrFields, invalidateTableSchema } from '../../api/baserow';
import { getFieldMeta } from '../../api/builder';
import { applyFieldMeta } from '../../utils/fieldMeta';
import { resolveFormDefaults } from '../../utils/formDefaults';

export function useDesignerLoaders({
  isForm,
  tableId,
  fields,
  grid,
  headerPickerY,
  headerWidgets,
  pickerTarget,
  pickerY,
  schemaMap,
  setFields,
  setSampleRecord,
  setSchemaMap,
  widgets,
}) {
  // Refresh the live schema after a field is saved so labels / options / format
  // update in place. Field refs are field_XXXX (rename-safe) so widgets stay valid.
  const reloadFields = useCallback(() => (
    Promise.all([getBrFields(tableId), getFieldMeta(tableId).catch(() => ({}))])
      .then(([r, fmData]) => { const fl = r?.fields ?? []; setFields(fl); const fm = fmData?.fields ?? {}; const sm = {}; fl.forEach(f => { sm[f.id] = applyFieldMeta(f, fm[f.id] ?? {}); }); setSchemaMap(sm); })
      .catch(() => {})
  ), [tableId]);

  // The picker registry must not outlive the schema. `fields` was fetched once
  // per [tableId,rowId,isForm] and only ever refreshed by THIS designer's own
  // field editor, so a column added or deleted anywhere else in the tab -- the
  // table's column menu, Raw Data, a second designer -- left the picker showing
  // yesterday's columns, and picking a deleted one wrote a widget bound to a
  // field_id that no longer exists.
  //
  // NO tableId FILTER, deliberately. The three dispatch sites feed this event
  // from three different sources (FieldEditorModal's tableId prop, the grid's
  // brSourceId, RawDataPage's parsed activeId), and a mismatch in shape between
  // any of them and this designer's tableId prop makes a guard silently swallow
  // the refresh -- which is exactly the failure this listener existed to fix.
  // The filter was only ever an optimization; reloading this table's own fields
  // on someone else's schema edit costs one GET of a rare event, and buying back
  // that GET is not worth a refresh that fails invisibly.
  useEffect(() => {
    const onSchemaChanged = () => { reloadFields(); };
    window.addEventListener('edablo:schema-changed', onSchemaChanged);
    return () => window.removeEventListener('edablo:schema-changed', onSchemaChanged);
  }, [reloadFields]);

  // Belt and braces: refetch when a picker actually OPENS. The event path above
  // is an optimization that keeps the registry warm; this is the guarantee, and
  // it is the one that has to hold, because opening the picker is the moment the
  // user is looking at the list and deciding.
  //
  // invalidateTableSchema FIRST -- without it this "refetch" is a lie. reloadFields
  // reads through api/baserow's 30s promise cache, and a field created in ANOTHER
  // WINDOW dispatches no event in this one, so the cache stays warm and the picker
  // keeps serving the stale list it was already showing. That is exactly the bug
  // this effect was added to fix, and why adding the effect alone did not fix it.
  const pickerOpen = pickerY !== null || pickerTarget !== null || headerPickerY !== null;
  useEffect(() => {
    if (!pickerOpen) return;
    invalidateTableSchema(tableId);
    reloadFields();
  }, [pickerOpen, tableId, reloadFields]);

  // T51: a FORM designer has no row -- preview each field with its CONFIGURED
  // default (static / today / now) via the shared resolver, so the builder shows
  // exactly what the form will prefill. Recomputes live as defaults are edited;
  // parentRecord/currentUser stay empty here (no opening parent in the designer).
  const formDefaultRecord = useMemo(
    () => (isForm ? resolveFormDefaults({ ...headerWidgets, ...widgets }, schemaMap) : null),
    [isForm, headerWidgets, widgets, schemaMap]
  );
  useEffect(() => { if (isForm) setSampleRecord(formDefaultRecord || {}); }, [isForm, formDefaultRecord]);

  return {
    formDefaultRecord,
    reloadFields,
  };
}
