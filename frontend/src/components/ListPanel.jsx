// SPDX-License-Identifier: AGPL-3.0-or-later
// components/ListPanel.jsx
// Right-docked resizable slide panel.
// Top: StatTile (kafelek) — same component, same config.
// Body: TableGrid — same as Table widget, colConfig from listTable.

import { useAuth } from '../context/AuthContext';
import { usePreview } from '../context/PreviewContext';
import { canEditInterface, canSeeByPerms } from '../utils/roles';
import { X, FoldHorizontal, Printer } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import portal from '../utils/portal';
import useEscapeKey from '../hooks/useEscapeKey';
import useOverlayWidth, { cardWidthKey } from '../hooks/useOverlayWidth';
import { useTranslation } from 'react-i18next';
import useNarrowViewport from '../hooks/useNarrowViewport';   // T711
import CopyLinkButton from './CopyLinkButton';
import PdfButton from './PdfButton';
import StatTile from '../widgets/StatTile';
import TableWidget from '../widgets/Table';
import WidgetWrapper from './WidgetWrapper';
import { Suspense } from 'react';
import lazyWithReload from '../utils/lazyWithReload';   // T1138
// T1591: lazy on the DOOR, so T1433's property (no unguarded panel is importable)
// is untouched and the panel simply travels with it into the async chunk. This
// import was the last static path from a reader surface -- RecordHostStack ->
// ListPanel -- into 1.2 MB of designer code.
const GuardedConfigPanel = lazyWithReload(() => import('./GuardedConfigPanel'), 'widget_config');
import { pushHostWidgetCtx } from '../state/hostWidgetCtx';   // T2448 p2, T2450: a stack, panels nest
import useDrillColumns from '../hooks/useDrillColumns';
import { DRILL_LIST_DEFAULTS } from '../utils/drillListDefaults';
import { readDrillScope, writeDrillScope } from '../utils/drillListScope';   // T1128 S3: one blob per SOURCE, not per drill
import { lazyDialog } from './lazyPart';
const OverlayToolbarSettings = lazyDialog(() => import('./OverlayToolbarSettings'), 'overlaytoolbar');   // T2647

// T1128 S2: a drill may carry its own filter conditions, and they NARROW the
// set it inherited from the tile / chart segment -- they never widen it. Both
// sides become a group and the two groups are ANDed, which is the same fold the
// chart already does for its developer filter plus the user tabs
// (widgets/Chart/index.jsx). Widening is not merely discouraged here, it is
// unreachable by construction: there is no shape this function can return that
// admits a row the inherited half excluded. When one side is empty the other is
// returned AS IS rather than wrapped, so the object identity TableGrid keys its
// fetch on does not churn on every render.
function narrowedFilters(inherited, own) {
  const ownConds = (own && Array.isArray(own.conditions)) ? own.conditions : [];
  if (!ownConds.length) return inherited ?? {};
  const inhConds = (inherited && Array.isArray(inherited.conditions)) ? inherited.conditions : [];
  if (!inhConds.length) return own;
  return {
    logicalOperator: 'and',
    conditions: [
      { type: 'group', logicalOperator: inherited.logicalOperator || 'and', conditions: inhConds },
      { type: 'group', logicalOperator: own.logicalOperator || 'and', conditions: ownConds },
    ],
  };
}

// T1929: the drill's own switch "Print / PDF of this list" (listTable.allowPanelPdf,
// default ON) + its role chip -- a presentation key, so it sits in the SHARED part
// of listTable and answers the same on every source tab. OFF = no print path for
// the viewer at all (the server refuses /api/pdf/drill too, pdf_render.
// drill_panel_pdf_allowed); the designer keeps a faint, inert icon so the switch
// stays discoverable.
function DrillPanelPdf({ widgetId, tableId, lt, user, editMode }) {
  if (lt.allowPanelPdf !== false && canSeeByPerms(lt.allowPanelPdfPerms, user)) return (
    <PdfButton size={14} title="Print or save this panel as PDF"
      drill={{ widgetId, tableKey: tableId ? String(tableId) : null }}
      className="p-1 rounded-lg hover:bg-surface-2 text-fg-faint" />
  );
  return editMode ? (
    <span data-panel-pdf-off="1" className="p-1 rounded-lg text-fg-faint opacity-40 cursor-help"
      title="Print / PDF of this list is off for viewers — turn it on in this list's settings (Interactions)">
      <Printer size={14} />
    </span>
  ) : null;
}

