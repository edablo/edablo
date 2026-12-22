// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/index.jsx
// "Chart" view renderer for multi-view ('data') widgets (Epic E11, Slice 2).
// Renders a bar chart (vertical / horizontal, grouped, stacked) from the
// server-side grouped aggregation endpoint (E11 S1):
//   POST /api/baserow/tables/{tableId}/chart-aggregate
// Self-contained on the data side (own fetch, like Miniatures/Calendar), so it
// honors scopeRowIds when hosted inside the linked-record widget and stays
// decoupled from TableGrid. Plugs into VIEW_RENDERERS keyed by view.type='chart'.
//
// config keys (view.typeConfig + shared, flattened by viewToFlat):
//   tableId, filters (developer filter -> toWhereString),
//   chartType ('bar' for S2; line/pie/donut/scatter land in S5),
//   orientation 'vertical'|'horizontal',
//   x {fieldId,dateBucket,sort,order,includeEmpty}, group {fieldId}|null,
//   y {fieldId,agg,label}, stacking 'none'|'standard'|'100',
//   legend 'left'|'right'|'top'|'bottom'|'hidden', size 'small'|'medium'|'large',
//   colors {seriesName:hex}, barColor (T1035: ungrouped-series override),
//   userDropdowns (T1036: curated dropdown layer, shared useUserFilters),
//   title/titleIcon/headingSize/align/titleMode + description(+icon,mode)
//   (T1036: shared CommonFields chrome, rendered via WidgetHeader; legacy
//   titleMode 'on' maps to 'visible').
//
// When X is unconfigured (freshly added view, before the S3 config UI) the
// renderer auto-picks a default X (first select field -> primary -> first) +
// count so a new chart shows something immediately.

import { useState, useEffect, useMemo, useCallback, useContext, useRef } from 'react';
import { BarChart2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';
// T1527: only the responsive shell is drawn here now -- every chart ELEMENT moved
// to ./chartInner.jsx with the type dispatch, so this file imports one component
// instead of sixteen.
import { ResponsiveContainer } from 'recharts';
import { apiPost } from '../../api/client';
import { registerPrintState } from '../../state/printRegistry';   // T45: publish the chart query for the page PDF
import { getBrFields } from '../../api/baserow';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PERSIST_REMEMBER } from '../../hooks/useActiveUserTab';   // T270: shared tab-persistence rules
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';   // T1012/T1014
import useUserFilters from '../../hooks/useUserFilters';   // T1036: shared curated layer (tabs + dropdowns)
import useUserFilterReorder from '../../hooks/useUserFilterReorder';   // T1015: designer in-place reorder
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';
import WidgetActionButtons, { hasWidgetActionButtons } from '../../components/WidgetActionButtons';
// chart drill list is rendered by InterfacePage via the edablo:chart-drill event (avoids an import cycle)
import UserFilterBar from '../../components/UserFilterBar';   // T1036: tabs + dropdowns, one shared bar
import WidgetHeader from '../../components/WidgetHeader';     // T1036: shared title/description chrome
import { HEADING_SIZE } from '../../utils/textSizes';
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { fmtNumber, renderNumberAffix } from '../../components/table/columnHelpers';   // T1183: the grid's OWN number rendering
import { barTone } from './progressModel';
import { autoLabelAngle, axisTopFor, axisPeak, PERCENT_AXIS } from './chartMath';   // T2396
import { buildChartRows } from './stackRows';   // T1190: stack arithmetic, guarded headlessly
import { renderChartInner } from './chartInner';   // T1527: the chart TYPE dispatch (see that file)
import { SERIES_COLORS } from '../../utils/categoricalColors';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import useReportChartHeight from './useReportChartHeight';   // T2169 S2: size the cell on a record card

// T100 D3: charts use a FIXED categorical palette, tenant-independent. [0] stays the
// brand orange as a literal (NOT var(--accent)) so recharts SVG fill resolves and a
// blue tenant's accent never collides with a blue chart category.
// T954: the list moved to utils/categoricalColors.js (SERIES_COLORS) -- same order,
// same brand-orange lead, now shared with every other categorical palette and
// subject to the tone switch. Still literal hexes, so recharts resolves them.
const PALETTE = SERIES_COLORS;
// T1035: the DEFAULT fill for a single UNGROUPED series is the tenant accent
// (the maintainer 2026-08-17), resolved to a literal hex at render time -- recharts SVG
// fill and the T45 print path both need literals, which keeps var(--accent)
// out. T100 D3's collision concern was about the multi-series palette, which
// stays SERIES_COLORS; accent is only used where nothing can collide.
const accentHex = () => {
  try {
    const v = (getComputedStyle(document.documentElement).getPropertyValue('--accent') || '').trim();
    return /^#[0-9a-fA-F]{6}$/.test(v) ? v : PALETTE[0];
  } catch { return PALETTE[0]; }
};
// T1042: long category labels used to be cut off at the LEFT edge of the chart.
// The cause is geometry, not the angle: with textAnchor='end' a rotated label
// grows up-and-LEFT from its tick, so a 20-char name reaches ~95px to the left of
// the first tick -- past the SVG edge -- while the old hardcoded height={52} only
// ever budgeted for the VERTICAL part of that reach. We measure the longest label
// instead and derive BOTH the axis height and the extra left margin from it. The
// label itself is capped with an ellipsis; the tooltip still shows the full value,
// because recharts takes the tooltip label from the raw datum, not from
// tickFormatter.
const X_LABEL_FONT = 11;
const X_LABEL_MAX_CHARS = 18;
const X_AXIS_MAX_H = 140;      // labels never eat more than this much plot height
const X_MARGIN_MAX = 120;
const Y_AXIS_DEFAULT_W = 60;   // recharts' own YAxis box, absorbs the first 60px of overhang
const Y_CAT_W_MIN = 60;
const Y_CAT_W_MAX = 180;

