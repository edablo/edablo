// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useRef, useMemo, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { showToast } from '../utils/toast';
import { undoStore } from '../state/undoStore';
import { parseClipboardGrid, coercePasteValue, cellClipText, buildClipboardText, buildClipboardHtml, readClipboardPayload, readClipboardTable, rawForPatch, clearValueFor, isEmptyCellValue } from '../components/table/tableHelpers';
import useEscapeKey from './useEscapeKey';
import { DRAG_EDGE_PX, _dragSpeed, _scrollerFor, _stickyLeft, _ensureVisible } from './cellSelectionGeometry';
import useFillDragCursor from './useFillDragCursor';   // T1944

// Module-level token marking which selection instance most recently set an anchor,
// so document-level handlers (paste T23, the arrow keys T988) only fire in the grid
// the user is actually in (several table widgets each add their own listeners).
let _selOwner = null;


// Cell selection + fill-handle subsystem (extracted from TableGrid, S7 slice 4).
// Owns: rectangular selection (anchor/focus), drag-select, fill-handle drag,
// fill execution with type validation, and red invalid-cell flash.
// Entire subsystem is a no-op unless allowFillHandle is true. Undo/redo is now
// session-global (state/undoStore, shown in the Topbar); fill ops record there.

// ── T1211: a signature of the row ORDER, by record identity ──────────────────
// Exported so a regression test can feed it orderings directly: the rule it
// encodes ("a reorder invalidates a positional cursor") is not observable from
// the outside without driving a browser, and the interesting cases are cheap to
// state as data.
//
// It hashes IDENTITIES, not contents, and that distinction is the whole design.
// `displayItems` is rebuilt whenever the data changes too, so a signature over
// the rows themselves would fire on every cell edit and clear the cursor while
// the user was working. Only a change in the SEQUENCE of record ids counts.
//
// FNV-1a to a number rather than a joined string: on a few thousand rows the
// string would be the expensive part of an otherwise trivial check, and this
// runs on a grid that T1207 is separately trying to make cheaper.
export function rowOrderSignature(items) {
  let h = 0x811c9dc5;
  const n = items ? items.length : 0;
  for (let i = 0; i < n; i++) {
    const it = items[i];
    const o = it && it.row && it.row.original;
    // a data row is its Baserow record id; a group header is its path key; a
    // shape we do not recognise falls back to its index, which at least changes
    // when the list is reordered around it.
    const id = o ? (o.Id ?? o.id) : (it && it.group ? it.group.pathKey : null);
    const s = String(id == null ? '#' + i : id);
    for (let k = 0; k < s.length; k++) {
      h ^= s.charCodeAt(k);
      h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0;
    }
    h = (h ^ 0x2c) >>> 0;   // separator: ["1","23"] must not hash like ["12","3"]
  }
  return h;
}

