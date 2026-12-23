#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_chart_progress.cjs
 * The progress bar's arithmetic -- T2169.
 * Run: node frontend/scripts/test_chart_progress.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from src/widgets/Chart/progressModel.js. The paper
 * twin, backend/pdf_progress.py, is pinned by backend/scripts/test_pdf_progress.py
 * on THE SAME fixtures and the same expected numbers -- the two files are the
 * only place screen and paper can disagree, so both are held to one answer.
 *
 * What is pinned: roles (done counts in A and B, total in B, skip in neither and
 * not drawn), "40 of 47" from the maintainer's control data, the role flip of Verify step 3
 * (A drops by exactly that status, B unchanged), the list mode with "done" first
 * in every row, and the "most left to do first" order.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'widgets/Chart/progressModel.js'), 'utf8');
const code = src.replace(/export (function|const)/g, '$1');
const { buildProgress, progressLabel, roleOf, roleFor, barTone } = new Function(
  code + NL + 'return { buildProgress, progressLabel, roleOf, roleFor, barTone };')();

let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) { pass += 1; console.log('  ok  ' + name); }
  else { fail += 1; console.log('FAIL  ' + name + (extra !== undefined ? '  => ' + JSON.stringify(extra) : '')); }
}

// R16, 2026-11-10: Zrealizowane 40, Zamowione 4, Ofertowanie 1, Nowe 2, Anulowane 3.
const SINGLE = {
  categories: ['Nowe', 'Ofertowanie', 'Zamowione', 'Zrealizowane', 'Anulowane'],
  categoryKeys: [1, 2, 3, 4, 5],
  categoryColors: ['#aaaaaa', '#ffbb00', '#3366ff', '#22aa55', '#999999'],
  series: [{ name: 'Count', key: null, axis: 'left', data: [2, 1, 4, 40, 3] }],
  meta: { grouped: false },
};
const ROLES = { Zrealizowane: 'done', Anulowane: 'skip' };

console.log('== single bar ==');
let m = buildProgress(SINGLE, { roles: ROLES });
check('one bar', m.bars.length === 1 && m.grouped === false);
check('A = 40, B = 47', m.bars[0].done === 40 && m.bars[0].total === 47, m.bars[0]);
check('label "40 of 47"', progressLabel(40, 47, 'count') === '40 of 47');
check('percent rounds', progressLabel(40, 47, 'percent') === '85%');
check('none is empty', progressLabel(40, 47, 'none') === '');
check('0 of 0 does not divide by zero', progressLabel(0, 0, 'percent') === '0%' && progressLabel(0, 0, 'count') === '0 of 0');
check('skipped status: no segment', !m.bars[0].segments.some((s) => s.name === 'Anulowane'));
check('skipped status: no legend entry', !m.legend.some((s) => s.name === 'Anulowane'));
check('segments keep the server (option) order',
  m.bars[0].segments.map((s) => s.name).join(',') === 'Nowe,Ofertowanie,Zamowione,Zrealizowane');
check('segment colour = option chip when not overridden', m.bars[0].segments[3].color === '#22aa55');
check('designer colour wins over the chip',
  buildProgress(SINGLE, { roles: ROLES, colors: { Nowe: '#000000' } }).bars[0].segments[0].color === '#000000');
check('legend carries the count', m.legend.find((l) => l.name === 'Zrealizowane').value === 40);
check('segment keeps the category key (drill)', m.bars[0].segments[3].key === 4);

console.log('== Verify step 3: done -> total moves A only ==');
const m2 = buildProgress(SINGLE, { roles: { Anulowane: 'skip' } });
check('A drops by exactly 40', m.bars[0].done - m2.bars[0].done === 40, m2.bars[0]);
check('B unchanged', m2.bars[0].total === m.bars[0].total);
check('unknown role reads as total', roleOf({ X: 'nonsense' }, 'X') === 'total');

console.log('== list of bars ==');
const LIST = {
  categories: ['Alfa', 'Beta', 'Gamma'],
  categoryKeys: [10, 20, 30],
  series: [
    { name: 'Nowe', key: 1, axis: 'left', color: '#aaaaaa', data: [5, 0, 1] },
    { name: 'Zrealizowane', key: 4, axis: 'left', color: '#22aa55', data: [1, 6, 0] },
    { name: 'Anulowane', key: 5, axis: 'left', color: '#999999', data: [9, 9, 9] },
  ],
  meta: { grouped: true },
};
m = buildProgress(LIST, { roles: ROLES });
check('one bar per category', m.bars.length === 3 && m.grouped === true);
check('Alfa 1 of 6', m.bars[0].done === 1 && m.bars[0].total === 6, m.bars[0]);
check('Beta fully done: 6 of 6', m.bars[1].done === 6 && m.bars[1].total === 6);
check('Gamma nothing done: 0 of 1', m.bars[2].done === 0 && m.bars[2].total === 1);
check('done segment first in a row', m.bars[0].segments[0].name === 'Zrealizowane');
check('empty segments are not drawn', m.bars[1].segments.length === 1 && m.bars[2].segments.length === 1);
check('sum of B = all rows except skipped', m.bars.reduce((a, b) => a + b.total, 0) === 13);
check('legend sums a series across bars', m.legend.find((l) => l.name === 'Nowe').value === 6);
const r = buildProgress(LIST, { roles: ROLES, sort: 'remaining' });
check('"most left to do" first', r.bars.map((b) => b.label).join(',') === 'Alfa,Gamma,Beta', r.bars.map((b) => b.label));
check('second axis series is ignored',
  buildProgress({ ...LIST, series: [...LIST.series, { name: 'y2', axis: 'right', data: [100, 100, 100] }] }, { roles: ROLES }).bars[0].total === 6);

