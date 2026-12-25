// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/index.jsx
// Calendar view renderer for multi-view ('data') widgets (Phase 2, slice 5).
// T278: time scales -- Day / 3 day / Week / 2 week / Month / Custom (N days),
// picked from an Airtable-style dropdown that also hosts the weekend modes.
// Plugs into VIEW_RENDERERS keyed by
// view.type='calendar'; ViewRouter feeds it viewToFlat(shared,view) as `config`
// plus viewNav. Self-contained on the data side: fetches its own schema
// (getBrFields) + rows (getBrTableData) using the same primitives useTableData
// uses, so it stays decoupled from TableGrid's internal state.
//
// T757: every surface / border / text colour here rides the theme tokens
// (--surface, --canvas, --line, --fg*) instead of the light gray-* literals the
// widget shipped with, so it follows dark, the dark tones (black/navy/dim),
// light "soft" and high contrast. Before this it stayed a white island in dark.
// The "today" circle rides bg-accent + text-accent-fg. T757 wrote text-white
// here reasoning it was "--accent-fg, correct in both modes" -- true only while
// that token was #ffffff in both. T765 made it a real token (dark label goes
// dark on a lifted accent), so the class has to name it.
//
// config keys (from view.typeConfig + shared, flattened by viewToFlat):
//   tableId        - Baserow table id (shared)
//   filters        - developer filter (shared) -> server WHERE
//   dateFieldId    - field id of the date/datetime field events sit on (REQUIRED)
//   titleFieldId   - field id used as the event label
//   labelImageFieldId - field id whose value resolves to a picture: a native
//                    Attachment, a Lookup/Formula OF an attachment
//                    (schema flag `attachment_lookup`), or a URL field pointing
//                    at an external image (T272, Airtable "Label image" parity)
//   labelImageSide - 'left' | 'right'; which side of the label text the thumb sits
//                    on. Same two-icon control as the miniature card's photoSide.
//   colorByFieldId - single-select field id; events colored by the option color
//   colorRules     - { background:{conditions,color}, leftBorder:{conditions,color} }
//                    reused from the table color-rules system (_evalRule). When a
//                    rule matches it WINS over the select-option color.
//   size           - 'S' | 'M' | 'L' | 'auto'. S/M/L are fixed day-cell
//                    heights with a chip budget ('+N more' past it); 'auto'
//                    sizes each ROW to its busiest day, so nothing hides.
//                    Applies to EVERY scale (T282), not just the month
//   defaultScale   - 'day'|'3day'|'week'|'2week'|'month'|'custom' (T278) --
//                    the designer's default; the viewer's own pick is stored
//                    per widget in localStorage and wins over it
//   defaultCustomDays - day count when defaultScale === 'custom' (2..14)
//   lockScale      - T284: the designer's scale is FINAL -- the toolbar scale
//                    dropdown is hidden and any earlier viewer pick in
//                    localStorage is ignored (derived at render, so toggling
//                    the lock in the editor takes effect live)
//   defaultWeekendMode - 'show'|'collapse'|'hide' (T284) -- the designer's
//                    default for the weekend axis; same LS-wins contract as
//                    defaultScale when the axis is not locked
//   lockWeekend    - T284: weekend mode is the designer's call -- the weekend
//                    dropdown is hidden, defaultWeekendMode always applies
//   title,titleMode- optional widget heading
//
// Event click -> edablo:open-record CustomEvent (same public API the table / global
// search use) -> RecordDetailDrawer (read + quick edit). See DESIGN_multi_view.md §4.

import { useState, useEffect, useLayoutEffect, useMemo, useCallback, useContext, useRef } from 'react';
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render
import portal from '../../utils/portal';
import { ROW_HEIGHT, MARGIN, Z } from '../../constants';
import { viewportFillCapPx } from '../useHeightCap';   // T867: ONE full-bleed ceiling for every Auto widget
import { ChevronDown, Check, CalendarDays, Copy, Maximize2, Trash2 } from 'lucide-react';   // T1472: the chevrons went with TimeNav
import TimeNav from '../../components/TimeNav';   // T1472: one earlier/today/later across the three time widgets
import { resolveAddActions } from '../../utils/addActions';   // T302
import useCalendarWrites from './useCalendarWrites';   // T1479: the widget's write side
import MonthGrid from './MonthGrid';   // T1479 action (4)
import { CalendarChipProvider, CalendarGridProvider } from './gridContext';   // T1479 action (4)
import { useTranslation } from 'react-i18next';
import useOpenRecord from '../../hooks/useOpenRecord';
import useToolbarPopovers from './useToolbarPopovers';   // T1479 action (4)
import { getBrFields, getBrTableData } from '../../api/baserow';   // T1479: the create/duplicate/delete calls left with useCalendarWrites, the move PATCH with useCalendarDrag
import usePrintState from '../../hooks/usePrintState';           // T45 S6
import { brHex, textOnBg } from '../../components/table/columnHelpers';
import { rowPaint, channelBlinkStyle } from '../../components/table/tableHelpers';
import calendarFetchFields from './fetchFields';   // T1804 S1: which columns the window asks for
import { printableColorRules } from '../../utils/printState';   // T288: colour rules on paper
import { andWhereStrings, toWhereString } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import MiniCalendar from '../../components/MiniCalendar';       // T749: jump-to-date
import ViewSwitcher from '../../components/ViewSwitcher';
import useRowsMinusDeleted from '../../hooks/useRowsMinusDeleted';
import WidgetActionButtons from '../../components/WidgetActionButtons';
import UserFilterBar from '../../components/UserFilterBar';
import useUserFilters from '../../hooks/useUserFilters';
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';   // T1012/T1014
import useUserFilterReorder from '../../hooks/useUserFilterReorder';   // T1015
import { useTheme } from '../../context/ThemeContext';
import { weekdaysShort, monthName } from '../../utils/calendarLabels';

import {
  AUTO_BASE_PX,
  CHROME_PX,
  CUSTOMW_MAX,
  CUSTOMW_MIN,
  CUSTOM_MAX,
  CUSTOM_MIN,
  NEUTRAL_BG,
  SCALE_ORDER,
  SCALE_STEP,
  SIZE_CHIPS,
  STRIP_ROW2_PX,
  STRIP_ROW_PX,
  WINDOW_PAD_DAYS,
  WKND_MODES,
  asStr,
  autoChipPx,
  evBox,
  fieldByAnyId,
  isWknd,
  mondayOf,
  resolveImageSrc,
  shiftDays,
  sizeCellFor,
  overlapWhere,
  wkndColPxFor,
  ymd,
} from './constants';   // T1179 S4: constants + pure helpers

