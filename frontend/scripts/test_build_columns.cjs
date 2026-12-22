#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_build_columns.cjs
 * T1479: the column model of a table widget, asked directly.
 * Run: node frontend/scripts/test_build_columns.cjs   (plain node, stubs only)
 *
 * `buildColumns` was 184 lines nested inside useTableData, so the only way to
 * ask "what columns does this config produce?" was to mount a hook. Now it is
 * a pure function and these are the branches whose comments explain WHY they
 * exist -- exactly the ones a later tidy-up would delete as redundant:
 *
 *   - a column config that outlived its table (ids with no schema entry)
 *   - roleAccess hiding a field from the viewing role
 *   - the AutoNumber sort default, and the three things that must suppress it
 *   - ghost columns, which are DELIBERATELY narrower than the ride-along set
 *
 * Each assertion is paired with a case that must come out DIFFERENT, because a
 * model that returned the same thing for both would satisfy a one-sided test.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

// The real source, with its imports replaced by stubs -- the logic under test
// is the file's, not a copy.
let src = fs.readFileSync(path.join(SRC, 'utils/buildColumns.js'), 'utf8');
src = src.split('\n').filter(l => !l.startsWith('import ')).join('\n').replace('export function', 'function');
const computeColumnModel = new Function(
  'ch', 'brHex', 'numFmtFromSchema', 'BR_FIELD_TYPE_MAP', 'LINKED_FIELDS', 'fmtLinked',
  'buildDynColumnDef', 'resolveProgressMode', 'sortingFnForUidt', 'readRaw',
  src + '\n; return computeColumnModel;')(
  { accessor: (_fn, o) => ({ ghost: true, id: o && o.id }) },
  (c) => '#' + c, () => ({}),
  { AutoNumber: 'number', SingleLineText: 'text', Number: 'number' },
  {}, (v) => String(v), (id) => ({ id }), () => 'value', () => 'alpha', () => null);

const schema = (extra = {}) => ({ uidt: 'SingleLineText', title: 'T', ...extra });

// --- a config that outlived its table --------------------------------------
let m = computeColumnModel({ colOrder: ['field_1', 'field_gone'], columns: { field_1: {}, field_gone: {} } },
                           { field_1: schema() });
ok('ids with no schema entry are dropped', m.colOrder.join() === 'field_1', m.colOrder);
m = computeColumnModel({ colOrder: ['field_gone'], columns: { field_gone: {} } }, { field_9: schema() });
ok('...and when NOTHING survives, the table opens on the live fields',
   m.colOrder.join() === 'field_9', m.colOrder);
// CONTROL: with no schemaMap at all the old pass-through must survive.
m = computeColumnModel({ colOrder: ['field_1', 'field_gone'], columns: {} }, {});
ok('CONTROL: no schemaMap -> ids pass through untouched',
   m.colOrder.join() === 'field_1,field_gone', m.colOrder);

// --- roleAccess ------------------------------------------------------------
const cfg2 = { colOrder: ['field_1', 'field_secret'], columns: { field_1: {}, field_secret: {} } };
const sch2 = { field_1: schema(), field_secret: schema() };
const meta = { field_secret: { roleAccess: ['role9'] } };
m = computeColumnModel(cfg2, sch2, { viewRoles: ['role2'], fieldMeta: meta });
ok('a role-blocked field disappears for a role not listed', m.colOrder.join() === 'field_1', m.colOrder);
m = computeColumnModel(cfg2, sch2, { viewRoles: ['role9'], fieldMeta: meta });
ok('CONTROL: a listed role still sees it', m.colOrder.includes('field_secret'), m.colOrder);
m = computeColumnModel(cfg2, sch2, { viewRoles: ['owner'], fieldMeta: meta });
ok('CONTROL: owner is untouched by roleAccess', m.colOrder.includes('field_secret'), m.colOrder);

