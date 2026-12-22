// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pinchZoom.js -- T1337
// Two-finger pinch for the preview surfaces (image, DXF, PDF). Pointer Events
// only: every touch contact is a pointer with its own id, so the second finger
// is just a second pointerdown -- no TouchEvent branch, no library. The element
// must already own the gesture (`touch-action: none`, or `pan-x pan-y` where the
// browser should keep scrolling but give up its own pinch-zoom).
//
//   const pinch = attachPinch(el, {
//     onStart()                      -- second finger landed: stop any 1-finger drag
//     onPinch({ factor, cx, cy, dx, dy })
//        factor = distance ratio since the last move (>1 = fingers spreading)
//        cx, cy = midpoint in CLIENT coordinates; dx, dy = midpoint travel
//     onEnd()                        -- back to <2 fingers
//   });
//   pinch.count()  -- live touch-pointer count, so a 1-finger handler can bail
//   pinch.detach()
//
// Every pointer is captured by `el`, so a finger that slides off the surface
// keeps reporting; pointercancel (the browser took the gesture) drops it.
export function attachPinch(el, { onStart, onPinch, onEnd } = {}) {
  const pts = new Map();
  let last = null;
  const geom = () => {
    const [a, b] = [...pts.values()];
    return { dist: Math.hypot(b.x - a.x, b.y - a.y) || 1, cx: (a.x + b.x) / 2, cy: (a.y + b.y) / 2 };
  };
  const down = (e) => {
    if (e.pointerType !== 'touch') return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    try { el.setPointerCapture(e.pointerId); } catch { /* not capturable */ }
    if (pts.size === 2) { last = geom(); onStart?.(); }
  };
  const move = (e) => {
    if (!pts.has(e.pointerId)) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size !== 2 || !last) return;
    const g = geom();
    onPinch?.({ factor: g.dist / last.dist, cx: g.cx, cy: g.cy, dx: g.cx - last.cx, dy: g.cy - last.cy });
    last = g;
  };
  const up = (e) => {
    if (!pts.has(e.pointerId)) return;
    const was = pts.size;
    pts.delete(e.pointerId);
    if (was === 2) { last = null; onEnd?.(); }
  };
  el.addEventListener('pointerdown', down);
  el.addEventListener('pointermove', move);
  el.addEventListener('pointerup', up);
  el.addEventListener('pointercancel', up);
  return {
    count: () => pts.size,
    detach: () => {
      el.removeEventListener('pointerdown', down); el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', up); el.removeEventListener('pointercancel', up);
      pts.clear(); last = null;
    },
  };
}
