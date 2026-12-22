// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/Config.jsx
// T1233: Route map widget -- the Data tab. Picks the table, the Location
// field the pins come from, the field that labels a pin, and the run's START
// and END. Start/End reuse the Location field's own editor (LocationControl:
// address search behind /api/geo/search, pasted coordinates, "use my
// location"), stored in the same serialized shape a Location cell uses, so
// the widget reads them with parseLocation like any row.
//
// config keys: tableId, locationFieldId ("field_N"), labelFieldId ("field_N"
// | '' = primary), start (serialized location), endMode 'same'|'custom'|'open',
// end (serialized location, endMode 'custom' only), strategy (mode it opens in),
// orderFieldId (T2027: Number column holding the Manual order), filters (developer filter,
// shared Filters tab), plus the CommonFields chrome.
import { useEffect, useState } from 'react';
import { useBrMeta } from '../../hooks/useBrMeta';
import { getFieldMeta } from '../../api/builder';
import { applyFieldMeta } from '../../utils/fieldMeta';
import { Select } from '../../components/FieldPrimitives';
import { SetupGroup, TEXT_UIDTS, FI, ToggleRow } from '../../components/widgetConfig/PanelPrimitives';
import { LocationControl } from '../../components/LocationEditor';
import { F } from '../../components/widgetConfig/PanelPrimitives';   // T1475: one setting row, not eleven
import { labelFieldOptions } from '../../components/widgetConfig/labelFieldOptions';
import { CLUSTER_FROM_DEFAULT } from './pinCluster';   // T1532
import { BASE_LAYERS, storedBaseLayer } from '../../components/mapBaseLayerRules';   // T2282
import { fetchMapLayers } from '../../components/mapBaseLayers';

function S({ v, o, opts = [] }) {
  return <Select density="form" className="w-full" value={v ?? ''} onChange={o} options={opts} />;
}

// T1370: the order is refined against a real road-cost matrix, and optimising
// for time and for distance land on genuinely different runs (measured on 41
// stops: 337.5 km / 7.36 h against 334.7 km / 7.33 h), so this is a choice the
// planner has to make rather than a constant we can pick for them.
const STRATEGIES = [
  { value: 'time',     label: 'Fast (shortest time)' },
  { value: 'distance', label: 'Short (shortest distance)' },
];

// T2126: what the map draws. 'route' = the planned run (order, start, line); 'points' = pins only.
const MAP_KINDS = [
  { value: 'route', label: 'Pins and a driving route' },
  { value: 'points', label: 'Pins only' },
];
const END_MODES = [
  { value: 'same',   label: 'Back to the start (round trip)' },
  { value: 'custom', label: 'Another address' },
  { value: 'open',   label: 'Open — the run ends at the last stop' },
];

// A pin can come from a Location field (address + coordinates on the row) or
// from a plain text column full of addresses -- that column can be flipped to
// Location later with zero migration (T829), and until then every row shows
// up under "not on the map" with a one-click locate.

