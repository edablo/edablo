// SPDX-License-Identifier: AGPL-3.0-or-later
// state/hostWidgetCtx.js -- T2448 p2
// The drill-list panel mounts its grid as the placeholder widget '__linked__', which no page
// config contains, so the server could not tell WHICH widget's allowExport switch governs an
// export made from it. The panel knows the widget it was opened from (its `widgetId`); this
// registry hands that id to the API layer, keyed by the placeholder the request already carries
// (same shape as state/recordOpCtx.js, for the same reason).
// TRUST: a HINT like pageId/widgetId. The server resolves it in the stored page config and judges
// THAT widget; a wrong id can only fail to resolve, never widen a gate.
//
// T2450 (release review of 38da8bdce): drill-list panels NEST (a link inside a drill opens
// another), and every one carries the same placeholder. One value per key let the inner
// panel's close wipe the outer panel's id, so an export from the outer one went out without
// it and was refused. Now each panel PUSHES its id and its close removes ITS entry only; the
// id in force is the newest open panel's (the one on top), and the outer one's comes back
// when the inner closes.
const _stacks = new Map();   // placeholder -> [{ id, hostWidgetId }]
let _seq = 0;

/** Register the panel's host widget; returns the release to call on unmount. */
export function pushHostWidgetCtx(placeholderId, hostWidgetId) {
  if (!placeholderId || hostWidgetId == null || hostWidgetId === '') return () => {};
  const key = String(placeholderId);
  const entry = { id: ++_seq, hostWidgetId: String(hostWidgetId) };
  if (!_stacks.has(key)) _stacks.set(key, []);
  _stacks.get(key).push(entry);
  return () => {
    const st = _stacks.get(key);
    if (!st) return;
    const i = st.findIndex(e => e.id === entry.id);
    if (i >= 0) st.splice(i, 1);
    if (!st.length) _stacks.delete(key);
  };
}

export function hostWidgetCtxOf(placeholderId) {
  if (!placeholderId) return null;
  const st = _stacks.get(String(placeholderId));
  return st && st.length ? st[st.length - 1].hostWidgetId : null;
}
