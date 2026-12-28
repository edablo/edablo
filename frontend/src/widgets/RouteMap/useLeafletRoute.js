// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useLeafletRoute.js (T1478)
 *
 * Everything imperative about the map: the Leaflet instance, the pins, the
 * polyline, the viewport, and the pin artwork they draw with.
 *
 * It is its own file because it is its own KIND of code. The widget around it is
 * declarative React; this is three effects and eight refs reaching into a
 * library that owns its own DOM, and the two were interleaved in one 800-line
 * component. Mixing them is how a re-render ends up tearing down a map.
 *
 * The refs that leave here (rootRef, mapEl, rowRefs) do so because the JSX holds
 * them: the widget root is measured for the narrow layout, mapEl is the div
 * Leaflet mounts into, and rowRefs is how the map scrolls its stop into view.
 * They are returned rather than passed in so there is one owner.
 *
 * `paintOf` arrives as a plain function and is stashed in a ref inside, not
 * listed as a dependency: as a dependency it would tear down and rebuild every
 * pin whenever a colour rule or the theme changed, and the effect redraws the
 * markers anyway (T1437).
 */
import { useEffect, useRef } from 'react';
import L from 'leaflet';
import { makeStopLayer, revealStop, CLUSTER_FROM_DEFAULT } from './pinCluster';   // T1532
import { stopPinColors, inkOn } from './pinColors';   // T2127
import { attachBaseLayers } from '../../components/mapBaseLayers';   // T2282: OSM / satellite / satellite + labels
import { textNode } from '../../utils/textNode';   // T2693


// Pins are inline SVG/HTML divIcons (Leaflet's PNG pair has the well-known
// Vite path problem, and a number has to sit inside the pin anyway). Colour
// rides on the accent tokens so the map follows the tenant like the rest of
// the page.
// The ring and the drop shadow sit against the TILE, not against the UI, and
// OSM tiles are light in both themes -- so the ring stays white by design.
const PIN_RING = 'border:2px solid #fff;box-shadow:0 1px 3px rgba(0,0,0,.4)';   /* edablo-lint-allow-literal edablo-lint-allow-shadow (html string on a map tile, not a class) */
// T1371: the selected pin has to differ from its forty neighbours by SIZE, not by
// shade. It used to differ only by background (--accent -> --accent-strong, the
// same hue 0.08 HSL darker), which is invisible in a field of identical circles.
// Two changes carry it: the active pin grows, and every other pin is dimmed, so
// one stays solid while the rest recede.
const PIN_RING_ACTIVE = 'border:3px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,.55)';   /* edablo-lint-allow-literal edablo-lint-allow-shadow (html string on a map tile, not a class) */
// T1437: `hue` is the colour a rule resolved for this stop, or null. Null keeps the
// accent the pins have always used, so a map with no rules is pixel-identical.
// The ACTIVE pin ignores the rule on purpose: selection has to stay readable, and
// a rule colour there would make 'which stop am I on' depend on the data.
const stopIcon = (n, active, dim, isNew, hue, ring) => L.divIcon({
  className: 'edablo-route-pin',
  html: '<div style="width:' + (active ? 34 : 24) + 'px;height:' + (active ? 34 : 24) + 'px;border-radius:999px;'
    + 'display:flex;align-items:center;justify-content:center;opacity:' + (dim ? '.35' : '1') + ';'
    + 'font:600 ' + (active ? 14 : 11) + 'px/1 system-ui,sans-serif;color:' + (!active && hue && hue.startsWith('#') ? inkOn(hue) : 'var(--accent-fg)') + ';background:'
    + (active ? 'var(--accent-strong)' : (hue || 'var(--accent)'))
    + ';' + (active ? PIN_RING_ACTIVE : PIN_RING)
    // T1372 S3: a stop the saved plan never saw wears a dashed ring. Shape rather
    // than colour, so it does not collide with the accent that already means
    // "selected" and does not invent a token for a state that is not an error.
    // T2123: a second colour channel wears as the pin's outline (a later border declaration
    // beats the white ring above). The ACTIVE pin keeps its white ring, same as its fill.
    + (ring && !active ? ';border:3px solid ' + ring : '')
    + (isNew ? ';border-style:dashed' : '') + '">' + (n == null ? '' : n) + '</div>',
  iconSize: active ? [34, 34] : [24, 24],
  iconAnchor: active ? [17, 17] : [12, 12],
});
const endpointIcon = (glyph) => L.divIcon({
  className: 'edablo-route-pin',
  html: '<div style="width:26px;height:26px;border-radius:6px;display:flex;align-items:center;justify-content:center;'
    + 'font:700 11px/1 system-ui,sans-serif;color:var(--surface);background:var(--fg);' + PIN_RING + '">' + glyph + '</div>',
  iconSize: [26, 26],
  iconAnchor: [13, 13],
});

