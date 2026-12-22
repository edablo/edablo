// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/actionResult.js -- T2328: hand an n8n action's result to the result window.
// The window (ActionResultDialog, mounted once in Layout) listens for
// `edablo:action-result`. A hook dispatches instead of importing the component, the
// same decoupling showToast uses.
//
// The workflow describes the window itself in `result.dialog`:
//   { title, lines: [text], tables: [{ title, columns: [text], rows: [[text]] }],
//     link: { label, url } }
// Everything is plain text. The shape is checked here, once, so the window never
// renders a value it did not expect: strings only, https links only, and bounded
// sizes, because the payload comes from a workflow, not from our own code.

const MAX_LINES = 50;
const MAX_TABLES = 10;
const MAX_COLS = 12;
const MAX_ROWS = 500;
const MAX_TEXT = 2000;

const text = (v) => (v == null ? '' : String(v)).slice(0, MAX_TEXT);
const httpsUrl = (v) => (typeof v === 'string' && /^https:\/\//i.test(v.trim()) ? v.trim() : '');

export function normalizeActionDialog(raw, { fallbackTitle = '', fallbackUrl = '' } = {}) {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const lines = (Array.isArray(raw.lines) ? raw.lines : [])
    .slice(0, MAX_LINES).map(text).filter(Boolean);
  const tables = (Array.isArray(raw.tables) ? raw.tables : [])
    .slice(0, MAX_TABLES)
    .filter((tb) => tb && typeof tb === 'object')
    .map((tb) => {
      const columns = (Array.isArray(tb.columns) ? tb.columns : []).slice(0, MAX_COLS).map(text);
      const rows = (Array.isArray(tb.rows) ? tb.rows : [])
        .slice(0, MAX_ROWS)
        .filter(Array.isArray)
        .map((r) => r.slice(0, MAX_COLS).map(text));
      return { title: text(tb.title), columns, rows };
    })
    .filter((tb) => tb.title || tb.rows.length);
  const linkRaw = raw.link && typeof raw.link === 'object' ? raw.link : null;
  const url = httpsUrl(linkRaw?.url) || httpsUrl(fallbackUrl);
  const link = url ? { url, label: text(linkRaw?.label) } : null;
  const title = text(raw.title) || text(fallbackTitle);
  if (!title && !lines.length && !tables.length && !link) return null;
  return { title, lines, tables, link };
}

// Returns true when a window was opened, so the caller can skip its own toast.
export function showActionResult(raw, opts) {
  const dialog = normalizeActionDialog(raw, opts);
  if (!dialog) return false;
  window.dispatchEvent(new CustomEvent('edablo:action-result', { detail: dialog }));
  return true;
}
