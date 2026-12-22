// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pageActions.js
// Per-page action-button visibility (T113 S4b) + the active export target (T45).
// InterfacePage publishes the ACTIVE view's flags (allowCopyLink / allowPdf,
// default true) plus WHICH page/view is on screen; the page-level copy-link / PDF
// buttons subscribe and hide when a flag is off, and PdfButton reads pageId/viewId
// from here so the server renders the view the user is actually looking at -- not
// blindly the first one.
// T782: `allowPrint` is gone with PrintButton. The export button covers printing
// too (it opens the rendered PDF in a preview with Print and Save), so one flag --
// allowPdf -- decides whether a page has a document action at all.
// Reset on unmount / navigation so system pages fall back to shown.
// Mirrors the simple pub-sub store pattern (state/versionStatus.js etc.).
import { pdfFromView } from '../utils/pdfConfig';
let state = { allowCopyLink: true, allowPdf: true, pdf: pdfFromView(null), pageId: null, viewId: null };
const subs = new Set();

// The store publishes a NEW pdf object on every call, so identity comparison
// would defeat the no-op guard; compare what it holds instead.
function samePdf(a, b) {
  const x = a || {}, y = b || {};
  return x.enabled === y.enabled && x.orientation === y.orientation
    && x.colors === y.colors && x.header === y.header
    && x.title === y.title && x.filename === y.filename;
}

export function getPageActions() { return state; }

// T745: the breadcrumb the Topbar shows ("Prv / Panel Pracownika"). Kept beside the
// page actions rather than inside them because it is set by a DIFFERENT component
// (Topbar resolves it from the menu) and must not be clobbered by the view's own
// setPageActions call. The printout puts it in the running header, so a sheet of
// paper says where it came from -- "View 1" alone did not.
let _path = '';
export function setPagePath(p) { _path = (typeof p === 'string' ? p : '').trim(); }
export function getPagePath() { return _path; }

export function setPageActions(next) {
  // T755 S1: the PDF settings are resolved by ONE reader (utils/pdfConfig), so
  // this store speaks the canonical shape and the flat pdf* keys stop travelling
  // through it. pdfFromView accepts either -- callers may keep passing the view's
  // legacy keys until S2 switches the writes over.
  const pdf = pdfFromView(next);
  const norm = {
    allowCopyLink: next?.allowCopyLink !== false,
    allowPdf: pdf.enabled,
    pdf,
    pageId: next?.pageId ?? null,
    viewId: next?.viewId ?? null,
    // T746: the view's own name, so the printed path can end with it
    // ("Prv / Panel Pracownika / View 1") instead of stopping at the page.
    viewLabel: next?.viewLabel ?? null,
  };
  if (norm.allowCopyLink === state.allowCopyLink
      && samePdf(norm.pdf, state.pdf)
      && norm.pageId === state.pageId && norm.viewId === state.viewId) return;
  state = norm;
  subs.forEach(fn => { try { fn(state); } catch { /* ignore */ } });
}

export function resetPageActions() {
  setPageActions({ allowCopyLink: true, allowPdf: true, pageId: null, viewId: null });
}

