#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_page_sse_filter.cjs
 * Regression guard for per-subscriber SSE filtering -- T1018 (source-closes T1017).
 * Run: node frontend/scripts/test_page_sse_filter.cjs   (plain node, no framework)
 *
 * Extracts the REAL registry from source so it tracks the actual code
 * (same loader pattern as test_stack_layout.cjs / test_levels_chain.cjs):
 *   src/hooks/usePageSSE.js -> getOrCreate / release / fanout / _registry
 * `import` lines are stripped (the React hook is never called here) and
 * EventSource is stubbed, so the shared-connection bookkeeping runs for real.
 *
 * Asserts:
 *   - ONE EventSource per page, shared by every subscriber;
 *   - the connection asks for the UNION of subscribed tables;
 *   - an event reaches only the listeners that asked for THAT table;
 *   - an empty subscription ([] -- tableId not resolved yet) is a wildcard,
 *     not "nothing";
 *   - number vs string table ids match (860 and "860" are one table);
 *   - release() unsubscribes that listener and leaves the others intact;
 *   - the last release closes the connection and drops the page entry;
 *   - triggerRefresh's broadcast obeys the SAME filter (2026-08-26): it
 *     reaches the table it names and the wildcard, never a neighbour --
 *     the one risk the ticket calls out and nothing asserted.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

// --- stub EventSource: getOrCreate connects eagerly ---------------------
const opened = [];
global.EventSource = class {
  constructor(url) { this.url = url; this.closed = false; this._h = {}; opened.push(this); }
  addEventListener(name, fn) { this._h[name] = fn; }
  close() { this.closed = true; }
  emit(obj) { this._h.refresh?.({ data: JSON.stringify(obj) }); }
};

const src = fs.readFileSync(path.join(SRC, 'hooks/usePageSSE.js'), 'utf8');
// T1450: the burst coalescer lives in its own module now, and this test strips
// imports before eval'ing -- so prepend the REAL coalescer source rather than a
// stub. A stub would make this test pass while the thing it evaluates behaves
// differently from the thing that ships, which is the failure mode these
// source-eval'ing guards exist to avoid.
const coalesceSrc = fs
  .readFileSync(path.join(SRC, 'hooks/coalesceByTable.js'), 'utf8')
  .replace(/^export /gm, '');
// T2569: the reconnect rule the registry opens its stream through, real too.
const reconnectSrc = fs
  .readFileSync(path.join(SRC, 'state/streamReconnect.js'), 'utf8')
  .split('\n').filter(l => !/^\s*import\s/.test(l)).join('\n')
  .replace(/^export /gm, '');   // anchor-slice-ok: whole module eval'd, only the export keyword dropped
const code = coalesceSrc + '\n' + reconnectSrc + '\n' + src
  .split('\n')
  .filter(l => !/^\s*import\s/.test(l))
  .join('\n')
  .replace(/export function/g, 'function');
// IIFE scope: bare eval'd declarations would otherwise leak into THIS scope.
const { getOrCreate, release, fanout, _registry, BUSY_GAP_MS } = eval(
  '(function(){' + code + '\n;return { getOrCreate, release, fanout, _registry, BUSY_GAP_MS };})()'
);

let pass = 0, fail = 0;
function assert(name, cond) {
  if (cond) { pass++; }
  else { fail++; console.error('FAIL: ' + name); }
}

// --- three widgets on one page: table 860, table 873, and one not resolved yet
const seen = { a: [], b: [], wild: [] };
const mk = (key) => (data) => seen[key].push(String(data.table));

const subA = ['860'];              // e.g. a TableGrid on 860
const subB = ['873'];              // e.g. a Chart on 873
const subWild = [];                // tableId still null -> subscribes to nothing

const lisA = mk('a'), lisB = mk('b'), lisWild = mk('wild');
const entry = getOrCreate('p1', subA);
entry.listeners.set(lisA, new Set(subA));
getOrCreate('p1', subB).listeners.set(lisB, new Set(subB));
getOrCreate('p1', subWild).listeners.set(lisWild, new Set(subWild));

assert('one EventSource for the page', _registry.size === 1);
// The 50ms debounce on a new table is a timer; force the reconnect the way it
// would fire, then read the URL the connection actually asked for.
entry.reconnect();
const url = opened[opened.length - 1].url;
assert('connection asks for the union of tables',
  url.includes('860') && url.includes('873'));

const es = opened[opened.length - 1];
es.emit({ table: 860, ts: 1 });
assert('subscriber of 860 got the 860 event', seen.a.join() === '860');
assert('subscriber of 873 did NOT get it',    seen.b.length === 0);
assert('empty subscription is a wildcard',    seen.wild.join() === '860');

