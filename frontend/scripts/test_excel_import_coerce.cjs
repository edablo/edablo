#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * test_excel_import_coerce.cjs -- T1741.
 *
 * Three defects in the Excel importer, all of them SILENT: the import reported
 * success and the result was wrong, or a control the person needed was simply
 * absent with no message saying so.
 *
 *   1. The "Match on" key list was a hand-written copy of the server's
 *      _UNIQUE_MODELS in a DIFFERENT vocabulary (uidt, not model). It said
 *      'SingleLineText' where the model map says 'Text', so a plain text column
 *      was never offered and an upsert on a NIP / code / order number could not
 *      be configured at all. Five of the six names were right, which is why it
 *      survived.
 *   2. Auto-mapping by header name and preset restore used isWritable, while the
 *      manual dropdown beside them used isMappable (= writable UNION link). So a
 *      link column never auto-mapped and vanished from a preset that had saved
 *      it -- as "skip", indistinguishable from a deliberate choice.
 *   3. toISOString() on a sheet Date (local midnight) stored the PREVIOUS day in
 *      a date-only field, and new Date("01.02.2026") is implementation-defined.
 *
 * TIMEZONE IS PART OF THE FIXTURE, NOT THE ENVIRONMENT. Defect 3 is invisible
 * at UTC: `new Date(2026,1,1).toISOString()` is correct there and wrong
 * everywhere east of Greenwich. A harness that inherits the runner's zone would
 * therefore pass on a UTC CI box while the bug it guards is fully present -- so
 * the process re-executes itself with a fixed zone rather than asking what the
 * zone happens to be. Node reads TZ once at startup; setting it later does not
 * take, which is why this is an exec and not an assignment.
 *
 * Run: node frontend/scripts/test_excel_import_coerce.cjs
 */
'use strict';
const path = require('path');
const fs = require('fs');

const TZ = 'Europe/Warsaw';                       // UTC+1/+2: the shift is real here
if (process.env.TZ !== TZ) {
  const { spawnSync } = require('child_process');
  const r = spawnSync(process.execPath, [__filename], {
    stdio: 'inherit', env: { ...process.env, TZ },
  });
  process.exit(r.status === null ? 1 : r.status);
}

const { loadModule } = require('./src_module.cjs');

const ROOT = path.resolve(__dirname, '..', '..');
const COERCE = path.join(ROOT, 'frontend/src/components/excelImport/coerce.js');
const VALIDATE = path.join(ROOT, 'backend/validate.py');

let PASS = 0, FAIL = 0;
function chk(label, cond, detail) {
  if (cond) { PASS++; console.log('PASS  ' + label); }
  else { FAIL++; console.log('FAIL  ' + label + '  ' + (detail === undefined ? '' : JSON.stringify(detail))); }
}

const C = loadModule(COERCE);
if (C.__error) { console.log('FAIL  could not load coerce.js: ' + C.__error); process.exit(1); }

// ── 1. the key set, held against the SERVER's set ───────────────────────────
// Not "does the list contain 'Text'" -- that pins the instance and would have
// let the same drift back in under another name. The two sets are compared
// THROUGH the real model->uidt function, so a model added or removed on the
// server, or a uidt renamed in the map, fails here.
console.log('\n1. KEY_UIDTS mirrors backend validate._UNIQUE_MODELS');
const vsrc = fs.readFileSync(VALIDATE, 'utf8');
const m = /_UNIQUE_MODELS\s*=\s*\{([^}]*)\}/.exec(vsrc);
chk('_UNIQUE_MODELS found in backend/validate.py', !!m);
const serverModels = m ? [...m[1].matchAll(/"([a-z_]+)"/g)].map(x => x[1]) : [];
chk('...and it is not empty', serverModels.length >= 5, serverModels);

const fromServer = new Set(serverModels.map(model => C.fieldUidt({ type: model })));
const declared = [...C.KEY_UIDTS].sort();
chk('every server key model maps into KEY_UIDTS',
    serverModels.every(model => C.KEY_UIDTS.has(C.fieldUidt({ type: model }))),
    serverModels.filter(model => !C.KEY_UIDTS.has(C.fieldUidt({ type: model }))));
