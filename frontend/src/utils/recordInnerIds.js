// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/recordInnerIds.js -- fresh ids inside a copied record layout / form / tab.
// Moved out of RecordLayoutsPanel (T684) when "Duplicate tab" became the second copier.
export const rid = (p) => p + Math.random().toString(16).slice(2, 10);

// T936: Duplicate always minted a fresh OUTER id (layoutId / formId) but the deep
// copy carried every INNER id verbatim -- section ids, widget keys, buttonIds. Two
// items then answered to the SAME widget id while their configs drifted apart, so a
// server lookup that resolves the item loosely (link filters in permissions.py,
// action buttons in router_actions.py) could match the twin instead of the item the
// user is looking at. Ids are reminted together with the grid keys that point at
// them, so the copy stays self-consistent. Record layouts hold no cross-widget id
// references (audited T936), which is why a local remap is enough.
export const freshButtons = (holder) => {
  const list = holder?.buttons;
  if (!Array.isArray(list)) return holder;
  return { ...holder, buttons: list.map(b => (b && typeof b === 'object' ? { ...b, buttonId: rid('btn_') } : b)) };
};

// One composer zone (grid[] + widgets{}) -> the same zone under new widget ids.
export const freshZone = (grid, widgets) => {
  const g = Array.isArray(grid) ? grid : [];
  const w = (widgets && typeof widgets === 'object') ? widgets : {};
  const map = {};
  Object.keys(w).forEach(k => { map[k] = rid('w_'); });
  // A grid entry without a widget still needs its key rewritten, or the copy
  // would keep pointing at the original's id.
  g.forEach(it => { if (it && it.i != null && map[it.i] == null) map[it.i] = rid('w_'); });
  const nextWidgets = {};
  Object.entries(w).forEach(([k, v]) => {
    nextWidgets[map[k]] = (v && typeof v === 'object' && v.config && typeof v.config === 'object')
      ? { ...v, config: freshButtons(v.config) }
      : v;
  });
  const nextGrid = g.map(it => (it && it.i != null && map[it.i] ? { ...it, i: map[it.i] } : it));
  return [nextGrid, nextWidgets];
};

/** One section -> the same section under new section, widget and button ids. */
export const freshSection = (sec) => {
  const [bg, bw] = freshZone(sec?.body?.grid, sec?.body?.widgets);
  return {
    ...sec,
    id: rid('sec_'),
    header: (sec?.header && typeof sec.header === 'object') ? freshButtons(sec.header) : sec?.header,
    body: { ...(sec?.body || {}), grid: bg, widgets: bw },
  };
};
