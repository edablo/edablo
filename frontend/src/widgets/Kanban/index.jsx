// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Kanban/index.jsx
// "Kanban" view renderer for multi-view ('data') widgets (F16 S1+S3). Board:
// one column per option of ONE single-select field (stackFieldId) plus a
// leading "Uncategorized" column for rows with an empty value. Cards are the
// shared MiniatureCard in its vertical variant (photoSide:'top'); the photo is
// OPTIONAL (photoFieldId null -> text-only card). Card order inside a column
// follows view.sort (flattened to config.setupSort by viewToFlat). Plugs into
// VIEW_RENDERERS keyed by view.type='kanban'. Self-contained on the data side
// (getBrFields + getBrTableData, the same primitives Miniatures uses), so it
// honors scopeRowIds when hosted inside the linked record widget and stays
// decoupled from TableGrid.
//
// S3 -- drag & drop + collapse:
//   - dnd-kit cross-column drag (useDndSensors: a 5 px mouse move; a finger HOLDS 500 ms first, T1837). Drop = optimistic move + PATCH single-select by
//     option TEXT (null clears -> Uncategorized; both directions allowed),
//     registered in the global undoStore on success (Ctrl+Z reverts the move),
//     reverted + toast on 422/403/network error. Own SSE echo reconciles the
//     optimistic map (pending moves survive the refetch, settled ones drop).
//   - Stack collapse: narrow vertical bar (title + count), click expands,
//     persisted per user in localStorage edablo_kanban_collapsed_{widget}_{view};
//     a collapsed stack REMAINS a drop target. Empty stacks are droppable too.
//   - allowDrag (default true, Interactions tab) gates the whole DnD layer.
// Manual reorder inside a stack = S4 (GO 2026-06-11): vertical drag onto
// another card; manual order wins over view.sort, unlisted/new cards keep
// their sort position after the manual block. Persist: localStorage per user
// (edablo_kanban_order_{widget}_{view}) -- the spec's recommended default; zero
// server writes, Baserow `order` untouched. Dropping a card from ANOTHER
// stack onto a specific card also lands it in that slot of the target.
//
// config keys (view.typeConfig + shared, flattened by viewToFlat):
//   tableId, filters     - shared source + developer filter -> server WHERE
//   setupSort            - view.sort [{id:'field_XXXX', desc}] (client-side)
//   stackFieldId         - 'field_XXXX' of the single-select to stack by;
//                          auto-default: first single_select of the table
//   showUncategorized    - leading column for empty values (default true)
//   columnOrder          - T86: per-view board column order, option IDs (+ the
//                          '__none__' sentinel for Uncategorized). Empty/absent
//                          = the field's own option order. Reconciled against the
//                          live options in columnLayout.js (new options append,
//                          deleted ones drop, renames survive). Designer-only.
//   hiddenColumns        - T86: option IDs / '__none__' hidden from the board.
//                          Orthogonal to hideEmptyStacks (explicit vs empty).
//   hideEmptyStacks      - hide option columns with zero records (default false)
//   showCount            - record count per stack header (default true)
//   photoFieldId         - attachment field for the card photo, or null
//   lines / slot1FieldId / slot2Fields - card content (shared MiniatureCard model)
//   colorRules           - reused background/leftBorder rules (_evalRule)
//   allowDrag            - drag between stacks (default true)
//   allowEnlarge         - card click -> edablo:open-record (default true)
//   title, titleMode     - optional heading
//   swimlaneFieldId      - 'field_XXXX' to group rows into horizontal lanes
//                          (T16 S0). Empty/unresolved -> classic single-axis
//                          board; the 1-D render path is byte-identical. A
//                          single-select drives lane order + colors
//                          (Uncategorized first + orphaned values); any other
//                          type -> one lane per distinct value. A drag changes
//                          the stack single-select AND -- when the swimlane field
//                          is itself a single-select -- the swimlane on a lane
//                          change (T16 S2): one PATCH + one undo step. Any other
//                          lane type stays read-only (the card snaps back).
//   showEmptyLanes       - keep single-select option lanes with zero records
//                          (default false)
//
// NOTE: do NOT import ListPanel / WidgetConfigPanel here (import cycle ->
// white page at runtime; the build does not catch it).

import { ACCENT, ROW_HEIGHT, MARGIN } from '../../constants';
import { sortBySetup } from '../../utils/sortingFns';   // T1836: the setup sort Gallery held a copy of
import { fieldOptionsMap } from '../../utils/fieldOptionsMap';   // T1474: ten widgets built this map themselves
import { useState, useEffect, useMemo, useCallback, useContext, useRef, Fragment, memo } from 'react';
import portal from '../../utils/portal';
import { Columns3, ChevronsRightLeft, ChevronDown, ChevronRight, ArrowUp, ArrowDown, ArrowUpDown, RotateCcw, EyeOff } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import useOpenRecord from '../../hooks/useOpenRecord';
import { DndContext, DragOverlay, pointerWithin, useDraggable, useDroppable } from '@dnd-kit/core';
import useDndSensors from '../../hooks/useDndSensors';
import MiniatureCard from '../../components/MiniatureCard';
import useCardActions, { CardQuickActions, cardActionFieldIds } from '../../hooks/useCardActions';   // T1836
import { stackColumnLayout, moveColumn, toggleHidden, UNCAT_KEY } from './columnLayout';
import { computeBoard, rid } from './boardModel';   // T1479 action 3
import DropGhost from './DropGhost';
import { useDropSlot } from './useDropSlot';
import { useKanbanDrop } from './useKanbanDrop';   // T1479 action 3
import GroupByPopover from './GroupByPopover';   // T1479 action 3
import usePrintState from '../../hooks/usePrintState';           // T45 S6
import { cardDefOf, printFieldIds, printableColorRules } from '../../utils/printState';
import { useAuth } from '../../context/AuthContext';
import { usePreview } from '../../context/PreviewContext';
import { canEditInterface } from '../../utils/roles';
import { rowPaint, channelBlinkStyle } from '../../components/table/tableHelpers';
import { brHex, textOnBg } from '../../components/table/columnHelpers';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import { usePageSSE } from '../../hooks/usePageSSE';
import { createOwnMoves } from '../../utils/ownEdits';
import { PageIdContext } from '../../context/PageIdContext';
import ViewSwitcher from '../../components/ViewSwitcher';
import useRowsMinusDeleted from '../../hooks/useRowsMinusDeleted';
import WidgetActionButtons, { hasWidgetActionButtons } from '../../components/WidgetActionButtons';
import SearchControl from '../../components/table/SearchControl';
import FilterButton from '../../components/table/FilterButton';
import UserFilterBar from '../../components/UserFilterBar';
import useUserFilters from '../../hooks/useUserFilters';
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';   // T1012/T1014
import useUserFilterReorder from '../../hooks/useUserFilterReorder';   // T1015
import { readJSON, writeJSON, readSessionJSON, writeSessionJSON } from '../../utils/storage';   // T1836: the session pair was a private copy
import { useTheme } from '../../context/ThemeContext';
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1449: config now reaches a hook dep array (KL-698)
import useSchemaThenRows from '../../hooks/useSchemaThenRows';   // T1449: schema -> narrowed rows, with the scoping
import useEscapeKey from '../../hooks/useEscapeKey';
import { ViewState } from '../../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies
import { toolbarTitleCls } from '../../utils/textSizes';   // T2304: title size / alignment in the toolbar
const STACK_W = 272; // px column width; the board scrolls horizontally

