// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Timeline/index.jsx
// Timeline (Gantt) view renderer for multi-view ('data') widgets (T37).
// Horizontal time axis: each record = a bar from a start date to an end date
// (no end -> 1-day bar; no start -> skipped + counted), optional swimlanes by a
// grouping field (S3: collapsible groups with a "No group" row), color rules,
// zoom (day/week/month/quarter), a Today marker, and bar-click -> open record.
// Plugs into VIEW_RENDERERS keyed by view.type='timeline'; ViewRouter feeds it
// viewToFlat(shared,view) as `config` plus viewNav. Custom render
// (absolute-positioned bars on a date-math axis) -- zero new dependencies; date
// geometry lives in ./timelineMath (unit-tested), data/colors/toolbar reuse the
// Calendar renderer's primitives.
//
// T760 (after T757 did the same for Calendar): the CHROME here - container,
// toolbar, time-scale strip, swimlane headers, unscheduled dropdown, zoom
// switch - rides the theme tokens (--surface, --canvas, --line, --fg*) instead
// of light gray-* literals, so it follows dark, the dark tones (black/navy/dim),
// light "soft" and high contrast. The DATA layer was already dark-aware and is
// untouched: barStyle() takes isDark, and the pastel mix behind it (now in
// tableHelpers.rowPaint, T1474) differs per mode
// and textOnBg() picks the contrasting label colour.
//
// config keys (from view.typeConfig + shared, flattened by viewToFlat):
//   tableId        - Baserow table id (shared)
//   filters        - developer filter (shared) -> server WHERE
//   startFieldId   - field id the bar STARTS on (REQUIRED; date/datetime)
//   endFieldId     - field id the bar ENDS on (optional; missing -> 1-day bar)
//   groupFieldId   - field id for swimlanes (S3; select/link/text/collaborators)
//   labelFieldId   - field id for the bar label (default: primary field)
//   zoom           - 'day' | 'week' | 'month' | 'quarter' (default 'week')
//   rowHeight      - 'S' | 'M' | 'L' (default 'M')
//   colorRules     - { background:{conditions,color}, leftBorder:{...} } reused
//                    from the table color-rules system (_evalRule)
//   allowOpenRecord- bar click opens the record (default true)
//   allowDragEdit  - drag bar = move, drag right edge = resize end (default true;
//                    server-side permissions still gate the PATCH)
//   title,titleMode- optional widget heading
//
// All field references are STRING field_XXXX ids (D3). SLICES: S0 skeleton -
// S1 read-only render - S2 WCP (TimelineDisplayCfg + open-record gate + color
// copy/paste) - S3 swimlanes - S4 drag-edit (move/resize, optimistic + global
// undoStore step, revert + toast on error) - S5 unscheduled panel (toolbar list
// of records without a start date, click -> open record) - S6 task hierarchy
// (T1541: parent/child through a self-link, indented and collapsible).
// Dependencies (FS) landed in T1319 -- DependencyArrows + dependencyGraph. The
// critical path and a baseline are NOT missing features: they are on T1316's
// "not done" list as a decision (the maintainer, 2026-09-08), so do not re-raise them.

import { ACCENT, ROW_HEIGHT, MARGIN } from '../../constants';
import { buildRenderRows, taskKey, isOpen, applyBracketSpans } from './timelineHierarchy';   // T1541: lanes + hierarchy + the shared collation moved here together
import { viewportFillCapPx } from '../useHeightCap';   // T869: ONE full-bleed ceiling for every widget
import useNarrowViewport from '../../hooks/useNarrowViewport';   // T1323
import { useState, useEffect, useLayoutEffect, useMemo, useCallback, useContext, useRef } from 'react';
import { ChevronRight, ChevronDown, CalendarRange, Maximize2, AlertTriangle, Plus } from 'lucide-react';
// T1472 moved the toolbar's chevrons into TimeNav and dropped them from this import,
// but the LANE chevron below is a different control and stayed behind. It renders
// only in the `isCollapsed` branch, so the widget looks fine until somebody collapses
// a lane -- which is why nothing failed at build time and eslint's `no-undef` was the
// only thing that saw it. Same class as T1478's `storeKey`: a symbol removed from the
// imports with a use left behind, invisible to check_named_imports (that gate asks
// whether a NAMED IMPORT resolves, not whether an identifier is defined).
import TimeNav from '../../components/TimeNav';       // T1472
import Segmented from '../../components/Segmented';   // T1472
import TimelineHoverCard from './TimelineHoverCard';   // T1320
import UnscheduledPanel from './UnscheduledPanel';       // T37 S5, own file since T1320
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';   // T1585
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';   // T1585
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1585: swatches from the schema already fetched
import { evalNode } from '../../utils/conditionEval';   // T1585
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // KL-698: a literal [] / {} default loops the reload effect
import DependencyArrows from './DependencyArrows';       // T1319, own file since T1320
import { useTranslation } from 'react-i18next';
import useOpenRecord from '../../hooks/useOpenRecord';
import { getBrFields, getBrTableData, addBrRow, deleteBrRow } from '../../api/baserow';
import { getRecordForms } from '../../api/builder';
import { resolveAddActions } from '../../utils/addActions';   // T1322 (T302 model)
import { deriveFilterPrefill } from '../../utils/filterPrefill';   // T1322: create-form seed from the developer filter (T863)
import { apiPost } from '../../api/client';
import usePrintState from '../../hooks/usePrintState';           // T45 S6
import { undoStore } from '../../state/undoStore';
import { showToast } from '../../utils/toast';
import startPointerDrag from '../../utils/pointerDrag';   // T1577: one drag primitive, not four copies
import { textOnBg } from '../../components/table/columnHelpers';
import { rowPaint, channelBlinkStyle } from '../../components/table/tableHelpers';
import { printableColorRules } from '../../utils/printState';   // T288: colour rules on paper
import { toWhereString } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';
import useRowsMinusDeleted from '../../hooks/useRowsMinusDeleted';
import WidgetActionButtons from '../../components/WidgetActionButtons';
import { useTheme } from '../../context/ThemeContext';
import { readJSON, writeJSON } from '../../utils/storage';
import { monthName, weekdaysShort } from '../../utils/calendarLabels';
import {
  ZOOM_LEVELS, WINDOW_BUCKETS, NAV_STEP, ROW_PX,
  atMidnight, dayDiff, startOfBucket, addBuckets, bucketStarts, windowDays, barGeometry,
  openingAnchor, fitWindow, labelOutside, MIN_HANDLE_PX, MILESTONE_PX,
} from './timelineMath';
import { buildSuccessors, buildPredecessors, buildArrows } from './dependencyGraph';   // T1319; buildArrows T1585
import useTimelineDrag from './useTimelineDrag';   // T1322
import { rowFieldsParam } from '../../utils/rowFieldsParam';        // T1449: ask for the columns we read
import { colorRuleFieldIds } from '../../components/table/tableHelpers';   // T1449: colour rules read columns too
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import { toolbarTitleCls } from '../../utils/textSizes';   // T2304: title size / alignment in the toolbar

