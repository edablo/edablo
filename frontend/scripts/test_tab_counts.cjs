#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_tab_counts.cjs (T2252) -- the pure half of the row counts on filter tabs
 * (frontend/src/utils/tabCounts.js), loaded as the REAL module.
 *
 * What it pins: a tab's WHERE is its own condition AND the shared base (never the
 * active tab), 'all' is the base alone, search becomes an OR of "contains" over
 * the visible columns minus the types it means nothing on, Hide-with-0 never
 * drops the active tab or All, and counts that have not arrived read as a dash.
 * Plus the WIRING, read from source: the grid asks only once its rows are here
 * (the maintainer's "page load must not get slower"), and the toggles reach the strip.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const { loadModule } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
const SRC = (p) => path.join(ROOT, 'frontend/src', p);
const M = loadModule(SRC('utils/tabCounts.js'));
const U = loadModule(SRC('components/FilterControl/utils.js'));

let PASS = 0, FAIL = 0;
function ok(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}

const tabA = { id: 'tab_a', label: 'A', filters: { logicalOperator: 'and', conditions: [
  { id: 'c1', type: 'condition', field: 'field_1', fieldUidt: 'SingleSelect', operator: 'equal', value: 'X' }] } };
const tabB = { id: 'tab_b', label: 'B', filters: { logicalOperator: 'and', conditions: [] } };
const base = U.toWhereString({ logicalOperator: 'and', conditions: [
  { id: 'd1', type: 'condition', field: 'field_9', fieldUidt: 'SingleLineText', operator: 'equal', value: 'P' }] });

const f = M.tabCountFilters([tabA, tabB], base);
ok('a tab = base AND its own condition', f.tab_a === U.andWhereStrings([base, U.toWhereString(tabA.filters)]), f.tab_a);
ok('...and that string carries both fields', /field_1/.test(f.tab_a) && /field_9/.test(f.tab_a));
ok('a tab without a condition = the base alone', f.tab_b === base);
ok("'all' is always present and = the base", f.all === base);
ok('no base -> a tab is its own condition only', M.tabCountFilters([tabA], '').tab_a === U.toWhereString(tabA.filters));
ok("an explicit 'all' marker is not given a condition",
   M.tabCountFilters([{ id: 'all', filters: tabA.filters }], base).all === base);

const cols = [
  { id: 'field_1', uidt: 'SingleLineText' }, { id: 'field_2', uidt: 'Checkbox' },
  { id: 'field_3', uidt: 'LinkToAnotherRecord' }, { id: 'field_4', uidt: 'Password' },
];
const s = M.searchWhere('  abc ', cols);
const sj = JSON.parse(s || '{}');
ok('search -> one OR group', sj.filter_type === 'OR', sj);
ok('...of contains over the text-capable visible columns', JSON.stringify((sj.filters || []).map((x) => x.field)) === '["field_1","field_3"]', sj.filters);
ok('...with the trimmed term', (sj.filters || []).every((x) => x.value === 'abc'));
ok('empty search -> nothing', M.searchWhere('   ', cols) === '' && M.searchWhere('', cols) === '');
ok('no searchable column -> nothing (never an empty OR that matches all)', M.searchWhere('abc', [{ id: 'field_2', uidt: 'Checkbox' }]) === '');

const strip = [{ id: 'all', label: 'All' }, { id: 'tab_a', label: 'A' }, { id: 'tab_b', label: 'B' }, { id: 'tab_c', label: 'C' }];
ok('counts OFF -> the strip is returned untouched (same array)', M.decorateTabs(strip, { tab_a: 1 }, { show: false }) === strip);
const pending = M.decorateTabs(strip, null, { show: true });
ok('counts ON, not answered yet -> every tab carries null = a dash (undefined would draw NOTHING)',
   pending.every((t) => t.count === null));
const got = M.decorateTabs(strip, { all: 5, tab_a: 0, tab_b: 3, tab_c: 0 }, { show: true, hideEmpty: true, activeTabId: 'tab_c' });
ok('Hide with 0 drops the empty tab', !got.some((t) => t.id === 'tab_a'));
ok('...but never the ACTIVE tab, even at 0', got.some((t) => t.id === 'tab_c' && t.count === 0));
ok('...and never All', got.some((t) => t.id === 'all'));
const allZero = M.decorateTabs(strip, { all: 0, tab_a: 0, tab_b: 0, tab_c: 0 }, { show: true, hideEmpty: true, activeTabId: 'tab_b' });
ok("...All stays even when it is 0", allZero.some((t) => t.id === 'all'));
ok('Hide with 0 waits for the numbers (nothing hidden while pending)', M.decorateTabs(strip, null, { show: true, hideEmpty: true }).length === 4);
ok('a key missing from the answer -> null (a dash), not hidden',
   M.decorateTabs(strip, { all: 1 }, { show: true, hideEmpty: true }).find((t) => t.id === 'tab_a').count === null);

ok('format: null -> dash', M.formatTabCount(null) === '–' && M.formatTabCount(undefined) === '–');
ok('format: 0 and 9999 verbatim', M.formatTabCount(0) === '0' && M.formatTabCount(9999) === '9999');
ok('format: 10000+ -> k', M.formatTabCount(12345) === '12k');

// ---- localTabCounts (the Tree counts in the browser) ----
const rows = [{ a: 'X', b: 1 }, { a: 'Y', b: 1 }, { a: 'X', b: 2 }, { a: 'Z', b: 2 }];
const evalTree = (tree, r) => {   // a tiny evaluator: AND of groups, each an AND of equal-conditions
  const leaf = (c) => (c.conditions ? c.conditions.every(leaf) : String(r[c.field]) === String(c.value));
  return leaf(tree);
};
const tX = { id: 'tx', filters: { logicalOperator: 'and', conditions: [{ field: 'a', operator: 'equal', value: 'X' }] } };
const lc = M.localTabCounts(rows, [tX], { evalTree });
ok('local: a tab counts its own matches', lc.tx === 2, lc);
ok("local: 'all' is added and counts everything", lc.all === 4, lc);
const lc2 = M.localTabCounts(rows, [tX], { evalTree, dropdownConditions: [{ field: 'b', operator: 'equal', value: '2' }] });
ok('local: the dropdowns narrow every tab, All included', lc2.tx === 1 && lc2.all === 2, lc2);
const lc3 = M.localTabCounts(rows, [tX], { evalTree, hit: (r) => r.b === 1 });
ok('local: the search test narrows too', lc3.tx === 1 && lc3.all === 2, lc3);
ok('local: "cannot tell" (null) keeps the row, as the view does', M.localTabCounts(rows, [tX], { evalTree: () => null }).tx === 4);
ok('local: no rows yet -> null (a dash), not zeros', M.localTabCounts(null, [tX], { evalTree }) === null);
const tree = fs.readFileSync(SRC('widgets/Tree/index.jsx'), 'utf8');
ok('tree: counts with the predicate it draws with (its search + evalNode/leafOverride)',
   /useLocalTabCounts\(\{ config, rows, tabs: visibleUserTabs, dropdownConditions, hit: searchHit, evalTree: \(tr, r\) => evalNode\(tr, r, schemaMap, \{ leafOverride \}\)/.test(tree)
   && /const pred = r => \(!searchHit \|\| searchHit\(r\)\) && filterHit\(r\)/.test(tree));
ok('tree: default OFF (a missing key reads false)', /showTabCounts=\{!!config\.showTabCounts\}/.test(tree));

// ---- wiring, read from source ----
const grid = fs.readFileSync(SRC('components/TableGrid.jsx'), 'utf8');
ok('grid: counts asked only once the rows are here', /useTabCounts\(\{[\s\S]{0,300}ready: brRows != null/.test(grid));
ok("hook: the base is every layer BUT the tab, plus search", /andWhereStrings\(\[\.\.\.\(layers \|\| \[\]\), searchWhere\(search, searchCols\)\]\)/.test(fs.readFileSync(SRC("hooks/useTabCounts.js"), "utf8")));
ok("grid: hands over every layer but the tab", /layers: \[filters, userFilterStr, dropFilterStr\]/.test(grid));
const hook = fs.readFileSync(SRC('hooks/useTabCounts.js'), 'utf8');
ok('hook: nothing fires before ready', /if \(!key \|\| !ready \|\| !tableId\) return/.test(hook));
ok('hook: an answer to an older question is not shown', /got\.key === key/.test(hook));
const row = fs.readFileSync(SRC('components/table/UserTabsRow.jsx'), 'utf8');
ok('strip: decorateTabs over withAllTab', /decorateTabs\(withAllTab\(/.test(row));
const table = fs.readFileSync(SRC('widgets/Table/index.jsx'), 'utf8');
ok('table widget: default OFF', /showTabCounts = false, hideEmptyTabs = false/.test(table));
const schema = JSON.parse(fs.readFileSync(path.join(ROOT, 'backend/schemas/fragments/user_filters.json'), 'utf8'));
ok('schema knows both keys', !!schema.properties.showTabCounts && !!schema.properties.hideEmptyTabs);

// ---- T2270: recount after SSE, without load on the database ----
function rig({ hidden = false } = {}) {
  const st = { t: 0, timers: [], runs: 0, hidden };
  const th = M.createRecountThrottle({
    run: () => { st.runs++; },
    now: () => st.t,
    setTimer: (fn, ms) => { const h = { fn, at: st.t + ms }; st.timers.push(h); return h; },
    clearTimer: (h) => { st.timers = st.timers.filter((x) => x !== h); },
    isHidden: () => st.hidden,
  });
  st.advance = (ms) => {   // run every timer that falls due, in order
    const end = st.t + ms;
    for (;;) {
      st.timers.sort((a, b) => a.at - b.at);
      const h = st.timers[0];
      if (!h || h.at > end) break;
      st.timers.shift(); st.t = h.at; h.fn();
    }
    st.t = end;
  };
  return { th, st };
}
{
  const { th, st } = rig();
  for (let i = 0; i < 5; i++) { th.poke(); st.advance(100); }
  st.advance(2000);
  ok('T2270: 5 events inside 0.5 s -> ONE recount', st.runs === 1, st.runs);
  th.poke(); st.advance(1000);
  ok('T2270: the next event waits out the 3 s gap (no recount 1 s later)', st.runs === 1, st.runs);
  st.advance(3000);
  ok('T2270: ...and is answered once the gap is over', st.runs === 2, st.runs);
  for (let i = 0; i < 60; i++) { th.poke(); st.advance(500); }   // a 30 s import storm
  ok('T2270: a 30 s storm = at most one recount per 3 s', st.runs - 2 <= 11, st.runs - 2);
}
{
  const { th, st } = rig({ hidden: true });
  th.poke(); th.poke(); st.advance(10000);
  ok('T2270: hidden browser tab -> no recount at all', st.runs === 0, st.runs);
  st.hidden = false; th.visible(); st.advance(1000);
  ok('T2270: back to the tab -> exactly ONE recount', st.runs === 1, st.runs);
  th.visible(); st.advance(5000);
  ok('T2270: visible() without a missed event asks nothing', st.runs === 1, st.runs);
}
{
  const { th, st } = rig();
  th.poke(); th.cancel(); st.advance(5000);
  ok('T2270: cancel (unmount) drops the scheduled recount', st.runs === 0, st.runs);
}
const hook2 = fs.readFileSync(SRC('hooks/useTabCounts.js'), 'utf8');
ok('T2270 hook: SSE for THIS table only, compared as strings', /String\(lastEvent\.table\) !== String\(tableId\)/.test(hook2));
ok('T2270 hook: the fetch re-runs on the throttled tick', /\}, \[key, ready, tick\]\)/.test(hook2));
ok('T2270 hook: a recount keeps the question key (old numbers stay, no dashes)', !/tick/.test((hook2.match(/const key = [^\n]*/) || [''])[0]));
ok('T2270 grid: hands its SSE lastEvent to the counts', /useTabCounts\(\{[\s\S]{0,500}lastEvent \}\)/.test(grid));

console.log(`\n${PASS} passed, ${FAIL} failed`);
process.exit(FAIL ? 1 : 0);
