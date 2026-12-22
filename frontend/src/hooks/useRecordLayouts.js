// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useRecordLayouts.js
// T1009 S2: ONE per-table read of the record-layouts envelope, shared by every
// surface that needs to know what a record click should open.
//
// Four call sites now ask the same question about the same table -- the Raw Data
// grid, the record host, a linked-record widget, a search hit -- and a linked
// LIST asks it once per rendered chip. Each of them used to own a copy of the
// same effect (fetch + listen for `edablo:record-layouts-changed` + keep an array
// in state), so scrolling a list of 200 linked records fired 200 requests: the
// T991 lesson, where per-consumer fetching turned one config read into a storm.
//
// The dedup itself lives one layer down, in api/baserow's `_schemaCached`: it
// caches the PROMISE per url, so N concurrent callers for one table share ONE
// in-flight request and a late one gets the settled result for free. This hook
// is what makes every consumer go through that door and share the invalidation
// (the designer's save event) instead of each inventing its own.
//
//   { layouts, clickLayoutId, status }
//   status 'loading' -> nothing is known yet. Callers MUST NOT read a missing
//          pin as "no pin": that is how an affordance flickers off and back on,
//          and how a click lands on a decision made before the answer arrived.
//   status 'error'   -> the read failed. Also NOT "no pin" (T897): unknown is
//          unknown, and a failed read must never be reported as an empty one.

import { useEffect, useState } from 'react';
import { getRecordLayouts } from '../api/builder';
import { clickLayoutIdOf, reportDanglingClickPin } from '../utils/recordLayouts';

const EMPTY = { layouts: null, clickLayoutId: null, status: 'loading' };

export default function useRecordLayouts(tableId) {
  const [state, setState] = useState(EMPTY);

  useEffect(() => {
    if (tableId == null || tableId === '') { setState({ layouts: [], clickLayoutId: null, status: 'ready' }); return; }
    let alive = true;
    setState(EMPTY);
    const load = () => getRecordLayouts(tableId)
      .then(r => {
        if (!alive) return;
        // T1009 S6: detection does not rest on somebody reporting it. A pin whose
        // layout is gone is reported HERE, on the read, so it arrives whether or
        // not anyone clicks (deduped per table+pin per session).
        reportDanglingClickPin(tableId, r);
        setState({
          layouts: Array.isArray(r?.layouts) ? r.layouts : [],
          clickLayoutId: clickLayoutIdOf(r),
          status: 'ready',
        });
      })
      .catch(() => { if (alive) setState({ layouts: null, clickLayoutId: null, status: 'error' }); });
    load();
    // The designer saving this table's layouts is the only same-tab mutation;
    // api/baserow drops its cached promise on the same event, so this re-read is
    // a real one.
    const h = (e) => { if (String(e.detail?.tableId) === String(tableId)) load(); };
    window.addEventListener('edablo:record-layouts-changed', h);
    return () => { alive = false; window.removeEventListener('edablo:record-layouts-changed', h); };
  }, [tableId]);

  return state;
}

// ── Many tables at once (T1009 S5) ──────────────────────────────────
// A list can mix rows from different tables -- the notifications feed is the
// case that forced this -- and a hook cannot be called per row. Returns
// { tableId(string) -> layoutId | null }; a table ABSENT from the map is
// UNKNOWN (still loading, or its read failed), which is not the same as "no
// pin" and must not be rendered as one (T897).
//
// Every id still goes through getRecordLayouts, so a table already read
// elsewhere on the page costs nothing and two rows of the same table cost one
// request.
export function useRecordClickPins(tableIds) {
  const key = [...new Set((tableIds || []).filter(v => v != null).map(String))].sort().join(',');
  const [pins, setPins] = useState({});

  useEffect(() => {
    if (!key) { setPins({}); return; }
    let alive = true;
    const ids = key.split(',');
    const load = () => Promise.all(ids.map(id => getRecordLayouts(id)
      .then(r => { reportDanglingClickPin(id, r); return [id, clickLayoutIdOf(r)]; })
      .catch(() => null)))          // a failed read drops OUT of the map, not into it as null
      .then(pairs => { if (alive) setPins(Object.fromEntries(pairs.filter(Boolean))); });
    load();
    const h = (e) => { if (ids.includes(String(e.detail?.tableId ?? ''))) load(); };
    window.addEventListener('edablo:record-layouts-changed', h);
    return () => { alive = false; window.removeEventListener('edablo:record-layouts-changed', h); };
  }, [key]);

  return pins;
}