const DEFAULT_BAR = '#64748b';        // edablo-lint-allow-literal (default bar colour data) - calm slate; orange is reserved for Today / active UI
const MAX_LANES   = 12;               // lanes a NON-full-bleed timeline shows before the plot scrolls
// Chrome around the plot: toolbar (44) + axis header (30) + the 12px the widget
// box spends below it. ONE constant, because the height REPORT and the
// full-bleed CEILING must agree about it -- a ceiling computed from different
// chrome than the report leaves the widget a lane short of its own plot. [T869]
const CHROME_PX   = 44 + 30 + 12;
const MIN_LANES   = 3;                // floor: an almost-empty timeline still reads as a chart, not a stripe
const HEADER_PX   = 26;               // swimlane group-header row height
const NO_GROUP    = '__none__';       // collapse-state key for the "No group" lane

const asStr = (v) => {
  if (v == null) return '';
  if (Array.isArray(v)) return v.map(asStr).filter(Boolean).join(', ');
  if (typeof v === 'object') return v.value ?? v.title ?? v.name ?? v.label ?? '';
  return String(v);
};
const pad2 = (n) => String(n).padStart(2, '0');
const ymd  = (d) => `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}`;
// Baserow date/datetime value -> local-midnight Date (date part only) or null.
const parseDate = (v) => {
  const s = asStr(v);
  if (!s) return null;
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m) return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  const d = new Date(s);
  return isNaN(d.getTime()) ? new Date(d.getFullYear(), d.getMonth(), d.getDate()) : new Date(d.getFullYear(), d.getMonth(), d.getDate());
};
const monAbbr = (lang, m) => String(monthName(lang, m) || '').slice(0, 3);
const bucketLabel = (zoom, d, lang) => {
  switch (zoom) {
    case 'day':     return `${weekdaysShort(lang)[(d.getDay() + 6) % 7]} ${d.getDate()}`;
    case 'week':    return `${d.getDate()} ${monAbbr(lang, d.getMonth())}`;
    case 'month':   return `${monAbbr(lang, d.getMonth())} ${d.getFullYear()}`;
    case 'quarter': return `Q${Math.floor(d.getMonth() / 3) + 1} ${d.getFullYear()}`;
    default:        return '';
  }
};

