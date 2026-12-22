// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/ListView/index.jsx
// "List" view renderer for multi-view ('data') widgets (E7 S0-S2). Renders rows
// as a VERTICAL, VIRTUALIZED stack of MiniatureCard tiles -- the left-panel
// building block of the master-detail page AND a standalone view type on any
// data widget. Unlike Miniatures (small fixed stack, own fetch) this is a
// TableGrid-SUBSET ORCHESTRATOR: it consumes the SAME hooks as the grid
// (useTableFilters BEFORE useTableData; useTableSortGroup AFTER useTableData,
// BEFORE useReactTable) and mounts the SAME TableToolbar, so developer filters,
// user tabs/dropdowns, quick filters, search, sort, scopeRowIds and SSE refetch
// behave exactly like the table view on the same table. Render is windowed from
// day one (F13 pattern, @tanstack/react-virtual) so 6.8k-row tables scroll
// smoothly. Sort/group persistence uses the grid's localStorage keys, scoped
// since T1255 to widget instance + active view (edablo_sort_{tableId}__{scope} /
// edablo_user_group_{tableId}__{scope}) -- before that they were per-tableId and
// this comment called the resulting cross-widget bleed "known + accepted".
// It was a bug: grouping one widget grouped every other widget on that table.
//
// config keys (view.typeConfig + shared, flattened by viewToFlat):
//   tableId, filters (shared, filter OBJECT -> toWhereString here like
//   widgets/Table does), setupSort, grouping, photoFieldId/photoSide,
//   slot1FieldId/slot2Fields (v2) or lines (legacy), colorRules, allowEnlarge,
//   recordLayoutId, allowAdd/allowCopy/allowDelete (S2 row ops: card context
//   menu + "+ Add record" footer -> record form if the table has one, else
//   quick-create), buttons (S2 header action buttons, Table-widget parity),
//   userTabs/userDropdowns(+Enabled), userFilterButton,
//   quickFilterFields, allowUserSearch/Sort/Grouping.
// S4 CLICK CONTRACT (Levels tree). Depth 0 = a ROOT row of this view -> reuse
//   the flat list's own handleCardClick: master-detail selection
//   (onRecordSelect) when the shell provides it, else edablo:open-record WITH the
//   view's prev/next row ids + the configured record layout. Deeper nodes belong
//   to ANOTHER table: open their record plainly (no nav ids — a child list is a
//   link value, not this view's row model).
//   T1579 (decyzja opiekuna projektu 2026-09-07): a deeper node opens in the layout picked
//   for ITS OWN level -- chain[depth-1].recordLayoutId, read off the same shelf
//   as that level's card and its filter (utils/levelsChain levelLayoutOf). That
//   is T1464's contract moved one level down, so the whole tree obeys ONE rule:
//   no layout, no open -- and no affordance either. LevelsTree answers that per
//   NODE from the chain it already holds; this file supplies only the ROOT's
//   answer (rootCanOpen), because depth 0 is the widget's own table.
//   The root layout is never borrowed for a child: it belongs to the root TABLE,
//   and the table pin is deliberately last in "explicit > widget > pin".
//   `widgetId` still rides along on the deep event, and that is load-bearing
//   rather than tidy: dropping it to let RecordHostStack fall through to the pin
//   would make the opened record UNSAVEABLE -- the server refuses a write with
//   no widget context (T1269, `_require_widget_op`, 403 "This request does not
//   say which widget it comes from"), and the failure would surface on the first
//   edit, in another file.
//   T1633: the FLAT list obeys the same rule. `clickable` used to read
//   `allowEnlarge` alone, so a card with no layout picked carried a pointer, a
//   hover and a <button> tag and its click did NOTHING -- a silent dead click,
//   which is worse than what T1464 fixed: there the click went somewhere wrong,
//   here it goes nowhere and says nothing, and a user cannot tell that from "it
//   has not loaded yet". `onRecordSelect` stays OUTSIDE the gate on purpose:
//   master-detail SELECTION is not an open-record and needs no layout, and the
//   one place on a client tenant where these cards are clicked today (northwind,
//   "Panel Pracownika") reaches them through exactly that prop -- a gate one
//   line too high would take its click away.
// props: scopeRowIds (E1 S7a), viewNav, onVisibleRowsChange, and the
//   master-detail selection contract via rendererProps (ViewRouter spreads):
//   selectedRowId + onRecordSelect present -> highlight + callback on click;
//   absent -> edablo:open-record like Miniatures (gated allowEnlarge).
//
// All field references are STRING field_XXXX (D3) -- photoFieldId,
// slot1FieldId, slot2Fields[].fieldId resolve through schemaMap[fieldId].
// visibleCols for the toolbar panels is synthesized from the LIVE schema (a
// list has no column config), deviating from useTableColumns on purpose.

import { useState, useMemo, useEffect, useRef, useContext, useCallback } from 'react';
import { fieldLabel } from '../../utils/fieldMeta';   // T1347
import { useHeightCap } from '../useHeightCap';
// T1209: composed on the NATIVE v9 API, off the deprecated `/legacy` bridge that
// T1198 used to cross the major. This view only ever asks the table for row
// models, so its slot list is the SMALLER of the two rewritten here: sorting and
// global filtering, no column features -- the list renders cards, not columns
// (verified: no getSize / getHeaderGroups / flexRender call in this file).
import {
  useTable, createSortedRowModel, createFilteredRowModel,
  rowSortingFeature, globalFilteringFeature,
} from '@tanstack/react-table';
import { useVirtualizer } from '@tanstack/react-virtual';

