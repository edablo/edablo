// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/pickerRows.js
// T2540: what a searchable picker lists and what its box reads.
//
// An option with the value '' is how a caller says "this may stay unset". It was
// dropped from the list and its label never shown, so a choice could not be taken
// back and an automatic default looked like a missing one. Now its row clears the
// field and its label stands in the box while nothing is chosen. A `clearable`
// caller has its own "Clear selection" row for the first half.
import { matches } from './textFold.js';

/** Rows in list order. While typing the empty row goes last: Enter must pick a real match. */
export function pickerRows(options, query = '', clearable = false) {
  // `matches` takes a STRING label (T1248) -- option.icon is a React element and must never reach it.
  const found = options.filter(o => o.value !== '' && matches(o.label, query));
  const empty = clearable ? [] : options.filter(o => o.value === '' && matches(o.label, query)).slice(0, 1);
  return query ? [...found, ...empty] : [...empty, ...found];
}

/** The text of the closed box. */
export function boxText(options, value, placeholder) {
  const at = v => options.find(o => o.value === v);
  return (value !== '' && value != null && at(value)?.label) || at('')?.label || placeholder;
}
