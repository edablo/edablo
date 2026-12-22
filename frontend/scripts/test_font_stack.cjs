#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_font_stack.cjs
 * T1453: ONE Inter stack, and it covers every weight the app asks for.
 * Run: node frontend/scripts/test_font_stack.cjs
 *
 * Two failure modes, and neither announces itself in the browser:
 *  - a second stack creeps back (an `@fontsource/...` import), and the page silently
 *    pays for both. That is how this started: the imports predate T967's self-hosted
 *    system, nothing ever broke, and the only symptom was 7 font files instead of 3.
 *  - the self-hosted face stops covering a weight the UI uses. Nothing errors -- the
 *    browser synthesises or falls back, and the page just looks slightly wrong. So the
 *    weight RANGE is asserted against the registry, not merely the face's presence.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const CSS = fs.readFileSync(path.join(SRC, 'index.css'), 'utf8');
const REGISTRY = JSON.parse(fs.readFileSync(path.join(SRC, 'theme', 'fonts.json'), 'utf8'));
// T1606: one reporter, and one rule -- truncate the ENTRY, never the COUNT.
// The copy that stood here cut `extra` at 240 characters, and `extra` is where a
// rule puts its LIST of violations: fourteen findings printed as four and a half,
// with nothing to say the rest existed.
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

// 1. no second stack anywhere -- matched on an IMPORT, never on prose, so the comment
//    explaining the removal cannot itself trip the assertion it guards.
const jsFiles = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.(jsx?|css)$/.test(e.name)) jsFiles.push(p);
  }
})(SRC);
const importers = jsFiles.filter(f =>
  /(?:^|\n)\s*import\s+[^\n;]*['"]@fontsource[^\n]*/.test(fs.readFileSync(f, 'utf8')) ||
  /@import\s+['"]@fontsource/.test(fs.readFileSync(f, 'utf8')));
ok('nothing imports a second font stack', importers.length === 0,
   importers.map(f => path.relative(SRC, f)).join(', '));

// 2. Inter is in the registry and self-hosted for both ranges the system uses
const inter = REGISTRY.find(f => f.family === 'Inter' || f.id === 'inter');
ok('Inter is in the font registry', !!inter, REGISTRY.map(f => f.id).join(','));
const faces = CSS.match(/@font-face\s*{[^}]*font-family:\s*'Inter'[^}]*}/g) || [];
ok('index.css carries the self-hosted Inter faces', faces.length >= 2, faces.length);
ok('one face per range: latin AND latin-ext',
   faces.some(f => /inter-latin\.woff2/.test(f)) && faces.some(f => /inter-latin-ext\.woff2/.test(f)),
   faces.join(' | ').slice(0, 200));

// 3. the range actually covers what the UI asks for. The removed imports were
//    300/400/500/600; a face narrower than that would drop a weight in silence.
const [lo, hi] = (inter && inter.weight) || [];
ok('the registry declares a weight RANGE for Inter, not a single weight',
   typeof lo === 'number' && typeof hi === 'number' && hi > lo, inter && inter.weight);
ok('that range covers 300-600, the weights the old imports supplied',
   lo <= 300 && hi >= 600, `${lo}-${hi}`);
faces.forEach((f, i) => {
  const m = f.match(/font-weight:\s*(\d+)\s+(\d+)/);
  ok(`face ${i + 1} is declared over the same range as the registry`,
     !!m && Number(m[1]) <= 300 && Number(m[2]) >= 600, m ? m[0] : f.slice(0, 90));
});

// 4. the self-hosted files the CSS points at exist in public/
['inter-latin.woff2', 'inter-latin-ext.woff2'].forEach(name => {
  ok(`${name} is present in public/fonts`,
     fs.existsSync(path.join(SRC, '..', 'public', 'fonts', name)), name);
});

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
