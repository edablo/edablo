#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_color_rule_groups.cjs
 * Regression guard for the conditional color-rule evaluator — shared by every
 * row-based renderer (Table, List, Calendar, Kanban, Gallery, Miniatures,
 * Timeline) via matchRule().color.
 * Run: node frontend/scripts/test_color_rule_groups.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from source so it tracks the actual code:
 *   utils/conditionEval.js            -> evalLeaf, evalNode (T947: the leaf
 *                                        vocabulary moved out of tableHelpers so
 *                                        colour rules and conditional form-field
 *                                        visibility share ONE operator table)
 *   components/table/tableHelpers.jsx -> _evalRule, _normRules, matchRule
 *   components/FilterControl/utils.js -> resolveDateValue, resolveDateRange,
 *                                        resolveWithinRange (date-sub tokens)
 * Asserts:
 *   - nested filter GROUPS evaluate with their own AND/OR (not skipped as
 *     always-true), including double nesting;
 *   - empty groups + incomplete leaves are dropped (backend WHERE parity), and
 *     an empty root rule stays inactive (null);
 *   - flat AND/OR still works (no regression);
 *   - matchRule is first-match-wins across a rule list, accepts the legacy
 *     single-object channel, and skips empty-condition (inactive) rules;
 *   - the date family (T887) resolves its raw token at eval time, reads the cell
 *     day without a tz-shifting Date() parse, and matches the operator semantics
 *     the WHERE builder compiles (point vs period vs within).
 * Exit 0 = all pass, 1 = any fail.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const NL = String.fromCharCode(10);
const SRC = path.join(__dirname, '..', 'src');

// THREE modules used to be spliced together here by hand: a block of
// tableHelpers.jsx cut between two COMMENT texts, a slice of FilterControl/utils.js
// between `export function resolveDateValue` and the words `BACKEND OP MAPPING`,
// and all of conditionEval.js with its imports and `export` keywords stripped.
// Every one of those cuts is an anchor, and the comment-delimited one is the most
// fragile anchor in the repo -- it breaks when somebody REWORDS A COMMENT.
//
// src_module.cjs makes the splice unnecessary: it follows the relative imports, so
// tableHelpers gets the real conditionEval, which in turn gets the real date
// resolvers out of FilterControl/utils.js. The property this file has always cared
// about -- "the suite runs the REAL functions, so the two callers cannot drift
// apart" -- is now enforced by the loader rather than by three hand-kept cuts.
// Measured 2026-09-12: 37 of 37 harnesses of this shape break when a module is
// split, and this one breaks on a reworded comment as well (T1655).
const { _evalRule, matchRule } = loadModule(path.join(SRC, 'components/table/tableHelpers.jsx'));
if (typeof _evalRule !== 'function' || typeof matchRule !== 'function') {
  throw new Error('tableHelpers.jsx no longer exports _evalRule/matchRule -- '
    + 'the rule moved, this file did not follow it');
}
// T1500: this used to pull a one-line wrapper whose ONLY reader was this file.
// The runtime has taken the whole rule through matchRule since T773 S2 (the
// blink flag needs more than the colour), so the wrapper existed to keep this
// test running -- which means the test was guarding the wrapper, not the
// runtime. It now calls what ships and reads .color itself.
const colorOf = (channel, row, sm) => matchRule(channel, row, sm)?.color ?? null;

let pass = 0, fail = 0;
const J = x => JSON.stringify(x);
function eq(label, got, exp) {
  const ok = J(got) === J(exp);
  ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + '  => ' + J(got) + (ok ? '' : '   expected ' + J(exp)));
}

// ── fixtures ────────────────────────────────────────────────────────────────
const row = { Status: 'open', Prio: 'high', Amount: '50' };
const sm = {};
const leaf  = (f, op, v)     => ({ field: f, operator: op, value: v });
const grp   = (lo, conds)    => ({ type: 'group', logicalOperator: lo, conditions: conds });
const rule  = (lo, conds)    => ({ conditions: { logicalOperator: lo, conditions: conds } });
const crule = (c, lo, conds) => ({ color: c, conditions: { logicalOperator: lo, conditions: conds } });
const B = x => !!x;

console.log('=== nested groups (real _evalRule / _evalNode) ===');
// group of ORs inside an AND
eq('AND + (Prio=high OR urgent) matches', B(_evalRule(rule('and', [leaf('Status','equal','open'), grp('or', [leaf('Prio','equal','high'), leaf('Prio','equal','urgent')])]), row, sm)), true);
eq('AND + (Prio=low OR med) no match',    B(_evalRule(rule('and', [leaf('Status','equal','open'), grp('or', [leaf('Prio','equal','low'), leaf('Prio','equal','med')])]), row, sm)), false);
// group satisfies a top-level OR
eq('OR + (Prio=high AND Amount>10) matches', B(_evalRule(rule('or', [leaf('Status','equal','closed'), grp('and', [leaf('Prio','equal','high'), leaf('Amount','higher_than','10')])]), row, sm)), true);
// double nesting: (Prio=high OR (Amount<10 AND Prio=x)) under AND
eq('double-nested group matches via Prio=high', B(_evalRule(rule('and', [leaf('Status','equal','open'), grp('or', [leaf('Prio','equal','high'), grp('and', [leaf('Amount','lower_than','10'), leaf('Prio','equal','x')])])]), row, sm)), true);
// group's own operator honored: (Status=open AND Prio=low) is false -> OR-root with false leaf = no match
eq('inner AND false under OR-root no match', B(_evalRule(rule('or', [leaf('Status','equal','closed'), grp('and', [leaf('Status','equal','open'), leaf('Prio','equal','low')])]), row, sm)), false);

