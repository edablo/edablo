// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/chartFieldIds.js -- T2214: one spelling of a chart's field references.
//
// The field schema (GET /api/baserow/tables/{id}/fields) answers ids as
// `field_8704`. A chart config written by a script can carry the bare number
// (`"8704"`) instead: the chart engine accepts both (router_chart._fid strips the
// prefix), so the bar draws, but every editor compares `String(f.id) === id` and
// calls the field "no longer available" -- offering "Clear stale field", which
// would wipe a working config. The backend now stores the canonical form on
// save (chart_field_ids.py); this is the read side, for configs saved before.

const DIGITS = /^\d+$/;

/** `8704` / `"8704"` -> `"field_8704"`; anything else unchanged. */
export function toFieldId(v) {
  if (typeof v === 'number' && Number.isInteger(v) && v >= 0) return `field_${v}`;
  if (typeof v === 'string' && DIGITS.test(v)) return `field_${v}`;
  return v;
}

const AXES = ['x', 'group', 'y', 'y2'];

/** A chart config with its axis fieldIds in the canonical form. Returns the
 *  SAME object when nothing needed changing, so callers' memo/equality holds. */
export function canonChartFieldIds(c) {
  if (!c || typeof c !== 'object') return c;
  let out = c;
  for (const k of AXES) {
    const a = c[k];
    if (!a || typeof a !== 'object' || a.fieldId == null) continue;
    const fid = toFieldId(a.fieldId);
    if (fid === a.fieldId) continue;
    if (out === c) out = { ...c };
    out[k] = { ...a, fieldId: fid };
  }
  return out;
}
