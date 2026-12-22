// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/viewDisplayCfgs/ChartColorsCfg.jsx
// T1053 S3: the chart's palette lives in the Colors tab, where a user looking
// for colours actually looks. It used to sit at the bottom of ChartDisplayCfg.
//
// It does NOT go through ColorsTab: that component dispatches on widgetType and
// would see 'table' for a chart VIEW of a data widget. WidgetConfigPanel picks
// this component ahead of it instead, the same override the pivot uses for
// GroupingTab and the chart already uses for SortTab.
//
// Two colour models now sit behind one tab NAME, and that is fine because the
// tab was already a per-type dispatcher: stat edits colorRules as an ARRAY of
// conditions, table edits it as an OBJECT of channels (T276), and a chart has
// no conditions at all -- it has a fixed palette, keyed by select option.
import { useEffect, useState } from "react";
import { HelpTip } from '../../../help/HelpText';   // T1112: shared help registry
import { F } from "../PanelPrimitives";
import { getBrFields } from "../../../api/baserow";
import { BR_HEX } from "../../../utils/chipColors";
import { SERIES_COLORS, categoricalTone } from "../../../utils/categoricalColors";
import { canonChartFieldIds } from "../../../utils/chartFieldIds";   // T2214
import ColorSwatchGrid from "../../ColorSwatchGrid";   // T1040: basic-color swatches instead of a raw RGB input

// T1035: the ungrouped default mirrors the renderer -- tenant accent, palette
// fallback.
const cfgAccentHex = () => {
  try {
    const v = (getComputedStyle(document.documentElement).getPropertyValue('--accent') || '').trim();
    return /^#[0-9a-fA-F]{6}$/.test(v) ? v : SERIES_COLORS[0];
  } catch { return SERIES_COLORS[0]; }
};

// T1035: effective colour as the swatch (native picker, same primitive as
// TableColorRulesEditor), Reset only when an override is stored.
export function ColorRow({ label, value, fallback, onChange, onReset }) {   // T2169: also the progress panel's status rows
  const eff = categoricalTone(value || fallback);   // T954: shown as the chart draws it
  const [open, setOpen] = useState(false);
  return (
    <div className="py-1">
      <div className="flex items-center gap-2">
        <button type="button" onClick={() => setOpen(o => !o)} title={eff} aria-label={`${label} color`}
          className="w-6 h-6 p-0 rounded-lg border border-line cursor-pointer shrink-0"
          style={{ background: eff }}/>
        <span className="text-xs text-fg-2 truncate flex-1">{label}</span>
        {value
          ? <button type="button" onClick={onReset} className="text-2xs text-fg-faint hover:text-fg-2">Reset</button>
          : <span className="text-2xs text-fg-faint">default</span>}
      </div>
      {open && (
        <ColorSwatchGrid value={value} pinned={fallback}
          onChange={(hex) => { onChange(hex); setOpen(false); }}/>
      )}
    </div>
  );
}

function ChartColorsCfg({ c: rawC, ch }) {
  const c = canonChartFieldIds(rawC);   // T2214: bare "8704" -> field_8704, as the schema spells it
  const tableId = c.tableId;
  const [fields, setFields] = useState([]);
  useEffect(() => {
    let alive = true;
    if (!tableId) { setFields([]); return; }
    getBrFields(tableId).then(r => { if (alive) setFields(r?.fields ?? []); }).catch(() => { if (alive) setFields([]); });
    return () => { alive = false; };
  }, [tableId]);
  if (!tableId) {
    return (
      <div className="flex items-center justify-center h-20 text-xs text-fg-faint">
        Select a data source in the Data tab first
      </div>
    );
  }

  const grp = c.group || {};
  const hasGroup = !!grp.fieldId;
  const grpField = fields.find(f => String(f.id) === String(grp.fieldId));
  const grpIsSelect = !!(grpField && grpField.uidt === 'SingleSelect');
  const grpOptions = (grpIsSelect && Array.isArray(grpField.options)) ? grpField.options : [];
  const chartColors = c.colors || {};
  const isPieLike = (c.chartType||'bar')==='pie' || (c.chartType||'bar')==='donut';
  const setSeriesColor = (name, hex) => {
    const next = { ...chartColors };
    if (hex) next[name] = hex; else delete next[name];
    ch({ colors: Object.keys(next).length ? next : null });
  };

  // Pie and donut slice per category, so a single "Bars" swatch would be a lie
  // and there is no group field to key a palette on. The block was simply
  // hidden inside ChartDisplayCfg; in a tab of its own an empty panel reads as
  // broken, so say why instead.
  if (isPieLike) {
    return (
      <div className="space-y-3">
        <p className="text-xs text-fg-faint px-0.5">Segments follow the categorical palette.<HelpTip id="chart.paletteSegments" /></p>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      <F label="Colours">
        <div className="space-y-0.5">
          {!hasGroup && (
            <ColorRow label={(c.chartType||'bar')==='bar'?'Bars':'Series'} value={c.barColor}
              fallback={cfgAccentHex()}
              onChange={(hex)=>ch({barColor:hex})} onReset={()=>ch({barColor:null})}/>
          )}
          {hasGroup && grpIsSelect && grpOptions.map((o,i)=>{
            const lbl=o.title??o.value??'';
            return (
              <ColorRow key={o.id??lbl} label={lbl} value={chartColors[lbl]}
                fallback={BR_HEX[o.color]||SERIES_COLORS[i%SERIES_COLORS.length]}
                onChange={(hex)=>setSeriesColor(lbl,hex)} onReset={()=>setSeriesColor(lbl,null)}/>
            );
          })}
          {hasGroup && !grpIsSelect && (
            <p className="text-2xs text-fg-faint pt-0.5">Series follow the palette.<HelpTip id="chart.seriesColors" /></p>
          )}
        </div>
      </F>
    </div>
  );
}

export default ChartColorsCfg;
