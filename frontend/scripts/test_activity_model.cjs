#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_activity_model.cjs -- T1537.
 * Run: node frontend/scripts/test_activity_model.cjs   (plain node)
 *
 * Guards widgets/Activity/activityModel.js: which SHAPE an activity row takes.
 * Every assertion is paired with the case that must come out differently -- the
 * whole job of this module is telling three kinds of entry apart, so a one-way
 * assertion proves nothing about it.
 *
 * The two a later tidy-up would delete, and why they stay:
 *   - a create/delete whose `row` was stripped by retention (T1146) is
 *     detail:'none', NOT an empty diff. It looks like missing data and is the
 *     correct rendering of an old entry.
 *   - `duplicated_from` is provenance sitting among field keys; rendering it as a
 *     field would invent a column called "duplicated_from" in the feed.
 */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const SRC = path.join(ROOT, 'frontend', 'src');

// T2425 (KL-1204): loaded through src_module.cjs, not `esbuild --bundle`. Bundling
// parses the package.json of EVERY ancestor directory, so a zero-byte one above the
// worktree failed this test before a line of it ran. src_module FOLLOWS relative
// imports, so the graph is still the real one (no stubs: it has no bare imports).
const { loadModule } = require('./src_module.cjs');
const MOD = loadModule(path.join(SRC, 'widgets/Activity/activityModel.js'));
if (MOD.__error) {
  console.error('could not load the module under test:\n' + MOD.__error);
  process.exit(2);
}
const { describeEntry, summaryFor, sinceFor, WINDOWS } = MOD;

let pass = 0; const failed = [];
const ok = (n, c, d) => { if (c) { pass++; console.log('  OK   ' + n); }
  else { failed.push(n); console.log('  FAIL ' + n + (d !== undefined ? '  -- ' + JSON.stringify(d) : '')); } };

const TITLES = { field_1: 'Client', field_2: 'Amount' };

console.log('=== an UPDATE renders as field diffs ===');
{
  const d = describeEntry({ action: 'update', changes: { field_1: { old: 'a', new: 'b' } } }, TITLES);
  ok('detail is diff', d.detail === 'diff', d.detail);
  ok('the field gets its live name', d.diffs[0].name === 'Client', d.diffs[0]);
  ok('old and new both travel', d.diffs[0].diff.old === 'a' && d.diffs[0].diff.new === 'b');
  ok('nothing is counted as redacted', d.redactedCount === 0);
  // The pair: a field the server masked.
  const r = describeEntry({ action: 'update', changes: { field_1: { redacted: true } } }, TITLES);
  ok('a masked field is counted', r.redactedCount === 1, r);
  ok('...and still names the field', r.diffs[0].name === 'Client');
  // T2508: never `field_9` on the screen -- but while the titles load, nothing is called deleted
  const nine = (diff, titles = TITLES) => describeEntry({ action: 'update', changes: { field_9: diff } }, titles).diffs[0].name;
  ok('a field with no live title is called deleted', nine({ old: 1, new: 2 }) === 'Deleted field');
  ok('...a masked one hidden', nine({ redacted: true }) === 'Hidden field');
  ok('...and without titles its key stays', nine({ old: 1, new: 2 }, null) === 'field_9' && nine({ old: 1, new: 2 }, {}) === 'field_9');
  const gone = describeEntry({ action: 'delete', changes: { row: { field_1: 'Acme', field_9: 22861 } } }, TITLES);
  ok('a deleted record leaves out the value of a deleted field', gone.diffs.length === 1 && gone.diffs[0].name === 'Client', gone);
  ok('...and one with nothing else left says only that it happened',
     describeEntry({ action: 'delete', changes: { row: { field_9: 1 } } }, TITLES).detail === 'none');
}

console.log('\n=== a CREATE/DELETE renders the row, new-only ===');
{
  const d = describeEntry({ action: 'create', changes: { row: { field_1: 'Acme', field_2: 10 } } }, TITLES);
  ok('detail is row', d.detail === 'row', d.detail);
  ok('values arrive as new-only', d.diffs[0].diff.new === 'Acme' && !('old' in d.diffs[0].diff), d.diffs[0]);
  ok('the kind is kept', d.kind === 'create');
  const masked = describeEntry({ action: 'delete', changes: { row: { field_1: { redacted: true }, field_2: 3 } } }, TITLES);
  ok('a masked value inside row is marked', masked.diffs[0].diff.redacted === true);
  ok('...and counted', masked.redactedCount === 1, masked.redactedCount);
  ok('a free value beside it survives', masked.diffs[1].diff.new === 3);
}

