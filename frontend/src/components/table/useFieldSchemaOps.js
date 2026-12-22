// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useFieldSchemaOps.js — D4 column-header schema operations
// (T216, S7 finish — extracted verbatim from TableGrid): Insert Left/Right,
// trailing "+ Add field", Duplicate (with the T136 S5 schema-undo session) and
// "Filter by this field", plus the FieldEditorModal onSaved handler (move the
// new field next to its anchor, then reveal+flash it). All gate-checks live
// here so downstream just checks null vs function. Contains no React hooks —
// the "use" prefix is kept for naming consistency with its siblings.
import { apiGet, apiPost, apiPatch, schemaMutationHeaders } from '../../api/client';
import { registerSchemaUndo } from '../../state/schemaUndo';
import { showToast } from '../../utils/toast';
import { genId } from '../FilterControl/utils';

const _parseNumId = (fid) => { const n = parseInt(String(fid).split('_')[1], 10); return isNaN(n) ? null : n; };

export function useFieldSchemaOps({
  canEditSchema, canBrowseRaw, brSourceId,
  userFilterButton, freezePrimaryCol,
  setInsertTarget, setFieldEditor, setColSettings,
  duplicateFieldPrompt, setDuplicateFieldPrompt,
  setUserConditions, setFilterPanelOpen,
  insertTarget, widgetColConfigRef, revealNewColumn,
  onColVisibilityChange = null,
}) {
  const d4InsertLeft = (canEditSchema && brSourceId) ? (fid) => {
    setInsertTarget({ fieldId: fid, side: 'left' });
    setFieldEditor({ fid: null, del: false });
    setColSettings(null);
  } : null;

  const d4InsertRight = (canEditSchema && brSourceId) ? (fid) => {
    setInsertTarget({ fieldId: fid, side: 'right' });
    setFieldEditor({ fid: null, del: false });
    setColSettings(null);
  } : null;

  // Trailing "+" column (Raw Data, addFieldColumn flag) → create a field at the
  // END of the table. No insertTarget, so onSaved skips the reorder/move step.
  const onAddFieldEnd = (canEditSchema && brSourceId) ? () => {
    setInsertTarget(null);
    setFieldEditor({ fid: null, del: false });
  } : null;

  const d4Duplicate = (canEditSchema && brSourceId) ? async (fid) => {
    setColSettings(null);
    const numId = _parseNumId(fid);
    if (!numId) return;
    try {
      const fieldData = await apiGet(`/api/raw/tables/${brSourceId}/fields/${numId}`);
      const fname = fieldData.name || 'Field';
      setDuplicateFieldPrompt({ fieldId: numId, fieldName: fname, suggestedName: fname + ' copy' });
    } catch (e) {
      showToast(e?.message || 'Could not load field');
    }
  } : null;

  const doFieldDuplicate = async (duplicateData, customName) => {
    if (!duplicateFieldPrompt) return false;
    const { fieldId, fieldName } = duplicateFieldPrompt;
    try {
      // T136 S5: tag the mutation with the per-tab schema-undo session (the
      // backend forwards it to Baserow as ClientSessionId) and register a
      // native undo/redo step via the shared registerSchemaUndo helper -- undo
      // trashes the copy (incl. PG-copied data); redo restores it from trash.
      const created = await apiPost(`/api/raw/tables/${brSourceId}/fields/${fieldId}/duplicate`, {
        duplicate_data: duplicateData,
        name: customName,
      }, { noOfflineReport: true, headers: schemaMutationHeaders() });
      setDuplicateFieldPrompt(null);
      window.dispatchEvent(new CustomEvent('edablo:schema-changed', { detail: { tableId: brSourceId } }));
      registerSchemaUndo(brSourceId, `Duplicate field "${fieldName || created?.name || 'field'}"`);
      showToast('Field duplicated', 'success');
      // Reveal + flash the copy (lands right after the original) — same as Insert.
      revealNewColumn(created?.id ? 'field_' + created.id : null);
      return true;
    } catch (e) {
      showToast(e?.message || 'Duplicate failed');
      return false;
    }
  };

  // E18-S6: "Filter by this field" mirrors the widget's user-filter capability
  // (userFilterButton). In Raw Data (freezePrimaryCol) the browsing owner keeps it
  // via canBrowseRaw. NOT gated on canBrowseRaw alone — that is owner-global (always
  // true for owner) and would force the item onto normal widgets with user filtering off.
  const d4CreateFilter = (userFilterButton || (canBrowseRaw && freezePrimaryCol)) ? (fid) => {
    setColSettings(null);
    const cond = { id: genId(), field: fid, operator: 'contains', value: '' };
    setUserConditions(prev => {
      const cur = prev?.conditions?.length ? prev : { logicalOperator: 'and', conditions: [] };
      return { ...cur, conditions: [...cur.conditions, cond] };
    });
    setFilterPanelOpen(true);
  } : null;

  // T781: a field created from inside a WIDGET is absent from that view's
  // colOrder -- and useTableData.buildColumns renders NOTHING outside a
  // non-empty colOrder. Without this the new field exists in the table and is
  // invisible in the widget that just created it. Same write path the header
  // "+" reveal uses, and visibility + order travel in ONE call because the
  // canvas writers merge each patch onto a config snapshot taken from props.
  //
  // Three shapes, three answers:
  //   colOrder non-empty        -> insert at the anchor (Insert left/right) or
  //                                append (trailing "+ New field").
  //   colOrder empty, columns   -> visibility only; the effective order is
  //   non-empty                    Object.keys(columns), which the new entry
  //                                joins at the end.
  //   both empty                -> write NOTHING. The grid opens on the live
  //                                schema, so the field already shows -- and a
  //                                lone columns entry would collapse the table
  //                                to that single column.
  const _placeNewColumn = (newColId, anchorFid, side) => {
    if (!newColId || !onColVisibilityChange) return;
    const cfg = widgetColConfigRef.current ?? {};
    const order = Array.isArray(cfg.colOrder) ? cfg.colOrder : [];
    if (order.length) {
      if (order.includes(newColId)) return;
      const xi = anchorFid ? order.indexOf(anchorFid) : -1;
      const at = xi < 0 ? order.length : (side === 'left' ? xi : xi + 1);
      onColVisibilityChange(newColId, true, {
        colOrder: [...order.slice(0, at), newColId, ...order.slice(at)],
      });
      return;
    }
    if (Object.keys(cfg.columns ?? {}).length) onColVisibilityChange(newColId, true);
  };

  // FieldEditorModal onSaved (moved from the JSX verbatim).
  const handleFieldEditorSaved = async (_res) => {
    const newColId = _res?.id ? 'field_' + _res.id : null;
    // D4 Insert Left/Right: after create, move the new field next to the target.
    if (insertTarget && _res?.id) {
      // Position relative to the clicked column AS DISPLAYED (the view's
      // column order), then let the server place the new field's PG order
      // right after that anchor — sanitizeRawView shows a new field right
      // after its PG predecessor's displayed position, so the two agree.
      // RIGHT: anchor = the clicked column. LEFT: anchor = the column shown
      // immediately BEFORE the clicked one (or the very front if it is first).
      const targetNum = _parseNumId(insertTarget.fieldId);
      let moveBody;
      if (insertTarget.side === 'right') {
        moveBody = { after_field_id: targetNum };
      } else {
        const order = widgetColConfigRef.current?.colOrder
          || Object.keys(widgetColConfigRef.current?.columns ?? {});
        const xi = order.indexOf(insertTarget.fieldId);
        const predNum = xi > 0 ? _parseNumId(order[xi - 1]) : null;
        moveBody = predNum != null ? { after_field_id: predNum } : { before_id: targetNum };
      }
      try {
        await apiPatch(`/api/raw/tables/${brSourceId}/fields/${_res.id}/move`, moveBody);
        window.dispatchEvent(new CustomEvent('edablo:schema-changed',
          { detail: { tableId: brSourceId } }));
      } catch(e) {
        showToast('Field created — reorder failed: ' + (e?.message || ''));
      }
    }
    // T781: give the new field a slot in the view's column order (no-op in Raw
    // Data, which wires no onColVisibilityChange here). Reads insertTarget, so
    // it has to run BEFORE the reset below.
    _placeNewColumn(newColId, insertTarget?.fieldId ?? null, insertTarget?.side ?? null);
    setInsertTarget(null);
    // Reveal + flash the new column wherever it landed — next to the
    // clicked column for Insert left/right, end of the table for "+ Add field".
    revealNewColumn(newColId);
  };

  return {
    d4InsertLeft, d4InsertRight, onAddFieldEnd,
    d4Duplicate, doFieldDuplicate, d4CreateFilter,
    handleFieldEditorSaved,
  };
}
