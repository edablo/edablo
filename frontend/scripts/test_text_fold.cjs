#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_text_fold.cjs
 * Regression guard for the shared diacritic-folding matcher — T1248.
 * Run: node frontend/scripts/test_text_fold.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   src/utils/textFold.js -> fold, matches
 * Asserts:
 *   - combining-mark letters fold (this is what NFD already gave us);
 *   - STROKE letters fold too -- the hole this util was extracted to close,
 *     because 'l' with stroke has no combining form and survives NFD/NFKD;
 *   - folding is symmetric: a query without marks finds a label with them AND
 *     a query with marks finds a label without;
 *   - every token must appear, in any order, and an empty query filters nothing;
 *   - the contract is a STRING label: callers pass option.label, never the whole
 *     option (SearchableSelect options carry `icon`, a React element, which would
 *     coerce to "[object Object]" and match the literal word "object").
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);

const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'textFold.js'), 'utf8');
const code = src.replace(/export const/g, 'const').replace(/export function/g, 'function');
const { fold, matches } = new Function(code + NL + 'return { fold, matches };')();

let pass = 0, fail = 0;
const check = (name, ok) => { if (ok) { pass++; } else { fail++; console.log('FAIL: ' + name); } };
const eq = (name, got, want) => check(name + '  (got ' + JSON.stringify(got) + ')', got === want);

// --- fold ------------------------------------------------------------------
eq('combining marks drop (s-acute)',      fold('Śliwińska'), 'sliwinska');
eq('combining marks drop (a-ogonek etc)', fold('Dabkowski'.replace('a', 'ą')), 'dabkowski');
eq('umlaut folds',                        fold('Zäh'), 'zah');
eq('l-stroke folds (NFD cannot)',         fold('Łukasz'), 'lukasz');
eq('l-stroke mid-word folds',             fold('Małgorzata'), 'malgorzata');
eq('o-stroke folds',                      fold('Søren'), 'soren');
eq('d-stroke folds',                      fold('Đuro'), 'duro');
eq('sharp s expands the way it is typed', fold('Straße'), 'strasse');
eq('ligature expands',                    fold('Ægir'), 'aegir');
eq('null/undefined are empty',            fold(null) + fold(undefined), '');
eq('plain ascii untouched',               fold('Hanna'), 'hanna');

// NFD alone would leave the stroke behind -- that is the whole reason this util
// exists, so assert the naive version really does fail where fold() succeeds.
const naive = (s) => String(s).toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '');
check('the naive NFD fold really does miss l-stroke', naive('Łukasz') !== 'lukasz');
check('the naive NFD fold does handle s-acute',       naive('Śliwińska') === 'sliwinska');

// --- matches ---------------------------------------------------------------
check('query without marks finds label with them', matches('Śliwińska Hanna', 'sliwinska'));
check('query with marks finds label without them',  matches('Sliwinska Hanna', 'śliwińska'));
check('l-stroke both directions (query plain)',      matches('Łukasz Nowak', 'lukasz'));
check('l-stroke both directions (query stroked)',    matches('Lukasz Nowak', 'łukasz'));
check('tokens may arrive in any order',              matches('Baza projektow', 'proj baza'));
check('every token must appear',                    !matches('Baza projektow', 'proj magazyn'));
check('empty query matches everything',              matches('anything at all', ''));
check('whitespace-only query matches everything',    matches('anything at all', '   '));
check('substring match, not word match',             matches('Zam. przychodzace', 'przychodz'));
check('case is irrelevant on both sides',            matches('SERWIS', 'serwis'));
check('a miss is a miss',                           !matches('Hanna', 'grzegorz'));
check('email is matchable as plain text',            matches('hanna@example.com', 'example.com'));

// --- the string contract ---------------------------------------------------
// A React element coerces to "[object Object]"; the point of this assertion is
// that such a value matches the literal word "object" and nothing useful, which
// is why callers must pass option.label and never the option itself.
const elementish = { $$typeof: Symbol.for('react.element'), type: 'svg' };
check('a non-string label coerces instead of throwing', matches(elementish, 'object'));
check('...and carries no real text with it',           !matches(elementish, 'serwis'));

console.log((fail ? 'FAIL' : 'PASS') + ': text fold — ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
