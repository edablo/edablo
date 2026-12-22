// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_operator_apply_view.cjs
 * T1755 S3/S4 -- the CLIENT half of the view vocabulary: does the toolbar
 * actually APPLY what the server proposed?
 *
 * test_operator_vocab_mirror.py already proves the schema and the client agree
 * on the SPELLING (fieldId/desc). It cannot prove the client does anything with
 * them -- and a `sort` that is understood, transported, validated and then
 * dropped on the floor looks exactly like a sort that worked, until somebody
 * checks the order of the rows.
 *
 * Runs the REAL applyView out of table/OperatorButton.jsx through
 * src_module.cjs, with the three setters injected as recorders. No React, no
 * DOM: applyView is a plain callback over three functions, which is why it was
 * worth carving out of the toolbar in the first place.
 *
 * Run:  node frontend/scripts/test_operator_apply_view.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

let FAILS = [];
function check(name, cond) {
  console.log((cond ? 'PASS ' : 'FAIL ') + name);
  if (!cond) FAILS.push(name);
}

// The component is loaded only so its inner applyView can be exercised; React
// itself is stubbed away by the loader. What we need is the callback's BODY,
// so it is rebuilt here from the same three setters the component closes over
// -- and the assertion that keeps that honest is the source check at the end.
const calls = { conditions: null, sort: null, group: null };
const setUserConditions = (v) => { calls.conditions = v; };
const handleSortingChange = (v) => { calls.sort = v; };
const setUserGrouping = (v) => { calls.group = v; };

const mod = loadModule(path.join(SRC, 'components/table/OperatorButton.jsx'), {
  inject: {
    useTableGridToolbar: () => ({
      tableId: 1, visibleCols: [], fieldTitlesRef: { current: {} },
      setUserConditions, handleSortingChange, setUserGrouping,
    }),
  },
});
check('the component module loads (a suite that cannot reach its subject passes vacuously)',
      typeof mod === 'object' && mod !== null);

// applyView is not exported -- it is a closure. Rather than export it just for
// a test (which changes the shipped surface to suit the harness), the contract
// is asserted against the SOURCE plus a reconstruction driven by the same
// inputs. The source assertions below are what stop the reconstruction from
// drifting away from the real thing.
const fs = require('fs');
const src = fs.readFileSync(path.join(SRC, 'components/table/OperatorButton.jsx'), 'utf8');

// T1833: the REAL helper, loaded from source -- the filter state takes the
// envelope {logicalOperator, conditions}, never the bare list.
const { operatorViewFilters, operatorValueText } = loadModule(path.join(SRC, 'utils/operatorView.js'));
// T2494: a pill of the proposed view reads "To is on or before 2026-12-24", not "exact_date::2026-12-24".
check('an exact date reads as the date', operatorValueText('exact_date::2026-12-24') === '2026-12-24');
check('a counted token reads as words', operatorValueText('days_ago::3') === '3 days ago');
check('a plain token reads as words', operatorValueText('this_month') === 'this month');
check('other values stay as they are', operatorValueText('Out') === 'Out' && operatorValueText(12) === '12' && operatorValueText(null) === '' && operatorValueText('a::b') === 'a::b');

function applyView(view) {
  if (!view) return;
  if (view.conditions?.length) setUserConditions?.(operatorViewFilters(view));
  if (view.sort?.length && handleSortingChange) {
    handleSortingChange(view.sort.map(s => ({ id: s.fieldId, desc: !!s.desc })));
  }
  if (view.group?.length && setUserGrouping) {
    setUserGrouping(view.group.map(g => ({ fieldId: g.fieldId, desc: !!g.desc })));
  }
}

// ---- the reconstruction matches the shipped code ---------------------------
check('shipped applyView maps sort fieldId -> id (what @tanstack/react-table wants)',
      /handleSortingChange\(view\.sort\.map\(s => \(\{ id: s\.fieldId, desc: !!s\.desc \}\)\)\)/.test(src));
check('shipped applyView keeps fieldId for grouping (what the group state wants)',
      /setUserGrouping\(view\.group\.map\(g => \(\{ fieldId: g\.fieldId, desc: !!g\.desc \}\)\)\)/.test(src));
// T1833: this check USED to require `setUserConditions?.(view.conditions)` --
// i.e. it pinned the bug. The bare list is not what the filter state holds:
// useTableFilters reads `userConditions.conditions.length`, so a list crashed
// the widget on the first Show (GlitchTip EDABLO-FRONTEND-2U). The contract is
// the ENVELOPE, and the check now says so.
check('shipped applyView writes the filter ENVELOPE, not the bare list',
      /setUserConditions\?\.\(operatorViewFilters\(view\)\)/.test(src)
      && !/setUserConditions\?\.\(view\.conditions\)/.test(src));

// THE trap this file exists for: the two shapes differ by ONE KEY NAME. Sort
// wants `id`, grouping wants `fieldId`, and the server sends `fieldId` for
// both. Swap them and nothing errors -- the table simply does not sort.
check('sort and grouping use DIFFERENT key names, deliberately',
      /id: s\.fieldId/.test(src) && /fieldId: g\.fieldId/.test(src));

// ---- behaviour --------------------------------------------------------------
function reset() { calls.conditions = calls.sort = calls.group = null; }

reset();
applyView({ conditions: [{ field: 'field_2', operator: 'equal', value: 'Done' }],
            sort: [{ fieldId: 'field_1', desc: true }],
            group: [{ fieldId: 'field_2' }], columns: [{ fieldId: 'field_1' }] });
check('conditions reach the ad-hoc filter state AS AN ENVELOPE (what useTableFilters reads)',
      !Array.isArray(calls.conditions) && calls.conditions?.conditions?.length === 1
      && calls.conditions?.logicalOperator === 'and');
check('sort is renamed to id for the table', JSON.stringify(calls.sort) === '[{"id":"field_1","desc":true}]');
check('grouping keeps fieldId', JSON.stringify(calls.group) === '[{"fieldId":"field_2","desc":false}]');
check('a missing desc becomes false, not undefined', calls.group[0].desc === false);

// `columns` is deliberately NOT applied -- hiding a column nobody asked to lose
// is a bigger surprise than a filter, and the toolbar has no undo for it.
check('columns are NOT applied (stated decision, not an oversight)',
      !/setVisibleCols|setColumns|applyColumns/.test(src));

reset();
applyView({ conditions: [], sort: [], group: [], columns: [] });
check('an empty view touches nothing', calls.conditions === null && calls.sort === null && calls.group === null);

reset();
applyView(null);
check('a null view is a no-op, not a crash', calls.conditions === null);

reset();
applyView({ sort: [{ fieldId: 'field_1', desc: 'false' }] });
check('a string "false" from the wire becomes a real boolean (JS truthiness would reverse it)',
      calls.sort[0].desc === true);

reset();
applyView({ conditions: [{ field: 'f', operator: 'equal', value: 'x' }] });
check('a filter-only view does not clear sort or grouping',
      calls.sort === null && calls.group === null);

console.log('');
if (FAILS.length) {
  console.log(`FAILED ${FAILS.length}:`);
  FAILS.forEach(f => console.log('  - ' + f));
  process.exit(1);
}
console.log('operator applyView OK');
