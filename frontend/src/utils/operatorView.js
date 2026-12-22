// SPDX-License-Identifier: AGPL-3.0-or-later
// utils/operatorView.js -- T1833: the ONE place an Operator proposal becomes a
// filter the rest of the panel understands.
//
// The proposal (/api/ai/operator) carries its conditions as a bare list beside
// `logicalOperator`. Everything that consumes a filter -- the table's user
// filter state (useTableFilters), a saved set, a designer tab -- takes the
// envelope {logicalOperator, conditions}. OperatorPanel wrapped it by hand in
// its two save paths; "Show" (OperatorButton.applyView) did not, handed the
// table the bare array, and the next render read `.conditions.length` of an
// array: GlitchTip EDABLO-FRONTEND-2U, the whole widget gone on one click.
// Three hand-written copies of one shape, one of them wrong -- hence one helper.

import { DATE_SUB_OPTIONS, parseSubValue } from '../components/FilterControl/utils';

export function operatorViewFilters(view) {
  return {
    logicalOperator: view?.logicalOperator || 'and',
    conditions: Array.isArray(view?.conditions) ? view.conditions : [],
  };
}

/** A condition's value as the reader says it: "2026-12-24", "3 days ago", never the stored
 *  token ("exact_date::2026-12-24"). Anything that is not a date token stays as it is. */
export function operatorValueText(value) {
  if (typeof value !== 'string' || !value) return String(value ?? '');
  const [sub, extra] = parseSubValue(value);
  const o = DATE_SUB_OPTIONS.find((x) => x.value === sub);
  if (!o) return value;
  if (o.isExact) return extra;
  return o.needsN ? `${extra} ${o.label}` : o.label;
}
