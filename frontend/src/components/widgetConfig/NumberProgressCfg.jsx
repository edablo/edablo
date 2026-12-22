// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/NumberProgressCfg.jsx
// Per-placement DISPLAY MODE for numeric fields: Value | Bar | Bar + value.
// The bar APPEARANCE (start/end colours + max reference) is primarily a FIELD
// property (field_meta, edited in "Edit field") — this widget decides how the
// value is shown in THIS placement. Single source of truth for the per-placement
// mode, reused by the card Rows 2-3 cells (CardContentCfg / KanbanDisplayCfg) and
// the record-layout field widget. `c` holds { progressMode, barColor,
// progressMax }; `ch` patches it. Legacy per-widget shapes
// (numberDisplay/showValue/valueOnly) are resolved read-only for back-compat.
//
// T2264 (the maintainer 2026-11-22, "jak chcę zmienić progress bar, to zmienię progress
// bar"): the placement's own bar colour + max are editable here. They were stored
// on old pages (pg_c146c5) but no control wrote them and no renderer read them.
// Rule shared with FieldWidget / MiniatureCard / table columns (utils/progressColor
// placementProgress, the maintainer 2026-11-22): the FIELD's bar is the default everywhere;
// a colour / max set HERE overrides it in this placement and always wins.
import { F, FI, Seg } from "./PanelPrimitives";
import { resolveProgressMode, PROGRESS_DEFAULT } from "../../utils/progressColor";
import { ColorRow } from "./viewDisplayCfgs/ChartColorsCfg";

// Field types whose values are numeric enough to render as a progress bar.
// Mirrors FieldValue's number branch (a numeric Rollup/Formula arrives as
// FormulaNumber from router_baserow list_fields).
export const PROGRESS_UIDTS = new Set(['Number', 'Decimal', 'Currency', 'Percent', 'FormulaNumber']);

export default function NumberProgressCfg({ c = {}, ch }) {
  const mode = resolveProgressMode(c);
  return (
    <>
      <F label="Show as">
        <Seg value={mode} onChange={v => ch({ progressMode: v })} options={[
          { value: 'value', label: 'Value' },
          { value: 'bar', label: 'Bar' },
          { value: 'barValue', label: 'Bar + value' },
        ]} />
      </F>
      {mode !== 'value' && (
        <>
          <ColorRow label="Bar colour" value={c.barColor} fallback={PROGRESS_DEFAULT.end}
            onChange={hex => ch({ barColor: hex })} onReset={() => ch({ barColor: undefined })} />
          <F label="Bar max" hint="Overrides the field's own bar colours / max (Edit field > Progress bar) here only. Leave empty to use the field's.">
            <FI type="number" value={c.progressMax ?? ''} placeholder={String(PROGRESS_DEFAULT.max)}
              onChange={v => { const n = Number(v); ch({ progressMax: v === '' || !(n > 0) ? undefined : n }); }} />
          </F>
        </>
      )}
    </>
  );
}
