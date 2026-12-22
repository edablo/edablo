#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_row_fields_param.cjs
 * Regression guard for the row `fields=` narrowing — T1378.
 * Run: node frontend/scripts/test_row_fields_param.cjs   (plain node, no framework)
 *
 * Extracts the REAL function from src/utils/rowFieldsParam.js.
 *
 * Why: the T1234 widgets asked for every column of every row. On northwind's BOM
 * (4351 rows x 234 columns) that is 141 MB in 28.4 s against a 15 s client
 * timeout, so the request aborted and the widget said "Failed to load rows".
 * The two ways to get this wrong are both silent — asking by NAME (the endpoint
 * matches `field_<id>`, so a name matches nothing and the list comes back
 * empty) and forgetting the primary field (every one of these widgets falls
 * back to it for a row's label). Both are asserted below.
 */
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'rowFieldsParam.js'), 'utf8');
const mod = {};
new Function('m', src.replace(/export function/g, 'function') + '\nm.rowFieldsParam = rowFieldsParam;')(mod);
const { rowFieldsParam } = mod;

let fails = 0;
const ok = (c, label) => { if (!c) { fails++; console.log('FAIL: ' + label); } };
const eq = (a, b, label) => ok(a === b, `${label} (got ${JSON.stringify(a)}, want ${JSON.stringify(b)})`);

// A schema shaped like the one getBrFields returns: ids are `field_<n>` strings.
const SCHEMA = [
  { id: 'field_8648', title: 'Nazwa konfiguracji', primary: true },
  { id: 'field_8658', title: 'Rodzic' },
  { id: 'field_8660', title: 'Podgląd' },
  { id: 'field_9244', title: 'Nazwa_Konfiguracja_Rewizja' },
];
const set = s => new Set(s ? s.split(',') : []);

// --- the primary always rides along (it is the label fallback) ---------------
eq(rowFieldsParam(SCHEMA, []), 'field_8648', 'empty request still asks for the primary');
ok(set(rowFieldsParam(SCHEMA, ['field_8658'])).has('field_8648'), 'primary added to a narrowed request');

// --- the requested ids survive ----------------------------------------------
const three = set(rowFieldsParam(SCHEMA, ['field_8658', 'field_9244', 'field_8660']));
ok(three.has('field_8658') && three.has('field_9244') && three.has('field_8660'), 'all requested ids kept');
eq(three.size, 4, 'requested ids + primary, nothing else');

// --- unknown / empty ids are dropped, not passed through ---------------------
// A stale config can name a deleted field. Passing it on would narrow to a
// column that does not exist; dropping it just falls back to the primary.
eq(rowFieldsParam(SCHEMA, ['field_99999', '', null, undefined]), 'field_8648', 'unknown and empty ids dropped');

// --- duplicates collapse -----------------------------------------------------
eq(rowFieldsParam(SCHEMA, ['field_8658', 'field_8658']), 'field_8658,field_8648', 'a repeated id appears once');

// --- names are NOT ids: the caller must never be able to pass a title --------
// The endpoint compares against `field_<id>`; a title matches nothing and the
// response is an empty list with no error. Titles must be dropped here instead.
eq(rowFieldsParam(SCHEMA, ['Rodzic', 'Podgląd']), 'field_8648', 'field TITLES are dropped, never forwarded');

// --- degenerate input falls back to "every column" (the old behaviour) -------
eq(rowFieldsParam([], ['field_8658']), '', 'empty schema -> no narrowing');
eq(rowFieldsParam(null, ['field_8658']), '', 'null schema -> no narrowing');
eq(rowFieldsParam([{ id: 'field_1', title: 'X' }], []), '', 'no primary and nothing asked -> no narrowing');

// --- T1382: id SHAPE is normalised, not assumed --------------------------------
// getBrFields returns ids already prefixed, so `'field_' + f.id` yields
// field_field_N. That fails the same silent way a field name does (HTTP 200,
// empty list), so it must be collapsed here rather than forwarded.
eq(rowFieldsParam(SCHEMA, ['field_field_8658']), 'field_8658,field_8648', 'a doubled field_ prefix is collapsed');
// A bare number is a legitimate spelling of the same id; dropping it would
// narrow to the primary alone and render as missing DATA, not a bad request.
eq(rowFieldsParam(SCHEMA, ['8658']), 'field_8658,field_8648', 'a bare numeric id is accepted');
eq(rowFieldsParam(SCHEMA, [8658]), 'field_8658,field_8648', 'a numeric (non-string) id is accepted');
// Still nothing that is not an id: names and junk stay dropped.
eq(rowFieldsParam(SCHEMA, ['field_abc', 'Rodzic', 'field_']), 'field_8648', 'non-numeric ids are still dropped');

console.log(fails === 0 ? 'test_row_fields_param.cjs: all pass' : `test_row_fields_param.cjs: ${fails} FAILED`);
process.exit(fails === 0 ? 0 : 1);
