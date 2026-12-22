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
//     onPersist({ widthPx }). A live user's drag is SESSION-only, snapped back
//     with restoreDefault().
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

export default function useOverlayWidth({
  savedPx = null,                 // designer default (number) or null (auto)
  savedResizable = true,          // may non-designers drag?
  editMode = false,               // designer (can always resize + persist)
  min = 420,                      // clamp floor (px)
  maxFn = () => Math.round(window.innerWidth * 0.95), // clamp ceiling (px)
  onPersist = null,               // (patch:{widthPx?|resizable?}) => void, designer only
  resetKey = null,                // change => re-seed from saved (surface identity)
} = {}) {
  const seedPx = typeof savedPx === 'number' ? savedPx : null;
  const [widthPx, setWidthPx] = useState(seedPx);
  const [usersCanResize, setUsersCanResize] = useState(savedResizable !== false);

  useEffect(() => {
    setWidthPx(typeof savedPx === 'number' ? savedPx : null);
    setUsersCanResize(savedResizable !== false);
  }, [resetKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const canResize = editMode || usersCanResize;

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
      onEnd: () => { if (editMode && last != null) onPersist?.({ widthPx: last }); },
    });
  };

  // Live user: snap back to the designer's saved default (or auto). Session-only.
  const restoreDefault = () => setWidthPx(seedPx);

  // Designer: back to auto (host default) AND clear the saved default for all.
  const resetToAuto = () => {
    setWidthPx(null);
    if (editMode) onPersist?.({ widthPx: null });
  };

  // Designer: allow / forbid non-designers from resizing (persists the flag).
  const toggleUsersResize = () => {
    const next = !usersCanResize;
    setUsersCanResize(next);
    if (editMode) onPersist?.({ resizable: next });
  };

  // --- Global Topbar reset (open-counter + broadcast listener) --------------
  // Stable listener via refs so it always sees the LATEST widthPx/seedPx/
  // editMode/onPersist without re-subscribing on every render (mount-once).
  const liveRef = useRef();
  liveRef.current = { widthPx, seedPx, editMode, onPersist };
  useEffect(() => {
    window.dispatchEvent(new CustomEvent('edablo:resizable-modal-open'));
    const onReset = () => {
      const { widthPx: w, seedPx: s, editMode: em, onPersist: op } = liveRef.current;
      if (w !== s) {
        setWidthPx(s); // step 1: restore the saved default (or auto if none saved)
      } else if (em && s != null) {
        setWidthPx(null); // step 2 (designer only, only once already at a saved default): clear it
        op?.({ widthPx: null });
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
