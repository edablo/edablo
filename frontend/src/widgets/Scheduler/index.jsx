// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Scheduler/index.jsx
// T1307: Resource scheduler -- rows = resources (the values of a single-select
// or a link field), x = time (day: hours, week / month: days), each record a
// block placed by its start and end. Drag a block sideways to move it in
// time, up or down to hand it to another resource, drag its right edge to
// change the end. Answers "who is free on Thursday", which a calendar does
// not.
//
// Not a Timeline variant: Timeline is day-granular and one bar per row; this
// board is minute-granular and packs overlapping blocks into lanes per
// resource. The pieces it shares with Timeline / Calendar are the contracts,
// not the code: rows through getBrTableData with the widget context, writes
// through patchBrRecord keyed by field title, undo through undoStore.record
// items, the record opened through openRecord() (T1305).
//
// config keys: tableId, resourceFieldId, startFieldId, endFieldId,
//   labelFieldId, scale 'day'|'week'|'month', dayStart, dayEnd (hours),
//   hoursFieldId + hoursUnit (T1539: a block's hours come from this FIELD,
//     never from its length on the calendar -- the maintainer's decision 2026-09-11),
//   allowDragEdit, showUnassigned, recordLayoutId, filters, plus the
//   CommonFields chrome.

import { Fragment, useState, useEffect, useMemo, useRef, useCallback, useContext } from 'react';
import usePrintState from '../../hooks/usePrintState';   // T1401: the board is what this widget shows
import { useHeightCap } from '../useHeightCap';
import { Loader2, AlertTriangle } from 'lucide-react';   // T1472: the chevrons live in TimeNav now
import TimeNav from '../../components/TimeNav';       // T1472: one earlier/today/later
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';   // T136: every move registers its inverse
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import { useAuth } from '../../context/AuthContext';   // T1404: Open record is per ROLE, gated like the tree (T1391)
import { canSeeByPerms } from '../../utils/roles';
import startPointerDrag from '../../utils/pointerDrag';   // T1577: one drag primitive, not four copies
import { showToast } from '../../utils/toast';
import useOpenRecord from '../../hooks/useOpenRecord';   // T1484: the hook is the only sender -- it stamps the record-nesting depth
import WidgetHeader from '../../components/WidgetHeader';
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';   // T1446: the table's Buttons chapter, same strip
import { HEADING_SIZE } from '../../utils/textSizes';
import useNarrowViewport from '../../hooks/useNarrowViewport';   // T1458
import { DAY_MS, HOUR_MS, LANE_PX, ROW_PAD_PX, BLOCK_INSET_PX, BLOCK_H_PX, MIN_PLOT_PX, windowFor, stepAnchor, ticks, pctOf, blockGeometry, packLanes, dragDeltaMs, resourceKeys, blockWidthPct, labelFitsInside, nextLeftPcts } from './schedulerMath';   // T1471: a percent floor buys no pixels
// T1404 step 2: the curated user-filter layer -- same shared pieces as the table,
// gallery and tree; hidden/role gating, runtime state and T270 persistence live
// in the hooks, this widget only decides what to DO with the conditions.
import useLinkedLanes from '../../hooks/useLinkedLanes';   // T1474: every row of a linked table as a lane
import useFieldLanes from '../../hooks/useFieldLanes';   // T1572: the board's frame, fetched apart from the windowed rows
import { buildLanes, needsFallbackLanes } from './lanes';
import useWorkload from './useWorkload';           // T1539: config -> hours booked per resource in THIS window
import LaneHeader from './LaneHeader';             // T1539: the resource cell, carved out so the widget could grow a feature at its size cap
import SchedulerToolbar from './SchedulerToolbar';  // T1539: header right-hand end, carved out to pay for the copy button
import { makeCopyWeek } from './copyWeek';          // T1539: one Ctrl+Z undoes the whole copied week   // T1572: lanes are never narrowed by what narrows the blocks
import useSchedulerWindow from './useSchedulerWindow';   // T1572: the overlap window + the key that says when it moved
import useSchemaThenRows from '../../hooks/useSchemaThenRows';   // T1474: schema -> narrowed rows, with the generation guard
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';   // T1474: the block five widgets used to paste
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';   // T1474: the bar plus its show-condition, five widgets deep
import { evalNode } from '../../utils/conditionEval';
import { useTranslation } from 'react-i18next';   // T1447
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // KL-698: a literal [] / {} default loops the reload effect
import { rowPaint, channelBlinkStyle } from '../../components/table/tableHelpers';   // T1404 step 4: the table's colour rules
import { printableColorRules } from '../../utils/printState';   // T1420: the same rules, onto paper
import { useTheme } from '../../context/ThemeContext';   // T1394: a background tint is theme-dependent
import { cellText } from '../../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06
import { blockTimes, isDayField, minStepMs, readEnd, readStart, snapDelta, writeEnd, writeStart } from './dayDates';   // T2508: a date without a time = whole days
import { hhmm } from '../../utils/timeOfDay';   // T1487: shared with the Timer
import { SetupIssueStrip } from '../../components/WidgetStates';   // T1491: four copies of this strip appeared in one week

