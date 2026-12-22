// SPDX-License-Identifier: AGPL-3.0-or-later
// components/LocationEditor.jsx — T829: shared Location field editor + chip.
//
// T2022 redesign (the maintainer, 2026-10-24: "a map click saved silently, I was never
// sure whether the typed text or the map address would be stored"). The editor
// now works on a DRAFT and says plainly what will be saved:
//   - two visible parts: ADDRESS (the text the driver reads, editable -- the
//     flat number goes here) and PIN (the map point routes are planned from);
//   - nothing writes the cell by itself: a map click, dragging the pin, picking
//     a suggestion, pasted coordinates and "My location" only change the draft;
//     Save (or Enter) writes it, Cancel drops it, closing with unsaved changes
//     asks first;
//   - a map pick fills Address from the map ONLY while Address is empty or
//     came from the map itself -- typed text is never overwritten; when the two
//     differ, a "Map: ... Use" hint offers the map's address;
//   - the map is always there.
// T2335 (the maintainer, 2026-12-10): the editor is a BLOCKING MODAL everywhere --
// centred, over a dimmed background that takes no clicks; full screen on a
// phone. It used to hang as a panel inside the form/card/cell, so the form's
// Submit or a click beside it could close it and lose a typed address (9.12,
// wingtip), which T2330 patched with a "save?" prompt at Submit. With the
// background blocked nothing can be submitted around an open editor, so that
// prompt is gone. Picking a suggestion (or Enter, which picks the first one)
// only places the pin; Save writes, Cancel / Esc / X / a click on the backdrop
// leave the field unchanged and ask "Discard the typed address?" first when
// something was typed or picked. Text saved without a pick stays text only --
// nothing geocodes it in the background.
// Search goes through /api/geo/search (flat numbers cut, Photon for prefixes,
// T2010); pasted coordinates are recognised only as a bare number pair.
// Placement wrappers: LocationChip (read-only), LocationControl (record
// detail / forms via FieldEditor) and table/LocationCell -- both open the one
// LocationModal below. A locked grid cell opens it with readOnly: address, pin
// and the map, zero editing affordances.

import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import portal from '../utils/portal';
import { MapPin, Search, LocateFixed, X, ExternalLink, Type, Loader2, Trash2, Check } from 'lucide-react';
import useEscapeKey from '../hooks/useEscapeKey';
import useModalResize, { ResizeHandle } from '../hooks/useModalResize';
import i18n from 'i18next';
import { apiGet } from '../api/client';
import { parseLocation, serializeLocation, parsePastedCoords, mapsHref } from '../utils/locationValue';
// T1448: leaflet (150 kB raw / ~44 kB gz + 15 kB css) rode into EVERY page through
// this file -- FieldDisplay imports LocationEditor statically, and LocationEditor
// imported the map. The map opens only after someone clicks a Location field, so it
// loads then. Note that lazying RouteMap alone would NOT have moved leaflet: this
// chain is the other half, and the comment in widgets/registry.js said so.
import { Suspense } from 'react';
import lazyWithReload from '../utils/lazyWithReload';
const MapPicker = lazyWithReload(() => import('./MapPicker'), 'mappicker');

const fmt5 = n => (typeof n === 'number' ? n.toFixed(5) : '');
const POLAND = { lat: 52.07, lng: 19.48 };   // the empty map: whole country, no pin

export function LocationChip({ raw, textCls = 'text-xs', emptyDash = false }) {
  const loc = parseLocation(raw);
  if (!loc) return emptyDash ? <span className="text-fg-faint">&mdash;</span> : <span className="text-fg-faint">&nbsp;</span>;
  const hasGeo = typeof loc.lat === 'number';
  const text = loc.address ?? `${fmt5(loc.lat)}, ${fmt5(loc.lng)}`;
  return (
    <span className={`inline-flex items-center gap-1.5 min-w-0 ${textCls}`}
      title={hasGeo ? `${text} \u00b7 ${fmt5(loc.lat)}, ${fmt5(loc.lng)}` : text}>
      {hasGeo
        ? <MapPin size={14} strokeWidth={2.2} className="flex-shrink-0 text-accent" />
        : <Type size={14} className="flex-shrink-0 text-fg-faint" />}
      <span className="truncate">{text}</span>
    </span>
  );
}

