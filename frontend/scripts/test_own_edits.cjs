#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2596: the protection of an own edit (src/utils/ownEdits.js) and what it held back.
 * Before: another person's save within 5 s of mine was ignored and never read again.
 * Run: node frontend/scripts/test_own_edits.cjs   Exit 0 = all pass. */
const fs = require('fs');
const path = require('path');
const load = (f, names) => eval('(function(){' + fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8').replace(/export (function|const)/g, '$1') + `\n;return { ${names} };})()`);
const { createOwnEdits, createOwnMoves, HOLD_MS } = load('utils/ownEdits.js', 'createOwnEdits, createOwnMoves, HOLD_MS');
const { preserveOwnEdits } = load('utils/rowSync.js', 'preserveOwnEdits');
let fail = 0;
const is = (name, got, want) => { const ok = JSON.stringify(got) === JSON.stringify(want); if (!ok) fail++; console.log((ok ? '  ok   ' : '  FAIL ') + name + (ok ? '' : ' => ' + JSON.stringify(got))); };

function clock() {
  let now = 0, n = 0; const q = new Map();
  return { set: (fn, ms) => { q.set(++n, { at: now + ms, fn }); return n; }, clear: (id) => q.delete(id), left: () => q.size,
    go(ms) { const end = now + ms; for (;;) { const d = [...q].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at || a[0] - b[0])[0]; if (!d) break; q.delete(d[0]); now = d[1].at; d[1].fn(); } now = end; } };
}
const make = (o = {}) => { const t = clock(), late = []; const s = { busy: false, writing: false }; 
  const own = createOwnEdits({ timers: t, writing: () => s.writing, onLate: (k) => { if (s.busy) return false; late.push(k); return true; }, ...o }); return { t, late, s, own }; };

{ const { t, late, own } = make(); own.mark('1:a'); t.go(HOLD_MS + 10); is('nothing held back: nothing is read again', [late, own.size], [[], 0]); }
{ const { t, late, own } = make(); own.mark('1:a'); t.go(1000); own.hold('1:a'); t.go(3900); is('still protected before the end', [late, own.has('1:a')], [[], true]);
  t.go(200); is('held back: read again at the end, once', [late, own.has('1:a')], [[['1:a']], false]); t.go(60000); is('and only once', [late.length, t.left()], [1, 0]); }
{ const { t, late, own } = make(); own.mark('1:a'); t.go(4000); own.hold('1:a'); own.mark('1:a'); t.go(1500);
  is('a second edit has a protection of its own', [late, own.has('1:a')], [[], true]); t.go(3600); is('and the news is read after it', late, [['1:a']]); }
{ const { t, late, s, own } = make(); s.writing = true; own.mark('1:a'); own.hold('1:a'); t.go(9000);
  is('a write in the air keeps the protection', [late, own.has('1:a')], [[], true]); s.writing = false; t.go(400); is('its answer ends it', late, [['1:a']]); }
{ const { t, late, s, own } = make(); s.busy = true; own.mark('1:a'); own.hold('1:a'); t.go(8000); is('an open editor: not now', late, []); s.busy = false; t.go(400); is('asked again until it could be read', late, [['1:a']]); }
{ const { t, late, own } = make(); ['1:a', '1:b', '2:a'].forEach((k) => { own.mark(k); own.hold(k); }); t.go(HOLD_MS + 10); is('ending together = one read', late, [['1:a', '1:b', '2:a']]); }
{ const { t, late, own } = make(); own.mark('1:a'); own.mark('2:a'); own.holdAll((k) => k[0] === '2'); own.hold('9:z'); t.go(HOLD_MS + 10); is('skipped news: only of its rows, only protected ones', late, [['2:a']]); }
{ const { t, late, own } = make(); own.mark('1:a'); own.hold('1:a'); own.clear(); t.go(9000); is('another record / unmount: nothing left', [late, t.left()], [[], 0]); }

{ const held = [], DK = { a: 'A', b: 'B' }; const out = preserveOwnEdits([{ Id: 1, A: 'theirs', B: 'x' }], [{ Id: 1, A: 'mine', B: 'x' }], new Set(['1:a', '1:b']), DK, (k) => held.push(k));
  is('rows: my value stays, the different one is reported', [out[0].A, held], ['mine', ['1:a']]); }

{ let late = 0; const m = createOwnMoves(() => { late++; }); const mv = { 7: 'Done' };
  const r1 = m.readBegins(); m.add('7'); is('board: rows read before the move do not take it back', m.keep(mv, r1), mv);
  m.delete('7'); is('nor when they land after the answer', m.keep(mv, r1), mv); is('no read beside the write: the news will come', late, 0);
  is('rows read after the answer replace it', m.keep(mv, m.readBegins()), {}); }
{ let late = 0; const m = createOwnMoves(() => { late++; }); m.add('7'); m.readBegins(); m.delete('7'); is('board: a read beside the write: read once more', late, 1); }
{ const m = createOwnMoves(); m.add('7'); m.add('7'); m.delete('7'); is('board: two moves, the second in the air', m.keep({ 7: 'x' }, m.readBegins()), { 7: 'x' }); }
console.log(fail ? `${fail} FAILED` : 'all passed'); process.exit(fail ? 1 : 0);
