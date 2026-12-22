// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useDndSensors.js
// T994: ONE dnd-kit sensor configuration for the whole app.
//
// It exists because the same line was written twenty-one times, with three
// different values:
//   useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 4|5|6 } }))
// The consolidation is the lasting part of T994 and it stays: a threshold that
// ever needs correcting is now corrected in ONE file instead of twenty-one.
//
// The behaviour is deliberately UNIFORM: 5px of pointer movement arms a drag,
// mouse and finger alike. That is the pre-T994 desktop feel, restored on
// purpose -- see below before "fixing" touch again.
//
// ── Why there is no touch branch here (the maintainer's call, 2026-08-11) ─────────────
// T994 shipped one: a finger got { delay: 220, tolerance: 8 } so a swipe would
// scroll and a hold would drag. Two things came out of trying it:
//
//   1. It did not solve the complaint. The widgets that kept getting nudged
//      while scrolling live on the InterfaceCanvas, which drags through
//      react-grid-layout, NOT dnd-kit -- and RGL's handles carry
//      `touch-action: none` (see the style block in InterfaceCanvas.jsx), so
//      they start a drag on the first pixel with no threshold at all. Nothing
//      done in this file could ever have reached them.
//   2. It made the parts dnd-kit DOES own worse: with a hold required, moving a
//      section by touch became awkward.
//
// So the touch branch was reverted rather than tuned: it cost a real
// interaction and bought nothing for the one that prompted it. Designer-on-touch
// is parked as a whole, by decision, not by oversight.
//
// If it is ever picked up again, start at the RGL side (`.drag-handle` and its
// touch-action), not here -- and note that a media query is the wrong way to ask
// "is this a finger": Chrome's "Desktop site" reports `pointer: fine`, which is
// exactly how the first attempt managed to change nothing on the device it was
// written for. `event.pointerType` is the honest signal.
//
// ── The one opt-in exception: `touchHold` (T1812, the maintainer's call 2026-09-25) ────
// Multi-day calendar events have to move by finger. That is NOT the reverted
// branch coming back for everyone: the default below is byte-for-byte what it
// was, and only a caller that passes `{ touchHold: true }` gets a second set.
// In that set a finger is IGNORED by the distance sensor (5 px of jitter is
// exactly what PATCHed dates in T711) and handled by a HOLD instead: 500 ms
// within 8 px, the same two numbers as the long-press menu in utils/longPress,
// so "held long enough" means one thing across the app. Before the hold
// completes the page scrolls normally -- the chip carries
// `touch-action: manipulation`, not `none` -- and the TouchSensor only starts
// calling preventDefault on touchmove once the drag is live.
import { PointerSensor, TouchSensor, useSensor, useSensors } from '@dnd-kit/core';
import { HOLD_MS, MOVE_PX } from '../utils/longPress';

// Movement in px before a press becomes a drag. One value, every input type.
const ACTIVATION_DISTANCE = 5;

// A PointerSensor that leaves fingers to the TouchSensor. Without the filter a
// touch fires pointerdown too, and the distance sensor would win the race on
// the first 5 px -- the hold would never get a chance to matter.
class NonTouchPointerSensor extends PointerSensor {
  static activators = PointerSensor.activators.map((a) => ({
    ...a,
    handler: (ev, opts, ctx) => ev.nativeEvent.pointerType !== 'touch' && a.handler(ev, opts, ctx),
  }));
}

export default function useDndSensors({ touchHold = false } = {}) {
  // All three are created unconditionally (rules of hooks); useSensors drops
  // the nulls, so each mode hands dnd-kit exactly the sensors it means.
  const plain = useSensor(PointerSensor, { activationConstraint: { distance: ACTIVATION_DISTANCE } });
  const mouse = useSensor(NonTouchPointerSensor, { activationConstraint: { distance: ACTIVATION_DISTANCE } });
  const hold  = useSensor(TouchSensor, { activationConstraint: { delay: HOLD_MS, tolerance: MOVE_PX } });
  return useSensors(touchHold ? null : plain, touchHold ? mouse : null, touchHold ? hold : null);
}
