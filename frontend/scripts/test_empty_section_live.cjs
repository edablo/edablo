#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_empty_section_live.cjs -- T1930.
 *
 * In Live an untitled page section with no visible widget rendered
 * InterfaceCanvas's "No widgets on this view" placeholder (256px). Under a
 * viewport-fitted master-detail that was the blank page scroll the maintainer reported
 * (northwind Panel Pracownika, 2026-10-19). Guarded: Live returns null for such a
 * section; editMode never does; the check reads the FILTERED widget list and the
 * header state, so a titled section keeps its header strip.
 */
const fs = require('fs');
const path = require('path');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'components', 'SectionedCanvas.jsx'), 'utf8');

const guard = "if (!editMode && !visibleLayout.length && !showHeader) return null;";
const iGuard = src.indexOf(guard);
ok('Live drops a section with no visible widget and no header', iGuard > 0, 'guard missing');
ok('...after the header state is known', iGuard > src.indexOf('= sectionHeaderState(sec, collapsedMap);'));
ok('...reading the condition-filtered widget list', iGuard > src.indexOf('const visibleLayout = editMode ? layout : layout.filter('));
ok('...and before the section body (InterfaceCanvas) is reached', iGuard < src.indexOf('<InterfaceCanvas'));

// Behaviour of the predicate.
const drop = new Function('editMode', 'visibleLayout', 'showHeader', 'return ' + guard.slice(4, guard.indexOf(') return null;')) + ';');
ok('empty untitled section in Live -> dropped', drop(false, [], false) === true);
ok('empty untitled section in Designer -> kept', drop(true, [], false) === false);
ok('titled empty section in Live -> kept (header strip)', drop(false, [], true) === false);
ok('section with a widget in Live -> kept', drop(false, [{ id: 'w' }], false) === false);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
