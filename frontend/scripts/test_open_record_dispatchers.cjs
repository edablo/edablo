#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_open_record_dispatchers.cjs
 * T1484: ONE sender for `edablo:open-record`, and a detail that survives the trip.
 * Run: node frontend/scripts/test_open_record_dispatchers.cjs
 *
 * Why this gate is phrased as a PROPERTY and not a file list. T1305 wrote "ONE way
 * for a page widget to open a record" and was right -- while those widgets were
 * page-only. T1373 turned four of them into VIEW TYPES, which a linked widget
 * renders inside a record layout, and the second dispatcher's `sourceDepth = 0`
 * default (never overridden by any of its ten call sites) then truncated the very
 * record the widget was rendered in. A list-shaped gate ("these six widgets must
 * call the hook") would have aged exactly the same way at the seventh widget. The
 * question "does anything except the hook send this event" does not age.
 *
 * Division of labour with its neighbour: test_open_record.cjs owns the SHAPE of a
 * well-formed detail (it has pinned that since T1305/T1410 and still does, now
 * against the builder); this file owns WHO MAY SEND one. The few shape checks
 * below are the ones this ticket added -- pass-through of unknown keys and the
 * absence of a self-invented depth -- and they run the builder because the failure that started this was not
 * a crash: a detail missing `widgetId` is dropped by RecordHostStack as
 * undeclared, and nothing opens -- no error, no URL change (T1410, measured on a
 * Scheduler block click).
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const HOOK = path.join(SRC, 'hooks', 'useOpenRecord.js');
const BUILDER = path.join(SRC, 'utils', 'openRecord.js');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 260))); };

// ── who sends the event
const files = [];
(function walk(d) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = path.join(d, e.name);
    if (e.isDirectory()) walk(p);
    else if (/\.jsx?$/.test(e.name)) files.push(p);
  }
})(SRC);

const senders = [];
for (const f of files) {
  const lines = fs.readFileSync(f, 'utf8').split('\n');
  lines.forEach((line, i) => {
    // a comment describing the event is documentation, not a dispatcher
    const code = line.replace(/^\s*(\/\/|\*).*$/, '');
    if (/dispatchEvent\(\s*new CustomEvent\(\s*['"]edablo:open-record['"]/.test(code)) {
      senders.push(`${path.relative(SRC, f)}:${i + 1}`);
    }
  });
}
ok('exactly one place sends edablo:open-record', senders.length === 1, senders.join(', '));
ok('...and it is the hook that can read the nesting depth',
   senders[0] && senders[0].startsWith('hooks/useOpenRecord.js'), senders.join(', '));
ok('the hook stamps sourceDepth from the record-modal depth',
   /useRecordModalDepth\(\)/.test(fs.readFileSync(HOOK, 'utf8'))
   && /sourceDepth/.test(fs.readFileSync(HOOK, 'utf8')), 'the stamp is gone');
ok('the builder does not send anything itself',
   !/dispatchEvent/.test(fs.readFileSync(BUILDER, 'utf8')), 'utils/openRecord dispatches again');
// Comments are stripped first, and that is not a detail: the builder's own header
// EXPLAINS the `sourceDepth = 0` default it used to carry, so a regex over raw
// text reports the explanation as the offence. An assertion that cannot tell code
// from the prose describing it fails on the fix.
const codeOf = f => fs.readFileSync(f, 'utf8').split('\n')
  .map(l => l.replace(/^\s*(\/\/|\*|\/\*).*$/, '')).join('\n');
const hardCoded = files.filter(f => f !== HOOK && /sourceDepth\s*[:=]\s*\d/.test(codeOf(f)));
ok('nothing hard-codes a sourceDepth any more -- the only value comes from the hook',
   hardCoded.length === 0, hardCoded.map(f => path.relative(SRC, f)).join(', '));

// ── and the detail it builds (the module has no imports, so it runs)
const { openRecordDetail } = new Function(
  fs.readFileSync(BUILDER, 'utf8').replace(/^export /gm, '') +
  '\nreturn { openRecordDetail };')();

ok('no table -> nothing to open', openRecordDetail({ rowId: 3 }) === null);
ok('no row -> nothing to open', openRecordDetail({ tableId: 7 }) === null);
ok('no arguments at all -> nothing to open, not a crash', openRecordDetail() === null);
const d = openRecordDetail({ tableId: 7, rowId: 3, pageId: 'p1', widgetId: 'w1' });
ok('ids are strings, as RecordHostStack keys on', d.tableId === '7' && d.rowId === '3', d);
ok('T1410: widgetId rides on its own, with no layoutId in sight',
   d.widgetId === 'w1' && !('layoutId' in d), d);
ok('an absent optional key is absent, not null',
   !('sectionId' in d) && !('layoutId' in d), d);
const nav = openRecordDetail({ tableId: 1, rowId: 2, rowIds: [2, 5], rowIndex: 0 });
ok('unknown keys survive -- RecordHostStack reads rowIds/rowIndex from callers '
   + 'this builder never hears about by name',
   Array.isArray(nav.rowIds) && nav.rowIds.length === 2 && nav.rowIndex === 0, nav);
ok('the builder adds no sourceDepth of its own -- that is the hook\'s job alone',
   !('sourceDepth' in nav), nav);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
