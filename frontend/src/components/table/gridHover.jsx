// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/gridHover.jsx -- T2722
// What the mouse is over in ONE grid: the row, the cell with the fill corner and
// the cell with the expand icon.
//
// These were three React states in TableGrid, so every move onto another row
// rendered the whole visible grid (~28 ms, ~110 ms on a slow office PC: the
// trains of long tasks of GlitchTip #115). They live in a small store now, and a
// <HoverRow> subscribes to ITS OWN part of it: a move renders the row that was
// left and the row that was entered. A render of the grid still renders every
// row, as before, so nothing here can hold a stale row on the screen.
import { useState, useSyncExternalStore } from 'react';
import { quietHover } from './scrollQuiet';

function createGridHover() {
  const now = { row: null, cellKey: null, expand: null };   // expand: { rowId, colId }
  const listeners = new Set();
  const setter = (key, same) => (v) => {
    if (same(now[key], v)) return;
    now[key] = v;
    listeners.forEach((fn) => fn());
  };
  return {
    now,
    subscribe: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
    setRow: setter('row', Object.is),
    setCellKey: setter('cellKey', Object.is),   // 'ri:ci'
    // T2239: not set while rows pass under a still cursor
    setExpandCell: quietHover(setter('expand', (a, b) => a?.rowId === b?.rowId && a?.colId === b?.colId)),
  };
}

export function useGridHover() {
  return useState(createGridHover)[0];
}

// One row of the grid. `ri` = the row's index for the fill corner (-1 = none).
// `render` gets this row's part of the hover; each value read below is a
// primitive (or the stored object itself), so an unchanged row does not render.
export function HoverRow({ hover, rowId, ri, render }) {
  const { subscribe, now } = hover;
  const isHovered = useSyncExternalStore(subscribe, () => now.row === rowId);
  const cellKey = useSyncExternalStore(subscribe, () => (ri >= 0 && now.cellKey?.startsWith(ri + ':') ? now.cellKey : null));
  const expandCell = useSyncExternalStore(subscribe, () => (now.expand?.rowId === rowId ? now.expand : null));
  return render({ isHovered, cellKey, expandCell });
}