console.log('== bar tone: pale chip colours fill a bar (same table as test_pdf_progress.py) ==');
check('barTone #d0f6dc -> #32d866', barTone('#d0f6dc') === '#32d866', barTone('#d0f6dc'));
check('barTone #f5f5f5 -> #adadad', barTone('#f5f5f5') === '#adadad', barTone('#f5f5f5'));
check('barTone #fffbf0 -> #ffbe0a', barTone('#fffbf0') === '#ffbe0a', barTone('#fffbf0'));
check('barTone #f0f4fc -> #3369d6', barTone('#f0f4fc') === '#3369d6', barTone('#f0f4fc'));
check('barTone #22aa55 -> #22aa55', barTone('#22aa55') === '#22aa55', barTone('#22aa55'));
check('pale option chip is toned in the model', buildProgress({ ...SINGLE, categoryColors: ['#d0f6dc'] }, {}).bars[0].segments[0].color === '#32d866');

console.log('== number status field (T2217): done value + two colours ==');
// "Elementy BOM" on a project card: the status is a number 0..100, 100 = done.
const NUM = {
  categories: ['0', '50', '100', '100.0'], categoryKeys: [1, 2, 3, 4],
  series: [{ name: 'Count', key: null, axis: 'left', data: [5, 3, 700, 72] }],
  meta: { grouped: false },
};
const NUMOPTS = { doneValue: 100, doneColor: '#00aa00', otherColor: '#cccccc' };
m = buildProgress(NUM, NUMOPTS);
check('100 and 100.0 both read as done: 772 of 780', m.bars[0].done === 772 && m.bars[0].total === 780, m.bars[0]);
check('done segments take the done colour', m.bars[0].segments.filter((s) => s.role === 'done').every((s) => s.color === '#00aa00'));
check('every other segment takes the other colour', m.bars[0].segments.filter((s) => s.role !== 'done').every((s) => s.color === '#cccccc'));
// T2556: the setup shows 100 in the empty box; the bar used to answer 0 %.
check('no done value: 100, as the empty box says', buildProgress(NUM, {}).bars[0].done === 772 && buildProgress(NUM, { doneValue: '' }).bars[0].done === 772);
check('an option of a select called "100" is not done by its name',
  buildProgress({ ...NUM, categoryColors: ['#aaaaaa', '#aaaaaa', '#aaaaaa', '#aaaaaa'] }, {}).bars[0].done === 0);
check('no done value, one bar per group: the same', buildProgress({ categories: ['A'], series: [{ name: '100', data: [4] }, { name: '20', data: [6] }], meta: { grouped: true } }, {}).bars[0].done === 4);
check('blank done value matches nothing (not 0)', roleFor(null, '0', '') === 'total' && roleFor(null, '0', null) === 'total');
check('done value 0 is a real threshold', roleFor(null, '0', 0) === 'done');
check('a non-numeric status name never matches', roleFor(null, 'Gotowe', 100) === 'total' && roleFor(null, '', 0) === 'total');
check('an explicit role wins over the done value', roleFor({ '100': 'skip' }, '100', 100) === 'skip');
check('the old roles workaround still works', buildProgress(NUM, { roles: { '100': 'done' } }).bars[0].done === 700);
check('a colour picked for one status wins over the done colour',
  buildProgress(NUM, { ...NUMOPTS, colors: { '100': '#111111' } }).bars[0].segments.find((s) => s.name === '100').color === '#111111');
check('without the new keys the colours are the old ones (chip, then palette)',
  buildProgress(SINGLE, { roles: ROLES }).bars[0].segments[3].color === '#22aa55');
check('list mode follows the same rules',
  buildProgress({ categories: ['A'], categoryKeys: [1], series: [{ name: '100', axis: 'left', data: [4] }, { name: '20', axis: 'left', data: [6] }], meta: { grouped: true } }, NUMOPTS)
    .bars[0].done === 4);

console.log('== degenerate input ==');
check('null data', buildProgress(null, {}).bars.length === 1);
check('no series', buildProgress({ categories: ['a'], series: [], meta: {} }, {}).bars[0].total === 0);

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
