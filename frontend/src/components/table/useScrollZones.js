// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useScrollZones.js — horizontal scroll UX for TableGrid
// (T81 S3 extraction — verbatim relocation, zero behavior change). Owns the
// grid's scroll viewport ref plus everything attached to it:
//  • horizontal-scroll memory across Raw Data remounts (_hScrollMem),
//  • hover edge zones with rAF auto-scroll (left/right gradients + chevrons),
//  • edge-scrollability flags (showLeft/showRight),
//  • smooth wheel chaining to the nearest scrollable parent at the boundary.
import { useState, useRef, useEffect } from 'react';
import { edgeState } from '../../hooks/scrollEdgeState';

// Horizontal scroll memory, keyed by widget/table — survives the Raw Data grid
// remount (ViewRouter key carries schemaVer) so creating/duplicating a field
// keeps the user where they were instead of snapping to the start of the table.
// Module-level Map = process singleton, exactly as it was inside TableGrid.jsx.
const _hScrollMem = new Map();

// Hover dwell (ms) before edge auto-scroll arms. A quick pass-through of the
// edge zone - e.g. moving the cursor out to grab the vertical scrollbar - must
// not scroll; only a deliberate lingering hover does. Drag-reorder is immediate.
const HOVER_SCROLL_DELAY_MS = 220;

