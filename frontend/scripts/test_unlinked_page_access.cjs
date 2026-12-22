#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_unlinked_page_access.cjs
 * Regression guard for reaching a page that hangs off no sidebar entry (T1084).
 * Run: node frontend/scripts/test_unlinked_page_access.cjs   (plain node, no framework)
 *
 * The defect this pins: the "Pages not in the menu" panel exists precisely to
 * reach pages the menu does not list, and its Open button is the only way in --
 * but InterfacePage derived validPages from the MENU, so every such link landed
 * on "This page doesn't exist". S2c had fixed the URL SHAPE and was verified
 * with `GET /panel/<id> -> 200`; the block that actually fires is one layer up,
 * in React, where a server-side check cannot see it.
 *
 * So the guard here is about the missing BRANCH, and about not weakening the two
 * things the phantom-page block is for: typo'd URLs and non-designers.
 * Extracts the REAL predicate from source.
 *
 * It used to extract it by SCANNING FOR THE LINE `export function pageAccess`
 * and reading to the next line that is exactly `}`. InterfacePage.jsx is the
 * worst possible file to do that in: it stands at 900 of its 900-line cap and
 * its component at 841 of 841, so the very next change to it must move code out
 * -- and on that day this file would have said "pageAccess not found", which
 * reads like the access rule was deleted rather than like the test lost its
 * anchor. Measured 2026-09-12: 37 of 37 harnesses written this way break on that
 * seam (T1655). src_module.cjs follows the export instead of scanning for it.
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const NL = String.fromCharCode(10);

const pageAccess = requireExport(path.join(__dirname, '..', 'src/pages/InterfacePage.jsx'), 'pageAccess');

let failed = 0;
const check = (name, got, want) => {
  if (got !== want) { failed++; console.error(`FAIL ${name}${NL}     want ${want}, got ${got}`); }
  else console.log('pass ' + name);
};

// The page IS in the menu -- nothing about this change may touch that path.
check('in menu: renders',                      pageAccess(false, false, null), 'ok');
check('in menu: renders even mid-lookup',      pageAccess(false, true,  null), 'ok');

// THE BUG: an unlinked page opened by a designer must render, not 404.
check('designer, inventory confirms: renders', pageAccess(true, true, true),  'ok');
check('designer, lookup pending: waits',       pageAccess(true, true, null),  'pending');

// The two things the phantom block is for must still hold.
check('designer, typo URL (not in inventory): blocked', pageAccess(true, true, false), 'blocked');
check('non-designer on an unlinked page: blocked',      pageAccess(true, false, null), 'blocked');
check('non-designer stays blocked even if a stale flag says ok',
      pageAccess(true, false, true), 'blocked');

if (failed) { console.error(NL + failed + ' assertion(s) failed'); process.exit(1); }
console.log(NL + 'test_unlinked_page_access: all assertions passed');