console.log('=== empty / incomplete handling (backend WHERE parity) ===');
eq('empty group ignored under AND', B(_evalRule(rule('and', [leaf('Status','equal','open'), grp('and', [])]), row, sm)), true);
eq('group of only-incomplete children ignored', B(_evalRule(rule('and', [leaf('Status','equal','open'), grp('and', [{ field: '', operator: '' }])]), row, sm)), true);
eq('incomplete leaf ignored', B(_evalRule(rule('and', [leaf('Status','equal','open'), { field: '', operator: '', value: '' }]), row, sm)), true);
eq('empty root rule is inactive (null)', _evalRule(rule('and', []), row, sm), null);

console.log('=== flat conditions regression ===');
eq('flat AND both true', B(_evalRule(rule('and', [leaf('Status','equal','open'), leaf('Prio','equal','high')]), row, sm)), true);
eq('flat AND one false', B(_evalRule(rule('and', [leaf('Status','equal','open'), leaf('Prio','equal','low')]), row, sm)), false);
eq('flat OR one true',   B(_evalRule(rule('or',  [leaf('Status','equal','closed'), leaf('Prio','equal','high')]), row, sm)), true);

console.log('=== matchRule().color: first-match-wins + legacy + inactive skip ===');
// first matching rule top->bottom wins (Prio=high -> green, before Status=open -> blue)
eq('first matching rule wins', colorOf([crule('#red','and',[leaf('Prio','equal','urgent')]), crule('#green','and',[leaf('Prio','equal','high')]), crule('#blue','and',[leaf('Status','equal','open')])], row, sm), '#green');
// empty-condition (inactive) rule is skipped, next matching wins
eq('inactive rule skipped', colorOf([crule('#x','and',[]), crule('#y','and',[leaf('Status','equal','open')])], row, sm), '#y');
// legacy single-object channel still resolves
eq('legacy single-object channel', colorOf(crule('#amber','and',[leaf('Status','equal','open')]), row, sm), '#amber');
// nothing matches -> null
eq('no match -> null', colorOf([crule('#red','and',[leaf('Prio','equal','low')])], row, sm), null);
// undefined channel -> null
eq('empty channel -> null', colorOf(undefined, row, sm), null);

console.log('=== T885: lookup arrays (value-wrapped) vs scalar checkbox ===');
// A lookup cell is [{id, value}]; a native checkbox is a scalar. Both must read
// the same way for `boolean`, and the has_* family must evaluate element-wise
// instead of falling through to `default: false`.
const lrow = {
  Flag:    [{ id: 9, value: true }],
  NoFlag:  [{ id: 9, value: false }],
  Box:     true,
  Names:   [{ id: 1, value: 'Ala' }, { id: 2, value: 'Ola' }],
  Nums:    [{ id: 1, value: 3 }, { id: 2, value: 11 }],
  Blanks:  [{ id: 1, value: '' }, { id: 2, value: 'x' }],
  Opts:    [{ id: 1, value: { id: 5, value: 'done' } }],
};
eq('lookup boolean true matches checked',      B(_evalRule(rule('and', [leaf('Flag','boolean','true')]), lrow, sm)), true);
eq('lookup boolean true does not match unchecked', B(_evalRule(rule('and', [leaf('NoFlag','boolean','true')]), lrow, sm)), false);
eq('lookup boolean false matches unchecked',   B(_evalRule(rule('and', [leaf('NoFlag','boolean','false')]), lrow, sm)), true);
eq('native checkbox unchanged',                B(_evalRule(rule('and', [leaf('Box','boolean','true')]), lrow, sm)), true);
eq('has_value_equal hits an element',          B(_evalRule(rule('and', [leaf('Names','has_value_equal','Ola')]), lrow, sm)), true);
eq('has_not_value_equal negates',              B(_evalRule(rule('and', [leaf('Names','has_not_value_equal','Ola')]), lrow, sm)), false);
eq('has_value_contains is case-insensitive',   B(_evalRule(rule('and', [leaf('Names','has_value_contains','ol')]), lrow, sm)), true);
eq('has_empty_value sees the blank element',   B(_evalRule(rule('and', [leaf('Blanks','has_empty_value','')]), lrow, sm)), true);
eq('has_not_empty_value on a clean array',     B(_evalRule(rule('and', [leaf('Names','has_not_empty_value','')]), lrow, sm)), true);
eq('has_value_higher compares numerically',    B(_evalRule(rule('and', [leaf('Nums','has_value_higher','10')]), lrow, sm)), true);
eq('has_value_higher false when none exceed',  B(_evalRule(rule('and', [leaf('Nums','has_value_higher','20')]), lrow, sm)), false);
eq('has_not_value_lower negates the family',   B(_evalRule(rule('and', [leaf('Nums','has_not_value_lower','2')]), lrow, sm)), true);
eq('select-target lookup unwraps twice',       B(_evalRule(rule('and', [leaf('Opts','has_any_select_option_equal','done')]), lrow, sm)), true);

