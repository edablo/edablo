// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Pivot/index.jsx
// T1031 S2: standalone "Pivot" widget -- a summary MATRIX computed on demand.
// Rows = one dimension (typically a date field bucketed by month), columns = a
// list of metrics, each with its own aggregation + its own filter tree.
// Renders the server response of T1031 S1:
//   POST /api/baserow/tables/{tableId}/pivot-aggregate
// Self-contained on the data side exactly like the Chart widget (own fetch,
// scopeRowIds honored, SSE reload, user tabs merged into the developer filter).
// No recharts / no lazy chunk -- the output is a plain sticky-header table, so
// a static import in the registry is safe (nothing heavy enters the graph).
//
// config keys (flat widget config, same envelope as Chart):
//   tableId, filters (developer filter tree -> toWhereString),
//   rows {fieldId, dateBucket, order, includeEmpty, fillEmpty, rangeFrom, rangeTo},
//   metrics [{label, agg, fieldId, suffix, filter(tree)}],
//   title, titleMode, userTabs, userTabsEnabled, allTab, defaultTabId,
//   buttons, filterPersistence.
//
// When rows.fieldId is unconfigured (freshly added widget) the renderer
// auto-picks a default rows field (first date field -> primary -> first) so a
// new pivot shows something immediately -- the Chart precedent.

import { useState, useEffect, useMemo, useCallback, useContext, useRef, Fragment } from 'react';
import { Sigma, ChevronDown, ChevronRight, AlertTriangle } from 'lucide-react';
import { fmtNumber, renderNumberAffix } from '../../components/table/columnHelpers';
import { useAuth } from '../../context/AuthContext';
import WidgetHeader from '../../components/WidgetHeader';
import ExportMenu from '../../components/table/ExportMenu';
import { HEADING_SIZE } from '../../utils/textSizes';
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { canSeeByPerms } from '../../utils/roles';
import { pdfFromWidget } from '../../utils/pdfConfig';
import { registerPrintState } from '../../state/printRegistry';
import { isReadDraft } from '../../state/interfaceView';
import { recordOpCtxOf } from '../../state/recordOpCtx';       // T2455
import { hostWidgetCtxOf } from '../../state/hostWidgetCtx';   // T2455
import { usePivotPdf } from './usePivotPdf';   // T1986: the widget PDF export, preview first
import PdfPreviewModal from '../../components/PdfPreviewModal';         // T1986: preview first, like every other print path
import { Printer, Loader2 } from 'lucide-react';
import { showToast } from '../../utils/toast';   // T1031 S14
import { ROW_HEIGHT, MARGIN } from '../../constants';
import { measureContentHeight, viewportFillCapPx } from '../useHeightCap';
import { useTranslation } from 'react-i18next';
import { apiPost } from '../../api/client';
import { getBrFields } from '../../api/baserow';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PERSIST_REMEMBER } from '../../hooks/useActiveUserTab';
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';
import useUserFilters from '../../hooks/useUserFilters';           // T1094: shared curated layer (tabs + dropdowns)
import useUserFilterReorder from '../../hooks/useUserFilterReorder'; // T1015 gate, via the host's onTypeConfigChange
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';
import WidgetActionButtons, { hasWidgetActionButtons } from '../../components/WidgetActionButtons';
import UserFilterBar from '../../components/UserFilterBar';          // T1094: tabs + dropdowns, one shared bar
import { assertApiPath } from '../../utils/apiPath';   // T2693
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies

/** The sign in the empty middle of the widget: what is still to be chosen, or that there is nothing to show. */
function Hint({ children }) {
  return (
    <div className="h-full flex flex-col items-center justify-center gap-1 text-xs text-fg-faint">
      <Sigma size={20} strokeWidth={1.5} className="text-fg-muted" />
      {children}
    </div>
  );
}

const EMPTY_DATA = { categories: [], metrics: [], totals: [], meta: {} };

