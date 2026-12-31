// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useCardActions.js -- T1836: carry out a card quick action.
//
// utils/cardActions.js DECIDES (which field, which value, is it a no-op); this
// hook does the four things that touch the world, in the order the Kanban drop
// does them (useKanbanDrop): optimistic value -> PATCH with the widget's
// identity -> undo step with the same identity (DoD point 9) -> toast. On a
// refusal (422 / 403 / network) the optimistic value is dropped and the
// server's words are shown.
//
// PERMISSION: an action exists for a viewer only when the target field may be
// WRITTEN by them -- canEditByRoles(field.editRoles), the same front mirror the
// grid cell and the record form use, over a schema enriched with field_meta
// (useTableData / useSchemaThenRows both run applyFieldMeta). No permission ->
// the side reads as "no action": no gesture, no button. The server stays the
// authority (_reject_hidden_write refuses the PATCH regardless).
//
// UNDO, ONE STEP FOR TWO DOORS: the toast's Undo and Ctrl+Z call the SAME
// closure, guarded by `applied`. Clicking Undo in the toast therefore leaves an
// entry on the global stack whose undo is a no-op instead of a second revert;
// the alternative -- the toast calling undoStore.undo() -- would revert
// whatever is NEWEST on the stack, which after any later edit is not this.
//
// OPTIMISTIC VALUES are an overlay keyed by row id ({rid: {title: value}}),
// merged by `rowOf(row)` at render. An entry is dropped when the widget's rows
// change after its PATCH settled -- i.e. when the SSE echo's refetch has
// brought the server's value, which is also when a card that no longer matches
// the view's filter leaves the list.
import { useState, useRef, useEffect, useCallback, useMemo } from 'react';
import { patchBrRecord } from '../api/baserow';
import { undoStore } from '../state/undoStore';
import { canEditByRoles, canPressButton } from '../utils/roles';
import { useAuth } from '../context/AuthContext';
import { normalizeCardActions, actionFieldOk, isOpenAction, planCardAction, actionLabel, shownText } from '../utils/cardActions';
import useOpenRecord from './useOpenRecord';

// One import for a widget: the hook, the wrapper it feeds, and the column list
// a narrowed fetch must include. Re-exported rather than merged so each file
// keeps one job (the component has JSX, the model has no React at all).
export { default as CardQuickActions } from '../components/CardQuickActions';
export { cardActionFieldIds } from '../utils/cardActions';

const rid = (row) => (row ? (row.Id ?? row.id) : null);

