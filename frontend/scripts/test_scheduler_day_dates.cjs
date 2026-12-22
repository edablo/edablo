#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2508: the Scheduler on plain date fields -- whole days, in the viewer's zone, also in the
 * weeks where the clock changes. Runs itself once per time zone (TZ is read at start). */
const path = require('path');
const { spawnSync } = require('child_process');
const ZONES = ['Europe/Warsaw', 'America/New_York', 'Asia/Tokyo'];
if (!process.env.T2508_ZONE) {
  const bad = ZONES.filter((TZ) => spawnSync(process.execPath, [__filename], { env: { ...process.env, TZ, T2508_ZONE: TZ }, stdio: 'inherit' }).status !== 0);
  console.log(bad.length ? 'failed in ' + bad.join(', ') : 'all zones passed, 0 failed');
  process.exit(bad.length ? 1 : 0);
}
const { loadModule } = require('./src_module.cjs');
const M = loadModule(path.join(__dirname, '..', 'src', 'widgets', 'Scheduler', 'dayDates.js'));
if (M.__error) { console.error(M.__error); process.exit(2); }
let failed = 0;
const ok = (n, c, d) => { if (!c) failed++; console.log((c ? 'PASS  ' : 'FAIL  ') + process.env.T2508_ZONE + ' ' + n + (c ? '' : '  -- ' + JSON.stringify(d))); };
const DAY = 86400000;
const date = { uidt: 'Date' }, timed = { uidt: 'Date', date_include_time: true }, dt = { uidt: 'DateTime' };
ok('a date without a time is a day field, one with a time is not', M.isDayField(date) && !M.isDayField(timed) && !M.isDayField(dt) && !M.isDayField(null));
const s = M.readStart('2026-12-22', date), e = M.readEnd('2026-12-24', date);
ok('22 to 24 is three days from local midnight', new Date(s).getHours() === 0 && new Date(s).getDate() === 22 && e - s === 3 * DAY, [s, e]);
ok('writing back gives the same two dates', M.writeStart(s, date) === '2026-12-22' && M.writeEnd(e, date) === '2026-12-24');
ok('an empty value stays no time', Number.isNaN(M.readStart(null, date)) && Number.isNaN(M.readEnd('', date)));
let dst = [];   // every day of a year, moved by a week in fixed 24 h steps, as a drag does it
for (let i = 0; i < 365; i++) {
  const d = new Date(2026, 0, 1 + i), t = new Date(2026, 0, 8 + i);
  const txt = (x) => x.getFullYear() + '-' + String(x.getMonth() + 1).padStart(2, '0') + '-' + String(x.getDate()).padStart(2, '0');
  if (M.writeStart(M.readStart(txt(d), date) + 7 * DAY, date) !== txt(t) || M.writeEnd(M.readEnd(txt(d), date) + 7 * DAY, date) !== txt(t)) dst.push(txt(d));
}
ok('a move by a week never slips a day when the clock changes', !dst.length, dst);
ok('with a time nothing changes', M.readStart('2026-12-22T10:00:00Z', dt) === Date.parse('2026-12-22T10:00:00Z') && M.writeEnd(Date.parse('2026-12-22T10:00:00Z'), dt) === '2026-12-22T10:00:00.000Z');
ok('a drag moves whole days on dates, 15 minutes on times', M.snapDelta(0.6 * DAY, date, dt) === DAY && M.snapDelta(900000, dt, dt) === 900000 && M.minStepMs(dt, date) === DAY && M.minStepMs(dt, null) === 900000);
process.exit(failed ? 1 : 0);
