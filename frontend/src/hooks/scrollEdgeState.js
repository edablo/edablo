// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1589: the arithmetic of "is there more in that direction", kept separate from
 * the DOM so it can be asserted without a browser.
 *
 * Why a module and not three inline comparisons: the widget that scrolls is not
 * the widget that decides. Matrix, Schedule and every table below `md` ask the
 * same question, and the interesting part is not the comparison -- it is the
 * TOLERANCE. `scrollLeft` is fractional on a scaled display, so at the true end
 * `scrollLeft + clientWidth` lands a fraction short of `scrollWidth` and a naive
 * `>=` leaves the hint painted forever on exactly the screens this ticket is
 * about (measured class of bug, not a hypothetical: devicePixelRatio 2.625 on
 * the phone in the ticket). One pixel of slack settles it, in one place.
 */

export const EDGE_EPSILON = 1;

/**
 * @param {{scrollLeft:number, scrollWidth:number, clientWidth:number}} m
 * @returns {{scrollable:boolean, atStart:boolean, atEnd:boolean}}
 */
export function edgeState(m, epsilon = EDGE_EPSILON) {
  const left = Number(m && m.scrollLeft) || 0;
  const total = Number(m && m.scrollWidth) || 0;
  const view = Number(m && m.clientWidth) || 0;
  // Not scrollable at all is its own answer, not "at both ends". A box with
  // nothing to reveal must show NO hint -- otherwise every table that happens
  // to fit gains a permanent smudge at its edge.
  const scrollable = total - view > epsilon;
  if (!scrollable) return { scrollable: false, atStart: true, atEnd: true };
  return {
    scrollable: true,
    atStart: left <= epsilon,
    atEnd: left + view >= total - epsilon,
  };
}
