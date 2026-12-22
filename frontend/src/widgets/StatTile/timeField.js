// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/timeField.js — T1527: the ONE date field the tile measures
// time with.
//
// the maintainer, chat, 2026-09-12, asked whether the comparison and the sparkline should
// each pick their own date field or share one: he chose "Wspolne dla kafelka".
// REJECTED: a picker per chapter, which would have allowed comparing on the order
// date while drawing on the payment date -- more expressive, and the expressive
// case is rare enough that the accident is the likelier reading of it. One field
// means the delta and the line cannot silently describe different things.
//
// The fallback is the whole reason this is a function rather than a property
// read. The comparison chapter shipped FIRST, storing the field inside itself,
// and configs saved in that window are real. They keep working, and a tile-level
// value always wins, so the old location drains rather than forking.
export function resolveTimeField(config) {
  const c = config && typeof config === 'object' ? config : {};
  const cmp = c.comparison && typeof c.comparison === 'object' ? c.comparison : {};
  const id   = c.dateField     || cmp.dateField     || '';
  const uidt = c.dateFieldUidt || cmp.dateFieldUidt || '';
  // Both or neither. A field id without its uidt cannot build a date window at
  // all (comparePeriod refuses), so handing back a half-answer would push that
  // refusal to a caller with less context about why.
  return (id && uidt) ? { id, uidt } : { id: '', uidt: '' };
}
