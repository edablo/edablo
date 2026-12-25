// SPDX-License-Identifier: AGPL-3.0-or-later
// state/pointerModality.js
// T997: CSS cannot ask the event, so this translates the event for it.
//
// `@media (pointer: coarse)` is the obvious way to give a finger a bigger
// target -- and it is a lie on the one device that needs it. Chrome's "Desktop
// site" does not merely ignore the viewport meta (see the T39 section in
// INSTRUKCJA.md): it impersonates a desktop wholesale and reports
// `pointer: fine` / `hover: hover` (T994). So every coarse-pointer rule quietly
// switches OFF exactly where the maintainer drives the panel with a finger -- which is
// how the corner grip stayed at its 16px mouse size while he was trying to
// resize the linked-record picker on a phone (T995).
//
// `pointerType` is a property of an actual pointerdown, and the desktop-site
// switch cannot forge it. Reflecting it onto the root element is what lets a
// stylesheet -- which has no events -- act on it.
//
// LAST POINTER WINS: a tablet user alternating stylus and finger gets the right
// affordance for whichever they just used, a distinction no media query can
// make. `pen` counts as fine -- a stylus is a precision instrument and wants the
// mouse-sized target.
//
// Scope, deliberately: this decides how big a target is, never how a gesture
// behaves. T994 tried the second thing (a hold-to-drag threshold for touch) and
// the maintainer had it reverted the same day -- see the Key learnings entry: hold-to-drag
// broke dragging sections by finger, and it could not touch the symptom it was
// written for, because widgets on the canvas are dragged by react-grid-layout,
// not dnd-kit. `useDndSensors` therefore has NO touch branch today and must not
// grow one without asking. The rule that survived that revert is the one this
// module implements: to branch on HOW the user is touching, ask the event.
//
// The FIRST pointerdown of a session is hit-tested BEFORE this listener can
// reflect anything, so a touch landing on a small target before anything else
// has been touched still meets the small target. That is why consumers keep the
// media query as well: on a phone in mobile mode it is honest, and it covers
// that first touch. The attribute is the correction for the case where the
// query lies, not a replacement for it.
//
// Capture phase and passive: it must not depend on anything downstream calling
// it, and it never handles the event.

// T2591: inside the device preview the page plays a phone, so a mouse press must
// not flip it back to the mouse variant.
import { isDeviceFrame } from './deviceFrame';

function reflect(e) {
  const v = e.pointerType === 'touch' || isDeviceFrame() ? 'touch' : 'fine';
  const root = document.documentElement;
  // Guard the write: pointerdown fires constantly and a dataset assignment is a
  // DOM mutation even when the value is unchanged.
  if (root.dataset.pointer !== v) root.dataset.pointer = v;
}

if (typeof window !== 'undefined') {
  window.addEventListener('pointerdown', reflect, { capture: true, passive: true });
}