// T2335: the ONE frame the editor opens in, for every placement (record form,
// record card, grid cell, route map setup). A modal over a dimmed backdrop at
// the dialog tier: the backdrop swallows every click, so nothing under it (the
// form's Submit, another field, the grid) can be reached while it is open. Full
// screen below the `sm` breakpoint; from `sm` up a centred box, resizable by the
// bottom-right corner (useModalResize, centred maths).
// Events stop at the modal root: the editor sits in a portal, and React bubbles
// portal events to the React parents (the form field frame commits on Enter,
// the grid cell toggles on click). Escape is the exception -- the app's Escape
// stack listens on document, so a key pressed with focus inside the modal is
// answered HERE (and stopped), and one pressed elsewhere reaches the stack,
// where the editor is the topmost entry.
export function LocationModal({ raw, onCommit, onClose, readOnly = false }) {
  const { t } = useTranslation('table');
  const { boxRef, sizeStyle, startResize } = useModalResize({ minW: 340, minH: 440 });
  const closeRef = useRef(null);   // the editor's "close, asking first if anything is unsaved"
  const stop = e => e.stopPropagation();
  return portal(
    <div data-location-modal="1"
      className="fixed inset-0 z-dialog flex items-center justify-center bg-backdrop sm:p-4"
      onMouseDown={e => { e.stopPropagation(); if (e.target === e.currentTarget) closeRef.current?.(); }}
      onClick={stop} onDoubleClick={stop} onPointerDown={stop} onContextMenu={stop}
      onKeyDown={e => { e.stopPropagation(); if (e.key === 'Escape') { e.preventDefault(); closeRef.current?.(); } }}>
      <div ref={boxRef} role="dialog" aria-modal="true" aria-label={t('location.title')}
        className="relative flex h-full w-full flex-col bg-surface p-3 pb-4 shadow-modal sm:h-[min(680px,92vh)] sm:w-[600px] sm:max-w-overlay sm:rounded-2xl sm:border sm:border-line"
        style={sizeStyle ?? undefined}>
        <LocationEditor raw={raw} readOnly={readOnly} onCommit={onCommit} onClose={onClose} closeRef={closeRef} />
        <span className="hidden sm:block"><ResizeHandle onPointerDown={startResize} title={t('location.resize')} /></span>
      </div>
    </div>,
    document.body,
    { keepDropdown: true },
  );
}

// Draft <-> stored value. `auto` = the address text came from the map (reverse
// geocode), so the next map pick may replace it; typed text is never replaced.
function draftOf(loc) {
  const hasGeo = !!loc && typeof loc.lat === 'number';
  return {
    addr: loc?.address ?? '',
    pin: hasGeo ? { lat: loc.lat, lng: loc.lng } : null,
    src: loc?.src ?? null,
    auto: !!loc && ['map', 'device', 'coords'].includes(loc.src),
  };
}
function valueOf(d) {
  const address = d.addr.trim() || null;
  if (!address && !d.pin) return null;
  return { address, lat: d.pin?.lat ?? null, lng: d.pin?.lng ?? null, src: d.pin ? (d.src ?? 'map') : 'text' };
}
// What the user sees is address + pin; `src` is bookkeeping (a bare-text cell
// parses with src null, its draft saves as 'text'), so it must not make a
// freshly opened editor look edited.
const keyOf = v => (v ? JSON.stringify([v.address || null, v.lat ?? null, v.lng ?? null]) : 'null');
const sameValue = (a, b) => keyOf(a) === keyOf(b);

