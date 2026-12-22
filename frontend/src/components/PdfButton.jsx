// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PdfButton.jsx
// Reusable "export PDF" action (promoted from the T45 placeable pdf action to a
// first-class page/section action -- decyzja the maintainer 2026-07-17). Page-scope by
// default (sectionId=null) -> the whole on-screen view; pass a sectionId to print
// JUST that section. Server-rendered from data via /api/pdf/page (generatePagePdf),
// same trust/data model as the T45 pdf action button: widgetStates carries each
// mounted widget's live query so the printout reflects the user's filters / sort /
// columns while the rows are re-fetched server-side (grids are virtualized).
// Print and PDF used to be SEPARATE actions -- Print = browser window.print()
// (PrintButton), this = server-rendered PDF. T782 merged them: PrintButton and its
// client-side print engine are gone, and this button now opens the rendered
// document in PdfPreviewModal, where Print and Save sit side by side. One
// renderer, one set of export settings, and the Print=off flags on widgets and
// sections are honoured by the only path left (pdf_render.widget_prints /
// header.print).
//
// T285: two fixes over the T261 original.
//   1. draft is threaded (isReadDraft()) -- this button reads the SAME page the
//      screen shows. Without it, Designer printed the LIVE namespace: stale layout
//      for published pages and a hard 404 ('Page not found') for pages that only
//      exist in draft. Matches the useActions kind='pdf' path, where the server
//      echoes scope.draft.
//   2. Toast feedback (same actions.* keys as useActions). The old comment claimed
//      downloadFileResponse shows its own failure toast -- it never did, it only
//      throws -- so every failure (incl. that 404) was swallowed silently and the
//      button appeared dead, which is invisible on mobile where the spinner is tiny.
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Printer, Loader } from 'lucide-react';
import { generateDrillPdf, generatePagePdf, generateRecordPdf, awaitRowWrites } from '../api/baserow';   // T1352
import PdfPreviewModal from './PdfPreviewModal';
import { snapshotPrintStates } from '../state/printRegistry';
import { getPageActions, getPagePath } from '../state/pageActions';
import { isReadDraft } from '../state/interfaceView';
import { showToast, showLoadingToast, dismissToast } from '../utils/toast';

