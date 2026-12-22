// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useDayPopover.js
// T1479 action (4), third Calendar seam: the "+N more" day popover.
//
// T277: the overflow marker used to be a dead end -- events past the chip budget
// had no reachable path in the UI at all. It is a button now, and it opens a day
// popover with the full list. Portalled to body on purpose: every day cell is
// overflow-hidden, so an inline popover would be clipped by the very cell that
// could not fit the events it exists to show.
//
// What was invisible while this sat 500 lines from the JSX that reads it:
//
//  * THE HEIGHT IS MEASURED, NOT GUESSED, and the first cut proves why. It used
//    a fixed 280px estimate while the box could grow to 60vh: it concluded "fits
//    below", anchored there, ran off the bottom of the screen -- and the inner
//    scroll container never engaged, because its own max-height was larger than
//    the space actually left for it. Every number here is derived from the
//    anchor rect and the viewport.
//  * THE FLIP IS CONDITIONAL ON `above` BEING GENUINELY BIGGER. `below < min(cap,
//    above)` -- not `below < cap` -- so a popover never flips into a space that
//    is just as cramped, which would move it for nothing.
//  * WIDTH FOLLOWS THE TRIGGER, with a 260px floor: a popover narrower than the
//    cell that opened it reads as a different control, and a 52px collapsed
//    weekend column would otherwise produce something unreadable.
//  * ⚠ CLOSING NULLS THE WHOLE OBJECT, AND HERE THAT IS CORRECT -- which is the
//    exact INVERSE of the trap in KL-757. There, an anchor arrived once from a
//    `ref` callback at mount, so nulling it destroyed the only copy and the
//    surface opened exactly once per page load. Here the anchor is RECOMPUTED by
//    `openDayPop` from the click event every single time, so there is nothing to
//    preserve. Applying KL-757 blindly to this hook would be the error.
//  * A REPAINT CLOSES IT, because the cell it is anchored to has moved.

import { useState, useCallback, useEffect } from 'react';
import { monthName } from '../../utils/calendarLabels';
import useEscapeKey from '../../hooks/useEscapeKey';
import { ymd } from './constants';

export default function useDayPopover({ i18n, cursor, weekendMode, size, scale, customDays, customWeeks }) {
  const [dayPop, setDayPop] = useState(null);   // { key, label, x, y, w, maxH }
  const openDayPop = useCallback((e, d) => {
    const r = e.currentTarget.getBoundingClientRect();
    const M = 8;                                // keep clear of the viewport edge
    // Width follows the cell that opened it -- a popover narrower than its own
    // trigger reads as a different control -- with a floor so a 52px collapsed
    // weekend column still yields something readable. Being portalled, it is
    // bounded by the VIEWPORT, not by the column it came from.
    const w = Math.min(Math.max(r.width, 260), window.innerWidth - 2 * M);
    // Height must come from the room ACTUALLY free beside the anchor, capped at
    // 60vh. The first cut used a fixed 280px guess while the box could grow to
    // 60vh: it concluded "fits below", anchored there, and then ran off the
    // bottom of the screen -- and the scroll container never engaged, because
    // its own max-height was larger than the space left for it.
    const cap   = window.innerHeight * 0.6;
    const below = window.innerHeight - r.bottom - M - 4;
    const above = r.top - M - 4;
    const flip  = below < Math.min(cap, above);   // only when above truly offers more
    const maxH  = Math.max(160, Math.min(cap, flip ? above : below));
    const x = Math.max(M, Math.min(r.left, window.innerWidth - w - M));
    const y = flip ? Math.max(M, r.top - 4 - maxH) : r.bottom + 4;
    setDayPop({ key: ymd(d), label: `${d.getDate()} ${monthName(i18n.language, d.getMonth())}`, x, y, w, maxH });
  }, [i18n.language]);
  // Anything that repaints the grid under the popover invalidates its anchor.
  useEffect(() => { setDayPop(null); }, [cursor, weekendMode, size, scale, customDays, customWeeks]);
  useEscapeKey(() => setDayPop(null), !!dayPop);

  // Closing is a plain reset: `openDayPop` rebuilds every field of this object
  // from the click that opens it, so there is no anchor here to preserve.
  const closeDayPop = useCallback(() => setDayPop(null), []);

  return { dayPop, openDayPop, closeDayPop };
}
