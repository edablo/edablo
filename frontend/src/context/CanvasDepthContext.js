// SPDX-License-Identifier: AGPL-3.0-or-later
// context/CanvasDepthContext.js
// T959: how deeply an InterfaceCanvas is nested inside another InterfaceCanvas.
//
// A record-detail widget renders a record layout, which is itself a canvas --
// so in the Designer a canvas can live inside a grid tile of another canvas.
// Both levels drag from the SAME '.drag-handle' selector, so a field handle in
// the inner canvas also matched the OUTER grid's handle and the whole record
// detail tile moved instead of the field.
//
// Each canvas publishes its own depth on the grid root (data-canvas-depth) and
// cancels drags that start inside depth+1. Cancelling only the NEXT level is
// enough at any nesting: a drag started at depth 2 is cancelled by depth 0 (its
// depth-1 ancestor matches) and by depth 1 (depth-2 matches), leaving exactly
// the innermost canvas to handle it.
import { createContext } from 'react';

export const CanvasDepthContext = createContext(0);