export default function useScrollZones({ hsKey, brSourceId, tableId, colsReady }) {
  // ── Scroll edge zones (horizontal auto-scroll on hover) ────────────────────
  const scrollZoneRef = useRef(null);
  const scrollRafRef  = useRef(null);
  const scrollSideRef = useRef(null);
  const scrollTimerRef   = useRef(null); // hover-dwell timer before auto-scroll arms
  const scrollPendingRef = useRef(null); // side whose dwell timer is currently counting
  const [showLeft,  setShowLeft]  = useState(false);
  const [showRight, setShowRight] = useState(false);
  // T1589: the same two facts as an object, for the touch scroll-edge signal.
  // Kept beside showLeft/showRight rather than replacing them: those two drive
  // the DESKTOP hover chevrons and are read in several places.
  const [edges, setEdges] = useState({ scrollable: false, atStart: true, atEnd: true });
  const [hoverZone, setHoverZone] = useState(null);
  // Distance from the viewport's left edge to the end of the pinned (sticky)
  // block — see _stickyLeftInset below. Exposed so the decorative edge gradient
  // + chevron can sit exactly where the zone actually arms instead of hiding
  // underneath the frozen columns.
  const [leftInset, setLeftInset] = useState(0);

  // Horizontal scroll preservation. The Raw Data grid remounts on every schema
  // change (ViewRouter key), which would snap scrollLeft back to 0; track it per
  // table and restore on (re)mount so the user stays put after creating /
  // duplicating a field. Keyed by the table so switching tables starts fresh.
  useEffect(() => {
    const el = scrollZoneRef.current;
    if (!el || !hsKey) return;
    let raf = 0;
    const onScroll = () => {
      if (raf) return;
      raf = requestAnimationFrame(() => { raf = 0; _hScrollMem.set(hsKey, el.scrollLeft); });
    };
    el.addEventListener('scroll', onScroll, { passive: true });
    return () => { el.removeEventListener('scroll', onScroll); if (raf) cancelAnimationFrame(raf); };
  }, [hsKey]);
  // Horizontal scroll preservation across the Raw Data remount / any in-grid
  // refetch. The grid snaps scrollLeft to 0 whenever it collapses (colsReady
  // false => the viewport is display:none => scrollWidth 0). Re-apply the
  // remembered position the moment the grid becomes ready again (colsReady
  // false->true) instead of on a fixed wall-clock budget: on large/slow tables
  // the refetch + column build can take several seconds, and the old timed
  // retry loop (25 x 50ms) gave up before columns rendered, leaving the user
  // snapped to the first columns. Gating on colsReady is robust to any load
  // time. Keyed by table so a table switch starts fresh (empty memory -> no
  // restore); skipped while a deliberate "locate column" jump is pending.
  useEffect(() => {
    if (!colsReady || !hsKey) return;
    const want = _hScrollMem.get(hsKey);
    if (want == null || want <= 0) return;
    // Defer to a real (non-flash) locate relay - cross-page nav must jump, not restore.
    try {
      const raw = sessionStorage.getItem('edablo:pending-col-scroll');
      if (raw) {
        const r = JSON.parse(raw);
        const tgt = brSourceId ?? tableId;
        if (r && String(r.tableId) === String(tgt) && Date.now() - r.at <= 15000 && !r.flashOnly) return;
      }
    } catch {}
    // colsReady just flipped true; wait a frame for layout so scrollWidth is real.
    let raf1 = 0, raf2 = 0;
    raf1 = requestAnimationFrame(() => {
      raf2 = requestAnimationFrame(() => {
        const el = scrollZoneRef.current;
        if (el && el.scrollWidth > el.clientWidth + 1) el.scrollLeft = want;
      });
    });
    return () => { if (raf1) cancelAnimationFrame(raf1); if (raf2) cancelAnimationFrame(raf2); };
  }, [colsReady, hsKey]); // eslint-disable-line

  // Scroll edge zones: track horizontal scrollability
  useEffect(() => {
    const el = scrollZoneRef.current;
    if (!el || !colsReady) return;
    const check = () => {
      // T1589: one source for "is there more that way" (hooks/scrollEdgeState.js).
      // This used to be two inline comparisons here, and they were ASYMMETRIC:
      // the right edge carried a 1 px tolerance, the left carried none. On a
      // fractional scrollLeft (devicePixelRatio 2.625 on the phone in T1589) a
      // swipe back to the start lands at ~0.4 px, so `> 0` held and the left
      // chevron stayed armed over column one at rest. Caught by mutating the
      // shared module's tolerance away and watching the suite stay green.
      const e = edgeState(el);
      setEdges((prev) => (prev.scrollable === e.scrollable && prev.atStart === e.atStart
        && prev.atEnd === e.atEnd ? prev : e));
      setShowLeft(e.scrollable && !e.atStart);
      setShowRight(e.scrollable && !e.atEnd);
      setLeftInset(_stickyLeftInset(el, el.getBoundingClientRect().left));
    };
    check();
    el.addEventListener('scroll', check, { passive: true });
    const ro = new ResizeObserver(check);
    ro.observe(el);
    return () => { el.removeEventListener('scroll', check); ro.disconnect(); };
  }, [colsReady]);

  // Smooth scroll chaining: when table hits boundary, forward wheel to parent
  useEffect(() => {
    const el = scrollZoneRef.current;
    if (!el) return;
    const onWheel = (e) => {
      // Ignore wheel bubbling up from an overlay that renders inline over the
      // grid (FilePreviewModal etc. mount inside the cell that opened them, no
      // portal), so scrolling or closing a preview never chains into the table.
      if (e.target.closest && e.target.closest('[data-portal]')) return;
      const atTop    = el.scrollTop <= 0;
      const atBottom = el.scrollTop + el.clientHeight >= el.scrollHeight - 1;
      const atLeft   = el.scrollLeft <= 0;
      const atRight  = el.scrollLeft + el.clientWidth  >= el.scrollWidth  - 1;
      const vBlocked = (e.deltaY > 0 && atBottom) || (e.deltaY < 0 && atTop);
      const hBlocked = (e.deltaX > 0 && atRight)  || (e.deltaX < 0 && atLeft);
      if (!vBlocked && !hBlocked) return;
      e.preventDefault();
      let parent = el.parentElement;
      while (parent && parent !== document.body) {
        const st = window.getComputedStyle(parent);
        const oy = st.overflowY; const ox = st.overflowX;
        const canV = (oy === 'auto' || oy === 'scroll') && parent.scrollHeight > parent.clientHeight + 1;
        const canH = (ox === 'auto' || ox === 'scroll') && parent.scrollWidth  > parent.clientWidth  + 1;
        if (canV || canH) {
          // Don't forward if parent is already at its boundary in the scroll direction
          const pBound =
            (e.deltaY > 0 && parent.scrollTop + parent.clientHeight >= parent.scrollHeight - 1) ||
            (e.deltaY < 0 && parent.scrollTop <= 0) ||
            (e.deltaX > 0 && parent.scrollLeft + parent.clientWidth  >= parent.scrollWidth  - 1) ||
            (e.deltaX < 0 && parent.scrollLeft <= 0);
          if (pBound) { parent = parent.parentElement; continue; }
          // Skip parents where total scrollable distance is sub-pixel (<4px) —
          // avoids forwarding to containers barely overflowing due to rendering artifacts.
          // NOTE: was 80px which was too aggressive and blocked ~60-76px scrollable space
          // on pages where the table fills the viewport (scrollerRef minHeight + 60 extra).
          if ((e.deltaY !== 0 && parent.scrollHeight - parent.clientHeight < 4) ||
              (e.deltaX !== 0 && parent.scrollWidth  - parent.clientWidth  < 4)) { parent = parent.parentElement; continue; }
          parent.scrollBy({ top: e.deltaY, left: e.deltaX }); return;
        }
        parent = parent.parentElement;
      }
      window.scrollBy({ top: e.deltaY, left: e.deltaX });
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, []);

  // ── Scroll edge zone handlers ──────────────────────────────────────────────
  const stopScroll = () => {
    scrollSideRef.current = null;
    scrollPendingRef.current = null;
    if (scrollTimerRef.current) { clearTimeout(scrollTimerRef.current); scrollTimerRef.current = null; }
    if (scrollRafRef.current) { cancelAnimationFrame(scrollRafRef.current); scrollRafRef.current = null; }
    setHoverZone(null);
  };
  const _startScroll = side => {
    if (scrollSideRef.current === side) return;
    scrollSideRef.current = side;
    const step = () => {
      const el = scrollZoneRef.current;
      if (!el || !scrollSideRef.current) return;
      el.scrollLeft += scrollSideRef.current === 'right' ? 7 : -7;
      scrollRafRef.current = requestAnimationFrame(step);
    };
    if (scrollRafRef.current) cancelAnimationFrame(scrollRafRef.current);
    scrollRafRef.current = requestAnimationFrame(step);
  };
  // Shared edge-zone core: given a viewport-relative clientX, arm/disarm the rAF
  // auto-scroll for the nearest horizontal edge. Reused by both the hover
  // (mousemove) path and the drag (dragover) path - native HTML5 drag-and-drop
  // suppresses mousemove while a drag is in flight and only emits dragover, so
  // column drag-reorder needs its own way into the same machinery to reach
  // off-screen columns (T162).
  // Arm auto-scroll for `side`, optionally after a hover-dwell delay. A fresh
  // hover waits `delay` ms in the zone before the rAF loop starts, so a quick
  // pass-through (heading for the scrollbar) never scrolls; drag-reorder passes
  // delay 0 and scrolls immediately. Re-entrant: repeated mousemoves in the same
  // zone don't restart the timer, and switching sides cancels the old arming.
  const _armScroll = (side, delay) => {
    if (scrollSideRef.current === side) return;    // already scrolling this side
    if (scrollPendingRef.current === side) return; // dwell timer already counting for it
    if (scrollTimerRef.current) { clearTimeout(scrollTimerRef.current); scrollTimerRef.current = null; }
    if (scrollSideRef.current && scrollSideRef.current !== side) stopScroll(); // switched edges
    if (delay <= 0) { setHoverZone(side); _startScroll(side); return; }
    scrollPendingRef.current = side;
    scrollTimerRef.current = setTimeout(() => {
      scrollTimerRef.current = null;
      if (scrollPendingRef.current !== side) return; // pointer left / switched before dwell elapsed
      scrollPendingRef.current = null;
      setHoverZone(side);
      _startScroll(side);
    }, delay);
  };
  // Width of the pinned (sticky) block on the left of the viewport: the 36px
  // lead/checkbox column plus every frozen column. Those cells are ALWAYS
  // visible regardless of scrollLeft, so a pointer over them can never have a
  // reason to auto-scroll - exactly like the scrollbar gutter on the right.
  // Measured from the DOM (last <th> carrying an inline position:sticky) rather
  // than passed in as frozenColsMap: the map is built in TableGrid well after
  // this hook is called (TDZ), and reading it live also keeps up with column
  // resize and "Freeze up to here" with no extra wiring. Walking .style.position
  // is a plain string read (no layout); only the one winning th gets a rect.
  const _stickyLeftInset = (el, rectLeft) => {
    const row = el.querySelector('thead tr');
    if (!row) return 0;
    let last = null;
    for (const th of row.children) {
      if (th.style.position !== 'sticky') break; // sticky block is a leading run
      last = th;
    }
    return last ? Math.max(0, last.getBoundingClientRect().right - rectLeft) : 0;
  };
  const _edgeScrollAt = (clientX, delay = 0) => {
    const el = scrollZoneRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    // The right edge zone is measured from the border-box (rect.width), which
    // includes the vertical scrollbar gutter. A classic scrollbar (~15px) sits
    // inside the 52px zone, so grabbing - or merely hovering - the vertical
    // thumb to scroll down would arm the rightward auto-scroll and slide the
    // table sideways (T171). Exclude the gutter: offsetWidth - clientWidth =
    // borders + vertical scrollbar width (0 for overlay scrollbars => no-op).
    const sbW = el.offsetWidth - el.clientWidth;
    const rightEdge = rect.width - sbW;
    // Mirror of the gutter fix on the left: the lead/checkbox column (36px) and
    // any frozen columns are pinned over the start of the viewport, so the raw
    // 52px zone swallowed them whole - hovering the row-select checkboxes long
    // enough to click one (220ms dwell) armed the leftward auto-scroll and slid
    // the table sideways under the cursor on every row you tried to tick.
    // Measure the zone from the end of the pinned block instead.
    const leftEdge = _stickyLeftInset(el, rect.left);
    // Keep the decorative gradient/chevron pinned to the same boundary. The
    // ResizeObserver in the showLeft/showRight effect only fires on viewport
    // resize, not on column resize or "Freeze up to here"; a mousemove over the
    // grid is exactly when a stale offset would be visible, so refresh here.
    setLeftInset(prev => (Math.abs(prev - leftEdge) > 0.5 ? leftEdge : prev));
    const x = clientX - rect.left;
    const ZONE = 52;
    const canLeft  = el.scrollLeft > 1;
    const canRight = el.scrollLeft < el.scrollWidth - el.clientWidth - 1;
    // Clamp so a wide freeze can never push the left zone into the right one.
    const leftZoneEnd = Math.min(leftEdge + ZONE, rightEdge - ZONE);
    // Pointer over the scrollbar gutter: never edge-scroll; kill any live loop.
    if (x > rightEdge) { if (scrollSideRef.current || scrollPendingRef.current || hoverZone) stopScroll(); return; }
    // Pointer over the pinned columns: same deal.
    if (x < leftEdge) { if (scrollSideRef.current || scrollPendingRef.current || hoverZone) stopScroll(); return; }
    if (x < leftZoneEnd && canLeft)                 { _armScroll('left',  delay); }
    else if (x > rightEdge - ZONE && canRight)      { _armScroll('right', delay); }
    else if (scrollSideRef.current || scrollPendingRef.current || hoverZone) { stopScroll(); }
  };
  const handleScrollZoneMouseMove = e => {
    // Same overlay guard: a file preview (data-portal) mounts inline over the
    // grid, so its mousemove bubbles here. Without this, moving the cursor to a
    // screen edge while a preview is open trips the hover edge auto-scroll and
    // the table slides horizontally underneath the open preview.
    if (e.target.closest && e.target.closest('[data-portal]')) { stopScroll(); return; }
    _edgeScrollAt(e.clientX, HOVER_SCROLL_DELAY_MS);
  };
  // Drag path: native column drag-reorder fires dragover (not mousemove) on the
  // viewport, so mirror the hover edge-scroll here. dragover keeps firing while
  // the pointer sits in the edge zone, and once _startScroll's rAF loop is armed
  // it keeps scrolling on its own until the pointer leaves the zone or the drop
  // ends (onDrop / onDragEnd -> stopScroll). No data-portal guard needed here:
  // no inline preview ever starts a drag.
  const handleScrollZoneDragOver = e => {
    _edgeScrollAt(e.clientX, 0); // immediate: reaching the edge mid-drag should scroll at once
  };

  // Hard-stop safety net: a click/tap anywhere in the grid immediately kills any
  // active edge auto-scroll. Without this, a click near the edge that opens a
  // popup (e.g. column settings menu) can leave the rAF loop running forever:
  // browsers only recompute hover state on real pointer movement, so moving
  // onto a popup that appears exactly under the cursor fires no mousemove /
  // mouseleave until the pointer physically moves again - the scroll just
  // keeps going, unnoticed, until the mouse re-crosses the table later. On
  // touch, a single synthesized mousemove (from tap-to-click emulation) can
  // start the scroll with no further mousemove ever following to cancel it,
  // same symptom. Stopping on pointerdown (touchstart normalizes to it) fixes
  // both without affecting legitimate hover-to-scroll or drag-near-edge,
  // since those keep emitting real mousemove and simply re-trigger on the
  // very next event.
  useEffect(() => {
    const el = scrollZoneRef.current;
    if (!el) return;
    el.addEventListener('pointerdown', stopScroll, { passive: true });
    return () => {
      el.removeEventListener('pointerdown', stopScroll);
      if (scrollTimerRef.current) clearTimeout(scrollTimerRef.current);
      if (scrollRafRef.current) cancelAnimationFrame(scrollRafRef.current);
    };
  }, []);

  return { scrollZoneRef, showLeft, showRight, edges, hoverZone, leftInset, handleScrollZoneMouseMove, handleScrollZoneDragOver, stopScroll };
}
