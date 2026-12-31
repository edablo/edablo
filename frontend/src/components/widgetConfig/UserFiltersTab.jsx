// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/UserFiltersTab.jsx
// User-facing filter config tab (filter tabs + dropdowns). Extracted from WidgetConfigPanel.jsx (WCP slice 4).
// T270: also owns the "Remember selection" switch -- one mount here covers the
// page widget config (WidgetConfigPanel), linked records (LinkedWidgetConfig)
// and master-detail (MasterDetailConfig), which all render this component.

import { useState, useEffect, useRef, useMemo } from 'react';
import { DndContext, closestCenter } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import { SortableContext, useSortable, verticalListSortingStrategy } from '@dnd-kit/sortable';
import { ChevronRight, Eye, EyeOff, Filter, GripVertical, Plus, Trash2 } from 'lucide-react';
import { RolePicker, SetupTile, InlineRename } from './PanelPrimitives';   // T1012/T1099: the canonical role picker
import { getBrFields } from '../../api/baserow';
import { holdsData } from '../../utils/readOnlyFields';   // T2733
import { getFieldMeta } from '../../api/builder';
import { applyFieldMeta, fieldLabel } from '../../utils/fieldMeta';   // T1347
import { isResetPersistence, defaultPersistenceFor, PERSIST_REMEMBER, PERSIST_RESET } from '../../hooks/useActiveUserTab';
import { getOperators } from '../FilterControl/utils';
import { withAllMarker, moveById, reorderUserTabs } from '../../utils/userTabs';   // T1015: shared order vocabulary
import FilterControl from '../FilterControl';
import SingleConditionRow from '../SingleConditionRow';
import PickerFilterBody, { PICKER_UIDT } from '../PickerFilterBody';
import { isBoolDrop, boolStateOf, boolFieldIds } from '../../utils/boolFilter';   // T1943
import SmartPortal from '../SmartPortal';
import LinkFilterModal from './LinkFilterModal';   // T868: per-dropdown options filter (link_row)
import IconPickerButton from '../IconPicker';
import IconDisplay from '../IconDisplay';
import DateRangeDropCfg, { RANGE_DATE_UIDT } from './DateRangeDropCfg';   // T2036: date dropdown as a period
import { HelpTip } from '../../help/HelpText';   // T1112: shared help registry
// T2275: named-option dropdown
import SortableChoiceDropItem, { newChoiceDrop } from './ChoiceDropCfg';
import { isChoiceDrop } from '../../utils/choiceDropdown';

// T1119: the default labels a fresh tab wears. They live here as constants because
// two places need the same string -- the one that CREATES a tab and the one that
// decides whether a name is still untouched. ALL_TAB_LABEL is what the 'All' row
// shows as its placeholder; its stored label is empty until someone types, so both
// spellings of "still default" (empty, or the literal word) count as default.
const NEW_TAB_LABEL = 'New tab';
const ALL_TAB_LABEL = 'All';

function NameInput({ value, onCommit, placeholder, className = '', selectDefaults = null }) {
  // T1051: thin alias over the shared InlineRename. Empty names commit now; this
  // copy was one of the two that silently refused them.
  return <InlineRename value={value} onCommit={onCommit} placeholder={placeholder} className={className}
    selectDefaults={selectDefaults} />;
}

