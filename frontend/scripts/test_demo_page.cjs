#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_demo_page.cjs -- T2601 S2 + S3: the public demo page.
 *
 * Three promises, each checked on the real modules:
 *   CLOSED  a request the sample data does not answer gets an empty answer in
 *           the browser and is never sent (the "real fetch" here throws when
 *           called). Without the closed layer the same request is handed on,
 *           as the panel needs.
 *   MEMORY  with a writable dataset a row can be changed, added, deleted, moved
 *           and linked; reads, tiles and charts answer from the changed rows;
 *           listeners are told which tables changed. The gallery's read-only
 *           dataset still refuses every write.
 *   DATES   a data file from another day has its dates moved by whole days
 *           (or whole weeks), so "today" on the page stays today.
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');
const P = loadModule(path.join(SRC, 'api/previewData.js'));

let pass = 0, fail = 0;
const ok = (l, c, x) => { c ? pass++ : fail++; if (!c || process.env.VERBOSE) console.log((c ? 'PASS' : 'FAIL') + '  ' + l + (c ? '' : '  => ' + JSON.stringify(x)).slice(0, 500)); };

const T1 = 900000001, T2 = 900000002;
const payload = () => ({ tables: [
  { id: T1, fields: [
    { id: 'field_1', title: 'Name', uidt: 'SingleLineText', primary: true },
    { id: 'field_2', title: 'Status', uidt: 'SingleSelect', options: [{ id: 11, title: 'Open' }, { id: 12, title: 'Done' }] },
    { id: 'field_3', title: 'Day', uidt: 'Date' },
    { id: 'field_4', title: 'Price', uidt: 'Number' },
    { id: 'field_5', title: 'Tags', uidt: 'MultiSelect', options: [{ id: 21, title: 'A' }, { id: 22, title: 'B' }] },
  ], rows: [
    { Id: 1, id: 1, Name: 'One', Status: 'Open', Day: '2026-12-25', Price: 10, Tags: [] },
    { Id: 2, id: 2, Name: 'Two', Status: 'Open', Day: '2026-12-26', Price: 20, Tags: [] },
    { Id: 3, id: 3, Name: 'Three', Status: 'Done', Day: '2026-12-27T09:30:00', Price: 30, Tags: [] },
  ] },
  { id: T2, fields: [
    { id: 'field_9', title: 'Job', uidt: 'SingleLineText', primary: true },
    { id: 'field_10', title: 'Who', uidt: 'LinkToAnotherRecord', link_row_table_id: T1 },
  ], rows: [{ Id: 1, id: 1, Job: 'J1', Who: [{ id: 1, value: 'One' }, { id: 3, value: 'Three' }] }] },
] });

const never = () => { throw new Error('a request left the browser'); };
const call = async (p, method = 'GET', body) => {
  const res = await P.previewRespond(p, { method, body: body === undefined ? undefined : JSON.stringify(body) }, never);
  return res ? { status: res.status, json: await res.json() } : null;
};
const count = async (extra = {}) => (await call('/api/widget-aggregate/batch', 'POST',
  { queries: [{ tableId: T1, aggregation: 'count_records', ...extra }] })).json.results[0];
const statusIs = (v) => JSON.stringify({ logicalOperator: 'and', conditions: [{ type: 'condition', field: 'field_2', operator: 'eq', value: v }] });

