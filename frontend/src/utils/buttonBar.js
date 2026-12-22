// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/buttonBar.js
// T2057 S3: the action-button BAR of a record block -- buttons and dropdowns in
// the order the designer chose, left to right, several dropdowns allowed, each
// with its own label, icon and groups (S2 groups live inside a dropdown now).
//
// Stored on the owner (section header / block config), next to `buttons`:
//   dropdowns: [{ id, label, icon?, groups: [{ name, icon? }] }]
//   barOrder:  ['b:<buttonId>' | 'd:<dropdownId>', ...]
// and on each button inside a dropdown: `dropdown: <id>` (+ `group` as in S2).
// `buttons` stays one flat list -- the server resolves a pressed button by its
// buttonId in that list (router_actions) and never needs the layout.
//
// Older configs are read, never broken: S1/S2 buttons in "the" dropdown (no
// `dropdown` id) form one implicit dropdown `dd_main`, labelled by the owner's
// `dropdownLabel` and grouped by its `buttonGroups`; without `barOrder` the bar
// is "bar buttons, then the dropdowns" -- exactly how S1/S2 painted it.
//
// Pure, imports only the pure group helpers: read by the designer, the
// renderer and the test harness alike.
import { deriveGroups } from './buttonGroups';

const DEFAULT_DROPDOWN = 'dd_main';
const str = (v) => (typeof v === 'string' ? v : '');
const nameOf = (g) => str(g).trim();
const keyOfBtn = (b) => 'b:' + (b.buttonId || b.id);
const keyOfDd = (d) => 'd:' + d.id;

// Belongs in a dropdown of SOME kind (S1 'dropdown' visibility, an S2 group,
// or an S3 dropdown id that no longer resolves).
const dropdownish = (b) => b.visibility === 'dropdown' || !!nameOf(b.group) || !!str(b.dropdown);

// buttons + owner -> { buttons, dropdowns, barOrder }, every button placed:
// `dropdown` set to a real dropdown id, or absent (on the bar).
export function normalizeBar(buttons, owner) {
  const list = (Array.isArray(buttons) ? buttons : []).filter(b => b && typeof b === 'object');
  const o = owner && typeof owner === 'object' ? owner : {};
  const dds = (Array.isArray(o.dropdowns) ? o.dropdowns : [])
    .filter(d => d && typeof d === 'object' && str(d.id))
    .map(d => ({ id: d.id, label: str(d.label), icon: str(d.icon), groups: d.groups }));
  const ids = new Set(dds.map(d => d.id));
  const legacy = list.filter(b => !ids.has(b.dropdown) && dropdownish(b));
  if (legacy.length && !ids.has(DEFAULT_DROPDOWN)) {
    dds.push({ id: DEFAULT_DROPDOWN, label: str(o.dropdownLabel), icon: str(o.dropdownIcon), groups: o.buttonGroups });
    ids.add(DEFAULT_DROPDOWN);
  }
  const placed = list.map(b => {
    if (ids.has(b.dropdown)) return b;
    if (dropdownish(b)) return { ...b, dropdown: DEFAULT_DROPDOWN };
    return b;
  });
  for (const d of dds) d.groups = deriveGroups(placed.filter(b => b.dropdown === d.id), d.groups);

  const valid = new Set([...placed.filter(b => !b.dropdown).map(keyOfBtn), ...dds.map(keyOfDd)]);
  const seen = new Set();
  const barOrder = [];
  for (const k of Array.isArray(o.barOrder) ? o.barOrder : []) {
    if (valid.has(k) && !seen.has(k)) { seen.add(k); barOrder.push(k); }
  }
  for (const k of [...placed.filter(b => !b.dropdown).map(keyOfBtn), ...dds.map(keyOfDd)]) {
    if (!seen.has(k)) { seen.add(k); barOrder.push(k); }
  }
  return { buttons: placed, dropdowns: dds, barOrder };
}

// What a strip paints, in order. `keep` drops hidden / unrunnable buttons (each
// caller has its own rule); a dropdown with nothing left to show is skipped.
// Items: { kind: 'btn', key, button } | { kind: 'dd', key, id, label, icon, groups, buttons }.
export function barItems(norm, keep = () => true) {
  const byKey = new Map(norm.buttons.filter(b => !b.dropdown).map(b => [keyOfBtn(b), b]));
  const out = [];
  for (const k of norm.barOrder) {
    if (k.startsWith('b:')) {
      const b = byKey.get(k);
      if (b && keep(b)) out.push({ kind: 'btn', key: k, button: b });
      continue;
    }
    const d = norm.dropdowns.find(x => keyOfDd(x) === k);
    if (!d) continue;
    const bs = norm.buttons.filter(b => b.dropdown === d.id && keep(b));
    if (bs.length) out.push({ kind: 'dd', key: k, id: d.id, label: d.label, icon: d.icon, groups: d.groups, buttons: bs });
  }
  return out;
}

