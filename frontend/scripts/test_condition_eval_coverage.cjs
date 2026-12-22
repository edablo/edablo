#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_condition_eval_coverage.cjs -- T1341.
 *
 * The screen half of test_filter_op_coverage.py. That file asks "can the BACKEND
 * run every filter the designer is offered"; this one asks the same of the
 * BROWSER, because two different engines evaluate the same saved rule:
 *
 *   colour rules on screen -> utils/conditionEval.js  (this file's subject)
 *   the same rules on paper -> pdf_paint.py -> filters_sql.py
 *
 * `TableColorRulesEditor.jsx` renders a BARE <FilterControl>, so a designer may
 * pick ANY operator the picker offers for a field kind. Until T1341 nine of them
 * had no `case` in conditionEval and fell into `default: return false`: the rule
 * never fired on screen, fired normally in the PDF, and said nothing either way
 * -- an unmatched operator looks exactly like "no row matched". That is the
 * failure shape filed five times against the SQL side (T874, T883, T1031 S14,
 * T1153, T1155) and once here.
 *
 * Both sides are READ FROM SOURCE, never transcribed. A transcription ages in
 * the direction of the thing it guards, which is how the eleven operator
 * dictionaries T1173 and T1341 merged got out of step in the first place.
 *
 * Run: node frontend/scripts/test_condition_eval_coverage.cjs
 */
'use strict';

const fs = require('fs');
const path = require('path');
const { loadModule, requireExport } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
const UTILS = path.join(ROOT, 'frontend/src/components/FilterControl/utils.js');
const EVAL = path.join(ROOT, 'frontend/src/utils/conditionEval.js');

let PASS = 0, FAIL = 0;
function chk(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}

// T1654 had this read the module FAMILY (every .js in the directory, concatenated)
// because utils.js sits at its 974-line cap beside five siblings, so an export can
// only move outward. That cure worked there and stops working one step later: it
// finds the text of `export const OPERATORS` wherever it now lives, and then has to
// PARSE it -- a brace-balanced reader plus two regexes recovering a structure that
// the module already has as an object. Measured 2026-09-12 (T1655): a module split
// breaks 37 of 37 harnesses of this shape, and a family-read only postpones it to
// the first sibling that re-exports rather than declares.
//
// So the operator table is LOADED, not parsed. The per-kind grouping the assertions
// need is the object's own shape, and a reworded comment or a moved declaration
// cannot disturb it.
const evalSrc = fs.readFileSync(EVAL, 'utf8');

// ── what the picker OFFERS ───────────────────────────────────────────────────
const OPERATORS = requireExport(UTILS, 'OPERATORS');
const offered = new Set();
const kindOf = {};
for (const [kind, list] of Object.entries(OPERATORS)) {
  for (const op of list || []) {
    if (!op || typeof op.value !== 'string') continue;
    offered.add(op.value);
    (kindOf[op.value] = kindOf[op.value] || []).push(kind);
  }
}

chk('utils.js parsed: OPERATORS is non-trivial', offered.size >= 50, offered.size);

// ── what the evaluator HANDLES ───────────────────────────────────────────────
// Every `case '<name>':` label in evalLeaf's switch. Fall-through labels stacked
// above one block each count, which is what we want: each is a handled name.
const handled = new Set([...evalSrc.matchAll(/case\s+'([^']+)'\s*:/g)].map(m => m[1]));

chk('conditionEval.js parsed: the switch has cases', handled.size >= 40, handled.size);

// ── 1. COVERED: every offered operator has a case ────────────────────────────
// always_true / always_false never reach evalLeaf -- evalNode's callers strip
// them -- and the two "value" pseudo-entries are operands, not operators.
const NOT_A_LEAF = new Set(['always_true', 'always_false']);
const uncovered = [...offered].filter(op => !handled.has(op) && !NOT_A_LEAF.has(op)).sort();
chk('every operator the picker offers has a case in conditionEval',
    uncovered.length === 0,
    uncovered.map(op => op + ' (' + (kindOf[op] || []).join('/') + ')'));

// ── 2. The nine T1341 added, by name ─────────────────────────────────────────
// Named explicitly so a future refactor that deletes one is a red test rather
// than a silently shrinking set. Each was CONFIRMED missing by the 2026-09-02
// audit; each is reachable from the colour-rule editor.
const T1341 = ['filename_contains', 'files_lower_than', 'has_file_type',
               'is_even_and_whole', 'length_is_lower_than', 'starts_with',
               'user_is', 'user_is_exactly', 'user_is_not'];
const missing1341 = T1341.filter(op => !handled.has(op));
chk('the nine operators T1341 added are still handled', missing1341.length === 0, missing1341);

// ── 3. No case for a name nothing offers ─────────────────────────────────────
// The reverse drift: a case kept alive for an operator the picker retired reads
// as coverage that is not exercised. Reported, not failed, for three reasons --
// evalLeaf also serves visibility rules and automations, whose vocabularies are
// narrower subsets; the `has_*` element-wise names come from the lookup kinds;
// and the scan is deliberately dumb about WHICH switch a label belongs to, so
// the five span names (before/after/on_or_before/on_or_after/within) of the
// inner `_dateHit` switch show up here too. None of that can hide a gap: an
// extra name in `handled` can only ever make claim 1 more forgiving toward a
// name the picker does not offer, and claim 1 only reads names it DOES offer.
const orphan = [...handled].filter(op => !offered.has(op)).sort();
if (orphan.length) console.log('note  cases with no picker entry (%d): %s', orphan.length, orphan.join(', '));

// ── 4. The control run: this guard must be able to FAIL ──────────────────────
// A coverage test that cannot go red measures silence. Inject an operator into
// the parsed picker table exactly as adding one to utils.js would.
const DUMMY = 't1341_dummy_operator';
offered.add(DUMMY);
const wouldCatch = ![...offered].filter(op => !handled.has(op) && !NOT_A_LEAF.has(op)).every(op => op !== DUMMY);
chk('control run: an operator with no case is DETECTED', wouldCatch);
offered.delete(DUMMY);

// ── 5. BEHAVIOUR: a case that exists but answers wrongly is still the bug ────
// Claims 1-4 count `case` labels. `case 'starts_with': return false;` would pass
// every one of them and leave the rule exactly as broken as no case at all, so
// the nine are exercised here against the semantics filters_sql.py compiles.
// The two date helpers stay FAKE on purpose -- none of the nine operators below
// touches a date, and a real resolver would make these assertions depend on the
// clock. `inject` is how the loader is told that: an injected name is left alone
// instead of being bound to the real module, so the fake survives.
const { evalLeaf, evalNode } = loadModule(EVAL, {
  inject: { resolveDateRange: () => ['', ''], resolveWithinRange: () => ['', ''] },
});

const leaf = (op, value, rowVal) =>
  evalLeaf({ field: 'field_1', operator: op, value }, { field_1: rowVal }, null);

// starts_with -- ILIKE 'val%'. An empty operand matches everything, the same way
// a dropped condition does.
chk('starts_with matches a prefix, case-insensitively', leaf('starts_with', 'ab', 'ABCdef') === true);
chk('starts_with does not match mid-string', leaf('starts_with', 'bc', 'abcdef') === false);
chk('starts_with with an empty operand matches', leaf('starts_with', '', 'abc') === true);

// length_is_lower_than -- CHAR_LENGTH(...) < n; a non-numeric operand is dropped.
chk('length_is_lower_than compares length', leaf('length_is_lower_than', '4', 'abc') === true);
chk('length_is_lower_than is exclusive', leaf('length_is_lower_than', '3', 'abc') === false);
chk('length_is_lower_than drops a non-numeric operand',
    leaf('length_is_lower_than', 'x', 'abc') === null);

// is_even_and_whole -- n % 2 = 0 AND n = FLOOR(n).
chk('is_even_and_whole accepts an even whole number', leaf('is_even_and_whole', '', 4) === true);
chk('is_even_and_whole rejects an odd one', leaf('is_even_and_whole', '', 3) === false);
chk('is_even_and_whole rejects a fraction', leaf('is_even_and_whole', '', 4.5) === false);
chk('is_even_and_whole rejects a non-number', leaf('is_even_and_whole', '', 'abc') === false);

// The attachment family reads FILE objects, not the `.value` envelope _elems unwraps.
const FILES = [{ visible_name: 'Invoice.PDF', mime_type: 'application/pdf', is_image: false },
               { visible_name: 'photo.jpg', mime_type: 'image/jpeg', is_image: true }];
chk('filename_contains matches a file name, case-insensitively',
    leaf('filename_contains', 'invoice', FILES) === true);
chk('filename_contains misses what is not there',
    leaf('filename_contains', 'receipt', FILES) === false);
chk('filename_contains drops an empty operand',
    leaf('filename_contains', '', FILES) === null);
chk('has_file_type image reads is_image', leaf('has_file_type', 'image', FILES) === true);
chk('has_file_type document reads the mime prefix',
    leaf('has_file_type', 'document', FILES) === true);
chk('has_file_type video finds none here', leaf('has_file_type', 'video', FILES) === false);
chk('has_file_type drops an unrecognised type', leaf('has_file_type', 'banana', FILES) === null);
chk('files_lower_than counts the array', leaf('files_lower_than', '3', FILES) === true);
chk('files_lower_than is exclusive', leaf('files_lower_than', '2', FILES) === false);
chk('files_lower_than drops a non-numeric operand', leaf('files_lower_than', 'x', FILES) === null);

// The collaborator family: the operand is NAMES or EMAILS (filters_sql resolves
// them against auth_user), never ids.
const USERS = [{ id: 7, name: 'Anna Kowalska' }, { id: 9, name: 'Jan Nowak' }];
chk('user_is matches by name, case-insensitively',
    leaf('user_is', 'anna kowalska', USERS) === true);
chk('user_is misses a name that is not on the row',
    leaf('user_is', 'Piotr Zieliński', USERS) === false);
chk('user_is_not negates it', leaf('user_is_not', 'Anna Kowalska', USERS) === false);
chk('user_is_not is true for an absent name',
    leaf('user_is_not', 'Piotr Zieliński', USERS) === true);
chk('user_is with nothing resolvable matches no row', leaf('user_is', '', USERS) === false);
chk('user_is_not with nothing resolvable is DROPPED, not false',
    leaf('user_is_not', '', USERS) === null);
chk('user_is_exactly needs the whole set',
    leaf('user_is_exactly', 'Anna Kowalska, Jan Nowak', USERS) === true);
chk('user_is_exactly rejects a subset',
    leaf('user_is_exactly', 'Anna Kowalska', USERS) === false);
chk('user_is_exactly with no operand asks for an empty cell',
    leaf('user_is_exactly', '', []) === true);

// The control the whole ticket turns on: a leaf that DROPS must not be read as
// false by the group evaluator, in either connector.

const dropped = { operator: 'user_is_not', field: 'field_1', value: '' };
const trueLeaf = { operator: 'starts_with', field: 'field_1', value: '' };
chk('a dropped leaf does not drag an AND group to false',
    evalNode({ logicalOperator: 'and', conditions: [dropped, trueLeaf] }, { field_1: [] }, null) === true);
chk('a group of nothing but dropped leaves is null, not false',
    evalNode({ logicalOperator: 'or', conditions: [dropped] }, { field_1: [] }, null) === null);

console.log('');
console.log('%d passed, %d failed', PASS, FAIL);
process.exit(FAIL ? 1 : 0);