export default function TimelineWidget({ config = {}, viewNav, actionWidgetId = null, widgetId = null, onHeightChange = null, scopeRowIds = null, fullBleed = false, parentCtx = null, onRowsCreated = null, onTypeConfigChange = null }) {   // T1585: the canvas passes it; the tabs write through it
  const emitOpenRecord = useOpenRecord();
  const {
    tableId, filters, startFieldId, endFieldId, groupFieldId, labelFieldId,
    colorRules = EMPTY_OBJECT, rowHeight = 'M', allowOpenRecord = true, allowDragEdit = true,
    recordLayoutId = null, recordSectionId = null,   // T1318: the open-record pin (Interactions tab), as Calendar/Kanban/Gallery
    dependsFieldId = null, cascadeMode = 'off',      // T1319: self-link field = predecessors; 'off' | 'push' | 'rigid'
    progressFieldId = null,                           // T1322: 0-100 -> the bar fills from the left
    parentFieldId = null, hierarchyCollapsed = false, parentBarMode = 'row',   // T1541: self-link to the parent task; start folded; 'row' | 'bracket'
    allowAdd, allowAddRow, allowCreateRecord, addFormId, addViaForm,   // T1322: create on an empty lane (T302 model, as Calendar)
    title, titleMode = 'visible', headingSize, align = 'left',
    buttons = [],   // T787: header action buttons, same as every other page widget
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null,   // T1585
    filterPersistence = 'remember', userTabsEnabled = true, allowSavedFilters = false, userDropdownsEnabled = true,     // T1585
  } = config;

  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  const { t, i18n } = useTranslation('common');   // T1323: parity with Calendar -- every chrome string through t()
  const lang = i18n.language;

  const [schemaMap, setSchemaMap] = useState({});
  const [rawRows, setRows] = useState(null);                  // null = loading
  // T798: a record deleted by an action button leaves the timeline immediately
  // instead of waiting for the SSE echo. Read-time filter -- setRows and the
  // refetch keep seeing the untouched list.
  // T1585: the chapter is offered to every view type and honoured by all of them but this
  // one -- a designer set up tabs, switched to the timeline, and the bar vanished while the
  // filter did nothing. Applied where rows are DERIVED, so bars, the dependency graph and
  // the print publisher all close over the same filtered set.
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, saved,
  } = useWidgetUserFilters({ userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: actionWidgetId || widgetId, defaultTabId, filterPersistence, onTypeConfigChange, colorRules, allowSavedFilters });   // T1646
  const _rows = useRowsMinusDeleted(tableId, rawRows);
  // T1081: a field this role cannot see yields null and the leaf is DROPPED, never false --
  // a masked column must not silently hide rows the role is allowed to see.
  const leafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  // T1585: this widget keeps its schema as a MAP by id, while fieldOptionsMap iterates an
  // array -- passing the map would have yielded no options at all, silently, which is the
  // exact shape of failure this ticket is about.
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(Object.values(schemaMap)), [schemaMap]);
  const rows = useMemo(() => (!_rows || !userFilterTree) ? _rows
    : _rows.filter(r => evalNode(userFilterTree, r, schemaMap, { leafOverride }) !== false),
    [_rows, userFilterTree, schemaMap, leafOverride]);
  const [err, setErr] = useState(null);
  const [zoom, setZoom] = useState(ZOOM_LEVELS.includes(config.zoom) ? config.zoom : 'week');
  const [anchor, setAnchor] = useState(() => startOfBucket(ZOOM_LEVELS.includes(config.zoom) ? config.zoom : 'week', new Date()));
  const fetchGenRef = useRef(0);
  const didInitWindow = useRef(false);
  const plotRef = useRef(null);
  // T1322: the gestures live in useTimelineDrag; it reads the widget's context
  // through this ref (filled below, after bars/succ/window exist).
  const dragCtxRef = useRef({});
  const { moves, setMoves, dragPrev, pendingRef, dragRef, suppressClickRef, beginDrag } = useTimelineDrag(dragCtxRef);
  const onHCRef = useRef(onHeightChange);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);

  // T869: how tall a FULL-BLEED timeline may grow before the plot scrolls --
  // measured from the widget's own top edge down to the bottom of the viewport,
  // the same helper every other Auto widget uses (`useHeightCap`). Measuring
  // the TOP edge (not the height) keeps it out of a feedback loop: growing the
  // widget moves its bottom, never its top. `useLayoutEffect` so the first
  // paint is already capped; `null` until measured means NO cap.
  const rootRef = useRef(null);
  const [fillCapPx, setFillCapPx] = useState(null);
  useLayoutEffect(() => {
    const measure = () => setFillCapPx(viewportFillCapPx(rootRef.current));
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, []);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const whereStr = useMemo(() => toWhereString(filters), [JSON.stringify(filters || {})]);

  const _scoped     = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowIdsParam = _scoped ? scopeRowIds.filter((v) => v != null).join(',') : '';

  // T45 S6: print AS a timeline -- bars on a date axis, grouped into the same
  // swimlanes, rather than a table of start/end columns.
  usePrintState(actionWidgetId || widgetId, () => {
    if (!tableId || !startFieldId) return null;
    return {
      kind: 'view', viewType: 'timeline', tableId,
      filters: whereStr || '',
      scopeRowIds: _scoped ? scopeRowIds : null,
      fieldIds: [startFieldId, endFieldId, labelFieldId, groupFieldId, dependsFieldId, progressFieldId,
                 colorRules?.backgroundField, colorRules?.leftBorderField].filter(Boolean),
      // T1321: the FRAME the screen shows, not the data's whole span -- window,
      // axis ticks, the Today line, swimlane order + collapsed state and the
      // dependency edges are the screen's own numbers; the server only lays the
      // rows it fetches (permission-checked) into that frame.
      timeline: {
        startFieldId, endFieldId, labelFieldId, groupFieldId, dependsFieldId, progressFieldId, rowHeight,
        window: { start: ymd(winStart), days: winDays, zoom },
        axis: bucketCells.map((c) => ({ label: c.label, widthPct: c.widthPct })),
        todayPct: showToday ? todayF * 100 : null,
        groups: renderRows.filter((r) => r.kind === 'header').map((r) => ({ key: r.gkey, label: r.label, collapsed: r.isCollapsed })),
        edges: [...preds].flatMap(([sid, pids]) => pids.map((pid) => [pid, sid])),
      },
      colorRules: printableColorRules(colorRules),   // T288: bars keep their colour on paper
      title: titleMode !== 'off' ? (title || '') : '',
    };
  });

  // T1449: the columns this widget actually reads. Everything below is a config
  // VALUE (a field id or a colour-rule field), so the memo's dependencies are
  // primitives and the string identity is stable across renders -- which is the
  // difference between narrowing a fetch and re-firing it forever (KL-698).
  // The list is the same one the print state publishes twenty lines up: if the
  // paper needs a column, so does the screen, and one list means they cannot
  // drift into disagreeing about what this widget reads.
  const wantFieldIds = useMemo(
    () => [startFieldId, endFieldId, labelFieldId, groupFieldId, dependsFieldId, progressFieldId, parentFieldId,
           ...colorRuleFieldIds(colorRules), colorRules?.backgroundField, colorRules?.leftBorderField,
           ...userFilterFieldIds].filter(Boolean),   // T1585/KL-684: ask for what the filter reads
    [startFieldId, endFieldId, labelFieldId, groupFieldId, dependsFieldId, progressFieldId, parentFieldId, colorRules, userFilterFieldIds]);

  const reload = useCallback(() => {
    if (!tableId) { setRows(null); return; }
    const gen = ++fetchGenRef.current;
    setErr(null);
    // T1449: schema FIRST, rows after it. The two used to go in parallel, which
    // is why the row request could not name its columns -- and an unnamed row
    // request is every column of every row. Measured on this class in T1378:
    // 141 MB in 28.4 s (aborted at the 15 s timeout) against 2.6 MB in 0.59 s
    // for the same table narrowed. One extra small request buys that.
    getBrFields(tableId, pageId, actionWidgetId || widgetId).then((fieldsRes) => {
      if (gen !== fetchGenRef.current) return null;
      const sm = {};
      (fieldsRes?.fields ?? []).forEach((f) => { sm[f.id] = f; });
      setSchemaMap(sm);
      const cols = rowFieldsParam(fieldsRes?.fields ?? [], wantFieldIds);
      return _scopeEmpty
        ? Promise.resolve({ list: [] })
        : getBrTableData(tableId, 0, cols, whereStr, pageId, actionWidgetId || widgetId, rowIdsParam);
    }).then((dataRes) => {
      if (!dataRes || gen !== fetchGenRef.current) return;
      setRows(dataRes?.list ?? []);
      // Fresh rows are authoritative: drop optimistic overrides except the ones
      // whose PATCH is still in flight (their echo has not landed yet).
      setMoves((m) => {
        const n = {};
        for (const k of Object.keys(m)) if (pendingRef.current.has(k)) n[k] = m[k];
        return n;
      });
    }).catch(() => {
      if (gen !== fetchGenRef.current) return;
      setErr(t('timeline.loadFailed'));
      setRows([]);
    });
  // wantFieldIds by VALUE, never by identity: it is rebuilt whenever the config
  // changes and an identity dependency would re-fetch on every render.
  }, [tableId, whereStr, pageId, actionWidgetId, widgetId, rowIdsParam, _scopeEmpty, pendingRef, setMoves, t, JSON.stringify(wantFieldIds)]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { reload(); }, [reload]);

  // SSE echo -> refetch. Keyed on the event only: `reload` changes identity
  // with its inputs and already runs above; reading it through a ref keeps this
  // effect from double-fetching on every filter change.
  const reloadRef = useRef(reload);
  useEffect(() => { reloadRef.current = reload; }, [reload]);
  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) reloadRef.current();
  }, [lastEvent, tableId]);

  const titleOf = useCallback((fid) => (fid != null ? schemaMap[fid]?.title ?? null : null), [schemaMap]);
  const primaryTitle = useMemo(() => Object.values(schemaMap).find((f) => f?.primary)?.title ?? null, [schemaMap]);

  const startTitle = titleOf(startFieldId);
  const endTitle   = endFieldId != null ? titleOf(endFieldId) : null;
  const groupTitle = groupFieldId != null ? titleOf(groupFieldId) : null;
  const labelTitle = (labelFieldId != null ? titleOf(labelFieldId) : null) || primaryTitle;
  const dependsTitle = dependsFieldId != null ? titleOf(dependsFieldId) : null;   // T1319
  const progressTitle = progressFieldId != null ? titleOf(progressFieldId) : null;   // T1322
  const parentTitle = parentFieldId != null ? titleOf(parentFieldId) : null;   // T1541

  // Parse rows into {row,start,end}; rows with no start are collected for the
  // toolbar "unscheduled" panel (S5). Sorted by start.
  const { bars, noStartRows } = useMemo(() => {
    const out = [];
    const noStart = [];
    if (rows && startTitle) {
      for (const r of rows) {
        const mv = moves[String(r.Id ?? r.id)];
        if (mv) { out.push({ row: r, start: mv.start, end: mv.end }); continue; }
        const sd = parseDate(r[startTitle]);
        if (!sd) { noStart.push(r); continue; }
        const ed = endTitle ? parseDate(r[endTitle]) : null;
        // T1320: an end before the start is DATA, not a layout problem -- the bar is
        // drawn as one day (barGeometry) but says so, instead of looking healthy.
        out.push({ row: r, start: sd, end: ed, bad: !!(ed && ed.getTime() < sd.getTime()) });
      }
      out.sort((a, b) => a.start.getTime() - b.start.getTime());
    }
    return { bars: out, noStartRows: noStart };
  }, [rows, startTitle, endTitle, moves]);
  const noStartCount = noStartRows.length;
  // T1319: the dependency graph, both directions -- successors drive the cascade
  // and the drag preview, predecessors are the arrows drawn INTO each bar.
  const succ  = useMemo(() => buildSuccessors(rows, dependsTitle), [rows, dependsTitle]);
  const preds = useMemo(() => buildPredecessors(rows, dependsTitle), [rows, dependsTitle]);
  const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

  // --- Window geometry ---
  // T1338: declared ABOVE the window-init effect below, whose deps read `count`
  // -- a deps array is evaluated on every render, so a `const` declared after
  // it is in its temporal dead zone and the first render threw (a63362ca put
  // the read there; T1323 had put the declaration here). Same class as the
  // FieldWidget displayVal TDZ.
  // T1323: on a phone the same 8-week window put 45 px on a week; half the
  // buckets keeps the axis legible without a second layout. Zoom/nav unchanged.
  const narrow = useNarrowViewport();
  const count    = narrow ? Math.max(2, Math.ceil((WINDOW_BUCKETS[zoom] ?? 8) / 2)) : (WINDOW_BUCKETS[zoom] ?? 8);
  // One-shot: once data is in, pick the opening window. T1318: today's window
  // when anything intersects it, else the bar nearest to today -- the old
  // "earliest record" rule let one old support contract open the view four
  // months before the project with a single bar and no Today marker. Rule +
  // tests live in timelineMath.openingAnchor.
  useEffect(() => {
    if (didInitWindow.current || !rows) return;
    didInitWindow.current = true;
    setAnchor(openingAnchor(bars, zoom, new Date(), count));   // T711: the window the plot really shows (narrow = half)
  }, [rows, bars, zoom, count]);

  const winStart = useMemo(() => startOfBucket(zoom, anchor), [zoom, anchor]);
  // T1318: the edge-scroll loop shifts the window from inside a rAF tick, where
  // React state is stale -- it reads and writes the anchor through this ref.
  const anchorRef = useRef(anchor);
  useEffect(() => { anchorRef.current = anchor; }, [anchor]);
  const zoomRef = useRef(zoom);
  useEffect(() => { zoomRef.current = zoom; }, [zoom]);
  const winDays  = useMemo(() => windowDays(zoom, winStart, count), [zoom, winStart, count]);
  // Filled AFTER every value it names exists -- `winDays` is declared on the
  // line above; an assignment placed before it crashed the built bundle with
  // "Cannot access 'Ue' before initialization" (TDZ), which esbuild/eslint cannot see.
  dragCtxRef.current = { tableId, pageId, widgetId: actionWidgetId || widgetId, startTitle, endTitle, dependsTitle, cascadeMode, succ, bars, winDays, count, plotRef, anchorRef, zoomRef, setAnchor, allowDragEdit, t };

  const bucketCells = useMemo(() => {
    const starts = bucketStarts(zoom, winStart, count);
    return starts.map((b, i) => {
      const next = i + 1 < starts.length ? starts[i + 1] : addBuckets(zoom, winStart, count);
      return { key: b.getTime(), widthPct: (dayDiff(b, next) / winDays) * 100, label: bucketLabel(zoom, b, lang) };
    });
  }, [zoom, winStart, count, winDays, lang]);

  const gridLefts = useMemo(() => {
    const out = []; let acc = 0;
    bucketCells.forEach((c, i) => { if (i > 0) out.push(acc); acc += c.widthPct; });
    return out;
  }, [bucketCells]);

  // Bars that intersect the current window, with their geometry. An active drag
  // preview shifts its bar live (whole-day snapping) without touching the data.
  // T1541: spans BEFORE geometry -- `laid` turns start/end into pixels (why: timelineHierarchy.js).
  const spanned = useMemo(() => ((parentTitle && parentBarMode === 'bracket') ? applyBracketSpans(bars, parentTitle) : bars), [bars, parentTitle, parentBarMode]);
  const laid = useMemo(
    () => spanned.map((b) => {
      let { start, end } = b;
      const _bid = String(b.row.Id ?? b.row.id);
      if (dragPrev && dragPrev.dayDelta !== 0 && _bid !== dragPrev.rowId && dragPrev.chain && dragPrev.chain.includes(_bid)
          && (dragPrev.cascade === 'rigid' ? true : dragPrev.dayDelta > 0)) {
        // T1319: a dependent previews the cascade -- same shift, length kept
        start = new Date(start.getFullYear(), start.getMonth(), start.getDate() + dragPrev.dayDelta);
        if (end) end = new Date(end.getFullYear(), end.getMonth(), end.getDate() + dragPrev.dayDelta);
      } else if (dragPrev && dragPrev.dayDelta !== 0 && _bid === dragPrev.rowId) {
        if (dragPrev.mode === 'move') {
          start = new Date(start.getFullYear(), start.getMonth(), start.getDate() + dragPrev.dayDelta);
          if (end) end = new Date(end.getFullYear(), end.getMonth(), end.getDate() + dragPrev.dayDelta);
        } else if (dragPrev.mode === 'resize-start') {
          let ns = new Date(start.getFullYear(), start.getMonth(), start.getDate() + dragPrev.dayDelta);
          const cap = end || start;
          if (ns.getTime() > cap.getTime()) ns = cap;
          start = ns;
        } else {
          const base = end || start;
          let ne = new Date(base.getFullYear(), base.getMonth(), base.getDate() + dragPrev.dayDelta);
          if (ne.getTime() < start.getTime()) ne = start;
          end = ne;
        }
      }
      return { ...b, start, end, g: barGeometry(start, end, winStart, winDays) };
    }).filter((b) => b.g.visible),
    [spanned, winStart, winDays, dragPrev],
  );

  const today = atMidnight(new Date());
  const todayF = dayDiff(winStart, today) / winDays;
  const showToday = todayF >= 0 && todayF <= 1;

  const rowPx = ROW_PX[rowHeight] ?? ROW_PX.M;

  // T1319: arrows need pixels (bars are laid out in % of the plot), so the plot's
  // width is observed; hovering a bar lights its whole chain, both directions.
  const [plotW, setPlotW] = useState(0);
  const [hoverId, setHoverId] = useState(null);
  const [hoverCard, setHoverCard] = useState(null);   // T1320: {id, el} -- the bar under the pointer / keyboard focus
  const hasPlot = laid.length > 0;
  useLayoutEffect(() => {
    const el = plotRef.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const measure = () => setPlotW(el.getBoundingClientRect().width);
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [hasPlot]);

  // --- Swimlanes (S3): per-user collapse state, persisted per widget+view ---
  const collapseKey = 'edablo_timeline_collapsed_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const [collapsed, setCollapsed] = useState(() => new Set(readJSON(collapseKey, [])));
  useEffect(() => { setCollapsed(new Set(readJSON(collapseKey, []))); }, [collapseKey]);
  const toggleGroup = useCallback((key) => {
    setCollapsed((prev) => {
      const n = new Set(prev);
      if (n.has(key)) n.delete(key); else n.add(key);
      writeJSON(collapseKey, [...n]);
      return n;
    });
  }, [collapseKey]);
  const _open = (b) => isOpen(collapsed, b.row.Id ?? b.row.id, hierarchyCollapsed);   // T1541

  // Flat render list: bar lanes, or (when grouping) group headers + their lanes.
  // Each entry carries its own pixel offset so the plot is one absolute canvas
  // (gridlines + Today marker span the full height for free).
  // T1541: lanes + hierarchy + geometry live in timelineHierarchy.js. They came
  // out together because they are ONE ordering problem -- a subtask belongs to
  // its own swimlane first and to its parent second, and splitting them left the
  // rule in neither place.
  const { renderRows, plotPx } = useMemo(() => buildRenderRows({
    laid, collapsed, rowPx, headerPx: HEADER_PX,
    group: groupTitle ? { keyOf: (row) => asStr(row[groupTitle]), field: groupFieldId != null ? schemaMap[groupFieldId] : null,
                          noGroupKey: NO_GROUP, noGroupLabel: t('timeline.noGroup') } : null,
    hierarchy: parentTitle ? { parentTitle, bracket: parentBarMode === 'bracket', defaultCollapsed: hierarchyCollapsed } : null,
  }), [laid, groupTitle, groupFieldId, schemaMap, collapsed, rowPx, t, parentTitle, parentBarMode, hierarchyCollapsed]);

  // T1585: layout of the dependency arrows -- see dependencyGraph.buildArrows.
  const arrows = useMemo(
    () => buildArrows({ dependsTitle, plotW, preds, succ, renderRows, rowPx, hoverId }),
    [dependsTitle, plotW, preds, succ, renderRows, rowPx, hoverId]);
  const markerKey = String(actionWidgetId || widgetId || 'w').replace(/[^A-Za-z0-9_-]/g, '');

  // Report widget height: toolbar + axis header + (clamped) plot.
  // T869: the full-bleed ceiling is MEASURED, not a lane count. `MAX_LANES *
  // rowPx` knows nothing about the window: at row height M it stopped a
  // full-bleed timeline at 518px and left the rest of the viewport blank,
  // while at L (662px) it could make a layout that must not scroll taller than
  // the page. What a full-bleed widget may grow to is the distance from its
  // top edge to the bottom of the viewport -- a measurement. NON-full-bleed
  // keeps the lane count on purpose: the timeline has no Auto row height and
  // promises nothing about showing everything, so 12 lanes plus the plot's own
  // inner scroll is its fixed height inside a page section.
  // The floor is applied AFTER the cap, so no combination of inputs can put it
  // above the ceiling -- the T867 trap, ruled out by construction here.
  useEffect(() => {
    const cb = onHCRef.current; if (!cb) return;
    const capPx   = fullBleed
      ? (fillCapPx == null ? Infinity : Math.max(0, fillCapPx - CHROME_PX))
      : MAX_LANES * rowPx;
    const lanesPx = Math.max(MIN_LANES * rowPx, Math.min(plotPx, capPx));
    const totalPx = CHROME_PX + lanesPx;
    cb(Math.max(16, Math.ceil((totalPx + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))));
  }, [rowPx, plotPx, fullBleed, fillCapPx]);

  const rangeLabel = useMemo(() => {
    const end = addBuckets(zoom, winStart, count);
    const last = new Date(end.getFullYear(), end.getMonth(), end.getDate() - 1);
    return `${monAbbr(lang, winStart.getMonth())} ${winStart.getFullYear()} \u2013 ${monAbbr(lang, last.getMonth())} ${last.getFullYear()}`;
  }, [zoom, winStart, count, lang]);

  const step   = NAV_STEP[zoom] ?? 1;
  const goPrev = () => setAnchor((a) => addBuckets(zoom, a, -step));
  const goNext = () => setAnchor((a) => addBuckets(zoom, a, step));
  const goToday = () => setAnchor(startOfBucket(zoom, new Date()));
  // T1318 Fit: finest zoom that still holds every bar, window at the data's start.
  const goFit = () => { const f = fitWindow(bars); if (!f) return; setZoom(f.zoom); setAnchor(f.anchor); };

  const barStyle = useCallback((row) => {
    // T276: resolveChannelColor = rules first, then colorRules.<channel>Field
    // (single-select fallback); fromField hues are the final chip color, rule
    // hues keep the pastel mix.
    const { bg: _bg, border: _bd, bgColor: _bgColor } = rowPaint(colorRules, row, schemaMap, isDark);
    const bg = _bgColor || DEFAULT_BAR;
    return { background: bg, color: textOnBg(bg), borderLeft: _bd ? `3px solid ${_bd.hue}` : undefined,
      ...(channelBlinkStyle(_bg, bg, _bd) ?? {}) };
  }, [colorRules, schemaMap, isDark]);

  const barLabel = useCallback((row) => {
    const s = labelTitle ? asStr(row[labelTitle]) : '';
    return s || '(untitled)';
  }, [labelTitle]);

  const barTitle = useCallback((b) => {
    const range = b.end ? `${ymd(b.start)} \u2192 ${ymd(b.end)}` : ymd(b.start);
    return `${barLabel(b.row)}  \u00b7  ${range}${b.bad ? '  \u00b7  ' + t('timeline.endBeforeStartShort') : ''}`;
  }, [barLabel, t]);

  // T1464: same shape as the six widgets gated first, so ONE contract covers
  // them all and test_open_record_layout.cjs recognises it without being
  // taught a second spelling.
  const canOpen = allowOpenRecord !== false && !!recordLayoutId;
  const openRecord = useCallback((row) => {
    if (!canOpen) return;
    const rowId = row?.Id ?? row?.id;
    if (rowId == null) return;
    // T1318: without layoutId the host resolves `unset` and a live user gets
    // "This record view is unavailable" (T927) -- the one line that made every
    // fresh timeline's bar click a dead end. Same call as Calendar:540.
    emitOpenRecord({ tableId, rowId, pageId, widgetId: actionWidgetId || widgetId, layoutId: recordLayoutId ?? undefined, sectionId: recordSectionId ?? undefined });
  }, [allowOpenRecord, tableId, pageId, actionWidgetId, widgetId, recordLayoutId, recordSectionId, emitOpenRecord]);

  // --- T1322: create a record from the plot (drag on an empty stretch of a
  // lane = the range, "+" in the toolbar = one day from today). Same two
  // actions as the Calendar day cell (T302): Add row (blank, instant) and
  // Create record (the form, row created on save), each with its own toggle
  // and role perms in the Interactions tab. Nothing is written without a
  // gesture, and a stale form pin toasts instead of falling through (T286).
  const addActions = resolveAddActions({ allowAdd, allowAddRow, allowCreateRecord, addFormId, addViaForm });
  const canCreate = !!tableId && !!startTitle && (addActions.addRow || addActions.createRecord);
  const recordCreateUndo = useCallback((ids, label) => {
    if (!tableId || !ids?.length) return;
    undoStore.recordAction({
      label,
      undo: () => Promise.all(ids.map((id) => deleteBrRow(tableId, id, pageId, actionWidgetId || widgetId))),
      redo: () => Promise.all(ids.map((id) => apiPost('/api/trash/restore', { table_id: tableId, row_id: id }))),
    });
  }, [tableId, pageId, actionWidgetId, widgetId]);
  const formsRef = useRef(null);
  const fetchForms = useCallback(() => {
    if (!tableId) return Promise.resolve([]);
    if (!formsRef.current) {
      formsRef.current = getRecordForms(tableId)
        .then((r) => (Array.isArray(r?.forms) ? r.forms : []))
        .catch(() => { formsRef.current = null; return null; });
    }
    return formsRef.current;
  }, [tableId]);
  useEffect(() => {
    formsRef.current = null;
    if (tableId && addActions.createRecord) fetchForms();
    const invalidate = () => { formsRef.current = null; };
    window.addEventListener('edablo:record-forms-changed', invalidate);
    return () => window.removeEventListener('edablo:record-forms-changed', invalidate);
  }, [tableId, addActions.createRecord, fetchForms]);
  // seed: the swimlane's own value when the group field holds plain text/select
  const groupSeedable = groupTitle && ['SingleSelect', 'SingleLineText', 'LongText'].includes(schemaMap[groupFieldId]?.uidt);
  const createRange = useCallback(async (d1, d2, groupValue) => {
    if (!canCreate) return;
    const forced = { [startTitle]: ymd(d1) };
    if (endTitle && d2 && d2.getTime() > d1.getTime()) forced[endTitle] = ymd(d2);
    if (groupSeedable && groupValue) forced[groupTitle] = groupValue;
    if (addActions.createRecord) {
      let filterSeed = null;
      try {
        const prefill = await deriveFilterPrefill([filters], schemaMap, { tableId });
        if (Object.keys(prefill).length) filterSeed = prefill;
      } catch { filterSeed = null; }
      const onCreated = (row) => {
        const nid = row?.rowId ?? row?.Id ?? row?.id;
        if (nid == null) return;
        if (row?.created !== false) recordCreateUndo([nid], 'Add timeline record');
        onRowsCreated?.([nid]);
      };
      const detail = { tableId, parentCtx, initialValues: filterSeed, forcedValues: forced, onCreated, pageId, widgetId: actionWidgetId || widgetId };   // T1639
      if (addActions.formId) {
        const forms = await fetchForms();
        const picked = forms === null ? null : forms.find((f) => String(f.formId) === String(addActions.formId)) || null;
        if (!picked) { showToast(t('timeline.formLoadFailed')); return; }
        detail.formId = picked.formId;
      }
      window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail }));
      return;
    }
    try {
      const newRow = await addBrRow(tableId, forced, null, pageId, actionWidgetId || widgetId);
      if (newRow?.Id) {
        recordCreateUndo([newRow.Id], 'Add timeline record');
        onRowsCreated?.([newRow.Id]);
        showToast(t('timeline.rowAdded'), 'info');
        if (allowOpenRecord) openRecord(newRow);
      }
    } catch { showToast(t('timeline.rowAddFailed')); }
  }, [canCreate, startTitle, endTitle, groupSeedable, groupTitle, addActions, filters, schemaMap, tableId, parentCtx, fetchForms, recordCreateUndo, onRowsCreated, pageId, actionWidgetId, widgetId, allowOpenRecord, openRecord, t]);
  // the ghost while dragging on an empty lane: {top, x1Pct, x2Pct}
  const [createPrev, setCreatePrev] = useState(null);
  const beginCreate = useCallback((e, top, groupValue) => {
    if (!canCreate || e.button !== 0 || e.target !== e.currentTarget) return;   // a bar handles its own mousedown
    if (e.pointerType === 'touch') return;   // T711: a TAP on an empty lane must not create a row
    const rect = plotRef.current?.getBoundingClientRect();
    if (!rect || !rect.width) return;
    e.preventDefault();
    const dayAt = (clientX) => Math.max(0, Math.min(winDays - 1, Math.floor(((clientX - rect.left) / rect.width) * winDays)));
    const d0 = dayAt(e.clientX);
    let d1 = d0;
    const paint = () => setCreatePrev({ top, x1Pct: (Math.min(d0, d1) / winDays) * 100, x2Pct: ((Math.max(d0, d1) + 1) / winDays) * 100 });
    paint();
    const onMove = (ev) => { const d = dayAt(ev.clientX); if (d !== d1) { d1 = d; paint(); } };
    // T1577: no branch on the event type here -- a cancelled gesture creates the
    // range just like a released one, exactly as before (test_pointer_drag_reuse).
    startPointerDrag(e, {
      onMove,
      onEnd: () => {
        setCreatePrev(null);
        const a = Math.min(d0, d1), b = Math.max(d0, d1);
        const from = addDays(winStart, a), to = addDays(winStart, b);
        createRange(from, b > a ? to : null, groupValue);
      },
    });
  }, [canCreate, winDays, winStart, createRange]);
  const addToday = () => { const t = atMidnight(new Date()); createRange(t, null, null); };


  // --- Empty states ---
  if (!tableId) {
    return (
      <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">
        {t('timeline.pickSource')}
      </div>
    );
  }
  if (startFieldId == null) {
    return (
      <div className="h-full flex flex-col items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint gap-2">
        <CalendarRange size={20} className="text-fg-faint" />
        {t('timeline.pickStart')}
      </div>
    );
  }

  return (
    <div ref={rootRef} className="h-full flex flex-col bg-surface rounded-xl overflow-hidden">
      {/* Toolbar */}
      {/* T1585: above its own toolbar, where every other renderer puts it. */}
      <WidgetUserFilterBar
        visibleUserTabs={visibleUserTabs} visibleUserDropdowns={visibleUserDropdowns}
        userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled}
        allTab={allTab} onReorderTabs={onReorderTabs} onReorderDropdowns={onReorderDropdowns}
        activeTabId={activeTabId} setActiveTabId={setActiveTabId}
        dropdownValues={dropdownValues} setDropdownValues={setDropdownValues}
        defaultDropValues={defaultDropValues} fieldOptions={userFilterFieldOptions}
        tableId={tableId} pageId={pageId} wid={actionWidgetId || widgetId} saved={saved} />
      {title && titleMode !== 'off' && align !== 'left' && <div className={'px-3 pt-2 font-semibold text-fg truncate flex-shrink-0 ' /* T2304: centred / right = own row (see Calendar) */ + toolbarTitleCls(headingSize, align, 'text-sm')}>{title}</div>}
      <div data-toolbar className="flex flex-wrap items-center gap-1.5 px-3 py-2 border-b border-line flex-shrink-0">
        {title && titleMode !== 'off' && align === 'left' && <span className={'font-semibold text-fg mr-2 truncate ' + toolbarTitleCls(headingSize, align, 'text-sm')}>{title}</span>}
        <TimeNav onPrev={goPrev} prevTitle={t('timeline.prev')}
          onToday={goToday} todayLabel={t('timeline.today')}
          onNext={goNext} nextTitle={t('timeline.next')} />
        <button onClick={goFit} disabled={!bars.length} title={t('timeline.fit')} className="p-1 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-2 disabled:opacity-40"><Maximize2 size={14} /></button>
        {canCreate && (
          <button onClick={addToday} title={addActions.createRecord ? t('timeline.addRecord') : t('timeline.addRow')} className="p-1 rounded-lg text-fg-faint hover:bg-surface-2 hover:text-fg-2"><Plus size={14} /></button>
        )}
        <span className="text-sm font-semibold text-fg ml-1 whitespace-nowrap">{rangeLabel}</span>

        <div className="ml-auto flex items-center gap-1.5">
          <UnscheduledPanel rows={noStartRows} label={barLabel} onOpen={openRecord} canOpen={canOpen} t={t} />
          {err && <span className="text-xs text-danger">{err}</span>}
          {/* Zoom switcher */}
          <Segmented size="sm" ariaLabel={t('timeline.zoomLabel')} value={zoom} onChange={setZoom}
            options={ZOOM_LEVELS.map((z) => ({ value: z, label: t('timeline.zoom.' + z) }))} />
          {/* T787: buttons LEFT of the view picker -- the picker owns the far
              right edge on every toolbar (T779). This toolbar always renders,
              so there is no hasToolbar gate to widen here. */}
          <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
          {viewNav && viewNav.canSwitch && (
            <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
          )}
        </div>
      </div>

      {/* Axis header */}
      <div className="flex border-b border-line flex-shrink-0 bg-canvas">
        {bucketCells.map((c) => (
          <div key={c.key} style={{ width: `${c.widthPct}%` }}
            className="px-1 py-1 text-2xs text-fg-faint text-center border-r border-line last:border-r-0 truncate">
            {c.label}
          </div>
        ))}
      </div>

      {/* Plot (vertical scroll). T1346: no touch-action:none here. beginDrag /
          beginCreate return for pointerType 'touch', so a finger never drags a
          bar -- but with `md:touch-none` an iPad (768 px, above md) could not
          scroll the plot either: the finger did nothing at all. A mouse drag
          does not need it (Pointer Events + window listeners). */}
      <div className="flex-1 overflow-y-auto overflow-x-hidden">
        {rows === null ? (
          <ViewState>{t('timeline.loading')}</ViewState>
        ) : laid.length === 0 ? (
          <ViewState>{bars.length === 0
            ? (noStartCount > 0 ? t('timeline.noStartRecords') : t('timeline.noRecords'))
            : t('timeline.noneInRange')}</ViewState>
        ) : (
          <div ref={plotRef} className="relative" style={{ height: plotPx }}>   {/* T711/T1346: the plot scrolls under a finger on every viewport */}
            {/* Gridlines */}
            {gridLefts.map((left, i) => (
              <div key={i} className="absolute top-0 bottom-0 border-l border-line" style={{ left: `${left}%` }} />
            ))}
            {/* T1319: dependency arrows -- predecessor end -> successor start. Above
                the bars (z-6), below the Today line (z-10); the hovered chain is accent. */}
            <DependencyArrows arrows={arrows} markerKey={markerKey} />
            {/* Today marker */}
            {showToday && (
              <div className="absolute top-0 bottom-0 z-10 pointer-events-none" style={{ left: `${todayF * 100}%` }}>
                <div className="w-px h-full" style={{ background: ACCENT }} />
                <div className="absolute -top-0 -translate-x-1/2 w-1.5 h-1.5 rounded-full" style={{ background: ACCENT, left: 0 }} />
              </div>
            )}
            {/* Group headers + bar lanes */}
            {renderRows.map((r, i) => {
              if (r.kind === 'header') {
                return (
                  <div key={'h:' + r.gkey} className="absolute left-0 right-0 flex items-center gap-1 px-1.5 bg-surface-2 border-b border-line z-[5]"
                    style={{ top: r.top, height: HEADER_PX }}>
                    <button type="button" onClick={() => toggleGroup(r.gkey)}
                      title={r.isCollapsed ? t('timeline.expand') : t('timeline.collapse')}
                      className="p-0.5 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface-2">
                      {r.isCollapsed ? <ChevronRight size={12} /> : <ChevronDown size={12} />}
                    </button>
                    <span className="text-2xs font-medium text-fg-2 truncate">{r.label}</span>
                    <span className="text-2xs text-fg-faint">{r.count}</span>
                  </div>
                );
              }
              const b = r.b;
              // T866: `st` is spread WHOLE below. barStyle() carries T773's
              // blink (inline `animation` + the --edablo-blink-* custom properties
              // its keyframes read) next to the colours, and naming keys dropped
              // it -- a bar with Blinking ON sat still. Placement is applied
              // AFTER the spread, so the bar's geometry always wins.
              const st = barStyle(b.row);
              const clickable = allowOpenRecord;
              const _id = String(b.row.Id ?? b.row.id);
              const inChain = !!(dragPrev && dragPrev.chain && dragPrev.chain.includes(_id) && _id !== dragPrev.rowId);   // T1319: previewing the cascade
              // T1320: a record with an End field but no End value is a MILESTONE --
              // a diamond on its day, label beside it, never a resize handle (which
              // would silently turn it into a range). Labels that cannot be read
              // inside the bar go to its right; the handle exists only on bars wide
              // enough to hold one (MIN_HANDLE_PX).
              const label = barLabel(b.row);
              const isMs = !!endTitle && !b.end && !b.bad;
              const widthPx = plotW ? (b.g.widthPct / 100) * plotW : 0;
              const outside = isMs || labelOutside(widthPx, label);
              const hasHandle = allowDragEdit && !!endTitle && !b.g.clampRight && !isMs && widthPx >= MIN_HANDLE_PX;
              const enter = (e) => { setHoverId(_id); if (!dragRef.current) setHoverCard({ id: _id, el: e.currentTarget }); };
              const leave = () => { setHoverId(null); setHoverCard((h) => (h && h.id === _id ? null : h)); };
              const progress = progressTitle ? Math.max(0, Math.min(100, Number(asStr(b.row[progressTitle])) || 0)) : null;
              return (
                <div key={(b.row.Id ?? b.row.id ?? i)} className="absolute left-0 right-0" style={{ top: r.top, height: rowPx, cursor: canCreate ? 'crosshair' : undefined }}
                  onPointerDown={canCreate ? (e) => beginCreate(e, r.top, groupTitle ? asStr(b.row[groupTitle]) : null) : undefined}>
                  <button
                    type="button"
                    onClick={() => {
                      if (suppressClickRef.current) { suppressClickRef.current = false; return; }
                      openRecord(b.row);
                    }}
                    onPointerDown={allowDragEdit ? (e) => { setHoverCard(null); beginDrag(e, b, 'move'); } : undefined}
                    onMouseEnter={enter}
                    onMouseLeave={leave}
                    onFocus={enter}
                    onBlur={leave}
                    disabled={!clickable && !allowDragEdit}
                    aria-label={barTitle(b)}
                    style={{
                      ...(isMs ? { color: st.color } : st),
                      position: 'absolute',
                      left: `${b.g.leftPct}%`,
                      width: `${b.g.widthPct}%`,
                      minWidth: isMs ? '16px' : '3px',
                      top: 4, bottom: 4,
                      cursor: allowDragEdit ? 'grab' : (clickable ? 'pointer' : 'default'),
                    }}
                    className={'flex items-center text-2xs leading-none rounded-lg transition-opacity '
                      + (isMs ? 'justify-center bg-transparent ' : 'px-1.5 shadow-sm overflow-hidden hover:opacity-90 ')
                      + (b.g.clampLeft ? 'rounded-l-none ' : '') + (b.g.clampRight ? 'rounded-r-none ' : '') + (inChain ? 'ring-2 ring-accent/60 ' : '')}>
                    {isMs ? (
                      <span aria-hidden="true" className="block shrink-0 shadow-sm" style={{ width: MILESTONE_PX, height: MILESTONE_PX, background: st.background, transform: 'rotate(45deg)', borderRadius: 'calc(2px * var(--radius-factor, 1))' /* T1496 edablo-lint-allow-radius: micro-element, verdict -- the scale has no step below a control */ }} />
                    ) : (
                      <>
                        {/* T1541: depth reads INSIDE the bar. A Gantt bar is placed by
                            its dates, so indenting the bar itself would move it off the
                            day it belongs to -- the nesting shows in the row ORDER and
                            in this inset, never in the geometry. Not a <button>: the bar
                            already is one, and a nested button is invalid markup. */}
                        {b.depth > 0 && <span aria-hidden="true" className="shrink-0" style={{ width: b.depth * 8 }} />}
                        {b.hasChildren && (
                          <span role="button" tabIndex={-1} className="shrink-0 mr-1 cursor-pointer"
                            title={t(_open(b) ? 'timeline.collapseTask' : 'timeline.expandTask')}
                            onPointerDown={(e) => e.stopPropagation()}
                            onClick={(e) => { e.stopPropagation(); toggleGroup(taskKey(b.row.Id ?? b.row.id)); }}>
                            {_open(b) ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
                          </span>
                        )}
                        {b.bad && <AlertTriangle size={12} className="shrink-0 mr-1" aria-hidden="true" />}
                        {!outside && <span className="truncate">{label}</span>}
                        {b.hasChildren && !_open(b) && <span className="shrink-0 ml-1 opacity-70">+{b.count}</span>}
                      </>
                    )}
                    {progress != null && !isMs && progress > 0 && (
                      <span aria-hidden="true" className="absolute left-0 top-0 bottom-0 pointer-events-none bg-fg/15" style={{ width: `${progress}%` }} />
                    )}
                    {hasHandle && (
                      <span
                        onPointerDown={(e) => beginDrag(e, b, 'resize')}
                        title={t('timeline.dragEnd')}
                        className="absolute right-0 top-0 bottom-0 w-1.5 cursor-ew-resize hover:bg-fg/20"
                      />
                    )}
                    {hasHandle && !b.g.clampLeft && (
                      <span
                        onPointerDown={(e) => beginDrag(e, b, 'resize-start')}
                        title={t('timeline.dragStart')}
                        className="absolute left-0 top-0 bottom-0 w-1.5 cursor-ew-resize hover:bg-fg/20"
                      />
                    )}
                  </button>
                  {outside && (
                    <span aria-hidden="true" className="absolute flex items-center text-2xs text-fg-2 whitespace-nowrap pointer-events-none"
                      style={{ left: `calc(${Math.min(100, b.g.leftPct + b.g.widthPct)}% + 6px)`, top: 4, bottom: 4, maxWidth: 'min(220px, 40%)' }}>
                      {b.bad && <AlertTriangle size={12} className="shrink-0 mr-1" />}<span className="truncate">{label}</span>
                    </span>
                  )}
                </div>
              );
            })}
            {createPrev && (
              <div aria-hidden="true" className="absolute rounded-lg border-2 border-dashed border-accent bg-accent-tint/10 pointer-events-none z-[7]"
                style={{ top: createPrev.top + 4, height: rowPx - 8, left: `${createPrev.x1Pct}%`, width: `${createPrev.x2Pct - createPrev.x1Pct}%` }} />
            )}
            {/* T1320: hover card -- what a native tooltip could not show (duration,
                group, predecessors, bad data), for the pointer AND keyboard focus.
                Hidden while dragging. pointer-events none so it never steals the hover. */}
            {hoverCard && !dragPrev && (() => {
              const hb = laid.find((x) => String(x.row.Id ?? x.row.id) === hoverCard.id);
              if (!hb) return null;
              return <TimelineHoverCard anchor={hoverCard.el} bar={hb} label={barLabel(hb.row)} hasEndField={!!endTitle} t={t}
                groupTitle={groupTitle} colorTitle={colorRules?.backgroundField != null ? titleOf(colorRules.backgroundField) : null}
                dependsTitle={dependsTitle} field={(t) => asStr(hb.row[t])} />;
            })()}
          </div>
        )}
      </div>
    </div>
  );
}
