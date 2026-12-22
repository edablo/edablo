#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_row_height_default.cjs
 * T1389: "no row height saved" has exactly ONE answer.
 *
 * The bug this guards was not a wrong value, it was FOUR values for one
 * question. constants.js seeded 0 (XS) into every new typeConfig, while
 * Table/index.jsx and TableGrid.jsx each defaulted their prop to 1 (S),
 * RawViewConfig painted 1 as the selected step, and two more sites fell back to
 * a bare 40 px -- a height no ladder step produces (30/52/74/96/140). So a
 * keyless view RENDERED at S, was DESCRIBED as S by the panel, was SIZED as
 * 40 px by the height calculator, and would have been SAVED as XS the moment
 * anyone touched the control. The maintainer's decision (2026-09-05): unset means XS.
 *
 * A value is easy to re-agree on; agreement is what rots. So this reads the
 * SOURCE and fails if a second answer appears anywhere, which is the only shape
 * of failure that matters here -- nobody will reintroduce this on purpose.
 *
 * Run: node frontend/scripts/test_row_height_default.cjs
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src');
const HELPERS = path.join(SRC, 'components', 'table', 'tableHelpers.jsx');
const fails = [];
const pass = [];

function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.(js|jsx)$/.test(e.name)) out.push(p);
  }
  return out;
}
const files = walk(SRC);
const rel = f => path.relative(path.join(__dirname, '..', '..'), f);

// 1. Exactly one definition, and it is XS.
const helpers = fs.readFileSync(HELPERS, 'utf8');
const def = helpers.match(/export const ROW_HEIGHT_DEFAULT\s*=\s*(\d+)/);
if (!def) fails.push('ROW_HEIGHT_DEFAULT is not defined in components/table/tableHelpers.jsx');
else if (def[1] !== '0') fails.push(`ROW_HEIGHT_DEFAULT is ${def[1]}, expected 0 (XS) -- the maintainer's decision, T1389`);
else pass.push('ROW_HEIGHT_DEFAULT = 0 (XS), defined once in tableHelpers');

const defs = files.filter(f => /export const ROW_HEIGHT_DEFAULT/.test(fs.readFileSync(f, 'utf8')));
if (defs.length !== 1) fails.push(`ROW_HEIGHT_DEFAULT is exported from ${defs.length} files: ${defs.map(rel).join(', ')}`);
else pass.push('exported from exactly one module');

// 2. Nobody answers the question with a literal. `rowHeight = 1`, `rowHeight ?? 1`
//    and friends are the drift itself; the helper's own prose is allowed to
//    describe the old shape, but not to reproduce its code.
const LITERAL = /\browHeight\s*(?:\?\?|=(?!=))\s*(\d+)/g;
for (const f of files) {
  if (f === HELPERS) continue;
  const src = fs.readFileSync(f, 'utf8');
  for (const m of src.matchAll(LITERAL)) {
    const line = src.slice(0, m.index).split('\n').length;
    const text = src.split('\n')[line - 1].trim();
    if (text.startsWith('//') || text.startsWith('*')) continue;   // narration, not code
    fails.push(`${rel(f)}:${line} answers "no row height" with a literal: ${m[0]}  ->  use ROW_HEIGHT_DEFAULT`);
  }
}
if (!fails.some(x => x.includes('literal'))) pass.push('no file answers with a numeric literal');

// 3. And nobody answers it in PIXELS. This is the half that hid one layer down:
//    a px fallback is invisible to a grep for rowHeight, and 40 is not on the
//    ladder at all, so it could never match what any control offers.
const PX = /PX_MAP\[[^\]]*\]\s*\?\?\s*(\d+)/g;
for (const f of files) {
  const src = fs.readFileSync(f, 'utf8');
  for (const m of src.matchAll(PX)) {
    const line = src.slice(0, m.index).split('\n').length;
    fails.push(`${rel(f)}:${line} falls back to a bare ${m[1]}px: ${m[0]}  ->  use rowHeightPx()`);
  }
}
if (!fails.some(x => x.includes('px'))) pass.push('no px-literal fallback survives');

// 4. The SEED agrees with the resolver. These are two files that must say the
//    same thing and have no mechanical link, which is how they drifted before.
const consts = fs.readFileSync(path.join(SRC, 'constants.js'), 'utf8');
const seed = consts.match(/^\s*rowHeight:\s*(\d+)/m);
if (!seed) fails.push('constants.js no longer seeds rowHeight -- if that is deliberate, this test needs rewriting');
else if (def && seed[1] !== def[1]) fails.push(`constants.js seeds ${seed[1]} but ROW_HEIGHT_DEFAULT is ${def[1]} -- the drift is back`);
else pass.push(`constants.js seed (${seed && seed[1]}) agrees with ROW_HEIGHT_DEFAULT`);

for (const p of pass) console.log('PASS  ' + p);
for (const f of fails) console.log('FAIL  ' + f);
console.log();
if (fails.length) { console.log(`FAIL: ${fails.length} problem(s)`); process.exit(1); }
console.log('PASS: one answer to "no row height saved"');
