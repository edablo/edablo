// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/Calendar/useChipMenu.js
// T1479 action (4), fourth and last Calendar seam: the right-click menu on an
// event chip and the delete confirmation it leads to.
//
// Unlike the three seams before it, this one does NOT just move lines. The state
// moves unchanged, but the four click handlers are replaced by one rule, because
// they were four copies of a rule that is easy to get wrong in a way nothing
// would catch:
//
//   TAKE THE ROW FIRST, CLOSE SECOND, ACT THIRD.
//
// Every handler read `ctxMenu.row` into a local, closed the menu, and only then
// called the action. Written in the obvious order instead --
//
//   onClick={() => { setCtxMenu(null); duplicateEvent(ctxMenu.row); }}
//
// -- it still works today, purely because `ctxMenu` is captured in the closure;
// it stops working the moment anyone reads the row from a ref, from state after
// an await, or moves the close into the action. `takeMenuRow()` makes the order
// impossible to write the other way: it returns the row and closes as one step,
// so the row is already in hand before anything else runs.
//
// `allowCopy` / `allowDelete` gate the OPENING, not the items: with neither, the
// menu never appears at all, because Open already lives on a plain click and a
// one-item context menu would be a menu about nothing. The items themselves stay
// gated in the render, where the rest of the permission flags are read.
//
// Destructive ops always confirm first (house rule, T273e), so delete is two
// surfaces and two rows: the menu hands its row to the confirmation, and the
// confirmation hands it to the write. Both close the same way.

import { useState, useCallback } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';

export default function useChipMenu({ allowCopy, allowDelete }) {
  // Right-click menu on an event chip (Duplicate / Delete / Open). Mounted only
  // while open; Escape + backdrop click both close (house picker rule).
  const [ctxMenu, setCtxMenu] = useState(null);   // { x, y, row } | null
  useEscapeKey(() => setCtxMenu(null), !!ctxMenu);
  // T273e: destructive ops always confirm first (house rule) -- same portal
  // modal as the table's confirmDeleteState (title + undo hint + red Delete).
  const [confirmDel, setConfirmDel] = useState(null);   // row | null
  useEscapeKey(() => setConfirmDel(null), !!confirmDel);
  const onChipCtxMenu = useCallback((e, row) => {
    if (!allowCopy && !allowDelete) return;         // menu exists for the write ops; Open already lives on click
    e.preventDefault(); e.stopPropagation();
    setCtxMenu({ x: e.clientX, y: e.clientY, row });
  }, [allowCopy, allowDelete]);

  const closeCtxMenu = useCallback(() => setCtxMenu(null), []);
  const closeConfirm = useCallback(() => setConfirmDel(null), []);

  // The rule, once: hand back the row and close in the same step, so no caller
  // can close first and then reach for a row that is no longer there.
  const takeMenuRow = useCallback(() => {
    const row = ctxMenu?.row ?? null;
    setCtxMenu(null);
    return row;
  }, [ctxMenu]);
  const takeConfirmRow = useCallback(() => {
    const row = confirmDel;
    setConfirmDel(null);
    return row;
  }, [confirmDel]);

  return {
    ctxMenu, onChipCtxMenu, closeCtxMenu, takeMenuRow,
    confirmDel, askDelete: setConfirmDel, closeConfirm, takeConfirmRow,
  };
}
