#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_alert_model.cjs -- T1311 regression guard for widgets/AlertBoard/alertModel.js. */
const fs = require('fs'); const path = require('path'); const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/AlertBoard/alertModel.js'), 'utf8');
const { fires, OPS, withRuleList } = new Function(src.replace(/export function/g, 'function').replace(/export const/g, 'const') + NL + 'return { fires, OPS, withRuleList };')();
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
console.log(NL + pass + ' passed, ' + fail + ' failed'); process.exit(fail ? 1 : 0);
