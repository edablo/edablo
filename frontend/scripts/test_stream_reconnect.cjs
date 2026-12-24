#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stream_reconnect.cjs -- T2569
 * Run: node frontend/scripts/test_stream_reconnect.cjs
 *
 * A tab whose sign-in had ended reopened every live stream for ever. This runs
 * the REAL page-stream registry (hooks/usePageSSE.js) with the REAL reconnect
 * rule (state/streamReconnect.js) against a fake server and a fake clock:
 *   - session gone: the number of stream requests stops growing;
 *   - one "no" (a restart window) signs nothing off;
 *   - network loss and server restart: the streams come back by themselves,
 *     slower while the failure lasts, with a ceiling;
 *   - focus / a sign-in in another tab resumes;
 *   - no file opens an EventSource around the shared rule.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// --- fake clock -----------------------------------------------------------
let now = 1_000_000, seq = 0;
const timers = new Map();
global.setTimeout = (fn, ms = 0) => { timers.set(++seq, { at: now + ms, fn }); return seq; };
global.clearTimeout = (id) => { timers.delete(id); };
Date.now = () => now;
const flush = () => new Promise(r => setImmediate(r));

// --- fake browser and server ----------------------------------------------
const server = { up: true, session: true };
const opened = [];
global.EventSource = class {
  constructor(url) {
    this.url = url; this.closed = false; this.at = now; opened.push(this);
    setTimeout(() => {
      if (this.closed) return;
      if (server.up && server.session) { this.live = true; this.onopen?.(); }
      else this.onerror?.();
    }, 10);
  }
  addEventListener() {}
  close() { this.closed = true; }
};
const heard = {};
const on = (name, fn) => { (heard[name] ||= []).push(fn); };
const fire = (name, e = {}) => (heard[name] || []).forEach(fn => fn(e));
const channels = [];
global.BroadcastChannel = class { constructor() { channels.push(this); } close() {} };
global.window = { addEventListener: on, removeEventListener() {} };
global.document = { visibilityState: 'visible', hidden: false, addEventListener: on, removeEventListener() {} };
let asked = 0;
const apiFetch = async () => {
  asked++;
  if (!server.up) throw new Error('network');
  return { status: server.session ? 200 : 401, ok: server.session };
};

async function run(ms) {
  const end = now + ms;
  for (;;) {
    await flush();
    let next = null;
    for (const [id, t] of timers) if (t.at <= end && (!next || t.at < next[1].at)) next = [id, t];
    if (!next) break;
    timers.delete(next[0]);
    now = next[1].at;
    next[1].fn();
  }
  now = end;
  await flush();
}
// what a restart / a lost network does to the open connections
const dropAll = () => opened.filter(es => es.live && !es.closed).forEach(es => { es.live = false; es.onerror?.(); });
const alive = () => opened.filter(es => es.live && !es.closed).length;
const requestsIn = async (ms) => { const n = opened.length; await run(ms); return opened.length - n; };

const read = (rel) => {
  const file = path.join(SRC, rel);
  if (!fs.existsSync(file)) return '';   // the old code has no shared rule
  return fs.readFileSync(file, 'utf8')
    .split('\n').filter(l => !/^\s*import\s/.test(l)).join('\n')
    .replace(/^export /gm, '');   // anchor-slice-ok: whole module eval'd, and it must run on the old tree where it does not exist
};
const code = [read('hooks/coalesceByTable.js'), read('state/streamReconnect.js'), read('hooks/usePageSSE.js')].join('\n');
const { getOrCreate, release, rule } = eval(
  '(function(){' + code + '\n;return { getOrCreate, release, rule: typeof openStream === "function" ? { MAX_DELAY_MS } : null };})()'
);

let pass = 0, fail = 0;
const assert = (name, cond) => { if (cond) pass++; else { fail++; console.error('FAIL: ' + name); } };

(async () => {
  const pages = ['a', 'b', 'c'];
  pages.forEach(p => getOrCreate(p, ['1']));
  await run(100);
  assert('three streams open', alive() === 3);

  // server restart
  server.up = false; dropAll();
  await run(12_000);
  server.up = true;
  await run(20_000);
  assert('after a restart all streams are back', alive() === 3);

  // long network loss: slower and slower, never faster than the ceiling allows
  server.up = false; dropAll();
  await run(5 * 60_000);
  const late = await requestsIn(10 * 60_000);
  assert(`a long outage retries slowly (${late} requests in 10 min)`, late <= 3 * 11);
  assert('...but never stops', late >= 3 * 5);
  server.up = true; fire('online');
  await run(100);
  assert('the network returning resumes at once', alive() === 3);

  // one "no" during a restart window
  server.session = false; dropAll();
  await run(8_000);
  server.session = true;
  await run(120_000);
  assert('a short 401 window stops nothing', alive() === 3);

  // the sign-in has ended
  server.session = false; dropAll();
  await run(120_000);
  const after = await requestsIn(60 * 60_000);
  assert(`no session: no more stream requests (${after} in the next hour)`, after === 0);

  const askedBefore = asked;
  await run(60 * 60_000);
  assert('...and no polling of /api/auth/me either', asked === askedBefore);

  fire('focus');
  await run(1_000);
  assert('focus while still signed out opens nothing', alive() === 0 && opened.every(es => es.closed || !es.live));

  server.session = true;
  channels.forEach(c => c.onmessage?.({ data: 'signed-in' }));
  await run(1_000);
  assert('a sign-in in another tab resumes', alive() === 3);

  server.session = false; dropAll();
  await run(120_000);
  server.session = true;
  fire('focus');
  await run(1_000);
  assert('coming back to the tab after signing in resumes', alive() === 3);

  // unmount cancels the pending retry
  server.up = false; dropAll();
  await run(100);
  pages.forEach(p => release(p, () => {}, ['1']));
  server.up = true;
  assert('nothing is opened after unmount', await requestsIn(10 * 60_000) === 0);

  // one rule for all four streams
  const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap(e =>
    e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]);
  const own = walk(SRC)
    .filter(f => /\.(js|jsx)$/.test(f) && fs.readFileSync(f, 'utf8').includes('new EventSource('))
    .map(f => path.relative(SRC, f));
  assert('only state/streamReconnect.js opens an EventSource: ' + own.join(', '),
    own.length === 1 && own[0] === path.join('state', 'streamReconnect.js'));
  assert('the shared rule exists', !!rule);

  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
