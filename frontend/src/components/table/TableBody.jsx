// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/TableBody.jsx - table <tbody> + cell dispatch (extracted from TableGrid, S8.6)
import { flashHost } from '../../hooks/useFlashCells';
import { useState, useRef, useEffect, useMemo, useLayoutEffect, useCallback } from 'react';
import { CheckSquare, Square, ChevronRight, Inbox, Plus, GripVertical } from 'lucide-react';
import { isTouchUI } from '../../utils/touchUI';   // T711
import { longPressProps } from '../../utils/longPress';   // T711
import { useVirtualizer } from '@tanstack/react-virtual';
import { scrollingNow } from './scrollQuiet'; import { HoverRow } from './gridHover';   // T2722
import { pickRowScroller, findShellScroller } from '../../hooks/useShellStickyHeader';   // T1129 S2, T1204, T1627, T2039
import { TableTProvider } from './tableI18n';   // T1207: one useTranslation for the whole grid
import { useTranslation } from 'react-i18next';
import { Sentry, isAutomatedBrowser } from '../../observability/sentry';   // row-virt-degraded telemetry (2026-07-03); the automation guard is T1518
import CheckboxCell from './CheckboxCell';
import RatingCell from './RatingCell';
import LocationCell from './LocationCell';
import ChecklistCell from './ChecklistCell';   // T701
import LinkedRecordCell from './LinkedRecordCell';
import EditableCell from './EditableCell';
import { OVERLAY_TYPES } from '../CellEditor';
import { LINKED_FIELDS, BR_FIELD_TYPE_MAP } from './columnHelpers';
import { rowPaint, channelBlinkStyle, cellBox, CELL_INSET_Y, leadColWidth, LeadExpandButton, RowStripe } from './tableHelpers'; import TreeToggle from './TreeToggle'; import { treeLeadLabel } from '../../hooks/useTableHierarchy';   // T2085
import { useTheme } from '../../context/ThemeContext';
import { useRowReveal } from './useRowReveal';
import GroupChips, { resolveGroupChips } from './GroupChips';   // T1244
import { useTableGridBody } from './TableGridContext';   // T1479 slice 3

// T1518: the CLAMP always runs -- a degraded window is capped whoever is driving
// the browser, because that is what keeps the tab alive. Only the REPORT is
// suppressed for our own scripted runs. The same reasoning T1350 applied to
// ui-longtask, which it then did not apply here: 12 of this marker's 21 events
// were HeadlessChrome, and the one at 2026-09-03 21:53 came from our own smoke on
// beta and delivered a Telegram alert. An alert that arrives from our own CI is
// how a team learns to ignore alerts -- the exact class T1350 set out to close.
// The console.warn stays unconditional: a smoke run that trips this SHOULD say so
// in its own log, where whoever is running it will see it.
//
// T1627: out here rather than inline in TableBody because the payload grew. It is
// a side effect with named inputs and no reads from the render above it -- moving
// it changed the component's length, not its behaviour.
//
// What the fields are for: the marker used to carry the symptom and nothing that
// explains it, so the 2026-09-08 event on LIVE could not say whether the table was
// clipped for one frame or for the whole visit -- the difference between a noisy
// marker and a user staring at 400 of 787 rows. `bound` + `zone_h`/`content_h`
// name the element the virtualizer took for its viewport and how tall it thought
// it was; `zone_grows` says whether that element could ever have scrolled.
function reportDegradedWindow({ rows, cap, items, bound, zoneGrows, zone }) {
  if (window.__edabloRowVirtDegradedSent) return;
  window.__edabloRowVirtDegradedSent = true;
  try {
    console.warn('[TableBody] row virtualization degraded:', rows, 'rows in one window — capped to', cap,
      '| bound to', bound, '| zoneGrows', zoneGrows,
      '| zone', zone ? `${zone.clientHeight}/${zone.scrollHeight}` : 'n/a');
    if (!isAutomatedBrowser()) Sentry.captureMessage('row-virt-degraded', {
      level: 'warning',
      // Pinned like the other performance markers (T1133): unpinned, GlitchTip
      // groups on the minified calling stack, which changes every build, so one
      // marker becomes a fresh issue per release. This one proved the point --
      // it split into two issues on its first day out (113, 114, 2026-08-22).
      fingerprint: ['row-virt-degraded'],
      extra: {
        window_rows: rows, path: window.location?.pathname, items, bound,
        zone_grows: zoneGrows,
        zone_h: zone ? zone.clientHeight : null,
        content_h: zone ? zone.scrollHeight : null,
      },
    });
  } catch { /* telemetry must never break rendering */ }
}

// T1912: the row badges ("New position", "Will be filtered", fresh-dup msg)
// straddle the row's bottom edge -- on the LAST row that edge is the sticky
// footer (z 10), which hid them. Last row flips the badge above its top edge;
// a lone row has no edge free on either side, so it stays inside the row.
// (With frozen columns every lead <td> is its own z 6 context, so a badge row's
// lead cell goes to 7 or the NEXT row's lead cell paints over its badge.)
const rowBadgePos = (i, n) => (i < n - 1 ? { bottom: -9 } : (i > 0 ? { top: -9 } : { bottom: 1 }));

// T2039: everything that can move the row-scroller margin besides the zone's own
// size. The margin is the tbody's offset inside the page shell, and content ABOVE
// the table moves it without resizing the zone -- a pivot that loads after this
// grid pushed it down by its whole height, the margin stayed short, the
// virtualizer read a deeper offset than the real one and a white gap grew over
// the rows while scrolling (wingtip, 2026-10-25). So: window resize (as
// before), the shell's content resizing, and once per frame while the shell
// scrolls. onChange re-measures; its <2px guard keeps a healthy page at zero
// re-renders. Returns the cleanup.
function watchRowScrollerMargin(zone, ro, onChange) {
  window.addEventListener('resize', onChange);
  const shell = findShellScroller(zone);
  let raf = 0;
  const onScroll = () => {
    if (raf) return;
    raf = requestAnimationFrame(() => { raf = 0; onChange(); });
  };
  if (shell) {
    shell.addEventListener('scroll', onScroll, { passive: true });
    if (ro) for (const child of shell.children) ro.observe(child);
  }
  return () => {
    window.removeEventListener('resize', onChange);
    if (shell) shell.removeEventListener('scroll', onScroll);
    if (raf) cancelAnimationFrame(raf);
  };
}

// T2329: getItemKey is one of virtual-core's measurement memo deps, so an
// inline arrow (a new function every render) re-measured EVERY item on EVERY
// render -- 8k rows on the invoices page, i.e. an O(n) walk per hover, per
// aggregate/tab-count answer, per poll (GlitchTip #115). Stable while the
// items are; rowPx is a dep on purpose: estimateSize is NOT a memo dep, so a
// row-height change has to invalidate the measurements through this key.
function useRowVirtualKeys(displayItems, rowPx) {
  const estimateRowSize = useCallback((idx) => (displayItems[idx] && displayItems[idx].type === 'row' ? rowPx : 34), [displayItems, rowPx]);
  const getRowKey = useCallback((idx) => {
    const it = displayItems[idx];
    if (!it) return idx;
    return it.type === 'row' ? 'r' + String(it.row.original.Id ?? it.row.original.id ?? it.row.id) : 'g' + it.group.pathKey;
  }, [displayItems, rowPx]); // eslint-disable-line react-hooks/exhaustive-deps -- rowPx: see above
  return { estimateRowSize, getRowKey };
}

