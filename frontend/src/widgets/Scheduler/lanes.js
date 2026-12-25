// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * Scheduler/lanes.js (T1572)
 *
 * The board's FRAME: which resource rows exist, in order.
 *
 * Extracted from the widget when T1572 gave the rule its second reason, because
 * the rule is easy to state and expensive to rediscover:
 *
 *   LANES ARE NEVER NARROWED BY WHAT NARROWS THE BLOCKS.
 *
 * T1404 established it for the user's filter tab: filter the lanes too and
 * resources appear and disappear as tabs are picked, so the blocks that remain
 * seem to MOVE rather than to be hidden. T1572 hit the same wall from the other
 * side -- the fetch now carries the visible time window, so lanes derived from
 * the fetched rows would come and go as the timeline scrolls.
 *
 * Both times the wrong version renders perfectly and passes every other check.
 * That is why the source of the fallback list is an ARGUMENT here rather than
 * something this file reaches for: a caller has to say where the frame comes
 * from, and `rows` is not available to hand over by accident.
 *
 * Three sources, in order of authority:
 *   link field   -> the linked table's rows (a resource with nothing booked
 *                   still gets a lane -- the point of it)
 *   select field -> the field's own options, in the field's own order
 *   otherwise    -> distinct values of the field, fetched separately by
 *                   useFieldLanes and never carrying the window
 */
import { resourceKeys } from './schedulerMath';
import { cellText } from '../../utils/cellText';
import { collatorCompare } from '../../utils/sortingFns';

// The fallback source is only worth fetching when the two authoritative ones
// came up empty. `targets === null` is STILL LOADING and must not read as empty,
// or the extra request fires on every board that uses a link field.
export function needsFallbackLanes({ resF, isLink, targets }) {
  if (!resF) return false;
  return isLink ? (targets !== null && targets.length === 0)
                : !(resF.options ?? []).length;
}

export function buildLanes({ resF, isLink, targets, laneValues, showUnassigned,
                             unassignedKey, unassignedLabel }) {
  if (!resF) return [];
  let list;
  if (isLink) list = targets ?? [];
  else list = (resF.options ?? []).map(o => ({
    key: String(o.value ?? o.title ?? o.id),
    label: String(o.value ?? o.title ?? o.id),
    color: o.color,
  }));
  if (!list.length && laneValues) {
    const seen = new Map();
    laneValues.forEach(v => resourceKeys(v).forEach(k => {
      if (seen.has(k)) return;
      seen.set(k, { key: k, label: isLink ? (cellText((v || []).find(x => String(x?.id) === k)) || k) : k });
    }));
    list = [...seen.values()].sort((a, b) => collatorCompare(a.label, b.label));
  }
  return showUnassigned
    ? [...list, { key: unassignedKey, label: unassignedLabel, unassigned: true }]
    : list;
}

// T2602: the name column fits its longest name, between 160 and 260 px. It was 160 for
// every board, which cut "EX-001 Mini excavator 1.8 t" in the middle. An estimate from
// the letters (text-xs), not a measurement: the head and the rows need the same number
// before anything is drawn. A phone keeps 160, the plot needs the room.
export function laneColumnPx(rows, screenPx = 1280) {
  if (screenPx < 768) return 160;
  const longest = Math.max(0, ...(rows || []).map(r => String(r?.label ?? '').length));
  return Math.min(260, Math.max(160, Math.ceil(longest * 6.6) + 20));
}
