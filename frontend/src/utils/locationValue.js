// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/locationValue.js — T829: Location field value helpers.
//
// A Location field is a VIRTUAL EDABLO type on top of a Baserow text/long_text
// column (field_meta.location = true). One cell stores one plain string:
//   {"address": "...", "lat": 52.1, "lng": 21.0, "src": "geocode|coords|device|text"}
// lat/lng are optional (address-only == plain-text mode). A bare non-JSON
// string is treated as an address-only value, so an EXISTING text column full
// of typed addresses can be flipped to Location with ZERO data migration —
// and Raw Data keeps showing the truthful stored string.

export function parseLocation(raw) {
  if (raw == null) return null;
  const s = String(raw).trim();
  if (!s) return null;
  if (s[0] === '{') {
    try {
      const o = JSON.parse(s);
      if (o && typeof o === 'object' && !Array.isArray(o)) {
        const address = typeof o.address === 'string' && o.address.trim() ? o.address.trim() : null;
        const lat = typeof o.lat === 'number' && Math.abs(o.lat) <= 90 ? o.lat : null;
        const lng = typeof o.lng === 'number' && Math.abs(o.lng) <= 180 ? o.lng : null;
        const src = typeof o.src === 'string' ? o.src : null;
        if (lat != null && lng != null) return { address, lat, lng, src };
        if (address) return { address, lat: null, lng: null, src };
        return null;
      }
    } catch { /* not JSON -> fall through to plain text */ }
  }
  return { address: s, lat: null, lng: null, src: null };
}

export function serializeLocation(loc) {
  if (!loc) return '';
  const hasGeo = typeof loc.lat === 'number' && typeof loc.lng === 'number';
  const address = typeof loc.address === 'string' ? loc.address.trim() : '';
  if (!hasGeo && !address) return '';
  const out = {};
  if (address) out.address = address;
  if (hasGeo) { out.lat = loc.lat; out.lng = loc.lng; }
  if (loc.src) out.src = loc.src;
  return JSON.stringify(out);
}

// Plain-text projection (clipboard / search / fallback renderers).
export function locationText(raw) {
  const l = parseLocation(raw);
  if (!l) return '';
  return l.address ?? `${l.lat}, ${l.lng}`;
}

// Pasted coordinates: "52.2297, 21.0122", "52,2297 21,0122" (PL decimal
// commas), "52.2297N 21.0122E". Exactly two numbers in valid ranges, or null.
// T2010: the WHOLE input must be a number pair. It used to be "any text with
// exactly two numbers", so a Polish address with a flat number -- "plac
// zielony 24/10, testowo" -- read as 24N 10E and Enter saved Djanet, Algeria.
// Hemisphere letters are the only letters allowed (S/W flip the sign); any
// other letter, or a "/", means an address and goes to the geocoder.
const HEMI = /(\d)\s*([NSEW])(?![A-Za-z])/gi;
export function parsePastedCoords(rawInput) {
  if (!rawInput || !/\d/.test(rawInput)) return null;
  const signs = [];
  const s = String(rawInput).trim()
    .replace(HEMI, (_m, d, h) => { signs.push(/[SW]/i.test(h) ? -1 : 1); return d + ' '; })
    .replace(/(\d),(\d)/g, '$1.$2');
  if (/[^\d\s.,;°+\-]/.test(s)) return null;
  const nums = s.match(/-?\d+(?:\.\d+)?/g);
  if (!nums || nums.length !== 2) return null;
  if (signs.length && signs.length !== 2) return null;
  const lat = parseFloat(nums[0]) * (signs[0] ?? 1);
  const lng = parseFloat(nums[1]) * (signs[1] ?? 1);
  if (!isFinite(lat) || !isFinite(lng)) return null;
  if (Math.abs(lat) > 90 || Math.abs(lng) > 180) return null;
  return { lat: +lat.toFixed(6), lng: +lng.toFixed(6) };
}

// Navigation deep-link: bare URL, no API, no key. Coordinates from Nominatim
// may be LINKED anywhere — Google's map-exclusivity terms bind only content
// geocoded via Google's own APIs.
export function mapsHref(loc) {
  if (!loc) return null;
  if (typeof loc.lat === 'number' && typeof loc.lng === 'number')
    return `https://www.google.com/maps/search/?api=1&query=${loc.lat},${loc.lng}`;
  if (loc.address)
    return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(loc.address)}`;
  return null;
}

// (T829 S4) The OSM export-embed helper that used to live here is gone: the
// preview is now an in-app Leaflet map (components/MapPicker.jsx), which zooms
// both ways and reports clicks -- neither of which a cross-origin embed can do.
