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
const { resolveTokens, makeLookup, tokenRefs, SUPPORTED_FNS, FN_HELP, lastValueTokenEnd, addFnToLastValue } = new Function(code + NL +
  'return { resolveTokens, makeLookup, tokenRefs, SUPPORTED_FNS, FN_HELP, lastValueTokenEnd, addFnToLastValue };')();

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

// T2650: "Add function" belongs to the last token that shows a value, never to a tag of a condition.
eq('add function: plain text, last token', addFnToLastValue('{{a}} and {{b}}', 'upper'), '{{a}} and {{b | upper}}');
eq('add function: after a condition it skips {{end}}',
   addFnToLastValue('{{if a}}We bring {{b | join(" and ")}}.{{else}}They collect.{{end}}', 'upper'),
   '{{if a}}We bring {{b | join(" and ") | upper}}.{{else}}They collect.{{end}}');
eq('add function: skips {{else}} and a spaced {{ end }}', addFnToLastValue('{{if a}}{{b}}{{else}}x{{ end }}', 'count'), '{{if a}}{{b | count}}{{else}}x{{ end }}');
eq('add function: a value after the condition wins', addFnToLastValue('{{if a}}x{{end}} {{c}}', 'lower'), '{{if a}}x{{end}} {{c | lower}}');
eq('add function: only a condition, nothing to add to', [lastValueTokenEnd('{{if a}}x{{else}}y{{end}}'), addFnToLastValue('{{if a}}x{{else}}y{{end}}', 'upper')], [-1, '{{if a}}x{{else}}y{{end}}']);
eq('add function: no token at all', [lastValueTokenEnd('plain'), lastValueTokenEnd(null)], [-1, -1]);
eq('add function: a field called "end date" is a value', addFnToLastValue('{{end date}}', 'upper'), '{{end date | upper}}');
const cf = fs.readFileSync(path.join(ROOT, 'frontend/src/components/widgetConfig/CommonFields.jsx'), 'utf8');
eq('add function: the picker uses the shared rule, not the last }}', [cf.includes('addFnToLastValue(c.description'), /lastIndexOf\('\}\}'\)/.test(cf)], [true, false]);

// T2649: every place on screen that composes a text reads a value like the Text widget does. The Preview
// of the designer called resolveTokens without scalarText, so a location showed as its stored JSON there.
for (const f of ['frontend/src/widgets/Text/index.jsx', 'frontend/src/components/recordDesigner/WidgetInspector.jsx']) {
  const calls = fs.readFileSync(path.join(ROOT, f), 'utf8').split('\n').filter(l => l.includes('resolveTokens(') && !/^\s*(\/\/|import)/.test(l));
  eq(f + ': every resolveTokens call passes scalarText', calls.length > 0 && calls.every(l => l.includes('scalarText: cellText')), true);
}

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
