// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/fieldClipboard.js
// copyFieldToClipboard — hover Copy button (FieldWidget, RecordDetailDrawer).
// T1987: a URL field also writes text/html with a bare <a href> (no panel
// styles), so a paste into a mail client gives a clickable link; text/plain
// stays the URL itself. Everything else, or a browser without ClipboardItem,
// falls back to writeText as before. Resolves on success.
import { fieldToClipboardText } from '../components/FieldDisplay';

const escHtml = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

export function copyFieldToClipboard(field, value) {
  const clip = typeof navigator !== 'undefined' ? navigator.clipboard : null;
  if (!clip) return Promise.reject(new Error('clipboard unavailable'));
  const text = fieldToClipboardText(field, value);
  const isUrl = field?.uidt === 'URL' && /^https?:\/\//i.test(text.trim());
  if (isUrl && typeof ClipboardItem !== 'undefined' && clip.write) {
    const url = text.trim();
    const label = field.linkReplacementText || url;
    const html = `<a href="${escHtml(url)}">${escHtml(label)}</a>`;
    const item = new ClipboardItem({
      'text/html': new Blob([html], { type: 'text/html' }),
      'text/plain': new Blob([url], { type: 'text/plain' }),
    });
    return clip.write([item]).catch(() => clip.writeText(text));
  }
  return clip.writeText(text);
}
