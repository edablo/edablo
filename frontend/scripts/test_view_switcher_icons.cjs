#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_view_switcher_icons.cjs (T1467)
 *
 * The view switcher must not keep its own idea of what a view type looks like.
 *
 * It did, for nine types, frozen on 2026-08-10 while the registry grew to
 * thirteen. The six added since -- timeline, tree, scheduler, matrix, route,
 * pivot -- all fell through to the Table2 fallback, so the switcher told the
 * user "you are in a table" while they were in a scheduler, on the button AND
 * in the menu. Nothing failed: a fallback is not an error, it is an answer.
 *
 * The rule this guards is the project's "one source" one (T963/T964): two maps
 * of the same thing drift at the next addition, and the drift is invisible
 * because the stale copy still returns something plausible.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const read = (r) => fs.readFileSync(path.join(SRC, r), 'utf8');
let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + String(extra).slice(0, 200))); };

const sw = read('components/ViewSwitcher.jsx');
const vt = read('widgets/viewTypes.js');

ok('the switcher reads the view-type registry', /PLANNED_VIEW_TYPES/.test(sw),
   'ViewSwitcher does not import the registry');
ok('the switcher keeps no icon map of its own',
   !/const\s+TYPE_ICON\s*=/.test(sw) && !/\bICON_BY_TYPE\b/.test(sw),
   'a second icon map is back -- it will go stale at the next view type');

// Every type the registry declares must carry an Icon, or the switcher's
// fallback silently answers for it.
const types = [...vt.matchAll(/type:\s*'([a-z_]+)',\s*label:\s*'[^']*',\s*Icon:\s*([A-Za-z0-9]+)/g)];
ok('the registry declares view types with icons', types.length >= 13, types.length);
const noIcon = [...vt.matchAll(/\{\s*type:\s*'([a-z_]+)'[^}]*\}/g)]
  .map(m => m[0]).filter(e => !/Icon:/.test(e));
ok('every registry entry carries an Icon', noIcon.length === 0, noIcon.join(' | '));

// The fallback must still exist -- an unknown type has to render SOMETHING.
ok('an unknown type still falls back rather than crashing', /\|\|\s*Table2/.test(sw),
   'no fallback: an unregistered type would render undefined as a component');

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
