#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_preview_timer_person.cjs -- T2628: in the demo, which has
 * no server, a timer still writes who made the entry (twin of backend/timer_person.py).
 * A small dataset in the shape of the template preview, through the real preview layer. That
 * the REAL production template names the person is checked in backend/scripts/test_demo_site.py
 * (this job has no backend packages).
 */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const P = loadModule(path.join(__dirname, '..', 'src', 'api/previewData.js'));

let fail = 0;
const ok = (l, c, x) => { if (!c) fail++; console.log((c ? '  ok   ' : '  FAIL ') + l + (c ? '' : ' -- ' + JSON.stringify(x))); };
const T = 900000001, PEOPLE = 900000002;
const data = {
  me: { email: 'ann@example.com', name: 'Ann' },
  tables: [
    { id: T, fields: [{ id: 'field_1', title: 'Note', uidt: 'SingleLineText', primary: true }, { id: 'field_2', title: 'Person', uidt: 'LinkToAnotherRecord', link_row_table_id: PEOPLE }],
      rows: [{ Id: 1, id: 1, Note: 'a', Person: [{ id: 1, value: 'Ann' }] }, { Id: 2, id: 2, Note: 'b', Person: [{ id: 2, value: 'Ben' }] }] },
    { id: PEOPLE, fields: [{ id: 'field_3', title: 'Name', uidt: 'SingleLineText', primary: true }, { id: 'field_4', title: 'E-mail', uidt: 'Email' }],
      rows: [{ Id: 1, id: 1, Name: 'Ann', 'E-mail': 'ann@example.com' }, { Id: 2, id: 2, Name: 'Ben', 'E-mail': 'ben@example.com' }] },
  ],
  pages: [{ key: 'p', config: { views: [{ sections: [{ body: { layout: [
    { id: 'w1', type: 'timer', config: { tableId: String(T), personFieldId: 'field_2' } },
    { id: 'w2', type: 'timer', config: { tableId: String(T) } }] } }] }] } }],
};
const find = (n, hit) => { if (!n || typeof n !== 'object') return null; if (hit(n)) return n; for (const v of Object.values(n)) { const r = find(v, hit); if (r) return r; } return null; };
const timer = find(data.pages, n => n.type === 'timer' && n.config);
const times = data.tables.find(t => String(t.id) === String(timer.config.tableId));
const field = times.fields.find(f => f.id === timer.config.personFieldId);
const people = data.tables.find(t => String(t.id) === String(field.link_row_table_id));
const me = people.rows.find(r => Object.values(r).includes(data.me.email));
const never = () => { throw new Error('a request left the browser'); };
const post = async (body, wid) => (await P.previewRespond(`/api/baserow/tables/${times.id}/rows?pageId=p&widgetId=${wid}`, { method: 'POST', body: JSON.stringify(body) }, never));
const who = (row) => (row[field.title] || []).map(c => c.id);

(async () => {
  P.setClosedLayer(true); P.setPreviewData(data, { writable: true });
  const colleague = people.rows.find(r => r.id !== me.id);
  const read = async (res) => { const j = await res.json(); const id = j.id ?? j.Id ?? j.row?.id; return (await (await P.previewRespond(`/api/baserow/tables/${times.id}/data`, {}, never)).json()).list.find(r => r.id === id); };
  ok('an entry of the timer is the visitor\'s', String(who(await read(await post({}, timer.id)))) === String(me.id));
  ok('...also when a colleague is sent', String(who(await read(await post({ [field.title]: [colleague.id] }, timer.id)))) === String(me.id));
  ok('another widget writes what it is given', String(who(await read(await post({ [field.title]: [colleague.id] }, 'other')))) === String(colleague.id));
  ok('a timer without the setting writes no person', who(await read(await post({}, 'w2'))).length === 0);
  console.log(fail ? `${fail} FAILED` : 'ALL OK'); process.exit(fail ? 1 : 0);
})();
