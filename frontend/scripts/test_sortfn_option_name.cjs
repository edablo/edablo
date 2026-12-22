#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_sortfn_option_name.cjs
 * Regression guard for the column option NAME that carries our comparator — T1219.
 * Run: node frontend/scripts/test_sortfn_option_name.cjs   (plain node, no framework)
 *
 * Why a test about a KEY and not about a comparator: the comparator
 * (utils/sortingFns.js) was correct the whole time. What broke was the edge —
 * @tanstack/table-core v9 renamed the column option `sortingFn` (v8) to `sortFn`,
 * we kept emitting the v8 name, and v9 answered `sortFns[undefined]` -> falls back
 * to `sortFn_basic` (bare `>`/`<`, i.e. UTF-16 code points for strings). Natural
 * order AND the reader's alphabet (T156/T1090/T1101) both vanished, silently:
 * `sortingFn` is a legal object key, so esbuild, edablo-lint and CI all stayed green.
 *
 * So this asserts the HANDSHAKE, against the installed TanStack, not a copy of it:
 *   - the key our sources actually emit is the key v9 actually resolves;
 *   - the v8 key does NOT resolve (proves the assertion above can fail);
 *   - and the whole chain still produces natural + locale order end to end.
 * It therefore breaks both ways: if we rename back, and if a TanStack upgrade
 * renames the option again.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs   = require('fs');
const path = require('path');
const url  = require('url');
const NL   = String.fromCharCode(10);
const SRC  = path.join(__dirname, '..', 'src');

let pass = 0, fail = 0;
const ok  = (cond, msg) => { if (cond) { pass++; } else { fail++; console.error('FAIL: ' + msg); } };
const eq  = (a, b, msg) => ok(a === b, msg + '  (got ' + JSON.stringify(a) + ', want ' + JSON.stringify(b) + ')');

// -- REAL comparator out of the real source (same trick as test_levels_chain) --
const sortSrc = fs.readFileSync(path.join(SRC, 'utils/sortingFns.js'), 'utf8')
  .replace(/export const/g, 'const').replace(/export function/g, 'function');
const { localeTextSort, sortingFnForUidt } = new Function(
  sortSrc + NL + 'return { localeTextSort, sortingFnForUidt };')();

// -- The option key the column builders ACTUALLY emit --------------------------
// Matches both spellings in use: shorthand `{ sortFn }` and `{ sortFn: _gSortFn }`.
const KEY_RE = /\(\s*(?:sortFn|_gSortFn)\s*\?\s*\{\s*([A-Za-z_$][\w$]*)\s*(?::\s*[A-Za-z_$][\w$]*\s*)?\}/;
const emitted = [
  ['hooks/tableColumnDefs.jsx', 'visible columns'],
  // T1479: the ghost-column code moved out of the hook into the pure column
  // model. The contract is unchanged; only the file holding it is. This list
  // is a set of PATHS, so an extraction silently empties it -- the failure
  // reads 'option in use: null', i.e. 'TanStack drops our comparator',
  // when it actually means 'the test is looking where the code no longer is'.
  ['utils/buildColumns.js',     'ghost sort columns (T195 S8/S9)'],
].map(([rel, what]) => {
  const m = fs.readFileSync(path.join(SRC, rel), 'utf8').match(KEY_RE);
  ok(!!m, 'could not find the sort-fn column option in ' + rel + ' — did the column def change shape?');
  return { rel, what, key: m && m[1] };
});
// Both builders must agree: a split here means one path sorts and the other does not.
eq(emitted[0].key, emitted[1].key, 'the two column builders emit the SAME option key');

(async () => {
  // Deep import: column_getSortFn is internal to the package (not re-exported from
  // the root), and resolving it off the package's own main entry keeps this working
  // wherever node_modules lives — including the worktree symlink.
  const distDir = path.dirname(require.resolve('@tanstack/table-core'));
  const utils = await import(url.pathToFileURL(
    path.join(distDir, 'features/row-sorting/rowSortingFeature.utils.js')).href);
  const { column_getSortFn } = utils;
  ok(typeof column_getSortFn === 'function',
     'TanStack no longer exposes column_getSortFn at the expected path — resolution moved, re-check the option name by hand');

  // No sortFns registered, exactly like TableGrid's tableFeatures: an unresolved
  // name is what silently produced sortFn_basic in the first place.
  const mkCol = def => ({ id: 'c', columnDef: def, table: { _rowModelFns: { sortFns: undefined } } });

  for (const { rel, what, key } of emitted) {
    ok(column_getSortFn(mkCol({ [key]: localeTextSort })) === localeTextSort,
       'TanStack does NOT resolve the option `' + key + '` emitted by ' + rel + ' (' + what + ')'
       + ' — our comparator is being dropped for the built-in fallback');
  }
  // The v8 name must NOT work; if this ever passes, the test above proves nothing.
  ok(column_getSortFn(mkCol({ sortingFn: localeTextSort })) !== localeTextSort,
     'the v8 option name `sortingFn` resolves too — this test can no longer detect the regression');

  // -- End to end: the order a person actually reads ---------------------------
  const order = (vals, fn) => vals.slice()
    .map(v => ({ getValue: () => v, v }))
    .sort((a, b) => fn(a, b, 'c')).map(r => r.v).join(' ');
  const KEY = emitted[0].key;
  const live = column_getSortFn(mkCol({ [KEY]: localeTextSort }));

  // Natural order: the BOM position that started T1219 (2 belongs before 15, not after 19).
  eq(order(['1.1.15', '1.1.19', '1.1.2', '1.1.20', '1.1.3'], live),
     '1.1.2 1.1.3 1.1.15 1.1.19 1.1.20', 'dotted positions sort the way they are counted');
  eq(order(['Zlecenie 10', 'Zlecenie 2'], live),
     'Zlecenie 2 Zlecenie 10', 'a trailing number sorts numerically');

  // Reader's alphabet: a stroked L belongs between L and M, not after Z (T156).
  const pl = order(['Zabka', 'Mak', 'Łoo', 'Lis'], live).split(' ');
  ok(pl.indexOf('Łoo') > pl.indexOf('Lis') && pl.indexOf('Łoo') < pl.indexOf('Mak'),
     'L-with-stroke collates between L and M, not after Z  (got ' + pl.join(' ') + ')');

  // Types whose natural order is not lexical stay with TanStack on purpose.
  for (const uidt of ['Number', 'Currency', 'FormulaNumber', 'Date', 'DateTime'])
    eq(sortingFnForUidt(uidt), undefined, uidt + ' is left to TanStack (numeric / ISO order already correct)');
  for (const uidt of ['SingleLineText', 'Formula', 'Lookup', 'SingleSelect'])
    eq(sortingFnForUidt(uidt), localeTextSort, uidt + ' gets the locale-aware comparator');

  console.log((fail ? 'FAIL' : 'PASS') + ': ' + pass + ' passed, ' + fail + ' failed'
              + '  [option in use: ' + KEY + ']');
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('FAIL: ' + (e && e.stack || e)); process.exit(1); });