export default function TableBody() {
  const { t: tb } = useTranslation('common'); const expandLabel = tb('chrome.expandRecord', { ns: 'table' });   // T2295: once per grid -- TableBody IS the TableTProvider, so useTableT() cannot see it here
  // T1479 slice 3: these 94 values arrive through context, not as props.
  // They were listed once here and once at the call site in TableGrid;
  // the second list is gone. Defaults stay where they were -- destructuring
  // a context object applies them exactly as a parameter list did.
  const {
    flashCells,
    table,
    displayItems,
    effectiveCols,
    colHidden,
    allowCopy,
    allowDelete,
    allowBulkEdit,
    canSelect,   // copy, delete, bulk edit or a button for the selected rows (TableGrid)
    allowPublicLink,
    publicLinkActiveRowId,
    onUnlink,
    allowFillHandle,
    gridLinesH = true,
    gridLinesV = true,
    allowAdd,
    activeGrouping,
    colsReady,
    colorRules,
    schemaMapRef,
    rowPx,
    freshDupIdSet,
    freshDups,
    movedIds,
    pendingFilterRowId,
    gridHover,   // T2722: what the mouse is over; each row reads its own part
    selectedRows,
    setSelectedRows,
    rowMenuOpenId,
    setRowMenuOpenId,
    setRowMenuAnchor,
    onToggleGroup,
    getGroupDisplayValue,
    setSelAnchor,
    setSelFocus,
    setSelDragging,
    selAnchor,
    selFocus,
    selBounds,
    fillBounds,
    fillDragging,
    setFillDragging,
    setFillFocusSt,
    redCells,
    rowOrderMap,
    colOrderMap,
    isLocked,
    fieldType,
    editingCell,
    setEditingCell,
    commitCell,
    brRows,
    setBrRows,
    brSourceId,
    dataKeyRef,
    patchCell,
    onPatch,
    linkedFieldsRef,
    widgetColConfig,
    widgetColConfigRef,
    setErrorCell,
    errorCell,
    setAttachmentModal,
    setRtPreview,
    setExpandCell,
    durationFmtRef,
    colForceTzRef,
    multiSelectSaves,
    richTextCols,
    statusColors,
    getOptions,
    getCollaboratorOptions,
    getLinkText,
    getLabel,
    colAlign,
    fieldTitlesRef,
    handleAddRow,
    allowEnlarge = false,
    handleEnlargeRow,
    lastCheckedIdxRef,
    groupStatsRow = null, treeCtl = null, treeOn = false,   // T2085: hierarchy (treeCtl null while grouping wins)
    groupChips = null,   // T1244: typeConfig.groupChips -- subtotals on group headers
    scrollRef = null,
    // T1627: Auto height and NOT full-bleed -- height cap Infinity, so the zone
    // grows to its content and never scrolls (TableGrid's `!allowWindowed`).
    zoneGrows = false,
    frozenColsMap = null,
    colWindow = null,
    showLeadCol = true,
    leadColMode = 'order',
    cfgPageId = null,
    cfgWidgetId = null, cfgViewId = null,   // T2334: the active view -- the server judges a column's "+ New" for THAT view
    // T195: manual row reorder. {onDrop(srcRowId, targetRowId, before)} -- rendered
    // as a grab handle in the lead column + HTML5 drag-over/drop on rows. Native
    // HTML5 DnD on purpose: rows are virtualized, and the browser own drag
    // autoscroll + per-row drop targets survive windowing where a dnd-kit
    // SortableContext (which wants the full list mounted) does not.
    manualDrag = null,
  } = useTableGridBody();
  const _touchUI = isTouchUI();   // T711: per render, cheap (one dataset read / matchMedia)
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  // T1244: bind the configured subtotal chips to the live schema ONCE, not once
  // per rendered header -- a table with 300 groups draws 300 of them. It happens
  // here rather than in TableGrid because schemaMapRef and dataKeyRef already
  // arrive here, and TableGrid sits exactly on its size cap. Resolution DROPS a
  // chip whose field is gone: a stale reference has to go quiet, never answer 0.
  // effectiveCols is the dep that stands in for "the schema has resolved" --
  // the two are refs and settle together.
  const _grouped = !!groupStatsRow;
  const resolvedGroupChips = useMemo(
    () => (_grouped ? resolveGroupChips(groupChips, schemaMapRef.current, dataKeyRef.current) : []),
    [groupChips, _grouped, effectiveCols], // eslint-disable-line
  );
  // T195 manual drag: current drop marker + the dragged row id (ref: dragstart
  // and drop happen across different <tr> instances).
  const [dropMark, setDropMark] = useState(null);
  const dragIdRef = useRef(null);
  // -- Row virtualization (F13): only the visible window is mounted; spacer
  // rows keep the scrollbar honest. i stays the ABSOLUTE index into
  // displayItems so shift-range selection and zebra striping are unchanged.
  // T1129 S2: when the zone has no inner vertical scroll (Auto height,
  // non-full-bleed) the virtualizer bound to the zone degenerates - its
  // "viewport" is the full content, the window covers the whole dataset and
  // the 400-row hard cap below clips the table permanently. In that case bind
  // the virtualizer to the shell scroller instead (the element that actually
  // scrolls, same walk as the T1108 pinned header) with scrollMargin = the
  // tbody's offset inside the shell. Windows return to the normal ~40-80 rows
  // at any dataset size. Fixed / full-bleed / capped keep the zone binding.
  const [shellBind, setShellBind] = useState(null); // { el, margin } | null
  // T1191: WHICH element we bind to is debounced; the margin is not. Changing
  // the bound element makes virtual-core's _willUpdate re-subscribe and then
  // replay its remembered offset onto the NEW element
  // (_scrollToOffset(getScrollOffset()) -- two different coordinate spaces), so
  // a spurious flip dumps the zone's offset (0) onto the page shell. Re-rendering
  // the table makes the zone report scrollHeight === clientHeight for a single
  // frame, which was enough: hiding a column threw the whole page back to the
  // top (measured 2026-08-27 on sandbox -- shell 392 -> 0 within ~160ms, binding
  // back on the zone ~400ms later, nothing left to restore the page). A settle
  // window swallows that blip; a real change (Auto <-> Fixed, entering
  // full-bleed) persists and passes straight through it.
  // The margin half stays immediate on purpose: it never changes what
  // getScrollElement() returns, so it cannot trigger the re-bind, and the spacer
  // rows below need it current.
  const boundElRef = useRef(null);   // element we last decided on (mirrors shellBind.el)
  const hasBoundRef = useRef(false); // first decision is immediate -- see below
  const pendingRestoreRef = useRef(null); // { el, top } to put back after a re-bind
  useEffect(() => {
    const zone = scrollRef ? scrollRef.current : null;
    if (!zone) return undefined;
    const SETTLE_MS = 200;
    let settleTimer = 0;
    const commit = (next) => {
      // Second line of defence, for a binding change that is REAL and therefore
      // passes the settle window (the designer switches height Auto <-> Fixed
      // while the page is scrolled). virtual-core writes only when it binds TO
      // an element -- unbinding returns early on !scrollElement -- so only the
      // incoming one can be clobbered. Remember where it stands; the layout
      // effect below puts it back after _willUpdate has had its say.
      const incoming = next ? next.el : null;
      if (incoming && incoming !== boundElRef.current) {
        pendingRestoreRef.current = { el: incoming, top: incoming.scrollTop };
      }
      boundElRef.current = incoming;
      setShellBind((prev) => {
        if (!next) return prev === null ? prev : null;
        return (prev && prev.el === next.el && Math.abs(prev.margin - next.margin) < 2) ? prev : next;
      });
    };
    // T1204 / T1627: the WHOLE "which element do the rows window against" decision
    // lives beside findShellScroller (useShellStickyHeader) -- config first, then
    // geometry. Splitting it is what let a zone caught mid-growth pass for a
    // scroller on LIVE; see there for the measurement behind both halves.
    const measure = () => {
      const shell = pickRowScroller(zone, zoneGrows);
      if (!shell) return null;
      const anchor = zone.querySelector('table > tbody') || zone;
      const margin = Math.max(0, Math.round(
        anchor.getBoundingClientRect().top - shell.getBoundingClientRect().top + shell.scrollTop
      ));
      return { el: shell, margin };
    };
    // force=true means "the settle window closed -- apply whatever it measures
    // NOW". A blip has reverted by then and this is a no-op; a real change is
    // still there and gets applied. Without the re-measure the window would only
    // delay the flip, not filter it.
    const compute = (force) => {
      const next = measure();
      const sameEl = (next ? next.el : null) === boundElRef.current;
      // The FIRST decision must land before the first paint: bound to a zone
      // that does not scroll, the window covers the whole dataset and the
      // 400-row hard cap below clips the table.
      if (!hasBoundRef.current || force || sameEl) {
        hasBoundRef.current = true;
        if (settleTimer) { clearTimeout(settleTimer); settleTimer = 0; }
        commit(next);
        return;
      }
      // Anchored to the FIRST divergence, deliberately not restarted per tick:
      // the ResizeObserver fires repeatedly while a table re-renders, and
      // restarting the window on every tick would postpone a real change for as
      // long as the resizing lasts.
      if (settleTimer) return;
      settleTimer = setTimeout(() => { settleTimer = 0; compute(true); }, SETTLE_MS);
    };
    const onResize = () => compute(false);
    compute(false);
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onResize) : null;
    if (ro) ro.observe(zone);
    const unwatchMargin = watchRowScrollerMargin(zone, ro, onResize);   // T2039
    return () => {
      if (settleTimer) clearTimeout(settleTimer);
      if (ro) ro.disconnect();
      unwatchMargin();
    };
  }, [scrollRef, displayItems.length, zoneGrows]);

  const { estimateRowSize, getRowKey } = useRowVirtualKeys(displayItems, rowPx);   // T2329
  const rowVirtualizer = useVirtualizer({
    count: displayItems.length,
    getScrollElement: () => (shellBind ? shellBind.el : (scrollRef ? scrollRef.current : null)),
    scrollMargin: shellBind ? shellBind.margin : 0,
    estimateSize: estimateRowSize,
    getItemKey: getRowKey,
    overscan: 12,
  });
  // T1191: declared AFTER useVirtualizer on purpose. virtual-core's _willUpdate
  // runs in a layout effect owned by that hook, so a layout effect declared
  // below it runs LATER in the same commit -- which is the only place the
  // replayed offset can be undone. Only reverts what actually moved.
  useLayoutEffect(() => {
    const p = pendingRestoreRef.current;
    if (!p) return;
    pendingRestoreRef.current = null;
    if (p.el.isConnected && Math.abs(p.el.scrollTop - p.top) > 1) p.el.scrollTop = p.top;
  }, [shellBind]);
  // T230: reveal-in-context — scroll to + flash a row targeted from GlobalSearch.
  // Lives here (not TableGrid) because the row virtualizer and tr[data-row-id]
  // are owned by this component; cfgWidgetId/brSourceId scope the payload match.
  const revealRowId = useRowReveal({
    widgetId: cfgWidgetId, tableId: brSourceId,
    displayItems, rowVirtualizer, scrollRef,
  });
  const _virtualRowsRaw = rowVirtualizer.getVirtualItems();
  // HARD SAFETY CAP (2026-07-03, "click during load" freeze): in a degenerate
  // render pass the virtualizer window can cover the ENTIRE dataset — seen live
  // when a mode-pill click mid-load flickers fullBleed/height state, the scroll
  // container momentarily loses its height bound and element-scroll
  // virtualization returns ALL items (the documented non-full-bleed-Auto trap).
  // With 4298 rows x wide tables that one pass synchronously mounts millions of
  // DOM nodes and the corrective pass deletes them node-by-node — CPU-profiled
  // as minutes of removeChild inside React's commitDeletion; keyboard + mouse
  // dead, no error thrown, telemetry timers silenced. Clamp any pathological
  // window to the first 400 rows (normal windows are ~40-80 incl. overscan, so
  // this NEVER fires in healthy operation) and report it so the underlying
  // state flicker stays visible in GlitchTip.
  const _ROW_RENDER_HARD_CAP = 400;
  const _virtualRows = _virtualRowsRaw.length > _ROW_RENDER_HARD_CAP
    ? _virtualRowsRaw.slice(0, _ROW_RENDER_HARD_CAP)
    : _virtualRowsRaw;
  if (_virtualRowsRaw.length > _ROW_RENDER_HARD_CAP) reportDegradedWindow({
    rows: _virtualRowsRaw.length, cap: _ROW_RENDER_HARD_CAP, items: displayItems.length,
    bound: shellBind ? 'shell' : 'zone', zoneGrows, zone: scrollRef ? scrollRef.current : null,
  });
  // T1129 S2: with a shell binding, virtual item start/end include the
  // scrollMargin - subtract it so the spacer rows stay in list coordinates.
  const _sm = shellBind ? shellBind.margin : 0;
  const _padTop = _virtualRows.length > 0 ? Math.max(0, _virtualRows[0].start - _sm) : 0;
  const _padBottom = _virtualRows.length > 0 ? Math.max(0, rowVirtualizer.getTotalSize() - (_virtualRows[_virtualRows.length - 1].end - _sm)) : 0;
  // NOTE: deliberately NO rowVirtualizer.measureElement (see the <tr> below).
  // Rows are fixed-height (estimateSize returns the exact rowPx / 34px), so
  // dynamic DOM measurement is unnecessary — and harmful: attaching a measure
  // ref makes react-virtual read getBoundingClientRect() on every rendered row
  // after each DOM mutation, forcing a synchronous reflow. On a fast Raw Data
  // table switch (skeleton -> first paint -> background col-fill = several
  // re-render passes in quick succession) that thrash froze the main thread for
  // ~3s (Chrome trace: 1.37s forced reflow in react-virtual + 1.02s cascaded
  // style recalc over 7k elements). The column virtualizer already follows this
  // exact estimate-only pattern (getSize() from state, no measureElement). If
  // variable row heights are ever introduced, re-add measurement behind a flag
  // ONLY for that mode.
  const rowIndexMap = {};
  let _rowNumCtr = 0;
  for (const it of displayItems) { if (it.type === 'row') { _rowNumCtr++; rowIndexMap[it.row.original.Id ?? it.row.original.id] = _rowNumCtr; } }
  // T833: the shift+click selection guard CANNOT live on the row's React onMouseDown.
  // In edit mode InterfaceCanvas mounts a capture-phase mousedown listener on the grid
  // container that stopPropagation()s everything outside its drag/resize handles
  // (InterfaceCanvas.jsx ~321), and React delegates onMouseDown to the app ROOT - which
  // sits above that container - so the row handler never runs in Designer. onClick is a
  // separate native event and is untouched, which is why the symptom split: the checkbox
  // range selected fine while the selection guard was silently dead. Document capture
  // runs before any descendant's capture, so the guard belongs there and nowhere else.
  useEffect(() => {
    if (!canSelect) return undefined;
    const onDown = (e) => {
      if (!e.shiftKey || !e.target?.closest?.('[data-row-select-cell]')) return;
      // Drop the anchor the previous plain click left behind BEFORE the default action
      // runs - with no anchor there is nothing to extend from - and cancel the default
      // too. Only under shiftKey, so the HTML5 drag of the reorder handle still works.
      try { window.getSelection()?.removeAllRanges(); } catch { /* no Selection API */ }
      e.preventDefault();
    };
    document.addEventListener('mousedown', onDown, true);
    return () => document.removeEventListener('mousedown', onDown, true);
  }, [canSelect]);

  // Lead column (row numbers + row-op selection cell) is independent: it renders
  // when EITHER row numbers are requested (showLeadCol) OR a row operation needs
  // the selection cell. The two triggers are orthogonal — showLeadCol must work
  // on its own, without allowCopy/allowDelete/allowEnlarge.
  const hasLeadCol = showLeadCol || canSelect || allowEnlarge;
  // T988 S2: a 1x1 selection is the cell CURSOR, not a range. The hover fill corner is
  // suppressed while a RANGE is up (a handle on every cell under a live rectangle would
  // be ambiguous), but suppressing it for the cursor too would mean that after any click
  // — and a click now always leaves a cursor — no other cell ever offers its handle again.
  const _selIsRange = !!selBounds && (selBounds.r1 !== selBounds.r2 || selBounds.c1 !== selBounds.c2);
  // T850: the tbody mousedown handlers below (shift+drag rectangular select,
  // click-elsewhere-to-clear) are dead in Designer for the same reason the fill
  // handle was -- the canvas guard eats the event in capture before React's
  // root-delegated handler can run. data-canvas-interactive is that guard's opt-in
  // list; only grids that actually own cell selection ask to be let through.

  // ── Row renderers ──────────────────────────────────────────────────────────
  // T1180: these were IIFEs nested inside the table body's JSX -- the row
  // renderer alone ran 210 lines with a second 118-line IIFE inside it, so the
  // <tbody> below read as ONE expression from `{_virtualRows.map(` to `})}`
  // two hundred lines later, and a diff touching any of it could only say
  // "that region changed". Naming them costs nothing at runtime (the bodies
  // were re-created per row either way) and turns the map into a dispatch that
  // fits on a screen. The bodies themselves are unchanged: `git diff -w` shows
  // only the wrappers moving.

  const renderGroupStatsRow = () => {
    const statsColSpan = (effectiveCols.filter(c => !colHidden[c.id]).length + (hasLeadCol ? 2 : 0)) || 1;
    return (
      <tr key="_group_stats" style={{ height: 30, background: 'var(--canvas)', borderBottom: '1px solid var(--line)' }}>
        <td colSpan={statsColSpan} className="text-2xs" style={{ padding: '0 12px', color: 'var(--fg-faint)', verticalAlign: 'middle' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 4, position: 'sticky', left: 12 }}>
            <button data-tap
              onClick={groupStatsRow.anyCollapsed ? groupStatsRow.onExpandAll : groupStatsRow.onCollapseAll}
              title={groupStatsRow.anyCollapsed ? tb('tree.expandAll') : tb('tree.collapseAll')}
              style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '1px 3px', lineHeight: 0, color: 'var(--fg-faint)', transition: 'color 0.15s' }}
              className="hover:text-accent">
              <ChevronRight size={14} style={{ transform: groupStatsRow.anyCollapsed ? 'rotate(0deg)' : 'rotate(90deg)', transition: 'transform 0.15s' }} />
            </button>
            <span>{groupStatsRow.label ?? <>{tb('viewState.groupCount', { count: groupStatsRow.groupCount })} &middot; {tb('viewState.recordCount', { count: groupStatsRow.recordCount })}</>}</span>
            {/* T1244: the grand total, from the same code that fills the group
                headers below -- so the bar can never disagree with the rows it
                summarises. Every row in the model, collapsed groups included. */}
            {resolvedGroupChips.length > 0 && (
              <GroupChips chips={resolvedGroupChips} rows={table.getRowModel().rows} />
            )}
          </span>
        </td>
      </tr>
    );
  };

  const renderGroupHeaderRow = (item, i) => {
    const { group, depth, isCollapsed } = item;
    const visCols = effectiveCols.filter(col => !colHidden[col.id]).length + (hasLeadCol ? 2 : 0) || 1;
    return (
      <tr key={group.pathKey} data-index={i}
        style={{ height: 34, background: depth === 0 ? 'var(--surface-2)' : 'var(--canvas)' }}
        className="border-b border-line hover:bg-accent-bg/50 cursor-pointer select-none"
        onClick={() => onToggleGroup(group)}>
        <td colSpan={visCols} style={{ padding: 0, borderRight: 'none' }}>
          <div style={{ display:'flex', alignItems:'center', gap:6, paddingLeft: 8 + depth * 24, height: 34, position:'sticky', left:0, width:'max-content' }}>{/* T1941: the label rides the left edge while the grid scrolls sideways */}
            <ChevronRight size={14} style={{ transform: isCollapsed ? 'none' : 'rotate(90deg)', transition:'transform 0.15s', color:'var(--fg-muted)', flexShrink:0 }} />
            {getGroupDisplayValue(group.fieldId, group.rawVal)}
            <span className="text-2xs" style={{ color:'var(--fg-muted)', background:'var(--line)', padding:'1px 7px', borderRadius:'calc(8px * var(--radius-factor, 1))', fontWeight:600 }}>{group.rows.length}</span>
            {/* T1244: subtotals. Beside the name, so they survive the two moments
                they matter most -- a COLLAPSED group and a table scrolled past its
                numeric columns. group.rows is this node's own slice at this depth,
                so a parent sums what its children sum. */}
            {resolvedGroupChips.length > 0 && <GroupChips chips={resolvedGroupChips} rows={group.rows} />}
          </div>
        </td>
      </tr>
    );
  };

  const renderDataRow = (item, i, hover) => {
    const { row } = item;
    const _rawRow = row.original;
    // T276: rules first, then colorRules.<channel>Field (single-select
    // fallback); fromField hues are the final chip color, rule hues
    // keep the pastel mix (rowBgColor below).
    const _isPath = !!item.tree?.path, { border: _border, bg: _bg, borderColor: _borderColor, bgColor: _bgColor } =   // T2274: a path row (ancestor of a hit) = structure: muted, no colour rule (Tree widget, T1393)
      _isPath ? {} : rowPaint(colorRules, _rawRow, schemaMapRef.current, _isDark);
    const _borderActive = !!_border;
    const _bgActive     = !!_bg;
    // T773 S2: the left border lives on the lead/first CELL, not on
    // the row, so its blink is applied down there — here only the
    // background channel.
    const _bdBlink      = channelBlinkStyle(null, null, _border);
    const _rowId = _rawRow.Id ?? _rawRow.id ?? row.id;
    const _isFreshDup = freshDupIdSet.has(_rawRow.Id ?? _rawRow.id);
    const _fdEntry = _isFreshDup ? freshDups[_rowId] : null;
    const _fdStatus = _fdEntry?.status ?? 'ok';
    const _fdMsg = _fdEntry?.msg ?? '';
    const _trStyle = {
      height: rowPx, ...(item.tree?.level === 0 && item.tree.hasKids && !_bgActive ? { backgroundColor: 'var(--surface-2)' } : {}),   // T2085 C
      ..._bgActive     ? { backgroundColor: _bgColor } : {},
      // T773 S2: blink is spread BEFORE the reveal/flash block on
      // purpose — that branch sets `animation: edabloFlash`, which
      // then overrides the pulse for its 1.45s and hands the row
      // back afterwards. Precedence falls out of source order.
      ...(channelBlinkStyle(_bg, _bgColor, null) ?? {}),
      ...((revealRowId != null && String(_rowId) === revealRowId) ? { boxShadow: 'inset 0 0 0 2px var(--accent)', animation: 'edabloFlash 1.45s ease-out' } :
        (publicLinkActiveRowId != null && _rowId === publicLinkActiveRowId) ? { boxShadow: 'inset 0 0 0 2px var(--accent)' } :
        (_rowId === pendingFilterRowId) ? { boxShadow: 'inset 0 0 0 2px #16a34a' } :
        (_isFreshDup && _fdStatus !== 'ok') ? { boxShadow: 'inset 0 0 0 2px var(--accent)' } :
        movedIds.has(_rowId) ? { boxShadow: 'inset 0 0 0 2px var(--accent)' } : {}),
      // Optimistic row (tmp_* id): dim slightly as an "saving in the
      // background" signal, but stay editable -- edits are buffered on
      // the row (_pendingEdits) and flushed once the real row lands, so
      // the user can start editing the duplicate without waiting.
      ...(_rawRow._optimistic ? { opacity: 0.6 } : _isPath ? { opacity: 0.5 } : {}),
      ...(manualDrag && dropMark && dropMark.id === _rowId ? { boxShadow: dropMark.before ? 'inset 0 2px 0 0 var(--accent)' : 'inset 0 -2px 0 0 var(--accent)' } : {}),
    };
    // T711: on touch there is no hover, so the lead-cell glyph (select box /
    // open-record arrow) is shown for every row; the tap already worked, the
    // cue did not exist.
    const _isRowHovered = hover.isHovered || _touchUI;
    const _isRowSelected = selectedRows.has(_rowId);
    // Lead column label: optimistic rows show nothing (tmp ID is meaningless to the user)
    const _leadLabel = (!showLeadCol || _rawRow._optimistic) ? '' : item.tree ? treeLeadLabel(item.tree, treeCtl?.lead) : (leadColMode === 'rowid' ? (_rowId != null ? String(_rowId) : '') : (rowIndexMap[_rowId] ?? ''));
    // T1180: the cell run of ONE row -- windowing, frozen columns,
    // selection geometry and the per-cell props. Named rather than
    // left as an IIFE because it is 115 lines long and sat in the
    // middle of the JSX it belongs to, with nothing announcing where
    // it started or what it produced.
    const renderRowCells = () => {
      const _cells = row.getVisibleCells().filter(cell => !colHidden[cell.column.id]);
      let _seq;
      if (colWindow) {
        // T109-S2: windowed cells. Frozen (sticky) cells always render; the rest
        // are windowed with pad-td's reserving off-screen width so alignment with
        // header/footer + horizontal scroll stay exact. Selection/fill indices are
        // identity-based (colOrderMap/rowOrderMap) so windowing never disturbs them.
        const _fro = _cells.filter(c => colWindow.frozenIds.has(c.column.id));
        const _rest = _cells.filter(c => !colWindow.frozenIds.has(c.column.id));
        _seq = [
          ..._fro.map((cell, i) => ({ cell, cellIdx: i })),
          { pad: colWindow.padLeft, key: '_bpadL' },
          ...colWindow.items.map(vi => ({ cell: _rest[vi.index], cellIdx: vi.index })),
          { pad: colWindow.padRight, key: '_bpadR' },
        ];
      } else {
        _seq = _cells.map((cell, _cellIdx) => ({ cell, cellIdx: _cellIdx }));
      }
      return _seq.map((d) => {
      if (d.pad != null) return d.pad > 0 ? <td key={d.key} aria-hidden="true" style={{ width: d.pad, padding: 0, border: 'none' }} /> : null;
      const cell = d.cell; const _cellIdx = d.cellIdx;
      if (!cell) return null;
      const _applyFirstBorder = _cellIdx === 0 && _borderActive && !hasLeadCol;
      const colId      = cell.column.id;
      const locked     = isLocked(colId);
      const editorType = fieldType(colId);
      // T96: hoist linkedFieldCfg + canEdit above _cellHL so the editable-fill highlight can key off canEdit (applies uniformly to every cell type via _cellHL)
      const _schemaForLink = schemaMapRef.current[colId];
      const linkedFieldCfg = LINKED_FIELDS[colId]
        ?? linkedFieldsRef.current[colId]
        ?? (BR_FIELD_TYPE_MAP[_schemaForLink?.uidt] === 'linkedRecord'
            ? { field: colId, rawKey: colId, labelKey: 'value', multi: _schemaForLink.link_row_multiple_relationships !== false,
                linkTableId: _schemaForLink.link_row_table_id ?? null,
                allowAddLinked: _schemaForLink.allowAddLinked === true,
                addLinkedFormId: _schemaForLink.addLinkedFormId ?? null,
                addRoles: _schemaForLink.addRoles ?? null }
            : null);
      const canEdit = !locked && editorType !== 'readonly' && editorType !== 'autoNumber' && !(editorType === 'linkedRecord' && !linkedFieldCfg);
      const isEditing  = editingCell?.rowId === (row.original.Id ?? row.original.id) && editingCell?.colId === colId;
      const isOverlay  = OVERLAY_TYPES.has(editorType);
      const rowId      = row.original.Id ?? row.original.id ?? row.id;
      // ── Fill Handle: per-cell helpers ──────────────────────────
      const _ri = allowFillHandle ? (rowOrderMap.get(String(rowId)) ?? -1) : -1;
      const _ci = allowFillHandle ? (colOrderMap.get(colId) ?? -1) : -1;
      const _inSel  = allowFillHandle && selBounds  && _ri >= 0 && _ci >= 0 && _ri >= selBounds.r1  && _ri <= selBounds.r2  && _ci >= selBounds.c1  && _ci <= selBounds.c2;
      const _inFill = allowFillHandle && fillBounds && _ri >= 0 && _ci >= 0 && _ri >= fillBounds.r1 && _ri <= fillBounds.r2 && _ci >= fillBounds.c1 && _ci <= fillBounds.c2;
      const _isHoveredCell = allowFillHandle && !_selIsRange && !fillDragging && hover.cellKey === String(_ri) + ':' + String(_ci);
      // T204: computed here (before the Checkbox/LinkedRecord/Rating early
      // returns below) so all editable cell types can render the fill-handle
      // corner via the shared FillHandleCorner helper, not just plain cells
      // that fall through to EditableCell.
      const _isFillCorner = allowFillHandle && !fillDragging && canEdit && (
        (selBounds && _ri === selBounds.r2 && _ci === selBounds.c2) || _isHoveredCell
      );
      const _fh = { isFillCorner: _isFillCorner, ri: _ri, ci: _ci, selBounds, setSelAnchor, setSelFocus, setFillDragging, setFillFocusSt };
      const _isRedCell    = allowFillHandle && redCells.has(rowId + ':' + colId);
      const _cellBase = allowFillHandle ? { borderRight: '1px solid var(--line)', borderBottom: '1px solid var(--line)' } : { borderRight: gridLinesV ? '1px solid var(--surface-2)' : undefined, borderBottom: gridLinesH ? '1px solid var(--surface-2)' : undefined };
      const _cellHL = { ..._cellBase, ...(_cellIdx === 0 && item.tree ? { paddingLeft: item.tree.level * 16, ...(item.tree.hasKids ? { fontWeight: 600 } : {}) } : {}), ...(_applyFirstBorder ? { borderLeft: `3px solid ${_borderColor}`, ...(_bdBlink ?? {}) } : {}), ...(_isRedCell ? { boxShadow: 'inset 0 0 0 2px #ef4444' } : _inSel ? { backgroundColor: 'rgb(var(--accent-tint-rgb) / 0.09)', boxShadow: 'inset 0 0 0 1px rgb(var(--accent-rgb) / 0.4)' } : _inFill ? { backgroundColor: 'rgb(var(--accent-tint-rgb) / 0.05)', boxShadow: 'inset 0 0 0 1px rgb(var(--accent-rgb) / 0.25)' } : (_isRowHovered && canEdit) ? { boxShadow: 'inset 0 0 0 1px var(--cell-edit-border)', borderRadius: 'calc(8px * var(--radius-factor, 1))' } : {}) };
      const _cellDA = allowFillHandle && _ri >= 0 && _ci >= 0 ? { 'data-ri': _ri, 'data-ci': _ci } : {};
      if (flashCells && flashCells[rowId + ':' + colId]) {
        _cellHL.animation = 'edabloFlash 1.45s ease-out';
        Object.assign(_cellDA, flashHost(true, rowId + ':' + colId, row.original?._lmb));
      }

      // —— Frozen column panel (sticky): left offset from frozenColsMap ——
      const _frozenLeft = frozenColsMap?.[colId];

      // —— Checkbox: direct toggle ————————————————
      if (editorType === 'checkbox') {
        return <CheckboxCell key={cell.id} cell={cell} rowPx={rowPx} cellHL={_cellHL} cellDA={_cellDA} locked={locked} row={row} colId={colId} rowId={rowId} brRows={brRows} dataKeyRef={dataKeyRef} fieldTitlesRef={fieldTitlesRef} setBrRows={setBrRows} patchCell={patchCell} brSourceId={brSourceId} onPatch={onPatch} checkboxStyle={schemaMapRef.current[colId]?.checkboxStyle} frozenLeft={_frozenLeft} fh={_fh} />;
      }

      // —— Linked record: LinkedRecordPicker when unlocked (cfg + canEdit hoisted above — T96) ——
      if (editorType === 'linkedRecord' && !locked && linkedFieldCfg) {
        return <LinkedRecordCell key={cell.id} cell={cell} rowPx={rowPx} cellHL={_cellHL} cellDA={_cellDA} linkedFieldCfg={linkedFieldCfg} row={row} colId={colId} rowId={rowId} dataKeyRef={dataKeyRef} fieldTitlesRef={fieldTitlesRef} widgetColConfig={widgetColConfig} sortAlpha={!!schemaMapRef.current[colId]?.sortAlphabetically} brSourceId={brSourceId} brRows={brRows} setBrRows={setBrRows} setErrorCell={setErrorCell} errorCell={errorCell} onPatch={onPatch} pageId={cfgPageId} cfgWidgetId={cfgWidgetId} viewId={cfgViewId} isRowHovered={_isRowHovered} frozenLeft={_frozenLeft} fh={_fh} />;
      }

      // —— Rating: interactive icons directly in cell ——
      if (editorType === 'rating') {
        return <RatingCell key={cell.id} cell={cell} rowPx={rowPx} cellHL={_cellHL} cellDA={_cellDA} locked={locked} row={row} colId={colId} rowId={rowId} dataKeyRef={dataKeyRef} commitCell={commitCell} ratingStyle={schemaMapRef.current[colId]?.ratingStyle} frozenLeft={_frozenLeft} fh={_fh} />;
      }

      // —— Regular / readonly cell (canEdit hoisted above — T96; _isFillCorner hoisted above — T204) ——
      // T829: Location — virtual type flagged in field_meta on a text/long_text
      // column; wins over the plain-text editor so the cell edits via the
      // location panel and renders a pin chip instead of raw JSON.
      // T701: Checklist -- the same arrangement on a long_text column.
      const VirtualCell = schemaMapRef.current[colId]?.location ? LocationCell : schemaMapRef.current[colId]?.checklist ? ChecklistCell : null;
      if (VirtualCell) {
        return <VirtualCell key={cell.id} cell={cell} rowPx={rowPx} cellHL={_cellHL} cellDA={_cellDA} locked={locked || !canEdit} row={row} colId={colId} rowId={rowId} dataKeyRef={dataKeyRef} commitCell={commitCell} frozenLeft={_frozenLeft} fh={_fh} />;
      }
      const isCellError = errorCell?.rowId === rowId && errorCell?.colId === colId;
      const cellErrorMsg = isCellError ? (errorCell?.msg ?? null) : null;
      return (
        <EditableCell
          key={cell.id}
          cell={cell} row={row} rowPx={rowPx} colId={colId} editorType={editorType}
          isEditing={isEditing} isOverlay={isOverlay} rowId={rowId}
          canEdit={canEdit} isCellError={isCellError} cellErrorMsg={cellErrorMsg} _isFillCorner={_isFillCorner}
          _cellHL={_cellHL} _cellDA={_cellDA} _ri={_ri} _ci={_ci}
          setHoveredExpandCell={gridHover.setExpandCell} hoveredExpandCell={hover.expandCell}
          setAttachmentModal={setAttachmentModal} setEditingCell={setEditingCell} editingCell={editingCell}
          setRtPreview={setRtPreview} setExpandCell={setExpandCell} setBrRows={setBrRows}
          setSelAnchor={setSelAnchor} setSelFocus={setSelFocus} setFillDragging={setFillDragging} setFillFocusSt={setFillFocusSt}
          dataKeyRef={dataKeyRef} fieldTitlesRef={fieldTitlesRef} durationFmtRef={durationFmtRef}
          colForceTzRef={colForceTzRef} widgetColConfigRef={widgetColConfigRef} schemaMapRef={schemaMapRef}
          multiSelectSaves={multiSelectSaves}
          widgetColConfig={widgetColConfig} richTextCols={richTextCols} statusColors={statusColors}
          selBounds={selBounds} brRows={brRows} brSourceId={brSourceId}
          patchCell={patchCell} commitCell={commitCell} getLabel={getLabel} getOptions={getOptions}
          getCollaboratorOptions={getCollaboratorOptions} getLinkText={getLinkText} colAlign={colAlign} onPatch={onPatch} allowEnlarge={allowEnlarge} onExpandRow={handleEnlargeRow} bulkActive={canSelect&&selectedRows.size>0}
          isRowHovered={_isRowHovered}
          frozenLeft={_frozenLeft}
        />
      );
    });
    };

    // T711: the row menu opens from a right click AND from a touch long-press.
    const _rowMenuHandler = (allowCopy || allowDelete || allowBulkEdit || allowPublicLink || onUnlink) ? (e => { e.preventDefault(); e.stopPropagation(); const cx=e.clientX,cy=e.clientY; setRowMenuAnchor({getBoundingClientRect:()=>({width:0,height:0,x:cx,y:cy,top:cy,right:cx,bottom:cy,left:cx})}); setRowMenuOpenId(prev => prev === _rowId ? null : _rowId); }) : undefined;
    return (
  <tr style={_trStyle} data-row-id={_rowId} data-index={i} data-tree-depth={item.tree ? item.tree.level : undefined} data-tree-path={_isPath ? '1' : undefined}
    {...(_isFreshDup ? {'data-fresh-dup': 'true'} : {})}
    {...(manualDrag ? {
      onDragOver: (e) => { e.preventDefault(); e.dataTransfer.dropEffect = 'move'; const r = e.currentTarget.getBoundingClientRect(); const before = (e.clientY - r.top) < r.height / 2; setDropMark(mk => (mk && mk.id === _rowId && mk.before === before) ? mk : { id: _rowId, before }); },
      onDrop: (e) => { e.preventDefault(); const r = e.currentTarget.getBoundingClientRect(); const before = (e.clientY - r.top) < r.height / 2; const src = dragIdRef.current ?? e.dataTransfer.getData('text/plain'); dragIdRef.current = null; setDropMark(null); if (src != null && String(src) !== String(_rowId)) manualDrag.onDrop(src, _rowId, before); },
      onDragLeave: () => setDropMark(mk => (mk && mk.id === _rowId ? null : mk)),
    } : {})}
    onMouseEnter={() => { if (!scrollingNow()) gridHover.setRow(_rowId); }} onMouseMove={hover.isHovered ? undefined : () => { if (!scrollingNow()) gridHover.setRow(_rowId); }}   /* T2239: no hover re-render per row passing under a still cursor */
    onMouseLeave={() => gridHover.setRow(null)}
    onContextMenu={_rowMenuHandler}
    {...longPressProps(_rowMenuHandler)}
    className={'hover:bg-accent-bg transition-colors ' + (_isRowSelected ? 'bg-accent-bg/60 ' : rowMenuOpenId === _rowId ? 'bg-accent-bg ' : '') + (!_bgActive && !activeGrouping && i % 2 === 1 ? 'bg-canvas/40' : '')}>
    {hasLeadCol && (
      <td data-row-select-cell style={{width:leadColWidth(hasLeadCol, allowEnlarge, treeOn),padding:0,height:rowPx,verticalAlign:'middle',borderRight: allowFillHandle ? '1px solid var(--line)' : (gridLinesV ? '1px solid var(--surface-2)' : undefined),position: frozenColsMap ? 'sticky' : 'relative',left: frozenColsMap ? 0 : undefined,zIndex: frozenColsMap ? (((_isFreshDup && _fdMsg) || movedIds.has(_rowId) || _rowId === pendingFilterRowId) ? 7 : 6) : undefined,background: frozenColsMap ? 'var(--canvas)' : undefined,overflow:'visible'}}>{_borderActive && <RowStripe color={_borderColor} blink={_bdBlink} />}
        {_isFreshDup && _fdMsg && <div className="text-2xs" style={{position:'absolute',...rowBadgePos(i, displayItems.length),left:0,zIndex:20,background:_fdStatus==='sorted'?'var(--accent)':'#ef4444',color:_fdStatus==='sorted'?'var(--accent-fg)':'white',padding:'1px 6px',borderRadius:'calc(3px * var(--radius-factor, 1))',whiteSpace:'nowrap',pointerEvents:'none',lineHeight:'14px'}}>{_fdMsg}</div>} {/* edablo-lint-allow-radius (micro element below the control step) */}
        {/* T53: change-flash author avatar moved to per-cell (EditableCell/CheckboxCell/RatingCell/LinkedRecordCell) so it shows AT the changed cell, incl. record-detail with no row numbers */}
        {movedIds.has(_rowId) && <div className="text-2xs" style={{position:'absolute',...rowBadgePos(i, displayItems.length),left:0,zIndex:20,background:'var(--accent)',color:'var(--accent-fg)',padding:'1px 6px',borderRadius:'calc(3px * var(--radius-factor, 1))',whiteSpace:'nowrap',pointerEvents:'none',lineHeight:'14px'}}>New position</div>} {/* edablo-lint-allow-radius (micro element below the control step) */}
        {_rowId === pendingFilterRowId && <div className="text-2xs" style={{position:'absolute',...rowBadgePos(i, displayItems.length),left:0,zIndex:20,background:'#16a34a',color:'white',padding:'1px 6px',borderRadius:'calc(3px * var(--radius-factor, 1))',whiteSpace:'nowrap',pointerEvents:'none',lineHeight:'14px'}}>Will be filtered</div>} {/* edablo-lint-allow-radius (micro element below the control step) */}
        {/* T833: the shift+click selection guard does NOT live here. In Designer this
            handler never runs at all - InterfaceCanvas swallows mousedown in the capture
            phase - so it sits in the document-capture effect at the top of this file,
            keyed off data-row-select-cell on the <td> below. */}
        <div onMouseDown={e=>e.stopPropagation()} onClick={e => {
            e.stopPropagation();
            if (canSelect && e.target?.closest?.('[data-row-select-box]')) {   // T2044: only the square toggles; the rest of the cell = a row click
              if (e.shiftKey && lastCheckedIdxRef.current !== null) {
                // Safety net for engines that extend on mouseup rather than mousedown: the
                // anchor is already gone (cleared in onMouseDown), so this is a no-op in
                // Chrome and costs nothing (T833).
                try { window.getSelection()?.removeAllRanges(); } catch { /* no Selection API */ }
                const lo = Math.min(lastCheckedIdxRef.current, i), hi = Math.max(lastCheckedIdxRef.current, i);
                const rIds = displayItems.slice(lo, hi + 1).filter(it => it.type === 'row').map(it => it.row.original.Id ?? it.row.original.id);
                setSelectedRows(prev => { const n = new Set(prev); rIds.forEach(id => n.add(id)); return n; });
              } else {
                setSelectedRows(prev => { const n = new Set(prev); n.has(_rowId) ? n.delete(_rowId) : n.add(_rowId); return n; });
                lastCheckedIdxRef.current = i;
              }
            } else if (allowEnlarge) { handleEnlargeRow(_rowId); }
          }}
          style={cellBox({padding:`${CELL_INSET_Y}px 0`,justifyContent:item.tree?'flex-start':'center',height:'100%',cursor:allowEnlarge?'pointer':'default'})}>
          {item.tree && <TreeToggle node={item.tree} onToggle={treeCtl.toggle} />}{(manualDrag && _isRowHovered) ? (<span draggable onDragStart={e=>{ dragIdRef.current=_rowId; try{ e.dataTransfer.setData('text/plain', String(_rowId)); }catch{ /* older engines */ } e.dataTransfer.effectAllowed='move'; }} onDragEnd={()=>{ dragIdRef.current=null; setDropMark(null); }} onClick={e=>e.stopPropagation()} className="text-2xs text-2xs" style={{cursor:'grab',lineHeight:0,display:'inline-flex'}} title="Drag to reorder"><GripVertical size={14} style={{color:'var(--fg-faint)'}}/></span>) : canSelect ? (<span data-row-select-box title={_isRowSelected ? 'Deselect row' : 'Select row'} style={{display:'inline-flex',alignItems:'center',justifyContent:'center',flexShrink:0,minWidth:_touchUI?32:22,height:_touchUI?32:22,cursor:'pointer'}}>{_isRowSelected?<CheckSquare size={14} fill="var(--accent)" stroke="white" strokeWidth={2.5}/>:_isRowHovered?<Square size={14} fill="none" stroke="var(--fg-faint)" strokeWidth={2}/>:<span style={{color:'var(--fg-faint)',userSelect:'none',lineHeight:1,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis',minWidth:0}}>{_leadLabel}</span>}</span>) : <span style={{color:'var(--fg-faint)',userSelect:'none',lineHeight:1,whiteSpace:'nowrap',overflow:'hidden',textOverflow:'ellipsis',minWidth:0}}>{_leadLabel}</span>}
          {allowEnlarge && <LeadExpandButton hovered={_isRowHovered} onOpen={() => handleEnlargeRow(_rowId)} label={expandLabel} />}
        </div>
      </td>
    )}
    {renderRowCells()}

  </tr>
  );
  };

  // T1207: one translator for every cell below. The Provider renders no DOM,
  // so <table> still sees <tbody> as its direct child.
  return (
    <TableTProvider>
          <tbody
            data-canvas-interactive={allowFillHandle ? 'true' : undefined}
            onMouseMove={allowFillHandle ? e => {
              const td = e.target.closest && e.target.closest('td[data-ri]');
              if (td) gridHover.setCellKey(td.dataset.ri + ':' + td.dataset.ci);
            } : undefined}
            onMouseLeave={allowFillHandle ? () => gridHover.setCellKey(null) : undefined}
            onMouseDown={allowFillHandle ? e => {
              const td = e.target.closest && e.target.closest('td[data-ri]');
              if (e.shiftKey) {
                if (!td) return;
                e.preventDefault();
                const ri = Number(td.dataset.ri);
                const ci = Number(td.dataset.ci);
                setSelAnchor({ ri, ci });
                setSelFocus({ ri, ci });
                setSelDragging(true);
              } else if (td) {
                // T988 S2: a plain click leaves a 1x1 selection behind — that IS the
                // cell cursor the arrow keys move. The click still enters edit (T96)
                // and the arrows stay inert until the editor gives the caret back, so
                // this only adds a cursor; it takes nothing away. No preventDefault:
                // the edit path needs its click.
                const ri = Number(td.dataset.ri);
                const ci = Number(td.dataset.ci);
                setSelAnchor(prev => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
                setSelFocus(prev  => prev && prev.ri === ri && prev.ci === ci ? prev : { ri, ci });
              } else if ((selAnchor || selFocus) && e.currentTarget.contains(e.target)) {
                // Anywhere that is not a data cell (lead column, group header): clear. Not a click in
                // an editor's box: React sends it here through the portal (T2589).
                setSelAnchor(null);
                setSelFocus(null);
              }
            } : undefined}
          >
            {groupStatsRow && renderGroupStatsRow()}
            {_padTop > 0 && (
              <tr aria-hidden="true" style={{ height: _padTop }}><td colSpan={999} style={{ padding: 0, border: 'none' }} /></tr>
            )}
            {_virtualRows.map((_vi) => {
              const item = displayItems[_vi.index];
              if (!item) return null;
              if (item.type === 'group') return renderGroupHeaderRow(item, _vi.index);
              const _id = item.row.original.Id ?? item.row.original.id ?? item.row.id;
              return <HoverRow key={item.row.id} hover={gridHover} rowId={_id} ri={allowFillHandle ? (rowOrderMap.get(String(_id)) ?? -1) : -1}
                render={(hover) => renderDataRow(item, _vi.index, hover)} />;
            })}
            {_padBottom > 0 && (
              <tr aria-hidden="true" style={{ height: _padBottom }}><td colSpan={999} style={{ padding: 0, border: 'none' }} /></tr>
            )}
            {/* T891: the grouped branch counted RENDERED rows, so collapsing every
                group dropped "No records to display" under headers listing hundreds
                of them. Rows exist independently of collapse state. */}
            {(treeCtl ? treeCtl.shownRows : table.getRowModel().rows).length === 0 && (   /* T2274: tree mode answers for what it shows */
              <tr><td colSpan={effectiveCols.filter(c=>!colHidden[c.id]).length + (hasLeadCol?1:0)} className="px-3 py-8 text-center max-sm:text-left"><div className="flex flex-col items-center gap-2 text-fg-faint max-sm:sticky max-sm:left-3 max-sm:w-max"><Inbox size={28} strokeWidth={1.5} /><span className="text-sm">No records to display</span></div></td></tr>
            )}
            {/* T302 / T847: the blank-row add stays under the grid — that is where
                the new row lands. Its form sibling ("Create record", FilePlus) now
                lives in the toolbar icon group, so a long table needs no scrolling
                to the bottom. */}
            {allowAdd && colsReady && (
              <tr>
                {/* T1907: Airtable-style full-width "+ Add row"; the record is created only on click. (A `display:flex` <td> stopped being a table cell, so colSpan was ignored.) */}
                <td colSpan={effectiveCols.filter(c=>!colHidden[c.id]).length + (hasLeadCol?1:0)} style={{padding:0,borderTop:'1px solid var(--surface-2)'}}>
                  <button onClick={handleAddRow} data-add-row="" className="text-xs w-full flex items-center gap-1.5 hover:text-accent hover:bg-accent-bg transition-colors"
                    style={{background:'none',border:'none',cursor:'pointer',color:'var(--fg-faint)',padding:'7px 12px',textAlign:'left'}}>
                    <Plus size={14}/>Add row
                  </button>
                </td>
              </tr>
            )}
          </tbody>
    </TableTProvider>
  );
}
