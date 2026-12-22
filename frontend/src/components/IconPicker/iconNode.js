// SPDX-License-Identifier: AGPL-3.0-or-later
// IconPicker/iconNode.js -- T2250 round 4: a lucide icon as DATA for paper.
// The PDF is painted on the server (backend/pdf_*.py), which has no lucide, so the
// browser hands over the icon's drawing: [[tag, {attr: value}], ...] -- the children of
// the <svg> lucide rendered (24x24 viewBox, stroke = currentColor). The server rebuilds the
// <svg> from a whitelist of tags and attributes (pdf_prodtree._icon_svg), so no markup
// travels.
// The drawing is READ from an icon already in the page (`[data-pt-mark-icon="<id>"] svg`;
// the production tree keeps a hidden set of its operations' icons for this), never rendered
// here: createRoot + flushSync renders nothing while React is busy -- silently in a
// production build, 6 of 10 icons empty on beta -- and react-dom/server would add 187 kB to
// the bundle every page loads. A miss is never cached.
const cache = new Map();

export function iconNodeOf(id) {
  if (!id || typeof document === 'undefined') return null;
  if (cache.has(id)) return cache.get(id);
  const svg = [...document.querySelectorAll('[data-pt-mark-icon] svg')]
    .find(el => el.closest('[data-pt-mark-icon]').getAttribute('data-pt-mark-icon') === id);
  if (!svg) return null;
  const node = [...svg.children].map(el => [el.tagName.toLowerCase(), Object.fromEntries([...el.attributes].map(a => [a.name, a.value]))]);
  if (node.length) cache.set(id, node);
  return node.length ? node : null;
}
