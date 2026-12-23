#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_alert_model.cjs -- T1311 regression guard for widgets/AlertBoard/alertModel.js. */
const fs = require('fs'); const path = require('path'); const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/AlertBoard/alertModel.js'), 'utf8');
const { fires, OPS, withRuleList, ruleState, boardSummary } = new Function(src.replace(/export function/g, 'function').replace(/export const/g, 'const') + NL + 'return { fires, OPS, withRuleList, ruleState, boardSummary };')();
let pass = 0, fail = 0; const J = x => JSON.stringify(x);
function eq(label, got, exp) { const ok = J(got) === J(exp); ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp))); }
eq('gt fires above', fires(5, 'gt', 3), true);
eq('gt quiet at equal', fires(3, 'gt', 3), false);
eq('gte fires at equal', fires(3, 'gte', 3), true);
eq('lt fires below', fires(1, 'lt', 3), true);
eq('lte quiet above', fires(4, 'lte', 3), false);
eq('eq', fires(3, 'eq', 3), true);
eq('ne', fires(2, 'ne', 3), true);
eq('unknown op behaves as gt', fires(5, 'weird', 3), true);
eq('null value never fires', fires(null, 'gt', 0), false);
eq('string numbers are numbers', fires('12', 'gte', '10'), true);
eq('six operators offered', OPS.length, 6);
eq('a list setting lands on its own rule only', withRuleList([{ key: 'a' }, { key: 'b', op: 'gt' }], 'b', { sort: 1 }), [{ key: 'a' }, { key: 'b', op: 'gt', listTable: { sort: 1 } }]);
eq('no rules, nothing to patch', withRuleList(undefined, 'b', {}), []);
// T2549: a rule that checks nothing must not say that all is well
const R = { tableId: '5', op: 'gt', threshold: 0 };
eq('no table is not quiet', ruleState({ ...R, tableId: '' }, undefined), 'unset');
eq('no table, even with an old answer', ruleState({ ...R, tableId: '' }, { value: 0, error: null }), 'unset');
eq('no answer yet is not quiet', ruleState(R, undefined), 'pending');
eq('a failed check is not quiet', ruleState(R, { value: null, error: 'x' }), 'error');
eq('an answer within the limit is quiet', ruleState(R, { value: 0, error: null }), 'quiet');
eq('an answer over the limit fires', ruleState(R, { value: 3, error: null }), 'firing');
eq('one rule without a table: not all quiet', boardSummary(['quiet', 'unset']), { kind: 'unchecked', firing: 0, unchecked: 1, total: 2 });
eq('a failed rule: not all quiet', boardSummary(['error']).kind, 'unchecked');
eq('a firing rule leads', boardSummary(['unset', 'firing']).kind, 'firing');
eq('all answered and within limits: quiet', boardSummary(['quiet', 'quiet']).kind, 'quiet');
eq('no rules', boardSummary([]).kind, 'none');
{ const w = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/AlertBoard/index.jsx'), 'utf8');
  eq('the board draws from ruleState and boardSummary', /ruleState\(r, v\)/.test(w) && /boardSummary\(items\.map/.test(w), true); }
console.log(NL + pass + ' passed, ' + fail + ' failed'); process.exit(fail ? 1 : 0);
