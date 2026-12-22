// SPDX-License-Identifier: AGPL-3.0-or-later
'use strict';
/** T2494: a column switched on keeps the rows on screen; another table, source, filter or scope does not. */
const path = require('path');
const { pathToFileURL } = require('url');

(async () => {
  const { fetchKey, sameRows } = await import(pathToFileURL(path.join(__dirname, '../src/utils/sameRows.js')).href);
  let failed = 0;
  const ok = (what, x) => { console.log(`${x ? 'PASS' : 'FAIL'}  ${what}`); if (!x) failed++; };
  const ref = { current: null };
  const all = fetchKey('', '');
  ok('the first load starts from nothing', !sameRows(ref, [5, undefined], null, all));
  ok('the same rows with other columns stay', sameRows(ref, [5, undefined], all, all));
  ok('another filter does not', !sameRows(ref, [5, undefined], all, fetchKey('(a,eq,1)', '')));
  ok('another scope does not', !sameRows(ref, [5, undefined], all, fetchKey('', '1,2')));
  ok('another table does not', !sameRows(ref, [6, undefined], all, all));
  ok('nor another source of the same table', !sameRows(ref, [6, 7], all, all));
  ok('going back to the first table does not either', !sameRows(ref, [5, undefined], all, all));
  console.log(failed ? `${failed} failed` : 'all passed');
  process.exit(failed ? 1 : 0);
})();