// ── designer edits (all take and return a normalized bar) ─────────────────────

export const barButtonKey = keyOfBtn;
export const barDropdownKey = keyOfDd;
export const buttonsOf = (norm, ddId) => norm.buttons.filter(b => b.dropdown === ddId);
const isHidden = (b) => b.visibility === 'hidden' || b.hidden === true;

// Move one button to the bar (ddId null) or into a dropdown (loose, not in a
// group). Visibility follows the place; hidden stays hidden.
export function placeButton(norm, buttonId, ddId) {
  const b = norm.buttons.find(x => x.buttonId === buttonId);
  if (!b) return norm;
  const nb = { ...b };
  delete nb.group;
  if (ddId) { nb.dropdown = ddId; if (!isHidden(nb)) nb.visibility = 'dropdown'; }
  else { delete nb.dropdown; if (!isHidden(nb)) nb.visibility = 'visible'; }
  const rest = norm.buttons.filter(x => x.buttonId !== buttonId);
  const barOrder = norm.barOrder.filter(k => k !== keyOfBtn(b));
  if (!ddId) barOrder.push(keyOfBtn(nb));
  return { ...norm, buttons: [...rest, nb], barOrder };
}

// Replace one dropdown's buttons (already in its menu order) and groups.
export function setDropdownContent(norm, ddId, ddButtons, groups) {
  const fixed = ddButtons.map(b => ({ ...b, dropdown: ddId, visibility: isHidden(b) ? 'hidden' : 'dropdown' }));
  return {
    ...norm,
    buttons: [...norm.buttons.filter(b => b.dropdown !== ddId), ...fixed],
    dropdowns: norm.dropdowns.map(d => (d.id === ddId ? { ...d, groups } : d)),
  };
}

export function patchDropdown(norm, ddId, patch) {
  return { ...norm, dropdowns: norm.dropdowns.map(d => (d.id === ddId ? { ...d, ...patch } : d)) };
}

export function addDropdown(norm, label = 'Dropdown') {
  let n = 1;
  const taken = new Set(norm.dropdowns.map(d => d.id));
  while (taken.has('dd_' + n)) n++;
  const d = { id: 'dd_' + n, label, icon: '', groups: [] };
  return { ...norm, dropdowns: [...norm.dropdowns, d], barOrder: [...norm.barOrder, keyOfDd(d)] };
}

// Removing a dropdown never removes a button: they land on the bar where the
// dropdown stood, in its menu order.
export function removeDropdown(norm, ddId) {
  const freed = buttonsOf(norm, ddId).map(b => {
    const nb = { ...b };
    delete nb.dropdown; delete nb.group;
    if (!isHidden(nb)) nb.visibility = 'visible';
    return nb;
  });
  const at = norm.barOrder.indexOf('d:' + ddId);
  const keys = freed.map(keyOfBtn);
  const barOrder = norm.barOrder.filter(k => k !== 'd:' + ddId);
  barOrder.splice(at === -1 ? barOrder.length : at, 0, ...keys);
  return {
    buttons: [...norm.buttons.filter(b => b.dropdown !== ddId), ...freed],
    dropdowns: norm.dropdowns.filter(d => d.id !== ddId),
    barOrder,
  };
}

export function moveOnBar(norm, activeKey, overKey) {
  const from = norm.barOrder.indexOf(activeKey);
  const to = norm.barOrder.indexOf(overKey);
  if (from === -1 || to === -1 || from === to) return norm;
  const barOrder = norm.barOrder.slice();
  const [m] = barOrder.splice(from, 1);
  barOrder.splice(to, 0, m);
  return { ...norm, barOrder };
}

// normalized bar -> the owner patch. `buttons` in bar order, then each
// dropdown's buttons in menu order; the S1/S2 owner keys are retired once the
// layout is explicit.
export function serializeBar(norm) {
  const onBar = new Map(norm.buttons.filter(b => !b.dropdown).map(b => [keyOfBtn(b), b]));
  const buttons = [];
  for (const k of norm.barOrder) {
    if (onBar.has(k)) buttons.push(onBar.get(k));
    else if (k.startsWith('d:')) buttons.push(...buttonsOf(norm, k.slice(2)));
  }
  const listed = new Set(buttons);
  norm.buttons.forEach(b => { if (!listed.has(b)) buttons.push(b); });   // never drop a button
  return {
    buttons,
    dropdowns: norm.dropdowns.length
      ? norm.dropdowns.map(d => {
        const e = { id: d.id, label: d.label || '', groups: (d.groups || []).map(g => (g.icon ? { name: g.name, icon: g.icon } : { name: g.name })) };
        if (d.icon) e.icon = d.icon;
        return e;
      })
      : undefined,
    barOrder: norm.barOrder,
    dropdownLabel: undefined,
    dropdownIcon: undefined,
    buttonGroups: undefined,
  };
}