const truncLabel = (v) => {
  const s = String(v == null ? '' : v);
  return s.length > X_LABEL_MAX_CHARS ? s.slice(0, X_LABEL_MAX_CHARS - 1).replace(/\s+$/, '') + '\u2026' : s;
};

// One canvas for the whole app: measureText is exact where a char-count estimate
// is not (proportional font -- wide surnames vs narrow month labels).
let _measureCtx;
const labelWidth = (s) => {
  try {
    if (_measureCtx === undefined) {
      _measureCtx = document.createElement('canvas').getContext('2d');
      if (_measureCtx) {
        const ff = (getComputedStyle(document.body).fontFamily || '').trim() || 'sans-serif';
        _measureCtx.font = X_LABEL_FONT + 'px ' + ff;
      }
    }
    if (_measureCtx) return _measureCtx.measureText(s).width;
  } catch { /* no canvas -> fall through to the estimate */ }
  return s.length * (X_LABEL_FONT * 0.56);
};

// T1183: an aggregate is still a value OF the y field -- a summed price is a
// price -- so the axes and the tooltip print it the way the grid prints the
// cell. The format travels on meta.format / meta.formatY2 (see
// backend/number_format.py); null there means "nothing to inherit" (a count, a
// field with no number format) and every helper below falls through to the raw
// value rather than inventing a default.
const NUM_AXIS_W_MIN = 44;
const NUM_AXIS_W_MAX = 150;

// Axis ticks are SVG text, so the affix is part of the STRING here. The tooltip
// lives in the DOM and uses renderNumberAffix instead, which is the grid's own
// small-and-faint affix (the maintainer's rule from the pivot: reuse the grid cell
// rendering, do not restyle it per widget). NBSP, so "807 419 EUR" cannot wrap
// or be read as two ticks.
const affixStr = (numStr, prefix, suffix) =>
  (prefix ? prefix + '\u00a0' : '') + numStr + (suffix ? '\u00a0' + suffix : '');

// A tick drops the decimals when the tick VALUE is whole, so a currency axis
// reads "250 000 EUR" while the tooltip keeps the full "807 419,00 EUR". The
// tick decides, not a magic threshold: an axis that runs 0.25 .. 1.00 still
// prints its decimals, because those ticks are not whole numbers.
const makeAxisTick = (fmt) => (!fmt ? undefined : (v) => {
  const n = Number(v);
  if (!isFinite(n)) return String(v == null ? '' : v);
  return affixStr(fmtNumber(n, Number.isInteger(n) ? 0 : (fmt.decimals ?? 0), fmt.separator), fmt.prefix, fmt.suffix);
});

// T2385: in a narrow chart (a template preview, a small tile) even five category names run into
// each other. boxW = the measured width of the chart; null (not measured yet) = the old rule.
const labelsCrowd = (list, boxW) => {
  if (!boxW) return false;
  const need = list.reduce((sum, r) => sum + labelWidth(truncLabel(r && r.x)) + 8, 0);
  return need > boxW - 60;   // ~60 px go to the value axis and the margins
};

// mode: 'auto' | '0' | '45' | '90' -- the designer option from T1042 S2. 'auto'
// keeps the historic heuristic (-25 deg once the categories get dense), it just
// no longer clips.
const computeAxisGeometry = (rows, mode, boxW = null) => {
  const list = Array.isArray(rows) ? rows : [];
  let maxW = 0;
  list.forEach((r) => { const w = labelWidth(truncLabel(r && r.x)); if (w > maxW) maxW = w; });
  const angle = String(mode) === '0' ? 0
    : String(mode) === '45' ? -45
    : String(mode) === '90' ? -90
    : autoLabelAngle({ count: list.length, crowded: labelsCrowd(list, boxW), plotW: boxW ? boxW - 60 : null, lineH: X_LABEL_FONT * 1.1 });
  const rad = Math.abs(angle) * Math.PI / 180;
  const lineH = X_LABEL_FONT * 1.25;
  const height = angle === 0
    ? 24
    : Math.min(Math.ceil(maxW * Math.sin(rad) + lineH * Math.cos(rad) + 10), X_AXIS_MAX_H);
  // How far left of its own tick the label reaches -- 0 at 90 deg, which is why
  // vertical labels never clip sideways, only cost height.
  const overhang = angle === 0 ? maxW / 2 : maxW * Math.cos(rad);
  return {
    xAxis: { angle, textAnchor: angle === 0 ? 'middle' : 'end', height, tickFormatter: truncLabel },
    marginLeft: Math.min(Math.max(0, Math.ceil(overhang - Y_AXIS_DEFAULT_W)), X_MARGIN_MAX),
    // T1042 S3: horizontal bars put the categories on the Y axis, where a fixed
    // width={92} clipped exactly the same names.
    yCat: { width: Math.min(Math.max(Math.ceil(maxW) + 14, Y_CAT_W_MIN), Y_CAT_W_MAX), tickFormatter: truncLabel },
  };
};

