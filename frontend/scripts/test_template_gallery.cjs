#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_template_gallery.cjs -- T2294: the gallery's decisions and
 * the preview's data layer, on the REAL modules (src_module), no browser.
 *
 * TWO THINGS HERE ARE WORTH A TEST BECAUSE THEY FAIL QUIETLY:
 *
 *  1. WHAT "USE THIS TEMPLATE" OFFERS. An empty tenant must always have a way
 *     forward (the old picker's "Add a table first" dead end is what this ticket
 *     removes), and a failed apply must never be reported as "rolled back" when
 *     we simply do not know (a timeout is not a rollback).
 *  2. THE PREVIEW NEVER REACHES THE TENANT. A request that names a preview table
 *     is answered from memory; a WRITE that names one is refused locally. And a
 *     request that does NOT name one must pass through untouched -- the page
 *     under the gallery is still a real page.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const M = loadModule(path.join(SRC, 'components/templates/templateGalleryModel.js'));
const P = loadModule(path.join(SRC, 'api/previewData.js'));

let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x)).slice(0, 400)); };

const GALLERY = {
  appTemplates: [
    { id: 'catering', label: 'Catering', category: 'food', pageTemplates: ['catering-dostawy'], creates: { tables: 3, pages: 3 } },
    { id: 'crm', label: 'CRM', category: 'sales', pageTemplates: [], creates: { tables: 3, pages: 3 } },
    { id: 'bad', label: 'bad', category: 'other', broken: 'x', pageTemplates: [] },
  ],
  pageTemplates: [
    { id: 'catering-dostawy', label: 'Deliveries', category: 'food', previewFrom: { app: 'catering', page: 0 }, requires: [] },
    { id: 'zlecenia', label: 'Orders', category: 'production', previewFrom: null, requires: [] },
  ],
};
const cards = M.galleryCards(GALLERY);

console.log('== cards and filters ==');
ok('both kinds are listed, apps first', cards.length === 5 && cards[0].kind === 'app' && cards[4].kind === 'page', cards.map(c => c.kind));
ok('categories are the ones present, "other" last', JSON.stringify(M.galleryCategories(cards)) === JSON.stringify(['food', 'sales', 'production', 'other']), M.galleryCategories(cards));
ok('filter by kind', M.filterCards(cards, { kind: 'page' }).length === 2);
ok('filter by category crosses kinds', M.filterCards(cards, { category: 'food' }).map(c => c.kind).join() === 'app,page');
ok('both filters combine', M.filterCards(cards, { kind: 'app', category: 'food' }).length === 1);
ok('no filter, everything', M.filterCards(cards, {}).length === 5);

console.log('\n== a workspace that has its own list of people ==');
const own = (ownPeople, personalNames) => M.galleryCards({ ownPeople, appTemplates: [{ id: 'x', personalNames }] })[0];
ok('the pages of one person are named', M.everyonesNames(own(true, ['My visits', 'My day']), 'en') === 'My visits and My day');
ok('...in the words of the language', M.everyonesNames(own(true, ['Moje wizyty', 'Mój dzień']), 'pl') === 'Moje wizyty i Mój dzień');
ok('no list of people yet: nothing to say', M.everyonesNames(own(false, ['My day']), 'en') === '' && M.everyonesNames(own(undefined, ['My day']), 'en') === '');
ok('no such page: nothing to say', M.everyonesNames(own(true, []), 'en') === '' && M.everyonesNames(own(true, undefined), 'en') === '');

console.log('\n== what "Use this template" offers (decision 4) ==');
const app = cards[0], page = cards[3];
let o = M.useOptions(app, { tableCount: 0, cards });
ok('app template on an EMPTY tenant: create, sample data on by default, no "my tables"',
   o.mode === 'app' && o.sampleDefault === true && o.canUseOwnTables === false, o);