// T1373 S4: everything below the table picker is shared with the VIEW case
// (viewDisplayCfgs/RouteMapDisplayCfg), where the data widget owns the table.
export function RouteMapFieldsCfg({ c, ch }) {
  const { fields } = useBrMeta(c.tableId);
  const [fm, setFm] = useState({});
  useEffect(() => {
    if (!c.tableId) { setFm({}); return; }
    getFieldMeta(c.tableId).then(r => setFm(r?.fields ?? {})).catch(() => setFm({}));
  }, [c.tableId]);

  const enriched = fields.map(f => applyFieldMeta(f, fm[f.id] ?? {}));
  const locOpts = [{ value: '', label: '— select —' },
    ...enriched.filter(f => f.location === true || TEXT_UIDTS.has(f.uidt))
      .map(f => ({ value: f.id, label: f.title + (f.location === true ? '' : ' (text only)') }))];
  const labelOpts = labelFieldOptions(enriched);
  // T2027: the Manual mode's order lives in a writable number column of the stops.
  const orderOpts = [{ value: '', label: '— none (designer keeps it with the page) —' },
    ...enriched.filter(f => f.uidt === 'Number' || f.uidt === 'Decimal').map(f => ({ value: f.id, label: f.title }))];
  const endMode = c.endMode ?? 'same';
  // T2282: satellite exists only where the server's imagery provider accepts it. The setting stays
  // visible either way (a chapter the host cannot use is greyed, never absent).
  const [satOn, setSatOn] = useState(null);
  useEffect(() => { let live = true; fetchMapLayers().then(r => { if (live) setSatOn(r.satellite); }); return () => { live = false; }; }, []);
  const baseOpts = BASE_LAYERS.map(b => ({ value: b.id, label: b.label }));
  const pointsOnly = c.routeMode === 'points';   // T2126

  return (
    <>
      <F label="Address field" children={<S v={c.locationFieldId} o={v => ch({ locationFieldId: v })} opts={locOpts} />} help="routeMap.addressField" />
      <ToggleRow label="List rows with no address" on={c.showNoAddress !== false} set={v => ch({ showNoAddress: v ? undefined : false })}
        hint="Rows whose address field is empty are counted in the toolbar and listed under the map, so you can open them and fill the address in. Turn off on maps where a missing address is normal." />
      <F label="Pin label" children={<S v={c.labelFieldId} o={v => ch({ labelFieldId: v })} opts={labelOpts} />} />
      <F label="Map shows" children={<S v={c.routeMode ?? 'route'} o={v => ch({ routeMode: v === 'points' ? 'points' : undefined })} opts={MAP_KINDS} />} help="routeMap.mapShows"
        hint="Pins and a driving route: stops are ordered and joined by a line from a start. Pins only: just the pins, fitted into view - no start, no order, no route lookup. Use it for 'where are our customers' maps." />
      {!pointsOnly && <SetupGroup label="Run" help="routeMap.run">
        <F label="Start" children={<LocationControl value={c.start ?? ''} onCommit={v => ch({ start: v })} textCls="text-xs" />}
          hint="Where the run begins -- usually the depot or the office." />
        <F label="End" children={<S v={endMode} o={v => ch({ endMode: v })} opts={END_MODES} />} />
        <F label="Opens in" children={<S v={c.strategy ?? 'time'} o={v => ch({ strategy: v })} opts={STRATEGIES} />}
          hint="The mode the map opens in when no manual order field is set. Fast follows traffic-free driving times; Short saves fuel. They rarely give the same order." />
        <F label="Manual order field" children={<S v={c.orderFieldId ?? ''} o={v => ch({ orderFieldId: v })} opts={orderOpts} />}
          hint="A Number column on the stops. Manual mode reads the order from it, and dragging or Optimize list writes it back -- so it shows in the table, n8n can read it, and who may reorder is set per role in Interactions. With a field set, the map opens in Manual." />
        {endMode === 'custom' && (
          <LocationControl value={c.end ?? ''} onCommit={v => ch({ end: v })} textCls="text-xs" />
        )}
      </SetupGroup>}
      <F label="Base layer" children={<Select density="form" className="w-full" value={c.baseLayer ?? 'map'} disabled={satOn === false} onChange={v => ch({ baseLayer: storedBaseLayer(v) })} options={baseOpts} />}
        hint={satOn === false
          ? 'Satellite imagery is not available on this server, so the map always opens on Map.'
          : 'What the map opens on. Viewers can still switch in the corner of the map. Satellite is good for finding an exact spot (a loading bay, a gate); Map is clearer for driving.'} />
      <SetupGroup label="Pins">
        <F label="Group pins from"
          children={<FI value={c.clusterFrom ?? CLUSTER_FROM_DEFAULT} type="number"
            onChange={v => ch({ clusterFrom: v === '' ? undefined : Math.max(0, parseInt(v, 10) || 0) })}
            placeholder={String(CLUSTER_FROM_DEFAULT)} />}
          hint="Above this many stops, pins close together are grouped into one bubble showing how many are inside; zooming in splits them again. Set 0 to never group. Start and End are never grouped." />
      </SetupGroup>
      <p className="text-xs text-fg-faint leading-relaxed">
        Rows are narrowed by the <span className="font-medium text-fg-2">Filters</span> tab; Fast and Short compute the best order on the fly; Manual drives your own order, set by dragging stops or by Optimize list.
      </p>
    </>
  );
}

// T1776: the Data chapter is the TABLE and nothing else. RouteMapFieldsCfg used to render
// here as well as in the Display chapter of the same widget viewed as a view --
// one component, two chapters, depending only on how it was mounted. It now
// renders in Display for both (viewDisplayCfgs/index.js), so "where do I set the
// axes" has one answer.
export default function RouteMapConfig({ c, ch }) {
  const { tableOpts } = useBrMeta(c.tableId);
  return (
    <div className="space-y-3">
      <F label="Table" children={<S v={c.tableId} o={v => ch({ tableId: v, locationFieldId: '', labelFieldId: '' })} opts={tableOpts} />} />
    </div>
  );
}
