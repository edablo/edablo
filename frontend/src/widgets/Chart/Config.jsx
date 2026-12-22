// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Chart/Config.jsx
// T80 S2: standalone Chart widget -- the Data tab picks ONLY the data source.
// Chart type, X/Y axes, grouping, legend, title and appearance all live in the
// Display tab (ChartDisplayCfg, which reads the same flat config keys the widget
// consumes: x / y / group / chartType / ...). Changing the table clears the
// field-bound axis config so the new table re-auto-picks a default X.
import { useBrMeta } from '../../hooks/useBrMeta';
import { Select } from '../../components/FieldPrimitives';
import { F } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven

// T1170: <Select>, not a hand-rolled <select> -- a table list is 25 entries on
// northwind, and past FieldPrimitives' SEARCH_MIN the shared control filters as you
// type. This helper is why the SAME table picker searched in StatTile and did
// nothing here: two spellings of one control.
function S({ v, o, opts = [] }) {
  return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />;
}

export default function ChartConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  return (
    <>
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, x: null, group: null, y: null, y2: null })} opts={tableOpts} />} />
      <p className="text-xs text-fg-faint leading-relaxed pt-1">
        {c.chartType === 'progress' ? 'Choose the status field and appearance in the ' : 'Configure chart type, axes and appearance in the '}
        <span className="font-medium text-fg-2">Display</span> tab.
      </p>
    </>
  );
}
