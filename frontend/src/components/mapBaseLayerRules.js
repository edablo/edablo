// SPDX-License-Identifier: AGPL-3.0-or-later
// components/mapBaseLayerRules.js -- T2282: the base-layer choice, as pure data.
//
// Dependency-free on purpose (like RouteMap/pinClusterRules.js): the Leaflet half
// in mapBaseLayers.js cannot load in plain node, and these rules are what
// test_map_base_layers.cjs checks -- which layer a map opens on, and what
// happens when the satellite feature is off on this server.

// 'map' = OpenStreetMap (always available). The other two are satellite imagery
// (Esri or Google) through the backend proxy (/api/map/tiles/<id>/...), present
// only while the server's provider accepts it.
export const BASE_LAYERS = [
  { id: 'map', label: 'Map' },
  { id: 'satellite', label: 'Satellite' },
  { id: 'hybrid', label: 'Satellite + labels' },
];
export const BASE_LAYER_DEFAULT = 'map';
export const BASE_LAYER_IDS = BASE_LAYERS.map(b => b.id);

// The layers this map may offer. Satellite off -> only the map, so the switcher
// is not drawn at all (one choice is not a choice).
export function availableBaseLayers(satelliteOn) {
  return satelliteOn ? BASE_LAYERS : BASE_LAYERS.filter(b => b.id === 'map');
}

// The layer a map opens on: the configured one when it is available here,
// otherwise the map. An unknown value (a typo through the connector, a layer
// retired later) degrades to the map instead of an empty frame.
export function resolveBaseLayer(wanted, satelliteOn) {
  const ok = availableBaseLayers(satelliteOn).some(b => b.id === wanted);
  return ok ? wanted : BASE_LAYER_DEFAULT;
}

// The value the setup stores: the default is stored as absent, so a widget that
// never touched the setting keeps a config identical to before T2282.
export function storedBaseLayer(v) {
  return BASE_LAYER_IDS.includes(v) && v !== BASE_LAYER_DEFAULT ? v : undefined;
}

// The required data credit: the copyright line the viewport endpoint returns
// for the area in view, escaped. The Google Maps LOGO is not text in this line --
// Google's policy asks for the official logo image (mapBaseLayers.js draws it as
// its own control, bottom left, as Google's own maps do), so an empty copyright is
// an empty credit, not a bare "Google".
// T2470: Esri has no logo; its line starts with "Powered by Esri" and the name links there.
const ESRI_MARK = 'Powered by Esri';
export function imageryAttribution(copyright, provider) {
  const c = String(copyright || '').trim() || (provider === 'esri' ? ESRI_MARK : '');
  const safe = c.replace(/[<>&]/g, ch => ({ '<': '&lt;', '>': '&gt;', '&': '&amp;' }[ch]));
  return provider === 'esri'
    ? safe.replace(ESRI_MARK, 'Powered by <a href="https://www.esri.com" target="_blank" rel="noreferrer">Esri</a>')
    : safe;
}
