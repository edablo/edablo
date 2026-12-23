// SPDX-License-Identifier: AGPL-3.0-or-later
// components/WidgetConfigPanel.jsx
// Bottom-docked settings panel with tabs. Replaces floating modal.
// Tabs: layout | appearance | data | filters (per widget type)

import { useState, useEffect, useRef, useMemo } from 'react';
import { readRaw, writeRaw, writeClipboardWidgets } from '../utils/storage';
import { ACCENT, DEFAULT_TABLE_TYPECONFIG } from '../constants';
import useEscapeKey from '../hooks/useEscapeKey';
import SetupWindow from './SetupWindow';
import HeightModeControl from './widgetConfig/HeightModeControl';   // T1465: calculator Auto/Fixed
import FieldEditorModal from './FieldEditorModal';
import FilterControl      from './FilterControl';
import { HelpNote } from '../help/HelpText';   // T1128 S2: the drill explains its own locked source and its additive filters
import {
  Lock, ClipboardCopy,   // T1083: the chevrons went with the rail
} from 'lucide-react';
import StatTileConfig     from '../widgets/StatTile/Config';
import ChartConfig        from '../widgets/Chart/Config';
import PivotConfig        from '../widgets/Pivot/Config';   // T1031 S2
import RouteMapConfig     from '../widgets/RouteMap/Config';   // T1233
import ScannerConfig      from '../widgets/Scanner/Config';    // T1303
import TimerConfig        from '../widgets/Timer/Config';      // T1304
import CalculatorConfig   from '../widgets/Calculator/Config'; // T1310
import WizardConfig       from '../widgets/Wizard/Config';     // T1306
import SchedulerConfig    from '../widgets/Scheduler/Config';  // T1307
import TreeConfig         from '../widgets/Tree/Config';       // T1308
import MatrixConfig       from '../widgets/Matrix/Config';     // T1309
import AlertBoardConfig   from '../widgets/AlertBoard/Config'; // T1311
import ActivityConfig    from '../widgets/Activity/Config'; // T1537
import PivotDisplayCfg    from './widgetConfig/viewDisplayCfgs/PivotDisplayCfg';   // T1031 S2
import SiblingSortCfg     from './widgetConfig/viewDisplayCfgs/SiblingSortCfg';    // T1392 tree / T1463 matrix
import PivotGroupingCfg    from './widgetConfig/viewDisplayCfgs/PivotGroupingCfg';   // T1031 S2
import { displayCfgFor } from './widgetConfig/viewDisplayCfgs';   // T1476: which panel the Display chapter opens, as a table
import { useTables, Ico, SetupGroup } from './widgetConfig/PanelPrimitives';   // T1220 S4: named groups instead of anonymous rules
import ConfirmDelete from './ConfirmDelete';
import { showToast } from '../utils/toast';
import ColumnsSection from './widgetConfig/ColumnsSection';
import { GroupingTab, SortTab } from './widgetConfig/GroupSortTabs';
import UserFiltersTab from './widgetConfig/UserFiltersTab';
import BadgeList from './widgetConfig/BadgesTab';   // T1047 S1b: badges on page sections too
import AiExtractTab from './widgetConfig/AiExtractTab';
import {
  CommonFields, TableCfg, GridCfg, SectionHeaderCfg, SectionPdfCfg, SectionUserFiltersCfg, FrameControl, ExportControl,
  VisibilityTab, ColorsTab, InteractionsTab,   // T1128: ListTableTab is gone -- the drill's own gear is the editor
  ImageDisplayCfg,   // T1476: the nine Display chapters are imported by viewDisplayCfgs/index.js now -- ImageDisplayCfg stays for the RICH map; T1749 moved the two view tabs into ViewConfigSections
} from './widgetConfig/DisplayTabs';
import ChartSortCfg from './widgetConfig/viewDisplayCfgs/ChartSortCfg';   // T1053 S2a
import ChartColorsCfg from './widgetConfig/viewDisplayCfgs/ChartColorsCfg';   // T1053 S3
import ListLevelsCfg from './widgetConfig/viewDisplayCfgs/ListLevelsCfg';   // T1130: Levels is a rail chapter, not a block in Display
import MasterDetailConfig, { mdGroupLabel } from './widgetConfig/MasterDetailConfig';   // T1421: content only -- the shell below is the one shell
import SectionVisibleWhenCfg from './widgetConfig/SectionVisibleWhenCfg';   // T1076: page sections get the condition too
import WidgetVisibleWhenCfg from './widgetConfig/WidgetVisibleWhenCfg';   // T1141 S10: and every other page widget
import ViewTabsBar from './widgetConfig/ViewTabsBar';
import TableSightNote from './widgetConfig/TableSightNote';   // T2561
import ViewConfigSections from './widgetConfig/ViewConfigSections';   // T1749: every chapter a page view has
import ChartDisplayCfg from './widgetConfig/viewDisplayCfgs/ChartDisplayCfg';   // T1777 S2: also answers the Grouping chapter
import ButtonsTab from './widgetConfig/ButtonsTab';
import { flattenForPanel, applyEnvelopePatch, tableScopedReset } from './widgetConfig/envelopeMachinery';
import { WCP_SECTIONS, NAV_AVAILABLE, NAV_DEFAULT } from './widgetConfig/navConfig';
import { presetOf } from '../widgets/presets';   // T2169
import { isNarrowViewport } from '../hooks/useNarrowViewport';
import ConfigNavRail from './widgetConfig/ConfigNavRail';   // T1083: the rail lives in one file now
import useSetupIssues from '../hooks/useSetupIssues';
// T1464: the six widgets that offer "Open record" and need a layout to honour it.
// A list rather than a config flag, because the flag (`allowOpenRecord`) exists on
// widgets that do NOT need a layout -- the table borrows the pin.
const OPEN_RECORD_WIDGETS = new Set(['timer', 'scheduler', 'tree', 'map', 'matrix', 'scanner']);   // T1276
import { PLANNED_VIEW_TYPES } from '../widgets/viewTypes';
import { levelsActive } from '../utils/levelsChain';
import { STAT_SIZE_OPTS } from '../utils/textSizes';   // T1946
import { FRAMED_BY_CANVAS } from './WidgetFrame';   // T2182: page widgets the canvas frames (border only)
import { defaultTitleMode } from '../utils/titleModeDefaults';   // T2312

