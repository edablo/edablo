// SPDX-License-Identifier: AGPL-3.0-or-later
// components/canvasHelpers.js -- T2153: module-level helpers and the resize/placeholder CSS of
// InterfaceCanvas, carved out of it (900/900 lines). Moved verbatim.

// T61: value-based reset signature for a widget's error boundary. Built from
// the inputs that change when the widget is edited/fixed in the designer
// (type, flat config, shared frame config, the multi-view envelope, and which
// view is shown). Passing this as resetKeys lets a recovered widget drop its
// error card automatically -- and it's stringified/value-based so it does NOT
// flip on every render (which would otherwise re-throw and flood GlitchTip).
export function _t61ResetKeys(w, editViewId) {
  return [
    w?.type ?? null,
    JSON.stringify(w?.config ?? null),
    JSON.stringify(w?.shared ?? null),
    JSON.stringify(w?.views ?? null),
    editViewId ?? null,
  ];
}

// Resolve the ACTIVE view.type of a multi-view ('data') widget: the currently
// shown view when it's the selected/configuring widget, else its first
// (index 0) view -- same resolution the `layout` memo and the per-widget
// render map already do inline. Centralised here so the Gallery-only
// exceptions (width resize, double-click-to-configure, resize-grab-selects)
// share one lookup instead of three copies of the same index math.
export function _shownViewType(w, selectedId, editViewId) {
  if (!w || !Array.isArray(w.views) || !w.views.length) return null;
  const shownIdx = Math.max(0, w.views.findIndex(v => v.viewId === (selectedId === w.id ? editViewId : null)));
  return w.views[shownIdx]?.type ?? null;
}

// A click / double-click that happened inside a PORTAL is not a click on this
// widget. React events bubble through the REACT tree, not the DOM one, so every
// panel portaled to <body> from somewhere inside a widget's subtree still
// delivers its events to that widget's wrapper here. The measured case: a
// full-bleed master_detail renders RecordDetailBody -> RecordLayoutDesigner ->
// WidgetInspector (SetupWindow, portal(document.body)), so a double-click on any
// control INSIDE the open setup window reached this wrapper, called
// onConfigureWidget for the master_detail underneath, and -- because exactly one
// setup window may be open app-wide (SetupWindow's registry, which also inherits
// the incumbent's geometry) -- the panel appeared to swap itself for the setup of
// whatever sat under it. Every portal carries the marker (utils/portal.js wraps
// its node, SmartPortal sets it on its own float), so one closest() covers
// dropdowns, modals and setup windows alike.
export function _fromPortal(e) {
  return !!e?.target?.closest?.('[data-portal]');
}

export const STYLES = `
  .react-grid-item.react-grid-placeholder{background:var(--fg-faint)!important;opacity:.15!important;border-radius:.75rem!important;}
  .react-grid-item{overflow:hidden;}
  .drag-handle,.react-resizable-handle{touch-action:none!important;}
  .edablo-cross-grid[data-drag-on] .react-grid-item [data-toolbar]{cursor:grab;}
  .react-grid-item .react-resizable-handle{opacity:0!important;z-index:30;pointer-events:auto!important;}
  .react-grid-item:hover .react-resizable-handle{opacity:0!important;pointer-events:auto!important;}
  .react-grid-item.selected-widget .react-resizable-handle{opacity:0!important;pointer-events:auto!important;}
  .react-grid-item .react-resizable-handle-s{left:0!important;width:100%!important;margin-left:0!important;height:8px!important;bottom:0!important;transform:none!important;cursor:s-resize!important;}
  .react-grid-item .react-resizable-handle-e{right:0!important;width:8px!important;top:0!important;height:100%!important;margin-top:0!important;transform:none!important;cursor:e-resize!important;}
  .react-grid-item .react-resizable-handle-w{left:0!important;width:8px!important;top:0!important;height:100%!important;margin-top:0!important;transform:none!important;cursor:w-resize!important;}
  .react-grid-item .react-resizable-handle-se{right:0!important;bottom:0!important;width:16px!important;height:16px!important;transform:none!important;cursor:se-resize!important;}
  .react-grid-item .react-resizable-handle-sw{left:0!important;bottom:0!important;width:16px!important;height:16px!important;transform:none!important;cursor:sw-resize!important;}
  .react-grid-item .react-resizable-handle::after{display:none!important;}
`;
