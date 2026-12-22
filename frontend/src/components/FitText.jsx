// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FitText.jsx
// Shrink-only fit-to-width wrapper (T98). Renders children on a single line and
// scales them DOWN (never up) so they never overflow the parent's width. Used by
// record-detail field values (numbers + dates with large/bold fonts) which would
// otherwise clip on the right edge when the fluid record layout narrows (e.g. a
// hi-DPI laptop at 200% OS scaling -> ~1560 CSS px). On Full-HD-width cells the
// value already fits at its configured size, so scale stays 1 and nothing changes.
// Mirrors Airtable's record detail, whose values stay fully readable on any screen.
//
// transform: scale does NOT change scrollWidth (layout is unaffected by transforms),
// so re-measuring is stable and cannot feed back into a resize loop; an epsilon
// guard on setScale makes the (render -> measure -> setScale -> render) cycle
// converge in <=2 renders.
//
// IMPORTANT: we observe BOTH the outer box AND the inner content. A web font
// finishing load widens bold text AFTER first paint without changing the box width,
// so a box-only observer would measure with the fallback font, conclude the value
// fits, and never re-check once the real (wider) glyphs arrive -> stale clip. The
// inner observer + document.fonts.ready catch exactly that.
import { useRef, useState, useLayoutEffect } from 'react';

export default function FitText({ children, align = 'left', minScale = 0.5 }) {
  const boxRef = useRef(null);
  const innerRef = useRef(null);
  const [scale, setScale] = useState(1);

  // Latest measure fn held in a ref so observers (created once) and the per-render
  // layout effect both invoke the same up-to-date closure.
  const measureRef = useRef(() => {});
  measureRef.current = () => {
    const box = boxRef.current, inner = innerRef.current;
    if (!box || !inner) return;
    const avail = box.clientWidth;
    const natural = inner.scrollWidth; // unaffected by the inner's own transform
    if (!avail || !natural) return;
    // Small slack so the last glyph isn't flush against the overflow:hidden edge.
    // Only ~2px: the field is genuinely narrow for big bold values, so a larger
    // slack just shrank the value MORE than necessary and left wasted horizontal
    // space (the box already has its own padding between this clip edge and the
    // border, and right-aligned values are pinned to that padded edge regardless).
    const target = avail - 2;
    const next = (natural > target && target > 0) ? Math.max(minScale, target / natural) : 1;
    setScale(prev => (Math.abs(prev - next) > 0.004 ? next : prev));
  };

  // T2292: NO per-render measurement. This used to read clientWidth/scrollWidth in
  // a layout effect after EVERY render (plus once more in a rAF) -- a forced
  // synchronous layout per instance per commit. A record layout renders one
  // FitText per field widget and re-renders all of them whenever any section is
  // toggled or the record is switched, so on northwind (Panel Pracownika, 35 field
  // widgets) it was ~60-90 ms of the 0.8-1.2 s tasks at CPU 4x.
  // The observers below cover every case that per-render pass did: observe()
  // delivers an initial entry (the mount measure, after layout and before paint,
  // so no unscaled flash), a value change that changes the text width resizes the
  // inner box, a container change resizes the outer box, a late web font widens
  // the inner box, and a portal/modal mount settling its width is a box resize.
  // A re-render that changes neither size cannot change the scale.
  //
  // Re-measure on size changes of EITHER the box (viewport / layout) OR the inner
  // content (font load, value change), plus once fonts are ready.
  useLayoutEffect(() => {
    if (typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => measureRef.current());
    if (boxRef.current) ro.observe(boxRef.current);
    if (innerRef.current) ro.observe(innerRef.current);
    const ready = (typeof document !== 'undefined' && document.fonts && document.fonts.ready) || null;
    if (ready) ready.then(() => measureRef.current()).catch(() => {});
    return () => ro.disconnect();
  }, []);

  const origin = align === 'right' ? 'right center'
    : align === 'center' ? 'center center'
    : 'left center';

  // Wide content (the case that scales) is START-aligned by the browser and
  // overflows toward the END regardless of text-align. For a right-aligned value
  // the browser pins the START to the box left and lets the END run past the right
  // edge; scaling from the right then keeps that overrun outside the box, so the
  // last glyphs clip even though the scaled value would fit. Flipping the box to
  // RTL makes the value hug the right edge (overflowing LEFT instead) so
  // right-origin scaling pulls it cleanly inside; the inner is forced back to LTR
  // so the number and its EUR prefix still read left-to-right.
  return (
    <div ref={boxRef} style={{ width: '100%', minWidth: 0, overflow: 'hidden', textAlign: align, direction: align === 'right' ? 'rtl' : 'ltr' }}>
      <div ref={innerRef} style={{
        display: 'inline-block',
        whiteSpace: 'nowrap',
        direction: 'ltr',
        transform: scale < 1 ? `scale(${scale})` : undefined,
        transformOrigin: origin,
      }}>
        {children}
      </div>
    </div>
  );
}
