// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_form_visibility.cjs — T152 + T947: conditional field
// visibility in record forms. Pure node, no framework (house style).
//
// T947 note on WHAT is loaded: the runtime path is now
//   formVisibility.js -> conditionEval.js -> FilterControl/utils.js
// so the loader concatenates all three (stripping `export ` / import lines)
// rather than eval'ing one file. Asserting against a private copy of the old
// evaluator would be a green light for code nobody runs (Key learning T837).
// The Python twin in backend/form_visibility.py must stay in behavioural
// lockstep — when a case is added here, mirror it there.
'use strict';
const fs = require('fs');
const path = require('path');

function load(rel) {
  let s = fs.readFileSync(path.join(__dirname, rel), 'utf8');
  s = s.replace(/^\s*import\s+[\s\S]*?\s+from\s+'[^']*';\s*$/gm, '');   // ESM imports
  s = s.replace(/^\s*export\s*\{[^}]*\}\s*;?\s*$/gm, '');               // re-export lines
  // T1654: the rule above only matches a BARE `export { X };`. A re-export WITH a
  // source -- `export { X } from './y';` -- survived it, then lost its `export` to
  // the rule below and became a syntax error. The symbol comes from the sibling
  // file, which loadDir now reads, so the line can go entirely.
  s = s.replace(/^\s*export\s*\{[^}]*\}\s*from\s*'[^']*';?\s*$/gm, '');
  s = s.replace(/^export\s+/gm, '');                                     // export decls
  return s;
}

function loadDir(rel) {
  const d = path.join(__dirname, rel);
  return fs.readdirSync(d).filter(f => f.endsWith('.js')).sort()
    .map(f => load(path.join(rel, f))).join(String.fromCharCode(10));
}

const factory = new Function(
  // T1654: the whole FilterControl module family, not just utils.js -- that file
  // is at its 974-line cap, so a re-export seam would leave this harness short a
  // symbol and red on a refactor that changed no behaviour.
  loadDir('../src/components/FilterControl')
  + '\n' + load('../src/utils/conditionEval.js')
  + '\n' + load('../src/utils/formVisibility.js')
  + '\nreturn { evalNode, conditionFieldIds, VISIBILITY_OPS, upgradeVisibleWhen,'
  + ' visibleWhenFieldIds, evalVisibleWhen, hiddenFieldIds, ensureIds, pruneToVisibilityOps };'
);
const {
  evalNode, conditionFieldIds, VISIBILITY_OPS,
  upgradeVisibleWhen, visibleWhenFieldIds, evalVisibleWhen, hiddenFieldIds,
  ensureIds, pruneToVisibilityOps,
} = factory();

let n = 0, failed = 0;
function ok(cond, label) {
  n++;
  if (!cond) { failed++; console.error('FAIL ' + n + ': ' + label); }
}
function eq(a, b, label) { ok(Object.is(a, b), label + ' (got ' + JSON.stringify(a) + ', want ' + JSON.stringify(b) + ')'); }

// ── fixtures ────────────────────────────────────────────────────────────────
// schemaMap: field id -> live field. draft: keyed by field TITLE (as the form
// keeps it), so the id -> title hop is exercised on every assertion below.
const schema = {
  field_1: { title: 'Rodzaj', uidt: 'SingleSelect' },
  field_2: { title: 'Ile', uidt: 'Number' },
  field_3: { title: 'Opis', uidt: 'SingleLineText' },
  field_4: { title: 'Zgoda', uidt: 'Checkbox' },
  field_5: { title: 'Tagi', uidt: 'MultiSelect' },
  field_6: { title: 'Osoba', uidt: 'Links' },
  field_7: { title: 'Uwagi', uidt: 'SingleLineText' },
};
const draft = {
  Rodzaj: { id: 7, value: 'EP', color: 'blue' },
  Ile: 5,
  Opis: 'bardzo pilne',
  Zgoda: true,
  Tagi: [{ id: 1, value: 'alfa' }, { id: 2, value: 'beta' }],
  Osoba: [{ id: 11, label: 'Jan Kowalski' }],
  // Uwagi: absent on purpose — empty / not_empty read a missing key
};
const L = (conds, logic) => (logic ? { logic, conditions: conds } : { conditions: conds });
const ev = (vw, d) => evalVisibleWhen(vw, d || draft, schema);

