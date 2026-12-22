// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/useSchedulerWindow.js (T1572)
 *
 * The visible time window as the two things `useSchemaThenRows` needs: a
 * narrowing built from the schema, and the key that says when it moved.
 *
 * They are returned together because keeping them together is the subtle part.
 * The narrowing has to be a FUNCTION (the field's uidt decides whether a date
 * bound may be sent at all, and the uidt arrives in the schema request made one
 * line before the rows), and a function cannot be a dependency -- an inline
 * arrow rebuilds every render and re-fetches forever, KL-698. So the KEY is what
 * triggers the refetch, and it is also the dedup the ticket asks for: scrolling
 * that lands on the same window changes nothing and costs nothing, without a
 * timer anywhere.
 *
 * The bound is `win.end - 1` because the window is half-open [start, end): the
 * last millisecond belongs to it and the next day does not.
 */
import { useMemo } from 'react';

import { overlapWhereForSchema, ymd } from '../Calendar/constants';

export default function useSchedulerWindow(win, startFieldId, endFieldId) {
  const from = ymd(new Date(win.start));
  const to = ymd(new Date(win.end - 1));
  const whereFromSchema = useMemo(
    () => overlapWhereForSchema(startFieldId, endFieldId, from, to),
    [startFieldId, endFieldId, from, to]);
  return { whereFromSchema, whereKey: `${from}:${to}` };
}
