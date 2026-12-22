// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ChartSortCfg.jsx
// T1053 S2a: a chart's sort belongs in the Sort tab, like every other view's.
// It used to sit inside ChartDisplayCfg, wedged between the axis pickers.
//
// Deliberately NOT the generic SortTab: that one edits an ARRAY of field sorts
// (setupSort) over the records, while a chart sorts its CATEGORIES by label or
// by aggregated value -- two segmented controls over c.x. Same split the pivot
// already uses, where PivotGroupingCfg replaces the generic GroupingTab rather
// than bending it.
import { useEffect, useState } from "react";
import { HelpTip } from "../../../help/HelpText";   // T1112: shared help registry
import { F, Seg } from "../PanelPrimitives";
import { getBrFields } from "../../../api/baserow";
import { dirLabels, NUMERIC_DIR_LABELS } from "../../../utils/sortDirLabels";   // T1093 S3
import { canonChartFieldIds } from "../../../utils/chartFieldIds";   // T2214

function ChartSortCfg({ c: rawC, ch }) {
  const c = canonChartFieldIds(rawC);   // T2214: bare "8704" -> field_8704, as the schema spells it
  // T1093 S3: the hooks sit ABOVE the guard below -- that early return is
  // conditional, hook order must not be.
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!c.tableId) { setFields([]); return () => { alive = false; }; }
    getBrFields(c.tableId)
      .then((r) => { if (alive) setFields(r?.fields ?? []); })
      .catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [c.tableId]);

  // Same guard as ChartDisplayCfg: with no source there are no categories to
  // order, and an empty tab reads as a broken one.
  if (!c.tableId) {
    return (
      <div className="flex items-center justify-center h-20 text-xs text-fg-faint">
        Select a data source in the Data tab first
      </div>
    );
  }
  const x = c.x || {};
  const setX = (pp) => ch({ x: { ...x, ...pp } });
  // T1093 S3: sorting by the aggregated VALUE is numeric whatever the category
  // field happens to be -- the same rule PivotGroupingCfg applies to its own
  // "order by value" mode. Only "Sort by: Label" consults the field's type.
  const xField = fields.find((f) => String(f.id) === String(x.fieldId));
  const ord = (x.sort || 'x') === 'value' ? NUMERIC_DIR_LABELS : dirLabels(xField?.uidt || '');
  return (
    <div className="space-y-3">
      <F label="Sort by">
        <Seg value={x.sort||'x'} onChange={v=>setX({sort:v})} options={[{value:'x',label:'Label'},{value:'value',label:'Value'}]}/>
      </F>
      <F label="Order">
        <Seg value={x.order||'asc'} onChange={v=>setX({order:v})} options={[{value:'asc',label:ord.asc},{value:'desc',label:ord.desc}]}/>
      </F>
      <p className="text-xs text-fg-faint px-0.5 pt-1">Orders the chart's categories, not the underlying records.<HelpTip id="chart.categoryOrder" /></p>
    </div>
  );
}

export default ChartSortCfg;
