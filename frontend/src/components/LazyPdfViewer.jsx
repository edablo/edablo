// SPDX-License-Identifier: AGPL-3.0-or-later
// components/LazyPdfViewer.jsx
// T1448: pdfjs-dist is 393 kB raw and it was in the critical path of EVERY page.
// The chain was entirely static: FieldDisplay -> AttachmentModal -> FilePreviewModal
// -> PdfViewer -> react-pdf. A page with no attachment field paid for a PDF reader
// before its first paint.
//
// Lazying FilePreviewModal alone would not have moved it: PdfPreviewModal imports
// PdfViewer too, and that one hangs off PdfButton in InterfacePage and ListPanel.
// BOTH importers have to come through here, which is why this file exists rather
// than a lazy() at one call site.
//
// lazyWithReload, not React.lazy (T1138): a deploy replaces dist wholesale, so the
// hashed chunk this import resolves to can vanish under an already-open tab.
import { Suspense } from 'react';
import lazyWithReload from '../utils/lazyWithReload';
import { ViewState } from '../components/WidgetStates';   // T1491: one empty/loading box, not twenty-two copies

const PdfViewerInner = lazyWithReload(() => import('./PdfViewer.jsx'), 'pdfviewer');

export default function LazyPdfViewer(props) {
  return (
    <Suspense fallback={<ViewState>Loading the PDF reader…</ViewState>}>
      <PdfViewerInner {...props} />
    </Suspense>
  );
}
