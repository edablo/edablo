// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_scheduler_copyweek.cjs (T1539)
 *
 * "Copy week" creates rows. Every assertion here is a way the payload could be
 * wrong while the button still looks like it worked -- a block copied to the
 * wrong resource, a drag preview turned into a real booking, an Unassigned block
 * silently dropped. None of those raise anything; they just put the wrong week
 * on the board, and the dispatcher finds out from a person who showed up.
 *
 * Real function from source, with its real date helpers (src_module.cjs).
 */
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

let pass = 0, fail = 0;
function ok(label, cond, detail) {
  if (cond) { pass++; console.log('PASS  ' + label); }
  else { fail++; console.log('FAIL  ' + label + (detail !== undefined ? '  -- ' + detail : '')); }
}

const { requireExport } = require('./src_module.cjs');
const MODULE = path.join(SRC, 'widgets/Scheduler/copyWeek.js');
const weekCopyPayloads = requireExport(MODULE, 'weekCopyPayloads');
const WEEK_MS = requireExport(MODULE, 'WEEK_MS');

const T0 = Date.UTC(2026, 5, 8, 9, 0, 0);      // Mon 08:00 UTC
const T1 = Date.UTC(2026, 5, 8, 12, 0, 0);
const iso = ms => new Date(ms).toISOString();
const F = { startTitle: 'Start', endTitle: 'End', resTitle: 'Tech', labelTitle: 'Job' };

ok('the week is exactly seven days', WEEK_MS === 7 * 24 * 3600 * 1000);

const one = weekCopyPayloads([{ start: T0, end: T1, key: 'Marek', label: 'Service' }], F);
ok('start and end both move by one week, nothing else drifts',
   one.length === 1 && one[0].Start === iso(T0 + WEEK_MS) && one[0].End === iso(T1 + WEEK_MS),
   JSON.stringify(one[0]));
ok('the label rides along', one[0].Job === 'Service');
ok('a single-select resource is copied as its plain value', one[0].Tech === 'Marek');

const link = weekCopyPayloads([{ start: T0, end: T1, key: '42' }], { ...F, isLink: true });
ok('a LINK resource is copied as [id], not as the key string',
   Array.isArray(link[0].Tech) && link[0].Tech.length === 1 && link[0].Tech[0] === 42,
   JSON.stringify(link[0].Tech));

// Unassigned is a lane, not a missing value: dropping it would quietly lose the
// backlog of unplanned work, which is the half a dispatcher most wants carried.
const unSel = weekCopyPayloads([{ start: T0, end: T1, key: '__un__' }], { ...F, unassignedKey: '__un__' });
ok('an Unassigned block is COPIED, with a null resource on a select board',
   unSel.length === 1 && unSel[0].Tech === null, JSON.stringify(unSel[0]));
const unLink = weekCopyPayloads([{ start: T0, end: T1, key: '__un__' }],
                                { ...F, isLink: true, unassignedKey: '__un__' });
ok('...and with an EMPTY LIST on a link board (not null, which link_row rejects)',
   Array.isArray(unLink[0].Tech) && unLink[0].Tech.length === 0, JSON.stringify(unLink[0].Tech));

const drag = weekCopyPayloads([{ start: T0, end: T1, key: 'Marek', preview: true },
                               { start: T0, end: T1, key: 'Anna' }], F);
ok('a block mid-DRAG is not copied -- it is not a booking yet',
   drag.length === 1 && drag[0].Tech === 'Anna', JSON.stringify(drag));

const noEnd = weekCopyPayloads([{ start: T0, end: T1, key: 'Marek' }],
                               { startTitle: 'Start', resTitle: 'Tech' });
ok('a board with no end field writes no End key at all, rather than null',
   !('End' in noEnd[0]) && noEnd[0].Start === iso(T0 + WEEK_MS), JSON.stringify(noEnd[0]));

const blank = weekCopyPayloads([{ start: T0, end: T1, key: 'Marek', label: '' }], F);
ok('an empty label is omitted, not written as an empty string',
   !('Job' in blank[0]), JSON.stringify(blank[0]));

ok('an empty window yields no payloads (the caller shows a toast, not a request)',
   weekCopyPayloads([], F).length === 0);

// T2508: Start and End without a time: dates seven days on, and the end is the LAST day.
const day = { uidt: 'Date' };
const local = (d) => new Date(2026, 5, d).getTime();
const dates = weekCopyPayloads([{ start: local(8), end: local(11), key: 'Marek' }], { ...F, startF: day, endF: day });
ok('plain dates are written as dates, a week later', dates[0].Start === '2026-06-15' && dates[0].End === '2026-06-17', JSON.stringify(dates[0]));

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
