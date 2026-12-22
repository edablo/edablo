// SPDX-License-Identifier: AGPL-3.0-or-later
// components/fieldEditor/rollupJoin.js — T709: the pure half of the "Join text"
// rollup (separator + order). Which fields can be joined or sorted by mirrors
// _JOINABLE_KINDS in backend/conditional_rollup.py; the server decides again.
import { modelTypeToUidt } from '../../utils/fieldTypeIcon';
import { dirLabel } from '../../utils/sortDirLabels';

export const JOIN_DEFAULT = Object.freeze({ separator: ', ', sort: [] });
export const MAX_SORT = 5;
export const MAX_SEPARATOR = 20;
export const SEPARATORS = [[', ', 'Comma'], ['; ', 'Semicolon'], [' ', 'Space'], ['\n', 'New line']];

const PLAIN = new Set([
  'textfield', 'longtextfield', 'urlfield', 'emailfield', 'phonenumberfield', 'numberfield',
  'ratingfield', 'autonumberfield', 'durationfield', 'booleanfield', 'datefield', 'createdonfield',
  'lastmodifiedfield', 'singleselectfield', 'countfield',
]);
const RESULT = new Set(['text', 'char', 'url', 'number', 'duration', 'boolean', 'date', 'single_select']);

/** Can the values of this field (a row of /schema) be joined, and can one sort by it? */
export function canJoin(f) {
  if (!f) return false;
  if (PLAIN.has(f.type)) return true;
  return (f.type === 'formulafield' || f.type === 'rollupfield') && !f.result_is_array && RESULT.has(f.result_type);
}

/** What the direction is called. A single select is sorted by its label here, not by
 *  the place of the option in the list. */
export function keyDirLabel(f, dir) {
  const byResult = { number: 'Number', duration: 'Duration', boolean: 'Checkbox', date: 'Date' };
  const uidt = f?.type === 'formulafield' || f?.type === 'rollupfield'
    ? byResult[f.result_type] : f?.type === 'singleselectfield' ? 'Text' : modelTypeToUidt(f?.type);
  return dirLabel(uidt, dir === 'desc');
}

/** Sidecar entry -> editor state. `hidden` marks a sort field the user may not see. */
export function joinFromEntry(entry) {
  return {
    separator: typeof entry?.separator === 'string' ? entry.separator : JOIN_DEFAULT.separator,
    sort: Array.isArray(entry?.sort) ? entry.sort : [],
  };
}

/** Editor state -> the keys of a sidecar entry (none for any other aggregation). */
export function joinForEntry(type, fn, cfg) {
  if (type !== 'rollup' || fn !== 'join') return {};
  return { separator: cfg.separator, sort: cfg.sort.map(({ fieldId, dir }) => ({ fieldId, dir })) };
}