export default function useCardActions({ config, schemaMap, tableId, pageId = null, widgetId = null, enabled = true, rows = null }) {
  const openRecord = useOpenRecord();
  const { user } = useAuth();   // the VIEWING user: View-As previews the read-only state, as in a table cell
  const cfg = useMemo(() => normalizeCardActions(config), [config]);
  const [over, setOver] = useState({});
  const settledRef = useRef(new Set());

  // The rows changed: anything already confirmed by the server is now carried by
  // the rows themselves, so its overlay can go. Pending writes stay overlaid --
  // a refetch caused by somebody else's edit must not flash the old value back.
  useEffect(() => {
    if (!settledRef.current.size) return;
    const done = settledRef.current;
    settledRef.current = new Set();
    setOver((o) => {
      const n = { ...o };
      done.forEach((k) => { delete n[k]; });
      return n;
    });
  }, [rows]);

  // Recomputed every render on purpose: some callers hold the schema in a REF
  // (ListView's schemaMapRef), whose object can fill in without a new identity,
  // so a memo keyed on it would keep answering "no such field" after load.
  const resolve = (a) => {
    if (!enabled || !a || !tableId) return null;
    // T2396: opens a form / this record. Nothing to check here: the server judges
    // the submit (widget_context.bound) and every field edit on the record.
    // T2699: a form action may name the roles that may add there, like a button.
    if (isOpenAction(a) && !canPressButton(a, user)) return null;
    if (isOpenAction(a)) return { ...a, field: null, text: actionLabel(a, null), shown: shownText(a, null) };
    const field = schemaMap ? schemaMap[a.fieldId] : null;
    if (!actionFieldOk(a, field)) return null;
    if (!canEditByRoles(field.editRoles, user)) return null;
    // The day is written only by a viewer who may write it; without that right the action still sets its value.
    const day = a.todayFieldId && schemaMap ? schemaMap[a.todayFieldId] : null;
    const todayField = day && canEditByRoles(day.editRoles, user) ? day : null;
    return { ...a, field, todayField, text: actionLabel(a, field), shown: shownText(a, field) };   // text = aria/toast, shown = on the button
  };
  const left = resolve(cfg.left);
  const right = resolve(cfg.right);

  const rowOf = useCallback((row) => {
    const k = rid(row);
    const o = k != null ? over[String(k)] : null;
    return o ? { ...row, ...o } : row;
  }, [over]);

  const put = useCallback((k, vals) => setOver((o) => ({ ...o, [k]: { ...(o[k] || {}), ...vals } })), []);
  const drop = useCallback((k) => setOver((o) => { if (!o[k]) return o; const n = { ...o }; delete n[k]; return n; }), []);

  // `run` resolves to true when the write landed, false otherwise -- the card
  // uses it to decide whether to settle back with or without the new value.
  const run = useCallback((action, row, choice = null) => {
    if (!action || !row) return Promise.resolve(false);
    if (action.type === 'form') {
      window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail: {
        tableId: action.tableId, formId: action.formId, pageId, widgetId,
        parentCtx: { tableId: String(tableId), rowId: rid(row) } } }));
      return Promise.resolve(false);
    }
    if (action.type === 'open') {
      openRecord({ tableId, rowId: rid(row), pageId, widgetId, layoutId: action.recordLayoutId });
      return Promise.resolve(false);
    }
    const shown = rowOf(row);
    const plan = planCardAction({ action, field: action.field, row: shown, choice, todayField: action.todayField });
    if (!plan) return Promise.resolve(false);
    const rowId = rid(row);
    const k = String(rowId);
    put(k, plan.payload);
    const write = (vals) => patchBrRecord(tableId, rowId, vals, pageId, widgetId);
    return write(plan.payload).then(() => {
      settledRef.current.add(k);
      let applied = true;
      const undo = () => {
        if (!applied) return undefined;
        applied = false;
        put(k, plan.before);
        return write(plan.before).then(() => { settledRef.current.add(k); })
          .catch((e) => { applied = true; put(k, plan.payload); throw e; });
      };
      const redo = () => {
        if (applied) return undefined;
        applied = true;
        put(k, plan.payload);
        return write(plan.payload).then(() => { settledRef.current.add(k); })
          .catch((e) => { applied = false; put(k, plan.before); throw e; });
      };
      undoStore.recordAction({ undo, redo, label: action.text || 'Card action', op: 'cell' });
      window.dispatchEvent(new CustomEvent('edablo:toast', { detail: {
        message: action.text || 'Done', type: 'info', group: 'undo',
        action: { label: 'Undo', run: undo, failMessage: 'Could not undo' },
      } }));
      return true;
    }).catch((err) => {
      drop(k);
      const msg = err?.fieldErrors ? Object.values(err.fieldErrors).join(' ') : (err?.message || 'Could not save');
      window.dispatchEvent(new CustomEvent('edablo:toast', { detail: { message: msg, type: 'error' } }));
      return false;
    });
  }, [rowOf, put, drop, tableId, pageId, widgetId, openRecord]);

  // T2663: a button that would change nothing ("Done" on a done card) is shown as switched off.
  const idle = (a, row) => a.type === 'set' && !planCardAction({ action: a, field: a.field, row: rowOf(row) });

  return { left, right, buttons: cfg.buttons, any: !!(left || right), run, rowOf, idle };
}
