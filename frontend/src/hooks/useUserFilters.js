// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useUserFilters.js
// Single source for the CURATED user-filter layer (tabs + dropdowns): a designer
// pre-configures named tabs (each a saved condition set) and dropdowns (pick-a-
// value controls) in UserFiltersTab, the end-user only picks between them. This
// hook owns the runtime state (active tab + dropdown values), per-widget
// localStorage persistence, defaults, hidden-filtering, and derives the Baserow
// WHERE string for the picked filters.
//
// This is NOT the ad-hoc FilterButton layer (where the user builds conditions
// per session -- that is userFilterButton / viewState.userFilters, separate and
// AND-ed alongside).
//
// Extracted (T88 S0) from the identical ~50-line block that TableGrid and
// ListView each carried. Table + List feed the derived strings into
// useTableFilters (which AND-s developer + quick + user conditions on top);
// new view renderers that do NOT mount useTableFilters (kanban/gallery/calendar)
// consume `userFilterWhere` directly and AND it into their own fetch WHERE.
//
// Schema-agnostic: the option lists the dropdown bar needs (fieldOptions) come
// from the RENDERER's own schema fetch and are passed straight to <UserFilterBar>
// -- this hook needs none of them, because the WHERE derivation reads only the
// dropdown defs (fieldId/fieldUidt) + the picked values.
//
// Contract for a caller: load the schema, call useUserFilters with the widget's
// userTabs/userDropdowns config, then pass the returned state (+ fieldOptions
// from your schema) to <UserFilterBar>, and AND `userFilterWhere` into the fetch.
// `widgetKey` scopes the LS keys (edablo_tab_<user>_<key> / edablo_drop_<user>_<key>);
// pass the page-widget id -- NOT the table id, or every widget on that table
// shares one stored selection (fixed for Table in T270). Whether anything is
// stored at all is the designer's call via `filterPersistence`.

import { useState, useMemo, useEffect, useRef, useCallback } from 'react';
import { readJSON, writeJSON, removeKey } from '../utils/storage';
import { toWhereString, dropdownsToConditions, dropdownsToWhere, andWhereStrings } from '../components/FilterControl/utils';
import { useActiveUserTab, useUserScope, PERSIST_REMEMBER, isResetPersistence } from './useActiveUserTab';
import { useVisibleUserTabs, useVisibleUserDropdowns } from './useVisibleUserFilters';

// T1995: true when every dropdown sits on the designer's default -- the state
// the bar's Reset produces. Compared on what the WHERE is built from
// (condition + value, and `disabled`), so the extra keys the bar adds on its
// way through (disabled:false, a normalised shape) do not count as a pick.
const sameAsDefaults = (vals, defaults) => Object.keys(defaults).every((id) => {
  const v = vals?.[id] || {};
  const d = defaults[id] || {};
  return !v.disabled
    && (v.condition ?? 'equal') === (d.condition ?? 'equal')
    && JSON.stringify(v.value ?? '') === JSON.stringify(d.value ?? '');
});

