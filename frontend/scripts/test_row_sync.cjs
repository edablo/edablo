#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_row_sync.cjs
 * Regression guard for T1292 -- the row background fill must not replay a stale
 * snapshot over rows the user has edited since it started.
 * Run: node frontend/scripts/test_row_sync.cjs   (plain node, no framework)
 *
 * WHAT WENT WRONG. backgroundFill's accumulator starts as the rows that were on
 * screen when the fill began and only grows by concatenation, so its head keeps
 * pointing at the ORIGINAL row objects. Clearing a linked cell with the fill
 * handle replaced one of those objects optimistically; the next chunk commit put
 * the pre-edit object back (chips reappeared) and the write's refetch removed it
 * again (chips vanished). On BOM the fill restarts after every SSE echo, so it
 * repeated with every write (the maintainer, 2026-08-31).
 *
 * Extracts the REAL function from source so it tracks the actual code
 * (same loader pattern as test_stack_layout.cjs):
 *   src/utils/rowSync.js -> rebaseRowsOntoLive
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'utils/rowSync.js'), 'utf8');
const code = src.replace(/export function/g, 'function');
const { rebaseRowsOntoLive, preserveOwnEdits, changedCellKeys } = eval('(function(){' + code + '\n;return { rebaseRowsOntoLive, preserveOwnEdits, changedCellKeys };})()');

let pass = 0, fail = 0;
function assert(name, cond) {
  if (cond) { pass++; console.log('  ok   ' + name); }
  else { fail++; console.error('  FAIL ' + name); }
}

// ── the exact shape of the bug ───────────────────────────────────────────────
// Row 1 was loaded with links; the user cleared them, which produced a NEW row
// object on screen; the fill's snapshot still holds the old one.
const stale1 = { Id: 1, links: [{ id: 7, value: 'T-A' }] };
const stale2 = { Id: 2, links: [] };
const edited1 = { Id: 1, links: [] };                 // what the fill handle committed
const fetchedPage = [{ Id: 3, links: [] }, { Id: 4, links: [] }];

const snapshot = [stale1, stale2, ...fetchedPage];    // acc after concat
const live = [edited1, stale2];                        // what is on screen now

const out = rebaseRowsOntoLive(snapshot, live);
assert('the edited row is taken from the live rows, not the snapshot',
       out[0] === edited1 && out[0].links.length === 0);
assert('an untouched row keeps its identity (no needless churn)', out[1] === stale2);
assert('the newly fetched page passes through untouched',
       out[2] === fetchedPage[0] && out[3] === fetchedPage[1]);
assert('length is preserved -- rebasing must not drop or add rows',
       out.length === snapshot.length);
assert('the caller\'s arrays are not mutated',
       snapshot[0] === stale1 && live[0] === edited1);

// ── identity, not deep equality ──────────────────────────────────────────────
// Every writer builds a new object for a row it changes, so a different
// reference IS the signal. An equal-looking but distinct object still wins:
// it is the fresher one.
const equalButNew = { Id: 2, links: [] };
const out2 = rebaseRowsOntoLive([stale1, stale2], [stale1, equalButNew]);
assert('a fresher object wins even when it looks the same', out2[1] === equalButNew);

// ── no-op cases must return the SAME array ───────────────────────────────────
const untouched = [stale1, stale2];
assert('nothing moved -> same array back (memos keyed off rows stay stable)',
       rebaseRowsOntoLive(untouched, [stale1, stale2]) === untouched);
assert('empty live -> same array back', rebaseRowsOntoLive(untouched, []) === untouched);
assert('null live -> same array back', rebaseRowsOntoLive(untouched, null) === untouched);
assert('empty snapshot -> same array back', rebaseRowsOntoLive([], live).length === 0);
assert('null snapshot -> passed through', rebaseRowsOntoLive(null, live) === null);

// ── row-shape tolerance ──────────────────────────────────────────────────────
// Payloads carry both `Id` and `id`; a row with neither must not blow up or be
// silently matched against another row.
const lowerLive = { id: 5, links: [] };
const lowerStale = { id: 5, links: [{ id: 1, value: 'x' }] };
assert('lowercase id is matched too',
       rebaseRowsOntoLive([lowerStale], [lowerLive])[0] === lowerLive);

const idless = { links: [] };
assert('a row with no id is kept as-is', rebaseRowsOntoLive([idless], live)[0] === idless);
assert('a null row does not throw', rebaseRowsOntoLive([null], live)[0] === null);
assert('a null entry in live is ignored',
       rebaseRowsOntoLive([stale1], [null, edited1])[0] === edited1);

// Numeric 1 and string '1' are the same row -- ids arrive both ways.
assert('numeric and string ids match',
       rebaseRowsOntoLive([{ Id: 1, v: 'old' }], [{ Id: '1', v: 'new' }])[0].v === 'new');

// ── preserveOwnEdits: a refetch that predates my write ───────────────────────
// The measured bug: the SSE path refetches the whole table on every event, the
// read takes seconds, and a response issued BEFORE the fill lands after it.
const DK = { field_1: 'Zamowienie', field_2: 'Status' };

