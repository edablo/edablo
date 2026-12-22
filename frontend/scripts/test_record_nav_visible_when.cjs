#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_record_nav_visible_when.cjs -- T1928.
 *
 * A record's pinned section bar (RecordDetailBody) listed a section that its
 * visibility condition (header.visibleWhen, T1073) hides for this record: the
 * bar filtered by role only, while the condition is evaluated in
 * RecordLayoutEngine, whose own correct bar is the one hidden (hideSectionNav).
 * the maintainer 2026-10-19: "Duplikat" chip on an invoice whose Duplikat section is hidden.
 *
 * Guarded: the engine reports the ids it renders (built from visibleSections,
 * i.e. after sectionCondition), only once the record is in; the body builds the
 * pinned bar from that report and shows nothing until it has one.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + String(x).slice(0, 200))); };

const eng = fs.readFileSync(path.join(SRC, 'widgets/recordWidgets/RecordLayoutEngine.jsx'), 'utf8');
const body = fs.readFileSync(path.join(SRC, 'components/RecordDetailBody.jsx'), 'utf8');

const hook = fs.readFileSync(path.join(SRC, 'hooks/useSectionNavReport.js'), 'utf8');

console.log('== the engine is the one answer ==');
ok('engine accepts onNavSections', /onNavSections = null \}, ref\)/.test(eng));
ok('its nav list is built from visibleSections (after sectionCondition)',
   /const recordNavSections = useMemo\(\(\) => \{\s*if \(!isSections\) return \[\];\s*return visibleSections/.test(eng));
ok('visibleSections drops what sectionCondition hides',
   /filter\(sec => roleAllows\(sec\.header\) && sectionCondition\(sec\) !== 'hide'\)/.test(eng));
ok('engine reports that list to the host', /useReportNavSections\(onNavSections, record, recordNavSections\)/.test(eng));
ok('reported only once the record is in', /const key = record \? navSections\.map\(s => s\.id\)\.join\('\|'\) : null;/.test(hook));

console.log('\n== the pinned bar uses it ==');
ok('body hands its setter to the engine', /onNavSections=\{isSectionsLayout \? setEngineNavIds : null\}/.test(body));
ok('body filters the role-filtered list through the report', /useEngineNavFilter\(sectionsModeNav\)/.test(body));
ok('pinned bar is built from the filtered list', /shownModeNav\.length > 1 \? shownModeNav : \[\]/.test(body));
ok('empty until the engine reports', /ids \? navSections\.filter\(s => ids\.includes\(s\.id\)\) : \[\]/.test(hook));

// Behaviour of the host filter, run from the source expression.
const expr = hook.match(/useMemo\(\(\) => \((ids \? [^)]*\)[^,]*?)\), \[navSections, ids\]\)/);
ok('host filter expression found', !!expr, 'not found');
const f = new Function('ids', 'navSections', 'return ' + expr[1]);
const nav = [{ id: 'a' }, { id: 'dup' }, { id: 'hist' }];
ok('hidden section drops out', JSON.stringify(f(['a', 'hist'], nav).map(s => s.id)) === '["a","hist"]', JSON.stringify(f(['a', 'hist'], nav)));
ok('nothing before the engine reports', f(null, nav).length === 0);

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