export default function PdfButton({
  sectionId = null,           // null = whole page/view; else scope to one section
  size = 14,
  className = '',
  title = 'Export PDF',
  // T741 S2: record mode. Given a record (tableId + rowId), the very same icon
  // prints THAT record through /api/pdf/record instead of the page route -- the
  // section's own settings travel with it, because a per-section export is
  // configured on the section, not on a button carrying an action.
  record = null,              // {tableId, rowId, layoutId?, viewId?}
  // T797: drill mode. The spawning stat/chart widget + the drill list as ONE
  // document through /api/pdf/drill. tableKey = the drill grid's print-registry
  // key (String(tableId): ListPanel's grid registers without a widget id).
  drill = null,               // {widgetId, tableKey}
  includeHeader = null,       // record mode only; null = server default
  orientation = null,         // null = inherit the page's action settings
  colors = null,
  docTitle = null,            // section name -> file name
  // T763: the display names {section} / {view} resolve to. Sent alongside the
  // template so the server can render them; they carry no data access -- every
  // token that touches ROW data is resolved server-side from the fetched row.
  sectionName = null,
}) {
  const [busy, setBusy] = useState(false);
  // T782: the rendered document, held until the user closes the preview.
  const [preview, setPreview] = useState(null);   // {blob, filename} | null
  const { t } = useTranslation('common');

  const run = async () => {
    if (busy) return;
    setBusy(true);
    const tId = showLoadingToast(t('actions.pdfWorking'));
    // T748: read once -- BOTH routes need the page path and the active view's name
    // for the printed breadcrumb. A record modal is opened FROM a view, so its
    // sheets belong to that view exactly like a page's do.
    const pa = getPageActions();
    // T1352: every print route below asks the SERVER to read rows back, so it must
    // not start while an optimistic edit is still on the wire -- otherwise the
    // document renders the pre-edit row. Fail-open after 5 s (see awaitRowWrites).
    await awaitRowWrites();
    try {
      if (drill?.widgetId != null) {
        const file = await generateDrillPdf({
          pageId: pa.pageId || null,
          widgetId: drill.widgetId,
          tableKey: drill.tableKey ?? null,
          orientation: orientation || 'auto',
          title: null,
          filename: docTitle || null,
          names: { section: sectionName || null, view: pa.viewLabel || null },   // T825: same contract as the other two routes
          colors: colors !== false,
          widgetStates: snapshotPrintStates(),
          draft: isReadDraft(),
          // Same LOCATION-only rule as the record branch (T745/T748): the widget's
          // own name becomes the doc title server-side; the crumb just says where.
          breadcrumb: [getPagePath(), pa.viewLabel].filter(Boolean).join(' / ') || null,
          preview: true,
        });
        dismissToast(tId);
        if (file) setPreview(file);
        return;
      }
      if (record?.tableId != null && record?.rowId != null) {
        const file = await generateRecordPdf({
          tableId: record.tableId,
          rowId: record.rowId,
          layoutId: record.layoutId ?? null,
          viewId: record.viewId ?? null,   // T684: print the tab on screen, as a page prints its view
          sectionId: sectionId || null,
          orientation: orientation || 'auto',
          // T741: the section's name names the FILE, not the document. The printout
          // must read like the full export -- record title, header block, then the
          // section with its own heading in its normal place -- so the document
          // title stays the default (the record's name) and the section heading is
          // no longer promoted to <h1> above the header.
          // T763: no document title any more -- the file name IS the title a
          // viewer shows (T736 stamps it). Sending a stored one kept an old test
          // title alive after its input was removed, so a master-detail export
          // came out as "www_test_2026_..." with the field left empty.
          title: null,
          filename: docTitle || null,
          names: { section: sectionName || null, view: getPageActions().viewLabel || null },
          colors: colors !== false,
          widgetStates: snapshotPrintStates(),
          draft: isReadDraft(),
          includeHeader,
          // T745/T748: the LOCATION only -- "Prv / Panel Pracownika / View 1".
          // The last segments (the record's own name, then the printed section)
          // are appended SERVER-side, because only the server knows the row's
          // title field. Sending the section here instead, as T745 did, cost the
          // sheet both the view name and the record name: the crumb REPLACES the
          // document title in the running header, so "whose timesheet is this?"
          // had no answer left on paper. Display-only.
          breadcrumb: [getPagePath(), pa.viewLabel].filter(Boolean).join(' / ') || null,
          preview: true,          // T782: hand back the bytes, don't save them
        });
        dismissToast(tId);
        // No success toast any more: the preview opening IS the confirmation, and
        // a toast over it just covers the document. `file` is null only when the
        // session expired mid-render (readFileResponse already redirected).
        if (file) setPreview(file);
        return;
      }
      const file = await generatePagePdf({
        pageId: pa.pageId || null,
        viewId: pa.viewId || null,
        sectionId: sectionId || null,
        orientation: orientation || pa.pdf?.orientation || 'auto',
        title: null,                      // T763: see the record branch above
        filename: docTitle || pa.pdf?.filename || null,    // …the section names the file
        names: { section: sectionName || null, view: pa.viewLabel || null },   // T763
        colors: colors != null ? colors !== false : pa.pdf?.colors !== false,
        widgetStates: snapshotPrintStates(),
        draft: isReadDraft(),   // T285: print what is on screen, not blindly live
        breadcrumb: [getPagePath(), pa.viewLabel, docTitle].filter(Boolean).join(' / ') || null,   // T745/T746
        preview: true,          // T782
      });
      dismissToast(tId);
      if (file) setPreview(file);
    } catch (err) {
      dismissToast(tId);
      showToast(err?.message || t('actions.failed'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button onClick={run} disabled={busy} title={title} className={className}>
        {busy ? <Loader size={size} className="animate-spin" /> : <Printer size={size} />}
      </button>
      {preview && (
        <PdfPreviewModal blob={preview.blob} filename={preview.filename}
          onClose={() => setPreview(null)} />
      )}
    </>
  );
}
