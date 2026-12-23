// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/index.jsx
// T1233: Route map -- a standalone page widget that puts the rows of one table
// on a map (pins from a Location field) and plans a driving run through them
// from a fixed START to an END (back to start / another address / open).
//
// Ordering is the backend's job (POST /api/geo/route -> OSRM trip solve, or a
// local nearest-neighbour + 2-opt fallback that says so in `engine`); this
// file draws the answer: numbered pins, the route line, the ordered stop list
// with per-leg distance and time, and "open in navigation" links cut into
// legs of at most MAX_WAYPOINTS stops (routeLinks.js). Nothing is persisted:
// a run is planned for today and forgotten.
//
// Rows arrive the Gallery way (getBrFields + getBrTableData with the widget
// context, so the per-operation gates and the developer/section filters
// apply); coordinates are read off the row (parseLocation) -- the widget never
// geocodes on its own except for the one-click "Locate" on a row that has an
// address but no coordinates yet, which writes the result back to the row so
// it is never looked up twice.
//
// Leaflet is used imperatively (one map per mount, refs, layer groups) --
// same arrangement as components/MapPicker.jsx, for the same reasons.

import { useState, useEffect, useMemo, useRef, useCallback, useContext } from 'react';
import 'leaflet/dist/leaflet.css';
import { CLUSTER_FROM_DEFAULT } from './pinCluster';   // T1532
import RouteLegend, { routeLegendGroups } from './RouteLegend';   // T2123
import { AlertTriangle, ExternalLink, Flag, Home, Loader2, LocateFixed } from 'lucide-react';
import { getBrFields, getBrTableData } from '../../api/baserow';
import { getFieldMeta } from '../../api/builder';
import useLocateStop from './useLocateStop';   // T2307: Locate asks before it writes, and writes only a Location field
import { applyFieldMeta } from '../../utils/fieldMeta';
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { parseLocation } from '../../utils/locationValue';
// T1404 step 2: the curated user-filter layer -- the same shared pieces every
// other widget uses; this one only decides what filtering MEANS for a plan.
import { rowPaint } from '../../components/table/tableHelpers';
import { buildRoutePrintState } from './routePrintState';   // T1478: the sheet's state, a pure function of the plan
import { useTheme } from '../../context/ThemeContext';   // T1437: the pastel mix is theme-dependent
import StopList from './StopList';   // T1478: the stop list, drag included
import RouteToolbar from './RouteToolbar';   // T2021: the toolbar, out of RouteMapWidget for the function-size cap
import useLeafletRoute from './useLeafletRoute';   // T1478: the map's imperative half
import useWidgetUserFilters from '../../hooks/useWidgetUserFilters';   // T1474: the block five widgets used to paste
import WidgetUserFilterBar from '../../components/WidgetUserFilterBar';   // T1474: the bar plus its show-condition, five widgets deep
import { evalNode } from '../../utils/conditionEval';
import { EMPTY_LIST, EMPTY_OBJECT } from '../../utils/stableEmpty';   // KL-698: a literal [] default loops the reload effect
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { rowFieldsParam } from '../../utils/rowFieldsParam';   // T1449: one place normalises the id shape
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import { canSeeByPerms } from '../../utils/roles';   // T1404
import WidgetHeader from '../../components/WidgetHeader';
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';   // T1446: the table's Buttons chapter, same strip
import { HEADING_SIZE } from '../../utils/textSizes';
import useDndSensors from '../../hooks/useDndSensors';
import useRoutePlan from './useRoutePlan';   // T2027: modes, the manual order and every /route call
import usePrintState from '../../hooks/usePrintState';
import { useAuth } from '../../context/AuthContext';
import { usePreview } from '../../context/PreviewContext';
import { canEditInterface } from '../../utils/roles';
import { navigationLinks, fmtDistance, fmtDuration } from './routeLinks';
import { useTranslation } from 'react-i18next';   // T1447
import useOpenRecord from '../../hooks/useOpenRecord';   // T1484: the hook is the only sender -- it stamps the record-nesting depth
import { cellText } from '../../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06
import { btnCls } from '../../components/fieldDensity';   // T1491: the ghost button, from the same density map as the boxes beside it

