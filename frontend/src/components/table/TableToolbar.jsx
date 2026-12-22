// SPDX-License-Identifier: AGPL-3.0-or-later
import { Layers, X, RotateCcw, AlignJustify, ArrowUpDown, FoldHorizontal, FilePlus, FileUp } from 'lucide-react';
import LabelSheetPopover from './LabelSheetPopover';   // T1530
import { useTableGridToolbar } from './TableGridContext';   // T1479 slice 4
import { useTranslation } from 'react-i18next';
import { writeJSON, removeKey } from '../../utils/storage';   // T1405: the stored record is an OBJECT
import UserTabsRow from './UserTabsRow';   // T1755: designer tabs + the viewer's own saved sets
import UserDropdownBar from '../UserDropdownBar';
import SearchControl from './SearchControl';
import FilterButton from './FilterButton';
import OperatorButton from './OperatorButton';          // T1755 S1a
import GroupPanel from './GroupPanel';
import SortPanel from './SortPanel';
import { USER_GROUP_UNSET } from './constants';
import ViewSwitcher from '../ViewSwitcher';
import SmartPortal from '../SmartPortal';
import ExportMenu from './ExportMenu';
import { MenuSurface, MenuItem, MenuSeparator } from '../MenuPrimitives';
import { Select } from '../FieldPrimitives';   // T1170: searchable past SEARCH_MIN

// T1949: the self-contained pieces of the toolbar row are components of their
// own, each reading the same useTableGridToolbar() context. They stay in THIS
// file on purpose: test_tablegrid_modals_context.cjs compares the names the
// provider supplies with the names destructured from the hook in this file, so
// the union over these components is still the one list the toolbar consumes.
// Markup, classes and order are unchanged -- this is a move, not a redesign.

/** Quick filter dropdowns / inputs, one per configured field. */
function QuickFilters() {
  const { quickFilterFields, visibleCols, fieldOptions, quickFilterValues, setQuickFilterValues } = useTableGridToolbar();
  const { t } = useTranslation(['table', 'common']);
  return quickFilterFields.map(fid => {
    const col  = visibleCols.find(c => c.id === fid);
    if (!col) return null;
    const opts = fieldOptions[fid] ?? [];
    const val  = quickFilterValues[fid] ?? '';
    const isSel = (col.type === 'singleSelect' || col.type === 'multiSelect') && opts.length > 0;
    return (
      <div key={fid} className="flex items-center gap-1.5 mr-1">
        <span className="text-xs text-fg-faint shrink-0">{col.label}:</span>
        {/* T1170: a quick filter over a single-select can face a
            50-option dictionary, so it goes through the shared control
            and filters as you type. The conditional border rides
            className, which reaches the trigger either way. */}
        {isSel ? (
          <Select density="inline"
            className={'min-w-[100px] ' + (val ? 'border-accent/60 text-fg' : 'border-line text-fg-muted')}
            value={val} onChange={v => setQuickFilterValues(prev => ({ ...prev, [fid]: v }))}
            options={[{ value: '', label: t('common:all') },
              ...opts.map(o => { const _ov = o.value ?? o.title ?? String(o); return { value: _ov, label: _ov }; })]} />
        ) : (
          <input type={col.type === 'number' ? 'number' : col.type === 'date' || col.type === 'datetime' || col.type === 'dateTime' ? 'date' : 'text'}
            value={val} onChange={e => setQuickFilterValues(prev => ({ ...prev, [fid]: e.target.value }))}
            placeholder={t('common:all')}
            className={'text-base md:text-sm px-2 py-1 border rounded-lg focus:outline-none focus:border-accent transition-colors ' + (val ? 'border-accent/60 text-fg' : 'border-line text-fg-muted')}
            style={{ minWidth: 100, maxWidth: 150 }} />
        )}
        {val && <button onClick={() => setQuickFilterValues(prev => ({ ...prev, [fid]: '' }))} className="text-fg-faint hover:text-fg-muted" style={{ lineHeight:0 }}><X size={12} /></button>}
      </div>
    );
  });
}

