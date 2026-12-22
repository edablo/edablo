// SPDX-License-Identifier: AGPL-3.0-or-later
/* T1276 -- the setup rail's chapter dots.
 *
 * Pulls the REAL functions out of the sources (the test_levels_chain.cjs idiom),
 * so a rename or a dropped branch fails here rather than in a browser.
 *
 * The case that made this test exist: `view.sort` and `view.group` are HOISTED by
 * flattenForPanel to `setupSort`/`grouping`. WidgetInspector merged only
 * `view.typeConfig`, so for every enveloped widget the Sort and Grouping chapters
 * were scanned against keys that were never present -- and the rail stayed blank on
 * exactly the widget the Health Center was reporting a dead Sort reference for.
 * Nothing failed; the dot was simply never asked for.
 */
const fs = require('fs');
const path = require('path');
const SRC = path.join(__dirname, '..', 'src');
// Strip the `export` keyword and hand back the named bindings. Anything the
// source declares stays a local const inside the Function body -- no globals
// leak out, which an `export const X` rewritten to a bare assignment would do.
const load = (rel, names) => {
  const src = fs.readFileSync(path.join(SRC, rel), 'utf8').replace(/^export /gm, '');
  const mod = {};
  const tail = names.map(n => `exports.${n} = ${n};`).join('\n');
  new Function('exports', src + '\n' + tail)(mod);
  for (const n of names) if (typeof mod[n] !== 'function') throw new Error(`${rel}: ${n} is not exported`);
  return mod;
};
const { collectSetupRefs, issuesByChapter, chapterIssueText } = load('utils/setupIssueRefs.js', ['collectSetupRefs', 'issuesByChapter', 'chapterIssueText']);
const { flattenForPanel } = load('components/widgetConfig/envelopeMachinery.js', ['flattenForPanel']);

let fails = 0;
const check = (label, ok, detail) => {
  console.log((ok ? 'PASS ' : 'FAIL ') + label + (ok ? '' : '  <- ' + detail));
  if (!ok) fails++;
};
const sources = cfg => collectSetupRefs(cfg).refs.map(r => r.source).sort();

// --- the hoisted keys, through the real flattener -------------------------
const envelope = {
  shared: { tableId: 1201 },
  views: [{
    viewId: 'v1', type: 'table',
    typeConfig: { columns: { field_1: {} } },
    sort:  [{ id: 'field_dead', desc: false }],
    group: [{ id: 'field_g' }],
  }],
};
const flat = flattenForPanel({ ...envelope, config: {} }, 0);
check('flattenForPanel hoists view.sort to setupSort',
      Array.isArray(flat.setupSort) && flat.setupSort[0].id === 'field_dead',
      JSON.stringify(flat.setupSort));
check('a sort reference is collected from an ENVELOPED widget',
      sources(flat).includes('sort'), JSON.stringify(sources(flat)));
check('a grouping reference is collected from an ENVELOPED widget',
      sources(flat).includes('grouping'), JSON.stringify(sources(flat)));

// A typeConfig-only merge -- the shape of the bug -- must NOT produce them.
const typeConfigOnly = { ...envelope.views[0].typeConfig, tableId: 1201 };
check('the typeConfig-only merge collects neither (this WAS the bug)',
      !sources(typeConfigOnly).some(s => s === 'sort' || s === 'grouping'),
      JSON.stringify(sources(typeConfigOnly)));

// --- columns stay out, deliberately ---------------------------------------
check('columns are never collected (261 of 264 dead refs on northwind were columns)',
      !sources({ columns: { field_x: {}, field_y: {} }, tableId: 1 }).includes('columns'),
      JSON.stringify(sources({ columns: { field_x: {} }, tableId: 1 })));

// --- grouping by chapter ---------------------------------------------------
const byCh = issuesByChapter([
  { source: 'sort', field: 'field_dead', detail: 'field no longer exists on this table' },
  { source: 'sort', field: 'field_two',  detail: 'field no longer exists on this table' },
  { source: 'filters', field: 'field_f', detail: 'field no longer exists on this table' },
]);
check('issues land under their own chapter', (byCh.sort || []).length === 2, JSON.stringify(byCh));
check('and do not leak into another', (byCh.filters || []).length === 1, JSON.stringify(byCh));

// --- the sentence ----------------------------------------------------------
check('no issues yields no tooltip', !chapterIssueText('Sort', 0), String(chapterIssueText('Sort', 0)));
check('the tooltip names the chapter', /Sort/.test(chapterIssueText('Sort', 1)), chapterIssueText('Sort', 1));
check('and says what is wrong, not merely that something is',
      /no longer exists/.test(chapterIssueText('Sort', 1)), chapterIssueText('Sort', 1));

console.log(fails ? `RESULT: ${fails} FAILED` : 'RESULT: ALL PASS');
process.exit(fails ? 1 : 0);
