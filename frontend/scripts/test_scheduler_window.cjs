// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_scheduler_window.cjs (T1572)
 *
 * Two assertions, and the SECOND one is the ticket.
 *
 * A time window on the Scheduler's fetch is easy to add and easy to get wrong in
 * two ways that both look like success:
 *
 *   1. `windowWhere` (gte AND lte on the start field) is the obvious reuse -- the
 *      calendar already has it. But a calendar entry is a POINT and a scheduler
 *      block is an INTERVAL, so that condition drops every block that started
 *      before the window and reaches into it. A job running since last week
 *      disappears from this week's board. Nothing errors; the board shows less.
 *
 *   2. Narrowing the rows also narrows the LANES, because the fallback lane list
 *      was derived from the fetched rows. Then scrolling the timeline makes
 *      resources come and go, and the blocks still on screen appear to MOVE
 *      rather than to be hidden -- which T1404 refused in as many words.
 *
 * The naive fix passes every other test in this repo and fails these. That is
 * the whole reason this file exists rather than a note in the ticket.
 *
 * Pure node, no framework, the shape the rest of frontend/scripts uses. The
 * condition TREE is asserted directly (toWhereString is stubbed to identity),
 * plus a source-text check that the real compiler is what the tree is handed to
 * -- an assertion on a tree that never reaches the server would prove nothing.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

let pass = 0, fail = 0;
function ok(label, cond, detail) {
  if (cond) { pass++; console.log('PASS  ' + label); }
  else { fail++; console.log('FAIL  ' + label + (detail ? '  -- ' + detail : '')); }
}

function block(lines, prefix, endLine) {
  const i = lines.findIndex(l => l.startsWith(prefix));
  if (i < 0) throw new Error('source block not found: ' + prefix);
  let j = i;
  while (j < lines.length && lines[j] !== endLine) j++;
  if (j >= lines.length) throw new Error('end of block not found for: ' + prefix);
  return lines.slice(i, j + 1).join(NL);
}

const constSrc = fs.readFileSync(path.join(SRC, 'widgets/Calendar/constants.js'), 'utf8');
const cLines = constSrc.replace(/^export /gm, '').split(NL);

const harness = [
  block(cLines, 'const CAL_DATE_UIDTS', "export const CAL_DATE_UIDTS = ['Date', 'DateTime', 'CreatedTime', 'LastModifiedTime', 'FormulaDate'];".replace(/^export /, '')),
  block(cLines, 'const windowWhere', '};'),
  block(cLines, 'const overlapWhere', '};'),
  // T1572 fix: the RESOLVER is now exercised, not merely grepped for. `block`
  // matches on the line prefix, so overlapWhere (above) and overlapWhereForSchema
  // are found by their own first lines.
  block(cLines, 'const fieldByAnyId', '};'),
  block(cLines, 'const overlapWhereForSchema', '};'),
].join(NL);

// The real asFieldId strips a `field_` prefix and returns null for junk; the real
// toWhereString compiles the tree to JSON. Only the second is stubbed, and only
// so the tree itself can be read -- see the header.
const asFieldId = (v) => {
  if (v == null || v === '') return null;
  const n = Number(String(v).replace(/^field_/, ''));
  return Number.isFinite(n) ? n : null;
};
const toWhereString = (tree) => tree;
const scope = { CAL_DATE_UIDTS: null, windowWhere: null, overlapWhere: null,
                overlapWhereForSchema: null };
// eslint-disable-next-line no-new-func
new Function('asFieldId', 'toWhereString', 'scope', harness + NL
  + 'scope.CAL_DATE_UIDTS = CAL_DATE_UIDTS; scope.windowWhere = windowWhere; scope.overlapWhere = overlapWhere;'
  + ' scope.overlapWhereForSchema = overlapWhereForSchema;')(
  asFieldId, toWhereString, scope);
const { overlapWhere, overlapWhereForSchema } = scope;

const FROM = '2026-09-07', TO = '2026-09-13';
const t = overlapWhere(11, 'DateTime', 22, 'DateTime', FROM, TO);

// ---- 1. the start bound is an UPPER bound, never a lower one ---------------
const startCond = (t.conditions || []).find(c => c.field === 'field_11');
ok('the start field carries lte (the window is an overlap test, not a range)',
   !!startCond && startCond.operator === 'lte' && startCond.value === TO,
   JSON.stringify(startCond));
ok('the start field carries NO gte -- that is the spelling that drops a block '
   + 'starting before the window',
   !(t.conditions || []).some(c => c.field === 'field_11' && c.operator === 'gte'));

// ---- 2. the end bound is a lower bound OR-ed with "still running" ----------
const grp = (t.conditions || []).find(c => c.type === 'group');
ok('the end field sits in an OR group', !!grp && grp.logicalOperator === 'or',
   JSON.stringify(grp));
ok('one arm is end >= window start',
   !!grp && grp.conditions.some(c => c.field === 'field_22' && c.operator === 'gte' && c.value === FROM));
ok('the other arm is "end is empty" -- an open-ended block is exactly what a '
   + 'scheduler exists to show, and a plain range hides it',
   !!grp && grp.conditions.some(c => c.field === 'field_22' && c.operator === 'empty'));

// ---- 3. no end field configured => a block IS a point ----------------------
const pointT = overlapWhere(11, 'DateTime', null, null, FROM, TO);
ok('with no end field the plain window is used (tighter and correct for a point)',
   !!pointT && (pointT.conditions || []).length === 2
   && pointT.conditions.every(c => c.field === 'field_11')
   && pointT.conditions.some(c => c.operator === 'gte')
   && pointT.conditions.some(c => c.operator === 'lte'),
   JSON.stringify(pointT));

