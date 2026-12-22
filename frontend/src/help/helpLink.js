// SPDX-License-Identifier: AGPL-3.0-or-later
// help/helpLink.js -- T2491: where a link inside a manual chapter leads.
import { safeHttpUrl } from '../utils/safeUrl';

/** { url } = leaves the panel, { path, anchor } = another chapter ('' = this one),
 *  null = nothing we open. */
export function helpLink(href) {
  const v = String(href || '').trim();
  const url = safeHttpUrl(v);
  if (url) return { url };
  const [path, anchor = ''] = v.split('#');
  if (!path) return { path: '', anchor };
  // The server knows chapters by name only (backend/manual.py page); this keeps the request clean.
  if (!/^[\w-]+(?:\/[\w-]+)*\.md$/.test(path)) return null;
  return { path, anchor };
}

/** The chapter on the documentation website, or '' when there is none. */
export function docsHref(url, anchor) {
  const base = safeHttpUrl(url);
  return base && anchor ? base + '#' + encodeURIComponent(anchor) : base;
}
