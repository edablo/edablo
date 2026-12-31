// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/publicFormField.js -- T2744: the "Show on public form" switch of a form field.
// Mirror of backend/public_form_free.py (what an absent key means) and of _EDITABLE_TYPES in
// router_public_form.py (what the public page can edit); test_public_form_switch.cjs holds both.
const PUBLIC_INPUT = new Set(['SingleLineText', 'LongText', 'URL', 'Email', 'PhoneNumber', 'Decimal',
  'Rating', 'Checkbox', 'Date', 'DateTime', 'SingleSelect', 'MultiSelect', 'Duration', 'Attachment']);

export const publicInput = (field) => PUBLIC_INPUT.has(field?.uidt) && !field?.unmapped;

/** The switch of one field widget: is it there, is it on, and the patch that locks or frees the field.
 *  optIn = false: a form saved before the switch, where an unset field is shown. */
export function publicSwitch(c, field, optIn = true) {
  const cannot = !!field && !publicInput(field);
  const on = c.locked ? !!c.showLocked
    : typeof c.showLocked === 'boolean' ? c.showLocked : (cannot && !optIn);
  return {
    has: !!c.locked || cannot,
    on,
    readOnlyThere: cannot && !c.locked,
    // For a field the page cannot edit the switch stays on screen, so it keeps what it says.
    lock: (v) => ({ locked: v ? true : undefined, ...(cannot ? { showLocked: on } : {}) }),
  };
}
