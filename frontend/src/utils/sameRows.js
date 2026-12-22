// SPDX-License-Identifier: AGPL-3.0-or-later
// The WHERE + scope pair of one data fetch, as a key.
export const fetchKey = (where, rowIds) => String(where ?? '') + '\u0000' + String(rowIds ?? '');

// T2494: does a refetch bring the SAME rows with other columns (one switched on in the setup)?
// Those stay on screen until the new ones land. Emptied, they left "No records to display" under
// the headers for the whole refetch, because the rebuild effect makes the columns ready at once.
// Another table, source, filter or scope still starts from nothing. `ref` holds the last source.
export function sameRows(ref, source, lastKey, key) {
  const now = source.map((x) => x ?? '').join(':');
  const same = ref.current === now && lastKey === key;
  ref.current = now;
  return same;
}