chk('and KEY_UIDTS holds nothing the server would refuse',
    declared.every(u => fromServer.has(u)),
    declared.filter(u => !fromServer.has(u)));
// The instance the audit found, kept as a named regression rather than left
// implied by the set comparison above.
chk('a plain text field CAN be the upsert key (the reported defect)',
    C.canBeKey({ type: 'textfield' }));
chk('a single select cannot', !C.canBeKey({ type: 'singleselectfield' }));
chk('a link cannot', !C.canBeKey({ type: 'linkrowfield' }));
chk('a date cannot', !C.canBeKey({ type: 'datefield' }));

// ── 2. auto-map and presets see links, like the manual mapper ───────────────
console.log('\n2. link columns auto-map and survive a preset');
const FIELDS = [
  { field_key: 'field_1', name: 'Nazwa',   type: 'textfield' },
  { field_key: 'field_2', name: 'Projekt', type: 'linkrowfield' },
  { field_key: 'field_3', name: 'Termin',  type: 'datefield' },
];
const HEADERS = [{ index: 0, label: 'Nazwa' }, { index: 1, label: 'Projekt' }, { index: 2, label: 'Termin' }];

const auto = C.proposeMapping(HEADERS, FIELDS);
chk('a header named after a LINK field auto-maps to it', auto[1] === 'field_2', auto);
chk('scalars still auto-map', auto[0] === 'field_1' && auto[2] === 'field_3', auto);
chk('isMappable is what the mapper offers, and it includes links',
    C.isMappable(FIELDS[1]) === true && C.isWritable(FIELDS[1]) === false);

const preset = { columns: C.presetFromMapping({ headers: HEADERS, mapping: auto, fields: FIELDS }) };
chk('presetFromMapping keeps the link column', preset.columns.some(c => c.field_key === 'field_2'), preset.columns);
const restored = C.mappingFromPreset(preset, HEADERS, FIELDS);
chk('and mappingFromPreset restores it', restored[1] === 'field_2', restored);
chk('a field REMOVED from the schema is still dropped',
    C.mappingFromPreset(preset, HEADERS, [FIELDS[0]])[1] === '');

// ── 3. dates ────────────────────────────────────────────────────────────────
console.log(`\n3. dates (TZ=${process.env.TZ}, so local midnight is NOT UTC midnight)`);
const dateOnly = { type: 'datefield', date_include_time: false };
const euField  = { type: 'datefield', date_include_time: false, date_format: 'EU' };
const usField  = { type: 'datefield', date_include_time: false, date_format: 'US' };
const withTime = { type: 'datefield', date_include_time: true };

// the reported defect, stated as the arithmetic that caused it
chk('a sheet Date at LOCAL midnight keeps its day (was: the day before)',
    C.parseSheetDate(new Date(2026, 1, 1), 'auto', dateOnly).value === '2026-02-01',
    C.parseSheetDate(new Date(2026, 1, 1), 'auto', dateOnly));
chk('...and the old arithmetic really does shift it here',
    new Date(2026, 1, 1).toISOString().slice(0, 10) === '2026-01-31');

chk('EU field reads "01.02.2026" as 1 February',
    C.parseSheetDate('01.02.2026', 'auto', euField).value === '2026-02-01');
chk('US field reads the same string as 2 January',
    C.parseSheetDate('01.02.2026', 'auto', usField).value === '2026-01-02');
chk('an explicit Day format overrides the field',
    C.parseSheetDate('01.02.2026', 'mdy', euField).value === '2026-01-02');
chk('a part above 12 settles it with no convention at all',
    C.parseSheetDate('13.02.2026', 'auto', { type: 'datefield' }).value === '2026-02-13');
chk('ISO text is never ambiguous',
    C.parseSheetDate('2026-02-01', 'auto', { type: 'datefield' }).value === '2026-02-01');
const guessed = C.parseSheetDate('01.02.2026', 'auto', { type: 'datefield' });
chk('a field that declares no format still imports, but SAYS how it read it',
    guessed.value === '2026-02-01' && typeof guessed.warn === 'string', guessed);

