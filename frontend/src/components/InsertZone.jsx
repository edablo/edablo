// SPDX-License-Identifier: AGPL-3.0-or-later
// components/InsertZone.jsx
// Reveals the insert affordance (line + "+" circle) only when the pointer is
// directly over the narrow zone around the "+" button (~48 px), NOT when
// hovering anywhere in the parent section.
//
// T1295: `revealed` is the second way in. The hover reveal answers "can I
// insert HERE", but it cannot answer "where are the insert points at all" --
// the target is invisible AND 48 px wide AND sits in the horizontal middle of
// a gap, so finding one means sweeping the canvas blind. The Topbar's layout-
// guides toggle (state/layoutGuides.js since T2305, the same one that outlines widgets) now
// also lifts every zone to a faint always-on state: one switch, one idea --
// "show me the skeleton of this page". Hover still wins over revealed, so the
// zone under the pointer stays the loudest thing on screen.
//
// Previous implementation used Tailwind group/group-hover, which was inherited
// from the parent <section class="... group ..."> in SectionedCanvas — causing
// ALL insert zones in a section to appear on any section hover. Fixed by
// switching to React state (onMouseEnter/onMouseLeave) so the reveal is fully
// isolated from ancestor group classes.
//
// T1914 (the maintainer, 2026-10-17): asked to make the circle always visible, he chose
// to KEEP hover-only -- the layout-guides toggle above is the always-visible
// mode, and the tester is told where it is. Do not make the resting state
// visible again without asking him.
//
// Hit zone: 48 px wide (the button), overflow:visible.
// Visual line: 220 px wide, pointer-events:none — extends beyond the hit zone
// so it looks the same as before but doesn't steal mouse events from neighbours.
//
// T2507: `shiftPx` moves the zone aside when a widget's lower right corner stands
// under it (utils/insertZoneShift.js) -- the corner is the only place to resize from.
import { useState } from 'react';
import { Plus } from 'lucide-react';

export default function InsertZone({ yPx, onClick, active = false, revealed = false, shiftPx = 0 }) {
  const [hovered, setHovered] = useState(false);

  return (
    <div data-tour="addwidget" style={{ position: 'absolute', left: 0, right: 0, top: yPx, height: 0, zIndex: 20, overflow: 'visible' }}>
      {/* Narrow hover/click zone — ~48 px centered on the + button */}
      <div
        style={{
          position: 'absolute', left: `calc(50% + ${shiftPx}px)`, transform: 'translateX(-50%)',
          top: -12, height: 24, width: 48,
          overflow: 'visible',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          cursor: 'pointer',
        }}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        onClick={onClick}
      >
        {/* Full-width line — centered, extends beyond the 48 px hit zone.
            pointer-events:none so moving onto the line doesn't re-trigger hover. */}
        <div style={{
          position: 'absolute', left: '50%', transform: 'translateX(-50%)',
          width: 220, height: 1, pointerEvents: 'none',
          backgroundColor: active ? 'var(--accent)'
            : hovered ? 'rgb(var(--accent-rgb) / 0.5)'
              : revealed ? 'rgb(var(--accent-rgb) / 0.25)' : 'transparent',
          transition: 'background-color 150ms',
        }} />

        {/* + circle — sits above the line via z-index */}
        <div
          style={{ position: 'relative', zIndex: 1 }}
          className={`w-5 h-5 rounded-full border flex items-center justify-center shrink-0 transition-all duration-150 ${
            active
              ? 'border-accent-strong bg-accent opacity-100'
              : hovered
                ? 'border-accent/60 bg-surface opacity-100 shadow-sm'
                : revealed
                  ? 'border-accent/60 bg-surface opacity-40'
                  : 'border-accent/60 bg-surface opacity-0'
          }`}
        >
          <Plus size={12} strokeWidth={2.5} className={active ? 'text-accent-fg' : 'text-accent'} />
        </div>
      </div>
    </div>
  );
}
