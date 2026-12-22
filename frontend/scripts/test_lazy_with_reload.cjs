#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_lazy_with_reload.cjs
 * Regression guard for the stale-chunk backstop — T1138.
 * Run: node frontend/scripts/test_lazy_with_reload.cjs   (plain node, no framework)
 *
 * Extracts the REAL lazyWithReload from src/utils/lazyWithReload.js (imports
 * stripped, the three dependencies injected) so this tracks the actual code.
 *
 * Why a headless test and not just the browser step in the ticket's Verify: once the
 * deploy scripts carry the previous build's assets forward (S1), the old chunk
 * RESOLVES and the recovery path never runs — so clicking through the panel proves
 * the fix and leaves the backstop itself unobserved. Making it observable in a
 * browser means deleting a live chunk out of the serving tree, which breaks that
 * widget for every parallel session that touches it. The loop guard is pure logic,
 * so it is pinned here instead, deterministically and at zero blast radius.
 *
 * Asserts:
 *   - a healthy chunk passes straight through, with nothing reported and no reload;
 *   - a chunk that RESOLVES WITHOUT A DEFAULT is treated as a failure — this is the
 *     exact shape of GlitchTip issue 102, and the shape a plain .catch() misses;
 *   - a rejected import is treated as a failure too;
 *   - an import that resolves to `undefined` (main.jsx took the preload error) is a
 *     WARNING "stale chunk" with its own fingerprint and still recovers; a module
 *     without a default stays an error (T2293);
 *   - the failure promise NEVER SETTLES on the reload path (the blurred overlay owns
 *     the screen; a settled rejection would flash an error card first);
 *   - ONE reload, never a loop: a second failure inside the 60 s window rethrows to
 *     the error boundary instead of reloading again;
 *   - the window EXPIRES: a failure long after the stamp earns its own reload, so a
 *     second deploy minutes later is still recovered;
 *   - the error reaches GlitchTip on BOTH branches, before either is taken — a
 *     recovery that silenced the signal would make "no new events" mean nothing;
 *   - unavailable sessionStorage fails OPEN (still recovers) rather than closed.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const raw = fs.readFileSync(path.join(SRC, 'utils/lazyWithReload.js'), 'utf8');
const code = raw
  .split(NL)
  .filter(ln => !/^\s*import\s/.test(ln))
  .join(NL)
  .replace(/export default function/, 'function');

// The dependencies arrive as parameters, so the extracted source is untouched and
// `sessionStorage` (a global in the browser) is shadowed by the fake below.
const build = new Function(
  'lazy', 'versionStatus', 'Sentry', 'sessionStorage',
  code + NL + 'return lazyWithReload;'
);

let pass = 0, fail = 0;
function ok(label, cond) {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label);
}

// Reading a report that was never filed must FAIL the assertion, not crash the run.
// A regression here (dropping the resolved-module check) leaves `captured` empty, and
// indexing it directly aborted the process mid-suite -- every later assertion silently
// never ran, so the report said less the more broken the code was.
function tagsOf(state, i) {
  const rec = state.captured[i];
  return (rec && rec.opt && rec.opt.tags) || {};
}

// A harness whose clock and storage we control, so "60 seconds later" is a number
// and not a sleep.
function harness({ storageAt = null, storageThrows = false } = {}) {
  const state = { forced: 0, captured: [], stored: storageAt };
  const store = {
    getItem() { if (storageThrows) throw new Error('storage disabled'); return state.stored; },
    setItem(_k, v) { if (storageThrows) throw new Error('storage disabled'); state.stored = v; },
  };
  const make = build(
    fn => fn,                                   // React.lazy -> hand back the thunk
    { markForced() { state.forced++; } },
    { captureException(err, opt) { state.captured.push({ err, opt }); } },
    store
  );
  return { state, make };
}

// Did the promise settle at all? A never-settling promise is the intended shape of
// the reload path, so "still pending" is an assertion, not a timeout bug.
function settledWithin(p, ms) {
  const marker = Symbol('pending');
  return Promise.race([
    p.then(v => ({ how: 'resolved', v }), e => ({ how: 'rejected', e })),
    new Promise(r => setTimeout(() => r(marker), ms)),
  ]).then(x => (x === marker ? { how: 'pending' } : x));
}

const NOW = () => Date.now();

