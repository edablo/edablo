// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_proposal_summary.cjs
 * T2073 (AI Builder E) -- a proposal's ops, said in words.
 *
 * Runs the REAL src/utils/proposalSummary.js (loaded through src_module.cjs).
 * The property that matters most: the summary is NEVER SHORTER than the
 * proposal -- one line per op, including kinds the summariser does not know --
 * because the review shows the sentences and hides the JSON, and a missing line
 * would hide exactly the op nobody thought to describe.
 *
 * Run:  node frontend/scripts/test_proposal_summary.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const { summarizeOps, menuDiff, pageWidgets, previewablePages, landingPageId } =
  loadModule(path.join(SRC, 'utils/proposalSummary.js'), {});
if (typeof summarizeOps !== 'function') throw new Error('summarizeOps did not load');

const FAILS = [];
function check(name, cond) { console.log((cond ? 'PASS ' : 'FAIL ') + name); if (!cond) FAILS.push(name); }

const page = {
  pageId: 'ai-orders', views: [{ id: 'v1', label: 'Open orders', sections: [
    { id: 's1', body: { layout: [
      { id: 'w1', type: 'table', config: { tableId: 501, title: 'Orders' } },
      { id: 'w2', type: 'stat', config: { tableId: 501, label: 'Open' } },
    ] } },
  ] }],
};
const ctx = {
  tables: [{ id: 501, name: 'Orders', fields: [{ id: 7, name: 'Status', type: 'single_select' }] }],
  sidebarBefore: { sections: [{ id: 'sec1', label: 'Sales', subsections: [{ id: 'old', label: 'Old' }] }] },
};
const ops = [
  { kind: 'table.create', target: { appId: 1 }, payload: { name: 'Deliveries' } },
  { kind: 'field.create', target: { tableId: 501 }, payload: { name: 'Due', type: 'date' } },
  { kind: 'field.update', target: { tableId: 501, fieldId: 'field_7' }, payload: { description: 'x' } },
  { kind: 'page.create', target: { pageId: 'ai-orders' }, payload: page },
  { kind: 'sidebar.save', target: {}, payload: { sections: [
    { id: 'sec1', label: 'Sales', subsections: [{ id: 'old', label: 'Old' }, { id: 'ai-orders', label: 'Open orders' }] },
    { id: 'sec2', label: 'Kitchen', subsections: [{ id: 'k1', label: 'Today' }] },
  ] } },
  { kind: 'record_layout.save', target: { tableId: 501 }, payload: {} },
  { kind: 'brand.new.kind', target: {}, payload: {} },
];
const items = summarizeOps(ops, ctx);

check('one line per op, never fewer', items.length === ops.length);
check('new table named', /New table "Deliveries"/.test(items[0].text));
check('new field: name, table NAME and type icon key', /New field "Due" in "Orders"/.test(items[1].text) && items[1].fieldType === 'date');
check('field update resolves field_N to the field name', /"Status" in "Orders"/.test(items[2].text));
check('new page names its view and counts widgets', /New page "Open orders" — 2 widgets/.test(items[3].text) && items[3].widgets.length === 2);
check('menu: new section and new entries reported', /new section "Kitchen"/.test(items[4].text) && items[4].menu.added.length === 2);
check('menu entry says where it lands', items[4].menu.added[0].section === 'Sales' && items[4].menu.added[0].label === 'Open orders');
check('record card line', /Record card of "Orders"/.test(items[5].text));
check('unknown kind still gets a line', /Other change: brand\.new\.kind/.test(items[6].text));
// T2116
const fmLine = summarizeOps([{ kind: 'field_meta.save', target: { tableId: 999, fieldId: 7 }, payload: { location: true, unique: null, displayLabel: 'A' } }])[0];
check('field_meta.save: each setting named, null said as off', /Settings of .* location, unique off, displayLabel = "A"/.test(fmLine.text));
check('no names known -> ids, never a crash', /table 999/.test(summarizeOps([{ kind: 'field.create', target: { tableId: 999 }, payload: { name: 'X' } }])[0].text));
check('menuDiff counts removals apart from additions',
      menuDiff({ sections: [{ id: 'a', subsections: [{ id: 'x' }, { id: 'y' }] }] },
               { sections: [{ id: 'a', subsections: [{ id: 'x' }] }] }).removed === 1);
