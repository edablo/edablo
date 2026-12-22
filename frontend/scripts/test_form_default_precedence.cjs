#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_form_default_precedence.cjs
 * Regression guard for the create-form default/prefill PRECEDENCE (T915 -> T933).
 * Run: node frontend/scripts/test_form_default_precedence.cjs   (plain node, no framework)
 *
 * The rule, weakest layer last:
 *   resolved default (explicit config)  >  inferred prefill (parent record / active filter)
 * and it is decided on the RESOLVED value, not on whether a placement DECLARES a
 * default. That distinction is the whole of T933: "Auto -> Parent record" on a
 * form opened WITHOUT a parent declares a default that resolves to nothing, so
 * gating on the declaration left the field blank while the active filter was
 * sitting there with the answer. `defaultMode: 'none'` is the only config whose
 * meaning is "stay empty", so it is the only one that suppresses inference.
 *
 * Extracts the REAL functions from src/utils/formDefaults.js (same loader pattern
 * as test_stack_layout.cjs) and reproduces the merge RecordFormModal performs in
 * its seed effect -- kept verbatim below so the two cannot drift silently.
 *
 * The last assertion is the CONTROL: the pre-T933 gate (suppress on
 * hasExplicitDefault, which is still exported) must differ from today's gate on
 * exactly ONE case -- the reported defect -- and agree on every other. A guard
 * that cannot tell the fixed code from the broken code proves nothing.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src', 'utils', 'formDefaults.js');
const code = fs.readFileSync(SRC, 'utf8').replace(/export function/g, 'function');
const { resolveFormDefaults, suppressedDefaultTitles, hasExplicitDefault } =
  eval('(function(){' + code + '\n;return {resolveFormDefaults, suppressedDefaultTitles, hasExplicitDefault};})()');

let pass = 0, fail = 0;
const eq = (name, got, want) => {
  const g = JSON.stringify(got), w = JSON.stringify(want);
  if (g === w) { pass++; console.log('  ok   ' + name); }
  else { fail++; console.log('  FAIL ' + name + '\n         got  ' + g + '\n         want ' + w); }
};

const schemaMap = {
  field_link: { title: 'MachineType', uidt: 'LinkToAnotherRecord', link_row_table_id: 500 },
};
const place = (config) => ({ w1: { type: 'field', config: { fieldId: 'field_link', ...config } } });

// RecordFormModal seed effect, verbatim rule: an inferred value fills a field the
// stronger layers left EMPTY and that is not explicitly suppressed.
function seedWith(widgets, parentCtx, initialValues, gate) {
  const seed = resolveFormDefaults(widgets, schemaMap, { parentCtx });
  const suppressed = gate === 'pre-t933'
    ? new Set(Object.values(widgets)
        .filter(w => w.type === 'field' && hasExplicitDefault(w.config))
        .map(w => schemaMap[w.config.fieldId].title))
    : suppressedDefaultTitles(widgets, schemaMap);
  Object.entries(initialValues || {}).forEach(([t, v]) => {
    if (seed[t] === undefined && !suppressed.has(t)) seed[t] = v;
  });
  return seed.MachineType;
}

const FILTER = [{ id: 77, label: 'Bridge Saw' }];
const PARENT = { tableId: 500, rowId: 42 };
// T915 follow-up: RecordHostStack parses the parent out of /r/{tableId}/{rowId},
// so a record opened from a URL hands this resolver STRINGS. The seed must still
// carry a numeric link id -- a string one renders fine and is rejected on submit
// with "The provided text value '42' doesn't match any row in the linked table."
const PARENT_FROM_URL = { tableId: '500', rowId: '42' };
const PARENT_SEED = [{ id: 42, label: '' }];
const CASES = [
  ['parentRecord default, NO parent -> the filter fills it',
    place({ defaultMode: 'dynamic', dynamicSource: 'parentRecord' }), null, FILTER],
  ['parentRecord default WITH a parent -> the parent wins, filter ignored',
    place({ defaultMode: 'dynamic', dynamicSource: 'parentRecord' }), PARENT, PARENT_SEED],
  ['Default: None under an active filter -> stays empty',
    place({ defaultMode: 'none' }), null, undefined],
  ['unconfigured link opened FROM a parent -> the parent wins over the filter',
    place({}), PARENT, PARENT_SEED],
  ['literal default -> wins over the filter',
    place({ defaultValue: 'LITERAL' }), null, 'LITERAL'],
  ['no default, no parent -> the filter fills it',
    place({}), null, FILTER],
];

console.log('precedence (today):');
CASES.forEach(([name, widgets, parentCtx, want]) =>
  eq(name, seedWith(widgets, parentCtx, { MachineType: FILTER }, 'now'), want));

console.log('\nparent id type (T915 follow-up):');
{
  const seedOf = (parentCtx) => resolveFormDefaults(place({}), schemaMap, { parentCtx }).MachineType;
  const numeric = seedOf(PARENT);
  const fromUrl = seedOf(PARENT_FROM_URL);
  eq('a numeric parent seeds a numeric link id', typeof numeric?.[0]?.id, 'number');
  eq('a STRING parent (deep link) still seeds a NUMERIC link id', typeof fromUrl?.[0]?.id, 'number');
  eq('and the value is right', fromUrl?.[0]?.id, 42);
  eq('an unparseable parent seeds nothing rather than a broken link',
     seedOf({ tableId: '500', rowId: 'not-a-row' }), undefined);
}

// The seed is not the only writer: RecordFormModal's label-enrichment effect
// rebuilds the parent link once the human label arrives, and it used to write
// parentCtx.rowId back RAW -- undoing the normalisation above and putting the
// string straight back on the wire. Source-level, because the effect needs a
// mounted component to run.
console.log('\nthe label-enrichment effect must not re-introduce the string:');
{
  // T1933: the label effect moved to hooks/useParentLinkLabels.js; the rule
  // binds wherever it lives, so read the modal AND the hook it calls.
  const modal = ['components/RecordFormModal.jsx', 'hooks/useParentLinkLabels.js']
    .map((f) => fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8')).join('\n');
  eq('no raw `id: parentCtx.rowId` write remains', /id:\s*parentCtx\.rowId/.test(modal), false);
  eq('the effect numbers the parent id once', /const parentRowId = Number\(parentCtx\.rowId\)/.test(modal), true);
}

console.log('\ncontrol -- where the pre-T933 gate disagreed:');
const diffs = CASES.filter(([, widgets, parentCtx]) =>
  JSON.stringify(seedWith(widgets, parentCtx, { MachineType: FILTER }, 'now')) !==
  JSON.stringify(seedWith(widgets, parentCtx, { MachineType: FILTER }, 'pre-t933'))
).map(([name]) => name);
eq('exactly one case changed', diffs.length, 1);
eq('and it is the reported defect', diffs[0], CASES[0][0]);
eq('pre-T933 left that field EMPTY',
  seedWith(CASES[0][1], CASES[0][2], { MachineType: FILTER }, 'pre-t933'), undefined);

console.log('\n' + (fail ? 'FAIL' : 'PASS') + ': ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
