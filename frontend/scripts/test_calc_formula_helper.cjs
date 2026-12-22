#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_calc_formula_helper.cjs
 * T2195: widgets/Calculator/formulaHelper.js -- the Calculator's formula helper bar.
 *  - insertToken builds "field('a') * (field('b') + 2)" from clicks alone, with spacing;
 *  - explainError maps every message it knows to an i18n key present in ALL locales;
 *  - each message it pattern-matches still exists in backend/formula_eval.py (the one
 *    parser), so a reworded server error cannot silently fall through to 'other';
 *  - the config panel wires the bar under the formula box.
 * Run: node frontend/scripts/test_calc_formula_helper.cjs
 */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

const ROOT = path.join(__dirname, '..', '..');
const SRC = path.join(__dirname, '..', 'src');
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8');

(async () => {
  const H = await import(pathToFileURL(path.join(SRC, 'widgets', 'Calculator', 'formulaHelper.js')).href);

  // 1. clicks -> formula
  let s = '', c = 0;
  const step = (tok, k) => { ({ text: s, caret: c } = H.insertToken(s, c, c, tok, k)); };
  step(H.fieldRef('a'), 'value'); step('*', 'op'); step('(', 'open'); step(H.fieldRef('b'), 'value');
  step('+', 'op'); step('2', 'digit'); step(')', 'close');
  ok('chips + buttons build a * (b + 2)', s === "field('a') * (field('b') + 2)", s);
  ok('caret ends after the last token', c === s.length, c);
  s = ''; c = 0; step('1', 'digit'); step('2', 'digit'); step('.', 'digit'); step('5', 'digit');
  ok('digits join into one number', s === '12.5', s);
  let r = H.insertToken("field('a')  field('b')", 10, 10, '+', 'op');
  ok('operator in the middle normalises the spaces', r.text === "field('a') + field('b')", r);
  r = H.insertToken('x', 0, 0, H.fieldRef('Price'), 'value');
  ok('operand before text keeps a gap', r.text === "field('Price') x", r);
  ok("quote in a label is escaped", H.fieldRef("It's") === "field('It\\'s')", H.fieldRef("It's"));
  s = ''; c = 0; step('round(', 'func'); step(H.fieldRef('a'), 'value'); step(',', 'comma'); step('2', 'digit'); step(')', 'close');
  ok('function with two arguments', s === "round(field('a'), 2)", s);

  // T2192: a condition from clicks alone, and the text a Tab-reached button replaces
  s = ''; c = 0; step('if(', 'func'); step(H.fieldRef('a'), 'value'); step('>=', 'op'); step('7', 'digit'); step(',', 'comma');
  step('1', 'digit'); step(',', 'comma'); step('0', 'digit'); step(')', 'close');
  ok('if() with a comparison', s === "if(field('a') >= 7, 1, 0)", s);
  r = H.insertToken('1 + 22', 4, 6, H.fieldRef('a'), 'value');
  ok('a selection is replaced', r.text === "1 + field('a')", r);
  ok('every sign has a glyph', [...H.OPERATORS, ...H.COMPARISONS].every(o => H.OP_GLYPH[o]));

  // 2. messages -> keys
  const cases = [
    ['Unknown field: c', 'unknownInput'], ['Unexpected name: a', 'bareName'], ['Unexpected name: zz', 'unknownWord'],
    ["Expected ')'", 'unclosed'], ['Unexpected character: %', 'badChar'], ['Unexpected trailing input', 'trailing'],
    ['Unexpected token', 'incomplete'], ["mod() isn't supported in preview yet", 'unsupported'],
    ['Not supported in the calculator', 'unsupported'], ['if() expects 3 arguments', 'arity'], ['round() expects 1-2 argument(s)', 'arity'], ['least() expects 1+ argument(s)', 'arity'], ['weird', 'other'],
  ];
  const keys = new Set(['extraClose', 'ok', 'syntax', 'insertInput', 'insertResult']);
  for (const [m, k] of cases) {
    const e = H.explainError(m, ['a', 'b']);
    ok('explain "' + m + '" -> ' + k, e.key === k, e);
    keys.add(k);
  }
  ok('bare input name suggests field()', H.explainError('Unexpected name: A', ['a']).values.ref === "field('a')");
  ok('division by zero is not a formula error', !H.isFormulaError('Division by zero') && H.isFormulaError('Unknown field: x'));
  ok('paren balance', H.parenBalance('(a + b') === 1 && H.parenBalance("a)") === -1 && H.parenBalance("concat('(', 1)") === 0);
  const smp = H.sampleInputs([{ key: 'a', label: 'Price', default: 0 }, { key: 'b', default: '' }, { key: 's', kind: 'select', options: [{ value: '3' }] }]);
  ok('sample row keyed like evalRow', smp.Price === 0 && smp.b === 1 && smp.s === 3, smp);

  // 3. every key in every locale
  for (const l of ['en', 'pl', 'de', 'es', 'it']) {
    const j = JSON.parse(read('frontend/src/i18n/locales/' + l + '/common.json'));
    const h = (j.calculator || {}).helper || {};
    const missing = [...keys].filter(k => typeof h[k] !== 'string' || !h[k])
      .concat(H.FUNCTIONS.filter(f => !(h.fn && typeof h.fn[f] === 'string' && h.fn[f])).map(f => 'fn.' + f));
    ok(l + ': every helper key translated', missing.length === 0, missing);
  }

  // 4. the server still says what we match
  const py = read('backend/formula_eval.py') + read('backend/router_calc.py');
  for (const frag of ['"Unknown field: "', '"Unexpected name: "', '"Expected \'"', '"Unexpected character: "',
    '"Unexpected trailing input"', '"Unexpected token"', "isn't supported", '"Not supported in the calculator"', '"Division by zero"', '() expects 3 arguments']) {
    ok('formula_eval still says ' + frag, py.includes(frag), frag);
  }
  const opLine = (py.match(/\(\?P<OP>[^\n]*/) || [''])[0];
  ok('the evaluator has no modulo (the bar must not offer one)', opLine.length > 0 && !opLine.includes('%'), opLine);

  // 5. wiring
  const cfg = read('frontend/src/widgets/Calculator/Config.jsx');
  ok('Config renders FormulaBar under the box', cfg.includes('<FormulaBar ') && cfg.includes('<FormulaBox '));
  ok('Config checks through /api/calc/eval', cfg.includes("'/api/calc/eval'"));
  ok('help entry calculator.syntax exists', read('frontend/src/help/registry.toolWidgets.js').includes("'calculator.syntax'"));

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error(e); process.exit(1); });