const rid = row => row?.Id ?? row?.id;
const UNASSIGNED = '__none__';
// T1447: the KEYS are the contract (config.scale), the labels are text -- so the
// list keeps the keys and the label is resolved at render through t().
const SCALES = ['day', 'week', 'month'];
const fmtRange = (scale, win) => {
  const s = new Date(win.start), e = new Date(win.end - 1);
  if (scale === 'day') return s.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' });
  if (scale === 'month') return s.toLocaleDateString([], { month: 'long', year: 'numeric' });
  return s.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ' – ' + e.toLocaleDateString([], { day: 'numeric', month: 'short' });
};

// T1458: on a phone the long form ("Saturday, September 5") is truncated to
// "Satur..." -- and the date is the only thing on screen saying WHAT you are
// looking at, so cut short of the answer it is worse than useless. The narrow
// form says the same thing in a third of the width. This is a different FORMAT,
// not a different look, so it goes through useNarrowViewport rather than a class.
const fmtRangeNarrow = (scale, win) => {
  const s = new Date(win.start), e = new Date(win.end - 1);
  if (scale === 'day') return s.toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
  if (scale === 'month') return s.toLocaleDateString([], { month: 'short', year: 'numeric' });
  return s.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ' – ' + e.toLocaleDateString([], { day: 'numeric', month: 'short' });
};

// T2494: the board measured nothing, so a scheduler that began as a table kept the table's
// 16 grid rows (four people) for good: no handle, and Auto / Fixed did nothing. As the Tree
// (T1386): the shared hook, Auto by default. A canvas that does not listen keeps its own size.
function useBoardHeight(config, onHeightChange, fullBleed, rows, ready) {
  const root = useRef(null), scroll = useRef(null);
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef: root, scrollRef: scroll, contentKey: rows, ready, defaultAuto: true, fullBleed });
  return { root, scroll, style: onHeightChange ? { maxHeight: scrollCapPx, overflowY: overflowY === 'visible' ? 'auto' : overflowY } : undefined };
}

