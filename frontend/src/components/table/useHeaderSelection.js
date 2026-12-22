// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useHeaderSelection.js — multi-column selection on the grid
// header row (T1091 S1). The selection is view-local and transient: it never
// reaches the page config, and it dies with the component.
//
// A PLAIN click is deliberately NOT a selection gesture. The header label
// already owns it (sort toggle), and taking that over would regress every grid
// in the product. The gestures are the modifier ones, Airtable/Excel style:
//   Ctrl/Cmd + click   toggles one column in or out, and becomes the anchor
//   Shift + click      replaces the selection with the range anchor..clicked
// Both run over the CURRENT VISIBLE order, so a range is "everything the user
// sees between these two headers", not an index span in the raw column config —
// hidden and filtered-out columns must not be dragged in by a range the user
// cannot see.
import { useState, useRef, useMemo, useCallback } from 'react';

const EMPTY = [];

export default function useHeaderSelection(enabled, orderedColIds) {
  const [selected, setSelected] = useState(() => new Set());
  const anchorRef = useRef(null);
  const orderRef = useRef(orderedColIds);
  orderRef.current = orderedColIds;

  // The exported id list is DERIVED, never stored: a column that gets hidden,
  // filtered away or deleted leaves the selection by construction. Keeping a
  // pruned copy in state would need an effect keyed on the order, and a stale
  // order in that effect would hand the group actions a field that is no longer
  // on screen. orderKey (not the array identity) is the real dependency — the
  // caller rebuilds the array every render, so depending on the array itself
  // would recompute forever.
  const orderKey = orderedColIds.join('\u0001');
  const ids = useMemo(() => {
    if (!enabled || selected.size === 0) return EMPTY;
    const out = (orderRef.current || EMPTY).filter(id => selected.has(id));
    return out.length ? out : EMPTY;
  }, [enabled, selected, orderKey]);   // orderKey IS the array's contents - eslint calls it
                                       // unnecessary because the array is read through a ref;
                                       // dropping it freezes the list at first render.

  const clear = useCallback(() => {
    anchorRef.current = null;
    setSelected(prev => (prev.size ? new Set() : prev));   // keep identity when already empty
  }, []);

  // Returns true when the click was consumed as a selection gesture, so the
  // caller knows to skip its own default and stop the event.
  const select = useCallback((colId, e) => {
    if (!enabled || !colId) return false;
    const range  = !!e?.shiftKey;
    const toggle = !!(e?.ctrlKey || e?.metaKey);
    if (!range && !toggle) return false;
    const order = orderRef.current || EMPTY;
    if (order.indexOf(colId) < 0) return false;
    if (range) {
      // No usable anchor (first gesture, or the anchor column left the view):
      // the clicked column becomes the anchor and the range is just itself.
      const anchor = (anchorRef.current && order.indexOf(anchorRef.current) >= 0)
        ? anchorRef.current : colId;
      const a = order.indexOf(anchor);
      const b = order.indexOf(colId);
      const lo = a <= b ? a : b;
      const hi = a <= b ? b : a;
      anchorRef.current = anchor;
      setSelected(new Set(order.slice(lo, hi + 1)));
    } else {
      anchorRef.current = colId;
      setSelected(prev => {
        const next = new Set(prev);
        if (next.has(colId)) next.delete(colId); else next.add(colId);
        return next;
      });
    }
    return true;
  }, [enabled]);

  const has = useCallback((colId) => enabled && selected.has(colId), [enabled, selected]);

  return { ids, count: ids.length, has, select, clear };
}
