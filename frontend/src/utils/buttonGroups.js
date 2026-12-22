// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/buttonGroups.js
// T2057 S2: named groups for action buttons, edited like filter groups -- the
// designer adds a group once and DRAGS buttons into it, instead of typing a
// heading on every button (a typo split one group into two).
//
// Storage stays what the renderer already reads (S1): each grouped button
// carries its group NAME in `group`, and the button order IS the menu order.
// The owner config (section header / block config) additionally keeps
// `buttonGroups: [{ name, icon? }]` -- the group order, each group's icon (shown
// beside its heading in the menu), and groups that are still empty while the
// designer fills them. Neither key is required: an old config with `group`
// names and no `buttonGroups` shows its groups in first-seen order, no icon.
//
// The designer edits a FLAT row list -- ungrouped buttons first, then each
// group header followed by its buttons. Membership is position: a button
// belongs to the nearest group header above it. That makes "drag into a group"
// an ordinary sortable move, and a group header drags with its buttons.
//
// Pure functions, no imports: read by the designer, the renderer and the test.

const nameOf = (g) => (typeof g === 'string' ? g.trim() : '');

// Normalise one stored entry: a bare string (hand edit) or { name, icon }.
function entry(g) {
  if (typeof g === 'string') return nameOf(g) ? { name: nameOf(g) } : null;
  if (!g || typeof g !== 'object' || !nameOf(g.name)) return null;
  const e = { name: nameOf(g.name) };
  if (typeof g.icon === 'string' && g.icon) e.icon = g.icon;
  return e;
}

// Groups in display order: the stored order first, then any name a button
// carries that the stored list does not (an older config, a hand edit).
export function deriveGroups(buttons, stored) {
  const out = [];
  const seen = new Set();
  const add = (e) => { if (e && !seen.has(e.name)) { seen.add(e.name); out.push(e); } };
  (Array.isArray(stored) ? stored : []).forEach(g => add(entry(g)));
  (Array.isArray(buttons) ? buttons : []).forEach(b => add(entry(b?.group)));
  return out;
}

// name -> icon, for the renderer.
export function groupIconMap(stored) {
  const m = {};
  deriveGroups([], stored).forEach(g => { if (g.icon) m[g.name] = g.icon; });
  return m;
}

const groupRowId = (name) => 'grp::' + name;

// buttons + groups -> the flat row list the designer renders and sorts.
export function toRows(buttons, stored) {
  const list = Array.isArray(buttons) ? buttons.filter(b => b && typeof b === 'object') : [];
  const groups = deriveGroups(list, stored);
  const names = groups.map(g => g.name);
  const rows = list.filter(b => !names.includes(nameOf(b.group))).map(b => ({ kind: 'btn', id: b.buttonId, button: b }));
  for (const g of groups) {
    rows.push({ kind: 'group', id: groupRowId(g.name), name: g.name, icon: g.icon || '' });
    list.filter(b => nameOf(b.group) === g.name).forEach(b => rows.push({ kind: 'btn', id: b.buttonId, button: b }));
  }
  return rows;
}

// Membership changes the button's visibility so the two can never disagree:
// INTO a group a visible button becomes a dropdown one; OUT of a group it comes
// back as visible. Hidden stays hidden either way.
function regroup(b, group) {
  const had = nameOf(b.group);
  if (had === (group || '')) return b;
  const nb = { ...b };
  if (group) {
    nb.group = group;
    if ((nb.visibility || (nb.hidden === true ? 'hidden' : 'visible')) === 'visible') nb.visibility = 'dropdown';
  } else {
    delete nb.group;
    if (nb.visibility !== 'hidden' && nb.hidden !== true) nb.visibility = 'visible';
  }
  return nb;
}

// flat rows -> { buttons, buttonGroups } as stored.
export function fromRows(rows) {
  const buttons = [];
  const buttonGroups = [];
  let current = '';
  for (const r of Array.isArray(rows) ? rows : []) {
    if (r.kind === 'group') {
      current = r.name;
      buttonGroups.push(r.icon ? { name: r.name, icon: r.icon } : { name: r.name });
      continue;
    }
    buttons.push(regroup(r.button, current));
  }
  return { buttons, buttonGroups };
}

// One drag. A button moves alone and joins the group it lands under (or none,
// above every header). A group header moves as a block with its buttons, and
// only between other blocks -- never into the middle of another group.
export function moveRow(rows, activeId, overId) {
  const from = rows.findIndex(r => r.id === activeId);
  const to = rows.findIndex(r => r.id === overId);
  if (from === -1 || to === -1 || from === to) return rows;
  if (rows[from].kind === 'btn') {
    const copy = rows.slice();
    const [moved] = copy.splice(from, 1);
    copy.splice(to, 0, moved);
    return copy;
  }
  const blocks = [];   // { key, rows } ; key null = the ungrouped head block
  for (const r of rows) {
    if (r.kind === 'group') blocks.push({ key: r.id, rows: [r] });
    else if (!blocks.length) blocks.push({ key: null, rows: [r] });
    else blocks[blocks.length - 1].rows.push(r);
  }
  const blockOf = (id) => blocks.findIndex(bl => bl.rows.some(r => r.id === id));
  const bf = blockOf(activeId);
  let bt = blockOf(overId);
  if (bt >= 0 && blocks[bt].key === null) bt = 1;   // groups stay below the ungrouped buttons
  if (bt < 0 || bt >= blocks.length || bf === bt) return rows;
  const copy = blocks.slice();
  const [moved] = copy.splice(bf, 1);
  copy.splice(bt, 0, moved);
  return copy.flatMap(bl => bl.rows);
}

// Rename in ONE place: the header and every button of the group. Refused
// (returns null) for an empty name or one another group already has -- two
// groups with one name would render as one.
export function renameGroup(rows, oldName, newName) {
  const n = nameOf(newName);
  if (!n) return null;
  if (n !== oldName && rows.some(r => r.kind === 'group' && r.name === n)) return null;
  return rows.map(r => {
    if (r.kind === 'group' && r.name === oldName) return { ...r, id: groupRowId(n), name: n };
    if (r.kind === 'btn' && nameOf(r.button.group) === oldName) return { ...r, button: { ...r.button, group: n } };
    return r;
  });
}

export function setGroupIcon(rows, name, icon) {
  return rows.map(r => (r.kind === 'group' && r.name === name ? { ...r, icon: icon || '' } : r));
}

// Removing a group never removes a button: its buttons move to the end of the
// ungrouped part (and become visible again, through fromRows/regroup).
export function removeGroup(rows, name) {
  const head = rows.findIndex(r => r.kind === 'group' && r.name === name);
  if (head === -1) return rows;
  let end = head + 1;
  while (end < rows.length && rows[end].kind === 'btn') end++;
  const freed = rows.slice(head + 1, end);
  const rest = [...rows.slice(0, head), ...rows.slice(end)];
  const firstHeader = rest.findIndex(r => r.kind === 'group');
  const at = firstHeader === -1 ? rest.length : firstHeader;
  return [...rest.slice(0, at), ...freed, ...rest.slice(at)];
}

// A free name for a new group: "Group", "Group 2", ...
export function newGroupName(rows, base = 'Group') {
  const taken = new Set(rows.filter(r => r.kind === 'group').map(r => r.name));
  if (!taken.has(base)) return base;
  let i = 2;
  while (taken.has(base + ' ' + i)) i++;
  return base + ' ' + i;
}
