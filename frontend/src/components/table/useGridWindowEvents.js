// SPDX-License-Identifier: AGPL-3.0-or-later
// components/table/useGridWindowEvents.js — the grid's five window-event
// listeners (T216, S7 finish — extracted verbatim from TableGrid): schema
// refetch, live glyph-style preview (owns the bump state), locate-from-config
// scroll, the sessionStorage pending-col-scroll relay and the Raw Data
// owner-bar search. Pure wiring; each effect keeps its original deps.
import { useState, useEffect } from 'react';

export function useGridWindowEvents({
  brSourceId, tableId, loadBrData,
  widgetColConfigRef, schemaMapRef,
  scrollToCol, setInternalSearch,
}) {
  // E12 S1: a field was created/renamed/retyped/deleted via FieldEditorModal —
  // re-fetch data + schema so titles/types/values refresh without a reload.
  useEffect(() => {
    const fn = (e) => {
      const tid = e?.detail?.tableId;
      if (!tid || !brSourceId) return;
      if (String(tid) !== String(brSourceId)) return;
      loadBrData(brSourceId, widgetColConfigRef.current ?? {});
    };
    window.addEventListener('edablo:schema-changed', fn);
    return () => window.removeEventListener('edablo:schema-changed', fn);
  }, [brSourceId]); // eslint-disable-line

  // E18-S9c: live glyph-style preview from FieldEditorModal. Apply the picked
  // checkbox/rating style to the in-memory schema and re-render the visible rows
  // (TableBody virtualizes, so only on-screen cells repaint) WITHOUT a refetch.
  // Save fires edablo:schema-changed -> permanent; closing the editor unsaved fires
  // schema-changed too -> refetch reverts to server truth.
  const [, bumpStylePreview] = useState(0);
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      if (!brSourceId || String(d.tableId) !== String(brSourceId)) return;
      const cur = schemaMapRef.current[d.colId];
      if (!cur) return;
      const next = { ...cur };
      if (d.kind === 'checkbox')    next.checkboxStyle = d.style || undefined;
      else if (d.kind === 'rating') next.ratingStyle  = d.style || undefined;
      schemaMapRef.current = { ...schemaMapRef.current, [d.colId]: next };
      bumpStylePreview(t => t + 1);
    };
    window.addEventListener('edablo:field-style-preview', fn);
    return () => window.removeEventListener('edablo:field-style-preview', fn);
  }, [brSourceId]); // eslint-disable-line

  // Locate-from-config (E12): RawViewConfig's Columns section dispatches
  // edablo:scroll-to-column so the per-view Columns icon keeps the old toolbar
  // Fields-panel "scroll to column" behaviour without the toolbar Fields panel.
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      const tgt = brSourceId ?? tableId;
      if (d.tableId != null && tgt != null && String(d.tableId) !== String(tgt)) return;
      if (d.fieldId) scrollToCol(d.fieldId);
    };
    window.addEventListener('edablo:scroll-to-column', fn);
    return () => window.removeEventListener('edablo:scroll-to-column', fn);
  }, [brSourceId, tableId, scrollToCol]);

  // SessionStorage relay: FieldDependenciesModal writes 'edablo:pending-col-scroll'
  // before cross-page navigation so the newly-mounted TableGrid can pick it up.
  // Runs whenever brSourceId/tableId settle (mirrors the event handler's deps).
  useEffect(() => {
    const tgt = brSourceId ?? tableId;
    if (!tgt) return;
    let raw;
    try { raw = sessionStorage.getItem('edablo:pending-col-scroll'); } catch { return; }
    if (!raw) return;
    try {
      const { fieldKey, tableId: tid, at } = JSON.parse(raw);
      if (Date.now() - at > 15000) { sessionStorage.removeItem('edablo:pending-col-scroll'); return; }
      if (String(tid) !== String(tgt)) return;  // different table — keep for a matching grid
      sessionStorage.removeItem('edablo:pending-col-scroll');
      requestAnimationFrame(() => requestAnimationFrame(() => scrollToCol(fieldKey)));
    } catch { sessionStorage.removeItem('edablo:pending-col-scroll'); }
  }, [brSourceId, tableId, scrollToCol]);

  // Owner-bar Search (Raw Data): RawDataPage drives the grid's quick filter via
  // this event because the in-grid search toolbar is disabled there.
  useEffect(() => {
    const fn = (e) => {
      const d = e?.detail || {};
      const tgt = brSourceId ?? tableId;
      if (d.tableId != null && tgt != null && String(d.tableId) !== String(tgt)) return;
      setInternalSearch(d.q ?? '');
    };
    window.addEventListener('edablo:grid-search', fn);
    return () => window.removeEventListener('edablo:grid-search', fn);
  }, [brSourceId, tableId, setInternalSearch]);
}
