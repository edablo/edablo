#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/* T2532: your own edit of the linked table is in the link picker at once, not after 60 s. */
const path = require('path');
const { loadModule } = require('./src_module.cjs');
const SRC = path.join(__dirname, '..', 'src', 'api');
let pass = 0, fail = 0;
const ok = (n, c, d) => { c ? pass++ : fail++; console.log((c ? 'PASS  ' : 'FAIL  ') + n + (c ? '' : '  => ' + JSON.stringify(d))); };

globalThis.window = globalThis.window ?? { location: { href: '' }, dispatchEvent() {}, addEventListener() {} };
let name = 'Unnamed row', lists = 0;
globalThis.fetch = async (url, o = {}) => {
  if (/\/options\?/.test(url)) {
    lists++;
    return new Response(JSON.stringify([{ id: 1, label: name, search: name }]), { status: 200, headers: { 'X-Link-Index-Scope': 'static' } });
  }
  if (o.method === 'PATCH' && /tables\/20\//.test(url)) name = 'Oak';
  return new Response('{}', { status: 200 });
};
(async () => {
  const cache = new Map();   // one client for both, as in the app
  const idx = loadModule(path.join(SRC, 'linkOptionsIndex.js'), { cache });
  const client = loadModule(path.join(SRC, 'client.js'), { cache });
  const req = { brTableId: 10, brFieldId: 5, linkTableId: 20, pageId: 'p', widgetId: 'w' };
  const label = async () => (await idx.loadLinkIndex(req))[0].label;
  ok('the first open shows the empty record', (await label()) === 'Unnamed row');
  await label();
  ok('a second open asks nobody', lists === 1 && !!idx.peekLinkIndex(req), lists);
  await client.apiPatch('/api/baserow/tables/30/data/1', { a: 1 });
  await client.apiPost('/api/baserow/tables/10/links/5/7', { targetId: 1 });
  await client.apiGet('/api/baserow/tables/20/data');
  await client.apiPost('/api/baserow/tables/20/aggregate', {});
  ok('an edit of another table, a link and a read keep the list', !!idx.peekLinkIndex(req));
  await client.apiPatch('/api/baserow/tables/20/data/1', { Name: 'Oak' });
  ok('after a rename the kept list is not used', idx.peekLinkIndex(req) === null);
  ok('the picker shows the new name', (await label()) === 'Oak' && lists === 2, lists);
  console.log(`${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