// ── LEGACY dialect through the REAL path (upgrade -> tree -> evaluator) ──────
eq(ev(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }])), true, 'legacy eq matches a single-select label');
eq(ev(L([{ fieldId: 'field_1', op: 'eq', value: 'XX' }])), false, 'legacy eq misses a different option');
eq(ev(L([{ fieldId: 'field_1', op: 'neq', value: 'XX' }])), true, 'legacy neq is the negation');
eq(ev(L([{ fieldId: 'field_3', op: 'contains', value: 'pilne' }])), true, 'legacy contains hits a substring');
eq(ev(L([{ fieldId: 'field_3', op: 'contains', value: 'PILNE' }])), true, 'contains is case-insensitive');
eq(ev(L([{ fieldId: 'field_3', op: 'contains', value: 'zimne' }])), false, 'legacy contains misses');
eq(ev(L([{ fieldId: 'field_3', op: 'not_contains', value: 'zimne' }])), true, 'legacy not_contains is the negation');
eq(ev(L([{ fieldId: 'field_2', op: 'gt', value: 3 }])), true, 'legacy gt on a number');
eq(ev(L([{ fieldId: 'field_2', op: 'gt', value: 5 }])), false, 'gt is strict');
eq(ev(L([{ fieldId: 'field_2', op: 'gte', value: 5 }])), true, 'gte includes equality');
eq(ev(L([{ fieldId: 'field_2', op: 'lt', value: 9 }])), true, 'legacy lt on a number');
eq(ev(L([{ fieldId: 'field_2', op: 'lte', value: 4 }])), false, 'lte below the value');
eq(ev(L([{ fieldId: 'field_3', op: 'not_empty' }])), true, 'not_empty on a filled field');
eq(ev(L([{ fieldId: 'field_3', op: 'empty' }])), false, 'empty on a filled field');
eq(ev(L([{ fieldId: 'field_7', op: 'empty' }])), true, 'empty on a key the draft does not have');
eq(ev(L([{ fieldId: 'field_7', op: 'not_empty' }])), false, 'not_empty on a missing key');
eq(ev(L([{ fieldId: 'field_4', op: 'eq', value: true }])), true, 'legacy checkbox eq true');
eq(ev(L([{ fieldId: 'field_4', op: 'eq', value: false }])), false, 'legacy checkbox eq false');
eq(ev(L([{ fieldId: 'field_5', op: 'has_any', value: ['alfa'] }])), true, 'has_any hits a multi-select option');
eq(ev(L([{ fieldId: 'field_5', op: 'has_any', value: ['gamma'] }])), false, 'has_any misses');
eq(ev(L([{ fieldId: 'field_5', op: 'has_none', value: ['gamma'] }])), true, 'has_none on an absent option');
eq(ev(L([{ fieldId: 'field_5', op: 'has_none', value: ['alfa'] }])), false, 'has_none on a present option');
// The link case is the reason the upgrade reads the schema: the generic
// `contains` would stringify the chip array to JSON and match ids.
eq(ev(L([{ fieldId: 'field_6', op: 'contains', value: 'Kowalski' }])), true, 'legacy contains on Links reads the chip LABEL');
eq(ev(L([{ fieldId: 'field_6', op: 'contains', value: '11' }])), false, 'a link chip id is NOT matched as text');
eq(ev(L([{ fieldId: 'field_6', op: 'not_contains', value: 'Nowak' }])), true, 'legacy not_contains on Links');