// T1086 verify: ONE flag, two causes. `meta.truncated` is raised both when the
// month axis loses its oldest buckets (_MAX_BUCKETS) and when the group budget
// stops emitting groups (_MAX_ROWS). The notice printed the GROUP sentence for
// both, so an axis trim announced "Showing 90 of 90 groups - narrow the filter
// to see the rest": a count that contradicts itself, and an instruction that
// cannot help, because filtering does not lengthen the axis.
// Pure and exported so a regression test can pin all three branches without a
// browser -- the defect was in the WORDING, which no data-shape test could see.
export function truncationNotice(meta, catCount) {
  const m = meta || {};
  const shown = Number(m.groupsShown);
  const total = Number(m.groupsTotal);
  // Groups really were cut -- the only case in which the group sentence is true.
  if (total > 0 && Number.isFinite(shown) && shown < total) {
    return `Showing ${shown} of ${total} groups - narrow the filter to see the rest.`;
  }
  // The axis lost its oldest buckets. A filter is not the remedy (a shorter
  // date range is), so the sentence must not ask for one.
  if (m.axisTrimmed) {
    return Number.isFinite(catCount) && catCount > 0
      ? `Showing the most recent ${catCount} periods - the oldest fall outside the axis.`
      : 'Showing the most recent periods - the oldest fall outside the axis.';
  }
  return 'Partial result - narrow the filter to see the rest.';
}


// T2455: the server judges the Export switch of the widget this pivot IS. On a
// record card that widget lives in the card's layout (recordTableId); in a drill
// list it is the widget the list was opened from (hostWidgetId).
const exportCtx = (wid) => ({
  recordTableId: recordOpCtxOf(wid) ?? undefined,
  hostWidgetId: hostWidgetCtxOf(wid) ?? undefined,
});