// T1171: recharts paints the WHOLE tooltip row -- name, separator and value --
// in the SERIES colour (DefaultTooltipContent: `color: entry.color || '#000'`),
// and a series grouped by a single-select carries that option's chip hex
// (router_chart._series_color -> router_export._BR_HEX). Those are chip
// BACKGROUND colours, meant to be drawn UNDER dark text; used as ink on
// var(--surface) all 41 Baserow colours measure below AA 4.5:1, 40 of them
// below 3:1, and light-yellow lands at 1.03:1 -- invisible, which is exactly
// what the maintainer reported. (Measured on the RAW hexes the chart actually ships,
// router_export._BR_HEX, not on the white-mixed chip variant in
// utils/chipColors.js.) So the colour cue moves to a swatch painted with
// the EXACT fill hex and the text runs on interface ink, which reads in light,
// in dark and in the T209 tones. This is the shape the PDF path has had all
// along (pdf_render._chart_legend: `<i style="background:...">` + #374151 text)
// -- the browser was the outlier.
// Taking over `content` also drops recharts' default `itemSorter: 'name'`: rows
// now follow the order the <Bar>/<Line> children declare, i.e. the option order
// the stack and the legend already use, instead of an alphabetical order that
// matched neither (same class of mismatch as T1035).
const TT_BOX   = { background: 'var(--surface)', border: '1px solid var(--line)', color: 'var(--fg-2)', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontSize: 12, margin: 0, padding: 10, whiteSpace: 'nowrap' };
const TT_LABEL = { color: 'var(--fg)', fontWeight: 600, marginBottom: 4 };
const TT_LIST  = { margin: 0, padding: 0, listStyle: 'none' };
const TT_ROW   = { display: 'flex', alignItems: 'center', gap: 6, paddingTop: 3, paddingBottom: 3, color: 'var(--fg-2)' };
// borderRadius 999 = identity shape, deliberately outside the T210 radius
// slider. The 1px border keeps a pale chip visible on a white surface -- the
// swatch carries the colour now, so it may not disappear into the background.
const TT_DOT   = { width: 8, height: 8, borderRadius: 999, flex: '0 0 auto', border: '1px solid var(--line)' };
const TT_VAL   = { marginLeft: 'auto', paddingLeft: 14, color: 'var(--fg)', fontWeight: 600 };

// T1183: `fmtFor` maps a series NAME to the number format of the field behind
// it -- the two axes can aggregate different fields, so one format per tooltip
// would mislabel half its own rows.
const fmtTooltipValue = (e, fmtFor) => {
  const f = fmtFor ? fmtFor(e && e.name) : null;
  if (!f || typeof e.value !== 'number') return e.value;
  return renderNumberAffix(fmtNumber(e.value, f.decimals, f.separator), f.prefix, f.suffix);
};