// Per-session, per-user view prefs (sessionStorage): the column sort override
// lives here -- it is intentionally NOT persisted across sessions (like a
// user's own column widths) and resets to the designer's configured order on a
// fresh session. localStorage helpers (readJSON/writeJSON) stay for the
// persistent manual drag order.
// T82: default per-session view-toolbar state (quick search + user filter
// conditions + group-by override). Factory so each reset/init yields a FRESH
// object -- never store a shared default into state or sessionStorage, never
// mutate the nested userFilters/groupBy in place.
const mkKanbanView = () => ({ search: '', userFilters: { logicalOperator: 'and', conditions: [] }, groupBy: { stackFieldId: null, swimlaneFieldId: null } });
import { defaultTitleMode } from '../../utils/titleModeDefaults';

// One draggable card. Wrapper div carries the dnd listeners; the inner
// MiniatureCard keeps its own onClick (the shared sensor's activation lets
// plain clicks through). attributes are intentionally NOT spread so the
// wrapper does not duplicate the button role of the card inside.
function KanbanCard({ dragId, fromOck, fromColKey, fromLaneKey, row, canDrag, ghostShown, ghostH, children }) {
  // No sortable transform/transition on purpose: the drop cue is a real
  // placeholder in the column (DropGhost), and useCardSlide animates the cards
  // moving apart. While the placeholder is on screen the source card is invisible
  // and takes no space (it stays the dnd node); with no target it shows faded.
  // Draggable + droppable (not useSortable): nothing here is sorted by dnd-kit,
  // and the sortable bookkeeping is paid per card on every slot change.
  const { setNodeRef: setDragRef, listeners, isDragging } = useDraggable({
    id: dragId, data: { fromOck, fromColKey, fromLaneKey, row }, disabled: !canDrag,
  });
  const { setNodeRef: setDropRef } = useDroppable({ id: dragId, disabled: !canDrag });
  const setNodeRef = useCallback((el) => { setDragRef(el); setDropRef(el); }, [setDragRef, setDropRef]);
  return (
    <div ref={setNodeRef} {...listeners} data-knb-card={dragId}
      className={'shrink-0 ' + (canDrag ? 'select-none ' : '') + (isDragging ? (ghostShown ? 'invisible' : 'opacity-40') : '')}
      style={canDrag ? { touchAction: 'manipulation', WebkitTouchCallout: 'none',
        // no space, same box (body gap-1.5 = 0.375rem); hidden = display:none would measure as zero
        marginBottom: isDragging && ghostShown ? 'calc(-' + ghostH + 'px - 0.375rem)' : undefined } : undefined}>
      {children}
    </div>
  );
}

// T2483: every slot change during a drag re-renders the board; the card FACES
// cannot change meanwhile, so they are skipped unless their record did (150
// cards cost a third of the drag otherwise).
// `frozen` and `row` are read by the comparison, not by the body.
const Face = memo(function Face({ children, frozen: _frozen, row: _row }) { return children; }, (prev, next) => next.frozen && prev.row === next.row);

