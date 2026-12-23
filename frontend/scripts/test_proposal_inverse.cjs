// SPDX-License-Identifier: AGPL-3.0-or-later
/**
 * frontend/scripts/test_proposal_inverse.cjs
 * T2073 (AI Builder E) -- inverses as DATA: what Apply stores, what Undo runs.
 *
 * Loads the REAL src/state/proposalApply.js through src_module.cjs with a fake
 * API injected (every call recorded; answers scripted per URL), then:
 *   1. each build executor returns an `inverse` in the format shared with the
 *      connector (T2072), and applyProposal hands them back as inverseOps;
 *   2. runInverseOps runs them NEWEST FIRST;
 *   3. the conditions hold when replayed from data, not only from the closure:
 *      a field that filled up and a table that got rows are LEFT IN PLACE;
 *   4. page.restore is sent on the proposal's own rev, so a hand edit after the
 *      proposal surfaces as a stranded 409 -- the overwrite never happens;
 *   5. page.delete_orphan refuses a page whose rev moved.
 *
 * Run:  node frontend/scripts/test_proposal_inverse.cjs
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src');

let calls = [];
let answers = {};   // 'METHOD url' -> value | (body) => value | Error
let rowNow = {};    // T2141: what getBrRecord answers
function fake(method) {
  return async (url, a, b) => {
    const body = method === 'GET' || method === 'DELETE' ? undefined : a;
    calls.push({ method, url, body });
    const key = `${method} ${url}`;
    if (!(key in answers)) return {};
    const v = answers[key];
    if (v instanceof Error) throw v;
    return typeof v === 'function' ? v(body) : v;
  };
}
const err409 = () => { const e = new Error('Request failed (409)'); e.status = 409; return e; };

const inject = {
  undoStore: { recordAction: () => {} },
  assertOpAllowed: () => true,
  buildUrl: (op) => op.endpoint.replace('{page_id}', op.target.pageId || ''),
  provenanceHeaders: () => ({ 'X-Edablo-Origin': 'ai' }),
  proposalLabel: () => 'AI',
  apiGet: fake('GET'), apiPost: fake('POST'), apiPatch: fake('PATCH'),
  apiPut: fake('PUT'), apiDelete: fake('DELETE'),
  patchBrRecord: async (t, r, p, pg, w) => { calls.push({ method: 'PATCHROW', url: `${t}/${r}`, body: p, pg, w }); },
  addBrRow: async () => ({ id: 77 }),
  deleteBrRow: async (t, r) => { calls.push({ method: 'DELETEROW', url: `${t}/${r}` }); },
  // T2116: the field-meta PUT goes through the api helper (it drops the schema cache).
  putFieldMeta: (t, body, h) => fake('PUT')(`/api/field-meta/${t}`, body, h),
  // T2141: the record as Undo's precheck reads it now
  getBrRecord: async () => { if (rowNow instanceof Error) throw rowNow; calls.push({ method: 'GETROW' }); return rowNow; },
};
const M = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject });
const { applyProposal, runInverseOps, INVERSE_KINDS } = M;
if (typeof runInverseOps !== 'function') throw new Error('runInverseOps did not load -- the suite would pass vacuously');

const FAILS = [];
function check(name, cond) { console.log((cond ? 'PASS ' : 'FAIL ') + name); if (!cond) FAILS.push(name); }

(async () => {
  // ---- 1. apply returns inverseOps in the shared format ---------------------
  calls = []; answers = {
    'POST /api/raw/tables/5/fields': { id: 901, name: 'Delivery', type: 'date' },
    'GET /api/page-config/p1?draft=1': { pageId: 'p1', views: [{ id: 'v' }], _rev: 'r1' },
    'POST /api/page-config/p1': { _rev: 'r2' },
  };
  const res = await applyProposal({ id: 'prp_1', ops: [
    { kind: 'field.create', method: 'POST', endpoint: '/api/raw/tables/{table_id}/fields', target: { tableId: 5 }, payload: { name: 'Delivery', type: 'date' } },
    { kind: 'page.save', method: 'POST', endpoint: '/api/page-config/{page_id}', target: { pageId: 'p1' }, payload: { pageId: 'p1', views: [] } },
  ] });
  check('apply ok', res.ok === true);
  check('two inverses come back, in execution order',
        res.inverseOps?.length === 2 && res.inverseOps[0].kind === 'field.delete_if_empty' && res.inverseOps[1].kind === 'page.restore');
  check('every inverse kind is in the shared vocabulary', res.inverseOps.every(i => INVERSE_KINDS.includes(i.kind)));
  check('field inverse names table, field and name', res.inverseOps[0].tableId === 5 && res.inverseOps[0].fieldId === 901 && res.inverseOps[0].name === 'Delivery');
  check('page inverse carries the before-state and the rev THIS write produced',
        res.inverseOps[1].before?._rev === 'r1' && res.inverseOps[1].rev === 'r2');
  check('inverses are plain data (survive JSON)', JSON.stringify(JSON.parse(JSON.stringify(res.inverseOps))) === JSON.stringify(res.inverseOps));
  check('undoable is true when every op has a data inverse', res.undoable === true);

  // ---- 2+3. replay from data: newest first, conditions hold -----------------
  calls = []; answers = {
    'GET /api/raw/tables/5/fields/901/usage': { checkable: true, rows_with_value: 0, empty: true },
  };
  let out = await runInverseOps(res.inverseOps, { 'X-Edablo-Origin': 'ai' });
  check('replay: nothing stranded', out.stranded.length === 0 && out.rolledBack === 2);
  const order = calls.filter(c => c.method !== 'GET').map(c => `${c.method} ${c.url}`);
  check('replay runs newest first (page restored before the field is deleted)',
        order[0] === 'POST /api/page-config/p1' && order[1] === 'DELETE /api/raw/tables/5/fields/901');
  check('page restore is sent on the proposal rev', calls.find(c => c.url === '/api/page-config/p1')?.body?._rev === 'r2');

  calls = []; answers = {
    'GET /api/raw/tables/5/fields/901/usage': { checkable: true, rows_with_value: 3, empty: false },
  };
  out = await runInverseOps([res.inverseOps[0]]);
  check('a field that holds values is LEFT IN PLACE (stranded, no DELETE)',
        out.stranded.length === 1 && !calls.some(c => c.method === 'DELETE') && /holds a value in 3 row/.test(out.stranded[0].error.message));
  check('no distinct-values read anywhere (T2101: a conversion probe is not an emptiness proof)',
        !calls.some(c => /distinct-values/.test(c.url)));

  // T2101: a select / boolean / link field answers through /usage like any other
  calls = []; answers = {
    'GET /api/raw/tables/5/fields/902/usage': { checkable: true, rows_with_value: 0, empty: true, model: 'singleselectfield' },
  };
  out = await runInverseOps([{ kind: 'field.delete_if_empty', tableId: 5, fieldId: 902, name: 'Kanal', type: 'single_select' }]);
  check('an EMPTY single_select field is deleted', out.stranded.length === 0 && calls.some(c => c.method === 'DELETE' && c.url === '/api/raw/tables/5/fields/902'));
  calls = []; answers = {
    'GET /api/raw/tables/5/fields/902/usage': { checkable: false, rows_with_value: null, empty: null, model: 'weird' },
  };
  out = await runInverseOps([{ kind: 'field.delete_if_empty', tableId: 5, fieldId: 902, name: 'Kanal', type: 'single_select' }]);
  check('an uninspectable kind refuses with "cannot check", not "holds a value"',
        out.stranded.length === 1 && /cannot check/.test(out.stranded[0].error.message) && !/holds a value/.test(out.stranded[0].error.message));

  calls = []; answers = { 'GET /api/baserow/tables/9/data?limit=1&count=1': { total: 5 } };
  out = await runInverseOps([{ kind: 'table.delete_if_seed', tableId: 9, seeded: 2, name: 'Orders' }]);
  check('a table with rows added since is LEFT IN PLACE', out.stranded.length === 1 && !calls.some(c => c.method === 'DELETE'));

  // T2102: the table records its seed FIELDS; one added later refuses the delete
  calls = []; answers = {
    'POST /api/raw/tables': { id: 9, name: 'Orders' },
    'GET /api/baserow/tables/9/data?limit=1&count=1': { total: 2 },
    'GET /api/raw/tables/9/schema': { fields: [{ id: 91, name: 'Name' }, { id: 92, name: 'Notes' }] },
  };
  const tc = await applyProposal({ id: 'prp_t', ops: [
    { kind: 'table.create', method: 'POST', endpoint: '/api/raw/tables', target: { new: true }, payload: { name: 'Orders' } },
  ] });
  check('table inverse records its seed fields', JSON.stringify(tc.inverseOps[0].fields) === '[91,92]' && tc.inverseOps[0].seeded === 2);
  calls = []; answers['GET /api/raw/tables/9/schema'] = { fields: [{ id: 91, name: 'Name' }, { id: 92, name: 'Notes' }, { id: 95, name: 'Priorytet' }] };
  out = await runInverseOps(tc.inverseOps, {}, { precheck: true });
  check('a field added since (Priorytet) refuses the table delete, names it, 0 writes',
        out.refused === true && /Priorytet/.test(out.stranded[0].error.message) && !calls.some(c => c.method !== 'GET'));
  calls = []; answers['GET /api/raw/tables/9/schema'] = { fields: [{ id: 91, name: 'Name' }, { id: 92, name: 'Notes' }] };
  out = await runInverseOps(tc.inverseOps, {}, { precheck: true });
  check('seed-only table is deleted', out.rolledBack === 1 && calls.some(c => c.method === 'DELETE' && c.url === '/api/raw/tables/9?force=true'));
  calls = [];
  out = await runInverseOps([{ kind: 'table.delete_if_seed', tableId: 9, seeded: 2, name: 'Orders' }], {}, { precheck: true });
  check('an inverse stored before T2102 (no fields) still undoes on the row count alone', out.rolledBack === 1);

  // ---- 4. hand edit after the proposal -> 409, reported, not overwritten ----
  calls = []; answers = { 'POST /api/page-config/p1': err409() };
  out = await runInverseOps([res.inverseOps[1]]);
  check('page edited by hand: the restore 409 lands in stranded with status 409',
        out.stranded.length === 1 && out.stranded[0].error.status === 409);

  // ---- 5. page.delete_orphan refuses a page whose rev moved ------------------
  calls = []; answers = { 'GET /api/page-config/new1?draft=1': { pageId: 'new1', _rev: 'r9' } };
  out = await runInverseOps([{ kind: 'page.delete_orphan', pageId: 'new1', rev: 'r3' }]);
  check('page.delete_orphan refuses when the page was edited (no DELETE)',
        out.stranded.length === 1 && !calls.some(c => c.method === 'DELETE'));
  calls = []; answers = { 'GET /api/page-config/new1?draft=1': { pageId: 'new1', _rev: 'r3' } };
  out = await runInverseOps([{ kind: 'page.delete_orphan', pageId: 'new1', rev: 'r3' }]);
  check('page.delete_orphan deletes the untouched page',
        out.stranded.length === 0 && calls.some(c => c.method === 'DELETE' && c.url === '/api/sidebar/unlinked-pages/new1'));

  // ---- row inverses keep the widget context ---------------------------------
  calls = [];
  out = await runInverseOps([{ kind: 'row.patch', tableId: 3, rowId: 4, restore: { a: 1 }, pageId: 'pg', widgetId: 'w1' }]);
  const rp = calls.find(c => c.method === 'PATCHROW');
  check('row.patch replays with pageId + widgetId', rp && rp.pg === 'pg' && rp.w === 'w1');
  out = await runInverseOps([{ kind: 'row.delete', tableId: 3, rowId: null }]);
  check('row.delete with no id refuses instead of guessing', out.stranded.length === 1);

  out = await runInverseOps([{ kind: 'nonsense' }]);
  check('an unknown inverse kind is stranded, never silently skipped', out.stranded.length === 1);

  // ---- 6. precheck: a proposal is undone WHOLE or not at all ----------------
  // field + page + menu; the PAGE was edited by hand afterwards. Without the
  // precheck the menu restore and the field delete would run before the page
  // refused -- a half-undone proposal still marked applied.
  const three = [
    { kind: 'field.delete_if_empty', tableId: 5, fieldId: 901, name: 'Delivery' },
    { kind: 'page.delete_orphan', pageId: 'pg3', rev: 'r1' },
    { kind: 'sidebar.restore', before: { sections: [] }, rev: 's1' },
  ];
  calls = []; answers = {
    'GET /api/raw/tables/5/fields/901/usage': { checkable: true, rows_with_value: 0, empty: true },
    'GET /api/page-config/pg3?draft=1': { pageId: 'pg3', _rev: 'r2' },   // moved: hand edit
    'GET /api/sidebar/config?draft=1': { full: { _rev: 's1' } },
  };
  out = await runInverseOps(three, {}, { precheck: true });
  check('precheck: a hand-edited page refuses the WHOLE undo', out.refused === true && out.rolledBack === 0);
  check('precheck: nothing was written (no POST, no DELETE)', !calls.some(c => c.method !== 'GET'));
  check('precheck: the refusal carries status 409', out.stranded.some(s => s.error.status === 409));
  calls = []; answers['GET /api/page-config/pg3?draft=1'] = { pageId: 'pg3', _rev: 'r1' };
  out = await runInverseOps(three, {}, { precheck: true });
  check('precheck: untouched state undoes all three, newest first',
        !out.refused && out.rolledBack === 3
        && calls.filter(c => c.method !== 'GET').map(c => c.method + ' ' + c.url).join('|')
           === 'POST /api/sidebar/config/full|DELETE /api/sidebar/unlinked-pages/pg3|DELETE /api/raw/tables/5/fields/901');

  // ---- T2116: field_meta.save -- one field's settings, merged; undo puts back only those keys
  const ENV = { _v: 1, tableId: 5, fields: { field_901: { displayLabel: 'Addr', unique: true }, field_902: { required: true } } };
  calls = []; answers = { 'GET /api/field-meta/5': ENV, 'PUT /api/field-meta/5': (b) => ({ ok: true, fields: b.fields }) };
  const fm = await applyProposal({ id: 'prp_fm', ops: [
    { kind: 'field_meta.save', method: 'PUT', endpoint: '/api/field-meta/{table_id}', target: { tableId: 5, fieldId: 'field_901' },
      payload: { location: true, unique: null } },
  ] });
  const put = calls.find(c => c.method === 'PUT');
  check('field_meta.save: applied', fm.ok === true);
  check('field_meta.save: the PUT carries the WHOLE envelope with only field_901 changed',
        put && put.url === '/api/field-meta/5' && JSON.stringify(put.body.fields.field_902) === '{"required":true}'
        && put.body.fields.field_901.location === true && !('unique' in put.body.fields.field_901)
        && put.body.fields.field_901.displayLabel === 'Addr');
  check('field_meta.save: inverse = field_meta.restore of exactly the op\'s keys (null = was absent)',
        JSON.stringify(fm.inverseOps) === JSON.stringify([{ kind: 'field_meta.restore', tableId: 5, fieldId: '901',
                                                            restore: { location: null, unique: true }, applied: { location: true, unique: null } }]));
  // a later hand edit of ANOTHER setting survives the undo
  calls = []; answers['GET /api/field-meta/5'] = { ...ENV, fields: { field_901: { displayLabel: 'Delivery', location: true }, field_902: { required: true } } };
  await runInverseOps(fm.inverseOps, {});
  const undoPut = calls.find(c => c.method === 'PUT');
  check('field_meta.restore: location removed, unique back, the later displayLabel edit kept',
        undoPut && JSON.stringify(undoPut.body.fields.field_901) === '{"displayLabel":"Delivery","unique":true}');

  // ---- T2141: undo of a row.update must not overwrite a later hand edit ------
  calls = [];
  out = await applyProposal({ id: 'p2141', ops: [{ kind: 'row.update', endpoint: '/x', method: 'PATCH',
    target: { tableId: 9, rowId: 5, before: { Qty: 1 } }, payload: { Qty: 2 } }] });
  const inv2141 = (out.inverseOps || [])[0] || {};
  check('T2141 row.patch inverse records what the write put there',
        inv2141.kind === 'row.patch' && JSON.stringify(inv2141.applied) === '{"Qty":2}');
  rowNow = { Qty: 2 }; calls = [];
  out = await runInverseOps([inv2141], {}, { precheck: true });
  check('T2141 value unchanged since Apply -> undo restores it',
        !out.refused && calls.some(c => c.method === 'PATCHROW' && JSON.stringify(c.body) === '{"Qty":1}'));
  rowNow = { Qty: 7 }; calls = [];
  out = await runInverseOps([inv2141], {}, { precheck: true });
  check('T2141 value edited by hand after Apply -> refused with 409, nothing written',
        out.refused && out.stranded[0].error.status === 409 && !calls.some(c => c.method === 'PATCHROW'));
  rowNow = new Error('boom'); calls = [];
  out = await runInverseOps([inv2141], {}, { precheck: true });
  check('T2141 record unreadable -> refused, nothing written', out.refused && !calls.some(c => c.method === 'PATCHROW'));
  rowNow = { Qty: 7 }; calls = [];
  out = await runInverseOps([{ kind: 'row.patch', tableId: 9, rowId: 5, restore: { Qty: 1 } }], {}, { precheck: true });
  check('T2141 an older stored inverse (no `applied`) keeps working as before',
        !out.refused && calls.some(c => c.method === 'PATCHROW'));

  // ---- T2452: Undo of a row the AI created keeps it when somebody touched it since --
  {
    const base = { kind: 'row.delete', tableId: 9, rowId: 31, pageId: 'pg', widgetId: 'w', applied: { Name: 'A', Qty: 1, Tags: [{ id: 1 }] } };
    const run = async (rec, comments, lenient) => {
      rowNow = rec; calls = []; answers = { 'GET /api/comments?table_id=9&row_id=31': { items: comments } };
      return runInverseOps([base], {}, { precheck: true });
    };
    let o = await run({ Name: 'A', Qty: 1, Tags: [{ id: 1, value: 'x' }] }, []);
    check('T2452 untouched created row is deleted', calls.some(c => c.method === 'DELETEROW') && !(o.notes || []).length);
    o = await run({ Name: 'A', Qty: 2, Tags: [{ id: 1, value: 'x' }] }, []);
    check('T2452 edited created row stays, named, counted as undone-with-note', !calls.some(c => c.method === 'DELETEROW')
          && o.notes.length === 1 && /record 31 of table 9 was edited/.test(o.notes[0]));
    o = await run({ Name: 'A', Qty: 1, Tags: [{ id: 1, value: 'x' }, { id: 2, value: 'y' }] }, []);
    check('T2452 a link added since keeps the row', !calls.some(c => c.method === 'DELETEROW'));
    o = await run({ Name: 'A', Qty: 1, Tags: [{ id: 1, value: 'x' }] }, [{ id: 1 }]);
    check('T2452 a comment keeps the row', !calls.some(c => c.method === 'DELETEROW') && /comments/.test(o.notes[0]));
    rowNow = { Name: 'A', Qty: 5, Tags: [] }; calls = []; answers = {};
    let st = null;
    try { await M.runInverse(base, {}); } catch (e) { st = e.status; }
    check('T2452 Ctrl+Z (strict) of a touched row refuses with 409, nothing deleted', st === 409 && !calls.some(c => c.method === 'DELETEROW'));
    // a proposal that created three rows: the untouched go, the edited one stays and is counted
    const mk = (id) => ({ kind: 'row.delete', tableId: 9, rowId: id, applied: { Qty: 1 } });
    const recs = { 1: { Qty: 1 }, 2: { Qty: 9 }, 3: { Qty: 1 } };
    const m2 = loadModule(path.join(SRC, 'state/proposalApply.js'), { inject: { ...inject,
      getBrRecord: async (t, id) => recs[id], apiGet: async () => ({ items: [] }) } });
    calls = [];
    const many = await m2.runInverseOps([mk(1), mk(2), mk(3)], {}, { precheck: true });
    check('T2452 many rows: untouched deleted, edited kept and counted',
          calls.filter(c => c.method === 'DELETEROW').map(c => c.url).sort().join() === '9/1,9/3'
          && many.notes.length === 1 && /record 2 of table 9/.test(many.notes[0]) && many.stranded.length === 0);
    // an inverse stored before T2452 (no `applied`) deletes as before
    rowNow = { Qty: 5 }; calls = []; answers = {};
    await runInverseOps([{ kind: 'row.delete', tableId: 9, rowId: 31 }], {}, { precheck: true });
    check('T2452 older stored row.delete (no applied) deletes as before', calls.some(c => c.method === 'DELETEROW'));
  }

  // ---- T2452: field_meta.restore refuses when a setting changed since the op ----
  {
    const inv = { kind: 'field_meta.restore', tableId: 5, fieldId: '901', restore: { location: null }, applied: { location: true } };
    calls = []; answers = { 'GET /api/field-meta/5': { _v: 1, fields: { field_901: { location: false } } } };
    let o = await runInverseOps([inv], {}, { precheck: true });
    check('T2452 field_meta.restore: setting changed since -> refused 409, nothing written',
          o.refused && o.stranded[0].error.status === 409 && !calls.some(c => c.method === 'PUT'));
    calls = []; answers = { 'GET /api/field-meta/5': { _v: 1, fields: { field_901: { location: true, displayLabel: 'x' } } }, 'PUT /api/field-meta/5': (b) => b };
    o = await runInverseOps([inv], {}, { precheck: true });
    check('T2452 field_meta.restore: untouched setting is restored, other settings kept',
          !o.refused && calls.some(c => c.method === 'PUT'));
  }

  // ---- T2562: who sees a table -- the list replaces, undo only while nobody changed it ----
  {
    const map = (roles) => ({ tables: roles ? { 5: roles } : {} });
    calls = []; answers = { 'GET /api/table-access': map(['owner']), 'PUT /api/table-access/5': (b) => ({ ok: true, ...b }) };
    const ta = await applyProposal({ id: 'prp_ta', ops: [{ kind: 'table_access.save', method: 'PUT',
      endpoint: '/api/table-access/{table_id}', target: { tableId: 5 }, payload: { roles: ['role1'] } }] });
    const puts = () => calls.filter(c => c.method === 'PUT').map(c => c.url + JSON.stringify(c.body)).join('|');
    check('T2562 table_access.save writes the list', ta.ok === true && puts() === '/api/table-access/5{"roles":["role1"]}');
    check('T2562 its inverse is the list from before', JSON.stringify(ta.inverseOps) === JSON.stringify([
      { kind: 'table_access.restore', tableId: 5, restore: { roles: ['owner'] }, applied: { roles: ['role1'] } }]));
    calls = []; answers['GET /api/table-access'] = map(['role1']);
    let o = await runInverseOps(ta.inverseOps, {}, { precheck: true });
    check('T2562 undo puts the list back', !o.refused && puts() === '/api/table-access/5{"roles":["owner"]}');
    calls = []; answers['GET /api/table-access'] = map(null);
    o = await runInverseOps(ta.inverseOps, {}, { precheck: true });
    check('T2562 access changed since -> 409, nothing written', o.refused && o.stranded[0].error.status === 409 && puts() === '');
    calls = []; answers['GET /api/table-access'] = new Error('boom');
    o = await runInverseOps(ta.inverseOps, {}, { precheck: true });
    check('T2562 access unreadable -> refused, nothing written', o.refused && puts() === '');
  }

  if (FAILS.length) { console.error(`\nFAIL test_proposal_inverse: ${FAILS.length}`); process.exit(1); }
  console.log('\nproposal inverse OK (format, order, conditions, 409, orphan rev)');
})().catch(e => { console.error(e); process.exit(1); });