// AND / OR
eq(ev(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }, { fieldId: 'field_2', op: 'gt', value: 99 }])), false, 'default AND needs every condition');
eq(ev(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }, { fieldId: 'field_2', op: 'gt', value: 99 }], 'or')), true, 'logic:or needs one condition');

// Fail-open, both dialects
eq(ev(L([{ fieldId: 'field_1', op: 'made_up' }])), true, 'unknown LEGACY op is fail-open (visible)');
eq(ev({ logicalOperator: 'and', conditions: [{ field: 'field_1', operator: 'made_up_tree_op', value: 'x' }] }), true, 'unknown TREE operator is fail-open');
eq(ev({ conditions: [] }), true, 'an empty rule is always visible');
eq(ev(null), true, 'no rule at all is always visible');

// ── TREE dialect ────────────────────────────────────────────────────────────
eq(ev({ logicalOperator: 'and', conditions: [{ field: 'field_2', operator: 'higher_than', value: '3' }] }), true, 'tree leaf: higher_than');
eq(ev({ logicalOperator: 'and', conditions: [{ field: 'field_1', operator: 'equal', value: 'EP' }] }), true, 'tree leaf: equal on a select');
const GROUP_HIT = {
  logicalOperator: 'and',
  conditions: [
    { field: 'field_1', operator: 'equal', value: 'EP' },
    { type: 'group', logicalOperator: 'or', conditions: [
      { field: 'field_3', operator: 'contains', value: 'zimne' },
      { field: 'field_2', operator: 'equal', value: '5' },
    ] },
  ],
};
eq(ev(GROUP_HIT), true, 'a nested OR group is satisfied by its second leaf');
const GROUP_MISS = JSON.parse(JSON.stringify(GROUP_HIT));
GROUP_MISS.conditions[1].conditions[1].value = '99';
eq(ev(GROUP_MISS), false, 'a nested group false makes the AND root false');
const GROUP_OR_ROOT = JSON.parse(JSON.stringify(GROUP_MISS));
GROUP_OR_ROOT.logicalOperator = 'or';
eq(ev(GROUP_OR_ROOT), true, 'the root operator is honoured independently of the group');
eq(ev({ logicalOperator: 'and', conditions: [
  { field: 'field_2', operator: 'higher_than', value: '3' },
  { fieldId: 'field_1', op: 'eq', value: 'EP' },
] }), true, 'a half-migrated rule (tree leaf + legacy leaf) still evaluates');

