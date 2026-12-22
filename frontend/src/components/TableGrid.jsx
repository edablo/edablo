// SPDX-License-Identifier: AGPL-3.0-or-later
// components/TableGrid.jsx — TanStack Grid view
import { useState, useMemo, useEffect, useRef, useContext, useCallback } from 'react';
import ScrollEdges from './ScrollEdges';
import usePrintFilterLabel from '../hooks/usePrintFilterLabel';   // T743/T1142: the printout's context line
import { readRaw, writeRaw, readJSON, removeKey, tableStateKey } from '../utils/storage';
import TableGridModals from './table/TableGridModals';
import { TableGridModalsProvider, TableGridToolbarProvider, TableGridBodyProvider, TableGridHeaderProvider } from './table/TableGridContext';   // T1479   // T1179 S6
import { useBulkEdit } from './table/useBulkEdit';   // T1179 S6   // T1179 S6
import HeaderRow from './table/HeaderRow';
import useHeaderSelection from './table/useHeaderSelection';
import useShellStickyHeader from '../hooks/useShellStickyHeader';   // T1108
import StickyHScrollbar from './table/StickyHScrollbar';   // T2058
import DeleteFieldsModal from './table/DeleteFieldsModal';
import TableBody from './table/TableBody';
import useEscapeKey from '../hooks/useEscapeKey'; import useKeyedSaves from '../hooks/useKeyedSaves';   // T2514
import { usePageSSE } from '../hooks/usePageSSE';
import { PageIdContext } from '../context/PageIdContext';
import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface, canEditByRoles } from '../utils/roles';
// T1209: native v9 composition, off the deprecated `/legacy` bridge T1198 used to
// cross the major. Slot list DERIVED from the methods this grid and
// `components/table/*` call: getSize/getTotalSize (columnSizing), getResizeHandler
// getIsResizing (columnResizing), getVisibleLeafColumns/getVisibleCells
// (columnVisibility), getIsSorted/getToggleSortingHandler (rowSorting), plus
// globalFiltering behind `state.globalFilter`. A missing slot fails LOUDLY.
import {
  useTable, createSortedRowModel, createFilteredRowModel, rowSortingFeature,
  globalFilteringFeature, columnSizingFeature, columnResizingFeature, columnVisibilityFeature,
} from '@tanstack/react-table';
// STABLE empty fallbacks for useReactTable inputs. `brColDefs ?? []` creates a
// FRESH array EVERY render while columns are loading (brColDefs === null during the
// skeleton phase) — the documented TanStack v8 infinite-loop trigger: an unstable
// `columns`/`data` reference makes the table enqueue internal state resets DURING
// render → re-render → fresh [] again → livelock. Timing-dependent: settles when
// re-renders stop, but an interaction mid-load (click/hover) keeps feeding passes
// and the loop never exits — captured live 2026-07-03 as a PERMANENT main-thread
// freeze (F8 stack: TableGrid → useReactTable's internal useState spinning in
// React's interleaved update queue; keyboard dead, F5 dead). ALWAYS pass these
// singletons, never inline `?? []`, for anything useReactTable consumes.
const EMPTY_COLS = [];
// EMPTY_ROWS (the same rule for the DATA side) moved to hooks/useTreeFamilyRows with the data itself (T2274).

// T774 / T1142: the human-readable filter label for the printout's context line
// moved to utils/userFilterLabel when the SECTION header gained the same curated
// layer and owed the reader the same sentence. One wording, one place to fix.
import { useTableData } from '../hooks/useTableData';
import { useTableColumns } from '../hooks/useTableColumns';
import { numFmtFromSchema } from './table/columnHelpers';
import { useRowOps } from '../hooks/useRowOps';
import { useTableEditing } from '../hooks/useTableEditing';
import { useCellSelection } from '../hooks/useCellSelection';
import useTablePanels from '../hooks/useTablePanels';
import useTableFilters from '../hooks/useTableFilters';
import useTabCounts from '../hooks/useTabCounts'; import useTreeFamilyRows from '../hooks/useTreeFamilyRows';   // T2252; T2274: a hierarchy keeps the family of a viewer filter's hits
import useWidgetUserFilters from '../hooks/useWidgetUserFilters'; import { withToolbarFilters } from '../utils/filterSets';
import { deriveFilterPrefill } from '../utils/filterPrefill';   // T863: create-form seed from active filters
import { displayOrderIds } from '../utils/displayOrder';   // T1866
import useRawAccess from '../hooks/useRawAccess';
import useTableSortGroup from '../hooks/useTableSortGroup';
import { useTableAggregations } from '../hooks/useTableAggregations';
import useSearchScope from '../hooks/useSearchScope';
import TableFooter from './table/TableFooter';
import { TABLE_DEFAULT_COLUMN } from './table/constants';   // T1913
import TableToolbar from './table/TableToolbar';
import { EMPTY_LIST } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render
import {
  GridSkeleton, groupDisplayValue, rowHeightPx, ROW_HEIGHT_DEFAULT,
  DEFAULT_LABELS, FIELD_TYPES, colorRuleFieldIds, leadColWidth,
} from './table/tableHelpers';
import useHeaderUiState from './table/useHeaderUiState';
import useScrollZones from './table/useScrollZones';
import { makeComputeRowStatus } from './table/rowStatus';
import { useFreshDupDisplay } from './table/useFreshDupDisplay';
import { useManualOrder, MANUAL_SORT_ID } from './table/useManualOrder';
import { useColumnFreeze } from './table/useColumnFreeze';
import { useColumnVirtualization } from './table/useColumnVirtualization';
import { useColumnReveal } from './table/useColumnReveal';
import { useGridWindowEvents } from './table/useGridWindowEvents';
import { useFieldSchemaOps } from './table/useFieldSchemaOps';
import { useTableViewExport } from './table/useTableViewExport';
import { ChevronLeft, ChevronRight } from 'lucide-react';
import SelectionBar from './table/SelectionBar';   // T2034
import { selectionButtons as selectionButtonsOf } from './table/SelectionActions';
import useSelectionBarOverhead from './table/useSelectionBarOverhead';   // T2034
import useRenderItems from '../hooks/useRenderItems';   // T1385
import useExcelImportSchema from '../hooks/useExcelImportSchema'; import { quietHover } from './table/scrollQuiet';   // T1385, T2239