check('menuDiff reads the STORED shape (subs), not only the served one (subsections)',
      menuDiff({ sections: [{ id: 'a', subs: [{ id: 'x' }] }] },
               { sections: [{ id: 'a', subs: [{ id: 'x' }, { id: 'n', label: 'New' }] }] }).added.length === 1);
check('menuDiff ignores system sections', menuDiff(null, { sections: [{ id: 'ws', system: true, subsections: [{ id: 'z' }] }] }).added.length === 0);
{
  const base = { sections: [{ id: 's', label: 'Service', subs: [{ id: 'a', label: 'Zelc. serwisowe' }, { id: 'b', label: 'B' }] }, { id: 't', label: 'Other', subs: [] }] };
  const txt = (after) => summarizeOps([{ kind: 'sidebar.save', target: {}, payload: after }], { sidebarBefore: base })[0].text;
  check('T2103 added entry is named with its section',
        txt({ sections: [{ id: 's', label: 'Service', subs: [{ id: 'a', label: 'Zelc. serwisowe' }, { id: 'b', label: 'B' }, { id: 'n', label: 'Zgloszenia' }] }, base.sections[1]] }) === 'Menu: entry "Zgloszenia" added in section "Service"');
  check('T2103 label change reads as a rename, not as a rearrangement',
        txt({ sections: [{ id: 's', label: 'Service', subs: [{ id: 'a', label: 'Zlec. serwisowe' }, { id: 'b', label: 'B' }] }, base.sections[1]] }) === 'Menu: entry "Zelc. serwisowe" renamed to "Zlec. serwisowe"');
  check('T2103 moved entry names both sections',
        /entry "B" moved from section "Service" to "Other"/.test(txt({ sections: [{ id: 's', label: 'Service', subs: [base.sections[0].subs[0]] }, { id: 't', label: 'Other', subs: [base.sections[0].subs[1]] }] })));
  check('T2103 reorder says order changed',
        txt({ sections: [{ id: 's', label: 'Service', subs: [base.sections[0].subs[1], base.sections[0].subs[0]] }, base.sections[1]] }) === 'Menu: order changed');
  check('T2103 identical menu says no changes', txt(base) === 'Menu: no changes');
}
check('pageWidgets reads a single-widget section too', pageWidgets({ views: [{ sections: [{ body: { widget: { type: 'chart', config: {} } } }] }] }).length === 1);
check('previewablePages = ops with a whole page config', previewablePages(ops).length === 1 && previewablePages(ops)[0].pageId === 'ai-orders');
check('landing page = first page written', landingPageId(ops) === 'ai-orders');
check('landing falls back to template pageId', landingPageId([{ kind: 'template.apply', payload: { pageId: 'tpl' } }]) === 'tpl');
check('garbage in -> empty, not a throw', summarizeOps(null).length === 0 && previewablePages(undefined).length === 0);

// T2113: the high-risk ops say what is LOST in the first words, and flag themselves.
{
  const ctx2 = { tables: [{ id: 501, name: 'Orders', fields: [{ id: 7, name: 'Status', type: 'single_select' }] }] };
  const hr = summarizeOps([
    { kind: 'field.type_change', target: { tableId: 501, fieldId: 'field_7' }, payload: { type: 'text' } },
    { kind: 'field.delete', target: { tableId: 501, fieldId: 7 } },
    { kind: 'table.delete', target: { tableId: 501 } },
  ], ctx2);
  check('T2113 type change names field, table and the new type', /Change the TYPE of "Status" in "Orders" to text/.test(hr[0].text) && hr[0].highRisk === true);
  check('T2113 type change says values can be lost', /lost/.test(hr[0].text));
  check('T2113 field delete starts with DELETE and names the field', /^DELETE field "Status" from "Orders"/.test(hr[1].text) && hr[1].highRisk === true);
  check('T2113 table delete starts with DELETE and names the table', /^DELETE table "Orders"/.test(hr[2].text) && hr[2].icon === 'table');
  check('T2113 converter form (target_type) reads as the type too',
        /to multiple select/.test(summarizeOps([{ kind: 'field.type_change', target: { tableId: 501, fieldId: 7 }, payload: { target_type: 'multiple_select' } }], ctx2)[0].text));
}

if (FAILS.length) { console.error(`\nFAIL test_proposal_summary: ${FAILS.length}`); process.exit(1); }
console.log('\nproposal summary OK');