chk('an Excel serial keeps its day (UTC-based epoch, read as UTC)',
    C.parseSheetDate(46054, 'auto', dateOnly).value === '2026-02-01',
    C.parseSheetDate(46054, 'auto', dateOnly));
chk('a field WITH time still gets a full instant',
    /^2026-02-01T\d\d:\d\d/.test(C.parseSheetDate('01.02.2026 13:45', 'auto', withTime).value || ''),
    C.parseSheetDate('01.02.2026 13:45', 'auto', withTime));
chk('31 February is refused, not rolled into 3 March',
    !!C.parseSheetDate('31.02.2026', 'auto', euField).error);
chk('a two-digit year is expanded and flagged',
    C.parseSheetDate('01.02.26', 'auto', euField).value === '2026-02-01'
      && /two-digit/.test(C.parseSheetDate('01.02.26', 'auto', euField).warn || ''));
chk('nonsense is an error, not a silent null',
    !!C.parseSheetDate('not a date', 'auto', dateOnly).error);
chk('an empty cell is still empty, not an error',
    C.parseSheetDate('', 'auto', dateOnly).value === null
      && C.parseSheetDate(null, 'auto', dateOnly).value === null);

// The schema may not say. Measured on beta: NEITHER schema endpoint carried
// date_include_time before this ticket, so "the field said nothing" is a real
// state, not a defensive hypothetical -- and a two-way read of it would have
// truncated every datetime import while fixing the date-only one.
const silent = { type: 'datefield' };                      // no flag at all
chk('field silent + cell at midnight -> a day, not an instant',
    C.parseSheetDate(new Date(2026, 1, 1), 'auto', silent).value === '2026-02-01');
chk('field silent + cell with a clock -> the instant is kept',
    /^2026-02-01T/.test(C.parseSheetDate(new Date(2026, 1, 1, 13, 45), 'auto', silent).value || ''),
    C.parseSheetDate(new Date(2026, 1, 1, 13, 45), 'auto', silent));
chk('field silent + fractional serial -> instant; whole serial -> day',
    /T/.test(C.parseSheetDate(46054.5, 'auto', silent).value || '')
      && C.parseSheetDate(46054, 'auto', silent).value === '2026-02-01');
chk('field says date-only -> the clock in the cell is DROPPED, day unchanged',
    C.parseSheetDate(new Date(2026, 1, 1, 13, 45), 'auto', dateOnly).value === '2026-02-01');
// ...and the assertion here is worth reading twice, because writing it wrongly
// the first time reproduced the whole bug in miniature. For a field WITH time
// the answer is an instant, and the instant for local midnight on 1 February
// renders as 2026-01-31T23:00:00Z. That text is not a wrong day -- it is the
// right moment written in UTC. Asserting /^2026-02-01T/ on it demands that an
// instant print as a local day, which is exactly the confusion that made
// toISOString() look like a reasonable way to store a date.
chk('field says it has time -> the INSTANT of local midnight, not a day string',
    C.parseSheetDate('01.02.2026', 'auto',
      { type: 'datefield', date_include_time: true, date_format: 'EU' }).value
      === new Date(2026, 1, 1).toISOString());

// the whole path, through coerceValue, as buildRows calls it
const cv = C.coerceValue(new Date(2026, 1, 1), dateOnly, 'auto', null, 'auto');
chk('coerceValue threads the date mode and returns the same day', cv.value === '2026-02-01', cv);

// ---------------------------------------------------------------------------
// T2626: rows of one file that link to each other (a parts list).
const L = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/rowLinks.js'),
  { inject: { bulkPatchBrRows: async () => ({}) } });
