#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_calendar_write_queue.cjs (T2052)
 *
 * Calendar chip drags go out through widgets/Calendar/writeQueue.js. This harness
 * DRIVES the module -- it calls enqueue with a fake send whose answers it
 * controls -- instead of reading the file, so every assertion is about what the
 * queue does, not how it is spelled.
 *
 * The bug it guards (wingtip, 2026-10-25): several quick drags of days that
 * share one parent row were sent in parallel, collided in Baserow, took 8-33 s,
 * timed out at 15 s, and the chips jumped back -- then forward again when the
 * writes landed. Properties:
 *   1. ONE AT A TIME: a write starts only after the previous one settled.
 *   2. LATEST WINS: a chip dropped again before its write was sent is written
 *      once, with the newest value; the older caller is told `superseded`, and
 *      the write remembers the value from before the FIRST drop (one undo).
 *   3. THE OVERLAY re-applies pending moves to refetched rows, and hands back the
 *      very same array once nothing is pending.
 *   4. A FAILURE carries writeInfo.before (what to revert to) and says whether a
 *      newer write of the same chip is still on its way (then: do not revert).
 *   5. The drag timeout is longer than the 15 s request default.
 */
'use strict';
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const SRC = process.env.EDABLO_SRC || path.join(__dirname, '..', 'src');
const MOD = path.join(SRC, 'widgets', 'Calendar', 'writeQueue.js');
const createWriteQueue = requireExport(MOD, 'createWriteQueue');
const DRAG_WRITE_TIMEOUT_MS = requireExport(MOD, 'DRAG_WRITE_TIMEOUT_MS');

let pass = 0; const fails = [];
const ok = (c, w, d) => { if (c) pass++; else fails.push(w + (d === undefined ? '' : '  -- ' + JSON.stringify(d))); };

// KL-1085: prove the module loaded before believing anything it returns.
ok(typeof createWriteQueue === 'function', 'createWriteQueue loaded', typeof createWriteQueue);
ok(DRAG_WRITE_TIMEOUT_MS > 15000, 'drag timeout is longer than the 15 s request default', DRAG_WRITE_TIMEOUT_MS);

const deferred = () => { let resolve, reject; const p = new Promise((a, b) => { resolve = a; reject = b; }); return { p, resolve, reject }; };
const tick = () => new Promise((r) => setImmediate(r));

// A fake send: records every call, lets the test answer each one by hand, and
// measures how many were in flight at once.
function fakeSend() {
  const calls = []; let live = 0; let maxLive = 0;
  const send = (rowId, patch) => {
    const d = deferred();
    live++; maxLive = Math.max(maxLive, live);
    calls.push({ rowId, patch: { ...patch }, d });
    return d.p.finally(() => { live--; });
  };
  return { send, calls, maxLive: () => maxLive };
}

