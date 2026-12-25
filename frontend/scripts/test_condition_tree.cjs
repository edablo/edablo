#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_condition_tree.cjs
 * Regression guard for the automation condition tree (T142, retargeted in T1055).
 * Run: node frontend/scripts/test_condition_tree.cjs   (plain node, no build / no framework)
 *
 * Extracts the REAL functions from components/automations/conditionTree.js and asserts the contract the Builder <-> Formula toggle depends on:
 *   compileTree(tree) -> canonical Baserow formula (and/or nested RIGHT, binary)
 *   parseTree(compileTree(t)) == t                      (lossless round-trip)
 *   values may be constants OR variables ({kind:'var'}) on the right-hand side
 *   a formula we did NOT emit (hand-written / another node) -> null (never rewritten)
 *   unsupported filter operators are reported, never silently loosened
 *
 * T1055 added the hard one: the emitted formula must stay inside the automation
 * RUNTIME vocabulary. Anything else (totext, tonumber, not, infix <>) is not a
 * "wrong result" but an InvalidRuntimeFormula -> HTTP 500 when the node is
 * SAVED, so the last block below greps every compiled shape for banned tokens.
 * Exit 0 = all pass, 1 = any fail.
 */
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

const { compileTree, parseTree, parseTreeAny, asSource, triggerVariables, nodeVariables, iterItemVariables, resultVariable, refsUsed, refExpr, refExprRowId, refExprItem, isVarValue, numericFields, firstRowRefs, linkValueVariables } =
  loadModule(path.join(SRC, 'components/automations/conditionTree.js'));
const { quoteText, unquoteText, readFormula, writeFormula } = loadModule(path.join(SRC, 'components/automations/formula.js'));

let pass = 0, fail = 0;
const eq = (name, got, want) => {
  const a = JSON.stringify(got), b = JSON.stringify(want);
  if (a === b) { pass++; } else { fail++; console.error('FAIL ' + name + '\n  got:  ' + a + '\n  want: ' + b); }
};
const ok = (name, cond, detail) => {
  if (cond) { pass++; } else { fail++; console.error('FAIL ' + name + (detail ? '\n  ' + detail : '')); }
};
const N = 5;
const UIDT = { field_9: 'SingleLineText', field_7: 'Number', field_3: 'Checkbox', field_4: 'SingleSelect' };
const C = (field, operator, value) => ({ id: 'x', type: 'condition', field, operator, value });
const tree = (lo, conds) => ({ logicalOperator: lo, conditions: conds });
const f = (t) => compileTree(t, N, UIDT).formula;

// strip generated ids so a parsed tree can be compared with the authored one
const bare = (n) => n == null ? n : ({
  logicalOperator: n.logicalOperator,
  conditions: (n.conditions || []).map(c => c.type === 'group'
    ? Object.assign({ type: 'group' }, bare(c))
    : { type: 'condition', field: c.field, operator: c.operator, value: c.value }),
});

const G9 = "get('previous_node.5.field_9')";
const G7 = "get('previous_node.5.field_7')";
const G3 = "get('previous_node.5.field_3')";
const T9 = 'concat(' + G9 + ", '')";
const T3 = 'concat(' + G3 + ", '')";
const N7 = 'add(' + G7 + ', 0)';

// ── compile: one condition per operator ─────────────────────────────────────
eq('equal (text)', f(tree('and', [C('field_9', 'equal', 'Done')])),
  "equal(" + T9 + ", 'Done')");
eq('not_equal', f(tree('and', [C('field_9', 'not_equal', 'Done')])),
  "not_equal(" + T9 + ", 'Done')");
eq('contains', f(tree('and', [C('field_9', 'contains', 'ab')])),
  'contains(' + T9 + ", 'ab')");
eq('contains_not', f(tree('and', [C('field_9', 'contains_not', 'ab')])),
  'if(contains(' + T9 + ", 'ab'), false, true)");
eq('empty', f(tree('and', [C('field_9', 'empty', '')])),
  'is_empty(' + T9 + ')');
eq('not_empty', f(tree('and', [C('field_9', 'not_empty', '')])),
  'if(is_empty(' + T9 + '), false, true)');
eq('equal (number field -> numeric compare)', f(tree('and', [C('field_7', 'equal', '1000')])),
  'equal(' + N7 + ', 1000)');