// ---- 4. a non-date field yields no window at all, never a broken one -------
ok('a non-date start field yields no window (pre-T790 full fetch: slower, never wrong)',
   overlapWhere(11, 'SingleLineText', 22, 'DateTime', FROM, TO) === '');
ok('a missing bound yields no window', overlapWhere(11, 'DateTime', 22, 'DateTime', '', TO) === '');

// ---- 5. the tree really is handed to the compiler --------------------------
ok('overlapWhere compiles through toWhereString (a tree that never reaches the '
   + 'server would make every assertion above vacuous)',
   /const overlapWhere[\s\S]*?return toWhereString\(\{/.test(constSrc));

// ---- 6. THE ONE THAT THE NAIVE FIX FAILS ----------------------------------
// T1654: read the widget's DIRECTORY. Measured: moving the marker this file
// looks for into a sibling -- behaviour identical, and what the function-size
// ratchet pushes a growing widget to do -- turned this red. The extraction below
// searches for a marker, so extra files are harmless; only the block it finds is
// ever evaluated.
const _schedulerDir = path.join(SRC, 'widgets/Scheduler');
const schedSrc = fs.readdirSync(_schedulerDir).filter(f => /\.(js|jsx)$/.test(f)).sort()
  .map(f => fs.readFileSync(path.join(_schedulerDir, f), 'utf8')).join(String.fromCharCode(10));
const resourcesMemo = schedSrc.slice(schedSrc.indexOf('const resources = useMemo('));
// Comment lines go first. The block EXPLAINS why it no longer reads `rows`, so a
// raw text search finds the word in the sentence saying it is not used -- the
// check reading its own explanation as a violation, which cost a run here and
// again in T1595's palette guard and T1603's overlay gate on the same day.
const memoDeps = resourcesMemo.slice(0, resourcesMemo.indexOf('  const schemaMap'))
  .split(NL).filter(l => !l.trim().startsWith('//')).join(NL);
ok('the lane list does NOT read the fetched rows -- they now carry the window, '
   + 'so lanes would come and go as the timeline scrolls (T1404)',
   !/\brows\b/.test(memoDeps), memoDeps.split(NL).slice(-2).join(' | '));
ok('the lane list reads the separate window-free source instead',
   /\blaneValues\b/.test(memoDeps));
ok('that source is fetched by its own hook, not derived from the board rows',
   /useFieldLanes\(/.test(schedSrc) && fs.existsSync(path.join(SRC, 'hooks/useFieldLanes.js')));
ok('the window is built from the SCHEMA, so the first load is narrowed too',
   /whereFromSchema/.test(schedSrc));
ok('the refetch key comes from the window, not from the function identity (KL-698)',
   /useSchedulerWindow\(win,/.test(schedSrc)
   && /whereFromSchema,\s*whereKey,/.test(schedSrc)
   && /whereKey:\s*`\$\{from\}:\$\{to\}`/.test(
        fs.readFileSync(path.join(SRC, 'widgets/Scheduler/useSchedulerWindow.js'), 'utf8')));

// ---- 7. THE RESOLVER, CALLED -- not grepped for ---------------------------
// Assertion 6's last line checks that the SOURCE mentions `whereFromSchema`.
// That is a check on the shape of the code, and it stayed green for the whole
// life of a resolver that returned '' every single time: the schema this widget
// is handed spells ids `field_15406`, the lookup compared them against the
// config id with its prefix STRIPPED, and nothing ever matched. Measured on the
// running build before the fix -- ten consecutive row requests, none carrying a
// window. So the window is now asserted by CALLING the resolver, in both
// spellings, with the reverse control beside it.
const PRE  = [{ id: 'field_11', uidt: 'DateTime' }, { id: 'field_22', uidt: 'DateTime' }];
const BARE = [{ id: 11, uidt: 'DateTime' }, { id: 22, uidt: 'DateTime' }];

const wPre  = overlapWhereForSchema('field_11', 'field_22', FROM, TO)(PRE);
ok('resolver: a PREFIXED schema (what /api/baserow/tables/N/fields really returns) '
   + 'yields a window', !!wPre && wPre !== '', JSON.stringify(wPre));
ok('resolver: that window is the OVERLAP tree, not the plain range',
   !!wPre && (wPre.conditions || []).some(c => c.type === 'group'), JSON.stringify(wPre));

const wBare = overlapWhereForSchema('field_11', 'field_22', FROM, TO)(BARE);
ok('resolver: a BARE schema yields the same window -- the comment promises both '
   + 'spellings and now the code keeps that promise',
   JSON.stringify(wBare) === JSON.stringify(wPre), JSON.stringify(wBare));

const wCross = overlapWhereForSchema(11, 22, FROM, TO)(PRE);
ok('resolver: config ids in the OTHER spelling than the schema still resolve',
   JSON.stringify(wCross) === JSON.stringify(wPre), JSON.stringify(wCross));

// Reverse controls: without these the three above would also pass a resolver
// that ignored its arguments and always returned a window.
ok('reverse control: a schema without the start field yields NO window',
   overlapWhereForSchema('field_99', 'field_22', FROM, TO)(PRE) === '');
ok('reverse control: an empty schema yields NO window',
   overlapWhereForSchema('field_11', 'field_22', FROM, TO)([]) === '');
ok('reverse control: a non-date start field yields NO window, even when found',
   overlapWhereForSchema('field_11', 'field_22', FROM, TO)(
     [{ id: 'field_11', uidt: 'SingleLineText' }, { id: 'field_22', uidt: 'DateTime' }]) === '');

console.log('');
console.log(pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
