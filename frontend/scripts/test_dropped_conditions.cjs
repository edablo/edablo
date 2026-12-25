#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_dropped_conditions.cjs
 * T2301: state/droppedConditions -- every data read's `dropped_conditions` is filed
 * under the widget that asked and the KIND of read; the marker shows the union.
 * Also pins the wiring: api/client.js hands apiGet/apiPost answers to it, and
 * WidgetWrapper renders the marker in both its branches.
 * Run: node frontend/scripts/test_dropped_conditions.cjs
 */
const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');

let pass = 0, fail = 0;
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

const SRC = path.join(__dirname, '..', 'src');
const read = (rel) => fs.readFileSync(path.join(SRC, rel), 'utf8');

(async () => {
  const S = await import(pathToFileURL(path.join(SRC, 'state', 'droppedConditions.js')).href);
  const D = { field: 'field_3', name: 'Files', operator: 'like', reason: 'operator not supported for this field type' };
  let fired = 0;
  const off = S.subscribeDropped(() => { fired++; });

  // data read (GET, widgetId in the query string)
  S.noteDroppedConditions('/api/baserow/tables/9/data?limit=200&filters=x&pageId=p&widgetId=w1', null,
    { list: [], dropped_conditions: [D] });
  ok('data read with a drop -> marker for w1', S.getDropped('w1').length === 1, S.getDropped('w1'));
  ok('...and the listener fired', fired === 1, fired);
  const ref = S.getDropped('w1');
  S.noteDroppedConditions('/api/baserow/tables/9/data?limit=200&widgetId=w1', null, { list: [], dropped_conditions: [D] });
  ok('same answer again -> same array, no re-render', S.getDropped('w1') === ref && fired === 1, fired);

  // tab counts with nothing dropped do NOT clear what the grid said
  S.noteDroppedConditions('/api/baserow/tables/9/tab-counts', { widgetId: 'w1', filters: {} }, { counts: { all: 3 } });
  ok('tab-counts without drops keep the data drop', S.getDropped('w1').length === 1);
  // tab counts repeat the same drop -> still one entry
  S.noteDroppedConditions('/api/baserow/tables/9/tab-counts', { widgetId: 'w1' }, { counts: {}, dropped_conditions: [D] });
  ok('the same drop from two kinds -> one entry', S.getDropped('w1').length === 1, S.getDropped('w1'));

  // the filter is fixed: both kinds answer clean -> marker gone
  S.noteDroppedConditions('/api/baserow/tables/9/data?widgetId=w1', null, { list: [] });
  S.noteDroppedConditions('/api/baserow/tables/9/tab-counts', { widgetId: 'w1' }, { counts: {} });
  ok('a clean read of every kind clears the marker', S.getDropped('w1').length === 0);

  // a single-row read never touches the marker
  S.noteDroppedConditions('/api/baserow/tables/9/data?widgetId=w2', null, { list: [], dropped_conditions: [D] });
  S.noteDroppedConditions('/api/baserow/tables/9/data?row_ids=1,2&widgetId=w2', null, { list: [] });
  S.noteDroppedConditions('/api/baserow/tables/9/data/5?widgetId=w2', null, {});
  ok('row_ids / single-record reads do not clear it', S.getDropped('w2').length === 1);

  // stat batch: fanned out by index
  S.noteDroppedConditions('/api/widget-aggregate/batch',
    { queries: [{ widgetId: 's1' }, { widgetId: 's2' }, { widgetId: 's3' }] },
    { results: [{ value: 3, dropped_conditions: [D] }, { value: 1 }, { error: 'x', status: 403 }] });
  ok('batch: tile 1 marked', S.getDropped('s1').length === 1);
  ok('batch: tile 2 clean', S.getDropped('s2').length === 0);
  ok('batch: an errored tile is not touched', S.getDropped('s3').length === 0);
  // single stat GET, chart, pivot, footer
  S.noteDroppedConditions('/api/widget-aggregate?tableId=9&widgetId=s4', null, { value: 2, dropped_conditions: [D] });
  S.noteDroppedConditions('/api/baserow/tables/9/chart-aggregate', { widgetId: 'c1' }, { series: [], dropped_conditions: [D] });
  S.noteDroppedConditions('/api/baserow/tables/9/pivot-aggregate', { widgetId: 'p1' }, { metrics: [], dropped_conditions: [D] });
  S.noteDroppedConditions('/api/baserow/tables/9/aggregate', { widgetId: 'f1' }, { results: {}, dropped_conditions: [D] });
  ok('stat GET / chart / pivot / footer each mark their widget',
     ['s4', 'c1', 'p1', 'f1'].every((w) => S.getDropped(w).length === 1));
  // no widget -> nothing filed; unrelated path -> nothing
  S.noteDroppedConditions('/api/baserow/tables/9/data?limit=1', null, { dropped_conditions: [D] });
  S.noteDroppedConditions('/api/other', { widgetId: 'z' }, { dropped_conditions: [D] });
  ok('no widgetId / foreign path -> nothing filed', S.getDropped('z').length === 0 && S.getDropped(undefined).length === 0);
  // never throws
  let threw = false;
  try { S.noteDroppedConditions(null, null, null); S.noteDroppedConditions('/api/widget-aggregate/batch', null, { results: 5 }); }
  catch { threw = true; }
  ok('garbage in -> no throw', !threw);
  off();

  // wiring
  const client = read('api/client.js');
  ok('apiGet hands its answer to noteDroppedConditions', /const json = await _parseJson\(res[^;]*\);\s*noteDroppedConditions\(path, null, json\)/.test(client));
  ok('apiPost hands its answer (and the body) to noteDroppedConditions', /noteDroppedConditions\(path, data, json\)/.test(client));
  const ww = read('components/WidgetWrapper.jsx');
  ok('WidgetWrapper renders the marker in both branches', (ww.match(/<DroppedFilterMarker widgetId=\{id\} \/>/g) || []).length === 2);
  const mk = read('components/DroppedFilterMarker.jsx');
  ok('marker: designer detail is gated on canDesign', /canDesign\(auth\?\.user\)/.test(mk));

  console.log(`\n${pass} passed, ${fail} failed`);
  process.exit(fail ? 1 : 0);
})();
