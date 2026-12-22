// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/CalendarChip.jsx
// T1479 action (4). One event, painted from a row.
//
// This existed twice before the split, verbatim in both places: once inside the
// day cell and once inside the DragOverlay, each rebuilding the same five
// appearance arguments from the same row. Two copies of a paint rule drift; the
// overlay quietly showing a differently-styled chip than the grid is exactly the
// kind of difference nobody reports as a bug.
//
// It reads the CHIP context and cannot reach the grid's -- see gridContext.jsx
// for why that absence is the point rather than an oversight.
import { EventChip, ResizeGrip } from './chips';
import { segmentId, resizeId } from './useCalendarDrag';   // T1804 S3, S4
import { useCalendarChip } from './gridContext';

export default function CalendarChip({ row, compact = false, overlay = false, fallbackId = null, dayKey = null, weekStart = false }) {
  const { canDrag, allowOpenRecord, openRecord, onChipCtxMenu, eventStyle, eventLabel, labelImage, imgSide, evbox, rid, segOf, draggingId, canResize, touchDrag, touchResize } = useCalendarChip();
  // The overlay is the travelling clone: it must not be draggable itself and has
  // nothing to open, so it takes neither handler. Keeping that difference HERE
  // is the whole reason both call sites can now be one component.
  // `fallbackId` preserves the grid's own `'tmp' + j` for a row with no id --
  // the map index is the caller's to know, so it is passed rather than invented.
  const id = overlay ? 'overlay' : (rid(row) ?? fallbackId ?? undefined);
  // T1804 S2. `segOf` says whether this event runs past the day being drawn.
  // The overlay is the travelling clone and belongs to no day, so it asks
  // nothing and keeps painting as one whole chip.
  const seg = overlay ? null : segOf(row, dayKey);
  // T1804 S3. A spanning chip travels now, and both reasons S2 had for refusing
  // it are answered rather than waived:
  //  * dnd-kit keys a draggable by id, and the same row is rendered in several
  //    cells -- so a segment registers as `<rowId>@<dayKey>`, unique per cell.
  //    A point chip keeps its bare id, so the path every calendar is on today is
  //    unchanged down to the string.
  //  * the drop used to write ONE date, which would move a run's start and leave
  //    its end, silently changing its LENGTH. useCalendarDrag now shifts BOTH by
  //    the same number of days, or abandons the move.
  // The day in the id is also what makes the move a SHIFT: grab the Wednesday of
  // a Mon-Fri run, drop it on Thursday, and the whole run moves by one day
  // instead of restarting on Thursday.
  // Still NOT here: resizing a run by its edges. That needs edge handles and a
  // second gesture, and it is the next stage rather than a line in this one.
  const dragId = seg?.multi && dayKey ? segmentId(id, dayKey) : id;
  // Every segment of the run in the air dims, not just the one under the
  // pointer -- see the note at `draggingId` in index.jsx.
  const dimmed = !overlay && draggingId != null && String(id) === draggingId;
  // T1804 S4. A grip only where the run actually ENDS. `seg.first`/`seg.last` are
  // the event's TRUE edges, not the page's, so a run continuing past the visible
  // month grows no handle at the month boundary -- pulling one there would resize
  // an event by the accident of which page you were on.
  // A POINT row gets both grips when the calendar has an end field, and that is
  // deliberate rather than incidental: every row starts as a point, so if a point
  // could not be stretched there would be no way to create a run from the grid at
  // all, and the feature would be reachable only by typing a date into the record.
  // T1812. On a finger UI only a RUN is draggable (move and both edges), by a
  // hold rather than by movement -- see useCalendarDrag. A point chip stays
  // "tap opens the record" there, so it grows no touch grips either: stretching
  // a point into a run by finger is not part of the maintainer's answer.
  const touchRun = !overlay && touchDrag && !!seg?.multi;
  const grips = !overlay && id != null && (canResize || (touchResize && touchRun));
  const gripStart = grips && seg?.first
    ? <ResizeGrip id={resizeId(id, 'start')} side="start" touch={touchRun} label="Change the start date" />
    : null;
  const gripEnd = grips && seg?.last
    ? <ResizeGrip id={resizeId(id, 'end')} side="end" touch={touchRun} label="Change the end date" />
    : null;
  return (
    <EventChip
      overlay={overlay}
      rowId={dragId}
      dimmed={dimmed}
      gripStart={gripStart} gripEnd={gripEnd}
      seg={seg}
      weekStart={weekStart}
      canDrag={overlay ? false : (canDrag || touchRun)}
      touchHold={touchRun}
      allowOpen={overlay ? false : allowOpenRecord !== false}
      compact={compact}
      onOpen={overlay ? undefined : () => openRecord(row)}
      onCtxMenu={overlay ? undefined : (e) => onChipCtxMenu(e, row)}
      st={eventStyle(row)} label={eventLabel(row)} img={labelImage(row)} imgSide={imgSide} box={evbox} />
  );
}