// T1083: NAV_AVAILABLE / NAV_DEFAULT / WCP_SECTIONS now live in navConfig, next
// to the item registry they answer for -- MasterDetailConfig reads them too and
// cannot import from this file (this file imports IT).
// Nav items for multi-view data widgets, keyed by view.type.
// Shared items (data/filters/buttons/visibility) are always present.
const NAV_VIEW_ITEMS = {
  table:    ['columns','grouping','sort','user_filters','view_display','colors','interactions','ai_extract'],   // T1053 S11: 'format' dropped -- no nav item, no FormatTab, no render site; it never rendered
  list:     ['grouping','levels','sort','user_filters','view_display','colors','interactions','ai_extract'],   // T1130: levels is the list's own chapter
  calendar: ['sort','user_filters','view_display','colors','interactions'],
  // T1621: `sort`. The argument is NOT parity with the gallery one line down --
  // it is that the RENDERER reads the key. `Kanban/index.jsx` says in its own
  // header that card order inside a column follows `view.sort` (flattened to
  // `config.setupSort`), and `viewToFlat` (ViewRouter.jsx) sets `setupSort` from
  // `view.sort` for ANY view type, so a page envelope delivers it exactly as a
  // linked one does. Parity is the wrong argument here in both directions: the
  // linked rail got this chapter at T1605 on the same measurement, and reading
  // it as "kanban got sort because gallery has it" produces the copy-the-other-
  // rail move that T1463 and T1605 both warn against.
  // Why this is NOT the scheduler/route case below: those refuse a sort because
  // TIME and the route planner already order the same sequence, so a chapter
  // would be a second, contradicting authority. A kanban has no rival -- COLUMN
  // order is `columnOrder` (T86, per-view option ids), a different axis over a
  // different sequence, and this chapter leaves it alone (measured on screen at
  // T1605: the cards inside a column reversed, the columns did not move).
  // The generic SortTab is the right editor, so the dispatch below needs no arm:
  // it writes the ARRAY `setupSort`, which is what this renderer reads. The tree
  // and the matrix are routed away from it precisely because they do not (T1463).
  kanban: ['sort','user_filters','view_display','colors','interactions'],
  gallery: ['grouping','sort','user_filters','view_display','colors','interactions'],
  record_detail: ['view_display'],
  // T2092 (the maintainer 2026-10-30): no `chart` entry. Chart left the view types at T80 S2
  // (it is a standalone widget, NAV_AVAILABLE.chart) and has no VIEW_RENDERERS entry,
  // so a stored chart view renders "View type not available" -- a rail for it was a
  // chapter list for a view nobody can see. 2 such views exist, both on a test tenant.
  // T1031 S13b: Metrics = matrix, Display = title/description (CommonFields),
  // View display = height/reset, Interactions = the two export ops.
  // T1630: this entry has NO `user_filters` and that is NOT the T1094 gap it
  // looks like. A PAGE data widget cannot hold a pivot VIEW at all: the add
  // palette here is VIEW_TYPES (= PLANNED_VIEW_TYPES), and `pivot` lives in
  // LINKED_EXTRA_VIEW_TYPES, appended only where `extraTypes` is passed --
  // LinkedWidgetConfig and LinkedDisplayBar, both of which take their chapters
  // from VIEW_NAV, not from this map. Measured: zero pivot views exist in any
  // page config, on any tenant. On a page the pivot is the standalone WIDGET,
  // whose rail comes from NAV_AVAILABLE.pivot -- and THAT is where T1094 put
  // `user_filters`, i.e. exactly where it is read. So there is no page surface
  // missing the chapter.
  // The entry stays rather than being deleted: `NAV_VIEW_ITEMS[vt] ?? ['display']`
  // is the fallback, so removing it would give a hand-authored config (the one
  // way such a view can exist -- POST /api/page-config) a ONE-chapter rail
  // instead of five. Unreachable and harmless beats unreachable and worse.
  pivot: ['metrics','grouping','display','view_display','interactions'],
  timeline: ['user_filters','view_display','colors','interactions'],
  tree:     ['sort','user_filters','view_display','colors','interactions'],   // T1373 S1: the tree's own chapters (T1388), as a view
  scheduler: ['user_filters','view_display','colors','interactions'],   // T1373 S2: the scheduler's chapters (T1404: no sort -- lanes are the field's options, blocks sit on time)
  matrix:   ['sort','user_filters','view_display','colors','interactions'],   // T1373 S3: the matrix's chapters (T1404: sort = cards inside a cell)
  // T1373 S4: the map's chapters. NO sort on purpose -- the ROUTE PLANNER decides the order of the
  // stops, so a sort chapter would be a second, contradicting authority over the same sequence
  // (T1404 reached the same answer for the scheduler, where time does the ordering).
  route:    ['user_filters','view_display','colors','interactions'],
  // T2250: the production tree on a page. Its own settings are all in View display; the
  // user filters carry the "Status projektu" dropdown (default "W produkcji"), as on the
  // BOM tree page. No sort / colours: it draws operations, not rows.
  prodtree: ['user_filters','view_display'],
};
const NAV_DATA_SHARED = ['views','data','filters','display'];  // [E10 S4] shared tier: Data Source + Filters (baseline) + Display (title); T1080: + Views, the tab that replaced the strip above the rail
// T1141 S10 shipped `visible_when` into NAV_AVAILABLE for every page widget
// type -- but an ENVELOPED data widget never reads NAV_AVAILABLE: its rail is
// assembled here, from the shared tier + the active view's items + this one. So
// the entry landed on table/chart/pivot/grid and changed nothing: the runtime
// filter in SectionedCanvas honoured config.visibleWhen while the tab that
// writes it sat greyed out, which is the S5 situation with the halves swapped
// (there, enforcement without a control; here, a control that cannot be
// reached). Access and Visible are one pair of axes and belong in one tier.
const NAV_DATA_ACCESS  = ['buttons','visibility','visible_when'];
// [E10 S2] per-view tier header label = active view type (e.g. TABLE)
const VIEW_TYPE_LABEL = Object.fromEntries(PLANNED_VIEW_TYPES.map(v=>[v.type,v.label]));
// T2395: the setup window's name. A data widget is stored as `table` whatever view it shows,
// so a calendar's setup was headed "TABLE"; it takes the name of the view being edited.
const kindLabelOf = (widgetType, draft, viewType) => widgetType === "section_header" ? "Page section" /* T2171: not the record's */
  : (presetOf(widgetType, draft)?.label ?? ((viewType && VIEW_TYPE_LABEL[viewType]) || widgetType.replace("_", " ")));