// One stack column: droppable in BOTH the expanded and the collapsed shape.
// In 2-D (swimlanes) the cell carries a unique dropId per (lane x column) and
// sizes to its content (the board scrolls); in 1-D it fills the row and scrolls
// internally, byte-identical to the classic single-axis board.
//
// T86 S2 -- `design` (designer only, null off-designer): the header doubles as a
// native HTML5 drag handle that reorders the BOARD columns (the same gesture the
// table's HeaderRow uses; a different event system from the dnd-kit card DnD, so
// the two cannot fight over a gesture) plus an eye-off button that hides the
// column. A vertical accent bar marks the insertion side while dragging.
function StackColumn({ s, dropId, collapsed, onToggle, onSortClick, sortActive, canDrag, showCount, twoD, design = null, hasGhost = false, children }) {
  const { setNodeRef, isOver } = useDroppable({ id: dropId, disabled: !canDrag });
  const { t } = useTranslation('common');
  const hot = canDrag && isOver;
  const hCls = twoD ? 'self-stretch' : 'h-full';
  const overCls = design && design.overSide === 'left' ? ' border-l-2 border-l-accent'
    : design && design.overSide === 'right' ? ' border-r-2 border-r-accent' : '';
  if (collapsed) return (
    <button ref={setNodeRef} onClick={onToggle} title={t('kanban.expand', { name: s.title })}
      className={'shrink-0 ' + hCls + ' w-9 flex flex-col items-center gap-2 py-2 rounded-lg border bg-canvas transition-colors ' + (hot ? 'border-accent ring-1 ring-accent/60' : 'border-line hover:border-accent/60')}>
      <span className="text-2xs font-semibold text-fg-muted" style={{ writingMode: 'vertical-rl', maxHeight: 180, overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.title}</span>
      {showCount && <span className="text-2xs text-fg-faint">{s.rows.length}</span>}
    </button>
  );
  return (
    <div ref={setNodeRef}
      onDragOver={design ? design.onDragOver : undefined}
      onDragLeave={design ? design.onDragLeave : undefined}
      onDrop={design ? design.onDrop : undefined}
      className={'shrink-0 w-[272px] ' + hCls + ' flex flex-col rounded-lg border bg-canvas transition-colors ' + (hot ? 'border-accent ring-1 ring-accent/60' : 'border-line') + overCls}
      style={twoD ? { minHeight: 60 } : undefined}>   {/* T1837 (the maintainer): 272 px on EVERY screen -- a full-width phone column (T711) hid the stack a card is dragged to */}
      <div className={'shrink-0 flex items-center gap-1.5 px-2 py-1.5' + (design ? ' cursor-grab active:cursor-grabbing' : '')}
        draggable={!!design}
        onDragStart={design ? design.onDragStart : undefined}
        onDragEnd={design ? design.onDragEnd : undefined}
        title={design ? 'Drag to reorder this column' : undefined}>
        {s.hex ? (
          <span className="text-2xs font-semibold px-2 py-0.5 rounded-full truncate" style={{ background: s.hex, color: textOnBg(s.hex) }}>{s.title}</span>
        ) : (
          <span className="text-2xs font-semibold px-2 py-0.5 rounded-full truncate bg-surface border border-line text-fg-muted">{s.title}</span>
        )}
        {showCount && <span className="text-2xs text-fg-muted shrink-0">{s.rows.length}</span>}
        {/* the spacer absorbs the free space, so the ml-auto on the buttons
            below becomes a no-op and they stay glued to the right edge */}
        {design && <span className="flex-1" />}
        {design && (
          <button onClick={design.onHide} title="Hide this column (designer)"
            className="shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface"><EyeOff size={14} /></button>
        )}
        {onSortClick && <button onClick={onSortClick} title={t('kanban.sortColumn')} className="ml-auto shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface" style={sortActive ? { color: 'var(--accent)' } : undefined}><ArrowUpDown size={14} /></button>}
        {onToggle && <button onClick={onToggle} title={t('kanban.collapse')} className={(onSortClick ? '' : 'ml-auto ') + 'shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface'}><ChevronsRightLeft size={14} /></button>}
      </div>
      <div data-knb-body={dropId} className={(twoD ? '' : 'flex-1 min-h-0 overflow-y-auto ') + 'px-1.5 pb-1.5 flex flex-col gap-1.5'}>
        {children}
        {s.rows.length === 0 && !hasGhost && <div className="text-2xs text-fg-faint px-1 py-2">{t('viewState.noRecords')}</div>}
      </div>
    </div>
  );
}

export default function KanbanWidget({ config = EMPTY_OBJECT, viewNav, actionWidgetId = null, widgetId = null, onHeightChange, scopeRowIds = null, fullBleed = false, onUnlinkRow = null, onTypeConfigChange = null, toolbarSlot = null }) {
  const emitOpenRecord = useOpenRecord();
  const {
    tableId, filters, setupSort,
    stackFieldId = null, swimlaneFieldId = null,
    columnOrder = null, hiddenColumns = null,
    showUncategorized = true, hideEmptyStacks = false, showEmptyLanes = false, showCount = true,
    photoFieldId = null, lines, colorRules = EMPTY_OBJECT,
    title, titleMode = defaultTitleMode('kanban'), headingSize, align = 'left', allowEnlarge = true, allowDrag = true, allowSort = true, allowCollapse = true, recordLayoutId = null, recordSectionId = null,
    buttons = [],   // T787: header action buttons, same as every other page widget
    allowUserSearch = true, userFilterButton = true, allowUserGrouping = true,
    userTabs = [], userDropdowns = [], allTab = null, defaultTabId = null, filterPersistence = 'remember', userTabsEnabled = true, userDropdownsEnabled = true,
    slot1FieldId = null, slot2Fields = null,
    widgetSize = 'M', cardActions = null,   // T1836: quick actions -- BUTTONS only here, the finger drags cards (dnd-kit)
  } = config;

  const pageId = useContext(PageIdContext);
  const { lastEvent } = usePageSSE(pageId, tableId ? [tableId] : []);
  const { theme } = useTheme();
  const _isDark = theme === 'dark';
  const { t } = useTranslation('common');

  // Auto-height: report the board's natural content height (capped by
  // widgetSize) via onHeightChange so the grid sizes this widget to its cards,
  // same contract as Table/Calendar/Miniatures (InterfaceCanvas heightOverrides).
  const onHCRef  = useRef(onHeightChange);
  const boardRef = useRef(null);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);

  const [schema, setSchema] = useState({ map: {}, list: [] });
  const [rawRows, setRows] = useState(null);
  // T798: a record deleted by an action button leaves the board immediately
  // instead of waiting for the SSE echo. Read-time filter -- setRows and the
  // refetch keep seeing the untouched list.
  const rows = useRowsMinusDeleted(tableId, rawRows);
  const [err, setErr] = useState(null);

  // -- T88 S1: curated user filters (designer-configured tabs + dropdowns) -----
  // Reuses the shared useUserFilters hook + UserFilterBar (same source as Table /
  // List). The hook owns runtime state + per-widget LS persistence + the WHERE
  // derivation; it is schema-agnostic, so the dropdown bar's picker option lists
  // come from THIS board's own schema fetch (contract in the useUserFilters
  // header). visibleUser* drop the designer's hidden presets for the end-user
  // (the editor in UserFiltersTab still shows all). `userFilterWhere` is AND-ed
  // into the board fetch WHERE below, alongside the developer + ad-hoc filters.
  const wId = actionWidgetId || widgetId;
  const visibleUserTabs      = useVisibleUserTabs(userTabs);   // T1012: hidden + role allowlist, one definition
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: FULL config lists in -- the bar renders the visible ones, and a move
  // resolved against those would drop what this session cannot see.
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });
  const {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    userFilterWhere,
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey: wId, defaultTabId, filterPersistence,
  });
  // Picker option lists keyed by field id -- same { title, color:hex } shape
  // useTableData builds for the table; single-select fields carry their options
  // in the board's own schema fetch (schema.list).
  const userFilterFieldOptions = useMemo(() => fieldOptionsMap(schema.list ?? []), [schema]);

  // Optimistic moves: String(rowId) -> new option title (null = Uncategorized).
  // pendingRef tracks in-flight PATCHes so an SSE refetch racing them does not
  // snap the card back; settled entries are dropped on the next reload.
  const [moves, setMoves] = useState({});
  // S2 twin of `moves` for the swimlane axis: String(rowId) -> new option title
  // (null = Uncategorized). Same lifecycle/pendingRef as `moves`; laneKeyOf reads
  // it so a card jumps to its new lane on drop before the SSE echo settles.
  const [laneMoves, setLaneMoves] = useState({});
  const reloadRef = useRef(null);
  const [ownMoves] = useState(() => createOwnMoves(() => reloadRef.current?.()));   // T2596
  const pendingRef = useRef(ownMoves);
  const [activeRow, setActiveRow] = useState(null);
  // Drop indicator (placeholder card): the (lane x column) cell + slot the
  // card would land in. Mirrored in a ref so handleDragEnd reads the freshest
  // value without a stale closure; setHint skips no-op updates to limit renders.
  const [dropHint, setDropHint] = useState(null); // { ock, index } | null
  const dropHintRef = useRef(null);
  const setHint = useCallback((h) => {
    const a = dropHintRef.current;
    if (a === h || (a && h && a.ock === h.ock && a.index === h.index)) return;
    dropHintRef.current = h;
    setDropHint(h);
  }, []);

  // S4: manual order inside a stack -- per user, localStorage only (zero
  // server writes; Baserow `order` untouched). { [stackKey]: [rowId,...] }.
  const orderKey = 'edablo_kanban_order_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const [orderMap, setOrderMap] = useState(() => readJSON(orderKey, {}) || {});
  useEffect(() => { setOrderMap(readJSON(orderKey, {}) || {}); }, [orderKey]);
  const saveOrder = useCallback((next) => { setOrderMap(next); writeJSON(orderKey, next); }, [orderKey]);

  // Per-column sort override -- per user, per SESSION (sessionStorage). A user
  // can sort any column A->Z / Z->A for their own session (like their own column
  // widths); "Reset to default" clears it (and the manual drag order for that
  // column) so the column returns to the designer's configured order. Keyed by
  // bare column key, so in 2-D it applies to that option-column across all lanes.
  const colSortKey = 'edablo_kanban_colsort_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const [colSort, setColSort] = useState(() => readSessionJSON(colSortKey, {}) || {});
  useEffect(() => { setColSort(readSessionJSON(colSortKey, {}) || {}); }, [colSortKey]);
  const saveColSort = useCallback((next) => { setColSort(next); writeSessionJSON(colSortKey, next); }, [colSortKey]);

  // T82: per-user, per-SESSION view-toolbar state -- { search, userFilters,
  // groupBy }. Same sessionStorage lifecycle as `colSort` (keyed by widget+view,
  // cleared on a fresh session, reset on demand via resetView). Designer toggles
  // allowUserSearch/userFilterButton/allowUserGrouping gate each control like
  // `allowSort`; the controls themselves mount across S1-S3. S0 lays the store +
  // toolbar shell.
  const viewKey = 'edablo_kanban_view_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const [viewState, setViewState] = useState(() => ({ ...mkKanbanView(), ...(readSessionJSON(viewKey, {}) || {}) }));
  useEffect(() => { setViewState({ ...mkKanbanView(), ...(readSessionJSON(viewKey, {}) || {}) }); }, [viewKey]);
  // Mirror in a ref so patchView computes `next` SYNCHRONOUSLY from the freshest
  // value -- never capture `next` inside a setState updater (see Key learnings:
  // deferred-updater save-loss) -- and stays referentially stable across renders.
  const viewRef = useRef(viewState);
  useEffect(() => { viewRef.current = viewState; }, [viewState]);
  const patchView = useCallback((patch) => {
    const next = { ...viewRef.current, ...patch };
    viewRef.current = next;
    setViewState(next);
    writeSessionJSON(viewKey, next);
  }, [viewKey]);
  const resetView = useCallback(() => {
    const next = mkKanbanView();
    viewRef.current = next;
    setViewState(next);
    writeSessionJSON(viewKey, next);
    // T82 S4: "Reset view" returns the user's WHOLE per-session view to the
    // designer default -- search/filters/group-by AND the per-column sort and the
    // manual drag order (both per-user layers stacked on the configured order).
    saveColSort({});
    saveOrder({});
  }, [viewKey, saveColSort, saveOrder]);
  const viewDirty = useMemo(() => (
    (viewState.search || '') !== '' ||
    (viewState.userFilters?.conditions?.length ?? 0) > 0 ||
    viewState.groupBy?.stackFieldId != null ||
    viewState.groupBy?.swimlaneFieldId != null ||
    Object.keys(colSort || {}).length > 0 ||
    Object.keys(orderMap || {}).length > 0
  ), [viewState, colSort, orderMap]);

  // T82 S1-S3: local UI open-state for the per-user toolbar controls. The control
  // VALUES live in viewState (sessionStorage); these flags are pure view state.
  // Search toggles an inline input; Filter + Group-by open anchored SmartPortal
  // popovers (Esc + click-outside handled by SmartPortal).
  const [searchOpen, setSearchOpen] = useState(false);
  const [filterOpen, setFilterOpen] = useState(false);
  const [groupOpen, setGroupOpen] = useState(false);
  const searchInputRef = useRef(null);
  const filterBtnRef = useRef(null);
  const groupBtnRef = useRef(null);
  useEffect(() => { if (searchOpen) searchInputRef.current?.focus(); }, [searchOpen]);

  // T82 S2: developer filter (shared) AND the per-user filters (per session) form
  // the server WHERE. Empty parts drop out (andWhereStrings), so no user filter ==
  // today's developer-only fetch. A userFilters change re-derives this -> reload.

  const whereStr = useMemo(
    () => andWhereStrings([toWhereString(filters), toWhereString(viewState.userFilters), userFilterWhere]),
    [JSON.stringify(filters || {}), JSON.stringify(viewState.userFilters || {}), userFilterWhere]
  );

  // Optional scopeRowIds restricts the fetch to the host record links (E1 S7a).
  const _scoped = Array.isArray(scopeRowIds);
  const _scopeEmpty = _scoped && scopeRowIds.length === 0;
  const rowIdsParam = _scoped ? scopeRowIds.filter((v) => v != null).join(',') : '';

  // T45 S6: print AS a board. We publish the RESOLVED column list (`board.columns`,
  // computed below) rather than the raw config, because that list already carries the
  // designer's order, hidden stacks, hide-empty and Uncategorized -- re-deriving it
  // server-side from columnOrder/hiddenColumns would be a second implementation of
  // columnLayout.js, free to drift from the screen. Held in a ref because the board
  // is computed further down; the getter runs at PRINT time, when it is long set.
  const printBoardRef = useRef(null);
  usePrintState(actionWidgetId || widgetId, () => {
    const b = printBoardRef.current;
    if (!tableId || !b || !stackFieldId) return null;
    const card = cardDefOf(config);
    return {
      kind: 'view', viewType: 'kanban', tableId,
      filters: whereStr || '',
      scopeRowIds: _scoped ? scopeRowIds : null,
      sort: setupSort || [],
      fieldIds: printFieldIds(card, [stackFieldId, swimlaneFieldId,
                                     colorRules?.backgroundField, colorRules?.leftBorderField]),
      card,
      colorRules: printableColorRules(colorRules),   // T288: cards keep their colour on paper
      kanban: {
        stackFieldId, showCount,
        columns: (b.columns || []).map((c) => ({
          key: c.key === UNCAT_KEY ? '__none__' : c.title,
          label: c.title,
        })),
      },
      title: titleMode !== 'off' ? (title || '') : '',
    };
  });

  // T1449: the columns this widget reads -- the SAME list the print state
  // publishes above. If the paper needs a column so does the screen, and one
  // list means the two cannot drift apart about what this widget reads.
  const wantFieldIds = useMemo(
    () => printFieldIds(cardDefOf(config), [stackFieldId, swimlaneFieldId,
                                           colorRules?.backgroundField, colorRules?.leftBorderField, ...cardActionFieldIds(cardActions),   // T1836
                                           ...(setupSort || []).map((s) => s?.id),   // T2494: the sort field need not be on the card
                                           viewState.groupBy?.stackFieldId, viewState.groupBy?.swimlaneFieldId]),   // nor the fields the reader groups by
    [config, stackFieldId, swimlaneFieldId, colorRules, cardActions, setupSort, viewState.groupBy]);

  // T1449: schema first, then rows narrowed BY that schema -- the shape Tree,
  // Scheduler and Matrix already share (T1474). The two used to go in parallel,
  // which is exactly why the row request could not name its columns, and a
  // request that names none asks for every column of every row: measured at
  // 141 MB / 28.4 s against 2.6 MB / 0.59 s on the same table (rowFieldsParam.js).
  // `rowIds` and `scopeEmpty` are passed through deliberately: without them a
  // linked host with nothing linked would fetch the WHOLE table and render
  // perfectly, showing the wrong rows.
  const reload = useSchemaThenRows({
    tableId, pageId, wid: actionWidgetId || widgetId,
    wantFieldIds, where: whereStr, lastEvent,
    // T2494: no stack field chosen = the first single select (as stackField below): only the schema names it
    wantFromSchema: (sch) => (stackFieldId ? [] : sch.filter((f) => f.uidt === 'SingleSelect').slice(0, 1).map((f) => f.id)),
    rowIds: rowIdsParam, scopeEmpty: _scopeEmpty,
    setSchema: sch => setSchema({ list: sch, map: Object.fromEntries(sch.map(f => [f.id, f])) }),
    setRows, setErr, errText: 'Failed to load',
    onStart: ownMoves.readBegins,
    onRows: (read) => { setMoves((m) => ownMoves.keep(m, read)); setLaneMoves((m) => ownMoves.keep(m, read)); },   // T2596: the rows know them now
  });
  useEffect(() => { reloadRef.current = reload; }, [reload]);

  useEffect(() => { reload(); }, [reload]);

  useEffect(() => {
    if (lastEvent && tableId != null && Number(lastEvent.table) === Number(tableId)) reload();
  }, [lastEvent]);

  // T82 S3: per-user group-by override. The viewer can re-stack (and re-lane) the
  // board for their session -- a non-null override id wins over the designer's
  // configured field; null means "use the designer default". Swimlane also accepts
  // '' as an explicit "no lane" override (flatten to 1-D). The resolved ids feed
  // the stack/swimlane field memos below, so every downstream consumer (bucketing,
  // drag target, optimistic moves) follows the override transparently.
  const gb = viewState.groupBy || {};
  const effStackFieldId = gb.stackFieldId != null ? gb.stackFieldId : stackFieldId;
  const effSwimlaneFieldId = gb.swimlaneFieldId != null ? gb.swimlaneFieldId : swimlaneFieldId;

  // T86: the designer's column layout (columnOrder / hiddenColumns) is keyed to
  // the options of the CONFIGURED stacking field. When a viewer re-stacks the
  // board for their session (T82 S3 group-by override), the layout no longer
  // describes that axis -> fall back to the natural option order of whatever
  // field they picked. The designer's order returns as soon as the override is
  // cleared.
  const layoutApplies = String(effStackFieldId ?? '') === String(stackFieldId ?? '');

  // Stacking-field resolution is honest about a stale config (T68): an explicit
  // stackFieldId that no longer points at a live single-select is reported as
  // BROKEN and is NEVER silently re-pointed to a different field -- silently
  // stacking by the wrong field hides the breakage. Only the deliberate
  // "(auto)" choice (an empty stackFieldId) defaults to the first single-select.
  const { stackField, stackBroken } = useMemo(() => {
    const explicit = effStackFieldId != null && effStackFieldId !== '';
    if (!explicit) {
      return { stackField: schema.list.find((f) => f.uidt === 'SingleSelect') || null, stackBroken: false };
    }
    const cfg = schema.map[String(effStackFieldId)];
    if (cfg && cfg.uidt === 'SingleSelect') return { stackField: cfg, stackBroken: false };
    // Explicit but unresolved (field deleted or its type changed). While the
    // schema is still loading we cannot tell a deleted field from a not-yet-
    // loaded one, so only flag broken once the field list has arrived.
    return { stackField: null, stackBroken: schema.list.length > 0 };
  }, [effStackFieldId, schema]);

  // T86: designer column layout (order + explicit hides), reconciled against the
  // live options. `all` keeps hidden columns (basis for a reorder write), the
  // board renders `visible`. Declared AFTER stackField on purpose (useMemo TDZ).
  const colLayout = useMemo(
    () => stackColumnLayout(stackField?.options, {
      columnOrder: layoutApplies ? columnOrder : null,
      hiddenColumns: layoutApplies ? hiddenColumns : null,
      showUncategorized,
    }),
    [stackField, layoutApplies, columnOrder, hiddenColumns, showUncategorized],
  );

  // T86 S2: on-board column arrange, DESIGNER ONLY. Two conditions, both needed:
  // the designer capability (canEditInterface -- View-As / preview drop it, same
  // gate the table uses) AND a typeConfig writer from the host canvas (a board
  // rendered outside the interface canvas -- e.g. inside a linked-record widget --
  // gets none, so it shows no handles). A per-session group-by override (T82)
  // also disables it: the layout does not describe that axis (layoutApplies).
  const { user } = useAuth();
  const quick = useCardActions({ config: cardActions, schemaMap: schema.map, tableId, pageId, widgetId: actionWidgetId || widgetId, rows: rawRows });   // T1836
  const { previewMode } = usePreview();
  const canArrangeCols = !!stackField && layoutApplies && typeof onTypeConfigChange === 'function' && canEditInterface(user, previewMode);
  const colDragRef = useRef(null);
  const [colDragOver, setColDragOver] = useState(null); // { id, side } | null
  const colDesignFor = useCallback((col) => {
    if (!canArrangeCols) return null;
    const id = col.colId;
    return {
      overSide: (colDragOver && colDragOver.id === id) ? colDragOver.side : null,
      onDragStart: (e) => { colDragRef.current = id; e.dataTransfer.effectAllowed = 'move'; },
      onDragEnd: () => { colDragRef.current = null; setColDragOver(null); },
      onDragOver: (e) => {
        const from = colDragRef.current;
        if (!from || from === id) return;
        e.preventDefault();
        const r = e.currentTarget.getBoundingClientRect();
        const side = (e.clientX - r.left) < r.width / 2 ? 'left' : 'right';
        setColDragOver((p) => (p && p.id === id && p.side === side) ? p : { id, side });
      },
      onDragLeave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) setColDragOver((p) => (p && p.id === id) ? null : p); },
      onDrop: (e) => {
        e.preventDefault();
        const from = colDragRef.current;
        const side = (colDragOver && colDragOver.id === id) ? colDragOver.side : 'right';
        colDragRef.current = null; setColDragOver(null);
        if (!from || from === id) return;
        onTypeConfigChange({ columnOrder: moveColumn(colLayout.all, from, id, side) });
      },
      onHide: () => onTypeConfigChange({ hiddenColumns: toggleHidden(hiddenColumns, id) }),
    };
  }, [canArrangeCols, colDragOver, colLayout, hiddenColumns, onTypeConfigChange]);

  // Swimlane field (T16 S0): the grouping field for horizontal lanes. ANY type
  // is allowed -- a single-select drives lane order + colors, any other type
  // yields one lane per distinct value. Empty/unresolved (incl. a deleted
  // field) -> null -> the classic single-axis board (1-D path byte-identical).
  const swimlaneField = useMemo(() => {
    if (effSwimlaneFieldId == null || effSwimlaneFieldId === '') return null;
    return schema.map[String(effSwimlaneFieldId)] || null;
  }, [effSwimlaneFieldId, schema]);

  // Default to one main line with the primary field when nothing is configured.
  const effectiveLines = useMemo(() => {
    const ls = Array.isArray(lines) ? lines.filter((l) => l && Array.isArray(l.fields) && l.fields.length) : [];
    if (ls.length) return ls;
    const primary = schema.list.find((f) => f.primary);
    return primary ? [{ size: 'main', fields: [{ fieldId: primary.id }] }] : [];
  }, [lines, schema]);

  // Generic field value reader for the per-column sort: returns a comparable
  // scalar for any displayed field (single-select -> option value, links/multi
  // -> joined labels, scalars as-is). field_XXXX ids are strings -- never coerce.
  const fieldVal = useCallback((row, fid) => {
    const f = schema.map[String(fid)];
    if (!f) return null;
    const v = row?.[f.title];
    if (v == null) return null;
    if (Array.isArray(v)) return v.map((x) => (x && typeof x === 'object') ? (x.value ?? x.title ?? x.name ?? String(x.Id ?? x.id ?? '')) : String(x)).filter(Boolean).join(', ');
    if (typeof v === 'object') return v.value ?? v.title ?? v.name ?? null;
    return v;
  }, [schema]);

  // Fields shown on the card -> the sortable choices in the column menu (in
  // display order, de-duped, dead refs dropped). The photo is not sortable.
  const displayedFields = useMemo(() => {
    const ids = [];
    const push = (fid) => { if (fid != null && fid !== '') { const s = String(fid); if (!ids.includes(s)) ids.push(s); } };
    (effectiveLines || []).forEach((l) => (l.fields || []).forEach((f) => push(f.fieldId)));
    push(slot1FieldId);
    (Array.isArray(slot2Fields) ? slot2Fields : []).forEach((f) => push(typeof f === 'object' ? f?.fieldId : f));
    return ids.map((id) => ({ id, label: schema.map[id]?.title })).filter((x) => x.label);
  }, [effectiveLines, slot1FieldId, slot2Fields, schema]);

  // T82 S3: single-select fields only -- the eligible "Stack field" choices for
  // the group-by override (drag needs option columns). Swimlane accepts any field.
  const ssFields = useMemo(() => schema.list.filter((f) => f.uidt === 'SingleSelect'), [schema]);

  // T82 S1: per-user quick search (client-side) THEN view.sort, over the full row
  // set before bucketing. Search is a case-insensitive substring over the values
  // of the fields actually shown on the card (displayedFields); empty == no-op.
  const sortedRows = useMemo(() => {
    if (!rows) return [];
    const q = (viewState.search || '').trim().toLowerCase();
    let base = rows;
    if (q) {
      const fids = displayedFields.map((d) => d.id);
      base = rows.filter((row) => fids.some((fid) => {
        const v = fieldVal(row, fid);
        return v != null && String(v).toLowerCase().includes(q);
      }));
    }
    return sortBySetup(base, setupSort, schema.map);
  }, [rows, setupSort, schema, viewState.search, displayedFields, fieldVal]);

  // Raw select value of a row as option-title string ('' = empty).
  const svalOf = useCallback((row) => {
    if (!stackField) return '';
    const v = row?.[stackField.title];
    if (v == null) return '';
    if (typeof v === 'object') return String(v.value ?? '');
    return String(v);
  }, [stackField]);

  // Current stack value of a row as option-title string ('' = empty); an
  // optimistic move overrides the raw value until the server echo settles.
  const stackValOf = useCallback((row) => {
    const ov = moves[String(rid(row))];
    return ov !== undefined ? (ov ?? '') : svalOf(row);
  }, [moves, svalOf]);

  // Lane key + display for a row's swimlane value. Mirrors the table-grouping
  // key logic (getGroupKeyStr): empty/null -> '__empty__'; arrays joined;
  // objects -> value/title. A single-select resolves to the option, so a value
  // matching no current option falls into the Uncategorized lane (like stacks).
  const laneKeyOf = useCallback((row) => {
    if (!swimlaneField) return { ks: '__all__', title: null, hex: null };
    // S2: an in-flight lane move overrides the stored value (null = Uncategorized)
    // so the card re-buckets into its target lane immediately on drop.
    const lov = laneMoves[String(rid(row))];
    const raw = lov !== undefined ? lov : row?.[swimlaneField.title];
    let ks;
    if (raw == null || raw === '') ks = '__empty__';
    else if (Array.isArray(raw)) { const s = raw.map((x) => (x && typeof x === 'object') ? (x.value ?? x.title ?? String(x.Id ?? x.id ?? '')) : String(x)).filter(Boolean).join(', '); ks = s || '__empty__'; }
    else if (typeof raw === 'object') ks = String(raw.value ?? raw.title ?? raw.Id ?? raw.id ?? '') || '__empty__';
    else ks = String(raw);
    if (swimlaneField.uidt === 'SingleSelect') {
      const opts = Array.isArray(swimlaneField.options) ? swimlaneField.options : [];
      const opt = ks === '__empty__' ? null : opts.find((o) => o.title === ks);
      if (!opt) return { ks: '__empty__', title: 'Uncategorized', hex: null };
      return { ks: opt.title, title: opt.title, hex: brHex(opt.color) };
    }
    if (ks === '__empty__') return { ks: '__empty__', title: 'Uncategorized', hex: null };
    return { ks, title: ks, hex: null };
  }, [swimlaneField, laneMoves]);

  // Board model (T16 S0): the shared column header set plus one entry per
  // lane, each lane bucketing ITS rows into the SAME columns so cells line up
  // vertically. The rules -- and the reasons behind them -- live in
  // ./boardModel.js, where they can be called and therefore tested (T1479).
  const board = useMemo(() => computeBoard({
    stackField, swimlaneField, sortedRows, stackValOf, laneKeyOf, colLayout,
    hideEmptyStacks, showEmptyLanes, orderMap, colSort, fieldVal, schema, allowSort,
  }), [stackField, swimlaneField, sortedRows, stackValOf, laneKeyOf, colLayout, hideEmptyStacks, showEmptyLanes, orderMap, colSort, fieldVal, schema, allowSort]);
  printBoardRef.current = board;   // T45 S6: the print getter reads the columns actually on screen (NOTE: boardRef is the DOM node -- different ref)
  const twoD = !!swimlaneField;

  // Flattened (lane x column) cells -> shared by the drop-indicator hover math
  // (handleDragMove) and the drop handler (handleDragEnd) so both resolve the
  // target cell identically. Rebuilt only when the board changes.
  const cells = useMemo(() => board.lanes.flatMap((l) => l.columns), [board]);
  const cellByOck = useMemo(() => new Map(cells.map((c) => [c.ock, c])), [cells]);

  // Card background / left-border from the reused color-rules system.
  const cardStyle = useCallback((row) => {
    const out = {};
    // T276: rules first, then colorRules.<channel>Field (single-select fallback);
    // fromField hues are the final chip color, rule hues keep the pastel mix.
    const { bg: _bg, border: _bd, bgColor: _bgColor, ink: _ink } = rowPaint(colorRules, row, schema.map, _isDark);
    if (_bg) Object.assign(out, { background: _bgColor }, _ink);
    if (_bd) out.borderLeft = '3px solid ' + _bd.hue;
    Object.assign(out, channelBlinkStyle(_bg, out.background, _bd) ?? {});
    return out;
  }, [colorRules, schema, _isDark]);

  // T1464: same shape as the six widgets gated first, so ONE contract covers
  // them all and test_open_record_layout.cjs recognises it without being
  // taught a second spelling.
  const canOpen = !!recordLayoutId, clickable = !!allowEnlarge && canOpen;   // T1808: the affordance asks what the action asks -- reasoning in ListView (T1633, :754)
  const openRecord = useCallback((row) => {
    const rowId = rid(row);
    if (rowId == null) return;
    if (!canOpen) return;
    // T248: honour the Interactions record-layout pick (previously dropped here)
    // + the open-at-section deep-link.
    emitOpenRecord({ tableId, rowId, pageId, widgetId: actionWidgetId || widgetId, layoutId: recordLayoutId ?? undefined, sectionId: recordSectionId ?? undefined });
  }, [tableId, pageId, actionWidgetId, widgetId, recordLayoutId, recordSectionId, emitOpenRecord]);

  // ---- DnD (S3) ----
  const canDrag = allowDrag !== false && !!stackField && !_scopeEmpty;   // T1837: a finger drags too, after a 500 ms HOLD (touchHold below) -- the designer's toggle + roles decide, not the device (DOCS_mobile)
  const sortEnabled = allowSort !== false && !!stackField;
  const sensors = useDndSensors({ touchHold: true });

  // Which slot the dragged card would land in: ./useDropSlot.js (T2483).
  const { ghostH, handleDragStart, handleDragMove } = useDropSlot({ boardRef, cells, cellByOck, dropHint, dropHintRef, setHint, activeRow, setActiveRow });

  // What a dropped card means, and what that means for the server: split in
  // ./useKanbanDrop.js so the arithmetic (which slot, does the source sit above
  // the target, is the lane writable) can be asked without a browser (T1479).
  const handleDragEnd = useKanbanDrop({
    stackField, swimlaneField, twoD, board, cells, cellByOck, orderMap, colSort,
    svalOf, saveOrder, saveColSort, setHint, setActiveRow, setMoves, setLaneMoves,
    pendingRef, dropHintRef, t, tableId, pageId, actionWidgetId, widgetId,
  });

  // ---- Collapse (S3): persisted per user, per widget+view ----
  const storKey = 'edablo_kanban_collapsed_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const [collapsed, setCollapsed] = useState(() => new Set(readJSON(storKey, [])));
  useEffect(() => { setCollapsed(new Set(readJSON(storKey, []))); }, [storKey]);
  const toggleCollapse = useCallback((key) => {
    setCollapsed((prev) => {
      const n = new Set(prev);
      if (n.has(key)) n.delete(key); else n.add(key);
      writeJSON(storKey, [...n]);
      return n;
    });
  }, [storKey]);

  // ---- Lane collapse (T16 S0): persisted per user, per widget+view ----
  const laneStorKey = 'edablo_kanban_lane_collapsed_' + (actionWidgetId || widgetId || 'w') + '_' + (viewNav?.currentView?.viewId ?? 'v');
  const [laneCollapsed, setLaneCollapsed] = useState(() => new Set(readJSON(laneStorKey, [])));
  useEffect(() => { setLaneCollapsed(new Set(readJSON(laneStorKey, []))); }, [laneStorKey]);
  const toggleLane = useCallback((key) => {
    setLaneCollapsed((prev) => {
      const n = new Set(prev);
      if (n.has(key)) n.delete(key); else n.add(key);
      writeJSON(laneStorKey, [...n]);
      return n;
    });
  }, [laneStorKey]);

  // Right-click column header -> per-session sort menu (A->Z / Z->A / reset).
  // Escape + click-outside (backdrop) close it -- the project popover rule.
  const [menu, setMenu] = useState(null); // { colKey, x, y } | null
  const openColMenu = useCallback((e, colKey) => {
    e.preventDefault(); e.stopPropagation();
    const r = e.currentTarget.getBoundingClientRect();
    const x = Math.max(8, Math.min(r.right - 224, window.innerWidth - 232));
    const y = Math.max(8, Math.min(r.bottom + 4, window.innerHeight - 300));
    setMenu({ colKey, x, y });
  }, []);
  // T1345: the rule quoted in this file ("Escape AND click-away") was broken by a
  // private window listener here -- it closed the column menu together with anything
  // stacked under it.
  useEscapeKey(() => setMenu(null), !!menu);
  const setColumnSort = useCallback((colKey, val) => {
    const ns = { ...colSort };
    if (val) ns[colKey] = val; else delete ns[colKey];
    saveColSort(ns);
    setMenu(null);
  }, [colSort, saveColSort]);
  const resetColumn = useCallback((colKey) => {
    // Back to the designer's configured order: clear the session sort AND the
    // persistent manual drag order for this column (all lanes in 2-D).
    const ns = { ...colSort }; delete ns[colKey]; saveColSort(ns);
    const no = { ...orderMap };
    for (const kk of Object.keys(no)) { if (kk === colKey || kk.endsWith('##' + colKey)) delete no[kk]; }
    saveOrder(no);
    setMenu(null);
  }, [colSort, saveColSort, orderMap, saveOrder]);

  const hasToolbar = (viewNav && viewNav.canSwitch) || (title && titleMode !== 'off') || !!toolbarSlot || hasWidgetActionButtons(buttons);

  // T82: the per-user view toolbar (search / filters / group-by + Reset) shows
  // when the designer enabled at least one of its controls AND there's a board to
  // act on (a live stack field). Its row height is reserved in the auto-fit calc
  // below so the board does not clip.
  const anyUserControl = allowUserSearch !== false || userFilterButton !== false || allowUserGrouping !== false;
  // T88 S1: configured curated filters also open the per-user toolbar row, even
  // when every ad-hoc control (search/filter/group) is toggled off by the designer.
  const hasCuratedFilters =
    (userTabsEnabled !== false && visibleUserTabs.length > 0) ||
    (userDropdownsEnabled !== false && visibleUserDropdowns.length > 0);
  const userToolbarOn = (anyUserControl || hasCuratedFilters) && !!stackField;

  // Auto-fit: measure the tallest column's natural content height (scrollHeight
  // is content-intrinsic and stable -- columns are fixed-width STACK_W, so no
  // reflow loop) and report capped rows. heightOverrides no-ops on an unchanged
  // value and these deps don't change on the resulting resize, so no loop. XL
  // caps at the viewport (parity with Table's fill cap); beyond the cap the
  // column's own overflow-y-auto scrolls.
  useEffect(() => {
    const cb = onHCRef.current;
    if (!cb || !boardRef.current || rows == null) return;
    const raf = requestAnimationFrame(() => {
      const root = boardRef.current;
      if (!root) return;
      // T80: heightCap (total px set by dragging the widget's bottom edge) supersedes
      // S/M/L/XL when present; autoHeight == fill (legacy XL). Subtract toolbar to get
      // the content-area cap. Legacy widgetSize kept as fallback (zero migration).
      const _auto = config.autoHeight ?? (widgetSize === 'XL');
      // T80 S5 v2: full-bleed fills the viewport (board scrolls inside). Non-full-
      // bleed Auto grows to the tallest column IN FULL so the whole page scrolls.
      // Fixed caps at the dragged heightCap (columns scroll within it).
      const capPx = fullBleed
        ? Math.max(300, (typeof window !== 'undefined' ? window.innerHeight - root.getBoundingClientRect().top - 16 : 900))
        : (_auto
            ? Infinity
            : (config.heightCap != null
                ? Math.max(80, config.heightCap - ((hasToolbar ? 36 : 0) + (userToolbarOn ? 36 : 0)))
                : ({ S: 160, M: 480, L: 960 }[widgetSize] ?? 480)));
      let contentPx;
      if (twoD) {
        contentPx = root.scrollHeight;
      } else {
        let maxBody = 0;
        root.querySelectorAll('[data-knb-body]').forEach((b) => {
          if (b.scrollHeight > maxBody) maxBody = b.scrollHeight;
        });
        contentPx = maxBody + 34 + 16; // + column header + board py-2
      }
      const toolbarPx = (hasToolbar ? 36 : 0) + (userToolbarOn ? 36 : 0);
      const clamped = Math.min(contentPx, capPx);
      cb(Math.max(4, Math.ceil((clamped + toolbarPx + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))));
    });
    return () => cancelAnimationFrame(raf);
  }, [board, twoD, hasToolbar, userToolbarOn, widgetSize, config.heightCap, config.autoHeight, rows]); // eslint-disable-line

  if (!tableId) {
    return <div className="h-full flex items-center justify-center bg-surface-2 rounded-xl text-xs text-fg-faint">Select a data source.</div>;
  }

  const cardDef = { photoFieldId, photoSide: 'top', lines: effectiveLines, slot1FieldId, slot2Fields };

  // One column cell -> a droppable StackColumn wrapping its sortable cards.
  // Shared by the 1-D row and every 2-D lane so the render path stays single.
  // A placeholder card is injected at the tracked drop slot (dropHint).
  const renderColumn = (col) => {
    const hintIdx = (dropHint && dropHint.ock === col.ock) ? dropHint.index : -1;
    const ghost = () => <DropGhost key="drop-ghost" ock={col.ock} height={ghostH} />;
    return (
      <StackColumn key={col.ock} s={col} dropId={col.ock} collapsed={allowCollapse && collapsed.has(col.key)} onToggle={allowCollapse ? () => toggleCollapse(col.key) : null} onSortClick={sortEnabled ? (e) => openColMenu(e, col.key) : null} sortActive={!!(sortEnabled && colSort[col.key] && colSort[col.key].field)} canDrag={canDrag} showCount={showCount} twoD={twoD}
        design={colDesignFor(col)} hasGhost={hintIdx >= 0}>
          {hintIdx === 0 && ghost()}
          {col.rows.map((row, ri) => {
            const st = cardStyle(quick.rowOf(row));
            const rowId = rid(row);
            return (
              <Fragment key={rowId ?? ri}>
                <KanbanCard dragId={'row:' + (rowId ?? (col.ock + 'i' + ri))} fromOck={col.ock} fromColKey={col.key} fromLaneKey={col.laneKey} row={row}
                  canDrag={canDrag && rowId != null} ghostShown={!!dropHint} ghostH={ghostH}><Face frozen={!!activeRow} row={row}><CardQuickActions actions={quick} row={row} swipe={false}>
                  <MiniatureCard
                    as={clickable ? 'button' : 'div'}
                    def={cardDef}
                    row={quick.rowOf(row)} schemaMap={schema.map}
                    onClick={clickable ? () => openRecord(row) : undefined}
                    onUnlink={(onUnlinkRow && rowId != null) ? () => onUnlinkRow(rowId) : undefined}
                    className={(clickable ? 'hover:border-accent/60 hover:shadow-sm cursor-pointer ' : 'cursor-default ') + 'transition-all w-full'}
                    style={st} />
                </CardQuickActions></Face></KanbanCard>
                {hintIdx === ri + 1 && ghost()}
              </Fragment>
            );
          })}
      </StackColumn>
    );
  };

  return (
    <div className="h-full flex flex-col overflow-hidden">
      {hasToolbar && (
        <div data-toolbar className="flex flex-wrap md:flex-nowrap items-center gap-1.5 px-2 py-1.5 border-b border-line shrink-0">
          {title && titleMode !== 'off' && <span className={'font-semibold text-fg-2 truncate flex items-center gap-1 ' + toolbarTitleCls(headingSize, align, 'text-xs')}><Columns3 size={12} className="shrink-0 text-fg-muted" />{title}</span>}
          <div className="ml-auto flex items-center gap-1.5">
            {err && <span className="text-2xs text-red-500">{err}</span>}
            {toolbarSlot}
            {/* T787: buttons LEFT of the view picker (the picker owns the far
                right edge on every toolbar -- T779). */}
            <WidgetActionButtons buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId} />
            {viewNav && viewNav.canSwitch && (
              <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
            )}
          </div>
        </div>
      )}
      {/* T88 S1: curated user filters (designer tabs + dropdowns) through the shared
          bar in TABLE-FAITHFUL layout -- dropdown on its own row when tabs are also
          active, tabs + icon controls on the main row -- so the filter header is
          identical to the table on every view. The per-user view controls (T82) ride
          the main row via rightSlot, staying visible even with no filters configured. */}
      {userToolbarOn && (
        <UserFilterBar
          userTabs={visibleUserTabs}
          allTab={allTab}
          userDropdowns={visibleUserDropdowns}
          userTabsEnabled={userTabsEnabled}
          userDropdownsEnabled={userDropdownsEnabled}
          onReorderUserTabs={onReorderTabs}
          onReorderUserDropdowns={onReorderDropdowns}
          activeTabId={activeTabId}
          setActiveTabId={setActiveTabId}
          dropdownValues={dropdownValues}
          setDropdownValues={setDropdownValues}
          defaultDropValues={defaultDropValues}
          fieldOptions={userFilterFieldOptions}
          tableId={tableId}
          optionsCtx={{ pageId, widgetId: wId }}   // T868
          layout="stacked"
          rightSlot={(
            <>
            {/* GROUP-BY (S3) -- Layers opens a stack/swimlane field override popover.
                Kept kanban-specific (NOT shared with the table): in the table "group"
                = multi-field grouping; on a board "group" = which field defines the
                columns (stack) and lanes (swimlane). Search + Filter ARE shared. */}
            {/* GROUP-BY (S3) -- the stack/swimlane override; markup in ./GroupByPopover.jsx
                (T1479). Kanban-specific on purpose: on a board "group" means which
                field makes the COLUMNS and which the LANES, unlike the table. */}
            {allowUserGrouping !== false && (
              <GroupByPopover
                open={groupOpen} setOpen={setGroupOpen} btnRef={groupBtnRef} gb={gb}
                stackField={stackField} swimlaneField={swimlaneField}
                ssFields={ssFields} fields={schema.list} patchView={patchView}
              />
            )}
            {/* FILTER (S2) -- shared FilterButton (same control as the table) */}
            {userFilterButton !== false && (
              <FilterButton
                open={filterOpen} setOpen={setFilterOpen} btnRef={filterBtnRef}
                tableId={tableId} value={viewState.userFilters}
                onChange={(f) => patchView({ userFilters: f })}
              />
            )}
            {/* SEARCH (S1) -- shared SearchControl (same control as the table) */}
            {allowUserSearch !== false && (
              <SearchControl
                open={searchOpen} setOpen={setSearchOpen} inputRef={searchInputRef}
                value={viewState.search || ''} onChange={(v) => patchView({ search: v })}
              />
            )}
              <button
                type="button"
                onClick={resetView}
                disabled={!viewDirty}
                title={t('kanban.resetViewHint')}
                className={'flex items-center gap-1 text-2xs px-1.5 py-1 rounded-lg ' + (viewDirty ? 'text-fg-muted hover:text-fg-2 hover:bg-surface' : 'text-fg-faint opacity-50 cursor-default')}
              >
                <RotateCcw size={12} className="shrink-0" /> {t('kanban.resetView')}
              </button>
            </>
          )}
        />
      )}
      <div ref={boardRef} className={'flex-1 min-h-0 px-2 py-2 ' + (twoD ? 'overflow-auto' : 'overflow-x-auto overflow-y-hidden')}>
        {rows == null ? (
          <ViewState>{t('viewState.loading')}</ViewState>
        ) : stackBroken ? (
          <div className="h-full flex items-center justify-center text-xs text-amber-600 px-4 text-center">{t('kanban.stackFieldGone')}</div>
        ) : !stackField ? (
          <ViewState className="px-4 text-center">{t('kanban.needsSelectField')}</ViewState>
        ) : board.columns.length === 0 ? (
          <ViewState>{t('kanban.noStacks')}</ViewState>
        ) : (
          <DndContext sensors={sensors} collisionDetection={pointerWithin} onDragStart={handleDragStart} onDragMove={handleDragMove} onDragOver={handleDragMove} onDragEnd={handleDragEnd} onDragCancel={() => { setActiveRow(null); setHint(null); }}>
            {twoD ? (
              board.lanes.length === 0 ? (
                <ViewState>{t('viewState.noRecords')}</ViewState>
              ) : (
                <div className="flex flex-col gap-3 min-w-max pb-1">
                  {board.lanes.map((lane) => {
                    const lc = laneCollapsed.has(lane.key);
                    return (
                      <div key={lane.key} className="flex flex-col">
                        <div className="flex items-center gap-1.5 mb-1.5 sticky left-0 z-10 self-start bg-canvas rounded-lg pr-1">
                          <button onClick={() => toggleLane(lane.key)} title={lc ? t('kanban.expand', { name: lane.title }) : t('kanban.collapse')} className="shrink-0 p-0.5 rounded-lg text-fg-faint hover:text-fg-2 hover:bg-surface">
                            {lc ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                          </button>
                          {lane.hex ? (
                            <span className="text-2xs font-semibold px-2 py-0.5 rounded-full truncate max-w-[220px]" style={{ background: lane.hex, color: textOnBg(lane.hex) }}>{lane.title}</span>
                          ) : (
                            <span className="text-2xs font-semibold px-2 py-0.5 rounded-full truncate max-w-[220px] bg-surface border border-line text-fg-muted">{lane.title}</span>
                          )}
                          {showCount && <span className="text-2xs text-fg-muted shrink-0">{lane.count}</span>}
                        </div>
                        {!lc && (
                          <div className="flex items-stretch gap-2 min-w-max">
                            {lane.columns.map((col) => renderColumn(col))}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )
            ) : (
              <div className="flex items-stretch gap-2 h-full min-w-max">
                {board.lanes[0].columns.map((col) => renderColumn(col))}
              </div>
            )}
            {portal(
              <DragOverlay dropAnimation={null}>
                {activeRow ? (
                  <div style={{ width: STACK_W - 12 }}>
                    <MiniatureCard def={cardDef} row={activeRow} schemaMap={schema.map} className="shadow-menu opacity-80" />
                  </div>
                ) : null}
              </DragOverlay>,
              document.body
            )}
          </DndContext>
        )}
      </div>
      {menu && portal(
        <>
          <div className="fixed inset-0 z-40" onClick={() => setMenu(null)} onContextMenu={(e) => { e.preventDefault(); setMenu(null); }} />
          <div className="fixed z-50 w-56 max-h-[60vh] overflow-y-auto py-1 rounded-lg border border-line bg-canvas shadow-menu text-xs" style={{ left: menu.x, top: menu.y }}>
            <div className="px-3 py-1 text-2xs font-medium text-fg-faint">Sort this column by</div>
            {displayedFields.length === 0 && (
              <div className="px-3 py-1.5 text-fg-faint">No displayed fields</div>
            )}
            {displayedFields.map((f) => {
              const cs = colSort[menu.colKey];
              const asc = cs && cs.field === f.id && cs.dir === 'asc';
              const desc = cs && cs.field === f.id && cs.dir === 'desc';
              return (
                <div key={f.id} className="flex items-center gap-1 pl-3 pr-1.5 py-1">
                  <span className="flex-1 truncate text-fg-2" title={f.label}>{f.label}</span>
                  <button title="Ascending" onClick={() => setColumnSort(menu.colKey, { field: f.id, dir: 'asc' })}
                    className="p-1 rounded-lg hover:bg-surface" style={asc ? { color: ACCENT } : undefined}>
                    <ArrowUp size={14} className="shrink-0" />
                  </button>
                  <button title="Descending" onClick={() => setColumnSort(menu.colKey, { field: f.id, dir: 'desc' })}
                    className="p-1 rounded-lg hover:bg-surface" style={desc ? { color: ACCENT } : undefined}>
                    <ArrowDown size={14} className="shrink-0" />
                  </button>
                </div>
              );
            })}
            <div className="my-1 border-t border-line" />
            <button onClick={() => resetColumn(menu.colKey)}
              className="w-full flex items-center gap-2 px-3 py-1.5 hover:bg-surface text-fg-muted">
              <RotateCcw size={14} className="shrink-0" /> Reset to default
            </button>
          </div>
        </>,
        document.body
      )}
    </div>
  );
}
