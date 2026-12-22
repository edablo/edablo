// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useCalendarDrag.js
// T1479 action (4), second Calendar seam: dragging an event chip to another day.
//
// One subject, and it was the largest thing still interleaved with the render:
// WHETHER a chip may be dragged at all, WHAT is currently in the air, and the
// optimistic PATCH that lands when it is dropped. Those three sat between the
// toolbar popovers and 350 lines of JSX, so the facts below were invisible even
// though every one of them is load-bearing.
//
//  * `canDrag` IS FIVE CONDITIONS, and two of them are about fingers, not size.
//    T711 took chip drag off phones because `touch-action:none` blocked the page
//    scroll and drag jitter PATCHed dates by accident; T1346 then found that a
//    viewport test is the wrong instrument for it -- an iPad is above `md` and
//    is still a finger -- so `isTouchUI()` stands BESIDE `useNarrowViewport()`,
//    not instead of it. Delete either and the bug comes back on one device class.
//  * THE MOVE IS OPTIMISTIC AND THE UNDO ENTRY IS NOT. The local row flips
//    before the request; the inverse is registered on `undoStore` only in
//    `.then`, i.e. after the write actually lands, and the `.catch` puts the old
//    value back. An undo entry recorded next to the optimistic flip would offer
//    to undo a move the server refused -- this is the same PATCH-then-register
//    contract `useCalendarWrites` and Kanban follow.
//  * ONLY THE DATE PREFIX MOVES. A datetime keeps its time-of-day: the regex
//    captures the `YYYY-MM-DD` prefix and re-attaches everything after it. A
//    plain date has an empty tail, so the same line covers both. T1804 S3 moved
//    this into `movedValue` because a RUN has two dates and the rule is one.
//  * A DROP ON THE ORIGIN DAY IS NOT A MOVE. `fromKey === targetKey` returns
//    BEFORE any request, so picking a chip up and putting it back writes nothing
//    and leaves no undo entry -- which is why the guard sits above the PATCH
//    rather than being left to the server to no-op. T1804 S3: the origin day is
//    the GRABBED SEGMENT, not the row's own date. For a point chip those are the
//    same thing; for a run they are not, and reading the row's date there would
//    turn a one-cell drag into a jump that also resizes the event.
//
// `rid` and `titleOf` come down as arguments because the render reads them too;
// `t` likewise, so the failure toast keeps the widget's own translations.

import { useState, useCallback } from 'react';
import useNarrowViewport from '../../hooks/useNarrowViewport';   // T711
import { isTouchUI } from '../../utils/touchUI';   // T1346
import useDndSensors from '../../hooks/useDndSensors';
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';
import { asStr, dayKey } from './constants';
import { clampEdge, daysBetween, shiftKey } from './spans';   // T1804 S3, S4
import { landingKeys } from './specialDays';   // T2050
import { DRAG_WRITE_TIMEOUT_MS } from './writeQueue';   // T2052

// T1804 S3. A spanning event is drawn once per day it covers, so the SAME row
// is registered as several draggables. dnd-kit keys a draggable by id, so each
// segment carries `<rowId>@<dayKey>` and a point chip keeps its bare id --
// the common path, and the one every calendar is on today, is byte-identical.
// The day half is not decoration: it says WHICH segment the pointer grabbed,
// and moving a run is a SHIFT relative to that day, not a jump to the drop day.
// Grab the Wednesday of a Mon-Fri event, drop it on Thursday, and the whole run
// moves one day -- it does not start on Thursday.
export const segmentId = (rowId, key) => `${rowId}@${key}`;
// T1804 S4. RESIZING is a different gesture from moving and therefore a different
// draggable, told apart by a PREFIX rather than by a flag on the same id. One id
// space, two grammars, and the prefix is what keeps `splitSegment` from reading a
// resize handle as a row whose id happens to contain '@'.
//   move:    `<rowId>`  or  `<rowId>@<dayKey>`
//   resize:  `resize:<edge>:<rowId>`      edge = 'start' | 'end'
// A resize does not need the grabbed day: the handle IS the edge, and the drop
// day is the new value for that edge outright. That is the difference from a
// move, where the drop is a shift and the grabbed day is what it is measured
// from.
export const RESIZE_PREFIX = 'resize:';
export const resizeId = (rowId, edge) => `${RESIZE_PREFIX}${edge}:${rowId}`;
/**
 * The ONE place an active drag id is read. Returns
 *   { kind: 'resize', edge, id }  or  { kind: 'move', id, key }
 * and never null: an id that is not a resize handle is a move, which is what it
 * was before either grammar existed.
 *
 * EXPORTED so the harness can call it. The dispatch used to be two helpers tried
 * in order inside handleDragEnd, and a gate could then only assert that one call
 * appeared before the other in the SOURCE -- which a disabled branch satisfies
 * just as well as a live one (measured: wrapping the resize call in `null && ...`
 * left every assertion green). A function that returns the decision can be asked
 * for it.
 */