// T132: the 'all' entry is now a normal sortable row (draggable to any position,
// incl. last) instead of a fixed, non-draggable header above the list. It stays
// non-deletable and has no filter section (its WHERE is hardcoded empty in
// useUserFilters) -- label/icon still live in typeConfig.allTab (not on the tab
// object itself), routed through updateTab -> updateAllTab below.
function SortableTabItem({ id, tab, expandedTab, setExpandedTab, updateTab, deleteTab, tableId, isDefault, onSetDefault }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style = { transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined, transition, opacity: isDragging ? 0.5 : 1 };
  const isAll = id === 'all';
  // T1012: role visibility for a tab -- the canonical {visibleTo, ownerOnly} pair
  // read by canSeeByPerms, stored flat on the tab. 'All' is deliberately excluded
  // (it has no eye toggle either): gating it would be theatre, because
  // useActiveUserTab falls back to 'all' for any tab id it cannot see and 'all'
  // means an empty WHERE -- the rows would come back anyway.
  const perms = { visibleTo: tab.visibleTo, ownerOnly: tab.ownerOnly };
  // "Everyone" is stored as ABSENT keys, not as an empty array, so a tab nobody
  // ever restricted keeps the shape it had before this feature existed.
  const setPerms = (p) => updateTab(id, {
    visibleTo: (Array.isArray(p.visibleTo) && p.visibleTo.length) ? p.visibleTo : undefined,
    ownerOnly: p.ownerOnly ? true : undefined,
  });
  return (
    <SetupTile wrap innerRef={setNodeRef} style={style} expanded={!isAll && expandedTab === id}
      dim={tab.hidden === true ? 'opacity-50' : ''}
      header={<>
        <span {...attributes} {...listeners} className="text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing shrink-0" style={{lineHeight:0}}><GripVertical size={14}/></span>
        {isAll ? (
          <span className="shrink-0" style={{ width: 14 }} />
        ) : (
          <button onClick={() => setExpandedTab(expandedTab === id ? null : id)} className="text-fg-faint hover:text-fg-muted" style={{lineHeight:0}}>
            <ChevronRight size={14} style={{transform: expandedTab===id?'rotate(90deg)':'none', transition:'transform 0.15s'}}/>
          </button>
        )}
        <IconPickerButton onSelect={icon => updateTab(id, {icon})}/>
        {tab.icon && <IconDisplay iconName={tab.icon} size={14} className="text-accent shrink-0"/>}
        {tab.icon && <button onClick={() => updateTab(id, {icon: null})} title="Remove icon" className="shrink-0 flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2 transition-colors"><Trash2 size={12}/></button>}
        {/* T1119: a name still at its default offers itself for replacement -- click
            in and type, no manual clearing. Custom names keep the plain caret. */}
        <NameInput value={tab.label} onCommit={label => updateTab(id, {label})}
          placeholder={isAll ? ALL_TAB_LABEL : 'Tab name'}
          selectDefaults={isAll ? ALL_TAB_LABEL : NEW_TAB_LABEL}
          className="text-xs text-fg-2 !min-w-[8rem]"/>
        {/* T1012 -> T1099: the role gate sits on the collapsed row itself, as the
            canonical RolePicker badge (X/Y, accent once restricted, popover to
            edit) -- no expand needed to see or change who sees the tab. 'All' has
            no gate (see perms above). */}
        {!isAll && (
          <RolePicker title="Visible to roles" value={perms} onChange={setPerms}
            helpId="filters.hiddenTab" />
        )}
        <button onClick={() => onSetDefault(id)} title={isDefault ? 'Default tab (shown first for new visitors)' : 'Set as default tab'}
          className={'shrink-0 text-2xs font-medium uppercase tracking-wide px-1.5 py-0.5 rounded-lg whitespace-nowrap ' + (isDefault ? 'text-accent bg-accent-bg' : 'text-fg-faint hover:text-fg-2')}>
          {isDefault ? 'Default' : 'Set default'}
        </button>
        {!isAll && (
          <button onClick={() => updateTab(id, {hidden: !tab.hidden})} title={tab.hidden ? 'Hidden (click to show)' : 'Visible (click to hide)'} className="shrink-0 flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-2">
            {tab.hidden ? <EyeOff size={14}/> : <Eye size={14}/>}
          </button>
        )}
        {!isAll && (
          <button onClick={() => deleteTab(id)} className="shrink-0 text-fg-faint hover:text-red-400" style={{lineHeight:0}}><Trash2 size={14}/></button>
        )}
      </>}
    >
      {!isAll && expandedTab === id && (
        <div>
          {/* T1012: the role gate is a PRESENTATION gate, and the picker's hint
              (header badge) says so. Hiding a tab declutters the strip for a role;
              it does not restrict data -- the tab's WHERE is composed in the
              browser, so the same rows stay reachable under 'All'. */}
          <p className="text-xs text-fg-faint mb-2">Filter conditions (developer only):</p>
          <FilterControl tableId={tableId} value={tab.filters ?? {logicalOperator:'and', conditions:[]}}
            onChange={v => updateTab(id, {filters: v})}/>
        </div>
      )}
    </SetupTile>
  );
}

