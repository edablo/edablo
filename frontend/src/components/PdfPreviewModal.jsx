// SPDX-License-Identifier: AGPL-3.0-or-later
// components/PdfPreviewModal.jsx
// T782: the export button no longer drops a file straight into Downloads -- it
// opens the rendered PDF HERE, and the user picks Print or Save from the viewer's
// own toolbar.
//
// Why this replaced the browser print: Print and "Export PDF" used to be two
// independent renderers of the same view. PrintButton (T113) carried a whole print
// engine in the client -- surface isolation, forced decoding of lazy images, width
// measurement + zoom auto-fit, an injected @page rule and ~90 lines of @media print
// -- while the PDF route rendered server-side from data (Chromium/Gotenberg) with
// roles, widgetStates, breadcrumbs and the pdfConfig settings. Two renderers meant
// every new widget had to be taught to print twice, and the CSS one always lagged:
// it knew nothing about sections or export settings. So the printer path was
// retired and its icon now shows THIS -- the same document the export produces,
// with the print dialog one click away.
//
// The "not printable" flags stay honoured, and now by the only renderer left:
// pdf_render.widget_prints() drops a widget with Print=off, and header.print=false
// drops a whole section, in both /api/pdf/page and /api/pdf/record.
//
// The viewer itself is PdfViewer (T165, react-pdf/pdf.js) -- the same component
// that previews attached PDFs, and it already owns both actions: printPdf() prints
// through a hidden iframe (with a window.open fallback for browsers that refuse to
// print a PDF in one) and downloadPdf() saves. Deliberately NOT duplicated in this
// header: one implementation, one place to fix.
//
// Shell = the house overlay pattern, not a centred lightbox: `fixed inset-0 flex
// justify-end` with a backdrop and a 75%-wide panel docked RIGHT, exactly like
// FilePreviewModal (the other PdfViewer host), RecordLayoutModal and the drill
// panel. Every surface in this app slides in from the right; a preview that
// floats in the middle reads as a different kind of object and breaks the spatial
// habit. Portalled to document.body because the button that opens it usually sits
// INSIDE the record drawer, which is width-constrained and overflow-hidden --
// rendered inline the preview would be clipped to the drawer.
//
// Props: blob {Blob}, filename {string}, onClose {fn}

import { useEffect, useMemo, useState } from 'react';
import portal from '../utils/portal';
import { X } from 'lucide-react';
import PdfViewer from './LazyPdfViewer.jsx';   // T1448: pdfjs loads when a PDF is opened, not on every page
import useEscapeKey from '../hooks/useEscapeKey';

export default function PdfPreviewModal({ blob: given, filename = 'document.pdf', onClose }) {
  // T2491: the address below opens in an iframe of our own origin (Print), so its type is
  // always PDF -- a body that is something else then fails to load instead of running.
  const blob = useMemo(() => (!given || given.type === 'application/pdf' ? given
    : new Blob([given], { type: 'application/pdf' })), [given]);
  useEscapeKey(onClose);

  // The object URL is the viewer's src AND what its Print/Save hand to the browser,
  // so it has to outlive the render and die exactly once, on close. (The download
  // path could revoke on a timer because the anchor click consumed it immediately;
  // here the user may sit on the preview for minutes before printing.)
  const [src, setSrc] = useState(null);
  useEffect(() => {
    if (!blob) return undefined;
    const url = URL.createObjectURL(blob);
    setSrc(url);
    return () => URL.revokeObjectURL(url);
  }, [blob]);

  return portal(
    <div className="fixed inset-0 z-[200] flex justify-end">
      <div className="absolute inset-0 bg-backdrop" onClick={onClose} />
      <div className="relative flex flex-col bg-popover w-full md:w-3/4" style={{ zIndex: 1 }}
        onClick={e => e.stopPropagation()}>
        <div className="flex items-center gap-2 px-4 py-2.5 border-b border-line shrink-0">
          <span className="text-sm font-semibold text-fg flex-1 min-w-0 truncate" title={filename}>{filename}</span>
          <button
            onClick={onClose}
            title="Close"
            aria-label="Close"
            className="shrink-0 p-1 rounded-lg text-fg-faint hover:text-fg hover:bg-canvas transition-colors"
          >
            <X size={16} />
          </button>
        </div>
        <div className="flex-1 min-h-0">
          {/* T1238: the viewer reads the blob directly (no fetch, no CSP);
              src stays for this modal's Print and Save. */}
          {src && <PdfViewer src={src} data={blob} fileName={filename} />}
        </div>
      </div>
    </div>,
    document.body
  );
}
