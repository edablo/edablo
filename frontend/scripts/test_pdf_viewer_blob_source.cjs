#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_pdf_viewer_blob_source.cjs
 * Guard: the PDF viewer must be handed the Blob, not its blob: URL — T1238.
 * Run: node frontend/scripts/test_pdf_viewer_blob_source.cjs   (plain node, no framework)
 *
 * A `blob:` string makes pdf.js FETCH the document, which goes through CSP
 * `connect-src` -- and that list carries no `blob:` (T1227/T1230). The day the
 * policy went from Report-Only to enforcing, every generated PDF turned into
 * "Failed to load PDF." while the backend kept answering 200 application/pdf.
 * Handed the Blob itself, react-pdf reads it through FileReader and makes no
 * request at all, so the policy never comes into it.
 *
 * The blob: URL is still needed and still correct for the two things CSP does
 * allow -- Print (an iframe, frame-src blob:) and Save (a download anchor) --
 * so this asserts WHICH path gets which, not that blob: URLs are gone.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs   = require('fs');
const path = require('path');
const SRC  = path.join(__dirname, '..', 'src');

let pass = 0, fail = 0;
const ok = (cond, msg) => { if (cond) pass++; else { fail++; console.error('FAIL: ' + msg); } };

const viewer = fs.readFileSync(path.join(SRC, 'components/PdfViewer.jsx'), 'utf8');
const modal  = fs.readFileSync(path.join(SRC, 'components/PdfPreviewModal.jsx'), 'utf8');

// The viewer takes the raw document and prefers it over the URL.
ok(/function PdfViewer\(\{[^}]*\bdata\b/.test(viewer),
   'PdfViewer must accept a `data` prop (the Blob) alongside `src`');
const fileProp = viewer.match(/const fileProp\s*=\s*useMemo\(\(\)\s*=>\s*([^,]+),\s*\[([^\]]*)\]/);
ok(!!fileProp, 'could not find the fileProp memo in PdfViewer -- did it change shape?');
if (fileProp) {
  ok(/\bdata\b\s*\?\?\s*\bsrc\b/.test(fileProp[1]),
     'fileProp must prefer `data` over `src` (`data ?? src`) -- handed a blob: string pdf.js '
     + 'fetches it and CSP connect-src blocks it; got: ' + fileProp[1].trim());
  ok(/\bdata\b/.test(fileProp[2]),
     '`data` must be in the memo deps, or a new document never reaches <Document>');
}
ok(/<Document\s+file=\{fileProp\}/.test(viewer),
   '<Document> must be fed fileProp, not src directly');

// The one host that owns a generated PDF hands over both: the blob to read, the URL to print/save.
ok(/<PdfViewer[^>]*\bdata=\{blob\}/.test(modal),
   'PdfPreviewModal must pass data={blob} -- without it the viewer falls back to the blob: URL');
ok(/<PdfViewer[^>]*\bsrc=\{src\}/.test(modal),
   'PdfPreviewModal must still pass src -- Print (iframe) and Save (anchor) use it');
ok(/createObjectURL/.test(modal),
   'the object URL is still expected here for Print/Save; if it went away, revisit both paths');

console.log((fail ? 'FAIL' : 'PASS') + ': ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
