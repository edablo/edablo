// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/chips.jsx -- the two leaf components a calendar cell is made
// of (T1179 S4, split out of index.jsx at 1682 lines).
//
// Both are presentational and stateless: DayCell is the droppable square,
// EventChip is one entry drawn inside it. Neither reads calendar state -- every
// pixel arrives as a prop -- which is why they can live outside the widget at
// all, and why they are the cheapest 60 lines to take out of a 1682-line file.

import { useRef } from 'react';
import { useDraggable, useDroppable } from '@dnd-kit/core';
import { longPressProps, MOVE_PX } from '../../utils/longPress';   // T1346, T1812
import { evBox } from './constants';

// droppable entirely (drag off / lookup-link read-only).
// T2050: `blocked` = a special day in 'block' mode. It STAYS a drop target, so
// the drop reaches handleDragEnd and is refused there with a toast -- a disabled
// droppable would just swallow the drop in silence. The hover ring turns danger
// so the refusal is visible before the hand lets go. `style`/`title` carry the
// marker background and the label for cells too narrow to print it.
export function DayCell({ dropKey, canDrop, className, children, blocked = false, style, title }) {
  const { isOver, setNodeRef } = useDroppable({ id: dropKey, disabled: !canDrop });
  return (
    <div ref={setNodeRef} style={style} title={title}
      className={className + (isOver && canDrop ? (blocked ? ' ring-2 ring-inset ring-danger/70' : ' ring-2 ring-inset ring-accent/50') : '')}>
      {children}
    </div>
  );
}

// T1804 S4. One resize handle: the grip at an end of a run.
//
// A NESTED DRAGGABLE, and the two guards below are what make that safe. The chip
// is itself draggable, so a pointerdown on the grip would otherwise start BOTH
// gestures -- dnd-kit would have two active draggables from one press and the
// drop would resolve against whichever won. `stopPropagation` on pointerdown
// keeps the press from reaching the chip's own listener; `e.stopPropagation()`
// on click keeps the grip from opening the record.
//
// WHY A BUTTON WITH NO LABEL. It is a 6px grip, so the accessible name is the
// only thing a screen reader has -- hence an explicit aria-label naming the edge,
// and `title` for the mouse. It is not an icon: lucide has no 2px-wide glyph and
// a real icon at this size reads as a smudge.
//
// T1812: `touch` = the finger variant. A 6px grip is not something a finger can
// find, so the HIT ZONE widens to 24px while the visible bar stays a thin line at
// the chip's edge. Not 40px: the chip itself is 16-28px tall and a phone month
// cell ~53px wide, so a 40px zone would cover the whole chip (leaving nothing to
// hold for a move) or spill onto the chip stacked above/below it. Width is the
// only direction with room. The grip is held like the chip (500 ms), and its
// touchstart is claimed first -- dnd-kit marks the native event, so the chip's
// own sensor stands down -- which is what keeps a grip hold from moving the run.
// `touch-action: manipulation`, not `none`: until the hold completes, a swipe
// that starts on a grip must still scroll the page (T711).
export function ResizeGrip({ id, side, label, touch = false }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id });
  const lz = listeners || {};
  const bar = 'rounded-lg transition-colors ' + (isDragging ? 'bg-current/70 ' : 'bg-current/30 hover:bg-current/60 ');
  return (
    <span ref={setNodeRef} role="button" tabIndex={-1}
      aria-label={label} title={label}
      className={touch
        ? 'shrink-0 self-stretch w-6 flex cursor-ew-resize ' + (side === 'start' ? 'justify-start -ml-0.5 ' : 'justify-end -mr-0.5 ')
        : 'shrink-0 self-stretch w-1.5 cursor-ew-resize ' + bar + (side === 'start' ? '-ml-0.5 mr-0.5 ' : 'ml-0.5 -mr-0.5 ')}
      style={{ touchAction: touch ? 'manipulation' : 'none' }}
      {...attributes} {...lz}
      onPointerDown={(e) => { e.stopPropagation(); lz.onPointerDown?.(e); }}
      onClick={(e) => { e.stopPropagation(); }}>
      {touch ? <span aria-hidden="true" className={'w-1 self-stretch ' + bar} /> : null}
    </span>
  );
}