export default function ListPanel({ config, onClose, widgetId, onPatchLinkedTable, onPatchConfig = null, headerSlot = null, scopeRowIds = null, segment = null, recordScope = null, depth = 0, isTop = true, stackLen = 1, deepLinkable = false }) {
  const isMulti    = !!config.multiAgg;
  const sources    = config.multiAgg?.sources ?? {};
  const sourceKeys = Object.keys(sources);
  const {
    tableId: singleTableId,
    listTable    = {},
  } = config;

  const [activeTab, setActiveTab] = useState(sourceKeys[0] ?? '');
  const [visible,   setVisible]   = useState(false);
  const [configuringLinked, setConfiguringLinked] = useState(false);
  const [tableRowIds, setTableRowIds] = useState(null);
  // T1172: a chart drill opened from a stacked segment carries BOTH sets -- the
  // column the reader clicked and the series inside it. The panel opens wide;
  // this is the one click back to the part. Kept as a plain boolean over ids the
  // event already delivered, so the toggle is instant and cannot disagree with
  // what the chart counted.
  const [segOnly, setSegOnly] = useState(false);
  const effScopeRowIds = (segOnly && segment && Array.isArray(segment.ids)) ? segment.ids : scopeRowIds;
  const { user } = useAuth(), { t } = useTranslation('table');
  const { previewMode } = usePreview() ?? {};
  // T63-S2: drill-table config gear follows the `designer` capability, not owner-only.
  const editMode = canEditInterface(user, previewMode);

  // Drill-panel width (shared overlay-width machine, T113 S0). Persists on the
  // spawning widget's config (StatTile) / chart view typeConfig via onPatchConfig,
  // so the designer's width survives reopen instead of resetting to 2/3 viewport.
  const {
    widthPx, canResize, usersCanResize,
    startResize, restoreDefault, toggleUsersResize,
  } = useOverlayWidth({
    savedPx: config.drillWidthPx,
    savedResizable: config.drillWidthResizable === true,
    editMode,
    min: 640,   // T2590: the limits of the record card (the hook's 95% of the window is the ceiling)
    resetKey: widgetId, userKey: cardWidthKey(user?.email || user?.baserow_user_id, 'list', widgetId),   // own width per tile / chart
    onPersist: onPatchConfig ? (patch) => {
      const cfg = {};
      if ('widthPx' in patch) cfg.drillWidthPx = patch.widthPx;
      if ('resizable' in patch) cfg.drillWidthResizable = patch.resizable;
      onPatchConfig(cfg);
    } : null,
  });
  // T711: below md the drill panel is the whole screen (2/3 of 390 px held a
  // full table in 260 px) and the drag edge, whose 420 px floor exceeded the
  // viewport, is not rendered.
  const narrow = useNarrowViewport();
  const effWidth = narrow ? window.innerWidth : (widthPx != null ? widthPx : Math.round(window.innerWidth * 2 / 3));

  // Toolbar icon visibility (designer, right-click the header bar). Persisted on
  // the spawning widget config (config.toolbarConfig) via onPatchConfig — same as
  // drill width. Default OFF (opt-in): absent => hidden; a flag shows only when
  // explicitly set true. "Users can resize width" is NOT stored here: it drives
  // usersCanResize (drillWidthResizable), and the restore-width icon on the bar
  // tracks that same flag. The copy-link icon/toggle only apply to a deep-linkable
  // panel (stat drill — its /sp/{widgetId} URL reconstructs cold; chart drills
  // carry the clicked segment only in memory, so no link there).
  // T782: the drill panel has no print/export icon any more. Print used to be a
  // browser-side CSS render of whatever overlay was on screen; that engine is gone
  // and there is no /api/pdf/* route for a drill (it is an ad-hoc list, not a page
  // and not a record), so there is nothing to point the icon at. The list itself
  // still exports through its own ExportMenu (CSV / XLSX / PDF).
  const [tbSettings, setTbSettings] = useState(null);        // { anchor } | null
  const [showLink,  setShowLink]  = useState(config.toolbarConfig?.showLink  === true);
  useEffect(() => {
    setShowLink(config.toolbarConfig?.showLink === true);
  }, [widgetId]); // eslint-disable-line
  const onToggleLink = (val) => {
    setShowLink(val);
    onPatchConfig?.({ toolbarConfig: { ...(config.toolbarConfig ?? {}), showLink: val } });
  };

  useEffect(() => { requestAnimationFrame(() => setVisible(true)); }, []);
  useEffect(() => (widgetId ? pushHostWidgetCtx('__linked__', widgetId) : undefined), [widgetId]);   // T2448 p2: the export learns which widget opened this drill

  function handleClose() {
    setVisible(false);
    setTimeout(onClose, 220);
  }
  useEscapeKey(handleClose, isTop);


  const tableId = isMulti ? (sources[activeTab]?.tableId ?? '') : singleTableId;

  // T1128 S3: everything below reads and writes the config of the ACTIVE source,
  // not the whole blob. `scopeCtx` is the only place the multi-ness enters; a
  // single-source drill (and every chart drill) resolves to its blob unchanged.
  const scopeCtx = { isMulti, activeTab, firstKey: sourceKeys[0] ?? '' };
  // Filters for linked Table widget
  const linkedFilters = isMulti ? (sources[activeTab]?.filters ?? {}) : (config.filters ?? {});
  const curListTable = useDrillColumns(readDrillScope(listTable, scopeCtx), { tableId, filters: linkedFilters, field: isMulti ? '' : config.field });   // T2508
  // T1128 S2: what the list actually queries = inherited AND the drill's own.
  // Keyed on the SHAPE of both halves, not their identity: `linkedFilters` is
  // rebuilt on every render (it reads through `sources[activeTab]`), so an
  // identity dep would re-run the fold, hand TableGrid a fresh object and cost
  // it a refetch per render.
  const _inhKey = JSON.stringify(linkedFilters ?? null);
  const _ownKey = JSON.stringify(curListTable.filters ?? null);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const effFilters = useMemo(() => narrowedFilters(linkedFilters, curListTable.filters), [_inhKey, _ownKey]);

  // Per-widget "This view" column settings (visibility / lock / format / width /
  // order) opened via the embedded TableGrid's column-header menu need to persist
  // into THIS drilldown's own `listTable` config -- same shape (columns/colOrder/
  // colWidths/fieldFormats) the canvas Table widget's typeConfig uses (see
  // InterfaceCanvas onColumnPropChange/onColVisibilityChange). Without these,
  // TableGrid's onLockToggle/onToggle called `onColumnPropChange?.()` /
  // `onColVisibilityChange?.()` against undefined -> silent no-op (bug: "Allow
  // editing" / "Show in this view" toggles didn't persist from a StatTile/Chart
  // drill). onPatchLinkedTable (from RecordHostStack) expects the FULL merged
  // listTable object back -- same contract the WidgetConfigPanel branch below
  // already uses -- so the per-source patch is folded back by writeDrillScope.
  const patchListTable = (patch) =>
    onPatchLinkedTable?.(writeDrillScope(listTable, { ...curListTable, ...patch }, scopeCtx));
  // 3rd arg (extra): optional same-write column move -- the header "+" reveals a
  // column AND appends it to colOrder. Both must ride one patchListTable call,
  // because each merges onto the same `curListTable` props snapshot.
  const handleColVisibilityChange = (colId, visible, extra) =>
    patchListTable({ columns: { ...(curListTable.columns ?? {}), [colId]: { ...(curListTable.columns?.[colId] ?? {}), visible } },
                     ...(extra?.colOrder ? { colOrder: extra.colOrder } : {}) });
  const handleColumnPropChange = (colId, prop, value) => {
    const prev = curListTable.columns?.[colId] ?? {};
    const next = value !== undefined && value !== '' ? { ...prev, [prop]: value } : (({ [prop]: _, ...rest }) => rest)(prev);
    patchListTable({ columns: { ...(curListTable.columns ?? {}), [colId]: next } });
  };
  const handleColReorder = (newOrder) => patchListTable({ colOrder: newOrder });
  const handleColWidthsChange = (widths) => patchListTable({ colWidths: widths });
  const handleFieldFormatChange = (colId, patch) => {
    const fmts = { ...(curListTable.fieldFormats ?? {}) };
    if (patch === null) { delete fmts[colId]; }
    else {
      const next = { ...(fmts[colId] ?? {}), ...patch };
      Object.keys(next).forEach(k => { if (next[k] === '' || next[k] == null) delete next[k]; });
      if (Object.keys(next).length === 0) delete fmts[colId]; else fmts[colId] = next;
    }
    patchListTable({ fieldFormats: fmts });
  };

  // StatTile rendered in panel — suppress onClick button to avoid recursion
  const tileConfig = { ...config, onClick: { action: 'none' } };

  // Stack cascade (matches RecordDetailDrawer / RecordLayoutModal): each nested
  // panel sits 8px to the left and 2 z-levels above the one below it.
  const cascade = (stackLen - 1 - depth) * 8;

  return (
    <div
      className="fixed left-0 right-0 bottom-0 top-[var(--topbar-h)] flex justify-end pointer-events-none"
      style={{ zIndex: 60 + depth * 2 }}
    >

      {/* Backdrop — only under the topmost panel */}
      {isTop && (
        <div
          className="absolute top-0 bottom-0 right-0 left-0 md:left-[var(--sb-w)] pointer-events-auto transition-opacity duration-200"
          style={{ background: 'rgba(0,0,0,0.30)', opacity: visible ? 1 : 0 }}
          onClick={configuringLinked ? () => setConfiguringLinked(false) : handleClose}
        />
      )}

      {/* Panel */}
      <div
        className="relative bg-surface shadow-modal flex flex-col h-full pointer-events-auto transition-transform duration-[220ms] ease-out"
        style={{ width: effWidth + 'px', transform: visible ? `translateX(-${cascade}px)` : 'translateX(100%)' }}
      >
        {/* Drag edge (hidden when a designer has locked width for users) */}
        {canResize && !narrow && (
          <div
            className="edablo-drag-surface absolute left-0 top-0 bottom-0 w-2 cursor-col-resize z-10 group select-none"
            onPointerDown={startResize}
            title={editMode ? "Drag to set the default width for everyone" : t('recordCard.resizeOwn')}
          >
            <div className="absolute inset-y-0 left-0 w-px bg-chip group-hover:bg-accent transition-colors" />
            <div className="absolute inset-0 group-hover:bg-accent-tint/10 transition-colors" />
          </div>
        )}

        {/* Header bar */}
        <div
          className="flex items-center gap-1.5 px-5 py-3 border-b border-line shrink-0 edablo-no-print"
          onContextMenu={editMode ? (e) => {
            // Right-click the header bar opens the icon-visibility popover (designer
            // only). Virtual anchor at the cursor — same pattern as the record modal.
            e.preventDefault(); e.stopPropagation();
            const r = { x: e.clientX, y: e.clientY, top: e.clientY, left: e.clientX, bottom: e.clientY, right: e.clientX, width: 0, height: 0 };
            setTbSettings({ anchor: { getBoundingClientRect: () => r } });
          } : undefined}
        >
          {/* T263-S2: same right-alignment as the record modal (S1). This header
              has no record switcher, so nothing stays on the left at all — the
              spacer leads and every utility hugs the close button.
              T1172 puts ONE thing back on the left, and it is not a utility: the
              scope chip, which names what the list below is showing. A panel
              opened from a stacked bar shows the whole column, and without this
              the reader had no way to tell that from "the series I clicked". */}
          {segment ? (
            <button type="button"
              onClick={() => setSegOnly(v => !v)}
              title={segOnly
                ? `Showing "${segment.label}" only — click to show the whole ${config.title || 'column'}`
                : `Showing the whole ${config.title || 'column'} — click to narrow to "${segment.label}"`}
              className={'flex-1 min-w-0 mr-2 inline-flex items-center gap-1.5 self-start w-fit max-w-full px-2 py-1 rounded-lg border text-2xs transition-colors '
                + (segOnly ? 'border-accent text-accent bg-accent-bg' : 'border-line text-fg-faint hover:bg-surface-2')}>
              <span className="w-2 h-2 rounded-full shrink-0"
                style={{ background: segment.color || 'var(--accent)' }} />
              <span className="truncate">{segment.label}</span>
              {segOnly ? <X size={12} className="shrink-0" /> : null}
            </button>
          ) : <div className="flex-1" />}
          {/* Restore default width — shown only while resizing is enabled for
              users (the "Users can resize width" toggle in the right-click
              settings popover). The lock icon was removed in favour of that
              toggle; restore alone makes no sense once resizing is off. */}
          {usersCanResize && (
            <button onClick={restoreDefault}
              title="Restore default width"
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-faint">
              <FoldHorizontal size={14} />
            </button>
          )}
          {/* Copy deep-link to this drill panel. Stat drills only: their
              /sp/{widgetId} URL reconstructs cold; chart drills carry the clicked
              segment only in memory, so no honest link there (deepLinkable=false).
              Visibility gated by the toolbar settings popover (default on). */}
          {deepLinkable && showLink && (
            <CopyLinkButton size={14} title="Copy link to this list"
              className="p-1 rounded-lg hover:bg-surface-2 text-fg-faint" />
          )}
          {/* T797: export the WHOLE panel -- the spawning stat/chart plus this
              list -- as one document, through the same preview (Print + Save)
              as a page or a record. The list alone still exports through its own
              ExportMenu in the toolbar below; this is the "what I am looking at"
              document. tableKey follows the ACTIVE tab on a multi-source drill. */}
          {widgetId && <DrillPanelPdf widgetId={widgetId} tableId={tableId} lt={curListTable} user={user} editMode={editMode} />}
          <button
            onClick={handleClose} title="Close" aria-label="Close"
            className="p-1.5 rounded-lg hover:bg-surface-2 text-fg-faint ml-1"
          >
            <X size={16} />
          </button>
        </div>
        {tbSettings && (
          <OverlayToolbarSettings
            anchor={tbSettings.anchor}
            onClose={() => setTbSettings(null)}
            usersCanResize={usersCanResize}
            onUsersResizeChange={() => toggleUsersResize()}
            showLink={deepLinkable ? showLink : undefined}
            onLinkChange={deepLinkable ? onToggleLink : undefined}
          />
        )}

        {/* Top region: chart (headerSlot) or StatTile kafelek */}
        <div className="px-4 pt-3 pb-2 bg-surface-2 border-b border-line shrink-0">
          <div className={(headerSlot ? 'h-60' : 'h-28') + ' rounded-xl overflow-hidden bg-surface shadow-sm'}>
            {headerSlot ? (typeof headerSlot === 'function' ? headerSlot(tableRowIds) : headerSlot) : <StatTile config={tileConfig} recordScope={recordScope} />}
          </div>
        </div>

        {/* Multi-source tabs */}
        {isMulti && sourceKeys.length > 0 && (
          <div className="flex border-b border-line px-4 gap-0.5 shrink-0 overflow-x-auto">
            {sourceKeys.map(k => (
              <button key={k} onClick={() => setActiveTab(k)}
                className={'px-3 py-2.5 text-xs font-medium border-b-2 transition-colors -mb-px whitespace-nowrap '
                  + (activeTab === k ? 'border-accent text-accent' : 'border-transparent text-fg-faint hover:text-fg-2')}>
                {k}
              </button>
            ))}
          </div>
        )}

        {/* Table — same widget as canvas, same WidgetWrapper hover behavior */}
        <div className="flex-1 overflow-hidden relative">
          <WidgetWrapper
            id="__linked__"
            editMode={editMode}
            onConfigure={() => setConfiguringLinked(true)}
            resetKeys={[tableId, activeTab, JSON.stringify(effFilters ?? null), JSON.stringify(curListTable ?? null)]}
          >
            <TableWidget
              config={{
                widgetSize: 'XL',
                // T1023: drill-list defaults BEFORE the saved config -- a scan
                // surface opens dense and quiet, but anything the designer set
                // on this drill still wins.
                ...DRILL_LIST_DEFAULTS,
                ...curListTable,
                tableId,
                filters: effFilters,
              }}
              scopeRowIds={effScopeRowIds}
              loadAll
              onVisibleRowsChange={headerSlot ? setTableRowIds : undefined}
              onColVisibilityChange={onPatchLinkedTable ? handleColVisibilityChange : undefined}
              onColumnPropChange={onPatchLinkedTable ? handleColumnPropChange : undefined}
              onColReorder={onPatchLinkedTable ? handleColReorder : undefined}
              onColWidthsChange={onPatchLinkedTable ? handleColWidthsChange : undefined}
              onFieldFormatChange={onPatchLinkedTable ? handleFieldFormatChange : undefined}
            />
          </WidgetWrapper>
        </div>
      </div>
    {configuringLinked && onPatchLinkedTable && portal(
      <Suspense fallback={null}><GuardedConfigPanel
        widgetId="__linked__"
        zIndex={61 + depth * 2}   /* T2494: one above THIS panel; at an equal 60 the setup opened behind it */
        widgetType="table"
        config={{ ...DRILL_LIST_DEFAULTS, ...curListTable, tableId, _inheritedFilters: linkedFilters }}
        isEmbedded
        onUpdate={(_, newCfg) => {
          // T1128 S2: `filters` now STAYS -- it is the drill's own narrowing
          // layer and belongs in `listTable` like every other key this panel
          // writes. `_inheritedFilters` is the one that must go: it is a prop
          // this component feeds IN so the read-only half has something to
          // render, and it was being written straight back out into the saved
          // object, where it sat as a stale copy of the tile's filters.
          // T1128 S3: the panel edits ONE source's config, so the flat draft is
          // folded back through writeDrillScope -- editing tab B must not
          // overwrite what tab A was configured with.
          const { tableId: _t, titleMode: _tm, _inheritedFilters: _inh, ...lt } = newCfg;
          onPatchLinkedTable(writeDrillScope(listTable, lt, scopeCtx));
        }}
        onClose={() => setConfiguringLinked(false)}
      /></Suspense>,
      document.body
    )}
  </div>
  );
}
