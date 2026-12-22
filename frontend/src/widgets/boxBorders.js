// SPDX-License-Identifier: AGPL-3.0-or-later
/** Vertical borders (px) of every box between a widget's scroll zone and its grid cell (T2326).
 *
 *  The cell's height is the whole box, the content's height is not: the grid card (or the
 *  shared WidgetFrame around a chromeless one) draws 1px above and 1px below. Left out of the
 *  reported height, those 2px vanish in the round-up to the 14px grid pitch -- except at two
 *  remainders of 14, where the zone comes out 1-2px short and an Auto table grows a scrollbar.
 *  Measured rather than assumed, because which box carries the border depends on the frame. */
export function boxBordersPx(zone) {
  const cell = zone?.closest?.('[data-widget-id]');
  if (!cell) return 0;
  let px = 0;
  for (let el = zone.parentElement; el; el = el.parentElement) {
    px += Math.max(0, el.offsetHeight - el.clientHeight);
    if (el === cell) break;
  }
  return px;
}
