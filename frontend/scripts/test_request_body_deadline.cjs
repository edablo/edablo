#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_request_body_deadline.cjs
 * Regression guard for T1351: the request deadline must cover the response BODY,
 * not just the headers. Run: node frontend/scripts/test_request_body_deadline.cjs
 *
 * Extracts the REAL apiFetch (+ _guardBody) from src/api/client.js and evaluates it
 * against a fake fetch, so it tracks the actual code rather than a copy.
 *
 * Why this exists: fetch() settles as soon as the response HEADERS arrive. The
 * deadline used to be cleared at that moment, leaving res.text()/res.json() with no
 * deadline at all -- so a body that stalled after a clean 200 hung forever: no abort,
 * no rejection, nothing for a caller's catch to see. Measured on the beta channel
 * 2026-09-02 22:02 (table 861 / pg_102545): uvicorn logged 200 OK for all three legs
 * of the grid load within 2s, and 21s later the client still reported phase:'fetch',
 * rows_landed:null, colsReady:false with the tab visible (raw-load-stuck, T1028).
 *
 * Asserts:
 *   1. a body that never arrives REJECTS after the deadline (does not hang), and the
 *      rejection is the timeout error -- isTimeout/isDbError, NOT a bare AbortError,
 *      because callers read a bare AbortError as "superseded, ignore" and would leave
 *      the grid stuck with a rejected promise instead of a pending one;
 *   2. the offline reporter fires for that timeout (same posture as the header half);
 *   3. a body that arrives normally disarms the deadline -- no late abort afterwards;
 *   4. an EXTERNAL abort during the body read stays a bare AbortError (callers' own
 *      cancellation must not be reported as a network timeout);
 *   5. timeoutMs: 0 installs no deadline at all (uploads/streams opt out);
 *   5b. a body rejection that is NOT named AbortError still counts as our timeout
 *      once the deadline fired (Chromium: `TypeError: Failed to fetch`);
 *   6. _parseJson passes our own deadline error through instead of re-wrapping it
 *      as "Connection interrupted" (and does not report the outage twice).
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const src = fs.readFileSync(path.join(SRC, 'api/client.js'), 'utf8');

function slice(startAnchor, endAnchor, label) {
  const a = src.indexOf(startAnchor);
  if (a < 0) throw new Error('anchor not found (' + label + '): ' + startAnchor);
  const b = src.indexOf(endAnchor, a);
  if (b < 0) throw new Error('end anchor not found (' + label + '): ' + endAnchor);
  return src.slice(a, b);
}
const guardSrc = slice('const _BODY_READERS', 'export async function apiFetch', '_guardBody');
const parseSrc = slice('async function _parseJson', '// Snapshot mode', '_parseJson');
const fetchSrc = slice('export async function apiFetch', 'export async function apiGet', 'apiFetch')
  .replace('export async function apiFetch', 'async function apiFetch');

let notified = [];
const harness = `
  const DEFAULT_TIMEOUT_MS = 15000;
  const COLLATION_LOCALE = 'pl';
  const VIEWER_TZ = 'Europe/Warsaw';   // T2396
  let _snapshotHeader = null;
  const _readDraftHeader = () => ({});   // T2232: module-level helper apiFetch spreads into headers
  const previewRespond = () => null;       // T2294: no template preview open -- apiFetch asks, the answer is "not mine"
  const assertApiPath = (p) => p;          // T2693: covered by test_api_path.cjs
  const _notifyDbError = (k) => __notify(k);
  ${guardSrc}
  ${parseSrc}
  ${fetchSrc}
  return { apiFetch, _parseJson };
`;
const { apiFetch, _parseJson } = new Function('__notify', 'fetch', 'FormData', harness)(
  (k) => notified.push(k),
  (...a) => globalThis.__fakeFetch(...a),
  globalThis.FormData || function FormData() {},
);

// A hanging body read leaves the event loop with nothing to do, so node would exit
// 0 having printed NOTHING -- i.e. this guard would PASS in CI on exactly the bug it
// exists to catch (measured: the control run against the pre-fix client.js did that).
// The watchdog keeps a handle alive so the process cannot end quietly, and turns a
// hang into a loud non-zero exit.
const WATCHDOG_MS = 5000;
const _watchdog = setTimeout(() => {
  console.error('FAIL: the run did not finish within ' + WATCHDOG_MS +
    'ms -- a body read never settled (this is the T1351 bug, not a slow machine)');
  process.exit(1);
}, WATCHDOG_MS);

let pass = 0, fail = 0;
function assert(name, cond) {
  if (cond) pass++;
  else { fail++; console.error('FAIL: ' + name); }
}
const never = () => new Promise(() => {});
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** A Response stand-in: settles its headers immediately (as a real 200 does) and
 *  reads its body from `bodyPromise`. A real body-reading promise rejects with
 *  AbortError when the request's signal aborts -- reproduced here, because that
 *  platform behaviour is precisely what the fix relies on. */
function fakeResponse(bodyPromise, signal) {
  const abortErr = () => Object.assign(new Error('aborted'), { name: 'AbortError' });
  const raced = () => new Promise((resolve, reject) => {
    if (signal.aborted) return reject(abortErr());
    signal.addEventListener('abort', () => reject(abortErr()), { once: true });
    bodyPromise.then(resolve, reject);
  });
  return { ok: true, status: 200, text: raced, json: raced };
}

