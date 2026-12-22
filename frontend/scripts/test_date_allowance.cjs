#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_date_allowance.cjs
 * Regression guard for T2266 -- the per-field "Date allowance" rule of the panel
 * date picker (utils/dateAllowance.js). Run: node frontend/scripts/test_date_allowance.cjs
 * Evaluates the REAL module source (pure, no imports). Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'utils', 'dateAllowance.js');
const code = fs.readFileSync(SRC, 'utf8').replace(/^export\s+/gm, '');
// eslint-disable-next-line no-new-func
const M = new Function(code + '\nreturn { DATE_ALLOWANCE_OPTIONS, DATE_ALLOWANCE_MODES, allowanceFromMeta, todayIso, dateRange, isBlockedIso, canCommitDate, blockedHint };')();

let pass = 0, fail = 0;
function check(name, cond, extra) {
  if (cond) { pass++; console.log('PASS  ' + name); }
  else { fail++; console.log('FAIL  ' + name + (extra !== undefined ? '   ' + JSON.stringify(extra) : '')); }
}
const J = x => JSON.stringify(x);
const rng = (mode, now, tz = null) => M.dateRange(mode, tz, now);

// 2026-11-23 10:00 local -- a fixed "now" so the test does not depend on the clock.
const NOW = new Date(2026, 10, 23, 10, 0, 0);
check('todayIso local', M.todayIso(null, NOW) === '2026-11-23', M.todayIso(null, NOW));

// -- ranges per mode ------------------------------------------------------------
check('absent -> no range', J(rng(undefined, NOW)) === J({ min: null, max: null }));
check("'' -> no range", J(rng('', NOW)) === J({ min: null, max: null }));
check('unknown mode -> no range', J(rng('yesterday', NOW)) === J({ min: null, max: null }));
check('legacy value is not a mode here', J(rng('block_today', NOW)) === J({ min: null, max: null }));
check('future -> from tomorrow', J(rng('future', NOW)) === J({ min: '2026-11-24', max: null }), rng('future', NOW));
check('today_future -> from today', J(rng('today_future', NOW)) === J({ min: '2026-11-23', max: null }));
check('today -> today only', J(rng('today', NOW)) === J({ min: '2026-11-23', max: '2026-11-23' }));
check('today_past -> until today', J(rng('today_past', NOW)) === J({ min: null, max: '2026-11-23' }));
check('past -> until yesterday', J(rng('past', NOW)) === J({ min: null, max: '2026-11-22' }), rng('past', NOW));

const EOY = new Date(2026, 11, 31, 23, 30, 0);
check('future across year end', rng('future', EOY).min === '2027-01-01', rng('future', EOY));
const NY = new Date(2027, 0, 1, 0, 30, 0);
check('past across year start', rng('past', NY).max === '2026-12-31', rng('past', NY));
const DST = new Date(2026, 9, 24, 12, 0, 0);   // day before the EU autumn clock change
check('future across DST', rng('future', DST).min === '2026-10-25');
const MAR1 = new Date(2028, 2, 1, 9, 0, 0);   // leap year
check('past on 1 March of a leap year', rng('past', MAR1).max === '2028-02-29', rng('past', MAR1));
// timezone: 23:30 UTC on 23.11 is already 24.11 in Warsaw
const LATE_UTC = new Date(Date.UTC(2026, 10, 23, 23, 30, 0));
check('todayIso in tz', M.todayIso('Europe/Warsaw', LATE_UTC) === '2026-11-24', M.todayIso('Europe/Warsaw', LATE_UTC));
check('today in tz', J(rng('today', LATE_UTC, 'Europe/Warsaw')) === J({ min: '2026-11-24', max: '2026-11-24' }));
check('bad tz falls back to local', /^\d{4}-\d{2}-\d{2}$/.test(M.todayIso('Not/AZone', NOW)));

