// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/stackLayout.js
// T39 S2: pure transform behind the narrow-viewport stack mode. Below the
// `md` breakpoint InterfaceCanvas renders the 24-col grid as ONE full-width
// column: items keep their designed reading order (y, then x -- ties on the
// same row resolve left-to-right; Array.prototype.sort is stable, so equal
// (y,x) pairs keep their stored order) and their designed h verbatim (T80
// height semantics untouched); only x/w/minW change and resize handles are
// dropped (stack mode is live-only, nothing is draggable there anyway).
// Import-free on purpose so the .cjs regression test extracts the real
// function (same pattern as utils/levelsChain.js).
export function stackLayout(layout, cols) {
  return layout
    .slice()
    .sort((a, b) => (a.y - b.y) || (a.x - b.x))
    .map(l => ({ ...l, x: 0, w: cols, minW: cols, resizeHandles: [] }));
}
