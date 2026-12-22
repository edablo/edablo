// SPDX-License-Identifier: AGPL-3.0-or-later
// T2417 follow-up: saved-views rev is kept per table (release review of 12935db9a).
// Loads the REAL module source with api/client stubbed.
// Run: node frontend/scripts/test_saved_views_rev.cjs
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '../src/state/savedViewsRev.js'), 'utf8')
  .replace(/^import .*$/m, '')
  .replace(/export function /g, 'function ')
  .replace(/export const /g, 'const ');
let fails = 0;
const check = (name, ok, d) => { console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok ? '' : ' ' + JSON.stringify(d)}`); if (!ok) fails++; };
const sent = [];
const pending = [];
const apiPut = (url, body) => new Promise((res) => { sent.push({ url, body }); pending.push(res); });
const apiGet = () => Promise.resolve({ views: [], rev: 0 });
// eslint-disable-next-line no-new-func
const mod = new Function('apiPut', 'apiGet', `${src}; return { putSavedViews, noteViewsRev };`)(apiPut, apiGet);
const noop = { onOk() {}, onFail() {}, onStale() {} };
(async () => {
  const ref = { current: { tid: null, rev: null } };          // what RawDataPage starts with
  mod.noteViewsRev(ref, 1, { rev: 4 });                      // table 1 read
  mod.putSavedViews(ref, 1, { views: [] }, noop);            // its save goes out on the switch...
  check('table 1 save carries its rev', sent[0].body.baseRev === 4, sent[0]);
  mod.noteViewsRev(ref, 2, { rev: 9 });                      // ...table 2 is read
  pending[0]({ rev: 5 }); await new Promise((r) => setTimeout(r, 0));   // table 1's answer arrives late
  mod.putSavedViews(ref, 2, { views: [] }, noop);
  check('table 2 save still carries table 2 rev (not skipped)', sent[1].body.baseRev === 9, sent[1]);
  mod.putSavedViews(ref, 1, { views: [] }, noop);
  check('table 1 keeps its own newer rev', sent[2].body.baseRev === 5, sent[2]);
  mod.putSavedViews(ref, 3, { views: [] }, noop);
  check('unknown table sends no baseRev', !('baseRev' in sent[3].body), sent[3]);
  console.log(fails ? `FAIL ${fails}` : 'OK test_saved_views_rev');
  process.exit(fails ? 1 : 0);
})();
