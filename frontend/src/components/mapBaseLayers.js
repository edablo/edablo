// SPDX-License-Identifier: AGPL-3.0-or-later
// components/mapBaseLayers.js -- T2282: the base layer of every Leaflet map we draw.
//
// One place for what used to be a hard-coded OSM tileLayer in two files
// (RouteMap/useLeafletRoute.js and MapPicker.jsx): the OSM map, plus satellite
// imagery and satellite + labels when the server has a provider that accepts it:
// Esri World Imagery or Google Map Tiles (T2470). What is said about Google below
// holds when Google is that provider; Esri asks for one line of text and no logo.
//
// The Google tiles come from OUR backend (/api/map/tiles/<variant>/z/x/y): the
// key is IP-restricted to the production host, so the browser could not call
// Google even if we wanted it to, and no key ever reaches a page.
//
// The OSM layer goes on synchronously, before the feature probe answers, so a
// map on a server without the key -- or with the probe still in flight -- looks
// exactly as it did before this file existed. The switcher (Leaflet's own
// layers control) appears only once satellite is known to be on.
//
// Attribution: Google requires its LOGO (the official image, not the word) and the
// copyright of the imagery in view, which changes with the area. The logo is a
// control of its own, bottom left over the imagery, as on Google's own maps; its
// outlined variant is the one the policy prescribes for a busy background, and the
// outline is what keeps it readable on light and dark imagery alike. The
// copyright line stays in Leaflet's attribution, bottom right. While a Google layer is active the credit
// is refreshed from /api/map/viewport after each move, and the same answer
// carries the highest zoom with imagery here, which becomes the layer's
// maxNativeZoom -- past it Leaflet stretches the last real tile instead of
// asking for tiles that do not exist (a grey map at a cemetery's zoom).
import L from 'leaflet';
import { apiGet } from '../api/client';
import { BASE_LAYERS, availableBaseLayers, resolveBaseLayer, imageryAttribution } from './mapBaseLayerRules';
// Official asset, unmodified: GoogleMaps_Logo_WithDarkOutline.svg from Google's
// Map Tiles attribution kit (developers.google.com/maps/documentation/tile/policies).
import googleLogoUrl from './googleMapsLogo.svg?url';

const OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
const OSM_ATTR = '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors';
// Satellite imagery goes deeper than OSM; Google serves up to 21-22 in cities.
// Before the first viewport answer the native ceiling is the global one (19).
const SAT_MAX_ZOOM = 22;
const SAT_NATIVE_DEFAULT = 19;

let probe = null;
// Once per page load: { satellite: bool, provider: 'esri' | 'google' | null }. A failed probe is NOT cached, so a
// transient error does not switch satellite off until the next reload.
export function fetchMapLayers() {
  if (!probe) {
    probe = apiGet('/api/map/layers', { noOfflineReport: true })
      .then(r => ({ satellite: !!r?.satellite, provider: r?.provider || null }))
      .catch(() => { probe = null; return { satellite: false, provider: null }; });
  }
  return probe;
}

// T2739: a picture that fails may mean that satellite is over for today (the daily limit) or
// that the provider stopped accepting us. The server is asked, at most this often.
const RECHECK_MS = 30000;

// Is satellite really gone? A question without an answer (offline) says nothing: false.
export async function satelliteGone() {
  try {
    const r = await apiGet('/api/map/layers', { noOfflineReport: true });
    if (r?.satellite) return false;
    probe = null;            // the next map asks for itself
    return true;
  } catch { return false; }
}

// Policy: height 16-19 dp, clear space 10 left/right/top and 5 below, an
// accessibility label "Google Maps". The svg is 105x22 with the outline included.
const LOGO_H = 18;
const GoogleLogo = L.Control.extend({
  options: { position: 'bottomleft' },
  onAdd() {
    const box = L.DomUtil.create('div', 'edablo-google-logo');
    box.style.cssText = 'margin:0 0 5px 10px;padding-top:10px;padding-right:10px;line-height:0;pointer-events:none;';
    const img = L.DomUtil.create('img', '', box);
    img.src = googleLogoUrl;
    img.alt = 'Google Maps';
    img.setAttribute('role', 'img');
    img.setAttribute('aria-label', 'Google Maps');
    img.style.cssText = 'height:' + LOGO_H + 'px;width:auto;display:block;';
    return box;
  },
});

const clampLng = v => Math.max(-180, Math.min(180, v));
const clampLat = v => Math.max(-90, Math.min(90, v));

/**
 * Put the base layer(s) on `map`. Returns { setBase(id), destroy() }.
 * `initial` is the configured default ('map' | 'satellite' | 'hybrid');
 * `onChange(id)` hears the viewer's own switch.
 */