// ── upgradeVisibleWhen: the mapping table ───────────────────────────────────
const up = (vw) => upgradeVisibleWhen(vw, schema);
eq(up(L([{ fieldId: 'field_6', op: 'eq', value: 'Jan' }])).conditions[0].operator, 'link_row_contains', 'eq on Links upgrades to link_row_contains');
eq(up(L([{ fieldId: 'field_5', op: 'eq', value: 'alfa' }])).conditions[0].operator, 'multiple_select_has', 'eq on MultiSelect upgrades to multiple_select_has');
eq(up(L([{ fieldId: 'field_4', op: 'eq', value: true }])).conditions[0].operator, 'boolean', 'eq on Checkbox upgrades to boolean');
eq(up(L([{ fieldId: 'field_4', op: 'eq', value: true }])).conditions[0].value, 'true', 'a boolean value becomes the string true');
eq(up(L([{ fieldId: 'field_4', op: 'eq', value: false }])).conditions[0].value, 'false', 'a false checkbox becomes the string false');
eq(up(L([{ fieldId: 'field_5', op: 'has_any', value: ['a', 'b'] }])).conditions[0].value, 'a,b', 'an array value becomes a comma list');
eq(up(L([{ fieldId: 'field_3', op: 'not_contains', value: 'x' }])).conditions[0].operator, 'contains_not', 'not_contains upgrades to contains_not');
eq(up(L([{ fieldId: 'field_2', op: 'gte', value: 1 }])).conditions[0].operator, 'higher_than_or_equal', 'gte upgrades to higher_than_or_equal');
eq(up(L([{ fieldId: 'field_3', op: 'empty' }])).conditions[0].value, undefined, 'a valueless op carries no value');
eq(up(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }])).conditions[0].field, 'field_1', 'fieldId becomes field (rename-safe id kept)');
eq(up(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }])).conditions[0].fieldUidt, 'SingleSelect', 'the upgrade stamps fieldUidt from the live schema');
eq(up(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }], 'or')).logicalOperator, 'or', 'logic:or becomes logicalOperator:or');
eq(up(L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }])).logicalOperator, 'and', 'the default logic is and');
eq(up(L([{ fieldId: 'field_1', op: 'made_up' }])), null, 'a rule of only unmappable ops upgrades to null (= visible)');
eq(up({ conditions: [] }), null, 'an empty rule upgrades to null');
eq(up(null), null, 'no rule upgrades to null');
const alreadyTree = { logicalOperator: 'or', conditions: [{ field: 'field_1', operator: 'equal', value: 'EP' }] };
eq(up(alreadyTree).conditions[0].operator, 'equal', 'a tree leaf passes through the upgrade untouched');
eq(up(alreadyTree).logicalOperator, 'or', 'a tree root keeps its own operator');
ok(VISIBILITY_OPS.has('equal') && VISIBILITY_OPS.has('link_row_contains'), 'the whitelist carries the tokens the upgrade emits');
ok(VISIBILITY_OPS.has('date_is') && !VISIBILITY_OPS.has('date_is_within'), 'exact-date operators are in, the span operator stays out (T953)');

// T953 -- the same table as in backend/scripts/test_form_visibility.py, case for case.
const dateSchema = { field_9: { title: 'Termin', uidt: 'Date' } };
[
  ['date_is', '2026-09-01', '2026-09-01', true], ['date_is', '2026-09-02', '2026-09-01', false],
  ['date_is_not', '2026-09-02', '2026-09-01', true], ['date_is_not', '', '2026-09-01', false],
  ['date_is_before', '2026-08-31', '2026-09-01', true], ['date_is_before', '2026-09-01', '2026-09-01', false],
  ['date_is_on_or_before', '2026-09-01', '2026-09-01', true], ['date_is_on_or_before', '2026-09-02', '2026-09-01', false],
  ['date_is_after', '2026-09-02', '2026-09-01', true], ['date_is_after', '2026-09-01', '2026-09-01', false],
  ['date_is_on_or_after', '2026-09-01', '2026-09-01', true], ['date_is_on_or_after', null, '2026-09-01', false],
  ['date_is', '2026-09-01T23:30', '2026-09-01', true], ['date_is_after', '2026-09-01T23:30', '2026-09-01', false],
].forEach(([operator, cell, day, want]) => {
  const rule = { logicalOperator: 'and', conditions: [{ field: 'field_9', operator, value: 'exact_date::' + day }] };
  eq(evalVisibleWhen(rule, { Termin: cell }, dateSchema), want, operator + ' ' + day + ' on ' + JSON.stringify(cell));
});
const pastedDate = (value) => pruneToVisibilityOps({ conditions: [{ field: 'field_9', operator: 'date_is', value }] });
eq(pastedDate('exact_date::2026-09-01').dropped, 0, 'a pasted exact day is kept');
eq(pastedDate('today').dropped, 1, 'a pasted relative date is dropped and counted');
eq(pruneToVisibilityOps({ conditions: [{ field: 'field_9', operator: 'date_is', value: 'today' }] }, true).dropped, 0, 'control: a section keeps it');
const emitted = ['equal', 'not_equal', 'contains', 'contains_not', 'higher_than', 'higher_than_or_equal',
  'lower_than', 'lower_than_or_equal', 'empty', 'not_empty', 'boolean',
  'multiple_select_has', 'multiple_select_has_not', 'link_row_contains', 'link_row_not_contains'];
