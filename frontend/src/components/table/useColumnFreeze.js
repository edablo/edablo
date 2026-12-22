// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useColumnFreeze.js — frozen-column state (Raw Data + widgets) (T216,
// S7 finish — extracted verbatim from TableGrid). Owns the localStorage-backed
// frozenColsCount, the frozenColsMap ({colId:leftPx}) memo and the two header-
// menu handlers ("Freeze up to here" / reset-to-primary). hasLeadCol replaces
// the five constituent props in the memo deps -- it derives from exactly them,
// so memoization behaviour is unchanged.
import { useState, useMemo, useEffect } from 'react';
import useNarrowViewport from '../../hooks/useNarrowViewport';   // T711

// T109: never auto-freeze more than this many left columns. Guards tables whose primary
// field is ordered far to the right (freezing up to it would pin the whole table).
const MAX_AUTO_FROZEN = 6;

// T1941: the designer's per-widget choice shares that cap (the maintainer asked for 5;
// frozen columns are left out of column virtualization, so the cap is what
// keeps a 200-column BOM scrolling).
export const MAX_DESIGN_FROZEN = MAX_AUTO_FROZEN;
export function normFrozenCols(v) {
  const n = parseInt(v, 10);
  return Number.isFinite(n) ? Math.min(MAX_DESIGN_FROZEN, Math.max(0, n)) : 0;
}