import { spanSeg } from './spans';   // T1804 S2: where a day sits inside an event's run
import { buildByDay } from './byDay';   // T1804 S2: rows -> one bucket per day
import { EventChip } from './chips';   // T1179 S4 -- DayCell left with the grid (T1479 action 4)
import { useCalendarScale } from './useCalendarScale';   // T1179 S4
import useCalendarDrag from './useCalendarDrag';   // T1479
import useDayPopover from './useDayPopover';   // T1479
import useChipMenu from './useChipMenu';   // T1479
import useSpecialDays from './useSpecialDays';   // T2050: marker days from another table
import { createWriteQueue } from './writeQueue';   // T2052: drag writes one at a time
import { toolbarTitleCls } from '../../utils/textSizes';   // T2304: title size / alignment in the toolbar
export default function CalendarWidget({ config = {}, viewNav, actionWidgetId = null, widgetId = null, onHeightChange, scopeRowIds = null, fullBleed = false, parentCtx = null, onRowsCreated = null, onTypeConfigChange = null }) {
  const emitOpenRecord = useOpenRecord();
  const {
    tableId, filters, dateFieldId, titleFieldId, colorByFieldId,
    // T1804 S1: the END of a multi-day event. Unset on every calendar that
    // exists today, and everything below is written so that unset means exactly
    // what it meant before -- see the fetch window.
    endFieldId = null,
    labelImageFieldId = null, labelImageSide = 'left',
    colorRules = EMPTY_OBJECT, size = 'M', eventSize = 'M', title, titleMode = 'visible', headingSize, align = 'left',
    buttons = [],   // T787: header action buttons, same as every other page widget
    defaultScale = 'month', defaultCustomDays = 3, defaultCustomWeeks = 3,   // T278 / T278c
    lockScale = false, defaultWeekendMode = 'show', lockWeekend = false,     // T284 designer locks
    // T273 interactions (defaults mirror the Interactions tab):
    allowOpenRecord = true, allowDragEdit = true, allowAdd = false, allowAddRow, allowCreateRecord, addViaForm, allowCopy = false, allowDelete = false,
    addFormId,   // T273b: '' / undefined = auto (default form), 'none' = quick create, else a formId
    recordLayoutId = null, recordSectionId = null, specialDays = null,   // T2050
    setupSort = EMPTY_LIST,
    userTabs = [], userDropdowns = [], allTab = null, defaultTabId = null, filterPersistence = 'remember', userTabsEnabled = true, userDropdownsEnabled = true,
  } = config;

  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { t, i18n } = useTranslation('common');
  const { t: tt } = useTranslation('table');   // T273: reuse existing row-op toast keys

  const [schemaMap, setSchemaMap] = useState({});   // fieldId -> field schema
  const [rawRows, setRows] = useState(null);            // null = loading
  const writeQueue = useMemo(() => createWriteQueue(), [tableId]);   // T2052: drag writes one at a time; every refetch re-applies the queued moves
  // T798: a record deleted by an action button disappears on the spot, not when
  // the SSE echo lands seconds later. Filters at read time -- setRows, the
  // refetch and the loaded-marker below still see the untouched list.
  const rows = useRowsMinusDeleted(tableId, rawRows);
  const [err, setErr] = useState(null);
  // T278: the cursor is a full DATE anchor now -- month mode keeps reading only
  // y/m (unchanged behaviour + unchanged print-state shape), the day-strip
  // scales anchor their window on it.
  const [cursor, setCursor] = useState(() => { const d = new Date(); return { y: d.getFullYear(), m: d.getMonth(), d: d.getDate() }; });
  const fetchGenRef = useRef(0);
  const onHCRef = useRef(onHeightChange);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);

  // T1179 S4: both viewer-controlled axes live in useCalendarScale -- persisted
  // pick, designer default as fallback, lock derived at render time (T284).
  const {
    weekendMode, setWeekend, effWeekendMode,
    scale, customDays, customWeeks, setScale,
    isMonth, aligned,
  } = useCalendarScale({
    widgetId, tableId,
    defaultWeekendMode, lockWeekend,
    defaultScale, defaultCustomDays, defaultCustomWeeks, lockScale,
  });

  // -- T88 S3: curated user filters (designer tabs + dropdowns) ----------------
  // Same shared useUserFilters hook + UserFilterBar as Table / List / Kanban; the
  // hook owns state + per-widget LS persistence + WHERE derivation and is schema-
  // agnostic, so the dropdown picker options come from THIS calendar's own schema
  // fetch. The bar renders as its OWN strip between the month toolbar and the
  // weekday header (the month-nav row stays uncluttered); `filterBarH` (measured
  // below) is added to the reported widget height so the fixed 6-row grid is not
  // clipped. `userFilterWhere` is AND-ed into the fetch WHERE.
  const wId = actionWidgetId || widgetId;
  const visibleUserTabs      = useVisibleUserTabs(userTabs);   // T1012: hidden + role allowlist, one definition
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: FULL config lists in -- the bar renders the visible ones, and a move
  // resolved against those would drop what this session cannot see.
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    activeTabFilters, dropdownConditions,   // T863: structured curated layers for the create-form prefill
    userFilterWhere,
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey: wId, defaultTabId, filterPersistence,
  });
  // Picker option lists keyed by field id -- { title, color:hex } shape; single-
  // select fields carry their options in the schema fetch (schemaMap values).
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(Object.values(schemaMap)), [schemaMap]);

  // The filter bar is a variable-height strip; measure it so the height report
  // (fixed toolbar + bar + weekday header + the month's week rows) accounts for
  // it -- outside auto the grid rows are a fixed cellPx each under
  // overflow-hidden, so an unmeasured bar would clip the last row.
  const filterBarRef = useRef(null);
  const [filterBarH, setFilterBarH] = useState(0);
  useEffect(() => {
    const el = filterBarRef.current;
    if (!el) return;
    if (typeof ResizeObserver === 'undefined') { setFilterBarH(el.offsetHeight); return; }
    const ro = new ResizeObserver(() => setFilterBarH(el.offsetHeight));
    ro.observe(el);
    setFilterBarH(el.offsetHeight);
    return () => ro.disconnect();
  }, []);

  // T867: how tall a FULL-BLEED auto calendar may grow before it scrolls inside
  // -- measured from the widget's own top edge down to the bottom of the
  // viewport, exactly like every other Auto widget (`useHeightCap`). Measuring
  // the TOP edge (not the height) is what keeps this out of a feedback loop:
  // growing the widget moves its bottom, never its top. `useLayoutEffect` so
  // the first paint is already capped instead of flashing at full content
  // height; `null` until then means "not measured yet", not "zero".
  // Re-measures on window resize only -- inside a full-bleed page nothing else
  // moves the top edge, and the cap is meaningless anywhere else.
  const rootRef = useRef(null);
  const [fillCapPx, setFillCapPx] = useState(null);
  useLayoutEffect(() => {
    const measure = () => setFillCapPx(viewportFillCapPx(rootRef.current));
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);

  const whereStr = useMemo(
    () => andWhereStrings([toWhereString(filters), userFilterWhere]),
    [JSON.stringify(filters || {}), userFilterWhere],
  );

  // Fetch schema + rows whenever the data source / filter changes.
  // E1 S7a: optional scopeRowIds restricts the fetch to the host record links.
  const _scoped     = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowIdsParam = _scoped ? scopeRowIds.filter((v) => v != null).join(',') : '';

  // Build the day grid for the active scale (T278). Month = the T279 grid:
  // weeks start Monday and the block is exactly as many WEEK ROWS as the month
  // actually touches (4..6) -- a trailing row built only from next-month days
  // is dead weight. week/2week = 1-2 Monday-aligned rows; day/3day/custom =
  // ONE rolling row of N columns anchored on the cursor date.
  // offset=days since preceding Monday (Mon=0, Sun=6).
  // T790 moved this memo up here (it used to sit just below onChipCtxMenu):
  // the fetch window is derived from the grid, so the fetch has to be able to
  // name `cells` in a dependency array. Contents unchanged.
  const cells = useMemo(() => {
    if (isMonth) {
      const first  = new Date(cursor.y, cursor.m, 1);
      const offset = (first.getDay() + 6) % 7;   // Mon=0 ... Sun=6
      const days   = new Date(cursor.y, cursor.m + 1, 0).getDate();   // day 0 of next month = last of this
      const weeks  = Math.ceil((offset + days) / 7);
      const start  = new Date(first);
      start.setDate(1 - offset);
      const out = [];
      for (let i = 0; i < weeks * 7; i++) {
        const d = new Date(start);
        d.setDate(start.getDate() + i);
        out.push(d);
      }
      return out;
    }
    const anchor = new Date(cursor.y, cursor.m, cursor.d ?? 1);
    const start  = aligned ? mondayOf(anchor) : anchor;
    const n      = scale === 'week' ? 7 : scale === '2week' ? 14
                 : scale === 'customWeeks' ? customWeeks * 7
                 : scale === 'day' ? 1 : scale === '3day' ? 3 : customDays;
    const out = [];
    for (let i = 0; i < n; i++) {
      const d = new Date(start);
      d.setDate(start.getDate() + i);
      out.push(d);
    }
    return out;
  }, [cursor, isMonth, aligned, scale, customDays, customWeeks]);

  // ── T790: windowed fetch ───────────────────────────────────────────────────
  // The calendar used to pull the WHOLE table on every load (limit 0, no date
  // bound) and slice it client-side. That is why month stepping was free --
  // `cursor` is not a fetch dependency -- and why the first paint paid for every
  // row the table has ever held. The fetch now carries a date range around the
  // visible grid, and stepping stays free for as long as the step lands inside
  // what is already loaded.
  //
  // Two spans drive the whole decision, both plain YYYY-MM-DD (ISO dates compare
  // lexicographically, so "is it covered" is a string comparison):
  //   need = the visible grid exactly. NOT covered -> we cannot paint at all.
  //   want = need +/- WINDOW_PAD_DAYS. Not covered -> we CAN paint, but the
  //          window should re-centre before the user walks off its edge.
  // Re-centring on the pad rather than on a miss is the whole point: stepping a
  // month lands inside `need` coverage and repaints instantly while the fetch
  // slides the window underneath. Keying off a miss instead would blank the grid
  // every other month.
  // One rule covers every scale -- the month grid and T278's day/week strips
  // both reduce to "first cell, last cell", so there is no per-scale branch.
  const needFrom = cells.length ? ymd(cells[0]) : '';
  const needTo   = cells.length ? ymd(cells[cells.length - 1]) : '';
  const wantFrom = cells.length ? ymd(shiftDays(cells[0], -WINDOW_PAD_DAYS)) : '';
  const wantTo   = cells.length ? ymd(shiftDays(cells[cells.length - 1], WINDOW_PAD_DAYS)) : '';
  const { dayMarks, markColor, isBlockedDay, sdErr } = useSpecialDays({ specialDays, from: needFrom, to: needTo, pageId, widgetId: wId, t });   // T2050
  // T1804 S1: which COLUMNS the window asks for -> fetchFields.js (why, there).
  const fieldsParam = useMemo(
    () => calendarFetchFields({ dateFieldId, endFieldId, titleFieldId, colorByFieldId,
                                labelImageFieldId, colorRules, setupSort }),
    [dateFieldId, endFieldId, titleFieldId, colorByFieldId, labelImageFieldId, colorRules, setupSort]);

  // Everything that invalidates loaded rows no matter what the dates say. A
  // change here is always a hard reload: the window we hold describes rows
  // selected under different filters -- or, since T794, rows carrying a
  // different set of COLUMNS -- so its coverage means nothing.
  // T1804 S1: endFieldId joins the key. It changes the WHERE, so a window
  // loaded under the old value describes a different row set -- the same reason
  // dateFieldId and whereStr are here.
  const dataKey   = `${tableId}|${dateFieldId}|${endFieldId ?? ''}|${whereStr}|${fieldsParam}|${pageId ?? ''}|${wId ?? ''}|${rowIdsParam}|${_scopeEmpty ? 1 : 0}`;
  const loadedRef = useRef(null);   // { key, from, to } -- what the rows on screen actually cover

  // T45 S6: print AS a calendar -- the MONTH the user is looking at (cursor travels
  // with the state, so paging to March and hitting print gives you March, not today).
  usePrintState(actionWidgetId || widgetId, () => {
    if (!tableId || !dateFieldId) return null;
    return {
      kind: 'view', viewType: 'calendar', tableId,
      filters: whereStr || '',
      scopeRowIds: _scoped ? scopeRowIds : null,
      // T1811: endFieldId belongs in BOTH lists, and out of either it fails
      // SILENTLY -- out of fieldIds the server never fetches the value, out of
      // `calendar` it does not know which column that value is.
      fieldIds: [dateFieldId, endFieldId, titleFieldId, colorByFieldId, colorRules?.backgroundField, colorRules?.leftBorderField].filter(Boolean),
      calendar: { dateFieldId, endFieldId: endFieldId || null, titleFieldId, colorByFieldId, cursor: { y: cursor.y, m: cursor.m },
        // T744: the row-height mode travels, so paper budgets chips per day the
        // same way the screen does -- 'auto' hides nothing, S/M/L cap at
        // SIZE_CHIPS and show "+N more". Printing a fixed 6 made an 'auto'
        // calendar drop rows it plainly shows.
        size: size || 'M',
        // T744b: eventSize travels too. `size` decides HOW MANY chips a day
        // budgets; eventSize decides how TALL each chip is (EVENT_SIZE above --
        // image, line height, and the text bump at L/XL). Printing a fixed chip
        // made an XL calendar come out with S-sized labels: the right events, the
        // wrong rhythm, and thumbnails a quarter of their on-screen size.
        eventSize: eventSize || 'M',
        // T291: the label thumbnail travels too -- the server inlines the image
        // per event through the same _photo_map the card views print with.
        labelImageFieldId: labelImageFieldId || null,
        labelImageSide: labelImageSide === 'right' ? 'right' : 'left',
        // T287/T288: the full colour-rules config travels print-ready (rule
        // conditions as backend filter JSON + fromField channel ids), so the
        // server paints every printed event exactly like the screen: rules
        // first-match-wins (resolved by the SERVER's filter engine), then the
        // fromField select colour via the rows' own chips.
        colorRules: printableColorRules(colorRules),
        // T278: non-month scales print as the day strip the user is looking at;
        // the explicit day list saves the server from re-deriving alignment.
        scale, days: isMonth ? null : visibleCells.map(ymd), specialDays: specialDays ? { ...specialDays, color: markColor } : null },   // T2151: pdf_special_days.py reads them the way useSpecialDays does
      title: titleMode !== 'off' ? (title || '') : '',
    };
  });

  // T790: schema THEN rows, sequential -- this used to be one Promise.all. The
  // window filter has to declare the date field's uidt (see windowWhere above),
  // and on a cold load the schema is the only thing that knows it. getBrFields
  // is cached per (table, pageId, widgetId), so only the very first load pays
  // the extra hop -- and it pays it to avoid fetching the entire table.
  // `hard` = blank the grid and show the loading state; a soft run leaves the
  // rows the user is looking at on screen while the window slides underneath.
  const runFetch = useCallback((from, to, hard) => {
    if (!tableId) { setRows(null); loadedRef.current = null; return; }
    const gen = ++fetchGenRef.current;
    const key = dataKey;
    setErr(null);
    if (hard) setRows(null);
    getBrFields(tableId, pageId, wId).then((fieldsRes) => {
      if (gen !== fetchGenRef.current) return null;
      const sm = {};
      (fieldsRes?.fields ?? []).forEach((f) => { sm[f.id] = f; });
      setSchemaMap(sm);
      if (_scopeEmpty) return { list: [] };
      // The window is AND-ed for the FETCH ONLY. `whereStr` itself stays clean
      // because printState hands it to the server, which derives the printed
      // range from the cursor -- baking the window into the shared string would
      // hand the PDF a date filter it never had.
      // T800: the uidt lookup goes through fieldByAnyId because schemaMap's key
      // shape is not a contract we control, and windowWhere normalises the id
      // itself -- before that, `field_${dateFieldId}` on an already-prefixed
      // 'field_8873' produced `field_field_8873`, which the backend cannot
      // resolve (int('field_8873') throws) and therefore DROPS in silence. The
      // window has been a no-op since T790 because of it.
      // T1804 S1: overlapWhere, not windowWhere -- a calendar entry with an end
      // is an INTERVAL. The predicate and the reasoning behind it (including why
      // the reverse substitution LOSES ROWS, and the open-ended arm) live at the
      // function, T1572 in constants.js; not repeated here.
      // What is new and load-bearing for THIS commit: with no end field
      // configured overlapWhere RETURNS windowWhere, so every calendar that
      // exists today compiles to the identical query it compiled to before.
      const win = overlapWhere(dateFieldId, fieldByAnyId(sm, dateFieldId)?.uidt,
                               endFieldId, fieldByAnyId(sm, endFieldId)?.uidt, from, to);
      return getBrTableData(tableId, 0, fieldsParam, andWhereStrings([whereStr, win]), pageId, wId, rowIdsParam);
    }).then((dataRes) => {
      if (dataRes == null || gen !== fetchGenRef.current) return;
      // Wholesale replace, no merge by row id: the window we just fetched
      // contains the visible span by construction, so what came back IS
      // everything the grid can show.
      setRows(writeQueue.overlay(dataRes?.list ?? []));   // T2052: the server does not know the queued moves yet
      loadedRef.current = { key, from, to };
    }).catch(() => {
      if (gen !== fetchGenRef.current) return;
      setErr(t('calendar.loadFailed'));
      setRows([]);
      loadedRef.current = null;   // a failed window must never read as covered
    });
  }, [tableId, dateFieldId, whereStr, fieldsParam, pageId, wId, rowIdsParam, _scopeEmpty, dataKey, t, writeQueue]);

  // One effect, two outcomes: re-centre the window, or blank and reload.
  useEffect(() => {
    if (!tableId || !needFrom) return;
    const L = loadedRef.current;
    const covers = (a, b) => !!L && L.key === dataKey && L.from <= a && L.to >= b;
    if (covers(wantFrom, wantTo)) return;              // padded window still intact
    runFetch(wantFrom, wantTo, !covers(needFrom, needTo));
  }, [dataKey, needFrom, needTo, wantFrom, wantTo, tableId, runFetch]);

  // SSE: refetch when this table changes -- the window we are HOLDING, not a
  // reset to today. Soft, so someone else's save elsewhere in the table does
  // not blank the grid under the user. T2052: the same re-read follows a drag write that timed out.
  const refetchSoft = useCallback(() => { const L = loadedRef.current; runFetch(L?.from || wantFrom, L?.to || wantTo, false); }, [runFetch, wantFrom, wantTo]);
  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) refetchSoft();
  }, [lastEvent]);

  const titleOf = useCallback((fid) => (fid != null ? schemaMap[fid]?.title ?? null : null), [schemaMap]);

  // Rows in, one bucket per day out. T273's sort rule and T1804's span rule live
  // together in byDay.js, with the reason they cannot be separated.
  const byDay = useMemo(() => buildByDay({
    rows,
    dateTitle: dateFieldId != null ? titleOf(dateFieldId) : null,
    endTitle:  endFieldId  != null ? titleOf(endFieldId)  : null,
    setupSort, titleOf,
    gridFrom: cells.length ? ymd(cells[0]) : null,
    gridTo:   cells.length ? ymd(cells[cells.length - 1]) : null,
  }), [rows, dateFieldId, endFieldId, titleOf, setupSort, cells]);

  // Event background: color rules win, then the single-select option color
  // (T276: colorRules.backgroundField via resolveChannelColor -- fromField hues
  // are the final chip color, rule hues go through the pastel mix), then the
  // legacy pre-T276 colorByFieldId (old Calendar Display COLOR section; kept as
  // a read fallback so untouched panels render unchanged -- the Colors tab
  // migrates and clears it on first edit), then neutral. The left border is the
  // channel new to the calendar: a 3px accent on the chip, same as table rows.
  const eventStyle = useCallback((row) => {
    // T1474: channels from the shared splice; the colorByFieldId fallback below
    // is calendar-specific and hangs off the CHANNEL being absent (the original
    // `else if`), not off the mixed colour being falsy -- those differ.
    const { bg: _bg, border: _bd, bgColor: _bgColor } = rowPaint(colorRules, row, schemaMap, _isDark);
    let bg = _bgColor;
    if (!_bg && colorByFieldId != null) {
      const t = titleOf(colorByFieldId);
      const v = t ? row[t] : null;
      if (v && typeof v === 'object' && v.color) bg = brHex(v.color);
      if (!bg) {
        const sel = asStr(v);
        const found = (schemaMap[colorByFieldId]?.options ?? []).find((o) => o.title === sel);
        if (found) bg = brHex(found.color);
      }
    }
    bg = bg || NEUTRAL_BG;
    return { background: bg, color: textOnBg(bg), borderLeft: _bd ? `3px solid ${_bd.hue}` : undefined,
      ...(channelBlinkStyle(_bg, bg, _bd) ?? {}) };
  }, [colorRules, colorByFieldId, schemaMap, titleOf, _isDark]);

  const eventLabel = useCallback((row) => {
    const t = titleOf(titleFieldId);
    const s = t ? asStr(row[t]) : '';
    return s || '(untitled)';
  }, [titleFieldId, titleOf]);

  // T272: thumbnail URL for the chip, or null. Attachment files go through the
  // size-aware /api/thumbnail proxy (imageProxyUrl) or the rasterizer
  // (attachmentThumbUrl) -- both already append the signed file token; a URL
  // field is used as-is. See resolveImageSrc for the value shapes handled.
  const labelImage = useCallback((row) => {
    if (labelImageFieldId == null || labelImageFieldId === '') return null;
    const t = titleOf(labelImageFieldId);
    if (!t) return null;
    return resolveImageSrc(row[t]);
  }, [labelImageFieldId, titleOf]);
  const imgSide = labelImageSide === 'right' ? 'right' : 'left';

  // T1464: same shape as the six widgets gated first, so ONE contract covers
  // them all and test_open_record_layout.cjs recognises it without being
  // taught a second spelling.
  const canOpen = !!recordLayoutId, clickable = allowOpenRecord !== false && canOpen;   // T1808: chip, day popover and context menu all offered "open" without a layout (T1633)
  const openRecord = useCallback((row) => {
    const rowId = row?.Id ?? row?.id;
    if (rowId == null) return;
    if (!canOpen) return;
    emitOpenRecord({ tableId, rowId, pageId, widgetId: actionWidgetId || widgetId, layoutId: recordLayoutId ?? undefined, sectionId: recordSectionId ?? undefined });
  }, [tableId, pageId, actionWidgetId, widgetId, recordLayoutId, recordSectionId, emitOpenRecord]);

  // T277: the overflow marker used to be a dead end -- events past the chip
  // budget had no reachable path in the UI at all. It is a button now, and it
  // opens a day popover with the full list. Portalled to body on purpose: every
  // day cell is overflow-hidden, so an inline popover would be clipped by the
  // very cell that could not fit the events it exists to show.
  // T1479: the "+N more" popover lives in useDayPopover -- its geometry is
  // measured from the anchor rect, so it belongs with the measuring, not here.
  const { dayPop, openDayPop, closeDayPop } = useDayPopover({
    i18n, cursor, weekendMode, size, scale, customDays, customWeeks,
  });

  // T278 scale dropdown (Airtable parity): the scales on top, then Custom with
  // its day-count input. T284 split the weekend modes OUT of this menu into
  // their own dropdown next to it, so each axis can be locked (hidden)
  // independently by the designer. Both portalled to body for the same reason
  // the day popover is: the widget root clips.
  // T1479 action (4): the toolbar's three popovers -- where they open, when they
  // close, and the drafts the scale menu holds while somebody types -- live in
  // useToolbarPopovers. Same anchoring arithmetic three times, one escape stack,
  // and one repaint rule that applies to exactly one of them, for a reason the
  // hook writes down.
  const {
    scaleBtnRef, scaleMenu, setScaleMenu, openScaleMenu,
    customDraft, setCustomDraft, customWDraft, setCustomWDraft,
    applyCustom, applyCustomWeeks,
    wkndBtnRef, wkndMenu, setWkndMenu, openWkndMenu,
    dateBtnRef, datePick, setDatePick,
  } = useToolbarPopovers({ cursor, size, scale, setScale, customDays, customWeeks });

  // --- T273 write ops: move (drag), add (day "+"), duplicate (context menu) ---
  // Same contract as Kanban / useRowOps: PATCH/POST first, register the inverse
  // on the global undoStore only after the write lands; the grid refreshes via
  // the existing SSE pipeline. This file sits on the eslint no-restricted-imports
  // allowlist BECAUSE of these registrations -- keep them paired.
  const rid = (row) => row?.Id ?? row?.id;

  // T302: the day cell offers two INDEPENDENT actions -- Add row (blank row on
  // that date, instant) and Create record (form with the date pre-filled). Each
  // has its own toggle + role perms; legacy `allowAdd` + mode is mapped here.
  const addActions = resolveAddActions({ allowAdd, allowAddRow, allowCreateRecord, addFormId, addViaForm });

  // T1479: every write this widget makes lives in useCalendarWrites -- one
  // subject (a day cell becoming a row) that was interleaved with fetching,
  // popovers, scale menus and 355 lines of JSX. `rid` and `titleOf` go down
  // because the render reads them too; `dragRow` stays up for the same reason.
  const { createRecordOnDay, addRowOnDay, duplicateEvent, deleteEvent } = useCalendarWrites({
    tableId, pageId, widgetId, actionWidgetId, dateFieldId, schemaMap,
    rows, setRows, onRowsCreated, openRecord, allowOpenRecord, addActions,
    filters, activeTabFilters, dropdownConditions, parentCtx,
    rid, titleOf, tt,
  });

  // T1479: the drag cluster lives in useCalendarDrag -- one subject (a chip
  // changing days) that was spread between the toolbar popovers and the JSX.
  // `rid`/`titleOf`/`t` go down because the render reads them too.
  // T1804 S3: endFieldId goes down because moving a RUN writes two dates. The
  // hook shifts both by the same number of days, or abandons the move -- moving
  // one end alone is what silently changes a run's length.
  const { canDrag, canResize, touchDrag, touchResize, canDrop, dragRow, sensors, handleDragStart, handleDragEnd, clearDrag } = useCalendarDrag({
    allowDragEdit, tableId, dateFieldId, endFieldId, pageId, widgetId, actionWidgetId,
    rows, setRows, rid, titleOf, t, isBlockedDay, writeQueue, refetchSoft,   // T2052: queue + re-read
  });

  // T1479: the chip menu, its delete confirmation, and the one rule all four of
  // its handlers were copies of -- take the row, close, THEN act -- live in
  // useChipMenu. `takeMenuRow()` / `takeConfirmRow()` are that rule.
  const {
    ctxMenu, onChipCtxMenu, closeCtxMenu, takeMenuRow,
    confirmDel, askDelete, closeConfirm, takeConfirmRow,
  } = useChipMenu({ allowCopy, allowDelete });

  // T790: `cells` is built above the fetch block, not here -- the windowed fetch
  // names it in a dependency array (temporal dead zone otherwise). See T278 above.
  // Single source of truth for the row count -- every geometry below reads it.
  // Subsumes T279's weeksN: in month mode it IS cells.length/7 (4..6).
  const baseCols = aligned ? 7 : cells.length;   // columns before weekend filtering
  const rowsN    = Math.ceil(cells.length / baseCols);

  // Derived: visibleCells/headers/colTemplate from cells + the EFFECTIVE weekend
  // mode (aligned scales only). Non-aligned headers name their exact dates --
  // those columns ARE specific days, a bare weekday row would be ambiguous.
  const visibleCells   = effWeekendMode === 'hide' ? cells.filter((d) => !isWknd(d)) : cells;
  const numCols        = effWeekendMode === 'hide' ? baseCols - 2 : baseCols;
  const visibleHeaders = aligned
    ? (effWeekendMode === 'hide' ? weekdaysShort(i18n.language).slice(0, 5) : weekdaysShort(i18n.language))
    : visibleCells.map((d) => `${weekdaysShort(i18n.language)[(d.getDay() + 6) % 7]} ${d.getDate()}`);
  const wkndColPx = wkndColPxFor(eventSize);
  const colTemplate = effWeekendMode === 'collapse'
    ? `repeat(5, 1fr) ${wkndColPx}px ${wkndColPx}px`
    : `repeat(${numCols}, 1fr)`;

  // T280: the chip box is a per-widget value now, so every height that used to
  // read a module constant reads THIS instead. `sizeCell` is rebuilt per render
  // (three additions) rather than memoised -- memoising it would only add a
  // dependency to get wrong.
  const evbox    = evBox(eventSize);
  const sizeCell = sizeCellFor(eventSize);
  const isAuto   = size === 'auto';
  const cellPx   = sizeCell[size]  ?? sizeCell.M;
  // The chip budget is a MONTH concept: the other scales always show every chip
  // (that is what a day column is for), so their maxChips is unbounded and the
  // '+N more' marker never renders there.
  // The chip budget follows the ROW HEIGHT, in every scale (T282). T278 wired
  // the day/week strips to always-auto, which quietly killed S/M/L there: the
  // rows ignored the setting and grew with the data. Row height is a display
  // choice the viewer made, so it rules everywhere -- only 'auto' is unbounded,
  // and only 'auto' rows are measured from the data.
  const maxChips = isAuto ? Infinity : (SIZE_CHIPS[size] ?? SIZE_CHIPS.M);
  const todayKey = ymd(new Date());

  // T277 auto: one height per ROW = its busiest day. This runs for size 'auto'
  // ONLY, in every scale (T282) -- S/M/L mean fixed rows of exactly that height
  // whether you are looking at a month, a week or a 3-day strip, and events past
  // the budget go behind the "+N more" popover exactly as they do in the month.
  // The floor keeps an EMPTY auto row usable as a T273 drop target instead of
  // collapsing to a stripe: a month row floors at S, while a day/week strip
  // floors taller (STRIP_ROW_PX for one row, STRIP_ROW2_PX for two) because a
  // near-empty strip should still read as a column view. Only 'hide' days are
  // skipped from the maximum -- since T274 a COLLAPSED weekend cell renders
  // real chips (just clipped by the narrow column), so counting it is what
  // keeps auto's promise that nothing is hidden.
  const autoRows = isAuto;
  const rowPx = useMemo(() => {
    if (!autoRows) return null;
    const floor = isMonth ? sizeCell.S : (rowsN === 1 ? STRIP_ROW_PX : STRIP_ROW2_PX);
    const chipPx = autoChipPx(eventSize);
    const out = [];
    for (let w = 0; w < rowsN; w++) {
      let maxN = 0;
      for (let i = 0; i < baseCols; i++) {
        const d = cells[w * baseCols + i];
        if (!d || (effWeekendMode === 'hide' && isWknd(d))) continue;
        const n = (byDay[ymd(d)] || []).length;
        if (n > maxN) maxN = n;
      }
      out.push(Math.max(AUTO_BASE_PX + chipPx * maxN, floor));
    }
    return out;
  }, [autoRows, isMonth, rowsN, baseCols, cells, byDay, effWeekendMode, eventSize, sizeCell.S]);

  const rowTemplate = rowPx ? rowPx.map((px) => `${px}px`).join(' ') : `repeat(${rowsN}, ${cellPx}px)`;
  const autoSumPx   = rowPx ? rowPx.reduce((a, b) => a + b, 0) : 0;
  // T281: WHO scrolls depends on full-bleed, per the house height model (T80).
  // A full-bleed calendar fills the viewport, so growth has nowhere to go and
  // the T277b ceiling + inner scroll is the only sane answer. A NON-full-bleed
  // one in Auto must grow to its full content and let the PAGE scroll -- same
  // as the table -- because capping it there hides events behind an inner
  // scrollbar inside a widget the page could simply have made taller. Reported
  // height follows the same split: the true sum when the page scrolls, the
  // ceiling when the widget does.
  // T867: the ceiling is MEASURED, not counted in chips. It used to be
  // `rowsN * an L-sized cell` -- a MONTH shape: a month has 5-6 rows, so the
  // number landed near a viewport by accident and the cap almost never bit. A
  // week / day strip has ONE row, so the SAME formula capped the whole view at
  // 198px (eventSize L; 150 at XS) -- below the strip's own auto FLOOR
  // (STRIP_ROW_PX 220), which made capsGrowth permanently true there: even an
  // empty week scrolled inside itself while half the page stayed blank. What a
  // full-bleed widget may grow to is the distance from its top edge to the
  // bottom of the viewport, and that is a measurement, not an arithmetic on
  // chip counts -- so it comes from the same helper every other Auto widget
  // uses (`viewportFillCapPx`). Unmeasured (`null`) means NO cap: a ceiling you
  // have not measured is not a ceiling.
  const maxGridPx   = fillCapPx == null ? Infinity : Math.max(120, fillCapPx - filterBarH - CHROME_PX);
  const capsGrowth  = fullBleed && !!rowPx && autoSumPx > maxGridPx;
  const gridPx      = rowPx ? (capsGrowth ? maxGridPx : autoSumPx) : rowsN * cellPx;
  const autoScrolls = capsGrowth;

  // T1479 (4): the two context values. Memoised because a fresh object per render
  // re-renders every consumer on every keystroke -- and because a literal default
  // in a destructure downstream would do the same thing more quietly (KL-698).
  // The split is the boundary: CHIP is how one event is painted, GRID is where
  // the days sit and what a DAY can do. Nothing appears in both.
  // T1804 S2: `segOf` is the ONE thing a chip may learn about the calendar around
  // it -- whether this event runs past the day it is being drawn in. It takes a
  // day key rather than handing the chip the grid: the boundary gridContext.jsx
  // defends is that a chip cannot find out WHICH cell it landed in, and a
  // resolver the caller feeds the key to keeps that true.
  const segOf = useCallback((row, key) => {
    const dt = titleOf(dateFieldId);
    const et = endFieldId != null ? titleOf(endFieldId) : null;
    if (!dt || !et || !row) return { multi: false, first: true, last: true };
    return spanSeg(row[dt], row[et], key);
  }, [titleOf, dateFieldId, endFieldId]);

  const chipCtx = useMemo(() => ({
    canDrag, canResize, touchDrag, touchResize, allowOpenRecord: clickable, openRecord, onChipCtxMenu,
    eventStyle, eventLabel, labelImage, imgSide, evbox, rid, segOf,
    draggingId: dragRow ? String(rid(dragRow)) : null,   // T1804 S3 -- see gridContext.jsx for why an ID and not the row
  // `rid` is deliberately NOT in this list: it is a plain arrow rebuilt every
  // render, so naming it would make chipCtx a fresh object per render -- exactly
  // the re-render this memo exists to prevent. `segOf` IS listed: it is a
  // useCallback with an honest dependency list.
  }), [canDrag, canResize, touchDrag, touchResize, clickable, openRecord, onChipCtxMenu, eventStyle, eventLabel, labelImage, imgSide, evbox, segOf, dragRow]);
  const gridCtx = useMemo(() => ({
    colTemplate, rowTemplate, visibleHeaders, visibleCells, byDay, maxChips,
    isMonth, cursor, effWeekendMode, todayKey, autoScrolls, rows, canDrag, canDrop,
    addActions, addRowOnDay, createRecordOnDay, openDayPop, dayMarks, markColor, isBlockedDay,
    sensors, handleDragStart, handleDragEnd, clearDrag, dragRow,
  }), [colTemplate, rowTemplate, visibleHeaders, visibleCells, byDay, maxChips,
       isMonth, cursor, effWeekendMode, todayKey, autoScrolls, rows, canDrag, canDrop,
       addActions, addRowOnDay, createRecordOnDay, openDayPop, dayMarks, markColor, isBlockedDay,
       sensors, handleDragStart, handleDragEnd, clearDrag, dragRow]);

  // Report widget height (toolbar + weekday header + grid). Ref'd callback so
  // this fires only on height change, not on every onHeightChange identity
  // change. The dep is `gridPx` (a NUMBER) and not rowPx: in auto mode the
  // height moves with the DATA, so a fresh array each render would re-fire the
  // effect forever.
  useEffect(() => {
    const cb = onHCRef.current; if (!cb) return;
    const totalPx = CHROME_PX + filterBarH + gridPx;
    cb(Math.max(16, Math.ceil((totalPx + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))));
  }, [gridPx, filterBarH]);

  // T278: the arrows step by the active scale -- a month in month mode, the
  // window length otherwise (a 3-day strip pages by 3 days, custom N by N).
  const shiftCursor = useCallback((c, dir) => {
    if (isMonth) { const d = new Date(c.y, c.m + dir, 1); return { y: d.getFullYear(), m: d.getMonth(), d: 1 }; }
    const step = scale === 'custom' ? customDays
               : scale === 'customWeeks' ? customWeeks * 7
               : (SCALE_STEP[scale] || 7);
    const d = new Date(c.y, c.m, c.d ?? 1);
    d.setDate(d.getDate() + dir * step);
    return { y: d.getFullYear(), m: d.getMonth(), d: d.getDate() };
  }, [isMonth, scale, customDays, customWeeks]);
  const goPrev  = () => setCursor((c) => shiftCursor(c, -1));
  const goNext  = () => setCursor((c) => shiftCursor(c, +1));
  const goToday = () => { const d = new Date(); setCursor({ y: d.getFullYear(), m: d.getMonth(), d: d.getDate() }); };

  // Toolbar heading: month keeps "July 2026"; the strips show their real span
  // ("29 Jun – 5 Jul 2026"), collapsing the left side when the span stays
  // inside one month.
  const rangeLabel = useMemo(() => {
    if (isMonth) return `${monthName(i18n.language, cursor.m)} ${cursor.y}`;
    const a = visibleCells[0]; const b = visibleCells[visibleCells.length - 1];
    if (!a || !b) return '';
    if (ymd(a) === ymd(b)) return `${a.getDate()} ${monthName(i18n.language, a.getMonth())} ${a.getFullYear()}`;
    const sameM = a.getMonth() === b.getMonth() && a.getFullYear() === b.getFullYear();
    const left  = sameM ? String(a.getDate())
      : `${a.getDate()} ${monthName(i18n.language, a.getMonth())}${a.getFullYear() !== b.getFullYear() ? ' ' + a.getFullYear() : ''}`;
    return `${left} – ${b.getDate()} ${monthName(i18n.language, b.getMonth())} ${b.getFullYear()}`;
  }, [isMonth, cursor, visibleCells, i18n.language]);

  if (!tableId) {
    return <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">Select a data source for this calendar.</div>;
  }
  if (dateFieldId == null) {
    return (
      <div className="h-full flex flex-col items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint gap-2">
        <CalendarDays size={20} className="text-fg-faint" />
        Pick a date field in the calendar settings.
      </div>
    );
  }

  return (
    <div ref={rootRef} className="h-full flex flex-col bg-surface rounded-xl overflow-hidden">
      {/* Toolbar. T2304: a centred / right title takes a row of its own -- inside the bar it could only centre in what the date controls leave */}
      {title && titleMode !== 'off' && align !== 'left' && <div className={'px-3 pt-2 font-semibold text-fg truncate ' + toolbarTitleCls(headingSize, align, 'text-sm')}>{title}</div>}
      <div data-toolbar className="flex flex-wrap md:flex-nowrap items-center gap-x-1.5 gap-y-1 px-3 py-2 border-b border-line">
        {title && titleMode !== 'off' && align === 'left' && <span className={'font-semibold text-fg mr-2 truncate ' + toolbarTitleCls(headingSize, align, 'text-sm')}>{title}</span>}
        <TimeNav onPrev={goPrev} prevTitle={t('datePicker.prevMonth')}
          onToday={goToday} todayLabel={t('datePicker.today')}
          onNext={goNext} nextTitle={t('datePicker.nextMonth')} />
        {/* T749: the range label IS the date picker trigger. Picking a day only
            moves the cursor -- what the grid then shows follows the existing
            `cells` rule: month mode renders the month CONTAINING that day, the
            rolling scales (day/3day/week/custom) anchor their window on it, so
            the chosen date is always in frame. */}
        <button ref={dateBtnRef} type="button" onClick={() => setDatePick((v) => !v)}
          title={t('datePicker.jumpTo')}
          className={'flex shrink-0 whitespace-nowrap items-center gap-1 ml-1 px-1.5 py-0.5 -my-0.5 rounded-lg text-sm font-semibold hover:bg-surface-2 '
            + (datePick ? 'text-accent bg-surface-2' : 'text-fg')}>
          {rangeLabel}
          <ChevronDown size={14} className="text-fg-faint" />
        </button>
        {datePick && (
          <MiniCalendar
            isoVal={ymd(new Date(cursor.y, cursor.m, cursor.d ?? 1))}
            anchorRef={dateBtnRef}
            allowClear={false}
            onPick={(iso) => {
              setDatePick(false);
              if (!iso) return;
              const d = new Date(iso.slice(0, 10) + 'T00:00:00');
              if (isNaN(d)) return;
              setCursor({ y: d.getFullYear(), m: d.getMonth(), d: d.getDate() });
            }}
            onClose={() => setDatePick(false)}
          />
        )}
        <div className="ml-auto flex items-center gap-1.5">
          {(err || sdErr) && <span className="text-xs text-red-500">{err || sdErr}</span>}
          {/* T278: the scale dropdown (replaced the 7d/5d+/5d cycle button).
              T284: weekend modes moved out to their own dropdown next to it,
              and either button disappears when the designer locks that axis. */}
          {!lockScale && (
            <button ref={scaleBtnRef} type="button" onClick={() => (scaleMenu ? setScaleMenu(null) : openScaleMenu())}
              className={'flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-lg border hover:border-accent/60 '
                + (scaleMenu ? 'border-accent/60 text-accent' : 'border-line text-fg-2')}>
              {scale === 'custom' ? t('calendar.scaleMenu.customLabel', { count: customDays })
                : scale === 'customWeeks' ? t('calendar.scaleMenu.customWeeksLabel', { count: customWeeks })
                : t('calendar.scaleMenu.' + scale)}
              <ChevronDown size={12} className="text-fg-faint" />
            </button>
          )}
          {aligned && !lockWeekend && (
            <button ref={wkndBtnRef} type="button" onClick={() => (wkndMenu ? setWkndMenu(null) : openWkndMenu())}
              className={'flex items-center gap-1 px-2 py-1 text-xs font-medium rounded-lg border hover:border-accent/60 '
                + (wkndMenu ? 'border-accent/60 text-accent' : 'border-line text-fg-2')}>
              {t('calendar.weekend.' + weekendMode)}
              <ChevronDown size={12} className="text-fg-faint" />
            </button>
          )}
          {/* T787: buttons LEFT of the view picker -- the picker owns the far
              right edge on every toolbar (T779). The calendar toolbar always
              renders, so there is no hasToolbar gate to widen here. */}
          <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
          {viewNav && viewNav.canSwitch && (
            <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
          )}
        </div>
      </div>

      {/* T88 S3: curated user-filter strip (table-faithful shared bar) -- its own
          row between the month toolbar and the weekday header so the month-nav row
          stays uncluttered. Wrapper is always mounted (stable ref for the height
          measure); the bar self-nulls when no presets are configured (no strip). */}
      <div ref={filterBarRef} className="flex-shrink-0">
        <UserFilterBar
          userTabs={visibleUserTabs}
          allTab={allTab}
          userDropdowns={visibleUserDropdowns}
          userTabsEnabled={userTabsEnabled}
          userDropdownsEnabled={userDropdownsEnabled}
          onReorderUserTabs={onReorderTabs}
          onReorderUserDropdowns={onReorderDropdowns}
          activeTabId={activeTabId}
          setActiveTabId={setActiveTabId}
          dropdownValues={dropdownValues}
          setDropdownValues={setDropdownValues}
          defaultDropValues={defaultDropValues}
          fieldOptions={userFilterFieldOptions}
          tableId={tableId}
          optionsCtx={{ pageId, widgetId: wId }}   // T868
          layout="stacked"
        />
      </div>

      {/* T1479 (4): the grid moved to MonthGrid.jsx behind TWO contexts -- how a
          chip is painted, and where the days sit. Measured first: cut literally
          as the audit asked, MonthGrid would have taken 33 props for 99 lines
          (3.0 lines per name; two good seams the same day scored 11/1 and 7/1),
          which is the "moved lines, not a seam" this ticket exists to stop.
          gridContext.jsx carries the reasoning and, more usefully, the list of
          what each side deliberately CANNOT reach. */}
      <CalendarChipProvider value={chipCtx}>
        <CalendarGridProvider value={gridCtx}>
          <MonthGrid />
        </CalendarGridProvider>
      </CalendarChipProvider>

      {/* T278 scale menu -- portalled for the same clipping reason as the day
          popover; a real backdrop element so outside-click cannot race the
          button. Sits BELOW the day popover / context menu z-wise: picking a
          scale repaints the grid, which closes those anyway. */}
      {scaleMenu && portal(
        <div className="fixed inset-0 z-[70]" onMouseDown={() => setScaleMenu(null)}>
          <div className="absolute bg-surface border border-line rounded-lg shadow-menu py-1"
            style={{ left: scaleMenu.x, top: scaleMenu.y, width: 208 }}
            onMouseDown={(e) => e.stopPropagation()}>
            {SCALE_ORDER.map((s) => (
              <button key={s} type="button" onClick={() => { setScale(s); setScaleMenu(null); }}
                className="w-full flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-fg-2 hover:bg-surface-2 text-left">
                <span>{t('calendar.scaleMenu.' + s)}</span>
                {scale === s && <Check size={14} className="text-accent" />}
              </button>
            ))}
            {/* T278b/T278c: the number alone said neither the unit nor which
                unit was meant, so Custom is two rows now -- each with its own
                inline count and a translatable unit after it. A row reads as
                one sentence ("Custom [4] days") and matches the toolbar label.
                Days cap at 6 and weeks at 12: past six columns a day strip is
                unreadable and what you actually want is the week scale. */}
            <div className={'flex items-center justify-between gap-2 px-3 py-1.5 text-xs ' + (scale === 'custom' ? 'text-accent' : 'text-fg-2')}>
              <button type="button" className="flex-1 text-left hover:text-accent"
                onClick={() => applyCustom(null, true)}>
                {t('calendar.scaleMenu.custom')}
              </button>
              <input type="number" min={CUSTOM_MIN} max={CUSTOM_MAX}
                value={customDraft ?? String(customDays)}
                onChange={(e) => setCustomDraft(e.target.value)}
                onBlur={() => { if (customDraft != null) applyCustom(customDraft, false); }}
                onKeyDown={(e) => { if (e.key === 'Enter') applyCustom(customDraft, true); }}
                className="w-12 px-1 py-0.5 text-xs border border-line rounded-lg bg-surface text-fg-2 text-center"
                aria-label={t('calendar.scaleMenu.customDays')} />
              <span className="text-fg-faint shrink-0">{t('calendar.scaleMenu.customUnit')}</span>
            </div>
            <div className={'flex items-center justify-between gap-2 px-3 py-1.5 text-xs ' + (scale === 'customWeeks' ? 'text-accent' : 'text-fg-2')}>
              <button type="button" className="flex-1 text-left hover:text-accent"
                onClick={() => applyCustomWeeks(null, true)}>
                {t('calendar.scaleMenu.customWeeks')}
              </button>
              <input type="number" min={CUSTOMW_MIN} max={CUSTOMW_MAX}
                value={customWDraft ?? String(customWeeks)}
                onChange={(e) => setCustomWDraft(e.target.value)}
                onBlur={() => { if (customWDraft != null) applyCustomWeeks(customWDraft, false); }}
                onKeyDown={(e) => { if (e.key === 'Enter') applyCustomWeeks(customWDraft, true); }}
                className="w-12 px-1 py-0.5 text-xs border border-line rounded-lg bg-surface text-fg-2 text-center"
                aria-label={t('calendar.scaleMenu.customWeeksCount')} />
              <span className="text-fg-faint shrink-0">{t('calendar.scaleMenu.customWeeksUnit')}</span>
            </div>
          </div>
        </div>, document.body)}

      {/* T284 weekend menu -- the weekend modes' own dropdown (they lived in
          the scale menu until the designer locks made the axes independent).
          Same portal + backdrop mechanics as the scale menu above. */}
      {wkndMenu && portal(
        <div className="fixed inset-0 z-[70]" onMouseDown={() => setWkndMenu(null)}>
          <div className="absolute bg-surface border border-line rounded-lg shadow-menu py-1"
            style={{ left: wkndMenu.x, top: wkndMenu.y, width: 190 }}
            onMouseDown={(e) => e.stopPropagation()}>
            {WKND_MODES.map((m) => (
              <button key={m} type="button" onClick={() => { setWeekend(m); setWkndMenu(null); }}
                className="w-full flex items-center justify-between gap-2 px-3 py-1.5 text-xs text-fg-2 hover:bg-surface-2 text-left">
                <span>{t('calendar.weekend.' + m)}</span>
                {weekendMode === m && <Check size={14} className="text-accent" />}
              </button>
            ))}
          </div>
        </div>, document.body)}

      {/* T277 day popover -- the full event list for a day the cell could not
          fit. Sits OUTSIDE DndContext: these chips are reading copies, not drag
          sources. The backdrop is a real element (not a document listener) so
          the outside-click close cannot race the button that opened it. */}
      {dayPop && portal(
        <div className="fixed inset-0 z-[80]" onMouseDown={closeDayPop}>
          <div className="absolute flex flex-col bg-surface rounded-lg border border-line shadow-menu p-2"
            style={{ left: dayPop.x, top: dayPop.y, width: dayPop.w, maxHeight: dayPop.maxH }}
            onMouseDown={(e) => e.stopPropagation()}>
            {/* The header stays put and the LIST scrolls, so the date and the
                count remain readable while paging through a busy day. */}
            <div className="flex items-baseline justify-between gap-2 px-1 pb-1 mb-1 border-b border-line shrink-0">
              <span className="text-2xs font-semibold text-fg-2">{dayPop.label}</span>
              <span className="text-2xs text-fg-faint shrink-0">{t('calendar.eventCount', { count: (byDay[dayPop.key] || []).length })}</span>
            </div>
            {/* Chip clicks bubble here: the record opens, then the popover
                closes -- leaving it up over the drawer would be a dead layer. */}
            <div className="flex flex-col gap-0.5 overflow-y-auto" onClick={closeDayPop}>
              {(byDay[dayPop.key] || []).map((row, j) => (
                <EventChip key={(rid(row) ?? j)} rowId={rid(row) ?? ('pop' + j)} detached
                  canDrag={false} allowOpen={clickable}
                  onOpen={() => openRecord(row)} onCtxMenu={(e) => onChipCtxMenu(e, row)}
                  st={eventStyle(row)} label={eventLabel(row)} img={labelImage(row)} imgSide={imgSide} box={evbox} />
              ))}
            </div>
          </div>
        </div>, document.body)}

      {/* T273: event context menu (Duplicate / Delete / Open). Backdrop + Escape
          close. z above the T277 day popover (z-[80]) -- a right-click on a
          popover chip opens THIS menu, so it must land on top of it.
          T273d: portalled to body -- react-grid-layout positions every widget
          with transform:translate3d, and position:fixed inside a transformed
          ancestor anchors to THAT BOX, not the viewport: the menu opened offset
          by the widget's page position, and inside the record-layout designer
          modal it landed fully off-screen ("PPM nie dziala w designerze"). Same
          cure the T277 day popover already uses. */}
      {ctxMenu && portal(
        <>
          <div className="fixed inset-0 z-[90]" onClick={closeCtxMenu}
            onContextMenu={(e) => { e.preventDefault(); closeCtxMenu(); }} />
          <div className="fixed z-[95] bg-surface border border-line rounded-lg shadow-menu py-1 min-w-[150px]"
            style={{ left: Math.min(ctxMenu.x, window.innerWidth - 170), top: Math.min(ctxMenu.y, window.innerHeight - 120) }}>
            {clickable && (
              <button type="button" onClick={() => openRecord(takeMenuRow())}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-fg-2 hover:bg-surface-2 text-left">
                <Maximize2 size={14} className="text-fg-faint" /> Open record
              </button>
            )}
            {allowCopy && (
              <button type="button" onClick={() => duplicateEvent(takeMenuRow())}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-fg-2 hover:bg-surface-2 text-left">
                <Copy size={14} className="text-fg-faint" /> Duplicate
              </button>
            )}
            {allowDelete && (
              <button type="button" onClick={() => askDelete(takeMenuRow())}
                className="w-full flex items-center gap-2 px-3 py-1.5 text-xs text-red-600 hover:bg-red-50 text-left">
                <Trash2 size={14} className="text-red-400" /> Delete
              </button>
            )}
          </div>
        </>, document.body)}

      {/* T273e: delete confirmation -- verbatim clone of the table's inline
          confirmDeleteState modal (TableOverlays), single-row count. */}
      {confirmDel && portal(
        <>
          <div data-portal="" style={{position:'fixed',inset:0,zIndex:Z.dialog,background:'var(--backdrop)'}} onMouseDown={closeConfirm}/>
          <div data-portal="" style={{position:'fixed',top:'50%',left:'50%',transform:'translate(-50%,-50%)',zIndex:Z.dialog + 1,background:'white',borderRadius:'calc(12px * var(--radius-factor, 1))',boxShadow:'var(--shadow-modal)',padding:'24px',width:320,maxWidth:'calc(100vw - 24px)',display:'flex',flexDirection:'column',gap:12}}>
            <span className="text-sm" style={{fontWeight:600,color:'var(--fg)'}}>{tt('confirmDelete.title', { count: 1 })}</span>
            <span className="text-sm" style={{color:'var(--fg-muted)'}}>{tt('confirmDelete.undoHint')}</span>
            <div style={{display:'flex',gap:8,justifyContent:'flex-end',marginTop:4}}>
              <button onClick={closeConfirm} style={{padding:'7px 16px',borderRadius:'calc(8px * var(--radius-factor, 1))',background:'var(--canvas)',border:'1px solid var(--line)',cursor:'pointer',color:'var(--fg-2)'}} className="text-sm hover:bg-surface-2 transition-colors">{t('cancel')}</button>
              <button onClick={() => deleteEvent(takeConfirmRow())} style={{padding:'7px 16px',borderRadius:'calc(8px * var(--radius-factor, 1))',background:'#dc2626',border:'none',cursor:'pointer',color:'white',fontWeight:600}} className="text-sm hover:bg-red-700 transition-colors">{t('delete')}</button>
            </div>
          </div>
        </>, document.body)}
    </div>
  );
}
