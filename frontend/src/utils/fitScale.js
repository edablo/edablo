// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/fitScale.js -- T2614: how much a one-line value has to shrink to lie inside its box.
// One rule for components/FitText.jsx (which paints it) and widgets/StatTile/useStatFit.js
// (which asks, before painting, how large the number would come out in a given layout).
// scrollWidth / offsetHeight of the line are layout sizes: a transform does not change them.
export function fitScale(box, line) {
  const w = line?.scrollWidth, h = line?.offsetHeight;
  if (!box?.clientWidth || !w || !h) return 1;
  // 2 px of slack in width, so the last glyph is not flush against the clipping edge.
  const byWidth = w > box.clientWidth - 2 ? (box.clientWidth - 2) / w : 1;
  const byHeight = h > box.clientHeight ? box.clientHeight / h : 1;
  return Math.max(0, Math.min(byWidth, byHeight));
}