function ChartTooltip({ active, payload, label, suffixFor = null, fmtFor = null }) {
  if (!active || !Array.isArray(payload)) return null;
  const rows = payload.filter((e) => e && e.type !== 'none');
  if (!rows.length) return null;
  return (
    <div style={TT_BOX}>
      {label != null && label !== '' && <div style={TT_LABEL}>{label}</div>}
      <ul style={TT_LIST}>
        {rows.map((e, i) => (
          <li key={i} style={TT_ROW}>
            <span style={{ ...TT_DOT, background: e.color || 'var(--fg-faint)' }} />
            <span>{e.name}</span>
            <span style={TT_VAL}>{fmtTooltipValue(e, fmtFor)}{suffixFor ? suffixFor(e.name) : ''}{e.unit || ''}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// recharts <Legend> props for the chart's `legend` setting (lifted out of ChartWidget, T2169).
// T1035 (found verifying, 2026-08-26): recharts' Legend defaults to
// `itemSorter: 'value'`, i.e. ALPHABETICAL by label -- so the legend read
// "(empty), A, B" while the stacked segments were drawn A, B, (empty). The
// parenthesis in "(empty)" sorts before letters, which put the bucket that
// must come LAST in front. T1035's whole point is that series follow the
// OPTION ORDER from database_selectoption, in every bar and in the legend, so
// a legend on a different order is not cosmetic: it mislabels which colour is
// which for anyone reading left to right.
// null, not undefined: defaultProps fill in for `undefined` only, and the
// selector is `itemSorter ? sortBy(flat, itemSorter) : flat` -- a falsy value
// is what keeps the payload in the order the <Bar> children declare it.
const chartLegendProps = (legend) => {
  const legendProps = ((legend === 'left' || legend === 'right')
    ? { layout: 'vertical', align: legend, verticalAlign: 'middle' }
    : { layout: 'horizontal', align: 'center', verticalAlign: legend === 'top' ? 'top' : 'bottom' });
  legendProps.itemSorter = null;
  // T1171: same trap one layer over -- DefaultLegendContent falls back to
  // `entry.color` for the label, so a chip-coloured series wrote its name in a
  // near-white ink. labelStyle wins over that fallback; the legend ICON keeps
  // the exact series colour, so the tie between label and segment survives.
  legendProps.labelStyle = { color: 'var(--fg-2)' };
  return legendProps;
};

// T2355: only bars stack. A value saved on an area or line chart (or left over
// from a chart that used to be a bar) must not turn its numbers into percentages.
const barsOnlyStacking = (c) => ((c.chartType ?? 'bar') === 'bar' ? c : { ...c, stacking: 'none' });

export default function ChartWidget({ config = {}, viewNav, actionWidgetId = null, widgetId = null, scopeRowIds = null, highlightKey = null, extraFilters = '', onTypeConfigChange = null, onHeightChange = null }) {
  const {
    tableId, filters, chartType = 'bar', orientation = 'vertical', x = null, group = null, y = null,
    stacking = 'none', legend = 'bottom', colors = {}, barColor = null,
    xLabelAngle = 'auto',   // T1042: category-label angle, 'auto' = historic heuristic
    title, titleMode = 'visible', titleIcon = null, headingSize = 'sm', align = 'left',
    description = '', descriptionMode = 'visible', descriptionIcon = null,
    userTabs = [], userTabsEnabled = true, userDropdowns = [], userDropdownsEnabled = true,
    allTab = null, defaultTabId = null,
    buttons = [],   // T787: header action buttons, same as every other page widget
    // T1995: an unset config REMEMBERS, like every renderer (was 'reset' since
    // T270). The designer can still switch a chart to 'reset'. Fallback
    // mirrored by defaultPersistenceFor() for the config switch.
    filterPersistence = PERSIST_REMEMBER,
  } = barsOnlyStacking(config);
  const clickToRecords = config.clickToRecords !== false;

  const pageId = useContext(PageIdContext);
  const wid = actionWidgetId || widgetId;
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { t } = useTranslation('common');

  const [data, setData] = useState(null);
  const [err, setErr] = useState(null), [boxW, setBoxW] = useState(null);   // boxW (T2385): measured chart width, for the x-label rule
  const fetchGenRef = useRef(0);
  const lastXRef = useRef(null);

  // T1036: the curated user-filter layer (tabs AND dropdowns) comes from the
  // shared useUserFilters + <UserFilterBar> -- same source as Table / List /
  // Kanban -- replacing Chart's former hand-rolled tab-only merge. The hook
  // owns runtime state, T270 persistence (Chart keeps its 'reset' fallback),
  // T1012/T1014 hidden+role gating and the WHERE derivation; reorder is T1015.
  const visibleUserTabs      = useVisibleUserTabs(userTabs);
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: FULL config lists in -- a move resolved against the visible subset
  // would drop what this session cannot see.
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    activeTabFilters, dropdownConditions,   // T863: structured curated layers, for the drill list
    userFilterWhere,
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey: wid, defaultTabId, filterPersistence,
  });

  // Picker option lists for the dropdown bar, keyed by field id -- from this
  // renderer's own schema fetch (useUserFilters is schema-agnostic by
  // contract). Fetched only when dropdowns are actually configured.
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

  // Structured dev + tab + dropdown merge, kept ONLY for the drill list (the
  // drill panel takes a filter TREE; the aggregate takes the WHERE string).

  const mergedFilter = useMemo(() => {
    const devConds = (filters && Array.isArray(filters.conditions)) ? filters.conditions : [];
    const groups = [];
    if (devConds.length) groups.push({ type: 'group', logicalOperator: (filters && filters.logicalOperator) || 'and', conditions: devConds });
    if (activeTabFilters && Array.isArray(activeTabFilters.conditions) && activeTabFilters.conditions.length) {
      groups.push({ type: 'group', logicalOperator: activeTabFilters.logicalOperator || 'and', conditions: activeTabFilters.conditions });
    }
    if (Array.isArray(dropdownConditions) && dropdownConditions.length) {
      groups.push({ type: 'group', logicalOperator: 'and', conditions: dropdownConditions });
    }
    if (groups.length === 0) return filters || null;
    if (groups.length === 1 && devConds.length) return filters || null;
    return { logicalOperator: 'and', conditions: groups };
  }, [JSON.stringify(filters || {}), JSON.stringify(activeTabFilters || null), JSON.stringify(dropdownConditions || [])]);
  const mergedFilterRef = useRef(mergedFilter);
  useEffect(() => { mergedFilterRef.current = mergedFilter; });
  // Aggregate WHERE: developer filter AND the curated layer (tabs + dropdowns).

  const whereStr = useMemo(
    () => andWhereStrings([toWhereString(filters || null), userFilterWhere]),
    [JSON.stringify(filters || {}), userFilterWhere],
  );
  // [B2] AND the section filter (from a filtered section on the page) into the
  // chart's WHERE. Empty extraFilters -> unchanged.
  const effWhere = useMemo(() => andWhereStrings([whereStr, extraFilters]), [whereStr, extraFilters]);

  const _scoped = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const xKey = JSON.stringify(x || {});
  const gKey = JSON.stringify(group || {});
  const yKey = JSON.stringify(y || {});
  // T1109: the link-dimension filters (conditions on the table an X / group
  // link points AT) travel as the SAME serialized tree the widget filter uses,
  // so one compiler handles both server-side. Serialized ONCE here and read by
  // all three request builders below -- reload, the PDF print state and the
  // drill. Three hand-rolled copies is precisely how a drill drifts out of step
  // with the bars it was launched from. Both are covered by xKey / gKey, which
  // already stringify the whole dimension config, so the memo deps that gate a
  // refetch pick the filter up with no extra key.
  const xDimWhere = toWhereString((x && x.filter) || null) || undefined;
  const gDimWhere = toWhereString((group && group.filter) || null) || undefined;
  const scopeKey = _scoped ? scopeRowIds.join(',') : '';

  const reload = useCallback(() => {
    if (!tableId) { setData(null); return; }
    if (_scopeEmpty) { setData({ categories: [], series: [], meta: {} }); return; }
    const gen = ++fetchGenRef.current;
    setErr(null);

    const run = async () => {
      let xFieldId = x && x.fieldId;
      if (!xFieldId) {
        const fr = await getBrFields(tableId, pageId, wid);
        const fields = (fr && fr.fields) || [];
        const f = fields.find((fld) => Array.isArray(fld.options) && fld.options.length)
               || fields.find((fld) => fld.primary)
               || fields[0];
        xFieldId = f ? String(f.id) : null;
        if (!xFieldId) return { categories: [], series: [], meta: {} };
      }
      lastXRef.current = xFieldId;
      const body = {
        filters: effWhere || '',
        pageId,
        widgetId: wid,
        x: {
          fieldId: xFieldId,
          dateBucket: (x && x.dateBucket) || undefined,
          sort: (x && x.sort) || undefined,
          order: (x && x.order) || undefined,
          includeEmpty: !!(x && x.includeEmpty),
          // T1113: Top N used to travel on the print path only, so the setting
          // did nothing on screen and the PDF came out trimmed under a widget
          // that was not -- a page and its export disagreeing about what the
          // chart IS. xKey stringifies the whole x config, so the memo below
          // already refetches when the designer changes the limit.
          limit: (x && x.limit) || undefined,
          filter: xDimWhere,
        },
        y: { fieldId: (y && y.fieldId) || undefined, agg: (y && y.agg) || 'count', label: (y && y.label) || undefined },
      };
      if (group && group.fieldId) body.group = { fieldId: group.fieldId, filter: gDimWhere };
      const y2c = config.y2;
      if (y2c && y2c.agg) body.y2 = { fieldId: y2c.fieldId || undefined, agg: y2c.agg, label: y2c.label || undefined };
      if (_scoped) body.scopeRowIds = scopeRowIds;
      if (chartType === 'scatter') body.sparse = true;   // T2396: no dot where no record is
      return apiPost('/api/baserow/tables/' + tableId + '/chart-aggregate', body);
    };

    run().then((res) => {
      if (gen !== fetchGenRef.current) return;
      setData(res || { categories: [], series: [], meta: {} });
    }).catch((e) => {
      if (gen !== fetchGenRef.current) return;
      const m = (e && typeof e.message === 'string' && e.message) ? e.message : '';
      setErr(m ? m.slice(0, 140) : 'Failed to load chart');
      setData({ categories: [], series: [], meta: {} });
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tableId, effWhere, pageId, wid, xKey, gKey, yKey, scopeKey, _scopeEmpty, _scoped, chartType === 'scatter', JSON.stringify(config.y2 || {})]);

  useEffect(() => { reload(); }, [reload]);
  useReportChartHeight(onHeightChange, chartType, data, legend, !!(title || description), err ? null : wid, config.progress?.thickness, config.progress?.legendLayout);

  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) reload();
  }, [lastEvent]);

  const canSwitch = !!(viewNav && viewNav.canSwitch);
  // T1036: shared-chrome semantics (CommonFields): 'visible' | 'tooltip' | 'off'.
  // Legacy chart configs stored 'on' (the old Show-title toggle) -> 'visible'.
  const effTitleMode = titleMode === 'on' ? 'visible' : titleMode;
  const showTitle = !!(title && effTitleMode === 'visible');
  const hasHeader = !!((title && effTitleMode !== 'off') || (description && descriptionMode !== 'off'));

  // T45: publish the chart's QUERY (never its values) so a page/section PDF can
  // redraw it server-side as SVG. The body is byte-identical to the one `reload()`
  // posts to chart-aggregate, including the resolved x field (lastXRef) when the
  // designer left it to auto-pick. Kept in a ref so the getter always sees the
  // CURRENT filter / user-tab, not a closure frozen at registration.
  const printStateRef = useRef(null);
  // T1087 S2: both drill dispatchers below are memoised WITHOUT `config` in their
  // dependency lists (deliberately -- rebuilding them on every config identity
  // change would churn the recharts click handlers), so they close over the
  // `config` of the render that created them. Nothing in those lists changes when
  // the designer edits the drill's own settings, so a second click kept shipping
  // the PRE-EDIT listTable/drillWidth and the panel reopened empty even though
  // the save had landed on disk. Reading through a ref keeps the callbacks stable
  // and the payload current.
  const configRef = useRef(config);
  configRef.current = config;
  printStateRef.current = () => {
    const xf = lastXRef.current || (x && x.fieldId);
    if (!tableId || !xf) return null;
    const body = {
      filters: effWhere || '',
      x: {
        fieldId: xf,
        dateBucket: (x && x.dateBucket) || undefined,
        sort: (x && x.sort) || undefined,
        order: (x && x.order) || undefined,
        includeEmpty: !!(x && x.includeEmpty),
        limit: (x && x.limit) || undefined,
        filter: xDimWhere,
      },
      y: { fieldId: (y && y.fieldId) || undefined, agg: (y && y.agg) || 'count', label: (y && y.label) || undefined },
    };
    if (group && group.fieldId) body.group = { fieldId: group.fieldId, filter: gDimWhere };
    if (config.y2 && config.y2.agg) body.y2 = { fieldId: config.y2.fieldId || undefined, agg: config.y2.agg, label: config.y2.label || undefined };
    if (_scoped) body.scopeRowIds = scopeRowIds;
    if (chartType === 'scatter') body.sparse = true;
    return {
      kind: 'chart', tableId, chartBody: body,
      chartType, orientation, stacking, progress: config.progress || undefined, legend,   // T2169: roles/label/sort for the paper bar
      title: showTitle ? title : '',
      // T1035: appearance for the server-side redraw -- pdf_render resolves
      // fills with the SAME precedence as colorFor (colors -> barColor ->
      // s.color -> accent -> palette). Accent travels as a literal hex because
      // the print document has no CSS vars.
      colors: colors || {},
      barColor: barColor || undefined,
      accent: accentHex(),
    };
  };
  useEffect(() => {
    if (!wid) return undefined;
    return registerPrintState(wid, () => printStateRef.current && printStateRef.current());
  }, [wid]);

  // T1172: clicking a stacked segment opens the WHOLE column, not that one
  // series (the maintainer, 2026-08-26). The chart itself already said the bar is the
  // subject -- hovering 2025 lists every series of that year -- so a click that
  // answered with one series made the same gesture mean two different things in
  // the same spot. Two requests go out on a segment click, not one: the wide set
  // the panel opens with, and the narrow set behind the chip that puts the
  // clicked series back one click away. Nothing is lost, and the direction is
  // the readable one -- from the whole to the part.
  //
  // `seg` is the SERIES object (or null for a surface with no stack: pie). Its
  // `key` may legitimately be null -- that is the "(empty)" bucket, a real
  // segment -- so "no segment" has to be the object being absent, never its key
  // being null. The group DIMENSION stays in the wide body even though
  // `drill.group` does not: it carries the group's own link filter (T1109), and
  // dropping it would let the drill return rows the bars never counted.
  const handleDrill = useCallback((entry, seg, segColor) => {
    if (!clickToRecords || !tableId) return;
    const xf = lastXRef.current || (x && x.fieldId);
    if (!xf) return;
    const e = (entry && entry.payload) ? entry.payload : entry;
    const cfg = configRef.current || {};
    const catKey = (e && e._key != null) ? e._key : null;
    const grouped = !!(group && group.fieldId);
    const body = {
      filters: effWhere || '', pageId, widgetId: wid,
      x: { fieldId: xf, dateBucket: (x && x.dateBucket) || undefined, includeEmpty: true, filter: xDimWhere },
      y: { agg: 'count' },
      drill: { category: catKey },
    };
    if (grouped) body.group = { fieldId: group.fieldId, filter: gDimWhere };
    if (_scoped) body.scopeRowIds = scopeRowIds;
    const segKey = (grouped && seg) ? (seg.key != null ? seg.key : null) : undefined;
    const narrowBody = (segKey !== undefined)
      ? { ...body, drill: { category: catKey, group: segKey } }
      : null;
    const url = '/api/baserow/tables/' + tableId + '/chart-aggregate';
    Promise.all([apiPost(url, body), narrowBody ? apiPost(url, narrowBody) : Promise.resolve(null)])
      .then(([wideRes, narrowRes]) => {
        const ids = (wideRes && wideRes.rowIds) || [];
        // A segment with nothing in it (SPM in 2025 on the maintainer's screenshot) still
        // gets its chip: [] is the honest answer to "only this series", and it
        // is the reason the ids travel instead of being recomputed from the wide
        // set, which cannot tell an empty segment from an absent one.
        const segment = narrowRes
          ? { key: segKey, label: seg.name, color: segColor || null, ids: (narrowRes.rowIds || []) }
          : null;
        window.dispatchEvent(new CustomEvent('edablo:chart-drill', { detail: { widgetId: wid, viewId: (viewNav && viewNav.currentView && (viewNav.currentView.viewId != null ? viewNav.currentView.viewId : viewNav.currentView.id)) || null, tableId, filters: mergedFilterRef.current, scopeRowIds: ids, segment, title: String((e && e.x) || 'Records'), highlightKey: (catKey != null ? catKey : null), listTable: cfg.listTable || {}, drillWidthPx: cfg.drillWidthPx, drillWidthResizable: cfg.drillWidthResizable, headerConfig: { ...cfg, size: 'small', titleMode: 'off', clickToRecords: false, userTabs: [], userDropdowns: [], filters: mergedFilterRef.current } } }));
      }).catch(() => {});
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clickToRecords, tableId, effWhere, pageId, wid, xKey, gKey, scopeKey, _scoped]);

  // T1113: a drill always shows what the reader came FROM, so on an axis trimmed
  // by Top N the background click covers the surviving categories, not every
  // category (the maintainer 2026-08-22 -- the same rule T1109's link filters already
  // follow). The request carries the surviving KEYS rather than the limit: the
  // backend computes the trim below its drill branch, so a limit sent on this
  // path would be read after the drill has already returned. Read through a ref
  // for the same reason as the callbacks above -- they are memoised without
  // `data`, and a closure would hand back the keys of an earlier render.
  const bgDrillRef = useRef(null);
  bgDrillRef.current = () => {
    if (!((x && x.limit) > 0)) return null;   // untrimmed axis: every row, no query
    const keys = (data && Array.isArray(data.categoryKeys)) ? data.categoryKeys : null;
    if (!keys) return null;
    const xf = lastXRef.current || (x && x.fieldId);
    if (!xf) return null;
    const body = {
      filters: effWhere || '', pageId, widgetId: wid,
      x: { fieldId: xf, dateBucket: (x && x.dateBucket) || undefined, includeEmpty: true, filter: xDimWhere },
      y: { agg: 'count' },
      drill: { categories: keys },
    };
    if (group && group.fieldId) body.group = { fieldId: group.fieldId, filter: gDimWhere };
    if (_scoped) body.scopeRowIds = scopeRowIds;
    return body;
  };

  // Click on chart background (not a bar) -> drill ALL records of the chart.
  const handleChartBg = useCallback((state) => {
    if (!clickToRecords || !tableId) return;
    if (state && state.activeLabel != null) return; // a category/bar click is handled by Bar.onClick
    const cfg = configRef.current || {};
    const fire = (ids) => window.dispatchEvent(new CustomEvent('edablo:chart-drill', { detail: { widgetId: wid, viewId: (viewNav && viewNav.currentView && (viewNav.currentView.viewId != null ? viewNav.currentView.viewId : viewNav.currentView.id)) || null, tableId, filters: mergedFilterRef.current, scopeRowIds: ids, title: 'All records', highlightKey: null, listTable: cfg.listTable || {}, drillWidthPx: cfg.drillWidthPx, drillWidthResizable: cfg.drillWidthResizable, headerConfig: { ...cfg, size: 'small', titleMode: 'off', clickToRecords: false, userTabs: [], userDropdowns: [], filters: mergedFilterRef.current } } }));
    const body = bgDrillRef.current && bgDrillRef.current();
    if (!body) { fire(null); return; }
    apiPost('/api/baserow/tables/' + tableId + '/chart-aggregate', body)
      .then((res) => fire((res && res.rowIds) || []))
      .catch(() => {});
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [clickToRecords, tableId, JSON.stringify(filters || {})]);

  const series = (data && Array.isArray(data.series)) ? data.series : [];
  const barLayout = orientation === 'horizontal' ? 'vertical' : 'horizontal';
  const is100 = stacking === '100';
  const stackId = stacking !== 'none' ? 'stack' : undefined;

  // T1183: 100% stacking replaces the STACKED values with percentages of the
  // bar, so there is nothing of the field left to inherit -- the '%' suffix the
  // tooltip carries is the whole truth there.
  //
  // T1190: that applies to the LEFT axis only. The second-axis series is not
  // part of the stack (it is drawn without a stackId and on its own scale), so
  // it is no longer normalised -- and therefore it must keep its own format,
  // which used to be blanked here together with the left one.
  const yFmt = is100 ? null : ((data && data.meta && data.meta.format) || null);
  const y2Fmt = (data && data.meta && data.meta.formatY2) || null;
  const rightNames = useMemo(
    () => new Set(series.filter((s) => s.axis === 'right').map((s) => s.name)),
    [series],
  );
  const fmtForSeries = useCallback(
    (name) => (rightNames.has(name) ? y2Fmt : yFmt),
    [rightNames, y2Fmt, yFmt],
  );
  const suffixForSeries = useCallback(
    (name) => ((is100 && !rightNames.has(name)) ? '%' : ''),
    [is100, rightNames],
  );

  const chartData = useMemo(
    () => buildChartRows(data, series, is100),
    [data, series, is100],
  );

  // Axis WIDTH is measured, not guessed: recharts' default 60px box fits
  // "1000000" and clips "1 000 000 EUR", and a clipped tick is a worse bug than
  // the unformatted one it replaced. Same measurement helper as the category
  // axis (T1042), at the same 11px tick size.
  const numAxis = useMemo(() => {
    const widest = (fmt, names, stacked) => {
      const tick = makeAxisTick(fmt);
      if (!tick) return null;
      const max = axisPeak(chartData, names, stacked);
      const w = Math.ceil(labelWidth(tick(axisTopFor(max)))) + 14;
      return { tickFormatter: tick, width: Math.min(NUM_AXIS_W_MAX, Math.max(NUM_AXIS_W_MIN, w)) };
    };
    const left = widest(yFmt, series.filter((s) => s.axis !== 'right').map((s) => s.name), !!stackId);
    const right = widest(y2Fmt, series.filter((s) => s.axis === 'right').map((s) => s.name));
    return {
      left: is100 ? { ...PERCENT_AXIS, width: NUM_AXIS_W_MIN } : left || {},
      right: right || {},
      // A horizontal bar chart puts the values on the X axis, whose box is the
      // chart's full width -- only the formatter travels there, never a width.
      leftX: is100 ? PERCENT_AXIS : left ? { tickFormatter: left.tickFormatter } : {},
      // Same for the second axis: sideways it stops being "the right axis" and
      // becomes the TOP X axis, which is also full-width.
      rightX: right ? { tickFormatter: right.tickFormatter } : {},
      // Pie slices label themselves with the raw value for the same reason the
      // axes did.
      leftLabel: left ? left.tickFormatter : null,
    };
  }, [chartData, series, yFmt, y2Fmt, is100, stackId]);

  // T1035 fill precedence: designer per-series override -> per-chart barColor
  // (ungrouped primary series only) -> option chip hex from the aggregate
  // (select groups, in option order) -> accent (ungrouped primary) -> palette.
  const isGrouped = !!(group && group.fieldId);
  const colorFor = (s, idx, primary = false) => {
    if (colors && colors[s.name]) return colors[s.name];
    if (primary && !isGrouped && barColor) return barColor;
    if (s.color) return chartType === 'scatter' ? barTone(s.color) : s.color;   // T2396: a pastel dot vanishes on white
    if (primary && !isGrouped) return accentHex();
    return PALETTE[idx % PALETTE.length];
  };

  const showLegend = legend !== 'hidden' && series.length > 0;
  const legendProps = chartLegendProps(legend);   // T2169: lifted out of this function, comments with it

  // One Tooltip config for all five chart types -- they shared the constants
  // before and must keep sharing them, or the fix lands on one type only.
  // T1190: '%' is per series, not per chart. Under 100% stacking the second-axis
  // series still prints its real value, so labelling it '%' would be the same
  // lie one layer up from the arithmetic.
  const tooltipProps = { isAnimationActive: false, animationDuration: 0, wrapperStyle: { zIndex: 50, pointerEvents: 'none' }, content: <ChartTooltip suffixFor={suffixForSeries} fmtFor={fmtForSeries} /> };

  const hasToolbar = canSwitch || hasWidgetActionButtons(buttons);
  // T1042: one measurement drives every axis in this widget -- height, the
  // extra left margin and the horizontal-bar Y axis width.
  const axisGeom = useMemo(() => computeAxisGeometry(chartData, xLabelAngle, boxW), [chartData, xLabelAngle, boxW]);

  const handleCatOrAll = (state) => {
    if (!clickToRecords || !tableId) return;
    if (state && state.activeLabel != null) {
      const item = chartData.find((d) => String(d.x) === String(state.activeLabel));
      if (item) { handleDrill({ _key: item._key, x: item.x }, null); return; }
    }
    handleChartBg({ activeLabel: null });
  };

  // T1527: the type dispatch lives in ./chartInner.jsx -- this function was 137 of
  // ChartWidget's 636 lines, against a cap of 636. See that module for why the list
  // of types is exported and what a new type has to touch on both sides of the stack.
  const renderInner = () => renderChartInner({
    chartType, chartData, series, y2Type: config.y2Type, axisGeom, numAxis,
    tooltipProps, legendProps, showLegend, colorFor, handleDrill, handleChartBg,
    handleCatOrAll, clickToRecords, boxW, labelWidth, stackId, barLayout, highlightKey, data, progress: config.progress, legend, colors, config,
  });

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {hasHeader && (
        <div className="px-2.5 pt-2 shrink-0">
          <WidgetHeader title={title} titleMode={effTitleMode} titleIcon={titleIcon ?? null}
            description={description} descriptionMode={descriptionMode} descriptionIcon={descriptionIcon ?? null}
            align={align} titleClassName={'font-semibold text-fg leading-tight whitespace-pre-wrap ' + (HEADING_SIZE[headingSize] ?? 'text-sm')} />
        </div>
      )}
      {hasToolbar && (
        <div data-toolbar className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0">
          <div className="ml-auto flex items-center gap-1.5">
            {err && <span className="text-2xs text-red-500">{err}</span>}
            {/* T787: buttons LEFT of the view picker (the picker owns the far
                right edge on every toolbar -- T779). */}
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
            {viewNav && viewNav.canSwitch && (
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
      <div className="flex-1 min-h-0 p-2">
        {!tableId ? (
          <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">Select a data source.</div>
        ) : data == null ? (
          <ViewState>{t('viewState.loading')}</ViewState>
        ) : chartData.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center gap-1 text-xs text-fg-faint">
            <BarChart2 size={20} strokeWidth={1.5} className="text-fg-muted" />
            {err || t('viewState.noData')}
          </div>
        ) : chartType === 'progress' ? renderInner() : (   // T2169: plain blocks size themselves -- recharts 3's container hands its child a 0x0 box
          <ResponsiveContainer width="100%" height="100%" onResize={(w) => setBoxW(Math.round(w))}>
            {renderInner()}
          </ResponsiveContainer>
        )}
      </div>

    </div>
  );
}
