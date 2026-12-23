// SPDX-License-Identifier: AGPL-3.0-or-later
// widgets/AlertBoard/alertModel.js -- T1311: does a value cross its threshold?
// DEPENDENCY-FREE so frontend/scripts/test_alert_model.cjs can run it headless.
export const OPS = [
  { value: 'gt', label: 'is more than' }, { value: 'gte', label: 'is at least' },
  { value: 'lt', label: 'is less than' }, { value: 'lte', label: 'is at most' },
  { value: 'eq', label: 'equals' }, { value: 'ne', label: 'is not' },
];
/** T2494: the rules with the list settings (columns, sort, ...) of ONE rule replaced. */
export const withRuleList = (rules, key, listTable) => (Array.isArray(rules) ? rules : []).map((r) => (r.key === key ? { ...r, listTable } : r));
/** T2549: what a rule says right now. Only a rule that HAS an answer may be quiet:
 *  no table = 'unset', a failed check = 'error', no answer yet = 'pending'. */
export function ruleState(rule, v) {
  if (!rule?.tableId) return 'unset';
  if (!v) return 'pending';
  if (v.error != null) return 'error';
  return fires(v.value, rule.op, rule.threshold) ? 'firing' : 'quiet';
}
/** T2549: the board's top line. 'quiet' needs an answer from every rule. */
export function boardSummary(states) {
  const n = (s) => states.filter((x) => x === s).length;
  const firing = n('firing'), unchecked = n('unset') + n('error');
  const kind = !states.length ? 'none' : firing ? 'firing' : unchecked ? 'unchecked' : n('pending') ? 'pending' : 'quiet';
  return { kind, firing, unchecked, total: states.length };
}
export function fires(value, op, threshold) {
  const v = Number(value), t = Number(threshold);
  if (!isFinite(v) || !isFinite(t)) return false;   // no number = no alarm (a missing value is not a breach)
  switch (op) {
    case 'gte': return v >= t;
    case 'lt': return v < t;
    case 'lte': return v <= t;
    case 'eq': return v === t;
    case 'ne': return v !== t;
    default: return v > t;   // 'gt' and anything unknown
  }
}