eq('higher_than', f(tree('and', [C('field_7', 'higher_than', '1000')])),
  'greater_than(' + N7 + ', 1000)');
eq('lower_than_or_equal', f(tree('and', [C('field_7', 'lower_than_or_equal', '-2.5')])),
  'less_than_or_equal(' + N7 + ', -2.5)');
eq('boolean checked', f(tree('and', [C('field_3', 'boolean', 'true')])),
  'contains(lower(' + T3 + "), 'true')");
eq('boolean not checked', f(tree('and', [C('field_3', 'boolean', 'false')])),
  'if(contains(lower(' + T3 + "), 'true'), false, true)");
eq('quote escaping', f(tree('and', [C('field_9', 'equal', "O'Brien")])),
  'equal(' + T9 + ", 'O\\'Brien')");
eq('empty tree -> empty formula (always matches)', f(tree('and', [])), '');

// ── compile: the value is a VARIABLE, not a constant ────────────────────────
eq('text vs variable', f(tree('and', [C('field_9', 'equal', { kind: 'var', expr: refExpr(N, 4) })])),
  'equal(' + T9 + ", concat(get('previous_node.5.field_4'), ''))");
eq('number vs variable', f(tree('and', [C('field_7', 'higher_than', { kind: 'var', expr: refExprRowId(N) })])),
  'greater_than(' + N7 + ", add(get('previous_node.5.id'), 0))");
eq('isVarValue', [isVarValue({ kind: 'var', expr: 'x' }), isVarValue('Done')], [true, false]);

// ── compile: and/or are BINARY -> nested right ──────────────────────────────
eq('three ANDs nest right',
  f(tree('and', [C('field_9', 'equal', 'a'), C('field_9', 'equal', 'b'), C('field_9', 'equal', 'c')])),
  "and(equal(" + T9 + ", 'a'), and(equal(" + T9 + ", 'b'), equal(" + T9 + ", 'c')))");
eq('OR of two',
  f(tree('or', [C('field_9', 'equal', 'a'), C('field_9', 'equal', 'b')])),
  "or(equal(" + T9 + ", 'a'), equal(" + T9 + ", 'b'))");
eq('nested group',
  f(tree('and', [C('field_9', 'equal', 'a'),
    { id: 'g', type: 'group', logicalOperator: 'or', conditions: [C('field_7', 'higher_than', '1'), C('field_7', 'lower_than', '0')] }])),
  "and(equal(" + T9 + ", 'a'), or(greater_than(" + N7 + ', 1), less_than(' + N7 + ', 0)))');

// ── round-trip ──────────────────────────────────────────────────────────────
const trips = [
  tree('and', [C('field_9', 'equal', 'Done')]),
  tree('and', [C('field_9', 'not_equal', 'Done')]),
  tree('and', [C('field_9', 'contains', "O'Brien")]),
  tree('and', [C('field_9', 'contains_not', 'ab')]),
  tree('and', [C('field_9', 'empty', '')]),
  tree('and', [C('field_9', 'not_empty', '')]),
  tree('and', [C('field_3', 'boolean', 'true')]),
  tree('and', [C('field_3', 'boolean', 'false')]),
  tree('and', [C('field_7', 'higher_than', '1000')]),
  tree('and', [C('field_7', 'higher_than_or_equal', '1000')]),
  tree('and', [C('field_7', 'lower_than', '0')]),
  tree('and', [C('field_7', 'equal', '12')]),
  tree('and', [C('field_9', 'equal', { kind: 'var', expr: refExpr(N, 4) })]),
  tree('and', [C('field_7', 'lower_than', { kind: 'var', expr: refExprRowId(N) })]),
  tree('and', [C('field_9', 'equal', 'a'), C('field_9', 'contains', 'b'), C('field_9', 'not_empty', '')]),
  tree('or', [C('field_9', 'equal', 'a'), C('field_7', 'higher_than', '3')]),
  tree('and', [C('field_9', 'equal', 'a'),
    { id: 'g', type: 'group', logicalOperator: 'or', conditions: [C('field_7', 'higher_than', '1'), C('field_7', 'lower_than', '0')] }]),
];
for (const t of trips) {
  eq('round-trip ' + f(t).slice(0, 46), bare(parseTree(f(t), N)), bare(t));
}