function useUserFilters({
  userTabs = [],
  userDropdowns = [],
  userTabsEnabled = true,
  userDropdownsEnabled = true,
  widgetKey = null,
  defaultTabId = null, // T132: designer-configured initial tab (typeConfig.defaultTabId), falls back to 'all'
  filterPersistence = PERSIST_REMEMBER, // T270: 'remember' = last pick wins | 'reset' = designer config on every mount
}) {
  // Hidden tabs/dropdowns are dropped for the end-user (the admin editor in
  // UserFiltersTab still shows all, incl. hidden). Idempotent if the caller
  // already pre-filtered (Table/List do) -- filtering a filtered list is a no-op.
  // T1012/T1014: the tab rule and the dropdown rule (hidden + the role
  // allowlist) now live in ONE place, useVisibleUserFilters, because both
  // predicates were hand-copied into the renderers as well and a second rule
  // would have been copied a dozen times over.
  const visibleUserTabs = useVisibleUserTabs(userTabs);
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);

  // T270: active tab (+ its persistence mode and per-user / per-widget LS key)
  // lives in useActiveUserTab, shared with Chart. See that file for why the
  // resolution is an effect and not a useState initialiser.
  const [activeTabId, setActiveTabId] = useActiveUserTab({
    visibleUserTabs, defaultTabId, widgetKey, persistence: filterPersistence,
  });

  // T270: dropdown values follow the SAME persistence mode and the same key
  // scoping as the tab -- 'reset' means the whole curated layer starts from the
  // designer's config on every mount, tabs and dropdowns alike.
  const userScope   = useUserScope();
  const dropRemember = !isResetPersistence(filterPersistence);
  const LS_DROP_KEY  = (dropRemember && widgetKey && userScope !== undefined)
    ? ('edablo_drop_' + userScope + '_' + widgetKey)
    : null;

  // Designer defaults, used by the bar's "reset to defaults" affordance. Keyed
  // on the dropdown DEFS, not [] (T270): with empty deps this snapshotted an
  // empty object whenever the widget config landed after mount -- the same
  // async race that made defaultTabId look dead.
  const dropDefsKey = JSON.stringify(
    (visibleUserDropdowns ?? []).map((d) => [d.id, d.defaultCondition ?? 'equal', d.defaultValue ?? '']),
  );
  const defaultDropValues = useMemo(() => {
    const d = {};
    (visibleUserDropdowns ?? []).forEach((dd) => {
      d[dd.id] = { condition: dd.defaultCondition ?? 'equal', value: dd.defaultValue ?? '' };
    });
    return d;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dropDefsKey]);

  const [dropdownValues, setDropValuesState] = useState({});
  const dropValuesRef = useRef({});   // synchronous mirror -- see useActiveUserTab
  const dropPickedRef = useRef(false);

  // Hydrate once the inputs are actually there (config landed; /me resolved when
  // the key is user-scoped). Stands down as soon as the end-user edits a value,
  // so it can never overwrite a deliberate choice.
  useEffect(() => {
    if (dropPickedRef.current) return;
    if (dropRemember && widgetKey && userScope === undefined) return;   // wait for /me
    let next = null;
    if (LS_DROP_KEY) {
      const stored = readJSON(LS_DROP_KEY, null);
      if (stored && typeof stored === 'object' && !Array.isArray(stored)) next = stored;
    }
    dropValuesRef.current = next || defaultDropValues;
    setDropValuesState(dropValuesRef.current);
  }, [LS_DROP_KEY, defaultDropValues, dropRemember, widgetKey, userScope]);

  // Only a deliberate user change persists (mount-time writes were what let a
  // half-resolved value overwrite the stored one).
  const setDropdownValues = useCallback((valOrFn) => {
    const next = typeof valOrFn === 'function' ? valOrFn(dropValuesRef.current) : valOrFn;
    if (next == null) return;
    dropPickedRef.current = true;
    dropValuesRef.current = next;
    setDropValuesState(next);
    if (!LS_DROP_KEY) return;
    // T1995: Reset (all back to the designer's defaults) forgets the stored
    // pick instead of storing a copy of today's defaults -- so a later change
    // of a default in the designer reaches this browser too.
    if (sameAsDefaults(next, defaultDropValues)) removeKey(LS_DROP_KEY);
    else writeJSON(LS_DROP_KEY, next);
  }, [LS_DROP_KEY, defaultDropValues]);

  // Sync values when the dropdown config changes (new ids appear / items
  // removed). Internal reconciliation, NOT a user pick -- goes through the raw
  // state setter so it neither persists nor freezes hydration.
  useEffect(() => {
    const next = { ...dropValuesRef.current };
    let changed = false;
    (visibleUserDropdowns ?? []).forEach((dd) => {
      const cur = next[dd.id];
      if (!cur || typeof cur !== 'object' || Array.isArray(cur)) {
        next[dd.id] = { condition: dd.defaultCondition ?? 'equal', value: dd.defaultValue ?? '' };
        changed = true;
      }
    });
    if (!changed) return;
    dropValuesRef.current = next;
    setDropValuesState(next);
  }, [JSON.stringify((visibleUserDropdowns ?? []).map((d) => d.id))]); // eslint-disable-line react-hooks/exhaustive-deps

  // Active-tab filter -> WHERE string (moved verbatim from useTableFilters).
  const tabFilterStr = useMemo(() => {
    if (userTabsEnabled === false) return '';
    if (!activeTabId || activeTabId === 'all') return '';
    const tab = (visibleUserTabs ?? []).find((t) => t.id === activeTabId);
    if (!tab?.filters?.conditions?.length) return '';
    return toWhereString(tab.filters);
  }, [activeTabId, visibleUserTabs]); // eslint-disable-line react-hooks/exhaustive-deps

  // T863: the SAME two curated layers, exposed structurally (not as WHERE
  // strings) for the create-record filter prefill. Gating mirrors the string
  // memos exactly -- a disabled layer or the 'all' tab contributes nothing.
  const activeTabFilters = useMemo(() => {
    if (userTabsEnabled === false) return null;
    if (!activeTabId || activeTabId === 'all') return null;
    const tab = (visibleUserTabs ?? []).find((t) => t.id === activeTabId);
    return tab?.filters?.conditions?.length ? tab.filters : null;
  }, [userTabsEnabled, activeTabId, visibleUserTabs]);

  const dropdownConditions = useMemo(() => {
    if (userDropdownsEnabled === false) return [];
    return dropdownsToConditions(visibleUserDropdowns, dropdownValues);
  }, [userDropdownsEnabled, JSON.stringify(visibleUserDropdowns), JSON.stringify(dropdownValues)]); // eslint-disable-line react-hooks/exhaustive-deps

  // Dropdown filter -> WHERE string (server-side; works with hidden cols + Lookup).
  const dropFilterStr = useMemo(() => {
    if (userDropdownsEnabled === false) return '';
    return dropdownsToWhere(visibleUserDropdowns, dropdownValues);
  }, [userDropdownsEnabled, JSON.stringify(visibleUserDropdowns), JSON.stringify(dropdownValues)]); // eslint-disable-line react-hooks/exhaustive-deps

  // Combined curated WHERE (tab AND dropdown) -- for renderers that derive their
  // own fetch WHERE and just need this one string to AND in.
  const userFilterWhere = useMemo(
    () => andWhereStrings([tabFilterStr, dropFilterStr]),
    [tabFilterStr, dropFilterStr],
  );

  return {
    activeTabId, setActiveTabId,
    dropdownValues, setDropdownValues,
    defaultDropValues,
    visibleUserTabs, visibleUserDropdowns,
    tabFilterStr, dropFilterStr,
    activeTabFilters, dropdownConditions,   // T863: structured curated layers (prefill)
    userFilterWhere,
  };
}

// T1500: the named export beside this default had no importer -- every caller
// takes the default. Two ways in for one function meant two styles in the tree
// and a false "unused" in every dead-code scan. T1348 removed sixteen of these;
// five survived because the hook NAMES appear in docs, so a repo-wide grep
// found them and the scan could not tell a doc mention from a call.
export default useUserFilters;