(async () => {
  // ── 1. one at a time ────────────────────────────────────────────────────
  {
    const q = createWriteQueue(); const f = fakeSend();
    const a = q.enqueue(1, { Data: '2026-11-25' }, { Data: '2026-11-18' }, f.send);
    const b = q.enqueue(2, { Data: '2026-11-26' }, { Data: '2026-11-19' }, f.send);
    await tick();
    ok(f.calls.length === 1, 'only the first write is sent while it is in flight', f.calls.length);
    f.calls[0].d.resolve({});
    await a; await tick();
    ok(f.calls.length === 2 && f.calls[1].rowId === 2, 'the next write starts after the first settled', f.calls.map(c => c.rowId));
    f.calls[1].d.resolve({});
    const rb = await b;
    ok(f.maxLive() === 1, 'never more than one write in flight', f.maxLive());
    ok(rb.superseded === false || rb.superseded === undefined, 'a plain write is not superseded', rb);
    ok(q.size() === 0, 'the queue is empty afterwards', q.size());
  }

  // ── 2. latest wins, and undo goes back to before the FIRST drop ─────────
  {
    const q = createWriteQueue(); const f = fakeSend();
    const first = q.enqueue(1, { Data: 'A1' }, { Data: 'A0' }, f.send);   // goes out at once
    const m1 = q.enqueue(2, { Data: '2026-11-25' }, { Data: '2026-11-18' }, f.send);   // waits
    const m2 = q.enqueue(2, { Data: '2026-11-26' }, { Data: '2026-11-25' }, f.send);   // same chip again, before m1 was sent
    const r1 = await m1;
    ok(r1.superseded === true, 'the older drop of the same chip is superseded', r1);
    f.calls[0].d.resolve({}); await first; await tick();
    ok(f.calls.length === 2, 'the chip dropped twice is written ONCE', f.calls.length);
    ok(f.calls[1].patch.Data === '2026-11-26', '...with the newest value', f.calls[1].patch);
    f.calls[1].d.resolve({});
    const r2 = await m2;
    ok(r2.before.Data === '2026-11-18', 'the write remembers the value from before the FIRST drop', r2.before);
    ok(r2.patch.Data === '2026-11-26' && r2.stillPending === false, '...and reports what it wrote', r2);
  }

  // ── 3. the overlay ──────────────────────────────────────────────────────
  {
    const q = createWriteQueue(); const f = fakeSend();
    const rows = [{ id: 1, Data: '2026-11-18' }, { id: 2, Data: '2026-11-19' }];
    ok(q.overlay(rows) === rows, 'nothing pending -> the same array comes back');
    const w = q.enqueue(1, { Data: '2026-11-25' }, { Data: '2026-11-18' }, f.send);
    const seen = q.overlay(rows);
    ok(seen[0].Data === '2026-11-25' && seen[1].Data === '2026-11-19', 'a refetch shows the pending move, not the server value', seen);
    ok(rows[0].Data === '2026-11-18', 'the overlay does not mutate the rows it was given', rows[0]);
    ok(q.isPending(1) && !q.isPending(2), 'isPending names exactly the chip on its way', [q.isPending(1), q.isPending(2)]);
    await tick(); f.calls[0].d.resolve({}); await w;
    ok(q.overlay(rows) === rows, 'once the write settled the server rows are shown as they are');
    ok(!q.isPending(1), 'and the chip is no longer pending');
    const viaBig = q.overlay([{ Id: 7, Data: 'x' }]);
    ok(viaBig[0].Data === 'x', 'rows keyed by Id are left alone when nothing is pending', viaBig);
  }

  // ── 4. failures ─────────────────────────────────────────────────────────
  {
    const q = createWriteQueue(); const f = fakeSend();
    const w = q.enqueue(1, { Data: '2026-11-25' }, { Data: '2026-11-18' }, f.send);
    await tick();
    const boom = new Error('refused'); f.calls[0].d.reject(boom);
    let err = null; try { await w; } catch (e) { err = e; }
    ok(err === boom, 'the send error reaches the caller', err && err.message);
    ok(err && err.writeInfo && err.writeInfo.before.Data === '2026-11-18', '...carrying the value to revert to', err && err.writeInfo);
    ok(err && err.writeInfo.stillPending === false, '...and saying nothing newer is on its way', err && err.writeInfo);
    ok(q.overlay([{ id: 1, Data: '2026-11-18' }])[0].Data === '2026-11-18', 'a failed move is not overlaid any more');
  }
  {
    const q = createWriteQueue(); const f = fakeSend();
    const w1 = q.enqueue(1, { Data: 'B' }, { Data: 'A' }, f.send);   // sent
    await tick();
    const w2 = q.enqueue(1, { Data: 'C' }, { Data: 'B' }, f.send);   // queued behind it (the first is already out)
    f.calls[0].d.reject(new Error('deadlock'));
    let e1 = null; try { await w1; } catch (e) { e1 = e; }
    ok(e1 && e1.writeInfo.stillPending === true, 'a failure with a newer write of the same chip queued says so (do not revert)', e1 && e1.writeInfo);
    await tick();
    ok(f.calls.length === 2 && f.calls[1].patch.Data === 'C', 'the newer write still goes out', f.calls.map(c => c.patch));
    f.calls[1].d.resolve({});
    const r2 = await w2;
    ok(r2.patch.Data === 'C' && r2.stillPending === false, 'and settles normally', r2);
  }
  {
    const q = createWriteQueue();
    const w = q.enqueue(5, { Data: 'X' }, { Data: 'W' }, () => { throw 'plain string'; });
    let e = null; try { await w; } catch (x) { e = x; }
    ok(e instanceof Error && e.writeInfo, 'a send that throws a non-Error still rejects with an Error carrying writeInfo', e);
    ok(q.size() === 0, 'and the queue drains', q.size());
  }

  console.log(`${pass} passed, ${fails.length} failed`);
  for (const f of fails) console.log('FAIL: ' + f);
  process.exit(fails.length ? 1 : 0);
})().catch((e) => { console.log('FAIL: harness crashed -- ' + (e && e.stack || e)); process.exit(1); });
