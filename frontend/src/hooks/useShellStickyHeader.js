// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect } from 'react';

// T1108: JS-assisted sticky header for the "no inner vertical scroll" case
// (height Auto, non-full-bleed -- the same predicate that disables windowed
// loading). The thead's position:sticky pins to the nearest scroll container,
// which is the grid's own horizontal scroller; in Auto that scroller grows to
// full content and never scrolls vertically, so the sticky is inert and the
// page shell carries the header out of view (verified 2026-08-22 on sandbox:
// Auto = header lost, Fixed/full-bleed = header pinned). This hook pins the
// thead manually with a translateY driven by the shell's scroll position.
// Fixed / full-bleed / legacy capped sizes keep pure CSS sticky and never
// mount a listener (active=false).
//
// Shell detection is by STYLE (overflowY auto/scroll), not by current
// scrollability: at mount the rows may not have loaded yet, so the shell's
// scrollHeight can still equal its clientHeight. The widget's own
// overflow-hidden wrapper is skipped naturally (computed overflowY 'hidden').
// Horizontal alignment is free: the thead stays inside the same horizontal
// scroller, only translated vertically. Header dropdowns/menus are portaled
// (see ColMenu), so the transform cannot trap them.
// T1129 S2: the same style-based walk is reused by TableBody to bind the row
// virtualizer to the shell scroller when the zone has no inner vertical scroll.
export function findShellScroller(startEl) {
  let shell = startEl ? startEl.parentElement : null;
  while (shell && shell !== document.body) {
    const st = getComputedStyle(shell);
    if (st.overflowY === 'auto' || st.overflowY === 'scroll') return shell;
    shell = shell.parentElement;
  }
  return null;
}

// T1204: a zone that OVERFLOWS is not the same thing as a zone that is the
// VIEWPORT its rows are windowed against, and reading the first as the second is
// what fired row-virt-degraded on LIVE for months.
//
// At height Auto the zone grows to its full content. Measured on sandbox (500
// rows, 2026-08-27): mid-growth the zone stands at 26433/26061 -- a 372px
// overflow on a 26000px box, 1.4% -- which clears a bare `scrollHeight >
// clientHeight` test easily. The shell binding was therefore withheld at exactly
// the moment it was needed and the virtualizer stayed bound to a 26061px
// "viewport" in which EVERY row is visible: the window became the whole dataset
// and hit the 400-row cap. Reproduced 3/3 on a plain page load, no clicking, so
// the inherited "click during load" story was never a necessary condition.
//
// A real inner scroller shows only a FRACTION of its content; a box grown to its
// own height shows nearly all of it. Same fixture at height Fixed: 26060/350,
// content 74x the viewport -- that one IS the scroller and must keep the zone
// binding. Requiring the content to exceed the viewport by a quarter separates
// the two without asking the shell anything, so a Fixed cap TALLER than the
// window (26060/1200) still reads as the scroller it is.
export const ZONE_VIEWPORT_RATIO = 1.25;

export function zoneIsOwnViewport(zone) {
  if (!zone) return false;
  const sh = zone.scrollHeight;
  const ch = zone.clientHeight;
  return sh > ch + 2 && sh > ch * ZONE_VIEWPORT_RATIO;
}

// T1627: which element the row virtualizer windows against -- the WHOLE decision,
// in one place, because T1204 left half of it here and half of it inside an effect
// in TableBody.
//
// `zoneGrows` is the widget's own answer to "can this zone ever scroll": it is
// `!allowWindowed` in TableGrid, i.e. `autoHeight && !fullBleed`, the one branch
// whose height cap is Infinity. When it is true the zone will end up exactly as
// tall as its content, so it is not a viewport no matter what it measures right
// now -- and "right now" is the problem the ratio test cannot see past. Measured
// on LIVE 2026-09-08 (northwind/pg_11fdc7, 140px rows): expanding a group takes
// displayItems from 12 to 787, and until the cell has been re-laid-out the zone is
// still ~1700px tall against ~110000px of content. The ratio reads 65, calls the
// zone a scroller, and the binding lands there in the same breath as the growth
// that makes it wrong -- window = whole set, 400-row cap, marker on a build that
// already carried T1204.
//
// Geometry cannot separate "Fixed 350px scroller" from "Auto caught mid-growth":
// both are a short box in front of tall content. The configuration can, and it is
// already computed one component up, where the height cap itself is decided.
// Fixed / full-bleed keep the measurement they always had.
export function pickRowScroller(zone, zoneGrows) {
  if (!zone) return null;
  if (!zoneGrows && zoneIsOwnViewport(zone)) return null;   // the zone itself scrolls
  return findShellScroller(zone);
}