export function attachBaseLayers(map, { initial = 'map', onChange = null } = {}) {
  let alive = true;
  let wanted = initial;
  let imageryOn = false;
  let provider = null;
  let credit = '';
  let vpTimer = null;
  const lastCopy = {};   // variant -> last non-empty copyright line
  const layers = { map: L.tileLayer(OSM_URL, { maxZoom: 19, attribution: OSM_ATTR }) };
  layers.map.addTo(map);
  let current = 'map';
  let control = null;
  const logo = new GoogleLogo();
  let logoOn = false;
  const setLogo = (on) => {
    if (on === logoOn) return;
    logoOn = on;
    if (on) logo.addTo(map); else logo.remove();
  };

  const isImagery = id => id === 'satellite' || id === 'hybrid';

  const setCredit = (html) => {
    const ac = map.attributionControl;
    if (!ac) return;
    if (credit) ac.removeAttribution(credit);
    credit = html;
    if (credit) ac.addAttribution(credit);
  };

  const refreshViewport = () => {
    clearTimeout(vpTimer);
    if (!alive || !isImagery(current)) return;
    vpTimer = setTimeout(() => {
      if (!alive || !isImagery(current)) return;
      const id = current;
      const b = map.getBounds();
      // Ask at the zoom the tiles come from: past the native ceiling Google answers
      // with an EMPTY copyright (measured on beta: z22 -> "", z20 -> "Imagery ©2026 Airbus").
      const zNative = Math.min(Math.round(map.getZoom()), layers[id]?.options.maxNativeZoom ?? SAT_NATIVE_DEFAULT);
      const q = 'zoom=' + zNative
        + '&north=' + clampLat(b.getNorth()) + '&south=' + clampLat(b.getSouth())
        + '&east=' + clampLng(b.getEast()) + '&west=' + clampLng(b.getWest());
      apiGet('/api/map/viewport/' + id + '?' + q, { noOfflineReport: true })
        .then(r => {
          if (!alive || current !== id) return;
          // An empty line (it happens at some mid zooms too) keeps the last real one:
          // dropping the imagery credit mid-pan would be worse than a slightly stale one.
          if (r?.copyright) lastCopy[id] = r.copyright;
          setCredit(imageryAttribution(lastCopy[id] || '', provider));
          const layer = layers[id];
          const mz = Number(r?.maxZoom);
          if (layer && mz > 0 && mz !== layer.options.maxNativeZoom) {
            layer.options.maxNativeZoom = Math.min(mz, SAT_MAX_ZOOM);
            // Re-pick the tile zoom for the view on screen now, not at the next move.
            if (typeof layer._resetView === 'function') layer._resetView(); else layer.redraw();
          }
        })
        .catch(() => { if (alive && current === id) setCredit(imageryAttribution(lastCopy[id] || '', provider)); });
    }, 250);
  };

  // One place for "an imagery layer is (not) on screen": logo + credit together.
  const imageryCredit = (id) => {
    if (isImagery(id)) { setLogo(provider === 'google'); setCredit(imageryAttribution(lastCopy[id] || '', provider)); refreshViewport(); }
    else { setLogo(false); setCredit(''); }
  };

  const show = (id) => {
    if (!layers[id] || id === current) return;
    map.removeLayer(layers[current]);
    layers[id].addTo(map);
    current = id;
    imageryCredit(id);
  };

  map.on('moveend', refreshViewport);
  // The layers control swaps the layers itself; we only follow.
  const onBaseChange = (e) => {
    const id = Object.keys(layers).find(k => layers[k] === e.layer);
    if (!id) return;
    current = id;
    imageryCredit(id);
    onChange?.(id);
  };
  map.on('baselayerchange', onBaseChange);

  // T2739: back to the street map, without the switcher, instead of a map with holes. The
  // person's own choice is kept: onChange is not called.
  let askedAt = 0;
  const onTileError = () => {
    if (!alive || !imageryOn || Date.now() - askedAt < RECHECK_MS) return;
    askedAt = Date.now();
    satelliteGone().then(gone => {
      if (!gone || !alive) return;
      imageryOn = false;
      control?.remove();
      control = null;
      show('map');
    });
  };

  fetchMapLayers().then(({ satellite, provider: from }) => {
    if (!alive || !satellite) return;
    provider = from;
    imageryOn = true;
    for (const b of BASE_LAYERS) {
      if (!isImagery(b.id)) continue;
      layers[b.id] = L.tileLayer('/api/map/tiles/' + b.id + '/{z}/{x}/{y}', {
        maxZoom: SAT_MAX_ZOOM, maxNativeZoom: SAT_NATIVE_DEFAULT, attribution: '',
      }).on('tileerror', onTileError);
    }
    const named = {};
    for (const b of availableBaseLayers(true)) named[b.label] = layers[b.id];
    control = L.control.layers(named, null, { position: 'topright', collapsed: true }).addTo(map);
    show(resolveBaseLayer(wanted, true));
  });

  return {
    setBase(id) {
      wanted = id;
      if (alive) show(resolveBaseLayer(id, imageryOn));
    },
    destroy() {
      alive = false;
      clearTimeout(vpTimer);
      map.off('moveend', refreshViewport);
      map.off('baselayerchange', onBaseChange);
      control?.remove();
      setLogo(false);
    },
  };
}
