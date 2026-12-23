// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/LinkedWidgetConfig.jsx
// Record-layout `linked` widget config (E1, S7c-1). The standalone linked
// widget carries its OWN v2 envelope (S7b); here the owner configures it by
// REUSING the exact WCP tab machinery -- but driven by a LOCAL envelope via a
// local apply, NOT the page envelope and NOT the WCP shell:
//   - link-field picker (config.fieldId) -> the target table is LOCKED to the
//     field's link_row_table_id; a non-removable 'Linked to this record' chip
//     replaces the free table picker.
//   - ViewTabsBar (add/rename/type/default/allowUserSwitch) on config.envelope.
//   - per-view tabs (Columns/Grouping/Sort/UserFilters/Display/Colors) reused
//     1:1 from widgetConfig, fed flattenForPanel(env, idx) + a local ch that
//     routes back through applyEnvelopePatch into config.envelope.
//
// Changing the link field resets the envelope ONLY when the new field points at
// a different target table (so field_XXXX refs from another table never leak in
// -- spec caveat); a swap between two link fields sharing one target table keeps
// the whole configuration, minus the field-scoped manual-order binding (T1232).
// Persistence is the designer's
// patchConfig (onPatch) -> single source of truth, saved on the Manager's Save.

import { useState, useMemo, useCallback } from 'react';
import { Link2, Link2Off, Columns, List, ArrowUpDown, ListFilter, Layout, LayoutDashboard, Palette, MousePointer2, Settings2, Sigma, Filter } from 'lucide-react';
import { F, FS, Toggle } from './PanelPrimitives';
import SearchableSelect from '../SearchableSelect';
import LinkMiniatureBuilder from './LinkMiniatureBuilder';
import AddLinkedOverrideCfg from './AddLinkedOverrideCfg';   // T2332
import { cardViewsOf, isInheritingPickerCard, pickerCardSourceView, resolveLinkPickerCard } from '../../utils/linkPickerCard';
import { flattenForPanel, applyEnvelopePatch } from './envelopeMachinery';
import ViewTabsBar from './ViewTabsBar';
import { NAV_LABELS } from './navConfig';   // T1044: labels live in one place
import HeightModeControl from './HeightModeControl';
import { LayoutPicker, WidthInput } from './MasterDetailConfig';
import { LINKED_EXTRA_VIEW_TYPES } from '../../widgets/viewTypes';
import { displayCfgFor } from './viewDisplayCfgs';   // T1576: one map for the Display chapter, shared with the page panel (T1476)
import ColumnsSection from './ColumnsSection';
import { GroupingTab, SortTab } from './GroupSortTabs';
import PivotDisplayCfg from './viewDisplayCfgs/PivotDisplayCfg';     // T1031 S13fx
import PivotGroupingCfg from './viewDisplayCfgs/PivotGroupingCfg';   // T1031 S13fx
import ChartSortCfg from './viewDisplayCfgs/ChartSortCfg';             // T2169 S2: the chart as a linked view
import { ChartDisplayCfg } from './DisplayTabs';
import { presetOf } from '../../widgets/presets';
import UserFiltersTab from './UserFiltersTab';
import FilterControl from '../FilterControl';
import LinkFilterModal from './LinkFilterModal';   // T1258: the SAME picker-filter editor the column popover and the field widget mount
import { useAuth } from '../../context/AuthContext';
import { CommonFields, CalendarDisplayCfg, ListDisplayCfg, KanbanDisplayCfg, GalleryDisplayCfg, TimelineDisplayCfg, RecordDetailDisplayCfg, ColorsTab, InteractionsTab, OpRow } from './DisplayTabs';
import ListLevelsCfg from './viewDisplayCfgs/ListLevelsCfg';   // T1130: same chapter as the page panel
import { levelsActive } from '../../utils/levelsChain';
import { HelpTip, HelpNote } from '../../help/HelpText';               // T1112: shared help registry
import { defaultTitleMode } from '../../utils/titleModeDefaults';   // T2312
import { canBuild } from '../../utils/roles';   // T2416

const SCHEMA_VERSION = 2;
// T750: names must match VIEW_TYPES labels -- `list` is labelled "Cards" there
// (the card renderer), and seeding it as "List" is exactly how a reseeded
// envelope ended up announcing "This view: List" on a widget that was rendering
// cards. Same word, two meanings; the seed now says what the type is.
const _LINKED_SEED_NAMES = { table: 'Linked', list: 'Cards', chart: 'Chart', calendar: 'Calendar', kanban: 'Kanban', timeline: 'Timeline', gallery: 'Gallery', record_detail: 'Detail', master_detail: 'Master detail' };
function seedEnvelope(relatedTableId, defaultViewType = 'table') {
  const vt = defaultViewType || 'table';
  const viewId = 'default';
  return {
    _v: SCHEMA_VERSION, type: 'data',
    shared: { databaseId: 'baserow', tableId: relatedTableId, developerFilter: { logicalOperator: 'and', conditions: [] }, permissions: {} },
    views: [{ viewId, name: _LINKED_SEED_NAMES[vt] ?? 'Linked', type: vt, userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: vt === 'table' ? { allowUserSearch: true } : {} }],
    viewAccess: { enabledTypes: [vt], defaultViewId: viewId, allowUserSwitch: false },
  };
}

