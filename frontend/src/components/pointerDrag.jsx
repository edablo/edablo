// SPDX-License-Identifier: AGPL-3.0-or-later
// components/pointerDrag.jsx
// T742 — shared "anchor the drag to the POINTER, not to the dragged element"
// primitives, used by the section stack (SectionedCanvas) and the section nav
// strip (SectionNav).
//
// Why this exists. dnd-kit measures the dragged node's rect once, when the drag
// activates, and derives both the DragOverlay's position and closestCenter's
// collisionRect from it. Two things routinely make that rect describe a place
// the cursor is NOT:
//   1. the gesture itself changes the layout (the section list collapses on
//      drag start, removing hundreds of px in the same frame), and
//   2. DragOverlay positions with `position: fixed`, which is anchored to the
//      nearest ancestor carrying a transform/filter rather than to the viewport
//      - so inside any animated/transformed container the overlay lands offset.
// Both show up as the same symptom: the chip you are "holding" drifts away from
// the mouse, and the drop lands somewhere other than where you released.
//
// The remedy is to stop deriving anything from that rect. Point-to-rect distance
// answers "what is under the cursor" directly, and the chip is portalled to
// document.body positioned from live pointer coordinates, so no transformed
// ancestor and no mid-drag layout change can lie about it.
//
// A caller that adopts these MUST also stop applying the sortable transform to
// the ACTIVE item (leave it in place as a faded ghost) - that transform is the
// same stale delta. Non-active items keep theirs: that is the reorder preview,
// and it is measured fresh when the caller sets MeasuringStrategy.Always.
import { useState, useEffect, useCallback, useRef } from 'react';
import { Z } from '../constants';   // T1600: the layer scale
import portal from '../utils/portal';
import IconDisplay from './IconDisplay';

// Axis-agnostic: identical maths serves a vertical stack and a horizontal strip.
// Distance 0 means the pointer is inside the rect; otherwise it is the shortest
// gap to its edge, so gaps between items resolve to the nearest neighbour rather
// than to nothing.
export function pointerRectCollision({ droppableContainers, droppableRects, pointerCoordinates }) {
  if (!pointerCoordinates) return [];
  const { x, y } = pointerCoordinates;
  let best = null;
  let bestDist = Infinity;
  for (const container of droppableContainers) {
    const r = droppableRects.get(container.id);
    if (!r) continue;
    const dx = x < r.left ? r.left - x : (x > r.left + r.width ? x - (r.left + r.width) : 0);
    const dy = y < r.top ? r.top - y : (y > r.top + r.height ? y - (r.top + r.height) : 0);
    const dist = Math.sqrt(dx * dx + dy * dy);
    if (dist < bestDist) { bestDist = dist; best = container; }
  }
  return best ? [{ id: best.id }] : [];
}

// T2480 -- how far the pointer must travel from the press before a drop of a
// SECTION counts. The section stack collapses when a drag starts, so the list
// shrinks from under a pointer that has barely moved: a click with a 5-8 px
// wobble on a collapsed header sent that section to the END of the card.
export const MIN_SECTION_TRAVEL = 24;
export function isRealDrag(start, end) {
  if (!start || !end) return true;   // keyboard drag: no pointer to judge
  return Math.hypot(end.x - start.x, end.y - start.y) >= MIN_SECTION_TRAVEL;
}

// Where the press was and where the pointer is now. Listens from `begin`, not
// from an effect: a quick drag can end before React runs one. Raw client
// coordinates on purpose -- dnd-kit's `delta` also counts the scroll clamp that
// the drag-time collapse causes, so it is large for a pointer that never moved.
export function usePointerTravel() {
  const ref = useRef(null);
  const stop = useCallback(() => {
    const t = ref.current;
    if (t) { document.removeEventListener('pointermove', t.on, true); document.removeEventListener('pointerup', t.on, true); }
  }, []);
  const begin = useCallback((evt) => {
    stop();
    if (!evt || typeof evt.clientX !== 'number') { ref.current = null; return; }
    const t = { start: { x: evt.clientX, y: evt.clientY }, end: { x: evt.clientX, y: evt.clientY } };
    t.on = (e) => { t.end = { x: e.clientX, y: e.clientY }; };
    document.addEventListener('pointermove', t.on, true);
    document.addEventListener('pointerup', t.on, true);
    ref.current = t;
  }, [stop]);
  const finish = useCallback(() => {
    stop();
    const t = ref.current;
    ref.current = null;
    return isRealDrag(t?.start, t?.end);
  }, [stop]);
  useEffect(() => stop, [stop]);
  return { begin, finish };
}

// Live pointer position for the duration of a drag. `seed` takes dnd-kit's
// activatorEvent so the chip is already at the cursor on the first frame,
// before the gesture's first pointermove. Pointer capture keeps the events
// flowing to the document, so one listener covers the whole gesture.
export function usePointerDragPoint(active) {
  const [pt, setPt] = useState(null);
  const seed = useCallback((evt) => {
    if (evt && typeof evt.clientX === 'number') setPt({ x: evt.clientX, y: evt.clientY });
  }, []);
  useEffect(() => {
    if (!active) { setPt(null); return undefined; }
    const onMove = (e) => setPt({ x: e.clientX, y: e.clientY });
    document.addEventListener('pointermove', onMove, { passive: true });
    return () => document.removeEventListener('pointermove', onMove);
  }, [active]);
  return { pt, seed };
}

// Offset down-right so the chip never sits under the cursor itself.
export function PointerDragChip({ pt, label, iconName = null }) {
  if (!pt || !label) return null;
  return portal(
    <div style={{ position: 'fixed', left: pt.x + 14, top: pt.y + 10, zIndex: Z.drag, pointerEvents: 'none' }}>
      <span className={"inline-flex items-center gap-1.5 text-xs whitespace-nowrap text-accent bg-popover px-2.5 py-1 rounded-lg shadow-menu border border-line" /* edablo-lint-allow-radius: drag ghost -- a one-line chip that follows the cursor. It uses bg-popover for an opaque background, but by size it is a CONTROL (lg), not a floating surface (xl). */}>
        {iconName && <IconDisplay iconName={iconName} size={14} className="shrink-0 opacity-70" />}
        {label}
      </span>
    </div>,
    document.body
  );
}
