// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/cellText.js — T1264: ONE plain-text projection of a row value.
//
// The mirror of backend router_export._flatten_cell, and the only frontend copy
// of these join rules — before this file there were three private ones
// (PdfNameField.flatten, RowPickerPopover.label, and RecordHostStack's crumb
// label, which had no object branch at all and printed a literal
// "[object Object]" for every array-shaped primary field).
//
// The shapes Baserow hands back are not a short list: a link/lookup/array
// formula is `[{id, value}]`, a single select is `{id, value, color}`, a file
// is `[{visible_name, url}]`, and a plain field is a scalar. Anything that
// stringifies a cell for a LABEL (a path crumb, a picker row, a file stem) has
// to reduce all of them, so it lives here rather than being re-derived.

import { locationText } from './locationValue';
import { strictChecklist, checklistText } from './checklist';

export function cellText(v) {
  if (v === null || v === undefined) return '';
  if (typeof v === 'boolean') return v ? 'Yes' : 'No';
  if (Array.isArray(v)) {
    // T2250 round 6: a lookup of a single select is [{id, value: {id, value, color}}] --
    // its value is an option object, read by name (it printed "[object Object]").
    return v.map(it => (it && typeof it === 'object'
      ? String(it.visible_name ?? (it.value && typeof it.value === 'object' ? (it.value.value ?? it.value.name ?? '') : it.value) ?? it.name ?? it.title ?? '').trim()
      : String(it ?? '').trim())).filter(Boolean).join(', ');
  }
  if (typeof v === 'object') return String(v.label ?? v.value ?? v.name ?? v.url ?? '').trim();
  const s = String(v);
  // A Location cell is a plain string holding JSON (T829 S4), so without this it
  // reads as the raw object. Deliberately strict: unrelated JSON in an ordinary
  // text column falls through and is shown verbatim.
  if (s[0] === '{') {
    const loc = locationText(s);
    if (loc) return loc;
  }
  const list = strictChecklist(s);   // T701: a Checklist reads as its items, strict like above
  if (list) return checklistText(list);
  return s;
}

// T1567 (the maintainer, 2026-09-06): "niech formatuje sie jak w widokach table komorka"
// -- one projection, and it is this one. Until then Tree, Scheduler, Matrix,
// Timer, RouteMap, Scanner and useLinkedLanes carried a second named projection
// (`widgetCellText`, six identical private copies merged here by T1474 and kept
// byte-for-byte so that refactor changed no label). It is gone: those seven now
// import `cellText`, and 114 of 1010 measured sandbox cells changed to what the
// table already showed in the same row --
//
//   * boolean   x57  "true"                    -> "Yes"      (CheckboxCell)
//   * Location  x48  '{"address": "5, Tadeusza -> the address (LocationCell)
//   * files      x9  "M0sd6nl1dl497ZNbt9v8..." -> file names (attachment cell)
//
// The rule is not "make the widgets agree with each other" -- that is what T1474
// measured, and two projections can agree while both differ from the table. It
// is "agree with what the table shows", and the table shows a cell through
// EditableCell's per-type components, not through any text function, so this
// file is the TEXT-SHAPED mirror of that -- which is exactly the role its own
// header describes. test_cell_text_single.cjs refuses a second projection.

export default cellText;
