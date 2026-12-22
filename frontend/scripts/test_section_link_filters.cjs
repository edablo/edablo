#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_section_link_filters.cjs -- T2168.
 *
 * A section dropdown on a LINK field also filters widgets of other tables,
 * through the link field the designer mapped (userDropdowns[].alsoTables).
 * Guarded, on the REAL utils/sectionLinkFilters:
 *   S1 - the source table gets everything, exactly as before (tab as a group);
 *   S2 - another table gets ONLY mapped link dropdowns, re-pointed at its field;
 *        unmapped / switched off / no entry -> not filtered and reported as
 *        uncovered; date, select and tab filters never cross tables (D1);
 *   S3 - the setup panel's states and the one-candidate auto pick, which never
 *        overrides a picked field or an explicit off;
 *   wiring - the cascade, the marker, the panel and the page host use it.
 * Run: node frontend/scripts/test_section_link_filters.cjs   Exit 0 = all pass.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x).slice(0, 400))); };
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const L = loadModule(path.join(SRC, 'utils/sectionLinkFilters.js'));
for (const f of ['isLinkDropdown', 'alsoFieldFor', 'withAlsoField', 'sectionFiltersForTable', 'alsoTableState', 'autoAlsoTables']) {
  if (typeof L[f] !== 'function') throw new Error('utils/sectionLinkFilters.js no longer exports ' + f);
}

// Section on table 10 (orders). dd_p = link to projects; dd_d = a date; dd_s = a select.
// Table 20 mapped to field_21, table 30 switched off, table 40 has no entry.
const ddP = { id: 'dd_p', label: 'Project', fieldId: 'field_11', fieldUidt: 'LinkToAnotherRecord', linkRowTableId: 99,
  alsoTables: [{ table: '20', fieldId: 'field_21' }, { table: '30', fieldId: null }] };
const ddD = { id: 'dd_d', label: 'Date', fieldId: 'field_12', fieldUidt: 'Date' };
const ddS = { id: 'dd_s', label: 'Status', fieldId: 'field_13', fieldUidt: 'SingleSelect', alsoTables: [{ table: '20', fieldId: 'field_23' }] };
const header = { filterTableId: 10, userDropdowns: [ddP, ddD, ddS] };
const cP = { id: 'dd_p', field: 'field_11', fieldUidt: 'LinkToAnotherRecord', operator: 'link_row_has', value: '5,7' };
const cD = { id: 'dd_d', field: 'field_12', fieldUidt: 'Date', operator: 'date_is', value: 'today' };
const cS = { id: 'dd_s', field: 'field_13', fieldUidt: 'SingleSelect', operator: 'single_select_equal', value: 'Open' };
const tab = { logicalOperator: 'or', conditions: [{ id: 't1', field: 'field_13', operator: 'equal', value: 'A' }] };
const result = { tabFilters: tab, conditions: [cP, cD, cS] };
const F = L.sectionFiltersForTable;

// ---- S1: the source table --------------------------------------------------------
let r = F(header, result, '10');
ok('S1 source table: tab enters as ONE group, then every dropdown, in order',
  eq(r.conditions, [{ type: 'group', logicalOperator: 'or', conditions: tab.conditions }, cP, cD, cS]), r);
ok('S1 source table: nothing is uncovered', r.uncovered.length === 0, r);
ok('S1 table id compares as text (10 == "10")', F({ ...header, filterTableId: '10' }, result, 10).conditions.length === 4);
ok('S1 no filter table -> nothing', eq(F({ userDropdowns: [ddP] }, result, 10), { conditions: [], uncovered: [] }));
ok('S1 no header / no widget table -> nothing', eq(F(null, result, 10), { conditions: [], uncovered: [] })
  && eq(F(header, result, null), { conditions: [], uncovered: [] }));
ok('S1 no result yet -> nothing, no throw', eq(F(header, null, 10), { conditions: [], uncovered: [] }));

// ---- S2: other tables ------------------------------------------------------------
r = F(header, result, 20);
ok('S2 mapped table: ONLY the link dropdown, re-pointed at the mapped field, operator and value kept',
  eq(r.conditions, [{ ...cP, field: 'field_21' }]), r);
ok('S2 mapped table: nothing uncovered', r.uncovered.length === 0, r);
ok('S2 a select dropdown never crosses tables, even carrying alsoTables', !r.conditions.some((c) => c.id === 'dd_s'), r);
ok('S2 the tab never crosses tables', !r.conditions.some((c) => c.type === 'group'), r);
r = F(header, result, 30);
ok('S2 table switched off (fieldId null): not filtered, reported uncovered by label',
  eq(r, { conditions: [], uncovered: ['Project'] }), r);
