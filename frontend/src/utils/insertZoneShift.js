// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/insertZoneShift.js
// T2507: the "+" zone between two rows is 48 px wide, stands in the middle and is
// invisible until the pointer is on it. A widget that ends near the middle (a
// half-width field) has its lower right corner, the resize handle, under that zone,
// so a pull there selected text. Answer: how far right the zone has to move so that
// it starts beside the corner; 0 = it is not in the way.
export const ZONE_W = 48;
const HANDLE = 16;   // .react-resizable-handle-se in canvasHelpers.js
const GAP = 4;

export default function insertZoneShift(layout, y, { width, cols, margin, sidePad = 0 }) {
  if (!width) return 0;
  const colW = (width - 2 * sidePad - margin * (cols - 1)) / cols;
  const centre = width / 2;
  let shift = 0;
  const rights = layout.filter(l => l.y + l.h === y)
    .map(l => sidePad + (l.x + l.w) * (colW + margin) - margin).sort((a, b) => a - b);
  for (const right of rights) {
    const from = centre + shift - ZONE_W / 2;
    if (right > from && right - HANDLE < from + ZONE_W) shift = right + GAP + ZONE_W / 2 - centre;
  }
  return Math.round(shift);
}
