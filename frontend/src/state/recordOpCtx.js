// SPDX-License-Identifier: AGPL-3.0-or-later
// state/recordOpCtx.js
// T1243: which record layout a widget on the RECORD surface belongs to.
//
// The per-operation role gates (Delete / Duplicate / Add row / Import) are
// enforced server-side by reading the widget's stored config. On a PAGE the pair
// (pageId, widgetId) finds it. On a record layout it cannot: an embedded linked
// grid sends the HOST PAGE's pageId with the RECORD widget's id, so the lookup
// misses and the gate returned early -- measured in T1243, a role excluded from
// Delete deleted over the wire.
//
// What is missing is one number: the table whose record_layouts file holds the
// widget. It cannot be read off the request, because the table id in the route is
// the LINKED table, not the host. This registry is how the widget publishes it,
// keyed by the same widget id the request already carries -- the shape
// state/printRegistry.js uses for the print path, and for the same reason: the
// value is known deep in the render tree and needed in the API layer, with a
// dozen hooks in between that have no business learning about record layouts.
//
// TRUST: this is a HINT, exactly like pageId and widgetId. The server re-reads
// the stored layout and applies the allowlist from there, and it accepts no
// layoutId at all -- so the worst a wrong entry can do is name a table whose
// layouts do not contain this widget id, which resolves to no context and leaves
// the behaviour this surface has always had. It can never widen a gate.
const _byWidget = new Map();

/** Publish the host table of a record-surface widget. tableId null/undefined clears. */
export function setRecordOpCtx(widgetId, tableId) {
  if (!widgetId) return;
  const key = String(widgetId);
  if (tableId == null || tableId === '') _byWidget.delete(key);
  else _byWidget.set(key, String(tableId));
}

export function clearRecordOpCtx(widgetId) {
  if (widgetId) _byWidget.delete(String(widgetId));
}

/** Host table id for this widget, or null when it is not on a record surface. */
export function recordOpCtxOf(widgetId) {
  if (!widgetId) return null;
  return _byWidget.get(String(widgetId)) ?? null;
}
