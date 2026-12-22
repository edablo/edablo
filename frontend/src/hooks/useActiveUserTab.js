// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useActiveUserTab.js
// T270: ONE implementation of "which curated user-filter tab is active on mount"
// for every renderer that shows the tab bar -- useUserFilters (Table / ListView /
// Gallery / Kanban / Calendar) and Chart, which keeps its own filter derivation
// but shares this state primitive rather than re-rolling it.
//
// Two things live here, because they were previously wrong in two different ways.
//
// 1. PERSISTENCE MODE -- config key `filterPersistence`, designer switch in
//    UserFiltersTab. 'remember' = the end-user's last pick wins on the next
//    mount and the designer's DEFAULT tab is only the first-ever seed (the
//    pre-T270 behaviour of every renderer except Chart). 'reset' = localStorage
//    is neither read nor written, so leaving the section and coming back, or a
//    page reload, always starts from the DEFAULT tab (the pre-T270 behaviour of
//    Chart, which had no persistence at all). Neither was selectable before.
//
// 2. WHEN the initial tab is decided. The old code resolved it inside a
//    useState initialiser -- which runs ONCE, on the very first render, before
//    the async widget config has landed. With no tabs known yet a configured
//    DEFAULT was rejected (absent from knownIds), 'all' was picked instead, and
//    a mount effect immediately wrote that 'all' to localStorage, poisoning the
//    stored value for good. Symptom: "DEFAULT does nothing, ever". Here the
//    resolution lives in an effect that keeps re-running until the inputs it
//    needs are actually available, and stands down the moment the end-user
//    picks a tab (pickedRef) so it can never fight a deliberate choice.
//
// STORAGE KEYS are `edablo_tab_<userScope>_<widgetKey>`. Pre-T270 the key was
// `edablo_tab_<widgetKey>` and Table passed widgetKey = String(tableId), so every
// widget pointed at the same table shared one stored tab (changing it in one
// place moved the others), and nothing was scoped per user on a shared browser
// profile. Old keys are left in place, simply no longer read -- the one-time
// cost is that the first mount after this ships starts from DEFAULT.

import { useState, useEffect, useRef, useMemo, useCallback } from 'react';
import { readRaw, writeRaw, removeKey } from '../utils/storage';
import { useAuth } from '../context/AuthContext';
import { consumeJumpTab } from '../utils/jumpTab';

export const PERSIST_REMEMBER = 'remember';
export const PERSIST_RESET    = 'reset';

/** True when the config asks for the designer default on every mount. */
export const isResetPersistence = (mode) => mode === PERSIST_RESET;

/**
 * Fallback mode for a widget whose config predates T270 -- i.e. what the switch
 * shows, and what the renderer does, when `filterPersistence` is absent. Chart
 * never had localStorage persistence, so 'reset' IS its historical behaviour;
 * every other renderer remembered. Keeping both fallbacks here means the
 * designer switch and the runtime can never disagree about an unset config.
 */
// T1094 made 'pivot' join 'chart' on a PERSIST_RESET fallback. T1995 (the maintainer,
// 2026-10-22): the switch stays, but an unset config REMEMBERS for every
// renderer -- a worker who narrows a list to his project expects to find it so
// when he comes back. A widget explicitly switched to 'reset' keeps resetting.
// The argument is kept so the designer and the renderers keep one call shape.
export const defaultPersistenceFor = (_viewType) => PERSIST_REMEMBER;

/**
 * localStorage namespace for the current user.
 * `undefined` = AuthContext has not resolved /me yet -- callers must WAIT rather
 * than fall back, or the first write lands under the wrong (anonymous) key and
 * the real key never gets seeded. `null` context (no provider, e.g. an isolated
 * render in the designer) is not a pending state and resolves to 'anon'.
 */
export function useUserScope() {
  const auth = useAuth();
  if (!auth) return 'anon';
  const u = auth.user;
  if (u === undefined) return undefined;          // still loading
  return String(u?.baserow_user_id ?? u?.email ?? 'anon');
}

/**
 * Active user-filter tab + a setter that persists deliberate picks.
 *
 * @param {object[]} visibleUserTabs  hidden-filtered tab defs (id + filters)
 * @param {string?}  defaultTabId     designer's DEFAULT ('SET DEFAULT' in UserFiltersTab)
 * @param {string?}  widgetKey        per-widget-instance LS scope; null disables persistence
 * @param {string}   persistence      'remember' (default) | 'reset'
 * @returns {[string, function]} [activeTabId, setActiveTabId]
 */