o = M.useOptions(app, { tableCount: 4, cards });
ok('app template on a tenant WITH tables: create new is still there, "use my tables" is offered',
   o.mode === 'app' && o.sampleDefault === false && o.canUseOwnTables === true && o.mappablePages.join() === 'catering-dostawy', o);
o = M.useOptions(cards[1], { tableCount: 4, cards });
ok('...but only where a page template exists to map', o.canUseOwnTables === false, o);
o = M.useOptions(app, { tableCount: null, cards });
ok('table count unknown: an app template can still be created', o.mode === 'app' && o.canUseOwnTables === false, o);
o = M.useOptions(page, { tableCount: 3, cards });
ok('page template on a tenant with tables: the mapping flow', o.mode === 'page-map', o);
o = M.useOptions(page, { tableCount: 0, cards });
ok('page template on an EMPTY tenant: blocked, WITH the app template that brings the tables',
   o.mode === 'page-blocked' && o.appInstead && o.appInstead.id === 'catering', o);
o = M.useOptions(cards[4], { tableCount: 0, cards });
ok('...and without one, blocked with no false promise', o.mode === 'page-blocked' && o.appInstead === null, o);
ok('page template, count unknown: nothing offered yet', M.useOptions(page, { tableCount: null, cards }).mode === 'unknown');
ok('a broken template offers nothing', M.useOptions(cards[2], { tableCount: 0, cards }).mode === 'broken');

console.log('\n== a failed apply is reported as what we KNOW ==');
let f = M.applyFailure({ status: 418, detail: { error: 'template_apply_failed', rolledBack: true, leftovers: [], message: 'boom' } });
ok('rolled back', f.rolledBack === true && f.message === 'boom' && !f.busy, f);
f = M.applyFailure({ status: 500, detail: { error: 'template_apply_failed', rolledBack: false, leftovers: ['table 12'], message: 'm' } });
ok('rolled back with leftovers names them', f.rolledBack === false && f.leftovers[0] === 'table 12', f);
f = M.applyFailure({ status: 409, message: 'Another template is being applied' });
ok('409 = busy, nothing was started', f.busy === true, f);
f = M.applyFailure(Object.assign(new Error('Request timed out'), { isTimeout: true }));
ok('a timeout is NOT reported as rolled back', f.rolledBack === null && f.message === 'Request timed out', f);

console.log('\n== the preview data layer ==');
const T1 = String(P.PREVIEW_ID_FLOOR + 1);
const F = (n) => `field_${P.PREVIEW_ID_FLOOR + 1000 + n}`;
const today = new Date(); const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const tomorrow = new Date(today); tomorrow.setDate(today.getDate() + 1);
const payload = { tables: [{ id: T1, fields: [
  { id: F(1), title: 'Order', uidt: 'SingleLineText', primary: true },
  { id: F(2), title: 'Status', uidt: 'SingleSelect', options: [{ id: 1, title: 'New', color: 'blue' }, { id: 2, title: 'Done', color: 'green' }] },
  { id: F(3), title: 'Date', uidt: 'Date' },
  { id: F(4), title: 'Guests', uidt: 'Number' },
], rows: [
  { id: 1, Id: 1, Order: 'A', Status: 'New', Date: iso(today), Guests: 10 },
  { id: 2, Id: 2, Order: 'B', Status: 'Done', Date: iso(tomorrow), Guests: 30 },
  { id: 3, Id: 3, Order: 'C', Status: 'New', Date: iso(today), Guests: 5 },
  { id: 4, Id: 4, Order: 'D', Status: null, Date: null, Guests: null },
] }] };