console.log('=== T887: date operators (raw token resolved at eval time) ===');
// Fixtures are built from TODAY so the relative tokens stay meaningful whenever
// the suite runs; period assertions use a fixed far-past date instead, because
// "10 days ago" may or may not still fall inside the current month.
const _p2 = n => String(n).padStart(2, '0');
const _fd = d => d.getFullYear() + '-' + _p2(d.getMonth() + 1) + '-' + _p2(d.getDate());
const TDY = new Date(); TDY.setHours(0, 0, 0, 0);
const dAdd = n => { const d = new Date(TDY); d.setDate(d.getDate() + n); return d; };
const drow = {
  Due:   _fd(TDY),
  Soon:  _fd(dAdd(3)),
  Old:   '2001-02-03',
  Stamp: _fd(TDY) + 'T23:30:00Z',   // late-evening datetime: no Date() day shift
  Empty: null,
  Dates: [{ id: 1, value: '2001-02-03' }, { id: 2, value: _fd(dAdd(3)) }],
};
eq('date_is today matches today',              B(_evalRule(rule('and', [leaf('Due','date_is','today')]), drow, sm)), true);
eq('date_is today rejects another day',        B(_evalRule(rule('and', [leaf('Soon','date_is','today')]), drow, sm)), false);
eq('date_is this_month spans the period',      B(_evalRule(rule('and', [leaf('Due','date_is','this_month')]), drow, sm)), true);
eq('date_is this_month rejects 2001',          B(_evalRule(rule('and', [leaf('Old','date_is','this_month')]), drow, sm)), false);
eq('date_is_not this_month on an old row',     B(_evalRule(rule('and', [leaf('Old','date_is_not','this_month')]), drow, sm)), true);
eq('date_is_before today',                     B(_evalRule(rule('and', [leaf('Old','date_is_before','today')]), drow, sm)), true);
eq('date_is_before today rejects the future',  B(_evalRule(rule('and', [leaf('Soon','date_is_before','today')]), drow, sm)), false);
eq('date_is_after today',                      B(_evalRule(rule('and', [leaf('Soon','date_is_after','today')]), drow, sm)), true);
eq('date_is_on_or_after today includes today',  B(_evalRule(rule('and', [leaf('Due','date_is_on_or_after','today')]), drow, sm)), true);
eq('date_is_on_or_before today includes today', B(_evalRule(rule('and', [leaf('Due','date_is_on_or_before','today')]), drow, sm)), true);
eq('date_is_within the next 7 days',           B(_evalRule(rule('and', [leaf('Soon','date_is_within','days_from_now::7')]), drow, sm)), true);
eq('date_is_within the next 7 days drops 2001',B(_evalRule(rule('and', [leaf('Old','date_is_within','days_from_now::7')]), drow, sm)), false);
eq('datetime cell keeps its stored day',       B(_evalRule(rule('and', [leaf('Stamp','date_is','today')]), drow, sm)), true);
eq('empty date never matches',                 B(_evalRule(rule('and', [leaf('Empty','date_is','today')]), drow, sm)), false);
eq('empty date is not matched by date_is_not', B(_evalRule(rule('and', [leaf('Empty','date_is_not','today')]), drow, sm)), false);
eq('day_of_month_is hits the day',             B(_evalRule(rule('and', [leaf('Old','day_of_month_is','3')]), drow, sm)), true);
eq('day_of_month_is misses another day',       B(_evalRule(rule('and', [leaf('Old','day_of_month_is','4')]), drow, sm)), false);
eq('has_date_before hits the past element',    B(_evalRule(rule('and', [leaf('Dates','has_date_before','today')]), drow, sm)), true);
eq('has_not_date_before negates it',           B(_evalRule(rule('and', [leaf('Dates','has_not_date_before','today')]), drow, sm)), false);
eq('has_date_after hits the future element',   B(_evalRule(rule('and', [leaf('Dates','has_date_after','today')]), drow, sm)), true);
eq('has_date_equal today matches neither',     B(_evalRule(rule('and', [leaf('Dates','has_date_equal','today')]), drow, sm)), false);
eq('has_date_within the next 7 days',          B(_evalRule(rule('and', [leaf('Dates','has_date_within','days_from_now::7')]), drow, sm)), true);

console.log(NL + 'RESULT: ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