function SortableDropItem({ id, drop, expandedDrop, setExpandedDrop, ops, fieldSelectOptions, updateDrop, deleteDrop, tableId, widgetId = null, isBool = false, dateCols = [] }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  const style = { transform: transform ? `translate3d(${transform.x}px,${transform.y}px,0)` : undefined, transition, opacity: isDragging ? 0.5 : 1 };
  const opts    = fieldSelectOptions[drop.fieldId] ?? [];
  const defs    = drop.defaultValues ?? [];
  const defCond = drop.defaultCondition ?? ops[0]?.value ?? '';
  const curOp   = ops.find(o => o.value === defCond);
  const isExp   = expandedDrop === id;
  const isPicker = PICKER_UIDT.has(drop.fieldUidt ?? '');
  // T868: designer-set OPTIONS filter for a link_row dropdown -- narrows which
  // linked-table rows this dropdown OFFERS. Server AND-combines it with the
  // field's GLOBAL picker filter; independent from the per-column edit-picker
  // filter (editing and filtering are different designer intents). Stored on
  // the entry as optionsFilter (FilterControl shape vs the LINKED table).
  const isLinkDrop   = drop.fieldUidt === 'LinkToAnotherRecord';
  const optFilter    = drop.optionsFilter;
  const hasOptFilter = !!(optFilter && Array.isArray(optFilter.conditions) && optFilter.conditions.length > 0);
  const [optFilterOpen, setOptFilterOpen] = useState(false);
  // T1014: role visibility for a dropdown -- the same {visibleTo, ownerOnly} pair
  // canSeeByPerms reads everywhere else, stored flat on the entry. "Everyone" is
  // ABSENT keys, not an empty array, so an untouched dropdown keeps its old shape.
  const perms = { visibleTo: drop.visibleTo, ownerOnly: drop.ownerOnly };
  const setPerms = (p) => updateDrop(id, {
    visibleTo: (Array.isArray(p.visibleTo) && p.visibleTo.length) ? p.visibleTo : undefined,
    ownerOnly: p.ownerOnly ? true : undefined,
  });
  const fieldMeta = { title: drop.label, uidt: drop.fieldUidt ?? '', options: opts.map(v => typeof v === 'object' ? v : { title: v, color: null }) };
  return (
    <SetupTile wrap innerRef={setNodeRef} style={style} expanded={isExp}
      dim={drop.hidden === true ? 'opacity-50' : ''}
      header={<>
        <span {...attributes} {...listeners} className="text-fg-faint hover:text-fg-muted cursor-grab active:cursor-grabbing shrink-0" style={{lineHeight:0}}><GripVertical size={14}/></span>
        {/* T919: collapsing clears optFilterOpen -- the modal renders INSIDE the isExp
            branch, so a stale true would silently re-open it on the next expand. */}
        <button onClick={() => { if (isExp) setOptFilterOpen(false); setExpandedDrop(isExp ? null : id); }} className="text-fg-faint hover:text-fg-muted" style={{lineHeight:0}}>
          <ChevronRight size={14} style={{transform: isExp?'rotate(90deg)':'none', transition:'transform 0.15s'}}/>
        </button>
        {/* T1016: same three controls a filter tab has had (SortableTabItem above),
            in the same order -- picker, preview, remove. A dropdown's icon is
            optional exactly like a tab's; the chip used to show a funnel here,
            but that was the disable switch, which now lives in the chip's own
            popover (see UserDropdownBar). */}
        <IconPickerButton onSelect={icon => updateDrop(id, {icon})}/>
        {drop.icon && <IconDisplay iconName={drop.icon} size={14} className="text-accent shrink-0"/>}
        {drop.icon && <button onClick={() => updateDrop(id, {icon: null})} title="Remove icon" className="shrink-0 flex items-center justify-center w-5 h-5 rounded-lg text-fg-faint hover:text-fg-muted hover:bg-surface-2 transition-colors"><Trash2 size={12}/></button>}
        <NameInput value={drop.label} onCommit={label => updateDrop(id, {label})} placeholder="Dropdown label" className="text-xs text-fg-2 !min-w-[8rem]"/>
        {/* T919: the funnel is an affordance, not a badge -- one click expands the row AND
            opens the condition editor, so "a filter lives here" and "show me that filter"
            are the same gesture. Expanding underneath is intended: it tells the designer
            WHICH dropdown the modal belongs to. Clicking it on an already-expanded row
            re-opens the modal rather than collapsing (collapsing after "show me this"
            reads as the opposite of what was asked). Only link_row rows can own an
            optionsFilter, so a non-link row keeps the passive icon (defensive: today
            hasOptFilter implies isLinkDrop). */}
        {hasOptFilter && (isLinkDrop ? (
          <button onClick={() => { setExpandedDrop(id); setOptFilterOpen(true); }}
            title="Show options filter"
            className="shrink-0 flex items-center justify-center w-5 h-5 rounded-lg text-accent hover:bg-accent-bg" style={{lineHeight:0}}>
            <Filter size={12}/>
          </button>
        ) : <Filter size={12} className="text-accent shrink-0"/>)}
        {/* T1110: the row reads description first, gate and actions last. The
            operator and the default count answer "what is this filter", so they
            sit with the label; role / eye / trash form the trailing cluster,
            the same shape SortableTabItem already has. Keeping the variable-width
            operator text out of that cluster also stops it from shifting the
            trailing icons out of alignment from row to row. */}
        <span className="text-xs text-fg-faint shrink-0">{curOp?.label ?? defCond}</span>
        {defs.length > 0 && <span className="text-xs text-accent font-medium shrink-0">{defs.length} def</span>}
        {/* T1014 -> T1099: the role gate is the canonical RolePicker badge on the
            collapsed row (X/Y, accent once restricted, popover to edit); the
            caveat that makes a dropdown different from a tab travels with it. */}
        <RolePicker title="Visible to roles" value={perms} onChange={setPerms}
          helpId="filters.hiddenDropdown" />
        <button onClick={() => updateDrop(id, {hidden: !drop.hidden})} title={drop.hidden ? 'Hidden for everyone — its filter and default value do not apply (click to show)' : 'Visible (click to hide)'} className="shrink-0 flex items-center justify-center w-6 h-6 rounded-lg text-fg-faint hover:text-fg-2">
          {drop.hidden ? <EyeOff size={14}/> : <Eye size={14}/>}
        </button>
        <button onClick={() => deleteDrop(id)} className="shrink-0 text-fg-faint hover:text-red-400" style={{lineHeight:0}}><Trash2 size={14}/></button>
      </>}
    >
      {isExp && (
        <div>
          {isLinkDrop && (
            <div className="flex items-center justify-between mb-2">
              <p className="text-xs text-fg-faint">Options filter (designer):</p>
              <button onClick={() => setOptFilterOpen(true)}
                className="flex items-center gap-1 text-xs text-accent hover:text-accent-strong font-medium">
                <Filter size={12}/>{hasOptFilter ? `Filtered \u00b7 ${optFilter.conditions.length}` : 'Set filter'}
              </button>
            </div>
          )}
          {optFilterOpen && (
            <LinkFilterModal tableId={drop.linkRowTableId} sourceTableId={null}
              value={optFilter} fieldTitle={drop.label}
              onChange={v => updateDrop(id, { optionsFilter: (v && Array.isArray(v.conditions) && v.conditions.length) ? v : undefined })}
              onClose={() => setOptFilterOpen(false)} />
          )}
          {/* T1014: the caveat that makes this different from a tab -- a dropdown
              carries a default value, and useUserFilters seeds values and builds
              the WHERE from the VISIBLE dropdowns only, so an invisible one
              contributes nothing at all -- is stated in the role picker's own
              popover (header badge), i.e. where "restrict this filter to a role"
              is decided, because it sounds like it would narrow their data rather
              than widen it. */}
          <DateRangeDropCfg drop={drop} dateCols={dateCols} onChange={(p) => updateDrop(id, p)} />
          <p className="text-xs text-fg-faint mb-2">Default condition &amp; value:</p>
          {isPicker ? (
            <div className="bg-popover border border-line rounded-xl overflow-hidden">
              <PickerFilterBody
                // T871: same server path as runtime, so the default-value list
                // the designer picks from is the list end users will see. Needs
                // a widgetId; without one the ctx is dropped and the list is
                // unfiltered (harmless -- runtime stays authoritative). pageId
                // comes from PageIdContext inside PickerFilterBody.
                // draft:1 -- the config panel edits the DRAFT page config (writes
                // always go there), so the preview must read the draft too or it
                // would show the last PUBLISHED filter. The server still gates it:
                // only the owner can reach draft (T873).
                optionsCtx={widgetId ? { widgetId, dropId: id, draft: 1, rev: JSON.stringify(drop.optionsFilter ?? null).length } : null}
                fieldUidt={drop.fieldUidt}
                fieldId={drop.fieldId}
                options={opts}
                linkRowTableId={drop.linkRowTableId}
                tableId={tableId}
                condition={defCond}
                value={drop.defaultValue ?? ''}
                onChange={({ condition, value }) => updateDrop(id, { defaultCondition: condition, defaultValue: value })}
                autoFocus={false}
              />
            </div>
          ) : isBool ? (
            // T1943: a yes/no field -- a Checkbox, a boolean formula, or a lookup
            // of one (BiR) -- gets the same three states the runtime popover
            // offers, written with the `boolean` operator (element-wise on a
            // lookup, filters_sql._lk_bool), instead of the text-lookup operators.
            <div className="flex items-center gap-1.5" role="group" aria-label="Default value">
              {[['', 'Any'], ['true', 'Checked'], ['false', 'Unchecked']].map(([v, lbl]) => {
                const on = boolStateOf({ condition: defCond, value: drop.defaultValue ?? '' }) === v;
                return (
                  <button key={lbl} type="button" aria-pressed={on}
                    onClick={() => updateDrop(id, { defaultCondition: 'boolean', defaultValue: v })}
                    className={'px-2.5 py-1 text-xs rounded-lg border transition-colors ' + (on
                      ? 'border-accent bg-accent-bg text-accent-strong font-semibold'
                      : 'border-line text-fg-2 hover:border-line-2')}>
                    {lbl}
                  </button>
                );
              })}
            </div>
          ) : (
            <SingleConditionRow
              fieldMeta={fieldMeta}
              operator={defCond}
              value={drop.defaultValue ?? ''}
              onChange={({ operator, value }) => updateDrop(id, { defaultCondition: operator, defaultValue: value })}
            />
          )}
        </div>
      )}
    </SetupTile>
  );
}