const onScreen = [{ Id: 1, Zamowienie: [], Status: 'Gotowe' }];      // links just cleared
const stalePayload = [{ Id: 1, Zamowienie: [{ id: 5, value: 'ACMETRANS' }], Status: 'Gotowe' }];

const kept = preserveOwnEdits(stalePayload, onScreen, new Set(['1:field_1']), DK);
assert('a stale payload does NOT resurrect the cell I just cleared',
       Array.isArray(kept[0].Zamowienie) && kept[0].Zamowienie.length === 0);
assert('preserving one cell produces a NEW row object (React identity)',
       kept[0] !== stalePayload[0]);
assert('the payload itself is not mutated',
       stalePayload[0].Zamowienie.length === 1);

// Everything I did NOT write still comes from the server -- that is the whole
// point of the refetch (another user's edit must land).
const otherUserEdit = [{ Id: 1, Zamowienie: [{ id: 5, value: 'ACMETRANS' }], Status: 'Anulowane' }];
const kept2 = preserveOwnEdits(otherUserEdit, onScreen, new Set(['1:field_1']), DK);
assert('a cell I did not touch takes the server value', kept2[0].Status === 'Anulowane');
assert('a cell I did touch stays mine', kept2[0].Zamowienie.length === 0);

// Once the guard expires (or the write landed), the server is simply the truth.
assert('no own-patched keys -> payload passes through untouched',
       preserveOwnEdits(stalePayload, onScreen, new Set(), DK) === stalePayload);
assert('null key set -> payload passes through', 
       preserveOwnEdits(stalePayload, onScreen, null, DK) === stalePayload);
assert('no previous rows -> payload passes through',
       preserveOwnEdits(stalePayload, [], new Set(['1:field_1']), DK) === stalePayload);
assert('empty payload -> passed through',
       preserveOwnEdits([], onScreen, new Set(['1:field_1']), DK).length === 0);

// A column the previous row does not carry yet (phase-2 streaming): copying an
// absent key would BLANK a value the payload actually has.
const narrowPrev = [{ Id: 1, Status: 'Gotowe' }];                    // no Zamowienie key at all
const kept3 = preserveOwnEdits(stalePayload, narrowPrev, new Set(['1:field_1']), DK);
assert('an unloaded column is not blanked by preservation',
       kept3[0].Zamowienie.length === 1 && kept3 === stalePayload);

// Rows the refetch brought that were not on screen before are untouched.
const withNewRow = [stalePayload[0], { Id: 9, Zamowienie: [], Status: 'x' }];
const kept4 = preserveOwnEdits(withNewRow, onScreen, new Set(['1:field_1']), DK);
assert('a row absent from the previous set passes through', kept4[1] === withNewRow[1]);

// The guard is keyed per (row, field): my edit on row 1 must not shield row 2.
const twoRows = [
  { Id: 1, Zamowienie: [{ id: 5, value: 'A' }], Status: 's' },
  { Id: 2, Zamowienie: [{ id: 6, value: 'B' }], Status: 's' },
];
const prevTwo = [{ Id: 1, Zamowienie: [], Status: 's' }, { Id: 2, Zamowienie: [], Status: 's' }];
const kept5 = preserveOwnEdits(twoRows, prevTwo, new Set(['1:field_1']), DK);
assert('only the row I actually wrote is protected',
       kept5[0].Zamowienie.length === 0 && kept5[1].Zamowienie.length === 1);

// ── changedCellKeys: the change-flash diff, moved out of the hook ────────────
const nowRows = [{ Id: 1, Zamowienie: [], Status: 'Gotowe', _lmb: { id: 42 } }];
const theirEdit = [{ Id: 1, Zamowienie: [], Status: 'Anulowane', _lmb: { id: 42 } }];
assert('a colleague\'s change is flashed',
       changedCellKeys(theirEdit, nowRows, DK, { myUserId: 7 }).join() === '1:field_2');
assert('my own change never flashes on my screen',
       changedCellKeys(theirEdit, nowRows, DK, { myUserId: 42 }).length === 0);
assert('a cell I just wrote is not somebody else\'s change',
       changedCellKeys(theirEdit, nowRows, DK,
                       { myUserId: 7, ownPatchedKeys: new Set(['1:field_2']) }).length === 0);
assert('deep-equal values do not flash',
       changedCellKeys([{ Id: 1, Zamowienie: [{ id: 5 }], Status: 's' }],
                       [{ Id: 1, Zamowienie: [{ id: 5 }], Status: 's' }], DK, {}).length === 0);
assert('a row that was not on screen before does not flash',
       changedCellKeys([{ Id: 99, Status: 'x' }], nowRows, DK, {}).length === 0);
assert('no previous rows -> nothing flashes',
       changedCellKeys(theirEdit, [], DK, {}).length === 0);
assert('a cyclic value is treated as changed, not thrown on', (() => {
  const cyc = { Id: 1, Status: 's' }; cyc.self = cyc; cyc.Zamowienie = cyc;
  try { return changedCellKeys([cyc], nowRows, DK, {}).length > 0; } catch (_e) { return false; }
})());

console.log();
if (fail) { console.error(`FAILED (${fail}), passed ${pass}`); process.exit(1); }
console.log(`test_row_sync: ${pass} passed`);
