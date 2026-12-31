// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/useHeightCap.js
// T80 S5: shared "Auto / Fixed" widget height for the content list views
// (list / gallery / miniatures). Table and Kanban keep their own equivalent
// logic; this unifies the three that previously either filled the cell
// (list/gallery) or used a S/M/L/XL maxHeight enum (miniatures).
//
// Model (matches Table): the widget measures its scroll content and reports a
// grid-row count via onHeightChange so InterfaceCanvas sizes the cell.
//   - Auto  -> the widget fits its content, capped at the viewport bottom.
//   - Fixed -> the widget is capped at `heightCap` px (set by dragging the
//     widget's bottom edge); shorter content shrinks the widget, taller
//     content scrolls inside.
//
// Returns `scrollCapPx` = the px max-height to clamp the scroll area with.
//
// Refs to wire in the renderer:
//   rootRef   -> the outermost h-full flex-col container
//   scrollRef -> the flex-1 overflow-y-auto scroll area (its scrollHeight is the
//                true content height even while clamped)
// contentKey  -> a value that changes whenever the content height could change
//                from data (e.g. the row count / render-item count). It is a
//                fast path, NOT the only signal: the scroll area is observed for
//                width changes (gallery re-flows) and its CHILDREN are observed
//                for height changes, so a body that grows on its own (Levels
//                expanding a node, an async child load) re-measures without the
//                renderer having to encode that growth in contentKey (T1127).
import { useEffect, useRef, useState } from 'react';
import { ROW_HEIGHT, MARGIN } from '../constants';

const ROW_PX = ROW_HEIGHT + MARGIN[1]; // grid pitch (T94: 6+8=14, was 28) -- single source of truth
// Back-compat for miniatures' dropped S/M/L/XL maxHeight presets (px).
const LEGACY_PX = { S: 160, M: 320, L: 480, XL: 640 };
const FALLBACK_PX = 480;

// Auto fill cap: from a widget's top edge down to the bottom of the viewport --
// what a FULL-BLEED Auto widget may grow to before it starts scrolling inside.
// Exported because the Calendar cannot use this hook (it computes its content
// height from explicit grid rows, not from a measured scroll area) but its
// ceiling has to be the SAME number: two answers to "how tall may a full-bleed
// Auto widget get" is exactly how they drift. Before T867 the calendar derived
// its own from a chip count and capped a whole WEEK at ~198px while the rest of
// the viewport stayed blank -- see the ceiling comment in Calendar/index.jsx.
export function viewportFillCapPx(el) {
  if (typeof window === 'undefined') return 600;
  const top = el?.getBoundingClientRect().top ?? 120;
  return Math.max(200, window.innerHeight - top - 16);
}

// True content height of a scroll area. `element.scrollHeight` is FLOORED by the
// element's own clientHeight, so once the cell has been grown to fit N cards and
// the content then shrinks (e.g. a linked record unlinked) scrollHeight keeps
// returning the stale tall value -> the widget never shrinks until a reload
// re-mounts it small (the "height ratchet"). Measuring the span of the scroll
// area's element children instead yields the real content height regardless of
// the (possibly stale-tall) viewport: the card grid / card stack shrink-wraps its
// rows, and the virtualized list's inner sizer carries an explicit total height.
// Falls back to scrollHeight when there are no element children.
export function measureContentHeight(s) {
  const kids = s.children;
  if (!kids || kids.length === 0) return s.scrollHeight;
  const sTop = s.getBoundingClientRect().top - s.scrollTop; // content origin in viewport coords
  let maxBottom = 0;
  for (let i = 0; i < kids.length; i++) {
    const rel = kids[i].getBoundingClientRect().bottom - sTop;
    if (rel > maxBottom) maxBottom = rel;
  }
  const pb = parseFloat(getComputedStyle(s).paddingBottom) || 0;
  return Math.max(0, Math.round(maxBottom + pb));
}

