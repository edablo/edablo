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
