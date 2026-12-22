// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useRef } from 'react';
import { findShellScroller } from '../../hooks/useShellStickyHeader';

// T2058: a horizontal scrollbar pinned to the bottom of the visible screen.
//
// At height Auto the grid's scroll zone grows to its full content and the page
// shell scrolls vertically (T1108), so the zone's own horizontal scrollbar sits
// under the LAST row -- with 300 BOM rows it is thousands of pixels below the
// fold and the only way to reach the right-hand columns is to scroll to the end
// and back (a user, Telegram 2026-10-26). The same happens with a Fixed cap taller
// than the window.
//
// This is a proxy: an empty box as wide as the table inside a scroller as wide as
// the zone, laid over the bottom edge of the visible area and synced both ways
// with the zone's scrollLeft. The decision is purely geometric, so it needs no
// knowledge of the height mode: it shows only while the table overflows
// horizontally AND the native bar is below the visible bottom; once the native
// bar comes on screen the proxy hides and there is never a double bar.
//
// Mouse pointers only: on touch the swipe scrolls the table directly and the
// edge hint (.edablo-scroll-edge) already advertises it.
//
// Positioning is DOM-direct inside a rAF (like the pinned thead in
// useShellStickyHeader) so a scroll does not re-render the grid.
const BAR_H = 16;

export default function StickyHScrollbar({ zoneRef }) {
  const barRef = useRef(null);
  const innerRef = useRef(null);

  useEffect(() => {
    const bar = barRef.current;
    const inner = innerRef.current;
    const zone = zoneRef?.current;
    const host = bar?.parentElement;
    if (!bar || !inner || !zone || !host) return undefined;
    if (typeof window.matchMedia === 'function'
        && !window.matchMedia('(hover: hover) and (pointer: fine)').matches) return undefined;

    const shell = findShellScroller(zone);
    let raf = 0;

    const hide = () => { if (bar.style.display !== 'none') bar.style.display = 'none'; };
    const apply = () => {
      raf = 0;
      if (zone.scrollWidth - zone.clientWidth <= 1) { hide(); return; }
      const zoneRect = zone.getBoundingClientRect();
      if (zoneRect.width === 0) { hide(); return; }          // host hidden (columns not ready)
      const viewBottom = Math.min(window.innerHeight,
        shell ? shell.getBoundingClientRect().bottom : window.innerHeight);
      // Native bar already on screen, or the table has not scrolled into view yet.
      if (zoneRect.bottom <= viewBottom + 1 || zoneRect.top > viewBottom - BAR_H * 3) { hide(); return; }
      const hostRect = host.getBoundingClientRect();
      bar.style.display = 'block';
      bar.style.top = `${Math.round(viewBottom - hostRect.top - BAR_H)}px`;
      bar.style.left = `${Math.round(zoneRect.left - hostRect.left)}px`;
      bar.style.width = `${zone.clientWidth}px`;
      inner.style.width = `${zone.scrollWidth}px`;
      if (Math.abs(bar.scrollLeft - zone.scrollLeft) >= 1) bar.scrollLeft = zone.scrollLeft;
    };
    const schedule = () => { if (!raf) raf = requestAnimationFrame(apply); };

    // Two-way sync; the >=1px guard ends the echo of each write on the other side.
    const onBar = () => { if (Math.abs(zone.scrollLeft - bar.scrollLeft) >= 1) zone.scrollLeft = bar.scrollLeft; };
    const onZone = () => {
      if (bar.style.display !== 'none' && Math.abs(bar.scrollLeft - zone.scrollLeft) >= 1) bar.scrollLeft = zone.scrollLeft;
      schedule();   // a Fixed zone also scrolls vertically -- its bottom moves
    };

    bar.addEventListener('scroll', onBar, { passive: true });
    zone.addEventListener('scroll', onZone, { passive: true });
    if (shell) shell.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(schedule) : null;
    if (ro) {
      ro.observe(zone);
      const table = zone.querySelector('table');
      if (table) ro.observe(table);          // column resize / show / hide changes scrollWidth
      if (shell) ro.observe(shell);
    }
    apply();
    return () => {
      bar.removeEventListener('scroll', onBar);
      zone.removeEventListener('scroll', onZone);
      if (shell) shell.removeEventListener('scroll', schedule);
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
      if (ro) ro.disconnect();
      if (raf) cancelAnimationFrame(raf);
      bar.style.display = 'none';
    };
  }, [zoneRef]);

  return (
    <div
      ref={barRef}
      aria-hidden="true"
      data-testid="sticky-hscrollbar"
      style={{
        display: 'none', position: 'absolute', height: BAR_H, zIndex: 22,
        overflowX: 'scroll', overflowY: 'hidden',
        background: 'var(--surface)', borderTop: '1px solid var(--line)',
      }}
    >
      <div ref={innerRef} style={{ height: 1 }} />
    </div>
  );
}
