#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stat_multi_formula.cjs
 * T2375: the formula preview of a multi-source Stat tile (widgets/StatTile/multiFormula.js).
 *  - it works where code from strings is forbidden, as on the page (GlitchTip 365);
 *  - it answers like _safe_formula_eval in backend/router_stat.py, including x / 0 = 0;
 *  - the settings panel uses it, and ESLint refuses eval / new Function in src.
 * Run: node frontend/scripts/test_stat_multi_formula.cjs
 */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

let fail = 0;
const ok = (label, cond, extra) => { if (!cond) fail++; console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };
const FE = path.join(__dirname, '..');

(async () => {
  const { evalFormula } = await import(pathToFileURL(path.join(FE, 'src/widgets/StatTile/multiFormula.js')).href);
  // What the CSP does in the browser: any code built from a string throws.
  const realFunction = globalThis.Function;
  globalThis.Function = () => { throw new EvalError('blocked by CSP'); };
  const P = { A: 10, B: 4, C: -5, D: 0 }, K = Object.keys(P);
  const good = [['A - B', 6], ['a - b', 6], ['A + B * 2', 18], ['(A + B) * 2', 28], ['A - B - 1', 5], ['A / B / 5', 0.5],
    ['A - C', 15], ['A--C', 5], ['-A + B', -6], ['-(A - B)', -6], ['A * -B', -40], ['A / D', 0], ['.5 * A', 5], ['1. + 1', 2], ['2E2 + A', 210], ['  A  ', 10], ['100', 100]];
  for (const [f, want] of good) { const r = evalFormula(f, P, K); ok(`${JSON.stringify(f)} = ${want}`, r && Math.abs(r.value - want) < 1e-9, r); }
  for (const f of ['A +', '* A', 'A B', '2A', '(A', 'A)', '()', 'A ** B', 'A // B', 'A % B', 'E', 'AB', 'A,B', 'A.x', 'alert(1)']) {
    const r = evalFormula(f, P, K); ok(`${JSON.stringify(f)} is not valid`, r && r.error === true, r);
  }
  ok('empty formula shows nothing', evalFormula('  ', P, K) === null);
  ok('a source still loading shows nothing', evalFormula('A + B', { A: 1 }, ['A', 'B']) === null);
  globalThis.Function = realFunction;

  const panel = fs.readFileSync(path.join(FE, 'src/widgets/StatTile/MultiAggConfig.jsx'), 'utf8');
  ok('the settings panel uses this parser', /import \{ evalFormula \} from '\.\/multiFormula'/.test(panel) && /evalFormula\(raw, partials, keys\)/.test(panel));
  const rules = fs.readFileSync(path.join(FE, 'eslint.config.js'), 'utf8');
  ok('ESLint refuses code from strings', ['no-eval', 'no-new-func', 'no-implied-eval'].every((r) => rules.includes(`'${r}': 'error'`)));
  console.log(fail ? `\n${fail} FAILED` : '\nALL PASS');
  process.exit(fail ? 1 : 0);
})();
