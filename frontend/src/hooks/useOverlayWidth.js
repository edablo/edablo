// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useOverlayWidth.js
// Shared width behaviour for right-docked overlay surfaces — the record-detail
// modal (RecordLayoutModal) and the StatTile / chart drill panel (ListPanel).
// ONE source of truth instead of a hand-rolled copy per surface (T113 S0).
//
// The hook owns the state machine; the HOST owns rendering, its own auto-width
// fallback (when widthPx === null), and WHERE the default persists (onPersist):
//   - record-detail -> record layout   (detailWidthPx / detailWidthResizable)
//   - stat drill     -> StatTile widget config
//   - chart drill    -> chart view typeConfig
//
// Model:
//   - widthPx === null -> host renders its auto default; a number is explicit px.
//   - Seeded from the designer's saved default (savedPx); re-seeded when the host
//     swaps surface identity (resetKey, e.g. layoutId / widgetId).
//   - editMode (designer): drag-end PERSISTS the shared default via
//     onPersist({ widthPx }). A live user's drag is their own: with a userKey it
//     is kept in localStorage, like column widths (useTableColumns), until
//     restoreDefault() (T2588); without one it lasts while the surface is mounted.
//   - usersCanResize (default true) gates whether NON-designers may drag the
//     edge; the designer can always resize. toggleUsersResize persists the flag.
//
// Global Topbar reset button (T113 S0 follow-up — the original per-modal reset
// icon was too easy to miss buried in each overlay's own header, and always
// wiped straight to auto/75%, ignoring a designer's already-saved default).
// Every mounted overlay using this hook joins a shared open-counter
// (edablo:resizable-modal-open/close) so the Topbar can show ONE button whenever
// at least one resizable overlay is open; clicking it broadcasts
// edablo:reset-modal-width, which every open overlay answers with a SMART reset —
// mirroring the column-width reset (useTableColumns.resetColumnWidths): restore
// the saved default first, and only clear it to auto once you're already there
// (that clearing step only ever fires for the designer, who is the only one who
// can have a saved default to clear).
import { useState, useEffect, useRef } from 'react';
import startPointerDrag from '../utils/pointerDrag';
import { readJSON, writeJSON, removeKey, tableStateKey } from '../utils/storage';

/** T2588: key of one person's own card width; null (= not kept) when a part is unknown.
 *  The list from a stat tile / chart passes 'list' and the id of that widget (T2590).
 *  The table is part of it: the first layout of EVERY table is called 'rl_default'. */
export const cardWidthKey = (person, tableId, layoutId) =>
  (person && layoutId ? tableStateKey('edablo_cardwidth_', tableId, layoutId + '__' + person) : null);

/** Width a surface opens at: the person's own while they may resize, else the designer's (null = auto).
 *  A width kept on a wider screen is clamped to this one. */
export function initialOverlayWidth({ savedPx, savedResizable, editMode, userKey, min, max }) {
  const own = !editMode && savedResizable !== false && userKey ? readJSON(userKey, null) : null;
  if (Number.isFinite(own)) return Math.max(min, Math.min(own, max));
  return typeof savedPx === 'number' ? savedPx : null;
}

