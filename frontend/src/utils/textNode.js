// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/textNode.js -- T2693: a library that reads a string as HTML (a Leaflet
// tooltip) is given an element instead, so that text stays text.
export function textNode(text) {
  const el = document.createElement('span');
  el.textContent = text;
  return el;
}
