// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/designPayload.js — T1479 seam 4: the SHAPE a designer layout is saved in.
//
// Pure by construction: state in, payload out. No hooks, no refs, no setters,
// nothing that only runs inside a component -- which is why a .cjs guard can
// test it without mounting React, and why the eleven branches below are
// reachable from a test instead of only from a running designer.
//
// WHY THIS IS A SEAM AND NOT A LONG PARAMETER LIST. Eleven inputs looks like the
// failure this ticket keeps naming (children taking 77-79 props, "moved lines,
// not a seam"). The difference is measurable, not stylistic: every one of the
// eleven is a plain VALUE, there is not a single setter or ref among them, and
// the data flows one way. A serialiser cannot read fewer fields than the thing
// it serialises -- these eleven ARE the design. What the split buys is on the
// other side: the machinery around this (debounce, unmount flush, close) used to
// sit in the same 18-name neighbourhood and now takes ONE callback, and this
// half no longer has to know that autosave exists at all.
// See components/recordDesigner/useDesignerCommit.js for the other half.

// Field widgets no longer bake the column name into config.title, so a widget
// no longer remembers what it pointed at once the field is gone -- and the
// broken-reference notes (T68 tombstone, T179 dependency rows) need exactly
// that name AFTER the deletion. Stamp it on every save as `lastKnownTitle`: a
// pure diagnostic echo of the live schema, never part of the label chain. A
// field missing from schemaMap (already deleted) keeps whatever was stamped
// last, which is the whole point.
export function stampLastKnown(map, schemaMap) {
  const out = {};
  Object.entries(map || {}).forEach(([id, w]) => {
    const fid = w?.type === 'field' ? w.config?.fieldId : null;
    const live = fid ? schemaMap?.[fid]?.title : null;
    out[id] = live ? { ...w, config: { ...w.config, lastKnownTitle: live } } : w;
  });
  return out;
}

// T44 S6d: split the flat widgets map back into per-section body.widgets for
// persistence (each section keeps only the widgets whose ids sit in its grid).
export function serializeSections(sections, widgets, schemaMap) {
  return sections.map(sec => {
    const ids = (sec.body?.grid ?? []).map(g => g.i);
    const w = {};
    ids.forEach(i => { if (widgets[i]) w[i] = widgets[i]; });
    return { id: sec.id, ...(sec.viewId ? { viewId: sec.viewId } : {}), header: sec.header, body: { kind: 'composer', grid: sec.body?.grid ?? [], widgets: stampLastKnown(w, schemaMap) } };
  });
}

// Mode-aware design payload handed to onApply (sections mode -> sections[];
// legacy flat mode -> grid + widgets). headerGrid/headerWidgets are shared.
export function buildDesignPayload({
  isSections, sections, widgets, grid, headerGrid, headerWidgets, formW,
  isForm, submitLabel, upsertKey, alsoSet, schemaMap, views = [],
}) {
  return {
    ...(isSections
      ? { sections: serializeSections(sections, widgets, schemaMap), headerGrid, headerWidgets: stampLastKnown(headerWidgets, schemaMap), formW }
      : { grid, widgets: stampLastKnown(widgets, schemaMap), headerGrid, headerWidgets: stampLastKnown(headerWidgets, schemaMap), formW }),
    // T900: form-level submit button label. Forms only -- a record LAYOUT has no
    // submit button, so the key never enters its envelope.
    ...(isForm ? { submitLabel, upsertKeyFieldId: upsertKey, alsoSet: alsoSet || {} } : {}),
    // T684: always sent for a sections layout, [] included -- the server merges a layout
    // key by key, so an ABSENT `views` would keep the tabs an undo has just removed.
    ...(isSections && !isForm ? { views } : {}),
  };
}
