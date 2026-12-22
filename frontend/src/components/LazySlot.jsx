// SPDX-License-Identifier: AGPL-3.0-or-later
// components/LazySlot.jsx -- T2491: a box that keeps its place in a scrolled list and
// draws its content the first time it comes near the visible part. Once drawn it stays.
import { useState, useEffect, useRef } from 'react';

/** `rootRef` = the scroll container; `width`/`height` = the size held for the content
 *  (also while it is still rendering, so the boxes below do not jump up into view);
 *  `children(near)` returns the content. */
export default function LazySlot({ rootRef, width, height, children }) {
  const ref = useRef(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    if (near || !ref.current) return undefined;
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) setNear(true);
    }, { root: rootRef.current, rootMargin: '100% 0px' });
    io.observe(ref.current);
    return () => io.disconnect();
  }, [near, rootRef]);
  return <div ref={ref} style={{ minWidth: width, minHeight: height }}>{children(near)}</div>;
}
