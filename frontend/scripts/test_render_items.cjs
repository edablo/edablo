#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_render_items.cjs (T1509) -- the contract of hooks/useRenderItems.
 *
 * One of twelve modules that arrived in a week with no mention in any test
 * (audit 2026-09-06). It is small, and that is exactly why it is worth pinning:
 * it decides whether a table WITHOUT grouping still renders its rows. Six
 * widgets are being merged onto a shared data hook right now (T1474), and the
 * failure this guards is the quiet one -- not "grouping is broken", which
 * somebody would see, but "the ungrouped case silently returns nothing", which
 * looks like an empty table and gets blamed on the query.
 *
 * T2085: loaded through src_module.cjs instead of being cut out of the file by
 * regex -- the hook gained a relative import (useTableHierarchy) and the text
 * slice broke on it, which is exactly the fragility src_module exists to end.
 * Two names are INJECTED: useMemo as immediate evaluation (that is what it means
 * for a pure computation; the deps array is React's caching concern), and
 * useTableHierarchy as a recorder -- the tree has its own guard
 * (test_table_hierarchy.cjs); here only the HAND-OFF is pinned: what the hook
 * asks the tree for, and that the tree's items replace the flat rows only
 * when it produced any.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src', 'hooks', 'useRenderItems.js');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => {
  cond ? pass++ : fail++;
  console.log((cond ? 'PASS  ' : 'FAIL  ') + label + (!cond && extra ? '  => ' + extra : ''));
};

let treeAsk = null;
let treeAnswer = { items: null, ctl: null };
const mod = loadModule(SRC, { inject: {
  useMemo: (fn) => fn(),
  useTableHierarchy: (args) => { treeAsk = args; return treeAnswer; },
} });
if (mod.__error || typeof mod.default !== 'function') {
  console.log('FAIL  useRenderItems could not be loaded: ' + (mod.__error || 'no default export'));
  process.exit(1);
}
const useRenderItems = mod.default;

// A table stub that answers the one question the hook asks it.
const ROWS = [{ id: 'r1' }, { id: 'r2' }, { id: 'r3' }];
const table = { getRowModel: () => ({ rows: ROWS }) };

// --- no grouping: every row, flat, depth 0 --------------------------------
let out = useRenderItems({
  table, activeGrouping: null, colsReady: true,
  isGroupCollapsed: () => false,
  buildGroupTree: () => { throw new Error('must not build a tree without grouping'); },
  flattenGroupRender: () => { throw new Error('must not flatten without grouping'); },
});
ok('without grouping, groupTree is null', out.groupTree === null, JSON.stringify(out.groupTree));
ok('without grouping, EVERY row still renders', out.renderItems.length === ROWS.length,
   'got ' + out.renderItems.length + ' of ' + ROWS.length);
ok('...as flat rows at depth 0',
   out.renderItems.every(i => i.type === 'row' && i.depth === 0 && i.row),
   JSON.stringify(out.renderItems[0]));
ok('no hierarchy configured -> the tree is asked to stay off', treeAsk && treeAsk.on === false, JSON.stringify(treeAsk && treeAsk.on));
ok('...and there is no tree control', out.treeCtl === null, String(out.treeCtl));

// --- columns not ready yet: no tree, and still every row ------------------
out = useRenderItems({
  table, activeGrouping: { fieldId: 'f1' }, colsReady: false,
  isGroupCollapsed: () => false,
  buildGroupTree: () => { throw new Error('must not build a tree before columns are ready'); },
  flattenGroupRender: () => { throw new Error('must not flatten with no tree'); },
});
ok('grouping requested but columns not ready -> no tree', out.groupTree === null);
ok('...and the rows are NOT swallowed while waiting',
   out.renderItems.length === ROWS.length, 'got ' + out.renderItems.length);

// --- grouping: delegate, and pass the collapse predicate through -----------
const TREE = { kind: 'tree' };
let sawPredicate = null;
out = useRenderItems({
  table, activeGrouping: { fieldId: 'f1' }, colsReady: true,
  isGroupCollapsed: 'THE_PREDICATE',
  buildGroupTree: (rows, grouping) => {
    ok('the tree is built from the table rows', rows === ROWS);
    ok('...and from the active grouping', grouping && grouping.fieldId === 'f1');
    return TREE;
  },
  flattenGroupRender: (tree, pred) => { sawPredicate = pred; return [{ type: 'group' }, { type: 'row' }]; },
  hierarchy: { parentFieldId: 'field_9' },
});
ok('with grouping, the tree is the one that was built', out.groupTree === TREE);
ok('render items come from the flattener, not from the raw rows',
   out.renderItems.length === 2 && out.renderItems[0].type === 'group',
   JSON.stringify(out.renderItems));
ok('the collapse predicate reaches the flattener',
   sawPredicate === 'THE_PREDICATE', String(sawPredicate));
ok('grouping AND hierarchy both set -> grouping wins, the tree stays off', treeAsk.on === false, JSON.stringify(treeAsk.on));

// --- T2085 hierarchy: the hand-off to useTableHierarchy --------------------
const TREE_ITEMS = [{ type: 'row', row: ROWS[1], depth: 0, tree: { id: 'r2', level: 0 } }];
treeAnswer = { items: TREE_ITEMS, ctl: { toggle: 'T' } };
out = useRenderItems({
  table, activeGrouping: null, colsReady: true, isGroupCollapsed: () => false,
  buildGroupTree: () => { throw new Error('no grouping here'); },
  flattenGroupRender: () => { throw new Error('no grouping here'); },
  hierarchy: { parentFieldId: 'field_9' },
  dataKeyRef: { current: { field_9: 'Rodzic' } }, fieldTitlesRef: { current: {} },
  globalFilter: 'abc',
});
ok('hierarchy on: the tree is switched on', treeAsk.on === true, JSON.stringify(treeAsk.on));
ok('...over the table rows (sorted + filtered by TanStack)', treeAsk.rows === ROWS);
ok('...reading the parent through the same key the grid reads its cells with', treeAsk.parentKey === 'Rodzic', treeAsk.parentKey);
ok('...told when a search is running (a hit must never hide under a closed parent)', treeAsk.searching === true);
ok('...and handed a hit test for that search (T2274: hits + their ancestors, not a TanStack cut)', typeof treeAsk.isHit === 'function');
ok('the tree items REPLACE the flat rows', out.renderItems === TREE_ITEMS);
ok('the tree control is handed to the grid', out.treeCtl && out.treeCtl.toggle === 'T');

treeAnswer = { items: null, ctl: null };
out = useRenderItems({
  table, activeGrouping: null, colsReady: true, isGroupCollapsed: () => false,
  buildGroupTree: () => null, flattenGroupRender: () => [],
  hierarchy: { parentFieldId: 'field_9' }, dataKeyRef: { current: {} }, fieldTitlesRef: { current: { field_9: 'Parent' } },
});
ok('parent key falls back to the field title when no data key is mapped', treeAsk.parentKey === 'Parent', treeAsk.parentKey);
ok('a tree with no items never swallows the rows', out.renderItems.length === ROWS.length, 'got ' + out.renderItems.length);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
