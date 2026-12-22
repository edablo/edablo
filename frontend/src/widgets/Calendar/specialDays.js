// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/specialDays.js
// T2050: "special days" -- marker days read from ANOTHER table (holidays) and
// painted as the day cell's BACKGROUND plus a short label. They are not events:
// never a chip, never draggable, openable or deletable from this calendar; they
// are edited in their own table and nowhere else.
//
// Pure rules only (no React, no fetch) so the harness can CALL them
// (test_calendar_special_days.cjs) instead of reading this file for strings.
// The fetch lives in useSpecialDays.js, the paint in MonthGrid.jsx, the refusal
// in useCalendarDrag.js.
//
// typeConfig.specialDays = { tableId, dateFieldId, endFieldId?, labelFieldId?,
//                            color?, mode: 'show' | 'block' }
//   'show'  -- marked only; dropping and adding on that day stay allowed.
//   'block' -- a chip dropped (or an edge stretched) onto a special day is
//              refused with a toast, and the day's add actions are not offered.
// The refusal is CLIENT-SIDE ONLY in v1 (the ticket says so): a PATCH from
// anywhere else is not checked. Wingtip keeps its n8n rule as the data
// guard; this is the guard against the hand, not against the API.
import { asFieldId } from './constants';
import { spanKeys, shiftKey, daysBetween } from './spans';

/** The config as the renderer may use it, or null when it is not usable yet. */
export function normSpecialDays(cfg) {
  if (!cfg || typeof cfg !== 'object') return null;
  const tableId = asFieldId(cfg.tableId);
  const dateFieldId = asFieldId(cfg.dateFieldId);
  if (tableId == null || dateFieldId == null) return null;
  return {
    tableId, dateFieldId,
    endFieldId: asFieldId(cfg.endFieldId),
    labelFieldId: asFieldId(cfg.labelFieldId),
    color: typeof cfg.color === 'string' && cfg.color ? cfg.color : null,
    mode: cfg.mode === 'block' ? 'block' : 'show',
  };
}

/** Columns the special-days fetch asks for -- the same `field_N,...` shape as fetchFields.js. */
export function specialDayFields(sd) {
  if (!sd) return '';
  const ids = [sd.dateFieldId, sd.endFieldId, sd.labelFieldId].filter((v) => v != null);
  return [...new Set(ids)].map((id) => `field_${id}`).join(',');
}

/**
 * Rows of the special-days table -> { 'YYYY-MM-DD': [label, ...] } over the
 * visible span. Row values are keyed by field TITLE (that is what /data returns).
 * A row whose date is unreadable is skipped; an end before the start marks the
 * start day only (spanKeys' rule, shared with the events, for the same reason).
 * Two special days on one date keep both labels, in row order.
 */
export function buildSpecialDayMap(rows, { dateTitle, endTitle = null, labelTitle = null }, from = null, to = null) {
  const out = {};
  if (!Array.isArray(rows) || !dateTitle) return out;
  for (const row of rows) {
    if (!row) continue;
    const keys = spanKeys(row[dateTitle], endTitle ? row[endTitle] : null, from, to);
    const raw = labelTitle ? row[labelTitle] : null;
    const label = raw == null ? '' : String(typeof raw === 'object' ? (raw.value ?? raw.title ?? '') : raw).trim();
    for (const k of keys) (out[k] || (out[k] = [])).push(label);
  }
  return out;
}

/**
 * The days a drop would LAND an event on, which is what 'block' tests.
 *   move a point chip  -> [target]
 *   move a run         -> its new start and new end (shifted by the drag)
 *   resize an edge     -> [the new value of that edge]
 * Only the ENDS of a run are tested, not every day it crosses: a two-week job
 * over a holiday would otherwise be impossible to move at all, and the rule MK
 * needs ("no delivery ON a day off") is about the day a thing happens.
 */
export function landingKeys({ kind, targetKey, fromKey = null, startKey = null, endKey = null }) {
  if (!targetKey) return [];
  if (kind === 'resize') return [targetKey];
  if (!endKey || !startKey || !fromKey) return [targetKey];
  const days = daysBetween(fromKey, targetKey);
  if (days == null) return [targetKey];
  return [shiftKey(startKey, days), shiftKey(endKey, days)].filter(Boolean);
}
