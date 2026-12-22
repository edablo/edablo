// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * useWidgetUserFilters.js (T1474)
 *
 * The "user filters + column narrowing" block that five widgets had each pasted
 * for themselves -- Scheduler, Matrix, Tree, RouteMap and Timer, 26 to 35 lines
 * apiece, and byte-identical once whitespace and comments are stripped. It was
 * written once for the Tree (T1393) and copied into the other four over the
 * following two days; the sixth widget would have copied it again.
 *
 * That is not a hypothetical cost. KL-698 travelled by exactly this route: a
 * literal `= []` default shipped in the Tree, was copied into Matrix, Scheduler
 * and the Timer before anyone measured it, and cost 4154 requests in nine
 * seconds on one page. Five copies of a block means five places to fix, and the
 * next widget copies whichever version it happened to find.
 *
 * What the block actually does, and why each part cannot be dropped:
 *
 *   visible tabs/dropdowns   a tab whose `visibleTo` excludes the viewer must
 *                            not merely render hidden -- it must not be in the
 *                            list the rest of the hook reasons about.
 *   filter TREE              the active tab's conditions AND the dropdown
 *                            conditions, as one group tree the renderer applies
 *                            CLIENT-side. Deliberately not folded into the fetch
 *                            WHERE: the print publisher closes over the same
 *                            blocks the screen shows, so paper agrees with the
 *                            screen rather than with the request (T1393).
 *   filter FIELD IDS         these widgets narrow the columns they request
 *                            (T1378). A condition on a column the payload never
 *                            carried evaluates as empty and silently empties the
 *                            view -- that is T1381, and it is invisible: no
 *                            error, just nothing.
 *   colour FIELD IDS         same trap from the other side (T1404 step 4): a
 *                            colour rule reads a field, so its columns must be
 *                            requested too or the rule never matches and the
 *                            view renders in default colours, quietly.
 *
 * FOR A CALLER THAT FILTERS SERVER-SIDE (T1755). TableGrid and ListView do not
 * evaluate conditions in the browser -- a paginated grid cannot narrow a page it
 * never fetched -- so they take `curatedTabWhere` + `dropFilterStr` and AND them
 * into the request, where the five widgets above take `userFilterTree`. Two
 * things such a caller must know:
 *
 *   `curatedTabWhere`, not `tabFilterStr`. It is the same string until a personal
 *   set is picked, and the SET's conditions once one is -- carrying the rule the
 *   tree carries and the raw strings do not (a personal set REPLACES the designer
 *   tab, it does not narrow it further). Take the raw `tabFilterStr` instead and
 *   clicking "My filters" changes no rows and says nothing.
 *
 *   Do NOT pass `onTypeConfigChange` if the caller already has a reorder handler
 *   of its own (TableGrid forwards the parent's `onReorderUserTabs` prop). This
 *   hook would derive a SECOND one, and that handler WRITES the designer's
 *   configuration -- two live writers over one strip is a real bug, not untidiness.
 *
 * The JSON.stringify dependencies on the tree memo are deliberate and were in
 * all five copies: activeTabFilters and dropdownConditions are rebuilt objects,
 * so an identity dependency would recompute every render.
 */
import { useCallback, useMemo } from 'react';

import useSavedFilterSets, { mineTabId, isMineTabId, setIdOfTab } from './useSavedFilterSets';
import useUserFilters from './useUserFilters';
import useUserFilterReorder from './useUserFilterReorder';
import { useVisibleUserTabs, useVisibleUserDropdowns } from './useVisibleUserFilters';
import { conditionFieldIds } from '../utils/conditionEval';
import { toWhereString } from '../components/FilterControl/utils';
import { colorRuleFieldIds } from '../components/table/tableHelpers';
import { dropdownSnapshot, dropdownsOfSet } from '../utils/filterSets';

export default function useWidgetUserFilters({
  userTabs, userDropdowns, userTabsEnabled, userDropdownsEnabled,
  widgetKey, defaultTabId, filterPersistence, onTypeConfigChange, colorRules,
  // T1536: the viewer's OWN saved sets. Off unless the designer turned it on for
  // this widget (the maintainer 2026-09-08), and `allowSavedFilters` gates the FETCH as
  // well as the buttons -- a widget with the feature off spends no request on it.
  allowSavedFilters = false,
}) {
  const visibleUserTabs = useVisibleUserTabs(userTabs);
  const visibleUserDropdowns = useVisibleUserDropdowns(userDropdowns);
  const { onReorderTabs, onReorderDropdowns } = useUserFilterReorder({ userTabs, userDropdowns, onTypeConfigChange });
  const {
    activeTabId, setActiveTabId, dropdownValues, setDropdownValues, defaultDropValues,
    activeTabFilters, dropdownConditions,
    // T1755: the inner hook has always derived these two, and this wrapper simply
    // did not pass them on -- which is why the only widgets that could adopt it
    // were the ones filtering CLIENT-side off `userFilterTree`. A table filters
    // SERVER-side and needs the WHERE strings; handing them over is additive and
    // no existing consumer can notice.
    tabFilterStr, dropFilterStr,
  } = useUserFilters({
    userTabs: visibleUserTabs, userDropdowns: visibleUserDropdowns,
    userTabsEnabled, userDropdownsEnabled, widgetKey, defaultTabId, filterPersistence,
  });

  const savedSets = useSavedFilterSets(widgetKey, allowSavedFilters !== false && !!allowSavedFilters);

  // A saved set is shown as a tab of its own, in a group AFTER the designer's.
  // It is never merged into `userTabs`: that array is the designer's config and
  // the reorder handler WRITES IT BACK, so a personal entry mixed in would be
  // saved into everybody's configuration the first time somebody dragged a tab.
  const myTabs = useMemo(
    () => (savedSets.sets || []).map((set) => ({ id: mineTabId(set.id), label: set.name, mine: true })),
    [savedSets.sets]);

  const activeSet = useMemo(() => {
    if (!isMineTabId(activeTabId)) return null;
    const id = setIdOfTab(activeTabId);
    return (savedSets.sets || []).find((s) => s.id === id) || null;
  }, [activeTabId, savedSets.sets]);

  // T2517: picking an own set also puts back the dropdown values it was saved with.
  const pickTab = useCallback((id) => {
    setActiveTabId(id);
    const set = isMineTabId(id) ? (savedSets.sets || []).find((s) => s.id === setIdOfTab(id)) : null;
    const values = dropdownsOfSet(set, visibleUserDropdowns, defaultDropValues);
    if (values) setDropdownValues(values);
  }, [setActiveTabId, setDropdownValues, savedSets.sets, visibleUserDropdowns, defaultDropValues]);

  const userFilterTree = useMemo(() => {
    // A personal set REPLACES the designer tab's conditions -- it is a different
    // answer to the same question ("which rows am I looking at"), not an extra
    // narrowing on top of one. The dropdowns still apply: they are a second axis
    // the viewer is holding right now, and dropping them would make picking a
    // saved set silently reset the dropdown they just chose.
    if (activeSet) {
      const groups = [];
      const f = activeSet.filters;
      if (f && Array.isArray(f.conditions) && f.conditions.length)
        groups.push({ type: 'group', logicalOperator: f.logicalOperator || 'and', conditions: f.conditions });
      if (Array.isArray(dropdownConditions) && dropdownConditions.length)
        groups.push({ type: 'group', logicalOperator: 'and', conditions: dropdownConditions });
      return groups.length ? { logicalOperator: 'and', conditions: groups } : null;
    }
    const groups = [];
    if (activeTabFilters && Array.isArray(activeTabFilters.conditions) && activeTabFilters.conditions.length)
      groups.push({ type: 'group', logicalOperator: activeTabFilters.logicalOperator || 'and', conditions: activeTabFilters.conditions });
    if (Array.isArray(dropdownConditions) && dropdownConditions.length)
      groups.push({ type: 'group', logicalOperator: 'and', conditions: dropdownConditions });
    return groups.length ? { logicalOperator: 'and', conditions: groups } : null;
  }, [JSON.stringify(activeSet?.filters || null), JSON.stringify(activeTabFilters || null),
      JSON.stringify(dropdownConditions || [])]); // eslint-disable-line

  // T1755: the SERVER-side twin of `userFilterTree`, for renderers that filter in
  // the request instead of in the browser (TableGrid, ListView -- a paginated grid
  // cannot narrow a page it never fetched). It carries the SAME rule the tree
  // carries and that the two raw strings do not know: a personal set REPLACES the
  // designer tab's conditions rather than narrowing them further. Without it,
  // clicking a "My filters" tab on a table changes nothing on screen and says
  // nothing -- the exact silent failure this hook's header warns about.
  //
  // Shape matters as much as content: this replaces ONLY the tab half and leaves
  // the dropdown half alone, so a caller AND-s the same two parts it AND-s today.
  // With no personal set active it IS `tabFilterStr`, so the WHERE the server
  // receives is byte-identical to the one it received before this existed -- the
  // equivalence is structural, not something a test has to keep proving.
  const curatedTabWhere = useMemo(() => {
    if (!activeSet) return tabFilterStr;
    const f = activeSet.filters;
    return (f && Array.isArray(f.conditions) && f.conditions.length) ? toWhereString(f) : '';
  }, [activeSet, tabFilterStr]);

  // T1536: a saved set's conditions read columns too, and these widgets NARROW
  // the columns they request (T1378). A field left out of this list arrives
  // undefined and the condition evaluates as empty -- the view goes blank with
  // no error at all (T1381 / KL-684). So the sets are walked here exactly like
  // the designer's tabs, and for exactly the same reason.
  const userFilterFieldIds = useMemo(() => {
    const ids = [];
    for (const s of (savedSets.sets || [])) conditionFieldIds(s?.filters, ids);
    for (const t of (userTabs || [])) conditionFieldIds(t?.filters, ids);
    for (const d of (userDropdowns || [])) { if (d?.fieldId) ids.push(d.fieldId); conditionFieldIds(d?.optionsFilter, ids);  for (const ch of (d?.choices || [])) conditionFieldIds(ch?.filters, ids); }   // T2275: a choice option reads columns like a tab
    return ids;
  }, [userTabs, userDropdowns, savedSets.sets]);   // stable refs by default (utils/stableEmpty), so plain deps are safe

  const colorFieldIds = useMemo(
    () => [...colorRuleFieldIds(colorRules), colorRules?.backgroundField, colorRules?.leftBorderField].filter(Boolean),
    [colorRules]);

  return {
    visibleUserTabs, visibleUserDropdowns,
    activeTabId, setActiveTabId: pickTab, dropdownValues, setDropdownValues, defaultDropValues,
    activeTabFilters, dropdownConditions,
    tabFilterStr, dropFilterStr, curatedTabWhere,
    onReorderTabs, onReorderDropdowns,
    userFilterTree, userFilterFieldIds, colorFieldIds,
    // T1536: `saved` is the bar's whole input, assembled HERE rather than in six
    // widgets. Each of them adds one name instead of three lines -- which is not
    // only tidier: Timeline, RouteMap and Scheduler each sit within three lines
    // of their function-size cap, so three lines apiece was the difference
    // between this feature landing and three files needing a seam first.
    // Null when the designer left the feature off, which is also what turns the
    // control off in the bar -- one flag, one place.
    saved: allowSavedFilters
      ? { myTabs, save: savedSets.save,
          currentFilters: activeSet ? activeSet.filters : activeTabFilters,
          currentDropdowns: userDropdownsEnabled === false ? undefined : dropdownSnapshot(visibleUserDropdowns, dropdownValues) }
      : null,
    myTabs, activeSet, savedSets,
  };
}
