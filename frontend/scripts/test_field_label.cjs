#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// test_field_label.cjs -- T1347: the ONE display-label chain (utils/fieldMeta.js).
// Plain node: the function is extracted from the source, so this guards the
// real code, not a copy. Order (T264): widget customLabel > global field_meta
// displayLabel > raw title. Three pickers used to skip the middle layer, so a
// field renamed under "Edit field..." showed its raw name exactly where a
// designer looks for it.
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'fieldMeta.js'), 'utf8');
const m = src.match(/export function fieldLabel\(field, colCfg = null\) \{[\s\S]*?\n\}/);
if (!m) { console.log('FAIL: fieldLabel not found in utils/fieldMeta.js'); process.exit(1); }
const fieldLabel = new Function(m[0].replace('export function', 'return function') + ';')();

let passed = 0, failed = 0;
const eq = (name, got, want) => { if (got === want) passed++; else { failed++; console.log(`FAIL ${name}: got ${JSON.stringify(got)} want ${JSON.stringify(want)}`); } };

const f = { id: 'field_9', title: 'Nazwa', displayLabel: 'Klient' };
eq('local wins', fieldLabel(f, { customLabel: 'Kontrahent' }), 'Kontrahent');
eq('blank local falls through to global', fieldLabel(f, { customLabel: '   ' }), 'Klient');
eq('global wins over title', fieldLabel(f, null), 'Klient');
eq('no global -> title', fieldLabel({ id: 'field_9', title: 'Nazwa' }), 'Nazwa');
eq('blank global -> title', fieldLabel({ title: 'Nazwa', displayLabel: '' }), 'Nazwa');
eq('name is accepted as the raw label too', fieldLabel({ name: 'Nazwa' }), 'Nazwa');
eq('nothing but an id -> the id as text', fieldLabel({ id: 12 }), '12');
eq('no field at all -> empty string, never a throw', fieldLabel(null, { customLabel: '' }), '');
eq('colCfg without customLabel is ignored', fieldLabel(f, { label: 'stale cached label' }), 'Klient');

// The three pickers the audit named must read through the chain (structural).
for (const rel of ['components/widgetConfig/GroupSortTabs.jsx', 'components/widgetConfig/UserFiltersTab.jsx', 'hooks/useTableColumns.js']) {
  const s = fs.readFileSync(path.join(__dirname, '..', 'src', rel), 'utf8');
  eq(`${rel} imports fieldLabel`, /import \{[^}]*\bfieldLabel\b[^}]*\} from '[^']*utils\/fieldMeta'/.test(s), true);
  eq(`${rel} has no hand-rolled customLabel || title chain`, /customLabel \|\| [^;\n]*\.title/.test(s), false);
}

console.log(`RESULT: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
