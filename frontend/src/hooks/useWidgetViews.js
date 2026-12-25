// SPDX-License-Identifier: AGPL-3.0-or-later
// hooks/useWidgetViews.js
// Single source of truth for which view of a multi-view ('data') widget is
// currently active. See DESIGN_multi_view.md §2.
//
// Active-view priority:
//   (1) edit mode (isDev) + explicit editViewId -> editViewId (admin sees what
//       they edit; overrides persistence). editViewId is wired by the WCP view
//       picker in slice 3; it is always null in slice 2, so this rung is inert.
//   (2) persisted localStorage edablo_view_{widgetId} -> if it still resolves to
//       a real view (admin removed it -> falls through to default).
//   (3) fallback                                -> defaultViewId.
//
// Returns { currentView, canSwitch, switchView, availableViews }.
//
// T780: that priority list lives in ONE place -- resolveWidgetViews below --
// because writers need the same answer as the renderer. Any code that patches
// the shown view's typeConfig must address it via activeViewIndex(), never by
// re-deriving the index from editViewId.

import { useState, useCallback, useEffect, useMemo } from 'react';
import { readRaw, writeRaw } from '../utils/storage';
import { VIEW_RENDERERS } from '../widgets/viewRenderers';

const storageKey = (widgetId) => 'edablo_view_' + widgetId;

function readPersisted(widgetId) {
  if (!widgetId) return null;
  return readRaw(storageKey(widgetId));
}

// T780: ONE resolver for "which view is active", shared by the renderer and by
// every writer that has to patch the SHOWN view's typeConfig. Before this the
// canvas derived its write target from editViewId alone and fell back to index
// 0 whenever the widget was not selected -- so on a Calendar+Table widget every
// in-grid edit (reveal / hide column, reorder, widths, fieldFormats) landed in
// the CALENDAR's typeConfig while the table rendered unchanged. Never an error,
// always "the click does nothing" (same class as the T755/T763 key learning:
// one entity, two dictionaries).
//
// Pure (no hooks) so non-React callers can use it. `persistedOverride` lets the
// hook feed its own state in, so switchView still drives a re-render instead of
// this re-reading localStorage behind React's back.
export function resolveWidgetViews(widget, widgetId, isDev = false, editViewId = null, persistedOverride) {
  const views = Array.isArray(widget?.views) ? widget.views.filter((v) => v && v.viewId) : [];
  const visibleViews = views.filter((v) => !v.hidden);
  const viewAccess = widget?.viewAccess || {};
  const defaultViewId =
    (visibleViews.some((v) => v.viewId === viewAccess.defaultViewId)
      ? viewAccess.defaultViewId
      : visibleViews[0]?.viewId) || views[0]?.viewId || null;

  let currentViewId = null;
  if (isDev && editViewId) {
    // Only follow editViewId when that view type has a renderer. If not
    // (e.g. a stub type), keep the canvas stable so TableGrid stays mounted
    // instead of unmounting on every WCP view-input focus change.
    const editView = views.find((v) => v.viewId === editViewId);
    if (editView && VIEW_RENDERERS[editView.type]) currentViewId = editViewId;                        // (1)
  }
  if (!currentViewId) {
    const persisted = persistedOverride !== undefined ? persistedOverride : readPersisted(widgetId);
    if (persisted && visibleViews.some((v) => v.viewId === persisted)) currentViewId = persisted;      // (2)
  }
  if (!currentViewId) currentViewId = defaultViewId;                                                   // (3)

  const byId = (id) => views.find((v) => v.viewId === id);
  let currentView = byId(currentViewId) || byId(defaultViewId) || views[0] || null;
  // If the resolved view has no renderer, fall back to the nearest renderable
  // one so TableGrid stays mounted instead of unmounting to a stub placeholder.
  if (currentView && !VIEW_RENDERERS[currentView.type]) {
    currentView = views.find((v) => VIEW_RENDERERS[v.type]) || currentView;
  }
  // Expose only renderable views in the user-facing switcher so stub types
  // never appear until their renderer is built.
  const renderableVisibleViews = visibleViews.filter((v) => VIEW_RENDERERS[v.type]);
  return { views, visibleViews, renderableVisibleViews, defaultViewId, currentView };
}

// Index of the active view in the RAW widget.views array -- the address every
// typeConfig writer needs (onUpdateWidgetViewTypeConfig patches views[i]).
// Deliberately NOT the position inside the filtered list above: resolveWidgetViews
// drops entries with no viewId, so its indices do not address widget.views[i].
// Falls back to 0 (the previous behaviour) when there is no envelope or the
// active view cannot be located.
export function activeViewIndex(widget, widgetId, isDev = false, editViewId = null) {
  const raw = Array.isArray(widget?.views) ? widget.views : [];
  if (!raw.length) return 0;
  const { currentView } = resolveWidgetViews(widget, widgetId, isDev, editViewId);
  const i = currentView ? raw.findIndex((v) => v?.viewId === currentView.viewId) : -1;
  return i >= 0 ? i : 0;
}

export default function useWidgetViews(widget, widgetId, isDev = false, editViewId = null) {
  // Persisted user choice (priority 2), kept in React state so switchView
  // re-renders; resolveWidgetViews gets it injected rather than re-reading
  // localStorage.
  const [persisted, setPersisted] = useState(() => readPersisted(widgetId));

  const switchView = useCallback(
    (viewId) => {
      if (!viewId) return;
      writeRaw(storageKey(widgetId), viewId);
      setPersisted(viewId);
      // T2613: the canvas around the widget has to know as well.
      window.dispatchEvent(new CustomEvent('edablo:set-widget-view', { detail: { widgetId, viewId } }));
    },
    [widgetId],
  );

  // T859: a StatTile jump action can address a widget's view. Cross-page the
  // sender persists to localStorage and a fresh mount reads it (priority 2);
  // same-page this hook is already mounted with its own state, so the sender
  // pokes it here. The sender already wrote localStorage -- only state moves.
  // A viewId that no longer resolves falls through resolveWidgetViews to the
  // default view, same as a persisted choice the admin has since removed.
  useEffect(() => {
    const h = (e) => {
      const d = e.detail || {};
      if (!d.viewId || String(d.widgetId) !== String(widgetId)) return;
      setPersisted(d.viewId);
    };
    window.addEventListener('edablo:set-widget-view', h);
    return () => window.removeEventListener('edablo:set-widget-view', h);
  }, [widgetId]);

  const resolved = useMemo(
    () => resolveWidgetViews(widget, widgetId, isDev, editViewId, persisted),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [widget?.views, widget?.viewAccess, widgetId, isDev, editViewId, persisted],
  );

  const { currentView, renderableVisibleViews } = resolved;
  const canSwitch = renderableVisibleViews.length > 1 && widget?.viewAccess?.allowUserSwitch !== false;

  return { currentView, canSwitch, switchView, availableViews: renderableVisibleViews };
}
