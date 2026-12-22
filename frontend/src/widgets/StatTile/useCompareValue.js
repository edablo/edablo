// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/useCompareValue.js — T1527 "comparison": the second (and third)
// aggregate request.
//
// Its own hook rather than a branch inside useStatValue, for a reason that is
// about blast radius, not tidiness: that file builds the aggregate query in FOUR
// places (initial fetch, SSE refresh, print state, multi-source), and a
// comparison threaded through it would have had to be right in all four or be
// wrong in one. Here the query is built once, and useStatValue is untouched --
// so the headline number cannot change because a comparison was switched on.
//
// It fetches BOTH windows, never just the previous one. The tile's own value is
// whatever its filters say -- often all time -- and measuring that against a
// single month would produce a confident percentage between two quantities of
// different kinds. Both sides of a comparison have to be cut the same way or the
// comparison is not one.
import { useEffect, useState, useContext } from 'react';
import { PageIdContext } from '../../context/PageIdContext';
import { batchedAggregateGet } from '../../state/aggregateBatch';
import { toWhereString } from '../../components/FilterControl/utils';
import { periodRange, previousRange, rangeConditions, withRange } from './comparePeriod';

export default function useCompareValue({
  tableId, field, aggregation, effFilters, recordScope, widgetId, comparison, timeField,
}) {
  const [pair, setPair] = useState({ current: null, previous: null, ready: false });
  const pageId = useContext(PageIdContext);
  // Extracted so the dependency array holds a plain value: the filters arrive as
  // a fresh object every render, so identity would refetch on every one of them.
  const filtersKey = JSON.stringify(effFilters ?? null);

  const on      = comparison?.enabled === true;
  // T1527: the field is the TILE's now, not this chapter's (the maintainer, 2026-09-12).
  // resolveTimeField upstream already falls back to the old in-chapter location.
  const dateFld = timeField?.id || '';
  const dateUid = timeField?.uidt || '';
  const period  = comparison?.period || 'month';

  useEffect(() => {
    if (!on || !tableId || !dateFld || !dateUid) { setPair({ current: null, previous: null, ready: false }); return; }
    let dead = false;

    const ask = (range) => {
      const conds = rangeConditions(dateFld, range, dateUid);
      // An empty condition list means the window could not be expressed -- and
      // an unwindowed query here would answer for ALL TIME while claiming to
      // answer for one month. Refuse instead of asking.
      if (!conds.length) return Promise.resolve(null);
      const merged = withRange(effFilters, conds);
      const q = { tableId, aggregation, filters: JSON.stringify(merged), where: toWhereString(merged) || '' };
      if (field)  q.field  = field;
      if (pageId) q.pageId = pageId;
      if (widgetId) q.widgetId = widgetId;
      if (recordScope?.hostTable != null && recordScope?.hostRow != null && recordScope?.linkField) {
        q.hostTable = recordScope.hostTable; q.hostRow = recordScope.hostRow; q.linkField = recordScope.linkField;
      }
      return batchedAggregateGet(q).then(r => r?.value ?? null).catch(() => null);
    };

    const now = new Date();
    Promise.all([ask(periodRange(period, now)), ask(previousRange(period, now))])
      .then(([current, previous]) => { if (!dead) setPair({ current, previous, ready: true }); });
    return () => { dead = true; };
  }, [on, tableId, field, aggregation, dateFld, dateUid, period, filtersKey,
      recordScope?.hostTable, recordScope?.hostRow, recordScope?.linkField, pageId, widgetId]);

  return pair;
}
