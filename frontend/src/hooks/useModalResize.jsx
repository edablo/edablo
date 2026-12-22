// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useModalResize.jsx
// Drag-to-resize for modal boxes, by the bottom-right corner.
//
// ONE implementation and ONE graphic for the whole app (T855). Three copies
// used to exist -- here, in BacklogPanel and in LinkedRecordPicker, each with a
// different picture (dot grid / lucide arrow / diagonal stripes) and a
// different cursor. Changing how the grip looks now means editing
// `.edablo-resize-grip` in index.css and nothing else.
//
// POINTER EVENTS, not mouse events: that is what makes this work on a phone.
// Two of the three old copies listened for `mousemove`/`mouseup`, which a touch
// gesture never fires, so corner-resize was silently desktop-only everywhere
// (the maintainer, 2026-08-05). The other half of the fix is `touch-action: none` on the
// grip (index.css) -- without it the browser claims the gesture as a scroll and
// fires `pointercancel` mid-drag.
//
// Why `2 * delta`: the box is centered -- either by `flex items-center
// justify-center` on a fixed backdrop, or by `translate(-50%, -50%)`. Growing
// a centered box adds half the delta on each side, so the width must grow by
// TWICE the pointer delta for the dragged corner to stay under the cursor.
// A box anchored top-left (a popover pinned under its trigger) grows only to
// the right and down, so its corner follows the pointer 1:1 -- pass
// `centered: false` for those (LocationEditor, LinkedRecordPicker,
// BacklogPanel).
//
// WHERE THE CLAMP LIVES: here, and only here (T995). The hook refuses to grow a
// box past the viewport whether or not the caller named maxW/maxH, so a box
// carrying an explicit size must NOT also carry a CSS `max-*` of its own -- a
// second cap can never make the box smaller than this one already does, it can
// only stop the gesture dead before the edge (which is exactly how
// AssetUsagesModal and LocationEditor felt above 80vh). That is why `sizeStyle`
// ships `maxWidth/maxHeight: none` with the size: callers keep their CSS caps
// for the UNTOUCHED default and hand the dragged box over to this hook.
//
// Size is session-only by design: reopening the modal returns to the default
// sizing, and `size.w === null` = untouched, i.e. the caller's default
// width/maxWidth/maxHeight caps still apply. Callers that want the size to
// survive (BacklogPanel, LinkedRecordPicker) pass `initial` + `onCommit` and
// own their own storage key.

import { useCallback, useRef, useState } from 'react';

// maxW/maxH may be a number or a function -- viewport-derived caps must be read
// at drag time, not at render time (the window can be resized in between).
// A caller that names neither does NOT get Infinity any more (T995) -- it gets
// `_roomAround`. A caller that DOES name one still wins outright, geometry or
// not: it knows something this hook cannot see, e.g. the LinkedRecordPicker is
// free to grow past the room below its trigger because floating-ui slides it
// back into frame afterwards. Clamping such a box to where it currently hangs
// would rebuild the exact bug T995 removed.
const _cap = (v, fallback) => {
  const n = typeof v === 'function' ? v() : v;
  return Number.isFinite(n) ? n : fallback;
};

// Gap left between the box and the viewport edge.
const _EDGE = 8;

// The default cap is GEOMETRIC: how much room the box has WHERE IT ACTUALLY
// SITS, measured from its own rect at pointerdown. Until T995 a caller that
// named no maxW/maxH got Infinity, and the only thing between the drag and the
// outside of the screen was a CSS `max-*` that most callers dropped the moment
// an explicit width/height appeared -- so the field options modal grew off the
// TOP and the BOTTOM edge at once (the maintainer, 2026-08-11).
// Measuring the rect instead of the bare viewport is what makes this correct for
// a modal that was dragged off-centre first: a centered box spends half the
// delta on each side, so its budget is twice the distance to its NEARER edge,
// and a modal parked near the left edge stops sooner than one still centered.
function _roomAround(rect, centered, anchor) {
  const vw = window.innerWidth, vh = window.innerHeight;
  // T1285: which EDGE the box is pinned by decides where its room is. A panel
  // dropped from the top bar is pinned by its RIGHT edge, so it widens
  // LEFTWARD and its budget is the distance from that edge to the left of the
  // screen -- measuring the other side would refuse the very first pixel of the
  // drag on a panel that already sits flush against the edge.
  if (!centered) {
    return { w: (anchor === 'right' ? rect.right - _EDGE : vw - _EDGE - rect.left),
             h: vh - _EDGE - rect.top };
  }
  const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
  return {
    w: 2 * Math.min(cx - _EDGE, vw - _EDGE - cx),
    h: 2 * Math.min(cy - _EDGE, vh - _EDGE - cy),
  };
}

