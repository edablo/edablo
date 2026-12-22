// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/LinkMiniatureBuilder.jsx
// Card layout for a linked-record picker's "Cards" mode. REUSES CardContentCfg
// -- the SAME card-content arranger (Photo / Row 1 / Rows 2-3 with DnD reorder +
// trash) already shared by the Miniatures and List view configs -- so card
// fields are arranged with ONE mechanism everywhere (no bespoke copy). On top it
// shows a LIVE PREVIEW card, so the designer sees the card update as they edit --
// without needing the (transient, click-outside-closing) picker dropdown open.
// value/onChange adapt to CardContentCfg's c/ch contract.
//
// No height control: the picker card renders at a fixed 64px (MiniatureCard) and
// neither a px value nor an S/M/L/XL size had any visible effect, so the dial was
// removed. Existing cardHeight/maxHeight values in saved configs are simply ignored.
//
// Used by ColumnSettingsPopover (table-column link field) and LinkedWidgetConfig
// (record-bound Linked-view widget). `tableId` = the LINKED (target) table whose
// fields populate the pickers and whose first row seeds the preview. `onChange`
// receives the FULL next miniature config; `tableId` is injected only into
// CardContentCfg's `c` for field lookup and is never written back.
import { useState, useEffect } from 'react';
import CardContentCfg from './viewDisplayCfgs/CardContentCfg';
import MiniatureCard from '../MiniatureCard';
import useLinkedMiniatures from '../../hooks/useLinkedMiniatures';
import { getBrTableData } from '../../api/baserow';

// T1259: `editable=false` renders the PREVIEW alone -- used when the picker card
// is inherited from the widget's card view, where the fields are edited in that
// view's Display and repeating the arranger here would be the second copy this
// ticket exists to remove. The preview stays, because it is what answers "what
// will the picker look like".
export default function LinkMiniatureBuilder({ value = {}, onChange, tableId = null, editable = true }) {
  const mc = value ?? {};
  const ch = (patch) => onChange({ ...mc, ...patch });

  // Live preview: seed a sample row (first row of the linked table, natural order)
  // and render the card with the config CURRENTLY being edited, so changes show
  // immediately in the panel.
  const [sampleId, setSampleId] = useState(null);
  useEffect(() => {
    if (!tableId) { setSampleId(null); return; }
    let alive = true;
    getBrTableData(tableId, 1).then(r => {
      const row = (r?.list ?? r?.rows ?? [])[0];
      const id = row?.Id ?? row?.id;
      if (alive) setSampleId(id != null ? String(id) : null);
    }).catch(() => { if (alive) setSampleId(null); });
    return () => { alive = false; };
  }, [tableId]);
  const mini = useLinkedMiniatures(tableId, value, sampleId ? [sampleId] : []);
  const sampleRow = sampleId ? (mini.rowsById?.[sampleId] ?? null) : null;

  return (
    <div className="space-y-2">
      <div className="rounded-lg border border-line bg-canvas/40 p-2">
        <div className="text-2xs text-fg-faint mb-1.5 uppercase tracking-wide">Preview</div>
        {sampleRow
          ? <MiniatureCard def={value} row={sampleRow} schemaMap={mini.schemaMap} fallbackLabel="Sample" />
          : <div className="text-xs text-fg-faint italic py-2">No sample record to preview</div>}
      </div>
      {editable && <CardContentCfg c={{ ...mc, tableId }} ch={ch} />}
    </div>
  );
}
