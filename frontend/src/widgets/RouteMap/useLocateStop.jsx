// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/RouteMap/useLocateStop.jsx
// T2307: the "Locate" button on a stop that has an address and no coordinates.
//
// Until T2307 one click looked the address up and wrote the first match straight
// into the row -- no question, no word about which field. On a PLAIN TEXT address
// column that write replaced the typed text with a location value
// ({"address": ..., "lat": ..., "lng": ...}), so a tester saw rows "change by
// themselves" in the table (tester #51, fabrikam).
//
// Now the lookup is still one click, but nothing is written before the user says so:
//   - a LOCATION field (field_meta.location): a dialog names the record, the field,
//     the place the geocoder found and the coordinates; Save writes ONLY that field
//     of that ONE record (the typed address is kept, lat/lng are added), the write
//     goes through the normal row PATCH -- so it lands in the record history -- and
//     registers its inverse on the undo stack (T136).
//   - a PLAIN TEXT field: nothing is written at all. Turning readable text into a
//     JSON value is not a side effect a map button may have; the pin is shown on
//     this map for the rest of the visit, and the dialog says how to keep it
//     (make the field a Location field).
import { useState } from 'react';
import i18n from 'i18next';
import { apiGet } from '../../api/client';
import { patchBrRecord } from '../../api/baserow';
import { undoStore } from '../../state/undoStore';
import { serializeLocation } from '../../utils/locationValue';
import ConfirmDialog from '../../components/ConfirmDialog';

const fmt = (n) => Number(n).toFixed(5);

export default function useLocateStop({ locField, tableId, pageId, wid, reload, onError, setTempCoords, t }) {
  const [locating, setLocating] = useState(null);
  const [pending, setPending] = useState(null);   // { s, hit } awaiting the user's answer
  const saves = !!locField?.location;

  const locate = async (s) => {
    if (!locField || locating || pending) return;
    setLocating(s.id);
    try {
      const r = await apiGet('/api/geo/search?q=' + encodeURIComponent(s.address) + '&limit=1&lang=' + i18n.language, { noOfflineReport: true });
      const hit = r?.results?.[0];
      if (!hit) { onError(t('routeMap.noMatch', { address: s.address })); return; }
      setPending({ s, hit });
    } catch (e) {
      onError(e?.message || t('routeMap.lookupFailed'));
    } finally {
      setLocating(null);
    }
  };

  const save = async ({ s, hit }) => {
    const key = locField.title;
    const before = s.raw ?? '';
    const after = serializeLocation({ address: s.address, lat: hit.lat, lng: hit.lng, src: 'geocode' });
    setLocating(s.id);
    try {
      await patchBrRecord(tableId, s.id, { [key]: after }, pageId, wid);
      // T136: a data write is a step on the global undo stack -- undo puts the
      // bare address back, redo re-applies the coordinates (no second lookup).
      undoStore.recordAction({
        label: t('routeMap.undoLocated', { label: s.label }), op: 'cell',
        undo: () => patchBrRecord(tableId, s.id, { [key]: before }, pageId, wid),
        redo: () => patchBrRecord(tableId, s.id, { [key]: after }, pageId, wid),
      });
      reload();
    } catch (e) {
      onError(e?.message || t('routeMap.lookupFailed'));
    } finally {
      setLocating(null);
    }
  };

  const confirm = () => {
    const p = pending;
    setPending(null);
    if (!p) return;
    if (saves) { save(p); return; }
    setTempCoords(m => new Map(m).set(p.s.id, { lat: p.hit.lat, lng: p.hit.lng }));
  };

  const confirmEl = pending ? (
    <ConfirmDialog
      message={t(saves ? 'routeMap.locateSaveMsg' : 'routeMap.locateTextMsg', {
        label: pending.s.label, address: pending.s.address, place: pending.hit.label || pending.s.address,
        lat: fmt(pending.hit.lat), lng: fmt(pending.hit.lng), field: locField?.title ?? '',
        interpolation: { escapeValue: false },
      })}
      confirmLabel={t(saves ? 'routeMap.locateSaveBtn' : 'routeMap.locateShowBtn')}
      onCancel={() => setPending(null)}
      onConfirm={confirm}
    />
  ) : null;

  return { locating, locate, confirmEl, saves };
}