export const MAX_ROUTE_STOPS = 150;   // mirrors backend/route_order.MAX_STOPS (T1717; our own OSRM runs with --max-table-size 200, so the cap is ours, not the demo server's)

const rid = row => row?.Id ?? row?.id;

// Plain text of any cell for the pin label: select chips, link chips and
// arrays collapse to their visible value.



const geo = loc => (loc && typeof loc.lat === 'number' && typeof loc.lng === 'number') ? { lat: loc.lat, lng: loc.lng } : null;

// T2396: Leaflet writes its own classes on its container, and React replaces the whole
// className when `narrow` flips -- so the size that changes sits on a wrapper.
function MapBox({ mapEl, narrow }) {
  return (
    <div className={narrow ? 'shrink-0 h-1/2 min-h-[180px]' : 'min-h-0 flex-1'}>
      <div ref={mapEl} data-canvas-interactive className="h-full w-full" onMouseDown={e => e.stopPropagation()} />
    </div>
  );
}

export default function RouteMapWidget({ config = {}, widgetId = null, actionWidgetId = null, extraFilters = '', onTypeConfigChange = null, viewNav = null, scopeRowIds = null }) {
  const { t } = useTranslation('common');   // T1447
  const {
    tableId, locationFieldId = '', labelFieldId = '', filters,
    start = '', end = '', endMode: endModeCfg = 'same', strategy = 'time',
    routeMode = 'route',   // T2126: 'points' = pins only, no start/order/route
    plan: savedPlan = null,   // T1372 S2: {order:[rowid], at:epochMs} -- the run the planner last settled on
    allowOpenRecord = true, allowOpenRecordPerms = null,   // T1404: Interactions chapter, per role
    orderFieldId = '', allowDragEdit = true, allowDragEditPerms = null,   // T2027: manual order field + who may reorder
    // T1404 step 2: filtering CHANGES THE SET OF STOPS, which is not a detail --
    // see the planKey note below. EMPTY_LIST, never a literal (KL-698).
    userTabs = EMPTY_LIST, userDropdowns = EMPTY_LIST, allTab = null, defaultTabId = null,
    buttons = EMPTY_LIST,   // T1446: page-level action buttons, the table's set (record-only kinds dropped by widgetActionButtons)
    filterPersistence = 'remember', userTabsEnabled = true, allowSavedFilters = false, userDropdownsEnabled = true,
    showNoAddress = true,   // T2331: list rows whose address field is EMPTY ("No address: N")
    colorRules = EMPTY_OBJECT, clusterFrom = CLUSTER_FROM_DEFAULT, baseLayer = 'map',   // T1437 paint rules; T1532 group pins above N (0 = never); T2282 base layer
    title = '', titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
  } = config;
  const pointsOnly = routeMode === 'points';
  const endMode = pointsOnly ? 'open' : endModeCfg;
  const pageId = useContext(PageIdContext);
  const wid = actionWidgetId || widgetId;
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);

  const [schema, setSchema] = useState([]);
  const [rows, setRows] = useState(null);
  // T1436: the host record's row scope, as a value the dependency array can check.
  const _scopeKey = Array.isArray(scopeRowIds) ? scopeRowIds.join(',') : '';
  const [err, setErr] = useState(null);
  const [activeId, setActiveId] = useState(null);
  const sensors = useDndSensors();
  const { user } = useAuth();
  const { previewMode } = usePreview();
  // T2027: with an order FIELD the manual order is DATA, so reordering is per role
  // (Interactions -> "Reorder stops"), like dragging in the Scheduler; the field's
  // own edit roles still bound it on the server. Without the field the order is
  // INTERFACE CONFIG and only an interface editor can keep it -- T1372 measured a
  // Live user dragging, watching the run recompute and losing it on reload.
  const canReorder = pointsOnly ? false : orderFieldId
    ? (allowDragEdit !== false && canSeeByPerms(allowDragEditPerms, user))
    : canEditInterface(user, previewMode);
  // T2307: coordinates found for a stop whose address field is plain text -- shown
  // on this map for the visit, never written into the row (useLocateStop).
  const [tempCoords, setTempCoords] = useState(() => new Map());
  const [narrow, setNarrow] = useState(false);
  const fetchGen = useRef(0);

  const whereStr = useMemo(() => andWhereStrings([toWhereString(filters || null), extraFilters]), [filters, extraFilters]);

  // T1404 step 2: curated user filters. Evaluated CLIENT-side so the stop list,
  // the plan and the printed sheet all see the same set.
  const {
    visibleUserTabs, visibleUserDropdowns, activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues, defaultDropValues, onReorderTabs,
    onReorderDropdowns, userFilterTree, userFilterFieldIds, colorFieldIds, saved,
  } = useWidgetUserFilters({
    userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
    widgetKey: wid, defaultTabId, filterPersistence, onTypeConfigChange, colorRules, allowSavedFilters,
  });

  const reload = useCallback(() => {
    if (!tableId) { setRows(null); setSchema([]); return; }
    const gen = ++fetchGen.current;
    setErr(null);
    // T1379: the schema is fetched FIRST and the row request is chained behind it,
    // because the two columns this widget reads cannot be named until the schema is
    // known -- the label falls back to the PRIMARY field, whose id only the schema
    // has. Asking with an empty `fields` (as this did) means every column of every
    // row: measured on northwind's BOM table, 141 MB / 28.4 s against a 15 s client
    // timeout, so the request aborted and surfaced as "Failed to load rows".
    // Narrowed to the two columns actually read: 2.6 MB / 0.59 s.
    Promise.all([
      getBrFields(tableId, pageId, wid),
      getFieldMeta(tableId).catch(() => ({})),
    ]).then(([fieldsRes, fmRes]) => {
      if (gen !== fetchGen.current) return null;
      const fm = fmRes?.fields ?? {};
      const fields = (fieldsRes?.fields ?? []).map(f => applyFieldMeta(f, fm[f.id] ?? {}));
      setSchema(fields);
      if (!locationFieldId) { setRows([]); return null; }   // no address field chosen -> no stops to build
      const label = (labelFieldId && fields.find(f => String(f.id) === String(labelFieldId)))
                 || fields.find(f => f.primary) || null;
      // `fields` wants field IDs; field NAMES come back as an empty list, silently.
      // T1437: the colour rules' own columns go in too. This widget asks for its
      // fields BY NAME, so a rule on any other column would be evaluated against
      // data the payload never carried -- the rule would simply never match, with
      // no error anywhere (T1381 / KL-684, the same trap as the filter fields).
      // T1449: through rowFieldsParam, like the other five narrowing widgets. Hand-joining
      // the ids was the one place left doing it itself, and the helper exists BECAUSE the
      // failure is silent: a double prefix or a bare number answers HTTP 200 with an empty
      // list, so the map would simply lose stops with nothing to read anywhere. It also
      // guarantees the primary column, which the label falls back to.
      const want = [locationFieldId, label?.id, orderFieldId, ...userFilterFieldIds, ...colorFieldIds].filter(Boolean);   // T2027: + the order field
      // T1436: the 7th argument is the row-id scope, and this call simply never
      // passed it -- so a route map inside a linked record widget planned over the
      // WHOLE table instead of that record's linked stops. Not an error, just
      // different data, which is why nothing ever said so. This widget keeps its
      // own fetch (it is not on useSchemaThenRows), so the conversion is here.
      return getBrTableData(tableId, 0, rowFieldsParam(fields, want), whereStr, pageId, wid,
                            Array.isArray(scopeRowIds) ? scopeRowIds.filter((v) => v != null).join(',') : '');
    }).then(dataRes => {
      if (gen !== fetchGen.current || dataRes === null) return;
      setRows(dataRes?.list ?? []);
    }).catch(() => {
      if (gen !== fetchGen.current) return;
      setErr(t('routeMap.loadFailed'));
      setRows([]);
    });
    // T1436: the scope is a dependency, not decoration -- the host's link set
    // changes while this widget stays mounted (unlink a stop, open another
    // record), and without it the map would keep planning over the rows it
    // fetched the first time. `_scopeKey` compares BY VALUE, the same reason
    // useSchemaThenRows stringifies its field list: a fresh array identity every
    // render would re-fetch forever (KL-698).
  }, [tableId, whereStr, pageId, wid, locationFieldId, labelFieldId, orderFieldId, userFilterFieldIds, colorFieldIds, _scopeKey]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { reload(); }, [reload]);
  useEffect(() => {
    if (lastEvent && Number(lastEvent.table) === Number(tableId)) reload();
  }, [lastEvent]);   // eslint-disable-line react-hooks/exhaustive-deps

  const locField = useMemo(() => schema.find(f => String(f.id) === String(locationFieldId)) ?? null, [schema, locationFieldId]);
  const labelField = useMemo(() => (labelFieldId && schema.find(f => String(f.id) === String(labelFieldId))) || schema.find(f => f.primary) || null, [schema, labelFieldId]);
  const orderField = useMemo(() => (orderFieldId && schema.find(f => String(f.id) === String(orderFieldId))) || null, [schema, orderFieldId]);

  // Every row as a candidate stop; `located` are the ones that can go on the
  // map, `missing` have an address and no coordinates yet.
  const schemaMap = useMemo(() => Object.fromEntries((schema || []).map(f => [f.id, f])), [schema]);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const _ufLeafOverride = useCallback((c) => (c?.field && !schemaMap[c.field]) ? null : undefined, [schemaMap]);
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema), [schema]);
  // T1404 step 2: the filter narrows the STOPS, and that is deliberately not a
  // cosmetic change here. `planKey` below is built from the located stops, so a
  // filter CHANGES the key and the computed `result` is dropped -- by design: a
  // route solved for 41 addresses does not describe the 12 that survive a filter,
  // and showing it on would be a plan that looks current and is not (T1372 S2/S3,
  // the session that owns this widget). What the viewer then sees is not silence:
  // the saved-plan check takes over and offers "Plan from <date> -- N new, M no
  // longer here" with "Fit new stops in" / "Plan from scratch". Naming the
  // difference IS the feature.
  const visibleRows = useMemo(() => {
    if (!rows || !userFilterTree) return rows;
    return rows.filter(r => evalNode(userFilterTree, r, schemaMap, { leafOverride: _ufLeafOverride }) !== false);
  }, [rows, userFilterTree, schemaMap, _ufLeafOverride]);

  const stops = useMemo(() => {
    if (!visibleRows || !locField) return [];
    return visibleRows.map(r => {
      const loc = parseLocation(r[locField.title]);
      const p = geo(loc) ?? tempCoords.get(rid(r)) ?? null;
      return { id: rid(r), label: cellText(labelField ? r[labelField.title] : '') || ('#' + rid(r)),
        address: loc?.address ?? '', lat: p?.lat ?? null, lng: p?.lng ?? null, raw: r[locField.title],
        row: r };   // T1437: colour rules are evaluated against the whole row
    });
  }, [visibleRows, locField, labelField, tempCoords]);
  // T1437: ONE painter for both surfaces. The pin and the list row have to agree --
  // a stop marked urgent on the map and plain in the list would be worse than no
  // colour at all, and they are rendered hundreds of lines apart.
  const paintOf = useCallback(
    (row) => (row ? rowPaint(colorRules, row, schemaMap, _isDark) : null),
    [colorRules, schemaMap, _isDark]);
  const located = useMemo(() => stops.filter(s => s.lat != null), [stops]);
  const missing = useMemo(() => stops.filter(s => s.lat == null && s.address), [stops]);
  // T2331 (the maintainer 2026-12-10, wingtip): a row with an EMPTY address used to vanish --
  // neither a pin nor a line under the map. The planner needs to see WHO is missing,
  // so they get their own group, counted off the same visibleRows (filters, tabs).
  // A setting, default on: a map where "no address" is normal can switch it off.
  const noAddress = useMemo(() => (showNoAddress === false ? [] : stops.filter(s => s.lat == null && !s.address)), [stops, showNoAddress]);
  const stopsById = useMemo(() => new Map(located.map(s => [s.id, s])), [located]);
  // T2131: a selection belongs to the set it was made in. It used to survive a
  // filter-tab switch, and the reveal then zoomed onto that one stop and dimmed
  // the rest -- northwind "Mapa realizacji" looked like a tab with a single machine.
  // A new tab/dropdown choice is a new question, so it starts unselected; a stop
  // that left the set (filter, reload) drops its selection too.
  useEffect(() => { setActiveId(null); }, [activeTabId, dropdownValues]);
  useEffect(() => {
    if (activeId != null && !stopsById.has(activeId)) setActiveId(null);
  }, [activeId, stopsById]);

  const startLoc = useMemo(() => parseLocation(start), [start]);
  const endLoc = useMemo(() => parseLocation(end), [end]);
  const startPt = pointsOnly ? null : geo(startLoc);
  const endPt = endMode === 'custom' ? geo(endLoc) : (endMode === 'same' ? startPt : null);
  const setupIssue = !tableId ? t('routeMap.setupTable')
    : !locField ? t('routeMap.setupAddressField')
    : pointsOnly ? null
    : !startPt ? t('routeMap.setupStart')
    : (endMode === 'custom' && !endPt) ? t('routeMap.setupEnd')
    : null;

  // The plan belongs to one exact set of stops: any change to the rows, the
  // start or the end throws it away rather than showing an order for a run
  // that no longer exists.
  const planKey = located.map(s => s.id + ':' + s.lat + ',' + s.lng).join('|') + '#' + JSON.stringify([startPt, endPt]);
  const tooMany = located.length > MAX_ROUTE_STOPS;
  // T2027: every /route call, the three modes and where the manual order lives.
  const {
    mode, selectMode, result, routing, routeErr, setRouteErr, canPlan,
    ordered, listed, handleDragEnd, optimizeList, fitSavedPlan,
    drift, newIds, sameAsSaved, fieldMode,
  } = useRoutePlan({
    located, stopsById, startPt, endPt, endMode, strategy, planKey, setupIssue, tooMany,
    savedPlan, hasOrderField: !!orderFieldId && !pointsOnly, orderField: pointsOnly ? null : orderField, canReorder, tableId, pageId, wid, t,
    pointsOnly,
  });

  // T2307: the lookup is one click, the WRITE is not -- see useLocateStop.
  const { locating, locate, confirmEl, saves: locateSaves } = useLocateStop({
    locField, tableId, pageId, wid, reload, onError: setRouteErr, setTempCoords, t,
  });

  // T1371: the number on a pin ALWAYS means "position in the list on the right" --
  // before planning as well as after, so pin 7 is row 7 at EVERY moment.
  const orderIndex = useMemo(() => (pointsOnly ? new Map() : new Map(listed.map((s, k) => [s.id, k + 1]))), [listed, pointsOnly]);   // T2126: no order, no numbers
  const navPoints = useMemo(() => {
    if (!result || !startPt) return [];
    const pts = [startPt, ...ordered.map(x => ({ lat: x.stop.lat, lng: x.stop.lng }))];
    if (endPt) pts.push(endPt);
    return pts;
  }, [result, ordered, startPt, endPt]);
  const links = useMemo(() => navigationLinks(navPoints), [navPoints]);
  const closingLeg = result && endPt ? (result.legs || [])[ordered.length] ?? null : null;

  // T1404: an affordance, not visibility -- a role that may not open a stop still sees it, prints it and drives to it.
  const canOpen = allowOpenRecord !== false && canSeeByPerms(allowOpenRecordPerms, user)
    && !!config.recordLayoutId;
   // T1464: and a layout must be PICKED. Without this the widget still showed the
   // affordance, and the click ended on a modal written for the designer --
   // "No record layout selected. Pick one in the widget setup." -- shown to a user
   // who has no way into the setup. An affordance leading nowhere is worse than
   // none (the widget's own T1372 rule); the designer gets a rail dot instead.
  const openRec = useOpenRecord();
  const openRecord = (s) => { if (!canOpen) return; openRec({ tableId, rowId: s.id, pageId, widgetId: wid, layoutId: config.recordLayoutId || null }); };

  // T1478: the map is imperative code with its own DOM, so it lives in its own
  // hook -- three effects and eight refs that were interleaved with the widget's
  // declarative half. rootRef/mapEl/rowRefs come back because the JSX holds them.
  const { rootRef, mapEl, rowRefs, viewBaseRef } = useLeafletRoute({
    clusterFrom, baseLayer, located, orderIndex, activeId, setActiveId, stopsById, result, planKey,
    startPt, endPt, startLoc, endLoc, endMode, newIds, paintOf, setNarrow,
  });

  // T1396: publish what this widget is CURRENTLY showing so a page PDF can paint it.
  // Returning null means "cannot describe myself" and the printer SKIPS the widget --
  // which is exactly right with no plan: `result` is thrown away whenever planKey
  // changes (row set, start or end), and printing the bare row order as if it were a
  // route would put a confident wrong sequence on paper. The map image is composited
  // by the server (pdf_map.py, T1406) on the base layer on screen (T2282).
  // T1478: the sheet's own state is a pure function of the plan, so it lives in
  // routePrintState.js -- sixty lines with no React in them, in a component that
  // also plans routes, drives Leaflet and renders a list.
  usePrintState(wid, () => buildRoutePrintState({
    result, ordered, listed, tableId, labelField, locationFieldId,
    colorFieldIds, colorRules, startPt, endPt, startLoc, endLoc, endMode,
    savedPlan, sameAsSaved, title, titleMode, pointsOnly, paintOf, legend: routeLegendGroups(colorRules, schemaMap), base: viewBaseRef.current,   // T2282: the layer on screen (read at print time)
  }));

  // ── Render ─────────────────────────────────────────────────────────────────
  const actionButtons = widgetActionButtons(buttons);   // T1446
  const hasHeader = (titleMode !== 'off' && title) || (descriptionMode !== 'off' && description);
  const engineNote = result?.engine !== 'local' ? null   // T2542: two reasons, two sentences
    : `Straight-line order (${result.reason === 'no_roads' ? 'the route service has no roads near a stop' : 'routing server unavailable'}) — distances are as the crow flies.`;
  // T1459: ONE spelling of the run's totals, read by the toolbar on a wide widget and
  // by the list header on a narrow one. Two copies of a number the driver acts on is
  // how they end up disagreeing.
  const totalsText = result
    ? fmtDistance(result.total_distance_m) + (result.total_duration_s != null ? ' · ' + fmtDuration(result.total_duration_s) : '')
    : '';


  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden bg-surface">
      {confirmEl}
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
      <RouteToolbar t={t} maxStops={MAX_ROUTE_STOPS} mode={mode} onMode={selectMode} canPlan={canPlan} setupIssue={setupIssue}
        tooMany={tooMany} routing={routing} result={result}
        onOptimizeList={canReorder && mode === 'manual' ? optimizeList : null} fieldMode={fieldMode}
        loading={rows == null && !!tableId} stopCount={located.length} missingCount={missing.length} noAddressCount={noAddress.length}
        savedPlan={savedPlan} sameAsSaved={sameAsSaved} narrow={narrow}
        engineNote={engineNote} totalsText={totalsText} viewNav={viewNav} pointsOnly={pointsOnly} />
      {(err || routeErr || setupIssue || tooMany) && (
        <div className="px-2.5 py-1 text-2xs text-fg-faint border-b border-line shrink-0 flex items-center gap-1.5">
          <AlertTriangle size={12} className={(err || routeErr) ? 'text-danger' : 'text-fg-faint'} />
          <span className="truncate">{err ?? routeErr ?? setupIssue ?? t('routeMap.tooManyMsg', { max: MAX_ROUTE_STOPS })}</span>
        </div>
      )}
      {/* T1372 S3: the saved run no longer describes today's stops. Said out loud,
          with the two answers that make sense, and NEITHER runs on its own --
          the maintainer's call ("po klikieciu moze lepiej"): a plan quietly rearranged on
          open still looks like the planner's own work, and is not. */}
      {drift && !result && mode === 'manual' && (
        <div className="px-2.5 py-1.5 text-2xs border-b border-line shrink-0 flex items-center gap-2 flex-wrap">
          <span className="text-fg-2">
            {savedPlan?.at ? t('routeMap.planFrom', { date: new Date(savedPlan.at).toLocaleDateString() }) : t('routeMap.savedPlan')}
            {' — '}
            {drift.added.length > 0 && t('routeMap.driftNew', { count: drift.added.length })}
            {drift.added.length > 0 && drift.gone.length > 0 && ', '}
            {drift.gone.length > 0 && t('routeMap.driftGone', { count: drift.gone.length })}
          </span>
          <button type="button" disabled={routing || !canReorder}
            onClick={() => fitSavedPlan()}
            title={t('routeMap.fitTitle')}
            className={btnCls('inline', 'disabled:opacity-50')}>
            {t('routeMap.fitBtn')}
          </button>
          <button type="button" disabled={!canPlan || !canReorder}
            onClick={() => optimizeList(strategy === 'distance' ? 'short' : 'fast')}
            title={t('routeMap.scratchTitle')}
            className={btnCls('inline', 'disabled:opacity-50')}>
            {t('routeMap.scratchBtn')}
          </button>
        </div>
      )}
      <div className={'flex-1 min-h-0 flex ' + (narrow ? 'flex-col' : 'flex-row')}>
        {/* T1369: `data-canvas-interactive` is what makes the map PANNABLE in Designer.
            InterfaceCanvas installs a capture-phase mousedown guard in edit mode, and
            capture runs root -> target, so without this opt-in Leaflet's own mousedown
            never runs AT ALL -- the map froze under the hand while its zoom buttons kept
            working, because those are clicks. The onMouseDown below cannot do this job:
            React delegates it to the app root, which sits ABOVE the guard, so it never
            fires either. Safe: RGL starts a tile drag only from `.drag-handle`. */}
        <MapBox mapEl={mapEl} narrow={narrow} />
        <div className={'min-h-0 overflow-auto border-line text-xs ' + (narrow ? 'border-t flex-1' : 'border-l w-64 shrink-0')}>
          {result && links.length > 0 && (
            <div className="px-2 py-1.5 border-b border-line space-y-1">
              <div className="flex items-baseline justify-between gap-2">
                <div className="text-2xs font-medium text-fg-muted uppercase tracking-wide">{t('routeMap.openInNav')}</div>
                {/* T1459: the totals, when the toolbar above gave them up (narrow). */}
                {narrow && result && (
                  <span className="text-fg-2 tabular-nums" title={engineNote ?? t('routeMap.totalsTitle')}>
                    {totalsText}
                    {result.engine === 'local' && <AlertTriangle size={12} className="inline ml-1 text-warn" />}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-1">
                {links.map((l, k) => (
                  <a key={k} href={l.href} target="_blank" rel="noreferrer"
                    title={links.length === 1 ? 'Open the whole run in Google Maps' : 'Stops ' + (l.from + 1) + '–' + l.to + ' of the run'}
                    className={btnCls()}>
                    <ExternalLink size={12} />{links.length === 1 ? 'Google Maps' : 'Leg ' + (k + 1)}
                  </a>
                ))}
              </div>
              {engineNote && <div className="text-2xs text-fg-faint">{engineNote}</div>}
            </div>
          )}
          {startPt && (
            <div className="flex items-center gap-2 px-2 py-1.5 border-b border-line text-fg-2">
              <Home size={14} className="shrink-0 text-fg-faint" />
              <span className="truncate" title={startLoc?.address ?? ''}>{startLoc?.address || 'Start'}</span>
            </div>
          )}
          {listed.length === 0 && !setupIssue && rows != null && (
            <div className="px-2 py-3 text-fg-faint">{t('routeMap.noLocated')} {missing.length > 0 ? t('routeMap.lookThemUp') : t('routeMap.addCoordinates')}</div>
          )}
          <RouteLegend colorRules={colorRules} schemaMap={schemaMap} />
          <StopList
            listed={listed} ordered={ordered} orderIndex={orderIndex}
            activeId={activeId} setActiveId={setActiveId} routing={routing}
            canOrder={canReorder} canOpen={canOpen} openRecord={openRecord}
            paintOf={paintOf} rowRefs={rowRefs} sensors={sensors} handleDragEnd={handleDragEnd} />
          {closingLeg && (
            <div className="flex items-center gap-2 px-2 py-1.5 border-b border-line text-fg-2">
              <Flag size={14} className="shrink-0 text-fg-faint" />
              <div className="min-w-0 flex-1">
                <div className="truncate">{endMode === 'same' ? 'Back to start' : (endLoc?.address || 'End')}</div>
                <div className="text-2xs text-fg-muted tabular-nums">+{fmtDistance(closingLeg.distance_m)}{closingLeg.duration_s != null && ' · ' + fmtDuration(closingLeg.duration_s)}</div>
              </div>
            </div>
          )}
          {missing.length > 0 && (
            <div className="border-t border-line">
              <div className="px-2 pt-2 pb-1 text-2xs font-medium text-fg-muted uppercase tracking-wide">{t('routeMap.notOnMap', { count: missing.length })}</div>
              {missing.map(s => (
                <div key={s.id} className="flex items-center gap-2 px-2 py-1 border-b border-line">
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-fg-2">{s.label}</div>
                    <div className="truncate text-2xs text-fg-faint">{s.address}</div>
                  </div>
                  <button type="button" onClick={() => locate(s)} disabled={!!locating}
                    title={t(locateSaves ? 'routeMap.locateTitleSave' : 'routeMap.locateTitleShow')}
                    className={btnCls('inline', 'disabled:opacity-50')}>
                    {locating === s.id ? <Loader2 size={12} className="animate-spin" /> : <LocateFixed size={12} />} {t('routeMap.locate')}
                  </button>
                </div>
              ))}
            </div>
          )}
          {noAddress.length > 0 && (
            <div className="border-t border-line" data-testid="routemap-no-address">
              <div className="px-2 pt-2 pb-1 text-2xs font-medium text-fg-muted uppercase tracking-wide">{t('routeMap.noAddressList', { count: noAddress.length })}</div>
              {noAddress.map(s => canOpen ? (
                <button key={s.id} type="button" onClick={() => openRecord(s)} title={t('routeMap.noAddressOpen')}
                  className="w-full text-left flex items-center gap-2 px-2 py-1 border-b border-line hover:bg-surface-2">
                  <span className="min-w-0 flex-1 truncate text-fg-2">{s.label}</span>
                </button>
              ) : (
                <div key={s.id} className="flex items-center gap-2 px-2 py-1 border-b border-line">
                  <span className="min-w-0 flex-1 truncate text-fg-2">{s.label}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
