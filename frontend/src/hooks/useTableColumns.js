// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState, useRef, useEffect, useMemo } from 'react';
import { fieldLabel } from '../utils/fieldMeta';   // T1347
import { readJSON, writeJSON, removeKey, tableStateKey } from '../utils/storage';
import { groupableCols } from '../utils/groupableFields';
import { EMPTY_OBJECT } from '../utils/stableEmpty';   // T1557 / KL-698: a literal default mints a new value per render

/**
 * useTableColumns - column UI-state management extracted from TableGrid (S8 slice 3).
 *
 * Owns: visibility (colHidden — derived from view config, developer-set only,
 * E18-S5: user-level hiding removed), lock (colLocked), labels (colLabels),
 * sizing (columnSizing), transient drag-reorder state, derived visibleCols /
 * groupableVis / columnVisibility, and the lock / link-text / resize handlers
 * (incl. per-tableId localStorage persistence).
 *
 * E18-S5: colHidden is now a pure read-only useMemo derived from widgetColConfig
 * (developer WCP config only). setColHidden / handleHideColumn / handleShowColumn
 * are removed. LS_VIS_KEY localStorage for user-hiding is gone. Visibility is set
 * exclusively by the developer via WCP and published — users cannot hide columns.
 *
 * E18-S7: Column width dev-default mechanism.
 * - Developer resizes in editMode → saved to LS AND view typeConfig.colWidths
 * - User resizes → saved to LS only
 * - resetColumnWidths() → clears LS → reverts to dev default (typeConfig.colWidths)
 * - hasCustomWidths → true when LS widths differ from config default
 *
 * Does NOT own column DEFINITIONS - those come from useTableData (brColDefs).
 * The setters (setColLocked / setColLabels) are returned so TableGrid can feed
 * them into useTableData, which populates them from the fetched schema.
 * fieldTypes (state) and fieldTitlesRef / schemaMapRef (refs) live in TableGrid
 * (useTableData I/O + render-pervasive) and are passed in.
 */