// STABLE empty fallbacks for useReactTable inputs — inline `?? []` creates a
// fresh reference every render while data/columns are loading, the documented
// TanStack v8 infinite re-render trigger (livelocked the main thread on real
// machines when the user interacted mid-load; see TableGrid.jsx EMPTY_COLS
// note, 2026-07-03). Never inline `?? []` into useReactTable options.
const EMPTY_ROWS = [];
const EMPTY_COLS = [];
import { LayoutList, ChevronRight, Plus } from 'lucide-react';
import { resolveAddActions } from '../../utils/addActions';   // T302
import MiniatureCard from '../../components/MiniatureCard';
import useCardActions, { CardQuickActions } from '../../hooks/useCardActions';   // T1836
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render
import LevelsTree from './LevelsTree';
import { levelsActive, levelLayoutOf } from '../../utils/levelsChain';
import { groupableCols } from '../../utils/groupableFields';   // T876
import TableToolbar from '../../components/table/TableToolbar';
import { TableGridToolbarProvider } from '../../components/table/TableGridContext';   // T1479: the toolbar's boundary
import RowContextMenu from '../../components/table/RowContextMenu';
import { makeComputeRowStatus } from '../../components/table/rowStatus';   // T885
import TableOverlays from '../../components/table/TableOverlays';
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';
import { useRowOps } from '../../hooks/useRowOps';
import useOpenRecord from '../../hooks/useOpenRecord';
import { getRecordForms } from '../../api/builder';
import { usePageSSE } from '../../hooks/usePageSSE';
import { PageIdContext } from '../../context/PageIdContext';
import { useAuth } from '../../context/AuthContext';
import { usePreview } from '../../context/PreviewContext';
import { canEditInterface } from '../../utils/roles';
import { useTableData } from '../../hooks/useTableData';
import usePrintState from '../../hooks/usePrintState';           // T45 S6
import { cardDefOf, printFieldIds, printableColorRules } from '../../utils/printState';
import useTableFilters from '../../hooks/useTableFilters';
import { deriveFilterPrefill } from '../../utils/filterPrefill';   // T863: create-form seed from active filters
import useUserFilters from '../../hooks/useUserFilters';
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';   // T1012/T1014
import useUserFilterReorder from '../../hooks/useUserFilterReorder';   // T1015
import useTableSortGroup from '../../hooks/useTableSortGroup';
import { tableStateKey } from '../../utils/storage';   // T1995: search term key, same scope as the sort
import useTablePanels from '../../hooks/useTablePanels';
import { rowPaint, groupDisplayValue, channelBlinkStyle } from '../../components/table/tableHelpers';
import { toWhereString } from '../../components/FilterControl/utils';
import { useTheme } from '../../context/ThemeContext';
import { useTranslation } from 'react-i18next';
import { showToast } from '../../utils/toast';
import { longPressProps } from '../../utils/longPress';   // T711
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import { displayOrderIds } from '../../utils/displayOrder';   // T1866
import { toolbarTitleCls } from '../../utils/textSizes';   // T2304: title size / alignment in the toolbar

// The visible (sorted + filtered + grouped) row ids, independent of group
// collapse. Two readers -- the master-detail shell's auto-select and the record
// view's prev/next -- held a copy each (folded into one by T1836). T1866: it read
// getFilteredRowModel(), which is PRE-sort in TanStack; see utils/displayOrder.
const filteredRowIds = (table, groupTree) => displayOrderIds(table.getRowModel().rows, groupTree);
import { defaultTitleMode } from '../../utils/titleModeDefaults';

const CARD_GAP = 6;
const CARD_H = 64; // MiniatureCard fixed height
const GROUP_H = 30; // group separator row height

