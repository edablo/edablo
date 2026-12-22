// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/LinkedMasterDetail.jsx
// T962 -- master detail as a VIEW TYPE of the record-bound linked widget:
// left = the view's own list config rendered by ListView, scoped to the host
// record's link (scopeRowIds); right = the selected row rendered inline
// through RecordDetailPane, exactly the standalone MasterDetail mechanism.
// "Order record: line items on the left, the picked item's detail inline on
// the right" -- the most natural home for the pattern.
//
// Registered in VIEW_RENDERERS via React.lazy (the LazyChart precedent): a
// static registration would close the registry/ViewRouter module cycle this
// subtree sits in (viewRenderers -> here -> RecordDetailPane ->
// RecordDetailBody -> ... -> registry -> LinkedViewWidget -> ViewRouter ->
// viewRenderers), the exact T791/T792 TDZ class. The lazy chunk evaluates
// after the main graph settles, and ViewRouter already renders every view
// inside a Suspense boundary. Registration (not a bespoke branch in
// LinkedViewWidget) is deliberate: resolveWidgetViews treats types absent
// from VIEW_RENDERERS as stubs -- hidden from the end-user switcher and
// skipped by the current-view fallback -- so a pseudo-type would be
// unreachable in any multi-view envelope and need a parallel resolver (the
// T755/T763 "one entity, two dictionaries" class).
//
// Config (viewToFlat of the master_detail view): the view's typeConfig IS the
// left list's config (same keys ListView reads: card slots, grouping, sort,
// interactions, colors...) plus three shell keys of its own:
//   recordLayoutId -- Designer layout for the right pane. T927/T913 semantics
//                     (no default fallback) live in RecordDetailPane already.
//   listWidth      -- left column px (default 300; clamped 200 / 55%, T961).
//   autoHeight     -- Auto (default) / Fixed. Auto: the shell's height is the
//                     RIGHT layout's natural height (fitContent pane; the
//                     list is an absolute overlay pinned to that height, so
//                     it can never drive the size -- verify feedback, the maintainer
//                     2026-08-10: "size liczy sie z layoutu, nie z listy").
//                     Fixed: heightCap px, both panes scroll internally.
//   heightCap      -- Fixed height px (default 480). The composer's south
//                     drag on a linked widget persists heightCap+
//                     autoHeight:false into the default view's typeConfig
//                     (InterfaceCanvas linked branch), so dragging the cell
//                     and this key are the same knob.
//
// Selection: LOCAL state per instance (the T961 embedded rule -- ?rec= is a
// page-level singleton and has no business inside record details), with the
// spec 1.11 contract: auto-first on the visible list, survive filter
// exclusion, clear only on delete.
//
// Recursion cap (LinkedMdDepth): at depth >= 1 -- i.e. inside the pane of
// another linked master detail -- this renders the plain left list full-width
// and mounts no pane, so layouts referencing each other cannot recurse. The
// pane itself always gets noDesigner: the live layout designer inside a
// record-layout cell (possibly itself being designed) is chaos, and T940
// parity is about what the END USER sees -- which is the read engine.
//
// Print identity: deliberately NOT registered here (unlike the standalone
// widget's T297 override) -- the inner ListView's own registration stands, so
// a record PDF prints the left list. The master_detail record-print identity
// for linked cells is T962 S3 territory (server-side verification first).

import { useState, useEffect, useMemo, useRef, useCallback, useContext } from 'react';
import { Columns2, ChevronLeft } from 'lucide-react';
import useNarrowViewport from '../hooks/useNarrowViewport';   // T711
import { isSinglePane } from './MasterDetail/singlePane';   // T1346
import { EMPTY_OBJECT } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render
import { PageIdContext } from '../context/PageIdContext';
import { LinkedMdDepthProvider, useLinkedMdDepth } from '../context/LinkedMdDepth';
import RecordDetailPane from '../components/RecordDetailPane';
import ViewSwitcher from '../components/ViewSwitcher';
import { prefetchRecord } from '../api/recordCache';
import ListView from './ListView';