export function useHeightCap({ config = {}, onHeightChange, rootRef, scrollRef, contentKey = 0, ready = true, defaultAuto = false, fullBleed = false }) {
  const auto   = config.autoHeight ?? (config.widgetSize === 'XL' || config.maxHeight === 'XL' || defaultAuto);
  const capCfg = config.heightCap;
  const legacy = LEGACY_PX[config.maxHeight] ?? FALLBACK_PX;

  const onHCRef = useRef(onHeightChange);
  useEffect(() => { onHCRef.current = onHeightChange; }, [onHeightChange]);

  const [contentPx, setContentPx] = useState(0);
  const [chromePx,  setChromePx]  = useState(0);
  const [padTolPx,  setPadTolPx]  = useState(8); // scroll area's own vertical padding -- overflow within this is clipped, not scrolled
  const [vpTick,    setVpTick]    = useState(0);

  // Measure the scroll content height + the chrome above the scroll area.
  // scrollHeight reflects the FULL content even while the area is clamped, so it
  // is independent of the cell size we report -> no feedback loop. Re-measures
  // on data change (contentKey in deps), on scroll-area resize (width / cell)
  // and on CONTENT resize (the children, see T1127 below).
  useEffect(() => {
    const s = scrollRef?.current; if (!s || !ready) return;
    const measure = () => {
      setContentPx(measureContentHeight(s));
      const cs = getComputedStyle(s);
      setPadTolPx(Math.ceil((parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0)));
      const r = rootRef?.current;
      if (r) setChromePx(Math.max(0, Math.round(s.getBoundingClientRect().top - r.getBoundingClientRect().top)));
    };
    // Coalesce to one measurement per frame: the observers below can fire
    // several times in a single frame (content child, scroll area, then the
    // cell-resize echo of our own report), and measuring synchronously inside a
    // ResizeObserver callback is what produces "ResizeObserver loop completed
    // with undelivered notifications".
    let frame = 0;
    const schedule = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; measure(); });
    };
    measure();
    const ro = new ResizeObserver(schedule);
    ro.observe(s);
    // T1127: ALSO observe the content wrapper(s). A ResizeObserver reports the
    // observed element's OWN box, and the scroll area's box is pinned -- by
    // maxHeight in Fixed, by flex-1 inside the h-full root in Auto -- so content
    // that grows without changing contentKey resized nothing this hook watched.
    // That is exactly Levels: LevelsTree owns its expansion state and its lazily
    // fetched children, while ListView's contentKey counts ROOT rows only, so
    // expanding a node left Fixed clipping with no scrollbar (contentPx stale
    // below the cap -> overflowY 'hidden') and Auto never growing the cell.
    // The children shrink-wrap their content (tree root div, card stack, gallery
    // grid, the virtualizer's explicit-height sizer), so THEIR box is the content
    // height -- the same reason RecordDetailView had to hang scrollRef on an
    // inner auto-height div instead of its capped box. contentKey stays as the
    // cheap fast path; it is simply no longer the only signal.
    const observeKids = () => { for (let i = 0; i < s.children.length; i++) ro.observe(s.children[i]); };
    observeKids();
    // Every consumer swaps its child wholesale between the loading placeholder,
    // the empty state and the real body, so a swapped-in node needs its own
    // observation (re-observing an already observed element is a no-op).
    const mo = new MutationObserver(() => { observeKids(); schedule(); });
    mo.observe(s, { childList: true });
    return () => { if (frame) cancelAnimationFrame(frame); mo.disconnect(); ro.disconnect(); };
  }, [scrollRef, rootRef, contentKey, ready]);

  // Viewport resize -> recompute the Auto fill cap.
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const on = () => setVpTick((t) => t + 1);
    window.addEventListener('resize', on);
    return () => window.removeEventListener('resize', on);
  }, []);

  // Auto fill cap: from the widget's top edge down to the viewport bottom.
  const fillCap = viewportFillCapPx(rootRef?.current);
  // Full-bleed widgets fill the viewport and scroll INSIDE (internal scroll, like
  // a full-page table). Non-full-bleed Auto grows to the FULL content -> the PAGE
  // scrolls (no inner scroll). Fixed caps at heightCap (inner scroll within).
  // NOTE: a non-full-bleed Auto List has no inner scroll -> its virtualizer renders
  // every row; use Fixed (or full-bleed) for very large lists.
  const totalCap    = fullBleed ? fillCap : (auto ? Infinity : (capCfg != null ? capCfg : legacy));
  const scrollCapPx = (auto && !fullBleed) ? undefined : Math.max(48, Math.round(totalCap - chromePx));
  // overflowY for the scroll area. A clamped area (scrollCapPx != null) must NOT
  // show a scrollbar when only the area's own padding / sub-pixel rounding spills
  // past the cap -- there is nothing real to reveal, just whitespace. Scroll only
  // once the content genuinely exceeds the cap by more than one padding's worth;
  // otherwise clip the few px. A list row is >= ~24px, so a real hidden row still
  // trips the bar, while padding-only overflow does not. Auto (no cap) keeps
  // page-scroll ('visible'), unchanged.
  const overflowY = scrollCapPx == null
    ? 'visible'
    : (contentPx > scrollCapPx + Math.max(4, padTolPx) ? 'auto' : 'hidden');

  // Report the widget's grid-row height.
  useEffect(() => {
    const cb = onHCRef.current; if (!cb) return;
    // No real content yet -- still loading (!ready) or genuinely empty
    // (contentKey === 0). In that state the scroll area renders a CELL-FILLING
    // placeholder (h-full spinner / "No records") whose measured height tracks the
    // CELL, not the content -> in Fixed it would inflate the reported height and
    // get latched as the widget size (the "widget grows past its content on
    // refresh" bug). Report a minimal height (chrome + a short placeholder) and let
    // the real measurement drive once content exists. This mirrors how Table
    // (naturalHeight) and Kanban (column-body scrollHeight) size from INTRINSIC
    // content, never from a box stretched to fill the cell.
    if (!ready || contentKey === 0) {
      // T2742: loaded and EMPTY is an answer, not a wait. Fixed used to reserve its whole cap
      // here too, so an empty list left a gap as tall as a full one.
      if (ready && !auto && !fullBleed) {
        const px = Math.min(totalCap, chromePx + 72);
        cb(Math.max(4, Math.ceil((px + MARGIN[1]) / ROW_PX)), px, true);
        return;
      }
      // Fixed: reserve the KNOWN cap height during loading instead of a minimal
      // placeholder, so the cell doesn't start small and visibly GROW as the rows /
      // image stream in (the "sometimes grows immediately on load" reflow). The cap
      // is a constant reported directly -- NOT a measurement of the cell-filling
      // h-full placeholder this gate originally guarded against -- so it can't
      // inflate. Once content exists, min(content, cap) below can still settle DOWN
      // (cap > content) but never jumps UP. Auto has no fixed size to reserve, so it
      // keeps the minimal placeholder.
      if (!auto && Number.isFinite(totalCap)) {
        cb(Math.max(4, Math.round(totalCap / ROW_PX)), totalCap, false);   // T1588: arg 3 = settled?
        return;
      }
      const phPx = chromePx + 40;
      cb(Math.max(4, Math.ceil((phPx + MARGIN[1]) / ROW_PX)), phPx, false);   // T1588
      return;
    }
    const shown = scrollCapPx == null ? contentPx : Math.min(contentPx, scrollCapPx);
    // arg 2 = exact content px, so a wrapper (LinkedViewWidget) can sum
    // header+content and round to grid rows ONCE instead of adding two
    // separately-ceiled row counts (which left ~1 empty row on a compact card).
    // T1588: arg 3 says this report is SETTLED (ready && contentKey > 0). The
    // canvas holds a floor under the cell until it sees this, then lets go and
    // remembers the value. Additive -- callers that read two arguments are
    // unaffected.
    const px = chromePx + shown;
    cb(Math.max(4, Math.ceil((px + MARGIN[1]) / ROW_PX)), px, true);
  }, [contentPx, chromePx, scrollCapPx, vpTick, ready, contentKey]); // eslint-disable-line react-hooks/exhaustive-deps

  return { scrollCapPx, auto, overflowY };
}
