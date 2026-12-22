// SPDX-License-Identifier: AGPL-3.0-or-later
// components/FilterControl/visibilityOps.js -- the operator vocabulary of a
// CONDITIONAL VISIBILITY rule. Moved out of utils.js (T953), which is at its
// size cap; it reads only the general operator table from there.
import { OPERATORS, getOperators } from './utils';

// T947: the operator tokens a CONDITIONAL VISIBILITY rule may use. A view filter
// is compiled to SQL and run by Postgres; a visibility rule is executed twice, in
// JavaScript against the live form draft (utils/conditionEval.js) and in Python on
// submit (backend/form_visibility.py) -- so the vocabulary is bounded by what BOTH
// evaluators implement, not by what the picker can draw. Offering more than that
// is the shape of T874: a condition that quietly evaluates to nothing.
// The Python twin keeps the same set in form_visibility.VISIBILITY_OPS.
// Dates (T953): the operators are here, but a FORM rule may compare only with an
// exact date (isExactDay below). A relative token has to resolve against ONE
// clock, and a form is filled on the browser's while it is validated on the
// server's (T947 S4) -- an exact day needs no clock at all.
export const VISIBILITY_SAFE_OPS = new Set([
  'equal', 'not_equal',
  'contains', 'contains_not',
  'higher_than', 'higher_than_or_equal', 'lower_than', 'lower_than_or_equal',
  'empty', 'not_empty',
  'boolean',
  'single_select_is_any_of', 'single_select_is_none_of',
  'multiple_select_has', 'multiple_select_has_not',
  'link_row_has', 'link_row_has_not', 'link_row_contains', 'link_row_not_contains',
  'date_is', 'date_is_not',
  'date_is_before', 'date_is_on_or_before',
  'date_is_after', 'date_is_on_or_after',
]);

/** Is this stored date value one fixed day (`exact_date::YYYY-MM-DD`)? */
export function isExactDay(v) {
  return /^exact_date::\d{4}-\d{2}-\d{2}$/.test(String(v ?? ''));
}

export const DATE_VISIBILITY_SAFE_OPS = new Set([
  'date_is', 'date_is_not',
  'date_is_before', 'date_is_on_or_before',
  'date_is_after', 'date_is_on_or_after',
  'date_is_within',
]);

// T1073: the SECTION target's vocabulary. Deliberately a superset rather than a
// widening of the set above -- a record section's rule is answered on a saved
// row and its only server twin is the PDF renderer (server clock, authoritative
// there), while a form field's twin runs at submit and decides whether a value
// is stripped. Mirror of SECTION_VISIBILITY_OPS in backend/form_visibility.py;
// the two must be edited together or a condition the designer can build stops
// surviving normalize.
export const SECTION_VISIBILITY_SAFE_OPS = new Set([...VISIBILITY_SAFE_OPS, ...DATE_VISIBILITY_SAFE_OPS]);

function _visOps(withDates) {
  return withDates ? SECTION_VISIBILITY_SAFE_OPS : VISIBILITY_SAFE_OPS;
}

export function visibilitySafeOperators(uidt, withDates = false) {
  const safe = _visOps(withDates);
  const ops = getOperators(uidt).filter(o => safe.has(o.value));
  // A kind whose whole vocabulary is out (file, collaborators, ...) still needs a
  // usable control rather than an empty dropdown -- presence is always askable.
  return ops.length ? ops : OPERATORS.text.filter(o => o.value === 'empty' || o.value === 'not_empty');
}

// Paste is the one path that can put a foreign filter into a visibility rule, so
// it is also the one place a non-executable operator can enter. Prune rather than
// accept-and-forget, and hand back the count so the caller can SAY what it
// dropped (a condition that vanishes without a word is T924).
export function pruneToVisibilityOps(node, withDates = false) {
  const safe = _visOps(withDates);
  let dropped = 0;
  const walk = (n) => {
    const conds = [];
    for (const c of (n?.conditions || [])) {
      if (!c) continue;
      if (c.type === 'group') {
        const g = walk(c);
        if (g.conditions.length) conds.push({ ...c, ...g });
        continue;
      }
      if (c.operator && !safe.has(c.operator)) { dropped++; continue; }
      // T953: a form rule takes exact days only; "today" would not survive the save.
      if (!withDates && DATE_VISIBILITY_SAFE_OPS.has(c.operator) && !isExactDay(c.value)) { dropped++; continue; }
      conds.push(c);
    }
    return { logicalOperator: String(n?.logicalOperator || 'and').toLowerCase() === 'or' ? 'or' : 'and',
             conditions: conds };
  };
  return { tree: walk(node), dropped };
}