export default function PivotWidget({ config = {}, viewNav, actionWidgetId = null, widgetId = null, scopeRowIds = null, extraFilters = '', onColWidthsChange = null, onHeightChange = null, onTypeConfigChange = null, fullBleed = false }) {
  const {
    tableId, filters, rows = null, metrics = [],
    title, description = '', userTabs = [], userTabsEnabled = true, allTab = null, defaultTabId = null,
    // T1094: the dropdown half of the curated layer, absent until now.
    userDropdowns = [], userDropdownsEnabled = true,
    buttons = [],
    filterPersistence = PERSIST_REMEMBER,   // T1995: unset remembers (was reset)
  } = config;

  const pageId = useContext(PageIdContext);
  const wid = actionWidgetId || widgetId;
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { t } = useTranslation('common');

  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  // S6: per-group collapse. S7fx: the Set stores TOGGLES, not state -- the
  // effective state is startCollapsed XOR toggled, so the designer default
  // covers groups that appear later without tracking them individually.
  const startCollapsed = !!(rows && rows.group && rows.group.startCollapsed);
  const [toggled, setToggled] = useState(() => new Set());
  const isCollapsed = (k) => startCollapsed !== toggled.has(k);
  const toggleGroup = (k) => setToggled((prev) => { const n = new Set(prev); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const fetchGenRef = useRef(0);

  // T1094: the curated user-filter layer (tabs AND dropdowns) comes from the
  // shared useUserFilters + <UserFilterBar>, replacing the hand-rolled tab-only
  // merge this widget carried since T1031 -- the same migration T1036 did for
  // Chart, and for the same reason: the hand-rolled version could only ever
  // speak tabs, so the dropdown half had nowhere to land. The hook owns runtime
  // state, T270 persistence (pivot keeps its 'reset' fallback), and the
  // T1012/T1014 hidden + role gating.
  const visibleUserTabs      = useVisibleUserTabs(userTabs);
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: FULL config lists in -- a move resolved against the visible subset
  // would drop what this session cannot see. Null when the host passes no
  // writer, and the bars stay read-only.
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    userFilterWhere,
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey: wid, defaultTabId, filterPersistence,
  });

  // Aggregate WHERE: developer filter AND the curated layer -- byte-identical
  // derivation to Chart's (T1036), so the two widgets never disagree on scoping.
  // The dep is the SERIALISED filter tree, not the object: `filters` arrives as a
  // fresh literal on every parent render, so an honest dep list would rebuild the
  // string (and refetch) each time. Silencing exhaustive-deps here is safe in the
  // sense T1087 S2 warns about -- the memo reads nothing but `filters`, and the
  // key changes whenever its CONTENT does, so no stale payload can survive.
  const filtersKey = JSON.stringify(filters || {});
  const whereStr = useMemo(
    () => andWhereStrings([toWhereString(filters || null), userFilterWhere]),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [filtersKey, userFilterWhere],
  );
  const effWhere = useMemo(() => andWhereStrings([whereStr, extraFilters]), [whereStr, extraFilters]);

  // Picker option lists for the dropdown bar, keyed by field id -- from this
  // renderer's own schema fetch (useUserFilters is schema-agnostic by contract).
  // Fetched only when dropdowns are actually configured, so a pivot without them
  // makes no extra request.
  const [brFields, setBrFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!tableId || visibleUserDropdowns.length === 0) { setBrFields([]); return undefined; }
    getBrFields(tableId, pageId, wid)
      .then((r) => { if (alive) setBrFields((r && r.fields) || []); })
      .catch(() => { if (alive) setBrFields([]); });
    return () => { alive = false; };
  }, [tableId, pageId, wid, visibleUserDropdowns.length]);
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(brFields), [brFields]);

  const _scoped = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowsKey = JSON.stringify(rows || {});
  const metricsKey = JSON.stringify(metrics || []);
  const _valueMissing = (Array.isArray(metrics) ? metrics : []).some((m) => m && m.agg && m.agg !== 'count' && !m.fieldId);
  const scopeKey = _scoped ? scopeRowIds.join(',') : '';

  const reload = useCallback(() => {
    if (!tableId) { setData(null); return; }
    if (_scopeEmpty) { setData(EMPTY_DATA); return; }
    const gen = ++fetchGenRef.current;
    setErr(null);
    // T2494: a metric without its value field is not a question yet: asking the server only brought its raw 400 back.
    if (!Array.isArray(metrics) || metrics.length === 0 || _valueMissing) { setData(EMPTY_DATA); return; }

    const run = async () => {
      let rowsFieldId = rows && rows.fieldId;
      if (!rowsFieldId) {
        const fr = await getBrFields(tableId, pageId, wid);
        const fields = (fr && fr.fields) || [];
        const f = fields.find((fld) => /date/i.test(fld.uidt || ''))
               || fields.find((fld) => fld.primary)
               || fields[0];
        rowsFieldId = f ? String(f.id) : null;
        if (!rowsFieldId) return EMPTY_DATA;
      }
      const body = {
        filters: effWhere || '',
        pageId,
        widgetId: wid,
        rows: {
          fieldId: rowsFieldId,
          dateBucket: (rows && rows.dateBucket) || 'month',
          order: (rows && rows.order) || 'desc',
          includeEmpty: !!(rows && rows.includeEmpty),
          fillEmpty: !(rows && rows.fillEmpty === false),
          rangeFrom: (rows && rows.rangeFrom) || undefined,
          rangeTo: (rows && rows.rangeTo) || undefined,
          // T1095: conditions on the LINKED table behind a link rows field --
          // which linked records may appear on the axis at all.
          filter: toWhereString(rows && rows.filter) || undefined,
          // S6: optional parent group dimension (employee -> months).
          group: (rows && rows.group && rows.group.fieldId)
            ? {
                fieldId: rows.group.fieldId,
                order: (rows.group.order) || undefined,
                dir: (rows.group.dir) || undefined,
                filter: toWhereString(rows.group.filter) || undefined,
                // T1031 S17: the config names the sort metric by its stable _id;
                // the query speaks positional keys, so translate here (an id that
                // no longer matches any metric simply drops -> server falls back
                // to the first, the pre-S17 behaviour).
                metricKey: (() => {
                  const oid = rows.group.orderMetric;
                  if (!oid) return undefined;
                  const ix = (metrics || []).findIndex((mm, mi) => ((mm && mm._id) || ('mi' + mi)) === oid);
                  return ix >= 0 ? ('m' + ix) : undefined;
                })(),
              }
            : undefined,
        },
        metrics: metrics.map((m, i) => ({
          key: 'm' + i,
          label: (m && m.label) || ((m && m.agg) || 'count'),
          suffix: (m && m.suffix) || '',
          prefix: (m && m.prefix) || '',
          // T1031 S17: per-metric number format (the StatTile vocabulary).
          // Empty = inherit from the value field, as before.
          decimals: (m && m.decimals !== undefined && m.decimals !== null && m.decimals !== '') ? m.decimals : undefined,
          separator: (m && m.separator) || undefined,
          agg: (m && m.agg) || 'count',
          fieldId: (m && m.fieldId) || undefined,
          filter: toWhereString(m && m.filter) || '',
        })),
      };
      if (_scoped) body.scopeRowIds = scopeRowIds;
      lastBodyRef.current = body;   // S3: exports re-send the EXACT screen body
      // S12: publish the SAME query to the print registry (the Chart idiom),
      // so a page/widget PDF re-runs it server-side instead of skipping us.
      printStateRef.current = () => (lastBodyRef.current ? {
        viewType: 'pivot',
        tableId,
        rowsLabel: (rows && rows.fieldLabel) || '',
        title: title || '',
        body: lastBodyRef.current,
      } : null);
      return apiPost('/api/baserow/tables/' + tableId + '/pivot-aggregate', body);
    };

    run().then((res) => {
      if (gen !== fetchGenRef.current) return;
      setData(res || EMPTY_DATA);
    }).catch((e) => {
      if (gen !== fetchGenRef.current) return;
      const m = (e && typeof e.message === 'string' && e.message) ? e.message : '';
      setErr(m ? m.slice(0, 140) : 'Failed to load pivot');
      setData(EMPTY_DATA);
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tableId, effWhere, pageId, wid, rowsKey, metricsKey, scopeKey, _scopeEmpty, _scoped]);

  useEffect(() => { reload(); }, [reload]);

  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) reload();
  }, [lastEvent]);

  const { user } = useAuth();
  const lastBodyRef = useRef(null);
  const printStateRef = useRef(null);

  useEffect(() => { if (wid) return registerPrintState(wid, () => printStateRef.current && printStateRef.current()); }, [wid]);
  const canSwitch = !!(viewNav && viewNav.canSwitch);
  // S12: the export gates read EXACTLY like the table's -- the Interactions
  // toggle plus its per-role perms (canSeeByPerms), and the canonical pdf
  // object for the PDF button. The title moved out of the toolbar into the
  // shared WidgetHeader block above it (Table's layout, Table's keys).
  const _pdfCfg = pdfFromWidget(config);
  const allowExport = config.allowExport !== false && !!tableId && canSeeByPerms(config.allowExportPerms, user);
  const allowPdf = !!_pdfCfg.enabled && !!tableId && canSeeByPerms({ visibleTo: _pdfCfg.visibleTo, ownerOnly: _pdfCfg.ownerOnly }, user);
  const _tm = (config.titleMode === 'on') ? 'visible' : (config.titleMode ?? 'visible');
  const _dm = config.descriptionMode ?? 'visible';
  const hasHeader = !!((title && _tm !== 'off') || (description && _dm !== 'off'));
  const sizeCls = HEADING_SIZE[config.headingSize ?? 'sm'] ?? 'text-sm';
  const alignCls = ({ left: 'text-left', center: 'text-center', right: 'text-right' })[config.align ?? 'left'] || 'text-left';
  const hasToolbar = canSwitch || allowExport || allowPdf || hasWidgetActionButtons(buttons);

  const cats = (data && Array.isArray(data.categories)) ? data.categories : [];
  const cols = (data && Array.isArray(data.metrics)) ? data.metrics : [];
  const totals = (data && Array.isArray(data.totals)) ? data.totals : [];
  const meta = (data && data.meta) || {};   // T1086 S3: truncation was reported here all along
  const grps = (data && Array.isArray(data.groups)) ? data.groups : null;
  // S11: per-metric role visibility -- the ButtonsTab precedent (a metric is
  // a widget-authored artefact like a button, NOT a field, so E18's rule of
  // global-only role access for columns does not apply). Empty visibleTo
  // means everyone; the designer (onColWidthsChange present) always sees all.
  const _designer = !!onColWidthsChange;
  const _roles = (user && Array.isArray(user.roles)) ? user.roles : [];
  const _mVisible = (i) => {
    const vt = (Array.isArray(metrics) && metrics[i] && Array.isArray(metrics[i].visibleTo)) ? metrics[i].visibleTo : [];
    if (_designer || vt.length === 0) return true;
    return _roles.some((r) => vt.includes(r));
  };
  const vis = cols.map((m, i) => ({ m, i })).filter(({ i }) => _mVisible(i));
  const [exportBusy, setExportBusy] = useState(false);
  const { pdfBusy, doPdf, pdfPreview, closePdfPreview } = usePivotPdf({ pageId, wid, pdfCfg: _pdfCfg, title, printStateRef });   // T1986
  // S3: export the CURRENT matrix -- the exact last aggregate body plus
  // format/labels, metrics narrowed to the visible set; the endpoint reruns
  // the same aggregate server-side and streams xlsx/pdf.
  const doExport = async (fmtKind) => {
    const b0 = lastBodyRef.current;
    if (!b0 || !tableId || exportBusy) return;
    setExportBusy(true);
    const body = {
      ...b0,
      metrics: vis.map(({ i }) => (b0.metrics || [])[i]).filter(Boolean),
      format: fmtKind,
      title: title || '',
      rowsLabel: (rows && rows.fieldLabel) || '',
      filename: config.exportFilename || undefined,
      draft: isReadDraft() || undefined, ...exportCtx(b0.widgetId),
    };
    try {
      const res = await fetch(assertApiPath('/api/baserow/tables/' + tableId + '/pivot-export'), {
        method: 'POST', credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        // T1031 S14: a swallowed 403/4xx looked like a dead button (the maintainer,
        // 2026-08-17) -- surface the backend's own detail.
        let msg = 'Export failed (' + res.status + ')';
        try { const j = await res.json(); if (j && j.detail) msg = j.detail; } catch {}
        showToast(msg);
        return;
      }
      const blob = await res.blob();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      const cd = res.headers.get('Content-Disposition') || '';
      const mfn = /filename="([^"]+)"/.exec(cd);
      a.download = (mfn && mfn[1]) || ('pivot.' + fmtKind);
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    } catch { /* a failed export must not crash the widget */ }
    finally { setExportBusy(false); }
  };
  // T1031 S7: column widths. Persisted map lives in config.colWidths keyed by
  // '_rows' + each metric's stable _id (positional 'mi<i>' fallback pre-S5);
  // liveW carries the in-flight drag, mouseup persists via onColWidthsChange
  // (designer-only -- the canvas passes it only in editMode).
  const [liveW, setLiveW] = useState(null);
  // T1037: the in-flight map is mirrored in a ref so pointerup can persist
  // it WITHOUT reading it back from a setState updater. React runs updaters
  // in the render phase, so calling the parent writer from inside one
  // schedules a page-config update during render and loops (React #185).
  const liveWRef = useRef(null);
  // S8: external colWidths changes (the Reset button, another designer) drop
  // the local drag state so the widget snaps to the persisted map at once.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { liveWRef.current = null; setLiveW(null); }, [JSON.stringify(config.colWidths || null)]);
  const effW = liveW || config.colWidths || null;
  const colKey = (i) => {
    const cm = (Array.isArray(metrics) ? metrics[i] : null) || {};
    return cm._id || ('mi' + i);
  };
  const anyW = !!(effW && Object.keys(effW).length > 0);
  const wOf = (key, dflt) => (effW && effW[key]) || dflt;
  const startResize = (key) => (e) => {
    e.preventDefault(); e.stopPropagation();
    const grip = e.currentTarget;
    const th = grip.closest('th');
    const startW = th ? th.offsetWidth : 120;
    const x0 = e.clientX;
    try { grip.setPointerCapture(e.pointerId); } catch { /* no-op */ }
    const move = (ev) => {
      const w = Math.max(56, Math.round(startW + (ev.clientX - x0)));
      const next = { ...(liveWRef.current || config.colWidths || {}), [key]: w };
      liveWRef.current = next;
      setLiveW(next);
    };
    const up = (ev) => {
      try { grip.releasePointerCapture(ev.pointerId); } catch { /* no-op */ }
      grip.removeEventListener('pointermove', move);
      grip.removeEventListener('pointerup', up);
      grip.removeEventListener('pointercancel', up);
      const finalW = liveWRef.current;
      if (finalW && onColWidthsChange) onColWidthsChange(finalW);
    };
    grip.addEventListener('pointermove', move);
    grip.addEventListener('pointerup', up);
    grip.addEventListener('pointercancel', up);
  };
  // T1031 S9: report content-intrinsic rows through the SAME channel every
  // data-widget list view uses (the Kanban idiom verbatim: rAF +
  // ceil((content+chrome+MARGIN)/(ROW_HEIGHT+MARGIN)), min 4 rows).
  // chrome = root minus the scroll area (toolbar + tabs + borders, exact at
  // any render state); content = measureContentHeight (NOT scrollHeight --
  // that one is floored by clientHeight and ratchets, see useHeightCap).
  //
  // S19: report in BOTH height modes. "Fixed never reports" held only for the
  // page canvas, which wires the callback exclusively in Auto and lets the
  // layout own h in Fixed. The record-detail path does the opposite:
  // LinkedViewWidget wires onHeightChange ALWAYS and sizes the grid cell from
  // what the embedded view reports, seeding viewPxRef at 56px until it hears
  // otherwise. A silent view therefore pinned the cell at
  // ceil((8+header+56+8)/14) = 7 rows ~ 90px -- the header row and nothing
  // else -- on every (re)mount; collapsing and re-expanding a record-detail
  // section is simply the cheapest way to force that remount. The cap needs
  // no handling here: the host already clamps with min(contentRows, capRows),
  // which is the same contract Table honours (report real content, scroll
  // internally, let the host cap).
  //
  // T1096: full-bleed is the THIRD contract and it inverts the question. On a
  // full-bleed page the cell IS the viewport, so there is nothing to measure:
  // report the fill cap (this widget's top edge down to the viewport bottom,
  // the SAME number useHeightCap gives every other full-bleed widget -- two
  // answers to "how tall may it get" is exactly how they drift). The matrix
  // then scrolls inside with its sticky header for free, because the root is
  // already `h-full flex flex-col` over a `flex-1 min-h-0 overflow-auto` body.
  // Reporting content rows here instead would make the page scroll and leave
  // the header behind, and Auto/Fixed would be an inert control (T959 taught
  // that an inert toggle reads as a bug), which is why S4 hides it.
  const autoHeight = !!config.autoHeight;
  const rootRef = useRef(null);
  const scrollRef = useRef(null);
  const onHCRef = useRef(onHeightChange);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);
  // The fill cap is a viewport measurement, so it has to be recomputed when the
  // window resizes -- nothing in the deps below changes on a resize.
  const [vpTick, setVpTick] = useState(0);
  useEffect(() => {
    if (!fullBleed || typeof window === 'undefined') return;
    const on = () => setVpTick((t) => t + 1);
    window.addEventListener('resize', on);
    return () => window.removeEventListener('resize', on);
  }, [fullBleed]);
  useEffect(() => {
    const cb = onHCRef.current;
    if (!cb) return;
    const raf = requestAnimationFrame(() => {
      const root = rootRef.current, scroll = scrollRef.current;
      if (!root || !scroll) return;
      if (fullBleed) {
        const fillPx = viewportFillCapPx(root);
        cb(Math.max(4, Math.ceil((fillPx + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))), fillPx);
        return;
      }
      const chromePx = Math.max(0, root.offsetHeight - scroll.offsetHeight);
      const contentPx = measureContentHeight(scroll);
      // px goes up as arg 2 -- LinkedViewWidget.handleViewHeight prefers the
      // exact content px over re-deriving it from the row count.
      const px = contentPx + chromePx;
      cb(Math.max(4, Math.ceil((px + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))), px);
    });
    return () => cancelAnimationFrame(raf);

  }, [autoHeight, data, toggled, startCollapsed, effW, err, fullBleed, vpTick]);

  const grip = (key) => (onColWidthsChange
    ? <span onPointerDown={startResize(key)} title="Drag to resize"
        className="absolute top-0 right-0 h-full w-1.5 cursor-col-resize select-none hover:bg-accent-tint/40" style={{ touchAction: 'none' }} />
    : null);

  // S8: metric cells format from the SOURCE FIELD -- response m.format
  // carries decimals/separator/prefix/suffix straight from the number
  // field (fmtNumber is the SAME helper the grid uses, so thousand
  // separators match); config-level prefix/suffix override when set.
  // Count metrics have no format and print the bare integer as before.
  const cell = (v, m) => {
    if (v == null) return <span className="text-fg-faint">&ndash;</span>;
    const fmt = (m && m.format) || null;
    const pfx = (m && m.prefix) || (fmt && fmt.prefix) || '';
    const sfx = (m && m.suffix) || (fmt && fmt.suffix) || '';
    const num = (fmt && typeof v === 'number') ? fmtNumber(v, fmt.decimals, fmt.separator) : String(v);
    // S10 polish: affixes render through the grid's OWN renderNumberAffix
    // (the maintainer: reuse the grid cell rendering, don't restyle it here).
    return renderNumberAffix(num, pfx, sfx);
  };

  // T1058: the pivot paints its OWN surface. WidgetWrapper sets bg-surface only
  // in editMode, so in Live a widget that paints nothing sits straight on the
  // section background colour. Header, sticky label column and subtotals carried
  // bg-surface/-2 locally while the metric cells carried nothing, so on a tinted
  // section the table came out striped. Same surface the grid stands on
  // (TableGrid: rounded-xl bg-surface overflow-hidden).
  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden rounded-xl bg-surface">
      {hasHeader && (
        <div className={'px-3 py-2 border-b border-line shrink-0 ' + alignCls}>
          <WidgetHeader title={title} titleMode={_tm} titleIcon={config.titleIcon ?? null}
            description={description} descriptionMode={_dm} descriptionIcon={config.descriptionIcon ?? null}
            align={config.align ?? 'left'}
            titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + sizeCls}
            descClassName="text-xs text-fg-faint mt-0.5" />
        </div>
      )}
      {hasToolbar && (
        <div data-toolbar className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0">

          <div className="ml-auto flex items-center gap-1.5">
            {err && <span className="text-2xs text-red-500">{err}</span>}
            {/* S12: the table's OWN export controls, verbatim -- ExportMenu
                (CSV/XLSX) and the separate shared-renderer PDF action. */}
            {allowExport && cats.length > 0 && (
              <ExportMenu onExport={doExport} busy={exportBusy} />
            )}
            {allowPdf && cats.length > 0 && (
              <button
                onClick={() => { if (!pdfBusy) doPdf(); }}
                disabled={pdfBusy}
                title="Export PDF"
                className={'p-1.5 rounded-lg transition-colors ' + (
                  pdfBusy ? 'text-accent cursor-wait'
                    : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}>
                {pdfBusy ? <Loader2 size={14} className="animate-spin" /> : <Printer size={14} />}
              </button>
            )}
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
            {canSwitch && (
              <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
            )}
          </div>
        </div>
      )}
      {((visibleUserTabs.length > 0 && userTabsEnabled !== false) || (visibleUserDropdowns.length > 0 && userDropdownsEnabled !== false)) && (
        <div className="px-1 border-b border-line shrink-0">
          <UserFilterBar
            userTabs={visibleUserTabs} allTab={allTab} userDropdowns={visibleUserDropdowns}
            userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled}
            onReorderUserTabs={onReorderTabs} onReorderUserDropdowns={onReorderDropdowns}
            activeTabId={activeTabId} setActiveTabId={setActiveTabId}
            dropdownValues={dropdownValues} setDropdownValues={setDropdownValues}
            defaultDropValues={defaultDropValues} fieldOptions={userFilterFieldOptions}
            tableId={tableId} optionsCtx={{ pageId, widgetId: wid }} />
        </div>
      )}
      <div ref={scrollRef} className="flex-1 min-h-0 overflow-auto">
        {meta && meta.truncated && (
          // T1086 S3: the backend has always reported truncation and nothing
          // ever read it, so a pivot could hand back 29 of 1090 groups while
          // the footer totalled all 1090 and the screen said nothing at all.
          <div className="sticky top-0 z-30 flex items-center gap-1.5 px-2 py-1 text-2xs text-amber-500 bg-amber-500/10 border-b border-amber-500/25">
            <AlertTriangle size={12} className="shrink-0" />
            <span>
              {truncationNotice(meta, cats.length)}
            </span>
          </div>
        )}
        {!tableId ? (
          <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint m-2">Select a data source.</div>
        ) : (!Array.isArray(metrics) || metrics.length === 0) ? (
          <Hint>Add a metric in the Metrics tab.</Hint>
        ) : _valueMissing ? (
          <Hint>Choose the value field of the metric.</Hint>
        ) : data == null ? (
          <ViewState>{t('viewState.loading')}</ViewState>
        ) : cats.length === 0 ? (
          <Hint>{err || t('viewState.noData')}</Hint>
        ) : (
          <table className={'text-xs border-separate' + (anyW ? '' : ' min-w-full')}
            style={{ borderSpacing: 0, tableLayout: anyW ? 'fixed' : undefined }}>
            {anyW && (
              <colgroup>
                <col style={{ width: wOf('_rows', 180) + 'px' }} />
                {vis.map(({ m, i }) => <col key={m.key} style={{ width: wOf(colKey(i), 120) + 'px' }} />)}
              </colgroup>
            )}
            <thead>
              {/* S20: the corner cell has to outrank the metric headers (z-20)
                  and the sticky row labels (z-10), but must stay BELOW the
                  designer's selection rings -- WidgetWrapper draws them as
                  inset overlays at zIndex 25 (WCP) / 24 (multi-select). At
                  z-30 this cell painted straight over the ring's left border.
                  Nothing else in the table family climbs past 22; keep it so. */}
              <tr>
                <th className="sticky top-0 left-0 z-[21] bg-surface text-left font-semibold text-fg-2 px-2 py-1.5 border-b border-r border-line whitespace-normal break-words align-bottom relative">{(rows && rows.fieldLabel) || ''}{grip('_rows')}</th>
                {/* S11: headers WRAP like the grid's instead of truncating. */}
                {vis.map(({ m, i }) => (
                  <th key={m.key} className="sticky top-0 z-20 bg-surface text-right font-semibold text-fg-2 px-2 py-1.5 border-b border-line whitespace-normal break-words align-bottom relative">{m.label}{grip(colKey(i))}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {grps ? grps.map((g) => {
                const isCol = isCollapsed(g.key);
                // S18: the rows THIS group prints -- its own slice of the shared
                // axis (backend catIdx). Before, every group rendered the whole
                // axis, so a year group listed the other year's months at 0,0 h.
                // T1086: a non-continuous axis (text/select) now arrives SPARSE
                // instead -- the group carries its OWN labels in g.cats with data
                // aligned to them, because a "slice" of a text axis swept in
                // whatever sorted between the group's first and last label (four
                // ALFA POLSKA invoices printed under BETA at 0,00). Either shape
                // yields (label, index) pairs; no catIdx and no cats (older
                // payload) = the whole axis, as before.
                const gCats = Array.isArray(g.cats) ? g.cats : null;
                const gRows = gCats
                  ? gCats.map((c, i) => [c, i])
                  : (Array.isArray(g.catIdx) ? g.catIdx : cats.map((_c, i) => i)).map((ri) => [cats[ri], ri]);
                return (
                  <Fragment key={'g' + g.key}>
                    {/* S6: parent-group header row -- label + per-group subtotals,
                        click to collapse (a gap in one group's months is data,
                        so collapsed state is per group, session-local). */}
                    <tr className="cursor-pointer select-none" onClick={() => toggleGroup(g.key)}>
                      <td className="sticky left-0 z-10 bg-surface-2 font-semibold text-fg-2 px-2 py-1.5 border-b border-r border-line whitespace-nowrap">
                        <span className="inline-flex items-center gap-1">{isCol ? <ChevronRight size={12} className="shrink-0 text-fg-muted"/> : <ChevronDown size={12} className="shrink-0 text-fg-muted"/>}{g.label}</span>
                      </td>
                      {vis.map(({ m, i }) => (
                        <td key={m.key} className="text-right tabular-nums font-semibold bg-surface-2 px-2 py-1.5 border-b border-line whitespace-nowrap">{cell(g.subtotals && g.subtotals[i], m)}</td>
                      ))}
                    </tr>
                    {!isCol && gRows.map(([gLabel, ri], k) => (
                      <tr key={g.key + '|' + gLabel} className={k % 2 ? 'bg-surface-2/40' : undefined}>
                        <td className="sticky left-0 z-10 bg-surface font-medium text-fg-2 pl-6 pr-2 py-1 border-b border-r border-line whitespace-nowrap">{gLabel}</td>
                        {vis.map(({ m, i }) => (
                          <td key={m.key} className="text-right tabular-nums px-2 py-1 border-b border-line whitespace-nowrap">{cell(g.metrics && g.metrics[i] && g.metrics[i].data && g.metrics[i].data[ri], m)}</td>
                        ))}
                      </tr>
                    ))}
                  </Fragment>
                );
              }) : cats.map((c, ri) => (
                <tr key={c} className={ri % 2 ? 'bg-surface-2/40' : undefined}>
                  <td className="sticky left-0 z-10 bg-surface font-medium text-fg-2 px-2 py-1 border-b border-r border-line whitespace-nowrap">{c}</td>
                  {vis.map(({ m }) => (
                    <td key={m.key} className="text-right tabular-nums px-2 py-1 border-b border-line whitespace-nowrap">{cell(m.data && m.data[ri], m)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td className="sticky left-0 z-10 bg-surface font-semibold text-fg-2 px-2 py-1.5 border-t-2 border-r border-line whitespace-nowrap">&Sigma;</td>
                {vis.map(({ m, i }) => (
                  <td key={m.key} className="text-right tabular-nums font-semibold px-2 py-1.5 border-t-2 border-line whitespace-nowrap">{cell(totals[i], m)}</td>
                ))}
              </tr>
            </tfoot>
          </table>
        )}
      </div>
      {pdfPreview && (
        <PdfPreviewModal blob={pdfPreview.blob} filename={pdfPreview.filename}
          onClose={closePdfPreview} />
      )}
    </div>
  );
}