// widgetId (T871, optional): lets the default-value picker below each dropdown
// fetch its options through the SAME server path as runtime, so the designer
// picks from the list end users will actually see. Callers that cannot supply
// it simply get the unfiltered list -- runtime remains authoritative.
//
// fieldsTableId (T1142, optional): the table whose SCHEMA feeds the column list
// and the option lists. A widget keeps its source on the config it edits
// (c.tableId) and passes nothing; a SECTION has no source of its own, so its
// host (SectionUserFiltersCfg) hands the section's `filterTableId` in here. One
// optional prop is the whole cost of serving both -- deliberately named for what
// it IS rather than for the section, so this file needs to know nothing about
// which host mounted it.
// T2252: row counts on the tabs. Only the table and tree renderers show them today, so
// on any other view the two rows stay VISIBLE and greyed out with the reason
// (T1123) instead of vanishing -- a designer must be able to see the option
// exists and why it does nothing here.
function TabCountSwitches({ c, ch, supported, OnOffToggle }) {
  const on = !!c.showTabCounts;
  const hide = !!c.hideEmptyTabs;
  const row = (label, value, toggle, disabled) => (
    <div className={'flex items-center justify-between ' + (disabled ? 'opacity-50 pointer-events-none' : '')}>
      <span className="text-xs text-fg-2">{label}</span>
      <OnOffToggle on={value} toggle={toggle} />
    </div>
  );
  return (
    <div className="mt-2 space-y-1.5" data-tab-count-switches="">
      {row('Show counts on tabs', on, () => ch({ showTabCounts: !on }), !supported)}
      {row('Hide tabs with 0', hide, () => ch({ hideEmptyTabs: !hide }), !supported || !on)}
      <p className="text-xs text-fg-faint">
        {supported
          ? 'Counts load after the table, so the page opens as fast as before.'
          : 'Available in the Table and Tree views.'}
      </p>
    </div>
  );
}