const DEFAULT_HEIGHT = 480;
const DEFAULT_LIST_WIDTH = 300;

export default function LinkedMasterDetail({
  config = EMPTY_OBJECT, viewNav, actionWidgetId = null, widgetId = null,
  onHeightChange = null, scopeRowIds = null, parentCtx = null,
  onUnlinkRow = null, onRowsCreated = null,
}) {
  const wId = actionWidgetId || widgetId;
  const pageId = useContext(PageIdContext);
  const depth = useLinkedMdDepth();
  const tableId = config.tableId ?? null;

  // Shell geometry. autoHeight (default TRUE -- the T959 record_detail
  // precedent: a record layout has a natural height) picks the mode; see the
  // header comment for the two contracts. listWidth mirrors the standalone
  // widget's clamp (T961).
  const auto = config.autoHeight !== false;
  const capPx = Number(config.heightCap) > 0 ? Number(config.heightCap) : DEFAULT_HEIGHT;
  const listWidth = Number(config.listWidth) > 0 ? Number(config.listWidth) : DEFAULT_LIST_WIDTH;

  // Report the shell's height to the host (LinkedViewWidget.handleViewHeight
  // takes exact px as arg 2 and sizes the composer cell from it). Fixed --
  // and the depth-capped fallback, which has no layout to measure -- report
  // the configured cap; Auto reports live from the ResizeObserver below.
  const onHCRef = useRef(onHeightChange);
  useEffect(() => { onHCRef.current = onHeightChange; });
  useEffect(() => {
    if (auto && depth < 1) return;
    onHCRef.current?.(null, capPx);
  }, [capPx, auto, depth]);
  // Auto: measure the ROOT (switcher bar + row) -- the element that GROWS
  // with the layout's content (the T959 "measurement shape" lesson: observe
  // what changes, not a constant cell). px goes up as-is; the host dedups
  // identical reports, so the observer cannot loop.
  const autoRoRef = useRef(null);
  const autoRootRefCb = useCallback((node) => {
    if (autoRoRef.current) { autoRoRef.current.disconnect(); autoRoRef.current = null; }
    if (!node) return;
    const measure = () => { const px = node.offsetHeight; if (px > 0) onHCRef.current?.(null, px); };
    const ro = new ResizeObserver(measure);
    ro.observe(node);
    autoRoRef.current = ro;
    measure();
  }, []);
  useEffect(() => () => { autoRoRef.current?.disconnect(); }, []);

  // The left list's config = this view's flat config minus the shell keys.
  // recordLayoutId MUST go: on a list it means "layout the enlarge modal
  // opens", here it addresses the right pane -- two meanings, one key.
  // heightCap/autoHeight go so the list cannot cap itself inside its column
  // (fullBleed makes it fill + scroll, the T160/T961 contract).
  const listConfig = useMemo(() => {
    const { recordLayoutId, listWidth: _lw, heightCap, autoHeight, ...rest } = config; // eslint-disable-line no-unused-vars
    return rest;
  }, [config]);

  // ---- Selection (local, spec 1.11) --------------------------------------
  const [selectedRowId, setSelectedRowId] = useState(null);
  const [visIds, setVisIds] = useState([]);
  const handleVisibleRows = useCallback((ids) => setVisIds(Array.isArray(ids) ? ids : []), []);

  // Auto-first when nothing is selected (1.11a); a selection excluded by a
  // filter is NOT cleared (1.11c) -- only deleting the selected row clears it
  // (below), re-arming this rule.
  // T711: single pane on phones; T1346: and whenever the WIDGET is narrower
  // than SINGLE_PANE_PX -- a record layout column on a tablet, say.
  const narrowViewport = useNarrowViewport();
  const [rootW, setRootW] = useState(0);
  const widthRoRef = useRef(null);
  const widthRefCb = useCallback((node) => {
    if (widthRoRef.current) { widthRoRef.current.disconnect(); widthRoRef.current = null; }
    if (!node || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver((entries) => { const w = entries[0]?.contentRect?.width; if (w != null) setRootW(Math.round(w)); });
    ro.observe(node);
    widthRoRef.current = ro;
  }, []);
  useEffect(() => () => { widthRoRef.current?.disconnect(); }, []);
  const narrow = isSinglePane(narrowViewport, rootW);
  // One callback ref for every root variant: width (T1346) + the Auto-height measure.
  const rootCb = useCallback((node) => { widthRefCb(node); if (auto) autoRootRefCb(node); }, [auto, autoRootRefCb, widthRefCb]);
  useEffect(() => {
    if (narrow) return;
    if (tableId == null || selectedRowId != null || !visIds.length) return;
    setSelectedRowId(String(visIds[0]));
  }, [tableId, selectedRowId, visIds, narrow]);

  const handleSelect = useCallback((row) => {
    const rid = row?.Id ?? row?.id;
    if (rid != null) setSelectedRowId(String(rid));
  }, []);

  const handleRowsDeleted = useCallback((ids) => {
    setSelectedRowId((cur) => {
      if (cur == null) return cur;
      return (ids || []).some((id) => String(id) === String(cur)) ? null : cur;
    });
  }, []);

  // Airtable-feel switching: warm the record cache for the selection's
  // neighbours (same 400ms defer + 2-row budget as the standalone widget --
  // the record endpoint is heavy, a greedy burst can trip the backend).
  useEffect(() => {
    if (tableId == null || selectedRowId == null || !visIds.length) return;
    const t = setTimeout(() => {
      const idx = visIds.findIndex((id) => String(id) === String(selectedRowId));
      if (idx < 0) return;
      if (visIds[idx + 1] != null) prefetchRecord(tableId, visIds[idx + 1], pageId, wId);
      if (visIds[idx - 1] != null) prefetchRecord(tableId, visIds[idx - 1], pageId, wId);
    }, 400);
    return () => clearTimeout(t);
  }, [tableId, visIds, selectedRowId, pageId, wId]);

  // Master detail only makes sense scoped to a host record's link --
  // scopeRowIds is the prop only the linked plumbing passes. A hand-crafted
  // page envelope with this type gets a placeholder, not an unscoped table
  // dump of the target table.
  if (!Array.isArray(scopeRowIds)) {
    return (
      <div className="h-full flex flex-col items-center justify-center gap-1.5 text-fg-faint bg-surface rounded-xl">
        <Columns2 size={28} strokeWidth={1.5} />
        <p className="text-xs">Master detail is available on linked-records widgets</p>
      </div>
    );
  }

  // End-user view switcher (parity with every other renderer: ALWAYS the last
  // element, flush right -- T779). Bar only when there is something to switch.
  const switcherBar = (viewNav?.canSwitch && (viewNav?.availableViews?.length ?? 0) > 1) ? (
    <div data-toolbar className="flex items-center gap-2 px-2 py-1 border-b border-line shrink-0">
      <div className="flex-1" />
      <ViewSwitcher currentView={viewNav.currentView} availableViews={viewNav.availableViews} switchView={viewNav.switchView} />
    </div>
  ) : null;

  const list = (
    <ListView
      config={listConfig}
      actionWidgetId={wId}
      fullBleed
      scopeRowIds={scopeRowIds}
      parentCtx={parentCtx}
      onUnlinkRow={onUnlinkRow}
      onRowsCreated={onRowsCreated}
      selectedRowId={selectedRowId}
      onRecordSelect={handleSelect}
      onVisibleRowsChange={handleVisibleRows}
      onRowsDeleted={handleRowsDeleted}
    />
  );

  // Depth cap: inside another linked MD's pane the shell degrades to its
  // plain list, full width -- no pane, no provider, no recursion.
  if (depth >= 1) {
    return (
      <div className="h-full flex flex-col overflow-hidden bg-surface rounded-xl">
        {switcherBar}
        <div className="min-h-0 flex-1">{list}</div>
      </div>
    );
  }

  // T711: phone -- one pane at a time. The list is the first screen; picking a
  // row swaps in the record with a Back row. Auto mode keeps fitContent so the
  // host record layout still takes its height from the pane.
  if (narrow) {
    return (
      <div ref={rootCb} className={(auto ? '' : 'h-full ') + 'flex flex-col overflow-hidden bg-surface rounded-xl'}>
        {switcherBar}
        {selectedRowId == null ? (
          <div className={auto ? 'min-h-[240px]' : 'min-h-0 flex-1'}>{list}</div>
        ) : (
          <>
            <button type="button" onClick={() => setSelectedRowId(null)}
              className="shrink-0 flex items-center gap-1 h-11 px-3 text-sm text-fg-2 border-b border-line hover:bg-surface-2">
              <ChevronLeft size={16} /> Back to list
            </button>
            <div className={auto ? '' : 'min-h-0 flex-1'}>
              <LinkedMdDepthProvider value={depth + 1}>
                <RecordDetailPane
                  tableId={tableId}
                  rowId={selectedRowId}
                  pageId={pageId}
                  widgetId={wId}
                  recordLayoutId={config.recordLayoutId ?? null}
                  fitContent={auto}
                  noDesigner
                />
              </LinkedMdDepthProvider>
            </div>
          </>
        )}
      </div>
    );
  }

  // T961 clamp: a narrow cell never starves the detail pane. Shared by both
  // modes (and, in Auto, by the overlay + its width placeholder twin).
  const colStyle = { width: listWidth, minWidth: 200, maxWidth: '55%' };

  if (!auto) {
    return (
      <div ref={rootCb} className="h-full flex flex-col overflow-hidden bg-surface rounded-xl">
        {switcherBar}
        <div className="min-h-0 flex-1 flex overflow-hidden">
          <div className="shrink-0 h-full border-r border-line" style={colStyle}>
            {list}
          </div>
          <div className="flex-1 min-w-0 h-full">
            <LinkedMdDepthProvider value={depth + 1}>
              <RecordDetailPane
                tableId={tableId}
                rowId={selectedRowId}
                pageId={pageId}
                widgetId={wId}
                recordLayoutId={config.recordLayoutId ?? null}
                noDesigner
              />
            </LinkedMdDepthProvider>
          </div>
        </div>
      </div>
    );
  }

  // Auto: the ROW's height is driven ONLY by the right layout flowing at its
  // natural height (fitContent pane). The list is an ABSOLUTE overlay pinned
  // inset-y-0, so by construction it cannot feed back into the row height --
  // it fills whatever the layout dictates and scrolls inside; the aria-hidden
  // twin only reserves the column width so the pane's flex geometry stays
  // identical to Fixed. min-h keeps a usable list when the pane is a short
  // placeholder (empty selection / no layout picked).
  return (
    <div ref={rootCb} className="flex flex-col overflow-hidden bg-surface rounded-xl">
      {switcherBar}
      <div className="relative flex min-h-[240px]">
        <div className="shrink-0" style={colStyle} aria-hidden="true" />
        <div className="absolute inset-y-0 left-0 border-r border-line overflow-hidden" style={colStyle}>
          {list}
        </div>
        <div className="flex-1 min-w-0">
          <LinkedMdDepthProvider value={depth + 1}>
            <RecordDetailPane
              tableId={tableId}
              rowId={selectedRowId}
              pageId={pageId}
              widgetId={wId}
              recordLayoutId={config.recordLayoutId ?? null}
              fitContent
              noDesigner
            />
          </LinkedMdDepthProvider>
        </div>
      </div>
    </div>
  );
}