export function parseDragId(v) {
  const s = String(v ?? '');
  if (s.startsWith(RESIZE_PREFIX)) {
    const rest = s.slice(RESIZE_PREFIX.length);
    const colon = rest.indexOf(':');
    const edge = colon < 0 ? '' : rest.slice(0, colon);
    if (edge === 'start' || edge === 'end') return { kind: 'resize', edge, id: rest.slice(colon + 1) };
  }
  const at = s.lastIndexOf('@');
  return at < 0 ? { kind: 'move', id: s, key: null }
                : { kind: 'move', id: s.slice(0, at), key: s.slice(at + 1) };
}

export default function useCalendarDrag({
  allowDragEdit, tableId, dateFieldId, endFieldId = null, pageId, widgetId, actionWidgetId,
  rows, setRows, rid, titleOf, t,
  isBlockedDay = null,   // T2050: (dayKey) -> true when a special day in 'block' mode refuses drops
  writeQueue = null,     // T2052: createWriteQueue() owned by the widget -- drag writes go out one at a time
  refetchSoft = null,    // T2052: re-read the window without blanking it (after a timed-out write)
}) {
  // Drag an event chip onto another day cell -> PATCH the date field. A datetime
  // keeps its time-of-day (only the YYYY-MM-DD prefix is swapped). Optimistic:
  // the local row value flips immediately; revert + toast on failure; the SSE
  // echo re-fetches the authoritative row either way.
  const narrowCal = useNarrowViewport(), canDrag = allowDragEdit !== false && !!tableId && dateFieldId != null && !narrowCal && !isTouchUI();   // T711: no chip drag on a phone (touch-action:none blocked scroll; jitter PATCHed dates); T1346: nor by FINGER on any viewport -- an iPad is above md and still a finger
  // T1812 (the maintainer 2026-09-25: multi-day events DO move by finger). `canDrag`
  // above is untouched and still refuses every finger -- that refusal is two
  // bug fixes, not a switch. Touch gets a SEPARATE permission with a separate
  // gesture: a 500 ms hold (useDndSensors `touchHold`), which is what answers
  // both T711 reasons -- the chip no longer needs `touch-action: none`, so the
  // page scrolls, and jitter cannot PATCH anything because nothing is lifted
  // until the finger has held still. CalendarChip narrows it to RUNS: a
  // single-day chip keeps "tap opens the record" (DOCS_mobile point 4).
  // The two flags are mutually exclusive by construction (one needs a finger UI,
  // the other refuses it), so a device is never offered both gestures.
  const touchDrag = allowDragEdit !== false && !!tableId && dateFieldId != null && (narrowCal || isTouchUI());
  const [dragRow, setDragRow] = useState(null);
  const sensors = useDndSensors({ touchHold: touchDrag });
  const handleDragStart = useCallback((ev) => {
    // T1804 S4: a RESIZE sets no dragRow, so the DragOverlay stays empty. The
    // overlay is the travelling clone of a whole event, and an edge being pulled
    // is not travelling -- showing a ghost chip under the cursor would say the
    // event is being moved, which is the other gesture.
    const d = parseDragId(ev.active.id);
    if (d.kind === 'resize') { setDragRow(null); return; }
    const row = (rows || []).find((r) => String(rid(r)) === d.id) || null;
    setDragRow(row);
  }, [rows]);
  // T1804 S3: ONLY THE DATE PREFIX MOVES, for BOTH dates. The regex captures
  // everything after `YYYY-MM-DD` and the new day is pasted in front of it, so a
  // datetime keeps its time-of-day and a plain date (no tail) takes the same
  // line. Returns null when the old value is not a date at all, which is the
  // signal to abandon the move rather than to write a guess.
  const movedValue = (oldVal, days) => {
    const oldStr = asStr(oldVal);
    const m = oldStr.match(/^(\d{4}-\d{2}-\d{2})(.*)$/);
    if (!m) return null;
    const k = shiftKey(m[1], days);
    return k ? k + m[2] : null;
  };

  // T2052: EVERY date write of a drag goes through the widget's queue. Parallel
  // writes to days that share a parent row collide in Baserow and were measured
  // at 8-33 s on wingtip; the 15 s request default then reported them as
  // failures and the chip jumped back, only to jump again when the write landed.
  // One at a time they cost what a single write costs. Without a queue (a host
  // that did not pass one) the write goes straight out, as before.
  const sendDate = (rowId, patch) => patchBrRecord(tableId, rowId, patch, pageId, actionWidgetId || widgetId, null,
    { timeoutMs: DRAG_WRITE_TIMEOUT_MS });
  const queueWrite = (rowId, patch, before) => (writeQueue
    ? writeQueue.enqueue(rowId, patch, before, sendDate)
    : sendDate(rowId, patch).then(() => ({ superseded: false, before, patch, stillPending: false })));
  // T2052: A TIMEOUT IS NOT A REFUSAL. The server may still apply the write, so
  // the chip stays where the user put it and the window is re-read later, when
  // the answer is known; reverting it now is the jump-back. And a failure of a
  // move that a NEWER drop of the same chip has already replaced is not the
  // user's last word -- the newer write decides. Both: no revert, no toast.
  const keepAfterFailure = (errr) => {
    if (errr?.isTimeout) { setTimeout(() => refetchSoft?.(), 20_000); return true; }
    return !!errr?.writeInfo?.stillPending;
  };

  const handleDragEnd = useCallback((ev) => {
    // T2050: one refusal for both gestures -- toast, and the caller returns
    // before any write. No undo entry, because nothing happened.
    const refuseLanding = (keys) => {
      if (!isBlockedDay || !keys.some((k) => isBlockedDay(k))) return false;
      showToast(t('calendar.specialDays.blocked'));
      return true;
    };
    setDragRow(null);
    const overId = ev.over?.id;
    if (!overId || !String(overId).startsWith('day:')) return;
    const targetKey = String(overId).slice(4);
    const dt = titleOf(dateFieldId);

    // T1804 S4: RESIZE -- one edge moves TO the drop day; the other stays put.
    // Handled before the move path rather than inside it, because the two share
    // only "something was dropped on a day" and nothing else: no shift, no
    // grabbed day, one field written instead of two.
    const drag = parseDragId(ev.active.id);
    const rz = drag.kind === 'resize' ? drag : null;
    if (rz) {
      const etr = endFieldId != null ? titleOf(endFieldId) : null;
      const rrow = (rows || []).find((r) => String(rid(r)) === rz.id);
      if (!dt || !etr || !rrow) return;
      const rRowId = rid(rrow);
      const startK = dayKey(rrow[dt]);
      const endK = dayKey(rrow[etr]) || startK;   // a row with no end yet is a one-day run
      if (!startK) return;
      // The clamp rule lives in spans.js as a pure function, so it can be tested
      // by calling it rather than by reading this file -- see clampEdge for why
      // it clamps instead of refusing or swapping.
      const wantK = clampEdge(rz.edge, targetKey, startK, endK);
      if (!wantK) return;
      const ft = rz.edge === 'start' ? dt : etr;
      const cur = rrow[ft];
      if (dayKey(cur) === wantK) return;   // the edge did not actually move
      if (refuseLanding([wantK])) return;   // T2050
      // Keep the time-of-day: the same prefix rule the move path uses. An end
      // field that is EMPTY has no tail to keep, so the bare day is written and
      // a point row becomes a run -- which is how a run gets created at all,
      // there being no other way to set an end from the grid.
      const curStr = asStr(cur);
      const tail = curStr.match(/^\d{4}-\d{2}-\d{2}(.*)$/);
      const nextVal = tail ? wantK + tail[1] : wantK;
      setRows((prev) => prev ? prev.map((r) => (rid(r) === rRowId ? { ...r, [ft]: nextVal } : r)) : prev);
      queueWrite(rRowId, { [ft]: nextVal }, { [ft]: cur })
        .then((done) => {
          if (done.superseded) return;   // T2052: a newer drop of this chip carries the change and its undo
          undoStore.record([{ tableId, rowId: rRowId, ft, oldVal: asStr(done.before[ft]) || null, newVal: done.patch[ft] }],
            'Resize event', { ctx: { pageId, widgetId: actionWidgetId || widgetId } });
        })
        .catch((errr) => {
          if (keepAfterFailure(errr)) return;   // T2052
          const back = errr?.writeInfo?.before || { [ft]: cur };
          setRows((prev) => prev ? prev.map((r) => (rid(r) === rRowId ? { ...r, ...back } : r)) : prev);
          const msg = errr?.fieldErrors ? Object.values(errr.fieldErrors).join(' ') : (errr?.message || t('calendar.loadFailed'));
          showToast(msg);
        });
      return;
    }

    const { id, key: grabbedKey } = drag;
    const row = (rows || []).find((r) => String(rid(r)) === id);
    if (!dt || !row) return;
    const rowId = rid(row);
    const oldVal = row[dt];

    // WHICH DAY DID THE POINTER LEAVE FROM. For a point chip that is its own
    // date, and the whole path below then reduces to the pre-T1804 behaviour. For
    // a segment it is the day that segment was drawn in -- so the run moves by
    // the distance the pointer travelled, not to wherever the drop landed.
    const fromKey = grabbedKey || dayKey(oldVal);
    if (!fromKey || fromKey === targetKey) return;   // a drop on the origin day is not a move
    const days = daysBetween(fromKey, targetKey);
    if (days === null || days === 0) return;

    const et = endFieldId != null ? titleOf(endFieldId) : null;
    const hasSpan = !!et && !!dayKey(row[et]);
    const newVal = movedValue(oldVal, days);
    if (newVal === null) return;
    // BOTH ENDS MOVE OR NEITHER DOES. Shifting the start and leaving the end
    // would silently change the run's LENGTH -- the failure S2 refused to risk by
    // disabling the drag at all. If the end is unreadable the move is abandoned
    // here, because half of it is worse than none of it.
    const oldEnd = hasSpan ? row[et] : null;
    const newEnd = hasSpan ? movedValue(oldEnd, days) : null;
    if (hasSpan && newEnd === null) return;
    // T2050: refused BEFORE the optimistic flip, so nothing moves and nothing is
    // written; landingKeys says which days count (the ends of a run, not every day).
    if (refuseLanding(landingKeys({ kind: 'move', targetKey, fromKey,
      startKey: dayKey(oldVal), endKey: hasSpan ? dayKey(row[et]) : null }))) return;

    const patch = hasSpan ? { [dt]: newVal, [et]: newEnd } : { [dt]: newVal };
    setRows((prev) => prev ? prev.map((r) => (rid(r) === rowId ? { ...r, ...patch } : r)) : prev);
    const before = hasSpan ? { [dt]: oldVal, [et]: oldEnd } : { [dt]: oldVal };
    queueWrite(rowId, patch, before)
      .then((done) => {
        // T2052: superseded = this chip was dropped again before its write went
        // out; the newer write carries both the move and the undo entry.
        if (done.superseded) return;
        // One undo entry per field, in ONE record() call: undoing a move of a
        // run has to put both ends back together, and two separate calls would
        // let a user undo half a move. `done.before` is the value from before the
        // FIRST of a coalesced burst, so one undo returns the chip to where it was
        // picked up.
        const entries = [{ tableId, rowId, ft: dt, oldVal: asStr(done.before[dt]) || null, newVal: done.patch[dt] }];
        if (hasSpan) entries.push({ tableId, rowId, ft: et, oldVal: asStr(done.before[et]) || null, newVal: done.patch[et] });
        undoStore.record(entries, 'Move event', { ctx: { pageId, widgetId: actionWidgetId || widgetId } });
      })
      .catch((errr) => {
        if (keepAfterFailure(errr)) return;   // T2052: a timeout is not a refusal
        const back = errr?.writeInfo?.before || before;
        setRows((prev) => prev ? prev.map((r) => (rid(r) === rowId
          ? { ...r, ...back } : r)) : prev);
        const msg = errr?.fieldErrors ? Object.values(errr.fieldErrors).join(' ') : (errr?.message || t('calendar.loadFailed'));
        showToast(msg);
      });
  }, [rows, dateFieldId, endFieldId, titleOf, tableId, pageId, actionWidgetId, widgetId, t, isBlockedDay, writeQueue, refetchSoft]);

  // `onDragCancel` used to be an inline `() => setDragRow(null)` in the JSX. It
  // stays a separate callback rather than being folded into `handleDragEnd`,
  // because a CANCEL must clear the overlay WITHOUT running the drop path: the
  // guards below `setDragRow(null)` in `handleDragEnd` all read `ev.over`, which
  // a cancel does not have.
  const clearDrag = useCallback(() => setDragRow(null), []);

  // T1804 S4: resizing needs everything dragging needs AND an end field to write
  // into. Without one there is no second date, so an edge handle would be a
  // control the renderer cannot honour -- the empty window this ticket keeps
  // refusing. It is derived here, beside canDrag, so the two can never disagree.
  const canResize = canDrag && endFieldId != null && titleOf(endFieldId) != null;
  // T1812: the finger twin, with the same end-field condition for the same reason.
  const touchResize = touchDrag && endFieldId != null && titleOf(endFieldId) != null;
  // A day cell accepts a drop under either gesture; with neither there is nothing to drop.
  const canDrop = canDrag || touchDrag;

  return { canDrag, canResize, touchDrag, touchResize, canDrop, dragRow, sensors, handleDragStart, handleDragEnd, clearDrag };
}