export function useActiveUserTab({
  visibleUserTabs = [],
  defaultTabId = null,
  widgetKey = null,
  persistence = PERSIST_REMEMBER,
}) {
  const userScope = useUserScope();
  const remember  = !isResetPersistence(persistence);

  // 'all' may already sit inside visibleUserTabs as a position marker (see
  // utils/userTabs.js withAllTab) -- Set() de-dupes, so listing it is harmless.
  const knownIdsKey = (visibleUserTabs ?? []).map((t) => t?.id).join('|');
  const knownIds = useMemo(
    () => new Set(['all', ...(visibleUserTabs ?? []).map((t) => t?.id)]),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [knownIdsKey],
  );

  const storageKey = (remember && widgetKey && userScope !== undefined)
    ? ('edablo_tab_' + userScope + '_' + widgetKey)
    : null;

  const [activeTabId, setState] = useState('all');
  const pickedRef = useRef(false);
  // Mirror of the state, so a functional setter argument can be resolved
  // SYNCHRONOUSLY -- never compute a value to persist inside a setState updater
  // (React 18 defers updaters under a pending update; see INSTRUKCJA Key
  // learnings "React setState updater = cichy drop zapisu").
  const activeRef = useRef('all');

  // Resolve the initial tab as soon as -- and every time -- the inputs it
  // depends on change, until the user makes their own choice. Deliberately NOT
  // a useState initialiser: see the header note.
  useEffect(() => {
    if (pickedRef.current) return;
    if (remember && widgetKey && userScope === undefined) return;   // wait for /me
    // T1013 (priority 0): a StatTile jump that named a tab. Consumed only once
    // the tab config has actually landed -- knownIds bigger than the synthetic
    // 'all' is that proof. Spending the one-shot token on the empty first render
    // is the T859 trap: the token is gone, the config arrives a beat later, and
    // the jump silently lands on the default tab.
    //
    // A tab the user may not see is simply ABSENT from knownIds (useVisibleUserFilters
    // drops hidden + role-scoped tabs, T1012), and so is a tab the designer has
    // since deleted. Both fall through to the normal resolution below rather than
    // being forced onto the screen -- the jump can never reveal a tab its target
    // user has no business seeing.
    if (widgetKey && knownIds.size > 1) {
      const jumped = consumeJumpTab(widgetKey);
      if (jumped && knownIds.has(jumped)) {
        pickedRef.current = true;      // one-shot: later re-runs must not undo it
        activeRef.current = jumped;
        setState(jumped);
        return;                        // deliberately NOT persisted (see utils/jumpTab.js)
      }
    }
    let next = null;
    if (storageKey) {
      const stored = readRaw(storageKey);
      if (stored && knownIds.has(stored)) next = stored;
    }
    if (!next && defaultTabId && knownIds.has(defaultTabId)) next = defaultTabId;
    activeRef.current = next || 'all';
    setState(activeRef.current);
  }, [storageKey, defaultTabId, knownIds, remember, widgetKey, userScope]);

  // T1013: same-page jump. When the STAT tile and its target sit on the page
  // that is already mounted, no fresh mount ever reads the token -- this hook is
  // live with its own state, so the sender pokes it here. The token is consumed
  // only on a HIT, so an event that arrives before this widget's tab config has
  // landed leaves it for the mount path above instead of burning it (T859).
  // Same visibility rule as above: an unknown tab leaves the current one alone
  // rather than forcing a blank strip.
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.tabId || String(d.widgetKey) !== String(widgetKey)) return;
      if (!knownIds.has(d.tabId)) return;
      consumeJumpTab(widgetKey);
      pickedRef.current = true;
      activeRef.current = d.tabId;
      setState(d.tabId);
    };
    window.addEventListener('edablo:set-user-tab', h);
    return () => window.removeEventListener('edablo:set-user-tab', h);
  }, [widgetKey, knownIds]);

  // Only a deliberate pick writes to storage. Writing on mount (the pre-T270
  // shape) is what let a wrongly-resolved 'all' overwrite a real stored value.
  const setActiveTabId = useCallback((idOrFn) => {
    const next = typeof idOrFn === 'function' ? idOrFn(activeRef.current) : idOrFn;
    if (next == null) return;
    pickedRef.current = true;
    activeRef.current = next;
    setState(next);
    if (!storageKey) return;
    // T1995: back on the designer's default = nothing of the user's own to keep.
    // Storing it would pin today's default for this browser forever.
    if (String(next) === String(defaultTabId || 'all')) removeKey(storageKey);
    else writeRaw(storageKey, String(next));
  }, [storageKey, defaultTabId]);

  return [activeTabId, setActiveTabId];
}
