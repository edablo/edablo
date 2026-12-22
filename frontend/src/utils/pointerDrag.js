// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pointerDrag.js
// One drag primitive for every hand-rolled drag in the app: moving a floating
// window or modal by its header, resizing by an edge, resizing by a corner.
//
// It exists because the same twenty lines were written seven times against
// `mousemove`/`mouseup` -- events a touch gesture never fires. Every one of
// those drags was silently desktop-only, which is what the maintainer hit on his phone
// (2026-08-05). T855 fixed the corner grips; T857 is the rest.
//
// The fix has TWO halves and both are required:
//   1. Pointer Events here, with `pointercancel` in the cleanup -- on touch the
//      OS can take the gesture away mid-drag (rotation, edge swipe, an incoming
//      call) and then `pointerup` never arrives.
//   2. `touch-action: none` on the element you press down on, in CSS. Without
//      it the browser claims the gesture as a scroll and cancels the drag
//      before the first move. Use the `.edablo-drag-surface` class (index.css).
//
// Usage:
//   const onDown = (e) => { ...; startPointerDrag(e, { onMove, onEnd }); };
//   <div className="edablo-drag-surface" onPointerDown={onDown} />
//
// Listeners go on `window`, not on the pressed element: capture keeps the
// stream coming, but a drag must also survive the element unmounting mid-drag.

export default function startPointerDrag(e, { onMove, onEnd } = {}) {
  const pid = e.pointerId;
  const el  = e.currentTarget;   // React nulls currentTarget after the handler
  try { el?.setPointerCapture?.(pid); } catch { /* best effort */ }
  document.body.style.userSelect = 'none';

  const move = (ev) => { if (ev.pointerId === pid) onMove?.(ev); };
  const stop = (ev) => {
    if (ev && ev.pointerId != null && ev.pointerId !== pid) return;   // second finger
    window.removeEventListener('pointermove', move);
    window.removeEventListener('pointerup', stop);
    window.removeEventListener('pointercancel', stop);
    document.body.style.userSelect = '';
    try { el?.releasePointerCapture?.(pid); } catch { /* already released */ }
    onEnd?.(ev);
  };

  window.addEventListener('pointermove', move);
  window.addEventListener('pointerup', stop);
  window.addEventListener('pointercancel', stop);

  return stop;   // callers that need to end a drag themselves
}