// T2206: the toolbar (user tabs, user dropdowns and the row they share with
// Filter/Sort/Search) rides along with the thead. The maintainer 2026-11-12: on a long
// Auto table the column names stayed but the tabs/dropdowns that FILTER those
// rows scrolled away. The tabs sit inline in the same row as the buttons, so the
// unit that can be pinned is the whole TableToolbar block (toolbarRef).
// It pins only while it is a strip, not a wall: a toolbar taller than this share
// of the shell viewport (a phone with the row wrapped into several lines) keeps
// the old behaviour -- thead alone -- so the rows keep the screen.
export const TOOLBAR_PIN_MAX_SHARE = 0.2;

// Pure geometry, exported for the unit test. All inputs are UNtransformed
// positions in viewport px. Returns the translateY for the toolbar (0 when it is
// not pinned) and for the thead. Both stop at the bottom of their own card, so
// two tables on one page hand over instead of stacking.
export function stickyOffsets({ shellTop, shellHeight, zoneTop, zoneHeight, theadH, toolbarTop = null, toolbarH = 0 }) {
  const pinBar = toolbarTop != null && toolbarH > 0 && toolbarH <= shellHeight * TOOLBAR_PIN_MAX_SHARE;
  const theadMax = Math.max(0, zoneHeight - theadH);
  if (!pinBar) {
    return { bar: 0, thead: Math.min(Math.max(0, shellTop - zoneTop), theadMax) };
  }
  // The bar's travel ends where the card leaves no room under it for the thead.
  const gap = zoneTop - (toolbarTop + toolbarH);          // 0 in TableGrid; kept honest
  const barMax = Math.max(0, gap + zoneHeight - theadH);
  const bar = Math.min(Math.max(0, shellTop - toolbarTop), barMax);
  // thead sits right under the pinned bar: its target top is shellTop + toolbarH.
  const thead = Math.min(Math.max(0, shellTop + toolbarH - zoneTop), theadMax);
  return { bar, thead };
}

const _setY = (el, d) => { el.style.transform = d > 0.5 ? `translateY(${d}px)` : ''; };

export default function useShellStickyHeader(active, zoneRef, toolbarRef = null) {
  useEffect(() => {
    if (!active) return undefined;
    const zone = zoneRef?.current;
    if (!zone) return undefined;
    const shell = findShellScroller(zone);
    if (!shell) return undefined;

    let raf = 0;
    let barY = 0;                                         // our own last write -- untransforms the rect
    let styledBar = null;                                 // the element we last styled: cleanup resets THAT one
    const resetBar = (bar) => {
      if (!bar) return;
      bar.style.transform = ''; bar.style.position = ''; bar.style.zIndex = ''; bar.style.background = '';
    };
    const apply = () => {
      raf = 0;
      const thead = zone.querySelector('table > thead');
      if (!thead) return;
      const bar = toolbarRef?.current || null;
      const zoneRect = zone.getBoundingClientRect();
      const shellRect = shell.getBoundingClientRect();
      const barH = bar ? bar.offsetHeight : 0;
      const { bar: by, thead: ty } = stickyOffsets({
        shellTop: shellRect.top, shellHeight: shell.clientHeight,
        zoneTop: zoneRect.top, zoneHeight: zoneRect.height, theadH: thead.offsetHeight,
        toolbarTop: bar && barH > 0 ? bar.getBoundingClientRect().top - barY : null, toolbarH: barH,
      });
      _setY(thead, ty);
      if (bar) {
        barY = by > 0.5 ? by : 0;
        if (barY) {
          // Above the thead (z 10), frozen cells and the grid's edge-scroll cues
          // (z 20, TableGrid) -- the zone wrapper is not a stacking context, so
          // those compete with the bar directly. Opaque, or rows show through.
          bar.style.position = 'relative'; bar.style.zIndex = '30'; bar.style.background = 'var(--surface)';
          _setY(bar, barY);
          styledBar = bar;
        } else {
          resetBar(bar);
        }
      }
    };
    const onScroll = () => { if (!raf) raf = requestAnimationFrame(apply); };
    shell.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(onScroll) : null;
    if (ro) {
      ro.observe(zone);
      if (toolbarRef?.current) ro.observe(toolbarRef.current);
    }
    apply();
    return () => {
      shell.removeEventListener('scroll', onScroll);
      window.removeEventListener('resize', onScroll);
      if (ro) ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
      const thead = zone.querySelector('table > thead');
      if (thead) thead.style.transform = '';
      resetBar(styledBar);
    };
  }, [active, zoneRef, toolbarRef]);
}
