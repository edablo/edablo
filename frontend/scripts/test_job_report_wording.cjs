#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_job_report_wording.cjs -- T1116 Verify 11, made permanent.
 *
 * The check this replaces cannot be clicked. Verify 11 asks for a PASTE made to
 * fail server-side so the failure toast can be read -- but a paste that fails
 * is refused at request time (422, no job at all), and a paste that is accepted
 * cannot be made to fail afterwards from the client: everything the grid can
 * send either validates or coerces. Measured while trying: text into a numeric
 * column is rejected before a job exists, 1e30 is accepted and stored.
 *
 * So the thing worth protecting is the WORDING, and that can be pinned forever
 * instead of clicked once. The bug it guards against is real and shipped: the
 * partial-failure message read `result.deleted`, a key only bulk-delete
 * produces, so a half-failed PASTE announced "Deleted undefined of 40 rows" for
 * a write that deleted nothing. Two rules came out of that fix:
 *
 *   1. counts come from ok_count -- the one counter every kind reports -- with
 *      result.deleted kept only as a fallback for jobs written by the older
 *      backend;
 *   2. the message is KIND-NEUTRAL in every locale. This channel is the only one
 *      a background failure has, and a channel that describes the wrong
 *      operation is one people learn to disbelieve.
 */
const fs = require('fs');
const path = require('path');

const SRC = fs.readFileSync(path.join(__dirname, '..', 'src', 'state', 'jobWatcher.js'), 'utf8');
const LOCALES = ['en', 'pl', 'de', 'es', 'it'];
let failed = 0;
const check = (name, cond, detail) => {
  console.log((cond ? 'PASS  ' : 'FAIL  ') + name + (cond || detail === undefined ? '' : '  => ' + JSON.stringify(detail)));
  if (!cond) failed++;
};

const partial = SRC.slice(SRC.indexOf("toast.jobPartial"), SRC.indexOf("toast.jobPartial") + 260);
check('the partial message counts with ok_count', /ok_count/.test(partial), partial.slice(0, 120));
check('result.deleted survives only as a fallback, never as the first choice',
      /ok_count\s*\?\?\s*job\.result\?\.deleted/.test(partial.replace(/\s+/g, ' ')), partial.slice(0, 160));
check('every non-done ending still produces a message',
      /status === 'cancelled'/.test(SRC) && /jobInterrupted/.test(SRC) && /jobUnknown/.test(SRC) && /jobFailed/.test(SRC));

// A cancelled job is the one silence that is correct: the user asked for it.
check('a cancelled job is deliberately NOT announced as a failure',
      /if \(job\.status === 'cancelled'\) \{[\s\S]{0,400}?return;/.test(SRC));

const KIND_WORDS = /(delet|usuw|usuni|gelösch|elimin|cancell|import|duplicat|dupliko|paste|wklej)/i;
for (const loc of LOCALES) {
  const t = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'src', 'i18n', 'locales', loc, 'table.json'), 'utf8')).toast || {};
  for (const key of ['jobPartial', 'jobInterrupted', 'jobUnknown']) {
    const s = t[key];
    check(`${loc}.${key} exists`, typeof s === 'string' && s.length > 0, s);
    check(`${loc}.${key} names no specific operation`, !KIND_WORDS.test(String(s || '')), s);
  }
  check(`${loc}.jobPartial carries both counts`,
        /\{\{done\}\}/.test(t.jobPartial || '') && /\{\{total\}\}/.test(t.jobPartial || ''), t.jobPartial);
  check(`${loc}.jobFailed passes the server's reason through`, /\{\{error\}\}/.test(t.jobFailed || ''), t.jobFailed);
}

console.log('');
if (failed) { console.log(`test_job_report_wording: ${failed} FAILED`); process.exit(1); }
console.log('test_job_report_wording: OK');
