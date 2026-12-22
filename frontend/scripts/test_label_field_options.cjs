#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_label_field_options.cjs
 * T1473: a label picker can express every value a saved config may hold.
 * Run: node frontend/scripts/test_label_field_options.cjs
 *
 * The bug was invisible from the widget's side: the renderer resolves
 * `field(labelFieldId) || primary`, so the board drew the right label while the
 * designer's Select had no option matching the stored id -- and once its options
 * settle, the orphan guard marks a WORKING field as "not in the list any more".
 * So the assertion that matters is not "primary appears in the list" but the
 * lookup the Select actually performs: given a config holding the primary id,
 * does an option match it? That is checked by running the real module.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'components', 'widgetConfig', 'labelFieldOptions.js');
const CFG = ['Scheduler', 'Matrix', 'RouteMap', 'Scanner'].map(w =>
  [w, path.join(__dirname, '..', 'src', 'widgets', w, 'Config.jsx')]);
// T1606: one reporter, and one rule -- truncate the ENTRY, never the COUNT.
// The copy that stood here cut `extra` at 240 characters, and `extra` is where a
// rule puts its LIST of violations: fourteen findings printed as four and a half,
// with nothing to say the rest existed.
const R = require('./gate_report.cjs').makeReport();
const ok = R.ok;

// the module has no imports on purpose -- strip `export` and it runs as-is
const { labelFieldOptions } = new Function(
  fs.readFileSync(SRC, 'utf8').replace(/^export /gm, '') +
  '\nreturn { labelFieldOptions };')();

const FIELDS = [
  { id: 'field_15320', title: 'Name', primary: true },
  { id: 'field_15321', title: 'Status' },
  { id: 'field_15322', title: 'Owner', primary: false },
];

// 1. the shape every caller relies on
const opts = labelFieldOptions(FIELDS);
ok('the empty value comes first', opts[0] && opts[0].value === '', opts[0]);
ok('and carries the default meaning', opts[0].label === 'Primary field', opts[0].label);
ok('a caller can say what empty means here',
   labelFieldOptions(FIELDS, '— none —')[0].label === '— none —',
   labelFieldOptions(FIELDS, '— none —')[0].label);

// 2. THE BUG: no field is filtered out, so the Select's lookup finds the stored id
ok('every field is offered, primary included', opts.length === FIELDS.length + 1, opts.length);
const stored = 'field_15320';   // the sandbox config that started this (x_t1307sched)
ok('a config holding the PRIMARY field id now matches an option',
   opts.some(o => String(o.value) === String(stored)),
   opts.map(o => o.value).join(','));
ok('the primary field says which one it is',
   opts.find(o => o.value === 'field_15320').label === 'Name (primary)',
   opts.find(o => o.value === 'field_15320').label);
ok('an ordinary field is left alone',
   opts.find(o => o.value === 'field_15321').label === 'Status',
   opts.find(o => o.value === 'field_15321').label);
ok('primary:false is ordinary, not a third state',
   opts.find(o => o.value === 'field_15322').label === 'Owner',
   opts.find(o => o.value === 'field_15322').label);

// 3. it is called while fields are still loading, so it must survive nothing
ok('undefined fields -> just the empty entry', labelFieldOptions(undefined).length === 1);
ok('a non-array -> just the empty entry', labelFieldOptions(null).length === 1);
ok('an empty list -> just the empty entry', labelFieldOptions([]).length === 1);

// 4. all four configs go through it, and none kept its own copy
for (const [name, file] of CFG) {
  const src = fs.readFileSync(file, 'utf8');
  // T1777: assert the CALL, not the variable it lands in. This pinned
  // `labelOpts = labelFieldOptions(` and went red when the scanner's picker moved
  // to its own Display chapter and passed the helper's result straight to the
  // control -- same helper, same guarantee, no `labelOpts` const. A gate that
  // names a local variable is testing how the code was WRITTEN, not what it
  // does, and it fails the first honest refactor.
  ok(`${name}/Config.jsx builds its label options with the shared helper`,
     /labelFieldOptions\s*\(/.test(src), 'still building its own list');
  ok(`${name}/Config.jsx no longer hides the primary field from a picker`,
     !/filter\(\s*f\s*=>\s*!f\.primary\s*\)/.test(src), 'a !f.primary filter is back');
}

console.log(`\n${R.pass} passed, ${R.fail} failed`);
process.exit(R.fail ? 1 : 0);
