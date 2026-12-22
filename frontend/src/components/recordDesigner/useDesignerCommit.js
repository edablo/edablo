// SPDX-License-Identifier: AGPL-3.0-or-later
// recordDesigner/useDesignerCommit.js — T1479 seam 4, the machinery half.
//
// Everything that decides WHEN a design reaches onApply: the autosave debounce,
// the unmount flush, and the explicit close. It never looks at what a design
// CONTAINS -- utils/designPayload.js owns that, and arrives here as one
// `buildDesign` callback.
//
// THE SPLIT IS WHY THIS IS A SEAM. Together, serialising and committing read 18
// names from the designer's scope (measured with lib/freeVars.cjs, not
// estimated); lifting the pair as one hook would have been the move-with-debt
// this ticket keeps naming. Apart, the payload half is a pure function of the
// design and this half takes SEVEN inputs and returns ONE name. Nothing here
// knows about sections, widgets, grids, headers or the form's submit label.
//
// `touched` comes in as a value and the REF is made here, because the unmount
// flush is the only reader in the tree -- keeping it at the call site meant a
// ref and its sync effect sitting two hundred lines away from the single line
// that uses them.
import { useCallback, useEffect, useRef } from 'react';
import useEscapeKey from '../../hooks/useEscapeKey';
import { useLayoutDesignSession } from '../../hooks/useCardSectionJump';

export default function useDesignerCommit({
  buildDesign, onApply, onClose, layout, autoSave, embedded, touched, tableId = null,
}) {
  useLayoutDesignSession(autoSave && embedded, tableId);   // T2196 #5: pin the revision this designer opened on
  const touchedRef = useRef(false);
  useEffect(() => { touchedRef.current = touched; }, [touched]);

  // onApply/layout via refs so the autosave effect re-runs ONLY when the design
  // actually changes (buildDesign), not when the parent re-renders and hands us a
  // fresh onApply/layout identity after each save — otherwise autosave would loop
  // (save -> parent re-render -> new props -> effect re-run -> save ...).
  const onApplyRef = useRef(onApply); onApplyRef.current = onApply;
  const layoutRef = useRef(layout); layoutRef.current = layout;
  // Embedded mode uses a shorter debounce (300 ms vs 700 ms for the standalone
  // designer) to narrow the "edits lost on fast F5/nav" window.
  useEffect(() => {
    if (!autoSave || !touched || !layoutRef.current?.layoutId) return;
    const delay = embedded ? 300 : 700;
    const t = setTimeout(() => { onApplyRef.current?.(layoutRef.current.layoutId, buildDesign()); }, delay);
    return () => clearTimeout(t);
  }, [autoSave, touched, buildDesign, embedded]);

  // Unmount flush: when the record modal closes while there are unsaved changes
  // (inside the debounce window), fire one final save so edits are not lost.
  // Runs in embedded+autoSave mode only; fires async — the request completes even
  // after the component tree is gone (fetch lifetime is independent of React).
  const buildDesignRef = useRef(buildDesign); buildDesignRef.current = buildDesign;
  useEffect(() => {
    if (!embedded || !autoSave) return;
    return () => {
      if (!touchedRef.current || !layoutRef.current?.layoutId) return;
      onApplyRef.current?.(layoutRef.current.layoutId, buildDesignRef.current?.());
    };
  }, [embedded, autoSave]);

  const tryClose = useCallback(() => {
    // Non-embedded (standalone forms/layouts manager): flush latest design and exit.
    if (!embedded) { onApply?.(layout.layoutId, buildDesign()); onClose(); return; }
    // Embedded (in record-detail modal): Escape is disabled via useEscapeKey below
    // so tryClose is only called from explicit close buttons (none when hideClose).
    // Flush silently; the host (RecordLayoutModal) closes the modal itself.
    if (touched) onApply?.(layout.layoutId, buildDesign());
  }, [embedded, touched, onApply, layout, buildDesign]);
  // Disable Escape in embedded mode — the modal host handles that.
  // In non-embedded mode (standalone designer), Escape flushes & closes.
  useEscapeKey(tryClose, !embedded);

  return { tryClose };
}
