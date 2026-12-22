// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useLinkedLanes.js (T1474)
 *
 * Every row of a linked table as a lane -- `[{ key, label }]` -- which the
 * Scheduler and the Matrix each fetched for themselves. The two copies differed
 * only in the names around them (`isLink`/`resF` against `rowIsLink`/`rowF`);
 * the body was the same request, the same primary-field lookup and the same
 * fallback label.
 *
 * "Busy or not" is the point of it: the lanes come from the LINKED table, not
 * from the rows on screen, so a resource with nothing booked still gets a row.
 * Deriving them from the visible rows instead would quietly hide every empty
 * resource, which looks like correct output.
 *
 * `live` guards the unmount, not a stale response -- the caller re-runs this on
 * a changed target, and an in-flight answer for the previous target would
 * otherwise paint lanes belonging to a table nobody is looking at any more.
 *
 * T1378: only the primary field is read, so only it is requested -- plus
 * whatever `extraFieldIds` names, which is how the Scheduler reads a capacity
 * that lives ON THE RESOURCE ROW (T1539). Every lane carries `values`, keyed by
 * FIELD ID rather than by title: the caller configured an id, and resolving it
 * to a title here is the one place that holds the schema, so no caller has to
 * guess. A lane built from any other source has no row behind it and therefore
 * no `values` -- absent, never an empty object pretending the row was read.
 *
 * One request, not a second one keyed by lane: the extra column is on the row
 * this hook already fetches, so asking for it here costs a wider `fields=` and
 * nothing else. The Scheduler's alternative was a per-lane lookup, which is the
 * shape that turns a board of forty resources into forty requests.
 *
 * `where` narrows which linked rows become lanes, and defaults to the empty
 * string so the two original callers are byte-identical. It is here because the
 * Timer's picker carries a filter deciding WHICH jobs may be logged against, and
 * adopting this hook without it would have listed every row of the target table
 * instead -- no error, no red gate, just a different list. Third request of this
 * shape today, each found by the session about to ADOPT the hook rather than by
 * the one that wrote it. T1449.
 */
import { useState, useEffect } from 'react';

import { getBrFields, getBrTableData } from '../api/baserow';
import { rowFieldsParam } from '../utils/rowFieldsParam';
import { cellText } from '../utils/cellText';   // T1567: the one projection the table shows -- the maintainer 2026-09-06

const rid = row => row?.Id ?? row?.id;

export default function useLinkedLanes(targetTableId, where = '', extraFieldIds = []) {
  const [lanes, setLanes] = useState(null);
  // The dependency is the JOINED STRING, not the array. A caller writing
  // `useLinkedLanes(id, '', [c.capacityFieldId])` builds a fresh array on every
  // render, and an array in the dep list compares by identity -- so the linked
  // table would be re-fetched on each one. That failure has no symptom except
  // latency and a busy network tab, which is why it is worth one line of care.
  const extras = (extraFieldIds || []).filter(Boolean).map(String).join(',');
  useEffect(() => {
    if (!targetTableId) { setLanes(null); return undefined; }
    const want = extras ? extras.split(',') : [];
    let live = true;
    getBrFields(targetTableId).then(fr => {
      if (!live) return null;
      const all = fr?.fields ?? [];
      const prim = all.find(f => f.primary);
      const carry = all.filter(f => want.includes(String(f.id)));
      return getBrTableData(targetTableId, 0, rowFieldsParam(all, want), where, null, null)
        .then(dr => ({ prim, carry, dr }));
    }).then(res => {
      if (!live || !res) return;
      const { prim, carry, dr } = res;
      setLanes((dr?.list ?? []).map(r => {
        const lane = { key: String(rid(r)), label: cellText(prim ? r[prim.title] : '') || ('#' + rid(r)) };
        // No extras asked for = no `values` key at all. The two existing callers
        // (Scheduler with a constant capacity, Matrix) keep the exact lane shape
        // they had, so "a lane has values" stays a true statement about lanes
        // whose row was actually read for something.
        if (carry.length) {
          lane.values = {};
          for (const f of carry) lane.values[String(f.id)] = r[f.title];
        }
        return lane;
      }));
    }).catch(() => { if (live) setLanes([]); });
    return () => { live = false; };
  }, [targetTableId, where, extras]);
  return lanes;
}