export default function useLeafletRoute({
  located, orderIndex, activeId, setActiveId, stopsById, result, planKey,
  startPt, endPt, startLoc, endLoc, endMode, newIds, paintOf, setNarrow,
  clusterFrom = CLUSTER_FROM_DEFAULT,   // T1532: group pins above this many stops
  baseLayer = 'map',   // T2282: the configured default base layer
}) {
  const rootRef = useRef(null);
  const mapEl = useRef(null);
  const mapRef = useRef(null);
  const pinsRef = useRef(null);
  const rowRefs = useRef(new Map());
  const lineRef = useRef(null);
  const fitKeyRef = useRef('');
  // T1459: the last bounds the plan produced, so a container that CHANGES SIZE can be
  // re-framed. Fitting only on a new plan was right on the desktop, where the map is
  // born at its final size, and wrong everywhere else: on a phone the widget stacks
  // (`narrow`), the map goes from full width to half height, and the centre/zoom from
  // the first fit stay -- eight pins in one blob on an empty map, which is the first
  // thing the driver sees of a route the widget just computed.
  const boundsRef = useRef([]);
  // ...but a resize must NOT overrule the person. Leaflet cannot tell us who moved the
  // map, so we mark our own fit while it runs and treat anything else as a hand on the
  // map. A NEW PLAN clears the mark: re-framing is the point of planning.
  const fittingRef = useRef(false);
  const userMovedRef = useRef(false);
  const refitTimer = useRef(null);

  // Our own framing, marked as ours so the listeners above do not read it as a hand
  // on the map. Declared before the effects that call it -- check_use_before_define
  // reads the file top to bottom, and so does the next person.
  // T2040: every deferred move checks that `map` is STILL the mounted one. After
  // map.remove() Leaflet has no panes, and a fit/flyTo that arrives late (a
  // debounced refit, markercluster's zoomToShowLayer handing the callback over
  // after its own move) dies inside _getMapPanePos with "Cannot read properties
  // of undefined (reading '_leaflet_pos')" -- GlitchTip EDABLO-FRONTEND-32 on the
  // wingtip route page. The unmount sets mapRef.current = null, so identity
  // with it is the one test that outlives the closure.
  const alive = (map) => map && mapRef.current === map;
  const fitNow = (map, bounds) => {
    if (!alive(map)) return;
    fittingRef.current = true;
    map.fitBounds(bounds, { padding: [28, 28], maxZoom: 15 });
  };
  // A resize re-frames the SAME plan, and only while nobody has taken over.
  const refit = (map) => {
    if (userMovedRef.current || !boundsRef.current.length) return;
    fitNow(map, boundsRef.current);   // fitNow checks alive(map) itself (T2040)
  };
  // Reached through a ref from the mount-once effect, the way this file already
  // reaches `paintOf` and `setActiveId`: naming `refit` in that effect's deps would
  // tear down and rebuild the whole Leaflet map on every render.
  const refitRef = useRef(refit);
  refitRef.current = refit;
  const activeRef = useRef(setActiveId);
  activeRef.current = setActiveId;
  // T1437: the painter reaches the Leaflet effect through a ref, exactly like
  // activeRef above -- as a dependency it would tear down and rebuild every pin
  // whenever a rule or the theme changed, and the effect redraws markers anyway.
  // T1532: the cluster group and the markers in it, so revealing a stop can OPEN
  // the group -- flying at a clustered marker's coordinates shows the bubble, not
  // the pin, however far it zooms.
  const clusterRef = useRef(null);
  const markersRef = useRef(new Map());
  const paintRef = useRef(paintOf);
  paintRef.current = paintOf;
  // T2282: read once by the mount effect; a later change of the setting goes through setBase.
  const baseRef = useRef(null);
  const baseLayerRef = useRef(baseLayer);
  baseLayerRef.current = baseLayer;
  // T2282 part 2: the layer ON SCREEN -- the configured default until the viewer
  // switches -- for the printed map (satellite on screen = satellite on paper).
  // A ref, not state: only the print getter reads it, and a re-render per switch
  // would buy nothing.
  const viewBaseRef = useRef(baseLayer);

  useEffect(() => {
    if (!mapEl.current || mapRef.current) return undefined;
    // T711: on a touch device Leaflet's default `dragging` sets touch-action:none on
    // the container, so a full-width map inside the stacked column swallowed the
    // page scroll. Mobile starts with dragging OFF (pinch-zoom still works) and the
    // first tap on the map turns panning on -- the Google-embed convention.
    const map = L.map(mapEl.current, { zoomControl: true, attributionControl: true, dragging: !L.Browser.mobile }).setView([52.07, 19.48], 6);
    if (L.Browser.mobile) map.once('click', () => map.dragging.enable());
    // T2282: the base layer and its switcher live in one shared module (MapPicker uses it too).
    baseRef.current = attachBaseLayers(map, { initial: baseLayerRef.current, onChange: (id) => { viewBaseRef.current = id; } });
    pinsRef.current = L.layerGroup().addTo(map);
    lineRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    // T1459: who moved the map. `dragstart` is always a hand; `zoomstart` is a hand
    // only when our own fit is not the thing running.
    map.on('dragstart', () => { userMovedRef.current = true; });
    map.on('zoomstart', () => { if (!fittingRef.current) userMovedRef.current = true; });
    map.on('moveend', () => { fittingRef.current = false; });
    const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(() => {
      map.invalidateSize();
      if (rootRef.current) setNarrow(rootRef.current.clientWidth < 520);
      // Debounced, because a drag-resize in the Designer fires this per frame and a
      // fitBounds per frame is a fight, not a fit.
      clearTimeout(refitTimer.current);
      refitTimer.current = setTimeout(() => refitRef.current(map), 100);
    }) : null;
    // T1459: observe the MAP, not only the widget root. The root keeps its size when
    // the stack splits it between map and list, so the resize that matters most was
    // the one this observer never saw.
    if (ro && rootRef.current) ro.observe(rootRef.current);
    if (ro && mapEl.current) ro.observe(mapEl.current);
    const t = setTimeout(() => map.invalidateSize(), 60);
    return () => { clearTimeout(t); clearTimeout(refitTimer.current); ro?.disconnect(); baseRef.current?.destroy(); baseRef.current = null; map.remove(); mapRef.current = null; pinsRef.current = null; lineRef.current = null; };
  }, []);

  useEffect(() => {
    const map = mapRef.current, pins = pinsRef.current, line = lineRef.current;
    if (!map || !pins || !line) return;
    pins.clearLayers(); line.clearLayers();
    const bounds = [];
    if (startPt) {
      L.marker([startPt.lat, startPt.lng], { icon: endpointIcon('S'), zIndexOffset: 500 }).bindTooltip(textNode('Start' + (startLoc?.address ? ': ' + startLoc.address : ''))).addTo(pins);
      bounds.push([startPt.lat, startPt.lng]);
    }
    if (endMode === 'custom' && endPt) {
      L.marker([endPt.lat, endPt.lng], { icon: endpointIcon('E'), zIndexOffset: 500 }).bindTooltip(textNode('End' + (endLoc?.address ? ': ' + endLoc.address : ''))).addTo(pins);
      bounds.push([endPt.lat, endPt.lng]);
    }
    // T1532: stops go into a cluster group once the run is big enough; endpoints
    // never do. `pins.clearLayers()` above still tears the group down with
    // everything else, so there is one teardown path, not two.
    const { layer: stopLayer, cluster } = makeStopLayer(located.length, clusterFrom, pins);
    clusterRef.current = cluster;
    markersRef.current = new Map();
    located.forEach(s => {
      const n = orderIndex.get(s.id) ?? null;
      const { fill, ring } = stopPinColors(paintRef.current(s.row));
      const m = L.marker([s.lat, s.lng],
        { icon: stopIcon(n, s.id === activeId, activeId != null && s.id !== activeId, newIds.has(s.id), fill, ring),
          zIndexOffset: s.id === activeId ? 1000 : 0 })
        .bindTooltip(textNode((n ? n + '. ' : '') + s.label + (s.address ? ' — ' + s.address : '')
          + (newIds.has(s.id) ? ' — new since the saved plan' : '')))
        .on('click', () => activeRef.current(s.id));
      stopLayer.addLayer(m);
      markersRef.current.set(s.id, m);
      bounds.push([s.lat, s.lng]);
    });
    if (result?.geometry?.length > 1) {
      L.polyline(result.geometry, { color: 'var(--accent)', weight: 4, opacity: 0.85, dashArray: result.engine === 'local' ? '6 8' : null }).addTo(line);
    }
    boundsRef.current = bounds;   // T1459: keep them for a re-frame after a resize
    const fitKey = planKey;
    if (bounds.length && fitKey !== fitKeyRef.current) {
      fitKeyRef.current = fitKey;
      userMovedRef.current = false;   // a new plan earns a new frame
      fitNow(map, bounds);
    }
  }, [located, orderIndex, activeId, result, startPt, endPt, endMode, planKey, startLoc, endLoc, newIds, clusterFrom]);

  // T2282: the designer changed the default -- show it (the viewer's own switch is not overruled otherwise).
  useEffect(() => { viewBaseRef.current = baseLayer; baseRef.current?.setBase(baseLayer); }, [baseLayer]);

  // T2131: the reveal answers a CLICK, so it runs when the selection changes and
  // only then. With `stopsById` in the deps it re-ran on every change of the stop
  // set (a filter tab, an SSE reload) and its flyTo overrode the fresh fitBounds.
  const stopsByIdRef = useRef(stopsById);
  stopsByIdRef.current = stopsById;
  useEffect(() => {
    if (activeId == null) return;
    const s = stopsByIdRef.current.get(activeId);
    // T1371: centring alone does not answer "which one is it" -- in the dense
    // cluster the pin lands mid-screen still surrounded by its neighbours. Zoom
    // in far enough for them to separate, and never zoom OUT if already closer.
    const map = mapRef.current;
    if (s && map) {
      revealStop(map, clusterRef.current, markersRef.current.get(activeId), [s.lat, s.lng],
        () => { if (alive(map)) map.flyTo([s.lat, s.lng], Math.max(map.getZoom(), 14), { duration: 0.6 }); });   // T2040
    }
    // The mirror of clicking a row: a pin click highlights a row that may be far
    // down a 41-row list with ten of them on screen, so bring it into view. When
    // the click came FROM the row, 'nearest' is a no-op and nothing jumps.
    rowRefs.current.get(activeId)?.scrollIntoView({ block: 'nearest' });
  }, [activeId]);

  return { rootRef, mapEl, rowRefs, viewBaseRef };
}
