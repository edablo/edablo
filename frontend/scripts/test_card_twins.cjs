#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_card_twins.cjs
 * T1487: one `cardDefOf`, one `hhmm` -- and the merge must not have moved a
 * default. Run: node frontend/scripts/test_card_twins.cjs   (plain node)
 *
 * Two twins were merged, and merging twins is where defaults drift silently:
 * the LevelsTree copy defaulted `slot2Fields` to [] where printState used null,
 * passed `lines` through raw where printState normalised it, and carried a
 * `photoHeight` the other lacked. None of those differences is visible at the
 * call site -- they only show up in MiniatureCard, one screen away.
 *
 * So the assertions below are about the CONSUMER'S predicates, not about the
 * shape: MiniatureCard asks `Array.isArray(x) && x.length > 0` and reads
 * `def.photoHeight ?? 128`, which is why null and [] are the same picture and
 * why absent and null are the same height. The functions are pulled out of the
 * real sources, not retyped.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

// --- the real functions, lifted from source -------------------------------
const printSrc = read('utils/printState.js');
const cardCode = printSrc.slice(printSrc.indexOf('export function cardDefOf'))
  .split('\n}')[0].replace('export function', 'function') + '\n}';
const { cardDefOf } = new Function(cardCode + '\n; return { cardDefOf };')();

const timeSrc = read('utils/timeOfDay.js');
const hhmmCode = timeSrc.slice(timeSrc.indexOf('export function hhmm'))
  .split('\n}')[0].replace('export function', 'function') + '\n}';
const { hhmm } = new Function(hhmmCode + '\n; return { hhmm };')();

// --- there is exactly ONE of each now -------------------------------------
const defs = [];
for (const rel of ['utils/printState.js', 'widgets/ListView/LevelsTree.jsx']) {
  if (/(^|\n)\s*(export )?(const|function) cardDefOf\b/.test(read(rel))) defs.push(rel);
}
ok('cardDefOf is defined in exactly one place', defs.length === 1, defs);
const hhmmDefs = [];
for (const rel of ['utils/timeOfDay.js', 'widgets/Timer/index.jsx', 'widgets/Scheduler/index.jsx']) {
  if (/(^|\n)\s*(export )?(const|function) hhmm\b/.test(read(rel))) hhmmDefs.push(rel);
}
ok('hhmm is defined in exactly one place', hhmmDefs.length === 1, hhmmDefs);
ok('both widgets import it instead',
   /timeOfDay/.test(read('widgets/Timer/index.jsx')) && /timeOfDay/.test(read('widgets/Scheduler/index.jsx')));

// The third lookalike stays separate ON PURPOSE: hhmmLocal is fixed 24h because
// it round-trips through isoFromHhmm when someone types "09:15".
const model = read('widgets/Timer/timerModel.js');
ok('hhmmLocal was NOT swallowed by the merge (different concept)',
   /export function hhmmLocal/.test(model) && /getHours\(\)/.test(model));
ok('and it is still what isoFromHhmm round-trips with',
   /export function isoFromHhmm/.test(model));

// --- the defaults the merge could have moved ------------------------------
const hasV2 = (d) => d.slot1FieldId != null || (Array.isArray(d.slot2Fields) && d.slot2Fields.length > 0);
const legacyLines = (d) => Array.isArray(d.lines) && d.lines.length;

ok('CONTROL: slot2Fields null and [] read the same to the consumer',
   hasV2(cardDefOf({ slot2Fields: null })) === hasV2({ slot2Fields: [] }));
ok('a real slot2Fields list still switches the card to v2',
   hasV2(cardDefOf({ slot2Fields: [{ fieldId: 'field_1' }] })) === true);
ok('CONTROL: a non-array `lines` reads the same as null',
   !legacyLines(cardDefOf({ lines: 'nonsense' })) && !legacyLines(cardDefOf({})));
ok('a real lines array still survives', legacyLines(cardDefOf({ lines: [{ size: 'main' }] })) === 1);
ok('photoHeight now travels (it was the reason for the twin)',
   cardDefOf({ photoHeight: 220 }).photoHeight === 220);
ok('CONTROL: absent photoHeight falls back exactly as before',
   (cardDefOf({}).photoHeight ?? 128) === 128);
ok('photoSide default unchanged', cardDefOf({}).photoSide === 'left');

// --- hhmm takes what BOTH callers had ------------------------------------
const iso = '2026-09-07T09:15:00.000Z';
ok('an ISO string works (the Timer caller)', /\d/.test(hhmm(iso)));
ok('epoch milliseconds work (the Scheduler caller)', /\d/.test(hhmm(Date.parse(iso))));
ok('both spellings of the same instant agree', hhmm(iso) === hhmm(Date.parse(iso)));
ok('rubbish yields empty string, not "Invalid Date"', hhmm('not-a-date') === '');
ok('...which is the ONE behaviour change: Scheduler used to render "Invalid Date"',
   String(new Date('not-a-date')) === 'Invalid Date' && hhmm('not-a-date') === '');

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
