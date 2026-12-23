// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/MasterDetailConfig.jsx
// E7 S4 (unified S4b) -- WCP config for the `master_detail` full-bleed widget,
// rendered with the SAME rail as every other widget -- literally the same one:
// ConfigNavRail, driven by navConfig's WCP_SECTIONS and NAV_AVAILABLE
// .master_detail (collapse state shares the WCP's `widgetNavCollapsed` key).
// No ViewTabsBar -- the widget has exactly one fixed list view, so a tabs bar
// would only mislead, and `views` is greyed in the rail for the same reason.
//
// T1083: this file used to hand-write BOTH the rail markup and its own item
// list (MD_SECTIONS / MD_ICONS / MD_LABELS), including a master-detail-only
// `shell` item labelled "Layout" that navConfig had never heard of -- so it
// could not be greyed in any other rail, and the maintainer reasonably read that as a
// bug in the other rails. It also wore lucide's `Columns2`, which is the same
// component as the `Columns` the Columns tab uses (`Columns2 as Columns` is a
// deprecated alias) AND the icon of this widget's own type. Both problems were
// the local list, not the icon: the two shell keys now open `view_display`,
// where the linked master-detail view has kept them since T962.
//
// Under the hood (unchanged from S4): the widget carries its OWN v2 envelope
// in config.envelope (LinkedViewWidget pattern) driven through the shared
// envelopeMachinery, with TWO channels:
//   chEnv  -> config.envelope (per-view list config, developer filter, buttons)
//   chFlat -> the SHELL's flat config (listWidth / recordLayoutId / visibleTo
//             -- the backend reads widget permissions from the FLAT config
//             (_widget_perms), so visibility must NOT go into the envelope).
// Changing the table RESETS the envelope + recordLayoutId (field_XXXX refs
// never leak across tables).

import { useState, useMemo, useEffect, useCallback } from 'react';
import { Settings2 } from 'lucide-react';
import TableSightNote from './TableSightNote';   // T2561
import { F, FS, SetupGroup, useTables, NEW_PICK, PLACEHOLDER } from './PanelPrimitives';
import { flattenForPanel, applyEnvelopePatch } from './envelopeMachinery';
import { GroupingTab, SortTab } from './GroupSortTabs';
import UserFiltersTab from './UserFiltersTab';
import ButtonsTab from './ButtonsTab';
import FilterControl from '../FilterControl';
import { CommonFields, ColorsTab, InteractionsTab, VisibilityTab, ListDisplayCfg } from './DisplayTabs';
import { getRecordLayouts } from '../../api/builder';
import { HelpTip, HelpNote } from '../../help/HelpText';   // T1112: shared help registry

const SCHEMA_VERSION = 2;
function seedEnvelope(tableId) {
  const viewId = 'default';
  return {
    _v: SCHEMA_VERSION, type: 'data',
    shared: { databaseId: 'baserow', tableId, developerFilter: { logicalOperator: 'and', conditions: [] }, permissions: {} },
    views: [{ viewId, name: 'Cards', type: 'list', userFilter: {}, visibleFields: [], sort: [], group: [], typeConfig: {} }],
    viewAccess: { enabledTypes: ['list'], defaultViewId: viewId, allowUserSwitch: false },
  };
}

// T1083: no local nav list any more. The rail is the registry's, and the purple
// group is labelled after this widget's one view ("Cards") the same way the WCP
// labels it after the active view type.
export const mdGroupLabel = (s) => (s.id === 'view' ? 'Cards' : s.label);   // T1421: the shared rail asks for it

