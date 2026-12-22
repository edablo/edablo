// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pdfText.js -- T2491: the text half of the PDF viewer (components/PdfViewer.jsx).
const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ESC[c]);

/** HTML of one text item with the matches of `query` marked. The RAW text is split and
 *  each part escaped after that: escaping first let a search for "amp" or "lt" cut the
 *  entities apart. */
export function markMatches(text, query) {
  const s = String(text || '');
  if (!query) return escapeHtml(s);
  const re = new RegExp('(' + query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + ')', 'gi');
  return s.split(re)   // one capture group: the odd parts are the matches
    .map((part, i) => (i % 2 ? '<mark class="pdfhl">' + escapeHtml(part) + '</mark>' : escapeHtml(part)))
    .join('');
}

/** Pages whose text holds `query`: [{ page, count, snip }], in page order. */
export function findInPages(pagesText, query) {
  if (!query) return [];
  const q = query.toLowerCase();
  const out = [];
  Object.entries(pagesText).forEach(([p, txt]) => {
    const lc = txt.toLowerCase();
    let idx = lc.indexOf(q); let count = 0; let firstAt = -1;
    while (idx !== -1) { count += 1; if (firstAt < 0) firstAt = idx; idx = lc.indexOf(q, idx + q.length); }
    if (count) {
      const start = Math.max(0, firstAt - 24);
      const snip = (start > 0 ? '\u2026' : '') + txt.slice(start, firstAt + q.length + 24).trim() + '\u2026';
      out.push({ page: Number(p), count, snip });
    }
  });
  return out.sort((a, b) => a.page - b.page);
}
