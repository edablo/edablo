// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useRenderItems.js
// T1385: the ONE answer to "how does a row set flatten into a render list".
//
// TableGrid hands TableBody a flat list of `{ type, row|group, depth }` items.
// Today two shapes exist -- ungrouped (every row at depth 0) and grouped (group
// headers interleaved, `flattenGroupRender`) -- and both were computed inline in
// TableGrid. T1381 adds a THIRD, a parent/child tree, and the point of pulling
// this out first is that the third shape joins an existing answer instead of
// becoming a second implementation beside it. That is the same class as the six
// drifted read-only lists in KL-677, caught before the second copy existed
// rather than after the sixth.
//
// The dependency arrays below are moved CHARACTER FOR CHARACTER from TableGrid,
// eslint-disable comments included. They are hand-tuned and eslint-exempt: they
// decide WHEN the render list is recomputed, so "tidying" them here would be a
// behaviour change wearing the clothes of a refactor. If they look wrong, that
// is a separate ticket with its own measurement, not a drive-by.

// `buildGroupTree` / `flattenGroupRender` / `isGroupCollapsed` arrive as
// ARGUMENTS rather than imports: they belong to useTableSortGroup, which in
// TableGrid runs BEFORE the TanStack instance exists. That ordering is why this
// cannot simply live inside that hook -- it needs `table`, which does not exist
// yet at that point in the component.
import { useMemo } from 'react';
import { filterFn_includesString } from '@tanstack/react-table';
import useTableHierarchy, { PATH_KEY } from './useTableHierarchy';   // T2085: the third shape

export default function useRenderItems({
  table, activeGrouping, colsReady, isGroupCollapsed,
  buildGroupTree, flattenGroupRender,
  brRows, sorting, globalFilter, internalSearch,
  collapseOverrides, collapseBaseline, filteredData,
  hierarchy = null, dataKeyRef = null, fieldTitlesRef = null,
}) {
  // T2085: the parent link is read off the row the way buildGroupTree reads a
  // grouped field (dataKey, then title, then the id itself). Grouping wins when
  // both are set -- a group header and a parent row cannot share one list.
  const _pid = hierarchy?.parentFieldId || null;
  const _parentKey = _pid ? (dataKeyRef?.current?.[_pid] ?? fieldTitlesRef?.current?.[_pid] ?? _pid) : null;
  const _treeOn = !!_parentKey && !activeGrouping && colsReady;
  const _rows = table.getRowModel().rows;
  // T2274: who is a HIT. In tree mode TableGrid keeps the search away from TanStack
  // (treeSearchOff) and it is answered here with TanStack's OWN default global filter
  // fn over the same columns, so a hit is exactly what the flat table would keep.
  // Rows the server sent back only as ancestors (PATH_KEY) are never hits.
  const _q = _treeOn ? (internalSearch || globalFilter || '') : '';
  const _hasPath = _treeOn && _rows.some(r => r.original?.[PATH_KEY]);
  const isHit = useMemo(() => {
    if (!_q && !_hasPath) return null;
    const cols = _q ? (table.getAllLeafColumns?.() ?? []).filter(c => (c.getCanGlobalFilter ? c.getCanGlobalFilter() : true)) : [];
    const fv = filterFn_includesString.resolveFilterValue ? filterFn_includesString.resolveFilterValue(_q) : _q;
    return (r) => !r.original?.[PATH_KEY] && (!_q || cols.some(c => filterFn_includesString(r, c.id, fv)));
  }, [_q, _hasPath, _rows, colsReady]); // eslint-disable-line
  const tree = useTableHierarchy({
    on: _treeOn,
    rows: _rows, parentKey: _parentKey,
    searching: !!(globalFilter || internalSearch), lead: hierarchy?.lead || 'level', isHit,
  });

  const groupTree = useMemo(() => {
    if (!activeGrouping || !colsReady) return null;
    return buildGroupTree(table.getRowModel().rows, activeGrouping);
  }, [activeGrouping, brRows, sorting, globalFilter, internalSearch, colsReady]); // eslint-disable-line

  const renderItems = useMemo(() => {
    if (!activeGrouping || !groupTree) return table.getRowModel().rows.map(row => ({ type: 'row', row, depth: 0 }));
    return flattenGroupRender(groupTree, isGroupCollapsed);
  }, [groupTree, collapseOverrides, collapseBaseline, activeGrouping, brRows, filteredData, sorting, globalFilter, internalSearch]); // eslint-disable-line

  return { groupTree, renderItems: tree.items ?? renderItems, treeCtl: tree.ctl };
}