(async () => {
  ok('no preview open -> every request passes through', P.previewRespond(`/api/baserow/tables/${T1}/fields`, {}) === null);
  P.setPreviewData(payload);
  const J = async (r) => (await r).json();
  const get = (p) => P.previewRespond(p, { method: 'GET' });
  const post = (p, body) => P.previewRespond(p, { method: 'POST', body: JSON.stringify(body) });

  ok('a REAL table id passes through even while a preview is open', get('/api/baserow/tables/938/fields') === null);
  ok('...and so does an unrelated write', post('/api/ui-prefs/x', { a: 1 }) === null);
  ok('fields come from memory', (await J(get(`/api/baserow/tables/${T1}/fields`))).fields.length === 4);
  let d = await J(get(`/api/baserow/tables/${T1}/data?limit=2&offset=0&count=1`));
  ok('rows come from memory, paged, with a total', d.list.length === 2 && d.total === 4, d);
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=50&row_ids=2,3`));
  ok('row_ids narrows', d.list.map(r => r.id).join() === '2,3', d);
  const tree = { logicalOperator: 'and', conditions: [{ type: 'condition', field: F(3), operator: 'date_is', value: 'today' }] };
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=50&filters=${encodeURIComponent(JSON.stringify(tree))}`));
  ok('the panel filter tree is applied (date_is today)', d.total === 2, d);
  const br = { filter_type: 'AND', filters: [{ field: P.PREVIEW_ID_FLOOR + 1004, type: 'higher_than', value: '8' }], groups: [] };
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=50&filters=${encodeURIComponent(JSON.stringify(br))}`));
  ok("Baserow's filter form is applied too", d.total === 2, d);
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=50&filters=${encodeURIComponent(JSON.stringify({ filter_type: 'AND', filters: [{ field: F(1), type: 'some_future_operator', value: 'x' }] }))}`));
  ok('an unknown operator lets rows THROUGH rather than emptying the preview', d.total === 4, d);
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=0`));
  ok('limit=0 means every row (the calendar asks that way), not none', d.list.length === 4, d.list.length);
  // the calendar's month window, and "today" as FilterControl sends it: plain
  // comparison names on a date field, a group nested INSIDE `filters`
  const win = { filter_type: 'AND', filters: [{ field: F(3), type: 'lte', value: iso(tomorrow) },
    { type: 'group', filter_type: 'OR', filters: [{ field: F(3), type: 'gte', value: iso(tomorrow) }, { field: F(3), type: 'empty', value: '' }], groups: [] }], groups: [] };
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=0&filters=${encodeURIComponent(JSON.stringify(win))}`));
  ok('a date window in the wire form (lte + nested OR group) keeps the rows inside it', d.list.map(r => r.id).join() === '2', d.list.map(r => r.id));
  d = await J(get(`/api/baserow/tables/${T1}/data?limit=0&filters=${encodeURIComponent(JSON.stringify({ filter_type: 'AND', filters: [{ field: F(3), type: 'eq', value: iso(today) }], groups: [] }))}`));
  ok('"eq" on a date field compares days, not text', d.total === 2, d);
  const one = await get(`/api/baserow/tables/${T1}/data/2`);
  ok('one record by id', (await one.json()).Order === 'B');

  let b = await J(post('/api/widget-aggregate/batch', { queries: [
    { tableId: T1, aggregation: 'count_records' },
    { tableId: T1, aggregation: 'count_records', filters: JSON.stringify(tree) },
    { tableId: T1, aggregation: 'sum', field: F(4) },
  ] }));
  ok('stat batch: count, filtered count, sum', b.results.map(r => r.value).join() === '4,2,45', b);
  ok('a stat batch for REAL tables only passes through',
     post('/api/widget-aggregate/batch', { queries: [{ tableId: '938', aggregation: 'count_records' }] }) === null);
  let sent = null;
  const mixed = await P.previewRespond('/api/widget-aggregate/batch', { method: 'POST', body: JSON.stringify({ queries: [
    { tableId: '938', aggregation: 'count_records' }, { tableId: T1, aggregation: 'count_records' }, { tableId: '940', aggregation: 'count_records' }] }) },
    async (p, o) => { sent = JSON.parse(o.body); return new globalThis.Response(JSON.stringify({ results: [{ value: 111 }, { value: 222 }] }), { status: 200 }); });
  const mj = await mixed.json();
  ok('a MIXED batch sends only the real queries on', sent && sent.queries.length === 2 && sent.queries.every(q => q.tableId !== T1), sent);
  ok('...and stitches the answers back in their original order', mj.results.map(r => r.value).join() === '111,4,222', mj);

  const c = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(2), sort: 'options', includeEmpty: true }, y: { agg: 'count' } }));
  ok('chart by select: option order, "(empty)" last', c.categories.join() === 'New,Done,(empty)' && c.series[0].data.join() === '2,1,1', c);
  ok('...with a colour per category', c.categoryColors.length === 3 && c.categoryColors.every(Boolean), c.categoryColors);
  const cs = await J(post(`/api/baserow/tables/${T1}/chart-aggregate`, { x: { fieldId: F(2), sort: 'options', includeEmpty: true }, y: { agg: 'sum', fieldId: F(4) } }));
  ok('chart sum per category', cs.series[0].data.join() === '15,30,0', cs.series[0].data);
  const a = await J(post(`/api/baserow/tables/${T1}/aggregate`, { aggregations: [{ fieldId: F(4), aggType: 'sum', key: 'k' }], includeRowCount: true }));
  ok('table footer aggregate', a.results.k.value === 45 && a.rowCount === 4, a);

  console.log('\n== zero writes ==');
  for (const [m, p] of [['PATCH', `/api/baserow/tables/${T1}/rows/1`], ['POST', `/api/baserow/tables/${T1}/rows`],
    ['DELETE', `/api/baserow/tables/${T1}/rows/1`], ['POST', `/api/baserow/tables/${T1}/rows/bulk-delete`],
    ['PUT', `/api/field-meta/${T1}`], ['POST', `/api/record-layouts/${T1}`]]) {
    const r = await P.previewRespond(p, { method: m, body: '{}' });
    ok(`${m} ${p.replace(T1, '<preview>')} is refused locally (never sent)`, r && r.status === 403, r && r.status);
  }
  ok('a side read that names a preview table is answered empty, not sent', (await get(`/api/field-meta/${T1}`)).status === 200
     && (await get(`/api/ai/provenance?tableId=${T1}`)).status === 200);

  // T2593: following a job in the background. Time is a counter, nothing really waits.
  const run = async (answers, jobId = 'j1', step = 1000) => {
    let clock = 0, i = 0; const seen = [];
    const ask = async () => { const a = answers[Math.min(i++, answers.length - 1)]; if (a instanceof Error) throw a; return a; };
    try {
      const last = await M.followJob({ ask, jobId, onProgress: p => seen.push(p && p.done), sleep: async () => { clock += step; }, now: () => clock });
      return { last, seen };
    } catch (e) { return { threw: e.message, seen }; }
  };
  const busy = n => ({ running: true, progress: { step: 'rows', done: n, total: 10 } });
  const over = { running: false, last: { jobId: 'j1', ok: true, pages: ['x'] } };
  let f = await run([busy(1), busy(5), over]);
  ok('a job is followed to its end', f.last.ok && f.seen.join() === '1,5', f);
  f = await run([busy(1), new Error('503'), new Error('503'), over]);
  ok('a restart of the server in between is waited out', f.last && f.last.ok, f);
  f = await run([busy(1), new Error('offline')]);
  ok('three minutes of silence: it says so, it claims nothing', f.threw === 'offline', f);
  f = await run([{ running: false, last: { jobId: 'other', ok: true } }]);
  ok('the end of ANOTHER job is not taken for ours', f.last.ok === false && f.last.rolledBack === null, f);
  ok('percent: none without a total, never above 100', M.jobPercent({ done: 0, total: 0 }) === null && M.jobPercent({ done: 12, total: 10 }) === 100);

  P.clearPreviewData();
  ok('preview closed -> everything passes through again', get(`/api/baserow/tables/${T1}/fields`) === null);

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