console.log('\n=== retention leaves entries with nothing to show, and that is correct ===');
{
  const stripped = describeEntry({ action: 'create', changes: {} }, TITLES);
  ok('an empty payload is detail:none', stripped.detail === 'none', stripped);
  ok('...with no diffs at all', stripped.diffs.length === 0);
  const emptyRow = describeEntry({ action: 'delete', changes: { row: {} } }, TITLES);
  ok('an empty row is detail:none too', emptyRow.detail === 'none', emptyRow);
  // The pair -- proving 'none' is about the payload, not about the action.
  const kept = describeEntry({ action: 'create', changes: { row: { field_1: 'x' } } }, TITLES);
  ok('control: the same action WITH a payload is detail:row', kept.detail === 'row');
  ok('a missing changes object is detail:none', describeEntry({ action: 'update' }, TITLES).detail === 'none');
}

console.log('\n=== T2494: only what a person can recognise ===');
{
  const d = describeEntry({ action: 'delete', changes: { row: { id: 7, order: '258', trashed: false, created_on: 'x', field_1: 'Acme', field_2: null } } }, TITLES);
  ok('the columns of the database row stay out, and empty fields too', d.diffs.map(x => x.key).join() === 'field_1', d.diffs);
  const no = describeEntry({ action: 'delete', changes: { row: { field_1: false, field_2: 0 } } }, TITLES);
  ok('an unticked box and a zero are values', no.diffs.length === 2, no);
  ok('nothing left to show is detail:none', describeEntry({ action: 'delete', changes: { row: { id: 7, field_1: '' } } }, TITLES).detail === 'none');
  ok('a save that changed nothing is detail:same', describeEntry({ action: 'update', changes: { field_2: { old: 4, new: 4 } } }, TITLES).detail === 'same');
  const mix = describeEntry({ action: 'update', changes: { field_1: { old: 'a', new: 'a' }, field_2: { old: 4, new: 20 } } }, TITLES);
  ok('...and beside a real change the unchanged field is left out', mix.detail === 'diff' && mix.diffs.length === 1 && mix.diffs[0].key === 'field_2', mix);
  ok('a masked change is never called unchanged', describeEntry({ action: 'update', changes: { field_1: { redacted: true } } }, TITLES).detail === 'diff');
}

console.log('\n=== provenance is not a field ===');
{
  const d = describeEntry({ action: 'create', changes: { duplicated_from: 41, field_1: { old: null, new: 'x' } } }, TITLES);
  ok('duplicated_from does not become a row', d.diffs.every(x => x.key !== 'duplicated_from'), d.diffs.map(x => x.key));
  ok('the real field still renders', d.diffs.some(x => x.key === 'field_1'));
  // T2494: this one took the whole widget down ("Cannot use 'in' operator to search for 'old' in baserow_trash").
  const restored = describeEntry({ action: 'restore', changes: { source: 'baserow_trash' } }, TITLES);
  ok('a restore that only names its source is detail:none', restored.detail === 'none' && !restored.diffs.length, restored);
  const mixed = describeEntry({ action: 'update', changes: { source: 'baserow_trash', __origin__: { via: 'x' }, field_1: { old: 'a', new: 'b' } } }, TITLES);
  ok('provenance beside a field change leaves only the field', mixed.diffs.length === 1 && mixed.diffs[0].key === 'field_1', mixed);
  const only = describeEntry({ action: 'create', changes: { duplicated_from: 41 } }, TITLES);
  ok('an entry that is ONLY provenance shows no diff', only.detail === 'none', only);
}

console.log('\n=== summaries say what happened ===');
{
  ok('create', summaryFor('create', 0) === 'created a record');
  ok('delete', summaryFor('delete', 0) === 'deleted a record');
  ok('restore', summaryFor('restore', 0) === 'restored a record');
  ok('one field is singular', summaryFor('update', 1) === 'changed 1 field', summaryFor('update', 1));
  ok('two fields are plural', summaryFor('update', 2) === 'changed 2 fields', summaryFor('update', 2));
}

console.log('\n=== the time window is a real instant ===');
{
  const now = Date.UTC(2026, 8, 10, 12, 0, 0);
  ok('today is 24h back', sinceFor('today', now) === new Date(now - 24 * 3600e3).toISOString());
  ok('7d is further back than today', sinceFor('7d', now) < sinceFor('today', now));
  ok('30d is furthest', sinceFor('30d', now) < sinceFor('7d', now));
  ok('an unknown window falls back to a listed one',
     WINDOWS.some(w => sinceFor('nonsense', now) === sinceFor(w.value, now)), sinceFor('nonsense', now));
}

console.log();
console.log(`${pass} passed, ${failed.length} failed` + (failed.length ? ': ' + failed.join(', ') : ''));
process.exit(failed.length ? 1 : 0);
