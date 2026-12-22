// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/touchUI.js -- T711
// "Is the user driving this with a finger?" for RENDER decisions (which
// affordance to show), never for gesture behaviour (see state/pointerModality.js
// for why that line exists). Same two signals as the CSS rules in index.css:
// the last real pointerdown reflected on <html data-pointer> wins because
// Chrome "Desktop site" lies to media queries; before any pointerdown the
// hover media query is the honest answer on a phone.
export function isTouchUI() {
  try {
    const dp = document.documentElement.dataset.pointer;
    if (dp === 'touch') return true;
    if (dp === 'fine') return false;
    return window.matchMedia('(hover: none)').matches;
  } catch {
    return false;
  }
}
