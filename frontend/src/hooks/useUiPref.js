// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useUiPref.js -- T1526: one per-user UI setting, stored on the ACCOUNT.
//
// the maintainer chose the server over localStorage (2026-09-06) precisely so a setting
// follows him to another device, so this hook must not quietly degrade into a
// local-only store when the write fails: it says so once, out loud. That is the
// difference between "saved" and "saved where you happened to be sitting".
//
// localStorage is still used, but only as a CACHE for the first paint -- the
// server is the source of truth and overwrites it as soon as it answers. Without
// it the favourites bar would flash empty every time the picker opens.
import { useCallback, useEffect, useState } from 'react';
import { getUiPrefs, setUiPref } from '../api/uiPrefs';
import { readJSON, writeJSON } from '../utils/storage';
import { showToast } from '../utils/toast';

const CACHE = (key) => 'edablo.uipref.' + key;

export default function useUiPref(key, fallback) {
  const [value, setValue] = useState(() => readJSON(CACHE(key), fallback));

  useEffect(() => {
    let alive = true;
    getUiPrefs()
      .then(all => {
        if (!alive || !all || typeof all !== 'object') return;
        // A key the user has never set is ABSENT, which is not the same as null:
        // absent means "use the fallback", null would mean "they cleared it".
        if (!Object.prototype.hasOwnProperty.call(all, key)) return;
        setValue(all[key]);
        writeJSON(CACHE(key), all[key]);
      })
      .catch(() => { /* silent-ok: a convenience setting must never block the UI that reads it */ });
    return () => { alive = false; };
  }, [key]);

  const update = useCallback((next) => {
    setValue(next);
    writeJSON(CACHE(key), next);
    setUiPref(key, next)
      .then(r => { if (r && r.stored === false) showToast('Saved on this screen only — the server did not store it'); })
      .catch(() => showToast('Saved on this screen only — the server could not be reached'));
  }, [key]);

  return [value, update];
}
