#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_categorical_dark_text.cjs
 * T954: text written in a categorical colour reads no worse on a dark surface than before the muted tone.
 * Run: node frontend/scripts/test_categorical_dark_text.cjs
 * Uses the REAL categoricalColors.js / statValue.js and the REAL dark surfaces of index.css. For all 20 hues, on
 * every dark surface, plain and on the tints the app draws (tile and pill 13 %, calendar day 16 %):
 *   contrast(new text on the new tint) >= contrast(stored colour on its own tint).
 * Also: light mode and custom colours are untouched. Prints the numbers.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (f) => fs.readFileSync(path.join(SRC, f), 'utf8');
const strip = (s) => s.replace(/^[ \t]*import[^\n]*\n/gm, '').replace(/export (function|const)/g, '$1');
const { HUES, categoricalText, statRuleInk } = new Function(strip(read('utils/numberFormat.js')) + '\n' + strip(read('utils/categoricalColors.js'))
  + '\n' + strip(read('widgets/StatTile/statValue.js')) + '\nreturn { HUES, categoricalText, statRuleInk };')();

let pass = 0, fail = 0;
const ok = (what, cond, got) => { if (cond) pass++; else { fail++; console.log('FAIL ' + what + ' -> ' + JSON.stringify(got)); } };
const rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const lum = (c) => c.map((v) => v / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
const cr = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const over = (f, a, b) => f.map((v, i) => v * a + b[i] * (1 - a));

const surfaces = [...new Set([...read('index.css').matchAll(/html\.dark(?:\[data-tone="\w+"\])? \{([^}]*)\}/g)]
  .flatMap((m) => [...m[1].matchAll(/--(?:canvas|surface|surface-2|popover):\s*(#[0-9a-f]{6})/gi)].map((x) => x[1])))];
ok('index.css: the dark surfaces are found', surfaces.length >= 8, surfaces);
ok('20 hues', HUES.length === 20, HUES.length);

for (const [name, stored, drawn] of HUES) {
  const text = categoricalText(stored, true);
  ok(name + ': a stored and a newly picked colour give one text shade', text === categoricalText(drawn, true) && text === statRuleInk(drawn, true), text);
  ok(name + ': light mode keeps the drawn colour', categoricalText(stored, false) === drawn, categoricalText(stored, false));
  for (const s of surfaces) for (const a of [0, 0x22 / 255, 0.16]) {
    const now = cr(rgb(text), over(rgb(drawn), a, rgb(s))), was = cr(rgb(stored), over(rgb(stored), a, rgb(s)));
    ok(`${name} on ${s}, tint ${a.toFixed(2)}`, now >= was, [was.toFixed(2), now.toFixed(2)]);
  }
}
ok('a custom colour passes through', categoricalText('#123456', true) === '#123456' && statRuleInk('#123456', true) === '#123456', categoricalText('#123456', true));
ok('brand orange passes through', categoricalText('#f47c20', true) === '#f47c20', categoricalText('#f47c20', true));
ok('no colour stays no colour', categoricalText(null, true) === null, categoricalText(null, true));

const base = rgb('#1b1b1d'), row = (f) => HUES.map(([, s, d]) => f(rgb(s), rgb(d), rgb(categoricalText(s, true))));
const line = (what, v) => console.log(`${what}: lowest ${Math.min(...v).toFixed(2)}, under 4.5: ${v.filter((x) => x < 4.5).length} of 20`);
const tint = (c) => over(c, 0x22 / 255, base);
line('tile, stored colour (before the tone)', row((s) => cr(s, tint(s))));
line('tile, muted tone as text            ', row((s, d) => cr(d, tint(d))));
line('tile, dark text shade (now)         ', row((s, d, t) => cr(t, tint(d))));
console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
