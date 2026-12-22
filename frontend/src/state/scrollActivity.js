// SPDX-License-Identifier: AGPL-3.0-or-later
// state/scrollActivity.js
// T991: a scroll is not an intent to open anything.
//
// The picker warms its index on hover with a 180ms dwell (T154), which filters
// out a mouse SWEEPING across rows. It cannot filter out the opposite gesture:
// with the cursor parked over a linked column and the wheel turning, the rows
// travel UNDER the pointer, so each one gets a real mouseenter and sits there
// long enough to out-wait the dwell. Every row scrolled past then warmed itself.
//
// Scroll events do not bubble, but they are visible to an ancestor during the
// CAPTURE phase -- so one passive listener on window sees the grid body, the
// page, and every virtualised list, without any of them having to opt in.
let _lastScrollTs = 0;

if (typeof window !== 'undefined') {
  window.addEventListener(
    'scroll',
    () => { _lastScrollTs = Date.now(); },
    { capture: true, passive: true },
  );
}

// Long enough to cover the gap between two wheel notches, short enough that a
// deliberate hover right after stopping still warms the picker.
export const SCROLL_QUIET_MS = 250;

export function isScrolling(quietMs = SCROLL_QUIET_MS) {
  return Date.now() - _lastScrollTs < quietMs;
}
