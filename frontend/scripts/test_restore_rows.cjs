#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// T2629: restoreBrRows -- the real function from src/api/baserow.js, with a fake server.
// Undo of a bulk delete and the list of deleted records both run through it.
const fs = require('fs');
const path = require('path');

const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'api', 'baserow.js'), 'utf8');
const m = src.match(/export const restoreBrRows = ([\s\S]*?\n\});?\n/);
const max = src.match(/BR_BATCH_MAX\s*=\s*(\d+)/);
let failed = 0;
const check = (name, got, want) => {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) failed++;
  console.log((ok ? '  ok   ' : '  FAIL ') + name + (ok ? '' : `: got ${JSON.stringify(got)}, want ${JSON.stringify(want)}`));
};
if (!m || !max) { console.log('FAIL: restoreBrRows or BR_BATCH_MAX not found in src/api/baserow.js'); process.exit(1); }

const build = (apiPost) => new Function('apiPost', 'BR_BATCH_MAX', `return ${m[1]};`)(apiPost, Number(max[1]));

(async () => {
  const calls = [];
  const ids = Array.from({ length: 450 }, (_, i) => i + 1);
  let r = await build(async (url, body) => { calls.push([url, body.table_id, body.row_ids.length]); return { restored: body.row_ids, failed: [], dead_links: [{ field: 'Customer', links: 2 }] }; })(7, ids);
  check('one request per 200 records, never one per record', calls, [['/api/trash/restore-rows', 7, 200], ['/api/trash/restore-rows', 7, 200], ['/api/trash/restore-rows', 7, 50]]);
  check('all counted, links added up per field', r, { restored: 450, failed: [], deadLinks: [{ field: 'Customer', links: 6 }], error: null });

  let n = 0;
  r = await build(async (url, body) => { if (++n === 1) throw new Error('down'); return { failed: [body.row_ids[0]] }; })(7, ids);
  check('a chunk that fails does not stop the others and does not throw', [r.restored, r.failed.length, r.error], [248, 202, 'down']);

  r = await build(async () => { throw new Error('must not be called'); })(7, []);
  check('nothing to restore: no request', r, { restored: 0, failed: [], deadLinks: [], error: null });
  console.log(failed ? `${failed} FAILED` : 'all passed');
  process.exit(failed ? 1 : 0);
})();