// Locally-controlled number input, committed on blur/Enter (config-driving
// inputs must never write per keystroke -- re-render storm lesson).
// T962: exported + parameterised (min/max/def) so the linked master-detail
// view config reuses it for list width AND shell height; the defaults keep
// this widget's original 200-800/360 contract byte-identical.
export function WidthInput({ value, onCommit, min = 200, max = 800, def = 360 }) {
  const [v, setV] = useState(String(value ?? def));
  useEffect(() => { setV(String(value ?? def)); }, [value, def]);
  const commit = () => {
    const n = parseInt(v, 10);
    const next = Number.isFinite(n) ? Math.max(min, Math.min(n, max)) : def;
    setV(String(next));
    onCommit(next);
  };
  return (
    <input type="number" min={min} max={max} value={v}
      onChange={e => setV(e.target.value)}
      onBlur={commit}
      onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); commit(); e.currentTarget.blur(); } }}
      className="w-28 text-xs px-3 py-2 border border-line rounded-lg bg-surface text-fg focus:outline-none focus:border-accent" />
  );
}

// Right-pane record layout picker for the chosen table (refreshes when the
// designer saves layouts -- RecordDetailPane parity).
// T962: exported -- the linked master-detail view config reuses it 1:1.
export function LayoutPicker({ tableId, value, onChange }) {
  const [layouts, setLayouts] = useState(null);   // T935: null = not loaded / read failed
  useEffect(() => {
    setLayouts(null);
    if (!tableId) { setLayouts([]); return; }
    let alive = true;
    // T935: an unusable response is UNKNOWN, not "no layouts" -- see
    // InteractionsTab.RecordLayoutControl for the full reasoning.
    const load = () => getRecordLayouts(tableId)
      .then(r => { if (alive) setLayouts(Array.isArray(r?.layouts) ? r.layouts : null); })
      .catch(() => { if (alive) setLayouts(null); });
    load();
    const h = (e) => { if (String(e.detail?.tableId) === String(tableId)) load(); };
    window.addEventListener('edablo:record-layouts-changed', h);
    return () => { alive = false; window.removeEventListener('edablo:record-layouts-changed', h); };
  }, [tableId]);
  // T910: real layouts only; "+ New layout" opens the manager for this table.
  const openMgr = () => window.dispatchEvent(
    new CustomEvent('edablo:open-record-layouts', { detail: { tableId, initialKind: 'layouts' } }));
  const opts = [
    ...(value ? [] : [{ value: '', label: PLACEHOLDER }]),
    // T930: real name only -- the 'default' flag is internal, the designer cannot set it.
    ...(layouts ?? []).map(l => ({ value: l.layoutId, label: (l.name || 'Untitled') })),
    { value: NEW_PICK, label: '+ New layout' },
  ];
  return <FS value={value ?? ''} settled={layouts !== null}
    onChange={v => { if (v === NEW_PICK) { openMgr(); return; } onChange(v || undefined); }}
    options={opts} />;
}

