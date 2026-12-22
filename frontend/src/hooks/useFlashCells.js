// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useFlashCells.js
// Tracks cells/fields that just changed from an EXTERNAL update (another user,
// automation) so the UI can briefly flash them. Keys are caller-defined strings,
// e.g. `${rowId}:${fieldId}` for the table grid or `${fieldId}` for record detail.
// Shared by the table grid (useTableData) and the record-detail surface.
import { useState, useRef, useCallback, useEffect } from 'react';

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
    const tid = setTimeout(() => {
      setFlashed((prev) => {
        const next = { ...prev };
        let changed = false;
        keys.forEach((k) => { if (next[k] === ts) { delete next[k]; changed = true; } });
        return changed ? next : prev;
      });
    }, ms);
    timers.current.push(tid);
  }, [ms]);
  return { flashed, flash };
}