// -- isBlockedIso per mode (22 = yesterday, 23 = today, 24 = tomorrow) -----------
const B = (mode, iso) => M.isBlockedIso(iso, rng(mode, NOW));
const row = mode => ['2026-11-22', '2026-11-23', '2026-11-24'].map(d => B(mode, d) ? 'x' : '.').join('');
check('future:       x x .', row('future') === 'xx.', row('future'));
check('today_future: x . .', row('today_future') === 'x..', row('today_future'));
check('today:        x . x', row('today') === 'x.x', row('today'));
check('today_past:   . . x', row('today_past') === '..x', row('today_past'));
check('past:         . x x', row('past') === '.xx', row('past'));
check('any date:     . . .', row('') === '...', row(''));
check('datetime value compared by date part', B('future', '2026-11-23T15:00') && !B('future', '2026-11-24T00:00'));
check('datetime past compared by date part', B('past', '2026-11-23T00:01') && !B('past', '2026-11-22T23:59'));
check('clear (empty) never blocked', !B('today', '') && !B('today', null));
check('null range never blocks', !M.isBlockedIso('1999-01-01', null));

// -- canCommitDate: new picks vs kept values -------------------------------------
const F = rng('future', NOW), P = rng('past', NOW);
check('future: new past pick refused', !M.canCommitDate('2026-11-19', F, ''));
check('future: past pick refused over a different past value', !M.canCommitDate('2026-11-19', F, '2026-11-20'));
check('future: existing past value may be kept', M.canCommitDate('2026-11-20', F, '2026-11-20'));
check('future: existing past datetime kept by date', M.canCommitDate('2026-11-20T09:00', F, '2026-11-20T08:00'));
check('future: future pick allowed', M.canCommitDate('2026-12-01', F, '2026-11-20'));
check('past: future pick refused', !M.canCommitDate('2026-12-01', P, ''));
check('past: existing future value may be kept', M.canCommitDate('2026-12-01', P, '2026-12-01'));
check('past: yesterday allowed', M.canCommitDate('2026-11-22', P, ''));
check('default field: anything allowed (regression)', M.canCommitDate('2020-01-01', rng(undefined, NOW), '') && M.canCommitDate('2099-01-01', rng(undefined, NOW), ''));

// -- legacy alias ----------------------------------------------------------------
check('alias: block_today -> future', M.allowanceFromMeta({ pastDates: 'block_today' }) === 'future');
check('alias: block -> today_future', M.allowanceFromMeta({ pastDates: 'block' }) === 'today_future');
check('new key wins over legacy', M.allowanceFromMeta({ pastDates: 'block', dateAllowance: 'past' }) === 'past');
check('unknown values -> any date', M.allowanceFromMeta({ pastDates: 'x', dateAllowance: 'y' }) === '');
check('no meta -> any date', M.allowanceFromMeta(null) === '' && M.allowanceFromMeta({}) === '');

// -- options ---------------------------------------------------------------------
check('options: any date is the default (empty value first)', M.DATE_ALLOWANCE_OPTIONS[0][0] === '');
check('options carry every mode, in order', M.DATE_ALLOWANCE_OPTIONS.slice(1).map(o => o[0]).join(',') === M.DATE_ALLOWANCE_MODES.join(','));
check('hint names the rule', M.blockedHint('past').includes('Past only'));

// -- the reader in utils/fieldMeta.js inlines the same alias map (import-free) ----
const fmSrc = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'fieldMeta.js'), 'utf8').replace(/^export\s+/gm, '');
// eslint-disable-next-line no-new-func
const applyFieldMeta = new Function(fmSrc + '\n; return applyFieldMeta;')();
for (const [fm, exp] of [[{ pastDates: 'block_today' }, 'future'], [{ pastDates: 'block' }, 'today_future'],
  [{ dateAllowance: 'today' }, 'today'], [{ dateAllowance: 'past', pastDates: 'block' }, 'past'], [{ pastDates: 'nope' }, undefined]]) {
  const got = applyFieldMeta({ id: 'field_1', uidt: 'Date' }, fm).dateAllowance;
  check('applyFieldMeta ' + J(fm) + ' -> ' + exp, got === exp && got === (M.allowanceFromMeta(fm) || undefined), got);
}

console.log('');
console.log((fail ? 'FAILED' : 'OK') + '  pass=' + pass + ' fail=' + fail);
process.exit(fail ? 1 : 0);
