// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useTableViewExport.js — export + page-PDF print state (T216,
// S7 finish — extracted verbatim from TableGrid). Owns exportBusy, the
// buildViewPayload builder (WHAT THE USER IS LOOKING AT, as a payload), the
// always-current viewPayloadRef, the T45 print-registry effect and the T27
// handleExport. buildViewPayload reads the table instance via tableInstRef —
// only ever called post-render (user click / print-registry getter), so the
// ref is always populated.
import { useState, useRef, useEffect } from 'react';
import { exportTableView, generateWidgetPdf } from '../../api/baserow';
import { registerPrintState, snapshotPrintStates } from '../../state/printRegistry';   // T45: publish this grid's view state for the page PDF
import { getPageActions, getPagePath } from '../../state/pageActions';                 // T839: breadcrumb + {view} for the widget PDF
import { isReadDraft } from '../../state/interfaceView';
import { printableColorRules } from '../../utils/printState';     // T288: colour rules on paper
import { showToast, showLoadingToast, dismissToast } from '../../utils/toast';

export function useTableViewExport({
  visibleCols, getLabel, activeGrouping, aggSelections,
  internalSearch, globalFilter, sorting,
  tableId, pageId, actionWidgetId, widgetId,
  effectiveFilters, scopeRowIds,
  showLeadCol, leadColMode, tableInstRef,
  hierarchy = null, treeCtl = null,  // T2151: parent/child tree, walked server-side by export_tree.py
  treeFamilyBase = null,            // T2274: string = keep the family; the WHERE the ancestors are read under
  colorRules,                       // T288: the grid's colour rules, print-serialized below
  widgetColConfig,                  // T799: per-column display props (attachment mode)
  pdfCfg = null,                    // T839: this widget's resolved pdf settings (pdfFromWidget)
  exportFilename = '',              // T839: CSV/XLSX file-name template (same tokens as the PDF one)
  widgetName = '',                  // T839: what {widget} resolves to
}) {
  // ── Export (T27) — CSV / XLSX / PDF of the current view ──────────────────────
  // Server-side for every format (single source = get_table_data: same field
  // resolution + role-strip as the grid; covers ALL filtered rows, not just the
  // loaded page). We send the visible columns (ordered, on-screen labels) + the
  // grid's effectiveFilters; the server recomputes and streams the file back.
  const [exportBusy, setExportBusy] = useState(false);

  // WHAT THE USER IS LOOKING AT, as a payload: visible columns (ordered, with their
  // on-screen labels), the grid's effectiveFilters, the active grouping + footer
  // aggregations, the live search + sort, and the exact rendered row order. The rows
  // themselves are NOT in here -- the server re-fetches them all (the grid is
  // virtualized and only holds a window). One builder, two consumers: the file export
  // (T27) and the page PDF (T45, via the print registry below).
  const buildViewPayload = () => {
    // T774: each column carries the width the user is LOOKING AT. Read from the live
    // TanStack instance -- getSize() already collapses the dev default, the per-
    // representation LS override (T257) and any in-session drag-resize into one
    // number; the config alone would miss the last of those. OPTIONAL by design: a
    // host without a table instance simply omits it and both PDF renderers fall back
    // to the equal split they did before.
    const inst = tableInstRef.current;
    const cols = (visibleCols || [])
      .filter(c => c && c.id)
      .map(c => {
        const base = { fieldId: c.id, header: getLabel(c.id) };
        // T799: an attachment column switched to list mode shows file NAMES in the
        // cell, so the page PDF must print names too instead of the thumbnails it
        // prints by default. Same key EditableCell reads; only the non-default value
        // travels, so the payload stays as small as it was.
        const adm = widgetColConfig?.columns?.[c.id]?.attachmentDisplayMode;
        if (adm === 'list') base.attachmentDisplayMode = 'list';
        const w = Math.round(Number(inst?.getColumn?.(c.id)?.getSize?.()) || 0);
        return w > 0 ? { ...base, width: w } : base;
      });
    const groupBy = (activeGrouping || []).map(g => ({ fieldId: g.fieldId, desc: !!g.desc }));
    const aggregations = Object.entries(aggSelections || {})
      .filter(([, t]) => t && t !== 'none')
      .map(([fieldId, aggType]) => ({ fieldId, aggType }));
    const search = (internalSearch || globalFilter || '');
    const sort = (sorting || []).map(s => ({ fieldId: s.id, desc: !!s.desc }));
    const rowOrder = ((treeCtl && treeCtl.shownRows) || tableInstRef.current?.getRowModel?.().rows || []).map(r => r?.original?.Id).filter(v => v != null);   // T2274: tree = what it shows
    return {
      tableId,
      pageId,
      widgetId: actionWidgetId || widgetId,
      filters: effectiveFilters || '',
      scopeRowIds,   // embedded linked-records grid -> only the host record's links
      columns: cols,
      groupBy,
      aggregations,
      search,
      sort,
      rowOrder,
      rowNumbers: showLeadCol ? (leadColMode === 'rowid' ? 'id' : 'index') : 'none',
      // treeCtl is null while grouping wins, and then the export must not build a tree either.
      ...(treeCtl && hierarchy?.parentFieldId
        ? { hierarchy: { parentFieldId: hierarchy.parentFieldId, lead: treeCtl.lead, open: treeCtl.openIds,
          ...(treeFamilyBase != null ? { family: true, baseFilters: treeFamilyBase } : {}) } } : {}),
      // T288: colour rules travel print-ready (rule conditions as backend filter
      // JSON + fromField channel ids); harmless extra key for the file export.
      colorRules: printableColorRules(colorRules),
      // T803: the server has no browser, so it cannot know which hour the user is
      // reading. Ship this grid's zone and the PDF prints the SAME clock time the
      // cell shows; a field with date_force_timezone still overrides it, exactly as
      // fmtDateTimeCell does on screen. CSV/XLSX ignore the key (they keep ISO).
      tz: (() => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch { return ''; } })(),
    };
  };
  // Kept in a ref so the print registry's getter always sees the CURRENT filters /
  // sort / search (a closure captured at registration time would freeze them).
  const viewPayloadRef = useRef(buildViewPayload);
  viewPayloadRef.current = buildViewPayload;

  // T45: publish this grid's view state so a page/section PDF can reproduce exactly
  // what is on screen -- without a DOM capture, which virtualization would gut.
  useEffect(() => {
    const wid = actionWidgetId || widgetId;
    if (!wid) return undefined;
    return registerPrintState(wid, () => ({ kind: 'view', viewType: 'table', ...viewPayloadRef.current() }));
  }, [actionWidgetId, widgetId]);

  const handleExport = async (fmt) => {
    if (exportBusy) return;
    const payload = buildViewPayload();
    if (!payload.columns.length) { showToast('Nothing to export — no visible columns'); return; }
    setExportBusy(true);
    const tId = showLoadingToast('Exporting ' + fmt.toUpperCase() + '…');
    try {
      // T839: the designer's file-name template travels and is resolved SERVER-side,
      // by the same engine the PDF routes use -- so one vocabulary, and a token that
      // resolves to nothing disappears with its separator instead of being echoed
      // raw into a customer's Downloads folder. `names` must be listed here: the
      // server has no other source for {view} / {widget} (T825, same trap).
      const pa = getPageActions();
      await exportTableView({
        ...payload,
        format: fmt,
        filename: exportFilename || null,
        names: { view: pa.viewLabel || null, widget: widgetName || null },
        // T882: the same namespace signal handlePdfExport already sends -- the
        // export gate resolves this widget in the page config, and in Designer /
        // View-As that config only exists in the draft until Publish.
        draft: isReadDraft(),
      });
      dismissToast(tId);
      showToast(fmt.toUpperCase() + ' export ready', 'success');
    } catch (e) {
      dismissToast(tId);
      showToast(e?.message ? ('Export failed: ' + e.message) : 'Export failed');
    } finally {
      setExportBusy(false);
    }
  };

  // ── Export PDF (T839) — the SAME renderer the page/section/record exports use ──
  // Deliberately not a third entry in the CSV/XLSX menu: this one opens a preview
  // instead of dropping a file, and it carries its own role gate. The widget's own
  // print state is already registered above, and snapshotPrintStates() hands the
  // server every mounted widget's query -- the route picks out this one.
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfPreview, setPdfPreview] = useState(null);   // {blob, filename} | null

  // T1530 S2: `labels` is a PRINT-TIME choice (the maintainer 2026-09-12), so it rides in
  // the widget's own print state rather than in a new body field -- the backend
  // already reads `state.labels` and needs no change. Merged over the snapshot,
  // never into the registry: the widget is still showing a table, and what it
  // publishes about itself must keep saying so.
  const handlePdfExport = async (labels = null) => {
    if (pdfBusy) return;
    const wid = actionWidgetId || widgetId;
    const pa = getPageActions();
    const pid = pageId || pa.pageId || null;
    // Without both halves the server cannot resolve the widget and would refuse
    // (T838). Say so here rather than firing a request that can only 403.
    if (!wid || !pid) { showToast('This view cannot be exported on its own'); return; }
    setPdfBusy(true);
    const tId = showLoadingToast('Preparing PDF…');
    try {
      const file = await generateWidgetPdf({
        pageId: pid,
        widgetId: wid,
        orientation: pdfCfg?.orientation || 'auto',
        title: pdfCfg?.title || null,
        filename: pdfCfg?.filename || null,
        // T825: `names` MUST travel -- {view} has no other source on the server.
        names: { section: null, view: pa.viewLabel || null, widget: widgetName || null },
        colors: pdfCfg?.colors !== false,
        widgetStates: (() => {
          const st = snapshotPrintStates();
          return (labels && labels.on && st[wid]) ? { ...st, [wid]: { ...st[wid], labels } } : st;
        })(),
        draft: isReadDraft(),
        breadcrumb: [getPagePath(), pa.viewLabel].filter(Boolean).join(' / ') || null,
        preview: true,
      });
      dismissToast(tId);
      setPdfPreview(file);
    } catch (e) {
      dismissToast(tId);
      showToast(e?.message ? ('PDF failed: ' + e.message) : 'PDF failed');
    } finally {
      setPdfBusy(false);
    }
  };

  return {
    exportBusy, handleExport,
    pdfBusy, handlePdfExport,
    pdfPreview, closePdfPreview: () => setPdfPreview(null),
  };
}
