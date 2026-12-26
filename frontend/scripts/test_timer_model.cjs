#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_timer_model.cjs -- T1304 regression guard for widgets/Timer/timerModel.js.
 * Extracts the REAL functions from source. Run: node frontend/scripts/test_timer_model.cjs */
const fs = require('fs'); const path = require('path'); const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'widgets/Timer/timerModel.js'), 'utf8');
const { fmtElapsed, fmtSpan, spanSeconds, durationValue, totalSeconds, groupEntries, personOf, hhmmLocal, isoFromHhmm } = new Function(src.replace(/export function/g, 'function') + NL +
  'return { fmtElapsed, fmtSpan, spanSeconds, durationValue, totalSeconds, groupEntries, personOf, hhmmLocal, isoFromHhmm };')();
let pass = 0, fail = 0; const J = x => JSON.stringify(x);
function eq(label, got, exp) { const ok = J(got) === J(exp); ok ? pass++ : fail++; console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp))); }
eq('elapsed under an hour', fmtElapsed(65), '1:05');
eq('elapsed over an hour', fmtElapsed(3725), '1:02:05');
eq('elapsed negative clamps', fmtElapsed(-5), '0:00');
eq('span < 1 min', fmtSpan(20), '< 1 min');
eq('span minutes', fmtSpan(1500), '25 min');
eq('span hours', fmtSpan(7500), '2 h 05 min');
eq('span whole hours', fmtSpan(7200), '2 h');
eq('spanSeconds', spanSeconds('2026-09-02T08:00:00Z', '2026-09-02T09:30:00Z'), 5400);
eq('spanSeconds open entry -> null', spanSeconds('2026-09-02T08:00:00Z', null), null);
eq('spanSeconds end before start -> null', spanSeconds('2026-09-02T09:00:00Z', '2026-09-02T08:00:00Z'), null);
eq('spanSeconds garbage -> null', spanSeconds('x', 'y'), null);
eq('Duration column gets seconds', durationValue(5400, 'Duration', 'hours'), 5400);
eq('Number column in minutes', durationValue(5400, 'Number', 'minutes'), 90);
eq('Number column in hours, 2 decimals', durationValue(5400, 'Number', 'hours'), 1.5);
eq('Number column rounds minutes', durationValue(89, 'Number', 'minutes'), 1);
const t0 = Date.parse('2026-09-02T10:00:00Z');
eq('total = finished + running', totalSeconds([{ seconds: 600 }, { seconds: null }], '2026-09-02T09:50:00Z', t0), 1200);
eq('total without a running entry', totalSeconds([{ seconds: 600 }], null, t0), 600);

// --- T1377: several stretches of one task collapse into one row --------------
const E = (id, note, link, seconds, end) => ({ id, note, link, seconds, end: end === undefined ? 'x' : end, label: note || link || ('#' + id) });
const g1 = groupEntries([E(1, 'czyszczenie', 'Auto C5', 600), E(2, 'lakier', 'Auto C5', 300), E(3, 'czyszczenie', 'Auto C5', 900)]);
eq('same note+link collapse into one group', g1.length, 2);
eq('group sums its members, gaps excluded', g1[0].seconds, 1500);
eq('group keeps first-seen order', g1.map(g => g.label), ['czyszczenie', 'lakier']);
eq('group keeps every member row', g1[0].items.length, 2);
eq('same note, different project = two tasks', groupEntries([E(1, 'czyszczenie', 'Auto C5', 60), E(2, 'czyszczenie', 'Bus T4', 60)]).length, 2);
eq('a group carrying an open stretch says so', groupEntries([E(1, 'a', '', 0, null)])[0].open, true);
eq('nameless entries never merge with each other', groupEntries([E(1, '', '', 60), E(2, '', '', 60)]).length, 2);
eq('a null span does not poison the sum', groupEntries([E(1, 'a', '', null, null), E(2, 'a', '', 120)])[0].seconds, 120);
// T2628: with a person field the same task of two people is two lines, never one sum
const P = (id, who, sec) => ({ ...E(id, 'czyszczenie', 'Auto C5', sec), personKey: who });
const two = groupEntries([P(1, '7', 60), P(2, '8', 120), P(3, '7', 30)]);
eq('two people, one task = two groups', two.map(g => g.items.map(e => e.id)), [[1, 3], [2]]);
eq('each with its own time', two.map(g => g.seconds), [90, 120]);
eq('an entry without a person is not joined with one that has it', groupEntries([P(1, '7', 60), P(2, '', 60)]).length, 2);
eq('the keys of the groups differ', new Set(two.map(g => g.key)).size, 2);
eq('a link names the person', personOf([{ id: 7, value: 'Ann' }]), { personKey: '7', who: 'Ann' });
eq('a user field, too', personOf([{ id: 9, name: 'Ben' }]), { personKey: '9', who: 'Ben' });
eq('no field, no person', personOf(null), { personKey: '', who: '' });
eq('grouping nothing yields nothing', groupEntries(null), []);

// --- T1377: inline time editing ---------------------------------------------
const noon = new Date(2026, 8, 4, 12, 0, 0, 0).toISOString();
eq('hhmmLocal round-trips through isoFromHhmm', hhmmLocal(isoFromHhmm('09:15', noon)), '09:15');
eq('isoFromHhmm keeps the entry day', new Date(isoFromHhmm('09:15', noon)).getDate(), 4);
eq('isoFromHhmm drops seconds', new Date(isoFromHhmm('09:15', noon)).getSeconds(), 0);
eq('isoFromHhmm accepts a single-digit hour', hhmmLocal(isoFromHhmm('9:05', noon)), '09:05');
eq('isoFromHhmm rejects 25:00', isoFromHhmm('25:00', noon), null);
eq('isoFromHhmm rejects 10:75', isoFromHhmm('10:75', noon), null);
eq('isoFromHhmm rejects rubbish', isoFromHhmm('later', noon), null);
eq('isoFromHhmm rejects an empty box', isoFromHhmm('', noon), null);
eq('hhmmLocal of an unreadable instant', hhmmLocal('nope'), '');

console.log(NL + pass + ' passed, ' + fail + ' failed'); process.exit(fail ? 1 : 0);