// ── parse: what must NOT be claimed by the builder ──────────────────────────
eq('empty formula -> empty tree', parseTree('', N), { logicalOperator: 'and', conditions: [] });
eq('hand-written -> null', parseTree('if(equal(' + T9 + ", 'Done'), 'a', 'b')", N), null);
eq('bare reference -> null', parseTree(G9, N), null);
eq('another node -> null', parseTree("equal(concat(get('previous_node.8.field_9'), ''), 'Done')", N), null);
// T1056 CHANGED THIS ON PURPOSE: an RHS variable from another node used to make
// the whole condition unparseable (it fell to Formula mode). The value is stored
// verbatim, so there was never anything to mistranslate — it now round-trips.
eq('variable from another node -> parses (T1056)',
  bare(parseTree('equal(' + T9 + ", concat(get('previous_node.8.field_4'), ''))", N)),
  bare(tree('and', [C('field_9', 'equal', { kind: 'var', expr: "get('previous_node.8.field_4')" })])));
eq('field() dialect -> null', parseTree("field('Status') = 'Done'", N), null);
// the pre-T1055 dialect is NOT ours any more: it must fall to Formula mode
// rather than round-trip into a builder row that would recompile fine.
eq('old totext dialect -> null', parseTree("totext(" + G9 + ") = 'Done'", N), null);
eq('old tonumber dialect -> null', parseTree('tonumber(totext(' + G7 + ')) > 1000', N), null);
eq('partially ours -> null (all or nothing)',
  parseTree('and(equal(' + T9 + ", 'a'), greater_than(length(" + T9 + '), 2))', N), null);
eq('three-arg and -> null', parseTree('and(a, b, c)', N), null);

// ── unsupported operators are reported, not loosened ────────────────────────
const r = compileTree(tree('and', [C('field_9', 'equal', 'a'), C('field_9', 'contains_word', 'b')]), N, UIDT);
eq('unsupported reported', r.unsupported, ['contains_word']);
eq('unsupported skipped, rest compiles', r.formula, "equal(" + T9 + ", 'a')");

// ── variables + refsUsed ────────────────────────────────────────────────────
const vars = triggerVariables(N, [
  { id: 'field_9', title: 'Status', uidt: 'SingleSelect' },
  { id: 'field_7', title: 'Amount', base_uidt: 'Number', uidt: 'Number' },
]);
eq('variables', vars, [
  { name: 'Row ID', type: 'Number', expr: "get('previous_node.5.0.id')", group: 'Trigger' },
  { name: 'Status', type: 'SingleSelect', expr: "get('previous_node.5.0.field_9.value')", group: 'Trigger', raw: "get('previous_node.5.0.field_9')" },
  { name: 'Amount', type: 'Number', expr: "get('previous_node.5.0.field_7')", group: 'Trigger' },
]);
eq('no trigger -> no variables', triggerVariables(null, []), []);

// ── T144 S5: per-node producers ─────────────────────────────────────────────
eq('nodeVariables group + exprs', nodeVariables(9, [{ id: 'field_4', title: 'Owner', uidt: 'SingleLineText' }], 'Get single row (step 2)'), [
  { name: 'Row ID', type: 'Number', expr: refExprRowId(9), group: 'Get single row (step 2)' },
  { name: 'Owner', type: 'SingleLineText', expr: refExpr(9, 4), group: 'Get single row (step 2)' },
]);
eq('resultVariable', resultVariable(7, 'Summarize (step 3)'),
  [{ name: 'Result', type: 'Number', expr: "get('previous_node.7.result')", group: 'Summarize (step 3)' }]);
eq('resultVariable no node', resultVariable(null, 'x'), []);
eq('refsUsed', refsUsed(compileTree(tree('and', [C('field_9', 'equal', { kind: 'var', expr: refExprRowId(N, true) })]), { kind: 'node', id: N, list: true }, UIDT).formula, vars),
  ['Trigger → Row ID', 'Trigger → Status']);

// ── T1055: which conditions can abort a run on a blank cell ─────────────────
eq('numericFields flags the numeric ones',
  numericFields(tree('and', [C('field_9', 'equal', 'a'), C('field_7', 'higher_than', '3')]), UIDT), ['field_7']);