(async () => {
  // ---- CLOSED -------------------------------------------------------------
  P.clearPreviewData(); P.setClosedLayer(false);
  ok('panel, no preview: the request is handed on', (await P.previewRespond('/api/auth/me', {}, never)) === null);
  P.setPreviewData(payload());
  ok('panel, gallery preview: a request about a real table is handed on', (await P.previewRespond('/api/baserow/tables/55/data', {}, never)) === null);
  ok('panel, gallery preview: a write is refused', (await call(`/api/baserow/tables/${T1}/data/1`, 'PATCH', { Name: 'x' })).status === 403);
  ok('... and the row is unchanged', (await call(`/api/baserow/tables/${T1}/data`)).json.list[0].Name === 'One');

  P.setClosedLayer(true);
  P.clearPreviewData();
  for (const p of ['/api/auth/me', '/api/health', '/api/user-prefs', '/api/baserow/tables/55/data', '/api/telemetry/x', 'not a url %%']) {
    const r = await call(p);
    ok(`closed, no data: ${p} is answered empty, not sent`, r && r.status === 200 && typeof r.json === 'object', r);
  }
  ok('closed: a write to something outside the data is answered, not sent', (await call('/api/comments', 'POST', { a: 1 })).status === 200);
  P.setClosedWords({ noPdf: 'no server here' });
  const form = new globalThis.FormData(); form.append('file', new Blob(['ink'], { type: 'image/png' }), 'signature.png');
  const up = await (await P.previewRespond('/api/upload-file?table=1', { method: 'POST', body: form })).json();
  ok('closed: an added file stays in the tab and is found by its name', /^demofile-\d+\.png$/.test(up.name) && up.is_image && up.visible_name === 'signature.png' && (await P.closedFile(up.name).blob.text()) === 'ink', up);
  ok('...a name nobody added is not found', P.closedFile('demofile-99.png') === null);
  P.setPreviewData({ ...payload(), codes: { ean13: { 2000041000005: 'data:drawn' } } }, { writable: true });
  const drawn = (await call('/api/codes/qr', 'POST', { kind: 'ean13', items: [{ id: 'a', text: '2000041000005' }, { id: 'b', text: 'other' }] })).json.codes;
  ok('closed: a barcode of the sample data is drawn, another says why not', drawn[0].uri === 'data:drawn' && drawn[1].id === 'b' && !drawn[1].uri && /sample data/.test(drawn[1].error), drawn);
  const page = await call('/api/pdf/page', 'POST', { pageId: 'p' });
  ok('closed: a PDF is refused with words, not answered with an empty file', page.status === 422 && page.json.detail === 'no server here', page);
  const printed = payload(); printed.tables[0].rows[0].Report = [{ name: 'tplfile.x.print-report-en.pdf' }]; printed.tables[0].rows[1].Report = [{ name: 'tplfile.x.drawing.pdf' }];
  P.setPreviewData(printed, { writable: true });
  const asked = []; const wasFetch = globalThis.fetch; globalThis.fetch = (u) => { asked.push(u); return Promise.resolve(new Response('%PDF')); };
  const [has, other] = [printed.tables[0].rows[0].id, printed.tables[0].rows[1].id];
  ok('closed: a record that brings its printout gets that file', (await P.previewRespond('/api/pdf/record', { method: 'POST', body: JSON.stringify({ tableId: T1, rowId: has }) })).status === 200 && asked.join() === '/api/file?name=tplfile.x.print-report-en.pdf', asked);
  ok('...another PDF of a record is not taken for its printout', (await call('/api/pdf/record', 'POST', { tableId: T1, rowId: other })).status === 422 && asked.length === 1);
  globalThis.fetch = wasFetch;
  P.setPreviewData(payload(), { writable: true });
  const mixed = await call('/api/widget-aggregate/batch', 'POST', { queries: [{ tableId: T1, aggregation: 'count_records' }, { tableId: 77, aggregation: 'count_records' }] });
  ok('closed: a batch naming a real table is not sent either', mixed.status === 200 && mixed.json.results[0].value === 3, mixed);

  const withCard = payload(); withCard.tables[0].recordLayouts = { layouts: [{ id: 'L1' }], clickLayoutId: 'L1' }; withCard.tables[0].fieldMeta = { field_2: { required: true } };
  P.setPreviewData(withCard, { writable: true });
  ok('the template\'s record card is answered from the data', (await call(`/api/record-layouts/${T1}`)).json.clickLayoutId === 'L1');
  ok('a table without a form answers an empty read', Array.isArray((await call(`/api/record-forms/${T1}`)).json.forms));
  ok('field settings are answered from the data', (await call(`/api/field-meta/${T1}`)).json.fields.field_2.required === true);
  P.setPreviewData(payload(), { writable: true });
  const tabs = (await call(`/api/baserow/tables/${T1}/tab-counts`, 'POST', { filters: { all: '', open: statusIs('Open') }, pageId: 'p', widgetId: 'w' })).json.counts;
  const all = (await call(`/api/baserow/tables/${T1}/data`)).json.list;
  ok('counts on filter tabs: one number per tab, in the shape the panel sends', tabs.all === all.length && tabs.open === (await count({ filters: statusIs('Open') })).value, tabs);
  const scoped = (await call(`/api/baserow/tables/${T1}/tab-counts`, 'POST', { filters: { all: '' }, scopeRowIds: [all[0].id] })).json.counts;
  ok('...narrowed to the rows of a record\'s list', scoped.all === 1, scoped);

  const opts = (await call(`/api/baserow/tables/${T2}/links/10/options`)).json;
  ok('a link picker gets its candidates: the linked table\'s rows by name', Array.isArray(opts) && opts.length === all.length && opts.every(o => o.id && typeof o.label === 'string'), opts);
  const one = (await call(`/api/baserow/tables/${T2}/links/10/options?q=${encodeURIComponent(opts[0].label)}`)).json;
  ok('...and typing narrows them', Array.isArray(one) && one.length >= 1 && one.length <= opts.length && one[0].label === opts[0].label, one);

  // ---- MEMORY -------------------------------------------------------------
  const told = [];
  const off = P.onPreviewWrite((ids) => told.push(ids.join(',')));
  ok('before: 2 open', (await count({ filters: statusIs('Open') })).value === 2);

  let r = await call(`/api/baserow/tables/${T1}/data/2`, 'PATCH', { Status: { id: 12 }, Price: '25', Day: '2026-12-25' });
  ok('PATCH answers the changed row in read shape', r.status === 200 && r.json.Status === 'Done' && r.json.Price === 25 && r.json.Day === '2026-12-25', r);
  ok('the tile follows: 1 open', (await count({ filters: statusIs('Open') })).value === 1);
  ok('the chart follows', (await (async () => { const c = (await call(`/api/baserow/tables/${T1}/chart-aggregate`, 'POST', { x: { fieldId: 'field_2' }, y: { agg: 'count' } })).json; return JSON.stringify([c.categories, c.series[0].data]); })()) === '[["Done","Open"],[2,1]]');
  ok('listeners were told the table', told.join('|') === String(T1), told);
  r = await call(`/api/baserow/tables/${T1}/data/2`, 'PATCH', { Status: null, Tags: [{ id: 22 }] });
  ok('select cleared with null, multi select by ids', r.json.Status === null && JSON.stringify(r.json.Tags) === '[{"id":22,"value":"B"}]', r.json);
  r = await call(`/api/baserow/tables/${T1}/data/2`, 'PATCH', { Status: 'Open' });
  ok('select set by its text', r.json.Status === 'Open');
  ok('a row that is not there: 404', (await call(`/api/baserow/tables/${T1}/data/99`, 'PATCH', { Name: 'x' })).status === 404);

  r = await call(`/api/baserow/tables/${T1}/data/1`, 'PATCH', { Name: 'Uno' });
  const job = (await call(`/api/baserow/tables/${T2}/data`)).json.list[0];
  ok('renaming a record renames it in links to it', job.Who[0].value === 'Uno', job.Who);

  r = await call(`/api/baserow/tables/${T1}/rows`, 'POST', { Name: 'Four', Status: { id: 11 } });
  ok('POST adds a record with a new id', r.status === 200 && r.json.id === 4 && r.json.Id === 4 && r.json.Status === 'Open' && Array.isArray(r.json.Tags), r.json);
  ok('count follows: 4', (await count()).value === 4);
  r = await call(`/api/baserow/tables/${T1}/rows`, 'POST', { __before_id: 1 });
  ok('a blank row before another lands there', (await call(`/api/baserow/tables/${T1}/data`)).json.list[0].id === r.json.id);
  r = await call(`/api/baserow/tables/${T1}/rows/${r.json.id}/move`, 'PATCH', { beforeId: null });
  ok('move to the end', (await call(`/api/baserow/tables/${T1}/data`)).json.list.slice(-1)[0].id === r.json.id);

  r = await call(`/api/baserow/tables/${T1}/rows/3`, 'DELETE');
  ok('DELETE removes the record', r.json.deleted === true && (await count()).value === 4);
  ok('... and its links from other tables', JSON.stringify((await call(`/api/baserow/tables/${T2}/data`)).json.list[0].Who.map((x) => x.id)) === '[1]');
  r = await call(`/api/baserow/tables/${T1}/rows/bulk-delete`, 'POST', { ids: [4, 5] });
  ok('bulk delete', r.json.deleted === 2 && (await count()).value === 2, r.json);
  r = await call(`/api/baserow/tables/${T1}/rows/bulk-patch`, 'POST', { items: [{ id: 1, Price: 1 }, { id: 2, Price: 2 }] });
  ok('bulk patch', r.json.items.length === 2 && (await call('/api/widget-aggregate/batch', 'POST', { queries: [{ tableId: T1, aggregation: 'sum', field: 'field_4' }] })).json.results[0].value === 3, r.json);
  r = await call(`/api/baserow/tables/${T1}/rows/1/duplicate`, 'POST');
  ok('duplicate', r.json.Name === 'Uno' && r.json.id !== 1 && (await count()).value === 3);
  r = await call(`/api/baserow/tables/${T2}/links/field_10/1`, 'POST', { targetId: 2 });
  ok('link a record', JSON.stringify((await call(`/api/baserow/tables/${T2}/data`)).json.list[0].Who.map((x) => x.id)) === '[1,2]', r);
  r = await call(`/api/baserow/tables/${T2}/links/field_10/1`, 'DELETE', { targetId: 1 });
  ok('unlink a record', JSON.stringify((await call(`/api/baserow/tables/${T2}/data`)).json.list[0].Who.map((x) => x.id)) === '[2]', r);
  ok('a write the demo does not know is answered without a change', (await call(`/api/baserow/tables/${T1}/timeline-shift`, 'POST', {})).status < 500);
  off();

  P.setPreviewData(payload(), { writable: true });
  ok('registering the data again (a reload) brings the start back', (await count({ filters: statusIs('Open') })).value === 2 && (await call(`/api/baserow/tables/${T1}/data`)).json.list[0].Name === 'One');
  // ---- links have two sides; buttons run from the template's own config ----
  const two = payload();
  two.tables[0].fields.push({ id: 'field_6', title: 'Jobs', uidt: 'LinkToAnotherRecord', link_row_table_id: T2 });
  two.tables[0].rows.forEach((r) => { r.Jobs = (r.id === 1 || r.id === 3) ? [{ id: 1, value: 'J1' }] : []; });
  two.tables[0].recordLayouts = { layouts: [{ id: 'rl', sections: [{ widgets: { w: { type: 'buttons', config: { buttons: [
    { id: 'b_done', buttonId: 'b_done', action: { kind: 'setValues', values: { field_2: 'Done', field_3: { mode: 'dynamic', src: 'today' } } } },
    { id: 'b_form', buttonId: 'b_form', action: { kind: 'form', tableId: String(T2), formId: 'fm' } },
    { id: 'b_web', buttonId: 'b_web', action: { kind: 'url', url: 'https://elsewhere.example/' } },
  ] } } } }] }] };
  two.me = { name: 'Alex Morgan', email: 'alex.morgan@demo.example' };
  P.setPreviewData(two, { writable: true });
  two.tables[0].fields[3] = { ...two.tables[0].fields[3], number_prefix: '\u20ac', number_suffix: '', number_decimal_places: 2, number_separator: 'COMMA_PERIOD' };
  P.setPreviewData(two, { writable: true });
  const tile = (await call('/api/widget-aggregate/batch', 'POST', { queries: [{ tableId: T1, aggregation: 'sum', field: 'field_4' }] })).json.results[0];
  ok('a money tile gets the field\'s sign and format with its value', tile.value === 60 && tile.fieldMeta && tile.fieldMeta.prefix === '\u20ac' && tile.fieldMeta.decimalPlaces === 2 && tile.fieldMeta.separator === 'comma_period', tile);
  const jobsOf = async (id) => ((await call(`/api/baserow/tables/${T1}/data/${id}`)).json.Jobs || []).map((c) => c.id);
  const made = (await call(`/api/baserow/tables/${T2}/rows`, 'POST', { Job: 'J2', Who: [2] })).json;
  ok('a new record with a link shows on the linked record too', (await jobsOf(2)).includes(made.id), await jobsOf(2));
  await call(`/api/baserow/tables/${T2}/data/${made.id}`, 'PATCH', { Who: [3] });
  ok('moving the link moves it on the other side', !(await jobsOf(2)).includes(made.id) && (await jobsOf(3)).includes(made.id));
  await call(`/api/baserow/tables/${T2}/rows/${made.id}`, 'DELETE');
  ok('deleting the record removes it there', !(await jobsOf(3)).includes(made.id) && (await jobsOf(3)).includes(1));
  two.tables[1].recordForms = { forms: [
    { formId: 'other', sections: [{ widgets: { z: { type: 'field', config: { fieldId: 'field_9', locked: true, defaultValue: 'WRONG FORM' } } } }] },
    { formId: 'fm', sections: [{ widgets: { a: { type: 'field', config: { fieldId: 'field_10', locked: true, defaultMode: 'dynamic', dynamicSource: 'parentRecord' } } } }] }] };
  P.setPreviewData(two, { writable: true });
  const sent = (await call(`/api/record-forms/${T2}/submit`, 'POST', { formId: 'fm', data: { Job: 'From a form' }, parentCtx: { tableId: String(T1), rowId: 2 } })).json;
  const savedJob = (await call(`/api/baserow/tables/${T2}/data/${sent.rowId}`)).json;
  ok('a form saves its record, with the record it was opened from linked', sent.created === true && savedJob.Job === 'From a form' && savedJob.Who[0].id === 2 && savedJob.Who[0].value === 'Two', savedJob);
  ok('...and that record shows the new one', (await jobsOf(2)).includes(sent.rowId));
  const run = (buttonId) => call('/api/actions/run', 'POST', { recordLayout: { tableId: String(T1), layoutId: 'rl' }, buttonId, context: { tableId: String(T1), rowId: 1 } });
  const set = (await run('b_done')).json;
  const d0 = new Date(); const ymd = `${d0.getFullYear()}-${String(d0.getMonth() + 1).padStart(2, '0')}-${String(d0.getDate()).padStart(2, '0')}`;
  ok('a button that sets values: answered from the template, field names and today resolved',
    set.kind === 'setValues' && set.rowId === 1 && set.values.Status === 'Done' && set.values.Day === ymd, set);
  const frm = (await run('b_form')).json;
  ok('a button that opens a form says which', frm.kind === 'form' && frm.tableId === String(T2) && frm.formId === 'fm', frm);
  const web = (await run('b_web')).json;
  ok('a button with a web address opens nothing from the demo', web.kind === 'none' && !web.url, web);
  ok('an unknown button is refused', (await run('b_nope')).status === 404);
  // T2607: a table button for the ticked rows; every row counts from its own date
  const pick = { id: 'b_two', buttonId: 'b_two', action: { kind: 'setValues', scope: 'selected', values: { field_3: { mode: 'dynamic', src: 'twoWeeksAfterValue' } } } };
  const three = { ...two, pages: [{ ...(two.pages || [])[0], pageConfig: { widgets: { w: { typeConfig: { buttons: [pick] } } } } }] };
  P.setPreviewData(three, { writable: true });
  const far = new Date(d0.getFullYear(), d0.getMonth(), d0.getDate() + 5), plus = (d, n) => { const x = new Date(d.getFullYear(), d.getMonth(), d.getDate() + n); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`; };
  await call(`/api/baserow/tables/${T1}/data/1`, 'PATCH', { Day: plus(far, 0) });
  await call(`/api/baserow/tables/${T1}/data/2`, 'PATCH', { Day: '2020-01-01' });
  const many = (ids) => call('/api/actions/run', 'POST', { pageId: 'p', widgetId: 'w', buttonId: 'b_two', context: { tableId: String(T1), rowIds: ids } });
  const got = (await many([1, 2, 2])).json;
  ok('a button for ticked rows answers each row with its own date', got.scope === 'selected' && got.rows.length === 2
    && got.rows[0].values.Day === plus(far, 14) && got.rows[1].values.Day === plus(d0, 14), got);
  ok('...and refuses more than 200 rows', (await many(Array.from({ length: 201 }, (_x, i) => i + 1))).status === 422);
  // T2624: a value copied from another field of the same record
  pick.action.values = { field_3: { mode: 'dynamic', src: 'otherField', field: 'field_4' } };
  const amount = (await call(`/api/baserow/tables/${T1}/data/1`)).json;
  const copied = (await many([1])).json;
  ok('a button can take the value of another field', copied.rows && Object.values(amount).includes(copied.rows[0].values.Day) && typeof copied.rows[0].values.Day === 'number', { copied, amount });
  pick.action.values = { field_3: { mode: 'dynamic', src: 'otherField', field: 'field_999' } };
  ok('...and refuses when that field is gone', (await many([1])).status === 422);
  P.clearPreviewData(); P.setClosedLayer(false);

  // ---- the network guard's rule -------------------------------------------
  const savedWindow = globalThis.window;
  globalThis.window = { fetch: () => { throw new Error('a request left the browser'); }, location: { href: 'https://x.example/demo/', origin: 'https://x.example' }, navigator: {} };
  const N = loadModule(path.join(SRC, 'demo/closedNetwork.js'));
  const here = { origin: 'https://x.example' };
  const st = (u, m) => N.isStaticRequest(new URL(u, 'https://x.example/demo/'), m, here);
  ok('static: the page\'s own program and data files pass', st('/panel/assets/a.js') && st('/demo/data/clinic.en.json') && st('/panel/fonts/i.woff2'));
  ok('static: an API address does not, whatever it ends in', !st('/api/x.json') && !st('/api/health'));
  ok('static: another host does not', !st('https://tile.example.org/1/2/3.png'));
  ok('static: only GET', !st('/panel/assets/a.js', 'POST'));
  const loc = { href: 'https://x.example/demo/rental', origin: 'https://x.example' };
  const tf = (u) => N.templateFileAddress(new URL(u, loc.href), '/demo');
  ok('a template picture becomes its static copy (file and thumbnail)',
    tf('/api/file?name=tplfile.rental.digger-1.jpg&inline=true') === '/demo/files/rental/digger-1.jpg' && tf('/api/thumbnail?name=tplfile.clinic.room-1.jpg&mime_type=image/jpeg') === '/demo/files/clinic/room-1.jpg');
  ok('...only a well-formed template name: no folder, no other file, no other route',
    tf('/api/file?name=tplfile.rental.../../x.jpg') === null && tf('/api/file?name=abc.jpg') === null && tf('/api/file?name=tplfile.rental.x.exe') === null && tf('/api/other?name=tplfile.rental.a.jpg') === null);
  ok('an element: template picture -> copy, other API address -> nothing, anything else untouched',
    N.elementAddress('/api/thumbnail?name=tplfile.rental.a.png', loc, '/demo') === '/demo/files/rental/a.png' && N.elementAddress('/api/file?name=secret.pdf', loc, '/demo') === ''
    && N.elementAddress('/panel/assets/x.png', loc, '/demo') === '/panel/assets/x.png' && N.elementAddress('data:image/png;base64,AA', loc, '/demo') === 'data:image/png;base64,AA' && N.elementAddress('#self-host', loc, '/demo') === '#self-host');
  ok('loading the guard replaced fetch, the upload channel and both streams',
    !!globalThis.window.__demoNetwork && typeof globalThis.window.EventSource === 'function' && typeof globalThis.window.WebSocket === 'function'
    && typeof globalThis.window.XMLHttpRequest === 'function');
  let refused = false;
  await globalThis.window.fetch('https://tile.example.org/1/2/3.png').catch(() => { refused = true; });
  ok('a request to another host is refused, not sent', refused && globalThis.window.__demoNetwork.refused.length === 1);
  const kept = await globalThis.window.fetch('/api/auth/me');
  ok('an API request is answered in the browser', kept.status === 200 && globalThis.window.__demoNetwork.answered.join() === 'GET /api/auth/me');
  globalThis.window = savedWindow;

  // ---- DATES --------------------------------------------------------------
  const D = loadModule(path.join(SRC, 'demo/demoData.js'));
  ok('same day: no shift', D.staleDays('2026-12-25', 'days', '2026-12-25') === 0);
  ok('nine days old: 9 days, or 7 in whole weeks', D.staleDays('2026-12-25', 'days', '2027-01-03') === 9 && D.staleDays('2026-12-25', 'weeks', '2027-01-03') === 7);
  ok('a file from the future or without a date: no shift', D.staleDays('2027-01-03', 'days', '2026-12-25') === 0 && D.staleDays(undefined) === 0);
  const moved = D.shiftDates(payload(), 9).tables[0].rows;
  ok('dates move, across the year end, the clock stays', moved[0].Day === '2027-01-03' && moved[2].Day === '2027-01-05T09:30:00', moved.map((x) => x.Day));
  ok('other fields are untouched', moved[0].Name === 'One' && moved[0].Price === 10);
  ok('language: ?lang wins, then the browser, then English',
    D.pickLang('?lang=de', { languages: ['pl-PL'] }) === 'de' && D.pickLang('', { languages: ['fr', 'pl-PL'] }) === 'pl' && D.pickLang('?lang=xx', { languages: ['fr'] }) === 'en');
  ok('the visitor\'s own choice beats the browser, the address beats both',
    D.pickLang('', { languages: ['pl-PL'] }, 'it') === 'it' && D.pickLang('?lang=de', { languages: ['pl-PL'] }, 'it') === 'de' && D.pickLang('', { languages: ['fr'] }, 'xx') === 'en');
  ok('base path is the first part of the address', D.demoBase('/demo-preview/clinic') === '/demo-preview' && D.demoBase('/demo') === '/demo');

  // ---- ANOTHER DEMO (T2625) -------------------------------------------------
  // All demos share the table numbers, so what is remembered by number must go.
  // The switch itself, in a browser: backend/scripts/smoke/verify_t2625_demo_switch.cjs
  const store = (o) => { const m = { ...o }; const s = Object.create({ getItem: (k) => (k in m ? m[k] : null), setItem: (k, v) => { m[k] = String(v); s[k] = String(v); }, removeItem: (k) => { delete m[k]; delete s[k]; }, key: (i) => Object.keys(m)[i] ?? null });
    Object.defineProperty(s, 'length', { get: () => Object.keys(m).length }); Object.assign(s, m); return s; };
  const had = [globalThis.localStorage, globalThis.sessionStorage];
  const put = (name, v) => Object.defineProperty(globalThis, name, { value: v, configurable: true, writable: true });
  put('localStorage', store({ edablo_locks_900000001: '{}', edablo_colwidth_900000003__w1: '{}', 'edablo.formdraft.v1|a@b.example|900000010|-|-': '{}', edablo_locks_1234: '{}', edablo_theme: 'dark', edablo_x_1900000001234: '1' }));
  put('sessionStorage', store({ 'x:900000002': '1', 'edablo-demo:lang': 'de' }));
  D.forgetDemoSettings();
  ok('settings of sample tables are dropped, the theme and the panel\'s own tables stay',
    Object.keys(globalThis.localStorage).sort().join() === 'edablo_locks_1234,edablo_theme,edablo_x_1900000001234', Object.keys(globalThis.localStorage));
  ok('...the same in the tab\'s own storage', Object.keys(globalThis.sessionStorage).join() === 'edablo-demo:lang', Object.keys(globalThis.sessionStorage));
  put('localStorage', had[0]); put('sessionStorage', had[1]);
  const app = require('fs').readFileSync(path.join(SRC, 'demo/DemoRun.jsx'), 'utf8');
  const guard = app.indexOf('if (_spent) { startClean(lang); return undefined; }'), load = app.indexOf('loadDemo(demoId, lang, base)');
  ok('a demo that follows another one in the same document starts on a clean page, before any data is loaded', guard > 0 && guard < load, { guard, load });
  ok('...and the settings go before the sample data is registered', /_spent = true; forgetDemoSettings\(\); setPreviewData\(/.test(app));

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
