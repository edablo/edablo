#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_chip_palette_single_source.cjs (T1492)
 *
 * The Baserow option palette has ONE home, and the merge that gave it one went
 * in the right direction.
 *
 * The second half is the point. Before T1492 the same table of colour names
 * lived in three files, and the audit called it duplication. It was worse:
 * `CellExpandPopover.jsx` carried 32 of the canon's 41 pairs. Nothing
 * CONFLICTED -- the nine were simply absent, the lookup fell through to a grey
 * fallback, and so a brown or yellow option showed its real colour in the grid
 * cell and turned grey the moment you expanded that same cell. Nobody reported
 * it because seeing it needs an option in one of nine specific colours AND
 * expanding that particular cell.
 *
 * So "there is one map" is the WEAK assertion: it passes just as happily if the
 * merge had gone the other way and cut the canon down to 32 keys. This file
 * therefore pins the nine keys BY VALUE. A test whose control cannot fail in
 * the interesting direction is not a control.
 *
 *     node frontend/scripts/test_chip_palette_single_source.cjs
 */
'use strict';
const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
const SRC = path.join(ROOT, 'frontend', 'src');
const CANON = path.join(SRC, 'utils', 'chipColors.js');

let passed = 0, failed = 0;
const ok = (label, cond, extra) => {
  if (cond) { passed++; console.log('PASS  ' + label); }
  else { failed++; console.log('FAIL  ' + label + (extra ? '\n      => ' + extra : '')); }
};

function walk(dir, out = []) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (e.name === 'node_modules' || e.name.startsWith('.')) continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) walk(p, out);
    else if (/\.jsx?$/.test(e.name)) out.push(p);
  }
  return out;
}

/** name -> hex pairs written literally in a file. */
function pairsIn(src) {
  const out = {};
  const re = /'([a-z-]+)'\s*:\s*'(#[0-9a-fA-F]{6})'/g;
  let m; while ((m = re.exec(src))) out[m[1]] = m[2].toLowerCase();
  return out;
}

const canonSrc = fs.readFileSync(CANON, 'utf8');
const canon = pairsIn(canonSrc);

// ------------------------------------------------------------- one home only
// The signature is a pair that only a Baserow palette copy would contain.
const carriers = walk(SRC).filter(f => {
  const s = fs.readFileSync(f, 'utf8');
  return /'light-blue'\s*:\s*'#f0f4fc'/i.test(s);
});
ok('exactly one module defines the Baserow option palette',
   carriers.length === 1 && path.resolve(carriers[0]) === path.resolve(CANON),
   carriers.map(f => path.relative(ROOT, f)).join(', '));

// --------------------------------------------- the merge went the RIGHT way
// These nine are what CellExpandPopover was missing. Pinned BY VALUE so a
// "merge" that trimmed the canon to match the smaller copy fails here.
const RESTORED = {
  'light-brown': '#f5e6dc', 'brown': '#f5ceb0', 'dark-brown': '#f5c098', 'darker-brown': '#f5a96e',
  'light-yellow': '#fffbf0', 'yellow': '#ffe9b4', 'dark-yellow': '#ffdd8f', 'darker-yellow': '#ffd269',
  'darker-gray': '#b5b5b7',
};
for (const [k, hex] of Object.entries(RESTORED)) {
  ok(`the canon still has '${k}' = ${hex} (one of the nine the popover lacked)`,
     canon[k] === hex, 'got ' + (canon[k] ?? 'MISSING'));
}
ok('the canon carries the full 41-colour table, not the 32-colour subset',
   Object.keys(canon).length === 41, Object.keys(canon).length + ' keys');

// ------------------------------------------------- the consumers ask for it
// Both consumers take their colours from the canon; they differ in WHICH
// reading, and T1595 is why that is now a per-file answer rather than a rule.
//
//   CellExpandPopover  DIMMED (brToHex). The maintainer's decision 2026-09-08, after
//                      being shown both versions: the expanded cell must be the
//                      same colour as the grid cell it expands, and the grid has
//                      mixed with white since brToHex existed. Until then this
//                      test asserted the OPPOSITE -- and the assertion held, in
//                      good faith, for exactly the property that was wrong. That
//                      is worth a line: a guard pinning a colour reading pins a
//                      DECISION, so when the decision changes the guard is part
//                      of the change, not an obstacle to it.
//   SelectPill         RAW. Not in T1595's scope and deliberately left: a filter
//                      pill is a swatch in a chooser, not a data chip carrying a
//                      label over its own background, so the legibility argument
//                      that decided the popover does not reach it. If "dimmed
//                      everywhere" is later read as covering this too, that is a
//                      decision to take on purpose -- see T1595.
//
// Comment lines are stripped before the code check -- both files EXPLAIN their
// choice in prose, and a check that reads its own explanation as a violation is
// the same mistake in miniature (it caught the author on this test's first run).
const READING = {
  'components/CellExpandPopover.jsx': 'dimmed',
  'components/FilterControl/SelectPill.jsx': 'raw',
};
for (const [rel, reading] of Object.entries(READING)) {
  const s = fs.readFileSync(path.join(SRC, rel), 'utf8');
  ok(`${rel} imports the palette instead of restating it`,
     /import\s*\{[^}]*\b(?:BR_HEX|brToHex)\b[^}]*\}\s*from\s*'[^']*chipColors'/.test(s));
  const code = s.split('\n').filter(l => !l.trim().startsWith('//')).join('\n');
  if (reading === 'dimmed') {
    ok(`${rel} uses the pastel helper, so a chip is one colour in cell and popover`,
       /\bbrToHex\s*\(/.test(code) && !/\bBR_HEX\s*\[/.test(code));
  } else {
    ok(`${rel} uses the RAW map, not the pastel dimming helper`,
       !/\bbrToHex\s*\(/.test(code));
  }
}

// ----------------------------------------------------- no hand-drawn switches
const drawn = walk(SRC).filter(f => /w-8 h-4 rounded-full|width: 28, height: 16/.test(fs.readFileSync(f, 'utf8')));
ok('no file draws its own on/off switch beside PanelPrimitives.Toggle',
   drawn.length === 0, drawn.map(f => path.relative(ROOT, f)).join(', '));

// CONTROL for the line above: the primitive it should be using must exist and
// still accept the two props those five copies needed. Without this, deleting
// Toggle entirely would also make the assertion pass.
const prim = fs.readFileSync(path.join(SRC, 'components', 'widgetConfig', 'PanelPrimitives.jsx'), 'utf8');
ok('CONTROL: Toggle exists and takes the title/disabled the copies needed',
   /export function Toggle\(\{[^}]*\btitle\b[^}]*\bdisabled\b[^}]*\}\)/.test(prim));

console.log('\n' + passed + ' passed, ' + failed + ' failed');
process.exit(failed ? 1 : 0);