eq('numericFields ignores text-only trees',
  numericFields(tree('and', [C('field_9', 'contains', 'a')]), UIDT), []);
eq('numericFields walks groups',
  numericFields(tree('and', [{ id: 'g', type: 'group', logicalOperator: 'or', conditions: [C('field_7', 'equal', '1')] }]), UIDT),
  ['field_7']);

// ── T1055: nothing outside the runtime vocabulary may ever be emitted ───────
// (a banned token here is not a wrong answer -- it is a 500 when the node saves)
const BANNED = /\b(totext|tonumber|to_number|not)\s*\(|<>/;
const ALL_OPS = ['equal', 'not_equal', 'contains', 'contains_not', 'higher_than',
  'higher_than_or_equal', 'lower_than', 'lower_than_or_equal', 'empty', 'not_empty', 'boolean'];
for (const op of ALL_OPS) {
  for (const [field, val] of [['field_9', 'x'], ['field_7', '3'], ['field_3', 'false'],
    ['field_9', { kind: 'var', expr: refExpr(N, 4) }]]) {
    const out = f(tree('and', [C(field, op, val)]));
    ok('runtime vocabulary: ' + op + ' on ' + field, !BANNED.test(out), 'emitted: ' + out);
  }
}
// the whole allowed surface, spelled out so a future edit has to face the list
const ALLOWED_FN = new Set(['equal', 'not_equal', 'greater_than', 'greater_than_or_equal',
  'less_than', 'less_than_or_equal', 'contains', 'lower', 'is_empty', 'concat', 'add',
  'and', 'or', 'if', 'get']);
const usedFns = new Set();
for (const op of ALL_OPS) {
  const out = f(tree('and', [C('field_9', op, 'x'), C('field_7', op, '3')]));
  for (const m of out.matchAll(/([a-z_]+)\s*\(/g)) usedFns.add(m[1]);
}
const stray = [...usedFns].filter(x => !ALLOWED_FN.has(x));
eq('no function outside the runtime registry', stray, []);

// ── T1056: a condition may read a LOOP ITEM, addressed by field TITLE ───────
const ITER_FIELDS = [
  { id: 'field_9', title: 'Status', uidt: 'SingleLineText' },
  { id: 'field_7', title: 'Amount', base_uidt: 'Number', uidt: 'Number' },
  { id: 'field_2', title: 'Odd.Name', uidt: 'SingleLineText' },
];
const ITER = { kind: 'iter', id: 12, fields: ITER_FIELDS };
const fi = (t) => compileTree(t, ITER, UIDT).formula;
const I9 = "concat(get('current_iteration.12.item.Status'), '')";
const I7 = "add(get('current_iteration.12.item.Amount'), 0)";

eq('iter: equal (text)', fi(tree('and', [C('field_9', 'equal', 'Done')])),
  'equal(' + I9 + ", 'Done')");
eq('iter: higher_than (number)', fi(tree('and', [C('field_7', 'higher_than', '10')])),
  'greater_than(' + I7 + ', 10)');
eq('iter: not_empty', fi(tree('and', [C('field_9', 'not_empty', '')])),
  'if(is_empty(' + I9 + '), false, true)');
eq('iter: round-trip', bare(parseTree(fi(tree('and', [C('field_9', 'equal', 'Done')])), ITER)),
  bare(tree('and', [C('field_9', 'equal', 'Done')])));
eq('iter: round-trip (number + group)',
  bare(parseTree(fi(tree('or', [C('field_7', 'higher_than', '10'), C('field_9', 'contains', 'x')])), ITER)),
  bare(tree('or', [C('field_7', 'higher_than', '10'), C('field_9', 'contains', 'x')])));

// a title the engine cannot path-address is REPORTED, never compiled blind
const rIter = compileTree(tree('and', [C('field_9', 'equal', 'a'), C('field_2', 'equal', 'b')]), ITER, UIDT);
eq('iter: unaddressable title reported', rIter.unsupported,
  ['a field the loop item cannot address by title']);
eq('iter: the rest still compiles', rIter.formula, 'equal(' + I9 + ", 'a')");

// the two dialects must not claim each other's formulas
eq('node formula is not the loop item', parseTree(f(tree('and', [C('field_9', 'equal', 'Done')])), ITER), null);
eq('loop formula is not the node', parseTree(fi(tree('and', [C('field_9', 'equal', 'Done')])), N), null);
eq('another loop id -> null',
  parseTree(fi(tree('and', [C('field_9', 'equal', 'Done')])), { kind: 'iter', id: 13, fields: ITER_FIELDS }), null);

// ── T1056: which producer wrote this formula? ───────────────────────────────
const SOURCES = [N, ITER];
eq('parseTreeAny picks the node', parseTreeAny(f(tree('and', [C('field_9', 'equal', 'Done')])), SOURCES).source, N);
eq('parseTreeAny picks the loop', parseTreeAny(fi(tree('and', [C('field_9', 'equal', 'Done')])), SOURCES).source, ITER);
eq('parseTreeAny tree is usable',
  bare(parseTreeAny(fi(tree('and', [C('field_9', 'equal', 'Done')])), SOURCES).tree),
  bare(tree('and', [C('field_9', 'equal', 'Done')])));
eq('parseTreeAny: empty formula -> first source + empty tree',
  [parseTreeAny('', SOURCES).source, bare(parseTreeAny('', SOURCES).tree)],
  [N, { logicalOperator: 'and', conditions: [] }]);
eq('parseTreeAny: nobody claims a hand-written formula',
  parseTreeAny("equal(concat(get('previous_node.99.field_1'), ''), 'x')", SOURCES), null);
eq('parseTreeAny: no sources -> null', parseTreeAny('x', []), null);

// ── T1056: an RHS variable may come from ANY node now ───────────────────────
const FOREIGN = { kind: 'var', expr: "get('previous_node.8.field_4')" };
eq('foreign variable compiles', f(tree('and', [C('field_9', 'equal', FOREIGN)])),
  'equal(' + T9 + ", concat(get('previous_node.8.field_4'), ''))");
eq('foreign variable round-trips',
  bare(parseTree(f(tree('and', [C('field_9', 'equal', FOREIGN)])), N)),
  bare(tree('and', [C('field_9', 'equal', FOREIGN)])));
const LOOPVAR = { kind: 'var', expr: "get('current_iteration.12.item.Amount')" };
eq('loop variable as RHS on a node condition',
  bare(parseTree(f(tree('and', [C('field_7', 'higher_than', LOOPVAR)])), N)),
  bare(tree('and', [C('field_7', 'higher_than', LOOPVAR)])));

// asSource normalises the legacy shorthand
eq('asSource(number)', asSource(5), { kind: 'node', id: 5 });
eq('asSource(null)', asSource(null), null);
eq('refExprItem', refExprItem(3, 'Due date'), "get('current_iteration.3.item.Due date')");
eq('iterItemVariables skips unaddressable titles',
  iterItemVariables(12, ITER_FIELDS, 'Loop').map(v => v.name), ['Row ID', 'Index', 'Status', 'Amount']);

// ── T2489: the trigger hands over a LIST of rows ────────────────────────────
// (its values need the row number; every one-row step stays as it was)
const TRIG = { kind: 'node', id: 5, list: true };
const ONE = { kind: 'node', id: 5 };
const everyOp = tree('and', [C('field_9', 'equal', 'Done'), C('field_9', 'not_equal', 'x'), C('field_9', 'contains', 'a'),
  C('field_9', 'contains_not', 'b'), C('field_9', 'empty', ''), C('field_9', 'not_empty', ''), C('field_3', 'boolean', 'true'),
  C('field_3', 'boolean', 'false'), C('field_7', 'higher_than', '3'),
  C('field_9', 'equal', { kind: 'var', expr: "get('previous_node.5.0.field_4')" })]);
const numbered = compileTree(everyOp, TRIG, UIDT).formula;
const short = compileTree(everyOp, ONE, UIDT).formula;
ok('trigger condition: every left side has the row number', !/previous_node\.5\.field_/.test(numbered), numbered);
ok('one-row step condition: no row number on the left side', short.replace("get('previous_node.5.0.field_4')", '').indexOf('.5.0.') < 0, short);
eq('trigger condition round-trips', bare(parseTree(numbered, TRIG)), bare(everyOp));
eq('a condition saved in the short form still opens', bare(parseTree(short, TRIG)), bare(everyOp));
eq('and is written back with the number', compileTree(parseTree(short, TRIG), TRIG, UIDT).formula, numbered);
eq('a one-row step does not claim a numbered reference', parseTree("is_empty(concat(get('previous_node.5.0.field_9'), ''))", ONE), null);
eq('one-row step variables keep their form', nodeVariables(9, [{ id: 'field_4', title: 'Owner' }], 'Get row').map(v => v.expr),
  ["get('previous_node.9.id')", "get('previous_node.9.field_4')"]);

// the same cases as backend/automation_row_refs.py
const CASES = JSON.parse(fs.readFileSync(path.join(__dirname, '../../backend/scripts/automation_row_refs_cases.json'), 'utf8'));
for (const [name, before, after] of CASES) {
  eq('repair: ' + name, firstRowRefs(before, 5), after);
  eq('repair twice: ' + name, firstRowRefs(firstRowRefs(before, 5), 5), after);
}
const OLD = "get('previous_node.5.field_9')", NEW = "get('previous_node.5.0.field_9')";
eq('repair inside a service', firstRowRefs({ row_id: { formula: OLD, mode: 'simple' }, edges: [{ condition: { formula: OLD } }], filters: [
  { value: OLD, value_is_formula: false }, { value: OLD, value_is_formula: true }], body: { formula: OLD, mode: 'raw' }, table_id: 5, x: null }, 5),
{ row_id: { formula: NEW, mode: 'simple' }, edges: [{ condition: { formula: NEW } }], filters: [
  { value: OLD, value_is_formula: false }, { value: NEW, value_is_formula: true }], body: { formula: OLD, mode: 'raw' }, table_id: 5, x: null });

// ── T2495: a select is an object, a multiple select / a link a list of objects ──
const SF = [{ id: 'field_1', title: 'Status', uidt: 'SingleSelect' }, { id: 'field_2', title: 'Tags', uidt: 'MultiSelect' },
  { id: 'field_3', title: 'Client', uidt: 'LinkToAnotherRecord' }, { id: 'field_4', title: 'Name', uidt: 'SingleLineText' }];
const SU = Object.fromEntries(SF.map(x => [x.id, x.uidt]));
const NS = { kind: 'node', id: 5, list: true, fields: SF }, LS = { kind: 'iter', id: 6, fields: SF };
const one = (field, operator, value) => tree('and', [C(field, operator, value)]);
const cf = (t, src) => compileTree(t, src, SU);
const rowOf = (...labels) => JSON.stringify(labels.map(label => ({ id: 'name:' + label, label })));
eq('select is', cf(one('field_1', 'equal', 'Done'), NS).formula, "equal(concat(get('previous_node.5.0.field_1.value'), ''), 'Done')");
eq('select is, loop item', cf(one('field_1', 'equal', 'Done'), LS).formula, "equal(concat(get('current_iteration.6.item.Status.value'), ''), 'Done')");
eq('multiple select contains', cf(one('field_2', 'contains', 'Urg'), NS).formula, "contains(concat(get('previous_node.5.0.field_2.*.value'), ''), 'Urg')");
eq('a text field is not touched', cf(one('field_4', 'equal', 'Done'), NS).formula, "equal(concat(get('previous_node.5.0.field_4'), ''), 'Done')");
eq('multiple select has any of', cf(one('field_2', 'multiple_select_has', 'Urgent,VIP'), NS).formula,
  "or(contains(concat(',', get('previous_node.5.0.field_2.*.value'), ','), ',Urgent,'), contains(concat(',', get('previous_node.5.0.field_2.*.value'), ','), ',VIP,'))");
eq('nothing picked = no condition', cf(one('field_2', 'multiple_select_has', ''), NS), { formula: '', unsupported: [] });
const VAR1 = { kind: 'var', expr: "get('previous_node.5.0.field_1.value')" };
for (const [label, src] of [['trigger', NS], ['loop', LS]]) {
  for (const [field, op, value] of [
    ['field_1', 'equal', 'Done'], ['field_1', 'not_equal', "it's"], ['field_1', 'empty', ''], ['field_1', 'not_empty', ''],
    ['field_1', 'contains', 'on'], ['field_1', 'single_select_is_any_of', 'Open'], ['field_1', 'single_select_is_any_of', 'Open,Done,Third'],
    ['field_1', 'single_select_is_none_of', 'Open'], ['field_1', 'single_select_is_none_of', 'Open,Done'],
    ['field_2', 'multiple_select_has', 'Urgent'], ['field_2', 'multiple_select_has', 'Urgent,VIP,Paid'], ['field_2', 'multiple_select_has_not', 'Urgent,VIP'],
    ['field_2', 'multiple_select_has', VAR1], ['field_2', 'contains_not', 'x'], ['field_2', 'empty', ''],
    ['field_3', 'link_row_has', rowOf('Acme')], ['field_3', 'link_row_has', rowOf('Acme', "Smith, John's")], ['field_3', 'link_row_has_not', rowOf('Acme', 'Bolt')],
    ['field_3', 'link_row_contains', 'Ac'], ['field_3', 'link_row_not_contains', 'Ac'], ['field_3', 'not_empty', ''],
  ]) {
    const a = one(field, op, value), b = tree('or', [C('field_4', 'equal', 'x'), C(field, op, value), { type: 'group', logicalOperator: 'and', conditions: [C('field_4', 'empty', ''), C(field, op, value)] }]);
    const name = label + ': ' + op + ' ' + JSON.stringify(value);
    ok(name + ' compiles', cf(a, src).unsupported.length === 0 && !!cf(a, src).formula, cf(a, src));
    eq(name + ' opens again', bare(parseTree(cf(a, src).formula, src)), bare(a));
    eq(name + ' opens again in a group', bare(parseTree(cf(b, src).formula, src)), bare(b));
  }
}
eq('a condition saved before T2495 opens in the builder', bare(parseTree("equal(concat(get('previous_node.5.0.field_1'), ''), 'Done')", NS)), bare(one('field_1', 'equal', 'Done')));
eq('variables read the text', nodeVariables(9, SF, 'Get row').map(v => v.expr), ["get('previous_node.9.id')", "get('previous_node.9.field_1.value')",
  "get('previous_node.9.field_2.*.value')", "get('previous_node.9.field_3.*.value')", "get('previous_node.9.field_4')"]);
eq('loop variables read the text', iterItemVariables(6, SF, 'L')[2].expr, "get('current_iteration.6.item.Status.value')");
eq('into a link field the records are kept', linkValueVariables(nodeVariables(9, SF, 'g')).map(v => v.expr).slice(2, 4), ["get('previous_node.9.field_2.*.value')", "get('previous_node.9.field_3')"]);
eq('the label under the box knows both forms', refsUsed("get('previous_node.9.field_3')", nodeVariables(9, SF, 'g')), ['g → Client']);

// ── T2622: a text and its literal. `reads` is Baserow's own rule (parser.py,
// convert_string_literal_token_to_string + the lexer's '\\'. | ~quote): what the engine makes of it.
const reads = (lit) => {
  const m = lit.match(/^(['"])((?:\\[\s\S]|(?!\1)[^\\])*)\1$/);
  return m ? m[2].split('\\' + m[1]).join(m[1]) : 'SYNTAX ERROR';
};
for (const t of ["It's ready", "Can't do", "'", "''", "a 'b' c", 'say "hi"', `it's "so"`, 'C:\\new', "a\\'b", 'two\nlines', '', 'x, y) (z']) {
  eq('engine reads ' + JSON.stringify(t), reads(quoteText(t)), t);
  eq('the field shows it again ' + JSON.stringify(t), readFormula(writeFormula({ text: t, advanced: false })), { text: t, advanced: false });
  for (const op of ['equal', 'not_equal', 'contains', 'contains_not']) {
    const a = tree('or', [C('field_9', op, t), C('field_9', 'equal', 'x')]);
    eq(op + ' opens in the builder ' + JSON.stringify(t), bare(parseTree(f(a), N)), bare(a));
  }
}
const picked = one('field_1', 'single_select_is_any_of', "Can't do,Done");
eq("a choice named Can't do opens in the builder", bare(parseTree(cf(picked, NS).formula, NS)), bare(picked));
eq('two texts side by side are not one text', [unquoteText("'It''s'"), unquoteText("'a' + 'b'"), readFormula("'a' + 'b'").advanced], [null, null, true]);

console.log((fail ? 'FAIL' : 'PASS') + ' condition tree — ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
