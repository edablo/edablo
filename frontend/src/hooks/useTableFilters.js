// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useMemo } from 'react';
import { toWhereString, andWhereStrings } from '../components/FilterControl/utils';
import { EMPTY_LIST } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

/**
 * useTableFilters - server-side filter derivation extracted from TableGrid (S8 slice 4).
 *
 * Owns the user-condition + quick-filter state and derives the Baserow WHERE string
 * (effectiveFilters) fed to useTableData. This is the SERVER filter layer: developer
 * `filters` prop AND user conditions AND quick filters AND the curated tab + dropdown
 * filters. The curated tab/dropdown WHERE strings (tabFilterStr / dropFilterStr) are
 * now owned by useUserFilters (T88 S0) and passed IN, so table + list share one source.
 * MUST be called BEFORE useTableData - effectiveFilters is an input.
 */
function useTableFilters({
  filters = '',
  quickFilterFields = EMPTY_LIST,
  fieldTypes,
  schemaMapRef,
  tabFilterStr = '',
  dropFilterStr = '',
}) {
  const [userConditions,    setUserConditions]    = useState({ logicalOperator: 'and', conditions: [] });
  const [quickFilterValues, setQuickFilterValues] = useState({});

  // Quick-filter values -> FilterControl condition objects. Exposed (T863) so
  // the create-record filter prefill can read the SAME structured conditions
  // the WHERE string is built from, instead of re-deriving the operator map.
  const quickConditions = useMemo(() => {
    const quickConds = [];
    quickFilterFields.forEach(fid => {
      const val = quickFilterValues[fid];
      if (!val) return;
      const uidt = schemaMapRef.current[fid]?.uidt ?? '';
      const ft   = fieldTypes[fid] ?? 'text';
      const op   = ft === 'singleSelect' ? 'equal' : ft === 'checkbox' ? 'boolean' : 'contains';
      quickConds.push({ id: fid + '_q', field: fid, fieldUidt: uidt, operator: op, value: val });
    });
    return quickConds;
  }, [quickFilterValues, quickFilterFields, fieldTypes]); // eslint-disable-line

  // User + quick filter -> WHERE string
  const userFilterStr = useMemo(() => {
    const hasUser  = userConditions.conditions.length > 0;
    const hasQuick = quickConditions.length > 0;
    if (!hasUser && !hasQuick) return '';
    if (!hasUser) return toWhereString({ logicalOperator: 'and', conditions: quickConditions });
    if (!hasQuick) return toWhereString(userConditions);
    const merged = { logicalOperator: 'and', conditions: [...userConditions.conditions, ...quickConditions] };
    return toWhereString(merged);
  }, [userConditions, quickConditions]);

  // Effective filters = developer filter AND user filter AND tab filter AND dropdown filter
  // tabFilterStr + dropFilterStr are derived by useUserFilters (T88 S0) and passed in.
  const effectiveFilters = useMemo(
    () => andWhereStrings([filters, userFilterStr, tabFilterStr, dropFilterStr]),
    [filters, userFilterStr, tabFilterStr, dropFilterStr]
  );

  return {
    userConditions, setUserConditions,
    quickFilterValues, setQuickFilterValues,
    quickConditions,
    effectiveFilters,
    userFilterStr,   // T2252: the tab counts need every layer BUT the tab
  };
}

// T1500: the named export beside this default had no importer -- every caller
// takes the default. Two ways in for one function meant two styles in the tree
// and a false "unused" in every dead-code scan. T1348 removed sixteen of these;
// five survived because the hook NAMES appear in docs, so a repo-wide grep
// found them and the scan could not tell a doc mention from a call.
export default useTableFilters;