(async () => {
  // 1 + 2: headers land, body never does -> rejects with the timeout error.
  notified = [];
  globalThis.__fakeFetch = (_p, opts) => Promise.resolve(fakeResponse(never(), opts.signal));
  let res = await apiFetch('/api/baserow/tables/861/data', { timeoutMs: 40 });
  let outcome = await Promise.race([
    res.text().then(() => ({ ok: true }), (e) => ({ err: e })),
    sleep(400).then(() => ({ hung: true })),
  ]);
  assert('stalled body rejects instead of hanging', !outcome.hung && !!outcome.err);
  assert('stalled body reports a TIMEOUT, not a bare AbortError',
    !!outcome.err && outcome.err.isTimeout === true && outcome.err.isDbError === true
    && outcome.err.name !== 'AbortError');
  assert('stalled body raises the offline reporter', notified.length === 1 && notified[0] === 'network');

  // 3: a body that arrives disarms the deadline -- nothing aborts afterwards.
  notified = [];
  let sawAbort = false;
  globalThis.__fakeFetch = (_p, opts) => {
    opts.signal.addEventListener('abort', () => { sawAbort = true; }, { once: true });
    return Promise.resolve(fakeResponse(Promise.resolve('{"list":[]}'), opts.signal));
  };
  res = await apiFetch('/api/baserow/tables/861/data', { timeoutMs: 40 });
  const body = await res.text();
  await sleep(90);   // well past the deadline that was armed for this request
  assert('body that arrives is returned verbatim', body === '{"list":[]}');
  assert('deadline is disarmed once the body is consumed', sawAbort === false);
  assert('no offline report on a healthy request', notified.length === 0);

  // 4: an EXTERNAL abort mid-body stays a bare AbortError.
  notified = [];
  const ext = new AbortController();
  globalThis.__fakeFetch = (_p, opts) => Promise.resolve(fakeResponse(never(), opts.signal));
  res = await apiFetch('/api/baserow/tables/861/data', { timeoutMs: 5000, signal: ext.signal });
  const extRead = res.text().then(() => ({ ok: true }), (e) => ({ err: e }));
  ext.abort();
  outcome = await extRead;
  assert('external cancellation stays an AbortError',
    !!outcome.err && outcome.err.name === 'AbortError' && !outcome.err.isTimeout);
  assert('external cancellation raises no offline report', notified.length === 0);

  // 5b: a body rejection that is NOT named AbortError still counts as our timeout
  //     once the deadline has fired. Measured on beta: Chromium reports a body
  //     stream torn down mid-read as `TypeError: Failed to fetch`, so keying the
  //     mapping on the error's NAME silently dropped the timeout identity.
  notified = [];
  globalThis.__fakeFetch = (_p, opts) => Promise.resolve({
    ok: true, status: 200,
    text: () => new Promise((_res, rej) => opts.signal.addEventListener('abort',
      () => rej(Object.assign(new TypeError('Failed to fetch'))), { once: true })),
  });
  res = await apiFetch('/api/baserow/tables/861/data', { timeoutMs: 40 });
  outcome = await Promise.race([
    res.text().then(() => ({ ok: true }), (e) => ({ err: e })),
    sleep(400).then(() => ({ hung: true })),
  ]);
  assert('a non-AbortError body rejection after the deadline is still our timeout',
    !outcome.hung && !!outcome.err && outcome.err.isTimeout === true);

  // 6: _parseJson must PASS THROUGH our own deadline error. It re-wraps every
  //    non-AbortError as "Connection interrupted", which would erase the one bit
  //    that separates a client-side deadline from a truncated response -- and
  //    would report the outage a second time.
  notified = [];
  globalThis.__fakeFetch = (_p, opts) => Promise.resolve(fakeResponse(never(), opts.signal));
  res = await apiFetch('/api/baserow/tables/861/data', { timeoutMs: 40 });
  outcome = await Promise.race([
    _parseJson(res).then(() => ({ ok: true }), (e) => ({ err: e })),
    sleep(400).then(() => ({ hung: true })),
  ]);
  assert('_parseJson preserves the timeout identity',
    !outcome.hung && !!outcome.err && outcome.err.isTimeout === true
    && outcome.err.message !== 'Connection interrupted');
  assert('_parseJson does not report the same outage twice', notified.length === 1);

  // 5: timeoutMs 0 -> no deadline is installed at all.
  notified = [];
  sawAbort = false;
  globalThis.__fakeFetch = (_p, opts) => {
    if (opts.signal) opts.signal.addEventListener('abort', () => { sawAbort = true; }, { once: true });
    return Promise.resolve({ ok: true, status: 200, text: () => never(), json: () => never() });
  };
  res = await apiFetch('/api/upload', { timeoutMs: 0 });
  const pending = res.text().then(() => 'settled', () => 'settled');
  const verdict = await Promise.race([pending, sleep(60).then(() => 'still-pending')]);
  assert('timeoutMs 0 installs no body deadline', verdict === 'still-pending' && sawAbort === false);

  clearTimeout(_watchdog);
  console.log(`test_request_body_deadline: ${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error('THREW:', e); process.exit(1); });
