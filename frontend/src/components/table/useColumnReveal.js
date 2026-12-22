// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useColumnReveal.js — column locate / reveal / flash (T216,
// S7 finish — extracted verbatim from TableGrid). Owns highlightedColId, the
// scrollToCol jump (virtualizer-aware), revealNewColumn (orange-frame flash for
// a freshly created/duplicated field, persisted across remounts via the shared
// _pendingFlash map) and the on-mount re-apply effect. Also owns the three
// always-current refs that useColumnVirtualization fills during render —
// scrollToCol reads them through .current, so declaration order is safe (see
// "useMemo TDZ" in Key learnings).
import { useState, useRef, useEffect, useCallback } from 'react';
import { _pendingFlash } from './tableHelpers';

export function useColumnReveal({ brSourceId, tableId, scrollZoneRef }) {
  const [highlightedColId, setHighlightedColId] = useState(null);

  // D1 column finder: scroll-to + 2s highlight (E18-S5: removed unhide-on-scroll since
  // user-level column hiding is gone; visibility is developer-only via WCP).
  // Two rAF frames ensure the th renders before scrollIntoView.
  // T109-S2 follow-up (2026-07-03): horizontal column virtualization (colVirtualizer,
  // owned by useColumnVirtualization) means a non-frozen column outside the current
  // virtual window has NO <th> in the DOM at all -> the DOM-query retry loop alone
  // can never find it (nothing to scrollIntoView -- this is what broke the
  // Columns-panel "Scroll to column" crosshair button after T109 shipped). Jump the
  // virtualizer to the column's index first so the window recomputes and mounts the
  // target header, THEN the existing retry-poll finds the freshly-mounted <th> and
  // does the precise scrollIntoView. Refs (not the raw variables) because the
  // virtualizer consts are created later, in useColumnVirtualization.
  const colVirtualizerRef = useRef(null);
  const colVirtColsRef = useRef([]);
  const virtualizeColsRef = useRef(false);
  const scrollToCol = useCallback((fid) => {
    setHighlightedColId(fid);
    if (virtualizeColsRef.current) {
      const idx = colVirtColsRef.current.findIndex(c => c.id === fid);
      if (idx >= 0) colVirtualizerRef.current?.scrollToIndex?.(idx, { align: 'center' });
    }
    // Retry locating the <th>: a freshly created field only appears after an
    // async schema refetch + re-render, and a virtualized column only appears
    // once the scrollToIndex above triggers a re-render of the virtual window.
    // Retry briefly until it shows up (no-op once found).
    let tries = 0;
    const tryScroll = () => {
      const th = scrollZoneRef.current?.querySelector(`th[data-colid="${fid}"]`);
      if (th) { th.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' }); return; }
      if (tries++ < 14) setTimeout(tryScroll, 120);
    };
    requestAnimationFrame(() => requestAnimationFrame(tryScroll));
    setTimeout(() => setHighlightedColId(null), 5000);
  }, []); // eslint-disable-line

  // A field freshly created via Insert Left/Right, "+ Add field" or Duplicate:
  // the header just flashes an orange frame. Recorded in _pendingFlash (with an
  // expiry) so it survives the remount(s): the mount effect below re-applies it
  // on every mount until it expires.
  const revealNewColumn = useCallback((newColId) => {
    if (!newColId) return;
    const tk = String(brSourceId ?? tableId ?? '');
    _pendingFlash.set(tk, { key: newColId, until: Date.now() + 2400 });
    setHighlightedColId(newColId);
    setTimeout(() => {
      setHighlightedColId(c => (c === newColId ? null : c));
      const pf = _pendingFlash.get(tk);
      if (pf && pf.key === newColId) _pendingFlash.delete(tk);
    }, 2400);
  }, [brSourceId, tableId]);

  // Re-apply a pending header flash on (re)mount until it expires — so a newly
  // created/duplicated column keeps its orange-frame flash even though the grid
  // remounts (possibly several times) on schema-changed.
  useEffect(() => {
    const tk = String(brSourceId ?? tableId ?? '');
    const pf = _pendingFlash.get(tk);
    if (!pf) return;
    const remaining = pf.until - Date.now();
    if (remaining <= 0) { _pendingFlash.delete(tk); return; }
    setHighlightedColId(pf.key);
    const t = setTimeout(() => {
      setHighlightedColId(c => (c === pf.key ? null : c));
      const cur = _pendingFlash.get(tk);
      if (cur && cur.key === pf.key) _pendingFlash.delete(tk);
    }, remaining);
    return () => clearTimeout(t);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps -- apply once per mount

  return {
    highlightedColId, scrollToCol, revealNewColumn,
    colVirtualizerRef, colVirtColsRef, virtualizeColsRef,
  };
}
