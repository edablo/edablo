// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/choiceDropdown.js -- T2275: a CHOICE dropdown.
//
// An ordinary filter dropdown is bound to ONE field and the viewer picks a value
// of it. A choice dropdown is bound to no field: the designer writes a short
// list of NAMED options, and each option is a condition set in exactly the shape
// a filter tab carries (`{logicalOperator, conditions}`, FilterControl). The
// viewer picks one option by name -- "In progress / Done / Everything", "Ours /
// Purchased / Standard parts / Everything" -- and the WHERE gets that option's
// conditions. An option with no conditions narrows nothing ("Everything").
//
// It is a second axis next to the tabs, not a replacement: the dropdown's
// conditions AND with the active tab's, as every dropdown does.
//
// Config shape (one `userDropdowns` entry):
//   { id, label, icon?, choices: [{ id, label, filters }], defaultValue: <choice id>,
//     defaultCondition: 'choice' }
// The stored runtime value is the usual wrapper, `{ condition: 'choice', value:
// <choice id> }`, so persistence, reset and "is this the default" work through
// the code that already handles every other dropdown.
//
// Read by the bar, the setup panel and the print label.

// The core (CHOICE_CONDITION, isChoiceDrop, choiceOf, choiceGroup) is DEFINED in
// components/FilterControl/choiceDrop.js, beside the WHERE builder that needs it,
// because that directory stays import-free (see the note there). Re-exported here
// so every other caller imports one name from one place.
import { choiceOf } from '../components/FilterControl/choiceDrop';

export { CHOICE_CONDITION, isChoiceDrop, choiceOf, choiceGroup } from '../components/FilterControl/choiceDrop';

// What the chip and the print line say: the option's name.
export function choiceLabel(dd, choiceId) {
  const ch = choiceOf(dd, choiceId);
  return ch ? String(ch.label || '').trim() : '';
}

// A fresh option id -- short, prefixed like every other designer-made id.
export const newChoiceId = () => 'ch_' + Math.random().toString(36).slice(2, 7);
