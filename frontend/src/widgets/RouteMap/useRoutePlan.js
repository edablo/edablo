// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/useRoutePlan.js
// T2027 (the maintainer 2026-10-24): the route map's planning half, out of RouteMapWidget.
//
// Three MODES instead of one "Optimize" button that overwrote the planner's work:
//   fast   -- optimum by driving time      (strategy 'time')
//   short  -- optimum by distance          (strategy 'distance')
//   manual -- the planner's OWN order; the server only computes the legs.
// Each mode keeps its own run (cache per planKey), so Manual -> Fast -> Manual
// comes back to exactly what was dragged. Fast/Short never write anything.
//
// Where the manual order LIVES:
//   - an order FIELD on the stop rows (config.orderFieldId, a Number/Decimal
//     column): dragging renumbers the rows -- a data write, so it is per ROLE
//     (allowDragEdit/allowDragEditPerms, decided by the caller as `canReorder`),
//     undoable, visible in the table and readable by n8n.
//   - no field: the old T1372 home, the widget config (`plan`), which only an
//     interface editor can keep. Drift between that saved order and today's stops
//     is still SAID, never silently fitted (T1372 S3, the maintainer's call).
// "Optimize list" (manual mode) writes the Fast or Short order into the manual
// order in one step, so a scrambled list is fixed by a click and then touched up.
import { useState, useEffect, useMemo, useRef } from 'react';
import { arrayMove } from '@dnd-kit/sortable';
import { apiPost } from '../../api/client';
import { patchBrRecord, bulkPatchBrRows } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { PERSIST_EVENT } from '../../hooks/useWidgetConfigPersist';
import { renumberOrder } from '../../utils/manualOrderPlan';   // T2028: shared with the table's "Save as manual order"
import { orderedStops } from './routeLinks';

export const ROUTE_MODES = ['fast', 'short', 'manual'];
const MODE_STRATEGY = { fast: 'time', short: 'distance' };

const num = (v) => {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
};

