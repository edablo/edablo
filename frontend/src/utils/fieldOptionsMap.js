// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * fieldOptionsMap.js (T1474)
 *
 * The select-option palette a user-filter bar needs: { fieldId: [{title, color}] }
 * for every field that HAS options. Ten widgets each built this themselves --
 * Scheduler, Matrix, Tree, Timer, RouteMap, Pivot, Chart, Gallery, Kanban and
 * Calendar -- in four different spellings.
 *
 * The four differed in exactly one thing, and it was never the logic: where the
 * field list came from. `schema` in five of them, `brFields` in two,
 * `schema.list` in two, `Object.values(schemaMap)` in the last. The body under
 * that was the same map in all ten, down to the brHex call. So the source stays
 * at the call site, where it genuinely belongs, and only the shared part moves.
 *
 * The `f &&` guard comes from the Calendar copy, which was the only one that had
 * it -- Object.values of a map can hand you a hole. Keeping it is a superset:
 * for the other nine, whose sources are dense arrays, it changes nothing except
 * that a stray null would now be skipped instead of throwing.
 */
import { brHex } from '../components/table/columnHelpers';

export function fieldOptionsMap(fields) {
  const m = {};
  for (const f of (fields || [])) {
    if (f && Array.isArray(f.options) && f.options.length) {
      m[f.id] = f.options.map((o) => ({ title: o.title, color: brHex(o.color) }));
    }
  }
  return m;
}

export default fieldOptionsMap;
