// SPDX-License-Identifier: AGPL-3.0-or-later
// FilterControl/choiceDrop.js -- T2275: the core of a CHOICE dropdown, a page
// dropdown whose options are NAMED condition sets (shape and reasoning:
// utils/choiceDropdown.js). Lives beside utils.js -- which needs choiceGroup for
// the WHERE and re-exports all four -- and, like treeHelpers.js, has NO imports:
// the date harnesses read this directory's files as one script.

export const CHOICE_CONDITION = 'choice';

export const isChoiceDrop = (dd) => !!dd && Array.isArray(dd.choices);

export function choiceOf(dd, choiceId) {
  if (!isChoiceDrop(dd) || choiceId == null || choiceId === '') return null;
  return dd.choices.find((c) => c && String(c.id) === String(choiceId)) || null;
}

// The picked option's conditions as ONE group, so its own OR / AND cannot leak
// into the AND of the dropdown layer. Null = narrows nothing (no conditions -- the
// "Everything" option -- or an option deleted since a viewer stored it).
export function choiceGroup(dd, choiceId) {
  const ch = choiceOf(dd, choiceId);
  const f = ch && ch.filters;
  if (!f || !Array.isArray(f.conditions) || !f.conditions.length) return null;
  return { type: 'group', id: dd.id, logicalOperator: f.logicalOperator || 'and', conditions: f.conditions };
}