export function useCellSelection({
  // T1269: the origin of a fill/paste. The forward write already carries it
  // (bulkPatchCells), but the undo entry recorded here replays through
  // undoStore -- and an anonymous replay skips the per-widget bulk-edit gate
  // its own forward write obeyed.
  pageId = null,
  widgetId = null,
  allowFillHandle,
  setBrRows,
  brSourceId,
  bulkPatchCells,
  displayItems,
  effectiveCols,
  colHidden,
  fieldType,
  isLocked,
  dataKeyRef,
  fieldOptions,
  fieldTitlesRef,
  schemaMapRef,
  // T1291: field_meta overlay, keyed field_XXXX like schemaMapRef. Needed for
  // `required` — a panel-side constraint (validate.py) that is NOT part of the
  // Baserow schema and is deliberately absent from applyFieldMeta, which merges
  // PRESENTATION attributes only.
  fieldMetaRef,
  // T988: the grid's scroll viewport (TableGrid's scrollZoneRef) — drag auto-scroll
  // and keyboard ensure-visible both need the element the rows scroll inside of.
  scrollRef,
  // useScrollZones' stopScroll: its hover edge zones arm on a 220ms dwell and would
  // stack their own px/frame on top of the drag loop below.
  stopScrollZones,
  // Which cell is being edited right now (TableGrid's ref, kept current by
  // useTableEditing) — the keyboard must stand down while an editor is open.
  editingCellRef,
}) {
  const [selAnchor,      setSelAnchor]      = useState(null);  // {ri,ci}
  const [selFocus,       setSelFocus]       = useState(null);  // {ri,ci}
  const [selDragging,    setSelDragging]    = useState(false);
  const [fillDragging,   setFillDragging]   = useState(false);
  const [fillFocusSt,    setFillFocusSt]   = useState(null);  // {ri,ci}
  const [redCells,       setRedCells]       = useState(new Set());
  const [fillExec,       setFillExec]       = useState(null);  // {sb,fb}
  const [pasteExec,      setPasteExec]      = useState(null);  // {text, top:{ri,ci}, selBox}  (T23)
  const [clearExec,      setClearExec]      = useState(null);  // {box:{r1,r2,c1,c2}}  (T1291 Delete)
  const selDraggingRef  = useRef(false);
  const fillDraggingRef = useRef(false);
  const selAnchorRef    = useRef(null);
  const selFocusRef     = useRef(null);
  const fillFocusRef    = useRef(null);
  const instanceTok     = useRef({});                          // stable per-instance identity for paste ownership (T23)
  const ptRef           = useRef(null);                        // last pointer {x,y} seen during a drag (T988 S1)
  const dragRafRef      = useRef(null);                        // drag auto-scroll loop handle (T988 S1)
  const gridSizeRef     = useRef({ rows: 0, cols: 0 });        // clamp bounds for the arrow keys (T988 S2)
  const { t } = useTranslation('table');
  // memos
  const selBounds = useMemo(() => {
    if (!selAnchor || !selFocus) return null;
    return { r1: Math.min(selAnchor.ri,selFocus.ri), r2: Math.max(selAnchor.ri,selFocus.ri), c1: Math.min(selAnchor.ci,selFocus.ci), c2: Math.max(selAnchor.ci,selFocus.ci) };
  }, [selAnchor, selFocus]);
  const fillBounds = useMemo(() => {
    if (!fillDragging || !selBounds || !fillFocusSt) return null;
    const { r1, r2, c1, c2 } = selBounds;
    const { ri, ci } = fillFocusSt;
    if (ri > r2)      return { r1: r2+1, r2: ri,   c1, c2 };
    if (ri < r1)      return { r1: ri,   r2: r1-1, c1, c2 };
    if (ci > c2)      return { r1, r2, c1: c2+1, c2: ci   };
    if (ci < c1)      return { r1, r2, c1: ci,   c2: c1-1 };
    return null;
  }, [fillDragging, selBounds, fillFocusSt]);

  // ref sync (handlers read refs to avoid stale closures)
  useEffect(() => { selDraggingRef.current  = selDragging;  }, [selDragging]);
  useEffect(() => { fillDraggingRef.current = fillDragging; }, [fillDragging]);
  useEffect(() => { selAnchorRef.current    = selAnchor;    }, [selAnchor]);
  useEffect(() => { selFocusRef.current     = selFocus;     }, [selFocus]);
  useEffect(() => { fillFocusRef.current    = fillFocusSt;  }, [fillFocusSt]);

  // Escape clears the selection — but only when nothing is stacked above the grid.
  // T988 S3: this used to be a bare document listener, which fired even while a
  // linked-record picker (or any other overlay) was open on top of the cell: one
  // Escape closed the picker AND wiped the cursor, so the user came back to a grid
  // with nothing selected. useEscapeKey is the app's existing escape STACK — the
  // topmost registrant wins — and every picker already registers there, so joining
  // it (instead of listening in parallel) gives the right order for free: first
  // Escape closes the picker, a second one clears the cursor.
  // The activeElement test still earns its place: inline editors cancel from their
  // own input's onKeyDown, never touching the stack, so without it the grid would
  // clear the cursor on the same Escape that closes the editor.
  const isEscTop = useEscapeKey(() => {
    const el = document.activeElement;
    const tag = el && el.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
    setSelAnchor(null); setSelFocus(null);
    setSelDragging(false); setFillDragging(false); setFillFocusSt(null);
  }, !!allowFillHandle && (!!selAnchor || !!selFocus));

  // ── T1211: the cursor is a POSITION, so a reorder makes it point elsewhere ──
  // selAnchor / selFocus are {ri, ci} -- ROW NUMBERS, not record identity. Nothing
  // in the sort, filter or grouping path touched them, so the frame stayed where it
  // was on screen while a different record slid under it. Measured on sandbox table
  // 1106: cursor on record 4 before sorting, on record 6 after, with no click in
  // between.
  //
  // That is worse than a cosmetic slip because the FILL HANDLE reads the same
  // positions (selBounds). Select a cell in record A, notice the table is in the
  // wrong order, sort, then drag the handle: the UI is self-consistent -- the
  // highlight is exactly where the write will land -- but the user's intent was
  // record A and the write goes to record B, with nothing to signal it. The
  // highlight was simply never wrong-looking.
  //
  // the maintainer's call (2026-08-27): the cursor DISAPPEARS rather than following the
  // record. Simple and honest -- once the order changes the panel stops pretending
  // to know which record was meant. Following it would need an answer for "the
  // record was filtered out of view" anyway, and that answer is also "it is gone".
  //
  // Detection is by row IDENTITY ORDER, not by array identity: `displayItems` is
  // rebuilt on every data change too, and clearing the cursor whenever a cell is
  // edited would make the grid unusable. Only a change in the SEQUENCE of ids
  // clears. Cost is deliberately zero when there is nothing to protect -- with no
  // selection the signature is never computed, which matters on a 4351-row table
  // (T1207).
  const rowOrderSigRef = useRef(null);
  const hasSelection = !!selAnchor || !!selFocus || !!fillFocusSt;
  useEffect(() => {
    if (!hasSelection) { rowOrderSigRef.current = null; return; }
    const sig = rowOrderSignature(displayItems);
    const prev = rowOrderSigRef.current;
    rowOrderSigRef.current = sig;
    if (prev !== null && prev !== sig) {
      setSelAnchor(null); setSelFocus(null); setFillFocusSt(null);
      setSelDragging(false); setFillDragging(false);
    }
  }, [displayItems, hasSelection]);

  useFillDragCursor(fillDragging);   // T1944: crosshair for the whole fill drag
  // global mouseup
  useEffect(() => {
    if (!allowFillHandle) return;
    const up = () => {
      setSelDragging(false);
      // T988 S1: drop the pointer the drag loop steers by. Left behind, a stale
      // position near an edge would scroll the grid the moment the NEXT drag starts,
      // before the user has moved the mouse at all.
      ptRef.current = null;
      if (!fillDraggingRef.current) return;
      const anch = selAnchorRef.current;
      const foc  = selFocusRef.current;
      const ff   = fillFocusRef.current;
      setFillDragging(false);
      setFillFocusSt(null);
      if (!anch || !foc || !ff) return;
      const sb = { r1: Math.min(anch.ri,foc.ri), r2: Math.max(anch.ri,foc.ri), c1: Math.min(anch.ci,foc.ci), c2: Math.max(anch.ci,foc.ci) };
      const { r1, r2, c1, c2 } = sb;
      const { ri, ci } = ff;
      let fb = null;
      if (ri > r2)      fb = { r1: r2+1, r2: ri,   c1, c2 };
      else if (ri < r1) fb = { r1: ri,   r2: r1-1, c1, c2 };
      else if (ci > c2) fb = { r1, r2, c1: c2+1, c2: ci   };
      else if (ci < c1) fb = { r1, r2, c1: ci,   c2: c1-1 };
      if (fb) {
        setFillExec({ sb, fb });
        // T204 follow-up 2: releasing the fill restores hover mode immediately.
        // The corner mousedown creates a 1x1 selection and it used to LINGER
        // after the drop -- selBounds set suppresses the hover corner on every
        // other cell, so the handle sat frozen at the source until Escape or a
        // click cleared the selection. sb/fb are already captured for the
        // executor above, so clearing here is safe.
        setSelAnchor(null); setSelFocus(null);
      }
    };
    document.addEventListener('mouseup', up);
    return () => document.removeEventListener('mouseup', up);
  }, [allowFillHandle]);

  // global mousemove
  useEffect(() => {
    if (!allowFillHandle) return;
    const mm = e => {
      if (!selDraggingRef.current && !fillDraggingRef.current) return;
      // T988 S1: the drag auto-scroll loop reads the pointer from here. Recorded
      // BEFORE the td guard below: the whole point is the stretch where the cursor
      // is over the footer / off the window, i.e. exactly where there is no td.
      ptRef.current = { x: e.clientX, y: e.clientY };
      const td = e.target.closest && e.target.closest('td[data-ri]');
      if (!td) return;
      const ri = Number(td.dataset.ri);
      const ci = Number(td.dataset.ci);
      if (fillDraggingRef.current) {
        setFillFocusSt(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      } else {
        setSelFocus(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      }
    };
    document.addEventListener('mousemove', mm);
    return () => document.removeEventListener('mousemove', mm);
  }, [allowFillHandle]);

  // ——— Drag auto-scroll (T988 S1) ——————————————————————————————
  // While a selection or fill drag is in flight, a pointer at (or past) the viewport
  // edge scrolls the grid so the range can reach rows/columns that were never on
  // screen when the drag started. Two halves, both required:
  //   1. the scroll itself, and
  //   2. re-resolving the cell under the pointer EVERY FRAME — the cursor can sit
  //      perfectly still over the footer while rows stream past underneath it, and
  //      mousemove fires exactly never in that case, so without this the selection
  //      would freeze at whatever row happened to be hovered last.
  // The cell lookup clamps the point back inside the grid: past the last row the
  // pointer is over the footer (or off-window) where there is no td to hit, and the
  // edge row that just scrolled into view is what the user is aiming at anyway.
  useEffect(() => {
    if (!allowFillHandle) return;
    if (!selDragging && !fillDragging) return;
    const host = scrollRef && scrollRef.current;
    if (!host) return;
    const vy = _scrollerFor(host, 'y');
    const vx = _scrollerFor(host, 'x');
    if (!vy && !vx) return;
    if (stopScrollZones) stopScrollZones();  // one drag, one scroll loop
    const step = () => {
      dragRafRef.current = requestAnimationFrame(step);
      const pt = ptRef.current;
      if (!pt) return;
      const r = host.getBoundingClientRect();
      // Scrollbar gutters are inside the border box; measuring the band from rect
      // alone would arm a scroll under the very thumb the user might be grabbing.
      const sbW = host.offsetWidth  - host.clientWidth;
      const sbH = host.offsetHeight - host.clientHeight;
      const headH = host.querySelector('thead')?.getBoundingClientRect().height ?? 0;
      const top = r.top + headH, bottom = r.bottom - sbH;
      const left = _stickyLeft(host, r.left), right = r.right - sbW;
      let dy = 0, dx = 0;
      if (pt.y > bottom - DRAG_EDGE_PX)      dy =  _dragSpeed(pt.y - (bottom - DRAG_EDGE_PX));
      else if (pt.y < top + DRAG_EDGE_PX)    dy = -_dragSpeed((top + DRAG_EDGE_PX) - pt.y);
      if (pt.x > right - DRAG_EDGE_PX)       dx =  _dragSpeed(pt.x - (right - DRAG_EDGE_PX));
      else if (pt.x < left + DRAG_EDGE_PX)   dx = -_dragSpeed((left + DRAG_EDGE_PX) - pt.x);
      if (dy && vy) vy.scrollTop  += dy;
      if (dx && vx) vx.scrollLeft += dx;
      if (!dy && !dx) return;                // inside the grid: plain mousemove has it
      const cx = Math.min(Math.max(pt.x, left + 2), right  - 2);
      const cy = Math.min(Math.max(pt.y, top  + 2), bottom - 2);
      const el = document.elementFromPoint(cx, cy);
      const td = el && el.closest && el.closest('td[data-ri]');
      if (!td) return;
      const ri = Number(td.dataset.ri);
      const ci = Number(td.dataset.ci);
      if (fillDraggingRef.current)     setFillFocusSt(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      else if (selDraggingRef.current) setSelFocus(prev    => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
    };
    dragRafRef.current = requestAnimationFrame(step);
    return () => {
      if (dragRafRef.current) cancelAnimationFrame(dragRafRef.current);
      dragRafRef.current = null;
    };
  }, [allowFillHandle, selDragging, fillDragging]); // eslint-disable-line

  // execute fill
  useEffect(() => {
    if (!fillExec || !brSourceId) return;
    const { sb, fb } = fillExec;
    setFillExec(null);
    const dataRows = displayItems.filter(it => it.type === 'row').map(it => it.row.original);
    const visColIds = effectiveCols.filter(c => !colHidden[c.id]).map(c => c.id);
    const srcRows = dataRows.slice(sb.r1, sb.r2 + 1);
    const dstRows = dataRows.slice(fb.r1, fb.r2 + 1);
    const srcCols = visColIds.slice(sb.c1, sb.c2 + 1);
    const dstCols = visColIds.slice(fb.c1, fb.c2 + 1);
    const red = new Set();
    const patches = [];
    // T204 follow-up: complex types fill by RAW copy of the source cell (the
    // same-type guard below already ensures src/dst match). Display value
    // (chips / file objects) differs from the shape the Baserow PATCH accepts:
    // linkedRecord -> [row ids]; file -> [{name}] user-file tokens (reusable
    // across rows); collaborators -> [{id}]. Scalars pass through untouched,
    // so patches and undo entries stay byte-identical for them.
    const _wire = (t2, v) => {
      if (t2 === 'linkedRecord')  return (Array.isArray(v) ? v : v ? [v] : []).map(x => typeof x === 'object' && x !== null ? (x.Id ?? x.id) : x).filter(x => x != null);
      if (t2 === 'file')          return (Array.isArray(v) ? v : []).map(f => ({ name: f.name, visible_name: f.visible_name || f.name }));
      if (t2 === 'collaborators') return (Array.isArray(v) ? v : []).map(u => ({ id: u.id ?? u.Id })).filter(u => u.id != null);
      // multiSelect PATCHes as value LABELS, not option ids: select_option ids
      // are per-field, so a horizontal fill between two different multi-select
      // columns would carry foreign ids. Baserow accepts value strings and
      // resolves them against the destination field's own options.
      if (t2 === 'multiSelect')   return (Array.isArray(v) ? v : []).map(o => typeof o === 'object' && o !== null ? (o.value ?? '') : String(o)).filter(Boolean);
      return v;
    };
    for (let ri2 = 0; ri2 < dstRows.length; ri2++) {
      const dstRow = dstRows[ri2];
      const dstRowId = dstRow.Id ?? dstRow.id;
      const srcRow = srcRows[ri2 % srcRows.length];
      for (let ci2 = 0; ci2 < dstCols.length; ci2++) {
        const dstColId = dstCols[ci2];
        const srcColId = srcCols[ci2 % srcCols.length];
        const dstFt = fieldType(dstColId);
        const srcFt = fieldType(srcColId);
        if (isLocked(dstColId) || ['readonly','autoNumber'].includes(dstFt)) {
          red.add(dstRowId + ':' + dstColId); continue;
        }
        if (dstFt !== srcFt) { red.add(dstRowId + ':' + dstColId); continue; }
        // Linked-record fill copies row ids, which are only meaningful when
        // both columns point at the SAME target table.
        if (dstFt === 'linkedRecord') {
          const _sT = schemaMapRef?.current?.[srcColId]?.link_row_table_id ?? null;
          const _dT = schemaMapRef?.current?.[dstColId]?.link_row_table_id ?? null;
          if (_sT == null || _dT == null || _sT !== _dT) { red.add(dstRowId + ':' + dstColId); continue; }
        }
        const dk = dataKeyRef.current[dstColId] ?? dstColId;
        const sk = dataKeyRef.current[srcColId] ?? srcColId;
        const srcVal = srcRow[sk] !== undefined ? srcRow[sk] : srcRow[srcColId];
        if (dstFt === 'singleSelect' && srcVal != null && srcVal !== '') {
          const dstOpts = (fieldOptions[dstColId] ?? []).map(o => typeof o === 'object' ? (o.value ?? o.title ?? String(o)) : o);
          if (!dstOpts.includes(srcVal)) { red.add(dstRowId + ':' + dstColId); continue; }
        }
        if (dstFt === 'multiSelect' && Array.isArray(srcVal)) {
          const dstOpts = (fieldOptions[dstColId] ?? []).map(o => typeof o === 'object' ? (o.value ?? o.title ?? String(o)) : o);
          const srcLabels = srcVal.map(o => typeof o === 'object' ? (o.value ?? '') : String(o));
          if (!srcLabels.every(l => dstOpts.includes(l))) { red.add(dstRowId + ':' + dstColId); continue; }
        }
        const oldVal = dstRow[dk] !== undefined ? dstRow[dk] : dstRow[dstColId];
        const ft = fieldTitlesRef.current[dstColId] ?? dk;
        patches.push({ dstRowId, dk, ft, dstColId, newVal: srcVal, oldVal, wireVal: _wire(dstFt, srcVal), wireOld: _wire(dstFt, oldVal) });
      }
    }
    if (!patches.length && !red.size) return;
    setBrRows(prev => prev ? prev.map(row => {
      const id = row.Id ?? row.id;
      const ps = patches.filter(p => String(p.dstRowId) === String(id));
      if (!ps.length) return row;
      const u = { ...row };
      ps.forEach(p => { u[p.dk] = p.newVal; });
      return u;
    }) : prev);
    // ONE batched request for the whole fill (was: sequential patchCell per
    // row, slow enough that an F5 mid-way silently dropped every not-yet-sent
    // row). All-or-nothing: on failure roll the optimistic values back and
    // flash the affected cells red.
    const byRow = new Map();
    patches.forEach(p => { if (!byRow.has(p.dstRowId)) byRow.set(p.dstRowId, []); byRow.get(p.dstRowId).push(p); });
    (async () => {
      const items = [...byRow.entries()].map(([rowId, ps]) => {
        const it = { id: rowId };
        ps.forEach(p => { it[p.ft] = p.wireVal; });
        return it;
      });
      try {
        await bulkPatchCells(brSourceId, items);
        const undoEntries = patches.map(p => ({ tableId: brSourceId, rowId: p.dstRowId, ft: p.ft, oldVal: p.wireOld, newVal: p.wireVal }));
        if (undoEntries.length) undoStore.record(undoEntries, undoEntries.length === 1 ? 'Fill 1 cell' : `Fill ${undoEntries.length} cells`, { op: 'cell', ctx: { pageId, widgetId } });
      } catch (err) {
        // T1000 S3: only a REFUSED write may be rolled back. When the outcome is
        // uncertain (timeout / network / gateway) bulkPatchCells has already
        // re-read the touched rows and set `reconciled` -- overwriting that with
        // stale optimistic values is exactly the bug users reported: the fill
        // "failed", the cells reverted, and F5 showed them saved after all.
        if (err?.reconciled) { if (!err.reported) showToast(t('toast.fillUncertain')); return; }   // T1293
        setBrRows(prev => prev ? prev.map(row => {
          const id = row.Id ?? row.id;
          const ps = patches.filter(p => String(p.dstRowId) === String(id));
          if (!ps.length) return row;
          const u = { ...row };
          ps.forEach(p => { u[p.dk] = p.oldVal; });
          return u;
        }) : prev);
        patches.forEach(p => red.add(p.dstRowId + ':' + p.dstColId));
        setRedCells(new Set(red)); setTimeout(() => setRedCells(new Set()), 3000);
        showToast(t('toast.fillFailed'));
      }
    })();
    if (red.size) { setRedCells(red); setTimeout(() => setRedCells(new Set()), 3000); }
  }, [fillExec, brSourceId, t]); // eslint-disable-line

  // ——— Clipboard paste (T23) ———————————————————————————
  // Claim document-handler ownership (paste + arrow keys) for this grid whenever
  // its anchor is (re)set.
  useEffect(() => { if (selAnchor) _selOwner = instanceTok.current; }, [selAnchor]);

  // Document-level paste listener: Excel/Sheets TSV -> grid, anchored at the
  // top-left of the current selection. Only the owning grid (last anchored), and
  // only when not editing a cell (so pasting INTO a text editor stays native).
  // Captures the clipboard, defers the work to the executor effect below (which
  // closes over fresh props, like the fill executor).
  useEffect(() => {
    if (!allowFillHandle) return;
    const onPaste = e => {
      if (_selOwner !== instanceTok.current) return;
      const anch = selAnchorRef.current;
      if (!anch) return;
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      const html = e.clipboardData ? e.clipboardData.getData('text/html') : '';
      const text = e.clipboardData ? e.clipboardData.getData('text/plain') : '';
      // T988 S4: an EDABLO copy also carries the exact values in the HTML flavour.
      // When it is there it wins over the text: no coercion, no lossy types.
      const payload = readClipboardPayload(html);
      // T1001 S1: otherwise prefer the HTML TABLE that Excel, Sheets and LibreOffice
      // all put on the clipboard — <tr>/<td> boundaries are structural, unlike TSV,
      // where a cell containing quotes or newlines is genuinely ambiguous. Plain text
      // is the fallback for sources that offer nothing else.
      const table = payload ? null : readClipboardTable(html);
      if (!payload && !table && (text == null || text === '')) return;
      e.preventDefault();
      const foc = selFocusRef.current;
      const top = foc
        ? { ri: Math.min(anch.ri, foc.ri), ci: Math.min(anch.ci, foc.ci) }
        : { ri: anch.ri, ci: anch.ci };
      const selBox = foc
        ? { r1: Math.min(anch.ri, foc.ri), r2: Math.max(anch.ri, foc.ri), c1: Math.min(anch.ci, foc.ci), c2: Math.max(anch.ci, foc.ci) }
        : null;
      setPasteExec({ text, table, payload, top, selBox });
    };
    document.addEventListener('paste', onPaste);
    return () => document.removeEventListener('paste', onPaste);
  }, [allowFillHandle]);

  // ——— Copy (T988 S4) ——————————————————————————————————————
  // Ctrl+C over a selection. Writes both clipboard flavours: TSV of the DISPLAYED
  // text for Excel/Sheets, and an HTML table whose data attribute carries the exact
  // values so a paste back into EDABLO restores types that no text can express.
  // A real text selection (the user dragged over a label) is left to the browser.
  useEffect(() => {
    if (!allowFillHandle) return;
    const onCopy = e => {
      if (_selOwner !== instanceTok.current) return;
      const anch = selAnchorRef.current, foc = selFocusRef.current;
      if (!anch || !foc) return;
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      if (editingCellRef && editingCellRef.current) return;
      if (!isEscTop()) return;
      const nativeSel = window.getSelection && window.getSelection();
      if (nativeSel && String(nativeSel) !== '') return;
      const r1 = Math.min(anch.ri, foc.ri), r2 = Math.max(anch.ri, foc.ri);
      const c1 = Math.min(anch.ci, foc.ci), c2 = Math.max(anch.ci, foc.ci);
      const dataRows = displayItems.filter(it => it.type === 'row').map(it => it.row.original);
      const visColIds = effectiveCols.filter(c => !colHidden[c.id]).map(c => c.id);
      const cols = [];
      for (let c = c1; c <= c2; c++) {
        const colId = visColIds[c];
        if (colId === undefined) continue;
        cols.push({ colId, type: fieldType(colId), link: schemaMapRef?.current?.[colId]?.link_row_table_id ?? null });
      }
      if (!cols.length) return;
      const textM = [], rawM = [];
      for (let r = r1; r <= r2; r++) {
        const row = dataRows[r];
        const tRow = [], rRow = [];
        for (let c = c1; c <= c2; c++) {
          const colId = visColIds[c];
          if (colId === undefined) continue;
          const dk = dataKeyRef.current[colId] ?? colId;
          const v = row ? (row[dk] !== undefined ? row[dk] : row[colId]) : null;
          tRow.push(cellClipText(v, fieldType(colId), schemaMapRef?.current?.[colId]));
          rRow.push(v === undefined ? null : v);
        }
        textM.push(tRow); rawM.push(rRow);
      }
      e.preventDefault();
      e.clipboardData.setData('text/plain', buildClipboardText(textM));
      e.clipboardData.setData('text/html', buildClipboardHtml(textM, { src: brSourceId, cols, raw: rawM }));
    };
    document.addEventListener('copy', onCopy);
    return () => document.removeEventListener('copy', onCopy);
  }, [allowFillHandle, displayItems, effectiveCols, colHidden]); // eslint-disable-line

  // Execute paste: parse TSV, map onto rows/cols from the anchor, coerce per field
  // type, optimistic setBrRows, ONE batched bulk-patch request, record to undoStore so a
  // single Ctrl+Z reverts the whole paste. Invalid/locked/out-of-range cells are
  // skipped (flashed red, counted). A 1x1 clipboard fills the whole selection.
  useEffect(() => {
    if (!pasteExec || !brSourceId) return;
    const { text, table, payload, top, selBox } = pasteExec;
    setPasteExec(null);
    // T988 S4: an EDABLO payload carries exact values plus the source column types;
    // anything else is text and goes through the coercion path as before — from the
    // clipboard's HTML table when there is one (T1001 S1), from TSV otherwise.
    const meta = payload ? (payload.cols || []) : null;
    const grid = meta ? payload.raw : (table || parseClipboardGrid(text));
    if (!grid.length) return;
    const dataRows = displayItems.filter(it => it.type === 'row').map(it => it.row.original);
    const visColIds = effectiveCols.filter(c => !colHidden[c.id]).map(c => c.id);

    let block = grid, r0 = top.ri, c0 = top.ci;
    if (grid.length === 1 && grid[0].length === 1 && selBox && (selBox.r2 > selBox.r1 || selBox.c2 > selBox.c1)) {
      const val = grid[0][0];
      block = [];
      for (let r = selBox.r1; r <= selBox.r2; r++) block.push(new Array(selBox.c2 - selBox.c1 + 1).fill(val));
      r0 = selBox.r1; c0 = selBox.c1;
    }

    const red = new Set();
    const patches = [];
    let applied = 0, skipped = 0;
    for (let r = 0; r < block.length; r++) {
      const trgRow = dataRows[r0 + r];
      const cells = block[r];
      for (let c = 0; c < cells.length; c++) {
        const colId = visColIds[c0 + c];
        if (!trgRow || colId === undefined) { skipped++; continue; }
        const trgRowId = trgRow.Id ?? trgRow.id;
        if (isLocked(colId)) { red.add(trgRowId + ':' + colId); skipped++; continue; }
        let res;
        if (meta) {
          // Exact path. The only question left is whether this value can mean anything
          // in the destination: same field type, and for links the same target table
          // (ids from another table would point at rows that do not exist here).
          const src = meta[c] || null;
          const trgT = fieldType(colId);
          const trgLink = schemaMapRef?.current?.[colId]?.link_row_table_id ?? null;
          const okType = !src || (src.type === trgT && (trgT !== 'linkedRecord' || String(src.link) === String(trgLink)));
          res = okType ? { ok: true, value: rawForPatch(cells[c], trgT) } : { ok: false };
        } else {
          const opts = (fieldOptions[colId] ?? []).map(o => typeof o === 'object' ? (o.value ?? o.title ?? String(o)) : o);
          res = coercePasteValue(cells[c], fieldType(colId), opts);
        }
        if (!res.ok) { red.add(trgRowId + ':' + colId); skipped++; continue; }
        const dk = dataKeyRef.current[colId] ?? colId;
        const ft = fieldTitlesRef.current[colId] ?? dk;
        const oldVal = trgRow[dk] !== undefined ? trgRow[dk] : trgRow[colId];
        if (JSON.stringify(oldVal) === JSON.stringify(res.value)) continue;
        patches.push({ trgRowId, colId, dk, ft, newVal: res.value, oldVal });
        applied++;
      }
    }

    if (patches.length) {
      setBrRows(prev => prev ? prev.map(row => {
        const id = row.Id ?? row.id;
        const ps = patches.filter(p => String(p.trgRowId) === String(id));
        if (!ps.length) return row;
        const u = { ...row };
        ps.forEach(p => { u[p.dk] = p.newVal; });
        return u;
      }) : prev);
    }

    // ONE batched request for the whole paste (was: sequential patchCell per
    // row -- an F5 mid-way silently dropped every not-yet-sent row). All-or-
    // nothing: on failure roll every optimistic value back, flash red.
    const byRow = new Map();
    patches.forEach(p => { if (!byRow.has(p.trgRowId)) byRow.set(p.trgRowId, []); byRow.get(p.trgRowId).push(p); });
    (async () => {
      let failed = false;
      if (byRow.size) {
        const items = [...byRow.entries()].map(([rowId, ps]) => {
          const it = { id: rowId };
          ps.forEach(p => { it[p.ft] = p.newVal; });
          return it;
        });
        try {
          await bulkPatchCells(brSourceId, items);
          const undoEntries = patches.map(p => ({ tableId: brSourceId, rowId: p.trgRowId, ft: p.ft, oldVal: p.oldVal, newVal: p.newVal }));
          undoStore.record(undoEntries, undoEntries.length === 1 ? 'Paste 1 cell' : `Paste ${undoEntries.length} cells`, { op: 'paste', ctx: { pageId, widgetId } });
        } catch (err) {
          // Same rule as the fill above (T1000 S3): uncertain != refused.
          if (err?.reconciled) { if (!err.reported) showToast(t('toast.fillUncertain')); return; }   // T1293
          failed = true;
          setBrRows(prev => prev ? prev.map(row => {
            const id = row.Id ?? row.id;
            const ps = patches.filter(p => String(p.trgRowId) === String(id));
            if (!ps.length) return row;
            const u = { ...row };
            ps.forEach(p => { u[p.dk] = p.oldVal; });
            return u;
          }) : prev);
          patches.forEach(p => red.add(p.trgRowId + ':' + p.colId));
        }
      }
      if (red.size) { setRedCells(new Set(red)); setTimeout(() => setRedCells(new Set()), 3000); }
      if (failed) showToast(t('toast.pasteFailed'));
      else if (applied && skipped) showToast(t('toast.pasteSkipped', { n: applied, skipped }));
      else if (applied) showToast(t('toast.pasteDone', { n: applied }));
      else if (skipped) showToast(t('toast.pasteNone', { skipped }));
    })();
  }, [pasteExec, brSourceId, t]); // eslint-disable-line

  // ——— Delete clears the selection (T1291) ———————————————————————
  // Delete over a cell rectangle empties every writable cell in it, whatever mix
  // of field types the rectangle spans. Listener/executor split for the same
  // reason paste has one: this effect is registered once (deps [allowFillHandle]),
  // so `displayItems` / `isLocked` / `fieldType` captured here would be stale by
  // the time the user pressed anything.
  //
  // Delete ONLY, never Backspace. Backspace keeps its browser back-navigation
  // gesture and its existing meaning in the record-layout designer; one key is
  // unambiguous. Shift is deliberately NOT excluded — shift+arrow is how the
  // rectangle gets extended in the first place, and a user still holding shift
  // when they reach for Delete means exactly what they appear to mean.
  useEffect(() => {
    if (!allowFillHandle) return;
    const onKey = e => {
      if (_selOwner !== instanceTok.current) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;   // ctrl/alt+Delete are word-delete gestures
      if (e.key !== 'Delete') return;
      const anch = selAnchorRef.current, foc = selFocusRef.current;
      if (!anch || !foc) return;                        // no cursor: leave the page alone
      // Same guard set the arrow keys and the copy handler use, in the same order.
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      if (editingCellRef && editingCellRef.current) return;
      if (!isEscTop()) return;                          // an overlay/picker above the grid outranks it
      // NO native-text-selection guard here, deliberately — the copy handler has
      // one and this must not copy it. Measured on the sandbox: dragging across
      // cells to BUILD the rectangle also drags across their text, so
      // window.getSelection() came back holding 51 characters of the row
      // ("42\nprobe notes\nAlpha\nBeta…") on a perfectly ordinary selection.
      // Bailing on that killed Delete in precisely the commonest gesture, and
      // silently. Copy can afford the guard because a deliberate text drag has a
      // meaningful native meaning; Delete has none — a cell rectangle plus Delete
      // is unambiguous, so the rectangle wins.
      const host = scrollRef && scrollRef.current;
      const tgt = e.target;
      if (tgt && tgt !== document.body && tgt !== document.documentElement && host && !host.contains(tgt)) return;
      e.preventDefault();
      // stopPropagation, NOT stopImmediatePropagation: MultiSelectToolbar's own
      // window-level Delete handler must not also fire (it would open a widget
      // delete confirm behind the grid), but the document-bubble listeners that
      // share this phase — undoStore, useEscapeKey — must keep receiving events.
      e.stopPropagation();
      setClearExec({ box: {
        r1: Math.min(anch.ri, foc.ri), r2: Math.max(anch.ri, foc.ri),
        c1: Math.min(anch.ci, foc.ci), c2: Math.max(anch.ci, foc.ci),
      } });
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [allowFillHandle]); // eslint-disable-line

  // Execute the clear: resolve the rectangle against the CURRENT rows/columns,
  // write clearValueFor(type) per cell, ONE batched request, one undo entry.
  //
  // Three families of cell are skipped (flashed red, counted), and the third is
  // not optional politeness — the bulk-patch is ATOMIC. Measured on the sandbox:
  // one rejected field in the payload rolls back every other cell in the same
  // request ("Notes" survived untouched next to a refused primary column). A
  // rectangle dragged from the left edge almost always includes the primary
  // column, so without this filter the commonest gesture would clear nothing and
  // report a failure the user could not act on.
  //   1. isLocked            — the per-view Editable toggle + global editRoles.
  //   2. readonly/autoNumber — formula/rollup/lookup/count/created-*/uuid/…
  //                            The server does not refuse these; it accepts the
  //                            write and silently drops it (measured), so without
  //                            the check the toast would over-report what it did.
  //   3. primary / required  — validate.py refuses to empty either (T1229).
  useEffect(() => {
    if (!clearExec || !brSourceId) return;
    const { box } = clearExec;
    setClearExec(null);
    const dataRows = displayItems.filter(it => it.type === 'row').map(it => it.row.original);
    const visColIds = effectiveCols.filter(c => !colHidden[c.id]).map(c => c.id);

    const red = new Set();
    const patches = [];
    let applied = 0, skipped = 0;
    for (let r = box.r1; r <= box.r2; r++) {
      const trgRow = dataRows[r];
      for (let c = box.c1; c <= box.c2; c++) {
        const colId = visColIds[c];
        if (!trgRow || colId === undefined) { skipped++; continue; }   // out of range: nothing to flash
        const trgRowId = trgRow.Id ?? trgRow.id;
        const ftype = fieldType(colId);
        const sch = schemaMapRef?.current?.[colId];
        const isGuarded = !!(sch && sch.primary) || fieldMetaRef?.current?.[colId]?.required === true;
        if (isLocked(colId) || ['readonly', 'autoNumber'].includes(ftype) || isGuarded) {
          red.add(trgRowId + ':' + colId); skipped++; continue;
        }
        const dk = dataKeyRef.current[colId] ?? colId;
        const ft = fieldTitlesRef.current[colId] ?? dk;
        const oldVal = trgRow[dk] !== undefined ? trgRow[dk] : trgRow[colId];
        if (isEmptyCellValue(ftype, oldVal)) continue;   // already empty: not applied, not skipped, no flash
        patches.push({ trgRowId, colId, dk, ft, newVal: clearValueFor(ftype), oldVal, wireOld: rawForPatch(oldVal, ftype) });
        applied++;
      }
    }

    if (patches.length) {
      setBrRows(prev => prev ? prev.map(row => {
        const id = row.Id ?? row.id;
        const ps = patches.filter(p => String(p.trgRowId) === String(id));
        if (!ps.length) return row;
        const u = { ...row };
        ps.forEach(p => { u[p.dk] = p.newVal; });
        return u;
      }) : prev);
    }

    const byRow = new Map();
    patches.forEach(p => { if (!byRow.has(p.trgRowId)) byRow.set(p.trgRowId, []); byRow.get(p.trgRowId).push(p); });
    (async () => {
      let failed = false;
      if (byRow.size) {
        const items = [...byRow.entries()].map(([rowId, ps]) => {
          const it = { id: rowId };
          ps.forEach(p => { it[p.ft] = p.newVal; });
          return it;
        });
        try {
          await bulkPatchCells(brSourceId, items);
          // oldVal in the WIRE shape: undoStore replays it verbatim, and
          // rawForPatch also turns an `undefined` into null — JSON.stringify
          // DROPS an undefined value, which would silently skip that cell on undo.
          // ctx is mandatory: a multi-row replay goes back through bulk-patch and
          // T1269 refuses a request that cannot name its widget.
          const undoEntries = patches.map(p => ({ tableId: brSourceId, rowId: p.trgRowId, ft: p.ft, oldVal: p.wireOld, newVal: p.newVal }));
          undoStore.record(undoEntries, undoEntries.length === 1 ? 'Clear 1 cell' : `Clear ${undoEntries.length} cells`, { op: 'remove', ctx: { pageId, widgetId } });
        } catch (err) {
          // Same rule as fill and paste (T1000 S3): uncertain != refused. The grid
          // already shows what the server holds; rolling back would invent a state.
          if (err?.reconciled) { if (!err.reported) showToast(t('toast.fillUncertain')); return; }   // T1293
          failed = true;
          setBrRows(prev => prev ? prev.map(row => {
            const id = row.Id ?? row.id;
            const ps = patches.filter(p => String(p.trgRowId) === String(id));
            if (!ps.length) return row;
            const u = { ...row };
            ps.forEach(p => { u[p.dk] = p.oldVal; });
            return u;
          }) : prev);
          patches.forEach(p => red.add(p.trgRowId + ':' + p.colId));
        }
      }
      if (red.size) { setRedCells(new Set(red)); setTimeout(() => setRedCells(new Set()), 3000); }
      if (failed) showToast(t('toast.clearFailed'));
      else if (applied && skipped) showToast(t('toast.clearSkipped', { n: applied, skipped }), 'success');
      else if (applied) showToast(t('toast.clearDone', { n: applied }), 'success');
      else if (skipped) showToast(t('toast.clearNone', { skipped }));
    })();
  }, [clearExec, brSourceId, t]); // eslint-disable-line

  // Fill-handle coordinate maps (T216, S7 finish -- moved from TableGrid):
  // visual row order (displayItems) and visible column order, keyed for the
  // selection/fill drag geometry in TableBody. Empty when the handle is off.
  const rowOrderMap = useMemo(() => {
    if (!allowFillHandle) return new Map();
    const m = new Map(); let ri = 0;
    displayItems.forEach(it => { if (it.type === 'row') { m.set(String(it.row.original.Id ?? it.row.original.id), ri++); } });
    return m;
  }, [allowFillHandle, displayItems]);
  const colOrderMap = useMemo(() => {
    if (!allowFillHandle) return new Map();
    const m = new Map();
    effectiveCols.filter(c => !colHidden[c.id]).forEach((c, i) => m.set(c.id, i));
    return m;
  }, [allowFillHandle, effectiveCols, colHidden]);

  // ——— Keyboard cell cursor (T988 S2) ——————————————————————————
  // Arrows walk the 1x1 selection a plain click leaves behind (TableBody's tbody
  // mousedown); shift+arrows hold the anchor and move only the focus, so the
  // rectangle grows exactly like a shift+drag — and paste/fill then act on it.
  // Bounds come through a ref because the listener is registered once: the maps
  // above rebuild on every sort/filter/hide and a captured copy would clamp to a
  // stale row count.
  useEffect(() => { gridSizeRef.current = { rows: rowOrderMap.size, cols: colOrderMap.size }; }, [rowOrderMap, colOrderMap]);
  useEffect(() => {
    if (!allowFillHandle) return;
    const DIRS = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    const onKey = e => {
      if (_selOwner !== instanceTok.current) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const d = DIRS[e.key];
      const isEnter = e.key === 'Enter' && !e.shiftKey;
      if (!d && !isEnter) return;
      const foc = selFocusRef.current;
      if (!foc || !selAnchorRef.current) return;      // no cursor yet: leave the page alone
      // An open cell editor owns the caret — inside it the arrows are text
      // navigation. Same guard the paste handler uses.
      const el = document.activeElement;
      const tag = el && el.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || (el && el.isContentEditable)) return;
      // T988 S3, corrected S5: an editor or an overlay stacked above the grid outranks
      // it. editingCellRef covers the inline editors (they never join the escape stack,
      // they cancel from their own onKeyDown). For everything else the question is
      // "is anything open ON TOP of me", and the escape stack already answers it
      // exactly — isEscTop() is false the moment a picker registers above us.
      // The first cut asked `document.querySelector('[data-portal]')` instead, which
      // in a full app screen is essentially always true, so the arrows went dead
      // everywhere: the guard was right, the question was too broad.
      if (editingCellRef && editingCellRef.current) return;
      if (!isEscTop()) return;
      // Focus must be on the page background (where Esc / a click on a read-only cell
      // leaves it) or inside this grid. A record modal, a listbox or any other widget
      // that runs its own arrow navigation keeps its keys — the cursor left behind in
      // the grid underneath must not eat them.
      const host = scrollRef && scrollRef.current;
      const tgt = e.target;
      if (tgt && tgt !== document.body && tgt !== document.documentElement && host && !host.contains(tgt)) return;
      if (isEnter) {
        // Enter opens whatever THIS cell opens by replaying the click the user would
        // have made: editor, select dropdown, linked-record picker, attachment modal,
        // expand-row. One path, so no cell type can drift out of sync with the others
        // and this hook never has to learn what an editor is.
        const td = host && host.querySelector('td[data-ri="' + foc.ri + '"][data-ci="' + foc.ci + '"]');
        if (!td) return;
        e.preventDefault();
        td.click();
        return;
      }
      const { rows, cols } = gridSizeRef.current;
      if (rows < 1 || cols < 1) return;
      e.preventDefault();                              // do not scroll the page as well
      const ri = Math.min(Math.max(foc.ri + d[0], 0), rows - 1);
      const ci = Math.min(Math.max(foc.ci + d[1], 0), cols - 1);
      setSelFocus(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      if (!e.shiftKey) setSelAnchor(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
      // After React commits the move (the target row may still be mounting).
      requestAnimationFrame(() => _ensureVisible(scrollRef && scrollRef.current, ri, ci));
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [allowFillHandle]); // eslint-disable-line

  return {
    selAnchor, setSelAnchor,
    selFocus, setSelFocus,
    selDragging, setSelDragging,
    fillDragging, setFillDragging,
    setFillFocusSt,
    selBounds, fillBounds,
    redCells,
    rowOrderMap, colOrderMap,
  };
}
