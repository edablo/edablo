// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_operator_apply.cjs -- T1833 (GlitchTip EDABLO-FRONTEND-2U).
// The AI Operator's "Show" handed the table's user-filter state a BARE conditions
// array; useTableFilters then read `.conditions.length` of it and the widget died.
// Pure node, house style: the REAL helper and the REAL FilterControl code are
// loaded from source (stripped of import/export), nothing is re-implemented here.
'use strict';
const fs = require('fs');
const path = require('path');

function load(rel) {
  let s = fs.readFileSync(path.join(__dirname, rel), 'utf8');
  s = s.replace(/^\s*import\s+[\s\S]*?\s+from\s+'[^']*';\s*$/gm, '');
  s = s.replace(/^\s*export\s*\{[^}]*\}\s*from\s*'[^']*';?\s*$/gm, '');
  s = s.replace(/^\s*export\s*\{[^}]*\}\s*;?\s*$/gm, '');
  s = s.replace(/^export\s+(default\s+)?/gm, '');
  return s;
}
function loadDir(rel) {
  const d = path.join(__dirname, rel);
  return fs.readdirSync(d).filter(f => f.endsWith('.js')).sort()
    .map(f => load(path.join(rel, f))).join('\n');
}

const { operatorViewFilters, toWhereString } = new Function(
  loadDir('../src/components/FilterControl') + '\n' + load('../src/utils/operatorView.js')
  + '\nreturn { operatorViewFilters, toWhereString };')();

let pass = 0, fail = 0;
const ok = (name, cond, detail) => {
  if (cond) { pass++; console.log('PASS ', name); }
  else { fail++; console.log('FAIL ', name, detail === undefined ? '' : '-- ' + JSON.stringify(detail)); }
};

// The proposal as /api/ai/operator returns it: conditions BESIDE logicalOperator.
const view = {
  logicalOperator: 'or',
  conditions: [{ id: 'c1', type: 'condition', field: 'field_1', fieldUidt: 'SingleLineText',
                 operator: 'contains', value: 'abc' }],
  sort: [], group: [],
};

const env = operatorViewFilters(view);
ok('envelope carries a conditions ARRAY (what useTableFilters reads .length of)',
   Array.isArray(env.conditions) && env.conditions.length === 1, env);
ok('envelope keeps the proposal logicalOperator', env.logicalOperator === 'or', env);
ok('envelope is not the bare array (the 2U crash shape)', !Array.isArray(env), env);
ok('missing logicalOperator defaults to and', operatorViewFilters({ conditions: [] }).logicalOperator === 'and');
ok('no conditions -> empty list, never undefined', Array.isArray(operatorViewFilters({}).conditions)
   && Array.isArray(operatorViewFilters(null).conditions));

// The envelope must be something the filter layer can actually turn into a WHERE string.
const where = toWhereString(env);
ok('toWhereString(envelope) is a non-empty string', typeof where === 'string' && where.length > 0, where);
ok('it names the condition field', where.includes('field_1'), where);

// Control: the OLD call shape. The array has no .conditions -- exactly what crashed.
ok('control: a bare array has no .conditions (proves the test can see the bug)',
   view.conditions.conditions === undefined);

// Source guard: nobody hands setUserConditions a bare `.conditions` list again.
const src = path.join(__dirname, '../src');
const offenders = [];
(function walk(d) {
  for (const f of fs.readdirSync(d)) {
    const p = path.join(d, f);
    if (fs.statSync(p).isDirectory()) { walk(p); continue; }
    if (!/\.(jsx?|tsx?)$/.test(f)) continue;
    const t = fs.readFileSync(p, 'utf8');
    if (/setUserConditions\??\.?\(\s*[\w.?]*\.conditions\s*\)/.test(t)) offenders.push(path.relative(src, p));
  }
})(src);
ok('no setUserConditions(<x>.conditions) anywhere in src', offenders.length === 0, offenders);
const btn = fs.readFileSync(path.join(src, 'components/table/OperatorButton.jsx'), 'utf8');
ok('OperatorButton "Show" goes through operatorViewFilters', /setUserConditions\?\.\(operatorViewFilters\(view\)\)/.test(btn));

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
