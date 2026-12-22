// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Pivot/Config.jsx
// T1031 S2/S5: standalone Pivot widget -- the Data tab picks ONLY the data
// source. The widget-level filter lives in the FILTERS tab (the generic panel
// tab writing config.filters), NOT here: an inline copy in Data duplicated the
// same tree in two places and confused the designer (S5 feedback). Rows,
// metrics and appearance live in the Display tab (PivotDisplayCfg). Changing
// the table clears field-bound config so the new table re-auto-picks a
// default rows field -- the Chart precedent.
import { useBrMeta } from '../../hooks/useBrMeta';
import { Select } from '../../components/FieldPrimitives';
import { F } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven

// T1170: shared <Select> -- searchable past SEARCH_MIN (the table list).
function S({ v, o, opts = [] }) {
  return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />;
}

export default function PivotConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  return (
    <>
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, rows: null, metrics: [], filters: null })} opts={tableOpts} />} />
      <p className="text-xs text-fg-faint leading-relaxed pt-1">
        Set the widget filter (applies to all metrics) in the <span className="font-medium text-fg-2">Filters</span> tab.
        Configure rows, metrics and appearance in the <span className="font-medium text-fg-2">Display</span> tab.
      </p>
    </>
  );
}