// A picked search result as the new draft. When the geocoder was asked something
// other than the typed text (`normalized`, T2010), the typed text stays the address
// and the result only supplies the pin.
function draftFromResult(d, r, normalized, query) {
  return {
    ...d,
    addr: normalized && query.trim() ? query.trim() : r.label,
    auto: !normalized,
    pin: { lat: r.lat, lng: r.lng },
    src: 'geocode',
  };
}

// Debounced proxy search; skipped while the input parses as coordinates.
// Paced (>=3 chars + 450 ms), not per-keystroke -- the public Nominatim policy
// forbids autocomplete-style traffic.
function useGeoSearch(query, coords, setError) {
  const [results, setResults] = useState(null);
  // T2010: the geocoder was asked something other than the typed text (flat
  // number cut, or street only). Then the typed query is the address -- "24/10"
  // is what the driver needs -- and the result only supplies the pin.
  const [normalized, setNormalized] = useState(false);
  const [searching, setSearching] = useState(false);
  // T2330: the server could not ask a geocoder (Photon timed out, or the whole
  // search failed) -- an empty list then means "no suggestions now", not "no
  // such address", and the person is told to type it and press Enter.
  const [degraded, setDegraded] = useState(false);
  useEffect(() => {
    setError(null);
    if (coords) { setResults(null); setSearching(false); return undefined; }
    const q = query.trim();
    if (q.length < 3) { setResults(null); setSearching(false); return undefined; }
    setSearching(true);
    // T2335: an answer for text the person has since changed is dropped -- a slow
    // reply for "T2335 karta" used to land after the reply for the new text and
    // replace its suggestions (measured on beta: the pick stored "Harta, ...").
    let live = true;
    const t = setTimeout(() => {
      apiGet(`/api/geo/search?q=${encodeURIComponent(q)}&limit=5&lang=${i18n.language}`, { noOfflineReport: true })
        .then(d => { if (live) { setResults(d?.results ?? []); setNormalized(!!d?.normalized); setDegraded(!!d?.degraded); } })
        .catch(() => { if (live) { setResults([]); setNormalized(false); setDegraded(true); } })
        .finally(() => { if (live) setSearching(false); });
    }, 450);
    return () => { live = false; clearTimeout(t); };
  }, [query]);   // eslint-disable-line react-hooks/exhaustive-deps
  return { results, setResults, normalized, searching, degraded };
}

// The list floating under the search box: pasted coordinates, or the geocoder's answers.
function SearchSuggestions({ coords, results, searching, normalized, degraded, query, onPlaceCoords, onPick, onHover }) {
  const { t } = useTranslation('table');
  return (
    <div className="absolute inset-x-0 top-full mt-1 max-h-56 overflow-auto rounded-xl border border-line bg-surface shadow-menu"
      onMouseLeave={() => onHover(null)}>
      {coords ? (
        <button type="button" onClick={onPlaceCoords}
          className="flex w-full items-center gap-2 px-2.5 py-2 text-left hover:bg-surface-2">
          <MapPin size={14} strokeWidth={2.2} className="flex-shrink-0 text-accent" />
          <span className="min-w-0 flex-1">
            <span className="block text-2xs text-fg-faint">{t('location.coordinates')}</span>
            <span className="font-mono text-xs tabular-nums text-fg">{fmt5(coords.lat)}, {fmt5(coords.lng)}</span>
          </span>
          <span className="flex-shrink-0 text-xs font-medium text-accent-strong">{t('location.putPinHere')}</span>
        </button>
      ) : results.length === 0 && !searching ? (
        <div className="px-2.5 py-2 text-xs text-fg-faint">{degraded ? t('location.suggestionsDown') : t('location.noMatches')}</div>
      ) : results.map(r => (
        <button key={`${r.lat},${r.lng},${r.label}`} type="button"
          onClick={() => onPick(r)} onMouseEnter={() => onHover(r)}
          title={normalized ? t('location.addressStays', { query: query.trim() }) : r.label}
          className="flex w-full items-center gap-2 border-b border-line px-2.5 py-1.5 text-left last:border-b-0 hover:bg-surface-2">
          <MapPin size={14} className="flex-shrink-0 text-fg-faint" />
          <span className="min-w-0 flex-1 truncate text-fg-2">{r.label}</span>
          {r.approx && <span className="flex-shrink-0 rounded-lg bg-surface-2 px-1.5 text-2xs text-fg-faint" title={t('location.streetTitle')}>{t('location.street')}</span>}
        </button>
      ))}
      {!coords && <div className="border-t border-line px-2.5 py-1 text-2xs text-fg-faint">{t('location.osmCredit')}</div>}
    </div>
  );
}

