// SPDX-License-Identifier: AGPL-3.0-or-later
// T2140: addBrRow must THROW on an HTTP error body instead of resolving it as a "row".
// Loads the REAL api/baserow.js (and client.js with it); only global fetch is faked.
const path = require('path'), assert = require('assert');
const { requireExport } = require('./src_module.cjs');
let next = null;
global.fetch = async () => next;
const resp = (status, body) => ({ ok: status < 400, status, headers: { get: () => 'application/json' }, json: async () => body, text: async () => JSON.stringify(body) });
const addBrRow = requireExport(path.join(__dirname, '..', 'src', 'api', 'baserow.js'), 'addBrRow');

(async () => {
  next = resp(200, { Id: 7 });
  assert.strictEqual((await addBrRow(1, {})).Id, 7);
  next = resp(422, { detail: { Qty: 'Not a whole number' } });
  let err = null;
  try { await addBrRow(1, { Qty: 12.5 }); } catch (e) { err = e; }
  assert(err, '422 must throw'); assert.strictEqual(err.status, 422);
  assert(/Not a whole number/.test(err.message), err.message);
  for (const st of [403, 500]) {
    next = resp(st, { detail: 'nope' }); err = null;
    try { await addBrRow(1, {}); } catch (e) { err = e; }
    assert(err && err.status === st, `${st} must throw`);
  }
  console.log('PASS test_addbrrow_throws (4 cases)');
})().catch(e => { console.error('FAIL', e); process.exit(1); });
