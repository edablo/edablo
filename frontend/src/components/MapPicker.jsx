// SPDX-License-Identifier: AGPL-3.0-or-later
// components/MapPicker.jsx — T829 S4: in-app Leaflet map for the Location field.
//
// Replaces the OpenStreetMap export-embed iframe. The embed had two hard walls:
// it accepts no zoom parameter and clamps the view to the bbox it is given (so
// its own minus was dead from the first paint), and a cross-origin frame can
// neither report a click nor have its chrome restyled. An in-app map fixes both
// and adds click-to-place, which was the whole point of the picker.
//
// Imperative on purpose (no react-leaflet): one map instance per mount, wired
// by refs, so a value change moves the marker instead of re-creating the map.
//
// Tiles: the shared base layers (components/mapBaseLayers.js, T2282) -- OSM by
// default, plus Satellite / Satellite + labels when the server has the Google
// key. Both carry attribution their providers require; keep it visible.
// The picker remembers the viewer's last base layer in this browser: someone
// placing graves on satellite should not switch again for every record.

import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { attachBaseLayers } from './mapBaseLayers';
import { readRaw, writeRaw } from '../utils/storage';

const BASE_KEY = 'edablo_mappicker_base';
const readBase = () => readRaw(BASE_KEY, 'map') || 'map';
const writeBase = (id) => writeRaw(BASE_KEY, id);

// Leaflet's default marker is a bundled PNG pair with a well-known path problem
// under Vite; an inline SVG divIcon sidesteps it and matches the accent chip.
const pinIcon = L.divIcon({
  className: 'edablo-map-pin',
  html: '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="rgb(var(--accent-rgb))" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" style="filter: drop-shadow(0 1px 2px rgba(0,0,0,.35))"><path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z" fill="rgb(var(--accent-rgb))" fill-opacity="0.18"/><circle cx="12" cy="10" r="3" fill="rgb(var(--accent-rgb))"/></svg>', /* edablo-lint-allow-shadow (svg data string, not a class) */
  iconSize: [26, 26],
  iconAnchor: [13, 24],
});

// T2010: `zoom` sets the first view and every recentre; `showPin` false is a
// map with nothing chosen yet ("Show on map" before any address matched).
// T2022: `draggable` lets the pin be dragged (dragend reports like a click).
export default function MapPicker({ lat, lng, onPick = null, className = '', style = null, zoom = null, showPin = true, draggable = false }) {
  const elRef = useRef(null);
  const mapRef = useRef(null);
  const markerRef = useRef(null);
  const pickRef = useRef(onPick);
  pickRef.current = onPick;   // always call the latest handler without re-binding

  useEffect(() => {
    if (!elRef.current || mapRef.current) return undefined;
    const map = L.map(elRef.current, { zoomControl: true, attributionControl: true })
      .setView([lat, lng], zoom ?? 15);
    const base = attachBaseLayers(map, { initial: readBase(), onChange: writeBase });
    markerRef.current = L.marker([lat, lng], { icon: pinIcon, draggable: draggable && !!onPick });
    markerRef.current.on('dragend', ev => {
      const p = ev.target.getLatLng();
      pickRef.current?.(+p.lat.toFixed(6), +p.lng.toFixed(6));
    });
    if (showPin) markerRef.current.addTo(map);
    map.on('click', e => { pickRef.current?.(+e.latlng.lat.toFixed(6), +e.latlng.lng.toFixed(6)); });
    mapRef.current = map;

    // The panel is drag-resizable, and Leaflet only re-tiles when told to.
    const ro = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(() => map.invalidateSize())
      : null;
    if (ro && elRef.current) ro.observe(elRef.current);
    // First paint inside a portal often lands before layout settles.
    const t = setTimeout(() => map.invalidateSize(), 60);

    return () => {
      clearTimeout(t);
      ro?.disconnect();
      base.destroy();
      map.remove();
      mapRef.current = null;
      markerRef.current = null;
    };
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  // New coordinates: move the pin; recentre KEEPING the user's zoom.
  // T2022: a pin placed by clicking (or dragging) is already on screen, so the
  // view stays put -- recentring under the pointer on every click made the map
  // jump away from what was being aimed at. Only an explicit zoom, or a point
  // outside the visible area (a search result), moves the view.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || typeof lat !== 'number' || typeof lng !== 'number') return;
    const m = markerRef.current;
    if (m) {
      m.setLatLng([lat, lng]);
      if (showPin && !map.hasLayer(m)) m.addTo(map);
      if (!showPin && map.hasLayer(m)) m.remove();
    }
    if (zoom != null || !map.getBounds().contains([lat, lng])) {
      map.setView([lat, lng], zoom ?? map.getZoom(), { animate: true });
    }
  }, [lat, lng, showPin, zoom]);

  return (
    <div ref={elRef}
      className={'rounded-lg border border-line ' + className}
      style={{ minHeight: 150, ...(style ?? {}) }}
      onMouseDown={e => e.stopPropagation()}
      title={onPick ? (draggable ? 'Click the map or drag the pin' : 'Click the map to move the pin') : undefined} />
  );
}
