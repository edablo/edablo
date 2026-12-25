// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFlashCells.js
// Tracks cells/fields that just changed from an EXTERNAL update (another user,
// automation) so the UI can briefly flash them. Keys are caller-defined strings,
// e.g. `${rowId}:${fieldId}` for the table grid or `${fieldId}` for record detail.
// Shared by the table grid (useTableData) and the record-detail surface.
import { useState, useRef, useCallback, useEffect } from 'react';

// T2596: the place that lights up carries its key and the hint, so the end of the light can see the pointer on it.
export const flashHost = (lit, key, lmb) => (lit ? { 'data-flash-key': key, ...(lmb?.name ? { title: 'Changed by ' + lmb.name } : {}) } : null);
const HOVER_CHECK_MS = 200;
// A finger leaves :hover behind on what it tapped last, so only a real pointer keeps the light; an open editor ends it.
const underPointer = (key) => document.documentElement.dataset.pointer !== 'touch' && !!window.matchMedia?.('(hover: hover)').matches
  && !!document.querySelector(`[data-flash-key="${CSS.escape(key)}"]:hover:not(:focus-within)`);

export const FLASH_MS = 1450;   // keep in sync with @keyframes edabloFlash in index.css

// T1959: `ms` lets a caller keep its own cue length (newly uploaded attachments
// stay lit ~2 s, matching @keyframes edabloFresh) without a second copy of this hook.
export function useFlashCells(ms = FLASH_MS) {
  const [flashed, setFlashed] = useState({});   // key -> timestamp
  const timers = useRef([]);
  useEffect(() => () => { timers.current.forEach(clearTimeout); timers.current = []; }, []);
  const flash = useCallback((keys) => {
    if (!keys || !keys.length) return;
    const ts = Date.now();
    setFlashed((prev) => {
      const next = { ...prev };
      keys.forEach((k) => { next[k] = ts; });
      return next;
    });
    const after = (left, wait) => {
      const tid = setTimeout(() => {
        timers.current = timers.current.filter((x) => x !== tid);
        const stay = left.filter((k) => underPointer(String(k)));   // T2596: somebody is reading it
        const go = left.filter((k) => !stay.includes(k));
        if (go.length) setFlashed((prev) => {
          const next = { ...prev };
          let changed = false;
          go.forEach((k) => { if (next[k] === ts) { delete next[k]; changed = true; } });
          return changed ? next : prev;
        });
        if (stay.length) after(stay, HOVER_CHECK_MS);
      }, wait);
      timers.current.push(tid);
    };
    after(keys, ms);
  }, [ms]);
  return { flashed, flash };
}