export default function useOverlayWidth({
  savedPx = null,                 // designer default (number) or null (auto)
  savedResizable = true,          // may non-designers drag?
  editMode = false,               // designer (can always resize + persist)
  min = 420,                      // clamp floor (px)
  maxFn = () => Math.round(window.innerWidth * 0.95), // clamp ceiling (px)
  onPersist = null,               // (patch:{widthPx?|resizable?}) => void, designer only
  resetKey = null,                // change => re-seed from saved (surface identity)
  userKey = null,                 // cardWidthKey(...) => a user's own width is kept there
} = {}) {
  // What the designer saved since this surface opened; the host's savedPx can lag behind it
  // (an open record card keeps the layout it was opened with). undefined = nothing saved.
  const [persistedPx, setPersistedPx] = useState(undefined);
  const seedPx = persistedPx !== undefined ? persistedPx : (typeof savedPx === 'number' ? savedPx : null);
  const openingPx = (px, resizable) =>
    initialOverlayWidth({ savedPx: px, savedResizable: resizable, editMode, userKey, min, max: maxFn() });
  const [widthPx, setWidthPx] = useState(() => openingPx(savedPx, savedResizable));
  const [usersCanResize, setUsersCanResize] = useState(savedResizable !== false);

  useEffect(() => {
    setPersistedPx(undefined);
    setWidthPx(openingPx(savedPx, savedResizable));
    setUsersCanResize(savedResizable !== false);
  }, [resetKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // Designer <-> Live on an open surface: the shared width in one, the person's own in the other.
  const shownFor = useRef({ editMode, userKey });
  useEffect(() => {
    if (shownFor.current.editMode === editMode && shownFor.current.userKey === userKey) return;
    shownFor.current = { editMode, userKey };
    if (userKey) setWidthPx(openingPx(seedPx, usersCanResize));
  }, [editMode, userKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const canResize = editMode || usersCanResize;

  const persistWidth = (px) => { setPersistedPx(px); onPersist?.({ widthPx: px }); };

  // T857: pointer events, so the edge grip works under a finger too. The grip
  // element carries .edablo-drag-surface for the touch-action half of the fix.
  const startResize = (e) => {
    if (!canResize || (e.button != null && e.button !== 0)) return;
    e.preventDefault();
    let last = null;
    startPointerDrag(e, {
      onMove: (ev) => {
        last = Math.max(min, Math.min(window.innerWidth - ev.clientX, maxFn()));
        setWidthPx(last);
      },
      onEnd: () => {
        if (last == null) return;
        if (editMode) persistWidth(last);
        else if (userKey) writeJSON(userKey, last);
      },
    });
  };

  // Back to the designer's saved default (or auto); forgets the person's own width.
  const restoreDefault = () => {
    if (userKey) removeKey(userKey);
    setWidthPx(seedPx);
  };

  // Designer: back to auto (host default) AND clear the saved default for all.
  const resetToAuto = () => {
    setWidthPx(null);
    if (editMode) persistWidth(null);
  };

  // Designer: allow / forbid non-designers from resizing (persists the flag).
  const toggleUsersResize = () => {
    const next = !usersCanResize;
    setUsersCanResize(next);
    if (editMode) onPersist?.({ resizable: next });
  };

  // --- Global Topbar reset (open-counter + broadcast listener) --------------
  // Stable listener via refs so it always sees the LATEST widthPx/seedPx/
  // editMode/persistWidth without re-subscribing on every render (mount-once).
  const liveRef = useRef();
  liveRef.current = { widthPx, seedPx, editMode, persistWidth };
  useEffect(() => {
    window.dispatchEvent(new CustomEvent('edablo:resizable-modal-open'));
    const onReset = () => {
      const { widthPx: w, seedPx: s, editMode: em, persistWidth: save } = liveRef.current;
      if (w !== s) {
        setWidthPx(s); // step 1: restore the saved default (or auto if none saved)
      } else if (em && s != null) {
        setWidthPx(null); // step 2 (designer only, only once already at a saved default): clear it
        save(null);
      }
    };
    window.addEventListener('edablo:reset-modal-width', onReset);
    return () => {
      window.dispatchEvent(new CustomEvent('edablo:resizable-modal-close'));
      window.removeEventListener('edablo:reset-modal-width', onReset);
    };
  }, []);

  return {
    widthPx,                       // null => host auto default; number => px
    canResize,                     // show the drag handle?
    usersCanResize,                // current permission (mirror of the flag)
    isDefault: widthPx === seedPx, // user is at the designer default?
    startResize,
    restoreDefault,
    resetToAuto,
    toggleUsersResize,
  };
}