// --- the AutoNumber sort default and its three suppressors -----------------
const cfgAuto = { colOrder: ['field_a'], columns: { field_a: {} } };
const schAuto = { field_a: schema({ uidt: 'AutoNumber' }) };
m = computeColumnModel(cfgAuto, schAuto, {});
ok('an AutoNumber column seeds the default sort',
   !!m.sortingInit && m.sortingInit[0].id === 'field_a' && m.sortingInit[0].desc === true, m.sortingInit);
ok('CONTROL: a setup sort suppresses it',
   computeColumnModel(cfgAuto, schAuto, { setupSort: [{ id: 'x' }] }).sortingInit === null);
ok('CONTROL: a manual-order-bound view suppresses it',
   computeColumnModel(cfgAuto, schAuto, { manualOrderBound: true }).sortingInit === null);
// CONTROL: a sort the USER saved must suppress the default too. This needs a
// readRaw that answers, which the shared stub above deliberately does not --
// another session pointed out that this was the one branch of the guard my
// fixtures could not reach, and it is the branch whose failure would silently
// overwrite the user's own sort on every load.
const withSaved = new Function(
  'ch', 'brHex', 'numFmtFromSchema', 'BR_FIELD_TYPE_MAP', 'LINKED_FIELDS', 'fmtLinked',
  'buildDynColumnDef', 'resolveProgressMode', 'sortingFnForUidt', 'readRaw',
  src + '\n; return computeColumnModel;')(
  { accessor: (_fn, o) => ({ ghost: true, id: o && o.id }) },
  (c) => '#' + c, () => ({}), { AutoNumber: 'number' }, {}, (v) => String(v),
  (id) => ({ id }), () => 'value', () => 'alpha', () => '[{"id":"field_x"}]');
ok('CONTROL: a sort the user saved suppresses the AutoNumber default',
   withSaved(cfgAuto, schAuto, { allowUserSort: true, LS_SORT_KEY: 'k' }).sortingInit === null);
ok('...and without allowUserSort the saved value is ignored, as before',
   withSaved(cfgAuto, schAuto, { allowUserSort: false, LS_SORT_KEY: 'k' }).sortingInit !== null);

ok('CONTROL: a plain text column seeds nothing',
   computeColumnModel({ colOrder: ['field_1'], columns: { field_1: {} } }, { field_1: schema() }, {}).sortingInit === null);

// --- ghost columns ---------------------------------------------------------
const cfgG = { colOrder: ['field_1', 'field_h'], columns: { field_1: {}, field_h: { visible: false } } };
const schG = { field_1: schema(), field_h: schema() };
m = computeColumnModel(cfgG, schG, { setupSort: [{ id: 'field_h' }] });
ok('a HIDDEN sort field gets a ghost column', m.ghostIds.join() === 'field_h', m.ghostIds);
m = computeColumnModel(cfgG, schG, { setupSort: [{ id: 'field_1' }] });
ok('CONTROL: a VISIBLE sort field gets none', m.ghostIds.length === 0, m.ghostIds);
m = computeColumnModel(cfgG, schG, { setupSort: [{ id: 'field_absent' }] });
ok('CONTROL: a sort field with no schema gets none either', m.ghostIds.length === 0, m.ghostIds);

// --- the in-place timezone map, split into two operations ------------------
m = computeColumnModel({ colOrder: ['field_tz', 'field_1'], columns: { field_tz: {}, field_1: {} } },
                       { field_tz: schema({ date_force_timezone: 'Europe/Warsaw' }), field_1: schema() });
ok('a field with a forced timezone lands in forceTzSet', m.forceTzSet.field_tz === 'Europe/Warsaw', m.forceTzSet);
ok('...and one without lands in forceTzUnset (the old `delete`)',
   m.forceTzUnset.includes('field_1'), m.forceTzUnset);

// --- locked columns --------------------------------------------------------
m = computeColumnModel({ colOrder: ['field_1'], columns: { field_1: { locked: true } } }, { field_1: schema() });
ok('locked columns are collected', m.cfgLocked && m.cfgLocked.field_1 === true, m.cfgLocked);
ok('CONTROL: an empty column config yields no locked map at all',
   computeColumnModel({ colOrder: ['field_1'], columns: {} }, { field_1: schema() }).cfgLocked === null);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
