// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useSavedFilterSets.js (T1536)
 *
 * A viewer's OWN named filter sets for one widget -- "moje pilne w tym tygodniu"
 * -- kept apart from the tabs the designer defines for everybody.
 *
 * WHERE THEY LIVE, AND WHY NOT WHERE THE TICKET SAID. The audit's sketch asked
 * for "a per-user prefs table (backend, not LS)". That table already exists:
 * `panel.ui_prefs` + /api/ui-prefs landed in T1526, three days AFTER the audit
 * was written, for exactly the reason named here -- the maintainer's "on the account, on
 * the server", so a setting follows him from phone to laptop. So this feature
 * adds one KEY, not a table and not an endpoint. (Second time in a day that an
 * audit sketch turned out to be older than the tree.)
 *
 * Isolation comes free with that store and is worth stating, because saved
 * filters look like data and are not: (tenant_id, login) are taken from the
 * SESSION on every call, never from the request body, so a caller can only ever
 * read or write their own row. Nobody else's sets are reachable, by construction
 * rather than by a check somebody has to remember.
 *
 * ONE KEY PER WIDGET, not one key holding every widget's sets: a widget is the
 * unit the designer switches this on for, and a single blob would mean every
 * save rewriting sets belonging to widgets the viewer is not even looking at.
 *
 * `enabled` is the designer's gate (the maintainer, 2026-09-08: "wolalbym zeby to byla
 * decyzja designera czy pozwala na zapis wlasnych filtrow przy tej tabeli"), and
 * it gates the FETCH too, not merely the buttons -- a widget with the feature off
 * must not spend a request on it.
 *
 * A failed read yields an empty list and no error surface. These are a
 * convenience; a transient miss must leave the widget exactly as usable as it is
 * today, which is what `noOfflineReport` on the client is already saying.
 */
import { useState, useEffect, useCallback, useRef } from 'react';

import { getUiPrefs, setUiPref } from '../api/uiPrefs';

export const KEY_PREFIX = 'savedFilters:';
export const MINE_PREFIX = 'my:';

/** The ui-prefs key holding one widget's sets. */
export const setsKey = (widgetKey) => KEY_PREFIX + String(widgetKey ?? '');

/** A tab id for one saved set -- namespaced so it can never collide with a
 *  designer tab id or with the synthetic 'all'. */
export const mineTabId = (id) => MINE_PREFIX + String(id);
export const isMineTabId = (tabId) => typeof tabId === 'string' && tabId.startsWith(MINE_PREFIX);
export const setIdOfTab = (tabId) => (isMineTabId(tabId) ? tabId.slice(MINE_PREFIX.length) : null);

const newId = () => 's' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

export default function useSavedFilterSets(widgetKey, enabled) {
  const [sets, setSets] = useState([]);
  const [loaded, setLoaded] = useState(false);
  // The write path reads the CURRENT list without depending on it: a save that
  // closed over a stale array would silently drop a set added a moment earlier.
  const setsRef = useRef(sets);
  setsRef.current = sets;

  const key = setsKey(widgetKey);

  useEffect(() => {
    if (!enabled || !widgetKey) { setSets([]); setLoaded(false); return undefined; }
    let live = true;
    getUiPrefs()
      .then((all) => {
        if (!live) return;
        const v = all && all[key];
        setSets(Array.isArray(v) ? v : []);
        setLoaded(true);
      })
      .catch(() => { if (live) { setSets([]); setLoaded(true); } });
    return () => { live = false; };
  }, [key, enabled, widgetKey]);

  // Optimistic on screen, persisted behind it -- the same shape T1526 chose for
  // favourites. A write that does not reach the database leaves the viewer's
  // screen right and their account wrong, which is the honest failure here:
  // refusing the change on screen would lose work they just did.
  const persist = useCallback((next) => {
    setSets(next);
    // T1646: the READ side refused a missing widgetKey from the start; the write
    // side did not, so it wrote to `savedFilters:` -- one degenerate key shared by
    // every widget that lost its id. Nobody saw it because the read refusal meant
    // nobody ever read that key back. A silent write to the wrong key is worse
    // than no write: on screen the set appears, and it is gone after a reload.
    if (!widgetKey) return;
    setUiPref(key, next).catch(() => { /* silent-ok: a convenience setting */ });
  }, [key, widgetKey]);

  const save = useCallback((name, payload) => {
    const trimmed = String(name ?? '').trim();
    if (!trimmed) return null;
    const entry = { id: newId(), name: trimmed, ...payload };
    persist([...setsRef.current, entry]);
    return entry;
  }, [persist]);

  const rename = useCallback((id, name) => {
    const trimmed = String(name ?? '').trim();
    if (!trimmed) return;
    persist(setsRef.current.map((s) => (s.id === id ? { ...s, name: trimmed } : s)));
  }, [persist]);

  const remove = useCallback((id) => {
    persist(setsRef.current.filter((s) => s.id !== id));
  }, [persist]);

  // At most one default, and picking the one already default clears it -- so the
  // control is a toggle rather than a state you cannot leave.
  const setDefault = useCallback((id) => {
    const was = setsRef.current.find((s) => s.id === id)?.isDefault;
    persist(setsRef.current.map((s) => ({ ...s, isDefault: !was && s.id === id })));
  }, [persist]);

  return { sets, loaded, save, rename, remove, setDefault };
}
