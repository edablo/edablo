// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * T1589: the "there is more that way" signal, as ONE element.
 *
 * Shape is the maintainer's (decision 2026-09-08): a gentle darkening at the edge that
 * disappears once that end is reached. It is painted as an OVERLAY, not as a
 * background on the scroller, because the scrolled content is not uniformly
 * transparent -- measured in TableGrid: ordinary cells inherit, but group-header
 * rows and frozen cells paint `var(--canvas)` opaquely, so a background-image
 * hint would show over some rows and hide behind others. An overlay is the only
 * version that looks the same over every row.
 *
 * Touch-only, under the two triggers the house already uses for this (T997): the
 * media query is honest on a phone and covers the first touch of a session,
 * `html[data-pointer]` corrects Chrome's "Desktop site" lie. A mouse user has a
 * scrollbar and needs no hint. Both live in index.css under `.edablo-scroll-edge`,
 * so widening this to the desktop later is a CSS edit in one file, not a sweep.
 *
 * Put it inside a `position: relative` ancestor that does NOT scroll -- a sibling
 * of the scroll box, never a child of it (a child would scroll away with the
 * content, which is the bug this replaces).
 */
export default function ScrollEdges({ edges }) {
  if (!edges || !edges.scrollable) return null;
  return (
    <>
      {!edges.atStart && <div className="edablo-scroll-edge edablo-scroll-edge-l" aria-hidden="true" />}
      {!edges.atEnd && <div className="edablo-scroll-edge edablo-scroll-edge-r" aria-hidden="true" />}
    </>
  );
}
