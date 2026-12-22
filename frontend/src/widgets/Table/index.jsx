// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Table/index.jsx
// Table widget — wraps TableGrid (TanStack inline-edit table).
// TableGrid fetches its own data when given a tableId.
// With a table_configs/{tableId}.json: uses its column config.
// Without one: dynamically derives columns from the field schema (uidt).
// config: { tableId, rowHeight, title }

import { TableProperties, ClipboardList } from 'lucide-react';
import { useCallback, useContext, useMemo, useEffect, useRef, useState } from 'react';
import TableGrid from '../../components/TableGrid';
import { usePageSSE } from '../../hooks/usePageSSE';
import { useVisibleUserTabs, useVisibleUserDropdowns } from '../../hooks/useVisibleUserFilters';   // T1012/T1014
import useUserFilterReorder from '../../hooks/useUserFilterReorder';   // T1015
import { PageIdContext } from '../../context/PageIdContext';
import { toWhereString, andWhereStrings } from '../../components/FilterControl/utils';
import WidgetHeader from '../../components/WidgetHeader';
import { resolveAddActions } from '../../utils/addActions';   // T302
import WidgetActionButtons, { widgetActionButtons } from '../../components/WidgetActionButtons';
import { HEADING_SIZE } from '../../utils/textSizes';
import { ROW_HEIGHT, MARGIN } from '../../constants';
import { boxBordersPx } from '../boxBorders';
import { pdfFromWidget } from '../../utils/pdfConfig';        // T839
import { canSeeByPerms } from '../../utils/roles';            // T824 predicate, reused
import { useTranslation } from 'react-i18next';
import { useAuth } from '../../context/AuthContext';
import { ROW_HEIGHT_DEFAULT } from '../../components/table/tableHelpers';   // T1389: unset means XS, in one place
import { EMPTY_OBJECT } from '../../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

const ALIGN_CLS = { left: 'text-left', center: 'text-center', right: 'text-right' };