/** GROUP icon + GroupPanel. */
function GroupControl() {
  const {
    groupBtnRef, groupPanelOpen, setGroupPanelOpen,
    userGroupingState, setUserGrouping, grouping,
    groupableVis, schemaMapRef,
  } = useTableGridToolbar();
  const { t } = useTranslation(['table', 'common']);
  return (
    <div className="relative" ref={groupBtnRef}>
      <button onClick={() => setGroupPanelOpen(p => !p)}
        className={'relative p-1.5 rounded-lg transition-colors ' + (
          groupPanelOpen ? 'bg-accent-bg text-accent'
            : userGroupingState !== USER_GROUP_UNSET && Array.isArray(userGroupingState) && userGroupingState.length > 0 ? 'text-accent hover:bg-surface-2'
            : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
        title={t('toolbar.group')}>
        <Layers size={14} strokeWidth={2} />
        {userGroupingState !== USER_GROUP_UNSET && Array.isArray(userGroupingState) && userGroupingState.length > 0 && (
          <span className="absolute -top-1 -right-1 text-2xs font-bold text-accent leading-none" style={{ lineHeight:1 }}>{userGroupingState.length}</span>
        )}
      </button>
      {groupPanelOpen && (() => {
        const curUG = userGroupingState !== USER_GROUP_UNSET && Array.isArray(userGroupingState)
          ? userGroupingState
          : (Array.isArray(grouping) ? grouping : []);
        const setUG = next => setUserGrouping(next);
        return (
          <GroupPanel
            curUG={curUG}
            groupableVis={groupableVis}
            schemaMapRef={schemaMapRef}
            setUG={setUG}
            userGroupingState={userGroupingState}
            setUserGrouping={setUserGrouping}
            setGroupPanelOpen={setGroupPanelOpen}
            groupBtnRef={groupBtnRef}
          />
        );
      })()}
    </div>
  );
}

/** SORT button + SortPanel. */
function SortControl() {
  const {
    visibleCols,
    sortBtnRef, sortPanelOpen, setSortPanelOpen,
    hasUserSort, sorting, fieldTypes, handleSortingChange, resetUserSort,
    manualOrderAvailable = false, onManualOrderReset = null, onSortToManual = null,
  } = useTableGridToolbar();
  const { t } = useTranslation(['table', 'common']);
  return (
    <div className="relative" ref={sortBtnRef}>
      <button onClick={() => setSortPanelOpen(p => !p)}
        className={'relative p-1.5 rounded-lg transition-colors ' + (
          sortPanelOpen ? 'bg-accent-bg text-accent'
            : hasUserSort ? 'text-accent hover:bg-surface-2'
            : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
        title={t('toolbar.sort')}>
        <ArrowUpDown size={14} strokeWidth={2} />
        {hasUserSort && sorting.length > 0 && (
          <span className="absolute -top-1 -right-1 text-2xs font-bold text-accent leading-none" style={{ lineHeight:1 }}>{sorting.length}</span>
        )}
      </button>
      {sortPanelOpen && (
        <SortPanel
          manualOrderAvailable={manualOrderAvailable}
          onManualOrderReset={onManualOrderReset}
          onSortToManual={onSortToManual}
          sorting={sorting}
          visibleCols={visibleCols}
          fieldTypes={fieldTypes}
          handleSortingChange={handleSortingChange}
          resetUserSort={resetUserSort}
          setSortPanelOpen={setSortPanelOpen}
          sortBtnRef={sortBtnRef}
          hasUserSort={hasUserSort}
        />
      )}
    </div>
  );
}

/** ROW HEIGHT button (≡) + size menu. */
function RowHeightControl() {
  const {
    rhBtnRef, rhPanelOpen, setRhPanelOpen,
    setUserRowHeight, userRowHeight, effectiveRowHeight, onUserRowHeight, LS_ROW_H_KEY, rowHeight,
  } = useTableGridToolbar();
  const { t } = useTranslation(['table', 'common']);
  return (
    <div className="relative" ref={rhBtnRef}>
      <button onClick={() => setRhPanelOpen(p => !p)}
        className={'p-1.5 rounded-lg transition-colors ' + (
          rhPanelOpen ? 'bg-accent-bg text-accent'
            : 'text-fg-faint hover:bg-surface-2 hover:text-fg-2')}
        title={t('toolbar.rowHeight')}>
        <AlignJustify size={14} />
      </button>
      {rhPanelOpen && (
        <SmartPortal anchor={rhBtnRef} onClose={() => setRhPanelOpen(false)}>
          {/* T963 S2: MenuPrimitives; the active size was painted with
              bg-accent-tint/10 -- a T239 breach, the left rule now. */}
          <MenuSurface>
            {[{v:0,l:'XS'},{v:1,l:'S'},{v:2,l:'M'},{v:4,l:'L'},{v:6,l:'XL'}].map(opt => (
              <MenuItem key={opt.v} active={effectiveRowHeight===opt.v}
                onClick={() => { setUserRowHeight(opt.v); if(LS_ROW_H_KEY){writeJSON(LS_ROW_H_KEY,{v:opt.v,base:rowHeight});} setRhPanelOpen(false); if(onUserRowHeight) onUserRowHeight(opt.v); }}>
                {opt.l}
              </MenuItem>
            ))}
            <MenuSeparator />
            <MenuItem icon={RotateCcw} disabled={userRowHeight == null}
              onClick={() => { setUserRowHeight(null); if(LS_ROW_H_KEY){removeKey(LS_ROW_H_KEY);} setRhPanelOpen(false); if(onUserRowHeight) onUserRowHeight(null); }}>
              {t('common:resetToDefault')}
            </MenuItem>
          </MenuSurface>
        </SmartPortal>
      )}
    </div>
  );
}

/** RESET COLUMN WIDTHS — FoldHorizontal icon, mirrors Topbar modal-width reset pattern.
    Always rendered when resetColumnWidths is provided; grey when nothing to reset. */
function ResetWidthsButton() {
  const { resetColumnWidths = null, hasCustomWidths = false } = useTableGridToolbar();
  const { t } = useTranslation(['table', 'common']);
  if (!resetColumnWidths) return null;
  return (
    <button
      onClick={() => { if (hasCustomWidths) resetColumnWidths(); }}
      title={hasCustomWidths ? t('toolbar.resetColWidths') : t('toolbar.resetColWidthsNone')}
      className={'p-1.5 rounded-lg transition-colors ' + (
        hasCustomWidths
          ? 'text-fg-2 hover:bg-surface-2 hover:text-fg cursor-pointer'
          : 'text-fg-faint cursor-default'
      )}
    >
      <FoldHorizontal size={14} />
    </button>
  );
}

/** Create / import / export / PDF -- the record action group, in that order. */
function RecordActions() {
  const {
    visibleCols, fieldTitlesRef,
    allowExcelImport = false, onImportClick = null,
    allowCreateRecord = false, onCreateRecord = null,
    onExport = null, exportBusy = false,
    onExportPdf = null, pdfBusy = false, pdfLabels = null,   // T839: widget-scope PDF; T2055: designer's button mode + label preset
  } = useTableGridToolbar();
  const { t } = useTranslation(['table', 'common']);
  return (
    <>
      {/* CREATE RECORD (T847) — form-based add; lives here, not under the last
          row, so a long table doesn't have to be scrolled to the bottom to add
          a record. Its sibling "Add row" (blank row) stays under the grid,
          because that is where the new row appears. Opens the same create form
          as before. First of the create / import / export action group. */}
      {allowCreateRecord && onCreateRecord && (
        <button onClick={onCreateRecord}
          className="p-1.5 rounded-lg transition-colors text-fg-faint hover:bg-surface-2 hover:text-fg-2"
          title={t('toolbar.createRecord')} aria-label={t('toolbar.createRecord')}>
          <FilePlus size={14} />
        </button>
      )}
      {/* IMPORT FROM EXCEL (T72-S3) -- shown when the owner/designer turned on
          the widget's "Allow Excel import"; opens the same modal Raw Data uses.
          Visible to everyone (incl. technicians); the create-row path gates
          the actual import on the real role. */}
      {allowExcelImport && onImportClick && (
        <button onClick={onImportClick}
          className="p-1.5 rounded-lg transition-colors text-fg-faint hover:bg-surface-2 hover:text-fg-2"
          title={t('toolbar.importExcel')}>
          {/* T1947: user's point of view -- up = my file goes in (import). */}
          <FileUp size={14} />
        </button>
      )}
      {/* EXPORT (T27) — CSV / XLSX / PDF of the current view; server-side,
          permission-stripped, all filtered rows. Last in the icon group. */}
      {onExport && <ExportMenu onExport={onExport} busy={exportBusy} />}
      {/* T839: separate from the CSV/XLSX menu on purpose -- it opens a
          preview rather than dropping a file, and it carries its own role
          gate (pdf.visibleTo, mirrored server-side in /api/pdf/widget). */}
      {/* T1530 S2: the view or a sheet of labels -- T2055: only where the DESIGNER
          turned labels on (pdfLabels.enabled); otherwise one click = the PDF
          preview. Passing null prints the view exactly as before. */}
      {onExportPdf && (
        <LabelSheetPopover
          columns={(visibleCols || []).map(c => ({ id: c?.id, label: fieldTitlesRef.current[c?.id] ?? c?.label ?? c?.id }))}
          preset={pdfLabels} busy={pdfBusy}
          onPrint={(labels) => { if (!pdfBusy) onExportPdf(labels); }} />
      )}
    </>
  );
}

export default function TableToolbar() {
  // T1479 slice 4: seventy-eight props became one context. Two of the eighty
  // were already dead before the move (`widgetColConfig`, `scrollToCol`:
  // declared, passed, never read) and are gone from both ends; as PROPS they
  // were invisible, because an unused prop is not an unused variable. Measured
  // with unreadParams() before touching anything. T1949: the names only the
  // icon-group components above read are destructured there, with the same
  // defaults; what this function still reads stays here.
  const {
  viewNav,
  isDev = false,
  toolbarRef,
  colsReady,
  suppressToolbarRow = false,
  userDropdowns, userDropdownsEnabled,
  userTabs, userTabsEnabled, allTab = null,
  tabCounts = null, showTabCounts = false, hideEmptyTabs = false,   // T2252
  // T1015: Designer-only in-place reorder of the two strips. Null (the default)
  // = read-only bars, i.e. every Live render is untouched. See
  // hooks/useUserFilterReorder for the gate and the write.
  onReorderUserTabs = null, onReorderUserDropdowns = null, onAddUserTab = null, canDesignFilters = false,
  saved = null,   // T1536/T1755: the viewer's own saved sets; null = the designer left it off
  dropdownValues, setDropdownValues, defaultDropValues,
  fieldOptions,
  optionsCtx = null,   // T868
  userFilterButton, quickFilterFields,
  allowUserGrouping, allowUserSort, allowUserSearch, allowUserRowHeight,
  allowExcelImport = false,
  allowCreateRecord = false, onCreateRecord = null,
  onExport = null,
  onExportPdf = null,
  activeTabId, setActiveTabId,
  visibleCols,
  filterBtnRef, filterPanelOpen, setFilterPanelOpen,
  userConditions, setUserConditions,
  tableId, widgetId, fieldTitlesRef,
  searchOpen, setSearchOpen, searchInputRef, internalSearch, setInternalSearch,
  toolbarSlot = null,   // T92 S2: extra icon slot injected by scoped widgets (e.g. "Link record" button)
} = useTableGridToolbar();

  const hasSeparateDropdownRow = colsReady && userDropdowns?.length > 0 && userDropdownsEnabled !== false && userTabs?.length > 0 && userTabsEnabled !== false;
  const hasMainToolbarRow = !suppressToolbarRow && colsReady && (
    (userFilterButton || quickFilterFields.length > 0 || allowUserGrouping || allowUserSort || allowUserSearch || allowUserRowHeight || allowExcelImport || (allowCreateRecord && onCreateRecord) || onExport || onExportPdf || toolbarSlot || (viewNav && viewNav.canSwitch)) ||
    (userDropdowns?.length > 0 && userDropdownsEnabled !== false && !(userTabs?.length > 0 && userTabsEnabled !== false)) ||
    (userTabs?.length > 0 && userTabsEnabled !== false) || !!saved   // T1755: the viewer's own sets open this row on their own
  );
  return (
      <div ref={toolbarRef} className="flex flex-col shrink-0">
      {/* Dropdowns — separate row only when tabs are ALSO active; topmost → drag-handle */}
      {hasSeparateDropdownRow && (
        <div data-toolbar className="drag-handle" style={isDev ? { cursor: 'grab' } : undefined}>
          <UserDropdownBar
            dropdowns={userDropdowns}
            values={dropdownValues}
            defaults={defaultDropValues}
            onChange={setDropdownValues}
            fieldOptions={fieldOptions}
            tableId={tableId}
            optionsCtx={optionsCtx}
            onReorder={onReorderUserDropdowns}
          />
        </div>
      )}
      {/* User toolbar: Group | Filter | Sort | RowHeight | Search
          When only tabs OR only dropdowns: they render INLINE on the left of this bar.
          Gets drag-handle when topmost (no separate dropdown row above). */}
      {hasMainToolbarRow && (
        <div data-toolbar className={"flex flex-wrap md:flex-nowrap items-center gap-1.5 px-3 py-1.5 border-b border-line bg-surface shrink-0" + (!hasSeparateDropdownRow ? " drag-handle" : "")}
             style={isDev && !hasSeparateDropdownRow ? { cursor: 'grab' } : undefined}>
          {/* Inline dropdowns (only dropdowns, no tabs) */}
          {userDropdowns?.length > 0 && userDropdownsEnabled !== false && !(userTabs?.length > 0 && userTabsEnabled !== false) && (
            <UserDropdownBar inline
              dropdowns={userDropdowns}
              values={dropdownValues}
              defaults={defaultDropValues}
              onChange={setDropdownValues}
              fieldOptions={fieldOptions}
              tableId={tableId}
              optionsCtx={optionsCtx}
              onReorder={onReorderUserDropdowns}
            />
          )}
          {/* Tabs — always inline in toolbar row. T1755: the designer's AND the viewer's own. */}
          <UserTabsRow userTabs={userTabs} userTabsEnabled={userTabsEnabled} allTab={allTab}
                       onReorderUserTabs={onReorderUserTabs} saved={saved}
                       counts={tabCounts} showCounts={showTabCounts} hideEmpty={hideEmptyTabs}
                       activeTabId={activeTabId} setActiveTabId={setActiveTabId} />
          <QuickFilters />

          {/* Icon buttons – pushed right. T711: below md the row wraps and this
              group takes its own line, right-aligned; useTablePanels measures the
              toolbar with a ResizeObserver, so the extra height reaches the widget. */}
          <div className="flex items-center gap-2 ml-auto max-md:w-full max-md:justify-end">
          {allowUserGrouping && <GroupControl />}
          {/* FILTER button (shared FilterButton -- T82 single source) */}
          {userFilterButton && (
            <FilterButton
              open={filterPanelOpen} setOpen={setFilterPanelOpen} btnRef={filterBtnRef}
              tableId={tableId} value={userConditions} onChange={setUserConditions}
              allowedTitles={visibleCols.map(c => fieldTitlesRef.current[c.id] ?? c.label)}
            />
          )}
          {userFilterButton && <OperatorButton widgetId={widgetId} onAddUserTab={onAddUserTab} canDesignFilters={canDesignFilters} />}
          {allowUserSort && <SortControl />}
          {allowUserRowHeight && <RowHeightControl />}
          <ResetWidthsButton />

          {/* SEARCH (shared SearchControl -- T82 single source) */}
          {allowUserSearch && (
            <SearchControl
              open={searchOpen} setOpen={setSearchOpen} inputRef={searchInputRef}
              value={internalSearch} onChange={setInternalSearch}
            />
          )}
          <RecordActions />
          {/* T92 S2: extra slot for scoped widgets (e.g. "Link record" icon in linked tables) */}
          {toolbarSlot}
          {/* VIEW SWITCHER (multi-view, slice 3c) -- ALWAYS the last element of the
              toolbar: the view picker sits flush against the right edge and nothing
              may render to its right (T779). Same rule in every widget toolbar. */}
          {viewNav && viewNav.canSwitch && (
            <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
          )}
          </div>
        </div>
      )}
      {isDev && colsReady && !hasSeparateDropdownRow && !hasMainToolbarRow && (
        <div className="drag-handle border-b border-line bg-surface shrink-0" style={{ height: 8, cursor: 'grab' }} />
      )}
      </div>
  );
}
