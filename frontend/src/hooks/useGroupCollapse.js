// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useGroupCollapse.js
//
// One implementation of "is this group collapsed?" for every widget that renders a
// group tree (Table / ListView via useTableSortGroup, Gallery directly).
//
// T894 replaced the old model -- a Set of collapsed pathKeys -- because a set cannot
// tell "the user expanded this" apart from "this group was not on screen when we
// seeded". A user-filter tab filters server-side, so switching tabs brings a
// different set of group values; anything absent from the seed read as expanded and
// the designer's defaultCollapsed was silently lost. T895 lifted the fix out of
// useTableSortGroup so Gallery, which builds its own tree, stops carrying a copy.
//
// The model:
//   overrides  Map pathKey -> bool, ONLY the groups the user actually clicked
//   baseline   null | true | false, set by Collapse all / Expand all
//   resolution override -> baseline -> the group's own defaultCollapsed, AT RENDER
//
// Nothing is ever seeded, so a group that first appears an hour later still gets a
// correct answer. Requirements on a tree node: `pathKey` and `defaultCollapsed`
// (both trees already carry them); `children` is walked when present.
//
// Persistence is optional. Pass storageKey to keep the state in localStorage
// (Gallery does, per widget+view); omit it for session-only state (the grid).
import { useState, useEffect, useRef } from 'react';
import { readJSON, writeJSON } from '../utils/storage';

const emptyCollapse = () => ({ overrides: new Map(), baseline: null });

// A stored value from before T895 is a plain array of collapsed pathKeys. It has no
// `overrides`, so it falls through to the empty state and the next write replaces it
// -- no migration branch to carry forever.
function readCollapse(storageKey) {
  if (!storageKey) return emptyCollapse();
  try {
    const raw = readJSON(storageKey, null);
    if (!raw || !Array.isArray(raw.overrides)) return emptyCollapse();
    return { overrides: new Map(raw.overrides), baseline: raw.baseline ?? null };
  } catch { return emptyCollapse(); }
}

/**
 * @param {object[]?} grouping  the active grouping DEFINITION (levels with fieldId +
 *                              defaultCollapsed). A change to it drops the session's
 *                              decisions so the designer's new defaults win.
 * @param {string?}   storageKey  localStorage key, or null for session-only state.
 */
function useGroupCollapse({ grouping = null, storageKey = null } = {}) {
  const [collapse, setCollapse] = useState(() => readCollapse(storageKey));

  const persist = next => {
    if (storageKey) {
      try { writeJSON(storageKey, { overrides: [...next.overrides], baseline: next.baseline }); } catch {}
    }
    return next;
  };

  const prevGroupingKeyRef = useRef(undefined);

  // A different key means a different widget/view: reload its state and make the
  // grouping effect below treat the next run as a first run, so it does not wipe
  // what we just restored.
  useEffect(() => {
    prevGroupingKeyRef.current = undefined;
    setCollapse(readCollapse(storageKey));
  }, [storageKey]);

  // Depends on the grouping DEFINITION only -- never on the tree -- so there is
  // nothing here for a first data load to race with (the failure T880 had to guard
  // against in the seeding version).
  useEffect(() => {
    const key = grouping
      ? JSON.stringify(grouping.map(g => ({ id: g.fieldId, dc: g.defaultCollapsed })))
      : '';
    if (prevGroupingKeyRef.current === undefined) { prevGroupingKeyRef.current = key; return; }
    if (key === prevGroupingKeyRef.current) return;
    prevGroupingKeyRef.current = key;
    setCollapse(persist(emptyCollapse()));
  }, [grouping]); // eslint-disable-line

  const isGroupCollapsed = g => (
    collapse.overrides.has(g.pathKey)
      ? collapse.overrides.get(g.pathKey)
      : (collapse.baseline === null ? !!g.defaultCollapsed : collapse.baseline)
  );

  const toggleGroupCollapsed = g => {
    const overrides = new Map(collapse.overrides);
    overrides.set(g.pathKey, !isGroupCollapsed(g));
    setCollapse(persist({ overrides, baseline: collapse.baseline }));
  };

  // The bulk actions drop the per-group decisions on purpose: "Collapse all" has to
  // hold for groups that are not on screen yet, and an override map can only speak
  // for keys it has already seen.
  const collapseAllGroups = () => setCollapse(persist({ overrides: new Map(), baseline: true }));
  const expandAllGroups   = () => setCollapse(persist({ overrides: new Map(), baseline: false }));

  const anyGroupCollapsed = tree => {
    if (!tree) return false;
    for (const g of tree) {
      if (isGroupCollapsed(g)) return true;
      if (g.children && anyGroupCollapsed(g.children)) return true;
    }
    return false;
  };

  return {
    isGroupCollapsed, toggleGroupCollapsed,
    collapseAllGroups, expandAllGroups, anyGroupCollapsed,
    // Raw state -- memo dependencies for callers (the resolver closure is rebuilt
    // every render and would defeat a useMemo that depended on it).
    collapseOverrides: collapse.overrides,
    collapseBaseline: collapse.baseline,
  };
}

// T1500: the named export beside this default had no importer -- every caller
// takes the default. Two ways in for one function meant two styles in the tree
// and a false "unused" in every dead-code scan. T1348 removed sixteen of these;
// five survived because the hook NAMES appear in docs, so a repo-wide grep
// found them and the scan could not tell a doc mention from a call.
export default useGroupCollapse;
