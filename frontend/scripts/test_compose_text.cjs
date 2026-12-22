#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_compose_text.cjs — T1317: the JS half of the token
// parity guard. Evals the REAL utils/composeText.js (import-free by design,
// like levelsChain.js) and runs every case in backend/scripts/
// compose_text_fixtures.json -- the same file test_compose_text.py runs
// against backend/compose_text.py. One fixture, two runtimes: a rule that
// drifts on one side goes red here or there, never silently.
//
// Also asserts the two SUPPORTED_FNS lists are identical (edablo-dev-65's
// point): a function added to the frontend alone would otherwise resolve on
// screen and vanish in the PDF, which is exactly the failure T1317 exists to
// prevent.
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const ROOT = path.join(__dirname, '..', '..');

const src = fs.readFileSync(path.join(ROOT, 'frontend/src/utils/composeText.js'), 'utf8');
const code = src.replace(/export function/g, 'function').replace(/export const/g, 'const');
const { resolveTokens, makeLookup, tokenRefs, SUPPORTED_FNS, FN_HELP } = new Function(code + NL +
  'return { resolveTokens, makeLookup, tokenRefs, SUPPORTED_FNS, FN_HELP };')();

const FX = JSON.parse(fs.readFileSync(path.join(ROOT, 'backend/scripts/compose_text_fixtures.json'), 'utf8'));

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + (ok ? '' : '  => ' + J(got) + '   expected ' + J(exp)));
}

// T1326: stand-in formatters declared by the fixture (see its _readme).
const mkFmt = (spec) => spec.startsWith('prefix:') ? (x => spec.slice(7) + String(x))
  : spec === 'dmy_dot' ? (x => { const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(x)); return m ? `${m[3]}.${m[2]}.${m[1]}` : String(x); })
  : (x => String(x));
const fmts = Object.fromEntries(Object.entries(FX.formats || {}).map(([t, spec]) => [t, mkFmt(spec)]));
const lookup = makeLookup(FX.record, FX.idToTitle, fmts);
for (const c of FX.cases) eq(c.label, resolveTokens(c.in, lookup), c.out);
for (const r of FX.refs)  eq('tokenRefs ' + J(r.in), tokenRefs(r.in), r.out);

// The Python side's list, read straight from the module source so the two
// cannot be edited apart without one harness noticing.
const py = fs.readFileSync(path.join(ROOT, 'backend/compose_text.py'), 'utf8');
const m = /SUPPORTED_FNS\s*=\s*\[([^\]]*)\]/.exec(py);
const pyFns = m ? m[1].split(',').map(s => s.trim().replace(/^["']|["']$/g, '')).filter(Boolean) : null;
eq('SUPPORTED_FNS identical on both sides', SUPPORTED_FNS, pyFns);
// T1329: every function has its one-line help, and no help entry names a function that does not exist.
eq('FN_HELP keys == SUPPORTED_FNS', Object.keys(FN_HELP), SUPPORTED_FNS);

// JS-only: the escape hook wraps substituted values, never the static copy.
const esc = s => s.replace(/([\\`*~])/g, '\\$1');
eq('escape hook: value escaped, copy untouched',
   resolveTokens('*{{x}}*', makeLookup({ x: 'R12*06' }, {}), { escape: esc }), '*R12\\*06*');
// JS-only: the scalarText hook sees scalars only (objects are already reduced).
eq('scalarText hook applies to every element\'s scalar (a chip\'s value too)',
   resolveTokens('{{x}} {{y}}', makeLookup({ x: 'a', y: { value: 'b' } }, {}), { scalarText: s => '<' + s + '>' }), '<a> <b>');

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
