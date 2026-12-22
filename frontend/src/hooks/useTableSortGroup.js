// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useMemo, useEffect } from 'react';
import { collatorCompare } from '../utils/sortingFns';   // T1090 S4: one collation for every label the user reads
import { readJSON, readRaw, writeJSON, removeKey, tableStateKey } from '../utils/storage';
import { USER_GROUP_UNSET } from '../components/table/constants';
import useGroupCollapse from './useGroupCollapse';
import { sortByOptionOrder } from '../utils/multiSelectOrder';

/**
 * useTableSortGroup - sort persistence + grouping engine extracted from TableGrid (S8 slice 4).
 *
 * Owns: user-sort localStorage persistence (edablo_sort_{tableId}__{scopeId}), user-grouping
 * state + persistence (edablo_user_group_{tableId}__{scopeId}), group-collapse state, and the pure group-tree
 * helpers (buildGroupTree / flattenGroupRender / collectAllPathKeys) + activeGrouping memo.
 *
 * MUST be called AFTER useTableData (buildGroupTree reads dataKeyRef.current, which useTableData
 * owns) and BEFORE useReactTable (it provides onSortingChange = handleSortingChange).
 *
 * The memos that CALL these helpers (groupTree / renderItems) stay in TableGrid because they read
 * table.getRowModel().rows from the tanstack instance. The JSX render helper getGroupDisplayValue
 * also stays in TableGrid (this hook is pure .js, no JSX).
 */