export function useTableColumns({
  tableId,
  widthScopeId = null,   // T257: unique per-representation id (widget instance / raw host) namespacing LS width keys
  widgetColConfig,
  onColVisibilityChange,
  fieldTypes,
  fieldTitlesRef,
  schemaMapRef,
  // E18-S7: dev-default widths + save-to-config callback + editMode flag
  colWidthsFromConfig = EMPTY_OBJECT,
  onColWidthsChange = null,
  editMode = false,
}) {
  const [columnSizing,  setColumnSizing]  = useState({});
  const [colLabels,     setColLabels]     = useState({});
  const [colLocked,     setColLocked]     = useState({});
  const dragColRef = useRef(null);
  const [dragOverColId, setDragOverColId] = useState(null);

  // E18-S7: keep refs for stable closure access (avoid stale values in handlers)
  const colWidthsFromConfigRef = useRef(colWidthsFromConfig);
  const onColWidthsChangeRef   = useRef(onColWidthsChange);
  const editModeRef            = useRef(editMode);
  useEffect(() => { colWidthsFromConfigRef.current = colWidthsFromConfig; }, [colWidthsFromConfig]);
  useEffect(() => { onColWidthsChangeRef.current   = onColWidthsChange;   }, [onColWidthsChange]);
  useEffect(() => { editModeRef.current            = editMode;             }, [editMode]);

  // E18-S5: colHidden is now config-only (developer-set via WCP), not user-editable.
  // Derived purely from widgetColConfig so it stays reactive to config changes.
  // Shape: { field_XXXX: true } for columns where visible === false in the view config.
  const colHidden = useMemo(() => {
    if (!widgetColConfig?.columns) return {};
    return Object.fromEntries(
      Object.entries(widgetColConfig.columns)
        .filter(([, v]) => v?.visible === false)
        .map(([k]) => [k, true])
    );
  }, [widgetColConfig]);

  const colVisChangeRef = useRef(null);
  useEffect(() => { colVisChangeRef.current = onColVisibilityChange ?? null; }, [onColVisibilityChange]);

  // Visible columns list (for user filter / group pickers)
  const visibleCols = useMemo(() => {
    if (!widgetColConfig?.columns) return [];
    const order = (widgetColConfig.colOrder?.length > 0) ? widgetColConfig.colOrder : Object.keys(widgetColConfig.columns);
    return order
      .filter(fid => widgetColConfig.columns[fid]?.visible !== false)
      .map(fid => ({
        id:    fid,
        label: fieldLabel(schemaMapRef.current[fid], widgetColConfig.columns[fid]) || fieldTitlesRef.current[fid] || fid,   // T1347: global displayLabel too
        type:  fieldTypes[fid] ?? 'text',
        uidt:  schemaMapRef.current[fid]?.uidt ?? '',
      }));
  }, [widgetColConfig, fieldTypes]); // eslint-disable-line
  // T876: every visible column MINUS the ones with nothing to group by (Password).
  // Same rule as the designer picker -- before T876 this side had no filter and the
  // designer had a 19-type blacklist, so the two offered different field sets.
  const groupableVis = useMemo(() => groupableCols(visibleCols), [visibleCols]);

  // Persist column state per tableId in localStorage
  const LS_KEY       = tableId ? 'edablo_locks_'    + tableId : null;
  // T257: user width overrides are scoped per REPRESENTATION, not per table.
  // The same table shown in Raw Data and in N widgets used to share one
  // 'edablo_colwidth_<tableId>' key, so a resize in one place bled into every
  // other representation on its next mount. widthScopeId (TableGrid's
  // actionWidgetId: canvas widget.id / raw_<tableId> / record-layout element id)
  // namespaces the override layer; dev defaults (typeConfig.colWidths) were
  // already per view/widget. Callers without a scope id (ListPanel) keep the
  // legacy per-table key. Old shared keys are NOT migrated -- their values are
  // cross-representation-polluted, so scoped hosts simply start from the dev
  // default until resized again.
  const LS_WIDTH_KEY = tableStateKey('edablo_colwidth_', tableId, widthScopeId);

  useEffect(() => {
    if (!LS_KEY) return;
    try {
      const saved = readJSON(LS_KEY, {});
      if (Object.keys(saved).length) setColLocked(saved);
    } catch {}
  }, [LS_KEY]);

  // E18-S7: init column widths = config default (dev-set) merged under LS user override.
  // Re-runs when tableId changes (LS_WIDTH_KEY changes). colWidthsFromConfig is read
  // via ref so this effect stays stable and avoids loops when dev saves widths back to config.
  useEffect(() => {
    const base = colWidthsFromConfigRef.current ?? {};
    if (!LS_WIDTH_KEY) { setColumnSizing(base); return; }
    try {
      const saved = readJSON(LS_WIDTH_KEY, {});
      // config widths = base, LS user-overrides on top
      setColumnSizing(Object.keys(saved).length ? { ...base, ...saved } : base);
    } catch { setColumnSizing(base); }
  }, [LS_WIDTH_KEY]);

  // E18-S7: hasCustomWidths — true if LS contains any width different from config default.
  // Derived from columnSizing vs colWidthsFromConfig (no extra LS read needed).
  const hasCustomWidths = useMemo(() => {
    const base = colWidthsFromConfigRef.current ?? {};
    return Object.keys(columnSizing).some(k => columnSizing[k] !== base[k]);
  }, [columnSizing]);

  // T1607: `handleToggleLock` is GONE with the header menu that was its only
  // caller. Column LOCKING is not gone: it is written from the config
  // (useTableData sets colLocked from cfgLocked) and read through isLocked, so
  // the feature keeps the route a designer actually uses. What died is the
  // per-column toggle that lived in a menu nothing has opened since efbd071b.

  // T115: onColumnSizingChange fires on EVERY resize tick (columnResizeMode:
  // 'onChange' in TableGrid -> one call per mousemove pixel, not once at
  // mouseup). Persisting to the page config on every tick (below) re-renders
  // the WHOLE page's widget tree per tick; on a heavy full-bleed table
  // (thousands of rows) that cascade can outpace the mousemove stream and
  // never drain mid-drag -> permanent tab freeze (not a single long task, so
  // GlitchTip's ui-longtask instrumentation never gets a chance to report it).
  // Local width (setColumnSizing/LS write, cheap) stays live every tick for
  // immediate visual feedback; only the page-config WRITE is debounced to
  // fire once, shortly after the user stops dragging.
  const colWidthsSaveTimerRef = useRef(null);
  useEffect(() => () => {
    if (colWidthsSaveTimerRef.current) clearTimeout(colWidthsSaveTimerRef.current);
  }, []);

  const handleColumnSizingChange = updater => {
    setColumnSizing(prev => {
      const next = typeof updater === 'function' ? updater(prev) : updater;
      if (LS_WIDTH_KEY) { writeJSON(LS_WIDTH_KEY, next); }
      // E18-S7: in dev edit mode, also persist as view-default (typeConfig.colWidths)
      // T115: debounced (see comment above) instead of firing per-tick.
      if (editModeRef.current && onColWidthsChangeRef.current) {
        if (colWidthsSaveTimerRef.current) clearTimeout(colWidthsSaveTimerRef.current);
        colWidthsSaveTimerRef.current = setTimeout(() => {
          onColWidthsChangeRef.current?.(next);
        }, 350);
      }
      return next;
    });
  };

  // E18-S7: reset user overrides — clears LS, reverts columnSizing to dev default.
  const resetColumnWidths = () => {
    if (LS_WIDTH_KEY) { removeKey(LS_WIDTH_KEY); }
    setColumnSizing(colWidthsFromConfigRef.current ?? {});
  };

  // columnVisibility mirrors colHidden so TanStack globalFilter auto-skips hidden cols.
  // After E18-S5 colHidden comes from config, so this is also config-driven.
  const columnVisibility = useMemo(
    () => Object.fromEntries(Object.entries(colHidden).map(([k]) => [k, false])),
    [colHidden]
  );

  return {
    colHidden,
    colLocked, setColLocked,
    colLabels, setColLabels,
    columnSizing, setColumnSizing,
    dragOverColId, setDragOverColId, dragColRef,
    columnVisibility,
    visibleCols, groupableVis,
    handleColumnSizingChange,
    // E18-S7: width reset
    resetColumnWidths,
    hasCustomWidths,
  };
}