export default function useRoutePlan({
  located, stopsById, startPt, endPt, endMode, strategy, planKey, setupIssue, tooMany,
  savedPlan, hasOrderField, orderField, canReorder, tableId, pageId, wid, t,
  pointsOnly = false,   // T2126: pins only -- nothing is ever sent to the router
}) {
  const fieldMode = !!orderField;
  const fieldPending = hasOrderField && !orderField;   // config names a field, schema not loaded yet
  const savedOrder = useMemo(() => (Array.isArray(savedPlan?.order) ? savedPlan.order : null), [savedPlan]);
  const [mode, setMode] = useState(() => ((hasOrderField || savedPlan?.manual) ? 'manual' : (strategy === 'distance' ? 'short' : 'fast')));
  const [result, setResult] = useState(null);
  const [routing, setRouting] = useState(false);
  const [routeErr, setRouteErr] = useState(null);
  // T1372: the dragged order, held only until the recomputed run comes back, so the
  // list does not snap back under the cursor while the request is in flight.
  const [dragOrder, setDragOrder] = useState(null);
  const cache = useRef({});
  const autoRef = useRef(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const ck = (m) => m + (fieldMode ? ':f' : ':c');

  // The run belongs to one exact set of stops (T1372): a new set drops every mode's run.
  useEffect(() => { setResult(null); setRouteErr(null); cache.current = {}; autoRef.current = null; }, [planKey]);

  const canPlan = !pointsOnly && !setupIssue && located.length > 0 && !tooMany && !routing;

  // Field mode: stops with a number, in number order; stops without one are NEW.
  const fieldOrder = useMemo(() => {
    if (!fieldMode) return null;
    const title = orderField.title;
    const withV = [], without = [];
    located.forEach((s, i) => { const v = num(s.row?.[title]); (v == null ? without : withV).push({ id: s.id, v, i }); });
    withV.sort((a, b) => (a.v - b.v) || (a.i - b.i));
    return { ids: withV.map((x) => x.id), missing: without.map((x) => x.id) };
  }, [fieldMode, orderField, located]);

  // Config mode: the saved order no longer names today's stops.
  const drift = useMemo(() => {
    if (fieldMode || !savedOrder) return null;
    const here = new Set(located.map((x) => x.id));
    const saved = new Set(savedOrder);
    const gone = savedOrder.filter((i) => !here.has(i));
    const added = located.filter((x) => !saved.has(x.id)).map((x) => x.id);
    return (gone.length || added.length) ? { gone, added } : null;
  }, [fieldMode, savedOrder, located]);
  const newIds = useMemo(() => new Set(fieldMode ? (fieldOrder?.missing ?? []) : (drift?.added ?? [])), [fieldMode, fieldOrder, drift]);

  const sameAsSaved = !fieldMode && !!savedOrder && Array.isArray(result?.order)
    && result.order.length === savedOrder.length && result.order.every((v, i) => v === savedOrder[i]);

  const solve = async (m, orderIds = null, insertMissing = false) => {
    setRouting(true); setRouteErr(null);
    try {
      const body = {
        start: startPt, end: endMode === 'custom' ? endPt : null, round_trip: endMode === 'same',
        strategy: MODE_STRATEGY[m] ?? strategy,
        stops: located.map((s) => ({ id: s.id, lat: s.lat, lng: s.lng })),
      };
      if (orderIds) { body.order = orderIds; if (insertMissing) body.insert_missing = true; }
      const res = await apiPost('/api/geo/route', body);
      if (res) cache.current[ck(m)] = res;
      return res;
    } catch (e) {
      setRouteErr(e?.message || t('routeMap.routingFailed'));
      return null;
    } finally {
      setRouting(false);
    }
  };
  const show = (m, res) => { if (res && modeRef.current === m) setResult(res); };

  // Where Manual starts from. null = nothing to drive yet in a form that can be
  // trusted (config drift) -- the banner owns that case.
  const manualSource = () => {
    if (fieldMode) {
      if (!fieldOrder.ids.length) return { ids: located.map((s) => s.id), insert: false };
      return { ids: fieldOrder.ids, insert: fieldOrder.missing.length > 0 };
    }
    if (!savedOrder) return { ids: located.map((s) => s.id), insert: false };
    return drift ? null : { ids: savedOrder, insert: false };
  };

  // Entering a mode (or opening the widget) shows that mode's run, solving it once.
  useEffect(() => {
    if (pointsOnly || setupIssue || tooMany || !located.length || routing || fieldPending) return;
    const key = planKey + '|' + ck(mode);
    if (autoRef.current === key) return;
    autoRef.current = key;
    const hit = cache.current[ck(mode)];
    if (hit) { setResult(hit); return; }
    setResult(null);
    if (mode !== 'manual') { solve(mode).then((r) => show(mode, r)); return; }
    const src = manualSource();
    if (src) solve('manual', src.ids, src.insert).then((r) => show('manual', r));
  }, [mode, planKey, setupIssue, tooMany, located.length, routing, fieldPending, fieldMode, pointsOnly]);   // eslint-disable-line react-hooks/exhaustive-deps

  const selectMode = (m) => { if (ROUTE_MODES.includes(m) && m !== mode) setMode(m); };

  const writeOrder = (next) => {
    const title = orderField.title;
    const rawOf = new Map(located.map((s) => [s.id, s.row?.[title]]));
    const changes = renumberOrder(next, (id) => rawOf.get(id));
    if (!changes.length) return;
    const p = changes.length === 1
      ? patchBrRecord(tableId, changes[0].id, { [title]: changes[0].newVal }, pageId, wid)
      : bulkPatchBrRows(tableId, changes.map((c) => ({ id: c.id, [title]: c.newVal })), pageId, wid);
    // KL-650: the origin goes in meta.ctx, or a multi-row undo replays without a widget and gets 403.
    undoStore.record(changes.map((c) => ({ tableId, rowId: c.id, ft: title, oldVal: c.oldVal, newVal: c.newVal })),
      changes.length > 1 ? t('routeMap.undoReorder', { count: changes.length }) : t('routeMap.undoReorderOne'),
      { ctx: { pageId, widgetId: wid } });
    p.catch((e) => setRouteErr(e?.message || t('routeMap.orderSaveFailed')));
  };

  const persistConfig = (ids) => {
    if (!wid || !ids?.length) return;
    if (savedOrder && savedPlan?.manual && savedOrder.length === ids.length && savedOrder.every((v, i) => v === ids[i])) return;
    window.dispatchEvent(new CustomEvent(PERSIST_EVENT, {
      detail: { widgetId: wid, patch: { plan: { order: ids, at: Date.now(), manual: true } } },
    }));
  };

  // Make `next` the manual order: keep it (field or config), then show its run.
  const commitManual = async (next, preset = null) => {
    setMode('manual'); modeRef.current = 'manual';
    autoRef.current = planKey + '|' + ck('manual');   // the run below IS the manual run
    if (fieldMode) writeOrder(next); else persistConfig(next);
    const res = (preset && Array.isArray(preset.order) && preset.order.join() === next.join())
      ? preset : await solve('manual', next);
    if (res) { cache.current[ck('manual')] = res; show('manual', res); }
    setDragOrder(null);
  };

  const ordered = useMemo(() => orderedStops(result, stopsById), [result, stopsById]);
  const listed = useMemo(() => {
    const base = result ? ordered.map((x) => x.stop) : located;
    if (!dragOrder) return base;
    const by = new Map(base.map((x) => [x.id, x]));
    const out = dragOrder.map((i) => by.get(i)).filter(Boolean);
    return out.length === base.length ? out : base;   // the row set moved under the drag -- never hide stops
  }, [result, ordered, located, dragOrder]);

  // Dropping a row drives THROUGH the new order (T1372); from Fast/Short it starts
  // the manual order from what was on screen.
  const handleDragEnd = ({ active, over }) => {
    if (!canReorder || !over || active.id === over.id || routing) return;
    const ids = listed.map((x) => x.id);
    const from = ids.indexOf(active.id), to = ids.indexOf(over.id);
    if (from < 0 || to < 0) return;
    const next = arrayMove(ids, from, to);
    setDragOrder(next);
    commitManual(next);
  };

  const optimizeList = async (m) => {
    if (!canReorder || routing || !MODE_STRATEGY[m]) return;
    const res = await solve(m);
    if (res?.order) await commitManual(res.order, res);
  };

  // T1372 S3: keep the saved order and let the server place only the new stops.
  const fitSavedPlan = async () => {
    if (!savedOrder || routing) return;
    const here = new Set(located.map((x) => x.id));
    const res = await solve('manual', savedOrder.filter((i) => here.has(i)), true);
    if (res?.order) await commitManual(res.order, res);
  };

  return {
    mode, selectMode, result, routing, routeErr, setRouteErr, canPlan,
    ordered, listed, handleDragEnd, optimizeList, fitSavedPlan,
    drift, newIds, sameAsSaved, fieldMode,
  };
}