function UserFiltersTab({ c, ch, tableId, viewType = null, widgetId = null, fieldsTableId = null }) {
  const cfgTableId = fieldsTableId ?? c.tableId;
  const tabs    = c.userTabs      ?? [];
  const drops   = c.userDropdowns ?? [];
  const allTab  = c.allTab        ?? null;
  const tabsOn  = c.userTabsEnabled      !== false;
  const dropsOn = c.userDropdownsEnabled !== false;
  const [expandedTab,    setExpandedTab]    = useState(null);
  const [expandedDrop,   setExpandedDrop]   = useState(null);
  const [dropPickerOpen, setDropPickerOpen] = useState(false);
  const [dropSearch, setDropSearch] = useState('');
  const addDropBtnRef = useRef(null);
  const [brFields,       setBrFields]       = useState([]);
  const liveBool = useMemo(() => boolFieldIds(brFields), [brFields]);   // T1943: the schema's own yes/no fields
  const sensors = useDndSensors();

  useEffect(() => {
    if (!cfgTableId) return;
    // T1347: merge field_meta so the picker shows the same label as the grid.
    Promise.all([getBrFields(cfgTableId), getFieldMeta(cfgTableId).catch(() => null)])
      .then(([res, fm]) => { const meta = fm?.fields ?? {}; setBrFields((res?.fields ?? []).filter(holdsData).map(f => applyFieldMeta(f, meta[f.id] ?? {}))); })
      .catch(() => {});
  }, [cfgTableId]);

  // All columns (visible + hidden) from Baserow schema, labels from widget config if available
  const allCols = brFields.map(f => {
    const cfg = (c.columns ?? {})[f.id];
    return { id: f.id, label: fieldLabel(f, cfg) || f.id, uidt: f.uidt ?? '' };
  });
  const allColIds = new Set(allCols.map(col => col.id));
  const dateCols = allCols.filter(col => RANGE_DATE_UIDT.has(col.uidt));   // T2036: end-date candidates

  useEffect(() => {
    // prune dropdowns only if column no longer exists in schema (not just hidden).
    // Guard: bail until the Baserow schema has actually loaded. On (re)mount brFields
    // is [] until getBrFields resolves; pruning against an empty schema would treat
    // every configured dropdown as orphaned and wipe userDropdowns (config save-loss
    // on panel reopen / tab remount).
    if (brFields.length === 0) return;
    const valid = drops.filter(d => isChoiceDrop(d) || allColIds.has(d.fieldId));   // T2275: a choice dropdown has no field
    if (valid.length !== drops.length) ch({ userDropdowns: valid });
  }, [JSON.stringify(allCols.map(col => col.id))]); // eslint-disable-line

  const usedFieldIds     = new Set(drops.map(d => d.fieldId));
  const availableForDrop = allCols.filter(col => !usedFieldIds.has(col.id));

  const fieldSelectOptions = useMemo(() => {
    const map = {};
    brFields.forEach(f => {
      if (f.options?.length) map[f.id] = f.options.map(o => typeof o === 'object' ? { title: o.title ?? '', color: o.color ?? null } : { title: String(o), color: null });
    });
    return map;
  }, [brFields]);



  const addTab = () => {
    const id = 'tab_' + Math.random().toString(36).slice(2, 7);
    ch({ userTabs: [...tabs, { id, label: NEW_TAB_LABEL, icon: null, filters: { logicalOperator: 'and', conditions: [] } }] });
    setExpandedTab(id);
  };
  const updateAllTab = p => ch({ allTab: { ...(c.allTab ?? {}), ...p } });
  const updateTab = (id, p) => id === 'all' ? updateAllTab(p) : ch({ userTabs: tabs.map(t => t.id === id ? { ...t, ...p } : t) });
  const deleteTab = id => { if (id === 'all') return; ch({ userTabs: tabs.filter(t => t.id !== id) }); if (expandedTab === id) setExpandedTab(null); };
  // T132: 'all' renders as a normal sortable row alongside custom tabs. It's only
  // written into typeConfig.userTabs once the designer actually drags something
  // (reorderTabs below) -- until then withAllMarker synthesizes it as a leading
  // item so it's visible + draggable without a silent write-on-open. T1015: that
  // synthesis and the move itself moved to utils/userTabs, shared with the
  // in-place drag on the rendered strip -- two definitions of "where does All
  // sit" was one too many.
  const mergedTabs = withAllMarker(tabs);
  const displayTabs = mergedTabs.map(t => t.id === 'all'
    ? { id: 'all', label: allTab?.label ?? '', icon: allTab?.icon ?? null }
    : t);
  const reorderTabs = ({ active, over }) => {
    if (!over) return;
    const next = reorderUserTabs(tabs, active.id, over.id);
    if (next) ch({ userTabs: next });
  };
  const defaultTabId = c.defaultTabId ?? 'all';
  const setDefaultTab = id => ch({ defaultTabId: id });

  // T270: whether the end-user's pick survives leaving the section / a reload.
  // Absent config = the renderer's historical behaviour (see defaultPersistenceFor),
  // so opening this panel never silently rewrites an untouched widget.
  const remembers = !isResetPersistence(c.filterPersistence ?? defaultPersistenceFor(viewType));
  const setRemembers = on => ch({ filterPersistence: on ? PERSIST_REMEMBER : PERSIST_RESET });

  const PICKER_DEF = { SingleSelect: 'single_select_is_any_of', MultiSelect: 'multiple_select_has', LinkToAnotherRecord: 'link_row_has' };
  const addDrop = col => {
    const id  = 'drop_' + Math.random().toString(36).slice(2, 7);
    const ops = getOperators(col.uidt, brFields.find(f => f.id === col.id));   // T985
    const defOp = PICKER_DEF[col.uidt] ?? ops[0]?.value ?? 'equal';
    const brField = brFields.find(f => f.id === col.id);
    const linkRowTableId = brField?.link_row_table_id ?? null;
    ch({ userDropdowns: [...drops, { id, fieldId: col.id, fieldUidt: col.uidt, label: col.label, defaultCondition: defOp, defaultValues: [], linkRowTableId }] });
    setDropPickerOpen(false);
    setDropSearch('');
    setExpandedDrop(id);
  };
  const addChoiceDrop = () => {   // T2275
    const d = newChoiceDrop();
    ch({ userDropdowns: [...drops, d] });
    setDropPickerOpen(false);
    setDropSearch('');
    setExpandedDrop(d.id);
  };
  const deleteDrop  = id => ch({ userDropdowns: drops.filter(d => d.id !== id) });
  const updateDrop  = (id, p) => ch({ userDropdowns: drops.map(d => d.id === id ? { ...d, ...p } : d) });
  const reorderDrops = ({ active, over }) => {
    if (!over) return;
    const next = moveById(drops, active.id, over.id);
    if (next) ch({ userDropdowns: next });
  };

  const OnOffToggle = ({ on, toggle }) => (
    <button onClick={toggle}
      className={"relative inline-flex h-4 w-7 shrink-0 rounded-full border-2 border-transparent transition-colors cursor-pointer " + (on ? 'bg-accent' : 'bg-surface-2')}>
      <span className={"pointer-events-none inline-block h-3 w-3 rounded-full bg-surface shadow-sm transform transition-transform " + (on ? 'translate-x-3' : 'translate-x-0')} />
    </button>
  );

  return (
    <div className="space-y-4">
      {/* TABS */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <p className="text-xs font-semibold text-fg-muted uppercase tracking-wide">Filter tabs</p>
            <OnOffToggle on={tabsOn} toggle={() => ch({ userTabsEnabled: !tabsOn })} />
          </div>
          {tabsOn && <button onClick={addTab} className="flex items-center gap-1 text-xs text-accent hover:text-accent-strong font-medium"><Plus size={12}/> Add tab</button>}
        </div>
        {tabsOn && (
          <>
            {tabs.length === 0 && <p className="text-xs text-fg-faint italic py-1">No custom tabs yet — add one, or drag &apos;All&apos; below to reposition it.</p>}
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorderTabs}>
              <SortableContext items={displayTabs.map(t => t.id)} strategy={verticalListSortingStrategy}>
                <div className="space-y-1.5">
                  {displayTabs.map(tab => (
                    <SortableTabItem key={tab.id} id={tab.id}
                      tab={tab} expandedTab={expandedTab} setExpandedTab={setExpandedTab}
                      updateTab={updateTab} deleteTab={deleteTab} tableId={tableId}
                      isDefault={defaultTabId === tab.id} onSetDefault={setDefaultTab}/>
                  ))}
                </div>
              </SortableContext>
            </DndContext>
            <TabCountSwitches c={c} ch={ch} supported={viewType === 'table' || viewType === 'tree'} OnOffToggle={OnOffToggle} />
          </>
        )}
      </div>

      <div style={{height:1, background:'var(--surface-2)'}}/>

      {/* DROPDOWNS */}
      <div>
        <div className="flex items-center justify-between mb-2">
          <div className="flex items-center gap-2">
            <p className="text-xs font-semibold text-fg-muted uppercase tracking-wide">Filter dropdowns</p>
            <OnOffToggle on={dropsOn} toggle={() => ch({ userDropdownsEnabled: !dropsOn })}/>
          </div>
          {dropsOn && (
            <div className="relative">
              <button ref={addDropBtnRef} onClick={() => setDropPickerOpen(o => !o)} className="flex items-center gap-1 text-xs text-accent hover:text-accent-strong font-medium">
                <Plus size={12}/> Add dropdown
              </button>
              {dropPickerOpen && (
                <SmartPortal anchor={addDropBtnRef} placement="bottom-end" onClose={() => { setDropPickerOpen(false); setDropSearch(''); }}>
                  <div
                    style={{ width: 220 }}
                    data-portal="true"
                    className="bg-popover border border-line rounded-xl shadow-menu">
                    <div className="px-2 pt-2 pb-1">
                      <input autoFocus value={dropSearch} onChange={e => setDropSearch(e.target.value)}
                        onKeyDown={e => { if (e.key === 'Escape') { setDropPickerOpen(false); setDropSearch(''); } }}
                        placeholder="Search columns..."
                        className="w-full text-xs px-2 py-1.5 border border-line rounded-lg bg-surface outline-none focus:border-accent/60"/>
                    </div>
                    <div className="py-1 max-h-52 overflow-y-auto">
                      {/* T2275: not a column -- a list of named options, each a filter like a tab */}
                      <button onClick={addChoiceDrop} title="Named options, each one a filter (like tabs)"
                        className="w-full text-left px-3 py-1.5 text-xs text-accent hover:bg-accent-bg hover:text-accent-strong border-b border-line">Choice list (named filters)</button>
                      {availableForDrop
                        .filter(col => col.label.toLowerCase().includes(dropSearch.toLowerCase()))
                        .map(col => (
                          <button key={col.id} onClick={() => addDrop(col)}
                            className="w-full text-left px-3 py-1.5 text-xs text-fg-2 hover:bg-accent-bg hover:text-accent-strong">{col.label}</button>
                        ))
                      }
                      {availableForDrop.filter(col => col.label.toLowerCase().includes(dropSearch.toLowerCase())).length === 0 && (
                        <p className="px-3 py-2 text-xs text-fg-faint italic">No columns found</p>
                      )}
                    </div>
                  </div>
                </SmartPortal>
              )}
            </div>
          )}
        </div>
        {dropsOn && (
          <>
            {drops.length === 0 && <p className="text-xs text-fg-faint italic py-1">No dropdowns yet.</p>}
            <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={reorderDrops}>
              <SortableContext items={drops.map(d => d.id)} strategy={verticalListSortingStrategy}>
                <div className="space-y-1.5">
                  {drops.map(drop => isChoiceDrop(drop) ? (
                    <SortableChoiceDropItem key={drop.id} id={drop.id} drop={drop}
                      expandedDrop={expandedDrop} setExpandedDrop={setExpandedDrop}
                      updateDrop={updateDrop} deleteDrop={deleteDrop} tableId={cfgTableId}/>
                  ) : (   // liveBool: T1943, the schema's own yes/no fields
                    <SortableDropItem key={drop.id} id={drop.id}
                      drop={drop} expandedDrop={expandedDrop} setExpandedDrop={setExpandedDrop}
                      ops={getOperators(drop.fieldUidt ?? '', brFields.find(f => f.id === drop.fieldId))}
                      fieldSelectOptions={fieldSelectOptions}
                      updateDrop={updateDrop} deleteDrop={deleteDrop} tableId={cfgTableId} widgetId={widgetId}
                      isBool={isBoolDrop(drop, liveBool)} dateCols={dateCols}/>
                  ))}
                </div>
              </SortableContext>
            </DndContext>
            {allCols.length === 0 && <p className="text-xs text-fg-faint italic mt-1">Configure columns first.</p>}
          </>
        )}
      </div>

      <div style={{height:1, background:'var(--surface-2)'}}/>

      {/* T270: PERSISTENCE -- decides what "default" means at runtime */}
      <div>
        <div className="flex items-center gap-2 mb-1">
          <p className="text-xs font-semibold text-fg-muted uppercase tracking-wide">Remember selection</p>
          <OnOffToggle on={remembers} toggle={() => setRemembers(!remembers)}/>
          {/* T1112: the entry's text is a function of the toggle -- the ON and
              OFF cases describe opposite runtime behaviour, so one string could
              not serve both. params flows straight into registry.js. */}
          <HelpTip id="filters.rememberSelection" params={{ on: remembers }} />
        </div>
      </div>
    </div>
  );
}

export default UserFiltersTab;
