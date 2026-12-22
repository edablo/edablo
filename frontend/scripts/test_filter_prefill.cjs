#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_filter_prefill.cjs
 * Regression guard for utils/filterPrefill.js -- T863.
 * Run: node frontend/scripts/test_filter_prefill.cjs   (plain node, no framework)
 *
 * Extracts the REAL deriveFilterPrefill from source (imports stripped, the two
 * it needs injected), so these assertions track the shipped rule rather than a
 * paraphrase of it.
 *
 * What this exists to protect: a record created from a filtered view must start
 * out matching the filter, or it vanishes on save -- it does not satisfy the
 * WHERE it was born under. The danger is the OPPOSITE mistake: inferring a value
 * from a condition that does not actually pin one. "contains", "not equal",
 * "empty", a period like this_week, or anything inside an OR would each seed a
 * field with a value the user never chose, and a wrong seed is worse than none
 * because it looks deliberate.
 *
 * Asserts (T863 steps 3, 4, 5 -- the inference rules):
 *   - `equal` / `boolean` / single-pick selects DO seed;
 *   - contains / not_equal / empty / higher_than do NOT;
 *   - date_is seeds a single DAY but not a period token;
 *   - an OR layer with 2+ conditions seeds nothing;
 *   - a nested group is skipped;
 *   - a condition on a field absent from the schema is ignored;
 *   - independent layers AND together (quick filter + curated tab both land);
 *   - two DIFFERENT conditions on one field poison it -- neither value wins.
 * Exit 0 = all pass, 1 = any fail.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
const NL = '\n';

let PASS = 0, FAIL = 0;
const check = (name, cond, detail) => {
  if (cond) { PASS++; console.log('  ok  ' + name); }
  else { FAIL++; console.log('FAIL  ' + name + (detail ? NL + '      ' + detail : '')); }
};

// ---- load the real module, with its two imports injected --------------------
const raw = fs.readFileSync(path.join(SRC, 'utils/filterPrefill.js'), 'utf8');
const code = raw
  .replace(/^import[^;]*;$/gm, '')
  .replace(/^export async function /gm, 'async function ')
  .replace(/^export function /gm, 'function ')
  .replace(/^export const /gm, 'const ')
  .replace(/^export default [^;]*;$/gm, '');

// The real getFieldKind takes the field's UIDT string (not the field object)
// and maps it to the kind the operator table keys on. Mirrored here for the
// handful of types these cases use, so the fixture speaks the same vocabulary
// the shipped code does.
const getFieldKind = (uidt) => ({
  SingleLineText: 'text', Number: 'number', Date: 'date', DateTime: 'date',
  Checkbox: 'boolean', SingleSelect: 'singleSelect', MultiSelect: 'multiSelect',
}[uidt] || 'text');
// resolveDateRange: single-day tokens resolve to an equal from/to; a PERIOD
// (this_week) resolves to a span, which is what makes it unusable as a seed.
// Real contract: returns the PAIR [start, end]; a single day has start === end,
// which is exactly the test the rule applies.
const resolveDateRange = (token) => {
  if (token === 'this_week') return ['2026-08-24', '2026-08-30'];
  if (token === 'today') return ['2026-08-25', '2026-08-25'];
  if (String(token || '').startsWith('exact_date::')) {
    const d = String(token).split('::')[1];
    return [d, d];
  }
  return [null, null];
};
const getBrWorkspaceUsers = async () => [];
const getBrLinkOptions = async () => [];

const mod = new Function(
  'getFieldKind', 'resolveDateRange', 'getBrWorkspaceUsers', 'getBrLinkOptions',
  code + NL + 'return { deriveFilterPrefill };',
)(getFieldKind, resolveDateRange, getBrWorkspaceUsers, getBrLinkOptions);

const derive = mod.deriveFilterPrefill;

