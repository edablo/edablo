// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/editorLink.js -- T2491: the "Insert link" button of the in-place editors
// (RichTextEditor, InlineMdInput). The typed address goes through safeHref; a refused
// one is not inserted and the person is told why. The link opens in a new tab.
import { safeHref, HREF_REFUSED_HINT } from './safeUrl';
import { showToast } from './toast';

const PREFILL = 'https://';

/** Ask for an address and link the selection. `exec(cmd, value)` is the editor's own
 *  execCommand wrapper, `changed()` reports the new content. */
export function askAndInsertLink(root, exec, changed) {
  const typed = window.prompt('URL:', PREFILL);
  if (!typed || typed.trim() === PREFILL) return;
  const url = safeHref(typed);
  if (!url) { showToast(HREF_REFUSED_HINT); return; }
  exec('createLink', url);
  root?.querySelectorAll('a[href]').forEach((a) => {
    if (a.getAttribute('href') !== url) return;
    a.setAttribute('target', '_blank');
    a.setAttribute('rel', 'noopener noreferrer');
  });
  changed();
}
