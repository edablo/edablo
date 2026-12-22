// SPDX-License-Identifier: AGPL-3.0-or-later
// components/widgetConfig/labelFieldOptions.js
// T1473: the field list behind "Block label" / "Card label" / "Pin label" /
// "Record label" -- one function, because it was four copies of one line and
// all four carried the same bug.
//
// The bug: they filtered the primary field OUT (`fields.filter(f => !f.primary)`)
// while a SAVED config can name it -- most easily by someone changing which field
// is primary, but also by a config written when it was not. The renderers accept
// that value (`field(labelFieldId) || primary`), so the widget draws correctly and
// only the designer is misled: the Select finds no option for the stored id and
// either shows nothing or, once its options have settled, marks it with the orphan
// warning -- "This id is not in the list any more" -- about a field that exists
// and is working. A state the picker cannot express reads as a broken config.
//
// The fix is to stop hiding it. Note that the two entries are NOT redundant:
//   ''          = "whatever is primary", and follows a change of primary field.
//   <primary id> = this particular field, and stays put if primary moves.
// So the suffix says which one you are looking at rather than apologising for a
// duplicate.
//
// No imports on purpose: frontend/scripts/test_label_field_options.cjs loads this
// module and runs it.

// fields: the widget's field list (id, title, primary). emptyLabel: what the
// empty value means to THIS picker -- "Primary field" for a label, "- none -"
// for an optional one.
export function labelFieldOptions(fields, emptyLabel = 'Primary field') {
  const list = Array.isArray(fields) ? fields : [];
  return [
    { value: '', label: emptyLabel },
    ...list.map(f => ({
      value: f.id,
      label: f.primary ? `${f.title} (primary)` : f.title,
    })),
  ];
}
