// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/buttonVisibility.js
// T916: ONE definition of what a button's `visibility` means, for every surface
// that paints action buttons.
//
// The rule ('visible' | 'dropdown' | 'hidden', with a legacy `hidden: true`
// falling back to 'hidden') used to live in four places -- ButtonsTab.getVis,
// WidgetActionButtons.visOf, RecordButtonStrip.isHidden and
// ButtonsWidget.hasVisible -- each a copy "kept identical on purpose". Three of
// them only ever asked "is this hidden?", so RecordButtonStrip (the strip behind
// section headers, Text blocks and the Buttons block) silently rendered
// 'dropdown' buttons INLINE: the designer set "In dropdown", the config saved
// it, and nothing downstream read it. A shared split makes that impossible to
// forget again -- a caller that wants the buttons has to receive both halves.
//
// No imports on purpose: this is read by config UI and by runtime renderers
// alike, so it must never drag a component into either graph.

// New `visibility` field OR the legacy `hidden: boolean`.
// T2057 S2: a button in a group (`group` set) is ALWAYS a dropdown button
// unless hidden -- the group is a section of the dropdown, so "in a group but
// on the bar" is not a state any surface can paint, whatever the stored
// visibility says.
export function getButtonVis(btn) {
  if (!btn || typeof btn !== 'object') return 'hidden';
  const v = btn.visibility || (btn.hidden === true ? 'hidden' : 'visible');
  if (v === 'hidden') return v;
  // S3: the same holds for a button placed in a named dropdown (`dropdown` id).
  if (typeof btn.group === 'string' && btn.group.trim()) return 'dropdown';
  if (typeof btn.dropdown === 'string' && btn.dropdown) return 'dropdown';
  return v;
}

export const isButtonHidden = (btn) => getButtonVis(btn) === 'hidden';

// Split an ALREADY-FILTERED list (callers drop hidden buttons and unrunnable
// action kinds first, each by its own rule) into the two things a strip paints:
// `direct` side by side, `grouped` behind the overflow chevron.
export function splitByVisibility(list) {
  const all = Array.isArray(list) ? list : [];
  return {
    direct: all.filter(b => getButtonVis(b) !== 'dropdown'),
    grouped: all.filter(b => getButtonVis(b) === 'dropdown'),
  };
}

// T2057: the rows of the overflow menu, in order, for the `grouped` half.
// A button's optional `group` is a heading; a new heading starts whenever the
// group differs from the previous button's (list order = the designer's drag
// order), with a separator between runs. No group anywhere == the old flat menu.
// Rows: { kind: 'heading', text, icon? } | { kind: 'sep' } | { kind: 'item', button }.
// S2: `icons` (group name -> icon name, from the owner's buttonGroups) puts the
// group's icon beside its heading.
export function dropdownRows(buttons, icons = null) {
  const rows = [];
  let prev;   // undefined = nothing emitted yet
  for (const b of Array.isArray(buttons) ? buttons : []) {
    if (!b || typeof b !== 'object') continue;
    const g = typeof b.group === 'string' ? b.group.trim() : '';
    if (prev === undefined || g !== prev) {
      if (prev !== undefined) rows.push({ kind: 'sep' });
      if (g) rows.push(icons && icons[g] ? { kind: 'heading', text: g, icon: icons[g] } : { kind: 'heading', text: g });
      prev = g;
    }
    rows.push({ kind: 'item', button: b });
  }
  return rows;
}
