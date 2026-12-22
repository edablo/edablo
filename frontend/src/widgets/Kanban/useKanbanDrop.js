// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/useKanbanDrop.js - what a dropped card should do (T1479, action 3).
//
// `handleDragEnd` was 116 lines inside a 993-line component and it did two
// unrelated jobs in one breath: DECIDE what a drop means, and CARRY IT OUT.
// Deciding is arithmetic -- which cell, which slot, does the source sit above
// the target, is this column change also a lane change, is the lane even
// writable. Carrying out is setState, a PATCH, an undo entry and a toast.
//
// They are split here because only one of them can be tested. The decision is
// now `planDrop()`, a pure function returning a PLAN; the hook applies it. Every
// off-by-one in this file used to be reachable only by dragging a card in a
// browser, which is why the index arithmetic below carries comments explaining
// itself and had no test to keep it honest.
//
// The split is also the reason the plan is DATA and not a list of callbacks. A
// plan can be compared with an expected plan; a callback can only be run and
// hoped about. Everything the caller must do is a field: reorder, clear a sort
// override, patch, or nothing at all.
import { useCallback } from 'react';
import { rid } from './boardModel';
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';

/**
 * Decide what a drop means. Pure: reads only what it is given, writes nothing.
 *
 * @returns {{action: 'none'|'reorder'|'move', order: {ock: string, ids: string[]}|null,
 *            clearSortKey: string|null,
 *            patch: {payload: object, undoItems: object[], optStack: boolean,
 *                    optLane: boolean, newStack: ?string, newSwim: ?string,
 *                    rowId: (string|number)}|null}}
 */
export function planDrop({ event, hint, stackField, swimlaneField, twoD, board, cells, cellByOck, orderMap, colSort, svalOf }) {
  const NOTHING = { action: 'none', order: null, clearSortKey: null, patch: null };
  const { active, over } = event;
  if (!over || !stackField) return NOTHING;
  const fromOck = active?.data?.current?.fromOck;
  const fromColKey = active?.data?.current?.fromColKey;
  const fromLaneKey = active?.data?.current?.fromLaneKey;
  const row = active?.data?.current?.row;
  const rowId = rid(row);
  if (fromOck == null || rowId == null) return NOTHING;
  const overId = String(over.id);

  // Resolve the drop target cell + slot. Prefer the tracked hint (the exact
  // slot the placeholder showed); fall back to the raw over target. insertIndex
  // is in the rendered list (0..len): the precise gap to land in.
  let toCell = null;
  let insertIndex = -1;
  if (hint && cellByOck.has(hint.ock)) {
    toCell = cellByOck.get(hint.ock);
    insertIndex = hint.index;
  } else if (overId.startsWith('row:')) {
    for (const c of cells) { const i = c.rows.findIndex((r) => 'row:' + rid(r) === overId); if (i >= 0) { toCell = c; insertIndex = i; break; } }
  } else {
    toCell = cellByOck.get(overId) || null;
    if (toCell) insertIndex = toCell.rows.length;
  }
  if (!toCell || insertIndex < 0) return NOTHING;
  const toColKey = toCell.key;

  // Same cell -> manual reorder to the slot (per-user localStorage). Account
  // for removing the source first when it sits above the target.
  if (toCell.ock === fromOck) {
    const ids = toCell.rows.map((r) => String(rid(r)));
    const fromIdx = ids.indexOf(String(rowId));
    if (fromIdx < 0) return NOTHING;
    let target = insertIndex;
    if (fromIdx < target) target -= 1;
    target = Math.max(0, Math.min(target, ids.length - 1));
    if (fromIdx === target) return NOTHING;
    const next = [...ids];
    next.splice(fromIdx, 1);
    next.splice(target, 0, String(rowId));
    // Taking manual control of a sorted column turns its sort override off.
    return { action: 'reorder', order: { ock: fromOck, ids: next },
             clearSortKey: colSort[toColKey] ? toColKey : null, patch: null };
  }

  // Two-axis move (T16 S2). A column change writes the stack single-select; a
  // lane change writes the swimlane field, but ONLY when that field is itself a
  // single-select -- any other lane type stays read-only and the card snaps
  // back to its true lane on the echo. Both writes go out in ONE PATCH and one
  // undoStore step, so Ctrl+Z reverts the whole 2-D move at once. PATCH by
  // option TEXT (null clears -> Uncategorized); revert + toast on 422/403/net.
  const colChanged = toColKey !== fromColKey;
  const swimEditable = !!swimlaneField && swimlaneField.uidt === 'SingleSelect';
  const laneChanged = twoD && fromLaneKey !== toCell.laneKey;
  const payload = {};
  const undoItems = [];
  let optStack = false; let optLane = false;
  let newStack = null; let newSwim = null;

  if (colChanged) {
    newStack = toColKey === '__uncat__' ? null : toColKey.slice(4); // strip 'opt:'
    const oldStr = svalOf(row);
    const oldStack = oldStr === '' ? null : oldStr;
    if (newStack !== oldStack) {
      payload[stackField.title] = newStack;
      undoItems.push({ rowId, ft: stackField.title, oldVal: oldStack, newVal: newStack });
      optStack = true;
    }
  }
  if (laneChanged && swimEditable) {
    const laneSwim = new Map(board.lanes.map((l) => [l.key, l.swimVal]));
    newSwim = laneSwim.has(toCell.laneKey) ? (laneSwim.get(toCell.laneKey) ?? null) : null;
    const oldSwim = laneSwim.has(fromLaneKey) ? (laneSwim.get(fromLaneKey) ?? null) : null;
    if (newSwim !== oldSwim) {
      payload[swimlaneField.title] = newSwim;
      undoItems.push({ rowId, ft: swimlaneField.title, oldVal: oldSwim, newVal: newSwim });
      optLane = true;
    }
  }

  // Pin the manual slot in the TARGET cell (per-user) so the card lands exactly
  // where the placeholder showed -- now for empty-area drops too, not only drops
  // onto a card. Same lane only; a read-only cross-lane move snaps back anyway.
  let order = null;
  let clearSortKey = null;
  if (fromLaneKey === toCell.laneKey) {
    const ids = toCell.rows.map((r) => String(rid(r))).filter((id) => id !== String(rowId));
    const at = Math.max(0, Math.min(insertIndex, ids.length));
    ids.splice(at, 0, String(rowId));
    order = { ock: toCell.ock, ids };
    // A precise manual drop into a sorted target column turns its sort off.
    if (colSort[toColKey]) clearSortKey = toColKey;
  }

  return {
    action: 'move',
    order,
    clearSortKey,
    patch: Object.keys(payload).length ? { payload, undoItems, optStack, optLane, newStack, newSwim, rowId } : null,
  };
}

