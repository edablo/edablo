#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_open_record.cjs
 * Regression guard for the ONE way a listing widget opens a record — T1305/T1410.
 * Run: node frontend/scripts/test_open_record.cjs   (plain node, no framework)
 *
 * Extracts the REAL function from source: src/utils/openRecord.js.
 *
 * T1484: that module used to DISPATCH, and this test stood in for `window` to
 * capture the event. It now BUILDS the detail and the hook sends it (one sender,
 * one depth stamp), so the window stub is gone and the assertions read the
 * returned object. What is pinned did not change -- the shape of a well-formed
 * open, which is this file's job. Who sends it is test_open_record_dispatchers.cjs.
 *
 * What this pins, and why (T1410): RecordHostStack drops an open that declares
 * no intent, and it accepts `widgetId` ON ITS OWN as intent. openRecord used to
 * attach widgetId only INSIDE the layoutId branch, so a widget whose designer
 * had picked no layout emitted {tableId, rowId} alone -- the host dropped it and
 * nothing opened, with no error and no URL change. Measured on sandbox: table
 * 938 survived only because it had a row-click pin to fall back on, 1216 had
 * none. So the case that matters is layoutId ABSENT, widgetId PRESENT.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

const src = fs.readFileSync(path.join(SRC, 'utils/openRecord.js'), 'utf8');
const code = src.replace(/export function/g, 'function');

const { openRecordDetail } = new Function(code + NL + 'return { openRecordDetail };')();

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + (ok ? '' : '  => ' + J(got) + '   expected ' + J(exp)));
}
function ok(label, cond, extra) {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + J(extra)));
}
// `sourceDepth` is deliberately absent from every expectation below: the builder
// does not invent one, and the hook is the only thing that may add it.
const fire = (args) => ({ detail: openRecordDetail(args) });

// ── a widget with context but NO layout picked ──────────────────────────────
// The two assertions this file previously pinned as "TODAY's coupling, option A
// flips this" are flipped here, deliberately: the maintainer approved T1410 A+B on
// 2026-09-05, so widgetId travels on its own and the host resolves it (pin
// first, widget second). The flip is the point of having labelled them.
let e = fire({ tableId: 1216, rowId: 11, pageId: 'x_t1307sched', widgetId: 'w_t1307sched', layoutId: null });
ok('widgetId survives when no layout is picked', e && e.detail.widgetId === 'w_t1307sched', e && e.detail);
ok('no layoutId invented', e && !('layoutId' in e.detail), e && e.detail);
ok('pageId carried', e && e.detail.pageId === 'x_t1307sched', e && e.detail);
ok('the host now sees a DECLARED intent', e && !!e.detail.widgetId);

// ── the previously-working case must be byte-identical ─────────────────────
e = fire({ tableId: 938, rowId: 3, pageId: 'p1', widgetId: 'w1', layoutId: 'rl_x' });
eq('layout + widget unchanged', e.detail,
   { tableId: '938', rowId: '3', pageId: 'p1', layoutId: 'rl_x', widgetId: 'w1' });

// ── a bare open with no context stays UNDECLARED, so the host can drop it ───
e = fire({ tableId: 938, rowId: 3 });
eq('no context -> nothing to declare', e.detail, { tableId: '938', rowId: '3' });
ok('no widgetId invented', !('widgetId' in e.detail));

// ── a layout without a widget is still legal (pin-driven opens) ────────────
e = fire({ tableId: 938, rowId: 3, layoutId: 'rl_pin' });
eq('layout alone', e.detail, { tableId: '938', rowId: '3', layoutId: 'rl_pin' });

// ── ids are stringified, because the URL segments are strings ──────────────
e = fire({ tableId: 1216, rowId: 11, widgetId: 'w', layoutId: 'rl' });
ok('tableId stringified', e.detail.tableId === '1216');
ok('rowId stringified', e.detail.rowId === '11');

// ── guards ─────────────────────────────────────────────────────────────────
// T1484: "no event" became "no detail" -- the builder returns null and the hook
// sends nothing for it. Same outcome on screen, one layer earlier.
ok('no tableId -> nothing to open', fire({ rowId: 1, widgetId: 'w' }).detail === null);
ok('no rowId -> nothing to open', fire({ tableId: 1, widgetId: 'w' }).detail === null);
ok('rowId 0 is a real id, not absent', fire({ tableId: 1, rowId: 0 }).detail !== null);
e = fire({ tableId: 1, rowId: 2, widgetId: 'w', sectionId: 'sec' });
ok('sectionId carried', e.detail.sectionId === 'sec');
// The depth is the hook's to add and nobody else's. A caller that supplies one
// is not obeyed -- useOpenRecord spreads its own stamp LAST -- so the builder
// having no opinion here is the correct half of that contract.
ok('the builder adds no sourceDepth', !('sourceDepth' in e.detail), e.detail);

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