// T2169: a flat widget's rail; a preset (Progress bar = the chart) drops the base
// type's chapters that mean nothing for it (widgets/presets.js hideChapters).
const flatNavFor = (type, cfg) => (NAV_AVAILABLE[type] ?? NAV_DEFAULT)
  .filter(id => !(presetOf(type, cfg)?.hideChapters ?? []).includes(id));


// T1048 S3: image joins the Data tab rather than View display. ImageDisplayCfg is
// the SOURCE picker (upload / link, drop zone, alt), i.e. this widget's data --
// filing it under a view would be the wrong idea, and the image widget has no
// views. Signature matches the other RICH entries ({c,ch}).
// T1801: `calendar` and `record_detail` removed. Neither is a PAGE WIDGET type
// -- neither appears in widgets/registry.js -- and `widgetType` reaches this
// panel only from `configuring.widgetType`, i.e. from a page widget's `type`.
// So both entries were unreachable, and with them the two Config panels they
// pointed at. Measured at T1778; the cost was not the dead code itself but that
// a dead PANEL looks like UI: `Calendar/Config.jsx` put "Color by" and a second
// set of date fields into the 2026-09-19 setup review, which generated two
// items of planned work for a surface no user can open.
const RICH  ={stat:StatTileConfig,chart:ChartConfig,pivot:PivotConfig,map:RouteMapConfig,scanner:ScannerConfig,timer:TimerConfig,calculator:CalculatorConfig,wizard:WizardConfig,scheduler:SchedulerConfig,tree:TreeConfig,matrix:MatrixConfig,alerts:AlertBoardConfig,activity:ActivityConfig,image:ImageDisplayCfg};
// T1031 S8: a type whose grouping is not the shared GroupingTab still lives in
// the SAME nav slot -- one place to look for grouping, whatever the widget.
// T1031 S4: keyed on editView.type FIRST, so a linked-widget pivot VIEW is
// caught too and cannot fall through to the data-widget GroupingTab.
// T1031 S13: the matrix keeps its OWN tab (Rows + Metrics), which is why it is
// not in this map.
// T1777 S2: which component answers the GROUPING chapter for a type that does
// not use the shared GroupingTab. A map, not two more rungs of the `if` ladder
// inside the dispatcher -- that ladder is on a size cap and T1776 already took
// one out of it. The chart reaches its own display component with
// `section="grouping"`, the way the pivot has always reached PivotDisplayCfg.
const GROUPING_CFG={pivot:PivotGroupingCfg, chart:(p)=><ChartDisplayCfg {...p} section="grouping"/>};
// T1778: the same shape for METRICS. It replaces an UNCONDITIONAL line that
// returned the pivot's panel for `metrics` whatever the widget was -- harmless
// only because `metrics` was in no other rail, which is a guarantee held by a
// file two directories away. Adding the chart to that rail would have silently
// handed it the pivot's editor; the map makes the pairing explicit instead.
const METRICS_CFG={pivot:(p)=><PivotDisplayCfg {...p} section="matrix"/>, chart:(p)=><ChartDisplayCfg {...p} section="metrics"/>};
const SIMPLE={table:TableCfg,grid:GridCfg};






// [E9] S3: client mirror of backend normalize_widget -- seed a v2 envelope onto a
// flat table widget so the view-tabs bar + per-view sections work. Idempotent
// (skips widgets that already have views[]); keeps w.config (Variant B).
function seedEnvelope(w){
  if(!w||(Array.isArray(w.views)&&w.views.length)) return w;
  if(w.type!=='table') return w;
  const cfg=(w.config&&typeof w.config==='object')?w.config:{};
  const initViewType=cfg._initViewType??'table';
  const VIEW_SEED_NAMES={table:'Grid',list:'List',calendar:'Calendar',chart:'Chart',record_detail:'Record Detail',kanban:'Kanban',timeline:'Timeline',gallery:'Gallery',tree:'Tree',scheduler:'Scheduler',matrix:'Matrix',route:'Route map'};
  const HOISTED=new Set(['tableId','filters','ownerOnly','visibleTo','hideForOwner','setupSort','grouping','_initViewType']);
  const permissions={};
  if('ownerOnly' in cfg) permissions.ownerOnly=cfg.ownerOnly;
  if('visibleTo' in cfg) permissions.visibleTo=cfg.visibleTo;
  if('hideForOwner' in cfg) permissions.hideForOwner=cfg.hideForOwner;
  const typeConfig = initViewType === 'table' ? { ...DEFAULT_TABLE_TYPECONFIG } : {};
  Object.keys(cfg).forEach(k=>{ if(!HOISTED.has(k)) typeConfig[k]=cfg[k]; });
  const cols=cfg.columns||{}; const order=cfg.colOrder||[];
  const isVis=(fid)=>{ const c=cols[fid]; return (c&&typeof c==='object')?(c.visible!==false):true; };
  const vf=[...order.filter(fid=>(fid in cols)&&isVis(fid)), ...Object.keys(cols).filter(fid=>!order.includes(fid)&&isVis(fid))];
  const viewId='v_'+Math.random().toString(16).slice(2,10);
  return { ...w, _v:2, type:'data',
    shared:{ databaseId:'baserow', tableId: cfg.tableId ?? null, developerFilter: cfg.filters || {logicalOperator:'and',conditions:[]}, permissions },
    views:[{ viewId, name:VIEW_SEED_NAMES[initViewType]??'View 1', type:initViewType, userFilter:{}, visibleFields:vf, sort:cfg.setupSort||[], group:cfg.grouping||[], typeConfig }],
    viewAccess:{ enabledTypes:[initViewType], defaultViewId:viewId, allowUserSwitch:false } };
}