const SCHEMA = {
  1: { id: 1, title: 'Priorytet', uidt: 'SingleLineText' },
  2: { id: 2, title: 'Aktywny',   uidt: 'Checkbox' },
  3: { id: 3, title: 'Termin',    uidt: 'Date' },
  4: { id: 4, title: 'Opis',      uidt: 'SingleLineText' },
};
const L = (conditions, logicalOperator) => ({ logicalOperator: logicalOperator || 'and', conditions });
// deriveFilterPrefill returns a FLAT title -> value seed map.
const val = (out, title) => (out || {})[title];

(async () => {
  console.log('-- conditions that DO pin a value (step 1) --');
  check('equal seeds the field',
    val(await derive([L([{ field: 1, operator: 'equal', value: 'Niski' }])], SCHEMA), 'Priorytet') === 'Niski');
  check('boolean seeds true',
    val(await derive([L([{ field: 2, operator: 'boolean', value: 'true' }])], SCHEMA), 'Aktywny') === true);
  check('date_is on a single day seeds that day',
    val(await derive([L([{ field: 3, operator: 'date_is', value: 'exact_date::2026-09-01' }])], SCHEMA),
        'Termin') === '2026-09-01');

  console.log('\n-- conditions that must NOT pin a value (step 3) --');
  for (const [op, v] of [['contains', 'Nis'], ['not_equal', 'Niski'], ['empty', ''],
                         ['higher_than', '5'], ['contains_not', 'x']]) {
    const out = await derive([L([{ field: 1, operator: op, value: v }])], SCHEMA);
    check(`${op} seeds nothing`, Object.keys(out).length === 0, JSON.stringify(out));
  }
  const period = await derive([L([{ field: 3, operator: 'date_is', value: 'this_week' }])], SCHEMA);
  check('date_is on a PERIOD (this_week) seeds nothing', Object.keys(period).length === 0,
        JSON.stringify(period));

  console.log('\n-- OR and groups never imply a value (step 4) --');
  const or = await derive([L([{ field: 1, operator: 'equal', value: 'Niski' },
                              { field: 2, operator: 'boolean', value: 'true' }], 'or')], SCHEMA);
  check('an OR layer with 2+ conditions seeds nothing', Object.keys(or).length === 0, JSON.stringify(or));
  const grouped = await derive([L([{ type: 'group', conditions: [{ field: 1, operator: 'equal', value: 'Niski' }] }])], SCHEMA);
  check('a nested group is skipped', Object.keys(grouped).length === 0, JSON.stringify(grouped));
  // A single-condition OR is not ambiguous - one condition pins the same value
  // either way - so it MUST still seed. (Guards the `.length > 1` in the rule.)
  const or1 = await derive([L([{ field: 1, operator: 'equal', value: 'Niski' }], 'or')], SCHEMA);
  check('a ONE-condition OR still seeds (nothing to be ambiguous about)',
        val(or1, 'Priorytet') === 'Niski');

  console.log('\n-- fields outside the schema, and layer AND-ing (steps 5, 6) --');
  const unknown = await derive([L([{ field: 99, operator: 'equal', value: 'x' }])], SCHEMA);
  check('a condition on an unknown field is ignored', Object.keys(unknown).length === 0);
  const two = await derive([L([{ field: 1, operator: 'equal', value: 'Niski' }]),
                            L([{ field: 2, operator: 'boolean', value: 'true' }])], SCHEMA);
  check('independent layers AND together (quick filter + curated tab)',
        val(two, 'Priorytet') === 'Niski' && val(two, 'Aktywny') === true, JSON.stringify(two));

  console.log('\n-- contradiction poisons the field rather than picking one --');
  const clash = await derive([L([{ field: 1, operator: 'equal', value: 'Niski' }]),
                              L([{ field: 1, operator: 'equal', value: 'Wysoki' }])], SCHEMA);
  check('two different values for one field seed neither', clash.Priorytet === undefined,
        JSON.stringify(clash));
  const same = await derive([L([{ field: 1, operator: 'equal', value: 'Niski' }]),
                             L([{ field: 1, operator: 'equal', value: 'Niski' }])], SCHEMA);
  check('the SAME value twice still seeds', val(same, 'Priorytet') === 'Niski');

  console.log(`\n${PASS} passed, ${FAIL} failed`);
  process.exit(FAIL ? 1 : 0);
})();
