// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/gridContext.js
// T1479 action (4). TWO boundaries, deliberately not one.
//
// WHY A CONTEXT AND NOT A COMPONENT WITH PROPS. The audit asked for a
// `MonthGrid.jsx` cut out of Calendar/index.jsx. Measured before cutting, that
// block is 99 lines closing over 33 names from the component scope -- 3.0 lines
// per name. Two seams cut elsewhere the same day scored 11/1 and 7/1. A child
// taking 33 props is what this very ticket calls a failure ("79-prop children
// are the sign that TableGridModals was moved lines, not a seam"), so cutting it
// literally would have committed the mistake the ticket exists to fix.
//
// WHY TWO AND NOT ONE. A single context turning 33 props into 33 names reachable
// through `useContext` hides the coupling instead of removing it -- the ticket
// names that failure too ("one shared context puts every name from someone
// else's boundary within a neighbour's reach"). The 33 split cleanly along a
// real line, so they are two contexts:
//
//   CHIP  -- everything needed to paint ONE event from a row, and nothing about
//            where it sits. Consumed by CalendarChip, which the grid renders in
//            its day cells AND the drag overlay renders while dragging. Those
//            two call sites were duplicated before this split.
//   GRID  -- the geometry and the DAY-level actions. Consumed by MonthGrid.
//
// WHAT IS DELIBERATELY NOT HERE, because the absences are what prove the
// boundary is real:
//   * MonthGrid cannot reach `eventStyle`, `eventLabel`, `labelImage`, `imgSide`
//     or `evbox`. It renders <CalendarChip row=… /> and does not know how a chip
//     is painted. Ask it for a colour and it has nowhere to look.
//   * CalendarChip cannot reach `visibleCells`, `colTemplate`, `byDay`, `cursor`
//     or any handler that takes a DAY. It is given a row and cannot find out
//     which cell it landed in.
//   * Neither holds the toolbar, the popovers, the filter bar or the write
//     helpers. Those never crossed this boundary and are not invited now.
//
// T1804 S3 ADDED ONE NAME TO CHIP, AND THE SHAPE OF IT IS THE POINT.
// A multi-day event is drawn once per day it covers, so one row is several
// chips. dnd-kit's `isDragging` is per DRAGGABLE, so left to it, grabbing a
// five-day event dims ONE cell and leaves four looking untouched while the
// overlay carries the whole thing away. The fix needs a chip to know whether the
// row it paints is the one in the air -- so CHIP gained `draggingId`, a STRING
// ID and deliberately not `dragRow` itself. With the id, a chip can answer "is
// this me?" and nothing else; with the row it could read another event's fields,
// and the boundary above would be a comment rather than a fact. Same reason
// `segOf(row, key)` takes the day as an argument instead of handing the chip the
// grid: a chip still cannot find out which cell it landed in.
//
// A CONTEXT IS FOR WHAT VARIES PER RENDER. Anything constant belongs in an
// import: `ymd`, `isWknd` and `DAY_ACTION_CLS` are module constants, so MonthGrid
// imports them rather than receiving them through here. Passing a constant
// through a context widens the boundary for nothing -- it adds a name the
// consumer can reach without adding a thing the consumer could not have got
// itself.
//
// Both values are memoised by the provider side in index.jsx: a fresh object per
// render would re-render every consumer on every keystroke, and a literal
// default in a destructure would do the same thing more quietly
// (check_config_defaults, KL-698).
import { createContext, useContext } from 'react';

const ChipCtx = createContext(null);
const GridCtx = createContext(null);

export function CalendarChipProvider({ value, children }) {
  return <ChipCtx.Provider value={value}>{children}</ChipCtx.Provider>;
}

/** How to paint one event. Never where it sits. */
export function useCalendarChip() {
  const v = useContext(ChipCtx);
  if (!v) throw new Error('useCalendarChip outside CalendarChipProvider');
  return v;
}

export function CalendarGridProvider({ value, children }) {
  return <GridCtx.Provider value={value}>{children}</GridCtx.Provider>;
}

/** Where the days sit, and what a DAY can do. Never how an event is painted. */
export function useCalendarGrid() {
  const v = useContext(GridCtx);
  if (!v) throw new Error('useCalendarGrid outside CalendarGridProvider');
  return v;
}