function useTableSortGroup({
  tableId,
  // T1255: unique per-REPRESENTATION id (widget instance + active view), the
  // same scoping T257 gave column widths and T270 gave user filter tabs.
  scopeId = null,
  allowUserSort = false,
  grouping = null,
  setSorting,
  setHasUserSort,
  setupSortRef,
  dataKeyRef,
  fieldTitlesRef,
  schemaMapRef,
  rawMode = false,
}) {
  const [userGroupingState, setUserGroupingState] = useState(USER_GROUP_UNSET);

  // T1255: user sort and user grouping are the WIDGET's own session state, not
  // the table's. Keyed by tableId alone they were shared by every widget over
  // that table: grouping the invoices table on a page also grouped the "Powiazane
  // faktury" linked widget inside a service record, which has its OWN Grouping tab
  // in setup and nothing to do with that page (the maintainer, 2026-08-29). The comment in
  // ListView called this sharing "known + accepted"; it is neither, and the block
  // below already patched half of it for Raw Data only. scopeId namespaces the
  // override the way widthScopeId does in useTableColumns; hosts without one
  // (ListPanel) keep the legacy per-table key. Old shared keys are NOT migrated --
  // their values are cross-widget-polluted, so a scoped host starts from the
  // widget's configured default until the user sets its own.
  const LS_SORT_KEY  = tableStateKey('edablo_sort_',       tableId, scopeId);
  const LS_GROUP_KEY = tableStateKey('edablo_user_group_', tableId, scopeId);

  // Restore user sort from localStorage (or fall back to the owner default sort).
  // rawMode (Raw Data): the localStorage key is per-TABLE, so a normal widget on
  // the same table could bleed its session sort in. In Raw Data sort is purely
  // per-view (view.sort -> setupSortRef), so skip the localStorage read entirely.
  useEffect(() => {
    if (!LS_SORT_KEY) return;
    if (allowUserSort && !rawMode) {
      try {
        const saved = readJSON(LS_SORT_KEY, null);
        if (Array.isArray(saved) && saved.length) { setSorting(saved); setHasUserSort(true); return; }
      } catch {}
    }
    if (setupSortRef.current?.length) setSorting(setupSortRef.current);
  }, [LS_SORT_KEY]); // eslint-disable-line

  // Restore user grouping from localStorage
  useEffect(() => {
    if (!LS_GROUP_KEY) return;
    try {
      const raw = readRaw(LS_GROUP_KEY);
      if (raw === null) return; // key absent -> UNSET (use dev default)
      setUserGroupingState(JSON.parse(raw)); // null (cleared) or array
    } catch {}
  }, [LS_GROUP_KEY]);

  const setUserGrouping = val => {
    setUserGroupingState(val);
    if (LS_GROUP_KEY) {
      if (val === USER_GROUP_UNSET) removeKey(LS_GROUP_KEY);
      else writeJSON(LS_GROUP_KEY, val);
    }
  };

  const handleSortingChange = updater => {
    if (!allowUserSort) return;
    setSorting(prev => {
      const next = typeof updater === 'function' ? updater(prev) : updater;
      if (LS_SORT_KEY) { writeJSON(LS_SORT_KEY, next); }
      setHasUserSort(true);
      return next;
    });
  };

  const resetUserSort = () => {
    if (LS_SORT_KEY) { removeKey(LS_SORT_KEY); }
    const def = setupSortRef.current?.length ? setupSortRef.current : [];
    setSorting(def);
    setHasUserSort(false);
  };

  // -- Grouping helpers --
  const getGroupKeyStr = v => {
    if (v == null || v === '') return '__empty__';
    if (Array.isArray(v)) { const s = v.map(x => typeof x === 'object' ? (x.value ?? x.title ?? String(x.Id ?? '')) : String(x)).filter(Boolean).join(','); return s || '__empty__'; }
    if (typeof v === 'object') return String(v.value ?? v.title ?? v.Id ?? '') || '__empty__';
    return String(v);
  };
  const buildGroupTree = (rows, levels, parentPath = '') => {
    if (!levels.length || !rows.length) return null;
    const [level, ...rest] = levels;
    const dataKey = dataKeyRef.current[level.fieldId] ?? fieldTitlesRef.current[level.fieldId] ?? level.fieldId;
    const grouped = new Map();
    // T2036: a multi-select groups by its SET in option order, not click order.
    const _lvlSchema = schemaMapRef.current[level.fieldId];
    const _multi = _lvlSchema?.uidt === 'MultiSelect';
    for (const row of rows) { const rawVal = _multi ? sortByOptionOrder(row.original[dataKey], _lvlSchema.options) : row.original[dataKey]; const ks = getGroupKeyStr(rawVal); if (!grouped.has(ks)) grouped.set(ks, { ks, rawVal, rows: [] }); grouped.get(ks).rows.push(row); }
    const _BGN = new Set(["Number","Decimal","Currency","Percent","FormulaNumber","Rating","Duration","AutoNumber","Count"]);
    const _BGD = new Set(["Date","DateTime","CreatedTime","LastModifiedTime"]);
    const buidt = schemaMapRef.current[level.fieldId]?.uidt ?? "";
    const sorted = Array.from(grouped.values()).sort((a, b) => {
      if (a.ks === "__empty__") return 1;
      if (b.ks === "__empty__") return -1;
      let cmp = 0;
      if (_BGD.has(buidt))      { cmp = new Date(a.ks) - new Date(b.ks); }
      else if (_BGN.has(buidt)) { cmp = parseFloat(a.ks) - parseFloat(b.ks); }
      else                      { cmp = collatorCompare(a.ks, b.ks); }
      return level.desc ? -cmp : cmp;
    });
    return sorted.map(g => {
      const pathKey = parentPath ? `${parentPath}||${level.fieldId}:${g.ks}` : `${level.fieldId}:${g.ks}`;
      return { pathKey, fieldId: level.fieldId, rawVal: g.rawVal, defaultCollapsed: level.defaultCollapsed ?? false, rows: g.rows, children: rest.length ? buildGroupTree(g.rows, rest, pathKey) : null };
    });
  };
  const flattenGroupRender = (tree, isCollapsedFn, depth = 0) => {
    if (!tree) return [];
    const result = [];
    for (const g of tree) {
      const isCollapsed = isCollapsedFn(g);
      result.push({ type: 'group', group: g, depth, isCollapsed });
      if (!isCollapsed) {
        if (g.children) result.push(...flattenGroupRender(g.children, isCollapsedFn, depth + 1));
        else for (const row of g.rows) result.push({ type: 'row', row, depth: depth + 1 });
      }
    }
    return result;
  };

  const activeGrouping = useMemo(() => {
    if (userGroupingState !== USER_GROUP_UNSET) {
      if (!userGroupingState || userGroupingState.length === 0) return null;
      return userGroupingState;
    }
    return (grouping && grouping.length > 0) ? grouping : null;
  }, [userGroupingState, grouping]);

  // T895: collapse semantics (override -> baseline -> defaultCollapsed, resolved at
  // render) live in useGroupCollapse, shared with Gallery. Session-only here: the
  // grid has never persisted collapse state, so no storageKey.
  const {
    isGroupCollapsed, toggleGroupCollapsed,
    collapseAllGroups, expandAllGroups, anyGroupCollapsed,
    collapseOverrides, collapseBaseline,
  } = useGroupCollapse({ grouping: activeGrouping });

  return {
    userGroupingState, setUserGrouping,
    isGroupCollapsed, toggleGroupCollapsed,
    collapseAllGroups, expandAllGroups, anyGroupCollapsed,
    collapseOverrides, collapseBaseline,   // raw state -- memo dependencies for callers
    activeGrouping,
    buildGroupTree, flattenGroupRender,
    handleSortingChange, resetUserSort,
  };
}

// T1500: the named export beside this default had no importer -- every caller
// takes the default. Two ways in for one function meant two styles in the tree
// and a false "unused" in every dead-code scan. T1348 removed sixteen of these;
// five survived because the hook NAMES appear in docs, so a repo-wide grep
// found them and the scan could not tell a doc mention from a call.
export default useTableSortGroup;
