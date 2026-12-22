// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/anchorVisible.js
// T1682: "is this element in the document" and "can the reader see it" are
// different questions, and the first-run tour was asking the first one while its
// steps mean the second.
//
// MEASURED FROM THE SOURCE (reported by session `glitchtip`, confirmed here):
//   Layout.jsx:110    kiosk hides the sidebar with CSS -- `hidden`, not unmounted,
//                     so `<nav data-app-sidebar>` is still in the DOM.
//   Layout.jsx:131    `{!kiosk.enabled && <Topbar/>}` genuinely unmounts, so the
//                     `[data-panel-mode]` step skips correctly.
//   PanelTour.jsx     the presence test was `document.querySelector(s.sel)`.
// Two steps, one flag, two different outcomes -- which is the tell that the defect
// is in the TEST rather than in the gating. Step 1 fired on a kiosk screen because
// its anchor existed and was invisible.
//
// WHY THIS AND NOT A KIOSK FLAG. Gating the tour on `kiosk.enabled` would close the
// kiosk case and leave the shape open: every surface that HIDES chrome instead of
// unmounting it has the same defect waiting -- print preview, an embedded page, a
// full-bleed record view. The narrow fix also puts the decision "may the tour run"
// in two places, and the second one drifts. The ticket says which question was
// answered, because "not in kiosk" and "only point at what the reader can see"
// close different sets of future bugs.
//
// WHY A BOUNDING RECT AND NOT `offsetParent !== null`: offsetParent is null for a
// `position: fixed` element even when it is plainly visible, and this panel's
// chrome is fixed. The rect is also the value the tour's positioner already reads
// (PanelTour.jsx: `el.getBoundingClientRect()`), so the test now agrees with the
// thing that consumes it -- a hidden anchor returns a zero rect, which is how the
// bubble ended up pinned to the top-left corner, anchored to nothing.
//
// Dependency-free on purpose, like utils/commandPalette.js: a `.cjs` gate has to be
// able to require it and hand it a stub, and a predicate that can only be tested
// through a browser is a predicate nobody tests.

/** True when `el` occupies space a reader could look at. */
export function anchorVisible(el) {
  if (!el || typeof el.getBoundingClientRect !== 'function') return false;
  const r = el.getBoundingClientRect();
  // `display:none` gives 0x0 in every engine we ship to. Width AND height, not
  // either: a zero-height strip with width is still nothing to point a bubble at.
  return !!r && r.width > 0 && r.height > 0;
}

/** A step's anchors, as a list: `sel` may name one selector or several. */
export function anchorSelectors(step) {
  const s = step && step.sel;
  return Array.isArray(s) ? s : (s ? [s] : []);
}

/** The steps whose anchors are present AND visible, in the order given, each with
 *  `sel` narrowed to the anchor that actually answered -- the caller positions the
 *  bubble from it, so it must be the resolved one, not the list.
 *  `find` is injected so this stays testable without a document.
 *
 *  T1740: several anchors per step, because one of them ("From template") lives
 *  INSIDE the Sidebar Setup modal while the tour runs with that modal CLOSED. A
 *  step whose only anchor is behind a modal does not misfire -- it waits for ever,
 *  which looks exactly like a tour that is finished. The fallback anchor is the
 *  control that OPENS the modal, so the bubble points at a real way in. */
export function visibleSteps(steps, find) {
  const q = typeof find === 'function'
    ? find
    : (sel) => (typeof document === 'undefined' ? null : document.querySelector(sel));
  const out = [];
  for (const s of (Array.isArray(steps) ? steps : [])) {
    const hit = anchorSelectors(s).find(sel => anchorVisible(q(sel)));
    if (hit) out.push(hit === s.sel ? s : { ...s, sel: hit });
  }
  return out;
}

/** Where the bubble goes, from the anchor's rectangle. Below the anchor when there
 *  is room; otherwise BESIDE it, top-aligned; otherwise above. T1885: the old rule
 *  was "below, clamped to the screen", and for a full-height anchor -- the sidebar,
 *  the very first bubble most owners see -- the clamp parked the bubble ON TOP of
 *  the anchor at the bottom-left corner, pointing at nothing in particular. That
 *  is the misalignment the tester reported. Pure and dependency-free like the rest of this file, so
 *  test_tour_anchor.cjs can load and call it. */
export const BUBBLE_W = 300;   // PanelTour renders the bubble at w-[300px]
export const BUBBLE_H = 170;   // its usual height; only used to keep it on screen
export const GAP = 8;
export const EDGE = 12;
export function placeBubble(r, vw, vh) {
  const clampL = (x) => Math.max(EDGE, Math.min(x, vw - BUBBLE_W - EDGE));
  const clampT = (y) => Math.max(EDGE, Math.min(y, vh - BUBBLE_H - EDGE));
  if (r.bottom + GAP + BUBBLE_H + EDGE <= vh) return { top: r.bottom + GAP, left: clampL(r.left) };
  if (r.right + GAP + BUBBLE_W + EDGE <= vw)  return { top: clampT(r.top), left: r.right + GAP };
  if (r.left - GAP - BUBBLE_W >= EDGE)        return { top: clampT(r.top), left: r.left - GAP - BUBBLE_W };
  return { top: clampT(r.top - GAP - BUBBLE_H), left: clampL(r.left) };
}