export default function ListView({
  config = {}, viewNav, actionWidgetId = null, widgetId = null, viewScopeId = null,
  onHeightChange, scopeRowIds = null, onVisibleRowsChange = null, fullBleed = false,
  selectedRowId = null, onRecordSelect = null, onRowsDeleted = null,
  onUnlinkRow = null, onRowsCreated = null, toolbarSlot = null, parentCtx = null,
  onTypeConfigChange = null,   // T1015: in-place reorder of the filter strips
}) {
  const {
    tableId, filters, setupSort = [], grouping = null,
    photoFieldId = null, photoSide = 'left',
    slot1FieldId = null, slot2Fields = null, lines,
    colorRules = EMPTY_OBJECT, allowEnlarge = true, recordLayoutId = null, recordSectionId = null,
    allowAdd = false, allowAddRow, allowCreateRecord, allowCopy = false, allowDelete = false,
    addViaForm, addFormId,
    buttons = [],
    title, titleMode = defaultTitleMode('list'), headingSize, align = 'left',
    userTabs = [], userDropdowns = [], allTab = null, defaultTabId = null,
    filterPersistence = 'remember',   // T270
    userTabsEnabled = true, userDropdownsEnabled = true,
    userFilterButton = false, quickFilterFields = [],
    allowUserSearch = false, allowUserSort = false, allowUserGrouping = false,
    levels = null,
    aiExtract = null,            // T25: {sourceFieldId, mapping} -> row menu "AI extract"
    cardActions = null,          // T1836: swipe / desktop-button quick actions (utils/cardActions.js)
  } = config;
  const wId = actionWidgetId || widgetId;
  // T1255: sort/grouping session state is scoped to this representation (widget
  // instance + active view), exactly as in the grid -- see useTableSortGroup.
  const stateScopeId = [actionWidgetId, viewScopeId].filter(Boolean).join('__') || null;
  // T17 D-A (S4): Levels and grouping are mutually exclusive — Levels IS the
  // hierarchy. With levels on, the group pipeline is fed null (owner grouping)
  // and the toolbar's Group control is hidden (user grouping), so no group
  // headers can wrap the tree. Sort still orders the root level. The levels=off
  // path passes the raw config values -> byte-identical to before.
  const levelsOn = levelsActive(levels);
  const effGrouping = levelsOn ? null : grouping;
  const effAllowUserGrouping = levelsOn ? false : allowUserGrouping;
  const emitOpenRecord = useOpenRecord();
  const whereStr = useMemo(() => toWhereString(filters) || '', [filters]);

  const { user } = useAuth();
  const { previewMode } = usePreview();
  // T63-S2: list-widget design mode follows the `designer` capability, not owner-only.
  const editMode = canEditInterface(user, previewMode);

  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : [], { rowLevel: true });   // T1984: rows merged in useTableData
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { t } = useTranslation('common');
  const { t: tt } = useTranslation('table');   // T293: formLoadFailed toast
  // End-user view: hidden tabs/dropdowns are dropped (widgets/Table parity).
  const visibleUserTabs      = useVisibleUserTabs(userTabs);   // T1012: hidden + role allowlist, one definition
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: the FULL config lists go in -- the toolbar below renders the visible
  // ones, and resolving a move against those would drop what this session
  // cannot see.
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });

  // -- TableGrid-subset state the shared hooks expect ------------------------
  const [sorting, setSorting] = useState(() => (setupSort?.length ? setupSort : []));
  const [hasUserSort, setHasUserSort] = useState(false);
  const [fieldTypes, setFieldTypes] = useState({});
  const [fieldOptions, setFieldOptions] = useState({});
  const [, setRichTextCols] = useState(new Set());
  const [, setColLabels] = useState({});
  const [, setColLocked] = useState({});
  const fieldTitlesRef = useRef({});
  const schemaMapRef = useRef({});
  const setupSortRef = useRef(setupSort);
  setupSortRef.current = setupSort;
  const activeSortRef = useRef(sorting);
  useEffect(() => { activeSortRef.current = sorting; }, [sorting]);
  const widgetColConfigRef = useRef(null); // list has no column config -> all fields

  // Live-apply owner default sort changes from the config panel (TableGrid parity).
  const _setupSortKey = JSON.stringify(setupSort ?? []);
  const _setupSortFirstRun = useRef(true);
  useEffect(() => {
    if (_setupSortFirstRun.current) { _setupSortFirstRun.current = false; return; }
    setSorting(setupSort?.length ? setupSort : []);
    setHasUserSort(false);
  }, [_setupSortKey]); // eslint-disable-line

  // -- Curated user filters (tabs + dropdowns): single source shared with TableGrid (T88 S0).
  // Feed the already-visible lists in (hook re-filters idempotently); LS keys stay wId-scoped.
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    tabFilterStr, dropFilterStr,
    activeTabFilters, dropdownConditions,   // T863: structured curated layers for the create-form prefill
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey: wId, defaultTabId, filterPersistence,
  });

  // -- Toolbar panel state (S8.1 hook reuse) ---------------------------------
  const {
    filterPanelOpen, setFilterPanelOpen,
    groupPanelOpen, setGroupPanelOpen,
    sortPanelOpen, setSortPanelOpen,
    rhPanelOpen, setRhPanelOpen,
    searchOpen, setSearchOpen,
    internalSearch, setInternalSearch,
    toolbarRef, groupBtnRef, sortBtnRef, rhBtnRef, filterBtnRef, searchInputRef,
  } = useTablePanels({ searchKey: (stateScopeId && filterPersistence !== 'reset') ? tableStateKey('edablo_search_', tableId, stateScopeId) : null });   // T1995: follows "Remember selection"

  // Server filter derivation: developer AND user AND quick AND tab AND dropdown.
  const {
    userConditions, setUserConditions,
    quickFilterValues, setQuickFilterValues,
    quickConditions,
    effectiveFilters,
  } = useTableFilters({
    filters: whereStr, quickFilterFields, fieldTypes, schemaMapRef,
    tabFilterStr, dropFilterStr,
  });

  const {
    brSourceId, brRows, setBrRows, brColDefs, colsReady, dataKeyRef,
  } = useTableData({
    tableId, effectiveFilters, dataColConfigKey: null,
    scopeId: stateScopeId,
    pageId, widgetId: wId,
    widgetColConfigRef, setupSortRef, setupSort, lastEvent,
    fieldTypes, grouping: effGrouping, allowUserGrouping: effAllowUserGrouping, allowUserSort,
    fieldTitlesRef, schemaMapRef,
    setFieldTypes, setFieldOptions, setRichTextCols,
    setColLabels, setColLocked, setSorting,
    activeSortRef, scopeRowIds,
  });

  const quick = useCardActions({ config: cardActions, schemaMap: schemaMapRef.current, tableId: brSourceId ?? tableId, pageId, widgetId: wId, rows: brRows });   // T1836: writes go where the ROWS came from (brSourceId), like the row menu
  // Sort persistence + grouping engine (same hook as the grid; keys scoped per representation, T1255).
  const {
    userGroupingState, setUserGrouping,
    isGroupCollapsed, toggleGroupCollapsed,
    collapseAllGroups, expandAllGroups, anyGroupCollapsed,
    collapseOverrides, collapseBaseline,
    activeGrouping,
    buildGroupTree, flattenGroupRender,
    handleSortingChange, resetUserSort,
  } = useTableSortGroup({
    tableId, scopeId: stateScopeId, allowUserSort, grouping: effGrouping,
    setSorting, setHasUserSort, setupSortRef,
    dataKeyRef, fieldTitlesRef, schemaMapRef,
  });

  // Toolbar panels list every field of the live schema (a list has no column
  // config, so useTableColumns' widgetColConfig-derived visibleCols would be
  // empty -- synthesize instead; fieldTypes keys = field_XXXX, D3).
  const visibleCols = useMemo(() =>
    Object.values(schemaMapRef.current).map(f => ({
      id: String(f.id),
      label: fieldLabel(f),   // T264 order, T1347 one function
      type: fieldTypes[f.id] ?? 'text',
      uidt: f.uidt ?? '',
    })),

    [fieldTypes]);
  // T876: same shared rule as the table widget and the designer picker.
  const groupableVis = useMemo(() => groupableCols(visibleCols), [visibleCols]);

  // Held, not rebuilt per render: `useTable` reads this as the table's shape.
  const [tableFeatures] = useState(() => ({
    rowSortingFeature, globalFilteringFeature,
    sortedRowModel: createSortedRowModel(),
    filteredRowModel: createFilteredRowModel(),
  }));
  const table = useTable({
    data: brRows ?? EMPTY_ROWS, columns: brColDefs ?? EMPTY_COLS,   // STABLE fallbacks (inline ?? [] = TanStack livelock, see module note)
    state: { sorting, globalFilter: internalSearch },
    onSortingChange: handleSortingChange,
    features: tableFeatures,
  }, (s) => s);   // identity selector = the breadth the v8 bridge had

  // ── Grouping pipeline (E7 S2, grid parity) ─────────────────────────────────
  const groupTree = useMemo(() => {
    if (!activeGrouping || !colsReady) return null;
    return buildGroupTree(table.getRowModel().rows, activeGrouping);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeGrouping, brRows, sorting, internalSearch, colsReady]);
  const renderItems = useMemo(() => {
    if (!activeGrouping || !groupTree) return table.getRowModel().rows.map(row => ({ type: 'row', row, depth: 0 }));
    return flattenGroupRender(groupTree, isGroupCollapsed);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [groupTree, collapseOverrides, collapseBaseline, activeGrouping, brRows, sorting, internalSearch, colsReady]);
  const anyCollapsed = anyGroupCollapsed(groupTree);

  // T45 S6: print AS a list of cards (the same MiniatureCard definition the rows use),
  // with the live filter / sort / search / grouping -- not as a table.
  usePrintState(wId, () => {
    if (!tableId) return null;
    const card = cardDefOf(config);
    return {
      kind: 'view', viewType: 'list', tableId,
      filters: effectiveFilters || '',
      scopeRowIds: Array.isArray(scopeRowIds) ? scopeRowIds : null,
      sort: (sorting || []).map(s => ({ fieldId: s.id, desc: !!s.desc })),
      search: internalSearch || '',
      groupBy: (activeGrouping || []).map(g => ({ fieldId: g.fieldId, desc: !!g.desc })),
      rowOrder: (table?.getRowModel?.().rows || []).map(r => r?.original?.Id).filter(v => v != null),
      fieldIds: printFieldIds(card, [colorRules?.backgroundField, colorRules?.leftBorderField]),
      card,
      colorRules: printableColorRules(colorRules),   // T288: cards keep their colour on paper
      title: titleMode !== 'off' ? (title || '') : '',
    };
  });

  // T894: seeding effect removed (grid parity) -- useTableSortGroup resolves each
  // group's collapse state at render time.

  // ── Fresh-row highlights (slim TableGrid parity) ───────────────────────────
  const [freshDups, setFreshDups] = useState({});
  const freshDupIdSet = useMemo(() => new Set(Object.keys(freshDups).map(Number)), [freshDups]);
  useEffect(() => {
    if (freshDupIdSet.size === 0) return;
    const handler = (e) => { if (!e.target.closest('[data-fresh-dup]')) setFreshDups({}); };
    document.addEventListener('click', handler, true);
    return () => document.removeEventListener('click', handler, true);
  }, [freshDupIdSet]);
  const computeRowStatus = (row) => {
    // T885: this used to be a verbatim copy of TableGrid's predictor (which
    // rowStatus.js already extracted), so the same `boolean` bug had to be fixed
    // twice. One factory, one place to fix -- ListView keeps its own wrapper only
    // to feed the VISIBLE dropdown subset.
    return makeComputeRowStatus({
      userDropdownsEnabled,
      userDropdowns: visibleUserDropdowns,
      dropdownValues,
      dataKeyRef,
      fieldTitlesRef,
    })(row);
  };

  // Keep fresh rows next to their source (duplicate after source; TableGrid parity).
  const displayItems = useMemo(() => {
    if (freshDupIdSet.size === 0) return renderItems;
    const result = [...renderItems];
    [...freshDupIdSet].forEach(freshId => {
      const entry = freshDups[freshId];
      const freshIdx = result.findIndex(it => it.type==='row' && (it.row.original.Id ?? it.row.original.id) === freshId);
      if (freshIdx === -1) return;
      if (entry?.pos === 'stay') {
        const targetIdx = entry.posIdx ?? freshIdx;
        if (targetIdx === freshIdx) return;
        const [removed] = result.splice(freshIdx, 1);
        result.splice(Math.min(targetIdx, result.length), 0, removed);
        return;
      }
      const srcId = entry?.srcId;
      if (!srcId) return;
      const srcIdx = result.findIndex(it => it.type==='row' && (it.row.original.Id ?? it.row.original.id) === srcId);
      if (srcIdx === -1) return;
      const [removed] = result.splice(freshIdx, 1);
      const ns = result.findIndex(it => it.type==='row' && (it.row.original.Id ?? it.row.original.id) === srcId);
      let ins = ns + 1;
      while (ins < result.length && result[ins]?.type==='row' && freshDupIdSet.has(result[ins].row.original.Id ?? result[ins].row.original.id) && freshDups[result[ins].row.original.Id ?? result[ins].row.original.id]?.srcId === srcId) ins++;
      result.splice(ins, 0, removed);
    });
    return result;
  }, [renderItems, freshDupIdSet, freshDups]);

  // Report visible (sorted+filtered) row ids upward -- the master-detail shell
  // uses this for auto-select-first; signature guard avoids loops. Grid parity:
  // display order (T1866), independent of group collapse.
  const _visRowsSig = useRef('');
  useEffect(() => {
    if (!onVisibleRowsChange) return;
    const ids = filteredRowIds(table, groupTree);
    const sig = ids.join(',');
    if (sig === _visRowsSig.current) return;
    _visRowsSig.current = sig;
    onVisibleRowsChange(ids);
  });

  // ── Row ops + context menu + delete confirm (E7 S2) ────────────────────────
  const [selectedRows, setSelectedRows] = useState(() => new Set());
  const [rowMenuOpenId, setRowMenuOpenId] = useState(null);
  const [rowMenuAnchor, setRowMenuAnchor] = useState(null);
  const [confirmDeleteState, setConfirmDeleteState] = useState(null);
  const getLabel = useCallback((id) => fieldLabel(schemaMapRef.current[id]) || String(id), []);   // T264 order, T1347 one function
  const navRowsGetterRef = useRef(null);
  navRowsGetterRef.current = () => filteredRowIds(table, groupTree);
  const {
    handleAddRow, handleDuplicateRow, handleBulkDuplicate,
    execDelete, handleInsertAbove, handleInsertBelow,
    handleCopyCells, handleEnlargeRow,
  } = useRowOps({
    brSourceId, brRows, setBrRows,
    selectedRows, setSelectedRows,
    setFreshDups, computeRowStatus,
    table, widgetColConfigRef, dataKeyRef,
    colHidden: {}, getLabel,
    pageId, actionWidgetId: wId,
    recordLayoutId,
    recordSectionId,
    getNavRowsRef: navRowsGetterRef,
    onRowsCreated,
  });

  // E7 S3: notify the master-detail shell which row ids were deleted so it can
  // clear a deleted selection (filter-excluded rows must NOT clear it -- spec
  // 1.11c -- so the visible-rows signal alone cannot distinguish). execDelete
  // swallows server errors internally (optimistic restore + toast), so a rare
  // failed delete still notifies; the shell then just re-selects, harmless.
  const execDeleteNotify = async (ids) => {
    await execDelete(ids);
    if (onRowsDeleted && ids?.length) onRowsDeleted(ids);
  };

  // T302: two INDEPENDENT footer actions, Calendar parity -- Add row (blank,
  // instant) and Create record (form; row created on save, never a silent
  // quick-add). Each has its own toggle + role perms; legacy `allowAdd` + mode
  // is mapped by resolveAddActions.
  const addActions = resolveAddActions({ allowAdd, allowAddRow, allowCreateRecord, addFormId, addViaForm });
  const onCreateRecord = async () => {
    if (!tableId) return;
    const detail = {
      tableId, pageId, widgetId: actionWidgetId || widgetId,   // T1639: the widget this create came from
      // T945: the host record of a linked-view embed, so a link field pointing
      // back at it opens filled instead of blank. onRowsCreated below still
      // covers the form that has no such field.
      parentCtx,
      onCreated: (row) => {
        const nid = row?.rowId ?? row?.Id ?? row?.id;
        if (nid == null) return;
        // T1167: a form with a key field may have UPDATED an existing row. That
        // row is not new, and may already be in this list -- appending it would
        // show the same record twice.
        if (row?.created === false) {
          setBrRows(prev => prev ? prev.map(r => ((r?.Id ?? r?.id) === nid ? { ...r, ...row } : r)) : prev);
          onRowsCreated?.([nid]);
          return;
        }
        setBrRows(prev => prev ? [...prev, row] : [row]);
        setFreshDups(prev => ({ ...prev, [nid]: { srcId: null, pos: 'end', ...computeRowStatus(row) } }));
        // Linked-records embed: attach the freshly created child to the host
        // record's link field (else it is an orphan, like the blank-add path
        // which useRowOps already links via onRowsCreated).
        onRowsCreated?.([nid]);
      },
    };
    // T863: seed the form from the ACTIVE filter layers (developer tree +
    // curated tab + dropdowns + ad-hoc conditions + quick filters). Best-effort;
    // the form-side gate keeps the seed to fields the form shows.
    try {
      const prefill = await deriveFilterPrefill([
        filters,
        activeTabFilters,
        { conditions: dropdownConditions },
        userConditions,
        { conditions: quickConditions },
      ], schemaMapRef.current, { tableId });   // T934: resolve link titles -> ids
      if (Object.keys(prefill).length) detail.initialValues = prefill;
    } catch { /* open the form unseeded */ }
    if (addActions.formId) {
      try {
        const r = await getRecordForms(tableId);
        const forms = Array.isArray(r?.forms) ? r.forms : [];
        const picked = forms.find((f) => String(f.formId) === String(addActions.formId)) || null;
        if (!picked) { showToast(tt('toast.formLoadFailed')); return; }  // stale pin: do not fall through
        detail.formId = picked.formId;
      } catch { showToast(tt('toast.formLoadFailed')); return; }
    }
    window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail }));
  };

  // ── Header action buttons ── T787: one strip for every page widget; the
  // visibility split + useActions wiring live in components/WidgetActionButtons.
  const actionButtons = widgetActionButtons(buttons);

  // -- Card pieces (Miniatures parity) ---------------------------------------
  const effectiveLines = useMemo(() => {
    const ls = Array.isArray(lines) ? lines.filter(l => l && Array.isArray(l.fields) && l.fields.length) : [];
    if (ls.length) return ls;
    const primary = Object.values(schemaMapRef.current).find(f => f.primary);
    return primary ? [{ size: 'main', fields: [{ fieldId: primary.id }] }] : [];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lines, fieldTypes]);

  const cardStyle = useCallback((row) => {
    const out = {};
    const sm = schemaMapRef.current;
    // T276: rules first, then colorRules.<channel>Field (single-select fallback);
    // fromField hues are the final chip color, rule hues keep the pastel mix.
    const { bg: _bg, border: _bd, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, row, sm, _isDark);
    if (_bg) Object.assign(out, { background: _bgColor }, _ink);
    if (_bd) out.borderLeft = '3px solid ' + _bd.hue;
    Object.assign(out, channelBlinkStyle(_bg, out.background, _bd) ?? {});
    return out;
  }, [colorRules, _isDark]);

  // T1464: same shape as the six widgets gated first, so ONE contract covers
  // them all and test_open_record_layout.cjs recognises it without being
  // taught a second spelling.
  const canOpen = !!recordLayoutId;
  const handleCardClick = useCallback((row) => {
    const rowId = row?.Id ?? row?.id;
    if (rowId == null) return;
    if (onRecordSelect) { onRecordSelect(row); return; }
    if (!allowEnlarge) return;
    // T1464: root rows join the rest -- no layout picked, no affordance.
    // The DEEP path below is deliberately NOT gated this way: those rows belong
    // to another table, and this widget's recordLayoutId is the ROOT table's, so
    // requiring it there would refuse an open that is legitimate. That half needs
    // its own answer -- which layout serves a child table -- and is T1579.
    if (!canOpen) return;
    const ids = navRowsGetterRef.current ? navRowsGetterRef.current() : [];
    emitOpenRecord({
      tableId, rowId, pageId, widgetId: wId,
      layoutId: recordLayoutId ?? null,
      sectionId: recordSectionId ?? undefined,
      rowIds: ids, rowIndex: Math.max(0, ids.indexOf(rowId)),
    });
  }, [onRecordSelect, allowEnlarge, tableId, pageId, wId, recordLayoutId, recordSectionId, emitOpenRecord]);

  // -- T17 Levels (tree) mode ------------------------------------------------
  // When view.typeConfig.levels.enabled (+ a non-empty chain) ListView renders
  // the collapsible tree (LevelsTree) instead of the flat stack. Root rows use
  // the SAME search/sort/filter pipeline (flat table model; grouping OFF -> D-A,
  // enforced above via effGrouping/effAllowUserGrouping) — so toolbar search,
  // quick filters, user tabs/dropdowns, developer filters and scopeRowIds all
  // scope the ROOT level exactly like the flat list, in a linked widget too.
  const rootCardDef = useMemo(
    () => ({ photoFieldId, photoSide, lines: effectiveLines, slot1FieldId, slot2Fields }),
    [photoFieldId, photoSide, effectiveLines, slot1FieldId, slot2Fields],
  );
  const levelsRootRows = useMemo(
    () => (levelsOn ? table.getRowModel().rows.map((r) => r.original) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [levelsOn, brRows, sorting, internalSearch, colsReady],
  );
  const levelsStorageKey = (levelsOn && wId) ? `edablo_levels_expanded_${wId}_${tableId}` : null;
  // The tree's click + affordance contract is stated in the file header
  // ("S4 CLICK CONTRACT", T1579); both halves ask levelLayoutOf, nothing else.
  const lvChain = levels?.chain;
  const openRecordAt = useCallback((tid, rowId, row, depth) => {
    if (rowId == null || tid == null) return;
    if (depth === 0) { handleCardClick(row); return; }
    const layoutId = levelLayoutOf(lvChain, depth);
    if (layoutId) emitOpenRecord({ tableId: tid, rowId, pageId, widgetId: wId, layoutId, rowIds: [rowId], rowIndex: 0 });
  }, [handleCardClick, pageId, wId, emitOpenRecord, lvChain]);

  // -- Virtualized stack (F13 pattern) ---------------------------------------
  const scrollRef = useRef(null);
  const rootRef = useRef(null);
  const rowVirtualizer = useVirtualizer({
    count: displayItems.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: (idx) => (displayItems[idx]?.type === 'group' ? GROUP_H : CARD_H) + CARD_GAP,
    getItemKey: (idx) => {
      const it = displayItems[idx];
      if (!it) return idx;
      if (it.type === 'group') return 'g' + it.group.pathKey;
      return 'r' + String(it.row.original?.Id ?? it.row.original?.id ?? it.row.id);
    },
    overscan: 12,
  });

  // T80 S5: shared Auto/Fixed height cap. scrollRef (reused from the virtualizer)
  // exposes the full virtual content height via scrollHeight; chrome above it
  // (header + toolbar + group bar) is measured from rootRef. contentKey tracks
  // the visible item count so collapse/expand + levels re-measure.
  const { scrollCapPx, overflowY } = useHeightCap({
    config, onHeightChange, rootRef, scrollRef,
    contentKey: displayItems?.length ?? 0, ready: brRows != null, defaultAuto: true, fullBleed,
  });

  if (!tableId) {
    return <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">Select a data source.</div>;
  }

  const rows = brRows ?? EMPTY_ROWS;

  return (
    <div ref={rootRef} className="h-full flex flex-col overflow-hidden">
      {(actionButtons.length > 0 || (title && titleMode !== 'off')) && (   /* T2304: a title alone shows the bar too */
        <div data-toolbar className="flex items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0">
          <span className={'font-semibold text-fg-2 truncate flex items-center gap-1 flex-1 min-w-0 ' + toolbarTitleCls(headingSize, align, 'text-xs')}>
            {title && titleMode !== 'off' && (<><LayoutList size={12} className="shrink-0 text-fg-muted" />{title}</>)}
          </span>
          <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={wId} className="shrink-0" />
        </div>
      )}
      {/* T1479: the toolbar's SECOND render site (KL-771). */}
      <TableGridToolbarProvider value={{
          viewNav,
          toolbarRef,
          colsReady,
          userDropdowns: visibleUserDropdowns,
          userDropdownsEnabled,
          userTabs: visibleUserTabs,
          allTab,
          userTabsEnabled,
          onReorderUserTabs: onReorderTabs,
          onReorderUserDropdowns: onReorderDropdowns,
          dropdownValues,
          setDropdownValues,
          defaultDropValues,
          fieldOptions,
          optionsCtx: { pageId, widgetId: wId },  // T868
          userFilterButton,
          quickFilterFields: quickFilterFields ?? [],
          quickFilterValues,
          setQuickFilterValues,
          allowUserGrouping: effAllowUserGrouping,
          allowUserSort,
          allowUserSearch,
          allowUserRowHeight: false,
          allowCreateRecord: addActions.createRecord,
          onCreateRecord,
          activeTabId,
          setActiveTabId,
          visibleCols,
          groupBtnRef,
          groupPanelOpen,
          setGroupPanelOpen,
          userGroupingState,
          setUserGrouping,
          grouping: effGrouping,
          groupableVis,
          schemaMapRef,
          filterBtnRef,
          filterPanelOpen,
          setFilterPanelOpen,
          userConditions,
          setUserConditions,
          tableId,
          fieldTitlesRef,
          sortBtnRef,
          sortPanelOpen,
          setSortPanelOpen,
          hasUserSort,
          sorting,
          fieldTypes,
          handleSortingChange,
          resetUserSort,
          rhBtnRef,
          rhPanelOpen,
          setRhPanelOpen,
          setUserRowHeight: () => {},
          userRowHeight: null,
          effectiveRowHeight: 1,
          onUserRowHeight: null,
          LS_ROW_H_KEY: null,
          searchOpen,
          setSearchOpen,
          searchInputRef,
          internalSearch,
          setInternalSearch,
          // scopeRowIds != null -> EMBEDDED in a linked-records widget, not a
          // top-level grid item, so no bare drag-handle strip (a stray "pasek").
          isDev: editMode && scopeRowIds == null,
          toolbarSlot,
      }}><TableToolbar /></TableGridToolbarProvider>
      {!levelsOn && activeGrouping && groupTree && (
        <div className="text-2xs flex items-center gap-1.5 px-2 py-1 border-b border-line shrink-0 select-none" style={{ color: 'var(--fg-faint)' }}>
          <button type="button"
            onClick={() => (anyCollapsed ? expandAllGroups() : collapseAllGroups())}
            title={anyCollapsed ? t('tree.expandAll') : t('tree.collapseAll')}
            style={{ background: 'none', border: 'none', cursor: 'pointer', padding: '1px 3px', lineHeight: 0, color: 'var(--fg-faint)', transition: 'color 0.15s' }}
            className="hover:text-accent">
            <ChevronRight size={14} style={{ transform: anyCollapsed ? 'rotate(0deg)' : 'rotate(90deg)', transition: 'transform 0.15s' }} />
          </button>
          <span>{t('viewState.groupCount', { count: groupTree.length })} &middot; {t('viewState.recordCount', { count: table.getRowModel().rows.length })}</span>
        </div>
      )}
      <div ref={scrollRef} className="flex-1 min-h-0 px-2 py-1.5" style={{ maxHeight: scrollCapPx, overflowY }}>
        {!colsReady ? (
          <ViewState>{t('viewState.loading')}</ViewState>
        ) : levelsOn ? (
          levelsRootRows.length === 0 ? (
            <ViewState>{t('viewState.noRecords')}</ViewState>
          ) : (
            <LevelsTree
              rootRows={levelsRootRows}
              rootTableId={tableId}
              rootSchemaMap={schemaMapRef.current}
              rootCardDef={rootCardDef}
              rootCardStyle={cardStyle}
              chain={levels.chain}
              maxDepth={levels.maxDepth ?? 5}
              hideEmptyBranches={levels.hideEmptyBranches === true}
              storageKey={levelsStorageKey}
              selectedRowId={selectedRowId}
              onOpenRecord={(allowEnlarge || onRecordSelect) ? openRecordAt : null}
              rootCanOpen={!!onRecordSelect || canOpen} pageId={pageId} widgetId={wId}
            />
          )
        ) : rows.length === 0 || displayItems.length === 0 ? (
          <ViewState>{t('viewState.noRecords')}</ViewState>
        ) : (
          <div style={{ height: rowVirtualizer.getTotalSize(), position: 'relative' }}>
            {rowVirtualizer.getVirtualItems().map((vi) => {
              const it = displayItems[vi.index];
              if (!it) return null;
              if (it.type === 'group') {
                const { group, depth, isCollapsed } = it;
                return (
                  <div key={vi.key} data-index={vi.index} ref={rowVirtualizer.measureElement}
                    style={{ position: 'absolute', top: 0, left: 0, width: '100%', transform: `translateY(${vi.start}px)`, paddingBottom: CARD_GAP }}>
                    <div
                      onClick={() => toggleGroupCollapsed(group)}
                      className="flex items-center gap-1.5 select-none cursor-pointer rounded-lg border border-line hover:bg-accent-bg/50"
                      style={{ height: GROUP_H, paddingLeft: 8 + depth * 16, paddingRight: 8, background: depth === 0 ? 'var(--surface-2)' : 'var(--canvas)' }}>
                      <ChevronRight size={14} style={{ transform: isCollapsed ? 'none' : 'rotate(90deg)', transition: 'transform 0.15s', color: 'var(--fg-muted)', flexShrink: 0 }} />
                      {groupDisplayValue(schemaMapRef.current, group.fieldId, group.rawVal)}
                      <span className="text-2xs" style={{ color: 'var(--fg-muted)', background: 'var(--line)', padding: '1px 7px', borderRadius: 'calc(8px * var(--radius-factor, 1))', fontWeight: 600 }}>{group.rows.length}</span>
                    </div>
                  </div>
                );
              }
              const row = it.row.original;
              const rid = row?.Id ?? row?.id;
              const isSel = selectedRowId != null && String(rid) === String(selectedRowId);
              const isFresh = freshDupIdSet.has(rid);
              const fdEntry = isFresh ? freshDups[rid] : null;
              const clickable = !!onRecordSelect || (allowEnlarge && canOpen);
              // T711: right click OR touch long-press opens the row menu.
              const rowMenuHandler = (allowCopy || allowDelete) ? (e => { e.preventDefault(); e.stopPropagation(); const cx = e.clientX, cy = e.clientY; setRowMenuAnchor({ getBoundingClientRect: () => ({ width: 0, height: 0, x: cx, y: cy, top: cy, right: cx, bottom: cy, left: cx }) }); setRowMenuOpenId(prev => prev === rid ? null : rid); }) : undefined;
              const indent = activeGrouping ? (it.depth ?? 0) * 16 : 0;
              return (
                <div key={vi.key} data-index={vi.index} ref={rowVirtualizer.measureElement}
                  {...(isFresh ? { 'data-fresh-dup': 'true' } : {})}
                  title={fdEntry && fdEntry.status !== 'ok' ? fdEntry.msg : undefined}
                  onContextMenu={rowMenuHandler}
                  {...longPressProps(rowMenuHandler)}
                  style={{ position: 'absolute', top: 0, left: 0, width: '100%', transform: `translateY(${vi.start}px)`, paddingBottom: CARD_GAP, paddingLeft: indent }}>
                  <CardQuickActions actions={quick} row={row}><MiniatureCard
                    as={clickable ? 'button' : 'div'}
                    def={{ photoFieldId, photoSide, lines: effectiveLines, slot1FieldId, slot2Fields }}
                    row={quick.rowOf(row)} schemaMap={schemaMapRef.current}
                    onClick={clickable ? () => handleCardClick(row) : undefined}
                    onUnlink={onUnlinkRow ? () => onUnlinkRow(rid) : undefined}
                    className={
                      (isSel
                        ? 'ring-2 ring-accent border-accent '
                        : isFresh
                          ? 'ring-2 ring-accent/60 border-accent/60 '
                          : clickable ? 'hover:border-accent/60 hover:shadow-sm ' : '') +
                      (clickable ? 'cursor-pointer ' : 'cursor-default ') + 'transition-all'
                    }
                    style={cardStyle(quick.rowOf(row))} /></CardQuickActions>
                </div>
              );
            })}
          </div>
        )}
      </div>
      {/* T302 / T847: the blank-row add stays in the footer; its form sibling
          ("Create record") moved to the toolbar icon group, so a long list needs
          no scrolling to the bottom to add a record. */}
      {addActions.addRow && (
        <div className="shrink-0 flex border-t border-line">
          <button type="button" onClick={handleAddRow} title="Add row" aria-label="Add row"
            className="flex-1 flex items-center justify-center py-2 text-fg-muted hover:text-accent hover:bg-accent-bg/50 transition-colors">
            <Plus size={14} />
          </button>
        </div>
      )}
      <RowContextMenu
        rowMenuOpenId={rowMenuOpenId} rowMenuAnchor={rowMenuAnchor} setRowMenuOpenId={setRowMenuOpenId}
        selectedRows={selectedRows}
        allowAdd={addActions.addRow} allowCopy={allowCopy} allowDelete={allowDelete} allowEnlarge={allowEnlarge}
        onAiExtract={(() => {
          // T25: same handler contract as TableGrid's row menu.
          const ax = aiExtract;
          if (!ax || !Array.isArray(ax.mapping)) return null;
          const rows = ax.mapping.filter(m => m && m.fieldId && String(m.label || '').trim());
          if (!rows.length) return null;
          const sk = ax.sourceKind === 'fields' ? 'fields' : 'attachment';
          const ctx = Array.isArray(ax.contextFieldIds) ? ax.contextFieldIds.filter(Boolean) : [];
          if (sk === 'attachment' && !ax.sourceFieldId) return null;
          if (sk === 'fields' && !ctx.length) return null;
          return (rid) => {
            const instructions = {};
            rows.forEach(m => { instructions[m.fieldId] = String(m.label).trim(); });
            const req = { fieldIds: rows.map(m => m.fieldId), instructions,
                          source: sk === 'attachment'
                            ? { kind: 'attachment', field_id: ax.sourceFieldId }
                            : { kind: 'fields' } };
            if (sk === 'fields') req.contextFieldIds = ctx;
            if (['haiku', 'sonnet', 'opus'].includes(ax.model)) req.model = ax.model;
            window.dispatchEvent(new CustomEvent('edablo:ai-extract', { detail: {
              tableId: brSourceId ?? tableId, rowId: rid, kind: 'extract', requests: [req],
              pageId, widgetId: wId,   // T1578: the origin rides with the job
            }}));
          };
        })()}
        handleInsertAbove={handleInsertAbove} handleInsertBelow={handleInsertBelow} handleBulkDuplicate={handleBulkDuplicate}
        handleDuplicateRow={handleDuplicateRow} handleCopyCells={handleCopyCells} handleEnlargeRow={handleEnlargeRow}
        setConfirmDeleteState={setConfirmDeleteState}
      />
      <TableOverlays
        rtPreview={null} setRtPreview={() => {}}
        confirmDeleteState={confirmDeleteState} setConfirmDeleteState={setConfirmDeleteState}
        execDelete={execDeleteNotify}
      />
    </div>
  );
}