export default function TableWidget({ config = EMPTY_OBJECT, viewNav, actionWidgetId = null, widgetId = null, viewScopeId = null, onHeightChange, onColVisibilityChange, onColumnPropChange, onColReorder, onFieldFormatChange, onColWidthsChange, onTypeConfigChange = null, scopeRowIds = null, onVisibleRowsChange = null, extraFilters = '', fullBleed = false, chromeless = false, onUnlinkRow = null, onRowsCreated = null, toolbarSlot = null, loadAll = false, manualListValue = null, onManualListSave = null, parentCtx = null }) {
  const {
    tableId, rowHeight = ROW_HEIGHT_DEFAULT, title, filters, columns, colOrder, fieldFormats = {},
    headingSize = 'lg', align = 'left', description, descriptionMode = 'visible', titleMode = 'visible',
    titleIcon, descriptionIcon,
    widgetSize = 'M', grouping, groupChips = null, userFilterButton = false, quickFilterFields = [], allowUserGrouping = false,
    setupSort, allowUserSort = false, allowUserSearch = false, allowUserRowHeight = false,
    colorRules = {},
    userTabs = [], userDropdowns = [], allTab = null, defaultTabId = null,
    filterPersistence = 'remember',   // T270
    showTabCounts = false, hideEmptyTabs = false,   // T2252: row counts on the filter tabs (opt-in)
    userTabsEnabled = true, userDropdownsEnabled = true,
    // T1536/T1755: the designer's per-widget switch for the viewer's OWN saved
    // filter sets, with the same role allowlist every other InteractionsTab row
    // carries. Default off (the maintainer 2026-09-08) -- so a table that nobody
    // configured behaves exactly as it did.
    allowSavedFilters = false, allowSavedFiltersPerms = null,
    allowAdd = false, allowAddRow, allowCreateRecord, addViaForm, addFormId, allowCopy = false, allowDelete = false, allowBulkEdit = false, allowPublicLink = false, publicLinkFormId = null, allowExcelImport = false, allowExport = true, allowEnlarge = false, allowFillHandle = false, gridLinesH = true, gridLinesV = true, showFooter = false, recordLayoutId, recordSectionId,
    buttons = [],
    showFieldTypeIcons = false,
    freezePrimaryCol = false,
    suppressToolbarRow = false,
    rawColMenu = false,
    addFieldColumn = false,
    showLeadCol = true,
    colWidths = {},
    allowUserResizeColumns = false,
    allowColReorder = false,
    noTableAccess = false,   // T2517: set by the server for a role the table is closed to
  } = config;
  const brFilters = toWhereString(filters);
  // T302: adding is two independent actions -- Add row (blank) and Create record
  // (form). Legacy single `allowAdd` + mode is mapped, not migrated.
  const addActions = resolveAddActions({ allowAdd, allowAddRow, allowCreateRecord, addFormId, addViaForm });
  // T839: this widget's own export settings. The role gate is a PRESENTATION gate
  // here -- /api/pdf/widget mirrors it against the real role, so hiding the button
  // is a courtesy, not the security. Resolved through the same reader family as
  // every other scope (pdfConfig), so the vocabulary stays single.
  const { t } = useTranslation('table');
  const { user: pdfUser } = useAuth();
  const widgetPdfCfg = useMemo(() => {
    const cfg = pdfFromWidget(config);
    if (!cfg.enabled) return cfg;
    const restricted = cfg.ownerOnly === true || (Array.isArray(cfg.visibleTo) && cfg.visibleTo.length > 0);
    if (restricted && !canSeeByPerms(cfg, pdfUser)) return { ...cfg, enabled: false };
    return cfg;
  }, [config, pdfUser]);
  // [B1] Section-filter cascade: AND the developer filter with the section's
  // WHERE (passed from InterfaceCanvas when this table sits in a filtered section).
  const combinedFilters = andWhereStrings([brFilters, extraFilters]);
  // T863: the STRUCTURED developer tree rides alongside the serialized WHERE --
  // the create-form filter prefill reads conditions, not strings. The section
  // cascade (extraFilters, already a WHERE string here) stays out of the
  // prefill in v1.
  // End-user view: hidden tabs/dropdowns are dropped before anything downstream
  // sees them (admin editor in UserFiltersTab still shows all, incl. hidden).
  // T1012: tabs go through the shared hook -- hidden AND the role allowlist, one
  // definition for every renderer instead of this line copied six times.
  const visibleUserTabs      = useVisibleUserTabs(userTabs);
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  // T1015: the strips are draggable in Designer. The FULL config lists go in --
  // the bars below get the visible ones, and resolving a move against those
  // would drop whatever this session cannot see.
  const { onReorderTabs, onReorderDropdowns, onAddTab, canEditFilters } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });   // T1755: onAddTab = "Add to page"
  // S=1 XL row, M=3 XL rows, L=6 XL rows, XL=unlimited
  const SIZE_MAX_PX = { S: 160, M: 480, L: 960, XL: Infinity };
  const maxScrollPx = SIZE_MAX_PX[widgetSize] ?? 480;
  // T80: continuous height cap. `heightCap` (px, TOTAL widget height set by dragging
  // the widget's bottom edge) supersedes S/M/L/XL when present; `autoHeight` = no cap
  // (fill viewport, == legacy XL). Legacy widgetSize kept as fallback (zero migration).
  const autoHeightCfg = config.autoHeight ?? (widgetSize === 'XL');
  const heightCapPx   = config.heightCap;
  // T108 S6: windowed two-phase row loading for the flat table view -- only where
  // the grid scrolls INSIDE the widget (full-bleed fills the viewport; Fixed caps at
  // heightCap / legacy S-M-L). Auto (non-full-bleed) is excluded: it grows to full
  // content with PAGE scroll (T80 S5 trade-off), so background-filling thousands of
  // rows would balloon the page. Grouped/scoped are gated off inside useTableData.
  const allowWindowed = fullBleed || !autoHeightCfg;
  const onHCRef      = useRef(onHeightChange);
  const rootRef      = useRef(null);   // T44 S5: measured for full-bleed fill height
  const [userRhOverride, setUserRhOverride] = useState(null);
  const [titleHeight,    setTitleHeight]    = useState(0);
  const [toolbarHeight,  setToolbarHeight]  = useState(0);
  const [naturalHeight,  setNaturalHeight]  = useState(0);
  const [bordersPx,      setBordersPx]      = useState(0);   // T2326: card/frame borders, read together with the natural height
  const [vpTick,         setVpTick]         = useState(0);   // T44 S5: bump on window resize so fill height recomputes
  const titleRef = useRef(null);
  const handleNaturalHeight = useCallback((h) => {
    setNaturalHeight(h);
    setBordersPx(boxBordersPx(rootRef.current?.querySelector('table')?.parentElement));
  }, []);
  // T930: filled in by the TableGrid below with its filter-seed resolver, read
  // by the header's action-button strip above it. A ref rather than state on
  // purpose -- the value is only ever read inside a click handler, so it must
  // not trigger a re-render of the whole grid every time a filter changes.
  const createPrefillRef = useRef(null);
  useEffect(() => { setUserRhOverride(null); }, [rowHeight]);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);
  // T44 S5: full-bleed fill height depends on viewport height + root position;
  // recompute when the window resizes (legacy XL had no resize handler either).
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onResize = () => setVpTick(t => t + 1);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);
  useEffect(() => {
    if (!titleRef.current) return;
    setTitleHeight(titleRef.current.offsetHeight);
    const ro = new ResizeObserver(() => setTitleHeight(titleRef.current?.offsetHeight ?? 0));
    ro.observe(titleRef.current);
    return () => ro.disconnect();
  }, [title, titleMode, description, descriptionMode]);
  // Recompute widget height whenever any dimension changes
  useEffect(() => {
    const cb = onHCRef.current; if (!cb) return;
    // Fill cap = vertical space from the widget's top edge down to the viewport
    // bottom. T44 S5: when the section says this widget is full-bleed, measure
    // the REAL available height from the root element (auto-accounts for the
    // page view-tabs, section header and padding above) instead of the legacy
    // magic overhead constant. Legacy XL (v2 full-page) keeps the heuristic.
    const measuredTop = (fullBleed && rootRef.current && typeof window !== 'undefined')
      ? rootRef.current.getBoundingClientRect().top
      : null;
    const fillCap = measuredTop != null
      ? Math.max(300, window.innerHeight - measuredTop - 16)
      : (typeof window !== 'undefined' ? Math.max(450, window.innerHeight - 195 - toolbarHeight - titleHeight) : 450);
    // Full-bleed always fills the viewport; composer respects the height cap.
    // T80: autoHeight (or legacy XL) -> fill; heightCap (total px) -> minus chrome
    // gives the scroll-area cap; else legacy S/M/L scroll cap (unchanged).
    // T80 S5 v2: full-bleed fills the viewport (table body scrolls inside). Non-
    // full-bleed Auto grows to the full content -> the PAGE scrolls (the table's
    // own row virtualization only windows while there is an inner scroll, so a very
    // large table in Auto renders every row -> use Fixed or full-bleed for those).
    const maxH = fullBleed
      // Full-bleed body cap = viewport space MINUS chrome (title+toolbar), so
      // `total` below == fillCap and the widget fits the viewport EXACTLY. Without
      // the subtraction `total` = fillCap+chrome -> the widget overshoots the
      // viewport by ~chrome -> the page/section gets a 2nd (outer) scroll -> the
      // table's sticky <thead> escapes upward once that outer scroll engages at the
      // bottom. Mirrors the heightCap branch, which already subtracts chrome.
      ? Math.max(80, fillCap - toolbarHeight - titleHeight)
      : (autoHeightCfg
          ? Infinity
          : (heightCapPx != null
              ? Math.max(80, heightCapPx - toolbarHeight - titleHeight)
              : (maxScrollPx === Infinity ? fillCap : maxScrollPx)));
    const tableH = naturalHeight > 0 ? Math.min(naturalHeight, maxH) : Math.min(400, maxH);
    // T2326: Auto only -- Fixed and full-bleed totals are outer sizes already, and they scroll inside anyway.
    const borders = autoHeightCfg && !fullBleed ? bordersPx : 0;
    const total = tableH + toolbarHeight + titleHeight + borders;  // naturalHeight already carries the table (header+rows+add-row) + the real h-scrollbar reserve (TableGrid), so no flat chrome fudge here -- an Auto table now hugs its content instead of sitting ~47px too tall
    // 2nd arg = raw content px. The record-detail composer bridges this widget's
    // height via LinkedViewWidget.handleViewHeight, which (like List/Gallery through
    // useHeightCap) consumes px when given -> it ceils to grid rows ONCE. Without the
    // px arg it only got the already-ceil'd row count, converted it back to px and
    // ceil'd AGAIN, so an Auto table in a section sat ~1 extra 28px row below its last
    // row.
    // 3rd arg = SETTLED (T1588). The table does NOT go through useHeightCap -- it has
    // this effect instead -- so without saying so here the canvas floor stayed inert on
    // exactly the widget the ticket is about. Measured: an A/B over the floor commit
    // produced zero writes to `edablo_h_*` on the page that reproduces the shift.
    // `naturalHeight > 0` is the same question useHeightCap asks as `ready && contentKey > 0`:
    // above it the `tableH` line reports a 400px PLACEHOLDER while content does not exist
    // yet, and that placeholder report is precisely what must not release the floor.
    cb(Math.max(4, Math.ceil((total + MARGIN[1]) / (ROW_HEIGHT + MARGIN[1]))), total, naturalHeight > 0);
  }, [naturalHeight, bordersPx, titleHeight, toolbarHeight, maxScrollPx, heightCapPx, autoHeightCfg, userRhOverride, fullBleed, vpTick]);
  const widgetColConfig = useMemo(
    () => (columns || colOrder) ? { columns, colOrder, fieldFormats, colWidths } : null,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [JSON.stringify({ columns, colOrder, fieldFormats, colWidths })]
  );
  const sizeCls  = HEADING_SIZE[headingSize] ?? 'text-lg';
  const alignCls = ALIGN_CLS[align] ?? 'text-left';
  const hasHeader = (title && titleMode !== 'off') || (description && descriptionMode !== 'off');

  const pageId = useContext(PageIdContext);
  usePageSSE(pageId, tableId ? [tableId] : []);
  // T787: the strip, the visibility split and the useActions wiring moved into
  // components/WidgetActionButtons -- this file keeps only the question it needs
  // an answer to: is there a header row to draw at all?
  const actionButtons = widgetActionButtons(buttons);

  // Is ANY column visible? `columns` is a SPARSE override map -- a field with no
  // entry is visible by default (useTableColumns.colHidden keys only on an explicit
  // visible===false, ColumnsSection.isVis reads `!== false`). Counting the map's OWN
  // entries therefore reported 0 as soon as every *configured* column was hidden,
  // even while unconfigured ones kept rendering -> the widget swapped itself for the
  // "No columns selected" empty state while its picker still listed visible columns
  // (record-layout Linked view: LinkedViewWidget.handleColumnPropChange DELETES an
  // entry when it becomes empty, so showing a column removes it from the map).
  // Mirror useTableData's effective order instead (colOrder > keys(columns)): an id
  // without an entry counts as visible, so the empty state only fires when every
  // column the grid would render is explicitly hidden.
  const effColIds = (Array.isArray(colOrder) && colOrder.length > 0)
    ? colOrder
    : Object.keys(columns ?? {});
  const hasVisibleCol = effColIds.some(id => columns?.[id]?.visible !== false);

  if (!tableId) return (
    <div className="h-full flex flex-col">
      {hasHeader && (
        <div ref={titleRef} className={`px-3 py-2 border-b border-line ${alignCls}`}>
          <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon??null} descriptionIcon={descriptionIcon??null}
            description={description} descriptionMode={descriptionMode} align={align}
            titleClassName={`font-semibold text-fg leading-tight whitespace-pre-wrap ${sizeCls}`}
            descClassName="text-xs text-fg-faint mt-0.5" />
        </div>
      )}
      <div className="flex-1 flex flex-col items-center justify-center gap-1 text-fg-faint">
        <TableProperties size={32} strokeWidth={1.5} />
        <p className="text-sm">No table — open settings</p>
      </div>
    </div>
  );

  // No columns configured yet — don't mount TableGrid (avoids fetch + loop)
  if (!columns || !hasVisibleCol) return (
    <div className="h-full flex flex-col">
      {hasHeader && (
        <div ref={titleRef} className={`px-3 py-2 border-b border-line ${alignCls}`}>
          <WidgetHeader title={title} titleMode={titleMode} titleIcon={titleIcon??null} descriptionIcon={descriptionIcon??null}
            description={description} descriptionMode={descriptionMode} align={align}
            titleClassName={`font-semibold text-fg leading-tight whitespace-pre-wrap ${sizeCls}`}
            descClassName="text-xs text-fg-faint mt-0.5" />
        </div>
      )}
      <div className="flex-1 flex flex-col items-center justify-center gap-2 text-fg-faint">
        <ClipboardList size={32} strokeWidth={1.5} />
        <p className="text-sm font-medium">{noTableAccess ? t('controls.noTableAccess') : 'No columns selected'}</p>
        {!noTableAccess && <p className="text-xs text-fg-faint">Enable columns in settings</p>}
      </div>
    </div>
  );

  return (
    <div ref={rootRef} className="h-full flex flex-col">
      {(hasHeader || actionButtons.length > 0) && (
        <div ref={titleRef} className="px-3 py-2 border-b border-line flex items-start gap-2">
          <div className={`flex-1 min-w-0 ${alignCls}`}>
            {hasHeader && (
              <WidgetHeader
                title={title} titleMode={titleMode} titleIcon={titleIcon??null} descriptionIcon={descriptionIcon??null}
                description={description} descriptionMode={descriptionMode}
                align={align}
                titleClassName={`font-semibold text-fg leading-tight whitespace-pre-wrap ${sizeCls}`}
                descClassName="text-xs text-fg-faint mt-0.5"
              />
            )}
          </div>
          {actionButtons.length > 0 && (
            <WidgetActionButtons
              buttons={buttons} tableId={tableId} widgetId={actionWidgetId || widgetId}
              prefillRef={createPrefillRef}
              className="shrink-0 pt-0.5"
            />
          )}
        </div>
      )}
      <div className="flex-1 overflow-hidden">
        <TableGrid chromeless={chromeless} viewNav={viewNav} viewScopeId={viewScopeId} tableId={tableId} rowHeight={rowHeight} filters={combinedFilters} rawFilters={filters ?? null} parentCtx={parentCtx} prefillRef={createPrefillRef} colorRules={colorRules} widgetColConfig={widgetColConfig} grouping={grouping ?? null} groupChips={groupChips ?? null} hierarchy={config.hierarchy ?? null} userFilterButton={userFilterButton} quickFilterFields={quickFilterFields ?? []} allowUserGrouping={allowUserGrouping} allowWindowed={allowWindowed} setupSort={setupSort ?? []} allowUserSort={allowUserSort} allowUserSearch={allowUserSearch} allowUserRowHeight={allowUserRowHeight} onUserRowHeight={setUserRhOverride} onOverheadChange={setToolbarHeight} onNaturalHeight={handleNaturalHeight} onColVisibilityChange={onColVisibilityChange} onColumnPropChange={onColumnPropChange} onColReorder={onColReorder} onFieldFormatChange={onFieldFormatChange} onColWidthsChange={onColWidthsChange} onVisibleRowsChange={onVisibleRowsChange} userTabs={visibleUserTabs} allTab={allTab} defaultTabId={defaultTabId} filterPersistence={filterPersistence} showTabCounts={showTabCounts} hideEmptyTabs={hideEmptyTabs} userDropdowns={visibleUserDropdowns} onReorderUserTabs={onReorderTabs} onReorderUserDropdowns={onReorderDropdowns} onAddUserTab={onAddTab} canDesignFilters={canEditFilters} userTabsEnabled={userTabsEnabled} userDropdownsEnabled={userDropdownsEnabled} allowSavedFilters={!!allowSavedFilters && canSeeByPerms(allowSavedFiltersPerms, pdfUser)} widgetId={tableId ? String(tableId) : null} actionWidgetId={actionWidgetId || widgetId} selectionButtons={buttons} allowAdd={addActions.addRow} allowCreateRecord={addActions.createRecord} createFormId={addActions.formId} allowCopy={allowCopy} allowDelete={allowDelete} allowBulkEdit={allowBulkEdit} allowPublicLink={allowPublicLink} publicLinkFormId={publicLinkFormId} allowExcelImport={allowExcelImport} allowExport={allowExport} pdfCfg={widgetPdfCfg} exportFilename={config.exportFilename ?? ''} widgetName={(config.title || '').trim()} allowEnlarge={allowEnlarge} aiExtract={config.aiExtract ?? null} recordLayoutId={recordLayoutId} recordSectionId={recordSectionId} manualOrderEnabled={!!config.manualOrderEnabled} manualOrderId={config.manualOrderId ?? null} manualOrderFieldId={config.manualOrderFieldId ?? null} manualOrderKind={config.manualOrderKind ?? null} manualListValue={manualListValue} onManualListSave={onManualListSave} allowFillHandle={allowFillHandle} gridLinesH={gridLinesH} gridLinesV={gridLinesV} showFooter={showFooter} scopeRowIds={scopeRowIds} loadAll={loadAll} onUnlinkRow={onUnlinkRow} onRowsCreated={onRowsCreated} showFieldTypeIcons={showFieldTypeIcons} freezePrimaryCol={freezePrimaryCol} stickyFirstCol={config.stickyFirstCol !== false} frozenCols={config.frozenCols} onFrozenColsChange={onTypeConfigChange ? (n) => onTypeConfigChange({ frozenCols: n || undefined }) : null} suppressToolbarRow={suppressToolbarRow} rawColMenu={rawColMenu} addFieldColumn={addFieldColumn} showLeadCol={showLeadCol} allowUserResizeColumns={allowUserResizeColumns} allowColReorder={allowColReorder} toolbarSlot={toolbarSlot} />
      </div>
    </div>
  );
}