const partFields = [
  { field_key: 'field_1', name: 'Part', type: 'textfield', primary: true },
  { field_key: 'field_2', name: 'Belongs to', type: 'linkrowfield', link_row_table_id: 7 },
  { field_key: 'field_3', name: 'Material', type: 'linkrowfield', link_row_table_id: 8 },
];
const partHeaders = [{ index: 0, label: 'Part' }, { index: 1, label: 'Belongs to' }, { index: 2, label: 'Material' }];
// xlsxParse.js cannot be loaded here (import.meta), and a stub would call every row
// blank: the real isBlankRow is taken from its source.
const blankSrc = /export function isBlankRow\(row\) \{([\s\S]*?)\n\}/.exec(fs.readFileSync(path.join(ROOT, 'frontend/src/utils/xlsxParse.js'), 'utf8'));
const B = loadModule(COERCE, { inject: { isBlankRow: new Function('row', blankSrc[1]) } });
const parts = (rows, over = {}) => B.buildRows({
  matrix: [['Part', 'Belongs to', 'Material'], ...rows], headers: partHeaders, mapping: { 0: 'field_1', 1: 'field_2', 2: 'field_3' },
  fields: partFields, fromRow: 2, toRow: rows.length + 1, tableId: 7,
  linkIndexes: { field_2: new Map([['old frame', 90]]), field_3: new Map([['oak', 50]]) }, ...over,
}).rows;

let pr = parts([['Leg, turned', 'Frame', 'oak'], ['Frame', 'Stool', null], ['Stool', null, null], ['Tip', ' leg, TURNED ', null]]);
chk('a link to a row of the same file is no error, wherever that row stands',
  pr.every(r => !r.issues.length) && pr[0].later[0].rows[0] === 3 && pr[1].later[0].rows[0] === 4, pr.map(r => r.issues));
chk('a name with a comma is taken whole', pr[3].later?.[0].rows[0] === 2, pr[3]);
chk('the link is not in the first write; the other link is', !('Belongs to' in pr[0].payload) && pr[0].payload.Material[0] === 50);
chk('the preview shows the name', pr[0].cells.field_2.display === 'Frame' && !pr[0].cells.field_2.error);
pr = parts([['Leg', 'Old frame', null], ['Old frame', null, null]]);
chk('a record already in the table wins over a row of the file', pr[0].payload['Belongs to'][0] === 90 && !pr[0].later);
pr = parts([['Leg', 'Frame', null], ['Frame', null, null], ['Frame', null, null]]);
chk('a name the file carries twice is not guessed', !pr[0].later && /more than one row/.test(pr[0].cells.field_2.error || ''), pr[0]);
pr = parts([['Leg', 'Leg', null], ['Tip', 'Nowhere', 'pine']]);
chk('a row is not its own parent, and an unknown name stays an error', pr.every(r => !r.later && r.cells.field_2.error));
chk('a link to ANOTHER table is not looked for in the file', /no linked record/.test(pr[1].cells.field_3.error || ''));
pr = parts([['Leg', 'Frame', null], ['Frame', null, null]], { tableId: null });
chk('without the table id nothing changes', /no linked record/.test(pr[0].cells.field_2.error || ''));

pr = parts([['Leg', 'Frame', null], ['Bad', 'Leg', null], ['Frame', 'Bad', null]]);
let ids = L.idsBySheetRow(pr, [101, 103], [0, 2]);                 // the server refused the middle row
let planned = L.planRowLinks(pr, ids, new Set([101, 103]));
chk('ids follow the server\'s index, not the order', ids.get(2) === 101 && ids.get(4) === 103 && !ids.has(3));
chk('the link is written to the right record', planned.items.length === 1 && planned.items[0].item.id === 101
  && planned.items[0].item['Belongs to'][0] === 103, planned.items);
chk('a link to a refused row is reported, with its row', planned.problems.length === 1 && planned.problems[0].sheetRow === 4, planned.problems);
chk('no index and a missing row: nothing is guessed', L.idsBySheetRow(pr, [101, 103], undefined).size === 0);
ids = L.idsBySheetRow(pr, [], [], [11, 12, 13]);
planned = L.planRowLinks(pr, ids, new Set([11]));
chk('matched records link too, but only records this run wrote are touched',
  planned.items.length === 1 && planned.items[0].item.id === 11 && planned.items[0].item['Belongs to'][0] === 13, planned);