export default function MasterDetailConfig({ config = {}, onPatch, fullBleed = false, active = 'data' }) {
  const tableOpts = useTables();

  // Effective envelope (persisted, or none until a table is picked).
  const env = useMemo(() => {
    const e = config?.envelope;
    if (e && typeof e === 'object' && Array.isArray(e.views) && e.views.length) return e;
    return null;
  }, [config?.envelope]);
  const tableId = env?.shared?.tableId ?? null;
  const draft = useMemo(() => (env ? flattenForPanel(env, 0) : {}), [env]);

  // Channel 1: per-view / envelope patches (list config, developer filter, buttons).
  const chEnv = useCallback((p) => {
    if (!env) return;
    onPatch({ envelope: applyEnvelopePatch(env, 0, p) });
  }, [env, onPatch]);
  // Channel 2: flat shell config (listWidth / recordLayoutId / visibleTo).
  const chFlat = useCallback((p) => onPatch(p), [onPatch]);

  // FREE table picker; changing the table RESETS the envelope + recordLayoutId.
  const onChangeTable = (v) => {
    if (String(v || '') === String(tableId || '')) return;
    onPatch({ envelope: v ? seedEnvelope(v) : undefined, recordLayoutId: undefined });
  };


  function sectionContent(id) {
    if (id === 'data') return (
      <div className="space-y-3">
        <TableSightNote type="master_detail" config={config} widget={{ config }} />
        <F label="Table"><FS value={tableId ?? ''} onChange={onChangeTable} options={tableOpts} /></F>
        <HelpNote id="masterDetail.table" />
      </div>
    );
    if (!tableId) return (
      <div className="flex items-center justify-center h-24 text-xs text-fg-faint">Select a table in Data Source first</div>
    );
    if (id === 'filters')      return <FilterControl tableId={tableId} value={draft.filters} onChange={v => chEnv({ filters: v })} />;
    if (id === 'display')      return <CommonFields c={draft} ch={chEnv} />;
    if (id === 'visibility')   return <VisibilityTab c={config} ch={chFlat} />;
    if (id === 'buttons')      return <ButtonsTab c={draft} ch={chEnv} tableId={tableId} />;
    if (id === 'grouping')     return <GroupingTab c={draft} ch={chEnv} tableId={tableId} />;
    if (id === 'sort')         return <SortTab c={draft} ch={chEnv} />;
    if (id === 'colors')       return <ColorsTab c={draft} ch={chEnv} widgetType="table" tableId={tableId} />;
    // T17 S5: the master-detail LEFT list stays FLAT on purpose. That list IS the
    // record selector for the right pane; a tree of foreign-table children has no
    // selection contract there (the right pane renders the master table's
    // layout). Levels parity covers the page widget + linked widget.
    // T1130: this is no longer said by withholding an `enableLevels` prop from
    // ListDisplayCfg -- it is said by MD_AVAILABLE (= NAV_AVAILABLE.master_detail)
    // not listing `levels`, so the rail greys the chapter like any other one this
    // widget does not have.
    // T1083: the two SHELL keys open this tab now, above the card look, which is
    // exactly how the linked master-detail view has read since T962
    // (LinkedWidgetConfig.MasterDetailShellCfg). They still travel on chFlat --
    // the backend reads widget permissions from the flat config, so listWidth /
    // recordLayoutId must not slide into the envelope just because they moved
    // tabs. One tab, two channels, same as `visibility` has always done.
    // CardContentCfg brings its own top rule, so the group needs no divider.
    if (id === 'view_display') return (
      <div className="space-y-3">
        <SetupGroup label="Panes">
          <F label="Record layout (right pane)"
            aux={<button type="button" onClick={() => window.dispatchEvent(new CustomEvent('edablo:open-record-layouts', { detail: { tableId, initialKind: 'layouts' } }))}
              title="Manage layouts" className="text-fg-faint hover:text-fg-2"><Settings2 size={14} /></button>}>
            <LayoutPicker tableId={tableId} value={config.recordLayoutId} onChange={v => chFlat({ recordLayoutId: v })} />
            <HelpNote id="masterDetail.recordLayout" />
          </F>
          <F label={<>List width (px)<HelpTip id="masterDetail.listWidth" params={{ dflt: 360 }} /></>}>
            <WidthInput value={config.listWidth} onCommit={n => chFlat({ listWidth: n })} />
          </F>
          {/* T302: adding is configured in the Interactions tab now -- two
              independent toggles (Add row / Create record) with the form picker
              under Create record. The T293 picker that used to sit here would
              duplicate that control, so it is gone. */}
        </SetupGroup>
        <ListDisplayCfg c={draft} ch={chEnv} fullBleed={fullBleed} />
      </div>
    );
    if (id === 'user_filters') return <UserFiltersTab c={draft} ch={chEnv} tableId={tableId} viewType="list" />;
    if (id === 'interactions') return <InteractionsTab c={draft} ch={chEnv} widgetType="table" viewType="list" />;
    return null;
  }

  // T1421 (the maintainer): this panel is the CHAPTER CONTENT, not a setup shell. The shell --
  // the rail, the content frame, the collapse state and the dock side -- is drawn ONCE,
  // by WidgetConfigPanel, for every widget type including this one. It used to be drawn
  // here as well, and that second copy is why the Master Detail setup alone could not
  // collapse to icons: with `active` owned here, the panel could not build SetupWindow's
  // railContent, so it passed null and the window hid its collapse control (T1083 merged
  // the rail's MARKUP; the shell around it stayed duplicated until now).
  return sectionContent(active);
}