export function useColumnFreeze({
  tableId, isRaw = false, stickyFirstCol = false, frozenCols = 0, onFrozenColsChange = null, colsReady,
  effectiveCols, colHidden, schemaMapRef,
  hasLeadCol, columnSizing, leadW = null,   // T1945: the lead column's real width
  colSize = null,   // T1941: (colId) => the width the column is DRAWN at (TanStack getSize)
}) {
  // T711: TableGrid's `freezePrimaryCol` prop had FOUR meanings (Raw Data labels,
  // the field-description badge, the raw-browse filter gate, the frozen columns),
  // so the pin could never be switched on for a widget without dragging Raw Data
  // semantics along. Here `isRaw` = Raw Data (always pinned, localStorage-backed
  // count, primary must exist) and `stickyFirstCol` = a widget that pins its
  // first VISIBLE column below md (render logic -> the hook, not a class):
  // session count only, no edablo_freeze_* writes, pinned even when the widget's
  // column config hides the primary field.
  // T1941 (the maintainer 2026-10-20): `frozenCols` = the designer's "freeze the first N
  // columns" (0..MAX_DESIGN_FROZEN) from the view's typeConfig -- the same for
  // every reader, on desktop AND phone. 0 = today's behaviour (the narrow pin
  // only). It is a widget value, so like the narrow pin it never touches the
  // per-browser edablo_freeze_* keys that Raw Data persists.
  const designFrozen = normFrozenCols(frozenCols);
  const narrow = useNarrowViewport();
  const freezeOn = isRaw || designFrozen > 0 || (stickyFirstCol && narrow);
  const freezePrimaryCol = freezeOn, persist = isRaw;
  // ── Frozen column count (raw data) ─────────────────────────────────────
  // How many columns from the left to freeze. Defaults to primaryIdx+1 when
  // schema loads. User can extend via right-click → "Freeze up to here"
  // (stored in localStorage per tableId so it persists across sessions).
  const _LS_FREEZE_KEY = tableId && freezePrimaryCol && persist ? `edablo_freeze_${tableId}` : null;
  const [frozenColsCount, setFrozenColsCount] = useState(() => Math.max(1, designFrozen));
  // T1941: a widget's count follows its config (the designer moving the setting
  // re-pins live); Raw Data keeps its own localStorage-driven count below.
  useEffect(() => { if (!isRaw) setFrozenColsCount(Math.max(1, designFrozen)); }, [isRaw, designFrozen]);
  useEffect(() => {
    if (!_LS_FREEZE_KEY || !colsReady || !effectiveCols.length) return;
    const stored = localStorage.getItem(_LS_FREEZE_KEY);
    if (stored) { setFrozenColsCount(parseInt(stored) || 1); return; }
    // No saved value → freeze ONLY the first (leftmost) column. (Old behaviour froze every
    // column up to the primary field, which for tables whose primary is ordered far right —
    // e.g. BOM, primary at idx ~229 — pinned 230 columns: render freeze + column virtualization
    // disabled. User can still extend via the "Freeze up to here" header menu.)
    setFrozenColsCount(1);
  }, [_LS_FREEZE_KEY, colsReady]); // eslint-disable-line

  // frozenColsMap = { colId: leftPx } for columns 0..frozenColsCount-1.
  // Primary is always included (stopIdx = max(primaryIdx, frozenColsCount-1)).
  const frozenColsMap = useMemo(() => {
    if (!freezePrimaryCol || !colsReady || !effectiveCols.length) return null;
    const visCols = effectiveCols.filter(c => !colHidden[c.id]);
    const primaryIdx = visCols.findIndex(c => schemaMapRef.current[c.id]?.primary === true);
    if (primaryIdx < 0 && persist) return null;
    // Freeze the first N columns (N = frozenColsCount, default 1). Never force-include the
    // primary — that pinned the whole left block when the primary was ordered far right (the
    // BOM 230-frozen bug: render freeze + column virtualization off). Hard-cap at
    // MAX_AUTO_FROZEN so an accidental large freeze can't disable column virtualization.
    const stopIdx = Math.min(Math.max(frozenColsCount, 1) - 1, visCols.length - 1, MAX_AUTO_FROZEN - 1);
    const checkboxW = leadW ?? (hasLeadCol ? 36 : 0);
    const result = {};
    let cumLeft = checkboxW;
    for (let i = 0; i <= stopIdx; i++) {
      const colId = visCols[i].id;
      result[colId] = cumLeft;
      // T1941 (the maintainer's ID + Faktura overlapping): the offset must be the DRAWN
      // width. A saved width below T1913's 64px minimum renders at 64, so
      // columnSizing alone pinned the next column inside this one.
      cumLeft += (colSize?.(colId) ?? columnSizing[colId] ?? 150);
    }
    return result;
  }, [freezePrimaryCol, colsReady, effectiveCols, colHidden, hasLeadCol, columnSizing, frozenColsCount, leadW]); // eslint-disable-line

  // Header-menu handlers (moved out of the ColumnSettingsPopover JSX verbatim).
  // T1941: in a widget they write the VIEW's frozenCols (the designer's
  // setting, for every reader) through onFrozenColsChange; Raw Data keeps its
  // per-browser count. `canEditFreeze` tells the header menu to offer them.
  const canEditFreeze = isRaw || !!onFrozenColsChange;
  const setFreezeUpToHere = (fid2) => {
    const _vis = effectiveCols.filter(c => !colHidden[c.id]);
    const idx = _vis.findIndex(c => c.id === fid2);
    if (idx < 0) return;
    const newCount = idx + 1;
    if (!isRaw && onFrozenColsChange) { onFrozenColsChange(normFrozenCols(newCount)); return; }
    setFrozenColsCount(newCount);
    if (_LS_FREEZE_KEY) try { localStorage.setItem(_LS_FREEZE_KEY, String(newCount)); } catch {}
  };
  const resetFreeze = () => {
    if (!isRaw && onFrozenColsChange) { onFrozenColsChange(0); return; }
    const _vis = effectiveCols.filter(c => !colHidden[c.id]);
    const _pi = _vis.findIndex(c => schemaMapRef.current[c.id]?.primary === true);
    const newCount = _pi >= 0 ? _pi + 1 : 1;
    setFrozenColsCount(newCount);
    if (_LS_FREEZE_KEY) try { localStorage.removeItem(_LS_FREEZE_KEY); } catch {}
  };

  return { frozenColsMap, setFreezeUpToHere, resetFreeze, freezeOn, canEditFreeze };
}