// T1232: the ONE part of an envelope scoped to the link FIELD rather than to
// the target table. A manual-order registry entry of kind 'list' carries a
// linkFieldId, and InteractionsTab only offers entries whose linkFieldId
// matches the widget's field -- so after a same-table field swap the stored
// manualOrderId points at an order belonging to the previous field, and the
// picker would show a binding it cannot even list. Everything else in the
// envelope references field_XXXX of the TARGET table, which the swap does not
// change. Returns the same object when there was nothing to strip, so a
// no-op swap does not churn the designer's config identity.
function dropManualOrderBindings(env) {
  if (!env || !Array.isArray(env.views)) return env;
  let touched = false;
  const views = env.views.map((v) => {
    const tc = v && v.typeConfig;
    if (!tc || (tc.manualOrderId === undefined && tc.manualOrderFieldId === undefined && tc.manualOrderKind === undefined)) return v;
    const rest = { ...tc };
    delete rest.manualOrderId; delete rest.manualOrderFieldId; delete rest.manualOrderKind;
    touched = true;
    return { ...v, typeConfig: rest };
  });
  return touched ? { ...env, views } : env;
}

const VIEW_NAV = {
  table:         ['columns', 'grouping', 'sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  list:          ['grouping', 'levels', 'sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],   // T1130: levels, S5 parity with the page panel
  // T273: calendar gains sort (per-day event order), user_filters (parity with
  // the page-level WCP, which had it all along) and interactions.
  calendar:      ['sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  // T1605: user_filters. The renderer has read userTabs / allTab / defaultTabId
  // since T1012 and the page rail has offered the chapter all along; only the
  // linked rail never listed it, so the layer worked at runtime while its editor
  // was unreachable inside a record. Same shape as T1094's pivot on the page.
  // T1605 follow-up: `sort` too, and the hypothesis it was held back for turns
  // out to be false. "A kanban column takes its order from somewhere else, the
  // way the scheduler takes it from time" is true of the COLUMNS and irrelevant
  // to the chapter: column order is `columnOrder` (T86, per-view option ids,
  // defaulting to the field's own option order), a different axis with its own
  // authority. What `sort` governs here is the order of CARDS INSIDE a column,
  // which Kanban's own header states it follows (view.sort -> config.setupSort)
  // and which nothing else decides. The linked envelope delivers it: viewToFlat
  // sets `setupSort` from `view.sort` for ANY view type (ViewRouter.jsx:105), and
  // that is the same path the linked renderer uses -- which is the criterion this
  // ticket set ("confirm the key is read IN A LINKED ENVELOPE, and only then add
  // the chapter"), not parity with the page rail.
  // ⚠ The PAGE rail still lacks kanban.sort (WidgetConfigPanel.jsx) -- that is a
  // page-side question, tracked as T1621, and not a reason to keep a chapter the
  // renderer honours out of THIS rail. Gallery, a card grid of the
  // same shape, has offered sort on both rails all along.
  kanban:        ['sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  // T1605: user_filters AND sort. Both are read by the renderer and both are on
  // the page rail for this same view type -- the linked rail was simply behind
  // its own twin, which is the whole class this ticket collects.
  gallery:       ['sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  // T1605: user_filters -- read by the renderer (T1585 gave it EMPTY_LIST
  // defaults), offered on the page rail, missing here only.
  timeline:      ['user_filters', 'display', 'view_display', 'colors', 'interactions'],
  // T1031 S13fx: matrix config lives in view_display + grouping; the two
  // export ops in interactions. No columns/sort -- the axes ARE the config.
  // T1605: user_filters. T1094 found exactly this on the PAGE side -- the pivot
  // had mounted the tab bar since T1031 and no availability entry listed the tab,
  // so the layer worked at runtime and its only editor sat greyed. The linked
  // rail kept the same hole for another ticket.
  pivot:         ['metrics', 'grouping', 'user_filters', 'display', 'view_display', 'interactions'],
  // T2169 S2: the chart as a linked view (the Progress bar's record-card home). Same
  // chapters as the page rail's chart minus data/filters, which the link supplies.
  chart:         ['metrics', 'grouping', 'sort', 'user_filters', 'display', 'view_display', 'interactions'],
  record_detail: ['display', 'view_display'],
  // T962: no 'columns' (the left list is cards); grouping/sort/user_filters/
  // colors/interactions all address that list, view_display carries the shell
  // keys + the card look.
  master_detail: ['grouping', 'sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  // T1576: the four view types the linked picker has offered since T1373 and this
  // map never knew. `VIEW_NAV[viewType] || ['display']` gave each of them a rail
  // with ONE chapter, so a designer could pick a Tree or a Scheduler inside a
  // record and then configure nothing about it -- no colours, no user filters, no
  // interactions, even though all three work at runtime.
  //
  // The lists are NOT NAV_AVAILABLE copied across. That would be the T1463 class
  // written by hand: a widget on a page owns its data source, a linked view takes
  // it from the host's link, so `data` / `filters` / `visibility` have no meaning
  // here. What each entry contains was checked in the RENDERER: every one of the
  // four reads `colorRules`, reads the user-filter tabs, and opens a record --
  // measured, not inferred from the page-side twin.
  //
  // SORT is where they differ, and the difference is the same one the page rail
  // already makes, for the same reasons: the tree sorts SIBLINGS (T1392) and the
  // matrix orders the cards inside a cell (T1404), so both read a sort. The
  // scheduler puts blocks on TIME and the route map hands the order to the route
  // planner, so a sort chapter there would be a second, contradicting authority
  // over the same sequence -- absent on purpose, not missing.
  //
  // No `columns` for any of the four (none of them draws a column set), and no
  // `levels` (that is the list's own chapter).
  tree:      ['sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  scheduler: ['user_filters', 'display', 'view_display', 'colors', 'interactions'],
  matrix:    ['sort', 'user_filters', 'display', 'view_display', 'colors', 'interactions'],
  route:     ['user_filters', 'display', 'view_display', 'colors', 'interactions'],
  // T2243: the production tree. Everything it has is in View display (structure,
  // operations, layout); it has no rows to sort or colour and no user filters in v1.
  prodtree:  ['user_filters', 'display', 'view_display'],   // T2250: the renderer reads user filters now (same keys on a page)
};

// T1031 S13fx: the pivot's own grouping panel -- and, since T2169 S2, the chart's
// sections below -- read c.tableId, which a linked envelope does not carry, so the
// call sites inject the related table (read-only spread, the cfgs never write tableId).
// T2169 S2: the chart as a linked view answers Metrics / Grouping / Sort with its
// own sections, and a preset (the Progress bar) drops the chapters it has no use
// for -- widgets/presets.js.
const CHART_CHAPTERS = {
  metrics:  (c, ch) => <ChartDisplayCfg c={c} ch={ch} section="metrics" />,
  grouping: (c, ch) => <ChartDisplayCfg c={c} ch={ch} section="grouping" />,
  sort:     (c, ch) => <ChartSortCfg c={c} ch={ch} />,
};
const linkedNavItems = (viewType, draft) => (VIEW_NAV[viewType] || ['display'])
  .filter(id => !(viewType === 'chart' && (presetOf('chart', draft)?.hideChapters ?? []).includes(id)));

// T273: exported so WidgetInspector's nav rail can grey out the sections the
// ACTIVE linked view type does not have (the rail used to be a static
// per-widget-type list, so a calendar view showed clickable sort/grouping/
// interactions that silently fell back to Display).
export { VIEW_NAV as LINKED_VIEW_NAV };

// T962: shell settings of the master-detail view. The view's typeConfig
// doubles as the LEFT list's config (ListDisplayCfg renders the card look
// below this block), plus these three shell-only keys read by
// widgets/LinkedMasterDetail.jsx. LayoutPicker keeps the T927/T913 semantics
// (no default fallback -- nothing picked, nothing renders) and the T935
// three-state loading guard for free.
function MasterDetailShellCfg({ c, ch, tableId }) {
  const openLayouts = () => window.dispatchEvent(
    new CustomEvent('edablo:open-record-layouts', { detail: { tableId, initialKind: 'layouts' } }));
  return (
    <div className="space-y-3">
      <F label="Record layout (right pane)"
        aux={<button type="button" onClick={openLayouts} title="Manage layouts"
          className="text-fg-faint hover:text-fg-2"><Settings2 size={14} /></button>}>
        <LayoutPicker tableId={tableId} value={c.recordLayoutId} onChange={(v) => ch({ recordLayoutId: v })} />
        <HelpNote id="masterDetail.recordLayout" />
      </F>
      <F label={<>List width (px)<HelpTip id="masterDetail.listWidth" params={{ dflt: 300 }} /></>}>
        <WidthInput value={c.listWidth} onCommit={(n) => ch({ listWidth: n })} min={200} max={800} def={300} />
      </F>
      {/* T962 verify feedback (the maintainer 2026-08-10): a height MODE, not a bare px
          field. Auto (default) takes the shell's height FROM the right pane's
          record layout; Fixed keeps heightCap px, set by dragging the widget's
          bottom edge in the composer -- same knob as every list-like linked
          view (InterfaceCanvas linked south-drag writes heightCap+
          autoHeight:false). */}
      <HeightModeControl c={c} ch={ch} defaultAuto />
      <p className="text-xs text-fg-faint -mt-1">Auto: the shell is as tall as the record layout on the right; the list adapts and scrolls inside it. Fixed: drag the widget's bottom edge to set the height; both panes scroll inside.</p>
    </div>
  );
}
// T1044: icons only. The labels come from navConfig at RENDER time, not here --
// this module sits inside an import cycle (navAvailability -> LinkedWidgetConfig
// -> PivotDisplayCfg -> ... -> back), and a module-level read of an imported
// const can land before that module has initialised, which would silently
// produce undefined labels. Reading inside the render is always safe.
const NAV_META = {
  columns:      { icon: Columns },
  metrics:      { icon: Sigma },
  grouping:     { icon: List },
  sort:         { icon: ArrowUpDown },
  user_filters: { icon: ListFilter },
  display:      { icon: Layout },
  view_display: { icon: LayoutDashboard },
  colors:       { icon: Palette },
  interactions: { icon: MousePointer2 },
};

// T2332: lifted out of LinkedWidgetConfig's link-picker section unchanged -- it
// reads exactly four things (config, env, the target table, onPatch) and nothing
// reads it back, and the host function was at its size cap.
function PickerCardCfg({ config, env, relatedTableId, onPatch }) {
    // T1259 S2: the picker card and the widget's own card view are the same
    // shape over the same table, so the picker INHERITS that card unless the
    // designer takes it over. One resolver (utils/linkPickerCard) serves this
    // preview and the runtime picker, so they cannot disagree.
    const pickerCfg = { ...config, envelope: env };
    const cardViews = cardViewsOf(env);
    const inheriting = isInheritingPickerCard(pickerCfg);
    const srcView = pickerCardSourceView(pickerCfg);
    const resolved = resolveLinkPickerCard(pickerCfg) ?? {};
    if (!cardViews.length) {
      return <LinkMiniatureBuilder tableId={relatedTableId} value={config?.linkMiniatureConfig}
        onChange={mc => onPatch({ linkMiniatureConfig: mc })} />;
    }
    return (
      <>
        <F label="Picker card">
          <FS value={inheriting ? 'view' : 'custom'}
            onChange={v => onPatch(v === 'view'
              ? { linkPickerCardFrom: srcView?.viewId, linkMiniatureConfig: undefined }
              : { linkPickerCardFrom: undefined, linkMiniatureConfig: resolved })}
            options={[{ value: 'view', label: 'From view' }, { value: 'custom', label: 'Custom' }]} />
        </F>
        {inheriting && cardViews.length > 1 && (
          <F label="From view">
            <SearchableSelect value={String(srcView?.viewId ?? '')}
              onChange={v => onPatch({ linkPickerCardFrom: v || undefined })}
              options={cardViews.map(v => ({ value: String(v.viewId), label: v.name }))} />
          </F>
        )}
        {inheriting && (
          <p className="text-2xs text-fg-faint px-0.5 leading-snug">
            Same card as view &laquo;{srcView?.name}&raquo; -- edit the fields in that view's Display. Switch to Custom to give the picker its own.
          </p>
        )}
        <LinkMiniatureBuilder tableId={relatedTableId} value={inheriting ? resolved : config?.linkMiniatureConfig}
          editable={!inheriting} onChange={mc => onPatch({ linkMiniatureConfig: mc })} />
      </>
    );
}

export default function LinkedWidgetConfig({ config = {}, schemaMap = {}, linkFieldOpts = [], onPatch, section = 'all', activeTab: extTab = null, editViewId: extViewId = null, onSelectEditView = null, parentTableId = null }) {
  // Related rows come from a link field on this record, or from a two-hop
  // lookup-of-link (T134) auto-detected by the field's lookup_link tag -- no
  // toggle. Target table = the link's link_row_table_id, or the lookup's
  // lookup_link_target_table_id (both set by list_fields).
  const fieldId = config?.fieldId ?? '';
  const field = schemaMap?.[fieldId] ?? null;
  const isLookupLink = field?.lookup_link === true;
  const relatedTableId = field?.link_row_table_id ?? field?.lookup_link_target_table_id ?? null;
  // T1258: the picker filter for THIS widget. Stored on the widget's ROOT config
  // because that is where the server looks (permissions_linkfilter._link_filter_local
  // reads widgets[<wid>].config.linkFilter) -- deliberately NOT through the
  // per-view `ch`, which writes into the active view's typeConfig and would put
  // the key somewhere nothing reads.
  const [linkFilterOpen, setLinkFilterOpen] = useState(false);
  const _lf = config?.linkFilter;
  const hasLinkFilter = !!(_lf && Array.isArray(_lf.conditions) && _lf.conditions.length);
  const linkFilterCount = hasLinkFilter ? _lf.conditions.length : 0;
  // T74: "AI suggest" enable is owner-only (cost control); real role.
  const { user } = useAuth();
  const mayBuild = canBuild(user);   // T2416: owner or designer (AI suggest is a builder setting)

  // Effective envelope: the persisted one if it matches the locked target
  // table, else a fresh default seeded for that table.
  const env = useMemo(() => {
    const e = config?.envelope;
    if (e && typeof e === 'object' && Array.isArray(e.views) && e.views.length) {
      if (e.shared?.tableId === relatedTableId) return e;
      // T678 bugfix: LinkedDisplayBar used to seed envelopes with tableId null
      // (it did not know the link target), and such envelopes are already
      // persisted in saved layouts. ADOPT the locked target instead of silently
      // discarding -- the old reject-and-reseed path made "This view" fall back
      // to the seed and wiped the freshly added view on the first per-view edit.
      // A NON-null mismatch still resets: that means the link field changed to
      // another table (onChangeField clears the envelope; this is the backstop
      // so foreign field_XXXX refs never leak in).
      if (e.shared?.tableId == null && relatedTableId != null) {
        return { ...e, shared: { ...(e.shared ?? {}), tableId: relatedTableId } };
      }
    }
    return relatedTableId != null ? seedEnvelope(relatedTableId, config?.defaultViewType) : null;
  }, [config?.envelope, config?.defaultViewType, relatedTableId]);

  const views = env?.views ?? [];
  const [_editViewId, setEditViewId] = useState(null);
  const editViewId = extViewId ?? _editViewId;
  const editIdx = Math.max(0, views.findIndex((v) => v.viewId === editViewId));
  const editView = views[editIdx] ?? views[0] ?? null;
  const viewType = editView?.type || 'table';

  const patchEnvelope = useCallback((fn) => {
    if (!env) return;
    const next = typeof fn === 'function' ? fn(env) : fn;
    onPatch({ envelope: next });
  }, [env, onPatch]);

  const ch = useCallback((p) => {
    patchEnvelope((w) => applyEnvelopePatch(w, editIdx, p));
  }, [patchEnvelope, editIdx]);

  const draft = useMemo(() => (env ? flattenForPanel(env, editIdx) : {}), [env, editIdx]);

  // T1232: swapping the link field used to wipe the envelope unconditionally --
  // columns, sort, view names, colours, the lot. The reset exists so field_XXXX
  // refs from ANOTHER table can never leak in (the caveat at the top of this
  // file), and that risk is precisely "the target table changed". A host table
  // can carry two link fields pointing at the SAME table (Parents / Children ->
  // People); swapping between them keeps every ref valid, and the T678 backstop
  // in the `env` memo above would already have kept such an envelope -- this
  // line was the only thing destroying it. So compare targets, and clear only
  // on a real change. Unknown target on either side (schema not loaded, empty
  // pick) keeps the old, safe behaviour.
  const onChangeField = (v) => {
    const nextField = schemaMap?.[v] ?? null;
    const nextTableId = nextField?.link_row_table_id ?? nextField?.lookup_link_target_table_id ?? null;
    const sameTable = relatedTableId != null && nextTableId != null
      && Number(nextTableId) === Number(relatedTableId);
    if (!sameTable) { onPatch({ fieldId: v, envelope: undefined }); return; }
    const kept = config?.envelope;
    onPatch(kept ? { fieldId: v, envelope: dropManualOrderBindings(kept) } : { fieldId: v });
  };

  // T1130 S2: Grouping stays in the rail while levels are on and explains
  // itself inside the tab -- see the long note at the same spot in
  // WidgetConfigPanel. T17 D-A removed the tab here too; both rails change
  // together or the record designer keeps the silent version.
  const _levelsOn = viewType === 'list' && levelsActive(draft?.levels);
  const navItems = linkedNavItems(viewType, draft);
  const [tab, setTab] = useState('columns');
  const resolvedTab = extTab != null ? extTab : tab;
  const activeTab = navItems.includes(resolvedTab) ? resolvedTab : navItems[0];

  function tabContent(id) {
    if (id === 'columns')      return <ColumnsSection c={draft} ch={ch} tableId={relatedTableId} />;
    if (viewType === 'chart' && CHART_CHAPTERS[id]) return CHART_CHAPTERS[id]({ ...draft, tableId: draft.tableId ?? relatedTableId }, ch);   // T2169 S2
    if (id === 'metrics')      return <PivotDisplayCfg c={{ ...draft, tableId: draft.tableId ?? relatedTableId }} ch={ch} section="matrix" />;   // T1031 S13
    if (id === 'grouping')     return viewType === 'pivot'   // T1031 S13fx: see CHART_CHAPTERS for the tableId injection
      ? <PivotGroupingCfg c={{ ...draft, tableId: draft.tableId ?? relatedTableId }} ch={ch} />
      : <GroupingTab c={draft} ch={ch} tableId={relatedTableId} levelsOn={_levelsOn} />;
    if (id === 'levels')       return <ListLevelsCfg c={{ ...draft, tableId: draft.tableId ?? relatedTableId }} ch={ch} />;   // T1130: the linked envelope carries no tableId of its own
    if (id === 'sort')         return <SortTab c={draft} ch={ch} />;
    if (id === 'user_filters') return <UserFiltersTab c={draft} ch={ch} tableId={relatedTableId} viewType={viewType} />;
    if (id === 'display') return <CommonFields c={draft} ch={ch} titleModeDefault={defaultTitleMode(viewType)} />;
    if (id === 'view_display') return (
      <div className="space-y-3">
        {viewType === 'calendar' ? <CalendarDisplayCfg c={draft} ch={ch} />
          : viewType === 'list' ? <ListDisplayCfg c={draft} ch={ch} />   // T1130: Levels left for its own chapter
          : viewType === 'kanban' ? <KanbanDisplayCfg c={draft} ch={ch} />
          : viewType === 'gallery' ? <GalleryDisplayCfg c={draft} ch={ch} />
          : viewType === 'timeline' ? <TimelineDisplayCfg c={draft} ch={ch} />
          : viewType === 'pivot' ? <PivotDisplayCfg c={{ ...draft, tableId: draft.tableId ?? relatedTableId }} ch={ch} section="appearance" />   // T1031 S13fx/S13
          : viewType === 'record_detail' ? <RecordDetailDisplayCfg c={draft} ch={ch} />
          : viewType === 'master_detail' ? (
            // T962: shell keys first, then the LEFT list's card look. The list
            // stays FLAT (no enableLevels) -- it is the selection rail for the
            // right pane, same reasoning as the standalone widget (T17 S5 note
            // in MasterDetailConfig). hideHeightMode: heightCap belongs to the
            // shell's Height field, not to an Auto/Fixed toggle.
            <>
              <MasterDetailShellCfg c={draft} ch={ch} tableId={relatedTableId} />
              <ListDisplayCfg c={draft} ch={ch} hideHeightMode />
            </>
          )
          // T1576: everything the chain above does not name goes through the SHARED
          // map (viewDisplayCfgs/index.js, T1476) instead of falling on the table.
          // That is what gives tree / scheduler / matrix / route a real Display
          // chapter here -- they were reaching TableDisplayCfg, which knows none of
          // their fields. Nothing above this line changed: an arm that matched
          // before still matches, and a type the map does not know still lands on
          // TableDisplayCfg, because that IS the map's declared default.
          // The tableId injection is the same one `levels` and the pivot arm already
          // do: a linked envelope carries no table of its own, and every one of the
          // four cfgs is a field picker, which without a table shows nothing.
          : (() => {
              const { Cfg, props } = displayCfgFor({ isData: true, viewType });
              return <Cfg c={{ ...draft, tableId: draft.tableId ?? relatedTableId }} ch={ch} {...(props || {})} />;
            })()}
      </div>
    );
    if (id === 'colors')       return <ColorsTab c={draft} ch={ch} widgetType="table" tableId={relatedTableId} />;
    if (id === 'interactions') {
      // T92: EVERY view type reuses the canonical page InteractionsTab (single
      // source of truth), fed by the SAME flattenForPanel + applyEnvelopePatch `ch`
      // as every other tab -- so a linked list/gallery/kanban/timeline view shows
      // exactly the toggles its page-level twin does (no bespoke fork). The only
      // link-specific extra is the Linked-record section (Link/Unlink) that
      // InteractionsTab has no concept of, shown for every view that can attach or
      // detach rows (all but timeline). Write-op toggles (Adding/Duplicating/
      // Deleting) default OFF; their link-aware behaviour lands in T92 S2.
      return (
        <div className="space-y-3">
          {viewType !== 'timeline' && viewType !== 'pivot' && !isLookupLink && (
            <>
              <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5">Linked record</p>
              {/* T1241: these two rows are rendered by the SAME OpRow every other
                  operation in this tab uses, so they carry the same role badge
                  (allowLinkPerms / allowUnlinkPerms, canonical {visibleTo,
                  ownerOnly}). Hand-rolled <label> markup is what kept them the
                  only operations in the panel a designer could not narrow to a
                  role. The runtime gate lives in LinkedViewWidget, because these
                  two keys are read straight off the active view's typeConfig and
                  never pass through ViewRouter.applyOpRoleGates -- same
                  arrangement as the stat tile's click actions. */}
              <div className="flex flex-col gap-0">
                <OpRow c={draft} ch={ch} row={{ key: 'allowLink',   permKey: 'allowLinkPerms',   icon: <Link2 size={14} />,    label: 'Link',   defaultOn: true }} />
                <OpRow c={draft} ch={ch} row={{ key: 'allowUnlink', permKey: 'allowUnlinkPerms', icon: <Link2Off size={14} />, label: 'Unlink', defaultOn: true }} />
              </div>
              {/* T1258 (the maintainer): WHICH rows this placement may offer -- the axis
                  the two toggles above do not cover. It sits here, next to the
                  operation it constrains, rather than with the picker's looks:
                  on a `field` widget the same control lives in Display only
                  because that widget type has no Interactions tab at all. Same
                  modal in both, so it is one editor in two homes. The runtime
                  was already in place -- LinkedViewWidget hands recordWidgetId to
                  the picker, and the server AND-combines this with the field's
                  global filter, never widening it. */}
              {relatedTableId && (
                <div className="space-y-1.5 pt-1.5">
                  <F label="Picker filter">
                    <button type="button" onClick={() => setLinkFilterOpen(true)}
                      title="Narrow which records can be picked HERE (ANDed with the field's global picker filter)"
                      className={'flex items-center gap-1.5 px-2 py-1 text-xs rounded-lg border transition-colors hover:border-accent/60 '
                        + (hasLinkFilter ? 'text-accent border-accent' : 'border-line text-fg-muted')}>
                      <Filter size={12} />{hasLinkFilter ? `Filtered \u00b7 ${linkFilterCount}` : 'Set filter'}
                    </button>
                  </F>
                  <p className="text-2xs text-fg-faint leading-snug px-0.5">Only matching records can be picked here. The field&apos;s global filter (Edit field…) still applies on top.</p>
                  {linkFilterOpen && (
                    <LinkFilterModal tableId={relatedTableId} sourceTableId={parentTableId}
                      value={config?.linkFilter}
                      fieldTitle={field?.title || 'Linked records'}
                      onChange={v => onPatch({ linkFilter: (v && Array.isArray(v.conditions) && v.conditions.length) ? v : undefined })}
                      onClose={() => setLinkFilterOpen(false)} />
                  )}
                </div>
              )}
            </>
          )}
          {/* T962: the master-detail shell has no interactions of its own --
              every toggle here addresses the LEFT list, so the tab renders the
              list set (the keys ListView actually reads). */}
          <InteractionsTab c={draft} ch={ch} widgetType="table" viewType={viewType === 'master_detail' ? 'list' : viewType} readOnly={isLookupLink} isLinked moParentTableId={parentTableId} moLinkFieldId={fieldId || null} moLinkFieldName={field?.title ?? field?.name ?? null} />
        </div>
      );
    }
    return null;
  }

  // Section-specific rendering (for RecordLayoutDesigner external control)

  // Designer filter (section='filters'): a SHARED, one-per-widget filter on the
  // displayed related records -- distinct from T101 linkFilter (picker candidates)
  // and from per-view userFilter (end-user adjustable). Routes through the same
  // envelopeMachinery mapping WCP uses (flat.filters <-> shared.developerFilter),
  // so `ch({filters})` writes shared regardless of the active view. The backend
  // ANDs it with the linked-scope row_ids in get_table_data, so it narrows both
  // direct-link and lookup-of-link (T134) displays with zero extra data path.
  if (section === 'filters') {
    if (!relatedTableId) return <p className="text-xs text-fg-faint italic px-0.5">Select a linked field first.</p>;
    return (
      <div className="space-y-2">
        <p className="text-2xs text-fg-faint px-0.5 leading-snug">
          Limits which related records this widget shows, for everyone -- users cannot change it. Applied on top of the record's link.
        </p>
        <FilterControl tableId={relatedTableId} value={draft.filters} onChange={(v) => ch({ filters: v })} />
      </div>
    );
  }

  // T753: the link picker (how rows look in the LINKING dialog) is no longer
  // part of section='field'. On a `field` widget it sits at the bottom of
  // Display (FieldWidgetDisplayCfg); keeping it in the linked widget's "Linked
  // field" section meant the same control lived in a different place depending
  // on which mode the widget happened to be in. Now both put it at the bottom of
  // Display, and "Linked field" answers exactly one question: which field.
  if (section === 'link-picker') {
    if (isLookupLink || !relatedTableId) return null;
    return (
      <div className="space-y-1.5 pt-2 border-t border-line">
        <F label={<>Link picker<HelpTip id="link.pickerRowShape" /></>}>
          <FS value={config?.linkDisplay || 'list'}
            onChange={v => onPatch({ linkDisplay: (v && v !== 'list') ? v : undefined })}
            options={[{ value: 'list', label: 'List' }, { value: 'miniatures', label: 'Cards' }]} />
        </F>
        {mayBuild && (
          <F label="AI suggest">
            <div className="flex items-center gap-2">
              <Toggle checked={config?.aiSuggest === true} onChange={v => onPatch({ aiSuggest: v ? true : undefined })} />
              <span className="text-2xs text-fg-faint leading-snug">Search fallback<HelpTip id="link.pickerSearchAi" /></span>
            </div>
          </F>
        )}
        {/* T2332: the field's "+ New" default, narrowed for this widget only. */}
        <F label="+ New record">
          <AddLinkedOverrideCfg field={field} value={config?.addLinked}
            onChange={v => onPatch({ addLinked: v })} />
        </F>
        {config?.linkDisplay === 'miniatures' && <PickerCardCfg config={config} env={env} relatedTableId={relatedTableId} onPatch={onPatch} />}
      </div>
    );
  }

  if (section === 'field') return (
    <div className="space-y-3">
      <F label={isLookupLink ? 'Lookup field' : 'Linked field'}><SearchableSelect value={String(fieldId ?? '')} onChange={onChangeField} options={linkFieldOpts.filter(o => o.value !== '').map(o => ({ ...o, value: String(o.value) }))} placeholder="Search field" /></F>
      {isLookupLink && (
        <p className="text-2xs text-fg-faint px-0.5 leading-snug">Read-only: renders the records reached through this lookup as a table. Linking is disabled.</p>
      )}
    </div>
  );

  if (section === 'views') {
    if (!relatedTableId) return <p className="text-xs text-fg-faint italic px-0.5">Select a linked field first.</p>;
    return (
      <div className="space-y-3">
        <div className="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-info-bg border border-line">
          <Link2 size={12} className="shrink-0 text-blue-500" /><span className="text-xs text-blue-600 font-medium">{isLookupLink ? 'Related via lookup' : 'Linked to this record'}</span>
          <span className="text-xs text-fg-faint truncate">via {field?.title}</span>
        </div>
        <div className="rounded-lg border border-line p-2">
          <ViewTabsBar widget={env} editViewId={editViewId} setEditViewId={setEditViewId} patchWidget={patchEnvelope} vertical extraTypes={LINKED_EXTRA_VIEW_TYPES} />
        </div>
      </div>
    );
  }

  if (section === 'per-view') {
    if (!relatedTableId) return <p className="text-xs text-fg-faint italic px-0.5">Select a linked field first.</p>;
    return (
      <div className="space-y-2">
        {views.length > 1 && (
          <div className="flex flex-wrap gap-1 pb-1 border-b border-line">
            {/* T678 bugfix: when the designer drives editViewId externally
                (extViewId), the local setter is dead -- report the pick
                upward so the strip actually switches the edited view. */}
            {views.map((v) => (
              <button key={v.viewId} type="button" onClick={() => (onSelectEditView ?? setEditViewId)(v.viewId)}
                className={'text-xs px-1.5 py-0.5 rounded-lg border transition-colors ' + ((editViewId ?? views[0]?.viewId) === v.viewId ? 'border-accent bg-accent-bg text-accent' : 'border-line text-fg-faint hover:border-accent/60')}>
                {v.name}
              </button>
            ))}
          </div>
        )}
        <p className="text-xs font-semibold text-accent">This view: {editView?.name || 'Untitled'}</p>
        {tabContent(activeTab)}
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <F label={isLookupLink ? 'Lookup field' : 'Linked field'}>
        <SearchableSelect value={String(fieldId ?? '')} onChange={onChangeField} options={linkFieldOpts.filter(o => o.value !== '').map(o => ({ ...o, value: String(o.value) }))} placeholder="Search field" />
      </F>

      {!relatedTableId ? (
        <p className="text-xs text-fg-faint italic px-0.5">{isLookupLink ? 'Select a lookup-of-link field to configure its table.' : 'Select a linked field to configure its views.'}</p>
      ) : (
        <>
          <div className="flex items-center gap-1.5 px-2 py-1 rounded-lg bg-info-bg border border-line">
            <Link2 size={12} className="shrink-0 text-blue-500" />
            <span className="text-xs text-blue-600 font-medium">{isLookupLink ? 'Related via lookup' : 'Linked to this record'}</span>
            <span className="text-xs text-fg-faint truncate">via {field.title}</span>
          </div>

          <div className="rounded-lg border border-line p-2">
            <ViewTabsBar widget={env} editViewId={editViewId} setEditViewId={setEditViewId} patchWidget={patchEnvelope} vertical extraTypes={LINKED_EXTRA_VIEW_TYPES} />
          </div>

          <div>
            <div className="flex flex-wrap items-center gap-1 mb-2">
              {navItems.map((id) => {
                const M = NAV_META[id]; const Icon = M?.icon; const on = id === activeTab;
                return (
                  <button key={id} type="button" onClick={() => setTab(id)}
                    className={'inline-flex items-center gap-1 px-2 py-1 rounded-lg text-xs font-medium border transition-colors ' +
                      (on ? 'border-accent bg-accent-bg text-accent-strong' : 'border-line bg-surface text-fg-muted hover:bg-canvas')}>
                    {Icon && <Icon size={12} className="shrink-0" />}{NAV_LABELS[id] || id}
                  </button>
                );
              })}
            </div>
            <div className="rounded-lg border border-line p-2">
              <p className="text-xs font-semibold text-accent mb-2">This view: {editView?.name || 'Untitled'}</p>
              {tabContent(activeTab)}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
