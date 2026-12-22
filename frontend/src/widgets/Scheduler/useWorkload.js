// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/useWorkload.js -- T1539
 *
 * The three memos that turn "what the designer configured" into "how booked each
 * lane is", lifted out of SchedulerWidget.
 *
 * They left because the widget is at its size cap with zero headroom, so the
 * capacity-on-the-resource chapter could arrive as a SEAM or not at all -- the
 * same constraint that produced LaneHeader.jsx earlier in this ticket. The seam
 * is real and not bookkeeping: everything here reads `config` and `board` and is
 * read back only through `load`, so nothing else in the widget touches these
 * three values on the way past.
 *
 * `capacityField` is blanked for a non-link resource rather than passed through.
 * laneCapacity would fall back to the constant anyway -- a text or select lane
 * has no row and so no `values` -- but not sending the id says so without
 * depending on a downstream default to be right.
 */
import { useMemo } from 'react';

import { laneLoad } from './workload';

export default function useWorkload({ board, win, hoursF, hoursUnit, capacityHours, capacityFieldId, isLink }) {
  const hoursCfg = useMemo(
    () => ({ field: hoursF?.title || '', uidt: hoursF?.uidt || '', unit: hoursUnit }),
    [hoursF, hoursUnit]);
  const capacityField = isLink ? capacityFieldId : '';
  return useMemo(
    () => laneLoad(board, win, { hours: hoursCfg, capacityHours, capacityField }),
    [board, win, hoursCfg, capacityHours, capacityField]);
}