export default function useModalResize({
  minW = 380, minH = 220,
  maxW = null, maxH = null,
  centered = true,
  // T1285: which EDGE the box is pinned by -- NOT which way the grip drags.
  // The grip is always the bottom-right corner and dragging right always makes
  // the box wider (the maintainer: "rozciaganie okna zawsze mamy za prawy dolny rog").
  // What differs is where the extra width APPEARS: a left-anchored box extends
  // right, a right-anchored one extends left, because its right edge is pinned
  // to the screen and cannot move. The only thing this changes inside the hook
  // is where the room is measured; the pointer maths is identical.
  anchor = 'left',
  initial = null,          // {w,h} or () => {w,h}; null = "untouched"
  onCommit = null,         // called once on release, with the final size
} = {}) {
  const boxRef = useRef(null);
  const [size, setSize] = useState(
    () => (typeof initial === 'function' ? initial() : initial) || { w: null, h: null },
  );
  const _f = centered ? 2 : 1;   // see the note above: centered boxes grow both ways

  const startResize = useCallback((e) => {
    if (e.button != null && e.button !== 0) return;   // right-click / middle-click
    e.preventDefault();
    e.stopPropagation();           // header-drag handlers must not also fire
    const el = boxRef.current;
    if (!el) return;

    const grip = e.currentTarget;  // React nulls currentTarget after the handler
    const pid  = e.pointerId;
    // Capture keeps the stream flowing when the finger/cursor leaves the grip.
    // Best-effort: a browser that refuses it still works via the window listeners.
    try { grip.setPointerCapture?.(pid); } catch { /* not fatal */ }

    const rect = el.getBoundingClientRect();
    const sx = e.clientX, sy = e.clientY, sw = rect.width, sh = rect.height;
    // The floor at min* matters: a box already parked hard against an edge has a
    // room budget below its own minimum, and without the floor `Math.min(cap,
    // Math.max(min, ...))` would answer `cap` -- i.e. the drag would SHRINK the
    // box under its minimum instead of simply refusing to grow it.
    const room = _roomAround(rect, centered, anchor);
    const capW = Math.max(minW, _cap(maxW, room.w));
    const capH = Math.max(minH, _cap(maxH, room.h));
    let latest = { w: sw, h: sh };

    const onMove = (mv) => {
      if (mv.pointerId !== pid) return;              // ignore a second finger
      latest = {
        w: Math.min(capW, Math.max(minW, sw + _f * (mv.clientX - sx))),
        h: Math.min(capH, Math.max(minH, sh + _f * (mv.clientY - sy))),
      };
      setSize(latest);
    };
    const stop = (ev) => {
      if (ev && ev.pointerId != null && ev.pointerId !== pid) return;
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', stop);
      window.removeEventListener('pointercancel', stop);
      try { grip.releasePointerCapture?.(pid); } catch { /* already released */ }
      onCommit?.(latest);
    };

    // Window level, and `pointercancel` included: on touch the OS can take the
    // gesture away mid-drag (rotation, edge swipe, a call coming in) and only
    // pointercancel is sent -- without it the listeners would leak.
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', stop);
    window.addEventListener('pointercancel', stop);
  }, [minW, minH, maxW, maxH, _f, centered, anchor, onCommit]);

  // Spread onto the box: null until the user drags, so defaults win first.
  // T995: an explicit size arrives WITH the caller's CSS caps lifted. The hook
  // has already clamped this number to the viewport, so a surviving `max-*`
  // (Tailwind `max-h-[80vh]`, an inline `maxHeight: '82vh'`) could only cut the
  // drag short before the edge and make the grip feel broken. Callers that want
  // a cap on the UNTOUCHED size keep it -- it applies while sizeStyle is null.
  const sizeStyle = size.w
    ? { width: size.w, height: size.h, maxWidth: 'none', maxHeight: 'none' }
    : null;

  return { boxRef, size, sizeStyle, startResize };
}

// The grip itself. Absolutely positioned -> the box needs `position: relative`
// (or fixed). Everything visual lives in `.edablo-resize-grip` (index.css):
// folded corner flush with the edge, radius from --radius-factor, and a bigger
// hit area on touch. Deliberately aria-hidden -- it is a pointer affordance,
// and resizing is never the only way to reach what is inside the box.
export function ResizeHandle({ onPointerDown, title = 'Drag to resize' }) {
  return (
    <div
      className="edablo-resize-grip"
      onPointerDown={onPointerDown}
      title={title}
      aria-hidden="true"
    />
  );
}