export default function LocationEditor({ raw, onCommit, onClose, autoFocus = true, readOnly = false, closeRef = null }) {
  const { t } = useTranslation('table');
  const loc = parseLocation(raw);
  const [draft, setDraft] = useState(() => draftOf(loc));
  const [query, setQuery] = useState('');
  const [hover, setHover] = useState(null);        // suggestion under the pointer: map preview only
  const [mapLabel, setMapLabel] = useState(null);  // what the map calls the current pin
  const [viewZoom, setViewZoom] = useState(() => (draftOf(loc).pin ? 17 : null));
  const [ask, setAsk] = useState(false);           // "discard the typed address?"
  const [geoBusy, setGeoBusy] = useState(false);
  const [error, setError] = useState(null);
  // Two-step delete (shared convention, mirrors SidebarSetupSection.DeleteBtn):
  // first click arms (red, 2.5 s), second click clears the value.
  const [armDel, setArmDel] = useState(false);
  useEffect(() => { if (!armDel) return; const t = setTimeout(() => setArmDel(false), 2500); return () => clearTimeout(t); }, [armDel]);
  const inputRef = useRef(null);
  const revRef = useRef(0);   // latest reverse-geocode request; older answers are dropped
  const coords = parsePastedCoords(query);
  const { results, setResults, normalized, searching, degraded } = useGeoSearch(query, coords, setError);

  // T2330: text typed in the SEARCH box and never confirmed is a change too (9.12
  // a client typed a whole address while the suggestions hung and it was lost).
  // Save takes that text as the address, WITHOUT a pin -- nothing geocodes it
  // behind the person's back (T2335, the maintainer); the pin the record already had
  // belongs to the OLD address and goes with it, a pin placed here stays.
  const pendingText = !readOnly && !coords ? query.trim() : '';
  const origPinKey = JSON.stringify(draftOf(loc).pin);
  const withPending = d => (!pendingText ? d : {
    ...d, addr: pendingText, auto: false,
    ...(JSON.stringify(d.pin) === origPinKey ? { pin: null, src: null } : {}),
  });
  const value = valueOf(withPending(draft));
  const dirty = !readOnly && !sameValue(value, loc);

  useEffect(() => { if (autoFocus && !readOnly) inputRef.current?.focus(); }, [autoFocus, readOnly]);
  // Cancel / X / Esc / the backdrop: leave the field as it was -- asking first
  // when something was typed or picked. Esc while the question is up = keep editing.
  const requestClose = () => { if (ask) setAsk(false); else if (dirty) setAsk(true); else onClose?.(); };
  if (closeRef) closeRef.current = requestClose;
  useEscapeKey(requestClose);
  const save = (d = withPending(draft)) => {   // T2330: unconfirmed search text included
    const v = valueOf(d);
    onCommit?.(serializeLocation(v));
    onClose?.();
  };

  // A pin from the map, a drag, pasted coordinates or the device: move the pin,
  // then ask the map what is there. That answer becomes the address only while
  // the address is empty or itself came from the map.
  const placePin = (la, ln, src, { zoomTo = null } = {}) => {
    setDraft(d => ({ ...d, pin: { lat: la, lng: ln }, src }));
    setViewZoom(zoomTo);
    setMapLabel(null);
    const id = ++revRef.current;
    apiGet(`/api/geo/reverse?lat=${la}&lng=${ln}&lang=${i18n.language}`, { noOfflineReport: true })
      .then(r => {
        if (id !== revRef.current) return;
        const label = r?.label ?? null;
        setMapLabel(label);
        if (label) {
          setDraft(d => ((d.pin?.lat === la && d.pin?.lng === ln && (!d.addr.trim() || d.auto))
            ? { ...d, addr: label, auto: true } : d));
        }
      })
      .catch(() => { /* the pin stands without a map address */ });
  };

  const fromResult = (d, r) => draftFromResult(d, r, normalized, query);
  const pickResult = r => {
    revRef.current++;   // a pending reverse answer must not overwrite this choice
    setDraft(d => fromResult(d, r));
    setMapLabel(r.label);
    setViewZoom(17);
    setQuery(''); setResults(null); setHover(null);
  };

  const useMyLocation = () => {
    if (!navigator.geolocation) { setError(t('location.geoUnavailable')); return; }
    setGeoBusy(true);
    navigator.geolocation.getCurrentPosition(
      pos => { setGeoBusy(false); placePin(+pos.coords.latitude.toFixed(6), +pos.coords.longitude.toFixed(6), 'device', { zoomTo: 17 }); },
      () => { setGeoBusy(false); setError(t('location.geoFailed')); },
      { enableHighAccuracy: true, timeout: 8000 },
    );
  };

  // T2030: the two text boxes keep their keys from the grid underneath -- but NOT
  // Escape. Stopping it here meant the document-level Escape stack never heard it,
  // so with the cursor in the search box Escape did nothing at all (measured on a
  // record view: editor, record and focus all unchanged after two presses).
  const onSearchKey = e => {
    if (e.key === 'Escape') return;
    e.stopPropagation();
    if (e.key !== 'Enter') return;
    e.preventDefault();
    if (coords) { placePin(coords.lat, coords.lng, 'coords', { zoomTo: 17 }); setQuery(''); }
    else if (results?.length) pickResult(results[0]);   // T2335: Enter picks the first suggestion; Save writes
    else if (query.trim()) { setDraft(d => ({ ...d, addr: query.trim(), auto: false })); setQuery(''); }
  };
  const onAddrKey = e => {
    if (e.key === 'Escape') return;
    e.stopPropagation();
    if (e.key === 'Enter') { e.preventDefault(); if (dirty) save(); }
  };

  const mapFocus = hover ?? draft.pin ?? POLAND;
  const mapZoom = hover ? 17 : (draft.pin ? viewZoom : 6);
  const shareable = value && mapsHref(value);

  const body = (
    <div className="flex min-h-0 w-full flex-1 flex-col text-sm" onMouseDown={e => e.stopPropagation()}>
      {/* header */}
      <div data-toolbar="1" className="mb-2 flex items-center gap-1.5">
        <MapPin size={16} strokeWidth={2.2} className="flex-shrink-0 text-accent" />
        <div className="min-w-0 flex-1 truncate text-sm font-semibold text-fg-2">{t('location.title')}</div>
        {shareable && (
          <a href={shareable} target="_blank" rel="noreferrer" title={t('location.openMaps')}
            onClick={e => e.stopPropagation()}
            className="rounded-lg p-1 text-accent-strong hover:bg-surface-2">
            <ExternalLink size={14} />
          </a>
        )}
        {!readOnly && loc && (
          <button type="button" title={armDel ? t('location.deleteConfirm') : t('location.delete')}
            onClick={e => { e.stopPropagation(); if (armDel) { setArmDel(false); onCommit?.(serializeLocation(null)); onClose?.(); } else setArmDel(true); }}
            className={'rounded-lg p-1 transition-colors ' + (armDel ? 'text-white bg-danger' : 'text-fg-faint hover:text-danger hover:bg-surface-2')}>
            <Trash2 size={14} />
          </button>
        )}
        {onClose && (
          <button type="button" title={t('location.close')} data-location-x="1"
            onClick={e => { e.stopPropagation(); requestClose(); }}
            className="rounded-lg p-1 text-fg-faint hover:bg-surface-2 hover:text-fg-2">
            <X size={14} />
          </button>
        )}
      </div>

      {/* search: suggestions float over the map so the layout never jumps */}
      {!readOnly && (
        <div className="relative z-20">
          <Search size={14} className="pointer-events-none absolute left-2.5 top-2.5 text-fg-faint" />
          <input ref={inputRef} value={query}
            onChange={e => setQuery(e.target.value)} onKeyDown={onSearchKey}
            placeholder={t('location.searchPlaceholder')}
            className="w-full rounded-lg border border-line bg-surface py-1.5 pl-8 pr-8 text-sm text-fg placeholder:text-fg-faint focus:border-accent focus:outline-none" />
          {searching && <Loader2 size={14} className="absolute right-2.5 top-2.5 animate-spin text-fg-faint" />}
          {(coords || results) && (
            <SearchSuggestions coords={coords} results={results} searching={searching} normalized={normalized} degraded={degraded} query={query}
              onPlaceCoords={() => { placePin(coords.lat, coords.lng, 'coords', { zoomTo: 17 }); setQuery(''); }}
              onPick={pickResult} onHover={setHover} />
          )}
        </div>
      )}

      {/* the map: always there; isolate keeps Leaflet's own z-indexes under the suggestions */}
      {!readOnly && (
        <div className="mt-2 text-2xs text-fg-faint">
          {draft.pin ? t('location.hintMove') : t('location.hintPlace')}
        </div>
      )}
      <div className="relative isolate mt-1 flex min-h-[160px] flex-1 flex-col">
        <Suspense fallback={<div className="flex min-h-0 flex-1 items-center justify-center text-2xs text-fg-faint">{t('location.loadingMap')}</div>}>
          <MapPicker lat={mapFocus.lat} lng={mapFocus.lng} zoom={mapZoom}
            showPin={!!(hover || draft.pin)} draggable
            className="min-h-0 w-full flex-1"
            onPick={readOnly ? null : ((la, ln) => placePin(la, ln, 'map', { zoomTo: draft.pin ? null : 17 }))} />
        </Suspense>
      </div>

      {/* what will be saved: address + pin */}
      <label className="mt-2 block text-2xs font-medium text-fg-muted">{t('location.address')}</label>
      <input value={draft.addr} readOnly={readOnly}
        onChange={e => setDraft(d => ({ ...d, addr: e.target.value, auto: false }))}
        onKeyDown={onAddrKey}
        placeholder={t('location.addressPlaceholder')}
        title={t('location.addressTitle')}
        className={'mt-0.5 w-full rounded-lg border border-line px-2.5 py-1.5 text-sm text-fg placeholder:text-fg-faint focus:border-accent focus:outline-none ' + (readOnly ? 'bg-surface-2' : 'bg-surface')} />
      {!readOnly && mapLabel && mapLabel !== draft.addr.trim() && (
        <div className="mt-1 flex items-center gap-1.5 text-2xs text-fg-faint">
          <span className="min-w-0 flex-1 truncate" title={mapLabel}>{t('location.mapAddress', { label: mapLabel })}</span>
          <button type="button" onClick={() => setDraft(d => ({ ...d, addr: mapLabel, auto: true }))}
            className="flex-shrink-0 font-medium text-accent-strong hover:underline">{t('location.use')}</button>
        </div>
      )}
      <div className="mt-1 flex items-center gap-1.5 text-2xs">
        {draft.pin ? (<>
          <MapPin size={12} strokeWidth={2.2} className="flex-shrink-0 text-accent" />
          <span className="font-mono tabular-nums text-fg-muted">{fmt5(draft.pin.lat)}, {fmt5(draft.pin.lng)}</span>
          {!readOnly && (
            <button type="button" onClick={() => { revRef.current++; setDraft(d => ({ ...d, pin: null, src: null })); setMapLabel(null); }}
              className="ml-auto flex-shrink-0 text-fg-faint hover:text-danger">{t('location.removePin')}</button>
          )}
        </>) : (<>
          <Type size={12} className="flex-shrink-0 text-fg-faint" />
          <span className="text-fg-faint">{t('location.noPin')}</span>
        </>)}
      </div>

      {/* footer */}
      {!readOnly && (ask ? (
        <div data-location-ask="1" className="mt-2 flex items-center gap-2 rounded-lg border border-warn-line bg-warn-bg px-2 py-1.5">
          <span className="min-w-0 flex-1 text-xs font-medium text-warn">{t('location.discardQuestion')}</span>
          <button type="button" onClick={() => setAsk(false)} data-location-keep="1"
            className="rounded-lg px-2 py-1 text-xs font-medium text-fg-2 hover:bg-surface-2">{t('location.keepEditing')}</button>
          <button type="button" onClick={() => { setAsk(false); onClose?.(); }} data-location-discard="1"
            className="rounded-lg bg-danger px-2.5 py-1 text-xs font-medium text-white">{t('location.discard')}</button>
        </div>
      ) : (
        <div className="mt-2 flex items-center gap-2">
          <button type="button" onClick={useMyLocation} disabled={geoBusy} title={t('location.myLocationTitle')}
            className="inline-flex items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-xs font-medium text-fg-2 hover:bg-surface-2 disabled:opacity-50">
            {geoBusy ? <Loader2 size={14} className="animate-spin" /> : <LocateFixed size={14} className="text-accent" />}
            {t('location.myLocation')}
          </button>
          {error && <span className="min-w-0 truncate text-2xs text-fg-faint">{error}</span>}
          <div className="ml-auto flex items-center gap-1.5">
            <button type="button" onClick={requestClose} data-location-cancel="1"
              className="rounded-lg px-2.5 py-1 text-xs font-medium text-fg-2 hover:bg-surface-2">{t('location.cancel')}</button>
            <button type="button" disabled={!dirty} onClick={() => save()} data-location-save="1"
              title={dirty ? t('location.saveTitle') : t('location.nothingChanged')}
              className={'inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ' + (dirty ? 'bg-accent text-accent-fg' : 'bg-surface-2 text-fg-faint')}>
              <Check size={14} /> {t('location.save')}
            </button>
          </div>
        </div>
      ))}
    </div>
  );

  return body;
}

// Record-detail / form wrapper: chip trigger + the location modal (FieldEditor branch).
export function LocationControl({ value, onCommit, textCls = 'text-sm', editable = true, defaultOpen = false }) {
  const [open, setOpen] = useState(false);
  // T2030: a record field mounts this control BECAUSE it was clicked, and the
  // control looks exactly like the read value -- so it must open on that click,
  // not on a second one.
  useEffect(() => { if (defaultOpen && editable) setOpen(true); }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  if (!editable) return <LocationChip raw={value} textCls={textCls} emptyDash />;
  return (
    <>
      <button type="button" data-location-trigger="1" onMouseDown={e => e.stopPropagation()}
        onClick={e => { e.stopPropagation(); setOpen(true); }}
        className={'w-full flex items-center justify-between gap-2 rounded-lg px-3 py-1.5 border bg-surface transition-colors text-left ' + (open ? 'border-accent' : 'border-line hover:border-accent/60')}>
        <LocationChip raw={value} textCls={textCls} />
        <MapPin size={14} className="flex-shrink-0 text-fg-faint" />
      </button>
      {open && <LocationModal raw={value} onCommit={v => onCommit?.(v)} onClose={() => setOpen(false)} />}
    </>
  );
}