async function main() {
  // ---- healthy chunk -------------------------------------------------------
  {
    const { state, make } = harness();
    const mod = { default: function C() {} };
    const r = await settledWithin(make(() => Promise.resolve(mod), 'ok')(), 50);
    ok('healthy chunk resolves to the module', r.how === 'resolved' && r.v === mod);
    ok('healthy chunk reports nothing', state.captured.length === 0);
    ok('healthy chunk does not reload', state.forced === 0);
  }

  // ---- resolved without a default (GlitchTip issue 102) ---------------------
  {
    const { state, make } = harness();
    const r = await settledWithin(make(() => Promise.resolve({}), 'pivot')(), 50);
    ok('no-default chunk never settles (overlay owns the screen)', r.how === 'pending');
    ok('no-default chunk triggers exactly one reload', state.forced === 1);
    ok('no-default chunk is reported', state.captured.length === 1);
    ok('report is tagged as a recovery', tagsOf(state, 0).chunk_recovery === 'reload');
    ok('report carries the chunk label', tagsOf(state, 0).chunk === 'pivot');
    ok('reload is stamped for the loop guard', Number(state.stored) > 0);
  }

  // ---- a real module without default stays an ERROR (T2293) -----------------
  {
    const { state, make } = harness();
    await settledWithin(make(() => Promise.resolve({ Pivot() {} }), 'pivot')(), 50);
    const c = state.captured[0] || { opt: {} };
    ok('no-default module keeps the default (error) level', c.opt.level === undefined);
    ok('no-default module keeps default grouping', c.opt.fingerprint === undefined);
    ok('no-default module says what is wrong',
      !!c.err && c.err.message === 'lazy chunk "pivot" resolved without a default export');
  }

  // ---- resolved to undefined: main.jsx owns the preload error (T2293) -------
  {
    const { state, make } = harness();
    const r = await settledWithin(make(() => Promise.resolve(undefined), 'pivot')(), 50);
    const c = state.captured[0] || { opt: {} };
    ok('stale chunk never settles', r.how === 'pending');
    ok('stale chunk recovers with one reload', state.forced === 1);
    ok('stale chunk stamps the loop guard', Number(state.stored) > 0);
    ok('stale chunk is reported once', state.captured.length === 1);
    ok('stale chunk is a warning', c.opt.level === 'warning');
    ok('stale chunk message', !!c.err && c.err.message === 'stale chunk "pivot": reload');
    ok('stale chunk fingerprint', JSON.stringify(c.opt.fingerprint) === '["stale-chunk","pivot"]');
    ok('stale chunk keeps its tags',
      tagsOf(state, 0).chunk === 'pivot' && tagsOf(state, 0).chunk_recovery === 'reload');
  }
  {
    const { state, make } = harness({ storageAt: String(NOW() - 5000) });
    const r = await settledWithin(make(() => Promise.resolve(undefined), 'pivot')(), 50);
    ok('stale chunk inside the window rethrows without a second reload',
      r.how === 'rejected' && state.forced === 0);
    ok('rethrown stale chunk is still a warning',
      !!state.captured[0] && state.captured[0].opt.level === 'warning');
  }

  // ---- rejected import -----------------------------------------------------
  {
    const { state, make } = harness();
    const r = await settledWithin(make(() => Promise.reject(new Error('404')), 'chart')(), 50);
    ok('rejected chunk never settles', r.how === 'pending');
    ok('rejected chunk triggers one reload', state.forced === 1);
  }

  // ---- ONE reload, never a loop -------------------------------------------
  {
    const { state, make } = harness({ storageAt: String(NOW() - 5000) });   // 5 s ago
    const err = new Error('still broken');
    const r = await settledWithin(make(() => Promise.reject(err), 'pivot')(), 50);
    ok('second failure inside the window rethrows', r.how === 'rejected' && r.e === err);
    ok('second failure does NOT reload again', state.forced === 0);
    ok('second failure is still reported', state.captured.length === 1);
    ok('report is tagged as rethrown', tagsOf(state, 0).chunk_recovery === 'rethrown');
  }

  // ---- the window expires --------------------------------------------------
  {
    const { state, make } = harness({ storageAt: String(NOW() - 10 * 60 * 1000) }); // 10 min ago
    const r = await settledWithin(make(() => Promise.reject(new Error('new deploy')), 'pivot')(), 50);
    ok('a failure long after the stamp earns its own reload', r.how === 'pending');
    ok('expired window reloads once', state.forced === 1);
  }

  // ---- storage unavailable fails OPEN --------------------------------------
  {
    const { state, make } = harness({ storageThrows: true });
    const r = await settledWithin(make(() => Promise.reject(new Error('404')), 'pivot')(), 50);
    ok('storage failure still recovers (fails open)', r.how === 'pending' && state.forced === 1);
  }

  console.log(NL + pass + ' passed, ' + fail + ' failed');
  process.exit(fail ? 1 : 0);
}

main();