export default function SchedulerWidget({ config = {}, onHeightChange = null, fullBleed = false, widgetId = null, actionWidgetId = null, extraFilters = '', onTypeConfigChange = null, viewNav = null, scopeRowIds = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, resourceFieldId = '', startFieldId = '', endFieldId = '', labelFieldId = '', filters,
    scale: scaleCfg = 'week', dayStart = 6, dayEnd = 22, allowDragEdit = true, showUnassigned = true,
    allowOpenRecord = true, allowOpenRecordPerms = null,   // T1404: Interactions chapter
    // T1404 step 2: same key names and defaults as the tree (T1393), so a saved
    // filter config means the same thing in either widget.
    colorRules = EMPTY_OBJECT,   // T1404 step 4: Colors chapter -- the table's rules, resolved per card/block
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null,
    buttons = EMPTY_LIST,   // T1446: page-level action buttons, the table's set (record-only kinds dropped by widgetActionButtons)
    filterPersistence = 'remember', userTabsEnabled = true, allowSavedFilters = false, userDropdownsEnabled = true,
    capacityHours = 0, overloadPct = 100, hoursFieldId = '', hoursUnit = 'minutes', capacityFieldId = '',   // T1539: hours come from a FIELD, never from block length (the maintainer 2026-09-11); capacity is a constant or a column on a LINK resource's row
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const pageId = useContext(PageIdContext);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { user } = useAuth();
  // T1404: an affordance, not visibility -- a viewer who may not open a block still sees (and prints) it.
  const canOpen = allowOpenRecord !== false && canSeeByPerms(allowOpenRecordPerms, user)
    && !!config.recordLayoutId;

   // T1464: and a layout must be PICKED. Without this the widget still showed the
   // affordance, and the click ended on a modal written for the designer --
   // "No record layout selected. Pick one in the widget setup." -- shown to a user
   // who has no way into the setup. An affordance leading nowhere is worse than
   // none (the widget's own T1372 rule); the designer gets a rail dot instead.
  const wid = actionWidgetId || widgetId;
  // T1469: the block opened a record only from inside pointer handlers, so a
  // keyboard user tabbing the page never reached it -- while Timer's rows,
  // AlertBoard, RouteMap's stops and Tree have answered Enter since they were
  // written. One callback, shared by the pointer paths and by Enter/Space.
  const openRecord = useOpenRecord();
  const openBlock = useCallback((rowId) => {
    if (!canOpen) return;
    openRecord({ tableId, rowId, pageId, widgetId: wid, layoutId: config.recordLayoutId || null });
  }, [openRecord, canOpen, tableId, pageId, wid, config.recordLayoutId]);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);

  const [schema, setSchema] = useState([]);
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [scale, setScale] = useState(scaleCfg);
  const [anchor, setAnchor] = useState(() => Date.now());
  const narrow = useNarrowViewport();   // T1458: a shorter DATE FORMAT, not a different look
  const [moves, setMoves] = useState({});           // rowId -> {start,end,resource} optimistic overrides
  const [drag, setDrag] = useState(null);           // live preview {rowId, deltaMs, laneShift, mode, toKey}
  const plotRef = useRef(null);
  // T1471: the board's geometry is in PERCENT of the window, so until now nothing
  // here needed to know how wide the plot is. A minimum block size is in PIXELS
  // -- that is the whole point of it -- so the width has to be measured, and
  // re-measured: the widget is resizable and lives on a responsive grid.
  const [plotW, setPlotW] = useState(0);
  useEffect(() => {
    const el = plotRef.current; if (!el) return undefined;
    const read = () => setPlotW(el.clientWidth || 0);
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => { setScale(scaleCfg); }, [scaleCfg]);

  const field = useCallback(id => (id && schema.find(f => String(f.id) === String(id))) || null, [schema]);
  const resF = field(resourceFieldId), startF = field(startFieldId), endF = field(endFieldId), labelF = field(labelFieldId) || schema.find(f => f.primary) || null, hoursF = field(hoursFieldId);
  const isLink = resF?.uidt === 'LinkToAnotherRecord';
  const setupIssue = !tableId ? t('scheduler.setupTable')
    : !resF ? t('scheduler.setupResourceField')
    : !startF ? t('scheduler.setupStartField')
    : null;
  const devWhere = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);

  // T1404 step 2: curated user filters, evaluated CLIENT-side (the tree's shape,
  // T1393) rather than folded into the fetch WHERE -- the print publisher below
  // closes over the SAME blocks the screen shows, so the paper agrees with the
  // board instead of with the request.
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, colorFieldIds, saved,
  } = useWidgetUserFilters({
    userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: wid, defaultTabId, filterPersistence, onTypeConfigChange, colorRules, allowSavedFilters,
  });
  // T1404 step 4: a colour rule reads a field, and this widget narrows columns
  // (T1378) -- so the rule's fields must be asked for too, or the rule silently
  // never matches. Same reasoning as the filter fields above.
  const win = useMemo(() => windowFor(scale, anchor, Number(dayStart) || 0, Number(dayEnd) || 24), [scale, anchor, dayStart, dayEnd]);

  // T1572: the window narrows the FETCH (an overlap test, not a range) while the
  // lanes below stay cut off from it, so the frame does not move with the blocks.
  const { whereFromSchema, whereKey } = useSchedulerWindow(win, startFieldId, endFieldId);

  // T1474: schema first, then rows narrowed from it -- the shape Scheduler,
  // Matrix and Tree each wrote out. Every id read anywhere (filters, colour
  // rules) has to be in this list or it evaluates against data that never
  // arrived, with no error at all (T1381 / KL-684).
  const wantFieldIds = useMemo(
    () => [resourceFieldId, startFieldId, endFieldId, labelFieldId, hoursFieldId, ...userFilterFieldIds, ...colorFieldIds],   // T1539: fetch it, or every block reads "no hours set"
    [resourceFieldId, startFieldId, endFieldId, labelFieldId, hoursFieldId, userFilterFieldIds, colorFieldIds]);
  useSchemaThenRows({
    tableId, pageId, wid, wantFieldIds, where: devWhere, lastEvent,
    whereFromSchema, whereKey,   // T1572: the KEY re-fetches, not the function (KL-698)
    setSchema, setRows, setErr,
    onRows: () => setMoves({}),
    // T1436: the linked record host passes its row scope down through
    // ViewRouter's ...rendererProps. Until now this widget had no such
    // parameter, so the prop arrived and was dropped: a board inside a record
    // showed the WHOLE table instead of that record's linked rows -- silently,
    // because a missing argument is not an error, it is different data.
    scopeRowIds,
  });

  // T1474: lanes come from the LINKED table, so a resource with nothing
  // booked still gets a row -- deriving them from the visible rows would
  // hide every empty one and look like correct output.
  // T1539: the capacity column rides along, because it lives on that same row (useLinkedLanes.js).
  const targets = useLinkedLanes(isLink ? resF?.link_row_table_id : null, '', capacityFieldId ? [capacityFieldId] : []);

  // T1572: the fallback lane source, fetched apart and WITHOUT the window (./lanes.js).
  const laneValues = useFieldLanes(tableId, resourceFieldId, devWhere,
                                   needsFallbackLanes({ resF, isLink, targets }));

  // Lanes = the board's frame, never narrowed by what narrows the blocks.
  const resources = useMemo(
    () => buildLanes({ resF, isLink, targets, laneValues, showUnassigned,
                       unassignedKey: UNASSIGNED, unassignedLabel: t('scheduler.unassigned') }),
    [resF, isLink, targets, laneValues, showUnassigned, t]);

  const schemaMap = useMemo(() => Object.fromEntries((schema || []).map(f => [f.id, f])), [schema]);
  // T1081 guard: a condition on a field this viewer cannot see (role-masked,
  // stripped server-side) yields null, which evalNode DROPS -- "don't know"
  // never becomes "false", so a block does not vanish for one role and stay for
  // another.
  const leafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  // T1404 step 4: one paint per BLOCK, the table's channels (T1394). Returns null
  // when no rule matches, and the caller then keeps the default accent styling --
  // so a board with no colour rules looks exactly as it does today.
  const paintBlock = useCallback((raw) => {
    if (!raw || !colorRules || (!colorRules.background && !colorRules.leftBorder && !colorRules.backgroundField && !colorRules.leftBorderField)) return null;
    const { border: _border, bg: _bg, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, raw, schemaMap, _isDark);
    if (!_border && !_bgColor) return null;
    return { ...(_bgColor ? { backgroundColor: _bgColor } : {}), ...(_ink ?? {}), ...(channelBlinkStyle(_bg, _bgColor, null) ?? {}),
             ...(_border ? { boxShadow: `inset 3px 0 0 ${_border.hue}` } : {}), ...(_border ? (channelBlinkStyle(null, null, _border) ?? {}) : {}) };
  }, [colorRules, schemaMap, _isDark]);
  // Dropdown swatches come from the schema this widget already fetched (the
  // filter hook is schema-agnostic by contract).
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema), [schema]);
  // The rows the user asked to see. Blocks, the board and the print publisher
  // are all built from THIS, so the paper closes over the filtered set.
  const visibleRows = useMemo(() => {
    if (!rows || !userFilterTree) return rows;
    return rows.filter(r => evalNode(userFilterTree, r, schemaMap, { leafOverride }) !== false);
  }, [rows, userFilterTree, schemaMap, leafOverride]);

  // Blocks: one per (row, resource) with the optimistic override applied.
  const blocks = useMemo(() => {
    if (!visibleRows || !startF) return [];
    const out = [];
    visibleRows.forEach(r => {
      const id = rid(r), mv = moves[id];
      const s = readStart(mv?.start ?? r[startF.title], startF), e = endF ? readEnd(mv?.end ?? r[endF.title], endF) : NaN;
      if (!isFinite(s)) return;
      const keys = mv?.resource !== undefined ? (mv.resource ? [mv.resource] : []) : resourceKeys(resF ? r[resF.title] : null);
      const label = cellText(labelF ? r[labelF.title] : '') || ('#' + id);
      const hasEnd = isFinite(e) && e > s;   // T1539: the 1h stand-in below must not read as a real end
      (keys.length ? keys : [UNASSIGNED]).forEach(k => out.push({ id, key: k, start: s, end: hasEnd ? e : s + (isDayField(startF) ? DAY_MS : HOUR_MS), hasEnd, label, raw: r }));
    });
    return out;
  }, [visibleRows, moves, startF, endF, resF, labelF]);

  // Lanes per resource with the drag preview folded in.
  const board = useMemo(() => {
    const byKey = new Map(resources.map(r => [r.key, []]));
    blocks.forEach(b => {
      let bb = b;
      if (drag && drag.rowId === b.id) {
        const d = drag.deltaMs || 0;
        bb = { ...b, start: drag.mode === 'resize' ? b.start : b.start + d, end: b.end + d, key: drag.toKey ?? b.key, preview: true };
      }
      if (!byKey.has(bb.key)) { if (byKey.has(UNASSIGNED)) bb = { ...bb, key: UNASSIGNED }; else return; }
      byKey.get(bb.key).push(bb);
    });
    let top = 0;
    return resources.map(r => {
      const inWin = byKey.get(r.key).filter(b => b.end > win.start && b.start < win.end);
      const { blocks: packed, lanes } = packLanes(inWin);
      const height = lanes * LANE_PX + ROW_PAD_PX * 2;
      const row = { ...r, blocks: packed, lanes, top, height };
      top += height;
      return row;
    });
  }, [resources, blocks, drag, win]);
  const load = useWorkload({ board, win, hoursF, hoursUnit, capacityHours, capacityFieldId, isLink });   // T1539
  const [copying, setCopying] = useState(false);   // T1539
  const copyWeek = makeCopyWeek({ board, startF, endF, resF, labelF, isLink, unassignedKey: UNASSIGNED, tableId, pageId, wid, t, showToast, setCopying });   // T1539
  const totalPx = board.reduce((a, r) => a + r.height, 0), box = useBoardHeight(config, onHeightChange, fullBleed, board.length, rows != null);
  const hdrTicks = useMemo(() => ticks(scale, win), [scale, win]);

  // T1401: a scheduler block IS a table row, so this follows the data-widget half
  // of the print contract, not the instrument half: the client publishes WHICH
  // rows and in what order (scopeRowIds / rowOrder / fieldIds / filters) and the
  // server re-fetches them role-gated through _view_rows. No cell values cross.
  //
  // What no query can express -- which lane a block sits in, where the window
  // starts and ends, how deep the lanes stack -- rides in the `scheduler`
  // sub-object as SHAPE. Times are included there because after a drag they are
  // the optimistic values the screen is showing, which the row may not carry yet.
  //
  // scopeRowIds is published as an ARRAY WHENEVER WE PRINT, even empty: an absent
  // key means "no restriction" to router_export and would print the entire table
  // (KL-686). An empty window is a real state -- the lanes are on screen with no
  // blocks in them -- so it prints the empty board rather than a placeholder.
  // Only an unconfigured or unloaded widget returns null.
  usePrintState(wid, () => {
    // T1404 step 2: `rows` is the LOAD guard (null = not fetched), while `board`
    // below is built from the user-FILTERED rows -- so the paper prints the board
    // the viewer is looking at, filter included.
    if (!tableId || !startF || !rows || !board.length) return null;
    const shown = board.flatMap(r => (r.blocks || []).map(b => ({ ...b, key: r.key })));
    const ids = [...new Set(shown.map(b => b.id).filter(v => v != null))];
    return {
      kind: 'scheduler',
      tableId,
      filters: devWhere || '',
      // T1420: widened to the columns the colour RULES read -- `colorFieldIds`
      // is the very set reload() already asks for, not a second list. The
      // load-bearing half is backgroundField / leftBorderField: those colour a
      // block from its CHIP, so the column has to be in the printed row or the
      // chip is absent, every block prints plain, and nothing says so. Same
      // finding as T1413 on the Timer, one widget over.
      fieldIds: [...new Set([...[labelF, startF, endF, resF].filter(Boolean).map(f => f.id),
                             ...colorFieldIds])],
      colorRules: printableColorRules(colorRules),
      scopeRowIds: ids,
      rowOrder: ids,
      scheduler: {
        scale,
        win: { start: win.start, end: win.end },
        lanes: board.map(r => ({ key: r.key, label: r.label, unassigned: !!r.unassigned, depth: r.lanes })),
        blocks: shown.map(b => ({ rowid: b.id, key: b.key, start: b.start, end: b.end, lane: b.lane ?? 0 })),
      },
    };
  });
  const nowPct = Date.now() > win.start && Date.now() < win.end ? pctOf(Date.now(), win) : null;

  // ── Drag ─────────────────────────────────────────────────────────────────
  const dragRef = useRef(null);
  const beginDrag = (e, b, mode) => {
    if (e.button !== 0) return;
    if (!allowDragEdit) { if (canOpen) { e.stopPropagation(); openBlock(b.id); } return; }   // T1404: drag off no longer swallows the click
    // T711: a finger does not drag here -- a scroll-cancelled drag left `moved`
    // armed and the NEXT tap committed it. Touch = open the record; mouse/pen drag.
    if (e.pointerType === 'touch') { e.stopPropagation(); if (canOpen) openBlock(b.id); return; }
    e.preventDefault(); e.stopPropagation();
    const plot = plotRef.current; if (!plot) return;
    const width = plot.getBoundingClientRect().width;
    const d = { rowId: b.id, block: b, mode, startX: e.clientX, startY: e.clientY, width, moved: false, deltaMs: 0, toKey: b.key };
    dragRef.current = d;
    const onMove = (ev) => {
      const dx = ev.clientX - d.startX, dy = ev.clientY - d.startY;
      if (Math.abs(dx) > 3 || Math.abs(dy) > 3) d.moved = true;
      d.deltaMs = snapDelta(dragDeltaMs(dx, d.width, win, scale), startF, endF);
      if (mode === 'move') {
        const rect = plot.getBoundingClientRect();
        const y = ev.clientY - rect.top;
        const row = board.find(r => y >= r.top && y < r.top + r.height);
        d.toKey = row ? row.key : b.key;
      }
      setDrag({ rowId: d.rowId, deltaMs: d.deltaMs, mode, toKey: d.toKey });
    };
    // T1577: the window listeners and their teardown come from startPointerDrag.
    // `pointercancel` and `pointerup` arrive through the same onEnd, so the T711
    // distinction is read off the event -- the browser taking the gesture must
    // commit NOTHING, or a scroll-cancelled drag lands on the next tap.
    startPointerDrag(e, {
      onMove,
      onEnd: (ev) => {
        dragRef.current = null; setDrag(null);
        if (ev?.type === 'pointercancel') return;   // T711
        if (!d.moved) { if (canOpen) openBlock(b.id); return; }
        commitDrag(d);
      },
    });
  };

  const commitDrag = async (d) => {
    const b = d.block, delta = d.deltaMs;
    const toKey = d.mode === 'move' ? d.toKey : b.key;
    const resourceChanged = d.mode === 'move' && toKey !== b.key;
    if (!delta && !resourceChanged) return;
    const newStart = d.mode === 'move' ? b.start + delta : b.start;
    const newEnd = Math.max(b.end + delta, newStart + (d.mode === 'resize' ? minStepMs(startF, endF) : 0));
    const payload = {}, items = [];
    const raw = b.raw;
    if (d.mode === 'move' && delta) { payload[startF.title] = writeStart(newStart, startF); items.push({ tableId, rowId: b.id, ft: startF.title, oldVal: raw[startF.title] ?? null, newVal: payload[startF.title] }); }
    if (endF && (delta || d.mode === 'resize')) { payload[endF.title] = writeEnd(newEnd, endF); items.push({ tableId, rowId: b.id, ft: endF.title, oldVal: raw[endF.title] ?? null, newVal: payload[endF.title] }); }
    let newResourceVal;
    if (resourceChanged) {
      const old = raw[resF.title];
      if (isLink) newResourceVal = toKey === UNASSIGNED ? [] : [Number(toKey)];
      else newResourceVal = toKey === UNASSIGNED ? null : toKey;
      payload[resF.title] = newResourceVal;
      items.push({ tableId, rowId: b.id, ft: resF.title, oldVal: isLink ? (Array.isArray(old) ? old.map(x => x?.id ?? x) : []) : (old ?? null), newVal: newResourceVal });
    }
    setMoves(m => ({ ...m, [b.id]: { start: writeStart(newStart, startF), end: endF ? writeEnd(newEnd, endF) : undefined, resource: resourceChanged ? (toKey === UNASSIGNED ? '' : toKey) : undefined } }));
    try {
      await patchBrRecord(tableId, b.id, payload, pageId, wid);
      undoStore.record(items, resourceChanged ? t('scheduler.undoReassign') : d.mode === 'resize' ? t('scheduler.undoResize') : t('scheduler.undoMove'),
        { ctx: { pageId, widgetId: wid } });
    } catch (e) {
      setMoves(m => { const n = { ...m }; delete n[b.id]; return n; });
      showToast(e?.fieldErrors ? Object.values(e.fieldErrors).join('; ') : (e?.message || t('scheduler.moveFailed')));
    }
  };

  const actionButtons = widgetActionButtons(buttons);   // T1446
  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  return (
    <div ref={box.root} className="h-full flex flex-col overflow-hidden bg-surface" data-scheduler="1">
      {/* T1446 (the maintainer, 2026-09-06): the same strip the table puts beside its
          title, on every widget that shows the table's ROWS. The header becomes
          a flex row so the buttons can stand next to the title -- and it now
          renders when there are buttons but no title, which the `hasHeader`
          gate alone would have swallowed. */}
      {(hasHeader || actionButtons.length > 0) && (
        <div className="px-2.5 pt-2 shrink-0 flex items-start gap-2">
          <div className="min-w-0 flex-1">
            {hasHeader && (
              <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon}
                description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon}
                align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
            )}
          </div>
          {actionButtons.length > 0 && (
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} className="shrink-0 pt-0.5" />
          )}
        </div>
      )}
      <WidgetUserFilterBar
        visibleUserTabs={visibleUserTabs} visibleUserDropdowns={visibleUserDropdowns}
        userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled}
        allTab={allTab} onReorderTabs={onReorderTabs} onReorderDropdowns={onReorderDropdowns}
        activeTabId={activeTabId} setActiveTabId={setActiveTabId}
        dropdownValues={dropdownValues} setDropdownValues={setDropdownValues}
        defaultDropValues={defaultDropValues} fieldOptions={userFilterFieldOptions}
        tableId={tableId} pageId={pageId} wid={wid} saved={saved} />
      {/* T1458: wraps below md, the shape T711 established (TableToolbar, Kanban,
          Timeline). Without it, at 390px "Today" is squeezed under "Later" and the
          range label truncates to "Satur...". */}
      <div data-toolbar className="flex flex-wrap md:flex-nowrap items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0 text-xs">
        <TimeNav
          onPrev={() => setAnchor(a => stepAnchor(scale, a, -1))} prevTitle={t('scheduler.earlier')}
          onToday={() => setAnchor(Date.now())}
          onNext={() => setAnchor(a => stepAnchor(scale, a, 1))} nextTitle={t('scheduler.later')} todayLabel={t('scheduler.today')}>
          <span className="font-medium text-fg ml-1 truncate" data-scheduler-range="1">{(narrow ? fmtRangeNarrow : fmtRange)(scale, win)}</span>
        </TimeNav>
        {rows == null && tableId && <Loader2 size={14} className="animate-spin text-fg-faint" />}
        <SchedulerToolbar scale={scale} setScale={setScale} scales={SCALES} t={t} viewNav={viewNav}
          onCopyWeek={allowDragEdit && startF ? copyWeek : null} copyBusy={copying} />
      </div>
      {(setupIssue || err) && (
        <SetupIssueStrip issue={setupIssue} error={err} icon={AlertTriangle} />
      )}
      <div ref={box.scroll} className="flex-1 min-h-0 overflow-auto" style={box.style}>
        <div className="min-w-[640px]">
          <div className="sticky top-0 z-20 flex bg-surface border-b border-line">
            {/* T1458: sticky sideways as well as down. The grid is 640px wide inside a
                390px phone, so scrolling to the afternoon left every block without the
                name of the row it belongs to -- the one thing that makes a scheduler
                readable. Matrix solved the same problem with sticky left-0 z-20 on its
                first column; this is that, on both header and body cells. z-20 on the
                corner so it stays above the sticky body column it crosses. */}
            <div className="sticky left-0 z-10 w-40 shrink-0 border-r border-line bg-surface px-2 py-1 text-2xs font-medium text-fg-muted uppercase tracking-wide">{resF?.title ?? t('scheduler.resource')}</div>
            <div className="relative flex-1 h-6">
              {hdrTicks.map(t => <span key={t.at} className="absolute top-1 text-2xs text-fg-faint tabular-nums" style={{ left: t.pct + '%' }}>{t.label}</span>)}
            </div>
          </div>
          <div className="flex">
            <div className="sticky left-0 z-10 w-40 shrink-0 border-r border-line bg-surface">
              {board.map(r => <LaneHeader key={r.key} row={r} load={load.get(r.key)} overloadPct={overloadPct} />)}
              {board.length === 0 && !setupIssue && <div className="px-2 py-3 text-2xs text-fg-faint">{t('scheduler.noResources')}</div>}
            </div>
            <div ref={plotRef} className="relative flex-1" style={{ height: Math.max(totalPx, MIN_PLOT_PX) }}>
              {hdrTicks.map(t => <div key={t.at} className="absolute top-0 bottom-0 border-l border-line/60" style={{ left: t.pct + '%' }} />)}
              {nowPct != null && <div className="absolute top-0 bottom-0 w-px bg-accent" style={{ left: nowPct + '%' }} title={t('scheduler.now')} />}
              {board.map(r => (
                <div key={r.key} className="absolute left-0 right-0 border-b border-line" style={{ top: r.top, height: r.height }} data-scheduler-row={r.key}>
                  {(() => { const _next = nextLeftPcts(r.blocks, win); return r.blocks.map((b, _bi) => {
                    const geo = blockGeometry(b.start, b.end, win, scale);
                    if (!geo) return null;
                    // T1471: widen a hairline block to something a finger can catch,
                    // but never past its lane neighbour -- an invented overlap would
                    // read as a booking conflict.
                    const wPct = blockWidthPct(geo.widthPct, geo.leftPct, plotW, _next[_bi]);
                    const inside = labelFitsInside(wPct, plotW);
                    return (
                      <Fragment key={b.id + ':' + b.key}>
                      <div data-scheduler-block={b.id}
                        onPointerDown={e => beginDrag(e, b, 'move')} onMouseDown={e => e.stopPropagation()}
                        title={b.label + ' · ' + blockTimes(b, startF, endF, hhmm)}
                        role={canOpen ? 'button' : undefined} tabIndex={canOpen ? 0 : undefined}
                        onKeyDown={canOpen ? (e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openBlock(b.id); } }) : undefined}
                        className={'absolute rounded-lg border px-1.5 text-2xs leading-tight flex items-center overflow-hidden select-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ' + (b.preview ? 'opacity-70 ' : '') + (allowDragEdit ? 'cursor-grab ' : canOpen ? 'cursor-pointer ' : 'cursor-default ') + (paintBlock(b.raw) ? 'border-line text-fg' : 'border-accent/50 bg-accent-tint/25 text-fg')}
                        style={{ left: geo.leftPct + '%', width: wPct + '%', top: ROW_PAD_PX + b.lane * LANE_PX + BLOCK_INSET_PX, height: BLOCK_H_PX, borderTopLeftRadius: geo.clampLeft ? 0 : undefined, borderBottomLeftRadius: geo.clampLeft ? 0 : undefined, ...(paintBlock(b.raw) ?? {}) }}>
                        {inside && <span className="truncate">{b.label}</span>}
                        {allowDragEdit && endF && !geo.clampRight && (
                          <span onPointerDown={e => beginDrag(e, b, 'resize')} className="absolute top-0 bottom-0 right-0 w-1.5 cursor-ew-resize hover:bg-accent-tint/40" title={t('scheduler.dragEnd')} />
                        )}
                      </div>
                      {/* T1471: a label that does not fit inside is drawn BESIDE the
                          block. One letter inside is worse than no label, because it
                          looks like the answer -- and the tooltip that would have named
                          it needs a hover, which a touch screen does not have. */}
                      {!inside && (
                        <span data-scheduler-block-label={b.id}
                          className="absolute text-2xs leading-tight text-fg-2 truncate pointer-events-none"
                          style={{ left: 'calc(' + (geo.leftPct) + '% + ' + (wPct / 100 * plotW + 4) + 'px)', top: ROW_PAD_PX + b.lane * LANE_PX + BLOCK_INSET_PX, height: BLOCK_H_PX, maxWidth: 140, display: 'flex', alignItems: 'center' }}>
                          {b.label}
                        </span>
                      )}
                    </Fragment>
                    );
                  }); })()}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