ok(emitted.every(op => VISIBILITY_OPS.has(op)), 'every token the legacy upgrade can emit is whitelisted');

// ── the fields a rule READS (cascade / badge / reverse index) ────────────────
eq(visibleWhenFieldIds(L([{ fieldId: 'field_1', op: 'empty' }, { fieldId: 'field_2', op: 'empty' }])).join(','), 'field_1,field_2', 'legacy leaves report their controllers');
eq(visibleWhenFieldIds(GROUP_HIT).join(','), 'field_1,field_3,field_2', 'a tree reports nested group controllers too');

// ── hiddenFieldIds: cascade fixpoint ────────────────────────────────────────
// Opis (field_3) shows when Rodzaj is EP; Ile (field_2) shows when Opis is filled.
const widgets = {
  w1: { type: 'field', config: { fieldId: 'field_3', visibleWhen: L([{ fieldId: 'field_1', op: 'eq', value: 'EP' }]) } },
  w2: { type: 'field', config: { fieldId: 'field_2', visibleWhen: L([{ fieldId: 'field_3', op: 'not_empty' }]) } },
  w3: { type: 'field', config: { fieldId: 'field_1' } },
};
const hid1 = hiddenFieldIds(widgets, draft, schema);
eq(hid1.size, 0, 'both rules met: nothing hidden');
const draftZZ = { ...draft, Rodzaj: { id: 9, value: 'ZZ' } };
const hid2 = hiddenFieldIds(widgets, draftZZ, schema);
eq(hid2.has('field_3'), true, 'the controlled field hides when its rule fails');
eq(hid2.has('field_2'), true, 'and the field controlled by a HIDDEN field cascades hidden');
const widgetsOr = {
  w1: widgets.w1,
  w2: { type: 'field', config: { fieldId: 'field_2', visibleWhen: L([
    { fieldId: 'field_3', op: 'not_empty' },
    { fieldId: 'field_4', op: 'eq', value: true },
  ], 'or') } },
};
const hid3 = hiddenFieldIds(widgetsOr, draftZZ, schema);
eq(hid3.has('field_3'), true, 'OR case: the first field still hides');
eq(hid3.has('field_2'), false, 'OR case: the second condition keeps the dependent visible');
eq(hiddenFieldIds({ w: { type: 'field', config: { fieldId: 'field_1' } } }, draft, schema).size, 0, 'no rules: nothing hidden');
eq(hiddenFieldIds(null, draft, schema).size, 0, 'no widgets: nothing hidden');
// A rule pair that references each other must terminate on the iteration cap.
const cyclic = {
  a: { type: 'field', config: { fieldId: 'field_3', visibleWhen: L([{ fieldId: 'field_2', op: 'not_empty' }]) } },
  b: { type: 'field', config: { fieldId: 'field_2', visibleWhen: L([{ fieldId: 'field_3', op: 'not_empty' }]) } },
};
ok(hiddenFieldIds(cyclic, draft, schema) instanceof Set, 'a cyclic pair terminates instead of spinning');

// ── the shared evaluator keeps its OWN default for colour rules ─────────────
// unknownOp defaults to 'false': a rule nobody can evaluate must not paint.
eq(evalNode({ logicalOperator: 'and', conditions: [{ field: 'field_1', operator: 'made_up_tree_op', value: 'x' }] }, draft, schema), false, 'colour-rule default: an unknown operator is FALSE, not dropped');
eq(conditionFieldIds({ conditions: [{ fieldId: 'field_9', op: 'empty' }] }).join(','), 'field_9', 'the shared walk also understands a legacy leaf');

