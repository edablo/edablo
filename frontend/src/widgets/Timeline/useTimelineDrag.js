// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/useTimelineDrag.js -- the bar gestures, split out of index.jsx
// in T1322 (the file was at the 900-line cap): move, resize end, resize start
// (T1322), with the optimistic overrides, the in-flight guard, the live preview,
// edge auto-scroll (T1318 / KL-211), the T1319 cascade and the undo entries.
// Owns its state; index.jsx renders what it returns. Inputs are the widget's
// resolved titles and refs -- the hook never reads config on its own.
import { useState, useRef, useCallback } from 'react';
import { patchBrRecord, timelineShift } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';
import startPointerDrag from '../../utils/pointerDrag';   // T1577: one drag primitive, not four copies
import { WINDOW_BUCKETS, dayDiff, startOfBucket, addBuckets, windowDays, shiftDateString } from './timelineMath';
import { chainFrom, dependentsToShift } from './dependencyGraph';

const pad2 = (n) => String(n).padStart(2, '0');
const ymd  = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

// `ctxRef.current` = { tableId, pageId, widgetId, startTitle, endTitle,
// dependsTitle, cascadeMode, succ, bars, winDays, plotRef, anchorRef, zoomRef,
// setAnchor, allowDragEdit } -- filled by the widget every render, read at
// gesture time. A ref, because `bars` is computed FROM this hook's `moves`, so
// the values cannot be passed on the way in.
export default function useTimelineDrag(ctxRef) {
  // S4 drag-edit: optimistic date overrides (rowId -> {start,end}), in-flight
  // PATCH guard (a racing SSE refetch must not snap the bar back), live drag
  // preview, and a click-suppressor so a finished drag does not also open the
  // record. Pattern mirrors the Kanban drop handler.
  const [moves, setMoves] = useState({});
  const [dragPrev, setDragPrev] = useState(null);          // {rowId, mode, dayDelta, chain, cascade}
  const pendingRef = useRef(new Set());
  const dragRef = useRef(null);
  const suppressClickRef = useRef(false);

  // --- S4 drag-edit: bar drag = move (PATCH start [+end]), right-edge drag =
  // resize (PATCH end, clamped to >= start). Optimistic move + one undoStore
  // step per gesture; 422/403/net -> revert + toast (Kanban drop pattern).
  const commitDrag = useCallback((d) => {
    const { tableId, pageId, widgetId, startTitle, endTitle, dependsTitle, cascadeMode, succ, bars, anchorRef, zoomRef, setAnchor, t } = ctxRef.current;
    const tr = (k, o) => (typeof t === 'function' ? t(k, o) : k);
    const { b, mode, dayDelta } = d;
    const row = b.row;
    const rowId = row?.Id ?? row?.id;
    if (rowId == null || !startTitle) return;
    const k = String(rowId);
    const rawStart = row[startTitle];
    const rawEnd = endTitle ? row[endTitle] : null;
    const hasEnd = rawEnd != null && String(rawEnd) !== '';
    const payload = {};
    const undoItems = [];
    let newStartD = b.start, newEndD = b.end;

    if (mode === 'move') {
      const ns = shiftDateString(rawStart, dayDelta);
      if (ns == null) return;
      payload[startTitle] = ns;
      undoItems.push({ tableId, rowId, ft: startTitle, oldVal: rawStart, newVal: ns });
      newStartD = new Date(b.start.getFullYear(), b.start.getMonth(), b.start.getDate() + dayDelta);
      if (endTitle && hasEnd && b.end) {
        const ne = shiftDateString(rawEnd, dayDelta);
        if (ne != null) {
          payload[endTitle] = ne;
          undoItems.push({ tableId, rowId, ft: endTitle, oldVal: rawEnd, newVal: ne });
          newEndD = new Date(b.end.getFullYear(), b.end.getMonth(), b.end.getDate() + dayDelta);
        }
      }
    } else if (mode === 'resize-start') {
      // T1322: the LEFT edge -- Start moves, End stays; never past the end.
      let nsD = new Date(b.start.getFullYear(), b.start.getMonth(), b.start.getDate() + dayDelta);
      const capD = b.end || b.start;
      if (nsD.getTime() > capD.getTime()) nsD = capD;
      const ns = shiftDateString(rawStart, dayDiff(b.start, nsD));
      if (ns == null || String(ns) === String(rawStart)) return;
      payload[startTitle] = ns;
      undoItems.push({ tableId, rowId, ft: startTitle, oldVal: rawStart, newVal: ns });
      newStartD = nsD;
    } else {
      if (!endTitle) return;
      const baseD = b.end || b.start;
      let neD = new Date(baseD.getFullYear(), baseD.getMonth(), baseD.getDate() + dayDelta);
      if (neD.getTime() < b.start.getTime()) neD = b.start;   // never end before start
      // Existing end keeps its time/zone suffix (shift its own string); a bar
      // that had no end gets a plain local Y-M-D (nothing to preserve).
      const ne = (hasEnd && b.end) ? (shiftDateString(rawEnd, dayDiff(b.end, neD)) ?? ymd(neD)) : ymd(neD);
      if (hasEnd && String(ne) === String(rawEnd)) return;    // no-op resize
      payload[endTitle] = ne;
      undoItems.push({ tableId, rowId, ft: endTitle, oldVal: hasEnd ? rawEnd : null, newVal: ne });
      newEndD = neD;
    }

    if (!Object.keys(payload).length) return;
    // T1319: the ladder. Dependents shift by the change in the root's END
    // (finish-to-start): the whole delta on a move, the end delta on a resize.
    const shiftDays = mode === 'move' ? dayDelta : (mode === 'resize-start' ? 0 : dayDiff(b.end || b.start, newEndD));
    const chain = (dependsTitle && cascadeMode !== 'off') ? dependentsToShift(succ, k, shiftDays, cascadeMode) : [];
    if (chain.length) {
      const byId = new Map(bars.map((x) => [String(x.row.Id ?? x.row.id), x]));
      pendingRef.current.add(k);
      for (const id of chain) pendingRef.current.add(id);
      setMoves((m) => {
        const n = { ...m, [k]: { start: newStartD, end: newEndD } };
        for (const id of chain) { const x = byId.get(id); if (x) n[id] = { start: addDays(x.start, shiftDays), end: x.end ? addDays(x.end, shiftDays) : null }; }
        return n;
      });
      const clear = () => { pendingRef.current.delete(k); for (const id of chain) pendingRef.current.delete(id); };
      timelineShift(tableId, { rowId, days: shiftDays, mode: cascadeMode, startField: startTitle, endField: endTitle || null, dependsField: dependsTitle, rootPatch: payload }, pageId, widgetId)
        .then((res) => {
          clear();
          const items = (res?.changed || []).map((c) => ({ tableId, rowId: c.rowId, ft: c.field, oldVal: c.old, newVal: c.new }));
          const n = Number(res?.dependents) || 0;
          // T1269: a multi-row undo replays as ONE bulk-patch, and the per-widget
          // op gate refuses a request that does not say which widget it comes
          // from -- so the entry carries its origin (measured: 403 without it).
          undoStore.record(items.length ? items : undoItems, n ? `Move timeline chain (${n + 1})` : (mode === 'move' ? 'Move timeline bar' : 'Resize timeline bar'),
            { ctx: { pageId, widgetId: widgetId } });   // record() reads meta.ctx
          if (n) showToast(tr('timeline.movedDependents', { count: n }), 'success');
        })
        .catch((errr) => {
          clear();
          setMoves((m) => { const n = { ...m }; delete n[k]; for (const id of chain) delete n[id]; return n; });
          const msg = errr?.fieldErrors ? Object.values(errr.fieldErrors).join(' ') : (errr?.message || tr('timeline.rescheduleFailed'));
          showToast(msg);
        });
      return;
    }
    pendingRef.current.add(k);
    setMoves((m) => ({ ...m, [k]: { start: newStartD, end: newEndD } }));
    // T1318: a bar dropped past the window must not vanish -- if its new span
    // lies entirely outside the window, move the window to its start.
    {
      const z = zoomRef.current;
      const ws = startOfBucket(z, anchorRef.current);
      const we = addBuckets(z, ws, ctxRef.current.count ?? WINDOW_BUCKETS[z] ?? 8);   // T711: the NARROW count (T1323), not the desktop one
      const eIncl = newEndD || newStartD;
      if (eIncl.getTime() < ws.getTime() || newStartD.getTime() >= we.getTime()) setAnchor(startOfBucket(z, newStartD));
    }
    patchBrRecord(tableId, rowId, payload, pageId, widgetId)
      .then(() => {
        pendingRef.current.delete(k);
        undoStore.record(undoItems, mode === 'move' ? 'Move timeline bar' : 'Resize timeline bar',
          { ctx: { pageId, widgetId } });
      })
      .catch((errr) => {
        pendingRef.current.delete(k);
        setMoves((m) => { const n = { ...m }; delete n[k]; return n; });
        const msg = errr?.fieldErrors ? Object.values(errr.fieldErrors).join(' ') : (errr?.message || tr('timeline.rescheduleFailed'));
        showToast(msg);
      });
  }, [ctxRef]);

  const beginDrag = useCallback((e, b, mode) => {
    const { allowDragEdit, winDays, plotRef, anchorRef, zoomRef, setAnchor, dependsTitle, cascadeMode, succ } = ctxRef.current;
    if (!allowDragEdit || (e.button != null && e.button !== 0)) return;   // T1323: Pointer Events -- a finger reports button 0 too
    if (e.pointerType === 'touch') return;   // T711: no drag by finger -- a 3 px jitter re-dated a bar; the tap still opens the record
    const rowId = String(b.row?.Id ?? b.row?.id ?? '');
    if (!rowId) return;
    const width = plotRef.current?.getBoundingClientRect()?.width || 0;
    if (!width || !winDays) return;
    e.preventDefault();
    e.stopPropagation();
    const chain = (dependsTitle && cascadeMode !== 'off') ? chainFrom(succ, rowId) : [];   // T1319: previewed with the root
    const drag = { rowId, mode, b, chain, pxPerDay: width / winDays, startX: e.clientX, lastX: e.clientX, dayDelta: 0, shiftDays: 0, moved: false, raf: 0,
      lastShift: performance.now() };   // first scroll waits one EDGE_MS: a short drag from inside the zone never scrolls, a held pointer does
    dragRef.current = drag;
    // dayDelta = pointer travel in days + days the WINDOW moved under the pointer
    const recompute = () => {
      const dd = Math.round((drag.lastX - drag.startX) / drag.pxPerDay) + drag.shiftDays;
      if (dd !== drag.dayDelta) {
        drag.dayDelta = dd;
        setDragPrev({ rowId: drag.rowId, mode: drag.mode, dayDelta: dd, chain: drag.chain, cascade: cascadeMode });
      }
    };
    const onMove = (ev) => {
      drag.lastX = ev.clientX;
      if (Math.abs(ev.clientX - drag.startX) > 3) drag.moved = true;
      recompute();
    };
    // T1318 / KL-211: auto-scroll at the plot's edges. A still pointer fires no
    // mousemove, so a rAF loop does the work: every EDGE_MS while the pointer
    // sits within EDGE_PX of an edge it shifts the window one bucket, records
    // the shift in days, and re-derives dayDelta itself.
    const EDGE_PX = 28, EDGE_MS = 320;
    const tick = (now) => {
      if (dragRef.current !== drag) return;
      const rect = plotRef.current?.getBoundingClientRect();
      if (rect) {
        const dir = drag.lastX > rect.right - EDGE_PX ? 1 : (drag.lastX < rect.left + EDGE_PX ? -1 : 0);
        // Only while DRAGGING TOWARD that edge. A bar clamped at the window's left
        // edge is grabbed inside the zone, and without this test the first tick
        // scrolled the window left before the pointer had moved -- a +4-day drag
        // landed as -3 (measured on the T1319 bench).
        const toward = drag.moved && dir === Math.sign(drag.lastX - drag.startX);
        if (dir && toward && now - drag.lastShift > EDGE_MS) {
          drag.lastShift = now;
          drag.moved = true;
          const z = zoomRef.current;
          const from = startOfBucket(z, anchorRef.current);
          const to = addBuckets(z, from, dir);
          anchorRef.current = to;
          setAnchor(to);
          drag.shiftDays += dayDiff(from, to);
          drag.pxPerDay = rect.width / windowDays(z, to, ctxRef.current.count ?? WINDOW_BUCKETS[z] ?? 8);   // T711: same count as the plot
          recompute();
        }
      }
      drag.raf = requestAnimationFrame(tick);
    };
    drag.raf = requestAnimationFrame(tick);
    // T1323: Pointer Events carry mouse AND touch through one handler. A touch
    // returns at beginDrag (T711), so the plot needs no touch-action:none -- and
    // must not have it: on a tablet it blocked scrolling for nothing (T1346).
    // T1577: listeners and teardown from startPointerDrag; the rAF that drives
    // edge-scrolling is this drag's own and is still cancelled here. No branch on
    // the event type -- a cancelled gesture commits like a released one, as before.
    startPointerDrag(e, {
      onMove,
      onEnd: () => {
        cancelAnimationFrame(drag.raf);
        const d = dragRef.current;
        dragRef.current = null;
        setDragPrev(null);
        if (!d) return;
        if (d.moved) suppressClickRef.current = true;         // a drag is not a click
        if (d.moved && d.dayDelta !== 0) commitDrag(d);
      },
    });
  }, [ctxRef, commitDrag]);

  return { moves, setMoves, dragPrev, pendingRef, dragRef, suppressClickRef, beginDrag };
}
