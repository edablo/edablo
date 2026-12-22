// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useCardSectionJump.js -- T2196 #3 + #5, the two things a record card does for the
// designer's buttons, kept out of RecordDetailBody (function size cap).
import { useEffect, useRef } from 'react';
import { CARD_SECTION_JUMP } from '../context/CardSectionsContext';
import { beginLayoutDesignSession, endLayoutDesignSession } from '../api/builder';

/** A button on this card that points at one of ITS sections: only the card that contains the
 *  clicked element answers (two cards can be open at once). `go(id)` expands, then scrolls. */
export function useCardSectionJump(contentRef, go) {
  const goRef = useRef(go);
  goRef.current = go;
  useEffect(() => {
    const h = (e) => {
      const { sectionId, from } = e.detail || {};
      if (sectionId && from && contentRef.current?.contains(from)) goRef.current(sectionId);
    };
    window.addEventListener(CARD_SECTION_JUMP, h);
    return () => window.removeEventListener(CARD_SECTION_JUMP, h);
  }, [contentRef]);
}

/** #5: an open embedded designer pins the layout revision it opened on (see api/builder). */
export function useLayoutDesignSession(designing, tableId) {
  useEffect(() => {
    if (!designing || tableId == null) return undefined;
    beginLayoutDesignSession(tableId);
    return () => endLayoutDesignSession(tableId);
  }, [designing, tableId]);
}

/** The toast for a failed designer autosave: a stale copy gets its own sentence (#5). */
export function layoutSaveMessage(e) {
  if (e?.isStaleCollection) return 'This layout was saved elsewhere since you opened it. Your last change was not saved; reload the page to continue.';
  return e?.message || 'Failed to save layout';
}