// ---------------------------------------------------------------------------
// T2626 review: a self-link written over a value of a record that was ALREADY there
// is part of the undo. The real lookupRows, linkImportedRows and undoableUpdates.
(async () => {
  let asked = null; const sent = [];
  const M = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/matchRows.js'), { inject: {
    matchImportRows: async (_t, body) => { asked = body; return { rows: [11, null], before: { 11: { Part: 'Leg', 'Belongs to': [70], Material: [51] } } }; } } });
  let answer = async () => ({});
  const W = loadModule(path.join(ROOT, 'frontend/src/components/excelImport/rowLinks.js'),
    { inject: { bulkPatchBrRows: async (...a) => { sent.push(a); return answer(); } } });
  const run = async () => {
    const rows = parts([['Leg', 'Frame', 'oak'], ['Frame', null, null]]);
    const found = await M.lookupRows({ tableId: 7, mode: 'upsert', keyField: 'field_1', fields: partFields, rows, snapshot: true });
    const res = await W.linkImportedRows({ tableId: 7, pageId: 'p', widgetId: 'w', rows, createdIds: [103], createdIndex: [1], updatedIds: [11], matched: found.ids, jobId: 5 });
    return { ...res, undo: M.undoableUpdates(found, rows, [11], res.linked) };
  };
  let r = await run();
  chk('the old value of a link that is written later is read before the import', asked.snapshotFields.includes('Belongs to'), asked.snapshotFields);
  chk('undo gives the record its old link back, redo sets the new one', r.undo.length === 1 && r.undo[0].id === 11
    && r.undo[0].before['Belongs to'][0] === 70 && r.undo[0].after['Belongs to'][0] === 103, r.undo);
  chk('and the other values as before', r.undo[0].before.Material[0] === 51 && r.undo[0].after.Material[0] === 50 && !('Part' in r.undo[0].before), r.undo);
  chk('the links name the import they belong to', sent.length === 1 && sent[0][4]?.importJob === 5, sent);
  chk('...and the widget they come from', sent[0][2] === 'p' && sent[0][3] === 'w', sent[0]);
  sent.length = 0;
  await W.linkImportedRows({ tableId: 7, pageId: '__raw', widgetId: null, rows: parts([['Leg', 'Frame', null], ['Frame', null, null]]), createdIds: [1, 2], createdIndex: [0, 1], updatedIds: [] });
  chk('from Raw Data, which has no widget, the links name the page itself', sent.length === 1 && sent[0][2] === '__raw' && sent[0][3] === '__raw', sent);

  // the server hands back at most 5000 ids of each kind: links past them are named
  const long = parts([['A', 'B', null], ['B', null, null], ['C', 'A', null], ['D', 'C', null]]);
  const some = L.idsBySheetRow(long, [1, 2], [0, 1]);
  let p = L.planRowLinks(long, some, new Set([1, 2]), { created: true });
  chk('a cut list of ids: the links it hides are named row by row, the others are set',
    p.items.length === 1 && p.problems.length === 2 && p.problems.every(x => /too long/.test(x.msg)) && p.problems.map(x => x.sheetRow).join() === '4,5', p);
  p = L.planRowLinks(long, some, new Set([1, 2]));
  chk('a full list: a row the server refused is told by its own failure, not here', p.items.length === 1 && !p.problems.length, p);
  const known = L.idsBySheetRow(long, [], [], [1, 2, 3, 4]);
  p = L.planRowLinks(long, known, new Set([1]), { updated: true });
  chk('the same for updated records', p.items.length === 1 && p.problems.map(x => x.sheetRow).join() === '4,5', p);
  p = L.planRowLinks(long, known, new Set([1]), {});
  chk('a record left out on purpose is no problem', !p.problems.length, p);

  sent.length = 0;
  answer = async () => { throw new Error('no answer'); };
  r = await run();
  chk('a link that was not confirmed is reported and still undone', r.problems.length === 1 && r.undo[0].before['Belongs to'][0] === 70, r);

  console.log(`\n${PASS} passed, ${FAIL} failed`);
  process.exit(FAIL ? 1 : 0);
})();
