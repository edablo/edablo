// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useRef, useCallback, useLayoutEffect } from 'react';
import { edgeState } from './scrollEdgeState';

/**
 * T1589: attach to a horizontally scrolling box; get back whether it has more
 * to show on either side. The maintainer's decision 2026-09-08: the signal exists ONCE
 * and every scrolling widget uses it -- this hook plus <ScrollEdges/> is that
 * once. Do not grow a second copy inside a widget.
 *
 * Three sources move the answer, and dropping any one of them leaves a stale
 * hint on screen:
 *  - scroll    -- the obvious one.
 *  - resize of the BOX (ResizeObserver on the element): rotating the phone or
 *    opening the sidebar changes clientWidth without a scroll event.
 *  - resize of the CONTENT (same observer on the first child): showing a column
 *    or loading rows changes scrollWidth while nothing scrolled and the box
 *    kept its size. This is the one that looks like it cannot happen.
 */
export function useScrollEdges(externalRef) {
  // A caller that already holds a ref on the scroll box (TableGrid does -- it
  // needs the same node for its own scroll bookkeeping) hands it in rather than
  // growing a second ref and a merge function. One node, one ref.
  const ownRef = useRef(null);
  const [node, setNode] = useState(null);
  // A CALLBACK ref, not a ref object, and that is the whole difference between
  // this working and this silently doing nothing. Measured on dev 2026-09-12: the
  // Matrix scroller is mounted conditionally (`{rows && !setupIssue && ...}`), so
  // at first layout there was no element, the effect bailed on `if (!el) return`,
  // and its dependencies never changed again -- when the rows arrived and the box
  // appeared, nothing re-ran. The board measured 676 px in a 348 px window with no
  // hint at all. A callback ref fires when the node APPEARS, which is the event
  // that actually matters here. The unit tests cannot see this: they are handed
  // numbers, never a DOM that shows up late (same shape as T1541 shipping flat).
  const ref = useCallback((el) => {
    ownRef.current = el;
    if (externalRef) externalRef.current = el;
    setNode(el);
  }, [externalRef]);
  const [edges, setEdges] = useState({ scrollable: false, atStart: true, atEnd: true });

  const measure = useCallback(() => {
    const el = ownRef.current;
    if (!el) return;
    const next = edgeState(el);
    // Compare before setting: scroll fires per frame, and a state write per
    // frame would re-render the whole table while the finger is still moving.
    setEdges((prev) => (prev.scrollable === next.scrollable && prev.atStart === next.atStart
      && prev.atEnd === next.atEnd ? prev : next));
  }, []);

  useLayoutEffect(() => {
    const el = node;
    if (!el) return undefined;
    measure();
    el.addEventListener('scroll', measure, { passive: true });
    const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null;
    if (ro) {
      ro.observe(el);
      if (el.firstElementChild) ro.observe(el.firstElementChild);
    }
    return () => {
      el.removeEventListener('scroll', measure);
      if (ro) ro.disconnect();
    };
    // `node` is the dependency, not a ref: mutating a ref object does not re-run
    // an effect, which is exactly how the first version failed.
  }, [measure, node]);

  return { ref, edges, remeasure: measure };
}
