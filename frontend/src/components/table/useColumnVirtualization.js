// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useColumnVirtualization.js — T109-S2 horizontal COLUMN
// virtualization (T216, S7 finish — extracted verbatim from TableGrid).
// Rendering every column x every visible row freezes the thread on wide tables
// (BOM 248 cols). Mirror the vertical row virtualizer with a HORIZONTAL one over
// the NON-frozen visible columns; frozen (sticky) columns + the lead cell always
// render. Header, body and footer share this ONE window object because
// table-layout:fixed needs an identical column structure across every row.
// Narrow tables (<= threshold) get colWindow=null -> classic full render, unchanged.
// The three refs live in useColumnReveal (scrollToCol reads them) and are filled
// here synchronously during render — same write-during-render pattern as
// setupSortRef in TableGrid.
import { useMemo, useEffect } from 'react';
import { useVirtualizer } from '@tanstack/react-virtual';

// T109-S2: only tables wider than this get horizontal COLUMN virtualization; narrower
// tables keep the classic full-render path (byte-for-byte, zero regression).
const COL_VIRTUALIZE_THRESHOLD = 40;

export function useColumnVirtualization({
  table, colHidden, frozenColsMap, colsReady,
  columnSizing, columnVisibility, scrollZoneRef,
  colVirtualizerRef, colVirtColsRef, virtualizeColsRef,
}) {
  const _colVirtCols = useMemo(() => {
    const vis = table.getVisibleLeafColumns().filter(c => !colHidden[c.id]);
    return frozenColsMap ? vis.filter(c => frozenColsMap[c.id] == null) : vis;
  }, [table, colHidden, frozenColsMap, columnSizing, columnVisibility]); // eslint-disable-line
  const _virtualizeCols = colsReady && _colVirtCols.length > COL_VIRTUALIZE_THRESHOLD;
  const colVirtualizer = useVirtualizer({
    horizontal: true,
    count: _virtualizeCols ? _colVirtCols.length : 0,
    getScrollElement: () => scrollZoneRef.current,
    estimateSize: (i) => (_colVirtCols[i]?.getSize?.() ?? 150),
    overscan: 4,
  });
  // Re-measure when column widths change (resize) so padding stays pixel-exact.
  useEffect(() => { if (_virtualizeCols) colVirtualizer.measure(); }, [columnSizing, _virtualizeCols]); // eslint-disable-line
  // Always-current refs for scrollToCol (declared in useColumnReveal, before
  // colVirtualizer/_colVirtCols/_virtualizeCols exist) -- same synchronous
  // write-during-render pattern as setupSortRef in TableGrid.
  colVirtualizerRef.current = colVirtualizer;
  colVirtColsRef.current = _colVirtCols;
  virtualizeColsRef.current = _virtualizeCols;
  // Recomputed every render (TableGrid re-renders on h-scroll via the virtualizer);
  // the child renderers re-render on scroll anyway, so no memo needed.
  const _colWinItems = _virtualizeCols ? colVirtualizer.getVirtualItems() : [];
  const colWindow = (_virtualizeCols && _colWinItems.length) ? {
    cols: _colVirtCols,                                           // index space for items[].index
    items: _colWinItems,                                         // [{index,start,size,end,...}]
    padLeft: _colWinItems[0].start,
    padRight: colVirtualizer.getTotalSize() - _colWinItems[_colWinItems.length - 1].end,
    frozenIds: frozenColsMap ? new Set(Object.keys(frozenColsMap)) : new Set(),
  } : null;

  return { colWindow };
}