export default function TableGrid({
  viewNav = null, viewScopeId = null,   // T1255: active view id -- with actionWidgetId it names ONE representation
  chromeless = false,
  statusColors = {}, rowHeight = ROW_HEIGHT_DEFAULT, globalFilter = '',   // T1498: `data` and `onGlobalFilterChange` had no caller
  tableId = null,
  filters = '',
  rawFilters = null,   // T863: the developer filter TREE (structured; `filters` above is the serialized WHERE) -- create-form prefill only
  parentCtx = null,    // T945: host record of a linked-view embed -- seeds the create form's link back to it
  // T930: the widget header's action-button strip renders ABOVE this component
  // and cannot see the user/quick conditions built in here, so this grid
  // publishes its filter-seed resolver into this ref for that strip to call.
  prefillRef = null,
  onPatch = null,
  widgetColConfig = null,
  onRowCount = null,
  onNaturalHeight = null,
  onVisibleRowsChange = null,
  onColVisibilityChange = null,
  onColumnPropChange = null,
  onFieldFormatChange = null,
  grouping = null, groupChips = null, hierarchy = null,   // T1244: chips = subtotals drawn on grouping's own headers; T2085: hierarchy = {parentFieldId}
  userFilterButton = false,
  quickFilterFields = [],
  allowUserGrouping = false,
  allowWindowed = false,
  loadAll = false,   // drill/expand host (ListPanel) wants every matching row, not the 200 cap
  setupSort = [],
  allowUserSort = false,
  allowUserSearch = false,
  allowUserRowHeight = false,
  allowFillHandle = false,
  gridLinesH = true,
  gridLinesV = true,
  onUserRowHeight = null,
  onOverheadChange: onOverheadChangeProp = null,
  colorRules = {},
  userTabs = EMPTY_LIST,
  userDropdowns = EMPTY_LIST,
  allowSavedFilters = false,   // T1536/T1755: the designer's per-widget switch for the viewer's own filter sets
  // T1015: Designer-only in-place reorder of the filter strips. Pure pass-through
  // to TableToolbar -- the grid neither gates nor resolves the move (the host
  // widget owns the full config; this component only ever sees the visible one).
  onReorderUserTabs = null, onAddUserTab = null,        // T1755 S3: append an Operator proposal to the designer's tabs (null = this host cannot persist)
  onReorderUserDropdowns = null, canDesignFilters = false,   // T1755 S3: the ROLE half of that gate, so a refusal can say which half said no
  allTab = null,
  defaultTabId = null,
  filterPersistence = 'remember', showTabCounts = false, hideEmptyTabs = false,   // T270: 'remember' | 'reset' (see useActiveUserTab); T2252 tab counts
  userTabsEnabled = true,
  userDropdownsEnabled = true,
  widgetId = null,
  actionWidgetId = null, selectionButtons = null,   // T2035: table buttons acting on the selected rows
  allowAdd = false,
  allowCreateRecord = false,   // T302: sibling of allowAdd -- "+" that opens the create form
  createFormId = '',           // T302: '' = the table's default/synthesized form, else a pinned formId
  allowCopy = false,
  allowDelete = false,
  allowBulkEdit = false,
  allowPublicLink = false,
  publicLinkFormId = null,
  allowExcelImport = false,
  showFooter = false,
  allowEnlarge = false,
  aiExtract = null,            // T25: view.typeConfig.aiExtract ({sourceFieldId, mapping})
  recordLayoutId = null,
  recordSectionId = null,
  // T195 manual order (denormalized from typeConfig by the picker):
  manualOrderEnabled = false,
  manualOrderId = null,           // registry entry id (informational)
  manualOrderFieldId = null,      // field_XXXX carrying the order
  manualOrderKind = null,         // 'field' (decimal on this table) | 'list' (id list on the parent row) | 'native' (Baserow's own global row order -- no field)
  manualListValue = null,         // kind=list only: current csv from the parent record (via LinkedViewWidget)
  onManualListSave = null,        // kind=list only: (csv) => PATCH the parent row
  onColReorder = null,
  allowColReorder = false,
  onColWidthsChange = null,
  allowUserResizeColumns = false,
  scopeRowIds = null,
  onUnlinkRow = null,
  onRowsCreated = null,
  showFieldTypeIcons = false,
  freezePrimaryCol = false,
  stickyFirstCol = false, frozenCols = 0, onFrozenColsChange = null,   // T711: widgets pin the first visible column below md (Raw Data keeps freezePrimaryCol); T1941: designer-frozen first N
  suppressToolbarRow = false,
  rawColMenu = false,
  addFieldColumn = false,
  showLeadCol = true,
  allowExport = true,
  pdfCfg = null,        // T839: resolved per-widget export settings (utils/pdfConfig.pdfFromWidget)
  exportFilename = '',  // T839: CSV/XLSX file-name template (same tokens as the PDF one)
  widgetName = '',      // T839: what {widget} resolves to in either template
  toolbarSlot = null,   // T92 S2: extra icon slot forwarded to TableToolbar (e.g. "Link record")
}) {
  // Lead column (row numbers + row-op selection cell) is independent: it renders
  // when EITHER row numbers are requested (showLeadCol) OR a row operation
  // (copy/delete/enlarge) needs the selection cell. Declared at the top of the
  // body so the frozenColsMap useMemo can read it without a TDZ.
  // moved below the sorting state: T195 needs manualSortSelected in the mix.
  const { user } = useAuth();
  const { previewMode } = usePreview();
  // T63-S2: layout/widget design mode follows the `designer` capability, not owner-only.
  const editMode = canEditInterface(user, previewMode);
  // "Edit field…" in the column popover follows the schema-edit gate: owner or
  // `designer` (T1151; the schema_edit_roles list it read went out in T1568).
  // View-As mirrored. "Delete field…" is held at owner below — narrower than the server.
  const { canEdit: canEditSchema, canBrowse: canBrowseRaw } = useRawAccess(user);

  // SSE real-time refresh
  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : [], { rowLevel: true });   // T1984: rows merged in useTableData
  const multiSelectSaves = useKeyedSaves(400);   // T2514: delayed multiSelect PATCH, one timer per cell

  // T195: the view is manual-order BOUND when the toggle is on AND it has a
  // carrier -- a Baserow field (kind=field/list) or Baserow's own global row
  // order (kind=native), which needs no field at all.
  const manualOrderReady = !!(manualOrderEnabled && (manualOrderKind === 'native' || manualOrderFieldId));
  const [sorting,       setSorting]       = useState(() => (setupSort?.length ? setupSort : (manualOrderReady ? [{ id: MANUAL_SORT_ID, desc: false }] : [{ id: 'nr', desc: true }])));
  // T195: computed EARLY (before layout math) -- while the Manual order sort is
  // active the lead column must exist even with row numbers off, or the drag
  // handle has nowhere to render (bit the maintainer's Offers widget: showLeadCol=false
  // -> feature looked dead on plain widgets while linked records worked).
  const manualSortSelected = manualOrderReady && (sorting?.length === 1) && sorting[0]?.id === MANUAL_SORT_ID;
  const canSelect = allowCopy || allowDelete || allowBulkEdit || selectionButtonsOf(selectionButtons).length > 0;   // T2494: a button for the selected rows brings the boxes itself
  const treeOn = !!hierarchy?.parentFieldId, hasLeadCol = showLeadCol || canSelect || allowEnlarge || manualSortSelected || treeOn;   // T2085: the tree's chevron lives in the lead column
  const isRaw = freezePrimaryCol;   // T711: the prop's real meaning outside the pin itself (see useColumnFreeze call)
  // Header/column popover + modal UI state (T81 S3: relocated to one hook).
  const {
    colSettings, setColSettings,
    leadColPicker, setLeadColPicker, addColPicker, setAddColPicker,
    fieldEditor, setFieldEditor,
    depsField, setDepsField, insertTarget, setInsertTarget,
    editingHeader, setEditingHeader, editingLabel, setEditingLabel,
  } = useHeaderUiState();
  const [errorCell,     setErrorCell]     = useState(null); // { rowId, colId }
  const [expandCell,    setExpandCell]    = useState(null); // { rowId, colId, value, editorType, rect, canEdit, fieldTitle }
  const [hoveredExpandCell, setHoveredExpandCell] = useState(null); // { rowId, colId }
  const [fieldTypes, setFieldTypes] = useState({});
  const [fieldOptions, setFieldOptions] = useState({});
  const [richTextCols, setRichTextCols] = useState(new Set());
  const fieldTitlesRef = useRef({});
  const [attachmentModal, setAttachmentModal] = useState(null); // {rowId,colId,fieldTitle,files,readOnly}
  const [hoveredCellKey, setHoveredCellKey] = useState(null);   // 'ri:ci'
  const [rtPreview,       setRtPreview]       = useState(null); // string | null — read-only rich text preview modal
  // ── Row operations state ──
  const [selectedRows,      setSelectedRows]      = useState(() => new Set());
  const [rowMenuOpenId,     setRowMenuOpenId]     = useState(null);
  const [rowMenuAnchor,     setRowMenuAnchor]     = useState(null);
  const [confirmDeleteState, setConfirmDeleteState] = useState(null); // {ids:[], type:'single'|'bulk'}
  const [duplicateFieldPrompt, setDuplicateFieldPrompt] = useState(null); // {fieldId, fieldName} | null
  const [hoveredRowId,      setHoveredRowId]      = useState(null);
  const lastCheckedIdxRef = useRef(null); // bulk shift-click range select anchor
  const [bulkEditOpen, setBulkEditOpen] = useState(false); // T827: bulk "Edit cells" modal
  const [publicLinkRowId, setPublicLinkRowId] = useState(null); // T831: "Public link…" modal (one row)
  // ── User filter state ───────────────────────────────────────
  const [hasUserSort,      setHasUserSort]      = useState(false);
  const stateScopeId  = [actionWidgetId, viewScopeId].filter(Boolean).join('__') || null;   // T1255: row height / sort / grouping belong to THIS representation (widget + active view), not to the table -- see useTableSortGroup
  const { onOverheadChange, onSelectionBarHeight, cardHeight } = useSelectionBarOverhead(onOverheadChangeProp);   // T2034: the selection bar's height is overhead too
  const {
    filterPanelOpen, setFilterPanelOpen,
    groupPanelOpen, setGroupPanelOpen,
    sortPanelOpen, setSortPanelOpen,
    rhPanelOpen, setRhPanelOpen,
    searchOpen, setSearchOpen,
    internalSearch, setInternalSearch,
    toolbarRef, groupBtnRef, sortBtnRef, rhBtnRef, filterBtnRef, searchInputRef,
  } = useTablePanels({ onOverheadChange, searchKey: (stateScopeId && !rawColMenu && filterPersistence !== 'reset') ? tableStateKey('edablo_search_', tableId, stateScopeId) : null });   // T1995: search term follows "Remember selection" (per widget+view, like the sort); Raw Data stays session-only
  const [userRowHeight,  setUserRowHeight]  = useState(null);
  useEffect(() => { setUserRowHeight(null); }, [rowHeight]);   // T1405: no removeKey -- this runs on mount too and wiped the stored choice
  const tableRef    = useRef(null);
  // Curated user filters (tabs + dropdowns) -- single source shared with ListView (T88 S0).
  // widgetKey: the WIDGET instance, matching `wId` in ListView/Gallery/Kanban/
  // Calendar. Before T270 this passed `widgetId`, which Table sets to the TABLE
  // id -- so every widget pointed at one table shared a single stored tab and
  // changing it in one place silently moved the others.
  const userFilterKey = actionWidgetId || widgetId;
  // T1755: the WRAPPER, not the inner hook -- same curated layer plus the viewer's
  // own saved sets (T1536). No `onTypeConfigChange` on purpose; see that hook's
  // header, "For a caller that filters SERVER-side", for both reasons.
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    curatedTabWhere, dropFilterStr,
    activeTabFilters, dropdownConditions,   // T863: structured curated layers for the create-form prefill
    saved: savedSets,                       // T1536/T1755: null unless the designer switched it on
  } = useWidgetUserFilters({ userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled, widgetKey: userFilterKey, defaultTabId, filterPersistence, allowSavedFilters });

  usePrintFilterLabel({ widgetId: actionWidgetId || widgetId, userTabs, activeTabId, userDropdowns, dropdownValues });   // T743
  const schemaMapRef    = useRef({});
  // Column UI-state (visibility / lock / labels / sizing / reorder) - S8.3
  const {
    colHidden: _baseColHidden, colLocked, setColLocked, colLabels, setColLabels,
    columnSizing, dragOverColId, setDragOverColId, dragColRef,
    columnVisibility, visibleCols, groupableVis,
    // T1479: handleSetLinkText dropped -- no consumer left anywhere.
    // T1607: handleToggleLock likewise, with the header menu it belonged to.
    handleColumnSizingChange,
    resetColumnWidths, hasCustomWidths,
  } = useTableColumns({
    tableId,
    // T257: width LS scope = this representation's unique id. ViewRouter passes
    // it as actionWidgetId (canvas widget.id / raw_<tableId> / record-layout
    // element id). TableGrid's own `widgetId` prop is the legacy String(tableId)
    // alias from TableWidget, so it must NOT be the fallback here -- null keeps
    // the legacy per-table key for scope-less hosts (ListPanel).
    widthScopeId: actionWidgetId ?? null,
    widgetColConfig, onColVisibilityChange,   // T1479: onColumnPropChange fed only the dead handleSetLinkText
    fieldTypes, fieldTitlesRef, schemaMapRef,
    colWidthsFromConfig: widgetColConfig?.colWidths ?? {},
    onColWidthsChange,
    editMode,
  });

  // Server filter derivation (S8.4 useTableFilters): user + quick + tab -> effectiveFilters
  const {
    userConditions, setUserConditions,
    quickFilterValues, setQuickFilterValues,
    quickConditions,
    effectiveFilters, userFilterStr,
  } = useTableFilters({
    filters, quickFilterFields, fieldTypes, schemaMapRef,
    tabFilterStr: curatedTabWhere, dropFilterStr,   // T1755: same string until a personal set is picked
  });

  const effectiveRowHeight = userRowHeight ?? rowHeight;

  // D1 helper: fieldId → icon-effective uidt (for HeaderRow type-icon rendering).
  // For computed/identity fields prefer base_uidt so the header icon matches
  // the chosen field type (e.g. numeric rollup → Σ, date lookup → magnifier),
  // not Baserow's result-type override. Single source of truth: fieldTypeIcon.js.
  const getFieldUidt = useCallback((colId) => {
    const e = schemaMapRef.current[colId];
    if (!e) return '';
    const STABLE = ['Lookup', 'Rollup', 'Count', 'Formula', 'AutoNumber'];
    return (e.base_uidt && STABLE.includes(e.base_uidt)) ? e.base_uidt : (e.uidt ?? '');
  }, []);
  const rowPx = rowHeightPx(effectiveRowHeight);
  const setupSortRef = useRef(setupSort);
  setupSortRef.current = setupSort; // always-current: updated synchronously in render, not in effect
  // Live-apply the owner default sort when it changes in the config panel (no reload),
  // so adding/removing/reordering a setup sort updates the open table immediately. Skips
  // the initial mount (handled by useState init + the localStorage-restore effect).
  const _setupSortKey = JSON.stringify(setupSort ?? []);
  const _setupSortFirstRun = useRef(true);
  useEffect(() => {
    if (_setupSortFirstRun.current) { _setupSortFirstRun.current = false; return; }
    setSorting(setupSort?.length ? setupSort : (manualOrderReady ? [{ id: MANUAL_SORT_ID, desc: false }] : []));
    setHasUserSort(false);
  }, [_setupSortKey]); // eslint-disable-line
  const widgetColConfigRef = useRef(widgetColConfig);
  widgetColConfigRef.current = widgetColConfig; // always-current: updated synchronously in render, not in effect
  const dataColConfigKey = useMemo(() => {
    if (!widgetColConfig) return null;
    // Strip display-only per-column props that do NOT affect data fetching or
    // column definitions. Keeping them would trigger a full setBrRows(null)+refetch
    // (and a visible blank flash) whenever e.g. a checkbox style or rating style
    // is changed in the WCP — pure rendering props have no business here.
    const DISPLAY_ONLY = new Set([
      'linkText', 'checkboxStyle', 'ratingStyle', 'customLabel',
      'attachmentDisplayMode', 'sortAlphabetically',
    ]);
    const cols = widgetColConfig.columns
      ? Object.fromEntries(Object.entries(widgetColConfig.columns).map(([k, v]) => {
          const rest = Object.fromEntries(Object.entries(v ?? {}).filter(([p]) => !DISPLAY_ONLY.has(p)));
          return [k, rest];
        }))
      : widgetColConfig.columns;
    // colWidths is a TOP-LEVEL presentational prop, rewritten on EVERY column
    // resize via _writeTc({ colWidths }). Width is applied by TanStack's
    // columnSizing state, so it affects neither the data fetch nor the column
    // defs. Excluding it stops a drag-resize from changing this key -> avoids the
    // setBrRows(null)+refetch in useTableData -> kills the "No records to display"
    // blank flash mid-resize.
    const { colWidths: _cw, ...restCfg } = widgetColConfig;
    return JSON.stringify({ ...restCfg, columns: cols });
  }, [widgetColConfig]);
  const activeSortRef = useRef(sorting);
  useEffect(() => { activeSortRef.current = sorting; }, [sorting]);
  const {
    brSourceId, brRows, setBrRows, total: brTotal, brColDefs, colsReady,
    ghostColIds,   // T195 S9: sort-only ghost columns -> merged into colHidden below
    colForceTzRef, linkedFieldsRef, workspaceUsersRef, dataKeyRef, durationFmtRef,
    fieldMetaRef,
    editingCellRef,
    patchCell, bulkPatchCells, moveRowNative, loadBrData, reloadBrData,
    ensureColumns,   // T1006: records the on-screen window for the next load's phase 1
    pendingFilterRowId, flashCells,
  } = useTableData({
    tableId, effectiveFilters, dataColConfigKey, scopeId: stateScopeId,
    pageId, widgetId: actionWidgetId || widgetId,
    widgetColConfigRef, setupSortRef, setupSort, lastEvent,
    // T195 S8: the kind=field carrier lives OUTSIDE the widget's column config
    // (the manager provisions the field; nothing ever adds it to colOrder), so
    // useTableData must learn it explicitly -- ghost column + value fetch +
    // dataKey title, the same machinery as hidden setupSort fields (94767a4c).
    // kind=list carries a PARENT-table field -> never forwarded here.
    // manualOrderBound guards the autoNumber default-sort override so a bound
    // view keeps the Manual order sort selected after (re)load.
    manualOrderCarrierFieldId: (manualOrderKind === 'field' ? (manualOrderFieldId || null) : null),
    manualOrderBound: manualOrderReady,
    // T276b: colorRules single-select fields (backgroundField / leftBorderField)
    // ride along with the fetch like hidden sort fields -- they are usually NOT
    // visible columns, and without their values resolveChannelColor colors
    // nothing. T826: the fields a rule CONDITION reads are the same class and are
    // no longer out of scope. Left out, a rule on a column hidden in this view
    // read undefined, _evalLeaf answered false silently, and the rule coloured
    // nothing -- intermittently, because a load firing before the column config
    // arrives sends fieldsParam '' (every field) and the rule works on THAT
    // render. Same widget, same rule, different moment.
    colorFieldIds: [
      colorRules?.backgroundField, colorRules?.leftBorderField,
      ...colorRuleFieldIds(colorRules),
    ].filter(Boolean),
    fieldTypes, grouping, groupChips, hierarchy, allowUserGrouping, allowUserSort,
    allowWindowed,   // T108 S6: full-bleed/Fixed flat widget -> windowed two-phase load
    loadAll,         // drill panel -> uncapped fetch (limit=0)
    fieldTitlesRef, schemaMapRef,
    setFieldTypes, setFieldOptions, setRichTextCols,
    setColLabels, setColLocked, setSorting,
    activeSortRef, scopeRowIds,
    isRaw,   // E18-S2: raw data mode suppresses displayLabel in headers
  });

  const tabCounts = useTabCounts({ enabled: showTabCounts && userTabsEnabled !== false, ready: brRows != null, tableId, pageId, widgetId: actionWidgetId || widgetId,   // T2252: after the rows
    tabs: userTabs, scopeRowIds, layers: [filters, userFilterStr, dropFilterStr], search: internalSearch || globalFilter, searchCols: visibleCols, lastEvent });   // T2270: SSE -> throttled recount

  // Raw Data ARRANGE (Option B): when rawColMenu is on, Sort/Group/Filter from
  // the column menu AND header click-to-sort are NOT session state — they are
  // dispatched to RawDataPage (edablo:raw-arrange), which writes them into the
  // ACTIVE VIEW config (per-view, persistent) and the owner-bar icons reflect
  // them. Off (normal widget): handlers stay session/in-grid as before.
  const rawArrange = (kind, payload) =>
    window.dispatchEvent(new CustomEvent('edablo:raw-arrange', { detail: { tableId: brSourceId, kind, ...payload } }));

  // T72-S3 "Import from Excel" -- why and how: hooks/useExcelImportSchema (T1385; header moved there by T2252).
  const {
    importOpen, setImportOpen, importFields, openImport,
  } = useExcelImportSchema(brSourceId ?? tableId);

  // Report row count to parent for auto-height
  useEffect(() => { if (brRows !== null && onRowCount) onRowCount(brRows.length); }, [brRows]); // eslint-disable-line

  // Scroll viewport UX (T81 S3: extracted to useScrollZones) — h-scroll memory
  // across Raw Data remounts, hover edge zones with rAF auto-scroll, the
  // showLeft/showRight edge flags and wheel chaining to the nearest scrollable
  // parent. The hook owns scrollZoneRef (consumed by scrollToCol, the natural-
  // height reporter and TableBody's virtualizer below).
  const _hsKey = widgetId || String(brSourceId ?? tableId ?? '');
  const {
    scrollZoneRef, showLeft, showRight, edges: scrollEdges, hoverZone, leftInset,
    handleScrollZoneMouseMove, handleScrollZoneDragOver, stopScroll,
  } = useScrollZones({ hsKey: _hsKey, brSourceId, tableId, colsReady });

  // Column locate / reveal / flash (T216: extracted to useColumnReveal). Owns
  // highlightedColId, scrollToCol (virtualizer-aware), revealNewColumn and the
  // three always-current refs that useColumnVirtualization fills during render.
  const {
    highlightedColId, scrollToCol, revealNewColumn,
    colVirtualizerRef, colVirtColsRef, virtualizeColsRef,
  } = useColumnReveal({ brSourceId, tableId, scrollZoneRef });

  // T1108: pin the thead against the page-shell scroller when the grid has no
  // inner vertical scroll (Auto height, non-full-bleed = !allowWindowed).
  useShellStickyHeader(!allowWindowed, scrollZoneRef, toolbarRef);   // T2206: + the toolbar (tabs/dropdowns) above it

  // The grid's five window-event listeners (T216: extracted to
  // useGridWindowEvents): schema refetch, glyph-style preview, locate-from-
  // config scroll, pending-col-scroll relay and the Raw Data owner-bar search.
  useGridWindowEvents({
    brSourceId, tableId, loadBrData,
    widgetColConfigRef, schemaMapRef,
    scrollToCol, setInternalSearch,
  });

  // Leading column number mode: 'order' (display order 1,2,3…) or 'rowid' (DB id).
  // Persisted per-table. NOTE: read synchronously in useState init (no async/effect).
  const [leadColMode, setLeadColMode] = useState('order');
  useEffect(() => {
    if (!tableId) return;
    const v = readRaw(`edablo_lc_${tableId}`);
    setLeadColMode(v === 'rowid' ? 'rowid' : 'order');
  }, [tableId]);
  const changeLeadColMode = (m) => {
    setLeadColMode(m);
    if (tableId) writeRaw(`edablo_lc_${tableId}`, m);
  };
  // Right-click on the checkbox-column header opens this picker (leadColPicker
  // declared above with the other popover state). Mirrors the colSettings pattern.
  useEscapeKey(() => setLeadColPicker(null), !!leadColPicker);
  useEscapeKey(() => setAddColPicker(null), !!addColPicker);

  const getLabel   = id => colLabels[id] ?? DEFAULT_LABELS[id] ?? fieldTitlesRef.current[id] ?? id;
  // Field-description header tooltip (DescBadge) — Raw Data only, same gate as
  // showFieldTypeIcons/isRaw (freezePrimaryCol): widgets/List/Kanban/etc. never show it.
  const getDescription = id => isRaw ? (schemaMapRef.current[id]?.description || null) : null;
  // T112: a column is locked when the widget locks it OR the field's GLOBAL
  // editRoles allowlist (field_meta) excludes the user's viewing roles — one
  // gate covers every cell type (Editable/Checkbox/Rating/Linked, fill handle).
  // Front mirror only; the server rejects blocked writes (_reject_hidden_write).
  const isLocked   = id => colLocked[id] === true
    || !canEditByRoles(schemaMapRef.current[id]?.editRoles, user);
  // E18-S2: link replacement text — global from field_meta (suppressed in raw), then per-widget override
  const getLinkText = id => schemaMapRef.current[id]?.linkReplacementText || widgetColConfig?.columns?.[id]?.linkText || null;   // T175: link-text label renders in Raw Data too (was isRaw-suppressed)
  const fieldType  = id => fieldTypes[id] ?? FIELD_TYPES[id] ?? 'text';
  const RIGHT_ALIGN_EDITOR_TYPES = new Set(['number', 'date', 'dateTime', 'duration', 'autoNumber']);
  const RIGHT_ALIGN_STATIC_COLS  = new Set(['nr', 'price', 'date', 'modified']);
  const colAlign = id => {
    if (RIGHT_ALIGN_STATIC_COLS.has(id) || RIGHT_ALIGN_EDITOR_TYPES.has(fieldType(id))) return 'right';
    const _sm = schemaMapRef.current[id];
    if (_sm && ['FormulaNumber','Decimal','Number','Currency','Percent','Count','Rollup'].includes(_sm.uidt)) return 'right';
    if (_sm && ['Date','DateTime','CreatedTime','LastModifiedTime','FormulaDate'].includes(_sm.uidt)) return 'right';
    if (_sm && (_sm.uidt === 'FormulaBoolean' || _sm.uidt === 'FormulaButton')) return 'center';
    return 'left';
  };
  const getOptions = (colId, sc) => {
    if (colId === 'status') return Object.keys(sc ?? {});
    if (fieldOptions[colId]?.length) return fieldOptions[colId];
    return [];
  };
  const getCollaboratorOptions = () => workspaceUsersRef.current ?? [];

  // T827: bulk "Edit cells" -- candidates are the VISIBLE columns the user could
  // edit cell-by-cell anyway: not hidden in this view, not readonly/autonumber,
  // not widget-locked and not role-blocked for writing (isLocked covers both).
  // Attachment stays in the list (clear-only in the modal). Called lazily on
  // open, not memoised: effectiveCols/colHidden are declared BELOW this line,
  // so an eager useMemo here would hit the useMemo-TDZ class (Key learnings).
  const bulkEditColsFor = () => (effectiveCols ?? [])
    .map(c => c.id)
    .filter(id => !colHidden[id] && !isLocked(id))
    .filter(id => !['readonly', 'autoNumber'].includes(fieldType(id)))
    .map(id => ({
      id,
      dk: dataKeyRef.current[id] ?? id,
      ft: fieldTitlesRef.current[id] ?? (dataKeyRef.current[id] ?? id),
      type: fieldType(id),
      options: fieldOptions[id] ?? [],
      meta: schemaMapRef.current[id] ?? null,
    }));

  // T1179 S6: bulk 'Edit cells' (T827) lives in useBulkEdit -- the write and its
  // undo entry belong together.
  const { handleBulkEditApply } = useBulkEdit({
    brSourceId, selectedRows, brRows, setBrRows, dataKeyRef, loadBrData, bulkPatchCells, pageId, widgetId: actionWidgetId,   // T1432 ctx
  });

  const LS_ROW_H_KEY  = tableStateKey('edablo_user_rh_', tableId, stateScopeId);

  // Sort persistence + grouping engine (S8.4 useTableSortGroup). Called after useTableData
  // (buildGroupTree needs dataKeyRef) and before useReactTable (provides handleSortingChange).
  const {
    userGroupingState, setUserGrouping,
    isGroupCollapsed, toggleGroupCollapsed,
    collapseAllGroups, expandAllGroups, anyGroupCollapsed,
    collapseOverrides, collapseBaseline,
    activeGrouping,
    buildGroupTree, flattenGroupRender,
    handleSortingChange, resetUserSort,
  } = useTableSortGroup({
    tableId, scopeId: stateScopeId, allowUserSort, grouping,
    setSorting, setHasUserSort, setupSortRef,
    dataKeyRef, fieldTitlesRef, schemaMapRef,
    rawMode: rawColMenu,
  });

  useEffect(() => {   // T1405: {v, base} = height chosen AND the default it was chosen against -- survives F5, stops applying when the designer moves that default
    const rec = LS_ROW_H_KEY ? readJSON(LS_ROW_H_KEY, null) : null;
    if (rec && typeof rec === 'object' && rec.base === rowHeight && rec.v != null) setUserRowHeight(Number(rec.v));
    else if (rec != null) removeKey(LS_ROW_H_KEY);
  }, [LS_ROW_H_KEY, rowHeight]);

  useEffect(() => {
    if (!onNaturalHeight || !tableRef.current) return;
    const el = tableRef.current;
    // Report the FULL height the widget must reserve for the table area: the
    // <table> itself (header + rows + add-row, all inside tableRef) PLUS the
    // horizontal scrollbar's thickness only when one is actually shown. The scroll
    // viewport's (offsetHeight - clientHeight) IS that thickness -- 0 when columns
    // fit or with overlay scrollbars, ~15px with a classic h-scrollbar. This
    // replaces TableWidget's old flat "+47", which reserved a phantom scrollbar and
    // re-counted chrome already in offsetHeight, so an Auto table sat ~47px too tall.
    const report = () => {
      const sv = scrollZoneRef.current;
      const hbar = sv ? Math.max(0, sv.offsetHeight - sv.clientHeight) : 0;
      onNaturalHeight(el.offsetHeight + hbar);
    };
    const ro = new ResizeObserver(report);
    ro.observe(el);
    if (scrollZoneRef.current) ro.observe(scrollZoneRef.current);
    report();
    return () => ro.disconnect();
  }, [onNaturalHeight]); // eslint-disable-line

  // Header menu: Escape via global stack (only fires when no higher layer is open)

  // ── D4: column header menu schema ops (T216: extracted to useFieldSchemaOps) ──
  // Insert Left/Right, "+ Add field", Duplicate (T136 S5 undo session), "Filter
  // by this field" and the FieldEditorModal onSaved handler. All gate-checked
  // inside so downstream just checks null vs function.
  const {
    d4InsertLeft, d4InsertRight, onAddFieldEnd,
    d4Duplicate, doFieldDuplicate, d4CreateFilter,
    handleFieldEditorSaved,
  } = useFieldSchemaOps({
    canEditSchema, canBrowseRaw, brSourceId,
    userFilterButton, freezePrimaryCol: isRaw,
    setInsertTarget, setFieldEditor, setColSettings,
    duplicateFieldPrompt, setDuplicateFieldPrompt,
    setUserConditions, setFilterPanelOpen,
    insertTarget, widgetColConfigRef, revealNewColumn,
    onColVisibilityChange,   // T781: lets a newly created field join the view's colOrder
  });

  // Load data from Baserow when sourceTableId is set

  // ── Grouping helpers ────────────────────────────────────────────────────────
  // Body extracted to tableHelpers.groupDisplayValue (E7 S2, shared with ListView).
  const getGroupDisplayValue = (fieldId, rawVal) => groupDisplayValue(schemaMapRef.current, fieldId, rawVal);

  const { data: effectiveData, treeDraws: _treeDraws, exportBase: _treeFamilyBase, setRows: setBrRowsFam } = useTreeFamilyRows({ lastEvent, setRows: setBrRows, hierarchy, activeGrouping, colsReady, tableId: brSourceId || tableId, rows: brRows, dataKeyRef, fieldTitlesRef, baseWhere: filters, layers: [userFilterStr, curatedTabWhere, dropFilterStr], search: internalSearch || globalFilter, scopeRowIds, pageId, widgetId: actionWidgetId || widgetId });   // T2279: path rows follow edits+row events (setBrRowsFam = setBrRows that also patches them)   // T2274; STABLE fallback inside (a fresh [] re-armed the TanStack livelock, 2026-07-03)
  const effectiveCols = brColDefs ?? EMPTY_COLS;   // STABLE fallback — see EMPTY_COLS note (inline `?? []` = TanStack livelock)

  // Column hiding source: widget-config visibility from useTableColumns, PLUS
  // the sort-only ghost columns from useTableData.
  // T195 S9: useTableColumns can only see fields that exist in the column config
  // (colHidden = columns[id].visible === false), so a ghost built for a field
  // OUTSIDE that config -- the kind=field manual-order carrier, provisioned by
  // the registry manager and never added to colOrder -- was hidden by nobody and
  // painted a bare "field_XXXX" header (the maintainer, Oferty, 2026-07-29). colHidden is
  // the single gate every consumer already respects (HeaderRow, TableBody,
  // TableFooter, useColumnFreeze, useColumnVirtualization), so merging here fixes
  // header, cells, footer, freeze math and the virtualization window in one move.
  // Hidden setupSort ghosts are already true in the base map -> merge is a no-op
  // for them.
  const colHidden = useMemo(
    () => (ghostColIds.length ? { ..._baseColHidden, ...Object.fromEntries(ghostColIds.map(id => [id, true])) } : _baseColHidden),
    [_baseColHidden, ghostColIds],
  );

  // T195 manual order (T216: extracted to useManualOrder — see MANUAL_SORT_ID
  // import). The sorting state + manualSortSelected stay above (layout math
  // needs them early); the hook owns the kind=list permutation, the synthetic->
  // TanStack sort translation and the drop->persist handler. It reads the table
  // instance through tableInstRef, assigned right after useReactTable below.
  const tableInstRef = useRef(null);
  const {
    manualBound, filteredData, tanstackSorting,
    handleManualDrop, manualDragActive, onSortToManual,
  } = useManualOrder({
    manualOrderEnabled, manualOrderFieldId, manualOrderKind,
    manualListValue, onManualListSave,
    manualSortSelected, sorting,
    effectiveData, activeGrouping,
    dataKeyRef, tableId,
    patchCell, bulkPatchCells, reloadBrData, moveRowNative,
    tableInstRef, pageId, widgetId: actionWidgetId,   // T1432 ctx
  });

  const [tableFeatures] = useState(() => ({   // held: `useTable` reads this as the table's SHAPE
    rowSortingFeature, globalFilteringFeature,
    columnSizingFeature, columnResizingFeature, columnVisibilityFeature,
    sortedRowModel: createSortedRowModel(), filteredRowModel: createFilteredRowModel(),
  }));
  // 2nd arg = state SELECTOR; identity keeps the v8 bridge's subscription breadth
  // (narrowing it changes WHEN this re-renders -- behaviour, not syntax).
  const table = useTable({
    data: filteredData, columns: effectiveCols,
    state: { sorting: tanstackSorting, globalFilter: _treeDraws ? '' : (internalSearch || globalFilter), columnSizing, columnVisibility },   // T2274: tree mode searches in useRenderItems
    onSortingChange: rawColMenu
      ? (updater) => { const next = typeof updater === 'function' ? updater(activeSortRef.current) : updater; rawArrange('sort', { sorting: next }); }
      : handleSortingChange,
    onColumnSizingChange: handleColumnSizingChange,
    columnResizeMode: 'onChange',
    enableColumnResizing: true,
    defaultColumn: TABLE_DEFAULT_COLUMN,   // T1913: minimum column width
    features: tableFeatures,
  }, (s) => s);
  // Always-current table instance for the extracted hooks (useManualOrder's
  // drop handler + useTableViewExport's payload builder) -- same synchronous
  // write-during-render pattern as setupSortRef above.
  tableInstRef.current = table;

  // T1091 S1: multi-column selection on the header row. Gated to the modes that
  // can actually MOVE a column (designer / explicit reorder) - the same gate
  // HeaderRow already uses for header drag, so end-user grids are untouched.
  // The order array is rebuilt every render on purpose; the hook keys its memo
  // on the joined contents, not on array identity.
  const headerSelEnabled = editMode || allowColReorder;
  const headerSel = useHeaderSelection(
    headerSelEnabled,
    (table.getHeaderGroups()[0]?.headers || [])
      .filter(h => !colHidden[h.column.id])
      .map(h => h.column.id),
  );
  // Rides the shared escape stack rather than a private keydown listener, so a
  // popover opened on top of the grid still wins Escape (Key learnings).
  useEscapeKey(headerSel.clear, headerSel.count > 0);
  // T1091 S6: pending group delete — [{id, label}] once confirmed from the menu.
  const [delFields, setDelFields] = useState(null);

  // Frozen columns (T216: extracted to useColumnFreeze) -- localStorage-backed
  // count, the {colId:leftPx} map and the two header-menu handlers.
  // T711: `freezeOn` (the pin) is decided in the hook: Raw Data always, widgets below md.
  const { frozenColsMap, setFreezeUpToHere, resetFreeze, freezeOn, canEditFreeze } = useColumnFreeze({
    tableId, isRaw, stickyFirstCol, frozenCols, onFrozenColsChange, colsReady,
    effectiveCols, colHidden, schemaMapRef,
    hasLeadCol, columnSizing, leadW: leadColWidth(hasLeadCol, allowEnlarge, treeOn), colSize: (id) => table.getColumn(id)?.getSize(),   // T1945; T1941 drawn width
  });

  // T109-S2 horizontal COLUMN virtualization (T216: extracted to
  // useColumnVirtualization) -- fills the reveal refs during render and yields
  // the shared header/body/footer window (null on narrow tables).
  const { colWindow } = useColumnVirtualization({
    table, colHidden, frozenColsMap, colsReady,
    columnSizing, columnVisibility, scrollZoneRef,
    colVirtualizerRef, colVirtColsRef, virtualizeColsRef,
  });

  // T1006: report which columns are on screen. The data hook no longer FETCHES
  // on this (demand-driven loading was reverted -- see _startColFill); it only
  // remembers the window, so the next load of this table aims its first request
  // where the user actually is instead of at the leftmost 24 columns.
  const _screenColKey = !colsReady ? ''
    : colWindow
      ? [...colWindow.frozenIds, ...colWindow.items.map(vi => colWindow.cols[vi.index]?.id)].filter(Boolean).join(',')
      : (virtualizeColsRef.current ? '' : table.getVisibleLeafColumns().map(c => c.id).join(','));
  useEffect(() => {
    if (!_screenColKey) return;
    ensureColumns(_screenColKey.split(',').filter(id => /^field_\d+$/.test(id)));
  }, [_screenColKey]); // eslint-disable-line

  // T1385: flattening lives in hooks/useRenderItems -- see the note there.
  const { groupTree, renderItems, treeCtl } = useRenderItems({
    table, activeGrouping, colsReady, isGroupCollapsed,
    buildGroupTree, flattenGroupRender, hierarchy, dataKeyRef, fieldTitlesRef,
    brRows, sorting, globalFilter, internalSearch,
    collapseOverrides, collapseBaseline, filteredData,
  });
  // Footer aggregations (Baserow Summarize). fieldId-keyed; same effectiveFilters as the grid.
  const {
    aggSelections, setAggSelection, aggResults, aggLoading, aggError,
    rowCount: aggRowCount, refetchAgg,
  // T1187: scopeRowIds goes in too, or the footer answers for the whole filtered
  // table while the grid above it shows only the scoped rows (chart/stat drill,
  // linked-records widget). The export path already threads it -- see
  // useTableViewExport below -- this is the same scope reaching the same grid.
  } = useTableAggregations({ tableId, effectiveFilters, enabled: !!showFooter, pageId, widgetId: actionWidgetId || widgetId, scopeRowIds: useSearchScope(internalSearch || globalFilter, treeCtl ? treeCtl.hitRows : table.getSortedRowModel().rows, scopeRowIds) });   // T2508: the searched rows only
  // Refetch footer numbers on SSE row changes (debounced inside the hook).
  // T1017: guard on the table too -- an untabled check re-ran /aggregate for
  // this grid on every write to any OTHER widget's table on the same page.
  // Since T1018 usePageSSE filters per subscriber, so this is the redundant
  // second line rather than the only one; keeping it costs nothing.
  useEffect(() => {
    if (!showFooter || tableId == null) return;
    if (Number(lastEvent?.table) !== Number(tableId)) return;
    refetchAgg();
  }, [lastEvent]); // eslint-disable-line
  const _visRowsSig = useRef('');
  useEffect(() => {
    if (!onVisibleRowsChange) return;
    const ids = displayOrderIds(treeCtl ? treeCtl.shownRows : table.getRowModel().rows, groupTree);   // T1866: display order, not pre-sort; T2274 tree: what it shows
    const sig = ids.join(',');
    if (sig === _visRowsSig.current) return;
    _visRowsSig.current = sig;
    onVisibleRowsChange(ids);
  });

  // Fresh-duplicate display state (T216: extracted to useFreshDupDisplay) --
  // freshDups/movedIds, the click-away dismissal and the displayItems reorder
  // that rides a fresh dup right after its source row (bypasses TanStack sort).
  // setFreshDups feeds useTableEditing/useRowOps below.
  const {
    freshDups, setFreshDups, freshDupIdSet, movedIds, displayItems,
  } = useFreshDupDisplay({ renderItems });
  // T894: the defaultCollapsed seeding effect used to sit here. It is gone --
  // useTableSortGroup resolves each group's collapse state at render time, and
  // owns the one effect that still matters (reset on grouping-definition change).

  // ── Row operation handlers ──
  // Rebuilt every render with a plain call (T216: factory in table/rowStatus.js)
  // -- identical semantics to the old inline const, so the closure always sees
  // the current dropdown values. Consumed by useRowOps at commit time.
  const computeRowStatus = makeComputeRowStatus({
    userDropdownsEnabled, userDropdowns, dropdownValues,
    dataKeyRef, fieldTitlesRef,
  });

  const {
    selAnchor, setSelAnchor,
    selFocus, setSelFocus,
    selDragging, setSelDragging,
    fillDragging, setFillDragging,
    setFillFocusSt,
    selBounds, fillBounds,
    redCells,
    rowOrderMap, colOrderMap,
  } = useCellSelection({
    pageId, widgetId: actionWidgetId, allowFillHandle,   // T1269: ctx so the undo replay is gated like the write
    setBrRows: setBrRowsFam,
    brSourceId,
    bulkPatchCells,
    displayItems,
    effectiveCols,
    colHidden,
    fieldType,
    isLocked,
    dataKeyRef,
    fieldOptions,
    fieldTitlesRef,
    schemaMapRef, fieldMetaRef,   // T1291: `required` is field_meta, not Baserow schema
    scrollRef: scrollZoneRef,
    stopScrollZones: stopScroll,
    editingCellRef,
  });

  const { editingCell, setEditingCell, commitCell } = useTableEditing({
    fieldTypes, fieldType,
    brRows, setBrRows: setBrRowsFam, brSourceId, dataKeyRef, patchCell, editingCellRef,
    fieldTitlesRef, computeRowStatus, displayItems,
    setFreshDups, setErrorCell, onPatch,
    activeSortRef,
    pageId, widgetId: actionWidgetId || widgetId,   // T1578: the origin of a cell edit, for the undo step
  });

  const navRowsGetterRef = useRef(null);
  navRowsGetterRef.current = () => displayOrderIds(treeCtl ? treeCtl.shownRows : table.getRowModel().rows, groupTree);   // T1866; T2274

  const {
    handleAddRow, handleDuplicateRow, handleBulkDuplicate,
    execDelete, handleInsertAbove, handleInsertBelow,
    handleCopyCells, handleEnlargeRow,
  } = useRowOps({
    brSourceId, brRows, setBrRows,
    selectedRows, setSelectedRows,
    setFreshDups, computeRowStatus,
    table, widgetColConfigRef, dataKeyRef,
    colHidden, getLabel,
    pageId, actionWidgetId,
    recordLayoutId,
    recordSectionId,
    getNavRowsRef: navRowsGetterRef,
    onRowsCreated,
    patchCell,
    setEditingCell,
  });

  // T302: "Create record" -- the form sibling of handleAddRow. Opens the create
  // form (pinned formId, else the table's default / a synthesized one, T286) and
  // splices the created row into the grid on save, exactly like the blank-add
  // path does; the record is never written before the user hits Create.
  // T863: the form opens SEEDED from the ACTIVE filter layers (developer tree +
  // curated tab + dropdowns + ad-hoc conditions + quick filters), so the new
  // record starts out matching what the user is looking at instead of vanishing
  // on save. Best-effort: a failed derivation opens the form unseeded. The
  // form-side gate (RecordFormModal) keeps the seed to fields the form shows;
  // every value stays editable.
  // T930: THE definition of "what the active filters seed" for this grid, in one
  // place. handleCreateRecord below uses it, and it is also published into
  // prefillRef so an action button in the widget header ABOVE this component
  // can seed its form identically -- that button is the path people actually
  // use, and until now it was the only create path with no filter seed at all.
  // Publishing a function instead of the layer data is deliberate: the header
  // strip never has to know what counts as an active layer, so the two paths
  // cannot drift the way two copies of this list would.
  const computeFilterPrefill = useCallback(async () => {
    try {
      const prefill = await deriveFilterPrefill([
        rawFilters,
        activeTabFilters,
        { conditions: dropdownConditions },
        userConditions,
        { conditions: quickConditions },
      ], schemaMapRef.current, { tableId });   // T934: resolve link titles -> ids
      return Object.keys(prefill).length ? prefill : null;
    } catch { return null; }
  }, [rawFilters, activeTabFilters, dropdownConditions, userConditions, quickConditions, schemaMapRef]);

  useEffect(() => {
    if (!prefillRef) return undefined;
    prefillRef.current = computeFilterPrefill;
    return () => { if (prefillRef.current === computeFilterPrefill) prefillRef.current = null; };
  }, [prefillRef, computeFilterPrefill]);

  const handleCreateRecord = useCallback(async () => {
    if (!tableId) return;
    const initialValues = await computeFilterPrefill();
    window.dispatchEvent(new CustomEvent('edablo:open-record-form', { detail: {
      tableId, pageId, widgetId: actionWidgetId || widgetId,   // T1639
      // T945: host record of a linked-view embed (null on a page canvas), so a
      // link field back to it opens filled; onRowsCreated stays as the fallback
      // for a form that does not show that field.
      parentCtx,
      ...(createFormId ? { formId: createFormId } : {}),
      ...(initialValues ? { initialValues } : {}),
      onCreated: (row) => {
        const nid = row?.rowId ?? row?.Id ?? row?.id;
        if (nid == null) return;
        // T1167: the form may have MATCHED an existing row instead of adding one
        // (a key field is set on it). Appending then puts a second copy of a row
        // the grid may already be showing, and marks it "new" when it is not.
        if (row?.created === false) {
          setBrRows(prev => prev ? prev.map(r => ((r?.Id ?? r?.id) === nid ? { ...r, ...row } : r)) : prev);
          onRowsCreated?.([nid]);
          return;
        }
        setBrRows(prev => prev ? [...prev, row] : [row]);
        setFreshDups(prev => ({ ...prev, [nid]: { srcId: null, pos: 'end', ...computeRowStatus(row) } }));
        onRowsCreated?.([nid]);
      },
    } }));
  }, [tableId, createFormId, computeFilterPrefill, setBrRows, setFreshDups, computeRowStatus, onRowsCreated, parentCtx]);

  // Export (T27) + page-PDF print state (T45) (T216: extracted to
  // useTableViewExport) -- exportBusy, the view-payload builder + always-current
  // ref, the print-registry effect and handleExport.
  // Export (T27) + page-PDF print state (T45) (T216: extracted to
  // useTableViewExport) -- exportBusy, the view-payload builder + always-current
  // ref, the print-registry effect and handleExport. T839 adds the widget-scope
  // PDF export (its own button, its own preview) alongside the CSV/XLSX menu.
  const {
    exportBusy, handleExport,
    pdfBusy, handlePdfExport, pdfPreview, closePdfPreview,
  } = useTableViewExport({
    visibleCols, getLabel, activeGrouping, aggSelections,
    internalSearch, globalFilter, sorting,
    tableId, pageId, actionWidgetId, widgetId,
    effectiveFilters, scopeRowIds,
    showLeadCol, leadColMode, tableInstRef, hierarchy, treeCtl, treeFamilyBase: _treeFamilyBase,   // T2274
    colorRules,                     // T288: row colour rules onto paper
    widgetColConfig,                // T799: attachment columns print as the cell shows them
    pdfCfg,                         // T839: this widget's resolved export settings
    exportFilename,                 // T839: CSV/XLSX name template
    widgetName,                     // T839: what {widget} resolves to
  });

  // T1479 slice 4: the toolbar's boundary, named like the modals' one above so
  // both are readable by the same AST check. Eighty props at the call site and
  // eighty again in the signature -- 160 lines carrying names across a boundary,
  // and the reason nobody ever added the eighty-first: it meant editing both
  // lists. Two of the eighty were dead on arrival (`widgetColConfig`,
  // `scrollToCol`: declared, passed, never read) and are gone from both ends --
  // invisible while they were props, because an unused prop is not an unused
  // variable. Measured with unreadParams() BEFORE the move, not discovered by
  // lint after it.
  //
  // A SEPARATE context from the modals', on purpose: the two sets are not read
  // together, and one shared "table context" would put every toolbar value
  // within reach of a modal and back again -- which is how a boundary stops
  // meaning anything and becomes a bag.
  // T1479 slice 5: fifty props each side, six of them dead -- see HeaderRow.jsx.
  const _headerCtx = {
    table, selectableRows: treeCtl ? treeCtl.hitRows : null,   // T2274: select-all = the hits
    canSelect,
    allowEnlarge,
    allowFillHandle,
    gridLinesV,
    selectedRows,
    setSelectedRows,
    colHidden,
    dragOverColId,
    setDragOverColId,
    isDev: editMode || allowColReorder,
    onColReorder,
    dragColRef,
    widgetColConfig,
    editingHeader,
    setEditingHeader,
    editingLabel,
    setEditingLabel,
    fieldTitlesRef,
    setColLabels,
    onColumnPropChange,
    getLabel,
    getDescription,
    sorting,
    allowUserSort,
    allowColMenu: editMode || allowUserSort || allowUserGrouping || userFilterButton,
    onColumnSettings: (fid, anchor) => setColSettings({ fieldId: fid, anchor }),
    DEFAULT_LABELS,
    showFieldTypeIcons,
    highlightedColId,
    activeMenuColId: colSettings?.fieldId ?? null,
    headerSel: headerSelEnabled ? headerSel : null,
    getFieldUidt,
    colWindow,
    frozenColsMap,
    onLeadColContextMenu: (anchor) => setLeadColPicker({ anchor }),
    showLeadCol: showLeadCol || manualSortSelected || treeOn, treeOn,
    allowUserResizeColumns: editMode || allowUserResizeColumns,
    addFieldColumn,
    onAddField: onAddFieldEnd,
    addColumnPicker: editMode && !!onColVisibilityChange,
    onAddColumnPick: (anchor) => setAddColPicker({ anchor }),
  };

  const _toolbarCtx = {
    viewNav,
    toolbarRef,
    colsReady,
    suppressToolbarRow,
    userDropdowns,
    userDropdownsEnabled,
    userTabs,
    allTab,
    userTabsEnabled, tabCounts, showTabCounts, hideEmptyTabs,   // T2252
    onReorderUserTabs, widgetId: userFilterKey, onAddUserTab, canDesignFilters,   // T1755 S1b: the Operator keys its listener on widgetId
    saved: withToolbarFilters(savedSets, userConditions, quickConditions),   // T2517 (the filter button too); T1755: read by the "My filters" strip and by OperatorButton
    onReorderUserDropdowns,
    dropdownValues,
    setDropdownValues,
    defaultDropValues,
    fieldOptions,
    optionsCtx: { pageId, widgetId: userFilterKey },  // T868
    userFilterButton,
    quickFilterFields,
    quickFilterValues,
    setQuickFilterValues,
    allowUserGrouping,
    allowUserSort,
    allowUserSearch,
    allowExcelImport,
    onImportClick: openImport,
    allowCreateRecord,
    onCreateRecord: handleCreateRecord,
    onExport: allowExport ? handleExport : null,
    exportBusy,
    onExportPdf: pdfCfg?.enabled ? handlePdfExport : null,
    pdfLabels: pdfCfg?.labels ?? null,   // T2055: designer's button mode + label preset
    pdfBusy,
    allowUserRowHeight,
    activeTabId,
    setActiveTabId,
    visibleCols,
    groupBtnRef,
    groupPanelOpen,
    setGroupPanelOpen,
    userGroupingState,
    setUserGrouping,
    grouping,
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
    manualOrderAvailable: manualBound, onSortToManual,
    onManualOrderReset: (manualOrderKind === 'list' && onManualListSave) ? (() => onManualListSave('')) : null,
    resetUserSort,
    rhBtnRef,
    rhPanelOpen,
    setRhPanelOpen,
    setUserRowHeight,
    userRowHeight,
    effectiveRowHeight,
    rowHeight,
    onUserRowHeight,
    LS_ROW_H_KEY,
    searchOpen,
    setSearchOpen,
    searchInputRef,
    internalSearch,
    setInternalSearch,
    isDev: editMode,
    resetColumnWidths: allowUserResizeColumns ? resetColumnWidths : null,
    hasCustomWidths: allowUserResizeColumns ? hasCustomWidths : false,
    toolbarSlot,
  };

  const _modalsCtx = {
    attachmentModal, bulkEditColsFor, bulkEditOpen, canBrowseRaw, canEditSchema, changeLeadColMode,
    commitCell, confirmDeleteState, duplicateFieldPrompt, editMode, expandCell, fieldTitlesRef, frozenColsMap, getCollaboratorOptions, getLabel, handleBulkEditApply, headerSel, importFields,
    importOpen, isLocked, leadColMode, pageId, publicLinkRowId, rawArrange, resetFreeze, rowMenuAnchor,
    rowMenuOpenId, rtPreview, schemaMapRef, selectedRows, setAttachmentModal, setBulkEditOpen,
    setConfirmDeleteState, setDelFields, setDuplicateFieldPrompt, setExpandCell, setFreezeUpToHere,
    setImportOpen, setPublicLinkRowId, setRowMenuOpenId, setRtPreview, setSelectedRows, user,
    widgetColConfigRef, actionWidgetId, addColPicker, aiExtract, allowAdd, allowBulkEdit, allowCopy,
    allowDelete, allowEnlarge, allowExcelImport, allowPublicLink, allowUserGrouping, allowUserSort, brRows,
    brSourceId, closePdfPreview, colSettings, d4CreateFilter, d4Duplicate, d4InsertLeft, d4InsertRight,
    dataKeyRef, depsField, doFieldDuplicate, execDelete, fieldEditor, fieldMetaRef,
    freezePrimaryCol: isRaw, canEditFreeze, handleBulkDuplicate, handleCopyCells, handleDuplicateRow, handleEnlargeRow,
    handleFieldEditorSaved, handleInsertAbove, handleInsertBelow, handleSortingChange, leadColPicker, loadBrData, onAddFieldEnd, onColVisibilityChange,
    onColumnPropChange, onFieldFormatChange, onUnlinkRow, patchCell, pdfPreview, publicLinkFormId,
    rawColMenu, scopeRowIds, setAddColPicker, setBrRows, setColSettings, setDepsField, setFieldEditor, setInsertTarget, setLeadColPicker, setUserGrouping,
    tableId, widgetColConfig, widgetId,
  };
  const _bodyCtx = {
    // T1627: zoneGrows = the same `!allowWindowed` the pinned header runs on
    // (`autoHeight && !fullBleed` -> height cap Infinity -> the zone grows to its
    // content and can never scroll). The row virtualizer used to re-derive that
    // from the zone's pixels, which is right only once the growth has finished.
    manualDrag: manualDragActive ? { onDrop: handleManualDrop } : null, scrollRef: scrollZoneRef, zoneGrows: !allowWindowed,
    cfgPageId: pageId, cfgWidgetId: actionWidgetId||widgetId, cfgViewId: viewScopeId, flashCells, table, displayItems, groupChips,
    effectiveCols, colHidden, canSelect, allowCopy, allowDelete, allowBulkEdit, allowPublicLink,
    publicLinkActiveRowId: publicLinkRowId, allowEnlarge, onUnlink: onUnlinkRow, handleEnlargeRow,
    lastCheckedIdxRef, allowFillHandle, gridLinesH, gridLinesV, allowAdd, activeGrouping, colsReady,
    colorRules, schemaMapRef, rowPx, freshDupIdSet, freshDups, movedIds, pendingFilterRowId, hoveredRowId,
    setHoveredRowId, selectedRows, setSelectedRows, rowMenuOpenId, setRowMenuOpenId, setRowMenuAnchor,
    onToggleGroup: toggleGroupCollapsed, getGroupDisplayValue, setHoveredCellKey, hoveredCellKey,
    setSelAnchor, setSelFocus, setSelDragging, selAnchor, selFocus, selBounds, fillBounds, fillDragging,
    setFillDragging, setFillFocusSt, redCells, rowOrderMap, colOrderMap, isLocked, fieldType, editingCell,
    setEditingCell, commitCell, brRows, setBrRows, brSourceId, dataKeyRef, patchCell, onPatch,
    linkedFieldsRef, widgetColConfig, widgetColConfigRef, setErrorCell, errorCell, setHoveredExpandCell: quietHover(setHoveredExpandCell),   // T2239
    hoveredExpandCell, setAttachmentModal, setRtPreview, setExpandCell, durationFmtRef, colForceTzRef,
    multiSelectSaves, richTextCols, statusColors, getOptions, getCollaboratorOptions, getLinkText,
    getLabel, colAlign, fieldTitlesRef, handleAddRow,
    groupStatsRow: activeGrouping && groupTree ? {
      // T891: every row belongs to exactly one group whether or not that
      // group is expanded, so the count comes from the row model. Counting
      // renderItems made "Collapse all" report 0 records.
      recordCount: table.getRowModel().rows.length,
      groupCount: groupTree.length,
      anyCollapsed: anyGroupCollapsed(groupTree),
      onExpandAll: expandAllGroups,
      onCollapseAll: collapseAllGroups
    } : (treeCtl?.statsRow ?? null),   // T2085: the tree reuses the bar
    colWindow, frozenColsMap, showLeadCol: showLeadCol || manualSortSelected || treeOn, leadColMode, treeCtl, treeOn,
  };
  return (
    <>
      <div className={(chromeless ? "rounded-xl bg-surface overflow-hidden" : "rounded-xl border border-line bg-surface shadow-sm overflow-hidden")} style={{height:cardHeight,display:'flex',flexDirection:'column'}}>

      {!colsReady && <GridSkeleton />}

      {/* T1479 slice 4: the toolbar's own boundary. Eighty props at this call
          site and eighty again in the signature -- 160 lines whose only job was
          to carry a name across one boundary, and the reason nobody ever added
          the eighty-first: it meant editing both lists. Two of the eighty were
          already dead (`widgetColConfig`, `scrollToCol`) -- invisible while they
          are props, because an unused prop is not an unused variable.
          Separate from the modals' context on purpose: the two sets are not read
          together, and one shared "table context" would put every toolbar value
          within reach of a modal and back again. */}
      <TableGridToolbarProvider value={_toolbarCtx}>
        <TableToolbar />
      </TableGridToolbarProvider>
      <div
        style={{ position:'relative', display: colsReady ? '' : 'none', flex:1, minHeight:0 }}
        onMouseMove={e => {
          // T988 S1: during a selection/fill drag the hook owns the scrolling. The
          // hover edge zones arm on their own 220ms dwell and would add a second
          // loop on the same axis — one drag, double speed.
          if (selDragging || fillDragging) return;
          handleScrollZoneMouseMove(e);
        }}
        onMouseLeave={stopScroll}
        onDragOver={handleScrollZoneDragOver}
        onDrop={stopScroll}
        onDragEnd={stopScroll}
      >
        {/* Left edge scroll zone — decorative only, pointerEvents:none. Offset by
            leftInset so the gradient + chevron mark where the zone actually arms:
            at left:0 they sat under the pinned lead/frozen columns, which are
            excluded from the zone, so the cue was invisible exactly when armed. */}
        <div style={{ position:'absolute', left:leftInset, top:0, bottom:0, width:52, zIndex:20, pointerEvents:'none', background: showLeft && hoverZone === 'left' ? 'linear-gradient(to right, color-mix(in srgb, var(--canvas) 88%, transparent) 0%, transparent 100%)' : 'transparent', transition:'background 0.12s', display:'flex', alignItems:'center', paddingLeft:8 }}>
          <ChevronLeft size={14} style={{ opacity: showLeft && hoverZone === 'left' ? 0.45 : 0, transition:'opacity 0.12s', color:'var(--fg-muted)', flexShrink:0 }} />
        </div>
        {/* Right edge scroll zone — decorative only, pointerEvents:none */}
        <div style={{ position:'absolute', right:0, top:0, bottom:0, width:52, zIndex:20, pointerEvents:'none', background: showRight && hoverZone === 'right' ? 'linear-gradient(to left, color-mix(in srgb, var(--canvas) 88%, transparent) 0%, transparent 100%)' : 'transparent', transition:'background 0.12s', display:'flex', alignItems:'center', justifyContent:'flex-end', paddingRight:8 }}>
          <ChevronRight size={14} style={{ opacity: showRight && hoverZone === 'right' ? 0.45 : 0, transition:'opacity 0.12s', color:'var(--fg-muted)', flexShrink:0 }} />
        </div>
        {/* T1091 S1: column-selection readout. Bottom-centred over the grid so it
            never covers the header cells it is describing; in S2 this strip is
            where the group actions (move / hide / delete) hang. */}
        {headerSel.count > 0 && (
          <div className="text-xs" style={{ position:'absolute', left:'50%', bottom:12, transform:'translateX(-50%)', zIndex:25,
                        display:'flex', alignItems:'center', gap:10, padding:'6px 12px',
                        background:'var(--surface)', border:'1px solid var(--line)',
                        borderRadius:'calc(8px * var(--radius-factor, 1))', boxShadow:'var(--shadow-menu)',
                        color:'var(--fg-2)', whiteSpace:'nowrap' }}>
            <span>{headerSel.count} {headerSel.count === 1 ? 'column' : 'columns'} selected</span>
            <button type="button" onClick={headerSel.clear} className="text-fg-muted hover:text-fg">Clear</button>
          </div>
        )}
        {delFields && (
          <DeleteFieldsModal
            tableId={brSourceId}
            fields={delFields}
            onClose={() => setDelFields(null)}
            onDone={() => { setDelFields(null); headerSel.clear(); }}
          />
        )}
        {/* T2058: horizontal bar pinned to the screen bottom while the zone's own
            bar is below the fold (Auto height, or a Fixed cap taller than the window). */}
        <StickyHScrollbar zoneRef={scrollZoneRef} />
        <div ref={scrollZoneRef} className="overflow-x-auto" style={{ height:'100%', overflowY:'auto', scrollbarGutter:'stable' }}
          onMouseDownCapture={headerSel.count > 0 ? (e) => {
            // T1091 S1: a press anywhere outside the header row drops the column
            // selection. Capture phase so it lands before the cell's own
            // selection/edit handlers, and mousedown (not click) so it also
            // clears when the press starts a cell drag.
            const t = e.target;
            if (t instanceof Element && t.closest('thead')) return;
            headerSel.clear();
          } : undefined}>
          <table ref={tableRef} style={{ width: table.getTotalSize() + leadColWidth(hasLeadCol, allowEnlarge, treeOn) /* T1945: one width for th/td/footer/freeze; 72 was a stale 2-cell relic */, borderSpacing: 0, tableLayout: 'fixed', borderTop: allowFillHandle ? '1px solid var(--line)' : undefined, ...(freezeOn ? {} : { width: '100%', minWidth: (table.getTotalSize() + leadColWidth(hasLeadCol, allowEnlarge, treeOn)) * 0.6, maxWidth: table.getTotalSize() + leadColWidth(hasLeadCol, allowEnlarge, treeOn) }) }} className="text-xs border-separate [font-variant-numeric:tabular-nums]">
          <TableGridHeaderProvider value={_headerCtx}>
            <HeaderRow />
          </TableGridHeaderProvider>
          <TableGridBodyProvider value={_bodyCtx}>
            <TableBody />   {/* T1479 slice 3: was 95 props, listed twice */}
          </TableGridBodyProvider>
          {showFooter && (
            <TableFooter
              headers={(table.getHeaderGroups()[0] && table.getHeaderGroups()[0].headers) || []}
              colWindow={colWindow}
              colHidden={colHidden}
              frozenColsMap={frozenColsMap}
              hasLeadingCb={hasLeadCol} leadW={leadColWidth(hasLeadCol, allowEnlarge, treeOn)}
              allowFillHandle={allowFillHandle}
              gridLinesV={gridLinesV}
              uidtById={Object.fromEntries((visibleCols || []).map(c => [c.id, c.uidt]))}
              numFmtById={Object.fromEntries((visibleCols || []).map(c => [c.id, numFmtFromSchema(schemaMapRef.current[c.id] || {})]))}
              aggSelections={aggSelections}
              setAggSelection={setAggSelection}
              aggResults={aggResults}
              aggLoading={aggLoading} aggError={aggError} onRetryAgg={refetchAgg}
              rowCount={aggRowCount}
              loadedCount={brRows ? brRows.length : null}
              windowTotal={brTotal}
              showSummarize={showFooter}
            />
          )}
        </table>
        </div>
        {/* T1589: sibling of the scroll box, never a child (a child scrolls away).
            State is useScrollZones' -- it already measures this node. */}
        <ScrollEdges edges={scrollEdges} />
      </div>
    </div>
      {canSelect && selectedRows.size > 0 && (
        <SelectionBar count={selectedRows.size} allowBulkEdit={allowBulkEdit} onHeight={onSelectionBarHeight}
          onClear={() => setSelectedRows(new Set())} onBulkEdit={() => setBulkEditOpen(true)} actions={{ buttons: selectionButtons, tableId, widgetId: actionWidgetId, rowIds: selectedRows }} />
      )}
      <TableGridModalsProvider value={_modalsCtx}>
        <TableGridModals />   {/* T1479: was 112 props, listed twice */}
      </TableGridModalsProvider>
    </>
  );
}