/**
 * The half that touches the world: state, the PATCH, undo and the toast.
 *
 * Kept deliberately thin. Everything it does is dictated by the plan, so a
 * question about behaviour is a question about planDrop() -- which can be
 * answered without a browser.
 */
// Destructured in the PARAMETER list, not in the body: that is the shape
// unreadParams() can read, so the guard can compare what the widget hands over
// with what this hook takes. A shape that cannot be measured gets no guard.
export function useKanbanDrop({
  stackField, swimlaneField, twoD, board, cells, cellByOck, orderMap, colSort,
  svalOf, saveOrder, saveColSort, setHint, setActiveRow, setMoves, setLaneMoves,
  pendingRef, dropHintRef, t, tableId, pageId, actionWidgetId, widgetId,
}) {

  return useCallback((e) => {
    const hint = dropHintRef.current;
    setActiveRow(null);
    setHint(null);
    const plan = planDrop({ event: e, hint, stackField, swimlaneField, twoD, board, cells, cellByOck, orderMap, colSort, svalOf });
    if (plan.action === 'none') return;

    if (plan.patch) {
      const { payload, undoItems, optStack, optLane, newStack, newSwim, rowId } = plan.patch;
      const k = String(rowId);
      pendingRef.current.add(k);
      if (optStack) setMoves((m) => ({ ...m, [k]: newStack }));
      if (optLane) setLaneMoves((m) => ({ ...m, [k]: newSwim }));
      patchBrRecord(tableId, rowId, payload, pageId, actionWidgetId || widgetId)
        .then(() => {
          pendingRef.current.delete(k);
          // tableId is stamped on each undo item here rather than in planDrop:
          // the plan describes the MOVE, and which table it lands in is the
          // caller's context, not part of the decision.
          undoStore.record(undoItems.map((u) => ({ ...u, tableId })), 'Move card',
                           { ctx: { pageId, widgetId: actionWidgetId || widgetId } });
        })
        .catch((errr) => {
          pendingRef.current.delete(k);
          if (optStack) setMoves((m) => { const n = { ...m }; delete n[k]; return n; });
          if (optLane) setLaneMoves((m) => { const n = { ...m }; delete n[k]; return n; });
          const msg = errr?.fieldErrors ? Object.values(errr.fieldErrors).join(' ') : (errr?.message || t('kanban.moveFailed'));
          showToast(msg);
        });
    }

    if (plan.order) saveOrder({ ...orderMap, [plan.order.ock]: plan.order.ids });
    if (plan.clearSortKey) { const ns = { ...colSort }; delete ns[plan.clearSortKey]; saveColSort(ns); }
  }, [stackField, swimlaneField, twoD, svalOf, board, cells, cellByOck, orderMap, saveOrder, colSort, saveColSort, setHint, setActiveRow, setMoves, setLaneMoves, pendingRef, dropHintRef, tableId, pageId, actionWidgetId, widgetId, t]);
}
