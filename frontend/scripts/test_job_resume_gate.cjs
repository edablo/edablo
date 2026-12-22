#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* frontend/scripts/test_job_resume_gate.cjs -- T1116 S6.
 *
 * Two rules that are easy to write and easy to lose:
 *
 *  1. The failure collect is RATE-LIMITED. The global SSE stream retries every
 *     5s while the server is down, and every reconnect asks the same question;
 *     without a floor a five-minute outage ends in sixty identical requests.
 *  2. The MOUNT collect is not rate-limited. It runs once per page load and
 *     must never be skipped because a previous mount in the same tab happened
 *     to be recent -- that is what `force` is for, and dropping it would make
 *     a reload silently skip the report it exists to deliver.
 *
 * The gate is read out of the real source (no copy of the constant here), so a
 * change to the cooldown lands in this test instead of drifting past it.
 */
const fs = require('fs');
const path = require('path');

const SRC = path.join(__dirname, '..', 'src', 'state', 'jobWatcher.js');
const src = fs.readFileSync(SRC, 'utf8');

let failed = 0;
const check = (name, cond, detail) => {
  console.log((cond ? 'PASS  ' : 'FAIL  ') + name + (cond || detail === undefined ? '' : '  => ' + JSON.stringify(detail)));
  if (!cond) failed++;
};

// pull the pure function and its constant out of the module text
const cdMatch = src.match(/export const COLLECT_COOLDOWN_MS = ([^;]+);/);
check('the cooldown constant is exported from jobWatcher', !!cdMatch, src.slice(0, 80));
const COOLDOWN = cdMatch ? eval(cdMatch[1]) : null;                       // eslint-disable-line no-eval
check('the cooldown is a sane floor (>= 10s, <= 5min)', COOLDOWN >= 10000 && COOLDOWN <= 300000, COOLDOWN);

const fnMatch = src.match(/export function dueForCollect\([\s\S]*?\n\}/);
check('dueForCollect is exported', !!fnMatch);
// Evaluated in its own scope: the declaration and the reference cannot share
// one eval, or the const being assigned shadows the function being defined.
const dueForCollect = fnMatch
  ? new Function(fnMatch[0].replace('export function', 'function') + '; return dueForCollect;')()
  : null;

check('a first collect is always due', dueForCollect(0, 1000, COOLDOWN) === true);
check('a second collect inside the window is refused',
      dueForCollect(1000, 1000 + COOLDOWN - 1, COOLDOWN) === false);
check('a collect at exactly the window is allowed',
      dueForCollect(1000, 1000 + COOLDOWN, COOLDOWN) === true);
// Timestamps start at a real epoch, not at 0: `lastAt = 0` means "never
// collected" to the helper, so a simulation anchored at zero would count every
// reconnect and pass a broken cooldown. (It did, on the first draft.)
const T0 = 1_700_000_000_000;
const collectsDuring = (outageMs, everyMs) =>
  Array.from({ length: Math.ceil(outageMs / everyMs) }, (_, i) => T0 + i * everyMs)
    .reduce((acc, t) => {
      if (dueForCollect(acc.last, t, COOLDOWN)) { acc.n++; acc.last = t; }
      return acc;
    }, { n: 0, last: T0 - COOLDOWN }).n;
check('a five-minute outage reconnecting every 5s collects once per cooldown, not once per retry',
      collectsDuring(300000, 5000) === Math.ceil(300000 / COOLDOWN),
      { collected: collectsDuring(300000, 5000), retries: 60, cooldown: COOLDOWN });

// The mount path must bypass the floor.
check('resumeActiveJobs takes a force flag', /resumeActiveJobs\(t, \{ force = false \} = \{\}\)/.test(src));
check('force bypasses the cooldown', /if \(!force && !dueForCollect\(/.test(src));
// The subtle half, and the one that was wrong first time round: a forced
// (mount) collect must NOT start the clock, or the first reconnect after a
// page load is swallowed by the cooldown the mount just armed.
check('a forced collect does not arm the cooldown against the next reconnect',
      /if \(!force\) _lastCollectAt = now;/.test(src)
      && !/^\s*_lastCollectAt = now;\s*$/m.test(src.replace(/if \(!force\) _lastCollectAt = now;/, '')));

const layout = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'Layout.jsx'), 'utf8');
check('the mount collect is forced', /resumeActiveJobs\(_tJobs, \{ force: true \}\)/.test(layout));
check('the reconnect collect is NOT forced (it is the one being rate-limited)',
      /const again = \(\) => resumeActiveJobs\(_tJobs\);/.test(layout));
check('Layout subscribes to the connection-restored event',
      /addEventListener\(CONNECTION_RESTORED, again\)/.test(layout)
      && /removeEventListener\(CONNECTION_RESTORED, again\)/.test(layout));

const sse = fs.readFileSync(path.join(__dirname, '..', 'src', 'hooks', 'useAppSSE.js'), 'utf8');
check('the stream only announces a RE-connect, never the first one',
      /let hadDrop = false;/.test(sse) && /if \(hadDrop\) \{/.test(sse) && /hadDrop = true;/.test(sse));

console.log('');
if (failed) { console.log(`test_job_resume_gate: ${failed} FAILED`); process.exit(1); }
console.log('test_job_resume_gate: OK');
