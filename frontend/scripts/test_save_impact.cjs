#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
// frontend/scripts/test_save_impact.cjs -- T2475: the field editor warns, with the
// server's count, before a save deletes a select option that records use.
const path = require('path');
const { requireExport } = require('./src_module.cjs');

const file = path.join(__dirname, '../src/components/fieldEditor/saveImpact.js');
let reply = {};
const calls = [];
const apiPost = async (url, body) => {
  calls.push({ url, body });
  const r = url.endsWith('/options-impact') ? reply.options : reply.filters;
  if (r instanceof Error) throw r;
  return r;
};
const checkSaveImpact = requireExport(file, 'checkSaveImpact', { inject: { apiPost } });
const optionLossText = requireExport(file, 'optionLossText', { inject: { apiPost } });

let failed = 0;
const ok = (n, c) => { console.log(`${c ? '  ok  ' : '  FAIL'} ${n}`); if (!c) failed++; };
const A = { id: 1, value: 'A' }, B = { id: 2, value: 'B' };
const field = { type: 'single_select', select_options: [A, B] };
const ask = (extra = {}) => checkSaveImpact({ field, p: { type: 'single_select', select_options: [B] }, tableId: 5, fieldId: 7, confirmed: null, ...extra });
const used = { removed: [{ ...A, records: 3 }] };

(async () => {
  reply = { options: used, filters: { count: 0 } };
  const w = await ask();
  ok('used option removed: a warning', !!w && w.options.length === 1 && w.breaks === false);
  ok('...with the ticket text', optionLossText(w.options[0], false) === 'Option "A" is used in 3 records - their value will be cleared');
  ok('one record reads as one', optionLossText({ value: 'A', records: 1 }, false) === 'Option "A" is used in 1 record - its value will be cleared');
  ok('confirmed: the save goes on', await ask({ confirmed: w }) === null);
  reply.options = { removed: [...used.removed, { ...B, records: 1 }] };
  ok('another used option since the warning: asks again', !!(await ask({ confirmed: w })));
  reply = { options: { removed: [{ ...A, records: 0 }] }, filters: { count: 0 } };
  ok('unused option: no warning', await ask() === null);
  reply = { options: { removed: [] }, filters: { count: 2, places: [] } };
  const f = await ask();
  ok('broken filters alone still warn', f.count === 2 && f.breaks && f.options.length === 0);
  ok('...and can be confirmed', await ask({ confirmed: f }) === null);
  reply = { options: new Error('down'), filters: { count: 0 } };
  ok('no count, no save', await ask().then(() => false, e => /nothing was saved/.test(e.message)));
  reply = { options: used, filters: new Error('down') };
  ok('the filter check stays fail-open', (await ask()).options.length === 1);
  calls.length = 0;
  ok('a field that is not a select asks nothing', await checkSaveImpact({ field: { type: 'text' }, p: { type: 'text' }, tableId: 5, fieldId: 7 }) === null && calls.length === 0);
  console.log(`\n${failed} failed`);
  process.exit(failed ? 1 : 0);
})();