// ── ensureIds: every row in the builder is addressed by id ─────────────────
// A rule upgraded from the pre-T947 shape carried no ids, and FilterControl keys
// React, SortableContext and findItem/removeItem/updateChild by exactly that --
// two id-less rows collided on key `undefined`, so the group drew a junction chip
// with no body ("two ANDs for one condition") and an edit landed on whichever row
// findItem saw first. Nothing threw, which is why this is asserted and not eyeballed.
const idsOf = (t) => t.conditions.map(c => c.id);
const stamped = ensureIds(upgradeVisibleWhen(L([
  { fieldId: 'field_1', op: 'eq', value: 'EP' },
  { fieldId: 'field_3', op: 'not_empty' },
]), schema));
ok(idsOf(stamped).every(id => typeof id === 'string' && id.length > 0), 'an upgraded rule comes out with ids on every leaf');
eq(new Set(idsOf(stamped)).size, 2, 'and the ids are distinct (the collision that drew a second AND)');
const grouped = ensureIds({ logicalOperator: 'and', conditions: [
  { field: 'field_1', operator: 'equal', value: 'EP' },
  { type: 'group', logicalOperator: 'or', conditions: [{ field: 'field_2', operator: 'not_empty' }] },
] });
ok(typeof grouped.conditions[1].id === 'string', 'a group gets an id too');
ok(typeof grouped.conditions[1].conditions[0].id === 'string', 'and so does a leaf inside it');
eq(grouped.conditions[1].type, 'group', 'stamping does not disturb the node it stamps');
const already = { logicalOperator: 'and', conditions: [{ id: 'keepme', field: 'field_1', operator: 'empty' }] };
eq(ensureIds(already), already, 'a tree that already has ids is returned AS IS (same object — no memo churn)');
eq(ensureIds(already).conditions[0].id, 'keepme', 'and an existing id is never regenerated');
eq(ensureIds(null), null, 'a missing tree survives the walk');
// T2422: FilterControl calls ensureIds on EVERY render. A random id was a new
// React key each time -> the group re-mounted in a loop and nothing was clickable.
const bare = () => ({ logicalOperator: 'and', conditions: [
  { field: 'field_1', operator: 'equal', value: 'EP' },
  { type: 'group', logicalOperator: 'or', conditions: [{ field: 'field_2', operator: 'not_empty' }, { field: 'field_3', operator: 'empty' }] },
] });
eq(JSON.stringify(ensureIds(bare())), JSON.stringify(ensureIds(bare())), 'the same id-less tree gets the SAME ids on every call (no re-mount loop)');
const all = (t) => t.conditions.flatMap(c => [c.id, ...(c.conditions ? all(c) : [])]);
eq(new Set(all(ensureIds(bare()))).size, 4, 'derived ids are distinct across levels');
const clash = ensureIds({ logicalOperator: 'and', conditions: [{ field: 'field_1', operator: 'empty' }, { id: 'auto_0', field: 'field_2', operator: 'empty' }] });
ok(clash.conditions[0].id !== 'auto_0' && clash.conditions[1].id === 'auto_0', 'a derived id never takes one a row already carries');

// ── pruneToVisibilityOps: paste is the one door a foreign operator comes in ──
const pasted = pruneToVisibilityOps({ logicalOperator: 'and', conditions: [
  { field: 'field_1', operator: 'equal', value: 'EP' },
  { field: 'field_2', operator: 'date_is', value: 'today' },
  { type: 'group', logicalOperator: 'or', conditions: [
    { field: 'field_3', operator: 'multiselect_count_lower_than', value: '2' },
    { field: 'field_3', operator: 'not_empty' },
  ] },
] });
eq(pasted.dropped, 2, 'the operators the twins cannot execute are counted, not swallowed');
eq(pasted.tree.conditions.length, 2, 'the survivors stay, group included');
eq(pasted.tree.conditions[1].conditions.length, 1, 'and pruning reaches inside a group');

console.log((failed ? 'FAILED ' : 'OK ') + (n - failed) + '/' + n + ' assertions');
process.exit(failed ? 1 : 0);