r = F(header, result, 40);
ok('S2 table with no entry: not filtered, reported uncovered', eq(r, { conditions: [], uncovered: ['Project'] }), r);
r = F(header, { tabFilters: tab, conditions: [cD, cS] }, 40);
ok('S2 link dropdown NOT active: no marker, whatever else is active', eq(r, { conditions: [], uncovered: [] }), r);
r = F(header, { conditions: [{ ...cP, value: '5' }] }, 20);
ok('S2 the original condition object is not mutated', cP.field === 'field_11' && r.conditions[0].field === 'field_21');
ok('S2 a date-range dropdown on a link-typed def is not a link dropdown',
  !L.isLinkDropdown({ ...ddP, rangeEndFieldId: 'field_9' }) && !L.isLinkDropdown({ ...ddP, choices: [] }) && L.isLinkDropdown(ddP));
ok('S2 alsoFieldFor: mapped / off / missing / not a link dropdown',
  L.alsoFieldFor(ddP, 20) === 'field_21' && L.alsoFieldFor(ddP, '30') === null
  && L.alsoFieldFor(ddP, 40) === null && L.alsoFieldFor(ddS, 20) === null);

// ---- S3: the setup panel ---------------------------------------------------------
const one = [{ id: 'field_21', title: 'Project' }];
const two = [{ id: 'field_51', title: 'Supplier' }, { id: 'field_52', title: 'Carrier' }];
ok('S3 state filtered', eq(L.alsoTableState(ddP, 20, one), { state: 'filtered', fieldId: 'field_21' }));
ok('S3 state off', eq(L.alsoTableState(ddP, 30, one), { state: 'off', fieldId: null }));
ok('S3 state choose (several candidates, nothing stored)', eq(L.alsoTableState(ddP, 50, two), { state: 'choose', fieldId: null }));
ok('S3 state none (no link to the same table)', eq(L.alsoTableState(ddP, 60, []), { state: 'none', fieldId: null }));
ok('S3 a stored field that is no longer a candidate reads as choose, not filtered',
  L.alsoTableState({ alsoTables: [{ table: '50', fieldId: 'field_gone' }] }, 50, two).state === 'choose');
let auto = L.autoAlsoTables({ id: 'x', alsoTables: [] }, { 20: one, 50: two, 60: [] });
ok('S3 auto: exactly one candidate is picked; two or none are left alone', eq(auto, [{ table: '20', fieldId: 'field_21' }]), auto);
ok('S3 auto: nothing to do -> null (so the panel writes nothing)', L.autoAlsoTables(ddP, { 20: one, 30: one }) === null);
ok('S3 auto never overrides an explicit off', L.autoAlsoTables({ alsoTables: [{ table: '30', fieldId: null }] }, { 30: one }) === null);
auto = L.autoAlsoTables({}, { 20: one, 21: [{ id: 'field_31', title: 'P' }] });
ok('S3 auto: two tables in one pass', eq(auto, [{ table: '20', fieldId: 'field_21' }, { table: '21', fieldId: 'field_31' }]), auto);
ok('S3 withAlsoField replaces the entry of that table only',
  eq(L.withAlsoField(ddP, 30, 'field_33'), [{ table: '20', fieldId: 'field_21' }, { table: '30', fieldId: 'field_33' }])
  && eq(L.withAlsoField(ddP, 20, ''), [{ table: '30', fieldId: null }, { table: '20', fieldId: null }]));
ok('S3 entries are keyed `table`, never `tableId` (tableId would count as page reach on the server)',
  !JSON.stringify(L.withAlsoField({}, 5, 'field_1')).includes('tableId'));

// ---- wiring ----------------------------------------------------------------------
const read = (p) => fs.readFileSync(path.join(SRC, p), 'utf8');
const canvas = read('components/InterfaceCanvas.jsx');
ok('wiring: the cascade asks sectionFiltersForTable (no private table comparison left)',
  canvas.includes('sectionFiltersForTable(') && !canvas.includes('String(wTableId) !== String(src)'));
ok('wiring: the marker is mounted from the same answer, outside edit mode',
  /!editMode && !isSH && <SectionFilterGap labels=\{sectionFiltersFor\(widget\)\.uncovered\}/.test(canvas));
ok('wiring: the marker draws nothing without labels', /labels\.length === 0\) return null/.test(read('components/SectionFilterGap.jsx')));
const cfg = read('components/widgetConfig/SectionUserFiltersCfg.jsx');
ok('wiring: the section filter tab mounts the other-tables block', cfg.includes('<SectionAlsoTablesCfg c={c} ch={ch}'));
const also = read('components/widgetConfig/SectionAlsoTablesCfg.jsx');
ok('wiring: the block is present and greyed where there is no cascade (record cards)',
  also.includes('sectionTables === null') && also.includes("'opacity-50'"));
ok('wiring: the page host provides the section tables', read('pages/InterfacePage.jsx').includes('<SectionTablesContext.Provider value={sectionTableIds(sec)}>'));

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
