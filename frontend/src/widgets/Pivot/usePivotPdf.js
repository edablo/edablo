// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Pivot/usePivotPdf.js -- the pivot's widget-scope PDF export (T1986).
// Extracted from PivotWidget: a real seam, it reads only values defined above it
// in the component (pageId, widget id, the resolved pdf config, the title and the
// print-state getter) and nothing the render defines below. Mirrors the PDF half
// of components/table/useTableViewExport.js, so both widgets print the same way.
//
// S12: the export goes through the SHARED Chromium renderer
// (generateWidgetPdf -> /api/pdf/widget), the same paint as a page print.
// T1986: the pivot was the last print path still saving straight to disk -- every
// other one (PdfButton, the Table widget) opens PdfPreviewModal first, where Print
// and Save sit side by side (T782). The widget's own PDF settings travel too,
// exactly as useTableViewExport sends them; before T1986 the designer's file name /
// orientation / title for a pivot were never sent.
import { useState } from 'react';
import { generateWidgetPdf } from '../../api/baserow';
import { isReadDraft } from '../../state/interfaceView';
import { getPageActions, getPagePath } from '../../state/pageActions';
import { showToast, showLoadingToast, dismissToast } from '../../utils/toast';

export function usePivotPdf({ pageId, wid, pdfCfg, title, printStateRef }) {
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfPreview, setPdfPreview] = useState(null);   // {blob, filename} | null

  const doPdf = async () => {
    if (pdfBusy || !wid) return;
    // T1275: say WHY when the export cannot even be attempted. Without both halves
    // the server cannot resolve the widget and can only refuse -- the same guard
    // useTableViewExport already carries, and the same reason: a request fired
    // without them comes back as a 4xx nobody sees.
    if (!pageId) { showToast('This view cannot be exported on its own'); return; }
    setPdfBusy(true);
    const tId = showLoadingToast('Preparing PDF\u2026');
    try {
      const states = {};
      const st = printStateRef.current && printStateRef.current();
      if (st) states[wid] = st;
      const pa = getPageActions();
      const file = await generateWidgetPdf({
        pageId,
        widgetId: wid,
        orientation: pdfCfg.orientation || 'auto',
        title: pdfCfg.title || null,
        filename: pdfCfg.filename || null,
        names: { section: null, view: pa.viewLabel || null, widget: title || null },   // T825
        colors: pdfCfg.colors !== false,
        widgetStates: states,
        draft: isReadDraft(),
        breadcrumb: [getPagePath(), pa.viewLabel].filter(Boolean).join(' / ') || null,
        preview: true,
      });
      dismissToast(tId);
      if (file) setPdfPreview(file);
    } catch (e) {
      // T1275: NOT swallowed any more. The bare catch here is precisely how a
      // 404 from the record surface read on screen as "I press it and nothing
      // happens" (the maintainer, 2026-08-30) -- the same failure PdfButton's T285 note
      // records, repeated in a second place. Surface the server's own detail.
      dismissToast(tId);
      showToast(e?.message ? ('PDF failed: ' + e.message) : 'PDF failed');
    } finally {
      setPdfBusy(false);
    }
  };

  return { pdfBusy, doPdf, pdfPreview, closePdfPreview: () => setPdfPreview(null) };
}
