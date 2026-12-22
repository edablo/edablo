// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFillDragCursor.js — T1944: the fill-handle drag keeps a crosshair.
//
// The cells a fill drag passes over carry their own cursor (a hand on clickable
// ones), which won as soon as the pointer left the corner square -- so mid-drag
// it was unclear whether the fill was still on (the maintainer 2026-10-20). While
// `active`, a class on <html> overrides every element's cursor (index.css);
// the effect cleanup removes it when the drag ends.
import { useEffect } from 'react';

export default function useFillDragCursor(active) {
  useEffect(() => {
    if (!active) return;
    document.documentElement.classList.add('edablo-fill-dragging');
    return () => document.documentElement.classList.remove('edablo-fill-dragging');
  }, [active]);
}
