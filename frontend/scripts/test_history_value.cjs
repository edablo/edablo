#!/usr/bin/env node
// SPDX-License-Identifier: AGPL-3.0-or-later
/*
 * frontend/scripts/test_history_value.cjs
 * T1421: an attachment in the record history logs its NAME, not its storage id.
 * Run: node frontend/scripts/test_history_value.cjs   (plain node, no framework)
 *
 * Extracts the REAL functions from src/utils/historyValue.js.
 *
 * The bug this pins is a CONVENTION drift, not a typo: Baserow's file object
 * carries the human name in `visible_name` and a 64-char storage hash in `name`,
 * every other reader in the tree takes visible_name first, and this one formatter
 * took `name`. So the fixture below uses a REAL pair from the reported screen --
 * a photo swap that printed two walls of hex -- because a fixture with a short
 * pretty `name` would pass either way.
 */
const fs = require('fs');
const path = require('path');
const NL = String.fromCharCode(10);
const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'utils', 'historyValue.js'), 'utf8');
const { fmtHistoryValue, fmtFile, fmtSize, isFileValue, snapshotMatches } =
  new Function(src.replace(/export function/g, 'function') + NL +
    'return { fmtHistoryValue, fmtFile, fmtSize, isFileValue, snapshotMatches };')();

let pass = 0, fail = 0;
const eq = (label, got, exp) => { const ok = got === exp; ok ? pass++ : fail++;
  console.log((ok ? 'PASS' : 'FAIL') + '  ' + label + (ok ? '' : '  => ' + JSON.stringify(got) + '   expected ' + JSON.stringify(exp))); };
const ok = (label, cond, extra) => { cond ? pass++ : fail++;
  console.log((cond ? 'PASS' : 'FAIL') + '  ' + label + (cond ? '' : '  => ' + JSON.stringify(extra))); };

// two ids in the shape of the reported history line (made up)
const IDA = 'f7fc137b6fe04ec31c7957b14959afa1_b60f5b78fabae26455ee6077b2f4d40f3463722f465fe7a3612e1d55d7ea2c9a.';
const IDB = '49b328cba9d2edb6e4219fad94de0154_67b86fc21abca05eb6d9fcb458aa9114722a199d9960883f201c31150f82e21b.';

// ── the reported case: a photo swap ────────────────────────────────────────
const before = [{ name: IDA, visible_name: 'zdjecie-stare.jpg', size: 245760, mime_type: 'image/jpeg' }];
const after  = [{ name: IDB, visible_name: 'kowalski.png',     size: 1503232, mime_type: 'image/png' }];
eq('old value reads as a filename + size', fmtHistoryValue(before), 'zdjecie-stare.jpg (240 kB)');
eq('new value reads as a filename + size', fmtHistoryValue(after),  'kowalski.png (1.4 MB)');
ok('the storage hash never reaches the reader',
   !fmtHistoryValue(before).includes(IDA.slice(0, 20)) && !fmtHistoryValue(after).includes(IDB.slice(0, 20)));

// ── several attachments in one cell ────────────────────────────────────────
eq('two files join readably',
   fmtHistoryValue([{ visible_name: 'a.pdf', size: 1024 }, { visible_name: 'b.docx', size: 2048 }]),
   'a.pdf (1 kB), b.docx (2 kB)');

// ── the fallback: no visible_name (an id is all there is) ──────────────────
const noName = fmtHistoryValue([{ name: IDA, size: 100, mime_type: 'image/jpeg' }]);
ok('a bare id is truncated, not dumped', noName.length < 30, noName);
ok('the truncated id keeps a recognisable head', noName.startsWith(IDA.slice(0, 12)), noName);
ok('and still carries the size', noName.includes('100 B'), noName);
eq('the trailing dot of an extension-less id is dropped',
   fmtFile({ name: 'abc.', size: 0 }), 'abc (0 B)');

// ── sizes ──────────────────────────────────────────────────────────────────
eq('bytes', fmtSize(512), '512 B');
eq('kilobytes are whole', fmtSize(2048), '2 kB');
eq('megabytes get one decimal', fmtSize(1503232), '1.4 MB');
eq('missing size says nothing', fmtSize(undefined), null);
eq('nonsense size says nothing', fmtSize('duzo'), null);
eq('a file with no size prints just the name', fmtFile({ visible_name: 'x.txt' }), 'x.txt');

// ── non-file values keep their old behaviour, byte for byte ───────────────
eq('plain string', fmtHistoryValue('Kowalski Jan'), 'Kowalski Jan');
eq('number', fmtHistoryValue(26), '26');
eq('boolean', fmtHistoryValue(true), 'true');
eq('null', fmtHistoryValue(null), null);
eq('empty string is nothing, not an empty line', fmtHistoryValue(''), null);
eq('select option keeps reading .value', fmtHistoryValue({ id: 7, value: 'Aktywny', color: 'green' }), 'Aktywny');
eq('linked row keeps reading .value', fmtHistoryValue([{ id: 3, value: 'Projekt A' }]), 'Projekt A');
eq('a plain {name} object is NOT treated as a file',
   fmtHistoryValue({ name: 'Dzial techniczny' }), 'Dzial techniczny');

// ── the file detector must not over-reach ─────────────────────────────────
ok('detects a real file', isFileValue({ visible_name: 'a.jpg' }));
ok('detects name+size', isFileValue({ name: 'x', size: 1 }));
ok('a select option is not a file', !isFileValue({ id: 1, value: 'Nowe', color: 'blue' }));
ok('a bare {name} is not a file', !isFileValue({ name: 'Zespol' }));
ok('an array is not a file object', !isFileValue([{ visible_name: 'a.jpg' }]));

// ── T2523: searching the snapshot of a created record ─────────────────────
const T = { field_1: 'Signed on', field_2: 'Signed', field_3: 'Customer', field_4: 'Files' };
const born = { field_1: null, field_2: false, field_3: 'Berger', field_4: [] };
ok('empty fields and an unticked box do not answer by name', !snapshotMatches(born, T, 'signed') && !snapshotMatches(born, T, 'files'));
ok('a filled field answers by name and by value', snapshotMatches(born, T, 'custom') && snapshotMatches(born, T, 'berger'));
ok('a ticked box and a zero are values', snapshotMatches({ field_2: true }, T, 'signed') && snapshotMatches({ field_2: 0 }, T, 'signed'));
ok('no snapshot, no answer', !snapshotMatches(null, T, 'signed'));

console.log(NL + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
