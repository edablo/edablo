// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/StatTile/useSparkValue.js — T1527 "sparkline": the bucketed series.
//
// Goes to /chart-aggregate, not to the aggregate endpoint the tile itself uses.
// That is the whole reason the chapter is cheap: the chart endpoint already
// groups a date dimension into day/week/month/quarter/year buckets and applies
// the same filter envelope, so the sparkline needs no new backend and no second
// definition of what the tile counts.
//
// ⚠ It takes filters in ONE vocabulary, unlike /api/widget-aggregate. `filters`
// here is the toWhereString ENVELOPE, and there is no raw-object fallback path,
// so the trap KL-920 describes does not exist on this route. Do not "make it
// consistent" by also sending the object -- it would be ignored.
import { useEffect, useState, useContext } from 'react';
import { PageIdContext } from '../../context/PageIdContext';
import { apiPost } from '../../api/client';
import { withAggregateGate } from '../../state/aggregateGate';
import { toWhereString } from '../../components/FilterControl/utils';
import { rangeConditions, withRange } from './comparePeriod';
import { SPARK_COUNT, bucketFor, sparkWindow, sparkAxis, alignSeries, sparkAggFor } from './sparkline';

export default function useSparkValue({
  tableId, field, aggregation, effFilters, widgetId, timeField, period, enabled,
}) {
  const [series, setSeries] = useState(null);
  const pageId = useContext(PageIdContext);
  // Extracted so the dependency array holds a plain value: the filters arrive as
  // a fresh object every render, so identity would refetch on every one of them.
  const filtersKey = JSON.stringify(effFilters ?? null);
  const fid = timeField?.id || '', fuidt = timeField?.uidt || '';

  useEffect(() => {
    const agg = sparkAggFor(aggregation);
    // No line at all when the chart cannot express this tile's summary. See
    // sparkAggFor: drawing a count instead would measure something else under
    // the tile's own title, which is the one failure here that looks normal.
    if (!enabled || !tableId || !fid || !fuidt || !agg) { setSeries(null); return; }
    let dead = false;
    const win   = sparkWindow(period, SPARK_COUNT);
    const conds = rangeConditions(fid, win, fuidt);
    if (!conds.length) { setSeries(null); return; }
    const body = {
      filters: toWhereString(withRange(effFilters, conds)) || '',
      pageId, widgetId,
      x: { fieldId: fid, dateBucket: bucketFor(period), includeEmpty: false },
      // The SAME aggregation the number above uses. A sparkline that counts
      // rows under a tile that sums them is a different measurement wearing the
      // tile's title -- the one failure here that looks entirely normal.
      y: { fieldId: field || undefined, agg },
    };
    withAggregateGate(() => apiPost(`/api/baserow/tables/${tableId}/chart-aggregate`, body))
      .then(r => {
        if (dead) return;
        const axis = sparkAxis(period, SPARK_COUNT);
        const data = (r?.series || [])[0]?.data || [];
        setSeries(alignSeries(axis, r?.categories || [], data));
      })
      .catch(() => { if (!dead) setSeries(null); });
    return () => { dead = true; };
  }, [enabled, tableId, field, aggregation, fid, fuidt, period,
      filtersKey, pageId, widgetId]);

  return series;
}