// One event chip. Draggable when canDrag; click opens the record only when
// allowOpen (T994: the shared sensor's activation — movement on a mouse, a hold
// on touch — keeps click vs drag apart).
// The source chip dims while its DragOverlay clone travels. `compact` = the
// T274 collapsed-weekend mode: tighter gap/padding so the narrow column spends
// its pixels on content, not on padding.
export function EventChip({ rowId, canDrag, allowOpen, onOpen, onCtxMenu, st, label, img, imgSide, box, compact = false, overlay = false, detached = false, seg = null, weekStart = false, dimmed = false, gripStart = null, gripEnd = null, touchHold = false }) {
  // `detached` = a copy living outside the dnd context (the T277 day popover);
  // the row id must not be registered twice. Purely BEHAVIOURAL: it must not
  // touch a single class, because a popover chip has to look pixel-identical to
  // the one in the grid it was opened from.
  // `box` = the EVENT_SIZE entry (T280). Its three numbers ride in INLINE STYLE,
  // never in a class: Tailwind's arbitrary values (`text-2xs`) are compiled
  // from source at build time, so a template-built class name resolves to no CSS
  // at all -- the chip would silently fall back to inherited sizing.
  // `st` is spread WHOLE (T866). eventStyle() hands over more than the three
  // colours the eye sees: a rule marked Blinking rides along as an inline
  // `animation` plus the --edablo-blink-* custom properties its keyframes read
  // (T773 S2). Naming keys here dropped exactly those, so a blinking rule sat
  // still on the calendar while every other renderer pulsed. Chip geometry is
  // applied AFTER the spread, so box sizing always wins over the colour object.
  const b = box || evBox('M');
  const off = overlay || detached;
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: String(rowId), disabled: !canDrag || off });
  // T1346: the event menu opened ONLY from onContextMenu, which a finger never
  // fires -- long-press is its touch twin (utils/longPress). dnd-kit's activator
  // also listens on pointerdown, so the two are chained, not overwritten.
  //
  // T1812: on a `touchHold` chip the SAME hold also lifts the chip (both are
  // 500 ms), so the menu cannot open on the timer -- it would pop up under a
  // finger that is about to drag. It is DEFERRED to the lift instead: hold and
  // let go in place = the menu, exactly as before; hold and move past MOVE_PX =
  // a drag, and the menu is dropped. A drop on the origin day writes nothing
  // (useCalendarDrag), so the in-place case costs no PATCH. longPress still
  // swallows the click that follows, so neither outcome also opens the record.
  const held = useRef(null);   // { x, y, moved, menu } for the press in progress
  const lp = longPressProps(touchHold && onCtxMenu ? (e) => { if (held.current) held.current.menu = e; } : onCtxMenu);
  const hold = touchHold && onCtxMenu ? {
    onPointerDown: (e) => { held.current = e.pointerType === 'touch' && e.isPrimary ? { x: e.clientX, y: e.clientY, moved: false, menu: null } : null; },
    onPointerMove: (e) => {
      const h = held.current;
      if (h && (Math.abs(e.clientX - h.x) > MOVE_PX || Math.abs(e.clientY - h.y) > MOVE_PX)) h.moved = true;
    },
    onPointerUp: () => { const h = held.current; held.current = null; if (h?.menu && !h.moved) onCtxMenu(h.menu); },
    onPointerCancel: () => { held.current = null; },
  } : {};
  const dnd = off ? {} : (listeners || {});
  const chain = (...fs) => fs.some(Boolean) ? ((e) => { fs.forEach((f) => f?.(e)); }) : undefined;
  const pointerHandlers = {
    onPointerDown: chain(dnd.onPointerDown, lp.onPointerDown, hold.onPointerDown),
    onPointerMove: chain(dnd.onPointerMove, lp.onPointerMove, hold.onPointerMove),
    onPointerUp: chain(dnd.onPointerUp, lp.onPointerUp, hold.onPointerUp),
    onPointerCancel: chain(dnd.onPointerCancel, lp.onPointerCancel, hold.onPointerCancel),
    onPointerLeave: chain(dnd.onPointerLeave, lp.onPointerLeave),
  };
  const restListeners = Object.fromEntries(Object.entries(dnd).filter(([k]) => !(k in pointerHandlers)));
  // T1804 S2: a multi-day event is drawn once per day it covers, so the SAME
  // event now appears in several cells. Two rules make that read as one run
  // rather than as several identical events:
  //   * the edges that continue are SQUARE. A chip rounded on all four corners
  //     in the middle of a run says "this ends here", five times over.
  //   * the label is written on the first day of the run and again on the first
  //     column of each week row, never in between. Repeating it in every cell is
  //     what makes three days of one meeting look like three meetings; leaving
  //     it off entirely leaves a week row whose bar arrives unnamed. Both edges
  //     of that trade are in `weekStart`, which the GRID knows and the chip does
  //     not -- hence a prop rather than a lookup.
  // The hover title carries the label on every segment regardless, so the middle
  // of a run is never unidentifiable.
  const span   = !!seg?.multi;
  const roundL = !span || seg.first ? 'rounded-l-lg ' : 'rounded-l-none ';
  const roundR = !span || seg.last  ? 'rounded-r-lg ' : 'rounded-r-none ';
  const showLabel = !span || seg.first || weekStart;
  const Thumb = img ? (
    <img src={img} alt="" loading="lazy"
      style={{ width: b.img, height: b.img }}
      className="shrink-0 rounded-lg object-cover bg-black/10"
      onError={(e) => { e.currentTarget.style.display = 'none'; }} />
  ) : null;
  return (
    <button ref={off ? undefined : setNodeRef} type="button"
      onClick={allowOpen ? onOpen : undefined}
      onContextMenu={onCtxMenu}
      title={label}
      style={{ ...st, minHeight: b.h, fontSize: b.text, touchAction: canDrag ? (touchHold ? 'manipulation' : 'none') : undefined }}
      className={'flex items-center text-left leading-tight py-px overflow-hidden transition-opacity '
        + roundL + roundR
        + (compact ? 'gap-0.5 px-0.5 ' : 'gap-0.5 px-1 ')
        + (allowOpen ? 'hover:opacity-90 ' : 'cursor-default ')
        + (isDragging || dimmed ? 'opacity-40 ' : '')
        + (overlay ? 'shadow-menu ' : '')}
      {...(off ? {} : attributes)} {...restListeners} {...pointerHandlers}>
      {/* T1804 S4: the grips sit INSIDE the chip and only at the run's real ends --
          `gripStart` is passed only on the first segment, `gripEnd` only on the
          last. A grip on a middle segment would offer to move an edge that is not
          there. The maintainer chose flat edges over a continuous bar (2026-09-22), so the
          two ends are two different cells and each carries its own. */}
      {gripStart}
      {imgSide === 'left' && showLabel && Thumb}
      {/* The span stays even when unlabelled: it is what holds the bar at the
          chip's height, so a continuation segment lines up with the labelled one
          beside it instead of collapsing to a sliver. */}
      <span className="min-w-0 flex-1 truncate">{showLabel ? label : ''}</span>
      {imgSide === 'right' && showLabel && Thumb}
      {gripEnd}
    </button>
  );
}
