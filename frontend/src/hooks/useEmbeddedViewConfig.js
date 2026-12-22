// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useEmbeddedViewConfig.js -- T1272 (lifted out of LinkedViewWidget, whose
// writers accumulated one at a time between T1015 and T1241).
//
// Designer-mode persistence for a widget that HOSTS a v2 envelope instead of being
// one: the embedded view's own chrome (ColumnSettingsPopover, a column drag, a
// filter-strip reorder) reports a change, and it has to land in the host's stored
// envelope through onPatch -> patchConfig(widgetId).
//
// Six writers grew here separately and every one of them re-derived the same three
// steps: find the ACTIVE view (viewAccess.defaultViewId, falling back to the first
// view -- the designer's write target), rebuild its typeConfig, hand the whole
// envelope back. Five of the six were that skeleton plus a single line of their
// own. This file keeps the skeleton once, as patchActiveTypeConfig, and leaves each
// writer as the line that is actually about it.
//
// The write base is the CALLER'S COMPUTED envelope, never config.envelope: a widget
// whose envelope was auto-seeded (no stored one) must still persist edits without
// losing the locked tableId the seed put there.
import { useCallback, useMemo } from 'react';

export default function useEmbeddedViewConfig(envelope, onPatch) {
  // `make(prevTypeConfig)` returns the keys to merge into the active view's
  // typeConfig. One call = one onPatch: two writes in the same tick would both
  // merge onto this same `envelope` snapshot and the second would drop the first.
  const patchActiveTypeConfig = useCallback((make) => {
    if (!onPatch || !envelope) return;
    const activeViewId = envelope.viewAccess?.defaultViewId;
    const views = (envelope.views || []).map((v, idx) => {
      const isActive = activeViewId ? v.viewId === activeViewId : idx === 0;
      if (!isActive) return v;
      const tc = v.typeConfig || {};
      return { ...v, typeConfig: { ...tc, ...make(tc) } };
    });
    onPatch({ envelope: { ...envelope, views } });
  }, [onPatch, envelope]);

  // "Show in this view" / "Allow editing" / any other per-column flag.
  // `extraTc`: further typeConfig keys written in the SAME patch -- the header "+"
  // needs columns and colOrder together (see the one-call-one-patch note above).
  const onColumnPropChange = useCallback((fieldId, prop, value, extraTc = null) => {
    patchActiveTypeConfig((tc) => {
      const prevCols = tc.columns || {};
      const updatedCol = { ...(prevCols[fieldId] || {}), [prop]: value };
      if (value === undefined) delete updatedCol[prop];
      const columns = { ...prevCols, [fieldId]: updatedCol };
      if (!Object.keys(updatedCol).length) delete columns[fieldId];
      return { columns, ...(extraTc || {}) };
    });
  }, [patchActiveTypeConfig]);

  const onColVisibilityChange = useCallback((fieldId, isNowVisible, extra) => {
    onColumnPropChange(fieldId, 'visible', isNowVisible ? undefined : false,
      extra?.colOrder ? { colOrder: extra.colOrder } : null);
  }, [onColumnPropChange]);

  const onFieldFormatChange = useCallback((fieldId, patch) => {
    patchActiveTypeConfig((tc) => {
      const prev = tc.fieldFormats || {};
      return { fieldFormats: patch != null
        ? { ...prev, [fieldId]: { ...(prev[fieldId] || {}), ...patch } }
        : Object.fromEntries(Object.entries(prev).filter(([k]) => k !== fieldId)) };
    });
  }, [patchActiveTypeConfig]);

  // Widths and order (T1004): without these the drag only reached localStorage, so
  // the designer's column never became the user-visible default, was not what "reset
  // to default width" restored, and never marked the layout dirty (Publish unlit).
  // `widths` is the FULL merged columnSizing map ({ field_XXXX: px }).
  const onColWidthsChange = useCallback((widths) => {
    patchActiveTypeConfig(() => ({ colWidths: { ...(widths || {}) } }));
  }, [patchActiveTypeConfig]);

  const onColReorder = useCallback((newOrder) => {
    if (!Array.isArray(newOrder)) return;
    patchActiveTypeConfig(() => ({ colOrder: newOrder }));
  }, [patchActiveTypeConfig]);

  // T1015 S6: the generic typeConfig writer every canvas-hosted data widget already
  // received (T86), built for the one host that had none. This is WHY the filter
  // strips (userTabs / userDropdowns) reordered on pages and were dead in record
  // details: useUserFilterReorder gates on this prop existing, and this host never
  // passed it.
  const onTypeConfigChange = useCallback((patch) => {
    if (!patch) return;
    patchActiveTypeConfig(() => patch);
  }, [patchActiveTypeConfig]);

  return useMemo(() => ({
    onColumnPropChange, onColVisibilityChange, onFieldFormatChange,
    onColWidthsChange, onColReorder, onTypeConfigChange,
  }), [onColumnPropChange, onColVisibilityChange, onFieldFormatChange,
       onColWidthsChange, onColReorder, onTypeConfigChange]);
}
