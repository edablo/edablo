// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useSearchScope.js -- T2508: which rows the summary footer adds up while the
// reader searches.
//
// The search box filters in the BROWSER, over the formatted text of every column, so the
// server cannot repeat it. The footer therefore asks about exactly the rows that are left
// on the screen, through the row-id scope it already has (T1187). Without a search the
// scope is passed on untouched.
import { useMemo } from 'react';

export function searchScope(term, rows, scopeRowIds = null) {
  if (!String(term ?? '').trim() || !Array.isArray(rows)) return scopeRowIds;
  // By id, not in screen order: sorting must not look like another set of rows.
  return rows.map((r) => r?.original?.Id).filter((v) => v != null).sort((a, b) => a - b);
}

export default function useSearchScope(term, rows, scopeRowIds = null) {
  return useMemo(() => searchScope(term, rows, scopeRowIds), [term, rows, scopeRowIds]);
}
