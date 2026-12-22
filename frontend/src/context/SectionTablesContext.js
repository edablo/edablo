// SPDX-License-Identifier: AGPL-3.0-or-later
// context/SectionTablesContext.js -- T2168: the tables read by the widgets of the
// PAGE SECTION whose header is being set up (ids as strings, no duplicates), so
// the section's filter tab can say which of them a link dropdown reaches.
// null = the host has no section cascade (record cards): the block is shown
// greyed with the reason, never absent (T1123).
import { createContext } from 'react';
export const SectionTablesContext = createContext(null);

/** Distinct table ids of a section's widgets, in layout order. */
export function sectionTableIds(section) {
  const out = [];
  (section?.body?.layout ?? []).forEach((w) => {
    const tid = w?.shared?.tableId ?? w?.config?.tableId;
    if (tid != null && tid !== '' && !out.includes(String(tid))) out.push(String(tid));
  });
  return out;
}
