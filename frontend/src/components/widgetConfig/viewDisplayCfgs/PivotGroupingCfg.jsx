// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/PivotGroupingCfg.jsx
// T1031 S8: the pivot's GROUPING tab -- moved out of Display into the same
// nav slot the data widgets use for grouping (the maintainer: one place to look for
// grouping, whatever the widget). Owns the OPTIONAL parent level of the row
// axis: which field groups the rows (employee -> months), how the groups
// sort and whether they start collapsed. Writes the same
// config.rows.group{fieldId,fieldLabel,order,dir,startCollapsed} the
// renderer and backend already speak, so nothing else changes shape.
//
// T1031 S15: the bespoke select + "x" button is gone -- this tab now renders
// the SHARED GroupRow and FieldPickerPanel (GroupingRow.jsx, extracted from
// GroupSortTabs), so removing a level is the hover trash, direction is the
// same toggle with the same vocabulary, and collapsed/expanded is the same
// pill as on every table widget.
import { useEffect, useState } from "react";
import { F, FS, Seg } from "../PanelPrimitives";
import StaleFieldNote from "../StaleFieldNote";
import LinkedDimensionFilter, { linkTargetOf } from "../LinkedDimensionFilter";   // T1109
import { getBrFields } from "../../../api/baserow";
import { GroupRow, FieldPickerPanel } from "../GroupingRow";
import { dirLabel as dirLabelFor } from "../../../utils/sortDirLabels";   // T1093 S2

function PivotGroupingCfg({ c, ch }) {
  const tableId = c.tableId;
  const [fields, setFields] = useState([]);
  const [showPicker, setShowPicker] = useState(false);
  const [pickerSearch, setPickerSearch] = useState('');
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId).then(r => { if (alive) setFields(r?.fields ?? []); }).catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);
  if (!tableId) return <div className="flex items-center justify-center h-20 text-xs text-fg-faint">Select a data source in the Data tab first</div>;

  const rows = c.rows || {};
  const grp = rows.group || {};
  const setGroup = (g) => ch({ rows: { ...rows, group: g } });
  const titleOf = (id) => fields.find(f => String(f.id) === String(id))?.title ?? null;
  const isDead = (v) => v != null && v !== '' && fields.length > 0 && !fields.some(f => String(f.id) === String(v));
  const grpDead = isDead(grp.fieldId);
  const grpField = fields.find(f => String(f.id) === String(grp.fieldId)) || null;
  const grpLinkTid = linkTargetOf(grpField);

  // Metric choices for value-sorting: the same identity the metrics list
  // stamps (_id), with a positional fallback for legacy rows.
  const metricOpts = [
    { value: '', label: 'First metric' },
    ...((Array.isArray(c.metrics) ? c.metrics : []).map((m, i) => ({
      value: (m && m._id) || ('mi' + i),
      label: (m && m.label) || (m && m.agg) || ('Metric ' + (i + 1)),
    }))),
  ];

  const order = grp.order || 'label';
  const dir = grp.dir || (order === 'value' ? 'desc' : 'asc');
  const desc = dir === 'desc';
  // Sorting BY VALUE is numeric whatever the field is; sorting by name follows
  // the group field's own type, exactly like the table grouping row.
  // Ordering by the aggregate is numeric whatever the grouped field is -- the
  // same rule ChartSortCfg now follows for its "Sort by: Value" mode (T1093 S3).
  const dirLabel = dirLabelFor(order === 'value' ? 'Number' : (grpField?.uidt || ''), desc);

  // A pivot groups on ONE parent level, so the picker offers every field except
  // the one already on the row axis (grouping rows by their own bucket field
  // would collapse the matrix into itself).
  const pickerFields = fields
    .filter(f => String(f.id) !== String(rows.fieldId) && String(f.id) !== String(grp.fieldId))
    .filter(f => !pickerSearch || String(f.title || '').toLowerCase().includes(pickerSearch.toLowerCase()))
    .map(f => ({ id: String(f.id), label: f.title || String(f.id), hidden: false }));

  const closePicker = () => { setShowPicker(false); setPickerSearch(''); };

  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold text-fg-faint uppercase tracking-wide px-0.5">Group rows by</p>
      {grpDead ? (
        <StaleFieldNote label={grp.fieldLabel} onClear={() => setGroup(null)} />
      ) : grp.fieldId ? (
        <GroupRow
          idx={0}
          label={grp.fieldLabel || titleOf(grp.fieldId) || grp.fieldId}
          dirLabel={dirLabel}
          dirActive={desc}
          onToggleDesc={() => setGroup({ ...grp, dir: desc ? 'asc' : 'desc' })}
          collapsed={!!grp.startCollapsed}
          onToggleCollapsed={() => setGroup({ ...grp, startCollapsed: !grp.startCollapsed })}
          onRemove={() => setGroup(null)}
        />
      ) : (
        <p className="text-xs text-fg-faint italic px-1 py-2">No grouping configured. Add a field below.</p>
      )}

      {!grp.fieldId && !grpDead && (
        !showPicker ? (
          <button type="button" onClick={() => setShowPicker(true)}
            className="flex items-center gap-1.5 text-xs text-accent hover:text-accent-strong px-1 py-1">
            <span className="text-sm" style={{ lineHeight: 0 }}>+</span> Add grouping field
          </button>
        ) : (
          <FieldPickerPanel
            fields={pickerFields}
            search={pickerSearch} onSearch={setPickerSearch}
            onClose={closePicker}
            onPick={(f) => { setGroup({ fieldId: f.id, fieldLabel: f.label, order: 'label', dir: 'asc', startCollapsed: false, filter: null }); closePicker(); }}
          />
        )
      )}

      {grp.fieldId && !grpDead && (
        <>
          <F label="Sort groups by">
            {/* WHAT the direction toggle above sorts on: the group's name, or
                one metric's aggregated value. */}
            <Seg value={order} onChange={v => setGroup({ ...grp, order: v })} options={[{ value: 'label', label: 'Name' }, { value: 'value', label: 'Value' }]} />
          </F>
          {order === 'value' && (
            /* T1031 S17: WHICH metric. Stored as the metric's stable _id, so
               reordering or removing columns never silently re-sorts the
               groups; a dead id resolves back to the first metric. */
            <F label="Sort by metric">
              <FS value={metricOpts.some(o => o.value === (grp.orderMetric || '')) ? (grp.orderMetric || '') : ''}
                  onChange={v => setGroup({ ...grp, orderMetric: v || undefined })}
                  options={metricOpts}/>
            </F>
          )}
          {/* T1031 S10: a SECOND filter tree, compiled against the LINKED
              table's fields -- "employees with the work registry enabled"
              without a helper lookup column. Link groups only. T1109: the same
              component the rows axis and the chart render. */}
          <LinkedDimensionFilter linkTableId={grpLinkTid} label="Filter groups"
            value={grp.filter} onChange={f => setGroup({ ...grp, filter: f })}
            surface="matrix"/>
        </>
      )}
      {!grp.fieldId && !grpDead && <p className="text-xs text-fg-faint px-0.5">A parent level above the row buckets (e.g. group months by employee). Subtotals per group come for free.</p>}
    </div>
  );
}

export default PivotGroupingCfg;