// flattenForPanel + applyEnvelopePatch now live in ./widgetConfig/envelopeMachinery (DRY).

// T2385 (the maintainer 2026-12-15): the chart has no Colours chapter, so its rail does not show one (it sat greyed for ever)
const CHART_SECTIONS = WCP_SECTIONS.map(s => ({ ...s, items: s.items.filter(i => i !== 'colors') }));
export default function WidgetConfigPanel({widgetId,widgetType,config={},onUpdate,onClose,onRemove,onDuplicate,onUpdateLayout,embeddedTabs,isEmbedded,zIndex,disableOutsideClose,widget=null,patchWidget,editViewId:editViewIdProp=null,setEditViewId:setEditViewIdProp=null,fullBleed=false}){
  // slice 3b: a widget with a v2 envelope ('data', or transitional 'table' with
  // views[]) is edited in Views-aware mode -- the panel reads/writes the shared /
  // per-view envelope instead of the flat config. A freshly-added widget has no
  // envelope until the page config is saved + re-read, so it falls back to the
  // flat-config path.
  // editViewId: local state so ViewsManager clicks don't bubble up to
  // InterfacePage -> InterfaceCanvas -> TableGrid (expensive re-render).
  const [editViewIdLocal, setEditViewIdLocal] = useState(null);
  // [T818] Host for the Columns picker's "Edit field…". ColumnsSection cannot
  // mount FieldEditorModal itself (the modal is fixed at zIndex 9000/9001 and
  // this panel's own portal sits above it in some hosts), and mounting it here
  // covers all three widget-side pickers at once: the plain Columns tab, the
  // one inside LinkedWidgetConfig and the one DisplayTabs renders for list
  // views — they all render ColumnsSection under this panel.
  const [fieldEditorId, setFieldEditorId] = useState(null);
  const [fieldEditorTableId, setFieldEditorTableId] = useState(null);
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      const fid = Number(String(d.fieldId ?? '').replace(/^field_/, ''));
      if (!Number.isFinite(fid) || fid <= 0 || d.tableId == null) return;
      setFieldEditorTableId(d.tableId);
      setFieldEditorId(fid);
    };
    window.addEventListener('edablo:open-field-editor', fn);
    return () => window.removeEventListener('edablo:open-field-editor', fn);
  }, []);
  // Unified with the page editor when hosted by InterfacePage so switching a
  // view tab also drives the CANVAS render; falls back to local state when
  // embedded (RecordLayoutDesigner / LinkedWidgetConfig pass neither prop).
  const _usePageView = typeof setEditViewIdProp === "function";
  const editViewId = _usePageView ? editViewIdProp : editViewIdLocal;
  const setEditViewId = _usePageView ? setEditViewIdProp : setEditViewIdLocal;
  const isData = Array.isArray(widget?.views) && widget.views.length > 0 &&
    (widgetType === 'data' || widgetType === 'table');
  if (widgetType === 'data') widgetType = 'table';  // nav / label parity
  const dataViews = widget?.views ?? [];
  const editIdx   = isData ? Math.max(0, dataViews.findIndex(v => v.viewId === editViewId)) : 0;
  const editView  = isData ? (dataViews[editIdx] ?? dataViews[0] ?? null) : null;
  // T1130 S2: the Grouping tab STAYS while levels are on. T17 D-A dropped it
  // from the rail, which was defensible while the levels toggle sat two blocks
  // below the grouping rows in one tab -- the cause was on screen. Now the two
  // are separate chapters, and a tab that silently vanishes when you flip a
  // switch elsewhere is the one thing a designer cannot learn from: the rail
  // greys with no reason (ConfigNavRail passes `disabled` to HelpAnchor, which
  // MUTES the tooltip by design). So the tab is reachable and says so itself --
  // GroupingTab takes `levelsOn` and shows why it is not in force.
  const _perViewItems = isData ? (NAV_VIEW_ITEMS[editView?.type] ?? ['display']) : [];
  const _levelsOn = isData && editView?.type === 'list' && levelsActive(editView?.typeConfig?.levels);
  const navAvailable = isData ? [...NAV_DATA_SHARED,..._perViewItems,...NAV_DATA_ACCESS] : flatNavFor(widgetType, config);
  const navSections  = widgetType === 'chart' ? CHART_SECTIONS : WCP_SECTIONS;
  // T1421: one label rule for the one rail -- the active view type on a data widget, 'Cards' on master detail.
  const navGroupLabel = widgetType === 'master_detail' ? mdGroupLabel
    : (s => (s.id === 'view' && isData) ? (VIEW_TYPE_LABEL[editView?.type] || s.label) : s.label);
  const to     = useTables();
  const [draftState,setDraftState] = useState({...config});
  const draft = isData ? flattenForPanel(widget, editIdx) : draftState;
  // T1276: which chapters hold a reference to a deleted field. One request for
  // the whole panel; the dots are drawn by the rail.
  const serverIssues = useSetupIssues({ config: draft, tableId: draft?.tableId, enabled: true });
  // T1464: one issue the SERVER cannot see, because nothing is broken -- the
  // setting is simply switched on with nothing chosen. Six widgets offered
  // "Open record" whether or not a layout was picked, and the click landed on a
  // modal addressed to the designer, in front of a user who cannot reach the
  // setup. The widgets no longer show the affordance without a layout, which
  // would have made the misconfiguration INVISIBLE to the designer too -- so it
  // surfaces here instead, on the chapter that owns the switch.
  const setupIssues = useMemo(() => {
    if (draft?.allowOpenRecord === false || draft?.recordLayoutId) return serverIssues;
    if (!OPEN_RECORD_WIDGETS.has(widgetType)) return serverIssues;
    const own = { source: 'interactions', refId: 'interactions:openRecordLayout',
                  text: 'Open record is on, but no record layout is picked' };
    return { ...serverIssues, interactions: [...(serverIssues.interactions || []), own] };
  }, [serverIssues, draft?.allowOpenRecord, draft?.recordLayoutId, widgetType]);
  const [confirmDel,setConfirmDel] = useState(false);
  const [clipCopied,setClipCopied]   = useState(false);
  const [navCollapsed,setNavCollapsed] = useState(()=>readRaw('widgetNavCollapsed')==='true'||isNarrowViewport());   // T2192: a phone starts with icons only
  // T1295/T1296: mirrors the frame's own state. Owned by SetupWindow (it IS
  // geometry); read here for two reasons -- the click-away closer below, and
  // which side of the body the nav rail belongs on.
  const [frame,setFrame] = useState({railed:false,side:'left'});
  const railed = frame.railed, railSide = frame.side;
  const [activeSection,setActive]  = useState(()=>navAvailable[0]);
  // T309: frame geometry (float rect / dock width / mode) lives in the shared
  // SetupWindow shell (per-user localStorage, key setupWin:pageWidget). This
  // only seeds the very first open: centered over the canvas (sidebar-offset),
  // auto height from the nav item count -- the same numbers the old in-house
  // window used.
  const wcpDefaultRect = () => { const sbW = parseInt(getComputedStyle(document.documentElement).getPropertyValue('--sb-w')) || 56; const canvasW = window.innerWidth - sbW; const _totalItems = WCP_SECTIONS.reduce((s, g) => s + g.items.length, 0); const _autoH = 40 + 36 + WCP_SECTIONS.length * 28 + _totalItems * 36 + 40; const w = Math.round(canvasW * 0.375); const h = Math.max(420, Math.min(_autoH, window.innerHeight - 70)); return { w, h, x: sbW + Math.max(0, Math.round((canvasW - w) / 2)), y: Math.max(60, Math.min(window.innerHeight - h - 10, Math.round(window.innerHeight * 0.5 - h / 2))) }; };
  const winRef = useRef(null);   // SetupWindow frame -- outside-close containment check
  // Escape: cancel confirmDel first, then close the panel
  useEscapeKey(() => setConfirmDel(false), confirmDel);
  useEscapeKey(onClose, !confirmDel);

  // T823: switching to another widget keeps the open nav section when the new
  // widget has it too (the panel stays mounted and re-targets, so this is the
  // page-side twin of the record designer's keep-if-available rule). navAvailable
  // is already the NEW widget's list -- the effect runs after the widgetId render,
  // and a stale editViewId resolves to view 0 (editIdx clamps), not to nothing.
  useEffect(()=>{ setDraftState({...config}); setActive(s => navAvailable.includes(s) ? s : navAvailable[0]); },[widgetId]);
  useEffect(()=>{
    const h=e=>{const s=e.detail?.section; if(s&&navAvailable.includes(s))setActive(s);};
    window.addEventListener('edablo:wcp-nav',h);
    return()=>window.removeEventListener('edablo:wcp-nav',h);
  },[navAvailable.join(',')]); // eslint-disable-line
  // [E9] S3: flat table widget (no v2 envelope) -> seed one on open so the view-tabs
  // bar + per-view sections work (mirrors backend normalize_widget). Idempotent.
  useEffect(()=>{
    if(!patchWidget||!widget) return;
    if(Array.isArray(widget.views)&&widget.views.length) return;
    if(widget.type!=='table') return;
    patchWidget(seedEnvelope);
  },[widgetId]); // eslint-disable-line
  // When view type changes (e.g. Grid->Calendar) keep activeSection if still
  // available; otherwise jump to the first per-view item (usually 'display').
  useEffect(()=>{
    if(!isData) return;
    const vt = editView?.type;
    const items = NAV_VIEW_ITEMS[vt] ?? ['display'];
    const allAvail = [...NAV_DATA_SHARED,...items,...NAV_DATA_ACCESS];
    setActive(s => allAvail.includes(s) ? s : (items[0] ?? 'display'));
  },[editView?.type]); // eslint-disable-line

  useEffect(()=>{
    // T1295: a railed panel is PARKED, not open -- it exists precisely so the
    // canvas can be clicked around it. Closing it on the first such click would
    // undo the feature at its first use.
    if(disableOutsideClose||railed) return;
    function handler(e){
      if(e.target.closest("[data-portal]")) return;
      const w = winRef.current;
      if(!w || !w.contains(e.target)) onClose();
    }
    document.addEventListener("pointerdown",handler);
    return ()=>document.removeEventListener("pointerdown",handler);
  },[onClose,disableOutsideClose,railed]);

  function applyChange(p){
    if(isData){ applyEnvelopeChange(p); return; }
    const u={...draftState,...p};
    if(p.tableId!==undefined&&p.tableId!==draftState.tableId){
      u.filters=undefined;
      // Flat-config twin of the envelope path: everything keyed to the old
      // table's fields goes with it (TABLE_SCOPED_KEYS in envelopeMachinery).
      Object.assign(u, tableScopedReset(draftState, p));
    }
    setDraftState(u); onUpdate(widgetId,u);
  }
  // Route a flat tab patch back into the v2 envelope. Logic in the shared
  // envelopeMachinery module (DRY: also used by the record-layout linked widget).
  function applyEnvelopeChange(p){ if(!patchWidget) return; patchWidget(w=>applyEnvelopePatch(w, editIdx, p)); }

  function toggleNav(){
    const next=!navCollapsed;
    setNavCollapsed(next);
    writeRaw('widgetNavCollapsed', String(next));
  }

  const Rich=RICH[widgetType]; const Simple=SIMPLE[widgetType];
  function sectionContent(id){
    if(widgetType==='master_detail') return <MasterDetailConfig config={draft} onPatch={applyChange} fullBleed={fullBleed} active={id}/>;   // T1421
    if(widgetType==="view") return <ViewConfigSections active={id} c={draft} ch={applyChange} viewId={widgetId}/>;   // T1749
    if(id==="metrics" && METRICS_CFG[editView?.type ?? widgetType]) { const M=METRICS_CFG[editView?.type ?? widgetType]; return <M c={draft} ch={applyChange}/>; }
    if(id==="grouping" && GROUPING_CFG[editView?.type ?? widgetType]) { const G=GROUPING_CFG[editView?.type ?? widgetType]; return <G c={draft} ch={applyChange}/>; }
    if(id==="display") return(
      <div className="space-y-3">
        {/* T1053 S9: image joins the shared block -- widgets/Image now mounts
            WidgetHeader, so the title and description keys have a renderer. */}
        <CommonFields c={draft} ch={applyChange} sizeOpts={widgetType==="stat" ? STAT_SIZE_OPTS : undefined} titleModeDefault={defaultTitleMode(editView?.type ?? widgetType)}/>
        {/* T233: Widget height / Row height belong to the VIEW, not to the widget shell,
            so they live in the View display tab for BOTH paths -- the enveloped one
            (below) and the flat/legacy table (which now carries 'view_display' in
            NAV_AVAILABLE). Parity with LinkedWidgetConfig. Display keeps title /
            description / frame / export flag (widget-level, see ExportControl comment). */}
        {!isData && widgetType==="section_header" && <SectionHeaderCfg c={draft} ch={applyChange}/>}
        {/* T1465: the calculator reports its content height (InterfaceCanvas, same
            channel as tree and pivot), so the designer needs the switch back --
            Auto is the default because a calculator that hides its answers is not
            a smaller feature, it is the feature missing. Gated by TYPE, not shown
            everywhere: a widget that does not report height would offer a control
            writing a key nothing reads, which is the T1439 defect. */}
        {!isData && widgetType==="calculator" && (
          <SetupGroup label="Height"><HeightModeControl c={draft} ch={applyChange} defaultAuto/></SetupGroup>
        )}
        {/* T1220 S4: the two unnamed hairlines that used to separate the frame and
            the export flag become the NAMED group the record designer's stat tile
            has had since T1051 S3. Same contents, same order -- what changes is
            that the tab now reads as "title, then frame and export" in every
            widget type instead of a run of blocks divided by anonymous rules.
            T45 S3: the export flag is the per-widget `print` key (UI says Export,
            T821); section_header carries the SECTION's own flag instead
            (SectionPdfCfg, Interactions tab since T1075), so it has neither half
            of this group and the group itself is absent for it. */}
        {(() => {
          const canvasFramed = !isData && FRAMED_BY_CANVAS.has(widgetType), showFrame = (!isData && (widgetType==="stat"||widgetType==="text"||widgetType==="image")) || (isData && !fullBleed) || canvasFramed;   // T2182: canvasFramed
          const showExport = widgetType!=="section_header";
          if (!showFrame && !showExport) return null;
          return (
            <SetupGroup label="Frame and export">
              {showFrame && <FrameControl c={draft} ch={applyChange} noBg={canvasFramed}/>}
              {showExport && <ExportControl c={draft} ch={applyChange}/>}
            </SetupGroup>
          );
        })()}
      </div>
    );
    if(id==="view_display") return(
      /* T1220 S4: the first group names the SCOPE. Everything in this tab is
         stored per VIEW (envelopeMachinery.flattenForPanel reads
         view.typeConfig), while the tab next door keeps frame / background /
         export on the widget -- and nothing on screen used to say so. The record
         designer's linked widget has printed "This view: X" above the same
         controls since T678; this is the page panel saying it too. */
      <div className="space-y-3">
        <SetupGroup label={editView?.name ? `This view: ${editView.name}` : 'Appearance'}>
        {/* T1476: eighteen ternaries on one 1764-character line became a table --
            widgetConfig/viewDisplayCfgs/index.js. It carries what this comment
            used to say (T1043 S1 + T1048 S1/S2: an envelope-less chart, pivot or
            stat widget has editView null and must be caught BEFORE the per-view
            map, or it renders the TABLE config), plus why the default is spelled
            out rather than left to fall off the end. A new view type is an entry
            there now, not another branch here. */}
        {(() => {
          const { Cfg, props, fullBleed: wantsFullBleed, layout } = displayCfgFor({ isData, widgetType, viewType: editView?.type });
          return <Cfg c={draft} ch={applyChange} {...(props || {})}
            {...(wantsFullBleed ? { fullBleed } : {})}
            {...(layout ? { widgetId, onUpdateLayout } : {})}/>;
        })()}
        </SetupGroup>
      </div>
    );
    if(id==="data"){
      if(!Rich&&!Simple) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint">No data source for this widget type</div>;
      return <div className="space-y-3"><TableSightNote type={widgetType} config={draft} widget={widget}/>{Rich?<Rich c={draft} ch={applyChange}/>:Simple?<Simple c={draft} ch={applyChange} to={to} widgetId={widgetId} onUpdateLayout={onUpdateLayout} isEmbedded={isEmbedded}/>:null}</div>;
    }
    if(id==="filters"){
      if(widgetType==="stat"&&draft.multiAgg) return <p className="text-xs text-fg-faint italic px-1 py-4">Filters are not available in Multi mode. Configure filters per variable inside each source.</p>;
      // T1128 S2: the drill's Filters tab is no longer read-only. The inherited
      // half stays exactly as it was -- visible, greyed, edited on the host --
      // because a drill that quietly widened its own scope would stop explaining
      // the number it was opened from. What is new is the second half: the
      // designer may ADD conditions, which NARROW the inherited set (ListPanel
      // ANDs the two groups). "Which records made this total, but only the
      // overdue ones" is a legitimate drill, and it had no home before.
      if(isEmbedded) return (
        <div className="space-y-4">
          <div className="space-y-2">
            {/* T1051 S3: border, not fill -- bg-canvas on a canvas panel was an
                invisible background doing no work. */}
            <div className="flex items-center gap-2 px-3 py-2.5 rounded-lg border border-line">
              <Lock size={14} className="shrink-0 text-fg-faint" />
              <span className="text-xs text-fg-faint italic">Inherited — edit on the widget this list opened from</span>
            </div>
            <div className="opacity-40 pointer-events-none select-none">
              <FilterControl tableId={draft.tableId} value={draft._inheritedFilters} onChange={()=>{}} aiAssist={false}/>
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-2xs font-medium uppercase tracking-wide text-fg-faint px-1">Narrow further</div>
            <HelpNote id="drill.filters"/>
            <FilterControl tableId={draft.tableId} value={draft.filters} onChange={v=>applyChange({filters:v})}/>
          </div>
        </div>
      );
      return <FilterControl tableId={draft.tableId} value={draft.filters} onChange={v=>applyChange({filters:v})}/>;
    }
    if(id==="columns"){
      if(!draft.tableId) return <p className="text-xs text-fg-faint italic px-1 py-4">Select a table in the Data tab first.</p>;
      return <ColumnsSection c={draft} ch={applyChange} tableId={draft.tableId}/>;
    }
    if(id==="grouping")     return <GroupingTab c={draft} ch={applyChange} tableId={draft.tableId} levelsOn={_levelsOn}/>;
    // T1130 S1: the levels builder, moved out of the Display tab. Same `ch`, so
    // the flattened `levels` key still round-trips into view.typeConfig through
    // applyEnvelopePatch -- the model is untouched, only its address changed.
    if(id==="levels")       return <ListLevelsCfg c={draft} ch={applyChange}/>;
    // T1053 S2a: the chart overrides the generic SortTab, the same way the pivot
    // overrides GroupingTab above -- a chart orders CATEGORIES by label or by
    // aggregated value, not records by a list of fields.
    if(id==="sort" && widgetType==="chart") return <ChartSortCfg c={draft} ch={applyChange}/>;
    // T1392 / T1463: sibling order, never a flat sort. The generic SortTab edits an ARRAY
    // of record sorts (`setupSort`); the tree and the matrix each read ONE field plus a
    // direction (`sortFieldId` / `sortDir`), so routing them there gave a chapter that
    // saved a setting nobody reads -- the designer ordered the cards and nothing moved.
    // Both exist as a standalone widget AND as a view type (T1373 S1/S3), hence both arms.
    if(id==="sort" && ((!isData && (widgetType==="tree" || widgetType==="matrix")) || ['tree','matrix'].includes(editView?.type)))
      return <SiblingSortCfg c={draft} ch={applyChange} variant={(editView?.type ?? widgetType) === 'matrix' ? 'matrix' : 'tree'}/>;
    if(id==="sort")         return <SortTab c={draft} ch={applyChange}/>;
    // T1053 S3: the chart overrides ColorsTab rather than adding a branch inside
    // it -- ColorsTab dispatches on widgetType, which reads 'table' for a chart
    // VIEW of a data widget. Same override the pivot uses for GroupingTab.
    if(id==="colors" && widgetType==="chart") return <ChartColorsCfg c={draft} ch={applyChange}/>;
    if(id==="colors")       return <ColorsTab c={draft} ch={applyChange} widgetType={widgetType} tableId={draft.tableId}/>;
    // T1128: no `list_table` branch any more. The drill list is configured from
    // INSIDE the drill (ListPanel's gear opens this same panel embedded), which
    // writes the same `listTable` object this tab used to write. One state, one
    // editor, and the editor sits next to the thing it edits.
    // T1075: the section arms come FIRST. InteractionsTab and UserFiltersTab are
    // built for view widgets (record layouts, add actions, per-view chips) and a
    // section has none of that -- falling through to them would render the wrong
    // panel, not an empty one.
    // T1080: Views is a normal tab now -- same component, vertical, one row per
    // view with drag-reorder, duplicate, rename, hide, role visibility and the
    // "Users can switch" toggle. Only data widgets have views; everything else
    // finds the item greyed, because `views` lives in NAV_DATA_SHARED alone.
    if(id==="views") return <ViewTabsBar widget={widget} editViewId={editViewId} setEditViewId={setEditViewId} patchWidget={patchWidget} vertical showSwitchToggle/>;
    if(id==="interactions" && widgetType==="section_header") return <SectionPdfCfg c={draft} ch={applyChange}/>;
    if(id==="interactions") return <InteractionsTab c={draft} ch={applyChange} widgetType={widgetType} viewType={editView?.type} isDrill={!!isEmbedded}/>;   // T1929: isEmbedded = ListPanel (drill list) only
    if(id==="buttons")      return <ButtonsTab c={draft} ch={applyChange} tableId={draft.tableId} widgetId={widgetId} widgetType={widgetType}/>;
    // T1047 S1b: the PAGE side of the Badges tab. The renderer (SectionHeader)
    // already served both worlds; only this config site was missing, so a page
    // section could not be given badges at all. No host record here, so BadgeList
    // gets tableId=null and falls back to picking the source table directly.
    if(id==="badges")       return <BadgeList list={draft.badges ?? []} onListChange={v => applyChange({ badges: v })} tableId={null}/>;
    if(id==="user_filters" && widgetType==="section_header") return <SectionUserFiltersCfg c={draft} ch={applyChange} sectionId={widgetId}/>;
    // T1094: `editView?.type ?? widgetType` -- a FLAT widget (chart, pivot) has
    // no envelope, so editView is undefined and the tab used to learn nothing
    // about what it was configuring. Only defaultPersistenceFor reads this, and
    // with undefined it answered "remember" for two renderers that reset.
    if(id==="user_filters") return <UserFiltersTab c={draft} ch={applyChange} tableId={draft.tableId} viewType={editView?.type ?? widgetType} widgetId={widgetId}/>;
    if(id==="ai_extract"){
      // T25: the runtime "AI extract" action lives in the row context menu,
      // which only table and list views render -- other view types get a hint.
      const vt = editView?.type ?? 'table';
      if(vt!=='table' && vt!=='list')
        return <p className="text-xs text-fg-faint italic px-1 py-4">AI Extract is available on table and list views (rows expose it via their context menu).</p>;
      return <AiExtractTab c={draft} ch={applyChange} tableId={draft.tableId}/>;
    }
    if(id==="visibility")   return <VisibilityTab c={draft} ch={applyChange}/>;
    // T1076: a PAGE section's condition. Only the stat arm can apply here --
    // nothing is mounted, so `tableId=null` makes SectionVisibleWhenCfg offer the
    // table source and nothing else. The record arm reaches the same component
    // from SectionInspector with the host table filled in.
    if(id==="visible_when" && widgetType==="section_header")
      return <SectionVisibleWhenCfg header={draft} ch={applyChange} tableId={null}/>;
    // T1141 S10: every other page widget reaches the SAME axis through the
    // widget-level editor, which picks the stat arm on its own because tableId
    // is null here -- a page has nothing mounted, so "this record" is not one of
    // two answers, it is no answer. The section keeps its own component above
    // because it also owns the Hide/Collapse outcome, which a widget has no
    // header to fold into.
    if(id==="visible_when")
      return <WidgetVisibleWhenCfg config={draft} ch={applyChange} tableId={null} widgetId={widgetId}/>;
    return null;
  }

  // T1064: NO bgClass here on purpose. SetupWindow defaults to bg-canvas and the
  // record inspectors (WidgetInspector, SectionInspector) take that default, so the
  // override that used to sit below was the only reason the same setup looked
  // different depending on where it was opened from. The white SetupGroup /
  // SetupTile blocks (T1051) only read as tiles against that backdrop; on
  // bg-popover they were white on white. Dark themes disagreed the other way
  // (--canvas #141416 vs --popover #2c2d33). The panel still separates from the
  // canvas on its floatBorder + shadow-modal, exactly as the record inspector does.
  return(
    <SetupWindow
      storageKey="setupWin:pageWidget"
      defaultMode="float"
      defaultRect={wcpDefaultRect}
      zIndex={zIndex??50}
      floatBorder={"1.5px solid "+ACCENT}
      frameRef={winRef}
      onClose={onClose}
      onFrameChange={setFrame}
      /* T1421: EVERY setup gets the window's collapse-to-icons -- SetupWindow offers it only to a host
         that passes railContent, and master_detail used to pass null because its chapters lived in a second
         shell inside MasterDetailConfig. One shell now, so one answer for every widget type. */
      railContent={((expand)=>(
        <ConfigNavRail
          sections={navSections}
          available={navAvailable}
          active={activeSection}
          onSelect={(id)=>{setActive(id); expand();}}
          collapsed
          side={railSide}
          onToggleCollapse={expand}
          issues={setupIssues}
          groupLabel={navGroupLabel}
        />
      ))}
      title={
        <span className="text-xs font-semibold text-fg-muted uppercase tracking-wide">
          {kindLabelOf(widgetType, draft, isData && editView?.type)}{draft.title ? <> — {draft.title}</> : null}
        </span>
      }
      actions={<>
        {widget&&(
          <button
            onClick={()=>{
              const { id: _id, x: _x, y: _y, ...wspec } = widget;
              writeClipboardWidgets([wspec]);
              setClipCopied(true);
              setTimeout(()=>setClipCopied(false),1500);
              showToast('Widget copied — paste on another page', 'success');
            }}
            className={`flex items-center justify-center w-7 h-7 rounded-lg transition-colors ${clipCopied?'bg-success-bg text-green-500':'text-fg-faint hover:bg-accent-bg hover:text-accent'}`}
            title="Copy widget to clipboard (paste on another page)">
            <ClipboardCopy size={16}/>
          </button>
        )}
        {onDuplicate&&(
          <button onClick={()=>{onDuplicate(widgetId);onClose();}}
            className="flex items-center justify-center w-7 h-7 rounded-lg text-fg-faint hover:bg-accent-bg hover:text-accent transition-colors"
            title="Duplicate">{Ico.copy}</button>
        )}
        {onRemove&&(
          <ConfirmDelete
            variant="icon"
            armed={confirmDel}
            onArmedChange={setConfirmDel}
            label="Delete widget"
            size={16}
            className="flex items-center justify-center w-7 h-7"
            onConfirm={() => { onRemove(widgetId); onClose(); }}
          />
        )}
      </>}
    >

      {/* T1080: the ViewTabsBar strip that used to sit here is gone -- picking a
          view now happens in the Views TAB (render site below), which is the
          only selector. The maintainer's call, 2026-08-18. */}

      {/* Body: sidebar nav + content -- ONE shell for every widget type (T1421).
          master_detail's chapters come from MasterDetailConfig as content only. */}
      {/* T1296: row-reverse rather than two orderings of the same children --
          the rail and the content stay one list, and only the direction moves. */}
      <div className={"flex flex-1 overflow-hidden"+(railSide==='right'?" flex-row-reverse":"")}>

        {/* T1083: the rail itself is ConfigNavRail now -- one markup for this
            panel and for MasterDetailConfig, which used to keep a hand copy. */}
        <ConfigNavRail
          side={railSide}
          sections={navSections}
          available={navAvailable}
          active={activeSection}
          onSelect={setActive}
          collapsed={navCollapsed}
          onToggleCollapse={toggleNav}
          issues={setupIssues}
          groupLabel={navGroupLabel}
        />

        {/* Content area */}
        {/* T1776: names the chapter BODY so a probe reads it, not the rail --
            why, and the innerText trap beside it, in DOCS_weryfikacja.md. */}
        <div data-wcp-chapter={activeSection} className="flex-1 overflow-y-auto px-4 py-3 select-text min-w-0">
          {sectionContent(activeSection)}
        </div>

      </div>

      {/* Footer */}
      <div className="shrink-0 px-3 py-1 border-t border-line flex items-center justify-end">
        <span className="text-2xs text-accent capitalize">{kindLabelOf(widgetType, draft, isData && editView?.type)} &mdash; {draft.title||"—"}</span>
      </div>

      {/* [T818] Field editor opened from the Columns picker. It portals to
          document.body, so its place in this tree only decides its lifetime:
          closing the panel closes it too, which is the behaviour we want.
          Saving fires edablo:schema-changed, which ColumnsSection already listens
          for, so the column list refreshes without any prop plumbing. */}
      {fieldEditorId != null && fieldEditorTableId != null && (
        <FieldEditorModal
          tableId={fieldEditorTableId}
          fieldId={fieldEditorId}
          onClose={() => { setFieldEditorId(null); setFieldEditorTableId(null); }}
        />
      )}
    </SetupWindow>
  );
}
