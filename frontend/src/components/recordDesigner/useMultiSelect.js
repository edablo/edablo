// SPDX-License-Identifier: AGPL-3.0-or-later
// components/recordDesigner/useMultiSelect.js
// T1479 action (5): the designer's MULTI-SELECTION, out of a 1335-line function.
//
// RecordLayoutDesigner is the largest single function in the tree and sits on its
// own cap, so nothing can be added to it until something leaves. This is the
// first thing to leave, and it leaves as a subject rather than as a block of
// lines: WHICH widgets are selected together, and the four operations that act on
// all of them (duplicate, delete, copy, and the descriptors the floating toolbar
// shows before it deletes).
//
// It OWNS `multiSel`, because nothing above the call site reads it: the state was
// declared 550 lines above its first use, and every other reader is in the render
// or in these four operations. Same question as useRawAdminOps and useFieldLink,
// answered the same way and on the same evidence.
//
// WHAT STAYS BEHIND, and why it is not an oversight: `_clipWidgets` sits directly
// below and looks like part of the copy operation. It is not -- it normalises a
// clipboard entry on the way IN (multi or legacy single), and the paste path uses
// it without any selection at all. Moving it would put the reader of a clipboard
// inside the module about selecting.
//
// The parameter list is the block's free-variable set, computed with espree
// (frontend/scripts/lib/freeVars.cjs), not typed: a forgotten one here does not
// crash, it makes a batch operation act on the wrong set.

import { useState } from 'react';
import { writeJSON } from '../../utils/storage';
import { RECORD_CLIP } from './constants';

export default function useMultiSelect({
  widgetIsHeader, isSections, sectionsRef, selectedId, setSelectedId, setSetupId,
  schemaMap, snapshot, duplicateWidget, removeWidget, _widgetById, _geomById,
}) {
  // T18: which widgets are ctrl-selected together, and in which scope
  // ('header' | 'flat' | <sectionId>). Drives the floating MultiSelectToolbar.
  const [multiSel, setMultiSel] = useState({ scope: null, ids: new Set() });

// ── T18 multi-select: toggle, scope helpers, batch operations ──────────────
const clearMultiSel = () => setMultiSel({ scope: null, ids: new Set() });
// Resolve which multi-select scope a widget id lives in ('header'|'flat'|<sectionId>).
const widgetScope = (id) => {
  if (widgetIsHeader[id]) return 'header';
  if (isSections) {
    for (const sec of sectionsRef.current) if ((sec.body?.grid ?? []).some(g => g.i === id)) return sec.id;
    return null;
  }
  return 'flat';
};
const toggleMultiSelect = (scope, id) => {
  const seed = selectedId;   // the current single selection, folded in as the first member
  setSelectedId(null); setSetupId(null);   // ctrl+click never keeps the single-widget setup open
  setMultiSel(prev => {
    let ids;
    if (prev.scope && prev.scope === scope) {
      ids = new Set(prev.ids);
    } else {
      // Starting fresh in this scope: seed with the currently single-selected widget
      // when it belongs to the same scope, so the FIRST ctrl+click extends the
      // existing selection instead of replacing it.
      ids = new Set();
      if (seed && seed !== id && widgetScope(seed) === scope) ids.add(seed);
    }
    if (ids.has(id)) ids.delete(id); else ids.add(id);
    return { scope: ids.size ? scope : null, ids };
  });
};
// Descriptors of the current multi-selection for the toolbar's delete-confirm list.
const multiSelItems = [...multiSel.ids].map(id => {
  const w = _widgetById(id);
  const label = w?.config?.title || schemaMap?.[w?.config?.fieldId]?.title || w?.type || id;
  return { id, type: w?.type, label };
});
const handleMultiDuplicate = () => {
  const ids = [...multiSel.ids];
  if (!ids.length) return;
  snapshot('discrete', ids.length > 1 ? ('Duplicate ' + ids.length + ' widgets') : 'Duplicate');
  ids.forEach(id => duplicateWidget(id, { skipSnapshot: true }));
  clearMultiSel();
};
const handleMultiDelete = () => {
  const ids = [...multiSel.ids];
  if (!ids.length) return;
  snapshot('discrete', ids.length > 1 ? ('Remove ' + ids.length + ' widgets') : 'Remove');
  ids.forEach(id => removeWidget(id, { skipSnapshot: true }));
  clearMultiSel();
};
// Copy the whole selection to the record clipboard, ordered top-to-bottom by grid
// position. `widgets[]` drives multi-paste; the top-level type/config/w/h mirror
// the first widget so single-paste + picker labels keep working unchanged.
const handleMultiCopyToClipboard = () => {
  const ids = [...multiSel.ids];
  if (!ids.length) return;
  const items = ids.map(id => {
    const w = _widgetById(id); const g = _geomById(id);
    if (!w) return null;
    return { type: w.type, config: { ...(w.config ?? {}) }, w: g?.w ?? 12, h: g?.h ?? 2, _y: g?.y ?? 0, _x: g?.x ?? 0 };
  }).filter(Boolean)
    .sort((a, b) => (a._y - b._y) || (a._x - b._x))
    .map(({ _y, _x, ...spec }) => spec);
  if (!items.length) return;
  const first = items[0];
  writeJSON(RECORD_CLIP, { type: first.type, config: first.config, w: first.w, h: first.h, widgets: items });
};
  return {
    // `widgetScope` is NOT returned: it exists to seed a fresh selection inside
    // toggleMultiSelect and nothing outside ever asked for it. Returning it would
    // be a key nobody reads, which is the shape this ticket keeps removing.
    multiSel, clearMultiSel, toggleMultiSelect, multiSelItems,
    handleMultiDuplicate, handleMultiDelete, handleMultiCopyToClipboard,
  };
}
