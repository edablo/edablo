#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_stat_default_aggregation.cjs -- T2546: choosing Summary and then a
 * number field must start with Sum, not with the placeholder "Empty".
 */
const path = require('path');
const { requireExport } = require('./src_module.cjs');
const src = path.join(__dirname, '..', 'src', 'widgets', 'StatTile', 'integrityRefs.js');
const pick = requireExport(src, 'aggregationForField');
let pass = 0, fail = 0;
const ok = (l, c) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l); };

const numeric = [{ value: 'sum' }, { value: 'avg' }, { value: 'count_empty' }, { value: 'count_filled' }];
const date = [{ value: 'earliest_date' }, { value: 'count_empty' }];
ok('first number field: Sum', pick('', 'count_empty', numeric) === 'sum');
ok('first date field: Earliest Date', pick('', 'count_empty', date) === 'earliest_date');
ok('a type chosen before the field is kept', pick('', 'count_filled', numeric) === 'count_filled');
ok('Empty chosen for a field is kept on another field', pick('field_1', 'count_empty', numeric) === 'count_empty');
ok('a type the new field cannot use gives way', pick('field_1', 'sum', date) === 'earliest_date');

console.log(`\n${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
