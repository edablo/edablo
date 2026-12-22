// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/cellSelectionGeometry.js
// Pure viewport geometry for the cell-selection subsystem (extracted from
// useCellSelection.js under T1291, when that file crossed its size cap).
//
// Everything here is a module-level pure function of (element, coordinates):
// none of it reads the hook's closure, which is exactly why this was the seam
// worth cutting — the extraction needed no parameters threaded through it.
// Two groups: the drag auto-scroll ramp, and "scroll the smallest amount that
// brings a cell into view".

// ——— Drag auto-scroll tuning (T988 S1) ———————————————————————
// Band inside the viewport where a drag starts scrolling, and the px/frame speed
// it ramps between once armed.
export const DRAG_EDGE_PX   = 48;
export const DRAG_SPEED_MIN = 3;
export const DRAG_SPEED_MAX = 26;

// Overshoot -> px/frame. `over` is 0 at the band's inner lip, DRAG_EDGE_PX at the
// viewport edge and keeps growing once the pointer leaves the window entirely, so
// "just past the last row" creeps and "shoved to the bottom of the screen" flies.
export const _dragSpeed = over => {
  const t = Math.min(1, Math.max(0, over) / (DRAG_EDGE_PX * 2));
  return DRAG_SPEED_MIN + (DRAG_SPEED_MAX - DRAG_SPEED_MIN) * t * t;
};

// The element that actually scrolls on `axis`: the grid viewport when it has room,
// otherwise the nearest scrollable ancestor — a widget in auto-height mode grows to
// fit its rows and lets the PAGE scroll, so the viewport itself has nothing to give.
export const _scrollerFor = (el, axis) => {
  let n = el;
  while (n && n !== document.body && n !== document.documentElement) {
    const st = window.getComputedStyle(n);
    const ov = axis === 'y' ? st.overflowY : st.overflowX;
    const room = axis === 'y' ? n.scrollHeight - n.clientHeight : n.scrollWidth - n.clientWidth;
    if ((ov === 'auto' || ov === 'scroll') && room > 1) return n;
    n = n.parentElement;
  }
  return null;
};

// Distance from the viewport's left edge to the end of the pinned (sticky) block:
// the lead cell plus every frozen column. They paint OVER the scroll content, so a
// cell scrolled to `left: 0` would sit underneath them. Same measurement useScrollZones
// makes for its edge zones, duplicated rather than shared because that hook owns a
// different element ref and this one runs on keystrokes, not on hover.
export const _stickyLeft = (host, fallbackLeft) => {
  const hr = host.querySelector('thead tr');
  if (!hr) return fallbackLeft;
  let edge = fallbackLeft;
  for (const th of hr.children) {
    if (th.style.position !== 'sticky') break;   // the sticky block is a leading run
    edge = th.getBoundingClientRect().right;
  }
  return edge;
};

// Scroll the SMALLEST amount that brings a cell fully into view, keeping it clear of
// the sticky header and the frozen columns. scrollIntoView({block:'nearest'}) would
// happily park the cell underneath both. A no-op when the target is not mounted:
// arrows only ever step one cell from a visible one, so the row is inside the
// virtualizer's overscan — only a >40-column table (where columns virtualize too)
// can step onto an unmounted cell, and there the next keystroke picks it up.
export const _ensureVisible = (host, ri, ci) => {
  if (!host) return;
  const td = host.querySelector('td[data-ri="' + ri + '"][data-ci="' + ci + '"]');
  if (!td) return;
  const r = host.getBoundingClientRect();
  const c = td.getBoundingClientRect();
  const headH = host.querySelector('thead')?.getBoundingClientRect().height ?? 0;
  const sbW = host.offsetWidth  - host.clientWidth;   // vertical scrollbar gutter
  const sbH = host.offsetHeight - host.clientHeight;  // horizontal scrollbar gutter
  const top = r.top + headH, bottom = r.bottom - sbH;
  if (c.bottom > bottom)   host.scrollTop += c.bottom - bottom;
  else if (c.top < top)    host.scrollTop -= top - c.top;
  if (td.style.position === 'sticky') return;         // frozen column: always visible
  const left = _stickyLeft(host, r.left), right = r.right - sbW;
  if (c.right > right)     host.scrollLeft += c.right - right;
  else if (c.left < left)  host.scrollLeft -= left - c.left;
};