es.emit({ table: '873', ts: 2 });
assert('subscriber of 873 got the 873 event', seen.b.join() === '873');
assert('subscriber of 860 still only has its own', seen.a.join() === '860');
assert('wildcard got both',                   seen.wild.join() === '860,873');

// T1450: the SSE path now COALESCES a burst per table, so two events on the same
// table inside one 250 ms window arrive as one delivery. That is the point of the
// window and not something to assert around -- but these two checks are about the
// FILTER, not the timing, so they wait the window out first. `flushWindow` is the
// only wait in this file and it is deliberate: with it, "number event matches string
// subscription" still means what it says.
// T1981: a table that delivered within BUSY_GAP_MS is "busy" and its next event is
// HELD, so the wait now covers that gap, not just the 250 ms window.
const flushWindow = () => new Promise(r => setTimeout(r, BUSY_GAP_MS + 300));

(async () => {

// number vs string: the event carries a number, the subscription a string
await flushWindow();
es.emit({ table: 860, ts: 3 });
assert('number event matches string subscription', seen.a.join() === '860,860');

// --- release drops one listener, leaves the rest ------------------------
release('p1', lisB, subB);
await flushWindow();
es.emit({ table: '873', ts: 4 });
assert('released listener stops receiving', seen.b.join() === '873');
assert('other listeners survive release',   seen.wild.join() === '860,873,860,873');
assert('page entry still alive',            _registry.has('p1'));

// --- last release tears the connection down -----------------------------
release('p1', lisA, subA);
release('p1', lisWild, subWild);
assert('page entry dropped when refCount hits 0', !_registry.has('p1'));
assert('EventSource closed', es.closed === true);

// --- T1018 re-verify (2026-08-26): triggerRefresh must SURVIVE the filter ---
// The ticket names this as the thing most likely to break silently: the manual
// broadcast after a local save goes through the SAME listeners.forEach, so if it
// were exempted the hole would reopen, and if it were dropped every optimistic
// refresh would stop. Nothing asserted it until now.
const t = { a: [], b: [], wild: [] };
const tA = (d) => t.a.push(String(d.table));
const tB = (d) => t.b.push(String(d.table));
const tW = (d) => t.wild.push(String(d.table));
const e2 = getOrCreate('p2', ['860']);
e2.listeners.set(tA, new Set(['860']));
getOrCreate('p2', ['873']).listeners.set(tB, new Set(['873']));
getOrCreate('p2', []).listeners.set(tW, new Set([]));

// This is exactly what triggerRefresh(tableId) does for a live page entry.
fanout(_registry.get('p2'), { table: '860', ts: 1 });
assert('manual trigger reaches the table it names', t.a.join() === '860');
assert('manual trigger does NOT leak to another table', t.b.length === 0);
assert('manual trigger reaches the wildcard', t.wild.join() === '860');

// A number id from a caller that never normalized (the T1017 trap, one layer up).
fanout(_registry.get('p2'), { table: 860, ts: 2 });
assert('manual trigger normalizes a number id', t.a.join() === '860,860');
assert('and still does not leak', t.b.length === 0);

release('p2', tA, ['860']);
release('p2', tB, ['873']);
release('p2', tW, []);
assert('p2 torn down', !_registry.has('p2'));

// --- T1984: two channels. A row-merging listener (rowLevel) gets ROW events
// on the fast channel and ONLY there; a plain listener gets every event on the
// adaptive channel. Leading edges, so no waiting is needed.
{
  const rowSeen = [], plainSeen = [];
  const rowFn = (d) => rowSeen.push(d);
  const plainFn = (d) => plainSeen.push(d);
  const e3 = getOrCreate('p3', ['860']);
  e3.listeners.set(rowFn, new Set(['860']));
  e3.rowListeners.add(rowFn);
  getOrCreate('p3', ['860']).listeners.set(plainFn, new Set(['860']));
  e3.reconnect();
  const es3 = opened[opened.length - 1];
  es3.emit({ table: 860, ts: 1, changed: [4014], deleted: [] });
  assert('T1984: row listener got the row event once', rowSeen.length === 1 && rowSeen[0].changed?.join() === '4014');
  assert('T1984: plain listener got it too (adaptive channel)', plainSeen.length === 1);
  const eTable = { table: 861, ts: 2 };
  e3.listeners.set(rowFn, new Set(['860', '861']));
  e3.listeners.set(plainFn, new Set(['860', '861']));
  es3.emit(eTable);
  assert('T1984: a table-only event reaches the row listener (full reload)', rowSeen.length === 2 && rowSeen[1].changed === undefined);
  assert('T1984: ...and the plain listener', plainSeen.length === 2);
  release('p3', rowFn, ['860']);
  release('p3', plainFn, ['860']);
  assert('T1984: p3 torn down', !_registry.has('p3'));
}


})().then(() => {
console.log(`${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
});
